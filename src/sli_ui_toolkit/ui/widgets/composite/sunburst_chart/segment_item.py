from __future__ import annotations

import math

import shiboken6
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFontMetricsF, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsPathItem, QGraphicsTextItem

from sli_ui_toolkit.ui.managers.ui_font import ui_font
from sli_ui_toolkit.ui.managers.ui_scale import UiScale
from sli_ui_toolkit.ui.widgets.composite.sunburst_chart.models import SunburstSegmentData

_FULL_CIRCLE_EPS = 0.01


def _contrast_text_color(color: QColor) -> QColor:
    luminance = 0.2126 * color.red() + 0.7152 * color.green() + 0.0722 * color.blue()
    return QColor("#111111") if luminance > 170 else QColor("#ffffff")


def _blend(first: QColor, second: QColor, first_weight: float) -> QColor:
    weight = max(0.0, min(1.0, first_weight))
    other = 1.0 - weight
    return QColor(
        int(first.red() * weight + second.red() * other),
        int(first.green() * weight + second.green() * other),
        int(first.blue() * weight + second.blue() * other),
    )


def is_valid_segment(data: SunburstSegmentData) -> bool:
    """Whether *data* describes a drawable ring slice.

    Sweeps of zero or less, non-finite angles, negative radii and an inner
    radius at or beyond the outer radius cannot form a path and are skipped
    by the widget instead of painting a degenerate wedge.
    """
    try:
        start = float(data.start_angle)
        end = float(data.end_angle)
        inner = float(data.inner_radius)
        outer = float(data.outer_radius)
    except (TypeError, ValueError):
        return False
    if not all(math.isfinite(v) for v in (start, end, inner, outer)):
        return False
    if inner < 0.0 or outer <= inner or end - start <= 0.0:
        return False
    return True


class SegmentSignals(QObject):
    clicked = Signal(str, int)
    hover_enter = Signal(object, QPointF)
    hover_move = Signal(object, QPointF)
    hover_leave = Signal()


