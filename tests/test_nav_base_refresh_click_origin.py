"""Pending click origin survives a same-owner base-surface refresh replacement."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from sli_ui_toolkit.managers import (
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)


class _Cell(QWidget):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self._keyboard_focus = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)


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
    qapp.processEvents()


def _cell(host: QWidget, label: str, x: int, y: int, w: int = 100, h: int = 28) -> _Cell:
    widget = _Cell(label, host)
    widget.setGeometry(x, y, w, h)
    widget.show()
    return widget


def _click(widget: QWidget, qapp, local: QPoint | None = None) -> None:
    QTest.mouseClick(
        widget,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        local if local is not None else widget.rect().center(),
    )
    qapp.processEvents()


def _key(qapp, widget: QWidget, key: Qt.Key) -> None:
    QTest.keyClick(widget, key)
    qapp.processEvents()


def _base_regions(*rows: list[QWidget]) -> list[NavigationRegion]:
    return [
        NavigationRegion(
            layout="rows",
            id="main",
            rows=[[NavigationControl(widget) for widget in row] for row in rows],
        )
    ]


def test_base_refresh_replacement_preserves_pending_click_origin(qapp, qtbot):
    host = QWidget()
    host.resize(560, 300)
    _show(host, qtbot, qapp)
    wide = _cell(host, "wide", 10, 20, 500, 30)
    left_target = _cell(host, "left", 140, 120, 100, 28)
    right_target = _cell(host, "right", 430, 120, 110, 28)
    blank = QLabel("canvas", host)
    blank.setGeometry(20, 200, 510, 60)
    blank.show()
    qapp.processEvents()

    mgr = NavigationManager.get_instance()
    old_node = mgr.declare_surface(
        host,
        _base_regions([wide], [left_target, right_target]),
        kind="base",
    )
    wide.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is wide

    _click(blank, qapp, QPoint(blank.width() - 10, blank.height() // 2))
    assert mgr._realign.realign_pending is True
    assert mgr.click_origin() is not None
    assert mgr._realign.last_click_layer is old_node
    assert mgr._realign.last_click_layer_id == old_node.layer_id
    click_pos = QPoint(mgr._realign.last_click_pos)
    # Right edge of the blank canvas aligns with the right column, not the
    # centre of the previously focused wide control (which would pick left).
    assert click_pos.x() > right_target.geometry().center().x()

    added = _cell(host, "added", 10, 240, 100, 26)
    new_node = mgr.declare_surface(
        host,
        _base_regions([wide, added], [left_target, right_target]),
        kind="base",
    )
    assert new_node is not old_node
    assert mgr._realign.realign_pending is True
    assert mgr._realign.last_click_layer is new_node
    assert mgr._realign.last_click_layer_id == new_node.layer_id
    assert mgr._realign.last_click_transient is False
    assert mgr._realign.last_click_pos == click_pos
    assert mgr._realign._click_state_pos == click_pos
    assert mgr.click_origin() is not None

    _key(qapp, wide, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is right_target
    assert right_target._keyboard_focus is True
    assert left_target._keyboard_focus is False
    assert mgr._realign.realign_pending is False


def test_transient_pop_still_cancels_pending_click_origin(qapp, qtbot):
    host = QWidget()
    host.resize(360, 200)
    _show(host, qtbot, qapp)
    a = _cell(host, "a", 10, 10, 80, 28)
    b = _cell(host, "b", 140, 10, 80, 28)
    popup = QWidget(host)
    popup.setGeometry(20, 60, 260, 100)
    popup.show()
    label = QLabel("popup label", popup)
    label.setGeometry(10, 10, 200, 24)
    label.show()
    p1 = _cell(popup, "p1", 10, 50, 80, 28)
    qapp.processEvents()

    mgr = NavigationManager.get_instance()
    mgr.declare_surface(host, _base_regions([a, b]), kind="base")
    popup_node = mgr.push_layer(
        popup,
        kind="popup",
        regions=_base_regions([p1]),
        on_close=popup.hide,
    )
    _click(label, qapp, QPoint(30, 12))
    assert mgr._realign.realign_pending is True
    assert mgr._realign.last_click_layer is popup_node

    assert mgr.pop_layer(popup_node) is True
    assert mgr._realign.realign_pending is False
    assert mgr.click_origin() is None


def test_dead_clicked_widget_base_refresh_still_cancels(qapp, qtbot):
    host = QWidget()
    host.resize(360, 200)
    _show(host, qtbot, qapp)
    a = _cell(host, "a", 10, 10, 80, 28)
    b = _cell(host, "b", 140, 10, 80, 28)
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(host, _base_regions([a, b]), kind="base")

    _click(a, qapp)
    assert mgr._realign.realign_pending is True

    import shiboken6

    shiboken6.delete(a)
    qapp.processEvents()
    mgr.declare_surface(host, _base_regions([b]), kind="base")
    assert mgr._realign.realign_pending is False
    assert mgr.click_origin() is None


def test_pop_base_layer_still_cancels_pending_click_origin(qapp, qtbot):
    host = QWidget()
    host.resize(360, 200)
    _show(host, qtbot, qapp)
    a = _cell(host, "a", 10, 10, 80, 28)
    b = _cell(host, "b", 140, 10, 80, 28)
    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(host, _base_regions([a, b]), kind="base")

    _click(a, qapp)
    assert mgr._realign.realign_pending is True

    assert mgr.pop_layer(node) is True
    assert mgr._realign.realign_pending is False
    assert mgr.click_origin() is None
