"""App-wide keyboard navigation manager.

Catches keyboard navigation on ``QApplication`` *before* any widget-specific
handling (scroll areas, tab bars, etc.), solving the ``QAbstractScrollArea``
intercept problem at its root.

The single public declaration surface is the canonical model
(``navigation_model``): layers -> regions -> controls with declared
capabilities.  Hosts declare surfaces/layers and widget class capabilities;
the manager owns all key routing, focus restore and side metadata.

**Contract:** Arrow key consumption on ``QApplication`` is exclusively owned
by this class.  No other event filter, widget ``keyPressEvent`` or
``eventFilter`` override may consume arrow keys — events propagate to this
manager.
"""

from __future__ import annotations

import copy
import logging
import weakref
from collections.abc import Callable, Iterable
from typing import Any

import shiboken6
from PySide6.QtCore import QEvent, QPoint, Qt, QObject, QTimer
from PySide6.QtWidgets import QApplication, QWidget

from .navigation_debug import _key_name, nav_debug, nav_debug_enabled, nav_trace, widget_label
from .navigation_trace import add_step, claim_snapshot, focus_snapshot, new_trace, widget_ref
from .nav_rows import accepts_keyboard_focus, accepts_navigation_focus, is_scroll_pane
from .nav_surface import (
    NavClaim,
    NavSurface,
    claim_widget as _claim_widget,
    node_from_surface,
    widget_owner_node as _widget_owner_node,
    widget_region_id as _widget_region_id,
)
from .navigation_model import (
    NavigationNode,
    NavigationRegion,
    VisibleControlHit,
    dispatch_canonical_key,
    focus_node_first,
    is_usable_focus_target,
    prune_stale_layers,
    restore_focus_after_node_removed,
    schedule_node_focus_reclaim,
    top_focus_guard_node,
    visible_control_hits as compute_visible_control_hits,
    widget_inside_node,
)
from .realign import ClickRealignCoordinator

logger = logging.getLogger(__name__)

_TRACE_RING_LIMIT = 100


def _selection_miss_text(reason_text: object) -> str:
    text = str(reason_text)
    if text.startswith("no target"):
        return text
    return f"no target: {text}"

_ARROWS = frozenset({Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_Left, Qt.Key.Key_Right})
_ARROW_DIRECTIONS = {
    Qt.Key.Key_Up: "up",
    Qt.Key.Key_Down: "down",
    Qt.Key.Key_Left: "left",
    Qt.Key.Key_Right: "right",
}
# Bare modifier keys are NOT keyboard navigation: holding Ctrl to move the
# window (Ctrl+drag) or take a screenshot (Ctrl+Print) fires a KeyPress, but the
# user is not navigating. Counting it flipped ``_last_input_keyboard`` and made
# the next programmatic focus grant (window activation / post-move restore) pick
# ``OtherFocusReason`` and flash the focus ring on the first/last widget.
_MODIFIER_KEYS = frozenset(
    {
        Qt.Key.Key_Control,
        Qt.Key.Key_Shift,
        Qt.Key.Key_Alt,
        Qt.Key.Key_Meta,
        Qt.Key.Key_AltGr,
        Qt.Key.Key_CapsLock,
        Qt.Key.Key_NumLock,
    }
)


# ------------------------------------------------------------------
# Manager
# ------------------------------------------------------------------


