"""Exact source geometry for ``parse_markdown_blocks`` (markdown-it path).

Copy-as-Markdown maps a selection through ``SegmentSource`` / ``SpanSource``;
these tests pin that every supported CommonMark+GFM construct carries
per-character offsets against the newline-normalised source, so selecting
through ``RichTextView`` / ``Text(mode="rich")`` reproduces the original
markdown instead of degrading to plain text.
"""

from __future__ import annotations

import pytest

from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    BlockquoteBlock,
    FigureBlock,
    HeadingBlock,
    HrBlock,
    ImageBlock,
    ListBlock,
    TableBlock,
    spans_to_plain,
)
from sli_ui_toolkit.ui.widgets.text.engine.markdown_copy import markdown_for_range
from sli_ui_toolkit.ui.widgets.text.engine.mdit_blocks import parse_markdown_blocks
from sli_ui_toolkit.ui.widgets.text.engine.text_index import (
    assert_index_matches_blocks,
    build_text_index,
)


def _normalized(markdown: str) -> str:
    return markdown.replace("\r\n", "\n").replace("\r", "\n")


def _index(markdown: str):
    blocks = parse_markdown_blocks(markdown)
    index = build_text_index(blocks)
    assert_index_matches_blocks(blocks, index)
    return blocks, index


def _copy(index, markdown: str, start: int, end: int) -> str:
    return markdown_for_range(index, _normalized(markdown), start, end)


def _segment_copy(index, markdown: str, plain: str, occurrence: int = 0) -> str:
    matches = [
        seg for seg in index.segments if index.text[seg.start : seg.end] == plain
    ]
    assert len(matches) > occurrence, (plain, occurrence)
    seg = matches[occurrence]
    return _copy(index, markdown, seg.start, seg.end)


def _assert_geometry(index, markdown: str) -> None:
    """Every segment's chars and ranges must agree with the normalised source."""
    source = _normalized(markdown)
    for seg in index.segments:
        assert seg.source is not None, repr(index.text[seg.start : seg.end])
        src = seg.source
        assert len(src.chars) == seg.end - seg.start
        assert 0 <= src.part.start <= src.part.end <= len(source)
        assert 0 <= src.emit.start <= src.emit.end <= len(source)
        assert all(0 <= offset < len(source) for offset in src.chars)
        plain = index.text[seg.start : seg.end]
        expected_copy = source[src.emit.start : src.emit.end]
        copied = _copy(index, markdown, seg.start, seg.end)
        assert copied == expected_copy or copied == expected_copy + "\n"
        cursor = 0
        for span in src.spans:
            assert span.plain_start == cursor
            assert span.plain_end <= len(plain)
            assert 0 <= span.text.start <= span.text.end <= len(source)
            assert 0 <= span.full.start <= span.full.end <= len(source)
            cursor = span.plain_end
        if src.spans:
            assert cursor == len(plain)


@pytest.mark.parametrize(
    "markdown",
    [
        "# Heading {#slug}\n\nParagraph with **bold**, *italic*, `code`, ~~strike~~, [link](https://x.y).\n",
        "Title\n=====\n\nSetext body.\n",
        "- one\n- two\n\n3. three\n4. four\n",
        "- [ ] todo\n- [x] done\n",
        "- outer\n  - inner\n    - deep\n- outer2\n",
        "> quoted **bold**\n>\n> inner\n> > nested\n",
        "> - quoted item\n> - second\n",
        "| A | B |\n|:--|--:|\n| `x` | ~~y~~ |\n",
        "```python\nx = 1\n\ny = 2\n```\n\n    indented\n\n---\n",
        ":::figure{side=right}\n![alt](pic.png)\nCaption **bold**\n:::\n",
        "![Alt](pic.png)\n",
        "see https://example.com/x and [docs][d] and <https://a.b> &amp; \\*literal\\*\n\n[d]: https://example.com/docs\n",
        'a <b>bold</b> <i>it</i> <u>u</u> <s>s</s> <span style="color:#ff0000">red</span> <sub>sub</sub> <sup>sup</sup> <mark>mark</mark> <a href="https://x.y">link</a><br>next <foo>raw</foo>\n',
        "line one  \nline two\\\nline three\n",
    ],
)
def test_every_segment_has_exact_source_geometry(markdown: str):
    _blocks, index = _index(markdown)
    _assert_geometry(index, markdown)


