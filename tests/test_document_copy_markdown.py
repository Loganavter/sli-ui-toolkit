"""Copy-as-Markdown: a selection maps to ITS source slice, never the page.

Falsification (owner report 2026-10-21): selecting the two labels of a help
list and choosing "Copy as Markdown" put the WHOLE page on the clipboard.
Mechanism: ``markdown_for_selection`` searched the flattened selection text
inside the source and returned the full markdown whenever the search failed —
which it always does for more than one block, because the text index strips
the markup (``-``/``**``/``##``) and inserts ``\\n\\n`` between blocks. These
tests pin the block-geometry mapping that replaced it: every case below
returns the selected fragment on the pre-change tree's fallback (the page).
"""

from __future__ import annotations

import pytest

from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    InlineKind,
    ParagraphBlock,
    SegmentSource,
    SourceRange,
    SpanSource,
    parse_help_blocks,
    parse_inline,
)
from sli_ui_toolkit.ui.widgets.text.engine.markdown_copy import markdown_for_range
from sli_ui_toolkit.ui.widgets.text.engine.text_index import (
    CharStyle,
    DocumentTextIndex,
    TextRole,
    TextRoleKind,
    TextSegment,
    build_text_index,
)

MD = (
    "# Заголовок {#top}\n"
    "\n"
    "Текст **жирный** и `код`, а также [ссылка](help://x).\n"
    "\n"
    "- **Файл** — имя.\n"
    "- **Изображение** — размер.\n"
    "\n"
    "| Param | Meaning |\n"
    "|---|---|\n"
    "| `alpha` | allow alpha |\n"
    "\n"
    "```python\n"
    "print('x')\n"
    "```\n"
)


def _index(markdown: str = MD):
    blocks = parse_help_blocks(markdown)
    return blocks, build_text_index(blocks)


def _copy(index, start: int, end: int, markdown: str = MD) -> str:
    return markdown_for_range(index, markdown, start, end)


def _needle(index, needle: str, occurrence: int = 0) -> tuple[int, int]:
    position = -1
    for _ in range(occurrence + 1):
        position = index.text.index(needle, position + 1)
    return position, position + len(needle)


def test_two_list_labels_copy_their_two_lines_not_the_page():
    """The reported case: two bullet labels → exactly those two source lines."""
    _blocks, index = _index()
    start, _ = _needle(index, "• Файл")
    _, end = _needle(index, "• Изображение — размер.")
    copied = _copy(index, start, end)
    assert copied == "- **Файл** — имя.\n- **Изображение** — размер."
    assert copied.strip() != MD.strip()


def test_heading_and_paragraph_keep_their_block_markup():
    _blocks, index = _index()
    _, end = _needle(index, "Текст жирный и код, а также ссылка.")
    copied = _copy(index, 0, end)
    # The invisible {#top} anchor is a rendering directive, not content.
    assert copied == (
        "# Заголовок\n\nТекст **жирный** и `код`, а также [ссылка](help://x)."
    )


def test_whole_inline_span_keeps_its_delimiters():
    _blocks, index = _index()
    for needle, expected in (
        ("жирный", "**жирный**"),
        ("код", "`код`"),
        ("ссылка", "[ссылка](help://x)"),
    ):
        start, end = _needle(index, needle)
        assert _copy(index, start, end) == expected


def test_partial_inline_span_copies_plain_text_not_half_markup():
    """Half a bold run must not emit a dangling ``**``."""
    _blocks, index = _index()
    start, _ = _needle(index, "жирный")
    copied = _copy(index, start, start + len("жир"))
    assert copied == "жир"
    assert "**" not in copied


def test_partial_start_and_end_do_not_widen_to_neighbouring_blocks():
    _blocks, index = _index()
    start, _ = _needle(index, "Текст")
    _, end = _needle(index, "• Изображение — размер.")
    copied = _copy(index, start + len("Текст "), end)
    assert copied.startswith("**жирный**")
    assert copied.endswith("**Изображение** — размер.")
    assert "Заголовок" not in copied


def test_table_cells_copy_as_pipe_cells():
    _blocks, index = _index()
    start, _ = _needle(index, "Param")
    _, end = _needle(index, "Meaning")
    assert _copy(index, start, end) == "Param | Meaning"


def test_code_block_selection_copies_the_whole_fence():
    _blocks, index = _index()
    start, end = _needle(index, "print('x')")
    # The document's own trailing newline is preserved (the fence is last).
    assert _copy(index, start, end) == "```python\nprint('x')\n```\n"


def test_select_all_reproduces_the_source():
    _blocks, index = _index()
    copied = _copy(index, 0, len(index.text))
    # Everything verbatim except the invisible heading anchor directive.
    assert "#top" not in copied
    assert copied.strip() == MD.replace(" {#top}", "").strip()


