"""Pane chrome painting for TopTabHost.

No ``QWidget.setMask`` and no translucent page stack: those leave unpainted
corner pixels that pick up neighbouring framebuffer garbage (preview, etc.)
when switching tabs under CSD/composited windows.
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import (
    crisp_stroke_rect,
    rounded_rect_path,
)
from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.constants import PANE_BORDER_WIDTH
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import resolve_optional_token


def clear_stack_content_clip(stack: QWidget) -> None:
    """Ensure no residual mask from older builds."""
    stack.clearMask()


def selected_tab_cover_rect(
    *,
    host: QWidget,
    pane: QWidget,
    tab_bar,
    current_index: int,
    content_inset: int,
) -> QRect | None:
    """Map selected tab button into pane coords via the common host ancestor.

    ``QWidget.mapTo(target)`` requires ``target`` to be an *ancestor*; the tab
    button and pane are siblings under the host, so we map through ``host``.
    """
    if current_index < 0 or current_index >= tab_bar.count():
        return None
    button = tab_bar._tabs[current_index].button
    if button.window() is not pane.window():
        return None
    top_left = pane.mapFrom(host, button.mapTo(host, button.rect().topLeft()))
    return QRect(
        top_left.x() + 1,
        0,
        max(0, button.width() - 2),
        max(2, content_inset),
    )


def _surface_color(tm: ThemeManager, widget: QWidget | None = None) -> QColor:
    for key in ("surface.background", "Window", "window"):
        color = resolve_optional_token(widget, key)
        if color is not None and color.isValid():
            return QColor(color)
    return QColor(240, 240, 240)


def _pane_fill_color(tm: ThemeManager, widget: QWidget | None = None) -> QColor | None:
    color = resolve_optional_token(widget, "surface.background")
    if color is not None and color.isValid():
        return QColor(color)
    window = resolve_optional_token(widget, "Window")
    return QColor(window) if window is not None else None


def pane_fill_colour(fill_token: str | None, widget: QWidget | None = None) -> QColor | None:
    """The fill colour ``paint_pane_chrome`` uses for *fill_token*."""
    if fill_token is None:
        return None
    tm = ThemeManager.get_instance()
    colour = resolve_optional_token(widget, fill_token)
    if colour is not None and colour.isValid():
        return QColor(colour)
    fallback = _pane_fill_color(tm, widget)
    return QColor(fallback) if fallback is not None else QColor(0, 0, 0)


def paint_pane_chrome(
    pane: QWidget,
    *,
    pane_radii: tuple[int, int, int, int],
    selected_cover: QRect | None,
    fill_token: str | None = "surface.background",
    border: bool = True,
) -> None:
    """Draw the pane's fill/stroke (and optional top join cover).

    ``fill_token=None`` paints NO surface: a host whose page already paints its own body needs the pane transparent,
    or every gap inside the tabs shows the pane's colour instead of the page's - measured on a migrated page where the
    stock build (page QSS on every widget) was uniform `#16191d` and the toolkit pane showed `#1f232a` underneath.
    """
    tm = ThemeManager.get_instance()
    bg = pane_fill_colour(fill_token, widget=pane)
    border_colour = resolve_optional_token(pane, "separator.color") if border else None

    painter = QPainter(pane)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    if fill_token is not None:
        # Opaque clear of the full rectangular pane first - kills neighbour garbage in the corner pixels outside the
        # rounded fill. Skipped when the host asked for no surface: the page behind must show through everywhere.
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_surface_color(tm, pane))
        painter.drawRect(QRectF(pane.rect()))

    if bg is None and border_colour is None:
        painter.end()
        return

    stroke_rect = crisp_stroke_rect(QRectF(pane.rect()), 1.0)
    stroke_path = rounded_rect_path(stroke_rect, pane_radii)

    if bg is not None:
        inset = PANE_BORDER_WIDTH
        fill_rect = stroke_rect.adjusted(inset, inset, -inset, -inset)
        tl, tr, br, bl = pane_radii
        inset_i = round(inset)
        fill_radii = (
            max(0, tl - inset_i),
            max(0, tr - inset_i),
            max(0, br - inset_i),
            max(0, bl - inset_i),
        )
        fill_path = rounded_rect_path(fill_rect, fill_radii)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawPath(fill_path)

    if border_colour is not None:
        pen = QPen(QColor(border_colour), PANE_BORDER_WIDTH)
        pen.setCosmetic(True)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(pen)
        painter.drawPath(stroke_path)

    if bg is not None and selected_cover is not None and selected_cover.width() > 0:
        painter.fillRect(selected_cover, bg)
    painter.end()


def apply_stack_fill(stack: QWidget) -> None:
    """Keep the page stack opaque with the pane fill colour."""
    tm = ThemeManager.get_instance()
    bg = _pane_fill_color(tm, stack)
    stack.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
    stack.setAutoFillBackground(True)
    if bg is None:
        return
    palette = stack.palette()
    palette.setColor(stack.backgroundRole(), bg)
    stack.setPalette(palette)
