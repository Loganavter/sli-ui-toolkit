"""Offscreen smoke test for the gallery demo.

Builds the real MainWindow against the in-repo source (conftest forces src onto
sys.path) and checks that every registered page is a real GalleryPage, that the
theme toggle works and that representative public widgets are present.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QTimer
from PySide6.QtWidgets import QApplication

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.widgets import (
    AdaptiveTabStrip,
    Button,
    ComboBox,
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
