"""Offscreen smoke and behaviour tests for the gallery demo.

Builds the real MainWindow against the in-repo source (conftest forces src onto
sys.path) and checks: every registered page is a real GalleryPage, the theme
and language toggles retranslate the existing window, the process console runs
a bounded process instead of a shell, and every page fits the viewport at
three widths with readable, wrapping typography.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from sli_ui_toolkit.config import configure_toolkit
from sli_ui_toolkit.i18n import emit_language_changed, tr
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.widgets import (
    AdaptiveTabStrip,
    Button,
    ComboBox,
    CustomGroupWidget,
    ImageLabel,
    LogConsoleWidget,
    MenuStrip,
    ProgressBar,
    RichTextView,
    Slider,
    SunburstChartWidget,
    Switch,
    Text,
    TextListWidget,
    TextScrollArea,
    TopTabHost,
)

from demo.app import MainWindow
from demo.components import GalleryPage
from demo.i18n import I18N_ROOT
from demo.typography import BODY, CAPTION, DESCRIPTION, PAGE_SUBTITLE, PAGE_TITLE, SECTION


EXPECTED_TITLES = (
    "Home",
    "Buttons",
    "Basic Inputs",
    "ComboBoxes",
    "Labels & Text",
    "Lists & Items",
    "Composites",
    "Tabs & Layout",
    "Flyouts",
    "Dialogs",
    "Feedback",
    "Charts",
    "Console",
    "Misc",
)

SIZES = [(1100, 760), (900, 700), (1400, 900)]


@pytest.fixture(autouse=True)
def _reset_language():
    """The translation manager is a process singleton: leave it in English."""
    yield
    emit_language_changed("en")


@pytest.fixture
def window(qapp):
    widget = MainWindow()
    widget.show()
    qapp.processEvents()
    yield widget
    widget.close()
    widget.deleteLater()
    qapp.processEvents()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _page(window, title: str):
    return window._stack.widget(EXPECTED_TITLES.index(title))


def _flat_keys(pack: dict) -> dict[str, str]:
    result: dict[str, str] = {}

    def walk(node: dict, prefix: str = "") -> None:
        for key, value in node.items():
            dotted = f"{prefix}.{key}" if prefix else key
            if isinstance(value, dict):
                walk(value, dotted)
            else:
                result[dotted] = value

    walk(pack)
    return result


def _translation_packs() -> tuple[dict[str, str], dict[str, str]]:
    en = _flat_keys(json.loads((I18N_ROOT / "en" / "strings.json").read_text(encoding="utf-8")))
    ru = _flat_keys(json.loads((I18N_ROOT / "ru" / "strings.json").read_text(encoding="utf-8")))
    return en, ru


def _assert_no_horizontal_overflow(page, label: str) -> None:
    # GalleryPage is an OverlayScrollArea: both the native range and the
    # mirrored overlay thumb must be at 0, otherwise content is clipped or a
    # horizontal bar appears at the bottom of the window.
    native = page.horizontalScrollBar().maximum()
    overlay = page.custom_h_scrollbar.maximum()
    assert native == 0, f"{label}: native horizontal scrollbar maximum is {native}"
    assert overlay == 0, f"{label}: overlay horizontal scrollbar maximum is {overlay}"


@pytest.mark.parametrize("size", SIZES)
def test_pages_have_no_horizontal_overflow(window, qapp, size):
    window.resize(*size)
    qapp.processEvents()
    for index, title in enumerate(EXPECTED_TITLES):
        window._nav.setCurrentRow(index)
        qapp.processEvents()
        _assert_no_horizontal_overflow(_page(window, title), f"{title} at {size}")


@pytest.mark.parametrize("size", SIZES)
def test_home_cards_stay_inside_viewport(window, qapp, size):
    window.resize(*size)
    qapp.processEvents()
    window._nav.setCurrentRow(0)
    qapp.processEvents()
    page = _page(window, "Home")
    viewport = page.viewport()
    limit = viewport.width()
    for card in page.widget().findChildren(CustomGroupWidget):
        right = viewport.mapFromGlobal(card.mapToGlobal(card.rect().topRight())).x()
        assert right <= limit, (
            f"{size}: card {card.get_title()!r} ends at x={right}, viewport is {limit}"
        )
        assert card.minimumSizeHint().width() == 0, (
            f"{size}: card {card.get_title()!r} pins the page to {card.minimumSizeHint().width()}px"
        )


@pytest.mark.parametrize("size", SIZES)
def test_description_text_wraps_and_cards_fill_page(window, qapp, size):
    window.resize(*size)
    qapp.processEvents()
    window._nav.setCurrentRow(0)
    qapp.processEvents()
    page = _page(window, "Home")
    viewport_width = page.viewport().width()
    wrapped = [
        text for text in page.findChildren(Text)
        if text.wordWrap() and text.height() > 1
    ]
    assert wrapped, "home has no word-wrapped copy"
    for text in wrapped:
        right = page.viewport().mapFromGlobal(text.mapToGlobal(text.rect().topRight())).x()
        assert right <= viewport_width, f"{size}: wrapped text overflows its card"
    cards = [
        card for card in page.widget().findChildren(CustomGroupWidget)
        if card.sizePolicy().horizontalPolicy().name == "Expanding"
    ]
    assert cards, "home cards must expand to fill the page"
    for card in cards:
        width = page.viewport().mapFromGlobal(card.mapToGlobal(card.rect().topRight())).x()
        assert width <= viewport_width


def test_type_scale_is_consistent_across_pages(window, qapp):
    for title in EXPECTED_TITLES:
        page = _page(window, title)
        header = page._layout.itemAt(0).widget()
        assert header._pixel_size_override == PAGE_TITLE, f"{title}: page title size drifted"
        assert header._bold_override is True, f"{title}: page title must be bold"
    home = _page(window, "Home")
    subtitle = home._layout.itemAt(1).widget()
    assert subtitle._pixel_size_override == PAGE_SUBTITLE
    assert subtitle.wordWrap()
    labels = _page(window, "Labels & Text")
    samples = [t for t in labels.findChildren(Text) if t.wordWrap() is False]
    assert any(t._pixel_size_override in {BODY, CAPTION, DESCRIPTION} for t in samples)


def test_all_pages_are_real_gallery_pages(window):
    assert window._stack.count() == len(EXPECTED_TITLES)
    for index in range(window._stack.count()):
        page = window._stack.widget(index)
        assert isinstance(page, GalleryPage), (
            f"{EXPECTED_TITLES[index]} is a fallback stub, not a gallery page"
        )
        for label in page.findChildren(Text):
            assert "page failed" not in label.text()


def test_navigation_matches_page_count(window):
    assert window._nav.count() == window._stack.count()
    window._nav.setCurrentRow(EXPECTED_TITLES.index("Charts"))
    assert window._stack.currentIndex() == EXPECTED_TITLES.index("Charts")


def test_theme_toggle_updates_header_button(window, qapp):
    manager = ThemeManager.get_instance()
    manager.set_theme("light", qapp)
    qapp.processEvents()
    # Button has setText() but no public text() getter; _text is its stored label.
    assert window._theme_button._text == "Switch to Dark"

    window._theme_button.click()
    qapp.processEvents()
    assert manager.get_current_theme() == "dark"
    assert window._theme_button._text == "Switch to Light"

    window._theme_button.click()
    qapp.processEvents()
    assert manager.get_current_theme() == "light"
    assert window._theme_button._text == "Switch to Dark"


def test_language_toggle_retranslates_existing_window(window, qapp):
    assert window._nav.item(1).text() == "Buttons"
    assert window._theme_button._text == "Switch to Dark"
    home = _page(window, "Home")
    english_subtitle = tr("page.home.subtitle", "en")
    assert any(t.text() == english_subtitle for t in home.findChildren(Text))

    window._lang_ru.click()
    qapp.processEvents()
    assert window._nav.item(1).text() == "Кнопки"
    assert window._theme_button._text == "Переключить на тёмную"
    assert any(t.text() == tr("page.home.subtitle", "ru") for t in home.findChildren(Text))

    window._lang_en.click()
    qapp.processEvents()
    assert window._nav.item(1).text() == "Buttons"
    assert window._theme_button._text == "Switch to Dark"
    assert any(t.text() == english_subtitle for t in home.findChildren(Text))


def test_no_raw_translation_keys_are_visible(window, qapp):
    en, _ru = _translation_packs()
    for lang in ("en", "ru"):
        emit_language_changed(lang)
        qapp.processEvents()
        key_shape = re.compile(r"^[a-z]+(?:\.[a-z0-9_]+)+$")
        for index in range(window._stack.count()):
            page = window._stack.widget(index)
            for label in page.findChildren(Text):
                assert label.text() not in en, f"{lang}: raw key {label.text()!r}"
                assert not key_shape.match(label.text()), f"{lang}: key-shaped text {label.text()!r}"
            for button in page.findChildren(Button):
                assert button._text not in en, f"{lang}: raw key {button._text!r}"
                assert not key_shape.match(button._text), f"{lang}: key-shaped text {button._text!r}"


def test_every_used_translation_key_has_en_and_ru(window):
    en, ru = _translation_packs()
    assert en.keys() == ru.keys(), "EN/RU packs are out of sync"
    # Every dotted, lowercase string literal in demo Python is a key, whether
    # it appears as a keyword or a positional argument. Theme token names in
    # config.py / main.py share the shape but are not translation keys.
    key_re = re.compile(r'["\']([a-z]+(?:\.[a-z0-9_]+)+)["\']')
    token_prefixes = (
        "button.", "dialog.", "flyout.", "help.", "input.", "label.",
        "separator.", "shadow.", "slider.", "surface.", "switch.",
        "toast.", "tooltip.", "list_item.", "calendar.", "window.",
    )
    used: set[str] = set()
    root = Path(__file__).resolve().parent.parent / "demo"
    for source in root.rglob("*.py"):
        for match in key_re.finditer(source.read_text(encoding="utf-8")):
            literal = match.group(1)
            if not literal.startswith(token_prefixes):
                used.add(literal)
    assert used <= en.keys(), f"keys missing from both packs: {sorted(used - en.keys())}"
    assert not any("\u0400" <= ch <= "\u04ff" for value in en.values() for ch in value), (
        "Russian must live only in the ru JSON pack"
    )
    assert any("\u0400" <= ch <= "\u04ff" for value in ru.values() for ch in value)


def test_representative_widgets_on_pages(window):
    assert _page(window, "Buttons").findChildren(Button)
    assert _page(window, "Basic Inputs").findChildren(ComboBox)
    assert _page(window, "Basic Inputs").findChildren(Slider)
    assert _page(window, "Basic Inputs").findChildren(Switch)
    assert _page(window, "Labels & Text").findChildren(Text)
    assert _page(window, "Labels & Text").findChildren(TextScrollArea)
    assert _page(window, "Labels & Text").findChildren(RichTextView)
    assert _page(window, "Labels & Text").findChildren(ImageLabel)
    assert _page(window, "Lists & Items").findChildren(TextListWidget)
    assert _page(window, "Composites").findChildren(MenuStrip)
    assert _page(window, "Tabs & Layout").findChildren(TopTabHost)
    assert _page(window, "Tabs & Layout").findChildren(AdaptiveTabStrip)
    assert _page(window, "Feedback").findChildren(ProgressBar)
    assert _page(window, "Charts").findChildren(SunburstChartWidget)
    assert _page(window, "Console").findChildren(LogConsoleWidget)
    from sli_ui_toolkit.widgets import ProcessConsoleWidget
    assert _page(window, "Console").findChildren(ProcessConsoleWidget)


def test_timeline_is_not_part_of_the_demo(window):
    from sli_ui_toolkit.widgets import TimelineWidget
    for index in range(window._stack.count()):
        assert not window._stack.widget(index).findChildren(TimelineWidget)
    source = (Path(__file__).resolve().parent.parent / "demo").rglob("*.py")
    for path in source:
        text = path.read_text(encoding="utf-8")
        assert "TimelineWidget" not in text, f"{path} still references TimelineWidget"
        assert "StripBand" not in text, f"{path} still references StripBand"


def test_charts_page_uses_widget_owned_segment_labels(window, qapp):
    from PySide6.QtWidgets import QGraphicsTextItem

    from demo.pages.charts_page import _build_sunburst_segments

    page = _page(window, "Charts")
    window._nav.setCurrentRow(EXPECTED_TITLES.index("Charts"))
    qapp.processEvents()
    assert not hasattr(page, "_segment_label_items"), (
        "the demo must not add a second set of segment labels"
    )
    chart = page._chart
    segments = _build_sunburst_segments("en")
    text_items = [item for item in chart.scene.items() if isinstance(item, QGraphicsTextItem)]
    # One label per segment (owned by its segment item) plus two center items.
    child_labels = [item for item in text_items if item.parentItem() is not None]
    assert len(child_labels) == len(segments)
    assert len(text_items) == len(segments) + 2


def test_console_runs_bounded_process_without_shell(window, qapp):
    window._nav.setCurrentRow(EXPECTED_TITLES.index("Console"))
    qapp.processEvents()
    page = _page(window, "Console")
    proc = page._proc
    program = os.path.basename(proc.process.program())
    assert program == os.path.basename(sys.executable), (
        f"expected the Python interpreter, got {program!r}"
    )
    assert program.lower() not in {"sh", "bash", "zsh", "cmd.exe", "powershell.exe"}
    assert "-c" in proc.process.arguments()

    # The demo process is finite: it must exit on its own.
    deadline = time.monotonic() + 5.0
    while proc.is_running() and time.monotonic() < deadline:
        QTest.qWait(20)
        qapp.processEvents()
    assert not proc.is_running(), "demo process did not exit"


def test_console_process_does_not_leak_after_close(qapp):
    window = MainWindow()
    window.show()
    qapp.processEvents()
    window._nav.setCurrentRow(EXPECTED_TITLES.index("Console"))
    qapp.processEvents()
    proc = _page(window, "Console")._proc
    proc.start_process(sys.executable, ["-u", "-c", "import time; time.sleep(30)"])
    assert proc.is_running()
    window.close()
    qapp.processEvents()
    deadline = time.monotonic() + 2.0
    while proc.is_running() and time.monotonic() < deadline:
        QTest.qWait(20)
        qapp.processEvents()
    assert not proc.is_running(), "process leaked after the window closed"
    window.deleteLater()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_menu_strip_dropdown_uses_the_host_overlay_layer(window, qapp):
    """The MenuStrip dropdown must float in the window overlay, not clip to the strip."""
    configure_toolkit(
        overlay_resolver=lambda widget: getattr(widget.window(), "overlay_layer", None)
    )
    window.resize(1100, 760)
    qapp.processEvents()
    window._nav.setCurrentRow(EXPECTED_TITLES.index("Composites"))
    qapp.processEvents()
    page = _page(window, "Composites")
    strip = page.findChild(MenuStrip)
    assert strip is not None
    strip_rect = QRect(strip.mapTo(window, QPoint(0, 0)), strip.size())
    trigger = strip._trigger_region_rect(0)
    QTest.mouseClick(
        strip, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, trigger.center()
    )
    qapp.processEvents()
    menu = strip.current_menu()
    assert menu is not None and menu.isVisible()
    assert menu.parentWidget() is window, "the dropdown must live in the window overlay"
    assert menu.height() > strip.height()
    menu_rect = QRect(menu.mapTo(window, QPoint(0, 0)), menu.size())
    assert menu_rect.top() >= strip_rect.bottom(), "the dropdown must open below the strip"
    assert window.rect().contains(menu_rect), "the dropdown must stay inside the window"
    rows = [menu.row_for_action(f"action.{i}") for i in range(2)]
    assert all(row is not None and row.isVisible() for row in rows)
    menu.hide()
    qapp.processEvents()


def test_list_panel_popup_shows_its_rows(window, qapp):
    """The ListPanel flyout must materialize host rows, not an empty box."""
    configure_toolkit(
        overlay_resolver=lambda widget: getattr(widget.window(), "overlay_layer", None)
    )
    window.resize(1100, 760)
    qapp.processEvents()
    window._nav.setCurrentRow(EXPECTED_TITLES.index("Flyouts"))
    qapp.processEvents()
    page = _page(window, "Flyouts")
    page._open_list_panel()
    qapp.processEvents()
    popup = page._list_popup
    assert popup is not None and popup.isVisible()
    rows = popup.panel._item_widgets()
    assert len(rows) >= 5, f"expected 5 list rows, got {len(rows)}"
    labels = [row.name_label.text() for row in rows]
    assert labels[:5] == ["Alpha", "Beta", "Gamma", "Delta", "Epsilon"]
    popup.hide()
    qapp.processEvents()


def test_window_closes_without_leaked_top_levels_or_timers(qapp):
    initial = set(QApplication.topLevelWidgets())
    widget = MainWindow()
    widget.show()
    qapp.processEvents()

    # Widget-owned animation/hover timers start on show; they are not leaks as
    # long as they are destroyed together with the window.
    timers = [timer for timer in widget.findChildren(QTimer) if timer.isActive()]

    widget.close()
    widget.deleteLater()
    qapp.processEvents()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert set(QApplication.topLevelWidgets()) == initial

    def still_active(timer: QTimer) -> bool:
        try:
            return timer.isActive()
        except RuntimeError:
            return False  # C++ object deleted with the window

    assert not [timer for timer in timers if still_active(timer)]


def test_demo_main_entry_point_builds_the_window(monkeypatch, qapp):
    """`python -m demo` runs demo.main.main(): toolkit setup, MainWindow, then app.exec()."""
    import demo.main as demo_main
    from PySide6.QtWidgets import QApplication

    created = []
    original_window = demo_main.MainWindow

    class _SpyWindow(original_window):
        def __init__(self):
            super().__init__()
            created.append(self)

    monkeypatch.setattr(demo_main, "MainWindow", _SpyWindow)
    monkeypatch.setattr(demo_main, "QApplication", lambda argv: qapp)
    monkeypatch.setattr(QApplication, "exec", lambda self: 0)
    with pytest.raises(SystemExit) as exc:
        demo_main.main()
    assert exc.value.code == 0
    assert len(created) == 1
    window = created[0]
    try:
        assert window._stack.count() == len(EXPECTED_TITLES)
    finally:
        window.close()
        window.deleteLater()
        qapp.processEvents()
        qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)

@pytest.mark.parametrize("size", SIZES)
def test_theme_language_and_tab_switches_keep_window_size(window, qapp, size):
    """The user owns the window geometry: switching tabs, theme or language must not resize it."""
    window.resize(*size)
    qapp.processEvents()
    expected = window.size()

    for index in range(window._stack.count()):
        window._nav.setCurrentRow(index)
        qapp.processEvents()
        assert window.size() == expected, (
            f"{size}: tab {EXPECTED_TITLES[index]!r} changed window size to {window.size()}"
        )

    window._nav.setCurrentRow(0)
    qapp.processEvents()
    window._theme_button.click()
    qapp.processEvents()
    assert window.size() == expected, f"{size}: theme toggle changed window size to {window.size()}"
    window._theme_button.click()
    qapp.processEvents()
    assert window.size() == expected

    window._lang_ru.click()
    qapp.processEvents()
    assert window.size() == expected, f"{size}: EN->RU changed window size to {window.size()}"
    for index in range(window._stack.count()):
        window._nav.setCurrentRow(index)
        qapp.processEvents()
        assert window.size() == expected, (
            f"{size}: RU tab {EXPECTED_TITLES[index]!r} changed window size to {window.size()}"
        )
        _assert_no_horizontal_overflow(_page(window, EXPECTED_TITLES[index]), f"RU {EXPECTED_TITLES[index]} at {size}")

    window._lang_en.click()
    qapp.processEvents()
    assert window.size() == expected, f"{size}: RU->EN changed window size to {window.size()}"
