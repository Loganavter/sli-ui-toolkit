"""FocusLayer — keyboard focus ring for the painter pipeline.

Widget-scoped layer drawn on top of content: a thin accent rounded outline
around the whole button when it holds *keyboard* focus. The Button records
the focus-grant reason in ``_keyboard_focus`` (focusInEvent), so a mouse
click does not flash the ring while Tab/arrow navigation does.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen

from sli_ui_toolkit.core.debug_flags import any_flag
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import UiScale
from sli_ui_toolkit.ui.widgets.helpers import resolve_token

from ..context import DrawContext
from ._base import Layer

# [focus-ring] trace lines fire on every paint of a focused widget.
# Gated on the opt-in nav flag at call time (off by default even under
# --debug) — host-app ``docs/dev/LOGGING.md`` unique-prefix convention;
# same vars as ``ui.managers.navigation_debug`` (``SLI_NAV_DEBUG``,
# legacy alias ``UI_NAV_DEBUG``).
logger = logging.getLogger(__name__)


def _focus_debug_enabled() -> bool:
    return any_flag("SLI_NAV_DEBUG", "UI_NAV_DEBUG")


def _focus_debug(message: str, *args) -> None:
    if _focus_debug_enabled():
        logger.debug(message, *args)


class FocusLayer(Layer):
    scope = "widget"

    def applies(self, ctx: DrawContext) -> bool:
        widget = ctx.widget
        return bool(getattr(widget, "_keyboard_focus", False)) and widget.hasFocus()

    def _debug_draw(self, ctx: DrawContext) -> None:
        # Log where the ring is actually painted, not just where applies() was true.
        # hasFocus() can flip between applies() and draw() due to focus guard
        # redirects, so log the real focused widget at draw time.
        try:
            from PySide6.QtWidgets import QApplication

            focused = QApplication.focusWidget()
        except Exception:
            focused = None
        widget = ctx.widget
        try:
            rect: QRect | QRectF = ctx.rect
            if hasattr(rect, "toAlignedRect"):
                rect = rect.toAlignedRect()
            global_pos = widget.mapToGlobal(rect.center()) if widget.isVisible() else None
            global_str = f"({global_pos.x()},{global_pos.y()})" if global_pos else "n/a"
            rect_str = f"{rect.x()},{rect.y()} {rect.width()}x{rect.height()}"
        except Exception:
            rect_str = str(getattr(ctx, "rect", "n/a"))
            global_str = "n/a"
        _focus_debug(
            "[focus-ring] draw widget=%s(%s) rect=%s global=%s keyboard_focus=%s hasFocus=%s focused=%s",
            type(widget).__name__,
            getattr(widget, "objectName", lambda: "")() or "",
            rect_str,
            global_str,
            getattr(widget, "_keyboard_focus", None),
            widget.hasFocus(),
            type(focused).__name__ if focused else "None",
        )

    def draw(self, ctx: DrawContext, tm: ThemeManager) -> None:
        # Log where ring is actually drawn (applies() and draw() can diverge
        # due to focus guard redirects between the two calls).
        if _focus_debug_enabled():
            self._debug_draw(ctx)
        factor = UiScale.get_instance().factor()
        radius = max(0, ctx.corner_radius)
        # ctx.corner_radius is already scale-resolved (scaled_px); the
        # painter scales arc_radius by the factor exactly once — divide it
        # back out so the ring wraps the painted corner circle at every
        # interface scale (same convention as UnderlineLayer).
        design_radius = radius / factor if factor > 0 else radius

        rect: QRect | QRectF = ctx.rect
        if hasattr(rect, "toAlignedRect"):
            rect = rect.toAlignedRect()

        thickness = max(1.0, 2.0 * factor)
        inset = thickness * 0.5
        ring = QRectF(rect).adjusted(inset, inset, -inset, -inset)
        if ring.width() <= 0 or ring.height() <= 0:
            return

        path = QPainterPath()
        path.addRoundedRect(ring, design_radius, design_radius)

        color = resolve_token(ctx.widget, "accent")
        color.setAlpha(220)

        painter = ctx.painter
        painter.save()
        try:
            painter.setRenderHint(painter.RenderHint.Antialiasing, True)
            pen = QPen(color)
            pen.setWidthF(thickness)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
        finally:
            painter.restore()
