"""FocusLayer — keyboard focus ring for the painter pipeline.

Widget-scoped layer drawn on top of content: a thin accent rounded outline
around the whole button when it holds *keyboard* focus. The Button records
the focus-grant reason in ``_keyboard_focus`` (focusInEvent), so a mouse
click does not flash the ring while Tab/arrow navigation does.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QRect, QRectF

from sli_ui_toolkit.core.debug_flags import any_flag
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.atomic.focus_ring import paint_focus_ring_rect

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
        # ctx.corner_radius is already resolved at the paint boundary
        # (scaled_px); use it directly so the ring wraps the painted corner.
        radius = max(0.0, float(ctx.corner_radius))

        rect: QRect | QRectF = ctx.rect
        if hasattr(rect, "toAlignedRect"):
            rect = rect.toAlignedRect()

        paint_focus_ring_rect(
            ctx.widget,
            ctx.painter,
            rect,
            corner_radius=radius,
            theme_manager=tm,
        )
