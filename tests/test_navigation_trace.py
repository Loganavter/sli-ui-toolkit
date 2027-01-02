"""Navigation trace core: spatial explain verdicts, key/click/focus traces,
ring/listener API, JSON shape and env-gated ``[nav-trace]`` log stream."""

from __future__ import annotations

import json
import logging
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFocusEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from sli_ui_toolkit.managers import (
    ControlCapability,
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)
from sli_ui_toolkit.ui.managers.navigation_trace import (
    MAX_CANDIDATES,
    TRACE_PREFIX,
    format_trace,
    widget_ref,
)
from sli_ui_toolkit.ui.managers.spatial_map import (
    NavSnapshot,
    NavTarget,
    scope_entry,
    select_target,
)


class _Cell(QWidget):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.key_presses: list[int] = []
        self._keyboard_focus = False
        self._last_focus_reason = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        self.key_presses.append(int(event.key()))
        event.ignore()


class _TabOnlyCell(_Cell):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(label, parent)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)


class _CaretCell(_Cell):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(label, parent)
        self.caret_keys: list[int] = []

    def navigation_caret_command(self, key: int) -> bool:
        self.caret_keys.append(int(key))
        return True


class _ValueCell(_Cell):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(label, parent)
        self.events: list[object] = []

    def beginEdit(self) -> None:  # noqa: N802
        self.events.append("begin")

    def commitEdit(self) -> None:  # noqa: N802
        self.events.append("commit")

    def revertEdit(self) -> None:  # noqa: N802
        self.events.append("revert")

    def adjust(self, direction: str) -> None:
        self.events.append(("adjust", direction))


@pytest.fixture(autouse=True)
def _isolate_trace(qapp, navigation_manager_reset):
    mgr = navigation_manager_reset
    while mgr.pop_layer():
        pass
    mgr.clear_navigation_traces()
    mgr._pending_click_trace_seq = None
    mgr._pending_mouse_focus = None
    mgr._last_click_trace_key = None
    mgr._last_key_press_ref = None
    mgr._last_key_press_sig = None
    mgr._active_focus_cause_override = None
    mgr._trace_focus_ref = None
    yield mgr
    while mgr.pop_layer():
        pass
    mgr.cancel_click_realign()
    mgr.clear_navigation_traces()
    qapp.processEvents()


def _show_host(qapp, qtbot, width: int = 640, height: int = 520) -> QWidget:
    host = QWidget()
    host.resize(width, height)
    qtbot.addWidget(host)
    host.show()
    QApplication.setActiveWindow(host)
    for _ in range(3):
        qapp.processEvents()
    return host


def _cell(
    host: QWidget,
    label: str,
    x: int,
    y: int,
    *,
    cls: type[_Cell] = _Cell,
) -> _Cell:
    widget = cls(label, host)
    widget.setGeometry(x, y, 80, 28)
    widget.show()
    return widget


def _focus(qapp, widget: QWidget) -> None:
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is widget


def _press(qapp, key) -> None:
    focused = QApplication.focusWidget()
    assert focused is not None
    QTest.keyClick(focused, key)
    for _ in range(3):
        qapp.processEvents()


def _click(qapp, widget: QWidget, local=None) -> None:
    QTest.mouseClick(
        widget,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        local if local is not None else widget.rect().center(),
    )
    for _ in range(5):
        qapp.processEvents()


def _assert_json(value) -> None:
    json.dumps(value)


def _last_key(mgr: NavigationManager) -> dict:
    keys = [t for t in mgr.navigation_traces(limit=100) if t["kind"] == "key"]
    assert keys, "expected a key trace"
    return keys[-1]


def _focus_traces(mgr: NavigationManager) -> list[dict]:
    return [t for t in mgr.navigation_traces(limit=100) if t["kind"] == "focus"]


def _step(trace: dict, stage: str) -> dict:
    steps = [s for s in trace["steps"] if s["stage"] == stage]
    assert steps, f"missing {stage} step in {trace['steps']}"
    return steps[-1]


def _target(rect, key, *, region_id="main", order=0, scroll_scope=None, row_idx=0):
    return NavTarget(
        rect=rect,
        key=key,
        region_id=region_id,
        order=order,
        scroll_scope=scroll_scope,
        row_idx=row_idx,
        label=key,
    )


def test_select_target_explain_verdicts_and_unchanged_result():
    source = _target((10, 10, 20, 20), "source", order=0)
    winner = _target((10, 40, 20, 20), "winner", order=1)
    behind = _target((10, 0, 20, 10), "behind", order=2)
    off_band = _target((100, 40, 20, 20), "off_band", order=3)
    other = _target((10, 70, 20, 20), "other", region_id="other", order=4)
    excluded = _target((10, 100, 20, 20), "excluded", order=5)
    snapshot = NavSnapshot(targets=(source, winner, behind, off_band, other, excluded))

    plain = select_target(
        snapshot,
        source,
        "down",
        region_id="main",
        exclude="excluded",
    )
    explain: dict = {}
    selected = select_target(
        snapshot,
        source,
        "down",
        region_id="main",
        exclude="excluded",
        explain=explain,
    )
    assert selected is winner and plain is winner
    assert set(explain) == {
        "direction",
        "source_rect",
        "point_source",
        "region_filter",
        "scope",
        "tolerance",
        "total_candidates",
        "eligible_count",
        "reason",
        "candidates",
    }
    _assert_json(explain)
    assert explain["direction"] == "down"
    assert explain["source_rect"] == [10.0, 10.0, 20.0, 20.0]
    assert explain["point_source"] is False
    assert explain["region_filter"] == "main"
    assert explain["scope"] is None
    assert explain["tolerance"] == 0.0
    assert explain["total_candidates"] == 6
    assert explain["eligible_count"] == 3
    assert explain["reason"] is None
    assert len(explain["candidates"]) == 6
    assert explain["candidates"][0]["key"] == "winner"
    verdicts = {c["key"]: c["verdict"] for c in explain["candidates"]}
    assert verdicts["winner"] == "winner"
    assert verdicts["behind"] == "behind"
    assert verdicts["off_band"] == "off_band"
    assert verdicts["source"] == "excluded"
    assert verdicts["excluded"] == "excluded"
    assert verdicts["other"] == "out_of_scope"
    assert set(verdicts.values()) <= {
        "winner",
        "behind",
        "off_band",
        "excluded",
        "out_of_scope",
    }
    for candidate in explain["candidates"]:
        assert set(candidate) == {
            "widget",
            "region_id",
            "key",
            "rect",
            "verdict",
            "gap",
            "perp",
            "why",
        }
        assert candidate["why"]


