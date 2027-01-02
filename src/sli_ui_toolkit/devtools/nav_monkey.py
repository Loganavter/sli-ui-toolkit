"""Stateful navigation scenarios and a seeded input monkey over a running window.

``nav_probe`` measures one key at a time from a re-focused source (an edge
graph). A user walks a sequence: a click opens a card, keys move inside it,
Tab leaves, Escape closes it, a wheel scrolls a pane. This module adds the
sequential half on top of the same ``NavProbe`` classifier and quiescence
rules:

* ``NavScenario`` composes real Qt input - key presses (ring keys, Tab,
  Backtab, Return, Enter, Space, Escape and any Qt key name), mouse clicks
  (on a widget or a window point), mouse moves and wheel events - and records
  one trace entry per step after quiescence. Focus is never seeded on the
  caller's behalf; every step starts from the current focus.
* ``NavMonkey`` runs a deterministic random sequence over an alphabet of keys
  and mouse actions, either on targets supplied by the host or on discovered
  visible and enabled focusables. The same seed over the same window state
  produces the same trace, so a failure is replayable.
* ``ScenarioReport`` carries the trace, the findings and ``ok``. A finding
  names the step and the violation: ``focus-lost``, ``focus-fight`` (including
  a synchronous bounce within one action), ``unowned-focus``,
  ``escape-unhandled``, ``click-missing``, ``click-disabled``,
  ``click-occluded``, ``dead``, the existing classification outcomes
  (``off-window``, ``clipped``, ``not-scrolled``, ``occluded``, ``disabled``,
  ``hidden``, ``pane-focus``, ``ring-missing``, ``wrong-neighbor``), ``trap``
  and ``check-failed``.

Usage:

    from sli_ui_toolkit.devtools.nav_probe import NavProbe
    from sli_ui_toolkit.devtools.nav_monkey import NavMonkey, NavScenario

    probe = NavProbe(app, window, Qt, QTest)
    scenario = NavScenario(probe, state=lambda: {"open": bool(window.is_open)})
    scenario.click(card_button)
    scenario.key("Right")
    scenario.key("Escape", expect_state={"open": False})
    report = scenario.report()

    monkey = NavMonkey(probe, root=window, state=lambda: {"open": bool(window.is_open)})
    report = monkey.run(seed=7, steps=80)
    assert report.ok, report.summary()

The module is host-agnostic: surfaces, targets, traps, sampled state and
assertions arrive as arguments.
"""

from __future__ import annotations

import inspect
import json
import random
from dataclasses import dataclass, field

from .nav_layout import ControlBox, LayoutMap
from .nav_probe import (
    NavProbe,
    _FocusPathTracker,
    _action_key_trace,
    _arrow_no_move_explained,
    _expected_widget,
    _label,
    _last_trace_seq,
    canonical_ownership_violation,
    escape_unhandled_violation,
    expected_neighbor,
    layer_stack_state,
    layer_transitioned,
    navigation_manager_instance,
    neighbor_violation,
    spatial_map_for,
)

#: Keys the seeded monkey presses by default: the ring, Tab order and the action keys.
MONKEY_KEYS = ("Up", "Down", "Left", "Right", "Tab", "Backtab", "Return", "Enter", "Space", "Escape")

#: Mouse actions the seeded monkey chooses from by default.
MONKEY_MOUSE = ("click", "move", "wheel")

#: Default action alphabet: every monkey key plus every mouse action.
MONKEY_ACTIONS = MONKEY_KEYS + MONKEY_MOUSE

#: Violation kinds a scenario or monkey report can record.
VIOLATIONS = (
    "focus-lost",
    "focus-fight",
    "spatial-jump",
    "click-missing",
    "click-disabled",
    "click-occluded",
    "dead",
    "off-window",
    "clipped",
    "not-scrolled",
    "occluded",
    "disabled",
    "hidden",
    "pane-focus",
    "ring-missing",
    "wrong-neighbor",
    "unowned-focus",
    "escape-unhandled",
    "trap",
    "check-failed",
)

_UNSET = object()

_ARROW_KEYS = ("Left", "Right", "Up", "Down")

_CLASSIFICATION_VIOLATIONS = (
    "dead",
    "disabled",
    "hidden",
    "off-window",
    "clipped",
    "not-scrolled",
    "occluded",
)


def _safe_label(widget) -> str:
    if widget is None:
        return "<none>"
    try:
        return _label(widget)
    except RuntimeError:
        return "<dead>"


def _safe_focus(window):
    try:
        return window.focusWidget()
    except RuntimeError:
        return None


def _resolve_key(Qt, name):
    if not isinstance(name, str):
        return name
    aliases = {"Esc": "Escape"}
    token = aliases.get(name, name)
    if not token.startswith("Key_"):
        token = "Key_" + token
    key = getattr(Qt.Key, token, None)
    if key is None:
        raise ValueError(f"unknown Qt key name: {name!r}")
    return key


def _key_name(Qt, name) -> str:
    if isinstance(name, str):
        return name[4:] if name.startswith("Key_") else name
    try:
        return name.name.replace("Key_", "", 1)
    except AttributeError:
        return str(name)


def _modifier_parts(Qt, modifiers):
    if modifiers is None:
        return []
    if isinstance(modifiers, str):
        return [modifiers]
    if isinstance(modifiers, (tuple, list, set, frozenset)):
        return list(modifiers)
    return []


def _modifier_names(Qt, modifiers) -> list[str]:
    names = []
    for item in _modifier_parts(Qt, modifiers):
        if isinstance(item, str):
            key = item.strip().lower()
            canonical = {"shift": "Shift", "ctrl": "Ctrl", "control": "Ctrl",
                         "alt": "Alt", "meta": "Meta"}.get(key)
            if canonical is None:
                raise ValueError(f"unknown modifier name: {item!r}")
            names.append(canonical)
        else:
            text = getattr(item, "name", str(item))
            for token in text.replace("Modifier", "").split("|"):
                token = token.strip()
                if token and token != "No":
                    names.append({"Control": "Ctrl"}.get(token, token))
    return sorted(set(names))


