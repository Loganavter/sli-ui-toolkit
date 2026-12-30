"""Exact accessible-description parity for the three roving-focus composites.

The helper owns the prefix/legend composition; these tests pin the literal
strings on real widgets in rest and focused states so a dedupe cannot shift
whitespace, punctuation or order.
"""

from __future__ import annotations

from PySide6.QtCore import QDate

from sli_ui_toolkit.ui.widgets.composite.calendar_widget.models import (
    CalendarMonthInfo,
    CalendarYearInfo,
    build_default_view_model,
)
from sli_ui_toolkit.ui.widgets.helpers.accessibility import (
    install_roving_accessible_description,
    update_roving_accessible_description,
)
from sli_ui_toolkit.widgets import (
    CalendarWidget,
    ContextMenuAction,
    MenuStrip,
    MenuStripMenu,
    TopTabBar,
)

TAB_LEGEND = (
    "Left and Right move between tabs, Home and End jump to the ends, "
    "Enter or Space selects the focused tab, Delete closes it."
)
MENU_LEGEND = (
    "Left and Right move between menu triggers, Down or Enter opens the "
    "focused menu, Escape closes it."
)
CALENDAR_LEGEND = (
    "Arrows move by day, Page Up and Page Down by month, Home and End "
    "by week edge. Enter or Space selects the focused day."
)


def test_helper_installs_legend_and_composes_prefix(qapp):
    from PySide6.QtWidgets import QWidget

    widget = QWidget()
    install_roving_accessible_description(widget, "Use arrows. ")
    assert widget.accessibleDescription() == "Use arrows. "
    assert widget._base_accessible_description == "Use arrows. "

    update_roving_accessible_description(widget, "Focused item", "Alpha")
    assert widget.accessibleDescription() == "Focused item: Alpha. Use arrows. "
    update_roving_accessible_description(widget, "Focused item", "")
    assert widget.accessibleDescription() == "Use arrows. "
    widget.deleteLater()


def test_top_tab_bar_accessible_description_parity(qapp):
    bar = TopTabBar()
    assert bar.accessibleName() == "Tabs"
    assert bar.accessibleDescription() == TAB_LEGEND

    bar.add_item("Standard")
    bar.add_item("Manual")
    bar._set_focused_index(0)
    assert bar.accessibleDescription() == "Focused tab: Standard. " + TAB_LEGEND

    bar._set_focused_index(1)
    assert bar.accessibleDescription() == "Focused tab: Manual. " + TAB_LEGEND

    bar.setTabText(1, "CLI")
    bar._update_accessible_description()
    assert bar.accessibleDescription() == "Focused tab: CLI. " + TAB_LEGEND
    bar.deleteLater()


def test_menu_strip_accessible_description_parity(qapp):
    strip = MenuStrip()
    assert strip.accessibleName() == "Menu strip"
    assert strip.accessibleDescription() == MENU_LEGEND

    strip.set_menus(
        [
            MenuStripMenu(
                title="File",
                entries=(ContextMenuAction("file.new", "New"),),
            ),
            MenuStripMenu(
                title="Help",
                entries=(ContextMenuAction("help.about", "About"),),
            ),
        ]
    )
    strip._set_focused_index(0)
    assert strip.accessibleDescription() == "Focused menu: File. " + MENU_LEGEND

    strip._set_focused_index(1)
    assert strip.accessibleDescription() == "Focused menu: Help. " + MENU_LEGEND
    strip.deleteLater()


def test_menu_strip_empty_title_suppresses_focus_prefix(qapp):
    strip = MenuStrip()
    strip.set_menus(
        [MenuStripMenu(title="", entries=(ContextMenuAction("file.new", "New"),))]
    )
    strip._set_focused_index(0)
    assert strip._triggers[0].text == ""
    assert strip.accessibleDescription() == MENU_LEGEND
    strip.deleteLater()


def test_calendar_widget_accessible_description_parity(qapp):
    cal = CalendarWidget()
    cal.resize(420, 320)
    assert cal.accessibleName() == "Calendar"
    assert cal.accessibleDescription() == CALENDAR_LEGEND

    cal.update_view(build_default_view_model(2026, 1, 15))
    expected_date = QDate(2026, 1, 15).toString("MMMM d, yyyy")
    assert cal.accessibleDescription() == f"Focused day: {expected_date}. " + CALENDAR_LEGEND

    months = build_default_view_model(2026, 1, 15)
    months.view_mode = "months"
    months.months = [CalendarMonthInfo(2026, m, f"Month{m}") for m in range(1, 13)]
    cal.update_view(months)
    assert cal.accessibleDescription() == "Focused month: Month1. " + CALENDAR_LEGEND

    years = build_default_view_model(2026, 1, 15)
    years.view_mode = "years"
    years.years = [CalendarYearInfo(2020 + i, str(2020 + i)) for i in range(12)]
    cal.update_view(years)
    assert cal.accessibleDescription() == "Focused year: 2020. " + CALENDAR_LEGEND
    cal.deleteLater()