def test_select_target_explain_miss_reasons_and_cap():
    source = _target((10, 10, 20, 20), "source", order=0)
    off = _target((100, 40, 20, 20), "off", order=1)
    behind = _target((10, 0, 20, 10), "behind", order=2)
    snapshot = NavSnapshot(targets=(source, off, behind))
    explain: dict = {}
    assert select_target(snapshot, source, "down", explain=explain) is None
    assert select_target(snapshot, source, "down") is None
    assert explain["reason"] and "1 off_band" in explain["reason"]
    assert "1 behind" in explain["reason"]
    verdicts = {c["key"]: c["verdict"] for c in explain["candidates"]}
    assert verdicts == {"source": "excluded", "off": "off_band", "behind": "behind"}

    empty_explain: dict = {}
    empty = NavSnapshot(targets=(source,))
    assert select_target(empty, source, "down", region_id="main", explain=empty_explain) is None
    assert empty_explain["eligible_count"] == 0
    assert empty_explain["reason"] == "no eligible targets (region_filter='main', scope=None)"

    many: list[NavTarget] = [source]
    for i in range(15):
        many.append(_target((200 + i * 30, 40, 20, 20), f"off{i}", order=i + 1))
    capped: dict = {}
    assert select_target(NavSnapshot(targets=tuple(many)), source, "down", explain=capped) is None
    assert capped["total_candidates"] == 16
    assert capped["eligible_count"] == 15
    assert len(capped["candidates"]) == MAX_CANDIDATES


def test_scope_entry_explain_verdicts_and_unchanged_result():
    row2 = _target((0, 0, 50, 20), "row2", region_id="list", order=1, scroll_scope=7, row_idx=2)
    row1 = _target((0, 100, 50, 20), "row1", region_id="list", order=2, scroll_scope=7, row_idx=1)
    row0 = _target((0, 200, 50, 20), "row0", region_id="list", order=3, scroll_scope=7, row_idx=0)
    other = _target((0, 300, 50, 20), "other", region_id="list", order=4, scroll_scope=8, row_idx=0)
    snapshot = NavSnapshot(
        targets=(row2, row1, row0, other),
        source_rect=(10, 50, 10, 10),
    )
    plain = scope_entry(snapshot, 7, "up")
    explain: dict = {}
    selected = scope_entry(snapshot, 7, "up", explain=explain)
    assert selected is row2 and plain is row2
    _assert_json(explain)
    assert explain["direction"] == "up"
    assert explain["eligible_count"] == 3
    assert explain["total_candidates"] == 4
    assert explain["reason"] is None
    assert explain["candidates"][0]["key"] == "row2"
    verdicts = {c["key"]: c["verdict"] for c in explain["candidates"]}
    assert verdicts["row2"] == "winner"
    assert verdicts["row1"] == "behind"
    assert verdicts["row0"] == "behind"
    assert verdicts["other"] == "out_of_scope"
    assert set(explain["candidates"][0]) == {
        "widget",
        "region_id",
        "key",
        "rect",
        "verdict",
        "gap",
        "perp",
        "why",
    }

    missing_explain: dict = {}
    empty = NavSnapshot(targets=(other,), source_rect=(0, 0, 5, 5))
    assert scope_entry(empty, 7, "down", explain=missing_explain) is None
    assert missing_explain["reason"] == "no members in scope 7"
    assert missing_explain["eligible_count"] == 0


