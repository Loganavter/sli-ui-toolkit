"""Row widget + painting for ``SimpleOptionsFlyout`` -- split out of the
single-file ``simple_options_flyout.py`` to keep the facade thin, mirroring
``base_flyout/``'s split-by-concern shape.

The row used to wrap a child ``Text`` in a ``QHBoxLayout`` just to show one
label. Since 2026-12-15 the label is painted by the row itself, through the
same ``Button`` painter pipeline that already draws the row background and
current indicator: a widget-scoped layer inks the text with ``ui_font`` /
``resolve_token`` / ``elide_to_width``. No child ``Text`` (or layout) is
allocated — the affordance is ink on the row, not another QWidget stop.
``self.label`` stays as a light, non-widget snapshot so host/test code that
reads ``row.label.text()`` / ``.font()`` / ``.sizeHint()`` keeps working.
"""

from __future__ import annotations

from typing import cast

# token-family: list_item — this row paints the list_item background/indicator
# and borrows the dialog text token for its painted label (one accepted borrow).
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QBrush, QFont, QGuiApplication, QPainter, QPalette, QPen
from PySide6.QtWidgets import QHBoxLayout, QWidget

from sli_ui_toolkit.ui.managers.ui_font import ui_font
from sli_ui_toolkit.ui.managers.ui_metrics import connect_weak_slot, AXIS_FONT, AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_FONT, AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.buttons import Button
from sli_ui_toolkit.ui.widgets.buttons.context import DrawContext
from sli_ui_toolkit.ui.widgets.buttons.layers import RippleLayer
from sli_ui_toolkit.ui.widgets.buttons.layers._base import Layer
from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState
from sli_ui_toolkit.ui.widgets.helpers import resolve_token
from sli_ui_toolkit.ui.widgets.text.elide import elide_to_width
from sli_ui_toolkit.ui.widgets.text.plain import line_height, measured_text_width, paint_plain_block

__all__ = [
    "_design_font",
    "_RowBackgroundLayer",
    "_RowLabelLayer",
    "_CurrentIndicatorLayer",
    "_SimpleRow",
]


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
        p.setBrush(QBrush(resolve_token(widget, key)))
        radius = scaled_px(5)
        p.drawRoundedRect(rect, radius, radius)


class _CurrentIndicatorLayer(Layer):
    """Левый accent-индикатор для current row."""

    def applies(self, ctx) -> bool:
        return bool(getattr(ctx.widget, "is_current", False))

    def draw(self, ctx, tm: ThemeManager) -> None:
        rect = ctx.rect.toRect()
        pen = QPen(resolve_token(ctx.widget, "accent"))
        pen.setWidth(scaled_px(3))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p = ctx.painter
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(pen)
        x = rect.left() + pen.width()
        p.drawLine(x, rect.top() + scaled_px(7), x, rect.bottom() - scaled_px(7))


class _RowLabelLayer(Layer):
    """Paint the row's label in the owner's painter pipeline (widget scope).

    The old child ``Text`` resolved its font through ``ui_font`` and its
    colour through the ``dialog.text`` token; the layer does the same at paint
    time, so a live theme / scale / font change needs no child to re-style.
    Widget scope guarantees the ink lands after the background, ripple and
    current indicator region layers.
    """

    scope = "widget"

    def applies(self, ctx: DrawContext) -> bool:
        return bool(getattr(ctx.widget, "_text", ""))

    def draw(self, ctx: DrawContext, tm: ThemeManager) -> None:
        row = cast("_SimpleRow", ctx.widget)
        rect = ctx.rect.toRect().adjusted(row._row_pad(), 0, -row._row_pad(), 0)
        font = row._label_font()
        painter = ctx.painter
        painter.setFont(font)
        if row.isEnabled():
            color = resolve_token(row, "dialog.text")
        else:
            color = row.palette().color(
                QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText
            )
        painter.setPen(color)
        shown, _ = elide_to_width(row._text, font, max(0, rect.width()))
        paint_plain_block(
            painter,
            rect,
            font,
            shown,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            wrap=False,
        )


