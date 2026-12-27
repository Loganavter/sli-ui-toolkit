"""Row widgets and paint layers for context menus."""

from __future__ import annotations

import logging

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFontMetrics, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.core.debug_flags import any_flag
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.ui.managers.ui_font import rebase_family, ui_font
from sli_ui_toolkit.ui.widgets.composite.sidebar_nav_list.rows import (
    _CompositeRowButton,
)
from sli_ui_toolkit.ui.widgets.buttons.layers import RippleLayer
from sli_ui_toolkit.ui.widgets.buttons.layers._base import Layer
from sli_ui_toolkit.ui.widgets.buttons.layers.background import rounded_rect_path
from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState
from sli_ui_toolkit.ui.widgets.composite.context_menu.models import (
    ContextMenuAction,
    _DANGER_COLOR,
    _ROW_H_PADDING,
    _measure_text_width,
    _shortcut_display_text,
)
from sli_ui_toolkit.ui.widgets.helpers.icon_pixmap import normalized_icon_pixmap
from sli_ui_toolkit.ui.widgets.helpers.paint_device import painter_dpr
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    TokenOverrideMixin,
    resolve_token,
)
from sli_ui_toolkit.ui.widgets.text.elide import elide_to_width
from sli_ui_toolkit.ui.widgets.text.plain import paint_plain_block

logger = logging.getLogger(__name__)

# Same stream/prefix as ``menu.py``/``submenu.py``: ``SLI_CTX_MENU_DEBUG``,
# ``[ctx-menu]``. Row-level hover/open transitions are the exact signals a
# "the parent button blinks on submenu close" report needs — the menu-level
# trace sees the close, but not which row repainted highlighted/plain.
_ROW_DEBUG_VARS = ("SLI_CTX_MENU_DEBUG",)


def _row_debug(message: str, *args) -> None:
    """Env-gated row trace line (already ``[ctx-menu]``-prefixed)."""
    if any_flag(*_ROW_DEBUG_VARS):
        logger.debug(message, *args)



class SeparatorRow(QWidget, TokenOverrideMixin):
    _H_INSET = 4
    # Design px — re-resolved at every scale change via ``refresh_metrics``
    # (the menu is cached across a live UiScale change).
    DESIGN_HEIGHT = 9

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.refresh_metrics()

    def refresh_metrics(self) -> None:
        """Re-derive the design-px height at the live scale."""
        self.setFixedHeight(scaled_px(self.DESIGN_HEIGHT))
        self.updateGeometry()

    def paintEvent(self, event):  # noqa: N802 - Qt API
        painter = QPainter(self)
        color = resolve_token(self, "separator.color")
        y = self.height() // 2
        inset = scaled_px(self._H_INSET)
        painter.setPen(QPen(color, 1))
        painter.drawLine(inset, y, self.width() - inset, y)
        painter.end()


class SectionTitleRow(QWidget, TokenOverrideMixin):
    # Design px — re-resolved at every scale change via ``refresh_metrics``.
    DESIGN_HEIGHT = 24
    TITLE_PIXEL_SIZE = 11

    def __init__(self, text: str, parent: QWidget):
        super().__init__(parent)
        self._text = text
        self.refresh_metrics()

    def refresh_metrics(self) -> None:
        """Re-derive the design-px height at the live scale."""
        self.setFixedHeight(scaled_px(self.DESIGN_HEIGHT))
        self.updateGeometry()
        self.update()

    def paintEvent(self, event):  # noqa: N802 - Qt API
        painter = QPainter(self)
        # The section title sits on the menu card, so it reads the menu family's ink.
        painter.setPen(QPen(resolve_token(self, "menu.text")))
        font = ui_font(pixel_size=self.TITLE_PIXEL_SIZE, bold=True)
        painter.setFont(font)
        paint_plain_block(
            painter,
            self.rect().adjusted(scaled_px(12), 0, -scaled_px(12), 0),
            font,
            self._text,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            wrap=False,
        )
        painter.end()

    def sizeHint(self):
        font = ui_font(pixel_size=self.TITLE_PIXEL_SIZE, bold=True)
        fm = QFontMetrics(font)
        return QSize(
            _measure_text_width(fm, self._text) + scaled_px(self.DESIGN_HEIGHT),
            scaled_px(self.DESIGN_HEIGHT),
        )


class _RowBgLayer(Layer):
    INNER_R = 4
    OUTER_R = 5

    def applies(self, ctx) -> bool:
        widget = ctx.widget
        if not widget.isEnabled():
            return False
        states = ctx.effective_states
        return (
            widget._submenu_open
            or getattr(widget, "_pulse", False)
            or widget.isChecked()
            or ButtonState.HOVERED in states
            or ButtonState.PRESSED in states
        )

    def draw(self, ctx, tm: ThemeManager) -> None:
        widget = ctx.widget
        rect = QRectF(ctx.rect.toRect().adjusted(2, 1, -2, -1))
        p = ctx.painter
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        # The menu family owns its own one-step hover plate (`menu.background.hover`, the value these rows used to
        # borrow from `list_item.background.hover`), so a host that restyles menus leaves list rows alone.
        p.setBrush(QBrush(resolve_token(widget, "menu.background.hover")))
        pos = getattr(widget, "position", "middle")
        inner_r = scaled_px(self.INNER_R)
        outer_r = scaled_px(self.OUTER_R)
        if pos == "middle":
            p.drawRoundedRect(rect, inner_r, inner_r)
            return
        tl = outer_r if pos in ("first", "only") else inner_r
        tr = outer_r if pos in ("first", "only") else inner_r
        bl = outer_r if pos in ("last", "only") else inner_r
        br = outer_r if pos in ("last", "only") else inner_r
        p.drawPath(rounded_rect_path(rect, (tl, tr, br, bl)))


