"""Paint layers for ``ComboBox``'s field surface — background/border and the
current-text label. Split out of ``combo_box.py`` to mirror the buttons/
family's own painter/layers convention.

The field is an input control, not a button: its plate, text and border are the
input family's own tokens. The dropdown CARD next door (``_overlay.py``) is a
list surface and keeps its ``list_item`` reads.
"""


from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import paint_font
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.buttons.layers._base import Layer
from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import scaled_radius
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    resolve_optional_token,
    resolve_token,
)
from sli_ui_toolkit.ui.widgets.text.elide import elide_to_width


class _ComboFieldBgLayer(Layer):
    def draw(self, ctx, tm: ThemeManager) -> None:
        widget = ctx.widget
        states = ctx.effective_states
        p = ctx.painter
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # The plate's box is the widget's ONE painted-field rect
        # (``Button.field_rect``), never a local copy of the inset: the popup's
        # placement reads the same box. The border is stroked centred on the
        # edge, so the hairline sits inside the field and the box does not
        # shrink by it — hence only the half-stroke crispness inset here,
        # derived from the same width the pen gets.
        border = float(widget.FIELD_BORDER_WIDTH)
        half = border * 0.5
        rectf = QRectF(widget.field_rect()).adjusted(half, half, -half, -half)
        if ButtonState.DISABLED in states:
            # A disabled field reads disabled through its OWN plate and hairline - never by dimming the value's ink,
            # which is the host's design surface (owner decision 2026-12-04).
            bg_color = resolve_token(widget, "input.background.disabled")
        elif ButtonState.PRESSED in states or widget._expanded:
            # Still the input plate: an open dropdown is the field's own pressed state, not a second surface.
            bg_color = resolve_token(widget, "input.background")
        elif ButtonState.HOVERED in states:
            # No input hover token exists yet, so the field still takes the row plate here (accepted debt in
            # tests/token_ownership_baseline.json); a host that restyles `list_item` moves this hover with it.
            bg_color = resolve_token(widget, "input.background.hover")
        else:
            bg_color = resolve_token(widget, "input.background")
        radius = scaled_radius(widget.field_corner_radius())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(bg_color))
        p.drawRoundedRect(rectf, radius, radius)
        border_token = (
            "input.border.thin.disabled"
            if ButtonState.DISABLED in states
            else "input.border.thin"
        )
        pen_border = QPen(resolve_token(widget, border_token))
        pen_border.setWidthF(border)
        p.setPen(pen_border)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rectf, radius, radius)


class _ComboFieldContentLayer(Layer):
    def draw(self, ctx, tm: ThemeManager) -> None:
        widget = ctx.widget
        current_text = widget.currentText()
        if not current_text:
            return
        is_disabled = ButtonState.DISABLED in ctx.effective_states
        if is_disabled:
            # "Not editable" is the family's disabled-text token, not a fade of the enabled ink.
            disabled = resolve_optional_token(widget, "input.text.disabled")
            if disabled is not None:
                text_color = QColor(disabled)
            else:
                text_color = resolve_token(widget, "input.text")
                text_color.setAlpha(140 if tm.is_dark() else 120)
        else:
            text_color = resolve_token(widget, "input.text")
        field = widget.field_rect()
        font = paint_font(widget)
        # The label's box is the field's ROW box (``ComboBox.field_row_rect``):
        # the popup parks its anchored row in that same box, so the painted
        # value and the row's own text sit on one line at every scale (see
        # helpers.overlay_geometry.field_row_offset — one formula, two
        # consumers).
        row = widget.field_row_rect()
        pad_x = scaled_px(widget.TEXT_HORIZONTAL_PADDING)
        arrow_area = scaled_px(widget.ARROW_AREA)
        text_rect = QRect(
            row.x() + pad_x,
            row.y(),
            max(0, row.width() - pad_x - arrow_area),
            row.height(),
        )
        display_text = current_text
        query = widget._typing_query_text()
        if query and widget._expanded:
            display_text = f"{query} -> {current_text}"
        shown, _elided = elide_to_width(
            display_text, font, text_rect.width(), Qt.TextElideMode.ElideRight
        )
        p = ctx.painter
        p.setFont(font)
        p.setPen(QPen(text_color))
        p.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            shown,
        )
        # The affordance: a chevron at the right edge, the same glyph `ScrollableComboBox` draws. Without it the field
        # reads as a text input - the plain `ComboBox` had no arrow at all (measured against a stock QComboBox, which
        # shows one in a fixed-height plate).
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QPolygon

        # The chevron is part of the field's chrome: it answers the same ink the value does, so a disabled field's
        # affordance is not left at full strength.
        chevron_colour = QColor(text_color)
        if getattr(widget, "chevron_muted", lambda: False)():
            # The value is the user's now (an editable command the combo used to build); the arrow goes pale with it.
            chevron_colour.setAlpha(90 if chevron_colour.lightness() > 128 else 110)
        p.setPen(QPen(chevron_colour, 1.5))
        center_x = field.x() + field.width() - arrow_area // 2
        center_y = field.center().y()
        p.drawPolyline(QPolygon([
            QPoint(center_x - 4, center_y - 1),
            QPoint(center_x, center_y + 2),
            QPoint(center_x + 4, center_y - 1),
        ]))
