"""Devtools spatial-oracle delegation and neighbor-correctness invariants.

``LayoutMap.nearest`` and the probe/scenario oracle must answer from the runtime
``NavSnapshot`` + ``select_target`` strict band, not from center/band distance.
``NavProbe``, ``NavScenario`` and ``NavMonkey`` must flag an arrow landing that
differs from the runtime's directional neighbor while leaving capability and
explicit edge/consume-policy moves alone; reverse-axis landings are flagged too.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.devtools import nav_probe
from sli_ui_toolkit.devtools.nav_layout import LayoutMap
from sli_ui_toolkit.devtools.nav_monkey import NavMonkey, NavScenario
from sli_ui_toolkit.ui.managers.spatial_map import ControlEntry, SpatialNavMap


class ArrowBox(QWidget):
    def __init__(self, name: str, parent: QWidget, geometry, moves=None) -> None:
        super().__init__(parent)
        self.setObjectName(name)
        self.setGeometry(*geometry)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.moves = dict(moves or {})

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = {
            Qt.Key.Key_Left: "Left",
            Qt.Key.Key_Right: "Right",
            Qt.Key.Key_Up: "Up",
            Qt.Key.Key_Down: "Down",
        }.get(event.key())
        target = self.moves.get(key) if key is not None else None
        if target is not None:
            target.setFocus(Qt.FocusReason.OtherFocusReason)
            event.accept()
            return
        event.accept()


class _SpatialWindow(QWidget):
    """Two forward choices per axis: the near rect-edge neighbor and a farther one."""

    def __init__(self, *, correct: bool = False, click_origin: bool = False,
                 overlap: bool = True) -> None:
        super().__init__()
        self.setObjectName("spatial_window")
        self.resize(360, 240)
        self.source = ArrowBox("source", self, (20, 20, 100, 40))
        self.map_right = ArrowBox("map_right", self, (140, 20, 80, 40))
        self.far_right = ArrowBox("far_right", self, (240, 20, 80, 40))
        right_target = self.map_right if correct else self.far_right
        self.map_down = ArrowBox("map_down", self, (20, 100, 100, 30))
        self.far_down = ArrowBox("far_down", self, (20, 170, 100, 30))
        down_target = self.map_down if correct else self.far_down
        # Rect-overlap candidate: its centre is ahead of source's centre, but
        # its rect still overlaps source on that axis.
        self.overlap = ArrowBox("overlap", self, (100, 40, 40, 30))
        self.source.moves = {"Right": right_target, "Down": down_target}
        self._click_origin_enabled = bool(click_origin)
        self._clicked_free_space = False
        if click_origin:
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.source.moves = {}
        self.map_right.moves = {"Left": self.source, "Down": self.map_down} if correct else {}
        self.far_right.moves = {"Left": self.map_right} if correct else {}
        self.map_down.moves = ({"Up": self.source, "Down": self.far_down}
                               if correct else {"Down": self.far_down})
        self.far_down.moves = {"Up": self.map_down} if correct else {}
        self.overlap.moves = {}
        if not overlap:
            self.overlap.hide()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._click_origin_enabled:
            self._clicked_free_space = True
            self.setFocus(Qt.FocusReason.MouseFocusReason)
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self._click_origin_enabled and self._clicked_free_space and event.key() == Qt.Key.Key_Down:
            self.far_down.setFocus(Qt.FocusReason.OtherFocusReason)
            event.accept()
            return
        super().keyPressEvent(event)


@pytest.fixture
def make_window(qapp):
    windows: list[QWidget] = []

    def _make(**kwargs) -> QWidget:
        window = _SpatialWindow(**kwargs)
        window.show()
        window.activateWindow()
        QApplication.setActiveWindow(window)
        for _ in range(8):
            qapp.processEvents()
        windows.append(window)
        return window

    yield _make
    for window in windows:
        try:
            window.close()
        except RuntimeError:
            pass


def _probe(qapp, window):
    probe = nav_probe.NavProbe(qapp, window, Qt, QTest)
    probe.quiesce()
    return probe


def test_layout_map_nearest_delegates_rect_edges_over_center_distance(make_window):
    window = make_window()
    layout = LayoutMap(window, window)
    boxes = {box.object_name: box for box in layout.controls}
    assert set(boxes) == {"source", "map_right", "far_right", "map_down", "far_down", "overlap"}
    src = boxes["source"]
    overlap = boxes["overlap"]
    # The old center/band rule preferred `overlap`: smaller centre advance on
    # both Right (50 vs 90) and Down (21 vs 74). The map rejects it because its
    # rect is still inside the source's right/bottom edge.
    assert overlap.cx - src.cx < boxes["map_right"].cx - src.cx
    assert overlap.cy - src.cy < boxes["map_down"].cy - src.cy
    assert layout.nearest(window.source, "Right") is boxes["map_right"]
    assert layout.nearest(window.source, "Down") is boxes["map_down"]
    assert layout.neighbors(window.source)["Right"] is boxes["map_right"]
    assert layout.neighbors(window.source)["Down"] is boxes["map_down"]

    nav = SpatialNavMap(
        (0, 0, window.width(), window.height()),
        [ControlEntry(rect=box.rect, control=box, key=box.object_name, label=box.label)
         for box in layout.controls],
    )
    assert nav.neighbor_from_control(src, "Right").control is boxes["map_right"]
    assert nav.neighbor_from_control(src, "Down").control is boxes["map_down"]


def test_probe_press_and_walk_flag_wrong_neighbor(qapp, make_window):
    window = make_window()
    probe = _probe(qapp, window)
    move = probe.press("Right", source=window.source)
    assert move["to"] is window.far_right
    assert move["expected"] == "ArrowBox#map_right"
    assert move["wrong_neighbor"] is True
    assert move["outcome"] == "wrong-neighbor"

    report = probe.walk(window, window.source, budget=16)
    assert report.invariants["neighbor-correct"] is False
    assert report.ok is False
    assert any(finding[0] == "wrong-neighbor" for finding in report.findings)
    assert any(edge["outcome"] == "wrong-neighbor" for edge in report.edges)


def test_scenario_and_monkey_flag_wrong_neighbor(qapp, make_window):
    window = make_window()
    window.source.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    scenario = NavScenario(_probe(qapp, window))
    record = scenario.key("Right")
    assert record["after"] == "ArrowBox#far_right"
    assert record["geometry"]["expected"] == "ArrowBox#map_right"
    assert record["geometry"]["neighbor_correct"] is False
    assert "wrong-neighbor" in [v["kind"] for v in record["violations"]]
    report = scenario.report()
    assert report.invariants["neighbor-correct"] is False
    assert report.ok is False
    finding = next(f for f in report.findings if f["kind"] == "wrong-neighbor")
    assert finding["detail"]["expected"] == "ArrowBox#map_right"
    assert finding["detail"]["actual"] == "ArrowBox#far_right"

    monkey_window = make_window()
    monkey_window.source.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    monkey_report = NavMonkey(
        qapp, monkey_window, Qt, QTest, root=monkey_window,
        actions=("Right",), mouse=(), geometry_checks=True,
    ).run(seed=0, steps=4)
    assert monkey_report.ok is False
    assert "wrong-neighbor" in [f["kind"] for f in monkey_report.findings]


def test_scenario_click_origin_free_cell_uses_point_neighbor(qapp, make_window):
    window = make_window(click_origin=True)
    scenario = NavScenario(_probe(qapp, window))
    click = scenario.click((60, 75))
    assert click["outcome"] == "moved-visible"
    record = scenario.key("Down")
    assert record["after"] == "ArrowBox#far_down"
    assert record["geometry"]["expected"] == "ArrowBox#map_down"
    assert "wrong-neighbor" in [v["kind"] for v in record["violations"]]
    assert scenario.report().invariants["neighbor-correct"] is False


def test_clean_fixture_and_edge_policy_stay_green(qapp, make_window):
    window = make_window(correct=True, overlap=False)
    window.source.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    scenario = NavScenario(_probe(qapp, window))
    right = scenario.key("Right")
    assert right["after"] == "ArrowBox#map_right"
    assert right["geometry"]["neighbor_correct"] is True
    assert right["violations"] == []
    # A consumed arrow keeps the consumer's own policy: no wrong-neighbor finding.
    edge = scenario.key("Right")
    assert edge["outcome"] == "no-move"
    assert edge["geometry"]["expected"] == "ArrowBox#far_right"
    assert edge["geometry"]["neighbor_correct"] is True
    assert edge["violations"] == []
    # At the rightmost control the map has no candidate at all.
    window.far_right.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    boundary = scenario.key("Right")
    assert boundary["outcome"] == "no-move"
    assert boundary["geometry"]["expected"] == "<none>"
    assert boundary["violations"] == []
    assert scenario.report().ok is True
    assert scenario.report().invariants["neighbor-correct"] is True

    probe = _probe(qapp, window)
    probe.press("Down", source=window.source)
    move = probe.press("Down", source=window.source)
    assert move["to"] is window.map_down
    assert move["wrong_neighbor"] is False
    report = probe.walk(window, window.source, budget=40)
    assert report.invariants["neighbor-correct"] is True
    assert report.ok, report.summary()


def test_allowed_jumps_exemption_is_deleted(qapp, make_window):
    window = make_window()
    window.source.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    probe = _probe(qapp, window)
    with pytest.raises(TypeError):
        NavScenario(
            probe,
            allowed_jumps=[("ArrowBox#source", "Right", "ArrowBox#far_right")],
        )
    with pytest.raises(TypeError):
        NavMonkey(
            qapp, window, Qt, QTest, root=window,
            allowed_jumps=[("ArrowBox#source", "Right", "ArrowBox#far_right")],
        )
