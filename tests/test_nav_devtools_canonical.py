"""Canonical devtools navigation oracle: runtime NavSnapshot + select_target only.

Falsifies the removed devtools escape hatches: the oracle must answer from the
same strict directional-band primitive as the runtime, a click origin is a
zero-size point source, reverse-axis landings are not suppressed, and neither
the old jump allowlist nor the old anchor-control flag can mask a wrong
neighbor.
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
from sli_ui_toolkit.managers import NavigationControl, NavigationRegion
from sli_ui_toolkit.ui.managers.navigation_model import (
    NavigationNode,
    build_nav_snapshot,
)
from sli_ui_toolkit.ui.managers.spatial_map import NavPoint, select_target


class _Box(QWidget):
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


class _OffAxisWindow(QWidget):
    """The only control to the right sits far off the source's y band."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("off_axis_window")
        self.resize(420, 320)
        self.source = _Box("source", self, (20, 20, 80, 30))
        self.off_axis = _Box("off_axis", self, (200, 140, 80, 30))


class _PointWindow(QWidget):
    """Wide control with two below candidates: control and point sources disagree."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("point_window")
        self.resize(420, 260)
        self.wide = _Box("wide", self, (20, 20, 300, 80))
        self.below_left = _Box("below_left", self, (120, 120, 60, 30))
        self.below_right = _Box("below_right", self, (240, 120, 60, 30))


class _ReverseWindow(QWidget):
    """Right press lands on the control to the left (reverse axis)."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("reverse_window")
        self.resize(360, 80)
        self.left = _Box("left", self, (20, 20, 80, 30))
        self.source = _Box("source", self, (120, 20, 80, 30))
        self.right = _Box("right", self, (220, 20, 80, 30))
        self.source.moves = {"Right": self.left}


@pytest.fixture
def make_window(qapp):
    windows: list[QWidget] = []

    def _make(cls) -> QWidget:
        window = cls()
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


def _runtime_snapshot(window, widgets):
    node = NavigationNode(
        window,
        regions=[
            NavigationRegion(
                layout="rows",
                id="all",
                rows=[[NavigationControl(widget)] for widget in widgets],
            )
        ],
    )
    return build_nav_snapshot(node, window)


def _probe(qapp, window):
    probe = nav_probe.NavProbe(qapp, window, Qt, QTest)
    probe.quiesce()
    return probe


def test_oracle_and_runtime_agree_on_strict_band_none(qapp, make_window):
    window = make_window(_OffAxisWindow)
    snapshot = _runtime_snapshot(window, [window.source, window.off_axis])
    dev = nav_probe.spatial_map_for(window)
    for direction in ("Right", "Left", "Up", "Down"):
        runtime_target = select_target(snapshot, window.source, direction.lower())
        oracle = nav_probe.expected_neighbor(dev, direction, source=window.source)
        assert (runtime_target.widget if runtime_target is not None else None) is (
            oracle.control if oracle is not None else None
        )
    assert select_target(snapshot, window.source, "right") is None
    assert nav_probe.expected_neighbor(dev, "Right", source=window.source) is None
    layout = LayoutMap(window, window)
    assert layout.nearest(window.source, "Right") is None

    window.source.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    move = _probe(qapp, window).press("Right", source=window.source)
    assert move["to"] is window.source
    assert move["expected"] is None
    assert move["wrong_neighbor"] is False


def test_click_origin_expectation_uses_point_source_through_select_target(
    qapp, make_window
):
    window = make_window(_PointWindow)
    snapshot = _runtime_snapshot(
        window, [window.wide, window.below_left, window.below_right]
    )
    point = (250, 60)
    containing = next(target for target in snapshot.targets if target.widget is window.wide)
    runtime_target = select_target(
        snapshot, NavPoint(point[0], point[1]), "down", exclude=(containing,)
    )
    assert runtime_target is not None
    assert runtime_target.widget is window.below_right

    dev = nav_probe.spatial_map_for(window)
    oracle = nav_probe.expected_neighbor(dev, "Down", point=point)
    assert oracle is not None
    assert oracle.control is window.below_right

    control_source = nav_probe.expected_neighbor(dev, "Down", source=window.wide)
    assert control_source is not None
    assert control_source.control is window.below_left

    with pytest.raises(TypeError):
        nav_probe.expected_neighbor(dev, "Down", point=point, anchor_control=True)

    layout = LayoutMap(window, window)
    assert layout.nearest(window.wide, "Down").object_name == "below_left"
    layout_map = layout.spatial_map()
    layout_expected = nav_probe.expected_neighbor(
        layout_map, "Down", source=layout.box(window.wide)
    )
    assert layout_expected is not None
    assert layout_expected.control is layout.box(window.below_left)


def test_reverse_axis_landing_is_not_suppressed_and_allowed_jumps_is_deleted(
    qapp, make_window
):
    window = make_window(_ReverseWindow)
    probe = _probe(qapp, window)
    nav = nav_probe.spatial_map_for(window)
    expected = nav_probe.expected_neighbor(nav, "Right", source=window.source)
    assert expected is not None
    assert expected.control is window.right
    violation = nav_probe.neighbor_violation(
        nav, expected, window.left, "Right", before=window.source, window=window
    )
    assert violation is not None
    assert violation["direction"] == "Right"
    assert violation["expected"].endswith("#right")
    assert violation["actual"].endswith("#left")

    window.source.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    scenario = NavScenario(probe)
    record = scenario.key("Right")
    assert record["after"].endswith("#left")
    kinds = [violation["kind"] for violation in record["violations"]]
    assert kinds == ["wrong-neighbor", "spatial-jump"]
    assert record["geometry"]["neighbor_correct"] is False
    assert scenario.report().invariants["neighbor-correct"] is False

    with pytest.raises(TypeError):
        NavScenario(probe, allowed_jumps=[("_Box#source", "Right", "_Box#left")])
    with pytest.raises(TypeError):
        NavMonkey(
            qapp, window, Qt, QTest, root=window,
            allowed_jumps=[("_Box#source", "Right", "_Box#left")],
        )