def _modifiers(Qt, modifiers):
    if modifiers is None:
        return Qt.KeyboardModifier.NoModifier
    if not isinstance(modifiers, (str, tuple, list, set, frozenset)):
        return modifiers
    table = {
        "Shift": Qt.KeyboardModifier.ShiftModifier,
        "Ctrl": Qt.KeyboardModifier.ControlModifier,
        "Alt": Qt.KeyboardModifier.AltModifier,
        "Meta": Qt.KeyboardModifier.MetaModifier,
    }
    out = Qt.KeyboardModifier.NoModifier
    for name in _modifier_names(Qt, modifiers):
        out |= table[name]
    return out


_BUTTONS = {"left": "Left", "right": "Right", "middle": "Middle"}


def _button_name(button) -> str:
    if isinstance(button, str):
        key = button.strip().lower()
        if key not in _BUTTONS:
            raise ValueError(f"unknown mouse button: {button!r}")
        return _BUTTONS[key]
    text = getattr(button, "name", str(button)).replace("Button", "")
    return text or "Left"


def _button(Qt, button, name: str):
    return {
        "Left": Qt.MouseButton.LeftButton,
        "Right": Qt.MouseButton.RightButton,
        "Middle": Qt.MouseButton.MiddleButton,
    }[name]


def _target_label(target) -> str:
    if isinstance(target, (tuple, list)):
        return f"point({int(target[0])},{int(target[1])})"
    return _safe_label(target)


def _target_point(window, target, pos=None, relative=None):
    """Window point, local widget point and the widget target (None for a raw point)."""
    from PySide6.QtCore import QPoint

    if isinstance(target, (tuple, list)):
        if len(target) != 2:
            raise ValueError("a window point must be a (x, y) pair")
        x, y = int(target[0]), int(target[1])
        return QPoint(x, y), None, None
    widget = target
    width, height = widget.width(), widget.height()
    if relative is not None:
        fx, fy = (float(relative[0]), float(relative[1]))
        local = QPoint(
            min(max(int(round(fx * max(0, width - 1))), 0), max(0, width - 1)),
            min(max(int(round(fy * max(0, height - 1))), 0), max(0, height - 1)),
        )
    elif pos is not None:
        if isinstance(pos, (tuple, list)):
            local = QPoint(int(pos[0]), int(pos[1]))
        else:
            local = QPoint(pos)
    else:
        local = widget.rect().center()
    window_point = widget.mapTo(window, local)
    return window_point, local, widget


def _hit_test(window, window_point):
    from PySide6.QtWidgets import QApplication

    global_point = window.mapToGlobal(window_point)
    top = QApplication.widgetAt(global_point)
    if top is None:
        top = window.childAt(window_point)
        if top is None and window.rect().contains(window_point):
            top = window
    return top, global_point


def _is_related(target, hit) -> bool:
    if target is None or hit is None:
        return False
    if target is hit:
        return True
    try:
        return bool(target.isAncestorOf(hit))
    except RuntimeError:
        return False


def _inside(container, widget) -> bool:
    if container is None or widget is None:
        return False
    try:
        return container is widget or bool(container.isAncestorOf(widget))
    except RuntimeError:
        return False


def _normalize_checks(checks):
    if checks is None:
        return []
    if isinstance(checks, dict):
        return [(str(name), fn) for name, fn in checks.items()]
    if callable(checks):
        return [(getattr(checks, "__name__", "check"), checks)]
    out = []
    for index, fn in enumerate(checks):
        if callable(fn):
            out.append((getattr(fn, "__name__", f"check{index + 1}"), fn))
    return out


def _invoke_check(func, context):
    try:
        params = [
            p for p in inspect.signature(func).parameters.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
            and p.default is inspect.Parameter.empty
        ]
        if not params:
            result = func()
        else:
            result = func(context)
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"
    if result is None:
        return True, ""
    if isinstance(result, bool):
        return result, "" if result else "returned False"
    if isinstance(result, str):
        return (result.strip() == ""), result.strip()
    if isinstance(result, (tuple, list)) and len(result) == 2:
        return bool(result[0]), str(result[1])
    return bool(result), "" if result else "returned False"


@dataclass
class ScenarioReport:
    """Outcome of a scenario or monkey run: trace, findings, and the ``ok`` verdict."""

    trace: list = field(default_factory=list)
    findings: list = field(default_factory=list)
    seed: int | None = None
    traps: dict = field(default_factory=dict)
    invariants: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.findings

    @property
    def steps(self) -> int:
        return len(self.trace)

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "seed": self.seed,
            "steps": self.steps,
            "findings": self.findings,
            "trace": self.trace,
            "traps": self.traps,
            "invariants": self.invariants,
        }

    def canonical(self) -> str:
        """Deterministic JSON text of the whole report, for byte-identical replay checks."""
        return json.dumps(self.as_dict(), sort_keys=True, separators=(",", ":"), default=str)

    def summary(self) -> str:
        kinds: dict[str, int] = {}
        for finding in self.findings:
            kind = finding.get("kind", "?")
            kinds[kind] = kinds.get(kind, 0) + 1
        counts = ",".join(f"{kind}={number}" for kind, number in sorted(kinds.items())) or "clean"
        return f"{self.steps} steps; {counts}; seed={self.seed}"


