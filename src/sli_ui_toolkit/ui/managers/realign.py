"""Click-to-keyboard realign machinery for :class:`NavigationManager`.

A mouse click always kills the visible keyboard-focus ring (see
``NavigationManager.eventFilter``'s ``MouseButtonPress`` handling) but only
*sometimes* moves Qt's actual ``focusWidget()`` (only when the click landed
on something focusable) -- when it doesn't (empty space, a label, a disabled
control), Qt's focus silently stays on whatever was focused before the
click. Resuming arrow navigation from that stale widget makes the ring
reappear somewhere the user never looked at. Instead, the first arrow key
after a click re-anchors the ring on whichever widget is actually nearest
the click point, then lets that same key press navigate from there.

``ClickRealignCoordinator`` owns ALL of this state (the click-time position,
clicked widget/layer, whether a realign is still pending) and takes the
``NavigationManager`` as an explicit argument where it must touch the canonical
layer stack -- mirrors ``FlyoutFadeController``'s convention in
``composite/base_flyout/animation.py``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import shiboken6
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtWidgets import QApplication, QWidget

from .nav_rows import accepts_keyboard_focus, accepts_navigation_focus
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


def _rect_distance_sq(rect: QRect, pos: QPoint) -> float:
    dx = 0
    if pos.x() < rect.left():
        dx = rect.left() - pos.x()
    elif pos.x() > rect.right():
        dx = pos.x() - rect.right()
    dy = 0
    if pos.y() < rect.top():
        dy = rect.top() - pos.y()
    elif pos.y() > rect.bottom():
        dy = pos.y() - rect.bottom()
    return float(dx * dx + dy * dy)


def _hit_center(rect: QRect) -> tuple[float, float]:
    return (
        rect.left() + (rect.width() - 1) / 2.0,
        rect.top() + (rect.height() - 1) / 2.0,
    )


def _center_distance_sq(rect: QRect, pos: QPoint) -> float:
    cx, cy = _hit_center(rect)
    return float((cx - pos.x()) ** 2 + (cy - pos.y()) ** 2)


def _visible_hits(manager: "NavigationManager", node: Any) -> tuple[Any, ...]:
    return tuple(manager.visible_control_hits(node))


def _node_claims_click(
    node: Any, pos: QPoint, clicked: QWidget | None, hits: tuple[Any, ...]
) -> bool:
    owner = getattr(node, "owner", None)
    if owner is None or not _valid_widget(owner):
        return False
    try:
        if not owner.isVisible():
            return False
    except RuntimeError:
        return False
    if clicked is not None and _valid_widget(clicked):
        try:
            if clicked is owner or owner.isAncestorOf(clicked):
                return True
        except RuntimeError:
            return False
    for hit in hits:
        if hit.rect.contains(pos):
            return True
        if clicked is not None and _valid_widget(clicked):
            widget = hit.control.widget
            try:
                if widget is clicked or widget.isAncestorOf(clicked):
                    return True
            except RuntimeError:
                continue
    if getattr(node, "kind", "base") != "base":
        try:
            owner_rect = QRect(owner.mapToGlobal(QPoint(0, 0)), owner.size())
            if owner_rect.contains(pos):
                return True
        except Exception:
            # Disposed layer owner geometry must not break click resolution.
            pass
    return False


def _same_window_base_score(
    node: Any,
    pos: QPoint,
    clicked: QWidget | None,
    window: QWidget | None,
    hits: tuple[Any, ...],
) -> float | None:
    owner = getattr(node, "owner", None)
    if owner is None or not _valid_widget(owner):
        return None
    try:
        if not owner.isVisible():
            return None
    except RuntimeError:
        return None
    target_window: QWidget | None = None
    if clicked is not None and _valid_widget(clicked):
        try:
            target_window = clicked.window()
        except RuntimeError:
            target_window = None
    elif window is not None and _valid_widget(window):
        target_window = window
    if target_window is not None:
        try:
            if owner.window() is not target_window:
                return None
        except RuntimeError:
            return None
    if not hits:
        return None
    return min(_rect_distance_sq(hit.rect, pos) for hit in hits)


def _select_layer(
    manager: "NavigationManager",
    pos: QPoint,
    clicked: QWidget | None,
    *,
    prefer_node: Any | None = None,
    window: QWidget | None = None,
) -> Any | None:
    from .navigation_model import prune_stale_layers

    prune_stale_layers(manager, restore_focus=False)
    stack = list(manager._navigation_layers)
    if prefer_node is not None:
        if any(node is prefer_node for node in stack) and prefer_node.is_alive():
            return prefer_node
        return None
    for node in reversed(stack):
        if not node.is_alive():
            continue
        hits = _visible_hits(manager, node)
        if not hits:
            continue
        if _node_claims_click(node, pos, clicked, hits):
            return node
    best: Any | None = None
    best_score = float("inf")
    for node in reversed(stack):
        if not node.is_alive() or getattr(node, "kind", "base") != "base":
            continue
        hits = _visible_hits(manager, node)
        score = _same_window_base_score(node, pos, clicked, window, hits)
        if score is None:
            continue
        if score < best_score:
            best = node
            best_score = score
    return best


def _choose_hit(
    hits: tuple[Any, ...], pos: QPoint, direction: str | None
) -> Any:
    containing = [hit for hit in hits if hit.rect.contains(pos)]
    if containing:
        anchor = min(
            containing,
            key=lambda hit: (
                _rect_distance_sq(hit.rect, pos),
                _center_distance_sq(hit.rect, pos),
            ),
        )
    else:
        anchor = min(
            hits,
            key=lambda hit: (
                _rect_distance_sq(hit.rect, pos),
                _center_distance_sq(hit.rect, pos),
            ),
        )

    def nearest(items: list[Any] | tuple[Any, ...]) -> Any:
        return min(
            items,
            key=lambda hit: (
                _rect_distance_sq(hit.rect, pos),
                _center_distance_sq(hit.rect, pos),
            ),
        )

    if direction is None:
        return anchor
    ox, oy = float(pos.x()), float(pos.y())
    if direction in ("up", "down"):
        sign = 1.0 if direction == "down" else -1.0
        vertical = [
            (hit, center)
            for hit in hits
            if (center := _hit_center(hit.rect)) and (center[1] - oy) * sign > 0
        ]
        if not vertical:
            return nearest(hits)
        return min(
            vertical,
            key=lambda item: (
                abs(item[1][1] - oy),
                abs(item[1][0] - ox),
            ),
        )[0]
    if direction in ("left", "right"):
        sign = -1.0 if direction == "left" else 1.0
        band = [
            hit
            for hit in hits
            if hit.region_id == anchor.region_id and hit.row_idx == anchor.row_idx
        ]
        preferred = [
            (hit, center)
            for hit in band
            if (center := _hit_center(hit.rect)) and (center[0] - ox) * sign > 0
        ]
        if preferred:
            return min(
                preferred,
                key=lambda item: (
                    abs(item[1][1] - oy),
                    abs(item[1][0] - ox),
                ),
            )[0]
        directional = [
            (hit, center)
            for hit in hits
            if (center := _hit_center(hit.rect)) and (center[0] - ox) * sign > 0
        ]
        if directional:
            return min(
                directional,
                key=lambda item: (
                    abs(item[1][1] - oy),
                    abs(item[1][0] - ox),
                ),
            )[0]
        return nearest(hits)
    return nearest(hits)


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
        """Retarget a pending click realign when a base surface is refreshed.

        A host rebuilding its base surface replaces the base node in place;
        that is not a layer dismissal.  Preserve the click origin only when the
        pending layer is the replaced base node, both nodes are ``base`` under
        the same owner, and the clicked widget is still usable.  Returns
        ``True`` when the pending click state was retargeted.
        """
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

    def _candidate_node(
        self, manager: "NavigationManager", clicked: QWidget
    ) -> tuple[Any, Any, Any] | None:
        """Canonical node/index owning *clicked*, or its ancestor node."""
        from .navigation_model import (
            _ControlIndex,
            prune_stale_layers,
        )

        prune_stale_layers(manager, restore_focus=False)
        stack = list(manager._navigation_layers)
        for node in reversed(stack):
            index = _ControlIndex(node)
            for resolved in index.regions:
                for row in resolved.rows:
                    for control in row:
                        if id(control) in resolved.painted_sub_ids:
                            continue
                        if not accepts_navigation_focus(control.widget):
                            continue
                        widget = control.widget
                        if widget is clicked or widget.isAncestorOf(clicked):
                            return node, index, control
        ancestor: QWidget | None = clicked
        while ancestor is not None:
            for node in reversed(stack):
                if node.owner is ancestor:
                    return node, _ControlIndex(node), None
            ancestor = ancestor.parentWidget()
        return None

    @staticmethod
    def _nearest_control_widget(index: object, pos: QPoint) -> QWidget | None:
        candidates: list[QWidget] = []
        regions = getattr(index, "regions", ())
        for resolved in regions:
            for row in resolved.rows:
                for control in row:
                    if id(control) in resolved.painted_sub_ids:
                        continue
                    widget = control.widget
                    if not accepts_navigation_focus(widget):
                        continue
                    if not _widget_usable(widget):
                        continue
                    candidates.append(widget)
        if not candidates:
            return None

        def distance(widget: QWidget) -> float:
            try:
                center = widget.mapToGlobal(widget.rect().center())
            except Exception:
                return float("inf")
            return float((center.x() - pos.x()) ** 2 + (center.y() - pos.y()) ** 2)

        return min(candidates, key=distance)

    def realign_to_last_click(
        self,
        manager: "NavigationManager",
        direction: str | None = None,
    ) -> bool:
        """Move focus to the canonical control nearest the last click point.

        Preference order: the clicked control itself (when declared and
        keyboard-focusable), else the nearest visible keyboard-focusable
        control in the same region/row band, optionally directional along
        *direction*.  Click-time layer/widget state is validated first; a
        dismissed transient layer cancels realign instead of re-anchoring on
        the surface revealed underneath.  Returns ``True`` when focus moved.
        """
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
        node = _select_layer(
            manager,
            pos,
            clicked,
            prefer_node=cached_layer,
            window=self.last_click_window if captured else None,
        )
        if node is None:
            if captured:
                self.cancel()
            return False
        if not any(layer is node for layer in manager_layers):
            return False
        hits = _visible_hits(manager, node)
        if not hits:
            return False
        exact_hit = None
        if clicked is not None and _valid_widget(clicked):
            for hit in hits:
                widget = hit.control.widget
                try:
                    if widget is clicked or widget.isAncestorOf(clicked):
                        exact_hit = hit
                        break
                except RuntimeError:
                    continue
        if exact_hit is not None and accepts_keyboard_focus(exact_hit.control.widget):
            chosen = exact_hit
        else:
            chosen = _choose_hit(hits, pos, direction)
        target_widget = chosen.control.widget
        previously_focused = QApplication.focusWidget()
        try:
            manager._clear_active_sub_targets()
        except Exception:  # test stubs / partial manager objects may omit the hook
            pass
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
        self.force_ring_if_focus_unchanged(previously_focused)
        return True

    @staticmethod
    def owns_idle_arrows(widget: QWidget) -> bool:
        """Whether the widget class declares canonical ``IDLE_ARROWS``."""
        try:
            from .navigation_model import (
                ControlCapability,
                _control_declaration_for,
            )

            return (
                ControlCapability.IDLE_ARROWS
                in _control_declaration_for(widget).capabilities
            )
        except Exception:
            return False

    @staticmethod
    def nearest_focusable(owner: QWidget, pos) -> QWidget | None:
        """Find the focusable descendant of *owner* closest to *pos*,
        but only if the click is at or below the topmost candidate.
        Clicks above all focusable widgets should not trigger a realign.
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
    def force_ring_if_focus_unchanged(previously_focused: QWidget | None) -> None:
        """If a realign target turned out to already be the focused widget,
        ``setFocus()`` was a no-op and no ``FocusIn`` fired to flip the
        ring back on after ``MouseButtonPress`` suppressed it. Restore it
        by hand so a reveal-only press actually reveals something instead
        of looking like a no-op that repeats on every re-click.
        """
        current = QApplication.focusWidget()
        if current is None or current is not previously_focused:
            return
        # A control that declares canonical IDLE_ARROWS (the preview timeline:
        # Left/Right seek the playhead) is not being re-entered for keyboard
        # navigation by the arrow press: it already holds the pointer focus
        # and the key is its own command. Forcing the ring here lit the
        # keyboard focus ring on the scrubber on every arrow seek after a click.
        if ClickRealignCoordinator.owns_idle_arrows(current):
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