def test_key_trace_explicit_edge_and_geometry_route(qapp, qtbot, _isolate_trace):
    mgr = _isolate_trace
    host = _show_host(qapp, qtbot)
    top = _cell(host, "top", 10, 10)
    right = _cell(host, "right", 140, 10)
    bottom = _cell(host, "bottom", 10, 100)
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="upper",
                rows=[[NavigationControl(top)], [NavigationControl(right)]],
                edges={"down": "lower"},
            ),
            NavigationRegion(
                layout="rows",
                id="lower",
                rows=[[NavigationControl(bottom)]],
                edges={"up": "upper"},
            ),
        ],
    )

    _focus(qapp, top)
    mgr.clear_navigation_traces()
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is bottom
    key_trace = _last_key(mgr)
    _assert_json(key_trace)
    assert key_trace["kind"] == "key"
    assert key_trace["result"] == "consumed"
    assert key_trace["key"]["name"] == "Key_Down"
    assert key_trace["key"]["code"] == int(Qt.Key.Key_Down)
    assert key_trace["key"]["modifiers"] == "NoModifier"
    assert key_trace["key"]["auto_repeat"] is False
    assert key_trace["focus_before"]["widget"]["label"] == "top"
    assert key_trace["focus_after"]["widget"]["label"] == "bottom"
    assert key_trace["layer"]["kind"] == "base"
    assert key_trace["layer"]["index"] == 0
    assert key_trace["layer"]["layer_id"]
    assert key_trace["layer"]["owner"]["type"] == "QWidget"
    locate = _step(key_trace, "locate")
    assert locate["outcome"] == "control"
    assert locate["region_id"] == "upper"
    assert locate["control_name"] == "top"
    policy = _step(key_trace, "policy")
    assert policy["outcome"] == "lower"
    route = _step(key_trace, "route")
    assert route["outcome"] == "explicit-edge"
    assert route["direction"] == "down"
    assert route["explicit_edge"] == "lower"
    assert route["target"]["label"] == "bottom"
    assert route["selection"]["direction"] == "down"
    focus_step = _step(key_trace, "focus")
    assert focus_step["outcome"] == "moved"
    assert focus_step["expected"]["label"] == "bottom"
    assert focus_step["actual"]["label"] == "bottom"
    assert key_trace["miss_reason"] is None
    assert key_trace["selection"]["reason"] is None
    assert key_trace["selection"]["candidates"][0]["verdict"] == "winner"
    focus_trace = _focus_traces(mgr)[-1]
    assert focus_trace["cause"] == f"navigation:{key_trace['seq']}"
    assert focus_trace["reason"] == "OtherFocusReason"
    line = format_trace(key_trace)
    assert line.startswith(f"{TRACE_PREFIX} key")
    assert "\n" not in line
    assert "explicit-edge" in line

    _focus(qapp, top)
    mgr.clear_navigation_traces()
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is right
    geometry_trace = _last_key(mgr)
    _assert_json(geometry_trace)
    geometry_route = _step(geometry_trace, "route")
    assert geometry_route["outcome"] in ("region-spatial", "layer-spatial")
    assert geometry_route["direction"] == "right"
    assert geometry_route["target"]["label"] == "right"
    assert geometry_trace["selection"]["candidates"][0]["key"].endswith(
        "right"
    ) or geometry_trace["selection"]["candidates"][0]["widget"]["label"] == "right"
    assert _step(geometry_trace, "focus")["outcome"] == "moved"


def test_key_trace_off_band_miss_and_capability_consume(qapp, qtbot, _isolate_trace):
    mgr = _isolate_trace
    host = _show_host(qapp, qtbot)
    source = _cell(host, "source", 10, 10)
    far = _cell(host, "far", 300, 160)
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="main",
                rows=[[NavigationControl(source)], [NavigationControl(far)]],
            )
        ],
    )
    _focus(qapp, source)
    mgr.clear_navigation_traces()
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is source
    miss_trace = _last_key(mgr)
    _assert_json(miss_trace)
    assert miss_trace["result"] == "consumed"
    assert miss_trace["focus_before"]["widget"]["label"] == "source"
    assert miss_trace["focus_after"]["widget"]["label"] == "source"
    assert miss_trace["miss_reason"]
    assert "off_band" in miss_trace["miss_reason"]
    assert "no target" in miss_trace["miss_reason"]
    assert miss_trace["selection"]["candidates"][0]["verdict"] == "winner" or any(
        c["verdict"] in ("off_band", "excluded")
        for c in miss_trace["selection"]["candidates"]
    )
    verdicts = {c["verdict"] for c in miss_trace["selection"]["candidates"]}
    assert "off_band" in verdicts and "excluded" in verdicts
    assert _step(miss_trace, "focus")["outcome"] == "unchanged"
    assert source.key_presses == []
    assert miss_trace["selection"]["reason"]
    assert "off_band" in miss_trace["selection"]["reason"]

    activated: list[int] = []
    cap = _cell(host, "cap", 10, 300)
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="cap-row",
                rows=[
                    [
                        NavigationControl(
                            cap,
                            capabilities={ControlCapability.ACTIVATION},
                            on_activate=lambda: activated.append(1),
                        )
                    ]
                ],
            )
        ],
    )
    _focus(qapp, cap)
    mgr.clear_navigation_traces()
    _press(qapp, Qt.Key.Key_Space)
    assert activated == [1]
    assert QApplication.focusWidget() is cap
    cap_trace = _last_key(mgr)
    _assert_json(cap_trace)
    assert cap_trace["result"] == "consumed"
    capability = _step(cap_trace, "capability")
    assert capability["capability"] == "ACTIVATION"
    assert capability["hook"] == "activate"
    assert capability["outcome"] == "consumed"
    assert cap_trace["miss_reason"] and "ACTIVATION" in cap_trace["miss_reason"]
    assert _step(cap_trace, "focus")["outcome"] == "unchanged"
    assert cap.key_presses == []


