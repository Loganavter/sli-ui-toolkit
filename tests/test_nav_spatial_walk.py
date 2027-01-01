"""Canonical arrow walk and region edges through the window-local spatial map."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.managers import (
    ControlCapability,
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)
from sli_ui_toolkit.ui.managers.navigation_model import build_nav_snapshot
from sli_ui_toolkit.ui.managers.spatial_map import select_target


class _Cell(QWidget):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.key_presses: list[int] = []
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        self.key_presses.append(int(event.key()))
        event.ignore()


class _CaretCell(_Cell):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(label, parent)
        self.caret_keys: list[int] = []

    def caret_command(self, key: int) -> bool:
        self.caret_keys.append(int(key))
        return int(key) == int(Qt.Key.Key_Left)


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
def _isolate_nav(qapp, navigation_manager_reset):
    mgr = navigation_manager_reset
    yield mgr
    while mgr.pop_layer():
        pass
    mgr.cancel_click_realign()
    qapp.processEvents()


def _show(host: QWidget, qtbot, qapp) -> None:
    qtbot.addWidget(host)
    host.show()
    try:
        qtbot.waitExposed(host)
    except Exception:
        pass
    QApplication.setActiveWindow(host)
    for _ in range(5):
        qapp.processEvents()


def _cell(
    host: QWidget,
    label: str,
    x: int,
    y: int,
    w: int = 80,
    h: int = 28,
    *,
    cls: type[_Cell] = _Cell,
) -> _Cell:
    widget = cls(label, host)
    widget.setGeometry(x, y, w, h)
    widget.show()
    return widget


def _focus(qapp, widget: QWidget) -> None:
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is widget


def _key(qapp, key: Qt.Key) -> None:
    focused = QApplication.focusWidget()
    assert focused is not None
    QTest.keyClick(focused, key)
    for _ in range(3):
        qapp.processEvents()


def test_vertical_and_horizontal_rows_across_gaps_follow_rect_edges(qapp, qtbot):
    host = QWidget()
    host.resize(700, 420)
    top_a = _cell(host, "top_a", 30, 20)
    bottom_a = _cell(host, "bottom_a", 30, 260)
    left_gap = _cell(host, "left_gap", 420, 320)
    right_gap = _cell(host, "right_gap", 650, 320, 40, 28)
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[
                    [NavigationControl(top_a)],
                    [NavigationControl(bottom_a)],
                ],
            ),
            NavigationRegion(
                layout="rows",
                id="columns",
                rows=[[NavigationControl(left_gap), NavigationControl(right_gap)]],
            ),
        ],
        kind="base",
    )

    _focus(qapp, top_a)
    _key(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is bottom_a
    _key(qapp, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is top_a

    _focus(qapp, left_gap)
    _key(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is right_gap
    _key(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is left_gap


def test_wide_control_left_and_right_neighbors_use_rect_edges(qapp, qtbot):
    host = QWidget()
    host.resize(620, 180)
    left = _cell(host, "left", 20, 80)
    wide = _cell(host, "wide", 140, 80, 340, 36)
    right = _cell(host, "right", 520, 80)
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="row",
                rows=[[NavigationControl(left), NavigationControl(wide), NavigationControl(right)]],
            )
        ],
        kind="base",
    )

    _focus(qapp, wide)
    _key(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is right
    _focus(qapp, wide)
    _key(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is left


def test_walk_gap_primary_prefers_near_row_over_far_wide_overlap(qapp, qtbot):
    host = QWidget()
    host.resize(700, 420)
    source = _cell(host, "source", 400, 100, 80, 28)
    wide_overlap = _cell(host, "wide_overlap", 20, 240, 600, 28)
    narrow_nearer_center = _cell(host, "narrow_nearer_center", 440, 140, 40, 28)
    _show(host, qtbot, qapp)
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[
                    [NavigationControl(source)],
                    [
                        NavigationControl(wide_overlap),
                        NavigationControl(narrow_nearer_center),
                    ],
                ],
            )
        ],
        kind="base",
    )

    _focus(qapp, source)
    _key(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is narrow_nearer_center, (
        "Down must prefer the nearer directional gap over the far wide row "
        "whose perpendicular interval overlaps"
    )

    snapshot = build_nav_snapshot(mgr.top_layer, host)
    source_target = snapshot.target_for(source)
    assert source_target is not None
    selected = select_target(
        snapshot, source_target, "down", exclude=(source_target,)
    )
    assert selected is not None and selected.widget is narrow_nearer_center


def test_region_id_edge_jump_uses_gap_primary_rect_query(qapp, qtbot):
    host = QWidget()
    host.resize(900, 420)
    source = _cell(host, "source", 420, 100, 80, 28)
    wide_overlap = _cell(host, "wide_overlap", 20, 300, 600, 28)
    narrow_nearer_center = _cell(host, "narrow_nearer_center", 460, 140, 40, 28)
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="source",
                rows=[[NavigationControl(source)]],
                edges={"down": "target"},
            ),
            NavigationRegion(
                layout="rows",
                id="target",
                rows=[
                    [NavigationControl(wide_overlap)],
                    [NavigationControl(narrow_nearer_center)],
                ],
            ),
        ],
        kind="base",
    )

    _focus(qapp, source)
    _key(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is narrow_nearer_center, (
        "a region-id edge jump must query the target region map from the source "
        "rect with gap-primary ordering, not rank target centres by axis distance"
    )


def test_edge_wrap_selects_extreme_row_by_rect_overlap_not_center(qapp, qtbot):
    host = QWidget()
    host.resize(620, 360)
    wide_top = _cell(host, "wide_top", 100, 20, 350, 28)
    narrow_top = _cell(host, "narrow_top", 470, 20, 40, 28)
    bottom = _cell(host, "bottom", 400, 240, 30, 28)
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[
                    [NavigationControl(wide_top), NavigationControl(narrow_top)],
                    [NavigationControl(bottom)],
                ],
                edges={"down": "wrap", "right": "wrap"},
            )
        ],
        kind="base",
    )

    _focus(qapp, bottom)
    _key(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is wide_top, (
        "wrap to the first row must align by rect overlap, not by nearest "
        "declared control centre"
    )

    _focus(qapp, narrow_top)
    _key(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is wide_top, "right wrap stays in the row"


def test_edge_consume_keeps_focus_without_native_delivery(qapp, qtbot):
    host = QWidget()
    host.resize(420, 200)
    a = _cell(host, "a", 20, 40)
    b = _cell(host, "b", 140, 40)
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="row",
                rows=[[NavigationControl(a), NavigationControl(b)]],
                edges={"right": "consume"},
            )
        ],
        kind="base",
    )

    _focus(qapp, b)
    _key(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is b
    assert b.key_presses == []


def test_edge_yield_hands_key_to_focused_widget(qapp, qtbot):
    host = QWidget()
    host.resize(420, 220)
    a = _cell(host, "a", 20, 40)
    below = _cell(host, "below", 20, 140)
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[[NavigationControl(a)], [NavigationControl(below)]],
                edges={"up": "yield"},
            )
        ],
        kind="base",
    )

    _focus(qapp, a)
    _key(qapp, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is a
    assert a.key_presses == [int(Qt.Key.Key_Up)]


def test_capabilities_stay_ahead_of_spatial_walk(qapp, qtbot):
    host = QWidget()
    host.resize(700, 260)
    caret = _cell(host, "caret", 20, 40, cls=_CaretCell)
    right_neighbor = _cell(host, "right_neighbor", 160, 40)
    value = _cell(host, "value", 20, 140, 240, cls=_ValueCell)
    idle = _cell(host, "idle", 320, 40)
    idle_below = _cell(host, "idle_below", 320, 140)
    idle_events: list[int] = []
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[
                    [
                        NavigationControl(
                            caret, capabilities={ControlCapability.TEXT_CARET}
                        ),
                        NavigationControl(right_neighbor),
                        NavigationControl(
                            idle,
                            capabilities={ControlCapability.DECLARED_KEYS},
                            idle_keys={Qt.Key.Key_Left},
                            on_idle_key=lambda key: idle_events.append(int(key)),
                        ),
                    ],
                    [
                        NavigationControl(
                            value, capabilities={ControlCapability.VALUE_EDIT}
                        ),
                        NavigationControl(idle_below),
                    ],
                ],
            )
        ],
        kind="base",
    )

    _focus(qapp, caret)
    _key(qapp, Qt.Key.Key_Left)
    assert caret.caret_keys == [int(Qt.Key.Key_Left)]
    assert QApplication.focusWidget() is caret
    _key(qapp, Qt.Key.Key_Right)
    assert caret.caret_keys[-1] == int(Qt.Key.Key_Right)
    assert QApplication.focusWidget() is right_neighbor

    _focus(qapp, value)
    _key(qapp, Qt.Key.Key_Return)
    assert value.events[-1] == "begin"
    _key(qapp, Qt.Key.Key_Down)
    assert value.events[-1] == ("adjust", "down")
    assert QApplication.focusWidget() is value
    _key(qapp, Qt.Key.Key_Return)
    assert value.events[-1] == "commit"
    _key(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is idle_below

    _focus(qapp, idle)
    _key(qapp, Qt.Key.Key_Left)
    assert idle_events == [int(Qt.Key.Key_Left)]
    assert QApplication.focusWidget() is idle
    _key(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is idle_below


def test_window_local_geometry_with_non_zero_window_origin(qapp, qtbot):
    from sli_ui_toolkit.ui.managers.navigation_model import build_nav_snapshot

    host = QWidget()
    host.resize(420, 240)
    host.move(640, 480)
    top = _cell(host, "top", 40, 30)
    bottom = _cell(host, "bottom", 40, 150)
    _show(host, qtbot, qapp)
    assert host.mapToGlobal(QPoint(0, 0)).x() > 0
    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[[NavigationControl(top)], [NavigationControl(bottom)]],
            )
        ],
        kind="base",
    )

    snapshot = build_nav_snapshot(node, host)
    rects = {target.label: target.rect for target in snapshot.targets}
    assert rects["top"] == (40.0, 30.0, 80.0, 28.0)
    assert rects["bottom"] == (40.0, 150.0, 80.0, 28.0)

    _focus(qapp, top)
    _key(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is bottom
    _key(qapp, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is top
