"""App-wide keyboard navigation manager.

Catches arrow keys on ``QApplication`` *before* any widget-specific handling
(scroll areas, tab bars, etc.), solving the ``QAbstractScrollArea`` intercept
problem at its root.

Follows the same singleton + register/unregister pattern as
``FlyoutManager``.

Sections are registered explicitly via ``register(owner, spec)`` where
*owner* is the QObject that owns the widget subtree and *spec* is a
``NavigationSection`` implementation.
"""

from __future__ import annotations

import logging
import weakref
from collections.abc import Callable, Iterable
from typing import Protocol, runtime_checkable

import shiboken6
from PySide6.QtCore import QEvent, QPoint, Qt, QObject, QTimer
from PySide6.QtWidgets import QApplication, QWidget

from .navigation_debug import _key_name, nav_debug, nav_debug_enabled, widget_label
from .navigation_layers import NavigationLayer, RowsProvider
from .navigation_model import (
    NavigationNode,
    NavigationRegion,
    dispatch_canonical_key,
    focus_node_first,
    is_usable_focus_target,
    prune_stale_layers,
    restore_focus_after_node_removed,
    schedule_node_focus_reclaim,
    top_focus_guard_node,
    widget_inside_node,
)
from .realign import ClickRealignCoordinator

logger = logging.getLogger(__name__)

_ARROWS = frozenset({Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_Left, Qt.Key.Key_Right})
_EXIT_DOWN = frozenset({Qt.Key.Key_Down})
_EXIT_UP = frozenset({Qt.Key.Key_Up})
_HORIZONTAL = frozenset({Qt.Key.Key_Left, Qt.Key.Key_Right})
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
# Section protocol
# ------------------------------------------------------------------


@runtime_checkable
class NavigationSection(Protocol):
    """Protocol for a navigable UI section.

    Optional ``modal`` member
    -------------------------
    A section MAY declare a ``modal`` property/attribute (never a method)::

        @property
        def modal(self) -> bool:
            '''True while this section must own ALL keyboard input for its window.

            While such a section is registered and its (QWidget) owner is visible, the
            manager routes every arrow key, the section's ``extra_keys``, and Tab/Backtab
            into it, never hands keys or focus to a section behind it, and pulls focus
            back when a foreign widget steals it. Sections registered *after* a modal
            section sit above it and keep normal behavior (e.g. flyouts opened from
            inside the overlay). Missing attribute -> False.
            '''
            return False

    The manager reads it only via ``getattr(spec, "modal", False)`` (same
    pattern as ``extra_keys`` for callers, but optional here), so the member
    is *not* enforced structurally: every existing section that omits it keeps
    working unchanged. It is declared in this docstring rather than as a
    Protocol member because a structural Protocol member would make mypy
    require it of every section passed to ``register()`` — including sections
    in out-of-scope modules — turning an optional host affordance into a
    breaking type requirement.
    """

    def owns(self, widget: QWidget) -> bool:
        """Return ``True`` if *widget* belongs to this section."""
        ...

    def navigate(self, key: int, widget: QWidget) -> bool:
        """Handle *key* press while *widget* is focused.

        Return ``True`` if the event was consumed.
        Return ``False`` if the section wants to yield to an adjacent section.
        """
        ...

    def focus_first(self, ref_x: float | None = None, *, reason: Qt.FocusReason) -> bool:
        """Move focus to the first widget in this section.  Return success.

        ``ref_x`` is the global x of the widget focus is leaving (when the
        manager has one -- always the case for a keyboard-driven
        cross-section Up/Down handoff), so a section spanning a horizontal
        row can land on whichever of its own widgets is closest to that x
        instead of unconditionally jumping to its leftmost/rightmost
        control regardless of where the user actually was. ``None`` means
        no reference is available (e.g. a caller entering the section
        without prior focus context) -- fall back to a fixed default.

        ``reason`` is the Qt.FocusReason that must be used for the
        resulting setFocus() — callers must pass
        NavigationManager.current_focus_reason() (or nav_graph.focus_reason())
        so mouse vs keyboard modality is explicit, not hidden.
        """
        ...

    def focus_last(self, ref_x: float | None = None, *, reason: Qt.FocusReason) -> bool:
        """Move focus to the last widget in this section.  Return success.

        See ``focus_first`` for ``ref_x``. ``reason`` is mandatory
        (see ``focus_first``).
        """
        ...

    @property
    def extra_keys(self) -> frozenset[int]:
        """Additional keys this section wants intercepted beyond arrows.

        Flyout sections return ``{Key_Return, Key_Enter, Key_Escape}``
        so the manager routes them through ``navigate()`` — necessary
        because ``WA_ShowWithoutActivating`` blocks normal Qt routing.
        """
        return frozenset()


# ------------------------------------------------------------------
# Manager
# ------------------------------------------------------------------