def test_key_trace_text_caret_and_value_edit_capabilities(qapp, qtbot, _isolate_trace):
    mgr = _isolate_trace
    host = _show_host(qapp, qtbot)
    caret = _cell(host, "caret", 10, 10, cls=_CaretCell)
    value = _cell(host, "value", 10, 80, cls=_ValueCell)
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="main",
                rows=[
                    [NavigationControl(caret, capabilities={ControlCapability.TEXT_CARET})],
                    [NavigationControl(value, capabilities={ControlCapability.VALUE_EDIT})],
                ],
            )
        ],
    )
    _focus(qapp, caret)
    mgr.clear_navigation_traces()
    _press(qapp, Qt.Key.Key_Left)
    assert caret.caret_keys == [int(Qt.Key.Key_Left)]
    assert QApplication.focusWidget() is caret
    caret_trace = _last_key(mgr)
    assert caret_trace["result"] == "consumed"
    caret_step = _step(caret_trace, "capability")
    assert caret_step["capability"] == "TEXT_CARET"
    assert caret_step["outcome"] == "consumed"
    assert caret_trace["miss_reason"] and "TEXT_CARET" in caret_trace["miss_reason"]
    assert _step(caret_trace, "focus")["outcome"] == "unchanged"

    _focus(qapp, value)
    mgr.clear_navigation_traces()
    _press(qapp, Qt.Key.Key_Return)
    assert value.events == ["begin"]
    assert QApplication.focusWidget() is value
    edit_trace = _last_key(mgr)
    edit_step = _step(edit_trace, "capability")
    assert edit_step["capability"] == "VALUE_EDIT"
    assert edit_step["hook"] == "beginEdit"
    assert edit_trace["result"] == "consumed"
    assert edit_trace["miss_reason"] and "VALUE_EDIT" in edit_trace["miss_reason"]

    mgr.clear_navigation_traces()
    _press(qapp, Qt.Key.Key_Down)
    assert value.events == ["begin", ("adjust", "down")]
    adjust_trace = _last_key(mgr)
    adjust_step = _step(adjust_trace, "capability")
    assert adjust_step["capability"] == "VALUE_EDIT"
    assert adjust_step["hook"] == "adjust"
    assert adjust_trace["selection"] is None
    assert _step(adjust_trace, "focus")["outcome"] == "unchanged"


def test_key_trace_policy_yield_vs_consume(qapp, qtbot, _isolate_trace):
    mgr = _isolate_trace
    host = _show_host(qapp, qtbot)
    cell = _cell(host, "cell", 10, 10)
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="main",
                rows=[[NavigationControl(cell)]],
                edges={"up": "yield"},
            )
        ],
    )
    _focus(qapp, cell)
    mgr.clear_navigation_traces()
    _press(qapp, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is cell
    yield_trace = _last_key(mgr)
    _assert_json(yield_trace)
    assert yield_trace["result"] == "yielded"
    assert _step(yield_trace, "policy")["outcome"] == "yield"
    assert yield_trace["miss_reason"] and "yield" in yield_trace["miss_reason"]
    assert _step(yield_trace, "focus")["outcome"] == "unchanged"
    assert int(Qt.Key.Key_Up) in cell.key_presses

    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="main",
                rows=[[NavigationControl(cell)]],
                edges={"up": "consume"},
            )
        ],
    )
    _focus(qapp, cell)
    cell.key_presses.clear()
    mgr.clear_navigation_traces()
    _press(qapp, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is cell
    consume_trace = _last_key(mgr)
    assert consume_trace["result"] == "consumed"
    assert _step(consume_trace, "policy")["outcome"] == "consume"
    assert consume_trace["miss_reason"] == "edge=consume"
    assert _step(consume_trace, "focus")["outcome"] == "unchanged"
    assert cell.key_presses == []


def test_click_trace_position_hit_claim_and_focus_cause(qapp, qtbot, _isolate_trace):
    mgr = _isolate_trace
    host = _show_host(qapp, qtbot)
    first = _cell(host, "first", 10, 10)
    second = _cell(host, "second", 10, 60)
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[[NavigationControl(first)], [NavigationControl(second)]],
            )
        ],
    )
    _focus(qapp, first)
    mgr.clear_navigation_traces()
    local = second.rect().center()
    global_point = second.mapToGlobal(local)
    window_point = host.mapFromGlobal(global_point)
    _click(qapp, second, local)
    assert QApplication.focusWidget() is second
    clicks = [t for t in mgr.navigation_traces(limit=100) if t["kind"] == "click"]
    assert len(clicks) == 1
    click = clicks[0]
    _assert_json(click)
    assert set(click) == {
        "v",
        "seq",
        "kind",
        "timestamp",
        "position",
        "hit",
        "hit_claim",
        "focus_before",
        "focus_after",
        "focus_policy",
        "focusable",
        "why",
        "miss_reason",
    }
    assert click["position"]["global"] == [global_point.x(), global_point.y()]
    assert click["position"]["window"] == [window_point.x(), window_point.y()]
    assert click["hit"]["type"] == "_Cell"
    assert click["hit"]["label"] == "second"
    assert click["hit_claim"]["owned"] is True
    assert click["hit_claim"]["region_id"] == "rows"
    assert click["hit_claim"]["control_name"] == "second"
    assert click["focus_before"]["widget"]["label"] == "first"
    assert click["focus_after"]["widget"]["label"] == "second"
    assert click["focus_policy"] == "StrongFocus"
    assert click["focusable"] is True
    assert click["why"] == "would focus via claim rows/second"
    assert click["miss_reason"] is None
    focus_trace = _focus_traces(mgr)[-1]
    assert focus_trace["cause"] == f"click:{click['seq']}"
    assert focus_trace["reason"] == "MouseFocusReason"
    assert focus_trace["from"]["label"] == "first"
    assert focus_trace["to"]["label"] == "second"
    click_line = format_trace(click)
    assert click_line.startswith(f"{TRACE_PREFIX} click")
    assert "\n" not in click_line
    assert "rows/second" in click_line


