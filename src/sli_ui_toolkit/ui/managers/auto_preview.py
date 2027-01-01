"""Auto-preview wiring for anchor→flyout.

One-line replacement for the 5× show_aligned boilerplate in every
ColorSettingsButton / PanelVisibility / a host value flyout anchor:

    bind_auto_preview(btn, flyout, side="above")

The controller is a passive pointer hover hint only: it owns no keys and no
focus authority. Invalid widget focus or pointer leave never drives close/
focus decisions outside the canonical navigation layer/surface policies.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QWidget

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class AutoPreviewConfig:
    """Plain data object for auto-preview hide delay (host-agnostic).

    Hosts inject behaviour via this config or via
    ``sli_ui_toolkit.config.FlyoutTimingConfig`` instead of host fallback
    imports (AGENTS.md: inject via plain data objects / config hooks).
    """

    auto_hide_delay_ms: int | None = None


_SIDE_POINTS = {
    "above": ("top-center", "bottom-center"),
    "below": ("bottom-center", "top-center"),
    "left": ("center-left", "center-right"),
    "right": ("center-right", "center-left"),
}


class _AutoPreviewController(QObject):
    def __init__(
        self,
        anchor: QWidget,
        flyout: QWidget,
        side: str = "below",
        *,
        auto_hide_delay_ms: int | None = None,
        config: AutoPreviewConfig | None = None,
    ):
        super().__init__(anchor)
        self._anchor = anchor
        self._flyout = flyout
        self._side = side
        self._anchor_points = _SIDE_POINTS.get(side, _SIDE_POINTS["below"])
        if auto_hide_delay_ms is not None:
            self._auto_hide_delay_ms: int | None = int(auto_hide_delay_ms)
        elif config is not None and config.auto_hide_delay_ms is not None:
            self._auto_hide_delay_ms = int(config.auto_hide_delay_ms)
        else:
            self._auto_hide_delay_ms = None
        anchor.installEventFilter(self)

    def _has_visible(self) -> bool:
        try:
            if hasattr(self._flyout, "has_visible_actions"):
                return bool(self._flyout.has_visible_actions())
            return True
        except Exception:
            return True

    def _update_state(self):
        try:
            if hasattr(self._flyout, "update_state"):
                self._flyout.update_state()
        except Exception:
            pass

    def _show_preview(self):
        self._update_state()
        if not self._has_visible():
            return
        try:
            show = getattr(self._flyout, "show_aligned", None)
            if not callable(show):
                return
            show(
                self._anchor,
                self._anchor_points[0],
                self._anchor_points[1],
                grab_focus=False,
                animation="none",
            )
            if hasattr(self._flyout, "cancel_auto_hide"):
                self._flyout.cancel_auto_hide()
        except Exception:
            pass

    def _schedule_hide(self):
        try:
            if hasattr(self._flyout, "schedule_auto_hide"):
                if self._auto_hide_delay_ms is not None:
                    delay = self._auto_hide_delay_ms
                else:
                    try:
                        from sli_ui_toolkit.config import get_flyout_timings

                        delay = get_flyout_timings().transient_auto_hide_delay_ms
                    except Exception:
                        logger.warning(
                            "auto_preview: could not resolve hide delay, using 400ms fallback",
                            exc_info=True,
                        )
                        delay = 400
                self._flyout.schedule_auto_hide(delay)
        except Exception:
            logger.warning("auto_preview: schedule_auto_hide failed", exc_info=True)

    def eventFilter(self, obj, event):  # noqa: N802
        if obj is not self._anchor:
            return False
        t = event.type()
        if t == QEvent.Type.Enter:
            try:
                self._show_preview()
            except Exception:
                pass
        elif t == QEvent.Type.Leave:
            self._schedule_hide()
        return False


def bind_auto_preview(
    anchor: QWidget,
    flyout: QWidget,
    side: str = "below",
    *,
    auto_hide_delay_ms: int | None = None,
    config: AutoPreviewConfig | None = None,
) -> _AutoPreviewController:
    """One-line anchor→flyout passive hover-preview wiring.

    Binds side metadata through ``NavigationManager.bind_flyout`` and installs
    the hover-only controller. The canonical flyout layer owns arrows, Enter
    activation and Escape; this controller never moves focus or consumes keys.
    """
    try:
        from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager

        NavigationManager.get_instance().bind_flyout(anchor, flyout, side=side, mode="preview")
    except Exception:
        logger.warning("bind_auto_preview: NavigationManager bind failed", exc_info=True)
    controller = _AutoPreviewController(
        anchor, flyout, side=side, auto_hide_delay_ms=auto_hide_delay_ms, config=config
    )
    try:
        if not hasattr(anchor, "_auto_preview_controllers"):
            anchor._auto_preview_controllers = []  # type: ignore[attr-defined]
        anchor._auto_preview_controllers.append(controller)  # type: ignore[attr-defined]
    except Exception:
        pass
    return controller
