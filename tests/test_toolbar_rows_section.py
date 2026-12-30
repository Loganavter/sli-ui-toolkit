"""Canonical rows-region navigation behaviour (former ToolbarRowsSection cases)."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QLineEdit,
    QTextEdit,
    QWidget,
)

from sli_ui_toolkit.managers import (
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)
from sli_ui_toolkit.widgets import CustomLineEdit


def _make_focusable(parent: QWidget, x: int, y: int, w: int = 30, h: int = 20) -> QWidget:
    widget = QWidget(parent)
    widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    widget.setGeometry(x, y, w, h)
    widget.show()
    return widget


def _make_row(parent: QWidget, y: int) -> QWidget:
    row = QWidget(parent)
    row.setGeometry(0, y, 400, 30)
    row.show()
    return row


def _declare(owner: QWidget, rows) -> NavigationManager:
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        owner,
        [NavigationRegion(layout="rows", rows=rows)],
        kind="base",
    )
    return mgr


@pytest.fixture
def window(qapp):
    w = QWidget()
    w.setGeometry(0, 0, 400, 200)
    w.show()
    QApplication.setActiveWindow(w)
    yield w
    w.close()
    w.deleteLater()
    QApplication.processEvents()


def test_click_realign_picks_row_closest_to_click_y(window):
    row0 = _make_row(window, y=0)
    row1 = _make_row(window, y=100)
    btn_row0 = _make_focusable(row0, x=10, y=5)
    btn_row1 = _make_focusable(row1, x=10, y=5)
    mgr = _declare(
        window,
        [
            [NavigationControl(btn_row0)],
            [NavigationControl(btn_row1)],
        ],
    )

    click_pos = btn_row1.mapToGlobal(QPoint(5, 5))
    mgr._realign.last_click_pos = click_pos
    mgr._realign.realign_pending = True
    assert mgr._realign.realign_to_last_click(mgr) is True
    assert QApplication.focusWidget() is btn_row1
    assert QApplication.focusWidget() is not btn_row0


def test_click_realign_picks_nearest_x_within_chosen_row(window):
    row0 = _make_row(window, y=0)
    left_btn = _make_focusable(row0, x=10, y=5)
    right_btn = _make_focusable(row0, x=300, y=5)
    mgr = _declare(
        window,
        [[NavigationControl(left_btn), NavigationControl(right_btn)]],
    )

    click_pos = right_btn.mapToGlobal(QPoint(5, 5))
    mgr._realign.last_click_pos = click_pos
    mgr._realign.realign_pending = True
    assert mgr._realign.realign_to_last_click(mgr) is True
    assert QApplication.focusWidget() is right_btn
    assert QApplication.focusWidget() is not left_btn


def test_realign_empty_surface_returns_false(window):
    empty = QWidget(window)
    empty.setGeometry(0, 0, 100, 100)
    empty.show()
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(empty, [], kind="base")
    mgr._realign.last_click_pos = empty.mapToGlobal(QPoint(5, 5))
    mgr._realign.realign_pending = True
    assert mgr._realign.realign_to_last_click(mgr) is False


def test_left_from_text_field_at_caret_start_exits_row(window):
    row0 = _make_row(window, y=0)
    left_btn = _make_focusable(row0, x=10, y=5)
    edit = CustomLineEdit(row0)
    edit.setGeometry(60, 5, 120, 20)
    edit.setText("abc")
    edit.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    edit.show()
    _declare(
        window,
        [[NavigationControl(left_btn), NavigationControl(edit)]],
    )

    edit.setFocus(Qt.FocusReason.OtherFocusReason)
    edit.setCursorPosition(0)
    QTest.keyClick(edit, Qt.Key.Key_Left)
    QApplication.processEvents()
    assert QApplication.focusWidget() is left_btn


def test_left_from_text_field_mid_caret_stays_and_moves_caret(window):
    row0 = _make_row(window, y=0)
    _make_focusable(row0, x=10, y=5)
    edit = CustomLineEdit(row0)
    edit.setGeometry(60, 5, 120, 20)
    edit.setText("abc")
    edit.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    edit.show()
    _declare(
        window,
        [[NavigationControl(edit)]],
    )

    edit.setFocus(Qt.FocusReason.OtherFocusReason)
    edit.setCursorPosition(2)
    QTest.keyClick(edit, Qt.Key.Key_Left)
    QApplication.processEvents()
    assert QApplication.focusWidget() is edit
    assert edit.cursorPosition() == 1


def test_a_row_that_is_itself_the_control_is_walked(window):
    row0 = _make_row(window, y=0)
    btn_row0 = _make_focusable(row0, x=10, y=5)
    leaf = QLineEdit(window)
    leaf.setGeometry(0, 40, 300, 24)
    leaf.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    leaf.show()
    row2 = _make_row(window, y=80)
    btn_row2 = _make_focusable(row2, x=10, y=5)
    _declare(
        window,
        [
            [NavigationControl(btn_row0)],
            [NavigationControl(leaf)],
            [NavigationControl(btn_row2)],
        ],
    )

    btn_row0.setFocus(Qt.FocusReason.OtherFocusReason)
    QTest.keyClick(btn_row0, Qt.Key.Key_Down)
    QApplication.processEvents()
    assert QApplication.focusWidget() is leaf
    QTest.keyClick(leaf, Qt.Key.Key_Down)
    QApplication.processEvents()
    assert QApplication.focusWidget() is btn_row2
    QTest.keyClick(btn_row2, Qt.Key.Key_Up)
    QApplication.processEvents()
    assert QApplication.focusWidget() is leaf


def test_an_empty_row_is_stepped_over_not_a_surface_exit(window):
    row0 = _make_row(window, y=0)
    btn_row0 = _make_focusable(row0, x=10, y=5)
    empty = _make_row(window, y=40)
    row2 = _make_row(window, y=80)
    btn_row2 = _make_focusable(row2, x=10, y=5)
    _declare(
        window,
        [
            [NavigationControl(btn_row0)],
            [],
            [NavigationControl(btn_row2)],
        ],
    )

    btn_row0.setFocus(Qt.FocusReason.OtherFocusReason)
    QTest.keyClick(btn_row0, Qt.Key.Key_Down)
    QApplication.processEvents()
    assert QApplication.focusWidget() is btn_row2
    QTest.keyClick(btn_row2, Qt.Key.Key_Up)
    QApplication.processEvents()
    assert QApplication.focusWidget() is btn_row0


def test_a_read_only_document_does_not_swallow_up_and_down(window):
    row0 = _make_row(window, y=0)
    btn_row0 = _make_focusable(row0, x=10, y=5)
    console = QTextEdit(window)
    console.setReadOnly(True)
    console.setGeometry(0, 40, 300, 60)
    console.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    console.show()
    row2 = _make_row(window, y=120)
    btn_row2 = _make_focusable(row2, x=10, y=5)
    _declare(
        window,
        [
            [NavigationControl(btn_row0)],
            [NavigationControl(console)],
            [NavigationControl(btn_row2)],
        ],
    )

    console.setFocus(Qt.FocusReason.OtherFocusReason)
    QTest.keyClick(console, Qt.Key.Key_Down)
    QApplication.processEvents()
    assert QApplication.focusWidget() is btn_row2, "Down stayed in the read-only document"
    QTest.keyClick(btn_row2, Qt.Key.Key_Up)
    QApplication.processEvents()
    assert QApplication.focusWidget() is console