def test_click_trace_unowned_label_and_non_focusable_widget(
    qapp, qtbot, _isolate_trace
):
    mgr = _isolate_trace
    host = _show_host(qapp, qtbot)
    declared = _cell(host, "declared", 10, 10)
    tab_only = _cell(host, "tab-only", 10, 80, cls=_TabOnlyCell)
    label = QLabel("plain label", host)
    label.setGeometry(200, 200, 120, 30)
    label.show()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[
                    [NavigationControl(declared)],
                    [NavigationControl(tab_only)],
                ],
            )
        ],
    )
    _focus(qapp, declared)
    mgr.clear_navigation_traces()
    _click(qapp, label)
    clicks = [t for t in mgr.navigation_traces(limit=100) if t["kind"] == "click"]
    assert len(clicks) == 1
    label_click = clicks[0]
    _assert_json(label_click)
    assert label_click["hit"]["type"] == "QLabel"
    assert label_click["hit_claim"] is not None
    assert label_click["hit_claim"]["owned"] is False
    assert label_click["hit_claim"]["control_name"] is None
    assert label_click["focusable"] is False
    assert label_click["why"] == "unowned widget"
    assert label_click["miss_reason"] == "unowned widget"

    _focus(qapp, declared)
    mgr.clear_navigation_traces()
    _click(qapp, tab_only)
    clicks = [t for t in mgr.navigation_traces(limit=100) if t["kind"] == "click"]
    assert len(clicks) == 1
    tab_click = clicks[0]
    _assert_json(tab_click)
    assert tab_click["hit"]["label"] == "tab-only"
    assert tab_click["hit_claim"]["owned"] is True
    assert tab_click["focus_policy"] == "TabFocus"
    assert tab_click["focusable"] is False
    assert "not click-focusable" in tab_click["why"]
    assert tab_click["miss_reason"] and "not click-focusable" in tab_click["miss_reason"]

    # A click with no declared navigation layer still records position/hit.
    bare_host = _show_host(qapp, qtbot, 400, 300)
    bare = _cell(bare_host, "bare", 20, 20)
    mgr.clear_navigation_traces()
    _click(qapp, bare)
    clicks = [t for t in mgr.navigation_traces(limit=100) if t["kind"] == "click"]
    assert len(clicks) == 1
    bare_click = clicks[0]
    assert bare_click["position"]["global"] == [
        bare.mapToGlobal(bare.rect().center()).x(),
        bare.mapToGlobal(bare.rect().center()).y(),
    ]
    assert bare_click["hit"]["label"] == "bare"
    assert bare_click["hit_claim"] is None
    assert bare_click["why"] == "unowned widget"


def test_focus_trace_programmatic_navigation_and_dedupe(
    qapp, qtbot, _isolate_trace
):
    mgr = _isolate_trace
    host = _show_host(qapp, qtbot)
    first = _cell(host, "first", 10, 10)
    second = _cell(host, "second", 10, 60)
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[[NavigationControl(first)], [NavigationControl(second)]],
            )
        ],
    )
    _focus(qapp, first)
    mgr.clear_navigation_traces()
    second.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    traces = _focus_traces(mgr)
    assert len(traces) == 1
    focus = traces[0]
    _assert_json(focus)
    assert focus["kind"] == "focus"
    assert focus["from"]["label"] == "first"
    assert focus["to"]["label"] == "second"
    assert focus["reason"] == "OtherFocusReason"
    assert focus["cause"] == "programmatic"
    assert focus["claim_from"]["control_name"] == "first"
    assert focus["claim_to"]["control_name"] == "second"
    focus_line = format_trace(focus)
    assert focus_line.startswith(f"{TRACE_PREFIX} focus")
    assert "\n" not in focus_line
    assert "programmatic" in focus_line

    # Duplicate FocusIn for the same widget must not mint a second trace.
    QApplication.sendEvent(
        second,
        QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.OtherFocusReason),
    )
    qapp.processEvents()
    assert len(_focus_traces(mgr)) == 1

    _focus(qapp, first)
    mgr.clear_navigation_traces()
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is second
    key_trace = _last_key(mgr)
    nav_focus = _focus_traces(mgr)[-1]
    assert nav_focus["cause"] == f"navigation:{key_trace['seq']}"
    assert nav_focus["reason"]
    assert nav_focus["from"]["label"] == "first"
    assert nav_focus["to"]["label"] == "second"


