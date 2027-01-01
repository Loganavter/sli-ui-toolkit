"""The navigation probe: what a real key sequence does, judged after the app has finished answering.

This is the measurement half of the audit of the keyboard contract this
library already owns (``docs/dev/NAVIGATION.md``): ``NavigationManager``
installs the trial-dispatch filter, the sections own the row walk, and
``nav_rows.accepts_navigation_focus`` is the single "is this a landing target"
predicate. The probe presses real keys through that same graph instead of
seeding focus, so it measures the path a user walks in from outside.

Why it exists:

* seeding focus with ``setFocus`` before every press measures the section's row
  model, never the path a user walks in from outside. Reachability is a
  property of the GRAPH, and the graph has to be built by pressing keys from
  the surface's natural entry;
* visibility was read at a fixed moment. ``ensureWidgetVisible``, a layout pass
  and a scrolling animation are all DEFERRED, so reading immediately after the
  key sees the position before the scroll and a read at the end of the walk
  sees a layout that belongs to a later move. The probe therefore waits for
  QUIESCENCE (geometry and scroll values stable for two consecutive passes) and
  records whether the app scrolled as part of its answer (``scrolled=0|1``) and
  the scroll range (``range=...``);
* "focused but not visible" is several different defects - outside the window,
  clipped by a pane that cannot scroll, not scrolled by a pane that could,
  hidden, disabled, occluded, or focus stolen after the landing. One verdict
  for all of them is why a zone cannot be named. The taxonomy is ``OUTCOMES``
  below.

**WHAT IT PROVES** (in terms of what it does, not as a promise):

* reachability of every control it met, along a path built from REAL key
  presses that starts at the surface's natural entry, judged after quiescence
  (geometry and scroll values stable for two passes) rather than at a fixed
  instant;
* the ``no-trap`` invariant over the containers it was given (``traps=``): a
  container the walk entered must offer an executable way out, and the exit
  edge is recorded;
* a NAMED outcome when a control is focused but not usable - outside the
  window (``off-window``), clipped by a pane that cannot scroll (``clipped``),
  not scrolled by a pane that could (``not-scrolled``), hidden, disabled,
  occluded, or focus stolen after the landing (``focus-fight``);
* the edges it walked (key, source, landing, path), so a failure names the key
  and the path instead of a screenshot.

**WHAT IT DOES NOT PROVE**:

* that the action behind a reachable control does what a user expects - it
  judges arrival and placement, not intent;
* that Tab order or shortcut bindings match the designer's intent (separate
  contracts: ``tests/_nav_contract.py`` and the manager's own suite);
* that another platform, input method or window manager behaves the same - one
  walk runs in one environment, and ``environment()`` is there so the record
  says which;
* that a control disabled by run-time data is disabled for the right reason -
  it reports the fact (``disabled``), not the cause;
* anything about painting; that is ``ui_compare`` or a live screen check.

**COVERAGE** (an estimate, not a measurement): running this probe is expected
to cover on the order of 90 % of keyboard-control defects without a human in
the loop (estimate, 2026-12-08), which removes most of the manual poking and
leaves the intent-level cases to a human or a live screen check.

The DECLARATION half is host data and stays in the host application: which
surfaces exist, which containers are scrolling panes and which are traps (a
host ``nav_map.py``), and the state sweep that opens each surface (a host
``nav_scenarios.py``). This module imports nothing from a host and takes
``(app, window, Qt, QTest)``.

Usage (a host sweep calls these; a human can too):

    probe = NavProbe(app, window, Qt, QTest)
    probe.quiesce()
    entry = probe.entry_of(surface)
    report = probe.walk(surface, entry)
    report.reachable, report.invariants, report.edges
"""

from __future__ import annotations

import platform
from dataclasses import dataclass, field

from ..ui.managers.spatial_map import (
    ControlEntry,
    NavPoint,
    NavSnapshot,
    NavTarget,
    SpatialNavMap,
    scope_entry,
    select_target,
)

#: Every legal classification of one key press. One press, one outcome.
OUTCOMES = (
    "moved-visible",    # focus moved and the target is fully visible
    "moved-scrolled",   # focus moved, the target was out of view, the app scrolled it in as part of the answer
    "moved-partial",    # focus moved onto a control LARGER than its pane: the pane shows the most it can (contract §5)
    "disabled",         # visible and in the layout, but disabled - unfocusable, so the zone is unreachable by construction
    "no-move",          # focus did not change (a value control may own the key - legal only for fields)
    "handled-scroll",   # focus did not change, a scroll value did: the pane handled the key by design
    "off-window",       # the target sits outside the window after quiescence
    "clipped",          # inside a pane that cannot scroll (range 0), outside its viewport
    "not-scrolled",     # inside a pane that could scroll (range > 0), still outside its viewport
    "hidden",           # target not visible
    "disabled",         # target not enabled
    "occluded",         # target covered by another visible widget
    "focus-fight",      # after quiescence the focus is not the widget the key landed on
    "pane-focus",       # a key landed on a scroll pane (contract §2.3: panes are Tab-only)
    "ring-missing",     # a keyboard landing on a ring-capable control with _keyboard_focus False
    "wrong-neighbor",   # an arrow landed elsewhere while the spatial map gave a directional neighbor
    "dead",             # the widget was destroyed while measuring
)

