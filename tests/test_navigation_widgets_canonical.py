"""Canonical navigation migration tests for popups/flyouts/menus/combos/calendars.

Every test drives real toolkit widgets through the canonical layer stack
(``NavigationManager.layers`` -> ``NavigationRegion`` -> ``NavigationControl``
+ declared capabilities) and real ``QTest`` keys.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QDate, QEvent, QPoint, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.managers import (
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)
from sli_ui_toolkit.ui.inspector.controller import InspectorController
from sli_ui_toolkit.ui.inspector.view import InspectorWindow
from sli_ui_toolkit.ui.widgets.composite.calendar_widget.models import (
    CalendarMonthInfo,
    build_default_view_model,
)
from sli_ui_toolkit.widgets import (
    BaseFlyout,
    Button,
    CalendarWidget,
    ComboBox,
    ContextMenu,
    ContextMenuAction,
    ContextMenuSeparator,
    MenuStrip,
    TextInputDialog,
    TopLevelInWindowOverlay,
)


@pytest.fixture(autouse=True)
def _isolate_layers(qapp, navigation_manager_reset):
    mgr = navigation_manager_reset
    while mgr.pop_layer():
        pass
    yield
    while mgr.pop_layer():
        pass
    qapp.processEvents()


class _FocusCell(QWidget):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(40, 24)


def _focus(qapp, widget: QWidget) -> None:
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()


def _host(qtbot) -> QWidget:
    host = QWidget()
    host.resize(640, 480)
    qtbot.addWidget(host)
    host.show()
    qtbot.waitExposed(host)
    return host


# ---------------------------------------------------------------------------
# BaseFlyout family
# ---------------------------------------------------------------------------


def test_base_flyout_pushes_flyout_layer_and_drives_rows_and_escape(qapp, qtbot):
    host = _host(qtbot)
    anchor = _FocusCell("anchor", host)
    anchor.setGeometry(20, 20, 80, 28)
    anchor.show()
    _focus(qapp, anchor)

    flyout = BaseFlyout(host)
    top = _FocusCell("top", flyout)
    left = _FocusCell("left", flyout)
    right = _FocusCell("right", flyout)
    flyout.content_layout.addWidget(top)
    pair = QWidget(flyout)
    from PySide6.QtWidgets import QHBoxLayout

    pair_layout = QHBoxLayout(pair)
    pair_layout.addWidget(left)
    pair_layout.addWidget(right)
    flyout.content_layout.addWidget(pair)
    flyout.resize(220, 180)
    flyout.show_aligned(anchor, "bottom-left", "top-left", offset=4, animation="none")
    qapp.processEvents()

    mgr = NavigationManager.get_instance()
    node = mgr.top_layer
    assert node is not None and node.owner is flyout
    assert node.kind == "flyout"
    assert node.regions and node.regions[0].layout == "rows"
    region = node.regions[0]
    raw_rows = region.rows() if callable(region.rows) else region.rows
    assert any(top in [c.widget for c in row] for row in raw_rows)

    _focus(qapp, top)
    QTest.keyClick(top, Qt.Key.Key_Down)
    qapp.processEvents()
    assert QApplication.focusWidget() in (left, right)
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Right)
    qapp.processEvents()
    assert QApplication.focusWidget() is right
    QTest.keyClick(right, Qt.Key.Key_Tab)
    qapp.processEvents()
    assert QApplication.focusWidget() in (top, left, right)

    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
    qapp.processEvents()
    assert not flyout.isVisible()
    assert mgr.top_layer is None or mgr.top_layer.owner is not flyout
    assert QApplication.focusWidget() is anchor


def test_preview_flyout_layer_does_not_steal_focus_until_arrow_enters(qapp, qtbot):
    host = _host(qtbot)
    anchor = _FocusCell("anchor", host)
    anchor.setGeometry(20, 20, 80, 28)
    anchor.show()
    _focus(qapp, anchor)

    flyout = BaseFlyout(host)
    target = _FocusCell("target", flyout)
    flyout.content_layout.addWidget(target)
    flyout.resize(200, 80)
    flyout.show_aligned(
        anchor, "top-left", "top-left", grab_focus=False, animation="none"
    )
    qapp.processEvents()

    mgr = NavigationManager.get_instance()
    node = mgr.top_layer
    assert node is not None and node.owner is flyout and node.kind == "flyout"
    assert QApplication.focusWidget() is anchor

    QTest.keyClick(anchor, Qt.Key.Key_Down)
    qapp.processEvents()
    assert QApplication.focusWidget() is target


# ---------------------------------------------------------------------------
# ContextMenu / submenu layers
# ---------------------------------------------------------------------------


def test_context_menu_layer_rows_wrap_page_and_activate(qapp, qtbot):
    host = _host(qtbot)
    calls: list[str] = []
    menu = ContextMenu(
        host,
        entries=(
            ContextMenuAction("a", "Alpha"),
            ContextMenuSeparator(),
            ContextMenuAction("off", "Disabled", enabled=False),
            ContextMenuAction("b", "Beta"),
            ContextMenuAction("c", "Gamma"),
        ),
        on_triggered=lambda action_id, _data: calls.append(action_id),
    )
    menu.show_aligned(host, "bottom-left", "top-left", animation="none")
    qapp.processEvents()

    mgr = NavigationManager.get_instance()
    node = mgr.top_layer
    assert node is not None and node.owner is menu and node.kind == "menu"
    rows_provider = node.regions[0].rows
    rows = rows_provider() if callable(rows_provider) else rows_provider
    assert len(rows) == 4  # separator omitted; disabled row filtered by dispatch

    _focus(qapp, menu._rows[0])
    QTest.keyClick(menu, Qt.Key.Key_Down)
    qapp.processEvents()
    assert QApplication.focusWidget() is menu._rows[2], "Down skips the disabled row"
    QTest.keyClick(menu, Qt.Key.Key_Down)
    qapp.processEvents()
    assert QApplication.focusWidget() is menu._rows[3]
    QTest.keyClick(menu, Qt.Key.Key_Down)
    qapp.processEvents()
    assert QApplication.focusWidget() is menu._rows[0], "Down wraps to first enabled row"
    QTest.keyClick(menu, Qt.Key.Key_End)
    qapp.processEvents()
    assert QApplication.focusWidget() is menu._rows[3]
    QTest.keyClick(menu, Qt.Key.Key_Home)
    qapp.processEvents()
    assert QApplication.focusWidget() is menu._rows[0]
    QTest.keyClick(menu, Qt.Key.Key_PageDown)
    qapp.processEvents()
    assert QApplication.focusWidget() is menu._rows[3]
    QTest.keyClick(menu, Qt.Key.Key_PageUp)
    qapp.processEvents()
    assert QApplication.focusWidget() is menu._rows[0]

    QTest.keyClick(menu, Qt.Key.Key_Return)
    qapp.processEvents()
    assert calls == ["a"]
    assert not menu.isVisible()
    assert mgr.top_layer is None or mgr.top_layer.owner is not menu


def test_context_menu_layer_escape_pops_and_restores_opener(qapp, qtbot):
    host = _host(qtbot)
    anchor = _FocusCell("anchor", host)
    anchor.setGeometry(20, 20, 80, 28)
    anchor.show()
    _focus(qapp, anchor)
    menu = ContextMenu(host, entries=(ContextMenuAction("a", "Alpha"),))
    menu.show_aligned(anchor, "bottom-left", "top-left", animation="none")
    qapp.processEvents()
    mgr = NavigationManager.get_instance()
    node = mgr.top_layer
    assert node is not None and node.owner is menu and node.kind == "menu"
    QTest.keyClick(menu, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert not menu.isVisible()
    assert mgr.top_layer is None or mgr.top_layer.owner is not menu
    assert QApplication.focusWidget() is anchor


def test_submenu_chain_pushes_nested_menu_layer_and_restores_on_escape(qapp, qtbot):
    host = _host(qtbot)
    menu = ContextMenu(
        host,
        entries=(
            ContextMenuAction(
                "view",
                "View",
                children=(ContextMenuAction("view.zoom", "Zoom"),),
            ),
        ),
    )
    menu.show_aligned(host, "bottom-left", "top-left", animation="none")
    qapp.processEvents()
    mgr = NavigationManager.get_instance()
    root_layer = mgr.top_layer
    assert root_layer is not None and root_layer.owner is menu and root_layer.kind == "menu"

    _focus(qapp, menu._rows[0])
    QTest.keyClick(menu, Qt.Key.Key_Return)
    qapp.processEvents()
    submenu = menu._open_submenu
    assert submenu is not None
    top = mgr.top_layer
    assert top is not None and top.owner is submenu and top.kind == "menu"
    assert top.opener is menu._rows[0]

    QTest.keyClick(submenu, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert menu._open_submenu is None
    assert menu.isVisible(), "closing a submenu must keep the root menu open"
    assert mgr.top_layer is root_layer
    assert QApplication.focusWidget() is menu._rows[0]

    QTest.keyClick(menu, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert not menu.isVisible()
    assert mgr.top_layer is None or mgr.top_layer.owner is not menu


# ---------------------------------------------------------------------------
# MenuStrip
# ---------------------------------------------------------------------------


def test_menu_strip_is_a_base_surface_and_down_opens_menu_layer(qapp, qtbot):
    host = _host(qtbot)
    strip = MenuStrip(host)
    strip.setGeometry(0, 0, 300, 26)
    strip.add_menu("File", (ContextMenuAction("file.new", "New"),))
    strip.add_menu("Help", (ContextMenuAction("help.about", "About"),))
    strip.show()
    qapp.processEvents()
    mgr = NavigationManager.get_instance()
    base = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="menu-strip",
                rows=strip._navigation_rows,
            )
        ],
        kind="base",
    )
    _focus(qapp, strip)

    assert base is not None and base.kind == "base"
    assert base.regions and base.regions[0].layout in ("rows", "side-column")

    QTest.keyClick(strip, Qt.Key.Key_Right)
    qapp.processEvents()
    assert strip._focused_index == 1
    QTest.keyClick(strip, Qt.Key.Key_Left)
    qapp.processEvents()
    assert strip._focused_index == 0

    QTest.keyClick(strip, Qt.Key.Key_Down)
    qapp.processEvents()
    menu = strip.current_menu()
    assert menu is not None and strip._open_index == 0
    top = mgr.top_layer
    assert top is not None and top.owner is menu and top.kind == "menu"

    QTest.keyClick(menu, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert strip.current_menu() is None
    assert mgr.top_layer is base

    QTest.keyClick(strip, Qt.Key.Key_Return)
    qapp.processEvents()
    assert strip.current_menu() is not None
    QTest.keyClick(strip.current_menu(), Qt.Key.Key_Escape)
    qapp.processEvents()
    assert strip.current_menu() is None


# ---------------------------------------------------------------------------
# ComboBox
# ---------------------------------------------------------------------------


def test_closed_combo_declares_activation_and_open_list_is_combo_layer(qapp, qtbot):
    host = _host(qtbot)
    combo = ComboBox(parent=host)
    combo.setGeometry(40, 40, 200, combo.BASE_HEIGHT)
    combo.addItems(["Alpha", "Beta", "Gamma"])
    combo.setCurrentIndex(0)
    combo.show()
    qapp.processEvents()

    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="base-row",
                rows=[[NavigationControl(combo)]],
            )
        ],
    )
    _focus(qapp, combo)

    QTest.keyClick(combo, Qt.Key.Key_Return)
    qapp.processEvents()
    assert combo._expanded
    node = mgr.top_layer
    assert node is not None and node.kind == "combo"
    assert [region.id for region in node.regions] == ["combo-field", "combo-items"]
    item_rows = (
        node.regions[1].rows()
        if callable(node.regions[1].rows)
        else node.regions[1].rows
    )
    assert item_rows, "the combo layer must declare its visible item rows"
    assert QApplication.focusWidget() is combo

    QTest.keyClick(combo, Qt.Key.Key_Down)
    qapp.processEvents()
    assert combo.currentIndex() == 1
    assert QApplication.focusWidget() is combo
    QTest.keyClick(combo, Qt.Key.Key_Up)
    qapp.processEvents()
    assert combo.currentIndex() == 0

    QTest.keyClick(combo, Qt.Key.Key_Return)
    qapp.processEvents()
    assert not combo._expanded
    assert mgr.top_layer is not None and mgr.top_layer.kind == "base"
    assert QApplication.focusWidget() is combo


def test_combo_escape_pops_layer_and_restores_previous_focus(qapp, qtbot):
    host = _host(qtbot)
    other = _FocusCell("other", host)
    other.setGeometry(40, 120, 80, 24)
    other.show()
    combo = ComboBox(parent=host)
    combo.setGeometry(40, 40, 200, combo.BASE_HEIGHT)
    combo.addItems(["Alpha", "Beta"])
    combo.setCurrentIndex(0)
    combo.show()
    qapp.processEvents()
    _focus(qapp, other)

    combo.showDropdown()
    qapp.processEvents()
    mgr = NavigationManager.get_instance()
    node = mgr.top_layer
    assert node is not None and node.kind == "combo"
    QTest.keyClick(combo, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert not combo._expanded
    assert node not in mgr.layers
    assert QApplication.focusWidget() is other


def test_combo_escape_restores_the_index_from_before_open(qapp, qtbot):
    """Escape cancels the walk: the value shown before the dropdown opened comes back."""
    host = _host(qtbot)
    combo = ComboBox(parent=host)
    combo.setGeometry(40, 40, 200, combo.BASE_HEIGHT)
    combo.addItems(["Alpha", "Beta", "Gamma"])
    combo.setCurrentIndex(0)
    combo.show()
    qapp.processEvents()
    _focus(qapp, combo)
    changes: list[int] = []
    combo.currentIndexChanged.connect(changes.append)

    QTest.keyClick(combo, Qt.Key.Key_Return)
    qapp.processEvents()
    assert combo._expanded
    QTest.keyClick(combo, Qt.Key.Key_Down)
    qapp.processEvents()
    assert combo.currentIndex() == 1
    QTest.keyClick(combo, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert not combo._expanded
    assert combo.currentIndex() == 0
    assert changes == [1, 0]
    assert QApplication.focusWidget() is combo


def test_combo_enter_keeps_the_walked_index(qapp, qtbot):
    """Enter still commits the walked selection, unlike Escape."""
    host = _host(qtbot)
    combo = ComboBox(parent=host)
    combo.setGeometry(40, 40, 200, combo.BASE_HEIGHT)
    combo.addItems(["Alpha", "Beta", "Gamma"])
    combo.setCurrentIndex(0)
    combo.show()
    qapp.processEvents()
    _focus(qapp, combo)
    changes: list[int] = []
    combo.currentIndexChanged.connect(changes.append)

    QTest.keyClick(combo, Qt.Key.Key_Return)
    qapp.processEvents()
    QTest.keyClick(combo, Qt.Key.Key_Down)
    qapp.processEvents()
    assert combo.currentIndex() == 1
    QTest.keyClick(combo, Qt.Key.Key_Return)
    qapp.processEvents()
    assert not combo._expanded
    assert combo.currentIndex() == 1
    assert changes == [1]
    assert QApplication.focusWidget() is combo


def test_combo_surface_manager_escape_restores_pre_open_index(qapp, qtbot):
    """The single canonical Escape owner cancels the combo layer like a direct key."""
    from sli_ui_toolkit.ui.surfaces.manager import SurfaceManager

    host = _host(qtbot)
    combo = ComboBox(parent=host)
    combo.setGeometry(40, 40, 200, combo.BASE_HEIGHT)
    combo.addItems(["Alpha", "Beta", "Gamma"])
    combo.setCurrentIndex(0)
    combo.show()
    qapp.processEvents()
    _focus(qapp, combo)
    changes: list[int] = []
    combo.currentIndexChanged.connect(changes.append)

    combo.showDropdown()
    qapp.processEvents()
    mgr = NavigationManager.get_instance()
    node = mgr.top_layer
    assert node is not None and node.kind == "combo"
    surface_mgr = SurfaceManager.get_instance()
    assert surface_mgr.get_active_flyout() is combo._overlay

    QTest.keyClick(combo, Qt.Key.Key_Down)
    qapp.processEvents()
    assert combo.currentIndex() == 1
    assert changes == [1]

    assert not hasattr(surface_mgr, "_handle_escape_event")
    QTest.keyClick(combo, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert not combo._expanded
    assert combo.currentIndex() == 0
    assert changes == [1, 0]
    assert node not in mgr.layers
    assert QApplication.focusWidget() is combo


def test_combo_non_escape_close_keeps_walked_index(qapp, qtbot):
    """Only Escape restores; direct hide, outside press and Enter keep the walked value."""
    from sli_ui_toolkit.ui.surfaces.manager import SurfaceManager

    host = _host(qtbot)
    combo = ComboBox(parent=host)
    combo.setGeometry(40, 40, 200, combo.BASE_HEIGHT)
    combo.addItems(["Alpha", "Beta", "Gamma"])
    combo.setCurrentIndex(0)
    combo.show()
    qapp.processEvents()
    _focus(qapp, combo)
    changes: list[int] = []
    combo.currentIndexChanged.connect(changes.append)

    combo.showDropdown()
    qapp.processEvents()
    QTest.keyClick(combo, Qt.Key.Key_Down)
    qapp.processEvents()
    assert combo.currentIndex() == 1
    combo.hideDropdown()
    qapp.processEvents()
    assert not combo._expanded
    assert combo.currentIndex() == 1
    assert changes == [1]

    combo.showDropdown()
    qapp.processEvents()
    QTest.keyClick(combo, Qt.Key.Key_Down)
    qapp.processEvents()
    assert combo.currentIndex() == 2
    assert SurfaceManager.get_instance().close_if_outside(QPoint(600, 400))
    qapp.processEvents()
    assert not combo._expanded
    assert combo.currentIndex() == 2
    assert changes == [1, 2]

    combo.showDropdown()
    qapp.processEvents()
    QTest.keyClick(combo, Qt.Key.Key_Up)
    qapp.processEvents()
    assert combo.currentIndex() == 1
    QTest.keyClick(combo, Qt.Key.Key_Return)
    qapp.processEvents()
    assert not combo._expanded
    assert combo.currentIndex() == 1
    assert changes == [1, 2, 1]


# ---------------------------------------------------------------------------
# CalendarWidget
# ---------------------------------------------------------------------------


def test_calendar_declares_grid_region_and_uses_capabilities(qapp, qtbot):
    host = _host(qtbot)
    cal = CalendarWidget(host)
    cal.setGeometry(10, 10, 460, 380)
    qtbot.addWidget(cal)
    cal.show()
    qtbot.waitExposed(cal)
    cal.update_view(build_default_view_model(2026, 1, 15))
    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="grid",
                id="calendar-grid",
                rows=cal._navigation_grid_rows,
            )
        ],
        kind="base",
    )
    _focus(qapp, cal)

    assert node is not None and node.kind == "base"
    assert node.regions and node.regions[0].layout == "grid"
    rows = (
        node.regions[0].rows()
        if callable(node.regions[0].rows)
        else node.regions[0].rows
    )
    assert len(rows) == 6 and all(len(row) == 7 for row in rows)

    QTest.keyClick(cal, Qt.Key.Key_Right)
    qapp.processEvents()
    assert cal._focused_date == QDate(2026, 1, 16)
    QTest.keyClick(cal, Qt.Key.Key_Down)
    qapp.processEvents()
    assert cal._focused_date == QDate(2026, 1, 23)
    QTest.keyClick(cal, Qt.Key.Key_Home)
    qapp.processEvents()
    assert cal._focused_date == QDate(2026, 1, 19)
    QTest.keyClick(cal, Qt.Key.Key_End)
    qapp.processEvents()
    assert cal._focused_date == QDate(2026, 1, 25)

    selected: list[QDate] = []
    cal.date_clicked.connect(selected.append)
    QTest.keyClick(cal, Qt.Key.Key_Return)
    qapp.processEvents()
    assert selected == [QDate(2026, 1, 25)]

    navigated: list[str] = []
    cal.navigate_next.connect(lambda: navigated.append("next"))
    QTest.keyClick(cal, Qt.Key.Key_PageDown)
    qapp.processEvents()
    assert navigated == ["next"]
    assert cal._pending_focus_date == QDate(2026, 2, 25)

    vm = build_default_view_model(2026, 3, 1)
    vm.view_mode = "months"
    vm.months = [
        CalendarMonthInfo(2026, m, f"M{m}", is_available=True) for m in range(1, 13)
    ]
    cal.update_view(vm)
    months_rows = (
        node.regions[0].rows()
        if callable(node.regions[0].rows)
        else node.regions[0].rows
    )
    assert len(months_rows) == 4 and all(len(row) == 3 for row in months_rows)
    _focus(qapp, cal)
    QTest.keyClick(cal, Qt.Key.Key_End)
    qapp.processEvents()
    assert cal._focused_month_index == 11


# ---------------------------------------------------------------------------
# Overlays / dialogs / inspector Escape
# ---------------------------------------------------------------------------


def test_top_level_overlay_escape_uses_popup_layer_close_callback(qapp, qtbot):
    host = _host(qtbot)
    overlay = TopLevelInWindowOverlay(host)
    child = Button(text="Any")
    overlay.add_widget(child, key="any")
    dismissed: list[int] = []
    overlay.dismissed.connect(lambda: dismissed.append(1))

    overlay.show_overlay()
    qapp.processEvents()
    mgr = NavigationManager.get_instance()
    node = mgr.top_layer
    assert node is not None and node.owner is overlay and node.kind == "popup"

    QTest.keyClick(overlay, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert dismissed == [1]
    assert not overlay.isVisible()
    assert mgr.top_layer is None or mgr.top_layer.owner is not overlay


def test_top_level_overlay_without_close_on_escape_uses_modal_layer(qapp, qtbot):
    host = _host(qtbot)
    overlay = TopLevelInWindowOverlay(host, close_on_escape=False)
    overlay.add_widget(Button(text="Any"), key="any")
    overlay.show_overlay()
    qapp.processEvents()
    mgr = NavigationManager.get_instance()
    node = mgr.top_layer
    assert node is not None and node.owner is overlay and node.kind == "modal"
    QTest.keyClick(overlay, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert overlay.isVisible(), "close_on_escape=False must not dismiss on Escape"
    overlay.dismiss()


def test_text_input_dialog_escape_uses_popup_layer(qapp, qtbot):
    dialog = TextInputDialog(None, "Title", "Prompt", "start")
    qtbot.addWidget(dialog)
    dialog.show()
    qapp.processEvents()
    mgr = NavigationManager.get_instance()
    node = mgr.top_layer
    assert node is not None and node.owner is dialog and node.kind == "popup"
    QTest.keyClick(dialog.field, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert dialog.result() == dialog.DialogCode.Rejected
    assert not dialog.isVisible()


def test_inspector_escape_yields_to_canonical_top_layer(qapp, qtbot):
    from sli_ui_toolkit.ui.inspector.controller import InspectorController as _Ctrl
    from sli_ui_toolkit.ui.inspector.view import InspectorWindow as _Win

    tm = ThemeManager.get_instance()
    tm.register_palettes(
        {"accent": "#0078d4", "dialog.text": "#111111"},
        {"accent": "#0096ff", "dialog.text": "#dddddd"},
    )
    tm.set_theme("light", qapp)
    host = _host(qtbot)
    trigger = Button(text="x")
    trigger.setParent(host)
    trigger.setGeometry(10, 10, 80, 28)
    trigger.show()
    win = _Win()
    ctrl = _Ctrl(qapp, win, tm)
    popup = QWidget(host)
    popup.setGeometry(20, 20, 120, 80)
    popup.show()
    qapp.processEvents()
    mgr = NavigationManager.get_instance()
    try:
        ctrl._select_widget(trigger, global_pos=QPoint(0, 0))
        assert ctrl._committed_widget is trigger
        win.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        win.setFocus()
        qapp.processEvents()
        mgr.push_layer(popup, kind="popup")
        esc = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier
        )
        # The popup layer owns Escape; the inspector base action does not run.
        assert mgr.eventFilter(win, esc) is True
        assert mgr.top_layer is None or mgr.top_layer.owner is not popup
        assert ctrl._committed_widget is trigger
        # With the popup gone, the inspector's declared base on_escape runs.
        assert mgr.eventFilter(win, esc) is True
        assert ctrl._committed_widget is None
    finally:
        ctrl.shutdown()
        win.deleteLater()
        tm.set_theme("light", qapp)
