"""ConsoleView — a pane laid out while it was hidden must describe the width it actually has.

Owner report (2026-11-28, the Logs tab): the restored log came up with a wrap and a scroll range built for a viewport it
did not have — the thumb implied far more text than existed, wrapped rows were chopped, and the scrollbar sat at its
default rect over the first rows — and ONE appended line fixed all of it at once. Both holes were a layout that nothing
but an append re-validated: a width that moved with no resize event reaching the widget, and a show that never
re-requested the bar's position.

The expectation in every test below is stated against a FRESH view built at the final size: that is what "the same
view, laid out where it really is" means, without hard-coding row counts that depend on the platform font.
"""

from __future__ import annotations

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QTabWidget, QVBoxLayout, QWidget

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.managers import UiScale
from sli_ui_toolkit.ui.widgets.composite import console_view as console_view_module
from sli_ui_toolkit.ui.widgets.composite.console_view import ConsoleLine, ConsoleView
from sli_ui_toolkit.ui.widgets.composite.log_console_widget import LogConsoleWidget
from sli_ui_toolkit.ui.widgets.composite.process_console_widget import ProcessConsoleWidget

_BODY = "\n".join(
    [
        "2026-11-28 10:11:12 [INFO] engine: /models/tensorrt/rtdetr-l_opt-b4_tiling-dev16.engine loaded ok",
        "2026-11-28 10:11:13 [INFO] warmup pass done, 42 frames, mean 18.3 ms per frame across the whole batch",
        "2026-11-28 10:11:14 [WARN] fallback to cudaMallocAsync pool because the stream allocator was unavailable",
    ]
    * 8
)


def _fresh_view(qtbot, width: int, height: int) -> ConsoleView:
    """A view built at the final size — the reference the stale one has to match."""
    fresh = ConsoleView()
    qtbot.addWidget(fresh)
    fresh.resize(width, height)
    fresh.setPlainText(_BODY)
    return fresh


def _rows(view: ConsoleView) -> list[str]:
    return [visual.text for visual in view.visual_lines()]


def _expected_bar_rect(view: ConsoleView) -> tuple[int, int, int, int]:
    return (
        view.width() - view._scroll_reserve,
        view._pad,
        view._scroll_reserve,
        max(1, view.height() - 2 * view._pad),
    )


def test_tab_switch_rewraps_at_the_real_width_and_places_the_bar(qtbot):
    """The reported shape: the console lives on a non-current tab while the log arrives."""
    tabs = QTabWidget()
    qtbot.addWidget(tabs)
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 0, 0, 0)
    view = ConsoleView()
    layout.addWidget(view)
    tabs.addTab(QWidget(), "other")
    tabs.addTab(page, "Logs")
    tabs.setCurrentIndex(0)
    tabs.resize(420, 210)

    view.setPlainText(_BODY)
    built_width = view._content_width()
    tabs.show()
    QApplication.processEvents()

    tabs.resize(320, 210)
    QApplication.processEvents()
    tabs.setCurrentIndex(1)
    QApplication.processEvents()

    assert view._content_width() != built_width, "the tab switch must actually change the wrap width"
    fresh = _fresh_view(qtbot, view.width(), view.height())

    # The wrap is the one the real width asks for, not the one the hidden page kept.
    assert _rows(view) == _rows(fresh)
    assert len(view.visual_lines()) == len(fresh.visual_lines())
    # The range describes the content that is on screen: it overflows, and by exactly the painted height surplus.
    assert view._vbar.maximum() > 0
    assert view._vbar.maximum() == view._content_height() - view.height()
    assert view._vbar.maximum() == fresh._vbar.maximum()
    # The bar is where the console draws it - not at its construction-time default rect over the first rows.
    assert tuple(view._vbar.geometry().getRect()) == _expected_bar_rect(view)


def test_hidden_console_describes_the_real_width_before_and_after_it_is_shown(qtbot):
    """No tab host: a pane resized while hidden is asked for its range before it is shown (restore + pin to bottom)."""
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(300, 220)
    view = ConsoleView(host)
    view.setPlainText(_BODY)
    built_width = view._content_width()

    view.resize(380, 220)
    assert view._content_width() != built_width, "the resize must actually change the wrap width"
    fresh = _fresh_view(qtbot, view.width(), view.height())

    # Read BEFORE the show: this is the state a host pins to the bottom from, and the layout must already be current.
    assert _rows(view) == _rows(fresh)
    assert view._vbar.maximum() == fresh._vbar.maximum()
    assert view.verticalScrollBar().maximum() == view._content_height() - view.height()

    host.show()
    view.show()
    QApplication.processEvents()

    assert _rows(view) == _rows(fresh)
    assert view._vbar.maximum() == view._content_height() - view.height()
    assert tuple(view._vbar.geometry().getRect()) == _expected_bar_rect(view)


