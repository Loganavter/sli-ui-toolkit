"""Pending click-origin must survive non-gesture FocusIn (ActiveWindow/Popup)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QFocusEvent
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
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._keyboard_focus = False
        self._last_focus_reason = None


class _TitleLabel(QLabel):
    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)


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
    qapp.processEvents()


def _build_picker(host: QWidget):
    picker = QWidget(host)
    picker.setGeometry(0, 0, host.width(), host.height())
    picker.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
    picker.show()
    title = _TitleLabel("Session", picker)
    title.setGeometry(10, 10, 500, 30)
    title.show()
    wide = _Cell("W", picker)
    wide.setGeometry(10, 60, 500, 30)
    wide.show()
    left = _Cell("L", picker)
    left.setGeometry(150, 150, 100, 28)
    left.show()
    right = _Cell("R", picker)
    right.setGeometry(450, 150, 110, 28)
    right.show()
    return picker, title, wide, left, right


def _declare(host, wide, left, right):
    mgr = NavigationManager.get_instance()
    return mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[
                    [NavigationControl(wide)],
                    [NavigationControl(left), NavigationControl(right)],
                ],
            )
        ],
        kind="base",
    )


def _click_title(qapp, title: QLabel) -> None:
    QTest.mouseClick(
        title,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(title.width() - 3, title.height() // 2),
    )
    qapp.processEvents()


def _send_focus_in(widget: QWidget, reason: Qt.FocusReason) -> None:
    QApplication.sendEvent(widget, QFocusEvent(QEvent.Type.FocusIn, reason))


def _key(qapp, widget: QWidget, key: Qt.Key) -> None:
    QTest.keyClick(widget, key)
    qapp.processEvents()


@pytest.mark.parametrize(
    "reason",
    [
        Qt.FocusReason.ActiveWindowFocusReason,
        Qt.FocusReason.PopupFocusReason,
    ],
)
def test_non_gesture_focus_in_preserves_pending_click_origin(
    qapp, qtbot, reason
):
    host = QWidget()
    host.resize(580, 220)
    _show(host, qtbot, qapp)
    picker, title, wide, left, right = _build_picker(host)
    node = _declare(host, wide, left, right)

    wide.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is wide
    assert NavigationManager.get_instance().last_keyboard_focus() is wide

    _click_title(qapp, title)
    origin = NavigationManager.get_instance().click_origin()
    assert origin is not None and origin[1] is title
    assert origin[2] == node.layer_id
    assert NavigationManager.get_instance()._realign.realign_pending is True

    _send_focus_in(picker, reason)
    mgr = NavigationManager.get_instance()
    assert mgr._realign.realign_pending is True, (
        f"{reason.name} FocusIn must not supersede a pending click origin"
    )
    assert mgr.click_origin() is not None
    assert mgr.last_keyboard_focus() is None
    assert wide._keyboard_focus is False

    key_target = QApplication.focusWidget() or picker
    _key(qapp, key_target, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is wide, (
        f"first Down after {reason.name} FocusIn must use the preserved click "
        "point's free-cell neighbor (wide); a cleared click origin navigates "
        "from the wide control centre to left"
    )
    assert wide._keyboard_focus is True
    assert left._keyboard_focus is False
    assert mgr._realign.realign_pending is False


def test_gesture_focus_in_still_supersedes_pending_click_origin(qapp, qtbot):
    host = QWidget()
    host.resize(580, 220)
    _show(host, qtbot, qapp)
    picker, title, wide, left, right = _build_picker(host)
    _declare(host, wide, left, right)

    wide.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    _click_title(qapp, title)
    assert NavigationManager.get_instance()._realign.realign_pending is True

    _send_focus_in(wide, Qt.FocusReason.OtherFocusReason)
    mgr = NavigationManager.get_instance()
    assert mgr._realign.realign_pending is False
    assert mgr.last_keyboard_focus() is wide

    _key(qapp, wide, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is left, (
        "keyboard FocusIn must supersede the click point and navigate from the "
        "focused control's centre"
    )
    assert left._keyboard_focus is True
