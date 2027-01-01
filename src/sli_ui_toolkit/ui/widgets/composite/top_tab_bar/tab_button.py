"""Owner-managed tab button + painter content for TopTabBar."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import paint_font
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.buttons import Button
from sli_ui_toolkit.ui.widgets.buttons.content import Content, _text_color
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import (
    crisp_stroke_rect,
    rounded_rect_path,
)
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import resolve_optional_token
from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState
from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.constants import (
    DEFAULT_TAB_RADIUS,
    INDICATOR_H,
    TAB_CLOSE_MARGIN,
    TAB_H_PAD,
    TAB_MIN_WIDTH,
)
from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.variant import register_top_tab_variant
from sli_ui_toolkit.ui.widgets.style_bridge import read_widget_style
from sli_ui_toolkit.ui.widgets.text.elide import elide_to_width
from sli_ui_toolkit.ui.widgets.text.plain import paint_plain_block

if TYPE_CHECKING:
    from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.style import TabStyle

register_top_tab_variant()



class TopTabContent(Content):
    """Centered label; folder outline or accent underline when selected.
    ``close_zone`` reserves space at the right edge for an embedded close
    button (the adaptive-tab slot contract)."""

    def __init__(
        self, text: str, *, show_indicator: bool = True, close_zone: int = 0,
        flat: bool = False, style: "TabStyle | None" = None,
    ) -> None:
        self.text = text
        self.show_indicator = show_indicator
        self.close_zone = max(0, int(close_zone))
        self.flat = bool(flat)
        self.style = style

    def draw(self, ctx, tm: ThemeManager) -> None:
        widget = ctx.widget
        p = ctx.painter
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        style = read_widget_style(widget)
        selected = widget.isChecked()
        font = paint_font(widget)
        p.setFont(font)

        if self.flat:
            # Flat buttons: a plate for the selected tab, nothing for the rest - the host's "buttons, not tabs" look.
            # No folder outline, no accent underline, no join cover.
            if selected:
                token = getattr(self.style, "selected_token", "accent")
                colour = resolve_optional_token(widget, token)
                if colour is not None and colour.isValid():
                    radius = 0
                    radii = getattr(widget, "_corner_radii_px", None)
                    if isinstance(radii, tuple) and radii:
                        radius = int(radii[0])
                    rect = QRectF(widget.rect())
                    if rect.width() > 0 and rect.height() > 0:
                        r = float(radius)
                        path = rounded_rect_path(rect, (r, r, r, r))
                        p.setPen(Qt.PenStyle.NoPen)
                        p.setBrush(QColor(colour))
                        p.drawPath(path)
                    p.setBrush(Qt.BrushStyle.NoBrush)
        elif selected and not self.show_indicator:
            self._draw_folder_outline(ctx, tm)

        if selected:
            accent = resolve_optional_token(widget, "accent")
            if accent is not None and accent.isValid():
                p.setPen(QColor(accent))
            else:
                p.setPen(_text_color(ctx, tm))
        else:
            p.setPen(style.foreground_color or _text_color(ctx, tm))

        text_rect = QRect(0, 0, widget.width(), widget.height())
        if self.show_indicator and selected and not self.flat:
            text_rect = text_rect.adjusted(0, 0, 0, -INDICATOR_H)
        if self.close_zone:
            text_rect = text_rect.adjusted(0, 0, -self.close_zone, 0)
        # Button width already includes TAB_H_PAD; do not subtract it again
        # or long labels (e.g. "Ручной ввод CLI") get falsely elided.
        text, _ = elide_to_width(
            self.text,
            font,
            max(0, text_rect.width() - 4),
            Qt.TextElideMode.ElideRight,
        )
        paint_plain_block(
            p, text_rect, font, text, Qt.AlignmentFlag.AlignCenter, wrap=False
        )

        if self.show_indicator and selected and not self.flat:
            accent = resolve_optional_token(widget, "accent")
            if accent is None or not accent.isValid():
                return
            p.fillRect(
                QRect(0, widget.height() - INDICATOR_H, widget.width(), INDICATOR_H),
                QColor(accent),
            )

    def _draw_folder_outline(self, ctx, tm: ThemeManager) -> None:
        widget = ctx.widget
        border = resolve_optional_token(widget, "separator.color")
        if border is None or not border.isValid():
            return
        p = ctx.painter
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        radii = getattr(widget, "_corner_radii_px", None)
        if isinstance(radii, tuple) and len(radii) >= 2:
            radius = float(radii[0])
        else:
            try:
                radius = float(
                    getattr(widget, "_corner_radius_px", DEFAULT_TAB_RADIUS)
                    or DEFAULT_TAB_RADIUS
                )
            except Exception:
                radius = float(DEFAULT_TAB_RADIUS)
        rect = crisp_stroke_rect(QRectF(0.0, 0.0, widget.width(), widget.height()), 1.0)
        path = QPainterPath()
        path.moveTo(rect.left(), rect.bottom())
        path.lineTo(rect.left(), rect.top() + radius)
        path.arcTo(rect.left(), rect.top(), 2 * radius, 2 * radius, 180.0, -90.0)
        path.lineTo(rect.right() - radius, rect.top())
        path.arcTo(
            rect.right() - 2 * radius,
            rect.top(),
            2 * radius,
            2 * radius,
            90.0,
            -90.0,
        )
        path.lineTo(rect.right(), rect.bottom())
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(border), 1.0))
        p.drawPath(path)


class TopTabButton(Button):
    """Owner-managed selection (same contract as sidebar nav row buttons).

    With ``close_zone > 0`` the tab embeds a close button at its right edge
    (adaptive-tab close-slot mechanics): the text reserves the zone, the
    button is a child positioned on resize, and hovering it keeps the tab
    itself hovered (the hover coordinator only sees the child).
    """

    def __init__(self, *args, close_zone: int = 0, flat: bool = False, style=None, **kwargs) -> None:
        kwargs["toggle"] = False
        self._flat = bool(flat)
        self._style = style
        super().__init__(*args, **kwargs)
        self._close_zone = max(0, int(close_zone))
        self._close_button: QWidget | None = None
        # One tab stop per tab: the bar handles the movement keys and Button
        # handles Enter/Space; its FocusLayer paints the keyboard-only ring.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._show_indicator = True

    def isChecked(self) -> bool:
        return ButtonState.CHECKED in self._controller.states("_main")

    def set_selected(self, selected: bool) -> None:
        self._controller.set_state("_main", ButtonState.CHECKED, bool(selected))
        self._sync_region_aliases()
        self.update()

    def set_show_indicator(self, show: bool) -> None:
        self._show_indicator = bool(show)
        self.update()

    def attach_close_button(self, button: QWidget) -> None:
        """Embed the close button inside the tab, right-aligned."""
        self._close_button = button
        button.setParent(self)
        button.show()
        self._layout_close_button()

    def _layout_close_button(self) -> None:
        if self._close_button is None:
            return
        size = self._close_button.size()
        x = max(0, self.width() - size.width() - TAB_CLOSE_MARGIN)
        y = max(0, (self.height() - size.height()) // 2)
        self._close_button.setGeometry(x, y, size.width(), size.height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._layout_close_button()

    def _is_hovered(self) -> bool:
        return ButtonState.HOVERED in self.region_states("_main")

    def _sync_close_hover(self, was_hovered: bool) -> None:
        if self._close_button is None:
            return
        if self._is_hovered() != was_hovered:
            self._close_button.update()

    def setHoverActive(self, active: bool) -> None:
        was_hovered = self._is_hovered()
        super().setHoverActive(active)
        self._sync_close_hover(was_hovered)

    def enterEvent(self, event) -> None:  # noqa: N802
        was_hovered = self._is_hovered()
        super().enterEvent(event)
        self._sync_close_hover(was_hovered)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        was_hovered = self._is_hovered()
        super().mouseMoveEvent(event)
        self._sync_close_hover(was_hovered)

    def _build_content(self):
        return TopTabContent(
            self._text,
            show_indicator=self._show_indicator,
            close_zone=self._close_zone,
            flat=self._flat,
            style=self._style,
        )

    def _build_region_content(self, region):
        return TopTabContent(
            self._text,
            show_indicator=self._show_indicator,
            close_zone=self._close_zone,
            flat=self._flat,
            style=self._style,
        )

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(paint_font(self))
        text_w = fm.horizontalAdvance(self._text or "")
        # +2 absorbs hinting differences between advance and elidedText.
        width = max(TAB_MIN_WIDTH, text_w + 2 * TAB_H_PAD + 2)
        height = self.minimumHeight() or 32
        return QSize(width + self._close_zone, height)

    def navigation_caret_command(self, key: int) -> bool:
        parent = self.parentWidget()
        while parent is not None:
            handler = getattr(parent, "_tab_button_caret", None)
            if callable(handler):
                return bool(handler(self, key))
            parent = parent.parentWidget()
        return False


from sli_ui_toolkit.ui.managers.navigation_model import (  # noqa: E402
    ControlCapability as _ControlCapability,
    declare_control_capabilities as _declare_control_capabilities,
)

_declare_control_capabilities(
    TopTabButton,
    capabilities={
        _ControlCapability.SELECTION_CURSOR,
        _ControlCapability.ACTIVATION,
    },
)
