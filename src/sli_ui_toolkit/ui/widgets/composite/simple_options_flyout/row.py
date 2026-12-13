"""Row widget + painting for ``SimpleOptionsFlyout`` -- split out of the
single-file ``simple_options_flyout.py`` to keep the facade thin, mirroring
``base_flyout/``'s split-by-concern shape.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QBrush, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QWidget

from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_FONT, AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.buttons import Button
from sli_ui_toolkit.ui.widgets.text.text import Text
from sli_ui_toolkit.ui.widgets.buttons.layers import RippleLayer
from sli_ui_toolkit.ui.widgets.buttons.layers._base import Layer
from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState

__all__ = ["_design_font", "_RowBackgroundLayer", "_CurrentIndicatorLayer", "_SimpleRow"]


def _design_font(source: QFont) -> QFont:
    """Design-space version of a scale-resolved font (divide the factor out).

    ``ui_font()`` already multiplies the factor once, while
    ``SimpleOptionsFlyout`` row fonts are design-space and re-resolved per
    UiScale change — this converts one into the other.
    """
    design = QFont(source)
    factor = UiScale.get_instance().factor()
    if factor <= 0:
        return design
    if design.pixelSize() > 0:
        design.setPixelSize(max(1, round(design.pixelSize() / factor)))
    elif design.pointSizeF() > 0:
        design.setPointSizeF(design.pointSizeF() / factor)
    return design


def _design_pixel_size(font: QFont) -> int | None:
    """The design-space pixel size `Text(pixel_size=...)` takes for a design font.

    Point-sized design fonts convert at the screen DPI (the same conversion
    `set_rich_font` applies); the family stays `None` there so `Text` resolves
    the UI family itself - the rebase the old QLabel path did by hand.
    """
    if font.pixelSize() > 0:
        return font.pixelSize()
    if font.pointSizeF() > 0:
        screen = QGuiApplication.primaryScreen()
        dpi = screen.logicalDotsPerInch() if screen is not None else 96.0
        return max(1, round(font.pointSizeF() * dpi / 72.0))
    return None


class _RowBackgroundLayer(Layer):
    """Inset rounded background, list_item.* tokens, hover/current → hover color."""

    def draw(self, ctx, tm: ThemeManager) -> None:
        widget = ctx.widget
        states = ctx.effective_states
        is_active = (
            widget.is_current
            or ButtonState.HOVERED in states
            or ButtonState.PRESSED in states
        )
        key = "list_item.background.hover" if is_active else "list_item.background.normal"
        rect = ctx.rect.toRect().adjusted(2, 2, -2, -2)
        p = ctx.painter
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(tm.get_color(key)))
        p.drawRoundedRect(rect, 5, 5)


class _CurrentIndicatorLayer(Layer):
    """Левый accent-индикатор для current row."""

    def applies(self, ctx) -> bool:
        return bool(getattr(ctx.widget, "is_current", False))

    def draw(self, ctx, tm: ThemeManager) -> None:
        rect = ctx.rect.toRect()
        pen = QPen(tm.get_color("accent"))
        pen.setWidth(scaled_px(3))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p = ctx.painter
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(pen)
        x = rect.left() + pen.width()
        p.drawLine(x, rect.top() + scaled_px(7), x, rect.bottom() - scaled_px(7))


class _SimpleRow(Button):
    rowClicked = Signal(int)

    def __init__(
        self,
        index: int,
        text: str,
        is_current: bool,
        item_height: int,
        item_font: QFont,
        parent: QWidget | None = None,
    ):
        super().__init__(
            text="",
            size=(0, item_height),
            corner_radius=5,
            layers=[_RowBackgroundLayer(), RippleLayer(), _CurrentIndicatorLayer()],
            parent=parent,
        )
        self.index = index
        self.text = text
        self.is_current = is_current
        self._item_height = item_height
        # item_font is design-space: resolve the scaled label font here and
        # again on every UiScale change (_apply_scale), so the row's text
        # follows live interface-scale changes instead of staying at the
        # size captured when the row was built.
        self._design_font = item_font
        layout = QHBoxLayout(self)
        # Accent indicator draws inside the left pad; keep pad tight to the label.
        self._apply_row_metrics()
        self.label = Text(
            text,
            self,
            pixel_size=_design_pixel_size(item_font),
            bold=item_font.bold(),
            italic=item_font.italic(),
            underline=item_font.underline(),
            strike_out=item_font.strikeOut(),
        )
        self.label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.label)
        try:
            self.theme_manager.theme_changed.connect(self._apply_label_style)
        except Exception:
            pass
        self._apply_label_style()
        self.clicked.connect(lambda: self.rowClicked.emit(self.index))
        connect_ui_metrics(
            self, self._apply_scale, axes=frozenset({AXIS_FONT, AXIS_SCALE})
        )

    def sizeHint(self) -> QSize:
        row_layout = self.layout()
        margins = row_layout.contentsMargins() if row_layout is not None else None
        pad = (
            (margins.left() + margins.right())
            if margins is not None
            else 16
        )
        label_w = self.label.sizeHint().width() if self.label is not None else 0
        # Design item height, scaled exactly once — same value Button's own
        # setFixedHeight(scaled_px(item_height)) applies, so the flyout's
        # container sizing matches the row widgets at any UiScale factor.
        return QSize(max(1, label_w + pad), scaled_px(self._item_height))

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def set_design_font(self, font) -> None:
        """Take a new DESIGN-space font (the flyout's trigger font).

        The label font is the scale-resolved form of this value, so a row built with the process UI font has to
        re-resolve when its flyout adopts another trigger's font — otherwise an already-populated list keeps the
        old size while the field it continues has moved (measured 2026-12-08: 23 px field over 20 px rows).
        """
        from sli_ui_toolkit.ui.managers.ui_font import pin_font_size

        self._design_font = pin_font_size(type(self._design_font)(font))
        self._apply_scale()

    def _apply_label_style(self):
        # `Text` resolves the UI family itself (no family override is ever set here), so a
        # theme change only re-states the row's class property; size/weight come from the
        # design-font overrides `_apply_scale` maintains.
        self.label.setProperty("class", "option-label")

    def _apply_row_metrics(self) -> None:
        """Re-derive the row's design-px horizontal pad at the live factor."""
        layout = self.layout()
        if layout is not None:
            layout.setContentsMargins(scaled_px(8), 0, scaled_px(8), 0)

    def _apply_scale(self, *_args: object) -> None:
        # Re-state the design font as `Text` overrides at the new factor; `Text` resolves
        # UI family + scaled size from them, keeping the row's text (and its sizeHint, via
        # the scaled label) live with the UI scale.
        self.label.setPixelSize(_design_pixel_size(self._design_font))
        self.label.setBold(self._design_font.bold())
        self.label.setItalic(self._design_font.italic())
        self.label.setUnderline(self._design_font.underline())
        self.label.setStrikeOut(self._design_font.strikeOut())
        # The horizontal pad is design px too, and sizeHint reads it: without
        # this re-derive the accent indicator / label inset stays at the
        # construction factor on a live scale change (the flyout is cached).
        self._apply_row_metrics()
        self.updateGeometry()
        self.update()
