"""Canonical devtools catches: unowned focus, strict arrows, focus bounce, Escape.

Each test drives real Qt input through NavScenario over real NavigationManager
layers or synthetic focusable windows. The invariants pin behaviour that the
old post-quiesce classifier missed: an undeclared container receiving focus, an
arrow that stays put or lands off-map while a directional neighbor exists, a
synchronous multi-hop focus bounce inside one action, and Escape leaving a
transient layer on top.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.devtools import nav_probe
from sli_ui_toolkit.devtools.nav_monkey import NavScenario
from sli_ui_toolkit.managers import (
    ControlCapability,
    NavRegion,
    NavSurface,
    NavigationControl,
    declare_control_capabilities,
)
from sli_ui_toolkit.ui.managers.navigation_model import AttachmentPolicy


class _Cell(QWidget):
    """Focusable leaf with a tracked key log and deterministic click focus."""

    def __init__(self, name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName(name)
        self.label = name
        self.key_presses: list[int] = []
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        self.key_presses.append(int(event.key()))
        event.ignore()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        event.accept()


class _ClickContainer(QWidget):
    """ClickFocus container that is focusable but never a declared ring control."""

    def __init__(self, name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName(name)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        event.accept()


class _KeyBox(_Cell):
    """Focusable box whose keyPressEvent delegates to an optional handler."""

    def __init__(self, name: str, parent: QWidget | None = None) -> None:
        super().__init__(name, parent)
        self.on_key = None

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self.on_key is not None and self.on_key(self, event):
            return
        self.key_presses.append(int(event.key()))
        event.accept()


class _DeclaredRightBox(_KeyBox):
    """A box that declares Right as a local capability key."""


declare_control_capabilities(
    _DeclaredRightBox,
    capabilities={ControlCapability.DECLARED_KEYS},
    idle_keys={int(Qt.Key.Key_Right)},
)


class _ModalClickCell(_Cell):
    """Click handler that synchronously hops focus through two widgets."""

    def __init__(self, name: str, parent: QWidget | None, hops: tuple[QWidget, ...]) -> None:
        super().__init__(name, parent)
        self.hops = hops

    def mousePressEvent(self, event) -> None:  # noqa: N802
        for widget in self.hops:
            widget.setFocus(Qt.FocusReason.OtherFocusReason)
        event.accept()


class _ValueCell(_Cell):
    def __init__(self, name: str, parent: QWidget | None = None) -> None:
        super().__init__(name, parent)
        self.events: list[str] = []

    def beginEdit(self) -> None:  # noqa: N802
        self.events.append("begin")

    def commitEdit(self) -> None:  # noqa: N802
        self.events.append("commit")

    def revertEdit(self) -> None:  # noqa: N802
        self.events.append("revert")


class _LocalEscapeCell(_Cell):
    def __init__(self, name: str, parent: QWidget | None = None) -> None:
        super().__init__(name, parent)
        self.local_escapes = 0

    def navigation_escape(self) -> bool:
        self.local_escapes += 1
        return self.local_escapes == 1


@pytest.fixture
def isolate(qapp, navigation_manager_reset):
    mgr = navigation_manager_reset
    while mgr.pop_layer():
        pass
    mgr.clear_navigation_traces()
    yield mgr
    while mgr.pop_layer():
        pass
    mgr.clear_navigation_traces()
    mgr._control_edit_states.clear()
    qapp.processEvents()


def _host(qapp, qtbot) -> QWidget:
    host = QWidget()
    host.resize(480, 320)
    qtbot.addWidget(host)
    host.show()
    try:
        qtbot.waitExposed(host)
    except Exception:
        pass
    QApplication.setActiveWindow(host)
    for _ in range(5):
        qapp.processEvents()
    return host


def _cell(parent: QWidget, name: str, x: int, y: int, w: int = 100, h: int = 32,
          cls: type[_Cell] = _Cell) -> _Cell:
    widget = cls(name, parent)
    widget.setGeometry(x, y, w, h)
    widget.show()
    return widget


def _scenario(qapp, window: QWidget) -> NavScenario:
    probe = nav_probe.NavProbe(qapp, window, Qt, QTest)
    probe.quiesce()
    return NavScenario(probe)


def _focus(qapp, widget: QWidget) -> None:
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is widget


def _kinds(record_or_report) -> list[str]:
    if isinstance(record_or_report, dict):
        return [v["kind"] for v in record_or_report["violations"]]
    return [f["kind"] for f in record_or_report.findings]


def test_unowned_focus_container_click_and_key_flagged(qapp, qtbot, isolate):
    mgr = isolate
    host = _host(qapp, qtbot)
    owned = _cell(host, "owned", 40, 20)
    container = _ClickContainer("blank_container", host)
    container.setGeometry(40, 140, 220, 60)
    container.show()
    node = mgr.declare_nav_surface(
        NavSurface(
            host,
            [NavRegion(id="rows", owner=host, rows=[[NavigationControl(owned)]])],
        )
    )
    scenario = _scenario(qapp, host)

    record = scenario.click(container)
    assert record["after"] == "_ClickContainer#blank_container"
    assert record["outcome"] == "unowned-focus"
    assert "unowned-focus" in _kinds(record)
    finding = next(f for f in scenario.report().findings if f["kind"] == "unowned-focus")
    detail = finding["detail"]
    assert detail["claim"]["owned"] is False
    assert detail["claim"]["layer_id"] == node.layer_id
    assert detail["why"]

    _focus(qapp, container)
    key_record = scenario.key("A")
    assert key_record["after"] == "_ClickContainer#blank_container"
    assert key_record["outcome"] == "unowned-focus"
    assert "unowned-focus" in _kinds(key_record)

    probe = nav_probe.NavProbe(qapp, host, Qt, QTest)
    probe.quiesce()
    press = probe.press("A", source=container)
    assert press["outcome"] == "unowned-focus"
    assert press["details"]["unowned_focus"]["claim"]["owned"] is False


def test_declared_owned_control_and_standalone_window_stay_clean(qapp, qtbot, isolate):
    mgr = isolate
    host = _host(qapp, qtbot)
    owned = _cell(host, "owned", 40, 20)
    mgr.declare_nav_surface(
        NavSurface(
            host,
            [NavRegion(id="rows", owner=host, rows=[[NavigationControl(owned)]])],
        )
    )
    scenario = _scenario(qapp, host)
    record = scenario.click(owned)
    assert record["after"] == "_Cell#owned"
    assert record["outcome"] != "unowned-focus"
    assert "unowned-focus" not in _kinds(record)
    assert "unowned-focus" not in _kinds(scenario.report())

    while mgr.pop_layer():
        pass
    standalone = _host(qapp, qtbot)
    plain = _ClickContainer("plain_container", standalone)
    plain.setGeometry(30, 30, 180, 60)
    plain.show()
    plain_scenario = _scenario(qapp, standalone)
    plain_record = plain_scenario.click(plain)
    assert plain_record["after"] == "_ClickContainer#plain_container"
    assert plain_record["outcome"] == "moved-visible"
    assert "unowned-focus" not in _kinds(plain_record)
    assert plain_scenario.report().ok, plain_scenario.report().summary()


def test_strict_neighbor_flags_undeclared_landing(qapp, qtbot, isolate):
    host = _host(qapp, qtbot)
    source = _cell(host, "source", 20, 20, 80, 30, cls=_KeyBox)
    right = _cell(host, "right", 140, 20, 80, 30)
    rogue = _ClickContainer("rogue", host)
    rogue.setGeometry(20, 140, 100, 30)
    rogue.show()

    def _on_key(box, event):
        if event.key() == Qt.Key.Key_Right:
            rogue.setFocus(Qt.FocusReason.OtherFocusReason)
            event.accept()
            return True
        return False

    source.on_key = _on_key
    _focus(qapp, source)
    scenario = _scenario(qapp, host)
    record = scenario.key("Right")
    assert record["after"] == "_ClickContainer#rogue"
    assert record["outcome"] == "wrong-neighbor"
    assert record["geometry"]["expected"] == "_Cell#right"
    wrong = next(v for v in record["violations"] if v["kind"] == "wrong-neighbor")
    assert wrong["detail"]["expected"] == "_Cell#right"
    assert wrong["detail"]["actual"] == "_ClickContainer#rogue"
    assert wrong["detail"]["reason"] == "undeclared landing"
    assert "wrong-neighbor" in _kinds(scenario.report())
    assert scenario.report().ok is False


def test_strict_no_move_with_expected_neighbor_is_wrong_neighbor(qapp, qtbot, isolate):
    host = _host(qapp, qtbot)
    source = _cell(host, "source", 20, 20, 80, 30, cls=_KeyBox)
    _cell(host, "right", 140, 20, 80, 30)
    source.on_key = lambda box, event: event.key() == Qt.Key.Key_Right and (
        event.accept() or True
    )
    _focus(qapp, source)
    scenario = _scenario(qapp, host)
    record = scenario.key("Right")
    assert record["after"] == "_KeyBox#source"
    assert record["outcome"] == "wrong-neighbor"
    assert record["geometry"]["expected"] == "_Cell#right"
    assert record["geometry"]["neighbor_correct"] is False
    wrong = next(v for v in record["violations"] if v["kind"] == "wrong-neighbor")
    assert wrong["detail"]["reason"] == "no-move despite expected neighbor"

    probe = nav_probe.NavProbe(qapp, host, Qt, QTest)
    probe.quiesce()
    press = probe.press("Right", source=source)
    assert press["outcome"] == "wrong-neighbor"
    assert press["wrong_neighbor"] is True
    assert press["details"]["wrong_neighbor"]["reason"] == "no-move despite expected neighbor"


def test_legitimate_edge_consume_and_local_capability_stay_clean(qapp, qtbot, isolate):
    mgr = isolate
    host = _host(qapp, qtbot)
    declared = _cell(host, "declared", 20, 20, 80, 30, cls=_DeclaredRightBox)
    _cell(host, "neighbor", 140, 20, 80, 30)
    _focus(qapp, declared)
    scenario = _scenario(qapp, host)
    record = scenario.key("Right")
    assert record["outcome"] == "no-move"
    assert record["violations"] == []
    assert "wrong-neighbor" not in _kinds(scenario.report())

    while mgr.pop_layer():
        pass
    edge = _host(qapp, qtbot)
    only = _cell(edge, "only", 20, 20, 80, 30)
    _cell(edge, "outside", 140, 20, 80, 30)
    mgr.declare_nav_surface(
        NavSurface(
            edge,
            [
                NavRegion(
                    id="only-region",
                    owner=edge,
                    rows=[[NavigationControl(only)]],
                    edges={"right": "consume"},
                )
            ],
        )
    )
    _focus(qapp, only)
    edge_scenario = _scenario(qapp, edge)
    edge_record = edge_scenario.key("Right")
    assert edge_record["outcome"] == "no-move"
    assert edge_record["violations"] == []
    assert "wrong-neighbor" not in _kinds(edge_scenario.report())

    while mgr.pop_layer():
        pass
    boundary_host = _host(qapp, qtbot)
    boundary = _cell(boundary_host, "rightmost", 20, 20, 80, 30, cls=_KeyBox)
    boundary.on_key = lambda box, event: event.key() == Qt.Key.Key_Right and (
        event.accept() or True
    )
    _focus(qapp, boundary)
    boundary_scenario = _scenario(qapp, boundary_host)
    boundary_record = boundary_scenario.key("Right")
    assert boundary_record["outcome"] == "no-move"
    assert boundary_record["geometry"]["expected"] == "<none>"
    assert boundary_record["violations"] == []


def test_neighbor_cleared_when_layer_transition_occurs(qapp, qtbot, isolate):
    mgr = isolate
    host = _host(qapp, qtbot)
    source = _cell(host, "source", 20, 20, 80, 30, cls=_KeyBox)
    _cell(host, "neighbor", 140, 20, 80, 30)
    flyout_owner = QWidget(host)
    flyout_owner.setObjectName("flyout_owner")
    flyout_owner.setGeometry(20, 150, 200, 70)
    flyout_owner.show()
    flyout_cell = _cell(flyout_owner, "flyout_cell", 10, 10, 120, 30)

    def _open_flyout(box, event):
        if event.key() != Qt.Key.Key_Right:
            return False
        mgr.push_layer(
            flyout_owner,
            kind="flyout",
            opener=box,
            regions=[
                NavRegion(
                    layout="rows",
                    id="flyout-rows",
                    owner=flyout_owner,
                    rows=[[NavigationControl(flyout_cell)]],
                )
            ],
        )
        event.accept()
        return True

    source.on_key = _open_flyout
    _focus(qapp, source)
    scenario = _scenario(qapp, host)
    record = scenario.key("Right")
    assert record["after"] == "_Cell#flyout_cell"
    assert mgr.top_layer is not None and mgr.top_layer.owner is flyout_owner
    assert "wrong-neighbor" not in _kinds(record)
    assert "wrong-neighbor" not in _kinds(scenario.report())


def test_synchronous_key_focus_bounce_is_focus_fight_with_path(qapp, qtbot, isolate):
    host = _host(qapp, qtbot)
    a = _cell(host, "a", 20, 20, 80, 30, cls=_KeyBox)
    b = _cell(host, "b", 140, 20, 80, 30)
    c = _cell(host, "c", 260, 20, 80, 30)

    def _bounce(box, event):
        if event.key() != Qt.Key.Key_Right:
            return False
        b.setFocus(Qt.FocusReason.OtherFocusReason)
        c.setFocus(Qt.FocusReason.OtherFocusReason)
        event.accept()
        return True

    a.on_key = _bounce
    _focus(qapp, a)
    scenario = _scenario(qapp, host)
    record = scenario.key("Right")
    assert record["after"] == "_Cell#c"
    assert record["outcome"] == "focus-fight"
    assert _kinds(record) == ["focus-fight"]
    detail = record["violations"][0]["detail"]
    assert detail["from"] == "_KeyBox#a"
    assert detail["settled"] == "_Cell#c"
    assert "_Cell#b" in detail["path"]
    assert detail["path"][-1] == "_Cell#c"
    assert _kinds(scenario.report()) == ["focus-fight"]

    probe = nav_probe.NavProbe(qapp, host, Qt, QTest)
    probe.quiesce()
    press = probe.press("Right", source=a)
    assert press["to"] is c
    assert press["outcome"] == "focus-fight"
    assert press["fight"] is True
    assert press["details"]["focus_fight"]["path"][-1] == "_Cell#c"


def test_synchronous_click_focus_bounce_is_focus_fight_with_path(qapp, qtbot, isolate):
    host = _host(qapp, qtbot)
    b = _cell(host, "b", 140, 20, 80, 30)
    c = _cell(host, "c", 260, 20, 80, 30)
    a = _ModalClickCell("a", host, (b, c))
    a.setGeometry(20, 20, 80, 30)
    a.show()
    _focus(qapp, a)
    scenario = _scenario(qapp, host)
    record = scenario.click(a)
    assert record["after"] == "_Cell#c"
    assert record["outcome"] == "focus-fight"
    detail = next(v for v in record["violations"] if v["kind"] == "focus-fight")["detail"]
    assert detail["from"] == "_ModalClickCell#a"
    assert detail["settled"] == "_Cell#c"
    assert "_Cell#b" in detail["path"]


def test_single_stable_focus_change_is_not_focus_fight(qapp, qtbot, isolate):
    host = _host(qapp, qtbot)
    a = _cell(host, "a", 20, 20, 80, 30, cls=_KeyBox)
    b = _cell(host, "b", 140, 20, 80, 30)

    def _move(box, event):
        if event.key() == Qt.Key.Key_Right:
            b.setFocus(Qt.FocusReason.OtherFocusReason)
            event.accept()
            return True
        return False

    a.on_key = _move
    _focus(qapp, a)
    scenario = _scenario(qapp, host)
    record = scenario.key("Right")
    assert record["after"] == "_Cell#b"
    assert record["outcome"] == "moved-visible"
    assert "focus-fight" not in _kinds(record)
    assert "focus-fight" not in _kinds(scenario.report())


def _declare_base(mgr, host, cell):
    return mgr.declare_nav_surface(
        NavSurface(
            host,
            [NavRegion(id="base-rows", owner=host, rows=[[NavigationControl(cell)]])],
            kind="base",
        )
    )


def _transient_root(host, name: str) -> QWidget:
    root = QWidget(host)
    root.setObjectName(name)
    root.setGeometry(300, 40, 160, 90)
    root.show()
    return root


def test_escape_on_transient_layer_without_consumer_is_escape_unhandled(qapp, qtbot, isolate):
    mgr = isolate
    host = _host(qapp, qtbot)
    base = _cell(host, "base", 20, 20, 100, 32)
    _declare_base(mgr, host, base)
    _focus(qapp, base)
    root = _transient_root(host, "flyout_root")
    transient = _cell(root, "transient", 10, 10, 100, 32)
    surface = NavSurface(
        root,
        [NavRegion(id="flyout-rows", owner=root, rows=[[NavigationControl(transient)]])],
        kind="flyout",
        opener=base,
        on_escape=lambda: False,
        attachment=AttachmentPolicy(anchor=base, side="right"),
    )
    node = mgr.push_nav_surface(surface)
    assert mgr.top_layer is node
    assert QApplication.focusWidget() is base
    scenario = _scenario(qapp, host)
    record = scenario.key("Escape")
    assert record["outcome"] == "escape-unhandled"
    assert mgr.top_layer is node
    violation = next(v for v in record["violations"] if v["kind"] == "escape-unhandled")
    assert violation["detail"]["layer_id"] == node.layer_id
    assert violation["detail"]["kind"] == "flyout"
    assert violation["detail"]["focus"] == "_Cell#base"
    assert "escape-unhandled" in _kinds(scenario.report())

    probe = nav_probe.NavProbe(qapp, host, Qt, QTest)
    probe.quiesce()
    press = probe.press("Escape", source=base)
    assert press["outcome"] == "escape-unhandled"
    assert press["details"]["escape_unhandled"]["kind"] == "flyout"
    assert mgr.top_layer is node


def test_valid_transient_surface_escape_pop_stays_clean(qapp, qtbot, isolate):
    mgr = isolate
    host = _host(qapp, qtbot)
    base = _cell(host, "base", 20, 20, 100, 32)
    base_node = _declare_base(mgr, host, base)
    _focus(qapp, base)
    root = _transient_root(host, "flyout_root")
    transient = _cell(root, "transient", 10, 10, 100, 32)
    surface = NavSurface(
        root,
        [NavRegion(id="flyout-rows", owner=root, rows=[[NavigationControl(transient)]])],
        kind="flyout",
        opener=base,
    )
    mgr.push_nav_surface(surface)
    assert QApplication.focusWidget() is transient
    scenario = _scenario(qapp, host)
    record = scenario.key("Escape")
    assert record["outcome"] != "escape-unhandled"
    assert mgr.top_layer is base_node
    assert QApplication.focusWidget() is base
    assert "escape-unhandled" not in _kinds(record)
    assert "escape-unhandled" not in _kinds(scenario.report())


def test_local_mode_escape_consumes_before_transient_pop(qapp, qtbot, isolate):
    mgr = isolate
    host = _host(qapp, qtbot)
    base = _cell(host, "base", 20, 20, 100, 32)
    _declare_base(mgr, host, base)
    _focus(qapp, base)
    root = _transient_root(host, "flyout_root")
    value = _ValueCell("value", root)
    value.setGeometry(10, 10, 100, 32)
    value.show()
    surface = NavSurface(
        root,
        [
            NavRegion(
                id="flyout-rows",
                owner=root,
                rows=[[
                    NavigationControl(
                        value, capabilities={ControlCapability.VALUE_EDIT}
                    )
                ]],
            )
        ],
        kind="flyout",
        opener=base,
    )
    node = mgr.push_nav_surface(surface)
    assert QApplication.focusWidget() is value
    scenario = _scenario(qapp, host)

    begin = scenario.key("Return")
    assert begin["outcome"] != "escape-unhandled"
    assert value.events == ["begin"]
    first = scenario.key("Escape")
    assert value.events == ["begin", "revert"]
    assert mgr.top_layer is node
    assert first["outcome"] != "escape-unhandled"
    assert "escape-unhandled" not in _kinds(first)
    assert "escape-unhandled" not in _kinds(scenario.report())

    local_root = _transient_root(host, "local_root")
    local = _LocalEscapeCell("local", local_root)
    local.setGeometry(10, 10, 100, 32)
    local.show()
    local_surface = NavSurface(
        local_root,
        [NavRegion(id="local-rows", owner=local_root, rows=[[NavigationControl(local)]])],
        kind="flyout",
        opener=base,
    )
    local_node = mgr.push_nav_surface(local_surface)
    assert QApplication.focusWidget() is local
    local_scenario = _scenario(qapp, host)
    local_escape = local_scenario.key("Escape")
    assert local.local_escapes == 1
    assert mgr.top_layer is local_node
    assert local_escape["outcome"] != "escape-unhandled"
    assert "escape-unhandled" not in _kinds(local_escape)
    assert "escape-unhandled" not in _kinds(local_scenario.report())