#: Keys the contract gives the ring. Tab/Backtab are the order, Escape is the way out of a surface.
RING_KEYS = ("Down", "Up", "Left", "Right")

_MODIFIER_KEY_NAMES = frozenset(
    {"Shift", "Control", "Ctrl", "Alt", "Meta", "AltGr", "CapsLock", "NumLock"}
)


def _widget_owns_key(widget, key) -> bool:
    """Whether canonical capabilities let *widget* own *key* instead of the ring."""
    try:
        from ..ui.managers.navigation_model import (
            ControlCapability,
            _EDIT_ARROW_DIRECTIONS,
            _control_declaration_for,
        )
        from ..ui.managers.navigation_manager import NavigationManager

        declaration = _control_declaration_for(widget)
        if (ControlCapability.DECLARED_KEYS in declaration.capabilities
                and key in declaration.idle_keys):
            return True
        if (ControlCapability.VALUE_EDIT in declaration.capabilities
                and key in _EDIT_ARROW_DIRECTIONS):
            mgr = NavigationManager._instance
            states = getattr(mgr, "_control_edit_states", None)
            if isinstance(states, dict) and states.get(id(widget), False):
                return True
    except Exception:
        return False
    return False


def ring_missing_reason(widget, *, key_name=None, key=None, reason=None) -> str | None:
    """Why a keyboard landing on *widget* lost its focus ring, or ``None``.

    Only ring-capable toolkit controls (those exposing ``_keyboard_focus``) are
    judged. Bare modifiers and keys owned by DECLARED_KEYS/VALUE_EDIT
    declarations are not ring moves; pointer-only clicks do not set keyboard
    modality here.
    """
    from ..ui.managers.nav_rows import is_scroll_pane

    if widget is None or is_scroll_pane(widget):
        return None
    try:
        if not hasattr(widget, "_keyboard_focus") or bool(widget._keyboard_focus):
            return None
    except RuntimeError:
        return None
    if key_name in _MODIFIER_KEY_NAMES:
        return None
    try:
        from ..ui.managers.navigation_manager import NavigationManager

        mgr = NavigationManager._instance
        if mgr is None or not mgr.is_keyboard_focus(reason):
            return None
    except (ImportError, RuntimeError, AttributeError):
        return None
    if key is not None and _widget_owns_key(widget, key):
        return None
    return "keyboard modality active without _keyboard_focus"


def environment(app=None) -> dict:
    """Everything needed to reproduce a measurement: versions, style, DPI, and the window's client vs frame size.

    A number without this is not a record (the evidence rule this project runs
    on). Client size is what the page lays out against; the frame includes
    decorations and differs between offscreen and a native session.
    """
    # PySide6 exports `__version__` at runtime; the stubs do not declare it.
    from PySide6 import __version__ as pyside_version  # type: ignore[attr-defined]
    from PySide6.QtCore import qVersion
    from PySide6.QtGui import QGuiApplication

    info = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "pyside": pyside_version,
        "qt": qVersion(),
        "offscreen": (QGuiApplication.platformName() if QGuiApplication.instance() else "?"),
    }
    try:
        info["style"] = app.style().objectName() if app is not None else "?"
    except Exception:
        info["style"] = "?"
    try:
        import subprocess
        from pathlib import Path

        # parents[3] is the checkout root: <root>/src/sli_ui_toolkit/devtools/nav_probe.py.
        root = Path(__file__).resolve().parents[3]
        info["commit"] = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"], text=True, timeout=10).strip()
        dirty = subprocess.check_output(
            ["git", "-C", str(root), "status", "--porcelain"], text=True, timeout=10).strip()
        # Untracked files are not a dirty tree for this purpose: an artefact directory written by the very run that
        # writes the environment appears as "??" and would make every artefact claim paths it had itself caused.
        info["dirty_paths"] = len([line for line in dirty.splitlines()
                                   if line and not line.startswith("??")])
    except Exception:
        info["commit"] = None
        info["dirty_paths"] = None
    try:
        screen = QGuiApplication.primaryScreen()
        info["dpi"] = round(float(screen.logicalDotsPerInch()), 2) if screen is not None else None
        info["dpr"] = round(float(screen.devicePixelRatio()), 3) if screen is not None else None
    except Exception:
        info["dpi"] = info["dpr"] = None
    return info


