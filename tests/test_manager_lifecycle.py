"""Task 2 (manager lifecycle) regression tests.

Covers: FlyoutManager destroyed-cleanup (active + link maps), recursive
request_hide depth, isVisible guards on stale flyouts, GroupShowPolicy
destroyed-hook for id-keyed rules, and UiFont apply() dedupe + teardown
release.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
import shiboken6
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from sli_ui_toolkit.managers import FlyoutManager, GroupShowPolicy
from sli_ui_toolkit.ui.managers.ui_font import UiFont


@pytest.fixture()
def flyout_manager():
    manager = FlyoutManager.get_instance()
    previous = manager.show_policy()
    manager.set_show_policy(None)
    yield manager
    manager.set_show_policy(previous)
    manager.close_all()
    for flyout in list(manager._registered_flyouts):
        try:
            manager.unregister_flyout(flyout)
        except Exception:
            pass
    manager._active_flyout = None


# -- FlyoutManager destroyed-cleanup ---------------------------------------


def test_destroyed_flyout_clears_active_and_links(qapp, flyout_manager):
    host = QWidget()
    host.resize(400, 300)
    host.show()
    parent = QWidget(host)
    parent.show()
    child = QWidget(host)
    child.show()

    flyout_manager.register_flyout(parent)
    flyout_manager.register_flyout(child)
    flyout_manager.link(parent, child)
    flyout_manager._active_flyout = parent
    assert flyout_manager.linked_children(parent) == (child,)

    # Deterministic C++ destruction (deleteLater needs a running loop).
    shiboken6.delete(parent)

    assert flyout_manager._active_flyout is None
    assert parent not in flyout_manager._registered_flyouts
    assert flyout_manager.linked_children(parent) == ()
    assert child not in flyout_manager._link_parent_of
    child.deleteLater()
    host.deleteLater()


def test_request_hide_recurses_to_grandchildren(qapp, flyout_manager):
    host = QWidget()
    host.resize(400, 300)
    host.show()
    grandparent = QWidget(host)
    parent = QWidget(host)
    child = QWidget(host)
    for w in (grandparent, parent, child):
        w.show()
    qapp.processEvents()

    flyout_manager.link(grandparent, parent)
    flyout_manager.link(parent, child)
    flyout_manager.request_hide(grandparent)

    assert not parent.isVisible()
    assert not child.isVisible()
    for w in (grandparent, parent, child, host):
        w.deleteLater()


def test_stale_active_flyout_guards_isvisible(flyout_manager):
    class DeadFlyout:
        def isVisible(self):
            raise RuntimeError("wrapped C++ object has been deleted")

        def hide(self):
            raise RuntimeError("wrapped C++ object has been deleted")

    dead = DeadFlyout()
    flyout_manager._active_flyout = dead
    assert flyout_manager.is_flyout_active(dead) is False
    assert flyout_manager.get_active_flyout() is None
    # Guard unregisters the corpse instead of keeping a stale pointer.
    assert flyout_manager._active_flyout is None


# -- GroupShowPolicy destroyed-hook ----------------------------------------


def test_policy_rules_die_with_flyout(qapp):
    policy = GroupShowPolicy()
    widget = QWidget()
    widget.show()
    policy.configure_flyout(widget, dismisses=(), claim_active=False)
    assert policy.should_claim_active(widget, None) is False

    key = id(widget)
    assert key in policy._flyout_claim_active
    shiboken6.delete(widget)

    assert key not in policy._flyout_claim_active
    assert key not in policy._flyout_dismisses


# -- UiFont apply() dedupe + release ---------------------------------------


def test_uifont_apply_does_not_stack_resyncs(qapp, qtbot):
    fonts = UiFont.get_instance()
    label = QLabel("hello")
    qtbot.addWidget(label)
    fonts.apply(label)
    fonts.apply(label)
    fonts.apply(label)
    try:
        connections = fonts._apply_connections.get(label)
        assert connections is not None
        # One wiring only: font_changed + scale_changed, not 3 x 2.
        assert len(connections) == 2
        fonts._emit_changed()
        qapp.processEvents()
    finally:
        fonts._disconnect_apply(label)


def test_uifont_apply_releases_widget_on_teardown(qapp):
    fonts = UiFont.get_instance()
    label = QLabel("bye")
    label.show()
    fonts.apply(label)
    assert label in fonts._apply_connections
    shiboken6.delete(label)
    assert label not in fonts._apply_connections