class _CurrentIndicatorLayer(Layer):
    """Left accent bar for the current (checked) picker row — matches SimpleOptionsFlyout."""

    def applies(self, ctx) -> bool:
        widget = ctx.widget
        return bool(widget.isEnabled() and widget.isChecked())

    def draw(self, ctx, tm: ThemeManager) -> None:
        rect = ctx.rect.toRect()
        pen = QPen(resolve_token(ctx.widget, "accent"))
        pen.setWidth(scaled_px(3))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p = ctx.painter
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(pen)
        x = rect.left() + pen.width()
        p.drawLine(
            x, rect.top() + scaled_px(7), x, rect.bottom() - scaled_px(7)
        )


class _RowContentLayer(Layer):
    _DISABLED_OPACITY = 0.4
    # Match combobox secondary/hint text: readable but clearly subordinate.
    _SHORTCUT_ALPHA_DARK = 140
    _SHORTCUT_ALPHA_LIGHT = 120

    def draw(self, ctx, tm: ThemeManager) -> None:
        widget = ctx.widget
        p = ctx.painter
        rect = ctx.rect.toRect()
        disabled = not widget.isEnabled()

        if widget._danger and not disabled:
            text_color = _DANGER_COLOR
        elif disabled:
            # The menu family owns its disabled ink; the row chrome (icon, chevron) still fades through the layer
            # opacity, so a disabled row dims as one plate instead of a grey label on full-strength chrome.
            text_color = resolve_token(widget, "menu.text.disabled")
        else:
            text_color = resolve_token(widget, "menu.text")

        x = widget._check_gutter
        if widget._icon_source is not None:
            icon_size = scaled_px(widget.ICON_SIZE)
            icon_rect = QRect(x, (rect.height() - icon_size) // 2, icon_size, icon_size)
            # Rasterize here, with the painter's own ratio: the row is built
            # before it is shown on a screen, so a pixmap cached at construction
            # would carry the application ratio (2.0 on a 125 % Wayland session
            # while the window paints at 1.25) and be resampled by 0.625.
            if disabled:
                p.save()
                p.setOpacity(self._DISABLED_OPACITY)
            p.drawPixmap(
                icon_rect,
                normalized_icon_pixmap(
                    widget._icon_source, icon_size, dpr=painter_dpr(p)
                ),
            )
            if disabled:
                p.restore()
            x += icon_size + scaled_px(8)

        p.setPen(QPen(text_color))
        # The row's font is already scale-resolved (set by the menu's
        # _relayout_widths via ui_font()); paint_font()/rebase() would treat
        # it as design space and multiply the UiScale factor a SECOND time,
        # painting the label ~factor^2 large and pushing it out of the row.
        # rebase_family() is the size-preserving, family-only variant.
        font = rebase_family(widget.font())
        p.setFont(font)
        fm = p.fontMetrics()
        text_y = rect.center().y() + 5
        available = max(0, rect.width() - x - widget._trailing_width - scaled_px(_ROW_H_PADDING))
        if available <= 0:
            display_text = ""
        else:
            display_text, _ = elide_to_width(
                widget._text, font, available, Qt.TextElideMode.ElideRight
            )
        p.drawText(x, text_y, display_text)

        if widget._shortcut_text:
            shortcut_color = QColor(text_color)
            shortcut_color.setAlpha(
                self._SHORTCUT_ALPHA_DARK
                if tm.is_dark()
                else self._SHORTCUT_ALPHA_LIGHT
            )
            p.setPen(QPen(shortcut_color))
            sc_width = fm.horizontalAdvance(widget._shortcut_text)
            p.drawText(
                rect.width() - scaled_px(_ROW_H_PADDING) - sc_width, text_y, widget._shortcut_text
            )
        elif widget._has_children:
            # Painted chevron instead of the "›" glyph: the single-arrow
            # character is very narrow (≈4px at 12pt — half the width of
            # ">"), so it reads as a tiny dot at any UI scale and looked
            # like it never scaled. A polygon scales with scaled_px() and
            # stays visually comparable to the row text.
            cy = rect.center().y()
            sx = rect.width() - scaled_px(16)
            arm = scaled_px(5)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(text_color))
            p.drawPolygon(
                QPolygonF(
                    [
                        QPointF(sx, cy - arm),
                        QPointF(sx + arm, cy),
                        QPointF(sx, cy + arm),
                    ]
                )
            )