class NavigationManager(QObject):
    """Process-wide keyboard navigation coordinator.

    Installs an event filter on ``QApplication`` so navigation keys are
    intercepted *before* ``QAbstractScrollArea`` (and friends) consume them.
    The single navigation model is the canonical layer stack: base surfaces
    and transient layers declare regions and controls; see
    ``docs/dev/NAVIGATION.md`` §21.
    """

    _instance: NavigationManager | None = None

    @classmethod
    def get_instance(cls) -> NavigationManager:
        if cls._instance is None:
            cls._instance = cls()
        else:
            cls._instance._install_event_filter()
        return cls._instance

    def __init__(self) -> None:
        super().__init__()
        # One canonical stack: base surfaces and transparent layers together.
        self._navigation_layers: list[NavigationNode] = []
        self._control_edit_states: dict[int, bool] = {}
        # Painted sub-target state keyed by owner widget id:
        # id(owner) -> (name, on_leave).
        self._active_sub_targets: dict[
            int, tuple[str, Callable[[], object] | None]
        ] = {}
        self._layer_reclaim_pending = False
        self._scroll_focus_redirecting = False
        self._focus_guard_return_target: QWidget | None = None
        # Non-navigation tooling key observers (e.g. the inspector's debugger
        # shortcut / Shift press), invoked by the single app-wide filter.
        self._key_observers: list[Callable[[QEvent], bool]] = []
        # Side metadata for host flyout bindings (visited by SurfaceHost/Surface).
        self._extensions: dict[QWidget, dict[str, QWidget]] = {}  # anchor → {side: flyout}
        self._group_extensions: dict[QWidget, dict[str, QWidget]] = {}  # group → {side: flyout}
        self._extension_owners: dict[QWidget, QWidget] = {}
        self._flyout_side: dict[QWidget, str] = {}  # "above" | "below" | "left" | "right"
        self._keyboard_focus_registry: weakref.WeakSet[QWidget] = weakref.WeakSet()
        self._event_filter_installed = False
        self._last_keyboard_focus_ref: weakref.ReferenceType[QWidget] | None = None
        # False until first keyboard input; flips on every MouseButtonPress
        # / KeyPress after that. Prevents initial ActiveWindowFocusReason
        # on first window show (CsdMenuTrigger) from flashing the focus ring
        # before the user ever touched the keyboard (log 20:00:45 ActiveWindow).
        self._last_input_keyboard: bool = False
        # Click-to-keyboard realign state (last click position, whether a
        # realign is still pending) -- see ClickRealignCoordinator's own
        # docstring in realign.py for the full rationale.
        self._realign = ClickRealignCoordinator()
        # Modifiers of the KeyPress currently being dispatched; widget hooks
        # (e.g. timeline Shift+Left/Right = 10 frames) read them through
        # ``current_key_modifiers()``.
        self._active_key_modifiers = Qt.KeyboardModifier.NoModifier
        # Bounded structured decision traces (key/click/focus) + listeners.
        self._nav_traces: list[dict[str, Any]] = []
        self._nav_trace_seq: int = 0
        self._nav_trace_listeners: list[Callable[[dict[str, Any]], None]] = []
        self._active_key_trace: dict[str, Any] | None = None
        self._active_key_result: str | None = None
        self._active_nav_key_seq: int | None = None
        self._active_key_expected_focus: QWidget | None = None
        self._active_key_focus_before: QWidget | None = None
        self._pending_click_trace_seq: int | None = None
        self._pending_mouse_focus: dict[str, Any] | None = None
        self._last_click_trace_key: tuple[int, int, int] | None = None
        self._last_key_press_ref: weakref.ReferenceType[QWidget] | None = None
        self._last_key_press_sig: tuple[int, int, str] | None = None
        self._active_focus_cause_override: str | None = None
        self._trace_focus_ref: weakref.ReferenceType[QWidget] | None = None
        self._install_event_filter()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def last_input_was_keyboard(self) -> bool:
        """Return ``True`` if the most recent mouse-click-or-keypress was a
        keypress, ``False`` if it was a mouse click.

        Used to pick the right ``Qt.FocusReason`` when programmatically
        restoring focus (e.g. after a flyout closes) — restoring with
        ``OtherFocusReason`` unconditionally would light up the keyboard
        focus ring even when the close was mouse-driven.
        """
        return self._last_input_keyboard

    def note_keyboard_input(self, key: int | None = None) -> None:
        """Declare keyboard input modality before a host filter consumes the key.

        A host filter installed after NavigationManager runs first and may
        consume a KeyPress after moving focus (e.g. ``flyout.focus_first_child``),
        bypassing the manager's KeyPress branch. Call this before that focus
        move so ``_last_input_keyboard`` is True and the ring modality is in
        sync. Bare modifier keys are ignored; the pointer-arm and idle-arrow
        guards remain in ``_sync_ring_on_modality_change``.
        """
        if key is not None and key in _MODIFIER_KEYS:
            return
        self._last_input_keyboard = True
        self._sync_ring_on_modality_change(key)

    def cancel_click_realign(self) -> None:
        """Cancel any pending click-to-keyboard realign.

        Clears the last click position, captured click-time widget/layer
        state and the pending flag so a later arrow key navigates from the
        current focus rather than re-anchoring on a stale click point. Public
        wrapper around :meth:`ClickRealignCoordinator.cancel`.
        """
        self._realign.cancel()

    def click_origin(self) -> tuple[QPoint, QWidget | None, str | None] | None:
        """Diagnostics: the captured click position, widget and layer id."""
        pos = self._realign.last_click_pos
        if not isinstance(pos, QPoint):
            return None
        widget = self._realign.last_click_widget
        if widget is not None and not shiboken6.isValid(widget):  # type: ignore[attr-defined]
            widget = None
        layer_id = self._realign.last_click_layer_id
        layer = self._realign.last_click_layer
        if layer is not None:
            layer_id = getattr(layer, "layer_id", layer_id)
        return (QPoint(pos), widget, layer_id)

    def visible_control_hits(
        self, node: NavigationNode
    ) -> tuple[VisibleControlHit, ...]:
        """Visible keyboard-focusable controls of *node* with global rects."""
        return compute_visible_control_hits(node)

    def clear_navigation_focus(
        self,
        widget: QWidget | None = None,
        *,
        reason: Qt.FocusReason | None = None,
    ) -> bool:
        """Single canonical focus-clearing entry point for pointer dismissal.

        Widgets and helpers route focus removal here so FocusOut bookkeeping
        (ring state, edit states, painted sub-targets) runs through the one
        manager path instead of a widget-local ``clearFocus``.
        """
        del reason
        target = widget if isinstance(widget, QWidget) else QApplication.focusWidget()
        if not isinstance(target, QWidget):
            return False
        try:
            target.clearFocus()
        except RuntimeError:
            return False
        return True

    def cancel_value_edit(self, widget: QWidget) -> bool:
        """Revert an active ``VALUE_EDIT`` mode through the canonical edit state.

        Focus leaving an editing value control must cancel the edit (Enter
        commits); the widget calls this instead of dropping its local state.
        """
        if not isinstance(widget, QWidget):
            return False
        try:
            from .navigation_model import (
                NavigationControl,
                _is_editing,
                _revert_edit,
            )

            control = NavigationControl(widget)
            editing = _is_editing(self, control)
            is_editing = getattr(widget, "is_editing", None)
            if callable(is_editing):
                try:
                    editing = editing or bool(is_editing())
                except Exception:
                    logger.debug("cancel_value_edit is_editing hook raised", exc_info=True)
            if not editing:
                return False
            _revert_edit(self, control)
            return True
        except Exception:
            logger.exception("cancel_value_edit failed")
            return False

    # ------------------------------------------------------------------
    # Structured navigation traces (diagnostics API)
    # ------------------------------------------------------------------

    def last_navigation_trace(self) -> dict[str, Any] | None:
        """Copy of the newest completed navigation trace, or ``None``."""
        if not self._nav_traces:
            return None
        return copy.deepcopy(self._nav_traces[-1])

    def navigation_traces(
        self, limit: int = 20, *, since_seq: int | None = None
    ) -> list[dict[str, Any]]:
        """Copies of completed traces, oldest to newest.

        ``since_seq`` keeps only traces with ``seq > since_seq``; ``limit``
        caps the returned list to its newest entries (0 or negative returns
        an empty list).
        """
        items = [
            trace
            for trace in self._nav_traces
            if since_seq is None or int(trace.get("seq", 0)) > since_seq
        ]
        try:
            count = int(limit)
        except (TypeError, ValueError):
            count = 20
        if count <= 0:
            return []
        items = items[-count:]
        return [copy.deepcopy(trace) for trace in items]

    def last_trace_seq(self) -> int:
        """Highest trace ``seq`` assigned so far (0 before any trace)."""
        return self._nav_trace_seq

    def clear_navigation_traces(self) -> None:
        """Drop every buffered trace; the sequence counter keeps counting."""
        self._nav_traces.clear()

    def add_navigation_trace_listener(
        self, callback: Callable[[dict[str, Any]], None]
    ) -> None:
        """Register a callback that receives a copy of each completed trace."""
        if not callable(callback):
            raise TypeError("navigation trace listener must be callable")
        if callback not in self._nav_trace_listeners:
            self._nav_trace_listeners.append(callback)

    def remove_navigation_trace_listener(
        self, callback: Callable[[dict[str, Any]], None]
    ) -> None:
        """Unregister a trace listener (no-op when absent)."""
        try:
            self._nav_trace_listeners.remove(callback)
        except ValueError:
            # Removing a listener that was never registered is a no-op.
            pass

    def _next_trace_seq(self) -> int:
        self._nav_trace_seq += 1
        return self._nav_trace_seq

    def _publish_trace(self, trace: dict[str, Any]) -> None:
        seq = trace.get("seq")
        insert_at = len(self._nav_traces)
        if isinstance(seq, int):
            for index, existing in enumerate(self._nav_traces):
                if int(existing.get("seq", 0)) > seq:
                    insert_at = index
                    break
        self._nav_traces.insert(insert_at, trace)
        overflow = len(self._nav_traces) - _TRACE_RING_LIMIT
        if overflow > 0:
            del self._nav_traces[:overflow]
        try:
            nav_trace(trace)
        except Exception:
            logger.exception("navigation trace log raised")
        for callback in tuple(self._nav_trace_listeners):
            try:
                callback(copy.deepcopy(trace))
            except Exception:
                logger.exception("navigation trace listener raised")

    def _layer_descriptor(self, node: Any) -> dict[str, Any] | None:
        if node is None:
            return None
        stack = list(self._navigation_layers)
        index = next(
            (i for i, candidate in enumerate(stack) if candidate is node), None
        )
        if index is None:
            members = getattr(node, "members", None)
            if members:
                last = members[-1]
                index = next(
                    (i for i, candidate in enumerate(stack) if candidate is last),
                    None,
                )
        owner = getattr(node, "owner", None)
        return {
            "layer_id": getattr(node, "layer_id", None),
            "kind": getattr(node, "kind", None),
            "index": index if index is not None else -1,
            "owner": widget_ref(owner),
        }

    def _trace_key_step(self, stage: str, outcome: str, **detail: Any) -> None:
        trace = self._active_key_trace
        if trace is not None:
            add_step(trace, stage, outcome, **detail)

    def _trace_key_layer(self, node: Any) -> None:
        trace = self._active_key_trace
        if trace is not None:
            trace["layer"] = self._layer_descriptor(node)

    def _trace_key_selection(self, explain: dict[str, Any] | None) -> None:
        trace = self._active_key_trace
        if trace is not None and explain:
            trace["selection"] = copy.deepcopy(explain)

    def _trace_key_expect_focus(self, widget: Any) -> None:
        if self._active_key_trace is not None and isinstance(widget, QWidget):
            self._active_key_expected_focus = widget

    def _trace_key_miss(self, reason: str) -> None:
        trace = self._active_key_trace
        if trace is not None and not trace.get("miss_reason"):
            trace["miss_reason"] = str(reason)

    def _trace_key_result(self, result: str) -> None:
        if self._active_key_trace is not None:
            self._active_key_result = result

    def _trace_realign_context(self) -> None:
        layer = getattr(self._realign, "last_click_layer", None)
        if layer is None and self._navigation_layers:
            layer = self._navigation_layers[-1]
        if layer is not None:
            self._trace_key_layer(layer)
            self._trace_key_step(
                "layer_select",
                "base" if getattr(layer, "kind", "base") == "base" else "top",
                mode="click-realign",
                layer_id=getattr(layer, "layer_id", None),
                kind=getattr(layer, "kind", None),
            )
        else:
            self._trace_key_step(
                "layer_select", "none", reason="click-origin has no layer"
            )
        clicked = getattr(self._realign, "last_click_widget", None)
        claim = claim_snapshot(clicked, self) if clicked is not None else None
        if claim is not None:
            self._trace_key_step(
                "locate",
                "control" if claim.get("owned") else "not_owned",
                region_id=claim.get("region_id"),
                control_name=claim.get("control_name"),
            )
        else:
            self._trace_key_step(
                "locate", "none", region_id=None, control_name=None
            )

    def _trace_push_focus_cause(self, cause: str) -> str | None:
        previous = self._active_focus_cause_override
        self._active_focus_cause_override = cause
        return previous

    def _trace_pop_focus_cause(self, previous: str | None) -> None:
        self._active_focus_cause_override = previous

    def _key_event_signature(
        self, event: QEvent, key: int
    ) -> tuple[int, int, str]:
        try:
            timestamp = int(getattr(event, "timestamp")())
        except Exception:
            timestamp = 0
        mod_fn = getattr(event, "modifiers", None)
        try:
            modifiers = (
                mod_fn() if callable(mod_fn) else self._active_key_modifiers
            )
        except Exception:
            modifiers = self._active_key_modifiers
        name = getattr(modifiers, "name", None)
        modifier_name = (
            name if isinstance(name, str) and name else str(modifiers)
        )
        return (int(key), timestamp, modifier_name)

    def _last_key_press_widget(self) -> QWidget | None:
        ref = self._last_key_press_ref
        return ref() if ref is not None else None

    def _is_propagated_key_event(
        self, obj: object, event: QEvent, key: int
    ) -> bool:
        previous = self._last_key_press_widget()
        if previous is None or previous is obj:
            return False
        if not isinstance(obj, QWidget) or not isinstance(previous, QWidget):
            return False
        try:
            if not shiboken6.isValid(previous) or not shiboken6.isValid(obj):  # type: ignore[attr-defined]
                return False
            if not obj.isAncestorOf(previous):
                return False
        except Exception:
            return False
        return self._last_key_press_sig == self._key_event_signature(event, key)

    def _remember_key_press(
        self, obj: object, event: QEvent, key: int
    ) -> None:
        if isinstance(obj, QWidget):
            try:
                self._last_key_press_ref = weakref.ref(obj)
            except TypeError:
                self._last_key_press_ref = None
        else:
            self._last_key_press_ref = None
        signature = self._key_event_signature(event, key)
        self._last_key_press_sig = signature

        def _clear_key_press() -> None:
            if self._last_key_press_sig == signature:
                self._last_key_press_sig = None
                self._last_key_press_ref = None

        try:
            QTimer.singleShot(0, _clear_key_press)
        except Exception:
            # Qt timer unavailable during shutdown; the next press replaces the signature.
            pass

    def _trace_focus_widget(self) -> QWidget | None:
        ref = self._trace_focus_ref
        if ref is None:
            return None
        widget = ref()
        if widget is None or not shiboken6.isValid(widget):  # type: ignore[attr-defined]
            self._trace_focus_ref = None
            return None
        return widget

    def _begin_key_trace(self, event: QEvent, key: int) -> dict[str, Any]:
        self._flush_pending_mouse_focus()
        seq = self._next_trace_seq()
        mod_fn = getattr(event, "modifiers", None)
        try:
            modifiers = mod_fn() if callable(mod_fn) else self._active_key_modifiers
        except Exception:
            modifiers = self._active_key_modifiers
        modifier_name = getattr(modifiers, "name", None)
        if not isinstance(modifier_name, str) or not modifier_name:
            modifier_name = str(modifiers)
        auto_repeat = False
        try:
            auto_fn = getattr(event, "isAutoRepeat", None)
            if callable(auto_fn):
                auto_repeat = bool(auto_fn())
        except Exception:
            auto_repeat = False
        focus_before_widget = QApplication.focusWidget()
        trace = new_trace(
            "key",
            seq,
            key={
                "name": _key_name(key),
                "code": int(key),
                "modifiers": modifier_name,
                "auto_repeat": auto_repeat,
            },
            focus_before=focus_snapshot(focus_before_widget, self),
            focus_after=None,
            layer=None,
            steps=[],
            result=None,
            miss_reason=None,
            selection=None,
        )
        self._active_key_trace = trace
        self._active_key_result = None
        self._active_nav_key_seq = seq
        self._active_key_expected_focus = None
        self._active_key_focus_before = focus_before_widget
        return trace

    def _finish_key_trace(
        self, trace: dict[str, Any], fallback_result: bool | None
    ) -> None:
        actual = QApplication.focusWidget()
        before = self._active_key_focus_before
        expected = self._active_key_expected_focus
        trace["focus_after"] = focus_snapshot(actual, self)
        result = self._active_key_result
        if result is None:
            if fallback_result is True:
                result = "consumed"
            elif fallback_result is False:
                result = "yielded"
            else:
                result = "unhandled"
        trace["result"] = result
        if expected is not None:
            if actual is expected:
                outcome = "unchanged" if before is expected else "moved"
            elif actual is None or actual is before:
                outcome = "rejected"
            else:
                outcome = "redirected"
        else:
            outcome = "unchanged" if actual is before else "moved"
        steps = trace.get("steps")
        if not isinstance(steps, list):
            steps = []
            trace["steps"] = steps
        has_route = any(
            isinstance(step, dict) and step.get("stage") == "route" for step in steps
        )
        if not has_route:
            add_step(trace, "route", "policy", policy="dispatch")
        add_step(
            trace,
            "focus",
            outcome,
            expected=widget_ref(expected),
            actual=widget_ref(actual),
        )
        if trace.get("miss_reason") is None:
            selection = trace.get("selection")
            if result == "yielded":
                trace["miss_reason"] = "yield"
            elif result == "unhandled":
                trace["miss_reason"] = "no canonical owner"
            elif result == "consumed" and actual is before:
                if isinstance(selection, dict) and selection.get("reason"):
                    trace["miss_reason"] = _selection_miss_text(
                        selection.get("reason")
                    )
                elif outcome in ("rejected", "unchanged"):
                    trace["miss_reason"] = "consumed without focus change"
        self._active_key_trace = None
        self._active_key_result = None
        self._active_nav_key_seq = None
        self._active_key_expected_focus = None
        self._active_key_focus_before = None
        self._publish_trace(trace)

    def _record_click_trace(
        self,
        obj: Any,
        pos: QPoint,
        hit_widget: QWidget | None,
        timestamp: int = 0,
    ) -> None:
        click_key = (int(timestamp), int(pos.x()), int(pos.y()))
        if click_key == self._last_click_trace_key:
            return
        self._last_click_trace_key = click_key

        def _clear_click_key() -> None:
            if self._last_click_trace_key == click_key:
                self._last_click_trace_key = None

        try:
            QTimer.singleShot(0, _clear_click_key)
        except Exception:
            # Qt timer unavailable during shutdown; the next press replaces the key.
            pass
        hit = hit_widget if isinstance(hit_widget, QWidget) and shiboken6.isValid(hit_widget) else None  # type: ignore[attr-defined]
        hit_ref = widget_ref(hit)
        hit_claim = claim_snapshot(hit, self) if hit is not None else None
        pending_mouse = self._pending_mouse_focus
        claimed_mouse = False
        if pending_mouse is not None:
            target_widget = pending_mouse.get("to_widget")
            if hit is not None and isinstance(target_widget, QWidget):
                try:
                    if (
                        target_widget is hit
                        or target_widget.isAncestorOf(hit)
                        or hit.isAncestorOf(target_widget)
                    ):
                        claimed_mouse = True
                except RuntimeError:
                    claimed_mouse = False
            if not claimed_mouse:
                self._flush_pending_mouse_focus()
                pending_mouse = None
        if claimed_mouse and pending_mouse is not None and isinstance(
            pending_mouse.get("focus_before"), dict
        ):
            focus_before = copy.deepcopy(pending_mouse["focus_before"])
        else:
            focus_before = focus_snapshot(QApplication.focusWidget(), self)
        seq = self._next_trace_seq()
        window: QWidget | None = None
        if hit is not None:
            try:
                window = hit.window()
            except Exception:
                window = None
        if window is None and isinstance(obj, QWidget):
            try:
                window = obj.window()
            except Exception:
                window = None
        window_point: list[int] | None = None
        if isinstance(window, QWidget) and shiboken6.isValid(window):  # type: ignore[attr-defined]
            try:
                local = window.mapFromGlobal(pos)
                window_point = [int(local.x()), int(local.y())]
            except Exception:
                window_point = None
        focus_policy: str | None = None
        focusable = False
        why = ""
        miss_reason: str | None = None
        if hit is None:
            why = "no widget under cursor"
            miss_reason = why
        else:
            policy_obj = None
            try:
                policy_obj = hit.focusPolicy()
                name = getattr(policy_obj, "name", None)
                focus_policy = name if isinstance(name, str) and name else str(policy_obj)
            except Exception:
                focus_policy = None
            visible = enabled = False
            try:
                visible = bool(hit.isVisible() and not hit.isHidden())
                enabled = bool(hit.isEnabled())
            except Exception:
                visible = enabled = False
            clickable = False
            if policy_obj is not None:
                try:
                    clickable = bool(policy_obj & Qt.FocusPolicy.ClickFocus)
                except Exception:
                    clickable = False
            focusable = bool(visible and enabled and clickable)
            if not visible:
                why = "hidden"
                miss_reason = why
            elif not enabled:
                why = "disabled"
                miss_reason = why
            elif hit_claim is None or not hit_claim.get("owned"):
                why = "unowned widget"
                miss_reason = why
            elif not clickable:
                why = f"{focus_policy or 'NoFocus'} (not click-focusable)"
                miss_reason = why
            else:
                why = (
                    "would focus via claim "
                    f"{hit_claim.get('region_id')}/{hit_claim.get('control_name')}"
                )
                miss_reason = None
        if claimed_mouse:
            focus_after = focus_snapshot(QApplication.focusWidget(), self)
        else:
            focus_after = copy.deepcopy(focus_before)
        trace = new_trace(
            "click",
            seq,
            position={
                "global": [int(pos.x()), int(pos.y())],
                "window": window_point,
            },
            hit=hit_ref,
            hit_claim=hit_claim,
            focus_before=focus_before,
            focus_after=focus_after,
            focus_policy=focus_policy,
            focusable=focusable,
            why=why,
            miss_reason=miss_reason,
        )
        if claimed_mouse and pending_mouse is not None:
            self._pending_mouse_focus = None
            self._pending_click_trace_seq = None
            self._publish_trace(trace)
            self._emit_focus_trace_from(pending_mouse, f"click:{seq}")
            return
        self._pending_click_trace_seq = seq

        def _clear_pending() -> None:
            if self._pending_click_trace_seq == seq:
                self._pending_click_trace_seq = None

        try:
            QTimer.singleShot(0, _clear_pending)
        except Exception:
            # Qt timer unavailable during shutdown; the next press resets the pending seq.
            pass
        self._publish_trace(trace)

    def _emit_focus_trace_from(
        self, data: dict[str, Any], cause: str
    ) -> None:
        trace = new_trace(
            "focus",
            self._next_trace_seq(),
            **{
                "from": data.get("from"),
                "to": data.get("to"),
                "reason": data.get("reason"),
                "cause": cause,
                "claim_from": data.get("claim_from"),
                "claim_to": data.get("claim_to"),
            },
        )
        self._publish_trace(trace)

    def _flush_pending_mouse_focus(self) -> None:
        pending = self._pending_mouse_focus
        if pending is None:
            return
        self._pending_mouse_focus = None
        self._emit_focus_trace_from(pending, "window-activation")

    def _record_focus_trace(self, widget: QWidget, reason: Qt.FocusReason) -> None:
        if not isinstance(widget, QWidget):
            return
        try:
            if not shiboken6.isValid(widget):  # type: ignore[attr-defined]
                return
        except Exception:
            return
        previous = self._trace_focus_widget()
        if previous is widget:
            return
        if self._pending_mouse_focus is not None:
            self._flush_pending_mouse_focus()
        reason_name = getattr(reason, "name", None)
        if not isinstance(reason_name, str) or not reason_name:
            reason_name = str(reason)
        override = self._active_focus_cause_override
        if override:
            cause = override
        elif self._active_nav_key_seq is not None:
            cause = f"navigation:{self._active_nav_key_seq}"
        elif self._pending_click_trace_seq is not None:
            cause = f"click:{self._pending_click_trace_seq}"
            self._pending_click_trace_seq = None
        elif reason in (
            Qt.FocusReason.MouseFocusReason,
            Qt.FocusReason.MenuBarFocusReason,
            Qt.FocusReason.ActiveWindowFocusReason,
            Qt.FocusReason.PopupFocusReason,
        ):
            cause = "window-activation"
        else:
            cause = "programmatic"
        if (
            cause == "window-activation"
            and reason == Qt.FocusReason.MouseFocusReason
        ):
            self._pending_mouse_focus = {
                "from": widget_ref(previous),
                "to": widget_ref(widget),
                "reason": reason_name,
                "claim_from": claim_snapshot(previous, self),
                "claim_to": claim_snapshot(widget, self),
                "focus_before": focus_snapshot(previous, self),
                "to_widget": widget,
            }
            try:
                self._trace_focus_ref = weakref.ref(widget)
            except TypeError:
                self._trace_focus_ref = None
            try:
                QTimer.singleShot(0, self._flush_pending_mouse_focus)
            except Exception:
                # Qt timer unavailable during shutdown; the next key/flush emits the trace.
                pass
            return
        self._emit_focus_trace_from(
            {
                "from": widget_ref(previous),
                "to": widget_ref(widget),
                "reason": reason_name,
                "claim_from": claim_snapshot(previous, self),
                "claim_to": claim_snapshot(widget, self),
            },
            cause,
        )
        try:
            self._trace_focus_ref = weakref.ref(widget)
        except TypeError:
            self._trace_focus_ref = None

    def add_key_observer(self, observer: Callable[[QEvent], bool]) -> None:
        """Register a non-navigation keyboard observer on the single filter.

        The observer sees KeyPress/KeyRelease after ``NavigationManager`` owns
        the application filter; returning True consumes the event. Observers
        are tooling hooks (inspector), not a second navigation authority.
        """
        if observer not in self._key_observers:
            self._key_observers.append(observer)

    def remove_key_observer(self, observer: Callable[[QEvent], bool]) -> None:
        if observer in self._key_observers:
            self._key_observers.remove(observer)

    def current_focus_reason(self) -> Qt.FocusReason:
        """Central FocusReason policy — mouse → no ring, keyboard → ring.

        All programmatic setFocus() for navigation must go through here
        (or nav_graph.focus_reason()) so modality is explicit.  Breaking
        change in 4.0: focus_first/last now require this reason.
        """
        return Qt.FocusReason.OtherFocusReason if self._last_input_keyboard else Qt.FocusReason.MouseFocusReason

    def set_navigation_focus(
        self,
        widget: QWidget | None,
        *,
        reason: Qt.FocusReason | None = None,
    ) -> bool:
        """Single programmatic focus-grant entry point for navigation.

        Scrolls the target into view and keeps modality/ring bookkeeping in
        sync; returns ``False`` when the target is missing/not focusable.
        """
        if not is_usable_focus_target(widget):
            return False
        assert isinstance(widget, QWidget)
        grant_reason = reason if reason is not None else self.current_focus_reason()
        if self._active_key_trace is not None:
            self._active_key_expected_focus = widget
        try:
            widget.setFocus(grant_reason)
        except RuntimeError:
            return False
        try:
            from .nav_rows import ensure_visible_widget as _ensure_visible

            _ensure_visible(widget)
        except Exception:
            logger.debug("navigation focus ensure_visible skipped", exc_info=True)
        return True

    @staticmethod
    def resolve(reason: Qt.FocusReason, last_input_keyboard: bool) -> bool:
        """Resolve whether a focus grant should draw the keyboard ring.

        SINGLE interpretation site for focus-ring modality (4.2.4): the
        source of truth is the input device (``_last_input_keyboard`` —
        ``MouseButtonPress`` → ``False``, ``KeyPress`` → ``True``);
        ``reason`` is only a documented hint and is intentionally ignored.
        Real mouse clicks reset the flag to ``False`` via the app filter
        *before* ``FocusIn``, so ``Mouse`` → ``False`` automatically, while
        a programmatic ``Mouse``-steal during keyboard navigation → ``True``
        (preserves the existing ring-preserve safeguard).  Qt-generated
        ``Tab``/``ActiveWindow``/``Other`` (focus proxy steals, fade
        re-shows, window activation) on a mouse history → ``False`` —
        that is the fix.
        """
        _ = reason
        return bool(last_input_keyboard)

    def is_keyboard_focus(
        self, reason: Qt.FocusReason, *, _last_input: bool | None = None
    ) -> bool:
        """Return ``True`` if *reason*'s focus grant should draw the ring.

        ``_last_input`` is a test seam: when given it is used instead of
        the live ``_last_input_keyboard`` flag, so the full reason matrix
        is unit-testable without a ``QApplication``.
        """
        if _last_input is not None:
            return NavigationManager.resolve(reason, _last_input)
        return NavigationManager.resolve(reason, self._last_input_keyboard)

    @property
    def _last_keyboard_focus(self) -> QWidget | None:
        ref = self._last_keyboard_focus_ref
        return ref() if ref is not None else None

    @_last_keyboard_focus.setter
    def _last_keyboard_focus(self, widget: QWidget | None) -> None:
        if widget is None:
            self._last_keyboard_focus_ref = None
            return
        try:
            self._last_keyboard_focus_ref = weakref.ref(widget)
        except TypeError:
            self._last_keyboard_focus_ref = None

    def last_keyboard_focus(self) -> QWidget | None:
        """Return the last widget that received focus via keyboard
        (arrow/Tab/OtherFocusReason), or ``None``.

        Used by flyouts to determine whether the trigger was
        keyboard-activated (ring should show inside) vs mouse-activated
        (ring should not).
        """
        w = self._last_keyboard_focus
        if w is not None and not shiboken6.isValid(w):  # type: ignore[attr-defined]
            self._last_keyboard_focus = None
            return None
        return w

    # ------------------------------------------------------------------
    # Canonical navigation model: layers -> regions -> controls
    # ------------------------------------------------------------------

    @property
    def layers(self) -> tuple[NavigationNode, ...]:
        """Live layers bottom-to-top (base surfaces and transient layers)."""
        prune_stale_layers(self)
        return tuple(self._navigation_layers)

    @property
    def top_layer(self) -> NavigationNode | None:
        """The top live layer, or ``None``."""
        prune_stale_layers(self)
        return self._navigation_layers[-1] if self._navigation_layers else None

    def _deactivate_sub_target(self, widget_id: int) -> None:
        entry = self._active_sub_targets.pop(widget_id, None)
        if entry is None:
            return
        _name, on_leave = entry
        if callable(on_leave):
            try:
                on_leave()
            except Exception:
                logger.exception("painted sub-target on_leave raised")

    def _activate_sub_target(
        self,
        widget: QWidget,
        name: str,
        on_enter: Callable[[], object] | None,
        on_leave: Callable[[], object] | None,
    ) -> None:
        self._deactivate_sub_target(id(widget))
        self._active_sub_targets[id(widget)] = (name, on_leave)
        if callable(on_enter):
            try:
                on_enter()
            except Exception:
                logger.exception("painted sub-target on_enter raised")

    def _clear_active_sub_targets(self, keep_widget: QWidget | None = None) -> None:
        keep = id(keep_widget) if keep_widget is not None else None
        for widget_id in list(self._active_sub_targets):
            if widget_id != keep:
                self._deactivate_sub_target(widget_id)

    def _register_declared_node(self, node: NavigationNode) -> NavigationNode:
        prune_stale_layers(self)
        self._clear_active_sub_targets()
        stack = self._navigation_layers
        owner = node.owner
        replaced = [
            existing
            for existing in stack
            if existing.owner is owner and existing.kind == node.kind
        ]
        stack[:] = [
            existing
            for existing in stack
            if not (existing.owner is owner and existing.kind == node.kind)
        ]
        if node.kind == "base":
            insert_at = 0
            while insert_at < len(stack) and stack[insert_at].kind == "base":
                insert_at += 1
            stack.insert(insert_at, node)
            node.parent = None
        else:
            node.parent = stack[-1] if stack else None
            stack.append(node)
        for existing in replaced:
            if not self._realign.replace_base_layer(existing, node, owner):
                self._realign.cancel_if_layer_removed(existing, existing.owner)
        self._install_event_filter()
        nav_debug(
            "[nav] declare_surface %s kind=%s regions=%d depth=%d",
            node.layer_id,
            node.kind,
            len(node.regions),
            len(stack),
        )
        if node.kind != "base" and node.attachment is None:
            focus_node_first(
                node, reason=self.current_focus_reason(), manager=self
            )
        return node

    def declare_surface(
        self,
        owner: QWidget | NavSurface,
        regions: Iterable[NavigationRegion] | NavSurface = (),
        *,
        kind: str = "base",
        opener: QWidget | None = None,
        on_close: Callable[[], object] | None = None,
        alive_check: Callable[..., bool] | None = None,
    ) -> NavigationNode:
        """Declare a base surface (or other node kind) of the canonical model.

        Accepts either the legacy ``(owner, [NavigationRegion, ...])`` form or
        a canonical :class:`NavSurface` (as ``owner`` or as ``regions``);
        canonical surfaces derive geometry edges, occlusion, scroll scopes,
        CSD title-bar focus and opener/Escape handling from their declaration.
        """
        surface: NavSurface | None = None
        if isinstance(owner, NavSurface):
            surface = owner
        elif isinstance(regions, NavSurface):
            surface = regions
        if surface is not None:
            node = node_from_surface(
                surface,
                on_close=on_close,
                alive_check=alive_check,
            )
            if opener is not None and node.opener is None:
                node.opener = opener
            return self._register_declared_node(node)
        assert isinstance(owner, QWidget)
        node = NavigationNode(
            owner,
            kind,
            regions=tuple(regions),  # type: ignore[arg-type]
            opener=opener,
            on_close=on_close,
            alive_check=alive_check,
        )
        return self._register_declared_node(node)

    def declare_nav_surface(self, surface: NavSurface) -> NavigationNode:
        """Declare a canonical :class:`NavSurface` (documented entry point)."""
        return self.declare_surface(surface)

    def push_nav_surface(self, surface: NavSurface) -> NavigationNode:
        """Push a canonical transient/modal :class:`NavSurface` layer."""
        return self.push_layer(surface)

    def claim_widget(self, widget: QWidget) -> NavClaim | None:
        """Resolve *widget* to its owning layer/region/control claim."""
        return _claim_widget(widget, self)

    def widget_owner_node(self, widget: QWidget) -> NavigationNode | None:
        """Return the navigation layer that owns *widget*, or ``None``."""
        return _widget_owner_node(widget, self)

    def widget_region_id(self, widget: QWidget) -> str | None:
        """Return the declared region id that owns *widget*, or ``None``."""
        return _widget_region_id(widget, self)

    def push_layer(
        self,
        node_or_owner: NavigationNode | QWidget | NavSurface,
        *,
        regions: Iterable[NavigationRegion] | NavSurface | None = None,
        kind: str = "popup",
        opener: QWidget | None = None,
        on_close: Callable[[], object] | None = None,
        alive_check: Callable[..., bool] | None = None,
    ) -> NavigationNode:
        """Push a transient (or modal) layer and move focus into it.

        Pushing an owner already in the stack is idempotent and returns the
        existing node.  The current usable focus is saved as the opener unless
        supplied and restored when the layer is popped.  A canonical
        :class:`NavSurface` may be passed as ``node_or_owner`` or ``regions``.
        """
        prune_stale_layers(self)
        self._clear_active_sub_targets()
        surface: NavSurface | None = None
        if isinstance(node_or_owner, NavSurface):
            surface = node_or_owner
        elif isinstance(regions, NavSurface):
            surface = regions
        if isinstance(node_or_owner, NavigationNode) and surface is None:
            node = node_or_owner
        elif surface is not None:
            node = node_from_surface(
                surface,
                on_close=on_close,
                alive_check=alive_check,
            )
            if opener is not None and node.opener is None:
                node.opener = opener
        else:
            assert not isinstance(node_or_owner, NavSurface)
            assert isinstance(node_or_owner, QWidget)
            region_tuple = (
                tuple(regions)  # type: ignore[arg-type]
                if regions is not None
                else (NavigationRegion(layout="rows", container=node_or_owner),)
            )
            node = NavigationNode(
                node_or_owner,
                kind,
                regions=region_tuple,
                opener=opener,
                on_close=on_close,
                alive_check=alive_check,
            )
        for existing in self._navigation_layers:
            if existing.owner is node.owner:
                return existing
        if node.opener is None:
            current = QApplication.focusWidget()
            if is_usable_focus_target(current):
                node.opener = current
        stack = self._navigation_layers
        node.parent = stack[-1] if stack else None
        stack.append(node)
        self._layer_reclaim_pending = False
        self._install_event_filter()
        nav_debug(
            "[nav] push %s kind=%s depth=%d opener=%s",
            node.layer_id,
            node.kind,
            len(stack),
            widget_label(node.opener),
        )
        if node.attachment is None:
            focus_node_first(
                node, reason=self.current_focus_reason(), manager=self
            )
        return node

    def pop_layer(
        self,
        node_or_owner: NavigationNode | QWidget | None = None,
    ) -> bool:
        """Pop the top layer (or a named top node/owner); LIFO.

        Runs the close callback, then restores the opener or the previous
        layer's active/first control.  A dead owner is removed safely.
        """
        if not shiboken6.isValid(self):  # type: ignore[attr-defined]
            return False
        stack = self._navigation_layers
        if not stack:
            return False
        target: NavigationNode | None
        if node_or_owner is None:
            target = stack[-1]
        elif isinstance(node_or_owner, NavigationNode):
            target = next(
                (layer for layer in reversed(stack) if layer is node_or_owner),
                None,
            )
        else:
            target = next(
                (layer for layer in reversed(stack) if layer.owner is node_or_owner),
                None,
            )
        if target is None or stack[-1] is not target:
            return False
        self._realign.cancel_if_layer_removed(target, target.owner)
        self._clear_active_sub_targets()
        stack.pop()
        if self._layer_reclaim_pending:
            self._layer_reclaim_pending = False
        prune_stale_layers(self, restore_focus=False)
        callback = target.on_close
        if callable(callback):
            try:
                callback()
            except Exception:
                logger.exception(
                    "Navigation layer close callback raised for %s", target.layer_id
                )
        restore_focus_after_node_removed(self, target)
        nav_debug(
            "[nav] pop %s kind=%s depth=%d",
            target.layer_id,
            target.kind,
            len(self._navigation_layers),
        )
        return True

    @staticmethod
    def _normalize_side(side: str | None) -> str:
        side_norm = (side or "below").lower().strip()
        if side_norm not in ("above", "below", "left", "right"):
            side_norm = "below"
        return side_norm

    def link(self, owner: QWidget, flyout: QWidget, side: str = "below") -> None:
        """Record *flyout* as *owner*'s side-bound continuation on *side*.

        This registry is side metadata read by canonical surfaces
        (``Surface._navigation_layer_regions`` maps the bound side to an
        ``opener`` edge) and by the retained ``bind_flyout`` helpers; the
        canonical layer stack owns key dispatch.
        """
        side_norm = self._normalize_side(side)
        if isinstance(owner, QObject):
            owner.destroyed.connect(lambda _obj=None, o=owner: self._forget_owner(o))
        if isinstance(flyout, QObject):
            flyout.destroyed.connect(lambda _obj=None, f=flyout: self._forget_flyout(f))
        self._extensions.setdefault(owner, {})[side_norm] = flyout
        self._flyout_side[flyout] = side_norm

    def link_group(self, group: QWidget, flyout: QWidget, side: str = "below") -> None:
        """Record *flyout* as side metadata for every focusable member of *group*.

        A member resolves the side metadata through :meth:`extension_for` by
        walking its parent chain.
        """
        side_norm = self._normalize_side(side)
        if isinstance(group, QObject):
            group.destroyed.connect(lambda _obj=None, g=group: self._forget_owner(g))
        if isinstance(flyout, QObject):
            flyout.destroyed.connect(lambda _obj=None, f=flyout: self._forget_flyout(f))
        self._group_extensions.setdefault(group, {})[side_norm] = flyout
        self._flyout_side[flyout] = side_norm

    def unlink(self, owner: QWidget, side: str | None = None) -> None:
        """Drop *owner*'s link(s) — one *side*, or all when *side* is None."""
        by_side = self._extensions.get(owner)
        if by_side is None:
            return
        if side is None:
            dropped = list(by_side.values())
            self._extensions.pop(owner, None)
        else:
            side_norm = self._normalize_side(side)
            dropped = [by_side.pop(side_norm)] if side_norm in by_side else []
            if not by_side:
                self._extensions.pop(owner, None)
        for flyout in dropped:
            if flyout is not None and self._extension_owners.get(flyout) is owner:
                self._extension_owners.pop(flyout, None)

    def _forget_flyout(self, flyout: QWidget) -> None:
        """Purge a destroyed flyout from every registry it appears in."""
        for registry in (self._extensions, self._group_extensions):
            for owner, by_side in list(registry.items()):
                for side, linked in list(by_side.items()):
                    if linked is flyout:
                        by_side.pop(side, None)
                if not by_side:
                    registry.pop(owner, None)
        self._extension_owners.pop(flyout, None)
        self._flyout_side.pop(flyout, None)

    def _forget_owner(self, owner: QWidget) -> None:
        for registry in (self._extensions, self._group_extensions):
            registry.pop(owner, None)

    def extension_for(self, owner: QWidget, side: str) -> QWidget | None:
        """Return *owner*'s linked flyout for *side*, if registered, valid and
        currently visible — else ``None``.

        Resolution order: the owner's own per-side link first, then a
        group-level link found by walking *owner*'s parent chain (see
        :meth:`link_group`).  Also stamps *owner* as the flyout's current
        :meth:`extension_owner`.
        """
        side_norm = self._normalize_side(side)
        flyout = (self._extensions.get(owner) or {}).get(side_norm)
        if flyout is None:
            parent = owner.parentWidget()
            while parent is not None:
                flyout = (self._group_extensions.get(parent) or {}).get(side_norm)
                if flyout is not None:
                    break
                parent = parent.parentWidget()
        if flyout is None or not shiboken6.isValid(flyout):  # type: ignore[attr-defined]
            return None
        if not flyout.isVisible():
            return None
        self._extension_owners[flyout] = owner
        return flyout

    def extension_owner(self, flyout: QWidget) -> QWidget | None:
        """Return the widget *flyout* was linked to, if still valid and visible."""
        owner = self._extension_owners.get(flyout)
        if owner is None:
            return None
        if not shiboken6.isValid(owner) or not owner.isVisible():  # type: ignore[attr-defined]
            return None
        return owner

    # ------------------------------------------------------------------
    # Host-retained bindings: side metadata for canonical surfaces.
    # ------------------------------------------------------------------

    def bind_flyout(
        self,
        anchor: QWidget,
        flyout: QWidget,
        *,
        side: str = "below",
        mode: str = "preview",
    ) -> None:
        """Bind *anchor* → *flyout* side metadata for canonical surfaces.

        *side* is the visual side (``"above"|"below"|"left"|"right"``);
        *mode* is recorded for diagnostics.  Canonical surfaces read
        :meth:`flyout_side` to map the bound side to an ``opener`` edge.
        """
        side_norm = self._normalize_side(side)
        # Для дебага — читается в логах/инспекторе
        try:
            flyout._nav_side = side_norm  # type: ignore[attr-defined]
            flyout._nav_mode = mode  # type: ignore[attr-defined]
        except Exception:
            pass
        self.link(anchor, flyout, side_norm)

    def bind_group_flyout(
        self,
        group: QWidget,
        flyout: QWidget,
        *,
        side: str = "below",
        mode: str = "preview",
    ) -> None:
        """Bind *group* → *flyout* side metadata for every focusable member.

        A member resolves the side metadata through :meth:`extension_for`
        by walking its parent chain; see :meth:`link_group`.
        """
        side_norm = self._normalize_side(side)
        try:
            flyout._nav_side = side_norm  # type: ignore[attr-defined]
            flyout._nav_mode = mode  # type: ignore[attr-defined]
        except Exception:
            pass
        self.link_group(group, flyout, side_norm)

    def flyout_side(self, flyout: QWidget) -> str | None:
        # Сначала императивный bind_flyout, затем декларативный _nav_side на классе
        side = self._flyout_side.get(flyout)
        if side is not None:
            return side
        return getattr(flyout, "_nav_side", None)

    def _track_keyboard_focus(self, widget: QWidget) -> None:
        try:
            if getattr(widget, "_keyboard_focus", False):
                if widget not in self._keyboard_focus_registry:
                    self._keyboard_focus_registry.add(widget)
                    try:
                        ref = weakref.ref(widget)

                        def _forget_tracked(_obj=None, r=ref) -> None:
                            alive = r()
                            if alive is not None:
                                self._keyboard_focus_registry.discard(alive)

                        widget.destroyed.connect(_forget_tracked)  # type: ignore[attr-defined]
                    except Exception:
                        pass
            else:
                self._keyboard_focus_registry.discard(widget)
        except Exception:
            pass

    def _clear_stale_keyboard_focus(self, keep: QWidget | None) -> None:
        for w in list(self._keyboard_focus_registry):
            if w is keep:
                continue
            try:
                if not shiboken6.isValid(w):  # type: ignore[attr-defined]
                    self._keyboard_focus_registry.discard(w)
                    continue
                if getattr(w, "_keyboard_focus", False):
                    w._keyboard_focus = False  # type: ignore[attr-defined]
                    self._keyboard_focus_registry.discard(w)
                    try:
                        w.update()
                    except Exception:
                        pass
                else:
                    self._keyboard_focus_registry.discard(w)
            except Exception:
                try:
                    self._keyboard_focus_registry.discard(w)
                except Exception:
                    pass

    def _sync_keyboard_focus_registry(self, widget: QWidget | None) -> None:
        if widget is None:
            return
        try:
            if not shiboken6.isValid(widget):  # type: ignore[attr-defined]
                self._keyboard_focus_registry.discard(widget)
                return
        except Exception:
            return
        self._track_keyboard_focus(widget)

    def _is_declared_navigation_control(self, widget: QWidget) -> bool:
        """Whether *widget* is explicitly declared in any live navigation layer."""
        from .navigation_model import _resolve_node_regions, prune_stale_layers

        try:
            prune_stale_layers(self, restore_focus=False)
            for node in list(self._navigation_layers):
                try:
                    if not node.is_alive():
                        continue
                    for resolved in _resolve_node_regions(node):
                        for row in resolved.rows:
                            for control in row:
                                if id(control) in resolved.painted_sub_ids:
                                    continue
                                if control.widget is widget:
                                    return True
                except Exception:
                    continue
        except Exception:
            return False
        return False

    def _redirect_scroll_pane_focus(self, pane: QWidget, reason) -> bool:
        """Move focus from an undeclared scroll pane to the nearest real control."""
        if getattr(self, "_scroll_focus_redirecting", False):
            return False
        ref_x: float | None = None
        ref_y: float | None = None
        if reason == Qt.FocusReason.MouseFocusReason:
            pos = self._realign.last_click_pos
            if isinstance(pos, QPoint):
                ref_x, ref_y = float(pos.x()), float(pos.y())
        if ref_x is None or ref_y is None:
            try:
                center = pane.mapToGlobal(pane.rect().center())
                ref_x, ref_y = float(center.x()), float(center.y())
            except RuntimeError:
                return False
        candidates: list[QWidget] = []
        try:
            children = pane.findChildren(QWidget)
        except RuntimeError:
            children = []
        for child in children:
            try:
                if child.isVisible() and accepts_navigation_focus(child):
                    candidates.append(child)
            except RuntimeError:
                continue
        if not candidates:
            try:
                window = pane.window()
            except RuntimeError:
                window = None
            if window is not None:
                for child in window.findChildren(QWidget):
                    if child is pane:
                        continue
                    try:
                        if child.isVisible() and accepts_navigation_focus(child):
                            candidates.append(child)
                    except RuntimeError:
                        continue
        if not candidates:
            return False

        def _distance(widget: QWidget) -> float:
            try:
                center = widget.mapToGlobal(widget.rect().center())
            except Exception:
                return float("inf")
            return float((center.x() - ref_x) ** 2 + (center.y() - ref_y) ** 2)

        target = min(candidates, key=_distance)
        previous_cause = self._active_focus_cause_override
        self._active_focus_cause_override = "scroll-pane-redirect"
        self._scroll_focus_redirecting = True
        try:
            target.setFocus(reason)
        except RuntimeError:
            return False
        finally:
            self._scroll_focus_redirecting = False
            self._active_focus_cause_override = previous_cause
        return True

    @staticmethod
    def _is_ring_capable(widget: QWidget) -> bool:
        if not isinstance(widget, QWidget):
            return False
        try:
            if not shiboken6.isValid(widget):  # type: ignore[attr-defined]
                return False
        except Exception:
            return False
        if is_scroll_pane(widget):
            return False
        return hasattr(widget, "_keyboard_focus") or accepts_keyboard_focus(widget)

    @staticmethod
    def _widget_owns_idle_key(widget: QWidget, key: int | None) -> bool:
        if key is None:
            return False
        try:
            from .navigation_model import (
                ControlCapability,
                _control_declaration_for,
            )

            declaration = _control_declaration_for(widget)
            caps = declaration.capabilities
            return (
                ControlCapability.DECLARED_KEYS in caps
                and int(key) in declaration.idle_keys
            )
        except Exception:
            return False

    def _sync_ring_on_modality_change(self, key: int | None = None) -> None:
        """Re-evaluate the focused ring-capable control after a device switch.

        FocusIn normally sets ``_keyboard_focus``, but changing the input device
        without moving Qt focus fires no FocusIn. ``_last_focus_reason`` keeps
        the raw focus-grant reason; only the ring gate follows device modality.
        """
        try:
            app = QApplication.instance()
            if app is None:
                return
            widget = QApplication.focusWidget()
        except Exception:
            return
        if widget is None or not isinstance(widget, QWidget):
            return
        if not self._is_ring_capable(widget) or not hasattr(widget, "_keyboard_focus"):
            return
        if getattr(widget, "_pointer_select_armed", False):
            return
        # A widget-owned idle arrow (timeline scrub, page scroll) is its own
        # command, not keyboard focus navigation; keep the pointer ring state
        # (test_nav_click_origin pins the idle-arrow exception).
        if self._widget_owns_idle_key(widget, key):
            return
        desired = NavigationManager.resolve(
            getattr(widget, "_last_focus_reason", None)
            or Qt.FocusReason.OtherFocusReason,
            self._last_input_keyboard,
        )
        current = bool(getattr(widget, "_keyboard_focus", False))
        if desired and not current:
            widget._keyboard_focus = True  # type: ignore[attr-defined]
            self._clear_stale_keyboard_focus(widget)
            self._track_keyboard_focus(widget)
            self._last_keyboard_focus = widget
            try:
                widget.update()
            except Exception:
                # A widget torn down between focusWidget() and repaint cannot
                # repaint; its ring state is already cleared by destruction.
                pass
        elif desired:
            self._clear_stale_keyboard_focus(widget)
            self._track_keyboard_focus(widget)
        elif current:
            widget._keyboard_focus = False  # type: ignore[attr-defined]
            self._keyboard_focus_registry.discard(widget)
            try:
                widget.update()
            except Exception:
                # A widget torn down between focusWidget() and repaint cannot
                # repaint; its ring state is already cleared by destruction.
                pass

    # ------------------------------------------------------------------
    # Event filter
    # ------------------------------------------------------------------

    def _install_event_filter(self) -> None:
        if self._event_filter_installed:
            return
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
            self._event_filter_installed = True
            if not getattr(self, "_focus_scroll_connected", False):
                # QApplication.instance() is stubbed as QCoreApplication; focusChanged is a QGuiApplication signal.
                # The contract's Visible-focus rule: EVERY focus change scrolls the panes that can bring the control into
                # view. Arrow moves already do it through `_ensure_visible`; a Tab/Backtab move is Qt's own focus chain and
                # calls nothing, so focus reached a control the page had not scrolled to (measured 2026-12-04: the queue
                # card's pin, pane range 113, path Backtab/Backtab/Down/Backtab, `not-scrolled`).
                app.focusChanged.connect(self._scroll_focus_into_view)  # type: ignore[attr-defined]
                self._focus_scroll_connected = True

    def _scroll_focus_into_view(self, _old, new) -> None:
        """Bring the newly focused control into view in every ancestor pane that can scroll (contract §5).

        Re-entrancy guarded: `_ensure_visible` scrolls ancestor panes, a scroll runs layout, and a layout can move focus
        again - which came back here as another focus change and, on a page with a queue list inside a scrolled card
        (measured 2026-12-07), ran the chain until Python's recursion limit and aborted the press that was closing a
        flyout. Bringing a widget into view is idempotent: the inner call has nothing to add.

        Keyboard reasons only (Tab/Backtab/Shortcut, recorded by the FocusIn
        filter above, which runs before this signal): a pointer-driven focus
        change needs no scroll help - the user clicked what they can see -
        and restoring focus after a popup closes (OtherFocusReason) used to
        shove the page by the ensure-visible margin on every combobox close
        (reported 2026-12-13). No recorded reason (a direct call) scrolls, as before.
        """
        if new is None or getattr(self, "_focus_scrolling", False):
            return
        reason = getattr(self, "_pending_focus_reason", None)
        self._pending_focus_reason = None
        if reason is not None and reason not in (
            Qt.FocusReason.TabFocusReason,
            Qt.FocusReason.BacktabFocusReason,
            Qt.FocusReason.ShortcutFocusReason,
        ):
            return
        self._focus_scrolling = True
        try:
            from .nav_rows import ensure_visible_widget as _ensure_visible

            _ensure_visible(new)
        except Exception:
            return
        finally:
            self._focus_scrolling = False

    def _uninstall_event_filter(self) -> None:
        if not self._event_filter_installed:
            return
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
            if getattr(self, "_focus_scroll_connected", False):
                try:
                    app.focusChanged.disconnect(self._scroll_focus_into_view)  # type: ignore[attr-defined]
                except Exception:
                    pass
                self._focus_scroll_connected = False
        self._event_filter_installed = False

    def current_key_modifiers(self) -> Qt.KeyboardModifier:
        """Modifiers of the KeyPress currently being dispatched, if any."""
        return self._active_key_modifiers

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.KeyPress:
            previous = self._active_key_modifiers
            modifiers_fn = getattr(event, "modifiers", None)
            self._active_key_modifiers = (
                modifiers_fn()
                if callable(modifiers_fn)
                else Qt.KeyboardModifier.NoModifier
            )
            try:
                return self._event_filter_body(obj, event)
            finally:
                self._active_key_modifiers = previous
        return self._event_filter_body(obj, event)

    def _event_filter_body(self, obj, event) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            for observer in tuple(self._key_observers):
                try:
                    if observer(event):
                        return True
                except Exception:
                    logger.exception("navigation key observer raised")
                    continue
        if event.type() == QEvent.Type.FocusIn:
            # Track the last widget that received focus via keyboard
            # (OtherFocusReason / TabFocusReason / ActiveWindowFocusReason)
            # so flyouts can query it at open time.
            reason = event.reason()
            # FocusIn precedes the focusChanged signal, so this is the reason
            # _scroll_focus_into_view gates on when the signal arrives.
            self._pending_focus_reason = reason
            widget = obj if isinstance(obj, QWidget) else None
            if (
                widget is not None
                and is_scroll_pane(widget)
                and not self._scroll_focus_redirecting
                and not self._is_declared_navigation_control(widget)
                and self._redirect_scroll_pane_focus(widget, reason)
            ):
                return False
            if widget is not None:
                self._record_focus_trace(widget, reason)
            _debug = nav_debug_enabled()
            if widget is not None:
                self._clear_active_sub_targets(keep_widget=widget)
            if reason in (
                Qt.FocusReason.MouseFocusReason,
                Qt.FocusReason.MenuBarFocusReason,
            ):
                # Mouse click — clear keyboard focus tracking so flyouts
                # opened from mouse don't show the ring inside.
                # Manager-level ring-preserve: don't clear on programmatic
                # Mouse steals while navigating via keyboard (last_input True)
                # — those steals would otherwise evaporate the ring globally
                # (e.g. ColorSettingsButton -> Capture Ring Mouse, log 19:17:06).
                # Real mouse clicks have already flipped last_input to False via
                # MouseButtonPress, so they still clear.
                if not self._last_input_keyboard:
                    self._last_keyboard_focus = None
            elif widget is not None:
                if self._is_ring_capable(widget):
                    self._last_keyboard_focus = widget
                # Invariant: никогда не может быть двух колец — чистим
                # stale _keyboard_focus на всех остальных виджетах, иначе
                # Button.focusOut может не успеть (асинхронный paint) и
                # останется два hasFocus+_keyboard_focus в одном кадре.
                self._clear_stale_keyboard_focus(widget)
                self._track_keyboard_focus(widget)
                # Button's own focusInEvent sets _keyboard_focus after this app filter;
                # sync after that handler has run.
                try:
                    QTimer.singleShot(0, lambda w=widget: self._sync_keyboard_focus_registry(w))
                except Exception:
                    pass
                # Focus moved for a real keyboard-ish reason (arrow
                # navigation, Tab, programmatic OtherFocusReason) -- the
                # click that set realign_pending, if any, has already been
                # superseded by legitimate focus movement, so the next
                # arrow press should navigate from here, not jump back to
                # the click point. Non-gesture grants (window activation,
                # popup focus) are not a focus gesture on the widget, so a
                # click origin captured just before activation survives.
                if reason not in _NON_GESTURE_FOCUS_REASONS:
                    self._realign.realign_pending = False
            # Global evaporation guard: if keyboard navigation is active but
            # this FocusIn left no widget with ring, force ring on the new
            # focus (covers any future widget that might still steal with
            # MouseFocusReason despite per-widget grab_focus=False fixes).
            try:
                if self._last_input_keyboard and widget is not None and hasattr(widget, "_keyboard_focus"):
                    if not getattr(widget, "_keyboard_focus", False):
                        has_ring = False
                        for w in list(self._keyboard_focus_registry):
                            try:
                                if w is not widget and w.hasFocus() and getattr(w, "_keyboard_focus", False):
                                    has_ring = True
                                    break
                            except Exception:
                                continue
                        if not has_ring:
                            widget._keyboard_focus = True  # type: ignore[attr-defined]
                            self._track_keyboard_focus(widget)
                            try:
                                widget.update()
                            except Exception:
                                pass
                            if _debug:
                                nav_debug(
                                    "[nav] global ring-preserve forced _keyboard_focus True on %s",
                                    widget_label(widget),
                                )
            except Exception:
                pass
            # Canonical layers guard focus: a foreign FocusIn outside the
            # top layer owner in the same window is reclaimed.
            if widget is not None:
                layer = top_focus_guard_node(self)
                if layer is not None and layer.owner is not None:
                    try:
                        same_window = widget.window() is layer.owner.window()
                    except RuntimeError:
                        same_window = False
                    if same_window:
                        inside = widget_inside_node(layer, widget)
                        if inside:
                            layer.active_focus = widget
                        elif getattr(self, "_focus_guard_return_target", None) is not widget:
                            active = layer.active_focus
                            owns_focus = active is not None and widget_inside_node(
                                layer, active
                            )
                            if owns_focus:
                                schedule_node_focus_reclaim(self, layer)
            return False  # never consume FocusIn

        if event.type() == QEvent.Type.FocusOut:
            # Убрали фокус (например, Esc закрыл флайаут, фокус ушел в None
            # или на контейнер) — stale _keyboard_focus на старом виджете
            # иначе останется висеть кольцом без hasFocus (но paint все равно
            # может его показать в следующем кадре до Button.focusOut).
            _w = obj if isinstance(obj, QWidget) else None
            if _w is not None:
                self._deactivate_sub_target(id(_w))
            if _w is not None and getattr(_w, "_keyboard_focus", False):
                # Button.focusOutEvent тоже чистит, но дублируем на уровне
                # менеджера чтобы покрыть не-Button фокусабельные виджеты.
                try:
                    _w._keyboard_focus = False  # type: ignore[attr-defined]
                    self._keyboard_focus_registry.discard(_w)
                    _w.update()
                except Exception:
                    pass
            return False

        if event.type() == QEvent.Type.MouseButtonPress:
            # A mouse click anywhere must kill the keyboard focus ring even
            # when it doesn't change focus at all (clicking the already-
            # focused widget again, or clicking a non-focusable area) — in
            # both cases no FocusIn/FocusOut fires, so the ring-suppression
            # in Button.focusInEvent never runs on its own.
            self._last_input_keyboard = False
            self._pending_click_trace_seq = None
            pos_fn = getattr(event, "globalPosition", None)
            if pos_fn is not None:
                try:
                    _pt = pos_fn().toPoint()
                except Exception:
                    _pt = None
                if isinstance(_pt, QPoint):
                    clicked_at = None
                    try:
                        clicked_at = QApplication.widgetAt(_pt)
                    except Exception:
                        clicked_at = None
                    if clicked_at is None and isinstance(obj, QWidget):
                        try:
                            local = obj.mapFromGlobal(_pt)
                            if obj.rect().contains(local):
                                child = obj.childAt(local)
                                clicked_at = child if child is not None else obj
                        except Exception:
                            clicked_at = None
                    self._realign.record_click(self, _pt, clicked_at)
                    try:
                        event_timestamp = int(event.timestamp())
                    except Exception:
                        event_timestamp = 0
                    self._record_click_trace(
                        obj, _pt, clicked_at, event_timestamp
                    )
                else:
                    self._realign.cancel()
            focused = QApplication.focusWidget()
            if focused is not None:
                changed = False
                if getattr(focused, "_keyboard_focus", False):
                    focused._keyboard_focus = False  # type: ignore[attr-defined]
                    try:
                        self._keyboard_focus_registry.discard(focused)
                    except Exception:
                        pass
                    changed = True
                if changed:
                    focused.update()
            # Инвариант одного кольца: клик мышью должен погасить все
            # stale кольца, а не только на focused (фокус мог уйти в None).
            self._clear_stale_keyboard_focus(focused)
            self._last_keyboard_focus = None
            return False  # never consume MouseButtonPress

        if event.type() == QEvent.Type.Shortcut:
            # A shortcut activation is keyboard input by definition, but it
            # never reaches the KeyPress branch below: QShortcutMap resolves
            # the chord inside QApplication::notify's prologue, so only the
            # resulting QShortcutEvent is delivered. Without this, a surface
            # opened by a chord inherits the PREVIOUS device (measured
            # 2026-10-22: mouse click → ctrl+F1 left the flag False and the
            # opened Help window came up without a ring, while the same window
            # opened from the menu carried one it should not have).
            modality_changed = not self._last_input_keyboard
            self._last_input_keyboard = True
            if modality_changed:
                self._sync_ring_on_modality_change()
            return False

        if event.type() == QEvent.Type.Hide or event.type() == QEvent.Type.Close:
            prune_stale_layers(self, restore_focus=True)
            return False

        if event.type() != QEvent.Type.KeyPress:
            return False

        key = event.key()
        if key in _MODIFIER_KEYS:
            # A bare modifier press is not keyboard navigation (see
            # ``_MODIFIER_KEYS``) — leave the input modality unchanged so a
            # Ctrl-held window move / screenshot never lights the focus ring.
            return False
        if self._is_propagated_key_event(obj, event, key):
            propagated_result = self._handle_key_press(obj, event, key)
            return False if propagated_result is None else bool(propagated_result)
        self._remember_key_press(obj, event, key)
        trace = self._begin_key_trace(event, key)
        result: bool | None = None
        try:
            result = self._handle_key_press(obj, event, key)
            return False if result is None else bool(result)
        finally:
            self._finish_key_trace(trace, result)

    def _handle_key_press(self, obj, event, key: int) -> bool | None:
        modality_changed = not self._last_input_keyboard
        self._last_input_keyboard = True
        _debug = nav_debug_enabled()
        receiver = obj if isinstance(obj, QWidget) else None
        realigned = False
        if key in _ARROWS and self._realign.realign_pending:
            self._realign.realign_pending = False
            direction = _ARROW_DIRECTIONS.get(Qt.Key(key))
            realigned = self._realign.realign_to_last_click(
                self, direction=direction, key=key
            )
            if realigned:
                outcome = self._realign.last_realign_outcome
                if outcome in (
                    "transition",
                    "contained_consume",
                    "free_consume",
                ):
                    self._trace_realign_context()
                if outcome == "transition":
                    self._trace_key_result("consumed")
                    self._trace_key_step(
                        "route",
                        "policy",
                        policy="realign:transition",
                        direction=direction,
                        target=widget_ref(QApplication.focusWidget()),
                    )
                    if _debug:
                        nav_debug(
                            "[nav] %s realigned one map transition", _key_name(key)
                        )
                    if modality_changed:
                        self._sync_ring_on_modality_change(key)
                    return True
                if outcome == "contained_consume":
                    self._trace_key_result("consumed")
                    self._trace_key_step(
                        "route",
                        "policy",
                        policy="realign:contained_consume",
                        direction=direction,
                        target=widget_ref(QApplication.focusWidget()),
                    )
                    self._trace_key_miss("contained control consumed without move")
                    if _debug:
                        nav_debug(
                            "[nav] %s realign kept containing control", _key_name(key)
                        )
                    if modality_changed:
                        self._sync_ring_on_modality_change(key)
                    return True
                if outcome == "free_consume":
                    self._trace_key_result("consumed")
                    self._trace_key_step(
                        "route",
                        "policy",
                        policy="realign:free_consume",
                        direction=direction,
                    )
                    selection = None
                    if self._active_key_trace is not None:
                        selection = self._active_key_trace.get("selection")
                    if isinstance(selection, dict) and selection.get("reason"):
                        self._trace_key_miss(
                            _selection_miss_text(selection.get("reason"))
                        )
                    else:
                        self._trace_key_miss("no realign target")
                    if _debug:
                        nav_debug(
                            "[nav] %s realign consumed with no target", _key_name(key)
                        )
                    return True
                if _debug:
                    nav_debug("[nav] %s realigned capability anchor", _key_name(key))
        layer_result = dispatch_canonical_key(self, event, key, receiver)
        if layer_result is None:
            self._trace_key_result("unhandled")
        elif layer_result:
            self._trace_key_result("consumed")
        else:
            self._trace_key_result("yielded")
        if layer_result is not None:
            if layer_result:
                self._realign.realign_pending = False
            if layer_result is False and realigned:
                focused = QApplication.focusWidget()
                if focused is not None:
                    result = self._realign.yield_to_native(focused, event, True)
                    if modality_changed:
                        self._sync_ring_on_modality_change(key)
                    return result
            if modality_changed:
                self._sync_ring_on_modality_change(key)
            return layer_result
        result = False
        focused = QApplication.focusWidget()
        if focused is not None:
            result = self._realign.yield_to_native(focused, event, realigned)
        if modality_changed:
            self._sync_ring_on_modality_change(key)
        return result


