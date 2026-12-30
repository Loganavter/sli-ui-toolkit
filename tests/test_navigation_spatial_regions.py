"""Spatial cross-region edge routing and base-layer Escape action contract."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

import pytest

from sli_ui_toolkit.managers import (
    ControlCapability,
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)
from sli_ui_toolkit.ui.managers import navigation_model


class _Cell(QWidget):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.key_presses: list[int] = []
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        self.key_presses.append(int(event.key()))
        event.ignore()


class _EditCell(_Cell):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(label, parent)
        self.events: list[object] = []

    def beginEdit(self) -> None:  # noqa: N802
        self.events.append("begin")

    def revertEdit(self) -> None:  # noqa: N802
        self.events.append("revert")


def _show_host(qapp, qtbot, width: int = 640, height: int = 520) -> QWidget:
    host = QWidget()
    host.resize(width, height)
    qtbot.addWidget(host)
    host.show()
    QApplication.setActiveWindow(host)
    qapp.processEvents()
    return host


def _cell(
    host: QWidget, label: str, x: int, y: int, *, show: bool = True, cls=_Cell
) -> _Cell:
    widget = cls(label, host)
    widget.setGeometry(x, y, 80, 28)
    if show:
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
    qapp.processEvents()


@pytest.fixture(autouse=True)
def _isolate_spatial_nav(qapp, navigation_manager_reset):
    mgr = navigation_manager_reset
    while mgr.pop_layer():
        pass
    yield mgr
    while mgr.pop_layer():
        pass
    mgr._control_edit_states.clear()
    qapp.processEvents()


def test_cross_region_edges_pick_nearest_rail_mini_and_content_row_by_y(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    rail0 = _cell(host, "rail0", 10, 10)
    rail1 = _cell(host, "rail1", 10, 180)
    rail2 = _cell(host, "rail2", 10, 400)
    content_r0 = [_cell(host, "r0a", 140, 10), _cell(host, "r0b", 250, 10)]
    content_r1 = [_cell(host, "r1a", 140, 180), _cell(host, "r1b", 250, 180)]
    content_r2 = [_cell(host, "r2a", 140, 400), _cell(host, "r2b", 250, 400)]
    rail = NavigationRegion(
        layout="side-column",
        id="rail",
        rows=[[NavigationControl(rail0)], [NavigationControl(rail1)], [NavigationControl(rail2)]],
        edges={"right": "content", "left": "yield"},
    )
    content = NavigationRegion(
        layout="rows",
        id="content",
        rows=[
            [NavigationControl(c) for c in row]
            for row in (content_r0, content_r1, content_r2)
        ],
        edges={"left": "rail"},
    )
    NavigationManager.get_instance().declare_surface(host, [rail, content])

    _focus(qapp, rail1)
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is content_r1[0]

    _focus(qapp, content_r2[1])
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is content_r2[0]
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is rail2

    _focus(qapp, rail0)
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is content_r0[0]

    assert all(
        not w.key_presses
        for w in (rail0, rail1, rail2, *content_r0, *content_r1, *content_r2)
    )


def test_two_column_target_nearest_by_y_then_x_with_direction_preference(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    left0 = _cell(host, "left0", 10, 10)
    left1 = _cell(host, "left1", 10, 210)
    left2 = _cell(host, "left2", 10, 430)
    grid_r0 = [_cell(host, "g0a", 150, 20), _cell(host, "g0b", 260, 20)]
    grid_r1 = [_cell(host, "g1a", 150, 190), _cell(host, "g1b", 260, 190)]
    grid_r2 = [_cell(host, "g2a", 150, 440), _cell(host, "g2b", 260, 440)]
    rail = NavigationRegion(
        layout="side-column",
        id="rail",
        rows=[[NavigationControl(c)] for c in (left0, left1, left2)],
        edges={"right": "grid"},
    )
    grid = NavigationRegion(
        layout="rows",
        id="grid",
        rows=[[NavigationControl(c) for c in row] for row in (grid_r0, grid_r1, grid_r2)],
        edges={"left": "rail"},
    )
    NavigationManager.get_instance().declare_surface(host, [rail, grid])

    _focus(qapp, left1)
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is grid_r1[0]

    _focus(qapp, grid_r2[1])
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is grid_r2[0]
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is left2

    _focus(qapp, grid_r0[0])
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is left0


def test_up_down_region_target_prefers_direction_and_minimizes_horizontal_delta(
    qapp, qtbot
):
    host = _show_host(qapp, qtbot)
    top_a = _cell(host, "top_a", 30, 10)
    top_b = _cell(host, "top_b", 300, 10)
    bottom_a = _cell(host, "bottom_a", 40, 400)
    bottom_b = _cell(host, "bottom_b", 290, 400)
    upper = NavigationRegion(
        layout="rows",
        id="upper",
        rows=[[NavigationControl(top_a), NavigationControl(top_b)]],
        edges={"down": "lower"},
    )
    lower = NavigationRegion(
        layout="rows",
        id="lower",
        rows=[[NavigationControl(bottom_a), NavigationControl(bottom_b)]],
        edges={"up": "upper"},
    )
    NavigationManager.get_instance().declare_surface(host, [upper, lower])

    _focus(qapp, top_b)
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is bottom_b

    _focus(qapp, bottom_a)
    _press(qapp, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is top_a

    assert all(not w.key_presses for w in (top_a, top_b, bottom_a, bottom_b))


def test_callable_target_rows_recomputed_per_keypress(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    rail0 = _cell(host, "rail0", 10, 10)
    rail1 = _cell(host, "rail1", 10, 260)
    card_a = _cell(host, "card_a", 150, 20)
    card_b = _cell(host, "card_b", 150, 270)
    card_c = _cell(host, "card_c", 150, 440)
    visible_cards = [card_a, card_b]

    rail = NavigationRegion(
        layout="side-column",
        id="rail",
        rows=[[NavigationControl(rail0)], [NavigationControl(rail1)]],
        edges={"right": "cards"},
    )
    cards = NavigationRegion(
        layout="rows",
        id="cards",
        rows=lambda: [[NavigationControl(card)] for card in visible_cards],
        edges={"left": "rail"},
    )
    NavigationManager.get_instance().declare_surface(host, [rail, cards])

    _focus(qapp, rail0)
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is card_a

    _focus(qapp, rail1)
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is card_b

    visible_cards[:] = [card_c]
    _focus(qapp, rail1)
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is card_c

    visible_cards[:] = [card_b]
    _focus(qapp, rail0)
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is card_b

    _focus(qapp, card_b)
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is rail1


def test_callable_source_rows_recomputed_for_dynamic_rail_minis(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    mini_a = _cell(host, "mini_a", 10, 30)
    mini_b = _cell(host, "mini_b", 10, 300)
    row0 = _cell(host, "row0", 180, 30)
    row1 = _cell(host, "row1", 180, 300)
    visible_minis = [mini_a]

    rail = NavigationRegion(
        layout="side-column",
        id="rail",
        rows=lambda: [[NavigationControl(mini)] for mini in visible_minis],
        edges={"right": "content"},
    )
    content = NavigationRegion(
        layout="rows",
        id="content",
        rows=[[NavigationControl(row0)], [NavigationControl(row1)]],
        edges={"left": "rail"},
    )
    NavigationManager.get_instance().declare_surface(host, [rail, content])

    _focus(qapp, row0)
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is mini_a

    visible_minis[:] = [mini_b]
    _focus(qapp, row1)
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is mini_b


def test_hidden_target_controls_skipped_and_no_geometry_falls_back_to_first(qapp, qtbot, monkeypatch):
    host = _show_host(qapp, qtbot)
    source = _cell(host, "source", 10, 200)
    hidden = _cell(host, "hidden", 150, 200, show=False)
    near = _cell(host, "near", 150, 220)
    far = _cell(host, "far", 150, 10)
    region_a = NavigationRegion(
        layout="rows",
        id="source",
        rows=[[NavigationControl(source)]],
        edges={"right": "target"},
    )
    region_b = NavigationRegion(
        layout="rows",
        id="target",
        rows=[[NavigationControl(hidden)], [NavigationControl(far)], [NavigationControl(near)]],
    )
    NavigationManager.get_instance().declare_surface(host, [region_a, region_b])

    _focus(qapp, source)
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is near

    monkeypatch.setattr(navigation_model, "_widget_center", lambda widget: None)
    _focus(qapp, source)
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is far


def test_base_on_escape_handler_consumes_or_yields(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    consumed = _cell(host, "consumed", 10, 10)
    yielded = _cell(host, "yielded", 10, 60)
    events: list[str] = []
    node = NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[
                    [NavigationControl(consumed, on_escape=lambda: events.append("esc") or True)],
                    [NavigationControl(yielded, on_escape=lambda: events.append("no") or False)],
                ],
            )
        ],
    )
    assert node.kind == "base"

    _focus(qapp, consumed)
    _press(qapp, Qt.Key.Key_Escape)
    assert events == ["esc"]
    assert consumed.key_presses == []
    assert QApplication.focusWidget() is consumed

    _focus(qapp, yielded)
    _press(qapp, Qt.Key.Key_Escape)
    assert events[0] == "esc" and "no" in events
    assert yielded.key_presses == [int(Qt.Key.Key_Escape)]


def test_escape_precedence_value_edit_and_transient_pop_over_on_escape(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    base = _cell(host, "base", 10, 10)
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(host, [NavigationRegion(rows=[[NavigationControl(base)]])])

    value = _cell(host, "value", 10, 10, cls=_EditCell)
    events: list[str] = []
    value_control = NavigationControl(
        value,
        capabilities={ControlCapability.VALUE_EDIT},
        on_escape=lambda: events.append("handler") or True,
    )
    popup = QWidget(host)
    popup.setGeometry(160, 10, 200, 90)
    popup.show()
    qapp.processEvents()
    mgr.push_layer(popup, kind="popup", regions=[NavigationRegion(rows=[[value_control]])])
    assert QApplication.focusWidget() is value

    _press(qapp, Qt.Key.Key_Return)
    assert value.events == ["begin"]
    _press(qapp, Qt.Key.Key_Escape)
    assert value.events == ["begin", "revert"]
    assert events == []
    assert mgr.top_layer is not None and mgr.top_layer.owner is popup

    _press(qapp, Qt.Key.Key_Escape)
    assert events == []
    assert mgr.top_layer is not None
    assert mgr.top_layer.kind == "base"
    assert QApplication.focusWidget() is base