def test_heading_excludes_invisible_anchor_and_keeps_inline_spans():
    md = "# **Bold** and `code` [link](https://x.y) {#slug}\n"
    blocks, index = _index(md)
    heading = blocks[0]
    assert isinstance(heading, HeadingBlock) and heading.anchor == "slug"
    assert heading.text == "Bold and code link"
    assert _copy(index, md, 0, len(index.text)).rstrip("\n") == (
        "# **Bold** and `code` [link](https://x.y)"
    )
    for word, expected in (
        ("Bold", "**Bold**"),
        ("code", "`code`"),
        ("link", "[link](https://x.y)"),
    ):
        pos = index.text.index(word)
        assert _copy(index, md, pos, pos + len(word)).rstrip("\n") == expected
    pos = index.text.index("Bold")
    assert _copy(index, md, pos, pos + 2) == "Bo"
    _assert_geometry(index, md)


def test_whole_inline_styles_and_partial_selections_never_half_delimiters():
    md = "Use **bold**, *italic*, `code`, ~~strike~~, [label](https://x.y \"t\"), <https://a.b> and https://plain.example/x.\n"
    _blocks, index = _index(md)
    cases = (
        ("bold", "**bold**", "bo"),
        ("italic", "*italic*", "it"),
        ("code", "`code`", "co"),
        ("strike", "~~strike~~", "st"),
        ("label", '[label](https://x.y "t")', "la"),
        ("https://a.b", "<https://a.b>", "https"),
        ("https://plain.example/x", "https://plain.example/x", "https"),
    )
    for word, whole, part in cases:
        pos = index.text.index(word)
        assert _copy(index, md, pos, pos + len(word)) == whole
        assert _copy(index, md, pos, pos + len(part)).rstrip("\n") == part
    _assert_geometry(index, md)


def test_escapes_entities_and_multiline_inline_spans():
    md = "a \\*literal\\* &amp; &#65; [ref][d] and line one  \nline two\\\nline three\n\n[d]: https://example.com/docs\n"
    _blocks, index = _index(md)
    assert "a *literal* & A ref" in index.text
    for word, expected in (
        ("&", "&"),
        ("A", "&"),
        ("ref", "[ref][d]"),
        ("*literal*", "\\literal\\"),
    ):
        pos = index.text.index(word)
        assert _copy(index, md, pos, pos + len(word)).rstrip("\n") == expected
    _assert_geometry(index, md)


def test_inline_html_styles_sub_sup_mark_and_breaks():
    md = (
        '<b>bold</b> <i>it</i> <u>u</u> <s>s</s> <sub>sub</sub> <sup>sup</sup> '
        '<mark>mark</mark> <span style="color:#ff0000">red</span> '
        '<a href="https://x.y">link</a><br>next <foo>raw</foo>\n'
    )
    _blocks, index = _index(md)
    for word, expected in (
        ("bold", "<b>bold</b>"),
        ("it", "<i>it</i>"),
        ("sub", "<sub>sub</sub>"),
        ("sup", "<sup>sup</sup>"),
        ("mark", "<mark>mark</mark>"),
        ("red", '<span style="color:#ff0000">red</span>'),
        ("link", '<a href="https://x.y">link</a>'),
    ):
        pos = index.text.index(word)
        assert _copy(index, md, pos, pos + len(word)).rstrip("\n") == expected
    _assert_geometry(index, md)


def test_duplicate_words_and_labels_resolve_to_their_own_occurrence():
    md = (
        "# Same {#a}\n\n"
        "Same **word** and `word` and [word](https://one.example).\n\n"
        "Same *word* again.\n\n"
        "- **word** one\n"
        "- word two\n\n"
        "| word | word |\n"
        "|---|---|\n"
        "| `word` | ~~word~~ |\n\n"
        "```text\nword\n```\n\n"
        ":::figure{side=right}\n![word](pic.png)\nCaption **word**\n:::\n\n"
        "![word](standalone.png)\n"
    )
    _blocks, index = _index(md)
    words = []
    pos = -1
    while True:
        pos = index.text.find("word", pos + 1)
        if pos == -1:
            break
        words.append(pos)
    assert len(words) == 13
    expected = (
        "**word**", "`word`", "[word](https://one.example)", "*word*",
        "**word**", "word", "word", "word", "`word`", "~~word~~",
        "```text\nword\n```",
        "**word**",
        "![word](standalone.png)\n",
    )
    for start, want in zip(words, expected):
        assert _copy(index, md, start, start + 4) == want
    assert _segment_copy(index, md, "Same") == "# Same"
    _assert_geometry(index, md)


