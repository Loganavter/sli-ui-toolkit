"""One arrow press after a mouse click must re-anchor AND navigate.

A click kills the visible focus ring (``NavigationManager``'s
``MouseButtonPress`` handling), so the next arrow press re-anchors the ring
onto the canonical control nearest the click point before stepping. That
press used to be consumed as "reveal-only": it revealed the ring and did
nothing else, so moving one step after any click took two presses. These
cases pin the canonical surface behaviour.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from sli_ui_toolkit.managers import (
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)
from sli_ui_toolkit.widgets import Button


def _build(qapp):
    """A shown window with a vertical row of three buttons; returns host, row."""
    host = QWidget()
    host.resize(240, 300)
    layout = QVBoxLayout(host)
    buttons = [Button(text=f"b{i}", size=(80, 30)) for i in range(3)]
    for b in buttons:
        layout.addWidget(b)
    host.show()
    QApplication.setActiveWindow(host)
    qapp.processEvents()
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(button)] for button in buttons],
            )
        ],
        kind="base",
    )
    return host, buttons


def _click(manager, host, widget) -> None:
    """Drive a MouseButtonPress through the manager, as a real click would."""
    centre = widget.mapToGlobal(widget.rect().center())
    event = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPoint(centre.x(), centre.y()),
        QPoint(centre.x(), centre.y()),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    manager.eventFilter(host, event)
    assert manager._realign.realign_pending is True, "click did not arm a realign"


def _arrow(manager, widget, key) -> bool:
    event = QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier)
    return manager.eventFilter(widget, event)


def test_one_press_after_click_navigates(qapp):
    """The classic case: click a button, press Down once -> next button."""
    host, buttons = _build(qapp)
    nav_manager = NavigationManager.get_instance()
    try:
        assert buttons[0].setFocus(Qt.FocusReason.OtherFocusReason) is None
        qapp.processEvents()
        assert QApplication.focusWidget() is buttons[0]

        _click(nav_manager, host, buttons[0])

        assert _arrow(nav_manager, buttons[0], Qt.Key.Key_Down) is True
        assert QApplication.focusWidget() is buttons[1], (
            "one arrow press after a click did not move focus (reveal-only regression)"
        )
        assert nav_manager.last_input_was_keyboard() is True
        assert getattr(buttons[1], "_keyboard_focus", False) is True
    finally:
        host.deleteLater()


def test_click_then_idle_arrow_on_a_timeline_seeks_without_lighting_the_ring(qapp):
    """An arrow seek on the RVE preview timeline must not light the focus ring.

    A scrubber that declares canonical ``DECLARED_KEYS`` keeps pointer focus
    after a click; the first Left/Right is its own seek command, not a
    navigation reveal, so click-realign hands the key to it without forcing
    ``_keyboard_focus`` on.
    """
    from PySide6.QtTest import QTest
    from sli_ui_toolkit.widgets import TimelineWidget

    timeline = TimelineWidget()
    timeline._total_frames = 50
    timeline._current_index = 5
    host = QWidget()
    host.resize(520, 180)
    layout = QVBoxLayout(host)
    layout.addWidget(timeline)
    host.show()
    QApplication.setActiveWindow(host)
    qapp.processEvents()

    nav_manager = NavigationManager.get_instance()
    try:
        QTest.mouseClick(
            timeline,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            timeline.rect().center(),
        )
        qapp.processEvents()
        assert QApplication.focusWidget() is timeline
        timeline._keyboard_focus = False
        before = timeline._current_index
        nav_manager._realign.last_click_pos = timeline.mapToGlobal(
            timeline.rect().center()
        )
        nav_manager._realign.realign_pending = True

        QTest.keyClick(timeline, Qt.Key.Key_Right)
        qapp.processEvents()
        assert timeline._current_index == before + 1, (
            "the click-realign stole the timeline's own Right seek"
        )
        assert QApplication.focusWidget() is timeline
        assert getattr(timeline, "_keyboard_focus", False) is False, (
            "the first arrow seek after a click lit the keyboard focus ring on the scrubber"
        )
    finally:
        host.deleteLater()


def test_one_press_after_click_into_non_item_area(qapp):
    """Click in dead space, one press -> focus lands on a real item."""
    host, buttons = _build(qapp)
    gap = QWidget(host)
    gap.setFixedHeight(20)
    host.layout().insertWidget(1, gap)
    qapp.processEvents()

    nav_manager = NavigationManager.get_instance()
    try:
        assert buttons[0].setFocus(Qt.FocusReason.OtherFocusReason) is None
        qapp.processEvents()

        _click(nav_manager, host, gap)
        before = QApplication.focusWidget()

        assert _arrow(nav_manager, before or buttons[0], Qt.Key.Key_Down) is True
        assert QApplication.focusWidget() in buttons, (
            "one press after a click in dead space left focus off the items"
        )
    finally:
        host.deleteLater()


def test_coordinator_cancel_clears_pending_state():
    from sli_ui_toolkit.ui.managers.realign import ClickRealignCoordinator

    coordinator = ClickRealignCoordinator()
    coordinator.last_click_pos = QPoint(12, 34)
    coordinator.realign_pending = True
    coordinator.cancel()
    assert coordinator.realign_pending is False
    assert coordinator.last_click_pos is None
    coordinator.cancel()
    assert coordinator.realign_pending is False
    assert coordinator.last_click_pos is None


def test_manager_cancel_click_realign_is_public_and_blocks_realign(qapp):
    host, buttons = _build(qapp)
    nav_manager = NavigationManager.get_instance()
    assert callable(getattr(NavigationManager, "cancel_click_realign", None))
    assert not hasattr(NavigationManager, "_cancel_click_realign")
    try:
        assert buttons[0].setFocus(Qt.FocusReason.OtherFocusReason) is None
        qapp.processEvents()

        _click(nav_manager, host, buttons[2])
        assert nav_manager._realign.realign_pending is True
        assert isinstance(nav_manager._realign.last_click_pos, QPoint)

        nav_manager.cancel_click_realign()
        assert nav_manager._realign.realign_pending is False
        assert nav_manager._realign.last_click_pos is None

        assert _arrow(nav_manager, buttons[0], Qt.Key.Key_Down) is True
        assert QApplication.focusWidget() is buttons[1]
    finally:
        host.deleteLater()
