"""Canonical surface migrations: overlays, toasts and tooltips.

Exercises real widgets and Qt events (offscreen): overlay dismissal/geometry,
DragDrop passthrough paint, ToastManager stacking/reposition/actions/timers,
and tooltip placement/paint/hover lifecycle on the one Surface substrate.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from sli_ui_toolkit.config import reset_toolkit_config
from sli_ui_toolkit.ui.surfaces import (
    DismissTrigger,
    Surface,
    SurfaceFocus,
    SurfaceKind,
    SurfaceManager,
)
from sli_ui_toolkit.ui.widgets.atomic.tooltips import PathTooltip
from sli_ui_toolkit.ui.widgets.composite.toast import (
    ToastAction,
    ToastManager,
    ToastNotification,
)
from sli_ui_toolkit.ui.widgets.overlays import (
    DragDropOverlay,
    OverlaySlot,
    TopLevelInWindowOverlay,
)


@pytest.fixture()
def surfaces(qapp):
    manager = SurfaceManager.get_instance()
    previous_policy = manager.show_policy()
    previous_stack = manager.layer_stack()
    manager.set_show_policy(None)
    manager.set_layer_stack(None)
    yield manager
    PathTooltip.get_instance().hide_tooltip()
    manager.close_all()
    for flyout in list(manager._registered_flyouts):
        try:
            manager.unregister_flyout(flyout)
        except Exception:
            pass
    manager._active_flyout = None
    manager.set_show_policy(previous_policy)
    manager.set_layer_stack(previous_stack)
    reset_toolkit_config()


def _host(width: int = 420, height: int = 320) -> QWidget:
    host = QWidget()
    host.resize(width, height)
    host.show()
    QApplication.processEvents()
    return host


# -- overlays --------------------------------------------------------------


def test_overlay_uses_canonical_surface_and_slots_clamp(surfaces, qtbot):
    host = _host(300, 220)
    anchor = QWidget(host)
    anchor.setGeometry(280, 4, 12, 12)
    anchor.show()
    overlay = TopLevelInWindowOverlay(host, anchor=anchor, default_distance=90)
    try:
        assert isinstance(overlay, Surface)
        assert overlay.policy.kind is SurfaceKind.OVERLAY
        assert overlay.policy.modal is True
        assert overlay.policy.focus is SurfaceFocus.GRAB_SELF
        assert DismissTrigger.ESCAPE in overlay.policy.dismiss_on
        assert DismissTrigger.BACKGROUND_PRESS in overlay.policy.dismiss_on
        assert DismissTrigger.DEACTIVATE in overlay.policy.dismiss_on
        assert overlay in host.findChildren(TopLevelInWindowOverlay)

        child = QLabel("slot")
        child.setFixedSize(40, 24)
        overlay.add_widget(child, key="slot", slot=OverlaySlot.UP_RIGHT)
        overlay.show_overlay()
        qtbot.waitUntil(lambda: overlay.isVisible(), timeout=500)
        assert overlay.geometry() == host.rect()
        assert overlay.widget_for_key("slot") is child
        assert overlay.rect().contains(child.geometry())
        assert child.geometry().right() <= overlay.rect().right()
        assert child.geometry().bottom() <= overlay.rect().bottom()
        assert overlay.hasFocus() or overlay.isAncestorOf(QApplication.focusWidget())
    finally:
        overlay.dismiss()
        host.deleteLater()
    QApplication.processEvents()


def test_overlay_escape_background_and_deactivate_dismiss(surfaces, qtbot):
    host = _host(260, 180)
    overlay = TopLevelInWindowOverlay(host)
    dismissed: list[int] = []
    overlay.dismissed.connect(lambda: dismissed.append(1))
    child = QLabel("body")
    overlay.add_widget(child, key="body", geometry=QRect(20, 20, 80, 30))
    try:
        overlay.show_overlay()
        qtbot.waitUntil(lambda: overlay.isVisible(), timeout=500)
        QTest.keyClick(overlay, Qt.Key.Key_Escape)
        qtbot.waitUntil(lambda: not overlay.isVisible(), timeout=500)
        assert dismissed == [1]

        overlay.show_overlay()
        qtbot.waitUntil(lambda: overlay.isVisible(), timeout=500)
        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
        assert not overlay.isVisible()
        assert dismissed == [1, 1]

        overlay.show_overlay()
        qtbot.waitUntil(lambda: overlay.isVisible(), timeout=500)
        QApplication.sendEvent(host, QEvent(QEvent.Type.WindowDeactivate))
        assert overlay.isVisible(), "deactivate dismissal must be deferred to the next turn"
        qtbot.waitUntil(lambda: not overlay.isVisible(), timeout=500)
        assert dismissed == [1, 1, 1]
    finally:
        host.deleteLater()
    QApplication.processEvents()


def test_overlay_close_flags_disable_their_trigger(surfaces, qtbot):
    host = _host(260, 180)
    overlay = TopLevelInWindowOverlay(
        host,
        close_on_background=False,
        close_on_escape=False,
        close_on_deactivate=False,
    )
    try:
        assert DismissTrigger.BACKGROUND_PRESS not in overlay.policy.dismiss_on
        assert DismissTrigger.ESCAPE not in overlay.policy.dismiss_on
        assert DismissTrigger.DEACTIVATE not in overlay.policy.dismiss_on
        overlay.show_overlay()
        qtbot.waitUntil(lambda: overlay.isVisible(), timeout=500)
        QApplication.sendEvent(host, QEvent(QEvent.Type.WindowDeactivate))
        qtbot.wait(20)
        assert overlay.isVisible()
        QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
        assert overlay.isVisible()
        QTest.keyClick(overlay, Qt.Key.Key_Escape)
        assert overlay.isVisible()
        overlay.dismiss()
        assert not overlay.isVisible()
    finally:
        host.deleteLater()
    QApplication.processEvents()


def test_overlay_follows_parent_resize(surfaces, qtbot):
    host = _host(300, 200)
    anchor = QWidget(host)
    anchor.setGeometry(270, 5, 20, 20)
    anchor.show()
    overlay = TopLevelInWindowOverlay(host, anchor=anchor, default_distance=80)
    child = QLabel("edge")
    child.setFixedSize(40, 24)
    overlay.add_widget(child, key="edge", slot=OverlaySlot.RIGHT)
    try:
        overlay.show_overlay()
        qtbot.waitUntil(lambda: overlay.isVisible(), timeout=500)
        assert child.geometry().right() <= overlay.rect().right()

        host.resize(500, 260)
        QApplication.processEvents()
        qtbot.waitUntil(lambda: overlay.geometry() == host.rect(), timeout=500)
        assert overlay.geometry() == host.rect()
        assert overlay.rect().contains(child.geometry())
    finally:
        overlay.dismiss()
        host.deleteLater()
    QApplication.processEvents()


def test_drag_drop_overlay_is_passthrough_and_paints_custom_content(surfaces, qtbot):
    host = _host(220, 160)
    overlay = DragDropOverlay(host)
    try:
        assert isinstance(overlay, TopLevelInWindowOverlay)
        assert isinstance(overlay, Surface)
        assert overlay.policy.kind is SurfaceKind.OVERLAY
        assert overlay.policy.passthrough is True
        assert overlay.policy.focus is SurfaceFocus.NONE
        assert overlay.policy.dismiss_on == frozenset()
        assert overlay.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        assert overlay.focusPolicy() == Qt.FocusPolicy.NoFocus

        target = QRect(0, 0, 180, 140)
        overlay.set_overlay_state(True, target, horizontal=True, text1="Long target", text2="B")
        qtbot.waitUntil(lambda: overlay.isVisible(), timeout=500)
        assert overlay.geometry() == target

        image = QImage(target.width(), target.height(), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor("#ffffff"))
        overlay.render(image)
        assert any(
            image.pixelColor(x, y) != QColor("#ffffff")
            for x in range(10, target.width() - 10, 12)
            for y in range(10, target.height() - 10, 12)
        )
        overlay.set_overlay_state(False, target)
        assert not overlay.isVisible()
    finally:
        overlay.deleteLater()
        host.deleteLater()
    QApplication.processEvents()


# -- toasts ----------------------------------------------------------------


def _toast_widgets(manager: ToastManager) -> list[ToastNotification]:
    return [toast for toast in manager._toasts.values()]


def test_toast_manager_stacks_and_repositions_on_anchor_resize(surfaces, qtbot):
    host = _host(520, 420)
    anchor = QWidget(host)
    anchor.setGeometry(40, 30, 140, 90)
    anchor.show()
    manager = ToastManager(host, image_label=anchor)
    try:
        id1 = manager.show_toast("first", duration=0)
        id2 = manager.show_toast("second", duration=0)
        qtbot.waitUntil(lambda: len(_toast_widgets(manager)) == 2, timeout=500)
        first, second = _toast_widgets(manager)
        assert first.isVisible() and second.isVisible()
        qtbot.wait(20)
        assert first.x() == 40 + manager.spacing
        assert first.y() == 30 + manager.spacing
        assert second.x() == first.x()
        assert second.y() == first.y() + first.height() + manager.spacing
        assert id1 < id2

        anchor.setGeometry(90, 55, 140, 90)
        QApplication.processEvents()
        qtbot.waitUntil(lambda: first.x() == 90 + manager.spacing, timeout=500)
        assert first.y() == 55 + manager.spacing
        assert second.y() == first.y() + first.height() + manager.spacing

        host.resize(640, 500)
        QApplication.processEvents()
        anchor.setGeometry(110, 65, 180, 90)
        QApplication.processEvents()
        qtbot.waitUntil(lambda: first.x() == 110 + manager.spacing, timeout=500)
        manager.set_anchor(anchor)
        qtbot.wait(20)
        assert first.x() == 110 + manager.spacing
        manager.close_toast(id1)
        manager.close_toast(id2)
    finally:
        manager.deleteLater()
        host.deleteLater()
    QApplication.processEvents()


def test_toast_click_duration_action_and_progress(surfaces, qtbot):
    host = _host(480, 360)
    manager = ToastManager(host)
    try:
        # Click on the toast body outside the action row closes it.
        click_id = manager.show_toast("click me", duration=0)
        qtbot.waitUntil(lambda: click_id in manager._toasts, timeout=500)
        toast = manager._toasts[click_id]
        QTest.mouseClick(toast, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
        assert toast._closing
        qtbot.waitUntil(lambda: click_id not in manager._toasts, timeout=500)

        # Action callback runs; dismiss=False keeps the toast alive.
        called: list[int] = []
        action_id = manager.show_toast(
            "undo?",
            duration=0,
            actions=[ToastAction("Undo", callback=lambda: called.append(1), dismiss=False)],
        )
        qtbot.waitUntil(lambda: action_id in manager._toasts, timeout=500)
        action_toast = manager._toasts[action_id]
        from sli_ui_toolkit.ui.widgets.buttons import Button

        button = next(child for child in action_toast.findChildren(Button))
        button.clicked.emit()
        assert called == [1]
        assert not action_toast._closing
        assert action_toast.isVisible()
        manager.close_toast(action_id)
        qtbot.waitUntil(lambda: action_id not in manager._toasts, timeout=500)

        # Progress updates flow through the same notification.
        progress_id = manager.show_toast("work", duration=0, progress=25)
        qtbot.waitUntil(lambda: progress_id in manager._toasts, timeout=500)
        progress_toast = manager._toasts[progress_id]
        assert not progress_toast.progress_bar.isHidden()
        assert progress_toast.progress_bar.value() == 25
        manager.update_toast(progress_id, None, success=True, duration=0, progress=75)
        assert progress_toast.progress_bar.value() == 75
        manager.update_toast(progress_id, None, success=True, duration=0, progress=None)
        assert progress_toast.progress_bar.isHidden()
        manager.close_toast(progress_id)
        qtbot.waitUntil(lambda: progress_id not in manager._toasts, timeout=500)

        # Duration closes the toast on its timer.
        timed_id = manager.show_toast("brief", duration=40)
        qtbot.waitUntil(lambda: timed_id in manager._toasts, timeout=500)
        timed_toast = manager._toasts[timed_id]
        qtbot.waitUntil(lambda: timed_toast._closing, timeout=500)
        qtbot.waitUntil(lambda: timed_id not in manager._toasts, timeout=500)
    finally:
        manager.deleteLater()
        host.deleteLater()
    QApplication.processEvents()


# -- tooltips --------------------------------------------------------------


def test_tooltip_is_canonical_passthrough_surface_without_dismiss_triggers(surfaces, qtbot):
    host = _host(520, 360)
    tip = PathTooltip.get_instance()
    tip.set_show_delay_ms(500)
    tip.set_offset(*PathTooltip.DEFAULT_OFFSET_PX)
    try:
        cursor = host.mapToGlobal(QPoint(80, 70))
        tip.show_tooltip(cursor, "hello", delay_ms=0)
        qtbot.waitUntil(lambda: tip._is_tooltip_visible(), timeout=500)
        bubble = tip._label
        assert isinstance(bubble, Surface)
        assert bubble.policy.kind is SurfaceKind.TOOLTIP
        assert bubble.policy.passthrough is True
        assert bubble.policy.focus is SurfaceFocus.NONE
        assert bubble.policy.dismiss_on == frozenset()
        assert bubble.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        assert bubble.focusPolicy() == Qt.FocusPolicy.NoFocus

        # Escape and outside presses are not tooltip dismiss triggers.
        QTest.keyClick(host, Qt.Key.Key_Escape)
        QApplication.processEvents()
        assert bubble.isVisible()
        far = host.mapToGlobal(QPoint(host.width() - 2, host.height() - 2))
        surfaces.eventFilter(host, _press(host, far))
        assert bubble.isVisible()

        # Paint goes through the canonical host with a non-empty panel/shadow.
        image = QImage(bubble.width(), bubble.height(), QImage.Format.Format_ARGB32)
        image.fill(QColor(0, 0, 0, 0))
        bubble.render(image)
        center = bubble.container.geometry().center()
        assert image.pixelColor(center.x(), center.y()).alpha() > 0
    finally:
        tip.hide_tooltip()
        tip.set_show_delay_ms(500)
        host.deleteLater()
    QApplication.processEvents()


def test_tooltip_hover_delay_and_move_hide_threshold(surfaces, qtbot):
    host = _host(520, 360)
    tip = PathTooltip.get_instance()
    tip.hide_tooltip()
    tip.set_offset(*PathTooltip.DEFAULT_OFFSET_PX)
    tip.set_show_delay_ms(100)
    try:
        cursor = host.mapToGlobal(QPoint(90, 80))
        tip.show_tooltip(cursor, "delayed")
        assert tip._show_timer.isActive()
        assert not tip._is_tooltip_visible()
        tip.note_mouse_move(cursor + QPoint(1, 1))
        assert tip._show_timer.isActive()
        qtbot.waitUntil(lambda: tip._is_tooltip_visible(), timeout=700)
        assert tip._is_tooltip_visible()

        tip.note_mouse_move(cursor + QPoint(20, 0))
        assert not tip._is_tooltip_visible()
        tip.show_tooltip(cursor + QPoint(20, 0), "delayed")
        assert tip._show_timer.isActive()
        tip.note_mouse_move(cursor + QPoint(60, 0))
        assert not tip._show_timer.isActive()
    finally:
        tip.hide_tooltip()
        tip.set_show_delay_ms(500)
        host.deleteLater()
    QApplication.processEvents()


def _press(host: QWidget, global_pos: QPoint) -> QMouseEvent:
    return QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPoint(host.mapFromGlobal(global_pos)),
        QPoint(global_pos),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
