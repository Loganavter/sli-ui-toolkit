"""Canonical toast stack alignment modes on real offscreen Qt widgets."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.config import reset_toolkit_config
from sli_ui_toolkit.ui.surfaces import SurfaceKind, SurfaceManager
from sli_ui_toolkit.ui.widgets.composite.toast import (
    ToastAction,
    ToastManager,
    ToastNotification,
)


@pytest.fixture()
def surfaces(qapp):
    manager = SurfaceManager.get_instance()
    previous_policy = manager.show_policy()
    previous_stack = manager.layer_stack()
    manager.set_show_policy(None)
    manager.set_layer_stack(None)
    yield manager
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


def _host(width: int = 900, height: int = 600) -> QWidget:
    host = QWidget()
    host.resize(width, height)
    host.show()
    QApplication.processEvents()
    return host


def _visible_toasts(manager: ToastManager) -> list[ToastNotification]:
    return [
        t
        for t in manager._toasts.values()
        if t.isVisible() and not getattr(t, "_closing", False)
    ]


def test_center_mode_centers_each_toast_horizontally_and_block_vertically(
    surfaces, qtbot
):
    host = _host(900, 600)
    anchor = QWidget(host)
    anchor.setGeometry(20, 20, 160, 80)
    anchor.show()
    manager = ToastManager(host, image_label=anchor, alignment="center")
    try:
        first_id = manager.show_toast("short", duration=0)
        second_id = manager.show_toast("a considerably longer message here", duration=0)
        qtbot.waitUntil(lambda: len(_visible_toasts(manager)) == 2, timeout=1000)
        qtbot.wait(20)
        first, second = _visible_toasts(manager)
        assert first.width() != second.width()
        assert first.x() == (host.width() - first.width()) // 2 or abs(
            first.x() - (host.width() - first.width()) // 2
        ) <= 1
        assert abs(second.x() - (host.width() - second.width()) // 2) <= 1
        total = first.height() + manager.spacing + second.height()
        assert abs(first.y() - (host.height() - total) // 2) <= 1
        assert second.y() == first.y() + first.height() + manager.spacing
        assert first.x() != anchor.x() + manager.spacing
        assert first_id < second_id
        manager.close_toast(first_id)
        manager.close_toast(second_id)
    finally:
        manager.deleteLater()
        host.deleteLater()
    QApplication.processEvents()


def test_center_mode_single_and_three_toasts_preserve_order_and_spacing(surfaces, qtbot):
    host = _host(760, 540)
    manager = ToastManager(host, alignment="center")
    try:
        ids = [
            manager.show_toast(f"message number {index}", duration=0)
            for index in range(3)
        ]
        qtbot.waitUntil(lambda: len(_visible_toasts(manager)) == 3, timeout=1000)
        qtbot.wait(20)
        toasts = _visible_toasts(manager)
        assert [t.width() for t in toasts] == sorted(t.width() for t in toasts)
        total = sum(t.height() for t in toasts) + 2 * manager.spacing
        expected_y = (host.height() - total) // 2
        assert abs(toasts[0].y() - expected_y) <= 1
        for previous, current in zip(toasts, toasts[1:]):
            assert current.y() == previous.y() + previous.height() + manager.spacing
        for toast in toasts:
            assert abs(toast.x() - (host.width() - toast.width()) // 2) <= 1

        for toast_id in ids[:-1]:
            manager.close_toast(toast_id)
        qtbot.waitUntil(lambda: len(_visible_toasts(manager)) == 1, timeout=1000)
        qtbot.wait(20)
        only = _visible_toasts(manager)[0]
        assert abs(only.x() - (host.width() - only.width()) // 2) <= 1
        assert abs(only.y() - (host.height() - only.height()) // 2) <= 1
        manager.close_toast(ids[-1])
    finally:
        manager.deleteLater()
        host.deleteLater()
    QApplication.processEvents()


def test_center_mode_recenters_on_deferred_host_resize_and_anchor_change(
    surfaces, qtbot
):
    host = _host(900, 600)
    anchor = QWidget(host)
    anchor.setGeometry(60, 40, 180, 90)
    anchor.show()
    manager = ToastManager(host, image_label=anchor, alignment="center")
    try:
        first_id = manager.show_toast("resize me", duration=0)
        second_id = manager.show_toast("with a companion toast", duration=0)
        qtbot.waitUntil(lambda: len(_visible_toasts(manager)) == 2, timeout=1000)
        qtbot.wait(20)
        first, second = _visible_toasts(manager)
        before_y = first.y()
        assert before_y > 0

        host.resize(1200, 800)
        QApplication.processEvents()
        qtbot.waitUntil(lambda: abs(first.y() - (host.height() - (first.height() + manager.spacing + second.height())) // 2) <= 1, timeout=1000)
        qtbot.wait(20)
        assert abs(first.x() - (host.width() - first.width()) // 2) <= 1
        assert abs(second.x() - (host.width() - second.width()) // 2) <= 1
        assert second.y() == first.y() + first.height() + manager.spacing
        assert first.y() != before_y

        other_anchor = QWidget(host)
        other_anchor.setGeometry(400, 350, 120, 60)
        other_anchor.show()
        manager.set_anchor(other_anchor)
        qtbot.wait(20)
        assert abs(first.x() - (host.width() - first.width()) // 2) <= 1
        assert second.y() == first.y() + first.height() + manager.spacing
        manager.close_toast(first_id)
        manager.close_toast(second_id)
    finally:
        manager.deleteLater()
        host.deleteLater()
    QApplication.processEvents()


def test_anchor_mode_default_unchanged_and_setter_switches_modes(surfaces, qtbot):
    host = _host(900, 600)
    anchor = QWidget(host)
    anchor.setGeometry(40, 30, 160, 80)
    anchor.show()
    manager = ToastManager(host, image_label=anchor)
    assert manager.stack_alignment == "anchor"
    try:
        first_id = manager.show_toast("anchored", duration=0)
        qtbot.waitUntil(lambda: len(_visible_toasts(manager)) == 1, timeout=1000)
        qtbot.wait(20)
        first = _visible_toasts(manager)[0]
        assert first.x() == 40 + manager.spacing
        assert first.y() == 30 + manager.spacing

        manager.stack_alignment = "center"
        qtbot.wait(20)
        assert abs(first.x() - (host.width() - first.width()) // 2) <= 1
        assert abs(first.y() - (host.height() - first.height()) // 2) <= 1

        manager.stack_alignment = "unknown-mode"
        qtbot.wait(20)
        assert first.x() == 40 + manager.spacing
        assert first.y() == 30 + manager.spacing
        manager.close_toast(first_id)
    finally:
        manager.deleteLater()
        host.deleteLater()
    QApplication.processEvents()


def test_center_mode_survives_toast_update_and_action(surfaces, qtbot):
    host = _host(880, 620)
    manager = ToastManager(host, alignment="center")
    try:
        called: list[int] = []
        toast_id = manager.show_toast(
            "working",
            duration=0,
            actions=[ToastAction("Retry", callback=lambda: called.append(1), dismiss=False)],
        )
        qtbot.waitUntil(lambda: len(_visible_toasts(manager)) == 1, timeout=1000)
        qtbot.wait(20)
        toast = _visible_toasts(manager)[0]
        assert abs(toast.x() - (host.width() - toast.width()) // 2) <= 1
        assert abs(toast.y() - (host.height() - toast.height()) // 2) <= 1
        assert 0 <= toast.x()
        assert 0 <= toast.y()
        assert toast.geometry().right() <= host.width()
        assert toast.geometry().bottom() <= host.height()

        from sli_ui_toolkit.ui.widgets.buttons import Button

        button = next(child for child in toast.findChildren(Button))
        button.clicked.emit()
        assert called == [1]

        manager.update_toast(
            toast_id,
            "a much longer updated message with an action row",
            success=True,
            duration=0,
            actions=[ToastAction("Done", callback=lambda: called.append(2), dismiss=False)],
        )
        qtbot.wait(20)
        assert toast.isVisible()
        assert toast.width() < host.width()
        assert abs(toast.x() - (host.width() - toast.width()) // 2) <= 1
        assert abs(toast.y() - (host.height() - toast.height()) // 2) <= 1
        assert toast.geometry().right() <= host.width()
        assert toast.geometry().bottom() <= host.height()
        manager.close_toast(toast_id)
    finally:
        manager.deleteLater()
        host.deleteLater()
    QApplication.processEvents()


def test_center_mode_uses_direct_surface_layout_and_schedule(surfaces, qtbot):
    host = _host(640, 480)
    surface = QWidget(host)
    surface.setFixedSize(180, 60)
    surface._surface_stack_token = surfaces.register_surface_stack(
        SurfaceKind.TOAST,
        parent_window=host,
        anchor_getter=lambda: None,
        spacing_getter=lambda: 10,
        alignment_getter=lambda: "center",
    )
    surfaces.register_flyout(surface)
    surface.show()
    QApplication.processEvents()
    surfaces.layout_surface_stack(surface._surface_stack_token)
    assert surface.x() == (host.width() - 180) // 2
    assert surface.y() == (host.height() - 60) // 2
    host.resize(800, 700)
    QApplication.processEvents()
    surfaces.schedule_surface_stack(surface._surface_stack_token)
    qtbot.waitUntil(lambda: surface.y() == (host.height() - 60) // 2, timeout=1000)
    assert surface.x() == (host.width() - 180) // 2
    surfaces.unregister_flyout(surface)
    surface.deleteLater()
    host.deleteLater()
    QApplication.processEvents()


def test_center_mode_rejects_deleted_surface_and_keeps_remaining(surfaces, qtbot):
    host = _host(800, 600)
    manager = ToastManager(host, alignment="center")
    try:
        first_id = manager.show_toast("first", duration=0)
        second_id = manager.show_toast("second", duration=0)
        qtbot.waitUntil(lambda: len(_visible_toasts(manager)) == 2, timeout=1000)
        qtbot.wait(20)
        _, second = _visible_toasts(manager)
        manager.close_toast(first_id)
        qtbot.waitUntil(lambda: first_id not in manager._toasts, timeout=1000)
        qtbot.wait(20)
        surfaces.layout_surface_stack(manager._stack_token)
        assert second.isVisible()
        assert abs(second.x() - (host.width() - second.width()) // 2) <= 1
        assert abs(second.y() - (host.height() - second.height()) // 2) <= 1
        manager.close_toast(second_id)
    finally:
        manager.deleteLater()
        host.deleteLater()
    QApplication.processEvents()