class NavScenario:
    """Sequential real-input scenario over a window, judged after quiescence."""

    def __init__(self, app=None, window=None, Qt=None, QTest=None, *, probe=None,
                 root=None, state=None, checks=None, traps=None, layout=None,
                 geometry_checks: bool = True) -> None:
        if probe is not None:
            self.probe = probe
        elif isinstance(app, NavProbe):
            self.probe = app
        else:
            if app is None or window is None or Qt is None or QTest is None:
                raise TypeError("NavScenario needs (probe) or (app, window, Qt, QTest)")
            self.probe = NavProbe(app, window, Qt, QTest)
        self.app = self.probe.app
        self.window = self.probe.window
        self.Qt = self.probe.Qt
        self.QTest = self.probe.QTest
        self.root = root or self.window
        self.state = state
        self.checks = _normalize_checks(checks)
        self.traps = dict(traps or {})
        if isinstance(layout, LayoutMap):
            self.layout = layout
        else:
            self.layout = LayoutMap(layout if layout is not None else self.root, self.window)
        self.geometry_checks = bool(geometry_checks)
        self.trace: list[dict] = []
        self.findings: list[dict] = []
        self._trap_entered: dict[str, int] = {}
        self._trap_exited: set[str] = set()
        self._click_origin: tuple[int, int] | None = None

    # -- geometry -----------------------------------------------------------------------------------------------

    def _refresh_layout(self) -> None:
        try:
            self.layout.refresh()
        except RuntimeError:
            # A widget torn down mid-action leaves the previous snapshot; the step still finishes.
            pass

    def _focus_rect(self, widget):
        if widget is None:
            return None, None
        try:
            rect, center = self.layout.geometry_of(widget)
        except RuntimeError:
            return None, None
        return rect, center

    def _geometry(self, *, point=None, source=None, target_widget=None,
                  target_rect=None, target_center=None, hit=None,
                  before_rect=None, before_center=None, after=None, arrow=None) -> dict:
        self._refresh_layout()
        after_rect, after_center = self._focus_rect(after) if after is not None else (None, None)
        hit_box = self.layout.box(hit) if hit is not None else None
        return {
            "point": [int(point[0]), int(point[1])] if point is not None else None,
            "source": source,
            "target": _safe_label(target_widget) if target_widget is not None else None,
            "target_rect": list(target_rect) if target_rect is not None else None,
            "target_center": list(target_center) if target_center is not None else None,
            "hit": _safe_label(hit) if hit is not None else "<none>",
            "hit_control": hit_box.label if hit_box is not None else None,
            "hit_rect": list(hit_box.rect) if hit_box is not None else None,
            "before_rect": list(before_rect) if before_rect is not None else None,
            "before_center": list(before_center) if before_center is not None else None,
            "after_rect": list(after_rect) if after_rect is not None else None,
            "after_center": list(after_center) if after_center is not None else None,
            "arrow": arrow,
        }

    def _spatial_map(self):
        return spatial_map_for(self.window, pool=self.layout.controls)

    def _expected_neighbor(self, nav, direction: str, before):
        return expected_neighbor(nav, direction, source=before, point=self._click_origin)

    def _check_neighbor(self, nav, direction: str, before, settled, outcome: str, geometry: dict,
                        *, key_enum=None, trace=None, layer_changed: bool = False,
                        scrolled: bool = False):
        if direction not in _ARROW_KEYS:
            return None
        if before is None and self._click_origin is None:
            return None
        expected = self._expected_neighbor(nav, direction, before)
        expected_widget = _expected_widget(expected) if expected is not None else None
        geometry["expected"] = _safe_label(expected_widget)
        geometry["expected_rect"] = list(expected.rect) if expected is not None else None
        policy = outcome in ("focus-lost", "focus-fight", "dead", "hidden", "disabled",
                             "pane-focus", "handled-scroll")
        if (
            outcome == "no-move"
            and expected is not None
            and settled is before
            and not scrolled
            and not layer_changed
        ):
            policy = _arrow_no_move_explained(before, key_enum, trace)
        violation = neighbor_violation(
            nav, expected, settled, direction, before=before,
            policy=policy, layer_changed=layer_changed,
        )
        geometry["neighbor_correct"] = violation is None
        if violation is None:
            return None
        if outcome not in ("off-window", "clipped", "not-scrolled", "occluded", "pane-focus",
                           "focus-lost", "focus-fight", "dead", "hidden", "disabled", "ring-missing"):
            outcome = "wrong-neighbor"
        return outcome, {"kind": "wrong-neighbor", "detail": violation}

    def _check_arrow(self, direction: str, before, settled, before_rect, before_center,
                     after_rect, after_center, outcome: str):
        if direction not in _ARROW_KEYS or before is None or settled is None or before is self.window:
            return None, None
        if before is settled or outcome in ("focus-lost", "focus-fight", "dead", "hidden", "disabled"):
            return None, None
        if before_rect is None or after_rect is None or before_center is None or after_center is None:
            return None, None
        try:
            if not before.isVisible() or not settled.isVisible():
                return None, None
        except RuntimeError:
            return None, None
        dx = int(after_center[0]) - int(before_center[0])
        dy = int(after_center[1]) - int(before_center[1])
        if direction == "Right":
            primary, cross = dx, dy
            tolerance = self.layout.row_tolerance
        elif direction == "Left":
            primary, cross = -dx, dy
            tolerance = self.layout.row_tolerance
        elif direction == "Down":
            primary, cross = dy, dx
            tolerance = self.layout.column_tolerance
        else:
            primary, cross = -dy, dx
            tolerance = self.layout.column_tolerance
        tolerance = max(1, int(tolerance))
        kind = None
        if primary > 0:
            if primary <= tolerance and abs(cross) > tolerance:
                kind = "orthogonal"
        elif primary == 0:
            kind = "orthogonal" if abs(cross) > tolerance else "stationary"
        else:
            if abs(primary) <= tolerance and abs(cross) <= tolerance:
                kind = None
            elif abs(cross) > abs(primary):
                kind = "orthogonal"
            else:
                kind = "opposite"
        arrow = {
            "direction": direction,
            "ok": kind is None,
            "kind": kind,
            "before": _safe_label(before),
            "after": _safe_label(settled),
            "before_rect": list(before_rect),
            "before_center": list(before_center),
            "after_rect": list(after_rect),
            "after_center": list(after_center),
            "dx": dx,
            "dy": dy,
            "tolerance": tolerance,
        }
        if kind is None:
            return arrow, None
        detail = {
            "direction": direction,
            "jump": kind,
            "before": arrow["before"],
            "after": arrow["after"],
            "before_rect": arrow["before_rect"],
            "before_center": arrow["before_center"],
            "after_rect": arrow["after_rect"],
            "after_center": arrow["after_center"],
            "dx": dx,
            "dy": dy,
            "tolerance": tolerance,
        }
        return arrow, {"kind": "spatial-jump", "detail": detail}

    def _scroll_details(self, before: dict, after: dict) -> dict:
        from PySide6.QtWidgets import QAbstractScrollArea

        entries: dict[str, list] = {}
        try:
            areas = list(self.window.findChildren(QAbstractScrollArea))
        except RuntimeError:
            areas = []
        used: dict[str, int] = {}
        for area in areas:
            key = id(area)
            if key not in before and key not in after:
                continue
            try:
                label = _safe_label(area)
            except RuntimeError:
                label = "<dead>"
            count = used.get(label, 0) + 1
            used[label] = count
            name = label if count == 1 else f"{label}@{count}"
            entries[name] = [before.get(key, 0), after.get(key, 0)]
        return {"scrolls": entries}

    def _sample_window_point(self, target, target_widget, window_point, local_point, pos, relative):
        source = "center"
        if isinstance(target, (tuple, list)):
            return window_point, local_point, "explicit"
        if pos is not None or relative is not None:
            return window_point, local_point, "explicit"
        if not self.geometry_checks or target_widget is None:
            return window_point, local_point, source
        sampled = None
        try:
            self._refresh_layout()
            sampled = self.layout.sample_point(target_widget)
        except RuntimeError:
            sampled = None
        if sampled is None:
            return window_point, local_point, source
        from PySide6.QtCore import QPoint

        point = QPoint(int(sampled[0]), int(sampled[1]))
        try:
            local = target_widget.mapFrom(self.window, point)
        except RuntimeError:
            return window_point, local_point, source
        return point, local, "layout"

    # -- public actions ---------------------------------------------------------------------------------------

    def key(self, name, modifiers=None, *, check=None, expect_focus=_UNSET, expect_state=None) -> dict:
        """Press one real key on the currently focused widget, wait for quiescence, classify the landing."""
        Qt = self.Qt
        key_enum = _resolve_key(Qt, name)
        key_name = _key_name(Qt, name)
        mod_names = _modifier_names(Qt, modifiers)
        mods = _modifiers(Qt, modifiers)
        action = {"type": "key", "key": key_name, "modifiers": mod_names}
        before = _safe_focus(self.window)
        self._refresh_layout()
        before_rect, before_center = self._focus_rect(before)
        scrolls_before = self.probe.scroll_snapshot()
        manager = navigation_manager_instance()
        trace_seq = _last_trace_seq(manager)
        layers_before = layer_stack_state(manager)
        top_before = layers_before[-1] if layers_before else None
        target = before if before is not None else (self.window.windowHandle() or self.window)
        tracker = _FocusPathTracker(self.app, before)
        tracker.__enter__()
        try:
            self.QTest.keyClick(target, key_enum, mods)
            immediate = _safe_focus(self.window)
            passes = self.probe.quiesce()
            after = _safe_focus(self.window)
            scrolls_after = self.probe.scroll_snapshot()
            scrolled = any(scrolls_after.get(k, 0) != v for k, v in scrolls_before.items())
            self.app.processEvents()
            self.app.processEvents()
            settled = _safe_focus(self.window)
        finally:
            tracker.__exit__(None, None, None)
        layer_changed = layer_transitioned(layers_before, manager)
        trace = _action_key_trace(manager, trace_seq, key_name)
        sync_detail = tracker.conflict(settled)
        fight = (settled is not after) or (after is not immediate)
        violations: list[dict] = []
        details: dict = {}
        if settled is None:
            violations.append({"kind": "focus-lost", "detail": "focus is None after the key"})
            outcome = "focus-lost"
        elif fight or sync_detail is not None:
            if sync_detail is not None:
                detail = dict(sync_detail)
                if fight:
                    detail["late_settle"] = True
                violations.append({"kind": "focus-fight", "detail": detail})
            else:
                violations.append({
                    "kind": "focus-fight",
                    "detail": f"landed on {_safe_label(after)} then settled on {_safe_label(settled)}",
                })
            outcome = "focus-fight"
        else:
            outcome, details = self.probe.classify(settled, scrolled=scrolled)
            if settled is before and outcome != "pane-focus":
                outcome = "handled-scroll" if scrolled else "no-move"
            if outcome == "pane-focus":
                violations.append({"kind": "pane-focus",
                                   "detail": {"to": _safe_label(settled), "details": details}})
            if outcome in _CLASSIFICATION_VIOLATIONS:
                violations.append({"kind": outcome, "detail": {"to": _safe_label(settled), "details": details}})
            ring_reason = self.probe.ring_missing_reason(
                settled, key_name=key_name, key=key_enum,
            )
            if ring_reason is not None:
                details["ring_missing"] = ring_reason
                violations.append({
                    "kind": "ring-missing",
                    "detail": {"to": _safe_label(settled), "reason": ring_reason},
                })
                if outcome not in _CLASSIFICATION_VIOLATIONS:
                    outcome = "ring-missing"
        if fight and settled is None:
            violations.append({"kind": "focus-fight", "detail": "focus left the landing after quiescence"})
        arrow = None
        self._refresh_layout()
        after_rect, after_center = self._focus_rect(settled)
        geometry = self._geometry(
            before_rect=before_rect, before_center=before_center,
            after=settled, arrow=arrow,
        )
        if self.geometry_checks and key_name in _ARROW_KEYS:
            nav = self._spatial_map()
            neighbor_result = self._check_neighbor(
                nav, key_name, before, settled, outcome, geometry,
                key_enum=key_enum, trace=trace, layer_changed=layer_changed,
                scrolled=scrolled,
            )
            if neighbor_result is not None:
                outcome, wrong_neighbor = neighbor_result
                violations.append(wrong_neighbor)
            arrow, jump_violation = self._check_arrow(
                key_name, before, settled, before_rect, before_center,
                after_rect, after_center, outcome,
            )
            geometry["arrow"] = arrow
            if jump_violation is not None:
                violations.append(jump_violation)
        if key_name == "Escape":
            escape = escape_unhandled_violation(top_before, manager, trace, settled)
            if escape is not None:
                violations.append({"kind": "escape-unhandled", "detail": escape})
                outcome = "escape-unhandled"
        if settled is not None:
            ownership = canonical_ownership_violation(settled, manager)
            if ownership is not None:
                violations.append({"kind": "unowned-focus", "detail": ownership})
                details["unowned_focus"] = ownership
                outcome = "unowned-focus"
        self._click_origin = None
        return self._finish(
            action=action, before=before, after=settled, outcome=outcome, details=details,
            passes=passes, widget=None, point=None, scrolled=scrolled, violations=violations,
            check=check, expect_focus=expect_focus, expect_state=expect_state,
            geometry=geometry,
        )

    def click(self, target, *, button="Left", modifiers=None, pos=None, relative=None,
              check=None, expect_focus=_UNSET, expect_state=None) -> dict:
        """Click a widget (centre, pixel pos or relative pos) or a window point with a real mouse event."""
        Qt = self.Qt
        button_name = _button_name(button)
        button_enum = _button(Qt, button, button_name)
        mod_names = _modifier_names(Qt, modifiers)
        mods = _modifiers(Qt, modifiers)
        action: dict = {"type": "click", "button": button_name, "modifiers": mod_names,
                        "target": _target_label(target)}
        if relative is not None:
            action["relative"] = [float(relative[0]), float(relative[1])]
        if pos is not None:
            action["pos"] = [int(pos[0]), int(pos[1])] if isinstance(pos, (tuple, list)) else [pos.x(), pos.y()]
        violations: list[dict] = []
        details: dict = {}
        target_widget = None
        hit = None
        point = None
        before = _safe_focus(self.window)
        self._refresh_layout()
        before_rect, before_center = self._focus_rect(before)
        try:
            window_point, local_point, target_widget = _target_point(self.window, target, pos=pos, relative=relative)
        except RuntimeError:
            return self._finish(
                action=action, before=before, after=_safe_focus(self.window), outcome="dead",
                details={}, passes=0, widget=None, point=None, scrolled=False,
                violations=[{"kind": "dead", "detail": "target widget was destroyed"}],
                check=check, expect_focus=expect_focus, expect_state=expect_state,
            )
        window_point, local_point, source = self._sample_window_point(
            target, target_widget, window_point, local_point, pos, relative,
        )
        target_rect, target_center = self.layout.geometry_of(target_widget) if target_widget is not None else (None, None)
        point = (window_point.x(), window_point.y())
        self._click_origin = point
        scrolls_before = self.probe.scroll_snapshot()
        primary = None
        if target_widget is not None:
            try:
                visible = bool(target_widget.isVisible())
                enabled = bool(target_widget.isEnabled())
                inside = target_widget.rect().contains(local_point)
            except RuntimeError:
                return self._finish(
                    action=action, before=before, after=_safe_focus(self.window), outcome="dead",
                    details={}, passes=0, widget=None, point=point, scrolled=False,
                    violations=[{"kind": "dead", "detail": "target widget was destroyed"}],
                    check=check, expect_focus=expect_focus, expect_state=expect_state,
                )
            hit, global_point = _hit_test(self.window, window_point)
            if not visible or not inside:
                primary = "click-missing"
                violations.append({"kind": "click-missing",
                                   "detail": f"target {_safe_label(target_widget)} is not visible at the point"})
            elif not enabled:
                primary = "click-disabled"
                violations.append({"kind": "click-disabled",
                                   "detail": f"target {_safe_label(target_widget)} is disabled"})
            elif hit is None:
                primary = "click-missing"
                violations.append({"kind": "click-missing", "detail": "no widget at the click point"})
            elif not _is_related(target_widget, hit):
                primary = "click-occluded"
                violations.append({"kind": "click-occluded",
                                   "detail": f"{_safe_label(hit)} covers {_safe_label(target_widget)}"})
        else:
            hit, global_point = _hit_test(self.window, window_point)
            if not self.window.rect().contains(window_point):
                primary = "click-missing"
                violations.append({"kind": "click-missing", "detail": "point is outside the window"})
        under = hit
        deliver = hit
        if deliver is not None:
            try:
                if not deliver.isEnabled():
                    deliver = None
            except RuntimeError:
                deliver = None
        tracker = _FocusPathTracker(self.app, before)
        tracker.__enter__()
        try:
            if deliver is not None:
                deliver_pos = deliver.mapFromGlobal(global_point)
                self.QTest.mouseClick(deliver, button_enum, mods, deliver_pos)
            immediate = _safe_focus(self.window)
            passes = self.probe.quiesce()
            after = _safe_focus(self.window)
            scrolls_after = self.probe.scroll_snapshot()
            scrolled = any(scrolls_after.get(k, 0) != v for k, v in scrolls_before.items())
            self.app.processEvents()
            self.app.processEvents()
            settled = _safe_focus(self.window)
        finally:
            tracker.__exit__(None, None, None)
        sync_detail = tracker.conflict(settled)
        fight = (settled is not after) or (after is not immediate)
        if target_widget is not None:
            try:
                class_outcome, class_details = self.probe.classify(target_widget)
                if primary is None and class_outcome in _CLASSIFICATION_VIOLATIONS and class_outcome != "occluded":
                    violations.append({"kind": class_outcome,
                                       "detail": {"target": _safe_label(target_widget), "details": class_details}})
                details = class_details
            except RuntimeError:
                details = {}
        if primary is not None:
            outcome = primary
        elif settled is None:
            violations.append({"kind": "focus-lost", "detail": "focus is None after the click"})
            outcome = "focus-lost"
        elif fight or sync_detail is not None:
            if sync_detail is not None:
                detail = dict(sync_detail)
                if fight:
                    detail["late_settle"] = True
                violations.append({"kind": "focus-fight", "detail": detail})
            else:
                violations.append({"kind": "focus-fight",
                                   "detail": f"landed on {_safe_label(after)} then settled on {_safe_label(settled)}"})
            outcome = "focus-fight"
        else:
            outcome, classified = self.probe.classify(settled, scrolled=scrolled)
            if source == "layout" and outcome == "occluded" and target_widget is not None:
                try:
                    now_hit, _ = _hit_test(self.window, window_point)
                except Exception:
                    now_hit = None
                if _is_related(target_widget, now_hit):
                    outcome = "moved-visible"
            if not details:
                details = classified
            if settled is not None and outcome in _CLASSIFICATION_VIOLATIONS:
                violations.append({"kind": outcome, "detail": {"to": _safe_label(settled), "details": details}})
        if fight and settled is None and primary is None:
            violations.append({"kind": "focus-fight", "detail": "focus left the landing after quiescence"})
        if settled is not None:
            manager = navigation_manager_instance()
            ownership = canonical_ownership_violation(settled, manager)
            if ownership is not None:
                violations.append({"kind": "unowned-focus", "detail": ownership})
                details["unowned_focus"] = ownership
                outcome = "unowned-focus"
        geometry = self._geometry(
            point=point, source=source, target_widget=target_widget,
            target_rect=target_rect, target_center=target_center, hit=under,
            before_rect=before_rect, before_center=before_center, after=settled,
        )
        return self._finish(
            action=action, before=before, after=settled, outcome=outcome, details=details,
            passes=passes, widget=_safe_label(under) if under is not None else "<none>", point=point,
            scrolled=scrolled, violations=violations, check=check,
            expect_focus=expect_focus, expect_state=expect_state,
            trap_target=target_widget, trap_hit=under, geometry=geometry,
        )

    def move(self, target, *, pos=None, relative=None, check=None,
             expect_focus=_UNSET, expect_state=None) -> dict:
        """Move the pointer over a widget or window point, delivering real enter/leave/move events."""
        action: dict = {"type": "move", "target": _target_label(target)}
        if relative is not None:
            action["relative"] = [float(relative[0]), float(relative[1])]
        if pos is not None:
            action["pos"] = [int(pos[0]), int(pos[1])] if isinstance(pos, (tuple, list)) else [pos.x(), pos.y()]
        before = _safe_focus(self.window)
        self._refresh_layout()
        before_rect, before_center = self._focus_rect(before)
        violations: list[dict] = []
        try:
            window_point, _local, target_widget = _target_point(self.window, target, pos=pos, relative=relative)
        except RuntimeError:
            return self._finish(
                action=action, before=before, after=_safe_focus(self.window), outcome="dead",
                details={}, passes=0, widget=None, point=None, scrolled=False,
                violations=[{"kind": "dead", "detail": "target widget was destroyed"}],
                check=check, expect_focus=expect_focus, expect_state=expect_state,
            )
        window_point, _local, source = self._sample_window_point(
            target, target_widget, window_point, _local, pos, relative,
        )
        target_rect, target_center = self.layout.geometry_of(target_widget) if target_widget is not None else (None, None)
        point = (window_point.x(), window_point.y())
        self._click_origin = None
        hit, global_point = _hit_test(self.window, window_point)
        if hit is not None:
            self.QTest.mouseMove(hit, hit.mapFromGlobal(global_point))
        else:
            self.QTest.mouseMove(self.window, window_point)
        passes = self.probe.quiesce()
        after = _safe_focus(self.window)
        self.app.processEvents()
        self.app.processEvents()
        settled = _safe_focus(self.window)
        outcome_widget = target_widget if target_widget is not None else hit
        if outcome_widget is None:
            outcome = "no-widget"
            details: dict = {}
        else:
            outcome, details = self.probe.classify(outcome_widget)
            if source == "layout" and outcome == "occluded" and _is_related(outcome_widget, hit):
                outcome = "moved-visible"
            if outcome in _CLASSIFICATION_VIOLATIONS:
                violations.append({"kind": outcome,
                                   "detail": {"to": _safe_label(outcome_widget), "details": details}})
        geometry = self._geometry(
            point=point, source=source, target_widget=target_widget,
            target_rect=target_rect, target_center=target_center, hit=hit,
            before_rect=before_rect, before_center=before_center, after=settled,
        )
        return self._finish(
            action=action, before=before, after=settled, outcome=outcome, details=details,
            passes=passes, widget=_safe_label(hit) if hit is not None else "<none>", point=point,
            scrolled=False, violations=violations, check=check,
            expect_focus=expect_focus, expect_state=expect_state,
            trap_hit=hit, geometry=geometry,
        )

    def wheel(self, target, delta, *, modifiers=None, pos=None, relative=None,
              check=None, expect_focus=_UNSET, expect_state=None) -> dict:
        """Send one real wheel event to the widget under a target or window point."""
        from PySide6.QtCore import QPoint, QPointF
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtWidgets import QApplication

        Qt = self.Qt
        mod_names = _modifier_names(Qt, modifiers)
        mods = _modifiers(Qt, modifiers)
        delta_record: object
        if isinstance(delta, (tuple, list)):
            angle = QPoint(int(delta[0]), int(delta[1]))
            delta_record = [int(delta[0]), int(delta[1])]
        else:
            angle = QPoint(0, int(delta))
            delta_record = int(delta)
        action: dict = {"type": "wheel", "delta": delta_record, "modifiers": mod_names,
                        "target": _target_label(target)}
        if relative is not None:
            action["relative"] = [float(relative[0]), float(relative[1])]
        if pos is not None:
            action["pos"] = [int(pos[0]), int(pos[1])] if isinstance(pos, (tuple, list)) else [pos.x(), pos.y()]
        before = _safe_focus(self.window)
        self._refresh_layout()
        before_rect, before_center = self._focus_rect(before)
        violations: list[dict] = []
        try:
            window_point, _local, target_widget = _target_point(self.window, target, pos=pos, relative=relative)
        except RuntimeError:
            return self._finish(
                action=action, before=before, after=_safe_focus(self.window), outcome="dead",
                details={}, passes=0, widget=None, point=None, scrolled=False,
                violations=[{"kind": "dead", "detail": "target widget was destroyed"}],
                check=check, expect_focus=expect_focus, expect_state=expect_state,
            )
        window_point, _local, source = self._sample_window_point(
            target, target_widget, window_point, _local, pos, relative,
        )
        target_rect, target_center = self.layout.geometry_of(target_widget) if target_widget is not None else (None, None)
        point = (window_point.x(), window_point.y())
        self._click_origin = None
        hit, global_point = _hit_test(self.window, window_point)
        scrolls_before = self.probe.scroll_snapshot()
        node = hit
        while node is not None:
            local = QPointF(node.mapFromGlobal(global_point))
            event = QWheelEvent(local, QPointF(global_point), QPoint(0, 0), angle,
                                Qt.MouseButton.NoButton, mods, Qt.ScrollPhase.NoScrollPhase, False)
            QApplication.sendEvent(node, event)
            if event.isAccepted():
                break
            node = node.parentWidget()
        passes = self.probe.quiesce()
        after = _safe_focus(self.window)
        scrolls_after = self.probe.scroll_snapshot()
        scrolled = any(scrolls_after.get(k, 0) != v for k, v in scrolls_before.items())
        self.app.processEvents()
        self.app.processEvents()
        settled = _safe_focus(self.window)
        outcome_widget = target_widget if target_widget is not None else hit
        if outcome_widget is None:
            outcome = "no-widget"
            details: dict = {}
        elif scrolled:
            outcome = "handled-scroll"
            details = self._scroll_details(scrolls_before, scrolls_after)
        else:
            outcome, details = self.probe.classify(outcome_widget)
            if source == "layout" and outcome == "occluded" and _is_related(outcome_widget, hit):
                outcome = "moved-visible"
            if outcome in _CLASSIFICATION_VIOLATIONS:
                violations.append({"kind": outcome,
                                   "detail": {"to": _safe_label(outcome_widget), "details": details}})
        geometry = self._geometry(
            point=point, source=source, target_widget=target_widget,
            target_rect=target_rect, target_center=target_center, hit=hit,
            before_rect=before_rect, before_center=before_center, after=settled,
        )
        return self._finish(
            action=action, before=before, after=settled, outcome=outcome, details=details,
            passes=passes, widget=_safe_label(hit) if hit is not None else "<none>", point=point,
            scrolled=scrolled, violations=violations, check=check,
            expect_focus=expect_focus, expect_state=expect_state,
            trap_hit=hit, geometry=geometry,
        )

    def quiesce(self, *, check=None, expect_focus=_UNSET, expect_state=None) -> dict:
        """Process events until geometry and scroll values settle, and record one trace step."""
        action = {"type": "quiesce"}
        self._click_origin = None
        before = _safe_focus(self.window)
        self._refresh_layout()
        before_rect, before_center = self._focus_rect(before)
        passes = self.probe.quiesce()
        after = _safe_focus(self.window)
        if after is None:
            outcome, details = "no-focus", {}
        else:
            outcome, details = self.probe.classify(after)
        geometry = self._geometry(before_rect=before_rect, before_center=before_center, after=after)
        return self._finish(
            action=action, before=before, after=after, outcome=outcome, details=details,
            passes=passes, widget=None, point=None, scrolled=False, violations=[],
            check=check, expect_focus=expect_focus, expect_state=expect_state,
            geometry=geometry,
        )

    def wait(self, ms: int = 0, *, check=None, expect_focus=_UNSET, expect_state=None) -> dict:
        """Let timers run for ``ms`` milliseconds (if any), then wait for quiescence."""
        action = {"type": "wait", "ms": int(ms)}
        self._click_origin = None
        before = _safe_focus(self.window)
        self._refresh_layout()
        before_rect, before_center = self._focus_rect(before)
        if ms:
            self.QTest.qWait(int(ms))
        passes = self.probe.quiesce()
        after = _safe_focus(self.window)
        if after is None:
            outcome, details = "no-focus", {}
        else:
            outcome, details = self.probe.classify(after)
        geometry = self._geometry(before_rect=before_rect, before_center=before_center, after=after)
        return self._finish(
            action=action, before=before, after=after, outcome=outcome, details=details,
            passes=passes, widget=None, point=None, scrolled=False, violations=[],
            check=check, expect_focus=expect_focus, expect_state=expect_state,
            geometry=geometry,
        )

    # -- reporting --------------------------------------------------------------------------------------------

    def report(self, *, seed: int | None = None) -> ScenarioReport:
        findings = list(self.findings)
        for name, entered_step in self._trap_entered.items():
            if name not in self._trap_exited:
                findings.append({"step": entered_step, "kind": "trap",
                                 "detail": f"entered trap {name} with no focus exit", "widget": name})
        traps = {
            "entered": sorted(self._trap_entered),
            "exited": sorted(self._trap_exited),
        }
        invariants = {
            "neighbor-correct": not any(f.get("kind") == "wrong-neighbor" for f in findings),
        }
        return ScenarioReport(trace=list(self.trace), findings=findings, seed=seed,
                              traps=traps, invariants=invariants)

    # -- internals --------------------------------------------------------------------------------------------

    def _sample_state(self):
        if self.state is None:
            return None
        try:
            return self.state()
        except Exception as exc:
            return {"__error__": f"{type(exc).__name__}: {exc}"}

    def _track_traps(self, before, after, target_widget, hit, step: int) -> None:
        for name, container in self.traps.items():
            entered = any(_inside(container, widget)
                          for widget in (before, after, target_widget, hit))
            if entered and name not in self._trap_entered:
                self._trap_entered[name] = step
            if _inside(container, before) and after is not None and not _inside(container, after):
                self._trap_exited.add(name)

    def _finish(self, *, action, before, after, outcome, details, passes, widget, point,
                scrolled, violations, check, expect_focus, expect_state,
                trap_target=None, trap_hit=None, geometry=None) -> dict:
        index = len(self.trace)
        state = self._sample_state()
        self._track_traps(before, after, trap_target, trap_hit, index)
        record = {
            "index": index,
            "action": action,
            "before": _safe_label(before),
            "after": _safe_label(after),
            "outcome": outcome,
            "details": details,
            "passes": int(passes),
            "widget": widget,
            "point": list(point) if point is not None else None,
            "scrolled": bool(scrolled),
            "state": state,
            "violations": [],
            "checks": [],
            "geometry": geometry if geometry is not None else {},
        }
        context = {
            "index": index,
            "action": action,
            "before": record["before"],
            "after": record["after"],
            "outcome": outcome,
            "state": state,
            "widget": widget,
            "point": record["point"],
            "scrolled": bool(scrolled),
            "details": details,
            "focus": after,
            "geometry": record["geometry"],
        }
        check_results = self._run_checks(
            context, before, after, state, check, expect_focus, expect_state,
            violations,
        )
        record["violations"] = list(violations)
        record["checks"] = check_results
        self.trace.append(record)
        for violation in violations:
            self.findings.append({
                "step": index,
                "kind": violation["kind"],
                "detail": violation.get("detail", ""),
                "action": action,
            })
        return record

    def _run_checks(self, context, before, after, state, check, expect_focus,
                    expect_state, violations) -> list[dict]:
        results: list[dict] = []
        if expect_focus is not _UNSET:
            if expect_focus is None:
                ok = after is None
                actual = _safe_label(after)
                expected = "<none>"
            elif isinstance(expect_focus, str):
                actual = _safe_label(after)
                object_name = ""
                if after is not None:
                    try:
                        object_name = after.objectName()
                    except RuntimeError:
                        object_name = ""
                ok = actual == expect_focus or (object_name and object_name == expect_focus) or \
                    (after is None and expect_focus in ("<none>", "none", ""))
                expected = expect_focus
            else:
                actual = _safe_label(after)
                expected = _safe_label(expect_focus)
                try:
                    ok = after is expect_focus or actual == expected
                except RuntimeError:
                    ok = actual == expected
            results.append({"kind": "expect-focus", "name": "expect-focus", "ok": ok,
                            "expected": expected, "actual": actual})
            if not ok:
                violations.append({"kind": "check-failed",
                                   "detail": f"expected focus {expected}, got {actual}"})
        if expect_state is not None:
            problems: list[str] = []
            if not isinstance(state, dict):
                problems.append(f"sampled state is not a mapping: {type(state).__name__}")
            else:
                for key, expected_value in expect_state.items():
                    actual_value = state.get(key)
                    if callable(expected_value):
                        try:
                            ok_value = bool(expected_value(actual_value))
                        except Exception:
                            ok_value = False
                    else:
                        ok_value = actual_value == expected_value
                    if not ok_value:
                        problems.append(f"{key}: expected {expected_value!r}, got {actual_value!r}")
            ok = not problems
            results.append({"kind": "expect-state", "name": "expect-state", "ok": ok,
                            "detail": "; ".join(problems)})
            if not ok:
                violations.append({"kind": "check-failed", "detail": "; ".join(problems)})
        extra: list[tuple[str, object]] = []
        if check is not None:
            if isinstance(check, dict):
                extra.extend((str(name), fn) for name, fn in check.items())
            elif callable(check):
                extra.append((getattr(check, "__name__", "check"), check))
            else:
                for offset, fn in enumerate(check):
                    if callable(fn):
                        extra.append((getattr(fn, "__name__", f"check{offset + 1}"), fn))
        for name, fn in list(self.checks) + extra:
            ok, detail = _invoke_check(fn, context)
            results.append({"kind": "check", "name": name, "ok": ok, "detail": detail})
            if not ok:
                violations.append({"kind": "check-failed", "detail": f"{name}: {detail}"})
        return results


