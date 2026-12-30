"""One arrow press after a mouse click must re-anchor AND navigate.

A click kills the visible focus ring (``NavigationManager``'s
``MouseButtonPress`` handling), so the next arrow press re-anchors the ring
onto the widget nearest the click point before stepping. That press used to be
consumed as "reveal-only": it revealed the ring and did nothing else, so moving
one step after any click took two presses — and when the realign target was a
section's own container (the gallery's empty-zone click anchors on the scroll
area) the revealed ring was not even on a navigable item, so the first press
looked completely dead.

``ClickRealignCoordinator``'s docstring has always described the intended
behaviour: the press "re-anchors the ring ... then lets that same key press
navigate from there". These cases pin that.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
from sli_ui_toolkit.widgets import Button


class _ButtonRowSection:
    """Minimal section: owns a row of buttons, steps focus by index."""

    def __init__(self, buttons: list[Button]) -> None:
        self._buttons = buttons

    def owns(self, widget) -> bool:
        return widget in self._buttons

    def navigate(self, key, widget) -> bool:
        if widget not in self._buttons:
            return False
        i = self._buttons.index(widget)
        if key == Qt.Key.Key_Down:
            target = i + 1
        elif key == Qt.Key.Key_Up:
            target = i - 1
        else:
            return False
        if not 0 <= target < len(self._buttons):
            return False
        self._buttons[target].setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    def focus_first(self, ref_x=None, *, reason) -> bool:
        self._buttons[0].setFocus(reason)
        return True

    def focus_last(self, ref_x=None, *, reason) -> bool:
        self._buttons[-1].setFocus(reason)
        return True

    @property
    def extra_keys(self):
        return frozenset()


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
    nav_manager.register(host, _ButtonRowSection(buttons))
    try:
        assert buttons[0].setFocus(Qt.FocusReason.OtherFocusReason) is None
        qapp.processEvents()
        assert QApplication.focusWidget() is buttons[0]

        _click(nav_manager, host, buttons[0])

        assert _arrow(nav_manager, buttons[0], Qt.Key.Key_Down) is True
        assert QApplication.focusWidget() is buttons[1], (
            "one arrow press after a click did not move focus (reveal-only regression)"
        )

        # The ring is revealed by that same press, not a wasted second one.
        assert nav_manager.last_input_was_keyboard() is True
        assert getattr(buttons[1], "_keyboard_focus", False) is True
    finally:
        nav_manager.unregister(host)
        host.deleteLater()


def test_click_then_idle_arrow_on_a_timeline_seeks_without_litting_the_ring(qapp):
    """An arrow seek on the RVE preview timeline must not light the focus ring (measured 2026-12-19).

    A scrubber that owns its idle arrows (``accepts_idle_arrows() -> True``) keeps pointer focus after a click;
    the first Left/Right is its own seek command, not a navigation reveal, so the click-realign must hand the key
    to it without forcing ``_keyboard_focus`` on.
    """
    from PySide6.QtTest import QTest
    from sli_ui_toolkit.ui.managers.navigation_sections import ToolbarRowsSection
    from sli_ui_toolkit.widgets import Slider

    class _Timeline(Slider):
        def __init__(self):
            super().__init__(Qt.Orientation.Horizontal)
            self.hits: list[int] = []

        def accepts_idle_arrows(self) -> bool:
            return True

        def keyPressEvent(self, event):
            if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right) and not self.is_editing():
                self.hits.append(event.key())
                event.accept()
                return
            super().keyPressEvent(event)

    host = QWidget()
    host.resize(520, 180)
    row = QWidget(host)
    row.setGeometry(0, 0, 520, 160)
    button = Button(text="b", size=(80, 30))
    button.setParent(row)
    button.setGeometry(40, 10, 80, 30)
    timeline = _Timeline()
    timeline.setParent(row)
    timeline.setGeometry(40, 80, 400, 24)
    host.show()
    QApplication.setActiveWindow(host)
    qapp.processEvents()

    nav_manager = NavigationManager.get_instance()
    nav_manager.register(host, ToolbarRowsSection(lambda: [row], tag="idle-arrow-realgin"))
    try:
        QTest.mouseClick(
            timeline,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            timeline.rect().center(),
        )
        qapp.processEvents()
        assert QApplication.focusWidget() is timeline
        assert getattr(timeline, "_keyboard_focus", False) is False

        QTest.keyClick(timeline, Qt.Key.Key_Right)
        qapp.processEvents()
        assert timeline.hits == [Qt.Key.Key_Right], "the click-realign stole the timeline's own Right seek"
        assert QApplication.focusWidget() is timeline
        assert getattr(timeline, "_keyboard_focus", False) is False, (
            "the first arrow seek after a click lit the keyboard focus ring on the scrubber"
        )
    finally:
        nav_manager.unregister(host)
        host.deleteLater()


def test_one_press_after_click_into_non_item_area(qapp):
    """Click in dead space, one press -> focus lands on a real item.

    Mirrors the gallery empty-zone click, where the realign target is the
    section's own container rather than a button.
    """
    host, buttons = _build(qapp)
    # A section-unowned child, so the click does not land on a button and the
    # realign has to pick the nearest one instead.
    gap = QWidget(host)
    gap.setFixedHeight(20)
    host.layout().insertWidget(1, gap)
    qapp.processEvents()

    nav_manager = NavigationManager.get_instance()
    nav_manager.register(host, _ButtonRowSection(buttons))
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
        nav_manager.unregister(host)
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
    nav_manager.register(host, _ButtonRowSection(buttons))
    try:
        assert buttons[0].setFocus(Qt.FocusReason.OtherFocusReason) is None
        qapp.processEvents()

        _click(nav_manager, host, buttons[2])
        assert nav_manager._realign.realign_pending is True
        assert isinstance(nav_manager._realign.last_click_pos, QPoint)

        nav_manager.cancel_click_realign()
        assert nav_manager._realign.realign_pending is False
        assert nav_manager._realign.last_click_pos is None

        # The cancelled anchor must not re-anchor on buttons[2]; the next
        # Down navigates from the current focus (buttons[0]) to buttons[1].
        assert _arrow(nav_manager, buttons[0], Qt.Key.Key_Down) is True
        assert QApplication.focusWidget() is buttons[1]
    finally:
        nav_manager.unregister(host)
        host.deleteLater()