class NavigationManager(QObject):
    """Process-wide keyboard navigation coordinator.

    Installs an event filter on ``QApplication`` so arrow-key events are
    intercepted *before* ``QAbstractScrollArea`` (and friends) consume them.

    Sections are ordered top-to-bottom (first registered = topmost in the
    visual hierarchy).  When a section's ``navigate()`` returns ``False``
    on a boundary key, the manager delegates to the adjacent section.

    **Contract:** Arrow key consumption on ``QApplication`` is exclusively
    owned by this class.  No other event filter, widget ``keyPressEvent``,
    or ``eventFilter`` override may consume arrow keys — they must let
    events propagate to this manager.
    """

    _instance: NavigationManager | None = None

    @classmethod
    def get_instance(cls) -> NavigationManager:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self) -> None:
        super().__init__()
        self._sections: list[tuple[QObject, NavigationSection]] = []
        # One canonical stack: base surfaces and transparent layers together.
        self._navigation_layers: list[NavigationNode] = []
        self._control_edit_states: dict[int, bool] = {}
        self._layer_reclaim_pending = False
        self._canonical_legacy_handoff = False
        self._extensions: dict[QWidget, dict[str, QWidget]] = {}  # anchor → {side: flyout}
        self._group_extensions: dict[QWidget, dict[str, QWidget]] = {}  # group → {side: flyout}
        self._extension_owners: dict[QWidget, QWidget] = {}
        self._flyout_side: dict[QWidget, str] = {}  # "above" | "below" | "left" | "right"
        # One-shot (owner-id, side) pairs whose flyout link must be ignored for
        # the duration of the flyout boundary handoff (see eventFilter).
        self._skip_extension: set[tuple[int, str]] = set()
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
        # True while a deferred modal focus-reclaim is scheduled (see
        # _reclaim_modal_focus). Prevents a burst of foreign FocusIn events
        # from queueing one reclaim each; reset when the callback runs and
        # when the modal ceiling owner leaves the registry.
        self._modal_reclaim_pending = False
        # Modifiers of the KeyPress currently being dispatched: trial dispatch
        # (ToolbarRowsSection._widget_handles) rebuilds a QKeyEvent for the
        # focused widget and must keep Shift/Ctrl so widgets whose keymap
        # depends on modifiers (timeline Shift+Left/Right = 10 frames) behave
        # as they do under native delivery.
        self._active_key_modifiers = Qt.KeyboardModifier.NoModifier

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

    def cancel_click_realign(self) -> None:
        """Cancel any pending click-to-keyboard realign.

        Clears the last click position and the pending flag so a later arrow
        key navigates from the current focus rather than re-anchoring on a
        stale click point. Public wrapper around
        :meth:`ClickRealignCoordinator.cancel`.
        """
        self._realign.cancel()

    def current_focus_reason(self) -> Qt.FocusReason:
        """Central FocusReason policy — mouse → no ring, keyboard → ring.

        All programmatic setFocus() for navigation must go through here
        (or nav_graph.focus_reason()) so modality is explicit.  Breaking
        change in 4.0: focus_first/last now require this reason.
        """
        return Qt.FocusReason.OtherFocusReason if self._last_input_keyboard else Qt.FocusReason.MouseFocusReason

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

    def should_intercept(self, key: int, focused: QWidget | None = None) -> bool:
        """Return ``True`` if a registered section wants to intercept *key*.

        Checks whether any section that owns *focused* (or
        ``QApplication.focusWidget()`` when *focused* is ``None``) has
        *key* in its ``extra_keys``.  Use this in app-level event
        handlers to decide whether to yield a key to the navigation
        system instead of consuming it locally.
        """
        if focused is None:
            focused = QApplication.focusWidget()
        if focused is None:
            return False
        return any(
            key in getattr(spec, "extra_keys", frozenset())
            for _owner, spec in self._sections
            if spec.owns(focused)
        )

    def declare_graph(self, specs: list[tuple[QObject, NavigationSection]]) -> None:
        """Declare the full navigation graph in explicit visual order.

        Breaking 4.0: replaces implicit ordering by ``register()`` call order
        with an explicit graph.  ``specs`` is top→bottom (title_bar →
        tab_strip → picker → toolbar).  Clears previous sections and
        re-registers in given order.  Prefer this over scattered
        ``register()`` for static shell graphs; ``register()`` remains for
        dynamic tab/flyout sections.

        Validates that every section's ``focus_first``/``focus_last``
        accepts ``reason`` (new 4.0 signature) and that graph is topologically
        sorted by ``mapToGlobal(y)`` would fail.
        """
        # Clear existing shell sections (keep flyout sections that are not in new graph? For POC, clear all)
        for owner, _ in list(self._sections):
            self.unregister(owner)
        for owner, spec in specs:
            self.register(owner, spec)

    def register(self, owner: QObject, spec: NavigationSection) -> None:
        """Register a navigation section.

        *owner* is the QObject that owns the widget subtree (used for
        identity and deduplication).  *spec* implements the
        ``NavigationSection`` protocol.

        .. deprecated:: 4.0 — prefer ``declare_graph()`` for static shell
           graphs; ``register()`` remains for dynamic tab/flyout sections.
        """
        if owner not in [o for o, _ in self._sections]:
            self._sections.append((owner, spec))
            self._install_event_filter()
            # Callers are not always able to guarantee a matching
            # unregister() before the owner's C++ side is destroyed (e.g. a
            # widget torn down by a parent's deleteLater(), or test code
            # that never runs a tab's on_deactivated()/dispose()). Without
            # this, a stale entry sits in _sections pointing at a deleted
            # QObject; any later navigation touching it — owns(), the
            # visibility check in _neighbor() — deref's a dead C++ object,
            # which doesn't raise a catchable Python exception, it can
            # corrupt the interpreter. Auto-unregister on destruction closes
            # that gap regardless of what the caller does.
            if isinstance(owner, QWidget):
                owner.destroyed.connect(lambda _obj=None, o=owner: self.unregister(o))
            nav_debug(
                "[nav] registered section %s (owner=%s) total=%d",
                type(spec).__name__, type(owner).__name__, len(self._sections),
            )
            # A host typically calls setFocus() on the bare owner widget
            # right around registration (e.g. a tab's on_activated()) --
            # but that widget usually has no FocusLayer ring of its own, so
            # until the user presses an arrow key (which the eventFilter's
            # bootstrap-on-owner handles, see navigate()) nothing visibly
            # reads as focused. Land the ring immediately instead of
            # waiting for that first keypress. Deferred one tick: right at
            # registration the section's own content (toolbar buttons,
            # etc.) is often not yet isVisible() (layout/show still
            # pending), so an eager focus_first() here would just find
            # nothing -- by the next event-loop iteration it has.
            QTimer.singleShot(0, lambda o=owner, s=spec: self._bootstrap_if_still_owner(o, s))

    def _bootstrap_if_still_owner(self, owner: QObject, spec: NavigationSection) -> None:
        if not shiboken6.isValid(self) or (owner, spec) not in self._sections:  # type: ignore[attr-defined]
            return
        current = QApplication.focusWidget()
        if current is not owner:
            # Something else already grabbed focus since registration
            # (user clicked elsewhere, another section bootstrapped, tab
            # switched away again) -- don't steal it back.
            #
            # Also skip when _grab_focus already landed focus on a child
            # of this section (e.g. a flyout's first row).  The bootstrap
            # would re-focus via OtherFocusReason, overriding the
            # MouseFocusReason _grab_focus carefully chose for a
            # mouse-opened flyout and lighting up the focus ring.
            owns = current is not None and spec.owns(current)
            nav_debug(
                "[nav] bootstrap skip: owner=%s current=%s owns=%s",
                type(owner).__name__,
                widget_label(current),
                owns,
            )
            return
        nav_debug(
            "[nav] bootstrap focus_first: owner=%s reason=%s",
            type(owner).__name__,
            self.current_focus_reason().name,
        )
        spec.focus_first(reason=self.current_focus_reason())

    def unregister(self, owner: QObject) -> None:
        # A late destroyed-signal callback (see register()) can fire during
        # interpreter shutdown, after this singleton's own C++ side is
        # already gone — touching self._sections or app.removeEventFilter
        # at that point raises, harmlessly but noisily. Bail out quietly.
        if not shiboken6.isValid(self):  # type: ignore[attr-defined]
            return
        prev_count = len(self._sections)
        removed = [(o, s) for o, s in self._sections if o is owner]
        self._sections = [(o, s) for o, s in self._sections if o is not owner]
        if removed and self._modal_reclaim_pending:
            # The modal ceiling just left the registry (explicit unregister
            # or its destroyed hook): a deferred reclaim aimed at it must
            # not fire later, and the stale pending flag would otherwise
            # suppress the next legitimate reclaim.
            try:
                if any(getattr(s, "modal", False) for _o, s in removed):
                    self._modal_reclaim_pending = False
            except Exception:
                self._modal_reclaim_pending = False
        if len(self._sections) != prev_count:
            nav_debug(
                "[nav] unregistered section %s total=%d",
                type(owner).__name__, len(self._sections),
            )
        if not self._sections and not self._navigation_layers:
            self._uninstall_event_filter()

    # ------------------------------------------------------------------
    # Canonical navigation model: layers -> regions -> controls
    # ------------------------------------------------------------------

    @property
    def layers(self) -> tuple[NavigationNode, ...]:
        """Live layers bottom-to-top (base surfaces and transient layers)."""
        prune_stale_layers(self)
        return tuple(self._navigation_layers)

    def _should_hand_off_to_legacy(self, opener: QWidget) -> bool:
        """True when a popped layer's opener belongs only to a legacy section."""
        if not self._sections:
            return False
        if any(widget_inside_node(node, opener) for node in self._navigation_layers):
            return False
        for _owner, spec in self._sections:
            try:
                if spec.owns(opener):
                    return True
            except Exception:
                continue
        return False

    @property
    def top_layer(self) -> NavigationNode | None:
        """The top live layer, or ``None``."""
        prune_stale_layers(self)
        return self._navigation_layers[-1] if self._navigation_layers else None

    def declare_surface(
        self,
        owner: QWidget,
        regions: Iterable[NavigationRegion] = (),
        *,
        kind: str = "base",
        opener: QWidget | None = None,
        on_close: Callable[[], object] | None = None,
        alive_check: Callable[..., bool] | None = None,
    ) -> NavigationNode:
        """Declare a base surface (or other node kind) of the canonical model."""
        node = NavigationNode(
            owner,
            kind,
            regions=tuple(regions),
            opener=opener,
            on_close=on_close,
            alive_check=alive_check,
        )
        prune_stale_layers(self)
        stack = self._navigation_layers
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
        self._install_event_filter()
        nav_debug(
            "[nav] declare_surface %s kind=%s regions=%d depth=%d",
            node.layer_id,
            node.kind,
            len(node.regions),
            len(stack),
        )
        if node.kind != "base":
            focus_node_first(node, reason=self.current_focus_reason())
        return node

    def push_layer(
        self,
        node_or_owner: NavigationNode | QWidget,
        *,
        regions: Iterable[NavigationRegion] | None = None,
        kind: str = "popup",
        opener: QWidget | None = None,
        on_close: Callable[[], object] | None = None,
        alive_check: Callable[..., bool] | None = None,
    ) -> NavigationNode:
        """Push a transient (or modal) layer and move focus into it.

        Pushing an owner already in the stack is idempotent and returns the
        existing node.  The current usable focus is saved as the opener unless
        supplied and restored when the layer is popped.
        """
        prune_stale_layers(self)
        if isinstance(node_or_owner, NavigationNode):
            node = node_or_owner
        else:
            region_tuple = (
                tuple(regions)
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
        focus_node_first(node, reason=self.current_focus_reason())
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
        if not self._sections and not self._navigation_layers:
            self._uninstall_event_filter()
        nav_debug(
            "[nav] pop %s kind=%s depth=%d",
            target.layer_id,
            target.kind,
            len(self._navigation_layers),
        )
        return True

    # ------------------------------------------------------------------
    # Deprecated L1 aliases (compatibility bridge; removed with legacy seams)
    # ------------------------------------------------------------------

    @property
    def navigation_layers(self) -> tuple[NavigationNode, ...]:
        """Deprecated: transient live layers bottom-to-top (excludes base)."""
        prune_stale_layers(self)
        return tuple(
            layer for layer in self._navigation_layers if layer.kind != "base"
        )

    @property
    def top_navigation_layer(self) -> NavigationNode | None:
        """Deprecated: top live transient layer, or ``None``."""
        prune_stale_layers(self)
        transient = [
            layer for layer in self._navigation_layers if layer.kind != "base"
        ]
        return transient[-1] if transient else None

    def push_navigation_layer(
        self,
        owner_or_layer: QWidget | NavigationLayer,
        kind: str = "popup",
        *,
        section: NavigationSection | None = None,
        rows: RowsProvider | None = None,
        opener: QWidget | None = None,
        on_close: Callable[[], object] | None = None,
        close: Callable[[], object] | None = None,
        close_callback: Callable[[], object] | None = None,
        name: str | None = None,
        layer_id: str | None = None,
        id: str | None = None,
        extra_keys: Iterable[int] = (),
        alive_check: Callable[..., bool] | None = None,
        alive: Callable[..., bool] | None = None,
    ) -> NavigationLayer:
        """Deprecated alias: build a ``NavigationLayer`` and push via ``push_layer``."""
        if isinstance(owner_or_layer, NavigationLayer):
            layer = owner_or_layer
        else:
            layer = NavigationLayer(
                owner_or_layer,
                kind,
                section=section,
                rows=rows,
                opener=opener,
                on_close=on_close,
                close=close,
                close_callback=close_callback,
                name=name,
                layer_id=layer_id,
                id=id,
                extra_keys=extra_keys,
                alive_check=alive_check,
                alive=alive,
            )
        result = self.push_layer(layer)
        assert isinstance(result, NavigationLayer)
        return result

    def pop_navigation_layer(
        self,
        layer_or_owner: NavigationNode | QWidget | None = None,
    ) -> bool:
        """Deprecated alias of :meth:`pop_layer`."""
        return self.pop_layer(layer_or_owner)

    def link_below(self, owner: QWidget, flyout: QWidget) -> None:
        """Back-compat: link *flyout* as *owner*'s continuation on side "below".

        Thin wrapper over :meth:`link`; see there for the registry semantics.
        """
        self.link(owner, flyout, "below")

    @staticmethod
    def _normalize_side(side: str | None) -> str:
        side_norm = (side or "below").lower().strip()
        if side_norm not in ("above", "below", "left", "right"):
            side_norm = "below"
        return side_norm

    def link(self, owner: QWidget, flyout: QWidget, side: str = "below") -> None:
        """Register *flyout* as *owner*'s keyboard continuation on *side*.

        Per-``(owner, side)`` registry: a widget may carry one flyout per
        side — e.g. a value pill *above* (`side="above"`) **and** a settings
        panel *below* (`side="below"`) — without either clobbering the other.
        The old single-slot ``link_below`` silently overwrote the previous
        flyout despite ``bind_flyout`` advertising four sides; sections that
        know the direction read :meth:`extension_for` directly.

        Mirrors ``FlyoutManager.link()``'s registry style — a plain
        owner→flyout (and reverse) lookup table, not a callback threaded
        through some section's constructor, so any ``NavigationSection``
        can offer this without knowing which specific flyout (if any) is
        currently attached to a given widget, and any flyout can find its
        way back to the exact widget it's attached to.

        Intended use: a section whose ``navigate()`` would otherwise move
        past *owner* on a boundary key (e.g. ``ToolbarRowsSection`` jumping
        to the next row on ``Key_Up``) should first check
        :meth:`extension_for` for that direction and, if set, focus into the
        flyout instead.  The flyout's own boundary handling (e.g. Up from its
        first control) can symmetrically check :meth:`extension_owner` to
        return focus to *owner* specifically — generic section adjacency
        (:meth:`_neighbor`) has no notion that a flyout belongs to one
        particular widget rather than to the whole row/section.

        Several widgets can link the *same* flyout (e.g. every button in a
        group, all opening one shared panel below the group) — the reverse
        lookup :meth:`extension_owner` therefore isn't fixed at link time;
        it tracks whichever owner was most recently used to actually enter
        the flyout (stamped by :meth:`extension_for` itself, since that's
        only ever called right before entering).

        The link is a static registration, not tied to *flyout*'s current
        visibility — :meth:`extension_for` filters on that at lookup time,
        so callers don't need to unlink on every hide, only when the pairing
        itself goes away (or never, for a long-lived owner+flyout pair — both
        sides auto-drop on destruction, same as :meth:`register`).
        """
        side_norm = self._normalize_side(side)
        if isinstance(owner, QObject):
            owner.destroyed.connect(lambda _obj=None, o=owner: self._forget_owner(o))
        if isinstance(flyout, QObject):
            flyout.destroyed.connect(lambda _obj=None, f=flyout: self._forget_flyout(f))
        self._extensions.setdefault(owner, {})[side_norm] = flyout
        self._flyout_side[flyout] = side_norm

    def link_group(self, group: QWidget, flyout: QWidget, side: str = "below") -> None:
        """Register *flyout* as the keyboard continuation of a whole *group*.

        One registration serves every focusable member of *group*: a member
        button resolves it by walking its parent chain (:meth:`extension_for`),
        so a host no longer has to bind the same panel to each child
        individually (and keep that list in sync as the group changes).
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

    def unlink_below(self, owner: QWidget) -> None:
        self.unlink(owner, "below")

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
        :meth:`extension_owner`, so the flyout's own Up/Down exit can return
        focus to the exact widget the user entered from.
        """
        side_norm = self._normalize_side(side)
        if (id(owner), side_norm) in self._skip_extension:
            # One-shot skip set by the flyout boundary handoff (see
            # eventFilter): continue from the anchor WITHOUT re-entering the
            # flyout we just left.
            return None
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

    def extension_below(self, owner: QWidget) -> QWidget | None:
        """Return *owner*'s linked flyout, preferring side "below".

        Back-compat shim over :meth:`extension_for`: the registry is now
        per-side, so callers that know the direction should use
        :meth:`extension_for` directly; this keeps the old single-lookup
        contract working (below first, then any other linked side).
        """
        for side in ("below", "above", "left", "right"):
            flyout = self.extension_for(owner, side)
            if flyout is not None:
                return flyout
        return None

    def extension_owner(self, flyout: QWidget) -> QWidget | None:
        """Return the widget *flyout* was linked below via
        :meth:`link_below`, if it's still valid and visible — else
        ``None``.
        """
        owner = self._extension_owners.get(flyout)
        if owner is None:
            return None
        if not shiboken6.isValid(owner) or not owner.isVisible():  # type: ignore[attr-defined]
            return None
        return owner

    # ------------------------------------------------------------------
    # Simplified public API — один вызов вместо link_below + show_aligned +
    # grab/register комбо. Надёжнее: потребитель не знает про proxy/flyout_group.
    # ------------------------------------------------------------------

    def bind_flyout(
        self,
        anchor: QWidget,
        flyout: QWidget,
        *,
        side: str = "below",
        mode: str = "preview",
    ) -> None:
        """Связать *anchor* → *flyout* как продолжение тулбара.

        *side* — визуальная сторона: ``"above"|"below"|"left"|"right"``
        (Up/Down/Left/Right входит, примеры: PanelVisibility/ColorOptions —
        ``"above"`` → Up, MagnifierSettings — ``"below"`` → Down).
        *mode* — ``"preview"`` (grab=False, без прокси, один ring) или
        ``"interactive"`` (grab=True, с секцией). Библиотека сейчас
        рассчитана только на ``QWidget`` (не ``QGraphicsItem`` и т.п.),
        поэтому side — чисто метаданная без геометрии.

        Это тонкая обёртка над :meth:`link` + метаданными side/mode,
        которую :class:`ToolbarRowsSection` / :class:`IconListNavSection`
        читают вместо гарда по ``flyout_group``. Старый :meth:`link_below`
        остаётся для совместимости (side по умолчанию ``"below"``).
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
        """Связать *group* → *flyout* для ВСЕХ фокусируемых членов группы.

        Владелец — сама группа: член резолвит флайоут через
        :meth:`extension_for`, поднимаясь по цепочке родителей, так что хост
        биндит панель один раз на группу (а не по кнопке через цикл и не
        держит список детей в синхроне). См. :meth:`link_group`.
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

    def bind_preview(
        self,
        anchor: QWidget,
        flyout: QWidget,
        *,
        side: str = "below",
    ) -> None:
        """Алиас :meth:`bind_flyout` для превью (grab=False, без прокси).

        *side* — ``"above"|"below"|"left"|"right"``. Пока библиотека
        поддерживает только ``QWidget`` (не ``QGraphicsItem`` и т.п.),
        поэтому side — просто метаданная для :class:`ToolbarRowsSection`
        и :class:`IconListNavSection`, без авто-геометрии.
        """
        self.bind_flyout(anchor, flyout, side=side, mode="preview")

    def focus_section_for_owner(self, owner: QObject) -> bool:
        """Focus into the ``NavigationSection`` registered for *owner*
        (its :meth:`NavigationSection.focus_first`), or ``False`` if none
        is registered.

        A live lookup against the current registry — nothing cached, so
        nothing to go stale — for callers that need to re-enter a specific
        section by identity rather than by spatial adjacency
        (:meth:`_neighbor`, which only knows registration order). E.g. a
        sidebar list handing focus to whichever content page is currently
        active, via a callable the host wires in (see
        ``IconListNavSection``'s ``on_exit_right``).
        """
        for candidate_owner, spec in self._sections:
            if candidate_owner is owner:
                return spec.focus_first(reason=self.current_focus_reason())
        return False

    # ------------------------------------------------------------------
    # Cross-section navigation helpers
    # ------------------------------------------------------------------

    def _section_index(self, owner: QObject) -> int | None:
        for i, (o, _) in enumerate(self._sections):
            if o is owner:
                return i
        return None

    @staticmethod
    def _safe_owns(spec: NavigationSection, widget: QWidget) -> bool:
        """Host ``owns()`` must never break the app-wide event filter.

        Sections are host-implemented; an exception here would propagate
        out of ``eventFilter`` and kill arrow-key handling for the whole
        application. Log and treat as "not owned".
        """
        try:
            return bool(spec.owns(widget))
        except Exception:
            logger.exception(
                "NavigationSection.owns() raised for %s",
                type(spec).__name__,
            )
            return False

    @staticmethod
    def _safe_navigate(spec: NavigationSection, key: int, widget: QWidget) -> bool:
        """Host ``navigate()`` must never break the app-wide event filter.

        Log and treat as declined (the manager then tries the adjacent
        section, same as an explicit ``False``).
        """
        try:
            return bool(spec.navigate(key, widget))
        except Exception:
            logger.exception(
                "NavigationSection.navigate() raised for %s",
                type(spec).__name__,
            )
            return False

    def _neighbor(self, owner: QObject, direction: int) -> tuple[QObject, NavigationSection] | None:
        idx = self._section_index(owner)
        if idx is None:
            return None
        target = idx + direction
        while 0 <= target < len(self._sections):
            candidate_owner, candidate_section = self._sections[target]
            # A section whose owner isn't currently visible belongs to a
            # background tab/page (e.g. a long-lived section registered
            # once at startup, like the session picker, that stays
            # registered while another workspace tab is active). Handing
            # focus to it would move Qt's focus widget onto something
            # off-screen — hasFocus() still reports True, but nothing ever
            # paints, so the focus ring silently vanishes app-wide. Skip
            # past it to the next section in the same direction instead.
            #
            # shiboken6.isValid() guards a widget whose C++ side was
            # deleted without a matching unregister() (e.g. a test that
            # resets NavigationManager._instance without tearing down
            # every registered section first) — isVisible() on such a
            # widget doesn't raise a catchable Python exception, it can
            # corrupt the interpreter, so it must never be called at all
            # once the object is known-invalid.
            if isinstance(candidate_owner, QWidget) and not shiboken6.isValid(candidate_owner):  # type: ignore[attr-defined]
                target += direction
                continue
            if not isinstance(candidate_owner, QWidget) or candidate_owner.isVisible():
                return self._sections[target]
            target += direction
        return None

    # ------------------------------------------------------------------
    # Modal sections
    # ------------------------------------------------------------------

    def _modal_ceiling(self) -> tuple[int, QWidget, NavigationSection] | None:
        """Last registered modal section whose QWidget owner is live+visible.

        The ceiling index splits the registry: sections at or below it are
        behind the modal overlay (their widgets must not receive keys or
        focus), sections registered after it sit above and keep their normal
        behaviour. ``None`` when no modal section is currently visible.
        """
        result: tuple[int, QWidget, NavigationSection] | None = None
        for idx, (owner, spec) in enumerate(self._sections):
            if not getattr(spec, "modal", False):
                continue
            if not isinstance(owner, QWidget):
                continue
            # shiboken6.isValid() guards a widget whose C++ side was deleted
            # without a matching unregister() — same reason as _neighbor.
            if not shiboken6.isValid(owner):  # type: ignore[attr-defined]
                continue
            if owner.isVisible():
                result = (idx, owner, spec)
        return result

    def _effective_section_index(self, focused: QWidget | None) -> int | None:
        """Last registry index that claims *focused* (owns() or bare owner).

        "Last" matters for modal handling: a widget claimed by several
        sections belongs to the topmost one, and that section's
        ceiling/normal-behaviour decision should win.
        """
        if focused is None:
            return None
        result: int | None = None
        for idx, (owner, spec) in enumerate(self._sections):
            if focused is owner or self._safe_owns(spec, focused):
                result = idx
        return result

    def _modal_tab_ring(
        self, owner: QWidget, *, backward: bool = False
    ) -> list[QWidget]:
        """Move focus to the next/previous tab-focusable widget inside *owner*.

        Walks the window focus chain from *owner*, keeping owner itself and
        its descendants. An empty ring falls back to the section's own
        ``focus_first``; either way the caller consumes the Tab/Backtab.
        Returns the ring as built.
        """
        ring: list[QWidget] = []
        seen: set[int] = set()
        current: QWidget | None = owner
        while current is not None and id(current) not in seen:
            seen.add(id(current))
            try:
                if (
                    (current is owner or owner.isAncestorOf(current))
                    and current.isVisible()
                    and current.isEnabled()
                    and bool(current.focusPolicy() & Qt.FocusPolicy.TabFocus)
                ):
                    ring.append(current)
                current = current.nextInFocusChain()
            except Exception:
                break
            if current is owner:
                break
        if not ring:
            for candidate_owner, spec in self._sections:
                if candidate_owner is owner:
                    spec.focus_first(reason=self.current_focus_reason())
                    break
            return ring
        focused = QApplication.focusWidget()
        if focused is not None and focused in ring:
            step = -1 if backward else 1
            target = ring[(ring.index(focused) + step) % len(ring)]
        else:
            target = ring[-1] if backward else ring[0]
        target.setFocus(self.current_focus_reason())
        # Scroll the ring target into view, reusing the sections' own helper
        # (imported lazily — navigation_sections imports this module).
        from .navigation_sections import _ensure_visible

        _ensure_visible(target)
        return ring

    def _reclaim_modal_focus(self, owner: QObject, spec: NavigationSection) -> None:
        """Pull focus back inside the modal ceiling after a foreign FocusIn.

        Deferred one event-loop tick so the stealing widget finishes its own
        focus handling first; guarded by ``_modal_reclaim_pending`` so a
        burst of FocusIn events schedules at most one reclaim.
        """
        if self._modal_reclaim_pending:
            return
        self._modal_reclaim_pending = True

        def _reclaim() -> None:
            self._modal_reclaim_pending = False
            if not shiboken6.isValid(self):  # type: ignore[attr-defined]
                return
            ceiling = self._modal_ceiling()
            if ceiling is None:
                return
            ceiling_idx, ceiling_owner, ceiling_spec = ceiling
            if ceiling_owner is not owner or ceiling_spec is not spec:
                # Ceiling moved (owner unregistered or replaced) — stale.
                return
            focused = QApplication.focusWidget()
            if not isinstance(focused, QWidget):
                return
            if focused.window() is not ceiling_owner.window():
                return
            if focused is ceiling_owner or self._safe_owns(ceiling_spec, focused):
                return
            effective = self._effective_section_index(focused)
            if effective is not None and effective > ceiling_idx:
                return  # above the ceiling — normal behaviour
            ceiling_spec.focus_first(reason=self.current_focus_reason())

        try:
            QTimer.singleShot(0, _reclaim)
        except Exception:
            self._modal_reclaim_pending = False

    def _track_keyboard_focus(self, widget: QWidget) -> None:
        try:
            if getattr(widget, "_keyboard_focus", False):
                if widget not in self._keyboard_focus_registry:
                    self._keyboard_focus_registry.add(widget)
                    try:
                        ref = weakref.ref(widget)
                        widget.destroyed.connect(lambda _obj=None, r=ref: self._keyboard_focus_registry.discard(r()))  # type: ignore[attr-defined]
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
            from sli_ui_toolkit.ui.managers.navigation_sections import _ensure_visible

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
        if event.type() == QEvent.Type.FocusIn:
            # Track the last widget that received focus via keyboard
            # (OtherFocusReason / TabFocusReason / ActiveWindowFocusReason)
            # so flyouts can query it at open time.
            reason = event.reason()
            # FocusIn precedes the focusChanged signal, so this is the reason
            # _scroll_focus_into_view gates on when the signal arrives.
            self._pending_focus_reason = reason
            widget = obj if isinstance(obj, QWidget) else None
            _debug = nav_debug_enabled()
            if _debug and widget is not None:
                nav_debug(
                    "[nav] FocusIn reason=%s widget=%s kb_focus=%s widget_reason=%s",
                    reason.name,
                    widget_label(widget),
                    getattr(widget, "_keyboard_focus", None),
                    getattr(widget, "_last_focus_reason", None),
                )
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
                else:
                    # Keep last_keyboard_focus, and ensure the newly focused
                    # Button doesn't evaporate ring (Button.focusInEvent also
                    # has a preserve, this is the manager-side counterpart).
                    if _debug:
                        nav_debug(
                            "[nav] FocusIn Mouse but last_input keyboard — preserve last_keyboard_focus=%s",
                            widget_label(self._last_keyboard_focus),
                        )
            elif widget is not None:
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
                # the click point.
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
            # Canonical layers guard focus first: a foreign FocusIn outside the
            # top layer owner in the same window is reclaimed; while a layer is
            # active it outranks any existing modal section's reclaim.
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
                        else:
                            active = layer.active_focus
                            owns_focus = active is not None and widget_inside_node(
                                layer, active
                            )
                            if owns_focus:
                                schedule_node_focus_reclaim(self, layer)
                else:
                    ceiling = self._modal_ceiling()
                    if ceiling is not None:
                        ceiling_idx, ceiling_owner, ceiling_spec = ceiling
                        if widget.window() is ceiling_owner.window():
                            inside = self._safe_owns(ceiling_spec, widget) or widget is ceiling_owner
                            if not inside:
                                effective = self._effective_section_index(widget)
                                if effective is None or effective <= ceiling_idx:
                                    self._reclaim_modal_focus(ceiling_owner, ceiling_spec)
            return False  # never consume FocusIn

        if event.type() == QEvent.Type.FocusOut:
            # Убрали фокус (например, Esc закрыл флайаут, фокус ушел в None
            # или на контейнер) — stale _keyboard_focus на старом виджете
            # иначе останется висеть кольцом без hasFocus (но paint все равно
            # может его показать в следующем кадре до Button.focusOut).
            _w = obj if isinstance(obj, QWidget) else None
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
            pos_fn = getattr(event, "globalPosition", None)
            _debug = nav_debug_enabled()
            if pos_fn is not None:
                try:
                    _pt = pos_fn().toPoint()
                except Exception:
                    _pt = None
                if isinstance(_pt, QPoint):
                    self._realign.last_click_pos = _pt
                    self._realign.realign_pending = True
                else:
                    self._realign.cancel()
                if _debug:
                    _dbg_pos = self._realign.last_click_pos
                    if isinstance(_dbg_pos, QPoint):
                        clicked_at = QApplication.widgetAt(_dbg_pos)
                        nav_debug(
                            "[nav] MouseButtonPress pos=(%d, %d) widgetAt=%s",
                            _dbg_pos.x(),
                            _dbg_pos.y(),
                            widget_label(clicked_at),
                        )
            focused = QApplication.focusWidget()
            if _debug:
                nav_debug(
                    "[nav] MouseButtonPress focused=%s keyboard_focus=%s",
                    widget_label(focused),
                    getattr(focused, "_keyboard_focus", None) if focused else None,
                )
            if focused is not None:
                changed = False
                if getattr(focused, "_keyboard_focus", False):
                    focused._keyboard_focus = False  # type: ignore[attr-defined]
                    try:
                        self._keyboard_focus_registry.discard(focused)
                    except Exception:
                        pass
                    changed = True
                # Always stamp _last_focus_reason on mouse press so flyouts
                # reading it at open time see MouseFocusReason — even when
                # the click re-focused a widget that still carried a stale
                # keyboard reason from a previous Tab/arrow grant (focusIn
                # doesn't re-fire on an already-focused widget).
                old_reason = getattr(focused, "_last_focus_reason", None)
                if hasattr(focused, "_last_focus_reason"):
                    focused._last_focus_reason = Qt.FocusReason.MouseFocusReason
                    changed = True
                if changed:
                    focused.update()
                    if _debug:
                        nav_debug(
                            "[nav] MouseButtonPress cleared ring on %s (was kb=%s reason=%s→Mouse)",
                            widget_label(focused),
                            getattr(focused, "_keyboard_focus", None),
                            old_reason.name if old_reason is not None else "None",
                        )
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
            self._last_input_keyboard = True
            return False

        if event.type() != QEvent.Type.KeyPress:
            return False

        key = event.key()
        if key in _MODIFIER_KEYS:
            # A bare modifier press is not keyboard navigation (see
            # ``_MODIFIER_KEYS``) — leave the input modality unchanged so a
            # Ctrl-held window move / screenshot never lights the focus ring.
            return False
        self._last_input_keyboard = True
        _debug = nav_debug_enabled()

        # Canonical layers own navigation exclusively while a transient/modal
        # layer or an owning base surface is live: dispatch only to the top
        # layer and never fall through to the legacy section/modal adapter.
        self._canonical_legacy_handoff = False
        receiver = obj if isinstance(obj, QWidget) else None
        layer_result = dispatch_canonical_key(self, event, key, receiver)
        hand_off = self._canonical_legacy_handoff
        self._canonical_legacy_handoff = False
        if layer_result is not None and not hand_off:
            if layer_result:
                self._realign.realign_pending = False
            return layer_result

        # Whether this press already realigned focus onto the last click
        # point. The two `return False` sites below normally yield a key
        # to Qt's ordinary delivery, which targets whatever widget Qt
        # resolved as the receiver *before* this filter ran -- a
        # setFocus() here can't retarget that same event, only the next
        # one. When realignment did move focus, those sites instead
        # forward this exact event straight to the newly-focused widget's
        # keyPressEvent() (the same trial-dispatch technique
        # ToolbarRowsSection._widget_handles uses) and consume it
        # themselves, rather than trusting Qt to redeliver to the right
        # place.
        realigned = False
        if key in _ARROWS and self._realign.realign_pending:
            self._realign.realign_pending = False
            realigned = self._realign.realign_to_last_click(self)
            if _debug and realigned:
                nav_debug("[nav] %s realigned to click", _key_name(key))

        if _debug and key in _ARROWS:
            focused = QApplication.focusWidget()
            nav_debug(
                "[nav] eventFilter key=%s mods=%s focused=%s sections=%d %s",
                _key_name(key),
                self.current_key_modifiers(),
                widget_label(focused),
                len(self._sections),
                [(type(s).__name__, type(o).__name__) for o, s in self._sections],
            )

        # Modal ceiling (see NavigationSection.modal): while a visible modal
        # section owns the window, no key or focus may leave it. Placed after
        # the realign block (a realign is itself focus movement, which the
        # ceiling check below must see) and before the extra_keys/arrow
        # dispatch, which would otherwise hand the key to a neighbour.
        ceiling = self._modal_ceiling()
        if ceiling is not None:
            ceiling_idx, ceiling_owner, ceiling_spec = ceiling
            focused = QApplication.focusWidget()
            effective = self._effective_section_index(focused)
            if effective is None or effective <= ceiling_idx:
                if _debug:
                    nav_debug("[nav] modal ceiling=%s", type(ceiling_owner).__name__)
                modal_keys = (
                    _ARROWS
                    | getattr(ceiling_spec, "extra_keys", frozenset())
                    | {Qt.Key.Key_Tab, Qt.Key.Key_Backtab}
                )
                if key in modal_keys:
                    if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                        self._modal_tab_ring(
                            ceiling_owner, backward=key == Qt.Key.Key_Backtab
                        )
                        return True
                    inside = focused is not None and (
                        focused is ceiling_owner
                        or self._safe_owns(ceiling_spec, focused)
                    )
                    if not inside:
                        # Focus is outside (or nowhere): pull it in on THIS
                        # press rather than trusting a redelivery.
                        ceiling_spec.focus_first(reason=self.current_focus_reason())
                        return True
                    if self._safe_navigate(ceiling_spec, key, focused):
                        return True
                    if key in _ARROWS:
                        # Modal edge: never hand off to a neighbour and never
                        # let the key bubble natively — the tab behind the
                        # veil must see nothing.
                        return True
                    # Non-arrow extra key (Esc-like): stays native inside the
                    # overlay, same as the non-modal path.
                    return self._realign.yield_to_native(focused, event, realigned)

        if key not in _ARROWS or key in _HORIZONTAL:
            # Not a plain vertical arrow — only intercept if a section that
            # owns the focused widget explicitly requests this key via
            # extra_keys. This covers both non-arrow extra keys (Enter/
            # Escape for flyouts) and Left/Right: by default Left/Right are
            # left alone for native widget handlers (tab bars, spin boxes,
            # etc.), but a section can opt in (e.g. ToolbarRowsSection, to
            # move focus within a toolbar row) by listing them in
            # extra_keys — nothing changes for sections that don't.
            focused = QApplication.focusWidget()
            if focused is None:
                return False
            wants_key = any(
                key in getattr(spec, "extra_keys", frozenset())
                for owner, spec in self._sections
                if self._safe_owns(spec, focused) or focused is owner
            )
            if _debug and not wants_key:
                nav_debug(
                    "[nav] extra_keys: key=%s focused=%s wants_key=False sections=%d",
                    _key_name(key),
                    widget_label(focused),
                    len(self._sections),
                )
            if not wants_key:
                return self._realign.yield_to_native(focused, event, realigned)
        else:
            focused = QApplication.focusWidget()
            if focused is None:
                return False

        if realigned and _debug:
            # Re-anchored onto the last click. This same press now navigates
            # from the freshly-anchored widget, which is what
            # ClickRealignCoordinator's docstring has always described
            # ("re-anchors the ring ... then lets that same key press navigate
            # from there"). It used to be consumed as reveal-only, which made
            # the first arrow after *every* mouse click a dead keypress --
            # two presses to move one step, and in a section whose realign
            # target is its own container the revealed ring landed on a
            # non-item, so the first press looked like it did nothing at all.
            nav_debug(
                "[nav] %s realigned to click, navigating from %s",
                _key_name(key),
                widget_label(focused),
            )

        for owner, spec in self._sections:
            if not self._safe_owns(spec, focused):
                # The registered owner widget itself can legitimately hold
                # focus (e.g. right after its page becomes active, before
                # anything inside it has been explicitly focused) without
                # `owns()` claiming it -- a section's `owns()` typically
                # matches its *content* (rows/children), not the bare
                # owner. Bootstrap into the section on any arrow key
                # instead of silently dropping it: this also sidesteps
                # activation-time races where the content wasn't focusable
                # yet (hidden/disabled) when the owner first got focus.
                if focused is owner and key in _ARROWS and spec.focus_first(reason=self.current_focus_reason()):
                    if _debug:
                        new_focus = QApplication.focusWidget()
                        nav_debug(
                            "[nav] %s bootstrap -> %s via %s",
                            _key_name(key),
                            widget_label(new_focus),
                            type(owner).__name__,
                        )
                    return True
                continue

            if _debug:
                nav_debug(
                    "[nav] key=%s focused=%s section=%s",
                    _key_name(key),
                    widget_label(focused),
                    type(owner).__name__,
                )
            if self._safe_navigate(spec, key, focused):
                if _debug:
                    new_focus = QApplication.focusWidget()
                    if new_focus is not focused:
                        nav_debug(
                            "[nav] -> %s",
                            widget_label(new_focus),
                        )
                    else:
                        nav_debug("[nav] consumed (no movement)")
                return True

            # Section declined — try adjacent section on boundary keys.
            # A flyout that declined Up/Down hands the key back to the widget
            # it was entered from (its extension owner) and lets THAT widget's
            # own section continue: registration order is meaningless for a
            # flyout (its section is appended when shown), so the plain
            # neighbour hop below would land on that section's focus_first/
            # focus_last — Up out of a value pill jumped to the toolbar's
            # BOTTOM row instead of the row above the anchor.
            if key in (_EXIT_UP | _EXIT_DOWN) and isinstance(focused, QWidget):
                flyout_owner = self.extension_owner(focused)
                if flyout_owner is not None:
                    side = "above" if key in _EXIT_UP else "below"
                    target_spec = next(
                        (
                            spec
                            for section_owner, spec in self._sections
                            if section_owner is not owner
                            and self._safe_owns(spec, flyout_owner)
                        ),
                        None,
                    )
                    if target_spec is not None:
                        token = (id(flyout_owner), side)
                        self._skip_extension.add(token)
                        try:
                            if self._safe_navigate(target_spec, key, flyout_owner):
                                return True
                        finally:
                            self._skip_extension.discard(token)
            ref_x = focused.mapToGlobal(focused.rect().center()).x()
            if key in _EXIT_DOWN:
                neighbor = self._neighbor(owner, +1)
                if neighbor is not None and neighbor[1].focus_first(ref_x, reason=self.current_focus_reason()):
                    if _debug:
                        new_focus = QApplication.focusWidget()
                        nav_debug(
                            "[nav] -> %s via %s",
                            widget_label(new_focus),
                            type(neighbor[0]).__name__,
                        )
                    return True
                if _debug:
                    idx = self._section_index(owner)
                    nav_debug(
                        "[nav] no neighbor DOWN for %s idx=%s sections=%s",
                        type(owner).__name__, idx,
                        [(type(o).__name__, id(o)) for o, _ in self._sections],
                    )
            elif key in _EXIT_UP:
                neighbor = self._neighbor(owner, -1)
                if neighbor is not None and neighbor[1].focus_last(ref_x, reason=self.current_focus_reason()):
                    if _debug:
                        new_focus = QApplication.focusWidget()
                        nav_debug(
                            "[nav] -> %s via %s",
                            widget_label(new_focus),
                            type(neighbor[0]).__name__,
                        )
                    return True
                if _debug:
                    idx = self._section_index(owner)
                    nav_debug(
                        "[nav] no neighbor UP for %s idx=%s sections=%s",
                        type(owner).__name__, idx,
                        [(type(o).__name__, id(o)) for o, _ in self._sections],
                    )

            # Section declined and no neighbor took over — consume
            # Up/Down to prevent infinite re-delivery by Qt.
            if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
                if _debug:
                    nav_debug("[nav] consumed (no neighbor)")
                return True

        # No section claimed the focused widget.  Do NOT fall back to
        # walking the parent chain — that would incorrectly claim overlay
        # widgets (flyouts, popups) that are parented inside a section's
        # widget tree but should handle their own keyboard navigation.
        return self._realign.yield_to_native(focused, event, realigned)


# ------------------------------------------------------------------
# Фасад для потребителя — один вызов вместо link_below + side + mode +
# GroupShowPolicy/pinned. Оркестрирует Navigation + FlyoutManager, ядра
# остаются раздельны.
# ------------------------------------------------------------------


def bind_flyout(
    anchor: QWidget,
    flyout: QWidget,
    *,
    side: str = "below",
    mode: str = "preview",
) -> None:
    """Один вызов вместо трёх проволочек.

    Делает :meth:`NavigationManager.bind_flyout` (side→Up/Down/Left/Right)
    + ``FlyoutManager.link`` для ``contains_global``/hover-контеймента.
    Потребитель импортит из одного места::

        from sli_ui_toolkit.managers import bind_flyout
        bind_flyout(btn, flyout, side="above")  # preview без прокси, один ring

    Декларативная альтернатива — задать ``flyout._nav_side`` на классе
    и не вызывать императивно вовсе (менеджер читает атрибут).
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
    """Один вызов на всю группу вместо ``bind_flyout`` на каждую кнопку.

    Владелец флайоута — группа: любой её фокусируемый член резолвит флайоут
    через ``NavigationManager.extension_for`` (подъём по родителям), поэтому
    хост не ведёт список детей и не переподключает их при изменении группы::

        from sli_ui_toolkit.managers import bind_group_flyout
        bind_group_flyout(group, panel, side="below")  # Down из любого члена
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
    """Один вызов вместо 5× show_aligned + enter/leave/focus/Enter/Esc.

    Заменяет ~90 строк в каждом ColorSettingsButton-подобном якоре:
    ``enterEvent/leaveEvent/focusIn/mousePress/keyPress/focusOut`` +
    ``update_state/has_visible_actions`` гарды + ``schedule/cancel_auto_hide``.

    Делает ``bind_flyout(anchor, flyout, side)`` + ставит ``_AutoPreviewController``
    (eventFilter на якоре) который автоматом показывает preview без кражи фокуса,
    по Enter/клику — interactive с ``_nearest_focus``/``_nav_exit``.

    Breaking: старый ручной wiring можно удалить целиком.
    """
    from sli_ui_toolkit.ui.managers.auto_preview import bind_auto_preview as _bind

    _bind(anchor, flyout, side=side)


def declare_navigation_rows(
    owner: QWidget,
    rows: list[QWidget | None],
    *,
    tag: str = "rows",
) -> None:
    """Один вызов вместо 15 строк _rows + _register_nav_section — для ЛЮБОГО виджета.

    Работает для тулбара, диалога настроек, панели, группы кнопок, любого
    контейнера с рядами виджетов. Не только тулбар — любой QWidget, который
    хочет Up/Down по рядам и Left/Right внутри ряда.
    """
    try:
        from sli_ui_toolkit.ui.managers.navigation_sections import ToolbarRowsSection

        section = ToolbarRowsSection(lambda: rows, tag=tag)
        NavigationManager.get_instance().register(owner, section)
    except Exception:
        pass


def declare_toolbar_navigation(
    owner: QWidget,
    rows: list[QWidget | None],
    *,
    tag: str = "toolbar",
) -> None:
    """Декларативный хелпер для тулбара/панели — обёртка над ``declare_navigation_rows``.

    Использует ``WidgetDescriptor.navigation`` + ``register_navigation`` путь
    (см. ``plan_navigation_descriptor_unification.md`` §5), чтобы регистрация
    шла через единый дескриптор, а не напрямую через ``NavigationManager.register``.
    Убирает per-tab ``_toolbar_rows()`` + ``_register_nav_section()`` 15 строк.

    Пример::

        declare_toolbar_navigation(self._widget, [self._widget.toolbar, self._widget.footer], tag="multi-compare")

    Breaking API allowed — алиас к ``declare_navigation_rows`` с более явным именем
    для тулбаров (Phase 3 ``plan_navigation_simplification.md``).
    """
    # Keep single codepath — delegate to declare_navigation_rows so behavior stays identical
    declare_navigation_rows(owner, rows, tag=tag)


def auto_navigation(owner: QWidget, *, tag: str = "auto") -> None:
    """Zero-config: Up→сверху, Down→снизу, Left→слева, Right→справа — без ручных rows.

    Находит все StrongFocus виджеты внутри owner, кластеризует по y в ряды,
    внутри ряда сортирует по x. Заменяет calendar_manager / checkbox_manager
    и т.д. — один вызов вместо 40+ строк.

    Пример::

        from sli_ui_toolkit.managers import auto_navigation
        auto_navigation(calendar_widget)          # календарь
        auto_navigation(checkbox_group_widget)    # чекбоксы
        auto_navigation(any_container)            # любой контейнер

    Для флайаутов дополнительно: ``bind_auto_preview(btn, flyout, side="above")``
    + ``flyout._nearest_focus=True`` / ``_nav_exit="down"`` (см. BaseFlyout).
    """
    try:
        from sli_ui_toolkit.ui.managers.navigation_sections import AutoNavigationSection

        section = AutoNavigationSection(owner, tag=tag)
        NavigationManager.get_instance().register(owner, section)
    except Exception:
        pass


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


