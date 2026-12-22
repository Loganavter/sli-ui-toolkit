"""Per-instance token overrides across the audited widget families.

Each test constructs two sibling instances, overrides one key the widget
actually paints, renders both, and checks the overridden instance alone follows
the override; clearing it restores the palette and ``ThemeManager.set_color``
still updates both.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QDate, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager

OVERRIDE = QColor("#ff8800")
SET_COLOR = QColor("#00c8ff")


@pytest.fixture(autouse=True)
def _palettes(qapp):
    tm = ThemeManager.get_instance()
    tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    tm.set_theme("light", qapp, await_ripples=False)
    tm._flush_pending_theme()  # type: ignore[attr-defined]
    yield tm
    tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    tm.set_theme("light", qapp, await_ripples=False)
    tm._flush_pending_theme()  # type: ignore[attr-defined]


def _render(widget: QWidget) -> QImage:
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    widget.render(image)
    return image


def _count(image: QImage, colour: QColor, tolerance: int = 20) -> int:
    target = colour
    found = 0
    for y in range(0, image.height(), 1):
        for x in range(0, image.width(), 1):
            pixel = image.pixelColor(x, y)
            if pixel.alpha() == 0:
                continue
            if (
                abs(pixel.red() - target.red()) <= tolerance
                and abs(pixel.green() - target.green()) <= tolerance
                and abs(pixel.blue() - target.blue()) <= tolerance
            ):
                found += 1
    return found


def _assert_override(sibling: QWidget, over: QWidget, token: str, tm: ThemeManager) -> None:
    over.set_token_overrides({token: OVERRIDE})
    assert _count(_render(over), OVERRIDE) > 0, f"{token} override did not reach the paint"
    assert _count(_render(sibling), OVERRIDE) == 0, "override leaked to the sibling"
    over.clear_token_overrides()
    assert _count(_render(over), OVERRIDE) == 0
    tm.set_color(token, SET_COLOR)
    assert _count(_render(over), SET_COLOR) > 0, "set_color did not update the cleared widget"
    assert _count(_render(sibling), SET_COLOR) > 0, "set_color did not update the sibling"


def _show(qtbot, widget: QWidget, width: int, height: int) -> QWidget:
    qtbot.addWidget(widget)
    widget.resize(width, height)
    widget.show()
    qtbot.waitExposed(widget)
    return widget


def test_custom_group_widget_override(qapp, qtbot):
    from sli_ui_toolkit.widgets import CustomGroupWidget

    group = CustomGroupWidget("Legend", caption="top")
    sibling = _show(qtbot, CustomGroupWidget("Legend", caption="top"), 240, 120)
    over = _show(qtbot, group, 240, 120)
    _assert_override(sibling, over, "dialog.border", ThemeManager.get_instance())


def test_image_label_override(qapp, qtbot):
    from sli_ui_toolkit.ui.widgets.atomic.image_label import ImageLabel

    sibling = ImageLabel(background_token="surface.background")
    over = ImageLabel(background_token="surface.background")
    _show(qtbot, sibling, 80, 60)
    _show(qtbot, over, 80, 60)
    _assert_override(sibling, over, "surface.background", ThemeManager.get_instance())


def test_loading_spinner_override(qapp, qtbot):
    from sli_ui_toolkit.widgets import LoadingSpinner

    sibling = LoadingSpinner()
    over = LoadingSpinner()
    _show(qtbot, sibling, 40, 40)
    _show(qtbot, over, 40, 40)
    _assert_override(sibling, over, "accent", ThemeManager.get_instance())


def test_label_and_text_override(qapp, qtbot):
    from sli_ui_toolkit.ui.widgets.atomic.text_labels import Label
    from sli_ui_toolkit.widgets import Text

    sibling = Label("Override", color_token="label.text")
    over = Label("Override", color_token="label.text")
    _show(qtbot, sibling, 160, 36)
    _show(qtbot, over, 160, 36)
    _assert_override(sibling, over, "label.text", ThemeManager.get_instance())

    sibling_text = Text("Override", color_token="label.text")
    over_text = Text("Override", color_token="label.text")
    _show(qtbot, sibling_text, 160, 36)
    _show(qtbot, over_text, 160, 36)
    _assert_override(sibling_text, over_text, "label.text", ThemeManager.get_instance())


def test_rich_text_engine_override(qapp, qtbot):
    from sli_ui_toolkit.widgets import Text

    sibling = Text("Body paragraph text.", mode="rich")
    over = Text("Body paragraph text.", mode="rich")
    _show(qtbot, sibling, 280, 80)
    _show(qtbot, over, 280, 80)
    _assert_override(sibling, over, "label.text", ThemeManager.get_instance())


def test_surface_panel_override(qapp, qtbot):
    from sli_ui_toolkit.widgets import SurfacePanel

    sibling = SurfacePanel(background_token="surface.background", radius=6)
    over = SurfacePanel(background_token="surface.background", radius=6)
    _show(qtbot, sibling, 120, 60)
    _show(qtbot, over, 120, 60)
    _assert_override(sibling, over, "surface.background", ThemeManager.get_instance())


def test_text_list_widget_override(qapp, qtbot):
    from sli_ui_toolkit.widgets import TextListWidget

    def make():
        widget = TextListWidget(surface_token="surface.list")
        widget.addItem("one")
        widget.addItem("two")
        return widget

    sibling = _show(qtbot, make(), 180, 100)
    over = _show(qtbot, make(), 180, 100)
    _assert_override(sibling, over, "surface.list", ThemeManager.get_instance())


def test_dialog_surfaces_override(qapp, qtbot):
    from sli_ui_toolkit.widgets import MarkdownHelpDialog, MessageDialog, TextInputDialog

    sibling = MessageDialog(None, "T", "B")
    over = MessageDialog(None, "T", "B")
    _show(qtbot, sibling, 320, 180)
    _show(qtbot, over, 320, 180)
    _assert_override(sibling, over, "dialog.background", ThemeManager.get_instance())

    sibling_prompt = TextInputDialog(None, title="T", prompt="P")
    over_prompt = TextInputDialog(None, title="T", prompt="P")
    _show(qtbot, sibling_prompt, 320, 180)
    _show(qtbot, over_prompt, 320, 180)
    _assert_override(sibling_prompt, over_prompt, "dialog.background", ThemeManager.get_instance())

    sibling_help = MarkdownHelpDialog()
    over_help = MarkdownHelpDialog()
    _show(qtbot, sibling_help, 360, 220)
    _show(qtbot, over_help, 360, 220)
    _assert_override(sibling_help, over_help, "surface.background", ThemeManager.get_instance())


def test_custom_title_bar_override(qapp, qtbot):
    from sli_ui_toolkit import CustomTitleBar

    sibling = CustomTitleBar(title="Title")
    over = CustomTitleBar(title="Title")
    _show(qtbot, sibling, 360, CustomTitleBar.HEIGHT)
    _show(qtbot, over, 360, CustomTitleBar.HEIGHT)
    _assert_override(sibling, over, "titlebar.background", ThemeManager.get_instance())


def test_splitter_handle_override(qapp, qtbot):
    from sli_ui_toolkit.widgets import Splitter

    def make():
        splitter = Splitter(Qt.Orientation.Horizontal)
        splitter.addWidget(QWidget())
        splitter.addWidget(QWidget())
        splitter.resize(240, 80)
        return splitter

    sibling = _show(qtbot, make(), 240, 80)
    over = _show(qtbot, make(), 240, 80)
    sibling_handle = sibling.handle(1)
    over_handle = over.handle(1)
    assert sibling_handle is not None and over_handle is not None
    over.set_token_overrides({"dialog.border": OVERRIDE})
    assert _count(_render(over_handle), OVERRIDE) > 0
    assert _count(_render(sibling_handle), OVERRIDE) == 0
    over.clear_token_overrides()
    assert _count(_render(over_handle), OVERRIDE) == 0


def test_control_row_override(qapp, qtbot):
    from sli_ui_toolkit.widgets import CheckBox, ControlRow

    def make():
        return ControlRow(CheckBox("Option"), label="Label", hint="Hint")

    sibling = _show(qtbot, make(), 280, 120)
    over = _show(qtbot, make(), 280, 120)
    _assert_override(sibling, over, "dialog.text", ThemeManager.get_instance())


def test_menu_strip_override(qapp, qtbot):
    from sli_ui_toolkit.ui.widgets.composite.menustrip.widget import MenuStrip

    def make():
        strip = MenuStrip()
        strip.add_menu("File", ())
        strip.add_menu("Help", ())
        return strip

    sibling = _show(qtbot, make(), 240, 30)
    over = _show(qtbot, make(), 240, 30)
    _assert_override(sibling, over, "menu.text", ThemeManager.get_instance())


def test_base_flyout_override(qapp, qtbot):
    from sli_ui_toolkit.widgets import BaseFlyout

    host_a = _show(qtbot, QWidget(), 320, 220)
    host_b = _show(qtbot, QWidget(), 320, 220)
    sibling = BaseFlyout(host_a, attach_overlay=False)
    over = BaseFlyout(host_b, attach_overlay=False)
    _show(qtbot, sibling, 260, 160)
    _show(qtbot, over, 260, 160)
    _assert_override(sibling, over, "surface.background", ThemeManager.get_instance())


def test_context_menu_rows_override(qapp, qtbot):
    from sli_ui_toolkit.ui.widgets.composite.context_menu.rows import (
        ContextMenuRow,
        SectionTitleRow,
        SeparatorRow,
    )
    from sli_ui_toolkit.ui.widgets.composite.context_menu.models import ContextMenuAction

    sibling_title = SectionTitleRow("Section", None)
    over_title = SectionTitleRow("Section", None)
    _show(qtbot, sibling_title, 180, 24)
    _show(qtbot, over_title, 180, 24)
    _assert_override(sibling_title, over_title, "menu.text", ThemeManager.get_instance())

    sibling_sep = SeparatorRow(None)
    over_sep = SeparatorRow(None)
    _show(qtbot, sibling_sep, 180, 9)
    _show(qtbot, over_sep, 180, 9)
    _assert_override(sibling_sep, over_sep, "separator.color", ThemeManager.get_instance())

    action = ContextMenuAction("copy", "Copy")
    sibling_row = ContextMenuRow(action, check_gutter=12, parent=None)
    over_row = ContextMenuRow(action, check_gutter=12, parent=None)
    _show(qtbot, sibling_row, 180, 32)
    _show(qtbot, over_row, 180, 32)
    _assert_override(sibling_row, over_row, "menu.text", ThemeManager.get_instance())


def test_simple_options_flyout_row_override(qapp, qtbot):
    from sli_ui_toolkit.ui.widgets.composite.simple_options_flyout.row import _SimpleRow
    from sli_ui_toolkit.ui.managers.ui_font import ui_font

    def make():
        return _SimpleRow(0, "Choice", False, 36, ui_font())

    sibling = _show(qtbot, make(), 180, 36)
    over = _show(qtbot, make(), 180, 36)
    _assert_override(sibling, over, "list_item.background.normal", ThemeManager.get_instance())


def test_list_panel_override(qapp, qtbot):
    from sli_ui_toolkit.ui.widgets.composite.list_panel import ListPanel

    def make():
        return ListPanel(
            list_num=0,
            item_height=36,
            item_font=None,
            get_current_index=lambda n: -1,
            on_item_selected=lambda *a: None,
            on_item_context_menu=lambda *a: None,
            on_reorder=lambda *a: None,
            on_move_between_lists=lambda *a: None,
            on_update_drop_indicator=lambda *a: None,
            on_clear_drop_indicator=lambda *a: None,
        )

    sibling = _show(qtbot, make(), 240, 220)
    over = _show(qtbot, make(), 240, 220)
    _assert_override(sibling, over, "surface.background", ThemeManager.get_instance())


def test_icon_list_widget_override(qapp, qtbot):
    from sli_ui_toolkit.ui.widgets.composite.sidebar_nav_list.widget import IconListWidget

    def make():
        widget = IconListWidget()
        widget.add_item("One")
        widget.add_item("Two")
        return widget

    sibling = _show(qtbot, make(), 200, 180)
    over = _show(qtbot, make(), 200, 180)
    _assert_override(sibling, over, "surface.background", ThemeManager.get_instance())


def test_console_view_and_process_console_override(qapp, qtbot):
    from sli_ui_toolkit.ui.widgets.composite.console_view import ConsoleView
    from sli_ui_toolkit.ui.widgets.composite.process_console_widget import ProcessConsoleWidget

    def make():
        view = ConsoleView()
        view.append("console line")
        return view

    sibling = _show(qtbot, make(), 300, 140)
    over = _show(qtbot, make(), 300, 140)
    _assert_override(sibling, over, "surface.background", ThemeManager.get_instance())

    sibling_proc = ProcessConsoleWidget()
    over_proc = ProcessConsoleWidget()
    _show(qtbot, sibling_proc, 300, 160)
    _show(qtbot, over_proc, 300, 160)
    _assert_override(sibling_proc, over_proc, "surface.background", ThemeManager.get_instance())

    from sli_ui_toolkit.ui.widgets.composite.log_console_widget import LogConsoleWidget

    def make_log():
        log = LogConsoleWidget()
        log.append_info("log line")
        return log

    sibling_log = _show(qtbot, make_log(), 300, 140)
    over_log = _show(qtbot, make_log(), 300, 140)
    _assert_override(sibling_log, over_log, "dialog.text", ThemeManager.get_instance())


def test_calendar_widget_override(qapp, qtbot):
    from sli_ui_toolkit.ui.widgets.composite.calendar_widget.widget import CalendarWidget
    from sli_ui_toolkit.ui.widgets.composite.calendar_widget.models import build_default_view_model

    def make():
        cal = CalendarWidget()
        cal.update_view(build_default_view_model(2026, 11))
        return cal

    sibling = _show(qtbot, make(), 320, 300)
    over = _show(qtbot, make(), 320, 300)
    _assert_override(sibling, over, "surface.background", ThemeManager.get_instance())


def test_toast_widgets_override(qapp, qtbot):
    from sli_ui_toolkit.widgets import ToastNotification, ToastProgressBar

    def make_bar():
        bar = ToastProgressBar()
        bar.setValue(50)
        return bar

    sibling_bar = _show(qtbot, make_bar(), 200, 6)
    over_bar = _show(qtbot, make_bar(), 200, 6)
    _assert_override(sibling_bar, over_bar, "toast.progress.fill", ThemeManager.get_instance())

    host_a = _show(qtbot, QWidget(), 360, 240)
    host_b = _show(qtbot, QWidget(), 360, 240)
    sibling_toast = ToastNotification(host_a)
    over_toast = ToastNotification(host_b)
    sibling_toast.show_message("Hello", max_width=300, duration=0)
    over_toast.show_message("Hello", max_width=300, duration=0)
    _assert_override(sibling_toast, over_toast, "surface.background", ThemeManager.get_instance())


def test_dialog_shell_surface_widgets_override(qapp, qtbot):
    from sli_ui_toolkit.widgets import SidebarDialogShell

    sibling = SidebarDialogShell(footer_separator=True)
    over = SidebarDialogShell(footer_separator=True)
    _show(qtbot, sibling, 320, 220)
    _show(qtbot, over, 320, 220)
    over.set_token_overrides({"surface.background": OVERRIDE, "dialog.border": OVERRIDE})
    assert _count(_render(over.content_area), OVERRIDE) > 0
    assert _count(_render(sibling.content_area), OVERRIDE) == 0
    assert _count(_render(over.footer_separator), OVERRIDE) > 0
    assert _count(_render(sibling.footer_separator), OVERRIDE) == 0
    over.clear_token_overrides()
    assert _count(_render(over.content_area), OVERRIDE) == 0
    assert _count(_render(over.footer_separator), OVERRIDE) == 0


def test_top_tab_bar_and_adaptive_tab_strip_override(qapp, qtbot):
    from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.host import TopTabHost
    from sli_ui_toolkit.widgets import AdaptiveTabStrip, CloseButtonPolicy

    def make_host():
        host = TopTabHost(painted_tabs=True)
        host.addTab(QWidget(), "One")
        host.addTab(QWidget(), "Two")
        return host

    sibling_host = _show(qtbot, make_host(), 420, 260)
    over_host = _show(qtbot, make_host(), 420, 260)
    over_bar = over_host.tab_bar
    sibling_bar = sibling_host.tab_bar
    over_host.set_token_overrides({"surface.background": OVERRIDE})
    assert _count(_render(over_bar), OVERRIDE) > 0
    assert _count(_render(sibling_bar), OVERRIDE) == 0
    over_host.clear_token_overrides()
    assert _count(_render(over_bar), OVERRIDE) == 0

    def make_strip():
        strip = AdaptiveTabStrip(add_icon="add", close_icon="close", close_policy=CloseButtonPolicy.ALL)
        strip.addTab("One")
        strip.addTab("Two")
        return strip

    sibling_strip = _show(qtbot, make_strip(), 360, 80)
    over_strip = _show(qtbot, make_strip(), 360, 80)
    over_strip.set_token_overrides({"surface.list": OVERRIDE})
    assert _count(_render(over_strip.tab_bar), OVERRIDE) > 0
    assert _count(_render(sibling_strip.tab_bar), OVERRIDE) == 0
    over_strip.clear_token_overrides()
    assert _count(_render(over_strip.tab_bar), OVERRIDE) == 0


def test_tile_deck_and_sunburst_override(qapp, qtbot):
    from sli_ui_toolkit.ui.widgets.composite.deck import TileDeck
    from sli_ui_toolkit.ui.widgets.composite.sunburst_chart.chart_widget import SunburstChartWidget

    def make_tile():
        deck = TileDeck()
        deck.set_animated(False)
        tile = deck.add_tile("a", title="Tile", detail="1x")
        deck.resize(260, 260)
        return deck, tile

    sibling_deck, sibling_tile = make_tile()
    over_deck, over_tile = make_tile()
    _show(qtbot, sibling_deck, 260, 260)
    _show(qtbot, over_deck, 260, 260)
    over_tile.set_token_overrides({"surface.background": OVERRIDE})
    assert _count(_render(over_tile), OVERRIDE) > 0
    assert _count(_render(sibling_tile), OVERRIDE) == 0
    over_tile.clear_token_overrides()

    sibling_chart = SunburstChartWidget()
    over_chart = SunburstChartWidget()
    _show(qtbot, sibling_chart, 220, 220)
    _show(qtbot, over_chart, 220, 220)
    _assert_override(sibling_chart, over_chart, "dialog.background", ThemeManager.get_instance())


def test_timeline_widget_override(qapp, qtbot):
    from sli_ui_toolkit.widgets import TimelineWidget
    from sli_ui_toolkit.ui.widgets.composite.timeline_widget import theme as timeline_theme

    sibling = _show(qtbot, TimelineWidget(), 420, 220)
    over = _show(qtbot, TimelineWidget(), 420, 220)
    over.set_token_overrides({"accent": OVERRIDE})
    assert timeline_theme.build_theme_colors(over)["accent"] == OVERRIDE
    assert timeline_theme.build_theme_colors(sibling)["accent"] != OVERRIDE
    assert _render(over) != _render(sibling)
    over.clear_token_overrides()
    assert timeline_theme.build_theme_colors(over)["accent"] != OVERRIDE


def test_drag_drop_overlay_override(qapp, qtbot):
    from sli_ui_toolkit.ui.widgets.overlays.drag_drop_overlay import DragDropOverlay

    host_a = _show(qtbot, QWidget(), 240, 180)
    host_b = _show(qtbot, QWidget(), 240, 180)
    sibling = DragDropOverlay(host_a)
    over = DragDropOverlay(host_b)
    _show(qtbot, sibling, 200, 120)
    _show(qtbot, over, 200, 120)
    sibling.set_overlay_state(True, QRect(0, 0, 200, 120), text1="Drop")
    over.set_overlay_state(True, QRect(0, 0, 200, 120), text1="Drop")
    _assert_override(sibling, over, "accent", ThemeManager.get_instance())


def test_text_scroll_area_override(qapp, qtbot):
    from sli_ui_toolkit.ui.widgets.composite import TextScrollArea

    sibling = TextScrollArea("hello")
    over = TextScrollArea("hello")
    _show(qtbot, sibling, 240, 120)
    _show(qtbot, over, 240, 120)
    _assert_override(sibling, over, "separator.color", ThemeManager.get_instance())