# ------------------------------------------------------------------
# Host-retained bindings: flyout side metadata + auto-preview controller.
# ------------------------------------------------------------------


def bind_flyout(
    anchor: QWidget,
    flyout: QWidget,
    *,
    side: str = "below",
    mode: str = "preview",
) -> None:
    """Bind *anchor* → *flyout* side metadata for canonical surfaces::

        from sli_ui_toolkit.managers import bind_flyout
        bind_flyout(btn, flyout, side="above")

    The canonical surface reads the bound side as its ``opener`` edge.
    """
    try:
        nav = NavigationManager.get_instance()
        nav.bind_flyout(anchor, flyout, side=side, mode=mode)
    except Exception:
        pass


def bind_group_flyout(
    group: QWidget,
    flyout: QWidget,
    *,
    side: str = "below",
    mode: str = "preview",
) -> None:
    """Bind *group* → *flyout* side metadata for every focusable member::

        from sli_ui_toolkit.managers import bind_group_flyout
        bind_group_flyout(group, panel, side="below")
    """
    try:
        nav = NavigationManager.get_instance()
        nav.bind_group_flyout(group, flyout, side=side, mode=mode)
    except Exception:
        pass


def bind_auto_preview(
    anchor: QWidget,
    flyout: QWidget,
    *,
    side: str = "below",
) -> None:
    """Auto-preview wiring for an anchor→flyout pair.

    Binds side metadata and installs ``_AutoPreviewController`` (hover/focus
    preview, click/focus interactive, auto-hide).  The controller owns no
    keys: the canonical flyout layer owns arrows, Enter and Escape.
    """
    from sli_ui_toolkit.ui.managers.auto_preview import bind_auto_preview as _bind

    _bind(anchor, flyout, side=side)