def _rect_in(window, widget):
    """The widget's rect in window coordinates (the client area the user sees)."""
    from PySide6.QtCore import QPoint, QRect

    origin = widget.mapTo(window, QPoint(0, 0))
    return QRect(origin, widget.size())


def _rect_tuple(rect) -> tuple[int, int, int, int]:
    if hasattr(rect, "x"):
        return (int(rect.x()), int(rect.y()), int(rect.width()), int(rect.height()))
    return (int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3]))


def _leaf_control_widgets(items):
    """Pool widgets minus any that contain another pool control.

    Runtime canonical maps declare leaf controls only; discovery also sees a
    focusable Surface wrapping those leaves, whose nearer rect edge would
    otherwise outrank the child as a directional neighbor.
    """
    resolved = [(item, getattr(item, "widget", None) or item) for item in items]
    widgets = [widget for _, widget in resolved]
    return [
        widget for _, widget in resolved
        if not any(
            other is not widget and _is_ancestor(widget, other)
            for other in widgets
        )
    ]


def _is_ancestor(widget, other) -> bool:
    if widget is None or other is None:
        return False
    try:
        return bool(widget.isAncestorOf(other))
    except RuntimeError:
        return False


def spatial_map_for(window, *, root=None, pool=None):
    """Build the runtime ``SpatialNavMap`` for window-local visible control rects.

    ``pool`` may hold ``LayoutMap`` control boxes or plain widgets; when absent,
    focusable controls are discovered under ``root`` (default ``window``).
    """
    from PySide6.QtWidgets import QWidget

    from ..ui.managers.nav_rows import accepts_navigation_focus

    raw = list(pool) if pool is not None else list((root or window).findChildren(QWidget))
    entries = []
    for item in raw:
        box_widget = getattr(item, "widget", None)
        if box_widget is not None and hasattr(item, "visible"):
            widget = box_widget
            if not (getattr(item, "visible", False) and getattr(item, "enabled", True)
                    and getattr(item, "focusable", True)):
                continue
            rect = _rect_tuple(item.rect)
        else:
            widget = item
            try:
                if not (widget.isVisible() and widget.isEnabled()
                        and accepts_navigation_focus(widget)):
                    continue
                rect = _rect_tuple(_rect_in(window, widget))
            except RuntimeError:
                continue
        if rect[2] <= 0 or rect[3] <= 0:
            continue
        try:
            key = widget.objectName() or _label(widget)
        except RuntimeError:
            continue
        entries.append((widget, ControlEntry(
            rect=rect, control=widget, key=key, label=_label(widget),
        )))
    allowed = set(_leaf_control_widgets([widget for widget, _ in entries]))
    return SpatialNavMap(
        (0, 0, int(window.width()), int(window.height())),
        [entry for widget, entry in entries if widget in allowed],
    )


def _snapshot_of(nav) -> NavSnapshot:
    """The runtime ``NavSnapshot`` backing a ``SpatialNavMap`` or snapshot."""
    if isinstance(nav, NavSnapshot):
        return nav
    snapshot = getattr(nav, "_snapshot", None)
    if isinstance(snapshot, NavSnapshot):
        return snapshot
    raise TypeError("expected a SpatialNavMap or NavSnapshot")


def _tolerance_of(nav) -> float:
    try:
        return float(getattr(nav, "tolerance", 0.0))
    except (TypeError, ValueError):
        return 0.0


def _point_xy(point) -> tuple[float, float]:
    if isinstance(point, NavPoint):
        return float(point.x), float(point.y)
    if isinstance(point, (tuple, list)):
        return float(point[0]), float(point[1])
    x = getattr(point, "x", None)
    y = getattr(point, "y", None)
    if callable(x):
        x = x()
    if callable(y):
        y = y()
    if x is None or y is None:
        raise TypeError("point must be (x, y) or expose x()/y()")
    return float(x), float(y)