def test_multiple_segments_selection_preserves_source_gaps():
    md = "- **alpha** one\n- beta two\n\n| h1 | h2 |\n|---|---|\n| c1 | c2 |\n"
    _blocks, index = _index(md)
    start = index.segments[0].start
    end = index.segments[-1].end
    assert _copy(index, md, start, end) == (
        "- **alpha** one\n- beta two\n\n| h1 | h2 |\n|---|---|\n| c1 | c2"
    )


def test_task_lists_ordered_start_and_nested_lists():
    md = (
        "- [ ] one\n"
        "- [x] two\n"
        "  - nested bullet\n"
        "    1. nested ordered\n"
        "    2. second\n"
        "\n"
        "3. third\n"
        "4. fourth\n"
    )
    blocks, index = _index(md)
    tasks = blocks[0]
    assert isinstance(tasks, ListBlock)
    assert [spans_to_plain(item) for item in tasks.items] == ["☐ one", "☑ two"]
    for plain, expected in (
        ("• ☐ one", "- [ ] one"),
        ("• ☑ two", "- [x] two"),
        ("• nested bullet", "- nested bullet"),
        ("1. nested ordered", "1. nested ordered"),
        ("2. second", "2. second"),
        ("3. third", "3. third"),
        ("4. fourth", "4. fourth"),
    ):
        assert _segment_copy(index, md, plain).rstrip("\n") == expected
    _assert_geometry(index, md)


def test_blockquote_nested_blocks_and_list_items():
    md = "> quoted **bold**\n>\n> - item one\n> - item two\n>\n> > nested quote\n"
    blocks, index = _index(md)
    assert isinstance(blocks[0], BlockquoteBlock)
    for plain, expected in (
        ("quoted bold", "> quoted **bold**"),
        ("• item one", "> - item one"),
        ("• item two", "> - item two"),
        ("nested quote", "> > nested quote"),
    ):
        assert _segment_copy(index, md, plain).rstrip("\n") == expected
    _assert_geometry(index, md)


def test_table_alignments_and_cell_sources():
    md = "| left | center | right |\n|:--|:-:|--:|\n| `a` | **b** | ~~c~~ |\n"
    blocks, index = _index(md)
    table = blocks[0]
    assert isinstance(table, TableBlock)
    assert table.aligns == (
        ("left", "center", "right"),
        ("left", "center", "right"),
    )
    for plain, expected in (
        ("left", "left"),
        ("center", "center"),
        ("right", "right"),
        ("a", "`a`"),
        ("b", "**b**"),
        ("c", "~~c~~"),
    ):
        assert _segment_copy(index, md, plain).rstrip("\n") == expected
    _assert_geometry(index, md)


def test_fenced_indented_code_and_hr():
    md = "```python\nx = 1\n\ny = 2\n```\n\n    indented\n\n---\n"
    blocks, index = _index(md)
    assert any(isinstance(block, HrBlock) for block in blocks)
    assert _segment_copy(index, md, "x = 1\n\ny = 2") == (
        "```python\nx = 1\n\ny = 2\n```"
    )
    assert _segment_copy(index, md, "indented") == "    indented"
    _assert_geometry(index, md)


def test_figures_and_standalone_images():
    md = (
        ":::figure{side=right}\n"
        "![alt](pic.png)\n"
        "Caption **bold**\n"
        ":::\n\n"
        "![Standalone](standalone.png)\n"
    )
    blocks, index = _index(md)
    assert isinstance(blocks[0], FigureBlock)
    assert isinstance(blocks[1], ImageBlock)
    assert _segment_copy(index, md, "Caption bold") == (
        ":::figure{side=right}\n![alt](pic.png)\nCaption **bold**\n:::"
    )
    assert _segment_copy(index, md, "Standalone").rstrip("\n") == (
        "![Standalone](standalone.png)"
    )
    _assert_geometry(index, md)


def test_crlf_normalized_offsets_and_copy():
    md = (
        "## Заголовок {#top}\r\n\r\n"
        "- **Файл** — имя.\r\n"
        "- Файл — размер.\r\n\r\n"
        "| Файл | other |\r\n"
        "|---|---|\r\n"
        "| `Файл` | text |\r\n"
    )
    blocks, index = _index(md)
    expected = (
        "## Заголовок",
        "- **Файл** — имя.",
        "- Файл — размер.",
        "Файл",
        "other",
        "`Файл`",
        "text",
    )
    assert len(index.segments) == len(expected)
    for seg, want in zip(index.segments, expected):
        assert _copy(index, md, seg.start, seg.end) == want
    _assert_geometry(index, md)
