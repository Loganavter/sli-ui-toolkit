"""Button input event handlers — mixin.

Содержит обработчики mouse/key/wheel/focus/enter/leave + setHoverActive /
hoverHitTest (контракт HoverCoordinator) + setEnabled.

Опирается на инстансные атрибуты Button: _states, _flyout_open, _hovered,
_pressed, _has_*, _ripple, _defer_click_ms, и на capabilities (LongPress/Menu/...)
через get_capability. Wheel-события диспатчатся duck-typed любой capability,
у которой есть handle_wheel_event — так app-level capabilities (см.
attach_capability) получают wheel-события без хардкода конкретного типа.
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from sli_ui_toolkit.core.debug_flags import any_flag

# [button-focus] trace lines fire on every button focus change. Gated on
# the opt-in nav flag at call time (off by default even under the host's
# --debug) — host-app ``docs/dev/LOGGING.md`` unique-prefix convention;
# same vars as ``ui.managers.navigation_debug`` (``SLI_NAV_DEBUG``,
# legacy alias ``UI_NAV_DEBUG``).
logger = logging.getLogger(__name__)


def _button_focus_debug_enabled() -> bool:
    return any_flag("SLI_NAV_DEBUG", "UI_NAV_DEBUG")


def _button_focus_debug(message: str, *args) -> None:
    # A diagnostic must never be able to break INPUT. This runs inside `focusInEvent`/`focusOutEvent`, i.e. on the
    # stack of every press that moves focus; a read of the environment there is enough to surface an unrelated
    # RecursionError as `SystemError: ... returned a result with an exception set`, which aborted the press and left a
    # flyout unable to close (measured 2026-12-07).
    try:
        if _button_focus_debug_enabled():
            logger.debug(message, *args)
    except Exception:
        pass

import shiboken6 as sip
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QWidget

from .capabilities import LongPressCapability
from .state import ButtonState


class _ButtonEvents:
    """Mixin: input event handlers + click signal flow."""

    # Declared here only so mypy can resolve them across the mixin split —
    # the real assignments/definitions live in Button.__init__ (button.py),
    # the sibling _ButtonStyleApi mixin (style_api.py), or QWidget itself.
    # Plain annotations only (no `= value`) so nothing is created at import
    # time — Button's own MRO still supplies the real objects at runtime.
    _controller: Any
    _regions: list
    _ripple: Any
    _capability_map: dict
    _defer_click_ms: int | None
    _hovered_region: str | None
    _pressed_region: str | None
    _flyout_open: bool
    _has_toggle: bool
    # Read-only here; assigned in Button.__init__ (the mixin split hides it).
    _auto_exclusive: bool
    _auto_repeat: bool
    _auto_repeat_delay: int
    _auto_repeat_interval: int
    _auto_repeat_holding: bool
    _auto_repeat_region: str | None
    _auto_repeat_timer: QTimer
    hover_host: Any
    hover_hosts: Any
    get_capability: Callable[..., Any]
    setRegionChecked: Callable[..., None]
    _sync_region_aliases: Callable[[], None]
    _recompute_region_rects: Callable[[], bool]
    _dispatch_region_behavior: Callable[..., None]
    _resolve_ripple_colors: Callable[..., Any]
    region_ripple: Callable[[str], Any]
    regionClicked: Signal
    toggled: Signal
    shortClicked: Signal
    rightClicked: Signal
    released: Signal
    clicked: Signal
    pressed: Signal
    middleClicked: Signal
    regionPressed: Signal
    regionReleased: Signal
    regionToggled: Signal
    shouldHandleWheelEvent: Callable[..., bool]
    update: Callable[[], None]
    isEnabled: Callable[[], bool]
    rect: Callable[[], Any]
    mapFromGlobal: Callable[..., Any]

    # -------- hover (with HoverCoordinator contract) --------

    def enterEvent(self, event):
        if not self._flyout_open:
            # enterEvent alone used to only flip a boolean; without seeding
            # the region from the cursor, the first paint could miss HOVERED
            # until the next mouseMove.
            pos = event.position() if hasattr(event, "position") else None
            if pos is not None:
                self._update_hover_region(pos)
            else:
                self.setHoverActive(True)
        from PySide6.QtWidgets import QWidget
        QWidget.enterEvent(self, event)

    def leaveEvent(self, event):
        if not self._flyout_open:
            self._end_pointer_interaction()
        from PySide6.QtWidgets import QWidget
        QWidget.leaveEvent(self, event)

    def hoverHitTest(self, pos) -> bool:
        # Region gaps (split.gap between different click targets) are still
        # "over this button". Returning False here makes HoverCoordinator call
        # setHoverActive(False) for one mouse pixel and flicker the shared wash.
        if self._region_at(pos) is not None:
            return True
        return QRectF(self.rect()).contains(QPointF(pos))

    def setHoverActive(self, active: bool) -> None:
        self._apply_hover_active(active)

    def _apply_hover_active(
        self, active: bool, pos: QPointF | None = None
    ) -> None:
        if self._flyout_open:
            return
        active = bool(active)
        if not active:
            # HoverCoordinator calls this with False for every registered
            # button in the app on every single mouse-move, not just the one
            # under the cursor. Without this guard, an already-inactive
            # button still ran the full region-state clear and queued a
            # repaint (self.update()) on every mouse pixel moved anywhere in
            # the window — the actual cost was in the needless paintEvent
            # storm, not the coordinator loop itself.
            if self._hovered_region is None and self._pressed_region is None:
                return
            for region in self._regions:
                self._controller.set_state(region.id, ButtonState.HOVERED, False)
                self._controller.set_state(region.id, ButtonState.PRESSED, False)
            self._hovered_region = None
            self._pressed_region = None
            self.update()
            return
        # ``pos`` is the coordinator's resolved global pointer position. Only
        # legacy one-argument callers fall back to the live cursor.
        global_pos: Any = pos
        try:
            if global_pos is None:
                global_pos = QCursor.pos()
            local = QPointF(
                self.mapFromGlobal(
                    global_pos.toPoint()
                    if hasattr(global_pos, "toPoint")
                    else global_pos
                )
            )
        except (AttributeError, RuntimeError, TypeError):
            local = None
        if local is None:
            if self._hovered_region is not None:
                return
            region_id = self._regions[0].id if self._regions else None
            if region_id is None:
                return
            self._hovered_region = region_id
            self._set_region_state(region_id, ButtonState.HOVERED, True)
            return
        self._update_hover_region(local)
        if self.hover_hosts:
            if self._hovered_region is not None or QRectF(self.rect()).contains(
                local
            ):
                self._light_all_regions_hovered()
            else:
                self._light_region_from_hover_host(global_pos)
        elif self._hovered_region is None:
            self._light_region_from_hover_host(global_pos)

    def setHoverHost(self, host: QWidget | None = None) -> None:
        """Declare a hover host: while the pointer is inside *host*, this
        button reads as hovered (HoverCoordinator contract).

        Use for an embedded action button inside a composite card so the whole
        card is one hover surface: ``HoverCoordinator`` marks us active from
        the host's area (the pointer may be outside our own regions), so
        ``setHoverActive(True)`` lights the primary region instead of finding
        no region under the cursor. ``None`` clears it.
        """
        self.hover_host = host

    def setHoverHosts(self, hosts=None) -> None:
        """Declare peer hover hosts (family membership) for the coordinator.

        While the pointer is inside any listed widget this button is active;
        unlike a single ``hover_host`` card, every non-disabled region lights.
        """
        if hosts is None:
            self.hover_hosts = ()
            return
        self.hover_hosts = tuple(
            host for host in hosts if isinstance(host, QWidget)
        )

    def _light_region_from_hover_host(self, global_pos=None) -> None:
        """Light hover state when activated through a declared hover host.

        Reached when the normal region-pick found nothing under the pointer:
        either the pointer is elsewhere on a card host or over a family peer.
        A single host lights the primary region; family peer hosts light every
        non-disabled region.
        """
        if not self._regions:
            return
        hosts: list[tuple[QWidget, bool]] = []
        host = self.hover_host
        if isinstance(host, QWidget):
            hosts.append((host, False))
        for extra in getattr(self, "hover_hosts", ()) or ():
            if isinstance(extra, QWidget):
                hosts.append((extra, True))
        if not hosts:
            return
        if global_pos is None:
            try:
                global_pos = QCursor.pos()
            except (AttributeError, RuntimeError):
                return
        try:
            point = (
                global_pos.toPoint()
                if hasattr(global_pos, "toPoint")
                else global_pos
            )
        except (AttributeError, RuntimeError, TypeError):
            return
        for target, all_regions in hosts:
            try:
                local = QPointF(target.mapFromGlobal(point))
                if not QRectF(target.rect()).contains(local):
                    continue
            except (AttributeError, RuntimeError, TypeError):
                continue
            if all_regions:
                self._light_all_regions_hovered()
            else:
                region_id = self._regions[0].id
                if region_id == self._hovered_region:
                    return
                self._hovered_region = region_id
                self._set_region_state(region_id, ButtonState.HOVERED, True)
            return

    def _light_all_regions_hovered(self) -> None:
        changed = False
        for region in self._regions:
            states = self._controller.states(region.id)
            if ButtonState.DISABLED in states:
                continue
            if ButtonState.HOVERED not in states:
                self._controller.set_state(region.id, ButtonState.HOVERED, True)
                changed = True
        if self._hovered_region is None and self._regions:
            self._hovered_region = self._regions[0].id
            changed = True
        if changed:
            self._sync_region_aliases()
            self.update()

    def _end_pointer_interaction(self) -> bool:
        """Drop hover/press visuals and stop press gestures cleanly."""
        if getattr(self, "_controller", None) is None:
            return False
        changed = False
        self.setHoverActive(False)
        for region in list(self._regions):
            states = self._controller.states(region.id)
            if ButtonState.HOVERED in states or ButtonState.PRESSED in states:
                self._controller.set_state(region.id, ButtonState.HOVERED, False)
                self._controller.set_state(region.id, ButtonState.PRESSED, False)
                changed = True
        if self._hovered_region is not None:
            self._hovered_region = None
            changed = True
        if self._pressed_region is not None:
            self._pressed_region = None
            changed = True
        for capability in getattr(self, "_capability_map", {}).values():
            if isinstance(capability, LongPressCapability):
                capability.on_press_end()
        self._auto_repeat_stop()
        if changed:
            self.update()
        return changed

    def mouseMoveEvent(self, event: QMouseEvent):
        self._update_hover_region(event.position())
        from PySide6.QtWidgets import QWidget
        QWidget.mouseMoveEvent(self, event)  # type: ignore[arg-type]

    # -------- mouse --------

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            region_id = self._region_at(event.position())
            region = self._region_by_id(region_id)
            # `ripple=False` is a region's own "no press wash" (a list row selects on the press; a wave over its
            # contents only repaints them). Default True keeps every existing control animating.
            if self.isEnabled() and region_id is not None and getattr(region, "ripple", True):
                color_from, color_to = self._resolve_ripple_colors()
                ripple = self.region_ripple(region_id) or self._ripple
                ripple.trigger(
                    event.position(),
                    color_from=color_from,
                    color_to=color_to,
                )
        if event.button() == Qt.MouseButton.LeftButton:
            region_id = self._region_at(event.position())
            self._pressed_region = region_id
            if region_id is not None:
                self._set_region_state(region_id, ButtonState.PRESSED, True)
            lp_cap = self.get_capability(LongPressCapability, region_id=region_id)
            if lp_cap:
                lp_cap.on_press_start()
            if region_id is not None:
                self.regionPressed.emit(region_id)  # type: ignore[call-overload]
                if region_id == "_main":
                    self.pressed.emit()  # type: ignore[call-overload]
                self._auto_repeat_start(region_id)
                # Accept so nested Buttons (e.g. rating +/- on RatingListItem)
                # do not propagate to the parent row and trigger itemSelected.
                event.accept()
                return
        elif event.button() == Qt.MouseButton.RightButton:
            if self._region_at(event.position()) is not None:
                event.accept()
                return
        elif event.button() == Qt.MouseButton.MiddleButton:
            if self._region_at(event.position()) is not None:
                event.accept()
                return
        from PySide6.QtWidgets import QWidget
        QWidget.mousePressEvent(self, event)  # type: ignore[arg-type]

    def mouseReleaseEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            self._auto_repeat_stop()
            region_id = self._pressed_region
            lp_cap = self.get_capability(LongPressCapability, region_id=region_id)
            if lp_cap:
                lp_cap.on_press_end()
            if region_id is not None:
                self._set_region_state(region_id, ButtonState.PRESSED, False)
                self.regionReleased.emit(region_id)  # type: ignore[call-overload]
                if region_id == "_main":
                    self.released.emit()  # type: ignore[call-overload]

            lp_triggered = lp_cap.was_long_pressed() if lp_cap else False
            release_region = self._region_at(event.position())
            same_target = release_region is not None and (
                release_region == region_id
                or release_region in self._linked_region_ids(region_id or "")
            )
            handled = region_id is not None
            if same_target and not lp_triggered:
                region = self._region_by_id(region_id)
                has_toggle = bool(region.toggle) if region is not None else self._has_toggle
                if has_toggle and region_id is not None:
                    self._toggle_from_user(region_id)
                if self._defer_click_ms is not None:
                    clicked_region = region_id
                    QTimer.singleShot(
                        self._defer_click_ms,
                        lambda rid=clicked_region: self._emit_deferred_region_click(rid),
                    )
                else:
                    self._dispatch_region_behavior(region_id, "click")
                    self.regionClicked.emit(region_id)  # type: ignore[call-overload]
                    if region_id == "_main":
                        self._emit_click_signals()
                        if not sip.isValid(self):  # type: ignore[attr-defined]
                            return
            self._pressed_region = None
            if handled:
                event.accept()
                return

        elif event.button() == Qt.MouseButton.RightButton:
            if self._region_at(event.position()) is not None:
                self.rightClicked.emit()  # type: ignore[call-overload]
                if not sip.isValid(self):  # type: ignore[attr-defined]
                    return
                event.accept()
                return

        elif event.button() == Qt.MouseButton.MiddleButton:
            if self._region_at(event.position()) is not None:
                self.middleClicked.emit()  # type: ignore[call-overload]
                if not sip.isValid(self):  # type: ignore[attr-defined]
                    return
                event.accept()
                return

        from PySide6.QtWidgets import QWidget
        QWidget.mouseReleaseEvent(self, event)  # type: ignore[arg-type]

    def wheelEvent(self, event: QWheelEvent):
        region_id = self._region_at(event.position()) or "_main"
        caps = [
            cap
            for (_cap_type, cap_region), cap in self._capability_map.items()
            if cap_region == region_id
        ]
        if region_id != "_main":
            caps += [
                cap
                for (_cap_type, cap_region), cap in self._capability_map.items()
                if cap_region == "_main"
            ]
        if caps and not self.shouldHandleWheelEvent(event):
            return
        for cap in caps:
            if cap.handle_wheel_event(event):
                return
        from PySide6.QtWidgets import QWidget
        return QWidget.wheelEvent(self, event)  # type: ignore[arg-type]

    # -------- keyboard --------

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat():
                self._activate_via_keyboard()
            event.accept()
            return
        from PySide6.QtWidgets import QWidget
        QWidget.keyPressEvent(self, event)

    def focusInEvent(self, event):
        # The FocusLayer only paints for keyboard-granted focus, so a mouse
        # click does not flash a ring while Tab/arrow navigation does.
        # Modality is resolved centrally via NavigationManager (4.2.4):
        # input device is the source of truth, reason is only a hint.
        reason = getattr(event, "reason", lambda: None)()
        try:
            from sli_ui_toolkit.ui.managers.navigation_manager import (
                resolve_keyboard_focus,
            )

            is_keyboard_by_reason = resolve_keyboard_focus(reason)
        except Exception:
            # degraded, no manager
            is_keyboard_by_reason = reason not in (
                Qt.FocusReason.MouseFocusReason,
                Qt.FocusReason.MenuBarFocusReason,
                Qt.FocusReason.PopupFocusReason,
            )
        self._keyboard_focus = is_keyboard_by_reason
        # Persist the raw reason so flyouts can read it even after
        # _keyboard_focus is cleared by CSD/title bar event handling.
        # Keep original reason for anchor_kbd logic; ring-preserve is only
        # for FocusLayer, not for flyout anchor detection.
        self._last_focus_reason = reason
        _button_focus_debug(
            "[button-focus] %s focusIn reason=%s keyboard_focus=%s",
            type(self).__name__, reason, self._keyboard_focus,
        )
        self.update()
        from PySide6.QtWidgets import QWidget
        QWidget.focusInEvent(self, event)

    def focusOutEvent(self, event):
        _button_focus_debug(
            "[button-focus] %s focusOut keyboard_focus=False",
            type(self).__name__,
        )
        self._keyboard_focus = False
        self.update()
        from PySide6.QtWidgets import QWidget
        QWidget.focusOutEvent(self, event)

    # -------- click flow --------

    def click(self) -> None:
        """Programmatic activation (click parity).

        Used by host shortcut binders and tests. Prefer this over emitting
        ``clicked`` alone so toggles and ``defer_click`` stay consistent with
        keyboard Space/Enter.
        """
        if not self.isEnabled():
            return
        self._activate_via_keyboard()

    def _activate_via_keyboard(self):
        self.pressed.emit()
        if not sip.isValid(self):
            return
        self.released.emit()
        if not sip.isValid(self):
            return
        if self._has_toggle:
            self._toggle_from_user("_main")
        if self._defer_click_ms is not None:
            QTimer.singleShot(self._defer_click_ms, self._emit_click_signals)
        else:
            self._emit_click_signals()

    def _toggle_from_user(self, region_id: str) -> None:
        """Flip the checked state for a user gesture (click, Space, Enter).

        One seam for the mouse and keyboard paths so a subclass can change the
        cycle once (``CheckBox``'s tri-state) instead of forking both event
        handlers. ``autoExclusive`` follows Qt's ``QAbstractButton``: a checked
        exclusive button cannot be unchecked by clicking it.
        """
        checked_now = ButtonState.CHECKED in self._controller.states(region_id)
        if checked_now and getattr(self, "_auto_exclusive", False):
            return
        self.setRegionChecked(region_id, not checked_now)

    # -------- auto-repeat --------

    def _auto_repeat_start(self, region_id: str) -> None:
        """Arm Qt's two-stage repeat: one delay, then a steady interval.

        The region is captured here on purpose: hover reconciliation clears
        ``_pressed_region`` when the pointer is reported elsewhere (the
        HoverCoordinator does that for every un-hovered button), and the
        repeat belongs to the region the gesture started on.
        """
        if not getattr(self, "_auto_repeat", False):
            return
        self._auto_repeat_holding = True
        self._auto_repeat_region = region_id
        timer = self._auto_repeat_timer
        timer.setSingleShot(True)
        timer.setInterval(max(0, int(self._auto_repeat_delay)))
        timer.start()

    def _auto_repeat_stop(self) -> None:
        self._auto_repeat_holding = False
        self._auto_repeat_region = None
        timer = getattr(self, "_auto_repeat_timer", None)
        if timer is not None:
            timer.stop()

    def _auto_repeat_tick(self) -> None:
        """Re-emit this press's ``pressed``/``clicked`` while the button is held.

        Qt's QAbstractButton re-fires its click flow on every repeat tick; the
        toolkit mirrors the named contract (``pressed`` + ``clicked``) and not
        the per-tick state flip of a checkable stock button, which would
        thrash a toggle while the user is only holding the pointer down.
        """
        if not self._auto_repeat_holding or not self.isEnabled():
            self._auto_repeat_stop()
            return
        timer = self._auto_repeat_timer
        if timer.isSingleShot():
            timer.setSingleShot(False)
            timer.setInterval(max(1, int(self._auto_repeat_interval)))
            timer.start()
        region_id = self._auto_repeat_region
        if region_id is None:
            return
        self.regionPressed.emit(region_id)  # type: ignore[call-overload]
        if not sip.isValid(self):  # type: ignore[attr-defined]
            return
        if region_id == "_main":
            self.pressed.emit()  # type: ignore[call-overload]
        self._dispatch_region_behavior(region_id, "click")
        if not sip.isValid(self):  # type: ignore[attr-defined]
            return
        self.regionClicked.emit(region_id)  # type: ignore[call-overload]
        if not sip.isValid(self):  # type: ignore[attr-defined]
            return
        if region_id == "_main" or "_main" in self._linked_region_ids(region_id):
            self._emit_click_signals()

    def _emit_deferred_region_click(self, region_id: str | None) -> None:
        """Emit region/main click signals after ``defer_click`` delay."""
        if not sip.isValid(self):  # type: ignore[attr-defined]
            return
        if region_id is None:
            return
        self._dispatch_region_behavior(region_id, "click")
        if not sip.isValid(self):  # type: ignore[attr-defined]
            return
        self.regionClicked.emit(region_id)  # type: ignore[call-overload]
        if not sip.isValid(self):  # type: ignore[attr-defined]
            return
        if region_id == "_main" or "_main" in self._linked_region_ids(region_id):
            self._emit_click_signals()

    def _emit_click_signals(self) -> None:
        if not sip.isValid(self):  # type: ignore[attr-defined]
            return
        if getattr(self, "_suppress_next_click", False):
            self._suppress_next_click = False
            # If a host also armed ``_suppress_next_context_menu`` for the
            # same gesture, clear it here — otherwise the next click is eaten
            # by context-menu builders that never saw this suppressed emit.
            if getattr(self, "_suppress_next_context_menu", False):
                self._suppress_next_context_menu = False
            return
        self.clicked.emit()  # type: ignore[call-overload]
        if not sip.isValid(self):  # type: ignore[attr-defined]
            return
        self.shortClicked.emit()  # type: ignore[call-overload]

    # -------- enabled state --------

    def setEnabled(self, enabled: bool):
        if not enabled:
            self._auto_repeat_stop()
        QWidget.setEnabled(self, enabled)  # type: ignore[arg-type]
        if enabled:
            region_enabled = {region.id: region.enabled for region in self._regions}
            for region_id in self._controller.runtime:
                if region_enabled.get(region_id, True):
                    self._controller.set_state(region_id, ButtonState.DISABLED, False)
                else:
                    self._controller.set_state(region_id, ButtonState.DISABLED, True)
        else:
            for region_id in self._controller.runtime:
                self._controller.set_state(region_id, ButtonState.DISABLED, True)
        self._sync_region_aliases()
        self.update()

    # -------- region helpers --------

    def _region_by_id(self, region_id: str | None):
        if region_id is None:
            return None
        for region in self._regions:
            if region.id == region_id:
                return region
        return None

    def _region_at(self, pos) -> str | None:
        # Hit-testing reads the controller's rects directly, bypassing the
        # memo refresh in `region_rects()`; refresh here too (memo-gated,
        # so an unchanged geometry costs one key comparison) or a widget
        # resized while hidden hit-tests against the pre-resize layout.
        self._recompute_region_rects()
        return self._controller.region_at(pos)

    def _set_region_state(
        self,
        region_id: str | None,
        state: ButtonState,
        active: bool,
        *,
        schedule_update: bool = True,
    ) -> None:
        if region_id is None:
            return
        targets = [region_id]
        if state in (ButtonState.HOVERED, ButtonState.PRESSED, ButtonState.CHECKED):
            targets = self._linked_region_ids(region_id)
        for target_id in targets:
            self._controller.set_state(target_id, state, active)
        self._sync_region_aliases()
        if schedule_update:
            self.update()

    def _linked_region_ids(self, region_id: str | None) -> list[str]:
        if not region_id:
            return []
        region = self._region_by_id(region_id)
        group = getattr(region, "group", None) if region is not None else None
        if not group:
            return [region_id]
        return [
            other.id
            for other in self._regions
            if getattr(other, "group", None) == group
        ]

    def _update_hover_region(self, pos) -> None:
        region_id = self._region_at(pos)
        if region_id is None and self._hovered_region is not None:
            # Pointer is still inside the widget but landed in a split gap
            # (or outer inset). Clearing HOVERED here is the classic
            # shared-capsule flicker when crossing region groups.
            if QRectF(self.rect()).contains(QPointF(pos)):
                return

        if region_id == self._hovered_region:
            return

        old_id = self._hovered_region
        old_linked = set(self._linked_region_ids(old_id))
        new_linked = set(self._linked_region_ids(region_id))

        # Same group (or identical link set): HOVERED membership is unchanged —
        # only the pointer region moves. A clear→set pair would paint one frame
        # with no hover and look like a flicker of the shared capsule.
        if old_linked and old_linked == new_linked:
            self._hovered_region = region_id
            self.update()
            return

        to_clear = old_linked - new_linked
        to_set = new_linked - old_linked
        self._hovered_region = region_id
        for target_id in to_clear:
            self._controller.set_state(target_id, ButtonState.HOVERED, False)
        for target_id in to_set:
            self._controller.set_state(target_id, ButtonState.HOVERED, True)
        self._sync_region_aliases()
        self.update()
