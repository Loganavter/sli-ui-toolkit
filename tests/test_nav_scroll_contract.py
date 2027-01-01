"""Systemic scroll-pane focus contract: one predicate for auto-discovery and
a focus guard for undeclared panes.

Generic widgets only (fresh QWidget / BaseFlyout / overlay), so the contract is
proved outside any one flyout implementation.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea, QWidget

from sli_ui_toolkit.managers import (
    ControlCapability,
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)
from sli_ui_toolkit.ui.managers import nav_rows as _nav_rows
from sli_ui_toolkit.ui.managers.nav_rows import (
    accepts_keyboard_focus,
    is_scroll_pane,
)
from sli_ui_toolkit.ui.managers.navigation_model import _resolve_node_regions
from sli_ui_toolkit.ui.managers.realign import ClickRealignCoordinator
from sli_ui_toolkit.ui.surfaces.host import (
    first_focusable,
    has_navigable_content,
    nearest_focusable,
)
from sli_ui_toolkit.ui.surfaces.placement import _FlyoutPlacementApi
from sli_ui_toolkit.ui.widgets.overlays.in_window_overlay import (
    TopLevelInWindowOverlay,
)
from sli_ui_toolkit.widgets import BaseFlyout, Button


class _Cell(QWidget):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._keyboard_focus = False
        self._last_focus_reason = None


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


def _settle(qapp) -> None:
    for _ in range(5):
        qapp.processEvents()


def _scroll_pane(parent: QWidget | None = None) -> QScrollArea:
    pane = QScrollArea(parent)
    pane.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    pane.setGeometry(10, 10, 160, 100)
    pane.show()
    return pane


def _row_widgets(node) -> list[QWidget]:
    return [
        control.widget
        for resolved in _resolve_node_regions(node)
        for row in resolved.rows
        for control in row
        if id(control) not in resolved.painted_sub_ids
    ]


def test_shared_predicate_excludes_scroll_panes_and_keeps_raw_policy(qapp):
    root = QWidget()
    pane = QScrollArea(root)
    pane.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    button = QWidget(root)
    button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    none = QWidget(root)
    none.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    assert is_scroll_pane(pane) is True
    # Raw policy helper keeps its original meaning (explicit opt-in path).
    assert accepts_keyboard_focus(pane) is True
    assert _nav_rows.accepts_navigation_focus(pane) is False
    assert _nav_rows.accepts_navigation_focus(button) is True
    assert _nav_rows.accepts_navigation_focus(none) is False


def test_host_and_flyout_discovery_skip_default_strong_scroll_panes(qapp, qtbot):
    root = QWidget()
    root.resize(360, 300)
    pane = _scroll_pane(root)
    pane.setGeometry(20, 200, 160, 60)
    button = Button(text="Action", size=(100, 30), parent=root)
    button.setGeometry(20, 150, 100, 30)
    _show(root, qtbot, qapp)
    _settle(qapp)

    assert is_scroll_pane(pane)
    assert accepts_keyboard_focus(pane)
    assert not _nav_rows.accepts_navigation_focus(pane)

    assert first_focusable(root) is button
    assert nearest_focusable(root, ref_x=100) is button
    assert has_navigable_content(root) is True
    assert ClickRealignCoordinator.nearest_focusable(
        root, pane.mapToGlobal(QPoint(10, 10))
    ) is button

    only = QWidget()
    only.resize(200, 160)
    only_pane = _scroll_pane(only)
    _show(only, qtbot, qapp)
    _settle(qapp)
    assert has_navigable_content(only) is False
    assert _FlyoutPlacementApi._has_navigable_content(only) is False
    assert first_focusable(only) is None


def test_auto_rows_and_flyout_rows_exclude_scroll_pane(qapp, qtbot):
    host = QWidget()
    host.resize(420, 360)
    pane = _scroll_pane(host)
    first = Button(text="First", size=(100, 30), parent=host)
    first.setGeometry(200, 20, 100, 30)
    second = Button(text="Second", size=(100, 30), parent=host)
    second.setGeometry(200, 90, 100, 30)
    _show(host, qtbot, qapp)
    _settle(qapp)

    mgr = NavigationManager.get_instance()
    auto_node = mgr.declare_surface(
        host,
        [NavigationRegion(layout="rows", id="auto", container=host)],
        kind="base",
    )
    auto_widgets = _row_widgets(auto_node)
    assert pane not in auto_widgets
    assert first in auto_widgets and second in auto_widgets
    assert not any(is_scroll_pane(w) for w in auto_widgets)

    flyout = BaseFlyout(host)
    qtbot.addWidget(flyout)
    flyout.resize(300, 220)
    flyout_pane = _scroll_pane(flyout)
    flyout_pane.setGeometry(10, 10, 180, 90)
    flyout_button = Button(text="Flyout", size=(100, 30), parent=flyout)
    flyout_button.setGeometry(10, 120, 100, 30)
    flyout.show()
    _settle(qapp)

    node = mgr.top_layer
    assert node is not None and node.owner is flyout
    flyout_widgets = _row_widgets(node)
    assert flyout_pane not in flyout_widgets
    assert flyout_button in flyout_widgets
    assert not any(is_scroll_pane(w) for w in flyout_widgets)
    flyout.hide()


def test_in_window_overlay_rows_exclude_scroll_pane(qapp, qtbot):
    host = QWidget()
    host.resize(360, 300)
    _show(host, qtbot, qapp)
    pane = QScrollArea()
    pane.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    button = Button(text="Overlay", size=(100, 30))
    overlay = TopLevelInWindowOverlay(host)
    overlay.add_widget(pane, key="pane", geometry=QRect(10, 10, 160, 100))
    overlay.add_widget(button, key="button", geometry=QRect(10, 150, 100, 30))
    overlay.show_overlay()
    _settle(qapp)
    try:
        region = overlay._navigation_layer_regions()[0]
        rows = region.rows() if callable(region.rows) else region.rows
        widgets = [
            entry.widget
            for row in rows
            for entry in row
            if hasattr(entry, "widget")
        ]
        assert pane not in widgets
        assert button in widgets
    finally:
        overlay.hide()


def test_transient_tab_cycle_skips_scroll_pane(qapp, qtbot):
    host = QWidget()
    host.resize(420, 320)
    _show(host, qtbot, qapp)

    popup = QWidget(host)
    popup.setGeometry(20, 20, 320, 240)
    popup.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    pane = _scroll_pane(popup)
    button = _Cell("only-control", popup)
    button.setGeometry(20, 150, 120, 30)
    popup.show()
    _settle(qapp)

    mgr = NavigationManager.get_instance()
    node = mgr.push_layer(
        popup,
        kind="popup",
        regions=[
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[[NavigationControl(button)]],
            )
        ],
    )
    _settle(qapp)
    assert QApplication.focusWidget() is button
    QTest.keyClick(button, Qt.Key.Key_Tab)
    _settle(qapp)
    focused = QApplication.focusWidget()
    assert focused is not pane
    assert focused is button or _nav_rows.accepts_navigation_focus(focused)
    assert pane not in _row_widgets(node)


@pytest.mark.parametrize(
    "reason",
    [
        Qt.FocusReason.TabFocusReason,
        Qt.FocusReason.BacktabFocusReason,
        Qt.FocusReason.OtherFocusReason,
    ],
)
def test_keyboard_focus_in_on_undeclared_pane_redirects_to_real_control(
    qapp, qtbot, reason
):
    host = QWidget()
    host.resize(420, 300)
    pane = _scroll_pane(host)
    button = Button(text="Real", size=(100, 30), parent=host)
    button.setGeometry(220, 30, 100, 30)
    _show(host, qtbot, qapp)
    _settle(qapp)

    button.setFocus(Qt.FocusReason.OtherFocusReason)
    _settle(qapp)
    assert QApplication.focusWidget() is button

    pane.setFocus(reason)
    _settle(qapp)
    focused = QApplication.focusWidget()
    assert focused is not pane
    assert focused is button
    assert _nav_rows.accepts_navigation_focus(focused)


def test_mouse_click_on_undeclared_pane_does_not_park_focus_on_pane(qapp, qtbot):
    host = QWidget()
    host.resize(420, 300)
    pane = _scroll_pane(host)
    pane.setGeometry(20, 20, 180, 120)
    button = Button(text="Real", size=(100, 30), parent=host)
    button.setGeometry(20, 190, 100, 30)
    _show(host, qtbot, qapp)
    _settle(qapp)

    QTest.mouseClick(
        pane,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        pane.rect().center(),
    )
    _settle(qapp)
    focused = QApplication.focusWidget()
    assert focused is not pane
    assert focused is button


def test_arrows_land_only_on_controls_with_pane_present(qapp, qtbot):
    host = QWidget()
    host.resize(420, 320)
    pane = _scroll_pane(host)
    pane.setGeometry(20, 140, 180, 120)
    top = _Cell("top", host)
    top.setGeometry(20, 20, 120, 30)
    bottom = _Cell("bottom", host)
    bottom.setGeometry(20, 20, 120, 30)  # moved into row 2 below
    bottom.setGeometry(20, 280, 120, 28)
    _show(host, qtbot, qapp)
    _settle(qapp)

    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[[NavigationControl(top)], [NavigationControl(bottom)]],
            )
        ],
        kind="base",
    )
    top.setFocus(Qt.FocusReason.OtherFocusReason)
    _settle(qapp)
    QTest.keyClick(top, Qt.Key.Key_Down)
    _settle(qapp)
    assert QApplication.focusWidget() is bottom
    QTest.keyClick(bottom, Qt.Key.Key_Up)
    _settle(qapp)
    assert QApplication.focusWidget() is top
    assert QApplication.focusWidget() is not pane


def test_explicit_declared_scroll_pane_control_remains_usable_opt_in(qapp, qtbot):
    host = QWidget()
    host.resize(420, 300)
    pane = _scroll_pane(host)
    button = Button(text="Next", size=(100, 30), parent=host)
    button.setGeometry(220, 30, 100, 30)
    _show(host, qtbot, qapp)
    _settle(qapp)

    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="gallery-caret",
                rows=[
                    [NavigationControl(pane, capabilities={ControlCapability.SELECTION_CURSOR})],
                    [NavigationControl(button)],
                ],
            )
        ],
        kind="base",
    )
    assert pane in _row_widgets(node)
    hits = mgr.visible_control_hits(node)
    assert pane in [hit.control.widget for hit in hits]

    pane.setFocus(Qt.FocusReason.OtherFocusReason)
    _settle(qapp)
    assert QApplication.focusWidget() is pane, (
        "an explicitly declared scroll-pane NavigationControl must remain "
        "focusable (host caret opt-in)"
    )


def test_auto_discovery_explicit_then_auto_keeps_pane_only_when_declared(qapp, qtbot):
    host = QWidget()
    host.resize(420, 300)
    pane = _scroll_pane(host)
    button = Button(text="Next", size=(100, 30), parent=host)
    button.setGeometry(220, 30, 100, 30)
    _show(host, qtbot, qapp)
    _settle(qapp)

    mgr = NavigationManager.get_instance()
    auto_node = mgr.declare_surface(
        host,
        [NavigationRegion(layout="rows", id="auto", container=host)],
        kind="base",
    )
    assert pane not in _row_widgets(auto_node)

    explicit = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="explicit",
                rows=[
                    [NavigationControl(pane)],
                    [NavigationControl(button)],
                ],
            )
        ],
        kind="base",
    )
    assert pane in _row_widgets(explicit)


def test_note_keyboard_input_declares_modality_before_host_filter_consumes(qapp, qtbot):
    host = QWidget()
    host.resize(320, 200)
    first = Button(text="First", size=(100, 30), parent=host)
    first.move(20, 20)
    second = Button(text="Second", size=(100, 30), parent=host)
    second.move(20, 90)
    _show(host, qtbot, qapp)
    _settle(qapp)

    mgr = NavigationManager.get_instance()
    first.setFocus(Qt.FocusReason.MouseFocusReason)
    _settle(qapp)
    assert mgr.last_input_was_keyboard() is False
    assert first._keyboard_focus is False

    mgr.note_keyboard_input(int(Qt.Key.Key_Down))
    assert mgr.last_input_was_keyboard() is True
    assert first._keyboard_focus is True

    second.setFocus(Qt.FocusReason.OtherFocusReason)
    _settle(qapp)
    assert second.hasFocus()
    assert second._keyboard_focus is True

    third = Button(text="Third", size=(100, 30), parent=host)
    third.move(20, 140)
    third.show()
    third.setFocus(Qt.FocusReason.MouseFocusReason)
    _settle(qapp)
    mgr2 = NavigationManager.get_instance()
    mgr2._last_input_keyboard = False
    _settle(qapp)
    mgr2.note_keyboard_input(int(Qt.Key.Key_Shift))
    assert mgr2.last_input_was_keyboard() is False