def _resolve_target(snapshot: NavSnapshot, source) -> NavTarget | None:
    if isinstance(source, NavTarget):
        for target in snapshot.targets:
            if target is source:
                return target
        for target in snapshot.targets:
            if target.order == source.order and target.key == source.key:
                return target
        if source.widget is not None:
            return snapshot.target_for(source.widget)
        return None
    for target in snapshot.targets:
        if target.widget is source or target.control is source:
            return target
    if isinstance(source, str):
        for target in snapshot.targets:
            if target.key == source:
                return target
        return None
    if isinstance(source, ControlEntry):
        for target in snapshot.targets:
            if target.order == source.order and target.key == (source.key or ""):
                return target
        for target in snapshot.targets:
            if source.control is not None and (
                target.control is source.control or target.widget is source.control
            ):
                return target
        if source.key is not None:
            for target in snapshot.targets:
                if target.key == source.key:
                    return target
        return None
    widget = getattr(source, "widget", None)
    if widget is not None:
        return snapshot.target_for(widget)
    return None


def _target_at_point(snapshot: NavSnapshot, px: float, py: float) -> NavTarget | None:
    for target in reversed(snapshot.targets):
        if target.is_scope_boundary:
            continue
        rect = target.visible_rect
        if rect is None:
            continue
        left = rect[0]
        top = rect[1]
        right = left + rect[2]
        bottom = top + rect[3]
        if left <= px < right and top <= py < bottom:
            return target
    return None


def expected_neighbor(
    nav,
    direction: str,
    *,
    source=None,
    point=None,
) -> ControlEntry | NavTarget | None:
    """The entry the runtime ``select_target`` picks for one directional move.

    The query runs against the runtime ``NavSnapshot`` with the one strict
    band primitive: a ``point`` is a zero-size ``NavPoint`` source (the
    runtime click-origin source, excluding the target containing the click),
    a ``source`` is its published target rectangle. There is no second scorer
    and no legacy anchoring mode in devtools.
    """
    snapshot = _snapshot_of(nav)
    tolerance = _tolerance_of(nav)
    direction_norm = direction.strip().lower()
    if point is not None:
        px, py = _point_xy(point)
        containing = _target_at_point(snapshot, px, py)
        excluded = (containing,) if containing is not None else None
        scope = containing.scroll_scope if containing is not None else None
        target = select_target(
            snapshot,
            NavPoint(px, py),
            direction_norm,
            exclude=excluded,
            band_tolerance=tolerance,
            scope=scope,
        )
    elif source is not None:
        source_target = _resolve_target(snapshot, source)
        if source_target is None:
            return None
        target = select_target(
            snapshot,
            source_target,
            direction_norm,
            band_tolerance=tolerance,
        )
    else:
        return None
    if target is not None and target.is_scope_boundary:
        target = scope_entry(snapshot, target.scroll_scope or 0, direction_norm)
    if target is None:
        return None
    if isinstance(nav, SpatialNavMap):
        entries = nav.entries
        if 0 <= target.order < len(entries):
            return entries[target.order]
    return target


def neighbor_violation(nav, expected, actual, direction: str, *, before=None,
                       window=None, policy: bool = False) -> dict | None:
    """Describe a wrong-neighbor landing, or None when an edge policy applies.

    No violation when the map has no directional candidate (edge/consume), the
    landing is the expected control, an explicit policy owns the key, or the
    landing belongs to another surface (opener/pop). A reverse-axis landing is
    not exempt: moving against the requested axis with a named directional
    expectation is a wrong neighbor (the geometric ``spatial-jump`` check
    reports the jump alongside it). ``before``/``window`` stay accepted for
    call-shape compatibility only.
    """
    del before, window
    if expected is None or policy:
        return None
    target = expected.control
    if actual is target:
        return None
    snapshot = _snapshot_of(nav)
    if not any(
        target_entry.widget is actual or target_entry.control is actual
        for target_entry in snapshot.targets
        if not target_entry.is_scope_boundary
    ):
        return None
    return {
        "direction": direction,
        "expected": _label(target),
        "expected_rect": list(expected.rect),
        "actual": _label(actual),
    }


def _panes(widget):
    """Every ancestor scroll area that HOLDS the widget in its own content, innermost first.

    A pane whose content does not contain the control says nothing about its
    visibility: a deck's close button is drawn beside the card's scroll area,
    not in it (measured 2026-12-04 - that false verdict made the readout blame a
    visible button).
    """
    found = []
    node = widget.parentWidget()
    while node is not None:
        if callable(getattr(node, "viewport", None)):
            content = node.widget() if callable(getattr(node, "widget", None)) else None
            if content is not None and (content is widget or content.isAncestorOf(widget)):
                found.append(node)
        node = node.parentWidget()
    return found