class SunburstSegmentItem(QGraphicsPathItem):
    """One painted ring slice.

    ``is_clickable``/``is_disabled`` control interaction, ``tooltip`` and
    ``value_text`` feed the graphics item's tooltip, and the hover signals
    always carry the whole :class:`SunburstSegmentData` so hosts can read
    those fields without changing the legacy signal signatures.
    """

    SCENE_SCALE = 400.0

    def __init__(
        self,
        data: SunburstSegmentData,
        signals: SegmentSignals,
        *,
        gap_color: QColor | None = None,
        hover_tint: QColor | None = None,
        disabled_bg: QColor | None = None,
    ):
        super().__init__()
        self._segment_data = data
        self.signals = signals
        self._gap_color = QColor(gap_color) if gap_color is not None else None
        self._hover_tint = QColor(hover_tint) if hover_tint is not None else None
        self._disabled_bg = QColor(disabled_bg) if disabled_bg is not None else None
        self._hovered = False
        #: Strong Python reference: QGraphicsTextItem created with a parent is
        #: owned on the C++ side, but without this wrapper the local was
        #: collected and the label disappeared on the next scene rebuild.
        self._label_item: QGraphicsTextItem | None = None

        self.setAcceptHoverEvents(True)
        self.setFlag(QGraphicsPathItem.GraphicsItemFlag.ItemIsSelectable, False)
        self._update_path()
        self._setup_appearance()

        self._sync_tooltip()
        if data.label and data.font_size > 0:
            self._add_label()

    # -- geometry -----------------------------------------------------------

    def _update_path(self) -> None:
        path = QPainterPath()
        data = self._segment_data
        inner_r = max(0.0, float(data.inner_radius)) * self.SCENE_SCALE
        outer_r = max(0.0, float(data.outer_radius)) * self.SCENE_SCALE
        if outer_r <= inner_r:
            self.setPath(path)
            return

        start_deg = math.degrees(float(data.start_angle))
        sweep_rad = float(data.end_angle) - float(data.start_angle)
        if not math.isfinite(sweep_rad) or sweep_rad <= 0.0:
            self.setPath(path)
            return
        sweep = min(sweep_rad, math.tau)
        sweep_deg = math.degrees(sweep)
        if sweep >= math.tau - _FULL_CIRCLE_EPS:
            sweep_deg = 360.0

        outer_rect = QRectF(-outer_r, -outer_r, outer_r * 2, outer_r * 2)
        inner_rect = QRectF(-inner_r, -inner_r, inner_r * 2, inner_r * 2)
        path.arcMoveTo(outer_rect, start_deg)
        path.arcTo(outer_rect, start_deg, sweep_deg)
        path.arcTo(inner_rect, start_deg + sweep_deg, -sweep_deg)
        path.closeSubpath()
        self.setPath(path)

    # -- appearance ---------------------------------------------------------

    @property
    def _interactive(self) -> bool:
        return bool(self._segment_data.is_clickable) and not bool(
            self._segment_data.is_disabled
        )

    def _display_color(self) -> QColor:
        base = QColor(self._segment_data.color)
        if not base.isValid():
            base = QColor("#808080")
        if self._segment_data.is_disabled:
            mute = self._disabled_bg or QColor("#3c3c3c")
            base = _blend(base, mute, 0.45)
        return base

    def _setup_appearance(self) -> None:
        self.base_color = self._display_color()
        self._hover_color = (
            _blend(self.base_color, self._hover_tint, 0.28)
            if self._hover_tint is not None
            else self.base_color.lighter(120)
        )
        self.setBrush(QBrush(self.base_color))
        sweep_rad = float(self._segment_data.end_angle) - float(
            self._segment_data.start_angle
        )
        if sweep_rad >= math.tau - _FULL_CIRCLE_EPS:
            # A gap pen on a full circle would draw a visible seam; the ring is
            # one continuous path, so let the brush own its edge.
            self.setPen(QPen(Qt.PenStyle.NoPen))
        else:
            gap = self._gap_color or QColor("#1e1e1e")
            width = max(1.0, UiScale.get_instance().factor())
            pen = QPen(gap, width, Qt.PenStyle.SolidLine)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            self.setPen(pen)

    def _sync_tooltip(self) -> None:
        data = self._segment_data
        parts = [part for part in (data.tooltip, data.value_text) if part]
        if not parts and data.label:
            parts.append(data.label)
        self.setToolTip("\n".join(parts))

    def _add_label(self) -> None:
        data = self._segment_data
        font = ui_font(point_size=max(1, int(data.font_size * 1.5)))
        sweep_rad = float(data.end_angle) - float(data.start_angle)
        center_r = (float(data.inner_radius) + float(data.outer_radius)) / 2.0
        arc_width = max(24.0, sweep_rad * center_r * self.SCENE_SCALE)
        radial_width = max(
            24.0,
            (float(data.outer_radius) - float(data.inner_radius)) * self.SCENE_SCALE,
        )
        metrics = QFontMetricsF(font)
        max_width = min(arc_width, radial_width * 2.2)
        text = metrics.elidedText(data.label, Qt.TextElideMode.ElideRight, int(max_width))

        text_item = QGraphicsTextItem(text, self)
        text_item.setFont(font)
        color = _contrast_text_color(self.base_color)
        if data.is_disabled:
            color.setAlpha(180)
        text_item.setDefaultTextColor(color)
        br = text_item.boundingRect()
        text_item.setTransformOriginPoint(br.width() / 2, br.height() / 2)

        mid_angle = (float(data.start_angle) + float(data.end_angle)) / 2.0
        label_x = center_r * math.cos(mid_angle) * self.SCENE_SCALE
        label_y = center_r * math.sin(mid_angle) * self.SCENE_SCALE
        text_item.setPos(label_x - br.width() / 2, -label_y - br.height() / 2)

        rotation_deg = math.degrees(mid_angle)
        if 90 < rotation_deg < 270:
            rotation_deg -= 180
        text_item.setRotation(-rotation_deg)
        text_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        text_item.setAcceptHoverEvents(False)
        self._label_item = text_item

    # -- hover and activation ----------------------------------------------

    def _alive(self) -> bool:
        try:
            return bool(shiboken6.isValid(self))  # type: ignore[attr-defined]  # stubs gap
        except Exception:
            return False

    def hoverEnterEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._segment_data.is_disabled or not self._alive():
            return
        self._hovered = True
        try:
            self.setBrush(QBrush(self._hover_color))
            self.setCursor(
                Qt.CursorShape.PointingHandCursor
                if self._interactive
                else Qt.CursorShape.ArrowCursor
            )
            super().hoverEnterEvent(event)
        except RuntimeError:
            return
        try:
            self.signals.hover_enter.emit(self._segment_data, QPointF(event.scenePos()))
        except RuntimeError:
            pass

    def hoverMoveEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._segment_data.is_disabled or not self._alive():
            return
        try:
            super().hoverMoveEvent(event)
        except RuntimeError:
            return
        try:
            self.signals.hover_move.emit(self._segment_data, QPointF(event.scenePos()))
        except RuntimeError:
            pass

    def hoverLeaveEvent(self, event) -> None:  # noqa: N802 - Qt API
        if not self._hovered:
            return
        self._hovered = False
        # A deleted item is being torn down by a scene rebuild. Do not emit
        # hover_leave from that teardown: hosts commonly re-render on leave,
        # which would rebuild the scene again and recurse forever.
        if not self._alive():
            return
        try:
            self.setBrush(QBrush(self.base_color))
            self.setCursor(Qt.CursorShape.ArrowCursor)
            super().hoverLeaveEvent(event)
        except RuntimeError:
            return
        try:
            self.signals.hover_leave.emit()
        except RuntimeError:
            pass

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if not self._interactive or not self._alive():
            event.ignore()
            return
        event.accept()
        try:
            if event.button() == Qt.MouseButton.LeftButton:
                self.signals.clicked.emit(self._segment_data.node_id, 1)
            elif event.button() == Qt.MouseButton.RightButton:
                self.signals.clicked.emit(self._segment_data.node_id, 3)
        except RuntimeError:
            pass
