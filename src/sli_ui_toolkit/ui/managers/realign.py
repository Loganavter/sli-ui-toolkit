"""Click-to-keyboard realign machinery for :class:`NavigationManager`.

A mouse click always kills the visible keyboard-focus ring (see
``NavigationManager.eventFilter``'s ``MouseButtonPress`` handling) but only
*sometimes* moves Qt's actual ``focusWidget()`` (only when the click landed
on something focusable) -- when it doesn't (empty space, a label, a disabled
control), Qt's focus silently stays on whatever was focused before the
click. Resuming arrow navigation from that stale widget makes the ring
reappear somewhere the user never looked at.

The canonical click-origin model publishes one :class:`NavSnapshot` for the
clicked layer and resolves the pending click only through
``select_target(snapshot, click_point, direction)``: the click point is a
zero-size source until the first transition, after which the focused
control's rectangle is the source. A click on a containing control whose own
capability owns the key keeps that control focused for the capability
pre-action. When no in-band target exists the key is consumed with no focus
move, no stale canonical dispatch and no ring on stale focus.

``ClickRealignCoordinator`` owns ALL of this state (the click-time position,
clicked widget/layer, whether a realign is still pending) and takes the
``NavigationManager`` as an explicit argument where it must touch the
canonical layer stack.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import shiboken6
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtWidgets import QApplication, QWidget

from .nav_rows import accepts_navigation_focus
from .navigation_debug import nav_debug, nav_debug_enabled, widget_label

if TYPE_CHECKING:
    from .navigation_manager import NavigationManager


def _valid_widget(widget: object) -> bool:
    if not isinstance(widget, QWidget):
        return False
    try:
        return bool(shiboken6.isValid(widget))  # type: ignore[attr-defined]
    except Exception:
        return False


def _widget_usable(widget: object) -> bool:
    if not _valid_widget(widget):
        return False
    assert isinstance(widget, QWidget)
    try:
        return bool(widget.isVisible() and widget.isEnabled() and not widget.isHidden())
    except RuntimeError:
        return False


def _rect_tuple_distance_sq(
    rect: tuple[float, float, float, float], pos: QPoint
) -> float:
    x, y, width, height = rect
    dx = 0.0
    if pos.x() < x:
        dx = x - pos.x()
    elif pos.x() > x + width:
        dx = pos.x() - (x + width)
    dy = 0.0
    if pos.y() < y:
        dy = y - pos.y()
    elif pos.y() > y + height:
        dy = pos.y() - (y + height)
    return float(dx * dx + dy * dy)


def _resolve_window(
    node: Any,
    clicked: QWidget | None,
    window: QWidget | None,
) -> QWidget | None:
    candidates: list[object] = []
    if window is not None:
        candidates.append(window)
    if clicked is not None:
        try:
            candidates.append(clicked.window())
        except RuntimeError:
            # Disposed clicked widget has no usable window to map into.
            pass
    owner = getattr(node, "owner", None)
    if owner is not None:
        try:
            candidates.append(owner.window())
        except RuntimeError:
            # Disposed node owner has no usable window to map into.
            pass
    for candidate in candidates:
        if isinstance(candidate, QWidget) and _valid_widget(candidate):
            return candidate
    return None


def _node_visible_window(node: Any, window: QWidget | None) -> bool:
    owner = getattr(node, "owner", None)
    if owner is None or not _valid_widget(owner):
        return False
    assert isinstance(owner, QWidget)
    try:
        if not owner.isVisible():
            return False
        if window is not None and _valid_widget(window):
            return owner.window() is window
    except RuntimeError:
        return False
    return True


def _select_layer(
    manager: "NavigationManager",
    pos: QPoint,
    clicked: QWidget | None,
    *,
    prefer_node: Any | None = None,
    window: QWidget | None = None,
) -> Any | None:
    """Select the active surface owning *pos* without geometry scoring.

    The clicked widget/window names the window; transient layers claim clicks
    inside their owner geometry; otherwise the topmost live base surface with
    published visible controls in that window is the active surface.
    """
    from .navigation_model import prune_stale_layers

    prune_stale_layers(manager, restore_focus=False)
    stack = list(manager._navigation_layers)
    if prefer_node is not None:
        if any(node is prefer_node for node in stack) and prefer_node.is_alive():
            return prefer_node
        return None
    target_window = window if _valid_widget(window) else None
    if target_window is None and clicked is not None and _valid_widget(clicked):
        try:
            target_window = clicked.window()
        except RuntimeError:
            target_window = None
    base_candidates: list[Any] = []
    for node in reversed(stack):
        if not node.is_alive():
            continue
        if not _node_visible_window(node, target_window):
            continue
        hits = manager.visible_control_hits(node)
        if not hits:
            continue
        owner = getattr(node, "owner", None)
        if clicked is not None and _valid_widget(clicked) and owner is not None:
            try:
                if clicked is owner or owner.isAncestorOf(clicked):
                    return node
            except RuntimeError:
                # Torn-down clicked/owner wrapper cannot claim the layer.
                pass
        if getattr(node, "kind", "base") != "base":
            if owner is not None and _valid_widget(owner):
                try:
                    owner_rect = QRect(
                        owner.mapToGlobal(QPoint(0, 0)), owner.size()
                    )
                    if owner_rect.contains(pos):
                        return node
                except Exception:
                    # Disposed transient owner geometry cannot claim the click.
                    pass
            continue
        base_candidates.append(node)
    if base_candidates:
        return base_candidates[0]
    return None


_DIRECTION_KEYS = {
    "up": Qt.Key.Key_Up,
    "down": Qt.Key.Key_Down,
    "left": Qt.Key.Key_Left,
    "right": Qt.Key.Key_Right,
}


def _control_owns_arrow_key(
    manager: "NavigationManager",
    control: Any,
    key: int | Qt.Key | None,
) -> bool:
    if control is None or key is None:
        return False
    try:
        from .navigation_model import (
            ControlCapability,
            _EDIT_ARROW_DIRECTIONS,
            _effective_capabilities,
            _effective_idle_keys,
            _is_editing,
            _selection_policy_for,
        )
    except Exception:
        return False
    key_int = int(key)
    caps = _effective_capabilities(control)
    if (
        ControlCapability.DECLARED_KEYS in caps
        and key_int in _effective_idle_keys(control)
    ):
        return True
    if (
        ControlCapability.VALUE_EDIT in caps
        and key_int in _EDIT_ARROW_DIRECTIONS
        and _is_editing(manager, control)
    ):
        return True
    arrows = (
        int(Qt.Key.Key_Up),
        int(Qt.Key.Key_Down),
        int(Qt.Key.Key_Left),
        int(Qt.Key.Key_Right),
    )
    if ControlCapability.TEXT_CARET in caps and key_int in arrows + (
        int(Qt.Key.Key_Home),
        int(Qt.Key.Key_End),
    ):
        return True
    if ControlCapability.SELECTION_CURSOR in caps:
        policy = _selection_policy_for(control)
        if policy is not None:
            if key_int in policy.keys:
                return True
        elif key_int in arrows + (int(Qt.Key.Key_Home), int(Qt.Key.Key_End)):
            return True
    if ControlCapability.DRILL_IN in caps and key_int in arrows:
        return True
    active = getattr(manager, "_active_sub_targets", None)
    if isinstance(active, dict) and id(control.widget) in active:
        return True
    return False


def _scope_for_point(snapshot: Any, point: tuple[float, float]) -> int | None:
    """Resolve the innermost ``NavScope`` viewport containing a free click point.

    Nested scopes pick the smallest enclosing viewport area; ties break by
    declaration ``order`` then ``scope_id`` so the same point always resolves
    to the same scope.
    """
    px, py = point
    enclosing: list[tuple[float, int, int]] = []
    for scope in snapshot.scopes.values():
        x, y, w, h = scope.rect
        if x <= px < x + w and y <= py < y + h:
            enclosing.append((w * h, scope.order, scope.scope_id))
    if not enclosing:
        return None
    return min(enclosing)[2]


class ClickRealignCoordinator:
    """Owns the last-click position/state and whether a realign is pending."""

    last_click_pos: QPoint | None = None
    realign_pending: bool = False
    last_click_widget: QWidget | None = None
    last_click_layer: Any | None = None
    last_click_layer_id: str | None = None
    last_click_transient: bool = False
    last_click_window: QWidget | None = None
    _click_state_pos: QPoint | None = None
    last_realign_transitioned: bool = False
    last_realign_outcome: str | None = None

    def cancel(self) -> None:
        """Drop any pending click realign: clear ``realign_pending``, the
        click position, and the captured click-time widget/layer state so the
        next arrow press navigates from the current focus instead of
        re-anchoring on a stale click point.

        Hosts that change focus context after a click (for example opening a
        modal surface or closing a stage) should call this or
        :meth:`NavigationManager.cancel_click_realign` instead of mutating the
        coordinator fields directly.
        """
        self.realign_pending = False
        self.last_click_pos = None
        self.last_click_widget = None
        self.last_click_layer = None
        self.last_click_layer_id = None
        self.last_click_transient = False
        self.last_click_window = None
        self._click_state_pos = None
        self.last_realign_transitioned = False
        self.last_realign_outcome = None

    def record_click(
        self,
        manager: "NavigationManager",
        pos: QPoint,
        widget: QWidget | None = None,
    ) -> None:
        """Capture click-time position, widget, host window and layer identity."""
        self.cancel()
        self.last_click_pos = QPoint(pos)
        self._click_state_pos = QPoint(pos)
        self.realign_pending = True
        if widget is not None and _valid_widget(widget):
            self.last_click_widget = widget
            try:
                self.last_click_window = widget.window()
            except RuntimeError:
                self.last_click_window = None
        node = _select_layer(
            manager,
            pos,
            self.last_click_widget,
            window=self.last_click_window,
        )
        self.last_click_layer = node
        self.last_click_layer_id = (
            getattr(node, "layer_id", None) if node is not None else None
        )
        self.last_click_transient = bool(
            node is not None and getattr(node, "kind", "base") != "base"
        )

    def replace_base_layer(
        self,
        old: Any,
        new: Any,
        owner: QWidget | None = None,
    ) -> bool:
        """Retarget a pending click realign when a base surface is refreshed."""
        pending_layer = self.last_click_layer
        if not self.realign_pending or pending_layer is not old:
            return False
        if getattr(old, "kind", None) != "base" or getattr(new, "kind", None) != "base":
            return False
        old_owner = getattr(old, "owner", None)
        new_owner = getattr(new, "owner", None)
        if owner is None or old_owner is not owner or new_owner is not owner:
            return False
        if self.last_click_transient:
            return False
        clicked = self.last_click_widget
        if clicked is None or not _widget_usable(clicked):
            return False
        try:
            if clicked.window() is not None and not _widget_usable(clicked.window()):
                return False
        except RuntimeError:
            return False
        self.last_click_layer = new
        self.last_click_layer_id = getattr(new, "layer_id", None)
        self.last_click_transient = False
        return True

    def cancel_if_layer_removed(
        self,
        layer: Any | None = None,
        owner: QWidget | None = None,
    ) -> None:
        """Cancel a pending click realign when its layer/owner is removed."""
        if layer is None and owner is None:
            return
        matched = False
        pending_layer = self.last_click_layer
        if layer is not None and pending_layer is layer:
            matched = True
        if not matched and owner is not None:
            if pending_layer is not None:
                try:
                    if pending_layer.owner is owner:
                        matched = True
                except Exception:
                    # A dead weakref owner simply cannot match the removed layer.
                    pass
            else:
                clicked = self.last_click_widget
                if clicked is not None and _valid_widget(clicked):
                    try:
                        if clicked is owner or owner.isAncestorOf(clicked):
                            matched = True
                    except RuntimeError:
                        # Torn-down wrapper ancestor check is treated as no match.
                        pass
        if matched:
            self.cancel()

    def _cached_layer(self, manager: "NavigationManager", pos: QPoint) -> Any | None:
        if self._click_state_pos != pos:
            return None
        layer = self.last_click_layer
        if layer is None:
            return None
        if not any(node is layer for node in manager._navigation_layers):
            self.cancel()
            return None
        if not layer.is_alive():
            self.cancel()
            return None
        if self.last_click_transient:
            owner = getattr(layer, "owner", None)
            if not _widget_usable(owner):
                self.cancel()
                return None
            if self.last_click_widget is not None and not _widget_usable(
                self.last_click_widget
            ):
                self.cancel()
                return None
        return layer

    def _cached_click_widget(
        self, pos: QPoint, captured: bool
    ) -> tuple[QWidget | None, bool]:
        if captured:
            if self.last_click_widget is None and self.last_click_layer is None:
                return None, True
            clicked = self.last_click_widget
            if clicked is not None and _widget_usable(clicked):
                return clicked, False
            if self.last_click_transient:
                return None, True
        candidate: QWidget | None = QApplication.widgetAt(pos)
        if candidate is not None and not _valid_widget(candidate):
            candidate = None
        window = self.last_click_window if captured else None
        if (
            candidate is not None
            and window is not None
            and _valid_widget(window)
        ):
            try:
                same_window = candidate.window() is window
            except RuntimeError:
                same_window = False
            if not same_window:
                return None, True
        return candidate, False

    def realign_to_last_click(
        self,
        manager: "NavigationManager",
        direction: str | None = None,
        *,
        key: int | Qt.Key | None = None,
    ) -> bool:
        """Resolve the pending click through the one canonical snapshot.

        ``direction`` is the arrow direction; a click point is the source
        until the first transition. A containing control whose capability
        owns the key keeps focus for the capability pre-action; a containing
        control with no directional target keeps focus/ring and consumes
        the key; a free click with no in-band target consumes the key with no
        focus move and no stale dispatch. ``direction is None`` remains the
        legacy direct-call back-compat path that focuses the containing or
        nearest declared control.
        """
        from .navigation_model import build_nav_snapshot
        from .spatial_map import NavPoint, scope_entry, select_target

        self.last_realign_transitioned = False
        self.last_realign_outcome = None
        pos = self.last_click_pos
        if pos is None or not isinstance(pos, QPoint):
            return False
        captured = self._click_state_pos == pos
        manager_layers = manager._navigation_layers
        cached_layer = None
        if captured:
            if self.last_click_layer is not None:
                cached_layer = self._cached_layer(manager, pos)
                if cached_layer is None:
                    self.cancel()
                    return False
            elif self.last_click_widget is not None:
                # Click-time capture found no canonical layer at all; do not
                # invent a base anchor for it at arrow time.
                self.cancel()
                return False
        clicked, cancel_realign = self._cached_click_widget(pos, captured)
        if cancel_realign:
            self.cancel()
            return False
        window = self.last_click_window if captured else None
        node = _select_layer(
            manager,
            pos,
            clicked,
            prefer_node=cached_layer,
            window=window,
        )
        if node is None:
            if captured:
                self.cancel()
            return False
        if not any(layer is node for layer in manager_layers):
            return False
        resolved_window = _resolve_window(node, clicked, window)
        if resolved_window is None:
            return False
        try:
            local_pos = resolved_window.mapFromGlobal(pos)
        except Exception:
            return False
        point = (float(local_pos.x()), float(local_pos.y()))
        snapshot = build_nav_snapshot(
            node,
            resolved_window,
            source_rect=(point[0], point[1], 0.0, 0.0),
        )
        visible_targets = [
            target
            for target in snapshot.targets
            if not target.is_scope_boundary and target.visible_rect is not None
        ]
        if not visible_targets and not snapshot.scopes:
            if direction is None:
                return False
            self.realign_pending = False
            self.last_realign_outcome = "free_consume"
            return True

        def _hit_target() -> Any | None:
            px, py = point
            for target in reversed(snapshot.targets):
                rect = target.visible_rect
                if rect is None:
                    continue
                left, top, right, bottom = (
                    rect[0],
                    rect[1],
                    rect[0] + rect[2],
                    rect[1] + rect[3],
                )
                if left <= px < right and top <= py < bottom:
                    return target
            return None

        containing = _hit_target()
        if direction is None:
            if containing is not None:
                target_widget = containing.widget
            else:
                if not visible_targets:
                    return False
                chosen = min(
                    visible_targets,
                    key=lambda target: (
                        _rect_tuple_distance_sq(
                            target.visible_rect or target.rect, local_pos
                        ),
                        target.order,
                    ),
                )
                target_widget = chosen.widget
            if not isinstance(target_widget, QWidget) or not _valid_widget(target_widget):
                return False
            self._apply_realign_focus(
                manager, target_widget, QApplication.focusWidget(), key=None
            )
            return True
        direction_norm = str(direction).strip().lower()
        key_code = key if key is not None else _DIRECTION_KEYS.get(direction_norm)

        if containing is not None and _control_owns_arrow_key(
            manager, containing.control, key_code
        ):
            target_widget = containing.widget
            if not isinstance(target_widget, QWidget) or not _valid_widget(target_widget):
                return False
            self._apply_realign_focus(
                manager, target_widget, QApplication.focusWidget(), key=key_code
            )
            self.last_realign_outcome = "capability"
            return True

        click_scope = None
        if containing is not None:
            click_scope = containing.scroll_scope
        else:
            click_scope = _scope_for_point(snapshot, point)
        explain: dict[str, Any] = {}
        target = select_target(
            snapshot,
            NavPoint(point[0], point[1]),
            direction_norm,
            exclude=(containing,) if containing is not None else None,
            scope=click_scope,
            explain=explain,
        )
        selection_fn = getattr(manager, "_trace_key_selection", None)
        if callable(selection_fn):
            selection_fn(explain)
        if target is not None and target.is_scope_boundary:
            scope_explain: dict[str, Any] = {}
            target = scope_entry(
                snapshot,
                click_scope if click_scope is not None else (target.scroll_scope or 0),
                direction_norm,
                explain=scope_explain,
            )
            if callable(selection_fn):
                selection_fn(scope_explain)
        if target is None:
            if containing is not None:
                target_widget = containing.widget
                if not isinstance(target_widget, QWidget) or not _valid_widget(target_widget):
                    return False
                self._apply_realign_focus(
                    manager, target_widget, QApplication.focusWidget(), key=key_code
                )
                self.last_realign_outcome = "contained_consume"
                return True
            self.realign_pending = False
            self.last_realign_outcome = "free_consume"
            return True
        target_widget = target.widget
        if not isinstance(target_widget, QWidget) or not _valid_widget(target_widget):
            return False
        capability_owned = _control_owns_arrow_key(
            manager, target.control, key_code
        )
        self._apply_realign_focus(
            manager, target_widget, QApplication.focusWidget(), key=key_code
        )
        if capability_owned:
            self.last_realign_transitioned = False
            self.last_realign_outcome = "capability"
        else:
            self.last_realign_transitioned = True
            self.last_realign_outcome = "transition"
        return True

    def _apply_realign_focus(
        self,
        manager: "NavigationManager",
        target_widget: QWidget,
        previously_focused: QWidget | None,
        *,
        key: int | Qt.Key | None = None,
    ) -> None:
        try:
            manager._clear_active_sub_targets()
        except Exception:  # test stubs / partial manager objects may omit the hook
            pass
        expect = getattr(manager, "_trace_key_expect_focus", None)
        if callable(expect):
            expect(target_widget)
        grant = getattr(manager, "set_navigation_focus", None)
        if callable(grant):
            grant(target_widget, reason=manager.current_focus_reason())
        else:
            try:
                target_widget.setFocus(manager.current_focus_reason())
            except Exception:
                target_widget.setFocus(Qt.FocusReason.OtherFocusReason)
        if nav_debug_enabled():
            nav_debug(
                "[nav] realign: click -> %s",
                widget_label(target_widget),
            )
        self.realign_pending = False
        self.force_ring_if_focus_unchanged(previously_focused, key=key)

    @staticmethod
    def owns_idle_arrows(widget: QWidget) -> bool:
        """Whether the widget class declares explicit declared keys."""
        try:
            from .navigation_model import (
                ControlCapability,
                _control_declaration_for,
            )

            declaration = _control_declaration_for(widget)
            return (
                ControlCapability.DECLARED_KEYS in declaration.capabilities
            ) and bool(declaration.idle_keys)
        except Exception:
            return False

    @staticmethod
    def owns_declared_key(widget: QWidget, key: int | Qt.Key | None) -> bool:
        """Explicit declared-key ownership for *key* (not a capability loophole)."""
        if key is None:
            return False
        try:
            from .navigation_model import (
                ControlCapability,
                _control_declaration_for,
            )

            declaration = _control_declaration_for(widget)
            return (
                ControlCapability.DECLARED_KEYS in declaration.capabilities
            ) and int(key) in declaration.idle_keys
        except Exception:
            return False

    @staticmethod
    def nearest_focusable(owner: QWidget, pos) -> QWidget | None:
        """Legacy generic focusable-descendant helper retained for flyout tests.

        Click-origin navigation does not call this geometry helper; it resolves
        through the canonical snapshot and ``select_target``.
        """
        local_pos = owner.mapFromGlobal(pos)
        local_y = local_pos.y()
        candidates = [
            w
            for w in owner.findChildren(QWidget)
            if accepts_navigation_focus(w)
        ]
        if not candidates:
            return None
        topmost = min(
            candidates,
            key=lambda w: w.mapTo(owner, w.rect().center()).y(),
        )
        topmost_y = topmost.mapTo(owner, topmost.rect().center()).y()
        if local_y < topmost_y:
            return None
        best = min(
            candidates,
            key=lambda w: abs(
                w.mapTo(owner, w.rect().center()).y() - local_y
            ),
        )
        return best

    @staticmethod
    def force_ring_if_focus_unchanged(
        previously_focused: QWidget | None,
        *,
        key: int | Qt.Key | None = None,
    ) -> None:
        """If a realign target turned out to already be the focused widget,
        ``setFocus()`` was a no-op and no ``FocusIn`` fired to flip the
        ring back on after ``MouseButtonPress`` suppressed it. Restore it
        by hand so a reveal-only press actually reveals something instead
        of looking like a no-op that repeats on every re-click.
        """
        current = QApplication.focusWidget()
        if current is None or current is not previously_focused:
            return
        # A key the control explicitly declared owns that press (the preview
        # timeline's Right seek, for example); it is not a ring reveal.
        if key is not None:
            if ClickRealignCoordinator.owns_declared_key(current, key):
                return
        elif ClickRealignCoordinator.owns_idle_arrows(current):
            return
        if not hasattr(current, "_keyboard_focus"):
            return
        current._keyboard_focus = True
        if hasattr(current, "_last_focus_reason"):
            current._last_focus_reason = Qt.FocusReason.OtherFocusReason
        current.update()

    @staticmethod
    def yield_to_native(focused: QWidget | None, event, realigned: bool) -> bool:
        """Hand *event* to *focused*'s own ``keyPressEvent``.

        Ordinarily returning ``False`` lets Qt's own delivery run its course.
        When this press just realigned focus, Qt's resolved receiver is stale,
        so dispatch the event to *focused* directly and consume it here.
        """
        if not realigned or focused is None:
            return False
        focused.keyPressEvent(event)
        return True