def test_host_built_blocks_without_geometry_fall_back_to_plain_text():
    """A host that hands ``set_blocks`` hand-built blocks has no source map:
    the copy is the plain selection, never the whole source."""
    blocks = (ParagraphBlock(spans=parse_inline("Hello **world**.")),)
    index = build_text_index(blocks)
    copied = _copy(index, 0, len(index.text), MD)
    assert copied == "Hello world."
    assert MD.strip() not in copied


def test_empty_source_markdown_falls_back_to_plain_text():
    _blocks, index = _index()
    start, end = _needle(index, "жирный")
    assert _copy(index, start, end, "") == "жирный"


def test_crlf_source_maps_the_same_way():
    markdown = "## Заголовок\r\n\r\n- **Файл** — имя.\r\n- **Изображение** — размер.\r\n"
    _blocks, index = _index(markdown)
    start, _ = _needle(index, "• Файл")
    _, end = _needle(index, "• Изображение — размер.")
    assert _copy(index, start, end, markdown) == (
        "- **Файл** — имя.\n- **Изображение** — размер.\n"
    )


def test_empty_range_copies_nothing():
    _blocks, index = _index()
    assert _copy(index, 5, 5) == ""


def test_text_widget_copies_a_two_label_selection(qapp, qtbot):
    """Widget-level wiring: ``Text.selected_markdown`` maps the live selection."""
    from sli_ui_toolkit.widgets import Text

    widget = Text("", mode="rich")
    qtbot.addWidget(widget)
    widget.set_blocks(parse_help_blocks(MD))
    canvas = widget.canvas()
    text = widget.plain_text()
    start = text.index("• Файл")
    end = text.index("• Изображение — размер.") + len("• Изображение — размер.")
    canvas._doc_selection.set_range(start, end)
    assert widget.selected_markdown(MD) == (
        "- **Файл** — имя.\n- **Изображение** — размер."
    )


def _single_segment_index(text: str, source: SegmentSource | None) -> DocumentTextIndex:
    n = len(text)
    return DocumentTextIndex(
        text=text,
        styles=(CharStyle(InlineKind.TEXT),) * n,
        roles=(TextRole(TextRoleKind.BODY),) * n,
        segments=(TextSegment(0, n, 0, source=source),),
    )


def test_source_geometry_rejection_falls_back_to_plain_text():
    markdown = "hello"
    whole = SourceRange(0, len(markdown))
    rejected = (
        SegmentSource(part=whole, emit=whole, chars=(0, 1, 2)),
        SegmentSource(part=SourceRange(0, 99), emit=whole, chars=tuple(range(5))),
        SegmentSource(part=whole, emit=SourceRange(0, 99), chars=tuple(range(5))),
        SegmentSource(part=SourceRange(-1, 5), emit=whole, chars=tuple(range(5))),
        SegmentSource(part=whole, emit=whole, chars=(0, 1, 2, 3, 99)),
        SegmentSource(part=SourceRange(3, 1), emit=whole, chars=tuple(range(5))),
        SegmentSource(part=whole, emit=SourceRange(4, 2), chars=tuple(range(5))),
        SegmentSource(
            part=whole, emit=whole, chars=tuple(range(5)),
            spans=(SpanSource(0, 99, SourceRange(0, 1), SourceRange(0, 1)),),
        ),
        SegmentSource(
            part=whole, emit=whole, chars=tuple(range(5)),
            spans=(SpanSource(0, 5, SourceRange(0, 1), SourceRange(-1, 2)),),
        ),
        SegmentSource(
            part=whole, emit=whole, chars=tuple(range(5)),
            spans=(SpanSource(0, 5, SourceRange(0, 1), SourceRange(3, 1)),),
        ),
        SegmentSource(
            part=whole, emit=whole, chars=tuple(range(5)),
            spans=(SpanSource(0, 5, SourceRange(6, 7), SourceRange(0, 5)),),
        ),
    )
    for source in rejected:
        index = _single_segment_index(markdown, source)
        assert markdown_for_range(index, markdown, 0, len(markdown)) == markdown
        assert markdown_for_range(index, markdown, 1, 4) == "ell"
        assert markdown_for_range(index, markdown, 0, 5) == markdown


def test_slice_runs_joins_non_contiguous_source_runs():
    markdown = "a*b*c"
    source = SegmentSource(
        part=SourceRange(0, len(markdown)),
        emit=SourceRange(0, len(markdown)),
        chars=(0, 2, 4),
    )
    index = _single_segment_index("abc", source)
    assert markdown_for_range(index, markdown, 0, 2) == "ab"
    assert markdown_for_range(index, markdown, 1, 3) == "bc"
    assert markdown_for_range(index, markdown, 0, 3) == markdown


