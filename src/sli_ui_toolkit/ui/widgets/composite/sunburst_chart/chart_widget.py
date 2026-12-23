from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal, QPointF
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import (
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sli_ui_toolkit.ui.widgets.composite.sunburst_chart.models import SunburstSegmentData
from sli_ui_toolkit.ui.widgets.composite.sunburst_chart.segment_item import (
    SegmentSignals,
    SunburstSegmentItem,
    is_valid_segment,
)
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    TokenOverrideMixin,
    resolve_optional_token,
)
from sli_ui_toolkit.ui.widgets.text.elide import elide_to_width


def _font_extents(font: QFont) -> tuple[float, float]:
    """Fractional ``(height, descent)`` used to centre the scene's text items."""
    metrics = QFontMetricsF(font)
    return metrics.height(), metrics.descent()


class SunburstChartWidget(QWidget, TokenOverrideMixin):
    """Generic sunburst/donut chart widget.

    Feed it a list of ``SunburstSegmentData`` via ``set_segments()``.
    Labels, tooltip/value text, clickability and disabled state are honoured
    directly: hosts no longer need to paint their own labels. Hover signals
    carry the full segment data, so ``tooltip``/``value_text`` are available
    without changing the legacy signal signatures.
    """

    segment_clicked = Signal(str, int)
    segment_hover_enter = Signal(object, QPointF)
    segment_hover_move = Signal(object, QPointF)
    segment_hover_leave = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._bg_color = self._default_background()
        #: Host override flag: ``set_background_color()`` pins an explicit
        #: fill that theme switches must not clobber; otherwise the default
        #: background re-resolves from the active palette on ``theme_changed``.
        self._bg_custom = False
        self._gap_color: QColor | None = None
        self._center_text_color: QColor | None = None

        #: Inputs of the last ``set_segments`` call, retained so theme changes
        #: can rebuild the scene with freshly resolved colors and live text.
        self._segments: list[SunburstSegmentData] = []
        self._center_text = ""
        self._center_sub_text = ""
        self._center_font_scale = 1.0
        #: Strong Python references to the text items: ``QGraphicsScene`` owns
        #: the C++ side, but an unreferenced Python wrapper gets collected and
        #: its text silently disappears on the next event-loop turn.
        self._center_main_item: QGraphicsTextItem | None = None
        self._center_sub_item: QGraphicsTextItem | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._scene = QGraphicsScene(self)
        self._view = QGraphicsView(self._scene)
        self._view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._view.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        self._view.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self._view.setOptimizationFlag(QGraphicsView.OptimizationFlag.DontAdjustForAntialiasing, False)
        self._view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._view.setFrameShape(QGraphicsView.Shape.NoFrame)
        self._view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._view.setMinimumSize(0, 0)
        self._view.setMouseTracking(True)
        # Honour alpha in set_background_color(): let the host surface show
        # through the viewport instead of blending with the stock palette.
        self._view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._view.viewport().setAutoFillBackground(False)
        layout.addWidget(self._view)

        # Deferred fit lives on a child timer so deleting the chart cancels it
        # with the widget instead of firing a bound method on a dead wrapper.
        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.timeout.connect(self.fit_to_view)

        self._signals = SegmentSignals()
        self._signals.clicked.connect(self.segment_clicked.emit)
        self._signals.hover_enter.connect(self.segment_hover_enter.emit)
        self._signals.hover_move.connect(self.segment_hover_move.emit)
        self._signals.hover_leave.connect(self.segment_hover_leave.emit)
        try:
            ThemeManager.get_instance().theme_changed.connect(
                self._on_theme_changed
            )
        except Exception:
            pass

    def _default_background(self) -> QColor:
        """Theme-following default scene fill (pre-customization fallback)."""
        try:
            color = resolve_optional_token(self, "dialog.background")
            if color is not None and color.isValid():
                return QColor(color)
        except Exception:
            pass
        return QColor(30, 30, 30)

    def _theme_color(self, key: str, fallback: QColor) -> QColor:
        try:
            color = resolve_optional_token(self, key)
            if color is not None and color.isValid():
                return QColor(color)
        except Exception:
            pass
        return QColor(fallback)

    def _resolved_gap_color(self) -> QColor:
        """Gap stroke: host override, else the scene fill so gaps read as air."""
        return QColor(self._gap_color) if self._gap_color is not None else QColor(self._bg_color)

    def _on_theme_changed(self, *_args) -> None:
        self._sync_theme_following_colors()

    def _sync_theme_following_colors(self) -> None:
        if not self._bg_custom:
            self._bg_color = self._default_background()
        self._center_main_item = None
        self._center_sub_item = None
        if self._segments or self._center_text or self._center_sub_text:
            self._rebuild_scene()
        else:
            self._view.setBackgroundBrush(QBrush(self._bg_color))
        self.update()

    def _on_token_overrides_changed(self) -> None:
        self._sync_theme_following_colors()

    def set_background_color(self, color: QColor) -> None:
        self._bg_color = QColor(color)
        self._bg_custom = True
        self._view.setBackgroundBrush(QBrush(self._bg_color))
        self._rebuild_scene()

    def set_gap_color(self, color: QColor) -> None:
        self._gap_color = QColor(color)
        self._rebuild_scene()

    def set_center_text_color(self, color: QColor) -> None:
        self._center_text_color = QColor(color)
        self._update_center_text_color()

    def set_segments(
        self,
        segments: list[SunburstSegmentData],
        *,
        center_text: str = "",
        center_sub_text: str = "",
        center_font_scale: float = 1.0,
    ) -> None:
        """Replace the chart contents.

        Segments with a non-positive sweep, negative radii or an inner radius
        at or beyond the outer radius are skipped. ``center_sub_text`` is
        drawn even when ``center_text`` is empty. A default center color and
        the gap/hover fills follow ``theme_changed`` until pinned by the
        matching setter.
        """
        self._segments = list(segments)
        self._center_text = center_text
        self._center_sub_text = center_sub_text
        try:
            scale = float(center_font_scale)
        except (TypeError, ValueError):
            scale = 1.0
        self._center_font_scale = max(0.35, min(4.0, scale)) if scale > 0 else 1.0
        self._rebuild_scene()

    def clear(self) -> None:
        self._segments = []
        self._center_text = ""
        self._center_sub_text = ""
        self._center_main_item = None
        self._center_sub_item = None
        self._scene.clear()
        self._view.setBackgroundBrush(QBrush(self._bg_color))

    def _rebuild_scene(self) -> None:
        """Rebind every scene item from retained inputs and current colors."""
        self._center_main_item = None
        self._center_sub_item = None
        self._scene.clear()
        self._view.setBackgroundBrush(QBrush(self._bg_color))

        gap = self._resolved_gap_color()
        tint = self._theme_color("surface.list", self._bg_color)
        disabled_bg = self._theme_color("surface.background", self._bg_color)
        for seg in self._segments:
            if not is_valid_segment(seg):
                continue
            item = SunburstSegmentItem(
                seg,
                self._signals,
                gap_color=gap,
                hover_tint=tint,
                disabled_bg=disabled_bg,
            )
            self._scene.addItem(item)

        if self._center_text or self._center_sub_text:
            inner_radius_norm = min(
                (float(seg.inner_radius) for seg in self._segments if is_valid_segment(seg)),
                default=0.5,
            )
            inner_radius_scene = max(0.0, inner_radius_norm) * SunburstSegmentItem.SCENE_SCALE
            self._draw_center_text(
                self._center_text,
                self._center_sub_text,
                self._center_font_scale,
                inner_radius_scene,
            )
        self.fit_to_view()
        self._fit_timer.start(0)

    def fit_to_view(self) -> None:
        try:
            viewport = self._view.viewport()
        except RuntimeError:
            return
        if viewport.width() <= 0 or viewport.height() <= 0 or not self._scene.items():
            return
        bounds = self._scene.itemsBoundingRect()
        if bounds.isEmpty() or bounds.width() <= 0 or bounds.height() <= 0:
            return
        self._view.fitInView(
            bounds.adjusted(-10, -10, 10, 10), Qt.AspectRatioMode.KeepAspectRatio
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._scene.items():
            self.fit_to_view()

    def _draw_center_text(
        self,
        text: str,
        sub_text: str,
        font_scale: float,
        inner_radius: float,
    ) -> None:
        text_color = self._resolved_center_text_color()
        sub_text_color = QColor(text_color)
        sub_text_color.setAlpha(210)

        max_width = max(20.0, inner_radius * 2.0 * 0.9)
        base_size = max(8, min(72, int(round(12 * font_scale))))

        main_item: QGraphicsTextItem | None = None
        sub_item: QGraphicsTextItem | None = None
        main_extents: tuple[float, float] | None = None
        sub_extents: tuple[float, float] | None = None

        if text:
            main_font = self._fit_font(text, base_size, bold=True, max_width=max_width)
            shown, _ = elide_to_width(text, main_font, int(max_width))
            main_item = QGraphicsTextItem(shown)
            main_item.setFont(main_font)
            main_item.setDefaultTextColor(text_color)
            main_extents = _font_extents(main_font)
        if sub_text:
            sub_base = max(8, base_size - 3)
            sub_font = self._fit_font(sub_text, sub_base, bold=False, max_width=max_width)
            shown, _ = elide_to_width(sub_text, sub_font, int(max_width))
            sub_item = QGraphicsTextItem(shown)
            sub_item.setFont(sub_font)
            sub_item.setDefaultTextColor(sub_text_color)
            sub_extents = _font_extents(sub_font)

        if main_item is None and sub_item is None:
            return

        gap = (main_extents[1] + 2.0) if main_extents is not None and sub_item is not None else 0.0
        main_h = main_extents[0] if main_extents is not None else 0.0
        sub_h = sub_extents[0] if sub_extents is not None else 0.0
        total_h = main_h + gap + sub_h

        if main_item is not None and main_extents is not None:
            main_br = main_item.boundingRect()
            main_item.setPos(-main_br.width() / 2.0, -total_h / 2.0 - (main_br.height() - main_h) / 2.0)
            self._scene.addItem(main_item)
            self._center_main_item = main_item
        if sub_item is not None and sub_extents is not None:
            sub_br = sub_item.boundingRect()
            main_bottom = (
                main_item.pos().y() + main_item.boundingRect().height()
                if main_item is not None
                else -total_h / 2.0
            )
            sub_item.setPos(
                -sub_br.width() / 2.0,
                main_bottom + gap - (sub_br.height() - sub_h) / 2.0,
            )
            self._scene.addItem(sub_item)
            self._center_sub_item = sub_item

    @staticmethod
    def _fit_font(text: str, base_size: int, *, bold: bool, max_width: float) -> QFont:
        from sli_ui_toolkit.ui.managers.ui_font import ui_font

        size = base_size
        floor = 6
        while size >= floor:
            font = ui_font(point_size=size, bold=bold)
            if not elide_to_width(text, font, int(max_width))[1]:
                return font
            size -= 1
        return ui_font(point_size=floor, bold=bold)

    def _resolved_center_text_color(self) -> QColor:
        if self._center_text_color is not None:
            return QColor(self._center_text_color)
        color = resolve_optional_token(self, "dialog.text")
        if color is not None and color.isValid():
            return QColor(color)
        luminance = 0.2126 * self._bg_color.red() + 0.7152 * self._bg_color.green() + 0.0722 * self._bg_color.blue()
        return QColor("#111111") if luminance > 170 else QColor("#ffffff")

    def _update_center_text_color(self) -> None:
        color = self._resolved_center_text_color()
        if self._center_main_item is not None:
            self._center_main_item.setDefaultTextColor(color)
        if self._center_sub_item is not None:
            sub_color = QColor(color)
            sub_color.setAlpha(210)
            self._center_sub_item.setDefaultTextColor(sub_color)

    @property
    def scene(self) -> QGraphicsScene:
        return self._scene

    @property
    def view(self) -> QGraphicsView:
        return self._view