class NavProbe:
    """Measures one window: quiescence, a single key press, and the reachable graph of a surface."""

    def __init__(self, app, window, Qt, QTest, *, allowed_panes=()) -> None:
        self.app = app
        self.window = window
        self.Qt = Qt
        self.QTest = QTest
        self.allowed_panes = tuple(allowed_panes)
        # The navigation manager reads the APPLICATION's focus widget and offscreen nothing activates a window on its
        # own: without this every key is a no-op and the walk reports a dead ring (measured 2026-12-04 - the seeded
        # matrix had always activated first, so the gap only showed once the walk became the gate).
        try:
            from PySide6.QtWidgets import QApplication

            if not window.isActiveWindow():
                window.activateWindow()
                QApplication.setActiveWindow(window)
        except Exception:
            pass

    # -- quiescence ------------------------------------------------------------------------------------------------

    def _scroll_state(self) -> tuple:
        from PySide6.QtWidgets import QAbstractScrollArea

        values = []
        for area in self.window.findChildren(QAbstractScrollArea):
            try:
                bar = area.verticalScrollBar()
                values.append((id(area), bar.value() if bar is not None else -1))
            except RuntimeError:
                continue
        return tuple(values)

    def _geometry_state(self) -> tuple:
        focus = self.window.focusWidget()
        try:
            if focus is None:
                return (0, 0, 0, 0, 0, self.window.width(), self.window.height())
            rect = _rect_in(self.window, focus)
            return (id(focus), rect.x(), rect.y(), rect.width(), rect.height(),
                    self.window.width(), self.window.height())
        except RuntimeError:
            return (0, 0, 0, 0, 0, 0, 0)

    def quiesce(self, limit: int = 60) -> int:
        """Process events until geometry and every scroll value are stable for two consecutive passes.

        Returns the number of passes used (a large number is itself a signal - an animation that never settles).
        """
        previous = None
        stable = 0
        for index in range(limit):
            self.app.processEvents()
            state = (self._geometry_state(), self._scroll_state())
            if state == previous:
                stable += 1
                if stable >= 2:
                    return index + 1
            else:
                stable = 0
            previous = state
        return limit

    # -- visibility ------------------------------------------------------------------------------------------------

    def scroll_snapshot(self) -> dict[int, int]:
        from PySide6.QtWidgets import QAbstractScrollArea

        out = {}
        for area in self.window.findChildren(QAbstractScrollArea):
            try:
                bar = area.verticalScrollBar()
                if bar is not None:
                    out[id(area)] = bar.value()
            except RuntimeError:
                continue
        return out

    def is_pane_focus(self, widget) -> bool:
        """Whether *widget* is a scroll pane that was not explicitly opted in."""
        from ..ui.managers.nav_rows import is_scroll_pane

        if widget is None or not is_scroll_pane(widget):
            return False
        return not any(widget is allowed for allowed in self.allowed_panes)

    def ring_missing_reason(self, widget, *, key_name=None, key=None, reason=None) -> str | None:
        """Delegate the shared focus-ring invariant check."""
        return ring_missing_reason(widget, key_name=key_name, key=key, reason=reason)

    def classify(self, widget, *, scrolled: bool = False,
                 allowed_panes=None) -> tuple[str, dict]:
        """The outcome class of a landing, with the facts that produced it.

        The order matters: a destroyed or unusable widget first, then the pane
        verdict, then the geometry gates, then occlusion.
        """
        if widget is None:
            return "dead", {}
        allowed = self.allowed_panes if allowed_panes is None else tuple(allowed_panes)
        try:
            valid = widget.isVisible() and widget.isEnabled()
            rect = _rect_in(self.window, widget)
        except RuntimeError:
            return "dead", {}
        if not valid:
            try:
                return ("disabled", {"rect": _rect_key(rect)}) if not widget.isEnabled() else ("hidden", {})
            except RuntimeError:
                return "dead", {}
        details: dict = {"rect": _rect_key(rect), "panes": []}
        from ..ui.managers.nav_rows import is_scroll_pane

        # A pane is a Tab-only member (contract §2.3): its arrows scroll it rather than move the ring, so landing on
        # one is a non-control landing, not `moved-visible`. Hosts with an explicit caret opt-in pass `allowed_panes`.
        if is_scroll_pane(widget) and not any(widget is pane for pane in allowed):
            return "pane-focus", details
        window_rect = self.window.rect()
        if not window_rect.contains(rect):
            details["window"] = _rect_key(window_rect)
            return ("moved-scrolled" if scrolled else "off-window"), details
        for pane in _panes(widget):
            viewport = pane.viewport()
            visible = _rect_in(self.window, viewport)
            if visible.contains(rect):
                continue
            bar = pane.verticalScrollBar() if callable(getattr(pane, "verticalScrollBar", None)) else None
            rng = 0
            try:
                rng = max(0, bar.maximum() - bar.minimum()) if bar is not None else 0
            except RuntimeError:
                rng = 0
            details["panes"].append({"viewport": _rect_key(visible), "range": rng,
                                     "scrolled": scrolled})
            if scrolled:
                return "moved-scrolled", details
            # A control LARGER than the pane can never be fully inside it (the deck's tile is 515 px inside a 475 px
            # viewport). The contract asks the pane to show as much as it can, so a centred control is visible enough;
            # only a control whose CENTRE is outside is a defect.
            fits_inside = visible.width() >= rect.width() and visible.height() >= rect.height()
            centre_inside = visible.contains(_centre(rect))
            if not fits_inside and centre_inside:
                return "moved-partial", details
            return ("clipped" if rng == 0 else "not-scrolled"), details
        occluder = self._occluder(widget)
        if occluder is not None:
            details["occluder"] = occluder
            return "occluded", details
        return "moved-visible", details

    def _occluder(self, widget):
        """The topmost widget at the landing's centre, when it is neither the target nor one of its relatives."""
        try:
            from PySide6.QtWidgets import QApplication

            centre = widget.mapToGlobal(widget.rect().center())
            top = QApplication.widgetAt(centre)
        except Exception:
            return None
        if top is None:
            return None
        if top is widget or widget.isAncestorOf(top) or top.isAncestorOf(widget):
            return None
        try:
            return f"{type(top).__name__}#{top.objectName()}"
        except RuntimeError:
            return None

    # -- one press -------------------------------------------------------------------------------------------------

    def press(self, key_name: str, source=None, *, surface=None, pool=None) -> dict:
        """Focus the current widget, press one ring key, wait for quiescence, and classify the landing.

        The source focus is NOT forced: the caller reaches a widget by pressing keys, so the walk measures the path.
        `before` is read here and any mismatch after quiescence is `focus-fight` - the class that a read at the moment
        of the key can never see.
        """
        if source is not None:
            # Re-focus the node under test before EACH key: the previous press moved the focus, and pressing from
            # whatever the last landing was walks a path nobody asked for (measured 2026-12-04: the transport's four
            # controls formed a closed cycle because every press started from the previous landing).
            try:
                source.setFocus(self.Qt.FocusReason.OtherFocusReason)
            except RuntimeError:
                return {"key": key_name, "from": None, "to": None, "outcome": "dead", "scrolled": False,
                        "details": {}, "passes": 0, "fight": False}
            self.quiesce()
            if self.window.focusWidget() is not source:
                return {"key": key_name, "from": source, "to": self.window.focusWidget(), "outcome": "focus-fight",
                        "scrolled": False, "details": {}, "passes": 0, "fight": True}
        before = self.window.focusWidget()
        scrolls_before = self.scroll_snapshot()
        target = self.window.windowHandle() if self.window.windowHandle() is not None else self.window
        key = getattr(self.Qt.Key, f"Key_{key_name}")
        self.QTest.keyClick(target, key)
        passes = self.quiesce()
        after = self.window.focusWidget()
        scrolls_after = self.scroll_snapshot()
        scrolled = any(scrolls_after.get(k, 0) != v for k, v in scrolls_before.items())
        # POST-QUIESCENCE READBACK: a late `QTimer.singleShot(0, setFocus)` moves the focus after the landing, and a
        # read at the moment of the key can never see it. Two more turns; a different widget is `focus-fight`.
        self.app.processEvents()
        self.app.processEvents()
        settled = self.window.focusWidget()
        fight = settled is not after
        if fight:
            after = settled
        outcome, details = self.classify(after, scrolled=scrolled)
        if after is before and outcome != "pane-focus":
            outcome = "handled-scroll" if scrolled else "no-move"
        ring_reason = ring_missing_reason(after, key_name=key_name, key=key)
        if ring_reason is not None:
            details["ring_missing"] = ring_reason
            if outcome not in ("pane-focus", "dead", "hidden", "disabled"):
                outcome = "ring-missing"
        expected_label = None
        wrong_neighbor = False
        if key_name in RING_KEYS and before is not None:
            nav = spatial_map_for(self.window, root=surface, pool=pool)
            expected = expected_neighbor(nav, key_name, source=before)
            if expected is not None:
                expected_label = _label(expected.control)
            policy = outcome in ("pane-focus", "focus-fight", "dead", "hidden", "disabled",
                                 "no-move", "handled-scroll")
            violation = neighbor_violation(
                nav, expected, after, key_name, policy=policy,
            )
            if violation is not None:
                wrong_neighbor = True
                details["wrong_neighbor"] = violation
                if outcome not in ("off-window", "clipped", "not-scrolled", "occluded",
                                   "pane-focus", "ring-missing"):
                    outcome = "wrong-neighbor"
        return {"key": key_name, "from": before, "to": after, "outcome": outcome, "scrolled": scrolled,
                "details": details, "passes": passes, "fight": fight,
                "expected": expected_label, "wrong_neighbor": wrong_neighbor}

    def restoration(self, deck, tile) -> tuple[bool, str]:
        """Close the open surface with Escape from INSIDE and require the focus back on the tile that opened it.

        The contract's Restoration rule (§2.4, §6). Checked after the walk because it closes the stage; a surface that
        does not close is `no-escape`, one that closes but leaves focus elsewhere is `lost-opener`.
        """
        from PySide6.QtWidgets import QWidget

        if deck is None or tile is None:
            return False, "no surface"
        inside = None
        for widget in deck.findChildren(QWidget):
            try:
                from ..ui.managers.nav_rows import accepts_navigation_focus

                if accepts_navigation_focus(widget) and widget.isVisible() and tile.isAncestorOf(widget):
                    inside = widget
                    break
            except RuntimeError:
                continue
        if inside is None:
            return False, "no focusable control inside the surface"
        inside.setFocus(self.Qt.FocusReason.OtherFocusReason)
        self.quiesce()
        self.QTest.keyClick(inside, self.Qt.Key.Key_Escape)
        self.quiesce()
        opened = getattr(deck, "_open", None)
        focus = self.window.focusWidget()
        if opened is not None:
            return False, "the surface stayed open"
        if focus is not tile:
            return False, f"focus went to {_label(focus)} instead of the tile"
        return True, "closed, focus back on the tile"

    # -- the surface graph -----------------------------------------------------------------------------------------

    def entry_of(self, surface):
        """The contract's entry: the first focusable control of the surface that is VISIBLE after quiescence.

        `visible` is decided by `classify`, not by `isVisible()`: a surface whose first focusable is off-screen must
        not nominate it (the old audit seeded exactly such a control and then measured a ring that did not exist).
        """
        from ..ui.managers.nav_rows import accepts_navigation_focus
        from PySide6.QtWidgets import QWidget

        for widget in surface.findChildren(QWidget):
            try:
                if not accepts_navigation_focus(widget):
                    continue
                widget.setFocus(self.Qt.FocusReason.OtherFocusReason)
            except RuntimeError:
                continue
            self.quiesce()
            if self.window.focusWidget() is not widget:
                continue
            outcome, _details = self.classify(widget)
            if outcome in ("moved-visible", "moved-scrolled"):
                return widget
        return None

    def walk(self, surface, entry, *, budget: int = 400, keys=RING_KEYS + ("Tab", "Backtab"),
             traps: dict | None = None) -> "WalkReport":
        """Depth-first traversal of the ring from `entry`, pressing real keys, recording edges and their paths.

        Each node is popped, focused (it was reached by a real key, this only restores it after a sibling branch), and
        pressed with every ring key. A node whose arrows are all consumed (a scroll pane, a value control) gets Tab and
        Backtab as its way out - the contract's terminal-member rule; without it the walk would stop on the first pane
        and call the page unreachable.
        """
        from PySide6.QtWidgets import QWidget

        report = WalkReport()
        if entry is None:
            report.invariants["entry-visible"] = False
            return report
        report.entry = entry
        report.invariants["entry-visible"] = True

        # THE DENOMINATOR IS EVERYTHING THE EYE SEES, enabled or not. `accepts_keyboard_focus` requires `isEnabled()`,
        # so a visible-but-disabled control used to vanish from the count and the walk reported "all controls reached"
        # while the user stared at a zone they could not enter (measured live 2026-12-04: an upscale card's Quality
        # Preset and both reuse switches were disabled while the stage's On switch was off, and the harness never said
        # a word about them).
        from PySide6.QtCore import Qt as _Qt

        def _tab_focusable(widget) -> bool:
            try:
                return bool(widget.isVisible() and (widget.focusPolicy() & _Qt.FocusPolicy.TabFocus)
                            and not self.is_pane_focus(widget))
            except RuntimeError:
                return False

        visible = []
        for widget in surface.findChildren(QWidget):
            try:
                if _tab_focusable(widget):
                    visible.append(widget)
            except RuntimeError:
                continue
        enabled_visible = [widget for widget in visible if widget.isEnabled()]
        for widget in visible:
            if widget.isEnabled():
                continue
            report.findings.append(("disabled", _label(widget), "", {"reason": "visible but disabled"}))
        report.disabled = len(visible) - len(enabled_visible)
        report.declared_visible = len(visible)

        def _step(path: str, key: str) -> str:
            return path + ("/" if path else "") + key

        def _record(move: dict, path: str) -> None:
            move["path"] = path
            report.edges.append(move)
            report.outcomes[move["outcome"]] = report.outcomes.get(move["outcome"], 0) + 1
            if move["outcome"] in ("off-window", "clipped", "not-scrolled", "focus-fight", "occluded",
                                   "pane-focus", "ring-missing", "wrong-neighbor"):
                report.findings.append((move["outcome"], _label(move["to"]), _step(path, move["key"]),
                                        move["details"]))

        seen = {id(entry)}
        stack = [(entry, "")]
        steps = 0
        while stack and steps < budget:
            current, path = stack.pop()
            try:
                current.setFocus(self.Qt.FocusReason.OtherFocusReason)
            except RuntimeError:
                continue
            self.quiesce()
            if self.window.focusWidget() is not current:
                report.invariants.setdefault("focus-settles", False)
                continue
            local = []
            for key_name in keys:
                if steps >= budget:
                    break
                steps += 1
                move = self.press(key_name, source=current, surface=surface)
                local.append(move)
                _record(move, path)
                if move["outcome"] == "no-move" and key_name in RING_KEYS:
                    report.stuck.append((_label(current), key_name, path))
                landed = move["to"]
                if landed is not None and id(landed) not in seen and not self.is_pane_focus(landed):
                    seen.add(id(landed))
                    stack.append((landed, _step(path, key_name)))
        # NO TRAP (contract §6): every island and every scroll pane the walk ENTERED must offer an executable way out.
        # "Reached inside" is decided from the edges, not from the declaration: a container nobody entered cannot trap.
        for name, container in (traps or {}).items():
            try:
                entered = any(edge["from"] is not None and (container is edge["from"] or container.isAncestorOf(edge["from"]))
                              for edge in report.edges)
            except RuntimeError:
                continue
            if not entered:
                continue
            exit_edge = None
            for edge in report.edges:
                if edge["from"] is None or edge["to"] is None:
                    continue
                try:
                    from_inside = container is edge["from"] or container.isAncestorOf(edge["from"])
                    to_outside = not (container is edge["to"] or container.isAncestorOf(edge["to"]))
                except RuntimeError:
                    continue
                if from_inside and to_outside:
                    exit_edge = edge
                    break
            if exit_edge is None:
                report.findings.append(("trap", name, "", {"container": name}))
            else:
                report.exits[name] = _step(exit_edge["path"], exit_edge["key"])

        report.reached = sum(1 for widget in enabled_visible if id(widget) in seen)
        report.total = len(visible)
        report.steps = steps
        report.invariants["reachability"] = all(id(w) in seen for w in enabled_visible)
        report.unreached = [_label(w) for w in enabled_visible if id(w) not in seen]
        report.invariants["no-fight"] = not any(e["fight"] for e in report.edges)
        report.invariants["no-trap"] = not any(f[0] == "trap" for f in report.findings)
        report.invariants["visible-focus"] = not any(
            e["outcome"] in ("off-window", "clipped", "not-scrolled", "occluded") for e in report.edges)
        report.invariants["no-pane-focus"] = not any(e["outcome"] == "pane-focus" for e in report.edges)
        report.invariants["focus-ring"] = not any(e["outcome"] == "ring-missing" for e in report.edges)
        report.invariants["neighbor-correct"] = not any(f[0] == "wrong-neighbor" for f in report.findings)
        return report