class NavMonkey:
    """Seeded random action runner over a window, replayable from its seed."""

    def __init__(self, app=None, window=None, Qt=None, QTest=None, *, probe=None,
                 root=None, state=None, checks=None, traps=None, targets=None,
                 keys=MONKEY_KEYS, mouse=MONKEY_MOUSE, actions=None,
                 buttons=("Left",), wheel_deltas=(120, -120), layout=None,
                 geometry_checks: bool = True) -> None:
        if probe is not None:
            self.probe = probe
        elif isinstance(app, NavProbe):
            self.probe = app
        else:
            if app is None or window is None or Qt is None or QTest is None:
                raise TypeError("NavMonkey needs (probe) or (app, window, Qt, QTest)")
            self.probe = NavProbe(app, window, Qt, QTest)
        self.app = self.probe.app
        self.window = self.probe.window
        self.Qt = self.probe.Qt
        self.QTest = self.probe.QTest
        self.root = root or self.window
        self.state = state
        self.checks = checks
        self.traps = traps
        self._targets = targets
        self.keys = tuple(keys)
        self.mouse = tuple(mouse)
        self.actions = tuple(actions) if actions is not None else self.keys + self.mouse
        self.mouse_actions = set(self.mouse) | {"click", "move", "wheel"}
        self.buttons = tuple(buttons)
        self.wheel_deltas = tuple(wheel_deltas)
        if isinstance(layout, LayoutMap):
            self.layout = layout
        else:
            self.layout = LayoutMap(layout if layout is not None else self.root, self.window)
        self.geometry_checks = bool(geometry_checks)

    def discover_targets(self) -> list:
        """Visible and enabled keyboard-focusable widgets under the root, in tree order."""
        from PySide6.QtWidgets import QWidget

        from ..ui.managers.nav_rows import accepts_navigation_focus

        found: list[object] = []
        try:
            children = self.root.findChildren(QWidget)
        except RuntimeError:
            return found
        for widget in children:
            try:
                if not widget.isVisible() or not widget.isEnabled():
                    continue
                if widget.width() <= 0 or widget.height() <= 0:
                    continue
                if accepts_navigation_focus(widget):
                    found.append(widget)
            except RuntimeError:
                continue
        return found

    def _current_targets(self) -> list:
        if self.geometry_checks:
            try:
                self.layout.refresh()
            except RuntimeError:
                # Keep the last snapshot when the root was destroyed between steps.
                pass
        if callable(self._targets):
            raw = list(self._targets() or [])
        elif self._targets is not None:
            raw = list(self._targets)
        else:
            raw = self.discover_targets()
        filtered = []
        for target in raw:
            if self.geometry_checks and not isinstance(target, (tuple, list)):
                try:
                    box = self.layout.box(target)
                except RuntimeError:
                    box = None
                if box is not None and not box.visible:
                    continue
            if isinstance(target, (tuple, list)):
                try:
                    x, y = int(target[0]), int(target[1])
                except (TypeError, ValueError, IndexError):
                    continue
                if self.window.rect().contains(x, y):
                    filtered.append((x, y))
                continue
            try:
                if not target.isVisible() or not target.isEnabled():
                    continue
                if target.width() <= 0 or target.height() <= 0:
                    continue
            except RuntimeError:
                continue
            filtered.append(target)
        return filtered

    def run(self, *, seed: int = 0, steps: int = 50, stop_on_violation: bool = True) -> ScenarioReport:
        """Run ``steps`` deterministic actions from ``seed`` and return the report."""
        rng = random.Random(seed)
        scenario = NavScenario(
            self.probe, root=self.root, state=self.state, checks=self.checks, traps=self.traps,
            layout=self.layout, geometry_checks=self.geometry_checks,
        )
        choices = list(self.actions)
        if not choices:
            return scenario.report(seed=seed)
        for _ in range(steps):
            focus = _safe_focus(self.window)
            targets = self._current_targets()
            allowed = choices
            mouse_choices = [name for name in choices if name in self.mouse_actions]
            if focus is None and targets and mouse_choices:
                allowed = mouse_choices
            action_name = rng.choice(allowed)
            if action_name in self.mouse_actions:
                if targets:
                    target = targets[rng.randrange(len(targets))]
                else:
                    target = (self.window.width() // 2, self.window.height() // 2)
                if action_name == "click":
                    button = rng.choice(self.buttons)
                    scenario.click(target, button=button)
                elif action_name == "move":
                    scenario.move(target)
                else:
                    delta = rng.choice(self.wheel_deltas)
                    scenario.wheel(target, delta)
            else:
                scenario.key(action_name)
            if stop_on_violation and scenario.findings:
                break
        return scenario.report(seed=seed)


def run_monkey(app=None, window=None, Qt=None, QTest=None, *, seed: int = 0, steps: int = 50,
               stop_on_violation: bool = True, **kwargs) -> ScenarioReport:
    """Convenience wrapper: construct ``NavMonkey`` with ``kwargs`` and run one seeded pass."""
    monkey = NavMonkey(app, window, Qt, QTest, **kwargs)
    return monkey.run(seed=seed, steps=steps, stop_on_violation=stop_on_violation)
