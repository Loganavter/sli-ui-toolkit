"""ConsoleView opt-in inline Markdown: default path untouched, markdown lines styled and plain-text addressed."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QColor, QFont, QGuiApplication, QTextCharFormat

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.ui.widgets.composite.console_view import ConsoleLine, ConsoleView
from sli_ui_toolkit.ui.widgets.composite.log_console_widget import (
    LogConsoleEntry,
    LogConsoleWidget,
)


@pytest.fixture(scope="module", autouse=True)
def _palettes():
    ThemeManager.get_instance().register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    yield


def _make_view(qtbot, width: int = 720, height: int = 240) -> ConsoleView:
    view = ConsoleView()
    qtbot.addWidget(view)
    view.resize(width, height)
    return view


def _format_at(layout, index: int) -> QTextCharFormat:
    for fmt_range in layout.formats():
        if fmt_range.start <= index < fmt_range.start + fmt_range.length:
            return QTextCharFormat(fmt_range.format)
    raise AssertionError(f"no format at index {index}")


def _visuals(view: ConsoleView) -> list[str]:
    return [line.text for line in view.visual_lines()]


def _set_span(view: ConsoleView, start, end) -> None:
    view._sel_anchor, view._sel_cursor = start, end


def test_default_markdown_off_renders_markup_literally(qtbot):
    source = "**bold** *italic* `code` [label](https://example.com)"
    view = _make_view(qtbot)
    line = view.append(source)
    view._ensure_layout()

    assert line.markdown is False
    assert line.text == source
    assert view.text() == source
    assert _visuals(view) == [source]
    visual = view.visual_lines()[0]
    assert (visual.start, visual.end) == (0, len(source))
    assert view._line_offsets == [0]

    view.select_all()
    assert view.selected_text() == source


def test_markdown_renders_styled_spans_without_delimiters(qtbot):
    view = _make_view(qtbot)
    source = "**bold** and *ital* and `code` and [link](https://example.com)"
    plain = "bold and ital and code and link"
    view.append(source, markdown=True)
    view._ensure_layout()

    assert _visuals(view) == [plain]
    assert view.text() == plain
    assert view.lines()[0].text == source

    layout = view._rows[0][4]
    bold_fmt = _format_at(layout, plain.index("bold"))
    assert bold_fmt.fontWeight() == QFont.Weight.Bold
    italic_fmt = _format_at(layout, plain.index("ital"))
    assert italic_fmt.fontItalic() is True
    code_fmt = _format_at(layout, plain.index("code"))
    assert list(code_fmt.fontFamilies()) == ["monospace"]
    assert code_fmt.background().color().isValid()
    link_fmt = _format_at(layout, plain.index("link"))
    theme = ThemeManager.get_instance()
    assert link_fmt.foreground().color() == QColor(theme.get_color("link"))
    assert not hasattr(view, "linkActivated")
    assert view._row_fragment(0).links == ()


def test_markdown_line_flags_and_color_layer_over_spans(qtbot):
    view = _make_view(qtbot)
    source = "plain **strong** *em*"
    plain = "plain strong em"
    red = QColor("#ff0000")
    view.append(source, color=red, bold=True, italic=True, markdown=True)
    view._ensure_layout()

    assert _visuals(view) == [plain]
    line = view.lines()[0]
    assert line.color == red
    assert line.bold is True and line.italic is True and line.markdown is True
    layout = view._rows[0][4]
    for index in range(len(plain)):
        fmt = _format_at(layout, index)
        assert fmt.fontWeight() == QFont.Weight.Bold
        assert fmt.fontItalic() is True
        assert fmt.foreground().color() == red


def test_unterminated_inline_delimiters_stay_literal(qtbot):
    view = _make_view(qtbot)
    cases = {
        "**oops": "**oops",
        "*oops": "*oops",
        "`oops": "`oops",
        "[label](broken": "[label](broken",
        "**ok** **bad": "ok **bad",
    }
    for source in cases:
        view.append(source, markdown=True)
    view._ensure_layout()

    assert _visuals(view) == list(cases.values())
    assert view.text() == "\n".join(cases.values())


def test_block_markdown_markers_are_not_block_laid_out(qtbot):
    view = _make_view(qtbot)
    lines = [
        "# Heading",
        "- item",
        "1. numbered",
        "> quote",
        "| a | b |",
    ]
    for text in lines:
        view.append(text, markdown=True)
    view._ensure_layout()

    assert _visuals(view) == lines
    assert view.text() == "\n".join(lines)
    assert len(view.visual_lines()) == len(lines)


def test_selection_copy_and_click_mapping_use_rendered_plain_text(qtbot):
    view = _make_view(qtbot)
    view.append("**alpha** beta", markdown=True)
    view.append("gamma")
    view._ensure_layout()

    assert view.text() == "alpha beta\ngamma"
    assert view.lines()[0].text == "**alpha** beta"
    assert _visuals(view) == ["alpha beta", "gamma"]

    view.select_all()
    assert view.selected_text() == "alpha beta\ngamma"
    assert view.selected() == "alpha beta\ngamma"
    assert view.copy() is True
    assert QGuiApplication.clipboard().text() == "alpha beta\ngamma"

    _set_span(view, (0, 0), (0, 5))
    assert view.has_selection() is True
    assert view.selected_text() == "alpha"
    _set_span(view, (0, 6), (1, 2))
    assert view.selected_text() == "beta\nga"

    assert view._point_at(float(view._pad), float(view._pad + 1)) == (0, 0)
    assert view._point_at(float(view.width()), float(view._pad + 1)) == (0, len("alpha beta"))


def test_cache_keys_separate_markdown_from_plain_and_raw_source(qtbot):
    view = _make_view(qtbot)
    view.append_console_lines(
        [ConsoleLine("**x**"), ConsoleLine("**x**", markdown=True)]
    )
    view._ensure_layout()

    assert _visuals(view) == ["**x**", "x"]
    plain_key = view._line_key(view.lines()[0])
    markdown_key = view._line_key(view.lines()[1])
    assert plain_key != markdown_key
    assert plain_key[0] == "**x**" and markdown_key[0] == "**x**"
    assert plain_key[4] is False and markdown_key[4] is True
    assert view._rows[0][4] is not view._rows[1][4]
    assert view._rows[0][4].text() == "**x**"
    assert view._rows[1][4].text() == "x"

    reverse = _make_view(qtbot)
    reverse.append_console_lines(
        [ConsoleLine("**x**", markdown=True), ConsoleLine("**x**")]
    )
    reverse._ensure_layout()
    assert _visuals(reverse) == ["x", "**x**"]

    styled = _make_view(qtbot)
    styled.append_console_lines(
        [ConsoleLine("**x**", markdown=True), ConsoleLine("*x*", markdown=True)]
    )
    styled._ensure_layout()
    assert _visuals(styled) == ["x", "x"]
    assert styled._rows[0][4] is not styled._rows[1][4]
    assert _format_at(styled._rows[0][4], 0).fontWeight() == QFont.Weight.Bold
    assert _format_at(styled._rows[1][4], 0).fontItalic() is True


def test_view_model_paths_preserve_markdown(qtbot):
    view = _make_view(qtbot)

    appended = view.append("**a**", markdown=True)
    assert appended.markdown is True

    assert view.append_lines(["*b*", "`c`"], markdown=True) == 2
    assert [line.markdown for line in view.lines()[-2:]] == [True, True]

    plain_count = view.append_lines(["**d**"])
    assert plain_count == 1
    assert view.lines()[-1].markdown is False

    view.append_console_lines(
        [ConsoleLine("**e**", markdown=True), ConsoleLine("**f**")]
    )
    view.set_lines(
        [
            ConsoleLine("~~g~~", markdown=True),
            ConsoleLine("**h**"),
        ]
    )
    view._ensure_layout()
    assert _visuals(view) == ["~~g~~", "**h**"]
    assert [line.markdown for line in view.lines()] == [True, False]


def test_log_console_preserves_markdown_through_entries_and_rebuild(qtbot):
    widget = LogConsoleWidget()
    qtbot.addWidget(widget)
    # Size and show the host so its console lays out at a real content width
    # instead of the 100x30 default (78 px of body): a wider Windows font
    # would otherwise wrap short entries and split the visual-line contract.
    widget.resize(720, 240)
    widget.show()
    QGuiApplication.processEvents()

    first = widget.append_message("**hello**", markdown=True)
    assert first.markdown is True
    assert first.text == "**hello**"
    second = widget.append_info("*note*", markdown=True)
    assert second.markdown is True
    third = widget.append_error("`code`")
    assert third.markdown is False
    widget.append_entry(LogConsoleEntry(level="info", text="**entry**", markdown=True))

    widget.output._ensure_layout()
    assert _visuals(widget.output) == ["hello", "note", "`code`", "entry"]
    assert all(entry.markdown in (True, False) for entry in widget.entries())
    assert [entry.markdown for entry in widget.entries()] == [True, True, False, True]

    widget.set_entries(
        [
            LogConsoleEntry(level="info", text="**set**", markdown=True),
            LogConsoleEntry(level="info", text="**plain**"),
        ]
    )
    widget.output._ensure_layout()
    assert _visuals(widget.output) == ["set", "**plain**"]
    assert [entry.markdown for entry in widget.entries()] == [True, False]

    widget._apply_styles()
    widget.output._ensure_layout()
    assert _visuals(widget.output) == ["set", "**plain**"]
    assert [entry.markdown for entry in widget.entries()] == [True, False]
