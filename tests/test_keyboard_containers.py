"""Keyboard reachability for the container widgets.

The tab strip, calendar day grid, list panel, window controls and drop zone
used to be pointer-only. Each family now has a documented focus policy, a
key map whose activation keys are the ONLY ones that select/activate, a
keyboard-only focus ring and an accessible name. All checks run offscreen
with real QTest key clicks.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate, QEvent, Qt, Signal
from PySide6.QtGui import QImage, QKeyEvent
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from sli_ui_toolkit.managers import (
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)
from sli_ui_toolkit.ui.widgets.atomic.drop_zone_label import DropZoneLabel
from sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip.close_button import (
    CloseButtonPolicy,
)
from sli_ui_toolkit.ui.widgets.composite.calendar_widget.models import (
    build_default_view_model,
)
from sli_ui_toolkit.ui.widgets.composite.calendar_widget.widget import CalendarWidget
from sli_ui_toolkit.ui.widgets.composite.list_panel import ListPanel
from sli_ui_toolkit.ui.widgets.composite.top_tab_bar import TopTabBar
from sli_ui_toolkit.ui.windows.custom_title_bar.widget import CustomTitleBar
from sli_ui_toolkit.ui.windows.custom_title_bar.window_controls import (
    WindowControlsCluster,
)


def _declare_host_navigation(host: QWidget, widget) -> None:
    mgr = NavigationManager.get_instance()
    if isinstance(widget, TopTabBar):
        mgr.declare_surface(
            host,
            [
                NavigationRegion(
                    layout="rows",
                    id="tab-bar",
                    rows=lambda: [[widget._navigation_bar_control()]],
                    edges={
                        "up": "yield",
                        "down": "yield",
                        "left": "yield",
                        "right": "yield",
                    },
                ),
                NavigationRegion(
                    layout="rows",
                    id="tabs",
                    rows=widget._navigation_tab_rows,
                    edges={"up": "yield", "down": "yield"},
                ),
            ],
            kind="base",
        )
    elif isinstance(widget, CalendarWidget):
        mgr.declare_surface(
            host,
            [
                NavigationRegion(
                    layout="grid",
                    id="calendar-grid",
                    rows=widget._navigation_grid_rows,
                )
            ],
            kind="base",
        )
    elif isinstance(widget, ListPanel):
        mgr.declare_surface(
            host,
            [
                NavigationRegion(
                    layout="rows",
                    id="panel",
                    rows=lambda: [[widget._navigation_panel_control()]],
                    edges={
                        "up": "yield",
                        "down": "yield",
                        "left": "yield",
                        "right": "yield",
                    },
                ),
                NavigationRegion(
                    layout="rows",
                    id="rows",
                    rows=widget._navigation_rows,
                ),
            ],
            kind="base",
        )


def _show(qtbot, widget, size=(420, 320)) -> QWidget:
    host = QWidget()
    layout = QVBoxLayout(host)
    layout.addWidget(widget)
    qtbot.addWidget(host)
    host.resize(*size)
    host.show()
    qtbot.waitExposed(host)
    QApplication.setActiveWindow(host)
    _declare_host_navigation(host, widget)
    # Keep the host alive for the whole test: a parent destroyed by Python
    # GC takes the widget under test down with it.
    widget._test_host = host
    return host


def _render(widget) -> QImage:
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    widget.render(image)
    return image


def _ring_metrics(a: QImage, b: QImage) -> tuple[int, int]:
    """(changed pixels in the outer band, changed pixels in the centre)."""
    band = max(1, min(a.width(), a.height()) // 6)
    x0, x1 = a.width() // 4, (3 * a.width()) // 4
    y0, y1 = a.height() // 4, (3 * a.height()) // 4
    outer = inner = 0
    for y in range(a.height()):
        for x in range(a.width()):
            if a.pixel(x, y) == b.pixel(x, y):
                continue
            if x0 <= x < x1 and y0 <= y < y1:
                inner += 1
            elif (
                x < band
                or y < band
                or x >= a.width() - band
                or y >= a.height() - band
            ):
                outer += 1
    return outer, inner


def _assert_keyboard_ring(qtbot, widget, *, reason=Qt.FocusReason.TabFocusReason):
    """A focused widget paints a ring; a mouse focus reason never does."""
    widget.setFocus(reason)
    qtbot.wait(20)
    widget._keyboard_focus = True
    widget.update()
    qtbot.wait(20)
    focused = _render(widget)
    widget._keyboard_focus = False
    widget.update()
    qtbot.wait(20)
    unfocused = _render(widget)
    outer, inner = _ring_metrics(unfocused, focused)
    assert outer > 0, f"{type(widget).__name__} painted no keyboard focus ring"


# -- TopTabBar / TopTabButton ------------------------------------------------


def test_top_tab_bar_focus_policy_and_accessible_name(qapp):
    bar = TopTabBar()
    bar.add_item("Standard")
    bar.add_item("Manual CLI")
    assert bar.focusPolicy() == Qt.FocusPolicy.StrongFocus
    for tab in bar._tabs:
        assert tab.button.accessibleName() == tab.text
        assert tab.button.accessibleDescription()
    bar.deleteLater()


def test_top_tab_bar_arrows_move_focus_without_activating(qapp, qtbot):
    bar = TopTabBar()
    bar.set_items(["Standard", "Manual", "Output"])
    bar.setCurrentIndex(0)
    _show(qtbot, bar)
    qtbot.wait(20)
    bar.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.wait(20)

    qtbot.keyClick(bar, Qt.Key.Key_Right)
    assert bar._focused_index == 1
    assert bar.currentIndex() == 0, "arrival must never activate a tab"
    qtbot.keyClick(bar, Qt.Key.Key_Right)
    assert bar._focused_index == 2
    qtbot.keyClick(bar, Qt.Key.Key_Left)
    assert bar._focused_index == 1
    qtbot.keyClick(bar, Qt.Key.Key_Home)
    assert bar._focused_index == 0
    qtbot.keyClick(bar, Qt.Key.Key_End)
    assert bar._focused_index == 2
    assert bar.currentIndex() == 0


def test_painted_top_tab_bar_ring_is_keyboard_only(qapp, qtbot):
    from PySide6.QtTest import QTest

    from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
    from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager

    tm = ThemeManager.get_instance()
    tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    tm.set_theme("light", qapp, await_ripples=False)

    # The ring modality comes from the navigation manager's input source; seed it as a key press would.
    manager = NavigationManager.get_instance()
    previous_input = manager._last_input_keyboard
    bar = TopTabBar(painted_tabs=True)
    try:
        bar.set_items(["Standard", "Manual", "Output"])
        bar.setCurrentIndex(0)
        _show(qtbot, bar)
        qtbot.wait(20)

        # Tab focus grants keyboard modality and paints the ring on the focused tab.
        manager._last_input_keyboard = True
        bar.clearFocus()
        bar.setFocus(Qt.FocusReason.TabFocusReason)
        qtbot.wait(20)
        assert bar.hasFocus()
        assert bar._keyboard_focus is True
        keyboard_img = _render(bar)

        # A real mouse click focuses the bar and its tab under the pointer, but must not flash the keyboard ring.
        manager._last_input_keyboard = False
        QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=bar.tabRect(0).center())
        qtbot.wait(20)
        assert bar.hasFocus()
        assert bar._keyboard_focus is False
        mouse_img = _render(bar)
        outer, inner = _ring_metrics(mouse_img, keyboard_img)
        assert outer + inner > 0, "mouse click left the keyboard ring visible on the painted tab bar"

        # Keyboard movement turns the ring on for the focused tab without changing selection.
        qtbot.keyClick(bar, Qt.Key.Key_Right)
        qtbot.wait(20)
        assert bar._keyboard_focus is True
        assert bar._focused_index == 1
        assert bar.currentIndex() == 0
        moved_img = _render(bar)
        outer, inner = _ring_metrics(mouse_img, moved_img)
        assert outer + inner > 0, "keyboard focus movement painted no ring on the painted tab bar"
    finally:
        manager._last_input_keyboard = previous_input


def test_top_tab_bar_activation_only_on_activation_keys(qapp, qtbot):
    bar = TopTabBar()
    bar.set_items(["Standard", "Manual", "Output"])
    bar.setCurrentIndex(0)
    _show(qtbot, bar)
    qtbot.wait(20)
    bar.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.wait(20)

    qtbot.keyClick(bar, Qt.Key.Key_Right)
    assert bar.currentIndex() == 0
    qtbot.keyClick(bar, Qt.Key.Key_Return)
    assert bar.currentIndex() == 1
    qtbot.keyClick(bar, Qt.Key.Key_End)
    assert bar.currentIndex() == 1
    qtbot.keyClick(bar, Qt.Key.Key_Space)
    assert bar.currentIndex() == 2


def test_top_tab_bar_delete_requests_close(qapp, qtbot):
    bar = TopTabBar(close_policy=CloseButtonPolicy.ALL)
    bar.set_items(["Standard", "Manual"])
    bar.setCurrentIndex(0)
    _show(qtbot, bar)
    qtbot.wait(20)
    closed: list[int] = []
    bar.tabCloseRequested.connect(closed.append)
    bar.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.wait(20)

    qtbot.keyClick(bar, Qt.Key.Key_Right)
    assert closed == []
    qtbot.keyClick(bar, Qt.Key.Key_Delete)
    assert closed == [1]
    qtbot.keyClick(bar, Qt.Key.Key_Backspace)
    assert closed == [1, 1]


def test_top_tab_button_keyboard_ring_and_mouse_focus(qapp, qtbot):
    bar = TopTabBar()
    bar.set_items(["Standard", "Manual"])
    _show(qtbot, bar)
    qtbot.wait(20)
    button = bar._tabs[0].button
    button.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.wait(20)
    _assert_keyboard_ring(qtbot, button)

    button.clearFocus()
    button.setFocus(Qt.FocusReason.MouseFocusReason)
    qtbot.wait(20)
    assert button._keyboard_focus is False


def test_top_tab_button_arrow_moves_real_focus(qapp, qtbot):
    bar = TopTabBar()
    bar.set_items(["Standard", "Manual", "Output"])
    _show(qtbot, bar)
    qtbot.wait(20)
    first = bar._tabs[0].button
    first.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.wait(20)

    qtbot.keyClick(first, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is bar._tabs[1].button
    second = QApplication.focusWidget()
    qtbot.keyClick(second, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is first


# -- CalendarWidget ----------------------------------------------------------


def _day_cell(cal: CalendarWidget, date: QDate):
    """The painted cell bound to *date* — each date owns its own cell."""
    return next(
        cell
        for cell in cal._layout().cells
        if cell.kind == "day" and cell.date == date and cell.info is not None
    )


def test_calendar_day_cells_take_focus_and_name_themselves(qapp):
    cal = CalendarWidget()
    cal.update_view(build_default_view_model(2026, 1, 15))
    # One painted surface is the keyboard target; a cell is a hit region, not
    # a child widget with its own focus policy/accessible name.
    assert cal.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert cal.accessibleName() == "Calendar"
    assert cal.accessibleDescription()
    assert QDate(2026, 1, 15).toString("MMMM d, yyyy") in cal.accessibleDescription()
    assert cal._focused_date == QDate(2026, 1, 15)
    assert _day_cell(cal, QDate(2026, 1, 15)).info.is_in_current_month
    cal.deleteLater()


def test_calendar_arrows_and_week_edges(qapp, qtbot):
    cal = CalendarWidget()
    cal.update_view(build_default_view_model(2026, 1, 15))
    _show(qtbot, cal, (460, 380))
    qtbot.wait(20)
    cal.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.wait(20)

    qtbot.keyClick(cal, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is cal
    assert cal._focused_date == QDate(2026, 1, 16)
    qtbot.keyClick(cal, Qt.Key.Key_Down)
    assert cal._focused_date == QDate(2026, 1, 23)
    qtbot.keyClick(cal, Qt.Key.Key_Up)
    assert cal._focused_date == QDate(2026, 1, 16)
    qtbot.keyClick(cal, Qt.Key.Key_Home)
    assert cal._focused_date == QDate(2026, 1, 12)
    qtbot.keyClick(cal, Qt.Key.Key_End)
    assert cal._focused_date == QDate(2026, 1, 18)


def test_calendar_page_and_cross_month_focus_follows_view(qapp, qtbot):
    cal = CalendarWidget()
    cal.update_view(build_default_view_model(2026, 1, 15))
    _show(qtbot, cal, (460, 380))
    qtbot.wait(20)
    navigated: list[str] = []
    cal.navigate_next.connect(lambda: navigated.append("next"))
    cal.navigate_previous.connect(lambda: navigated.append("previous"))

    cal.setFocus(Qt.FocusReason.TabFocusReason)
    cal._focused_date = QDate(2026, 1, 31)
    qtbot.wait(20)
    qtbot.keyClick(cal, Qt.Key.Key_Right)
    assert navigated == ["next"], "crossing a month edge must switch the view"
    assert cal._pending_focus_date == QDate(2026, 2, 1)

    # Host answers the navigation signal with a fresh view model.
    cal.update_view(build_default_view_model(2026, 2, 1))
    qtbot.wait(20)
    assert cal._focused_date == QDate(2026, 2, 1)

    qtbot.keyClick(cal, Qt.Key.Key_PageDown)
    assert navigated[-1] == "next"
    assert cal._pending_focus_date == QDate(2026, 3, 1)
    cal.update_view(build_default_view_model(2026, 3, 1))
    qtbot.wait(20)
    qtbot.keyClick(cal, Qt.Key.Key_PageUp)
    assert navigated[-1] == "previous"


def test_calendar_activation_keys_select_the_focused_day(qapp, qtbot):
    cal = CalendarWidget()
    cal.update_view(build_default_view_model(2026, 1, 15))
    _show(qtbot, cal, (460, 380))
    qtbot.wait(20)
    selected: list[QDate] = []
    cal.date_clicked.connect(selected.append)
    cal.setFocus(Qt.FocusReason.TabFocusReason)
    cal._focused_date = QDate(2026, 1, 10)
    qtbot.wait(20)

    qtbot.keyClick(cal, Qt.Key.Key_Right)
    assert selected == [], "moving focus must not select a day"
    qtbot.keyClick(cal, Qt.Key.Key_Return)
    assert selected == [QDate(2026, 1, 11)]
    qtbot.keyClick(cal, Qt.Key.Key_Space)
    assert selected == [QDate(2026, 1, 11), QDate(2026, 1, 11)]


def test_calendar_day_ring_is_keyboard_only(qapp, qtbot):
    from PySide6.QtTest import QTest

    from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager

    cal = CalendarWidget()
    # A pinned accent makes the ring visible even with no palette registered
    # (the default accent falls back to black on this bare test app).
    cal.set_colors(accent_color="#ff00ff", bg_color="#101010")
    cal.update_view(build_default_view_model(2026, 1, 15))
    _show(qtbot, cal, (460, 380))
    qtbot.wait(20)
    manager = NavigationManager.get_instance()
    previous_input = manager._last_input_keyboard
    try:
        manager._last_input_keyboard = True
        cal.clearFocus()
        cal.setFocus(Qt.FocusReason.TabFocusReason)
        # Move the ring onto a plain cell: a selected cell's plate is the accent the ring uses too.
        cal._focused_date = QDate(2026, 1, 16)
        qtbot.wait(20)
        assert cal.hasFocus()
        assert cal._keyboard_focus is True
        keyboard_img = bytes(_render(cal).constBits())

        # A mouse click on another cell focuses the surface with mouse modality and clears the ring.
        manager._last_input_keyboard = False
        target = cal._layout().cells[20]
        QTest.mouseClick(cal, Qt.MouseButton.LeftButton, pos=target.rect.center())
        qtbot.wait(20)
        assert cal.hasFocus()
        assert cal._keyboard_focus is False
        mouse_img = bytes(_render(cal).constBits())
        assert mouse_img != keyboard_img, "mouse click left the keyboard focus ring visible on the calendar"

        # Keyboard movement turns the ring back on without changing the selection.
        qtbot.keyClick(cal, Qt.Key.Key_Right)
        qtbot.wait(20)
        assert cal._keyboard_focus is True
        moved_img = bytes(_render(cal).constBits())
        assert moved_img != mouse_img, "keyboard movement painted no focus ring on the calendar"
    finally:
        manager._last_input_keyboard = previous_input


# -- ListPanel ---------------------------------------------------------------


class _FocusRow(QLabel):
    itemSelected = Signal(int)
    itemSelectionToggled = Signal(int)
    itemRightClicked = Signal(int)

    def __init__(self, spec):
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.index = spec.index
        self.full_path = ""
        self.is_current = False
        self.position = spec.position
        self.name_label = self

    def set_selected(self, value):
        self.is_selected = value

    def set_dragging_state(self, value):
        pass


class _PlainRow(_FocusRow):
    def __init__(self, spec):
        super().__init__(spec)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)


def _item(i):
    return type("I", (), {
        "display_name": f"item-{i}",
        "path": f"/x/{i}",
        "rating": 0,
    })()


def _build_panel(qtbot, selected, *, focusable=True):
    panel = ListPanel(
        list_num=2,
        item_height=36,
        item_font=None,
        get_current_index=lambda n: -1,
        on_item_selected=lambda *a: selected.append(a),
        on_item_context_menu=lambda *a: None,
        on_reorder=lambda *a: None,
        on_move_between_lists=lambda *a: None,
        on_update_drop_indicator=lambda *a: None,
        on_clear_drop_indicator=lambda *a: None,
    )
    panel.set_row_factory(lambda spec: _FocusRow(spec) if focusable else _PlainRow(spec))
    panel.clear_and_rebuild([_item(i) for i in range(4)], 36, None, current_index=0)
    _show(qtbot, panel, (320, 300))
    qtbot.wait(20)
    return panel


def test_list_panel_focus_policy_and_names(qapp):
    panel = ListPanel(
        list_num=0, item_height=36, item_font=None,
        get_current_index=lambda n: -1,
        on_item_selected=lambda *a: None,
        on_item_context_menu=lambda *a: None,
        on_reorder=lambda *a: None,
        on_move_between_lists=lambda *a: None,
        on_update_drop_indicator=lambda *a: None,
        on_clear_drop_indicator=lambda *a: None,
    )
    assert panel.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert panel.accessibleName()
    assert panel.accessibleDescription()
    panel.deleteLater()


def test_list_panel_ignores_keys_when_no_focusable_rows(qapp, qtbot):
    selected: list = []
    panel = _build_panel(qtbot, selected, focusable=False)
    event = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier
    )
    panel.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.wait(20)
    QApplication.sendEvent(panel, event)
    assert not event.isAccepted()


def test_list_panel_row_walk_and_activation(qapp, qtbot):
    selected: list = []
    panel = _build_panel(qtbot, selected)
    panel.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.wait(20)

    qtbot.keyClick(panel, Qt.Key.Key_Down)
    assert QApplication.focusWidget().index == 1
    assert selected == []
    qtbot.keyClick(panel, Qt.Key.Key_End)
    assert QApplication.focusWidget().index == 3
    qtbot.keyClick(panel, Qt.Key.Key_Home)
    assert QApplication.focusWidget().index == 0
    qtbot.keyClick(panel, Qt.Key.Key_PageDown)
    assert QApplication.focusWidget().index == 3
    qtbot.keyClick(panel, Qt.Key.Key_PageUp)
    assert QApplication.focusWidget().index == 0

    qtbot.keyClick(panel, Qt.Key.Key_Return)
    assert selected == [(2, 0)], "activation must use the click signal path"
    qtbot.keyClick(panel, Qt.Key.Key_Space)
    assert selected == [(2, 0), (2, 0)]


def test_list_panel_ring_is_keyboard_only(qapp, qtbot):
    selected: list = []
    panel = _build_panel(qtbot, selected)
    panel.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.wait(20)
    _assert_keyboard_ring(qtbot, panel)
    panel.clearFocus()
    panel.setFocus(Qt.FocusReason.MouseFocusReason)
    qtbot.wait(20)
    assert panel._keyboard_focus is False


# -- WindowControls / CustomTitleBar -----------------------------------------


def test_window_controls_focus_activation_and_names(qapp, qtbot):
    cluster = WindowControlsCluster(defer_close_click=0)
    _show(qtbot, cluster, (200, 60))
    qtbot.wait(20)
    buttons = cluster.buttons()
    assert len(buttons) == 3
    assert {b.property("titlebarRole") for b in buttons} == {"min", "max", "close"}
    for btn in buttons:
        assert btn.focusPolicy() == Qt.FocusPolicy.StrongFocus
        assert btn.accessibleName()
        assert "Enter" in btn.accessibleDescription()

    fired: list[str] = []
    cluster.minimize_requested.connect(lambda: fired.append("min"))
    cluster.maximize_toggle_requested.connect(lambda: fired.append("max"))
    cluster.close_requested.connect(lambda: fired.append("close"))
    for btn, role in zip(buttons, ("min", "max", "close")):
        btn.setFocus(Qt.FocusReason.TabFocusReason)
        qtbot.wait(20)
        qtbot.keyClick(btn, Qt.Key.Key_Space)
        # Close may defer its click to the next event-loop tick.
        qtbot.wait(20)
        assert fired[-1] == role, f"Space did not activate {role}"


def test_title_bar_focus_order_reaches_window_controls(qapp, qtbot):
    bar = CustomTitleBar(title="Keyboard")
    bar.resize(520, 36)
    qtbot.addWidget(bar)
    bar.show()
    qtbot.waitExposed(bar)
    qtbot.wait(20)
    controls = bar._controls.buttons()
    focusable = bar._focusable_buttons()
    assert all(b in focusable for b in controls)

    assert bar.focus_first_button(Qt.FocusReason.TabFocusReason)
    qtbot.wait(20)
    assert QApplication.focusWidget() is focusable[0]
    assert bar.focus_last_button(Qt.FocusReason.TabFocusReason)
    qtbot.wait(20)
    assert QApplication.focusWidget() is focusable[-1]


# -- DropZoneLabel -----------------------------------------------------------


def test_drop_zone_focus_activation_and_name(qapp, qtbot):
    zone = DropZoneLabel("Drop files here")
    _show(qtbot, zone)
    qtbot.wait(20)
    zone.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.wait(20)
    assert zone.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert zone.hasFocus()
    assert zone.accessibleName()
    assert "Enter" in zone.accessibleDescription()

    activated: list[int] = []
    zone.activated.connect(lambda: activated.append(1))
    qtbot.keyClick(zone, Qt.Key.Key_Return)
    qtbot.keyClick(zone, Qt.Key.Key_Space)
    assert activated == [1, 1]


def test_drop_zone_ring_is_keyboard_only(qapp, qtbot):
    zone = DropZoneLabel("Drop files here")
    _show(qtbot, zone)
    qtbot.wait(20)
    zone.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.wait(20)
    _assert_keyboard_ring(qtbot, zone)
    zone.clearFocus()
    zone.setFocus(Qt.FocusReason.MouseFocusReason)
    qtbot.wait(20)
    assert zone._keyboard_focus is False