class _PaintedLabel:
    """Non-widget snapshot of a painted row label.

    A compatibility surface, not a ``QWidget``: the row owns the painting, so
    there is no child to find, focus or lay out. These read/write the same
    state the painter uses, keeping ``row.label.text()`` / ``.font()`` /
    ``.sizeHint()`` / ``.setText()`` callers alive without reintroducing the
    child ``Text`` the refactor removed.
    """

    __slots__ = ("_row",)

    def __init__(self, row: "_SimpleRow") -> None:
        self._row = row

    def text(self) -> str:
        return self._row._text

    def setText(self, text: str) -> None:  # noqa: N802 - Qt spelling kept
        self._row._set_text(text)

    def font(self) -> QFont:
        return self._row._label_font()

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt spelling kept
        font = self._row._label_font()
        return QSize(measured_text_width(font, self._row._text), line_height(font))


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
            layers=[
                _RowBackgroundLayer(),
                RippleLayer(),
                _CurrentIndicatorLayer(),
                _RowLabelLayer(),
            ],
            parent=parent,
        )
        self.index = index
        self._text = text
        self.is_current = is_current
        self._item_height = item_height
        # item_font is design-space: resolve the scaled label font here and
        # again on every UiScale change (_apply_scale), so the row's text
        # follows live interface-scale changes instead of staying at the
        # size captured when the row was built.
        self._design_font = item_font
        # Keep the (empty) design-px pad layout: hosts/tests read its live
        # contentsMargins, and _apply_row_metrics re-derives them on scale.
        # No child widget is added — the label itself is painted by the layer.
        self._pad_layout = QHBoxLayout(self)
        self._apply_row_metrics()
        # Compatibility snapshot; no child Text widget is created.
        self.label = _PaintedLabel(self)
        try:
            connect_weak_slot(self.theme_manager.theme_changed, self, "_apply_label_style")
        except Exception:
            pass
        self._apply_label_style()
        self.clicked.connect(lambda: self.rowClicked.emit(self.index))
        connect_ui_metrics(
            self, self._apply_scale, axes=frozenset({AXIS_FONT, AXIS_SCALE})
        )

    @property
    def text(self) -> str:
        """The row label (painted by :class:`_RowLabelLayer`)."""
        return self._text

    @text.setter
    def text(self, value: str) -> None:
        self._set_text(value)

    def setText(self, value: str) -> None:  # noqa: N802 - Qt spelling kept
        self._set_text(str(value))

    def sizeHint(self) -> QSize:
        # Design item height, scaled exactly once — same value Button's own
        # setFixedHeight(scaled_px(item_height)) applies, so the flyout's
        # container sizing matches the row widgets at any UiScale factor.
        label_w = self.label.sizeHint().width()
        pad = self._row_pad()
        return QSize(max(1, label_w + 2 * pad), scaled_px(self._item_height))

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

    def _set_text(self, text: str) -> None:
        """Change the painted label and re-fit in the same call."""
        self._text = str(text)
        self.updateGeometry()
        self.update()

    def _label_font(self) -> QFont:
        """Scale-resolved font the painter and the size hints agree on."""
        return ui_font(
            pixel_size=_design_pixel_size(self._design_font),
            bold=bool(self._design_font.bold()),
            italic=bool(self._design_font.italic()),
            underline=bool(self._design_font.underline()),
            strike_out=bool(self._design_font.strikeOut()),
        )

    def _row_pad(self) -> int:
        """Design-px horizontal inset for the label (accent indicator sits in it)."""
        return scaled_px(8)

    def _apply_row_metrics(self) -> None:
        """Re-derive the row's design-px horizontal pad at the live factor."""
        self._pad_layout.setContentsMargins(self._row_pad(), 0, self._row_pad(), 0)

    def _apply_label_style(self):
        # Colour resolves live from the ``dialog.text`` token in the paint
        # path, so a theme flip needs only a repaint — there is no child Text
        # to re-style here. The class property remains for host selectors.
        self.setProperty("class", "option-label")
        self.update()

    def _apply_scale(self, *_args: object) -> None:
        # The design font is re-resolved through ui_font() at paint/metrics
        # time; a scale change only needs to invalidate the row's cached
        # geometry and repaint so both the label ink and sizeHint follow it.
        self._apply_row_metrics()
        self.updateGeometry()
        self.update()