class ContextMenuRow(_CompositeRowButton):
    ROW_HEIGHT = 32
    ICON_SIZE = 16
    # Design-px left gutter (below the accent bar / check gutter).
    CHECK_GUTTER = 12

    # Entry this row was built for; attached by content._build_row after
    # construction (menu/submenu read it back via getattr).
    _spec: ContextMenuAction

    # Design-px gutter; the live px is resolved through ``_check_gutter`` at
    # USE time so a menu outliving a scale change does not keep the old
    # gutter (see ``refresh_metrics``).
    _check_gutter_design: int = CHECK_GUTTER

    def __init__(self, action: ContextMenuAction, *, check_gutter: int, parent: QWidget):
        _CompositeRowButton.__init__(
            self,
            text="",
            size=(0, scaled_px(self.ROW_HEIGHT)),
            corner_radius=5,
            toggle=bool(action.checkable),
            layers=[_RowBgLayer(), RippleLayer(), _CurrentIndicatorLayer(), _RowContentLayer()],
            parent=parent,
        )
        self._text = action.text
        self._danger = action.danger
        self._has_children = bool(action.children)
        self._check_gutter_design = int(check_gutter)
        self._icon_source = action.icon
        # The raster is produced at draw time with the painter's own ratio
        # (see _RowContentLayer.draw); a construction-time pixmap would carry
        # the application ratio, which differs under fractional scaling.
        self._icon_pixmap = None
        self._shortcut_text = "" if action.children else _shortcut_display_text(action.shortcut)
        self._trailing_width = 0
        if self._shortcut_text:
            self._trailing_width = self.fontMetrics().horizontalAdvance(self._shortcut_text) + scaled_px(8)
        elif self._has_children:
            self._trailing_width = scaled_px(20)
        self._submenu_open = False
        # Transient attention flash requested through ``pulse()`` (MenuStrip
        # reveal). Painted by ``_RowBgLayer`` exactly like a hover background.
        self._pulse = False
        self._pulse_timer: QTimer | None = None
        self._has_text = bool(self._text)
        self.position = "only"
        self.action_id = action.action_id
        self.setEnabled(action.enabled)
        if action.checkable:
            self.setChecked(bool(action.checked), emit=False)
        if action.tooltip:
            self.setToolTip(action.tooltip)
        self.refresh_metrics()

    @property
    def _check_gutter(self) -> int:
        """Left gutter in live px (design ``_check_gutter_design`` × factor)."""
        return scaled_px(self._check_gutter_design)

    def refresh_metrics(self) -> None:
        """Re-derive every cached chrome metric at the live font/scale.

        The menu (and its rows) is cached across a live UiScale/font change,
        so a construction-time snapshot of the trailing shortcut/arrow width
        or the rasterized icon pixmap would stay at the old size.
        """
        fm = self.fontMetrics()
        if self._shortcut_text:
            self._trailing_width = fm.horizontalAdvance(self._shortcut_text) + scaled_px(8)
        elif self._has_children:
            self._trailing_width = scaled_px(20)
        else:
            self._trailing_width = 0
        self.updateGeometry()

    def sizeHint(self):
        fm = self.fontMetrics()
        text_w = _measure_text_width(fm, self._text)
        icon_w = scaled_px(self.ICON_SIZE) + scaled_px(8) if self._icon_source is not None else 0
        w = (
            self._check_gutter
            + icon_w
            + text_w
            + self._trailing_width
            + scaled_px(_ROW_H_PADDING)
        )
        return QSize(w, scaled_px(self.ROW_HEIGHT))

    def minimumSizeHint(self):
        return self.sizeHint()

    def set_submenu_open(self, is_open: bool) -> None:
        changed = bool(is_open) != self._submenu_open
        self._submenu_open = is_open
        if changed:
            _row_debug(
                "[ctx-menu] row %s submenu-open=%s (repaint)",
                self.action_id,
                bool(is_open),
            )
        self.update()

    def pulse(self, duration_ms: int = 480) -> None:
        """Flash the row's hover background once, then fade back.

        The cue ``MenuStrip.reveal`` leaves on the row it points at; it never
        changes the row's state, so a later click/Enter behaves normally. The
        timer is parented to the row, so a menu closing mid-flash cannot leave
        a callback on a dead widget.
        """
        self._pulse = True
        self.update()
        timer = self._pulse_timer
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._end_pulse)
            self._pulse_timer = timer
        timer.start(max(1, int(duration_ms)))

    def _end_pulse(self) -> None:
        self._pulse = False
        self.update()

    def enterEvent(self, event):  # noqa: N802 - Qt API
        _row_debug("[ctx-menu] row %s hover-enter", self.action_id)
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802 - Qt API
        _row_debug("[ctx-menu] row %s hover-leave", self.action_id)
        super().leaveEvent(event)

    def set_position(self, position: str) -> None:
        if self.position != position:
            self.position = position
            self.update()


# Private aliases kept for callers that still use the old underscore names.
_SeparatorRow = SeparatorRow
_SectionTitleRow = SectionTitleRow
_ContextMenuRow = ContextMenuRow
