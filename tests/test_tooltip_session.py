"""Industrial tooltip lifecycle: rest to show, move to hide, never follow the cursor.

The old session logic made every ToolTip event that Qt fires while the pointer moves inside a control show instantly at
the new cursor position - the bubble followed the pointer across the control surface. The standard instead:
a tooltip appears after the hover delay at a consistent offset while the pointer rests; moving the pointer beyond a
small tolerance hides the bubble (or cancels a pending show); entering/leaving another widget hides it too; the next
stationary hover pays the delay again. No instant hand-over.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint
from PySide6.QtGui import QHelpEvent
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.widgets.atomic.tooltips import (
    PathTooltip,
    _ApplicationTooltipInterceptor,
    _TooltipInterceptor,
)


def _fresh() -> PathTooltip:
    t = PathTooltip.get_instance()
    t.hide_tooltip()
    t.set_show_delay_ms(500)
    t.set_offset(*PathTooltip.DEFAULT_OFFSET_PX)
    return t


def test_show_tooltip_is_delayed_without_a_visible_session(qapp) -> None:
    t = _fresh()
    t.show_tooltip(QPoint(100, 100), "A")
    assert t._show_timer.isActive(), "a fresh hover pays the show delay"
    assert not t._is_tooltip_visible()
    t.hide_tooltip()


def test_moving_the_pointer_cancels_a_pending_tooltip(qapp) -> None:
    t = _fresh()
    t.show_tooltip(QPoint(100, 100), "A")
    assert t._show_timer.isActive()
    t.note_mouse_move(QPoint(101, 101))          # inside the jitter tolerance: still pending
    assert t._show_timer.isActive()
    t.note_mouse_move(QPoint(140, 100))          # real movement: cancel, do not show at the stale spot
    assert not t._show_timer.isActive()
    assert t._pending_pos is None
    t.hide_tooltip()


def test_a_shown_tooltip_stays_put_and_moving_the_pointer_hides_it(qapp) -> None:
    app = qapp or QApplication.instance() or QApplication([])
    t = _fresh()
    host = QWidget()
    host.resize(600, 400)
    host.show()
    app.processEvents()
    try:
        cursor = host.mapToGlobal(QPoint(100, 100))
        t.show_tooltip(cursor, "A", delay_ms=0)
        assert t._is_tooltip_visible()
        bubble = t._label
        placed = bubble.geometry()
        # A repeated request at the same resting spot and text does not move or re-create the bubble.
        t.show_tooltip(cursor, "A")
        assert t._is_tooltip_visible()
        assert bubble.geometry() == placed
        # Pointer movement within the tolerance keeps it; real movement hides it instead of relocating it.
        t.note_mouse_move(cursor + QPoint(2, 0))
        assert t._is_tooltip_visible()
        t.note_mouse_move(cursor + QPoint(20, 0))
        assert not t._is_tooltip_visible()
        # After hiding, a new hover pays the full delay rather than popping instantly.
        t.show_tooltip(cursor + QPoint(20, 0), "A")
        assert not t._is_tooltip_visible()
        assert t._show_timer.isActive()
        assert t._pending_delay_ms == 500
    finally:
        t.hide_tooltip()
        host.hide()


def test_show_tooltip_at_a_moved_spot_never_relocates_the_visible_bubble(qapp) -> None:
    app = qapp or QApplication.instance() or QApplication([])
    t = _fresh()
    host = QWidget()
    host.resize(600, 400)
    host.show()
    app.processEvents()
    try:
        first = host.mapToGlobal(QPoint(100, 100))
        t.show_tooltip(first, "A", delay_ms=0)
        assert t._is_tooltip_visible()
        t.show_tooltip(first + QPoint(30, 0), "B")
        assert not t._is_tooltip_visible(), "the old bubble is hidden, not dragged to the new cursor position"
        assert t._show_timer.isActive(), "the new spot waits for the normal hover delay"
        assert t._pending_pos == first + QPoint(30, 0)
    finally:
        t.hide_tooltip()
        host.hide()


def test_tooltip_event_schedules_delay_and_enter_leave_hide_without_handover(qapp) -> None:
    t = _fresh()
    interceptor = _ApplicationTooltipInterceptor()
    widget = QWidget()
    widget.resize(200, 40)
    widget.setToolTip("hello")
    widget.show()
    QApplication.processEvents()
    try:
        local = QPoint(40, 20)
        cursor = widget.mapToGlobal(local)
        event = QHelpEvent(QEvent.Type.ToolTip, local, cursor)
        assert interceptor.eventFilter(widget, event) is True
        assert not t._is_tooltip_visible(), "ToolTip event schedules the bubble, it does not pop it instantly"
        assert t._show_timer.isActive()
        t.hide_tooltip()

        # Enter/Leave never hand a live tooltip over instantly; they hide the previous bubble.
        t.show_tooltip(cursor, "A", delay_ms=0)
        assert t._is_tooltip_visible()
        assert interceptor.eventFilter(widget, QEvent(QEvent.Type.Enter)) is False
        assert not t._is_tooltip_visible()
        t.show_tooltip(cursor, "A", delay_ms=0)
        assert t._is_tooltip_visible()
        assert interceptor.eventFilter(widget, QEvent(QEvent.Type.Leave)) is False
        assert not t._is_tooltip_visible()
    finally:
        t.hide_tooltip()
        widget.hide()
        widget.deleteLater()


def test_mouse_move_event_hides_a_shown_tooltip_through_the_interceptor(qapp) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    app = qapp or QApplication.instance() or QApplication([])
    t = _fresh()
    host = QWidget()
    host.resize(600, 400)
    host.show()
    app.processEvents()
    interceptor = _ApplicationTooltipInterceptor()
    try:
        cursor = host.mapToGlobal(QPoint(100, 100))
        t.show_tooltip(cursor, "A", delay_ms=0)
        assert t._is_tooltip_visible()
        moved = cursor + QPoint(25, 0)
        event = QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(host.mapFromGlobal(moved)),
            QPointF(moved),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        assert interceptor.eventFilter(host, event) is False, "MouseMove must never be swallowed"
        assert not t._is_tooltip_visible(), "moving the cursor hides the tooltip instead of moving it"
    finally:
        t.hide_tooltip()
        host.hide()


def test_widget_interceptor_mouse_move_hides_too(qapp) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    app = qapp or QApplication.instance() or QApplication([])
    t = _fresh()
    host = QWidget()
    host.resize(600, 400)
    host.show()
    app.processEvents()
    interceptor = _TooltipInterceptor()
    try:
        cursor = host.mapToGlobal(QPoint(100, 100))
        t.show_tooltip(cursor, "A", delay_ms=0)
        moved = cursor + QPoint(25, 0)
        event = QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(host.mapFromGlobal(moved)),
            QPointF(moved),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        assert interceptor.eventFilter(host, event) is False
        assert not t._is_tooltip_visible()
    finally:
        t.hide_tooltip()
        host.hide()
