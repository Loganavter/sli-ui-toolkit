"""Focus discovery accepts every policy that carries ``TabFocus``.

Recon 2026-12-04: sections and the realign path compared
``focusPolicy() == StrongFocus``, so a widget that legitimately opted into
``TabFocus`` (without the click half) was invisible to arrow navigation and
click-realign, while ``ClickFocus`` was treated as navigable by realign's
generic fallback. One shared predicate owns the rule; every case here drives
a real filter through real widgets, so changing a filter to "accept
everything" cannot pass by accident.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
from sli_ui_toolkit.ui.managers.navigation_sections import (
    AutoNavigationSection,
    ToolbarRowsSection,
)


@pytest.fixture(autouse=True)
def _no_pending_realign(qapp):
    mgr = NavigationManager.get_instance()
    mgr._realign.last_click_pos = None
    mgr._realign.realign_pending = False
    yield
    mgr._realign.last_click_pos = None
    mgr._realign.realign_pending = False


class _Cell(QWidget):
    """Plain focusable leaf with a printable label (no paint code)."""

    def __init__(self, label: str, parent: QWidget, policy: Qt.FocusPolicy) -> None:
        super().__init__(parent)
        self.label = label
        self.setFocusPolicy(policy)


def _label() -> str | None:
    focused = QApplication.focusWidget()
    return getattr(focused, "label", None)


def _press(widget: QWidget, key: int) -> None:
    """Drive a real key press through the application-wide manager filter."""
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    QTest.keyClick(widget, key)
    QApplication.processEvents()


def _show(host: QWidget, qtbot) -> None:
    host.show()
    qtbot.waitExposed(host)
    for child in host.findChildren(QWidget):
        child.show()
    QApplication.processEvents()


def test_toolbar_row_walks_tabfocus_and_skips_click_and_nofocus(qapp, qtbot):
    host = QWidget()
    host.resize(420, 120)
    qtbot.addWidget(host)
    row = QWidget(host)
    row.setGeometry(0, 0, 420, 100)
    cells = {
        "strong": _Cell("strong", row, Qt.FocusPolicy.StrongFocus),
        "tab": _Cell("tab", row, Qt.FocusPolicy.TabFocus),
        "click": _Cell("click", row, Qt.FocusPolicy.ClickFocus),
        "none": _Cell("none", row, Qt.FocusPolicy.NoFocus),
    }
    for index, cell in enumerate(cells.values()):
        cell.setGeometry(10 + index * 100, 10, 70, 30)
    _show(host, qtbot)

    section = ToolbarRowsSection(lambda: [row], tag="policy")
    mgr = NavigationManager.get_instance()
    mgr.register(host, section)
    try:
        # A TabFocus-only control sits in the x-sorted row like any other.
        _press(cells["strong"], Qt.Key.Key_Right)
        assert _label() == "tab", _label()
        _press(cells["tab"], Qt.Key.Key_Right)
        assert _label() == "tab", "ClickFocus/NoFocus must not be row candidates"
        _press(cells["tab"], Qt.Key.Key_Left)
        assert _label() == "strong", _label()

        # The 2-D nearest-focus entry point uses the same candidate rule.
        click_pos = cells["click"].mapToGlobal(QPoint(5, 5))
        assert section.focus_nearest(click_pos, reason=Qt.FocusReason.OtherFocusReason) is True
        assert QApplication.focusWidget() is cells["tab"]
    finally:
        mgr.unregister(host)


def test_auto_section_walks_tabfocus_and_skips_other_policies(qapp, qtbot):
    host = QWidget()
    host.resize(400, 200)
    qtbot.addWidget(host)
    row1 = QWidget(host)
    row1.setGeometry(0, 0, 400, 80)
    row2 = QWidget(host)
    row2.setGeometry(0, 90, 400, 80)
    a = _Cell("a", row1, Qt.FocusPolicy.StrongFocus)
    b = _Cell("b", row1, Qt.FocusPolicy.TabFocus)
    c = _Cell("c", row2, Qt.FocusPolicy.ClickFocus)
    d = _Cell("d", row2, Qt.FocusPolicy.NoFocus)
    a.setGeometry(10, 10, 70, 30)
    b.setGeometry(100, 10, 70, 30)
    c.setGeometry(100, 10, 70, 30)
    d.setGeometry(10, 10, 70, 30)
    _show(host, qtbot)

    section = AutoNavigationSection(host, tag="policy-auto")
    mgr = NavigationManager.get_instance()
    mgr.register(host, section)
    try:
        _press(host, Qt.Key.Key_Down)  # owner bootstrap enters the rows
        assert _label() == "a", _label()
        _press(QApplication.focusWidget(), Qt.Key.Key_Right)
        assert _label() == "b", _label()
        _press(b, Qt.Key.Key_Down)
        assert _label() == "b", "a row of ClickFocus/NoFocus only has no candidates"

        click_pos = c.mapToGlobal(QPoint(5, 5))
        assert section.focus_nearest(click_pos, reason=Qt.FocusReason.OtherFocusReason) is True
        assert QApplication.focusWidget() is b
    finally:
        mgr.unregister(host)


def test_realign_candidate_filter_accepts_tabfocus_and_excludes_click(qapp, qtbot):
    from sli_ui_toolkit.ui.managers.realign import ClickRealignCoordinator

    host = QWidget()
    host.resize(300, 200)
    qtbot.addWidget(host)
    cells = {
        "strong": _Cell("strong", host, Qt.FocusPolicy.StrongFocus),
        "tab": _Cell("tab", host, Qt.FocusPolicy.TabFocus),
        "click": _Cell("click", host, Qt.FocusPolicy.ClickFocus),
        "none": _Cell("none", host, Qt.FocusPolicy.NoFocus),
    }
    for index, cell in enumerate(cells.values()):
        cell.setGeometry(10, 10 + index * 40, 60, 24)
    _show(host, qtbot)

    mgr = NavigationManager.get_instance()
    mgr.register(host, ToolbarRowsSection(lambda: [host], tag="realign-policy"))
    try:
        # The generic fallback used to accept ClickFocus and land on the click
        # itself; it must now skip it and pick the TabFocus row above.
        click_pos = cells["click"].mapToGlobal(QPoint(5, 5))
        assert ClickRealignCoordinator.nearest_focusable(host, click_pos) is cells["tab"]

        # A click that lands directly on a TabFocus widget re-anchors there.
        mgr._realign.last_click_pos = cells["tab"].mapToGlobal(QPoint(5, 5))
        mgr._realign.realign_pending = True
        assert mgr._realign.realign_to_last_click(mgr) is True
        assert QApplication.focusWidget() is cells["tab"]
    finally:
        mgr.unregister(host)


def test_flyout_leaf_filters_accept_tabfocus_and_keep_the_leaf_rule(qapp, qtbot):
    from sli_ui_toolkit.ui.widgets.composite.base_flyout.lifecycle import (
        _FlyoutLifecycleApi,
    )
    from sli_ui_toolkit.ui.widgets.composite.base_flyout.placement import (
        _FlyoutPlacementApi,
    )

    root = QWidget()
    root.resize(300, 200)
    qtbot.addWidget(root)
    outer = QWidget(root)  # tab-focusable, but NOT a leaf
    outer.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    outer.setGeometry(0, 0, 200, 60)
    inner = _Cell("inner", outer, Qt.FocusPolicy.TabFocus)
    inner.setGeometry(0, 0, 60, 24)
    tab = _Cell("tab", root, Qt.FocusPolicy.TabFocus)
    tab.setGeometry(200, 0, 60, 24)
    click = _Cell("click", root, Qt.FocusPolicy.ClickFocus)
    click.setGeometry(0, 100, 60, 24)
    none = _Cell("none", root, Qt.FocusPolicy.NoFocus)
    none.setGeometry(80, 100, 60, 24)
    _show(root, qtbot)

    # Leaf rule: the container that holds a focusable child is not a candidate.
    assert _FlyoutLifecycleApi._first_focusable(root) is inner
    assert _FlyoutLifecycleApi._first_focusable(root, reverse=True) is tab
    assert _FlyoutLifecycleApi._nearest_focusable(root, 230) is tab
    assert _FlyoutPlacementApi._has_navigable_content(root) is True

    # A flyout whose only controls are ClickFocus/NoFocus stays out of routing.
    empty = QWidget()
    qtbot.addWidget(empty)
    _Cell("click", empty, Qt.FocusPolicy.ClickFocus)
    _Cell("none", empty, Qt.FocusPolicy.NoFocus)
    assert _FlyoutPlacementApi._has_navigable_content(empty) is False
    assert _FlyoutLifecycleApi._first_focusable(empty) is None


def test_accepts_keyboard_focus_policy_table(qapp):
    from sli_ui_toolkit.ui.managers.nav_rows import accepts_keyboard_focus

    # A child of an unshown parent is not *hidden* (Qt's isHidden() is about
    # explicit hiding), which is the case the predicate must accept.
    parent = QWidget()
    widget = QWidget(parent)
    table = (
        (Qt.FocusPolicy.StrongFocus, True),
        (Qt.FocusPolicy.WheelFocus, True),
        (Qt.FocusPolicy.TabFocus, True),
        (Qt.FocusPolicy.ClickFocus, False),
        (Qt.FocusPolicy.NoFocus, False),
    )
    for policy, expected in table:
        widget.setFocusPolicy(policy)
        assert accepts_keyboard_focus(widget) is expected, policy.name

    widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    widget.setEnabled(False)
    assert accepts_keyboard_focus(widget) is False
    widget.setEnabled(True)
    widget.hide()
    assert accepts_keyboard_focus(widget) is False


def test_a_flyouts_own_arrow_walk_sees_a_tabfocus_child(qapp):
    """The flyout's arrow walk kept `== StrongFocus` after the shared filters learned about TabFocus.

    A flyout's canonical navigation layer walks its OWN children; a TabFocus-only
    control was therefore unreachable inside a flyout even though the section filters now accept it.
    """
    from sli_ui_toolkit.ui.widgets.composite.base_flyout.widget import BaseFlyout

    window = QWidget()
    window.resize(400, 300)
    window.show()
    QApplication.processEvents()
    flyout = BaseFlyout(window)
    flyout.resize(240, 160)
    first = _Cell("first", flyout, Qt.FocusPolicy.StrongFocus)
    first.setGeometry(10, 10, 200, 24)
    tab_only = _Cell("tab-only", flyout, Qt.FocusPolicy.TabFocus)
    tab_only.setGeometry(10, 60, 200, 24)
    flyout.show()
    QApplication.processEvents()
    from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager

    node = NavigationManager.get_instance().top_layer
    assert node is not None and node.owner is flyout
    region = node.regions[0]
    raw_rows = region.rows() if callable(region.rows) else region.rows
    flat = [
        control.widget if hasattr(control, "widget") else control
        for row in raw_rows
        for control in row
    ]
    assert tab_only in flat, "a TabFocus-only child must be part of the flyout's arrow walk"
    assert first in flat
    flyout.close()