def test_trace_ring_listeners_since_seq_and_copies(
    qapp, qtbot, caplog, _isolate_trace
):
    mgr = _isolate_trace
    host = _show_host(qapp, qtbot)
    first = _cell(host, "first", 10, 10)
    second = _cell(host, "second", 10, 60)
    _focus(qapp, first)
    mgr.clear_navigation_traces()

    received: list[dict] = []
    errors: list[str] = []

    def good(trace: dict) -> None:
        received.append(trace)
        trace["kind"] = "mutated"
        trace.setdefault("steps", []).append({"stage": "bad"})
        errors.append("good")

    def bad(_trace: dict) -> None:
        raise RuntimeError("listener boom")

    mgr.add_navigation_trace_listener(good)
    mgr.add_navigation_trace_listener(bad)
    with caplog.at_level(
        logging.ERROR, logger="sli_ui_toolkit.ui.managers.navigation_manager"
    ):
        second.setFocus(Qt.FocusReason.OtherFocusReason)
        qapp.processEvents()
    assert errors == ["good"]
    assert received and received[0]["kind"] == "mutated"
    assert any("navigation trace listener raised" in r.getMessage() for r in caplog.records)
    newest = mgr.last_navigation_trace()
    assert newest is not None
    assert newest["kind"] == "focus"
    assert all(
        step["stage"] != "bad" for step in newest.get("steps", [])
    )
    assert newest is not received[0]
    newest["kind"] = "changed"
    assert mgr.last_navigation_trace()["kind"] == "focus"

    mgr.remove_navigation_trace_listener(good)
    mgr.remove_navigation_trace_listener(bad)
    before_count = len(received)
    first.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert len(received) == before_count

    _focus(qapp, first)
    mgr.clear_navigation_traces()
    for i in range(110):
        target = second if i % 2 == 0 else first
        target.setFocus(Qt.FocusReason.OtherFocusReason)
        qapp.processEvents()
    traces = mgr.navigation_traces(limit=200)
    assert len(traces) == 100
    seqs = [t["seq"] for t in traces]
    assert seqs == sorted(seqs)
    assert len(set(seqs)) == 100
    assert seqs[-1] == mgr.last_trace_seq()
    subset = mgr.navigation_traces(limit=200, since_seq=seqs[10])
    assert [t["seq"] for t in subset] == [s for s in seqs if s > seqs[10]]
    limited = mgr.navigation_traces(limit=5)
    assert [t["seq"] for t in limited] == seqs[-5:]
    assert mgr.navigation_traces(limit=0) == []

    copies = mgr.navigation_traces(limit=2)
    copies[0]["kind"] = "mutated"
    fresh = mgr.navigation_traces(limit=2)
    assert all(t["kind"] == "focus" for t in fresh)

    last_seq = mgr.last_trace_seq()
    mgr.clear_navigation_traces()
    assert mgr.navigation_traces() == []
    assert mgr.last_navigation_trace() is None
    assert mgr.last_trace_seq() == last_seq
    second.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert mgr.last_trace_seq() > last_seq


def test_log_stream_gating_one_line_per_trace_and_format(
    qapp, qtbot, monkeypatch, caplog, _isolate_trace
):
    mgr = _isolate_trace
    monkeypatch.delenv("SLI_NAV_DEBUG", raising=False)
    monkeypatch.delenv("UI_NAV_DEBUG", raising=False)
    host = _show_host(qapp, qtbot)
    first = _cell(host, "first", 10, 10)
    second = _cell(host, "second", 10, 60)
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[[NavigationControl(first)], [NavigationControl(second)]],
            )
        ],
    )
    _focus(qapp, first)
    mgr.clear_navigation_traces()
    caplog.clear()
    logger_name = "sli_ui_toolkit.ui.managers.navigation_manager"
    with caplog.at_level(logging.DEBUG, logger=logger_name):
        _press(qapp, Qt.Key.Key_Down)
        _click(qapp, second)
        second.setFocus(Qt.FocusReason.OtherFocusReason)
        qapp.processEvents()
    messages = [r.getMessage() for r in caplog.records]
    assert not any(
        "[nav-trace]" in m
        or "[nav] FocusIn" in m
        or "[nav] MouseButtonPress" in m
        for m in messages
    )
    assert mgr.navigation_traces(limit=100)

    monkeypatch.setenv("SLI_NAV_DEBUG", "1")
    _focus(qapp, first)
    mgr.clear_navigation_traces()
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger=logger_name):
        _press(qapp, Qt.Key.Key_Down)
        _click(qapp, first)
        second.setFocus(Qt.FocusReason.OtherFocusReason)
        qapp.processEvents()
        traces = mgr.navigation_traces(limit=100)
        lines = [
            r.getMessage()
            for r in caplog.records
            if TRACE_PREFIX in r.getMessage()
        ]
    assert len(traces) >= 4
    assert len(lines) == len(traces)
    assert all("\n" not in line for line in lines)
    assert all(line.startswith(TRACE_PREFIX) for line in lines)
    joined = "\n".join(lines)
    assert f"{TRACE_PREFIX} key" in joined
    assert f"{TRACE_PREFIX} click" in joined
    assert f"{TRACE_PREFIX} focus" in joined
    assert "[nav] FocusIn" not in joined
    assert "[nav] MouseButtonPress" not in joined

    noisy = {
        "v": 1,
        "seq": 1,
        "kind": "key",
        "timestamp": "2027-01-01T00:00:00.000+00:00",
        "key": {"name": "Key_Down", "code": 1, "modifiers": "NoModifier", "auto_repeat": False},
        "focus_before": None,
        "focus_after": None,
        "layer": None,
        "steps": [],
        "result": "consumed",
        "miss_reason": "line1\nline2",
        "selection": None,
    }
    line = format_trace(noisy)
    assert line.startswith(TRACE_PREFIX)
    assert "\n" not in line
    assert len(line) <= 1000

    monkeypatch.delenv("SLI_NAV_DEBUG")
    monkeypatch.setenv("UI_NAV_DEBUG", "yes")
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger=logger_name):
        first.setFocus(Qt.FocusReason.OtherFocusReason)
        qapp.processEvents()
    assert any(TRACE_PREFIX in r.getMessage() for r in caplog.records)


def test_widget_ref_plain_json_for_unowned_and_invalid(qapp, qtbot):
    ref = widget_ref(None)
    assert ref is None
    host = _show_host(qapp, qtbot)
    cell = _cell(host, "probe", 15, 25)
    ref = widget_ref(cell)
    assert ref == {
        "type": "_Cell",
        "object_name": "",
        "label": "probe",
        "window_rect": [15, 25, 80, 28],
    }
    _assert_json(ref)


def _rect_token(rect) -> str:
    return "[" + ",".join(
        str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)
        for v in rect
    ) + "]"