#: Focus grants that are NOT a gesture on the widget itself: the pointer
#: pressed it (or a menu/popup did), or the window handed focus back on
#: activation. Deliberately separate from the ring question
#: (:meth:`NavigationManager.resolve` — input DEVICE at the moment of the
#: grant): a Tab/programmatic grant is a focus the user asked for even when
#: the last input device was a mouse, while a press on the widget is not.
_NON_GESTURE_FOCUS_REASONS = frozenset(
    {
        Qt.FocusReason.MouseFocusReason,
        Qt.FocusReason.MenuBarFocusReason,
        Qt.FocusReason.PopupFocusReason,
        Qt.FocusReason.ActiveWindowFocusReason,
    }
)


def resolve_gesture_focus(reason: Qt.FocusReason | None) -> bool:
    """Whether *reason* is a focus the user asked for ON this widget.

    Used where the difference is functional, not cosmetic: a ComboBox popup
    open/close cycle must leave focus exactly where the opening gesture found
    it, so a grant made by the press that opened the list does not count as
    deliberate focus (see ``_DropdownOverlay._restore_focus_policies``).
    Unknown reason → ``False``: do not grant focus back on a guess.
    """
    return reason is not None and reason not in _NON_GESTURE_FOCUS_REASONS


def resolve_keyboard_focus(
    reason: Qt.FocusReason, *, _last_input: bool | None = None
) -> bool:
    """Widget-facing focus-ring entry point (4.2.4 unification).

    Tries :meth:`NavigationManager.is_keyboard_focus`; when the manager is
    unavailable (no ``QApplication`` — unit tests — or any import/runtime
    failure) falls back to the degraded static rule ``reason not in
    (Mouse, MenuBar, Popup)``.  This fallback is the ONLY surviving
    reason-formula besides :meth:`NavigationManager.resolve` — every
    ``focusInEvent`` and anchor reader must call this helper instead of
    inlining its own tuple.  ``_last_input`` bypasses the manager so the
    matrix is testable without GUI.
    """
    if _last_input is not None:
        return NavigationManager.resolve(reason, _last_input)
    try:
        return NavigationManager.get_instance().is_keyboard_focus(reason)
    except Exception:
        # degraded, no manager
        return reason not in (
            Qt.FocusReason.MouseFocusReason,
            Qt.FocusReason.MenuBarFocusReason,
            Qt.FocusReason.PopupFocusReason,
        )