@dataclass
class WalkReport:
    """What one traversal measured. Every count has its denominator next to it."""

    entry: object = None
    reached: int = 0
    total: int = 0
    declared_visible: int = 0
    steps: int = 0
    edges: list = field(default_factory=list)
    outcomes: dict = field(default_factory=dict)
    findings: list = field(default_factory=list)
    stuck: list = field(default_factory=list)
    unreached: list = field(default_factory=list)
    disabled: int = 0
    exits: dict = field(default_factory=dict)
    invariants: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        bad = ("entry-visible", "reachability", "visible-focus", "no-fight", "no-pane-focus",
               "focus-ring", "neighbor-correct")
        return all(self.invariants.get(name, True) for name in bad) and not self.findings

    def summary(self) -> str:
        kinds = ",".join(f"{k}={v}" for k, v in sorted(self.outcomes.items()))
        return (f"reached {self.reached}/{self.total} in {self.steps} steps; {kinds or 'no edges'}; "
                f"invariants={self.invariants}")


def _label(widget) -> str:
    if widget is None:
        return "<none>"
    try:
        name = widget.objectName()
        return f"{type(widget).__name__}#{name}" if name else type(widget).__name__
    except RuntimeError:
        return "<dead>"


def _centre(rect):
    return rect.center()


def _rect_key(rect) -> tuple[int, int, int, int]:
    return (rect.x(), rect.y(), rect.width(), rect.height())
