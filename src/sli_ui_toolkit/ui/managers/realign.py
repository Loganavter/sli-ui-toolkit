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

``ClickRealignCoordinator`` owns ALL of this state (the last click position,
whether a realign is still pending) and takes the ``NavigationManager`` as
an explicit argument where it must touch the canonical layer stack --
mirrors ``FlyoutFadeController``'s convention in
``composite/base_flyout/animation.py``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication, QWidget

from .nav_rows import accepts_keyboard_focus
from .navigation_debug import nav_debug, nav_debug_enabled, widget_label

if TYPE_CHECKING:
    from .navigation_manager import NavigationManager


class ClickRealignCoordinator:
    """Owns the last-click position and whether a realign is still pending."""

    last_click_pos: QPoint | None = None
    realign_pending: bool = False

    def cancel(self) -> None:
        """Drop any pending click realign: clear both ``realign_pending`` and
        the ``last_click_pos`` anchor so the next arrow press navigates from
        the current focus instead of re-anchoring on a stale click point.

        Hosts that change focus context after a click (for example opening a
        modal surface or closing a stage) should call this or
        :meth:`NavigationManager.cancel_click_realign` instead of mutating the
        coordinator fields directly.
        """
        self.realign_pending = False
        self.last_click_pos = None

    def _candidate_node(
        self, manager: "NavigationManager", clicked: QWidget
    ) -> tuple[Any, Any, Any] | None:
        """Canonical node/index owning *clicked*, or its ancestor node."""
        from .navigation_model import (
            _ControlIndex,
            _usable_control,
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
                        if not _usable_control(control):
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
        from .navigation_model import _usable_control

        candidates: list[QWidget] = []
        regions = getattr(index, "regions", ())
        for resolved in regions:
            for row in resolved.rows:
                for control in row:
                    if id(control) in resolved.painted_sub_ids:
                        continue
                    if _usable_control(control):
                        candidates.append(control.widget)
        if not candidates:
            return None

        def distance(widget: QWidget) -> float:
            try:
                center = widget.mapToGlobal(widget.rect().center())
            except Exception:
                return float("inf")
            return float((center.x() - pos.x()) ** 2 + (center.y() - pos.y()) ** 2)

        return min(candidates, key=distance)

    def realign_to_last_click(self, manager: "NavigationManager") -> bool:
        """Move focus to the canonical control nearest the last click point.

        Preference order: the clicked control itself (when focusable and not a
        bare node owner), else the nearest usable control of the node that owns
        the clicked widget. Returns ``True`` when focus was moved.
        """
        pos = self.last_click_pos
        if pos is None or not isinstance(pos, QPoint):
            return False
        clicked = QApplication.widgetAt(pos)
        if clicked is None:
            return False
        found = self._candidate_node(manager, clicked)
        if found is None:
            return False
        node, index, exact = found
        previously_focused = QApplication.focusWidget()
        target_widget: QWidget | None = None
        if (
            exact is not None
            and exact.widget is not getattr(node, "owner", None)
            and accepts_keyboard_focus(exact.widget)
        ):
            target_widget = exact.widget
        if target_widget is None:
            target_widget = self._nearest_control_widget(index, pos)
        if target_widget is None:
            return False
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
            w for w in owner.findChildren(QWidget) if accepts_keyboard_focus(w)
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