def test_format_trace_key_includes_source_and_candidate_coordinates():
    selection = {
        "direction": "down",
        "source_rect": [10.0, 10.0, 20.0, 20.0],
        "point_source": False,
        "region_filter": "main",
        "scope": None,
        "tolerance": 0.0,
        "total_candidates": 6,
        "eligible_count": 3,
        "reason": None,
        "candidates": [
            {
                "widget": {"type": "_Cell", "object_name": "", "label": "winner", "window_rect": None},
                "region_id": "main",
                "key": "winner",
                "rect": [10.0, 40.0, 20.0, 20.0],
                "verdict": "winner",
                "gap": 10.0,
                "perp": 0.0,
                "why": "chosen",
            },
            {
                "widget": {"type": "_Cell", "object_name": "", "label": "off_band", "window_rect": None},
                "region_id": "main",
                "key": "off_band",
                "rect": [100.0, 40.0, 20.0, 20.0],
                "verdict": "off_band",
                "gap": None,
                "perp": 60.0,
                "why": "perp",
            },
            {
                "widget": {"type": "_Cell", "object_name": "", "label": "behind", "window_rect": None},
                "region_id": "main",
                "key": "behind",
                "rect": [10.0, 0.0, 20.0, 10.0],
                "verdict": "behind",
                "gap": -10.0,
                "perp": 0.0,
                "why": "behind",
            },
            {
                "widget": {"type": "_Cell", "object_name": "", "label": "excluded", "window_rect": None},
                "region_id": "main",
                "key": "excluded",
                "rect": [10.0, 10.0, 20.0, 20.0],
                "verdict": "excluded",
                "gap": None,
                "perp": None,
                "why": "source",
            },
            {
                "widget": {"type": "_Cell", "object_name": "", "label": "out_of_scope", "window_rect": None},
                "region_id": "other",
                "key": "out_of_scope",
                "rect": [10.0, 70.0, 20.0, 20.0],
                "verdict": "out_of_scope",
                "gap": None,
                "perp": None,
                "why": "region",
            },
        ],
    }
    trace = {
        "v": 1,
        "seq": 7,
        "kind": "key",
        "timestamp": "2027-01-01T00:00:00.000+00:00",
        "key": {"name": "Key_Down"},
        "result": "consumed",
        "focus_before": {
            "widget": {"type": "_Cell", "object_name": "", "label": "source", "window_rect": [10, 10, 20, 20]},
            "claim": None,
            "keyboard_ring": None,
            "focus_policy": "StrongFocus",
        },
        "focus_after": {
            "widget": {"type": "_Cell", "object_name": "", "label": "winner", "window_rect": [10, 40, 20, 20]},
            "claim": None,
            "keyboard_ring": None,
            "focus_policy": "StrongFocus",
        },
        "steps": [
            {
                "stage": "route",
                "outcome": "region-spatial",
                "direction": "down",
                "target": {"type": "_Cell", "object_name": "", "label": "winner", "window_rect": [10, 40, 20, 20]},
            }
        ],
        "selection": selection,
    }
    line = format_trace(trace)
    assert "\n" not in line
    assert len(line) <= 1000
    assert "focus=_Cell(source)[10,10,20,20]->_Cell(winner)[10,40,20,20]" in line
    assert "target=_Cell(winner)[10,40,20,20]" in line
    assert f"src={_rect_token(selection['source_rect'])}" in line
    assert "cands=behind:1,excluded:1,off_band:1,out_of_scope:1,winner:1" in line
    for item in selection["candidates"]:
        if item["verdict"] not in ("winner", "off_band", "behind"):
            assert f"cand={item['key']}@" not in line
            continue
        expected = f"cand={item['key']}@{_rect_token(item['rect'])}={item['verdict']}"
        assert expected in line
        for metric in ("gap", "perp"):
            if item[metric] is not None:
                assert f"{metric}={float(item[metric]):.2f}" in line


def test_format_trace_miss_key_line_carries_rects(qapp, qtbot, _isolate_trace):
    mgr = _isolate_trace
    host = _show_host(qapp, qtbot)
    source = _cell(host, "source", 10, 10)
    far = _cell(host, "far", 300, 160)
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="main",
                rows=[[NavigationControl(source)], [NavigationControl(far)]],
            )
        ],
    )
    _focus(qapp, source)
    mgr.clear_navigation_traces()
    _press(qapp, Qt.Key.Key_Down)
    trace = _last_key(mgr)
    selection = trace["selection"]
    line = format_trace(trace)
    assert "sel=" in line
    assert f"src={_rect_token(selection['source_rect'])}" in line
    eligible = [
        c for c in selection["candidates"]
        if c["verdict"] in ("winner", "off_band", "behind")
    ]
    assert eligible
    for item in eligible:
        name = item["widget"]["label"] or item["key"]
        assert f"cand={name}@{_rect_token(item['rect'])}={item['verdict']}" in line


def test_format_trace_click_and_focus_rects(qapp, qtbot, _isolate_trace):
    mgr = _isolate_trace
    host = _show_host(qapp, qtbot)
    first = _cell(host, "first", 10, 10)
    second = _cell(host, "second", 10, 60)
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[[NavigationControl(first)], [NavigationControl(second)]],
            )
        ],
    )
    _focus(qapp, first)
    mgr.clear_navigation_traces()
    _click(qapp, second)
    click = [t for t in mgr.navigation_traces(limit=100) if t["kind"] == "click"][-1]
    click_line = format_trace(click)
    hit_rect = _rect_token(click["hit"]["window_rect"])
    before_rect = _rect_token(click["focus_before"]["widget"]["window_rect"])
    after_rect = _rect_token(click["focus_after"]["widget"]["window_rect"])
    assert f"hit=_Cell(second){hit_rect}" in click_line
    assert f"focus=_Cell(first){before_rect}->_Cell(second){after_rect}" in click_line
    assert "g=(" in click_line
    assert "win=(" in click_line

    _focus(qapp, first)
    mgr.clear_navigation_traces()
    second.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    focus = _focus_traces(mgr)[-1]
    focus_line = format_trace(focus)
    from_rect = _rect_token(focus["from"]["window_rect"])
    to_rect = _rect_token(focus["to"]["window_rect"])
    assert f"_Cell(first){from_rect}->_Cell(second){to_rect}" in focus_line