_LINES = [
    ConsoleLine(f"line {index:04d} alpha beta gamma delta epsilon zeta eta theta iota")
    for index in range(120)
]


def _shape_counter(monkeypatch):
    original = console_view_module.build_text_layout
    calls = [0]

    def counted(*args, **kwargs):
        calls[0] += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(console_view_module, "build_text_layout", counted)
    return calls


def _hidden_on_tab(qtbot, view, width=420, height=260):
    tabs = QTabWidget()
    qtbot.addWidget(tabs)
    tabs.addTab(QWidget(), "other")
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(view)
    tabs.addTab(page, "console")
    tabs.setCurrentIndex(0)
    tabs.resize(width, height)
    tabs.show()
    QApplication.processEvents()
    return tabs


def test_hidden_console_defers_appearance_relayout_until_shown(qtbot, monkeypatch):
    """Scale/theme changes on a hidden console shape nothing until its first show."""
    manager = ThemeManager.get_instance()
    manager.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    calls = _shape_counter(monkeypatch)
    try:
        manager.set_theme(FLUENT_LIGHT)
        UiScale.get_instance().set_factor(1.0)
        QApplication.processEvents()

        view = ConsoleView()
        view.append_console_lines(_LINES)
        tabs = _hidden_on_tab(qtbot, view)
        view._ensure_layout()
        calls[0] = 0

        UiScale.get_instance().set_factor(1.25)
        QApplication.processEvents()
        manager.set_theme(FLUENT_DARK)
        QApplication.processEvents()
        UiScale.get_instance().set_factor(1.0)
        QApplication.processEvents()
        manager.set_theme(FLUENT_LIGHT)
        QApplication.processEvents()

        assert calls[0] == 0, "appearance changes on a hidden console must not shape lines"
        assert view._appearance_pending is True

        tabs.setCurrentIndex(1)
        QApplication.processEvents()
        assert calls[0] == len(_LINES), "the show must settle with exactly one full pass"
        assert view._appearance_pending is False

        fresh = ConsoleView()
        qtbot.addWidget(fresh)
        fresh.resize(view.width(), view.height())
        fresh.append_console_lines(_LINES)
        fresh.show()
        QApplication.processEvents()

        assert _rows(view) == _rows(fresh)
        assert view._content_height() == fresh._content_height()
        assert view._vbar.maximum() == fresh._vbar.maximum()
        assert tuple(view._vbar.geometry().getRect()) == tuple(fresh._vbar.geometry().getRect())
        fmt = QImage.Format.Format_ARGB32_Premultiplied
        assert view.grab().toImage().convertToFormat(fmt) == fresh.grab().toImage().convertToFormat(fmt)
    finally:
        UiScale.get_instance().set_factor(1.0)
        manager.set_theme(FLUENT_LIGHT)
        QApplication.processEvents()


def test_hidden_console_coalesces_toggles_and_hidden_wrappers(qtbot, monkeypatch):
    """Multiple toggles while hidden settle in one pass; wrappers inherit the deferral."""
    manager = ThemeManager.get_instance()
    manager.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    calls = _shape_counter(monkeypatch)
    try:
        manager.set_theme(FLUENT_LIGHT)
        UiScale.get_instance().set_factor(1.0)
        QApplication.processEvents()

        for factory in (lambda: ConsoleView(), LogConsoleWidget, ProcessConsoleWidget):
            host = factory()
            output = host.output if hasattr(host, "output") else host
            output.append_console_lines(_LINES)
            tabs = _hidden_on_tab(qtbot, host)
            output._ensure_layout()
            calls[0] = 0

            for factor in (1.25, 1.0, 1.5, 1.0):
                UiScale.get_instance().set_factor(factor)
                QApplication.processEvents()
            manager.set_theme(FLUENT_DARK)
            QApplication.processEvents()
            manager.set_theme(FLUENT_LIGHT)
            QApplication.processEvents()
            assert calls[0] == 0

            tabs.setCurrentIndex(1)
            QApplication.processEvents()
            assert calls[0] == len(_LINES), f"{type(host).__name__} settled with {calls[0]} layouts"
    finally:
        UiScale.get_instance().set_factor(1.0)
        manager.set_theme(FLUENT_LIGHT)
        QApplication.processEvents()