def test_hand_built_block_with_mismatched_geometry_drops_source_on_index():
    blocks = (
        ParagraphBlock(
            spans=parse_inline("Hello **world**."),
            sources=(
                SegmentSource(
                    part=SourceRange(0, 17),
                    emit=SourceRange(0, 17),
                    chars=(0, 1),
                ),
            ),
        ),
    )
    index = build_text_index(blocks)
    assert index.segments[0].source is None
    assert markdown_for_range(index, "Hello **world**.", 0, len(index.text)) == "Hello world."


ENTRY_MD = (
    "## Title {#title}\n\n"
    "A **bold** line with `code`.\n\n"
    "- **one** — first.\n"
    "- **two** — second.\n\n"
    "| A | B |\n"
    "|---|---|\n"
    "| `x` | **y** |\n\n"
    "```python\n"
    "print('x')\n"
    "```\n\n"
    ":::figure{side=right}\n"
    "![Alt](img.png)\n"
    "Caption with *emphasis*\n"
    ":::\n\n"
    "![Solo](img.png)\n\n"
    "Inline <b>html</b> tail."
)


def _entry_owner(entry: str):
    from sli_ui_toolkit.ui.widgets.composite.markdown_help_dialog import (
        MarkdownHelpDialog,
        MarkdownHelpSection,
    )
    from sli_ui_toolkit.ui.widgets.composite.text_scroll import TextScrollArea
    from sli_ui_toolkit.widgets import RichTextView, Text

    if entry == "text_ctor":
        widget = Text(ENTRY_MD, mode="rich")
        return widget, widget
    if entry == "text_set_markdown":
        widget = Text("", mode="rich")
        widget.set_markdown(ENTRY_MD)
        return widget, widget
    if entry == "text_scroll_area":
        area = TextScrollArea("", mode="rich")
        area.set_markdown(ENTRY_MD)
        return area, area.text_widget
    if entry == "rich_text_view":
        view = RichTextView()
        view.setMarkdown(ENTRY_MD)
        return view, view.label
    if entry == "help_dialog":
        section = MarkdownHelpSection(order=0, slug="topic", title="Topic", body_md=ENTRY_MD)
        dialog = MarkdownHelpDialog(sections=[section], title="Help")
        return dialog, dialog._pages[0]
    raise AssertionError(entry)


def _select_plain(text_widget, needle: str) -> None:
    canvas = text_widget.canvas()
    text = text_widget.plain_text()
    start = text.index(needle)
    canvas._doc_selection.set_range(start, start + len(needle))


def _close_owner(owner) -> None:
    owner.close()
    owner.deleteLater()


@pytest.mark.parametrize(
    "entry",
    [
        "text_ctor",
        "text_set_markdown",
        "text_scroll_area",
        "rich_text_view",
        "help_dialog",
    ],
)
def test_widget_entry_points_copy_as_markdown_and_clear_selection(qapp, entry):
    from PySide6.QtGui import QGuiApplication

    owner, text_widget = _entry_owner(entry)
    try:
        assert text_widget.source_markdown() == ENTRY_MD
        copies = (
            ("bold", "**bold**"),
            ("code", "`code`"),
            ("• one — first.", "- **one** — first."),
            ("x", "`x`"),
            ("y", "**y**"),
            ("Caption with emphasis", ":::figure{side=right}\n![Alt](img.png)\nCaption with *emphasis*\n:::"),
            ("print('x')", "```python\nprint('x')\n```"),
            ("html", "<b>html</b>"),
        )
        for needle, expected in copies:
            _select_plain(text_widget, needle)
            assert text_widget.selected(as_source=True) == expected
        _select_plain(text_widget, "Solo")
        assert text_widget.selected(as_source=True).rstrip("\n") == "![Solo](img.png)"

        clipboard = QGuiApplication.clipboard()
        clipboard.setText("<stale clipboard>")
        _select_plain(text_widget, "• one — first.")
        assert text_widget.copy_selection_markdown(text_widget.source_markdown()) is True
        assert clipboard.text() == "- **one** — first."
        assert text_widget.hasSelectedText() is False

        clipboard.setText("<unchanged>")
        assert text_widget.copy_selection_markdown(text_widget.source_markdown()) is False
        assert clipboard.text() == "<unchanged>"
    finally:
        _close_owner(owner)
        qapp.processEvents()


def test_crlf_widget_copy_as_markdown_uses_normalized_offsets(qapp):
    from PySide6.QtGui import QGuiApplication
    from sli_ui_toolkit.widgets import Text

    md = ENTRY_MD.replace("\n", "\r\n")
    widget = Text(md, mode="rich")
    try:
        _select_plain(widget, "bold")
        assert widget.selected(as_source=True) == "**bold**"
        assert "\r" not in widget.selected(as_source=True)
        _select_plain(widget, "• one — first.")
        clipboard = QGuiApplication.clipboard()
        clipboard.setText("<stale clipboard>")
        assert widget.copy_selection_markdown(md) is True
        assert clipboard.text() == "- **one** — first."
        assert "\r" not in clipboard.text()
    finally:
        _close_owner(widget)
        qapp.processEvents()