def test_format_trace_missing_or_non_integral_rects():
    trace = {
        "v": 1,
        "seq": 3,
        "kind": "key",
        "key": {"name": "Key_Up"},
        "result": "consumed",
        "focus_before": {"widget": {"type": "_Cell", "label": "Before", "window_rect": None}},
        "focus_after": {"widget": {"type": "_Cell", "label": "After"}},
        "steps": [
            {"stage": "route", "outcome": "miss", "target": {"type": "_Cell", "label": "Target"}}
        ],
        "miss_reason": "no target: 3 off_band, 3 behind (tolerance=0)",
        "selection": {
            "source_rect": [10.5, 20, 30, 40],
            "reason": "3 off_band, 3 behind (tolerance=0)",
            "candidates": [
                {
                    "widget": {"type": "_Cell", "label": "Off"},
                    "key": "off",
                    "rect": [10.5, 20.0, 30.0, 40.0],
                    "verdict": "off_band",
                    "gap": None,
                    "perp": 4.0,
                    "why": "perp",
                },
                {
                    "widget": {"type": "_Cell", "label": "NoRect"},
                    "key": "no_rect",
                    "rect": None,
                    "verdict": "behind",
                    "gap": -2.0,
                    "perp": None,
                    "why": "behind",
                },
            ],
        },
    }
    line = format_trace(trace)
    assert "\n" not in line
    assert "focus=_Cell(Before)->_Cell(After)" in line
    assert "target=_Cell(Target)" in line
    assert "src=[10.5,20,30,40]" in line
    assert "cand=Off@[10.5,20,30,40]=off_band perp=4.00" in line
    assert "cand=NoRect" not in line
    assert "cands=behind:1,off_band:1" in line
    assert "sel=3 off_band, 3 behind (tolerance=0)" in line

    noisy_selection = {
        "source_rect": [0, 0, 10, 10],
        "reason": "many off_band",
        "candidates": [
            {
                "widget": {"type": "_Cell", "label": f"very-long-widget-label-number-{i}"},
                "key": f"off{i}",
                "rect": [i * 10, 40, 20, 20],
                "verdict": "off_band",
                "gap": -1.5,
                "perp": 2.5,
                "why": "perp",
            }
            for i in range(12)
        ],
    }
    noisy = dict(trace, selection=noisy_selection)
    noisy_line = format_trace(noisy)
    assert "\n" not in noisy_line
    assert len(noisy_line) <= 1000
    assert "cands=off_band:12" in noisy_line
    assert "sel=many off_band" in noisy_line
    assert noisy_line.count("cand=") <= 6

    truncated = format_trace(dict(noisy, miss_reason="x" * 2000))
    assert "\n" not in truncated
    assert len(truncated) <= 1000


def test_format_trace_selection_without_candidates_and_non_finite_metrics():
    empty_candidates = {
        "kind": "key",
        "seq": 1,
        "key": {"name": "K"},
        "result": "consumed",
        "selection": {
            "source_rect": None,
            "candidates": [],
            "reason": "no eligible",
        },
    }
    line = format_trace(empty_candidates)
    assert "\n" not in line
    assert "sel=no eligible" in line
    assert "cand=" not in line

    missing_candidates = {
        "kind": "key",
        "seq": 2,
        "key": {"name": "K"},
        "result": "consumed",
        "selection": {"source_rect": [1, 2, 3, 4], "reason": "missing source"},
    }
    line = format_trace(missing_candidates)
    assert "\n" not in line
    assert "src=[1,2,3,4]" in line
    assert "sel=missing source" in line
    assert "cand=" not in line

    non_finite = {
        "kind": "key",
        "seq": 3,
        "key": {"name": "K"},
        "result": "consumed",
        "selection": {
            "source_rect": [1, 2, 3, 4],
            "reason": "3 off_band",
            "candidates": [
                {
                    "widget": {"type": "_Cell", "label": "nan"},
                    "key": "nan",
                    "rect": [10, 20, 30, 40],
                    "verdict": "off_band",
                    "gap": float("nan"),
                    "perp": float("inf"),
                    "why": "perp",
                },
                {
                    "widget": {"type": "_Cell", "label": "finite"},
                    "key": "finite",
                    "rect": [50, 60, 70, 80],
                    "verdict": "behind",
                    "gap": -2.0,
                    "perp": float("-inf"),
                    "why": "behind",
                },
            ],
        },
    }
    line = format_trace(non_finite)
    assert "cand=nan@[10,20,30,40]=off_band" in line
    assert "gap=" not in line.split("cand=nan@")[1].split("cand=finite@")[0]
    assert "perp=" not in line.split("cand=nan@")[1].split("cand=finite@")[0]
    assert "cand=finite@[50,60,70,80]=behind gap=-2.00" in line
    assert "nan" not in line.split("cand=finite@")[1]
    assert "inf" not in line.lower()

