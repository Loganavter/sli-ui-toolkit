"""Malformed/edge coverage for the markdown parser, source map and inline HTML.

The reusable invariants pin that eager and source-less parses agree, retained
``SegmentSource`` geometry stays in bounds, and copy-as-Markdown over any
segment or partial span never raises and falls back to plain text when the
geometry was rejected.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from sli_ui_toolkit.ui.widgets.text.engine.html_blocks import (
    parse_html_blocks,
    parse_inline_html,
)
from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    BlockquoteBlock,
    CodeBlock,
    FigureBlock,
    ImageBlock,
    InlineKind,
    ListBlock,
    ParagraphBlock,
    TableBlock,
    blocks_to_plain_text,
    parse_inline,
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


def _strip_sources(block):
    if isinstance(block, ListBlock):
        return replace(
            block,
            sources=(),
            nested=tuple(
                tuple(_strip_sources(child) for child in group)
                for group in block.nested
            ),
        )
    if isinstance(block, BlockquoteBlock):
        return replace(
            block,
            sources=(),
            children=tuple(_strip_sources(child) for child in block.children),
        )
    if isinstance(block, TableBlock):
        return replace(block, sources=())
    if hasattr(block, "sources"):
        return replace(block, sources=())
    return block


def _assert_geometry(index, markdown: str) -> None:
    source = _normalized(markdown)
    for seg in index.segments:
        src = seg.source
        if src is None:
            continue
        plain = index.text[seg.start : seg.end]
        assert len(src.chars) == len(plain)
        assert 0 <= src.part.start <= src.part.end <= len(source)
        assert 0 <= src.emit.start <= src.emit.end <= len(source)
        assert all(0 <= offset < len(source) for offset in src.chars)
        copied = markdown_for_range(index, markdown, seg.start, seg.end)
        expected = source[src.emit.start : src.emit.end]
        assert copied == expected or copied == expected + "\n"
        cursor = 0
        for span in src.spans:
            assert span.plain_start == cursor
            assert span.plain_end <= len(plain)
            assert 0 <= span.text.start <= span.text.end <= len(source)
            assert 0 <= span.full.start <= span.full.end <= len(source)
            assert src.part.start <= span.full.start <= span.text.start
            assert span.text.end <= span.full.end <= src.part.end
            cursor = span.plain_end
        if src.spans:
            assert cursor == len(plain)


def _assert_copy_safe(index, markdown: str) -> None:
    text_len = len(index.text)
    assert isinstance(markdown_for_range(index, markdown, -5, text_len + 8), str)
    for seg in index.segments:
        n = seg.end - seg.start
        plain = index.text[seg.start : seg.end]
        assert isinstance(markdown_for_range(index, markdown, seg.start, seg.end), str)
        if n > 1:
            assert isinstance(
                markdown_for_range(index, markdown, seg.start + 1, seg.end - 1), str
            )
        for offset in range(seg.start, seg.end):
            assert isinstance(
                markdown_for_range(index, markdown, offset, offset + 1), str
            )
        if seg.source is None:
            for start, end in (
                (seg.start, seg.end),
                (seg.start, seg.start + 1),
                (seg.end - 1, seg.end),
            ):
                assert markdown_for_range(index, markdown, start, end) == (
                    index.text[start:end]
                )
        else:
            for span in seg.source.spans:
                start = seg.start + span.plain_start
                end = seg.start + span.plain_end
                assert isinstance(markdown_for_range(index, markdown, start, end), str)
                if end - start > 1:
                    assert isinstance(
                        markdown_for_range(index, markdown, start + 1, end - 1), str
                    )
            assert plain
    assert text_len == len(index.text)


def _assert_parser_invariants(markdown: str):
    eager = parse_markdown_blocks(markdown)
    lazy = parse_markdown_blocks(markdown, with_sources=False)
    assert tuple(_strip_sources(block) for block in eager) == tuple(
        _strip_sources(block) for block in lazy
    )
    assert blocks_to_plain_text(eager) == blocks_to_plain_text(lazy)
    index = build_text_index(eager)
    assert_index_matches_blocks(eager, index)
    _assert_geometry(index, markdown)
    _assert_copy_safe(index, markdown)
    return eager, lazy, index


CORPUS = [
    # malformed / edge figure directives
    ":::figure\n![alt](pic.png)\nCaption\n",
    ":::figure{side=left width=abc height=xyz}\n![alt](pic.png)\n:::\n",
    ":::figure{width=-20 height=-1 width=50%}\n![alt](pic.png)\n:::\n",
    ":::figure{width=0 height=-5 side=bogus}\n![alt](pic.png)\n:::\n",
    ":::figure{width=abc% height=1.5}\n![alt](pic.png)\n:::\n",
    ":::figure{width=-5% height=+20}\n![alt](pic.png)\n:::\n",
    ":::figure{width=250% height=999999}\n![alt](pic.png)\n:::\n",
    ":::figure\n:::\n",
    ":::figure{width=50%}\n:::\n",
    "\t:::figure\n\t![a](p.png)\n\t:::\n",
    "    :::figure\n    ![a](p.png)\n    :::\n",
    "```md\n:::figure\n![a](p.png)\n:::\n```\n",
    "~~~\n:::figure\n~~~\n",
    "~~~~\n```\n:::figure\n```\n~~~~\n",
    ":::figure\n```\n![a](p.png)\nCap\n```\n:::\n",
    ":::figure\n~~~\n![a](p.png)\nCap\n~~~\n:::\n",
    ":::figure\n````\n```\n![a](p.png)\n```\n````\nCap\n:::\n",
    # empty / blank / HTML / unknown tokens
    "",
    "\n\n   \n\t\n",
    "<div>hello <b>world</b></div>\n",
    "<table><tr><td>a</td><td>b</td></tr></table>\n",
    "$\x00{}%%%##\n",
    # references, angles, bare URLs
    "see [label][ and [label\n",
    "[ok][id] [broken][id [plain]\n\n[id]: https://e.com\n",
    "<https://example.com and <https://ok.com> > and <broken\n",
    "<https://en.wikipedia.org/wiki/A_(b)> <a@b.c>\n",
    "see https://e.com/a. https://e.com/b, https://e.com/c; https://e.com/d: https://e.com/e! https://e.com/f?\n",
    "(https://e.com/x) https://e.com/y) https://e.com/z(b) https://e.com/w(b))\n",
    # entities / escapes / code spans / tables
    "&amp; &#65; &#x41; &bogus; \\* \\` \\[ \\\\ \\q\n",
    "`a` ``b`` `` `c` `` `  padded  ` `multi\nline` `str \\| None`\n",
    "| A | B |\n|---|---|\n| `a \\| b` | x |\n",
    "| A | B |\n|---|---|\n|   | x |\n| `   ` | y |\n",
    "| A | B |\n|---|---|\n| x | y | z | w |\n",
    # inline HTML edges
    "a <b>bold <i>it\n",
    "a <b>bold</i> tail\n",
    "a<wbr>b<br>c<br/>d<BR>\n",
    # ordered starts / task lists / images
    "0. zero\n1. one\n",
    "-3. neg\n-4. neg2\n",
    "999999999. huge\n1000000000. next\n",
    "- [ ] a\n- [x] b\n- [ ]\n- [x]\n",
    "- [ ] \n- [x] \n",
    "![inline **alt**](a.png \"title\") and ![](b.png) and ![*it*](c.png)\n",
    "![](only.png)\n",
    "![**bold**](only.png)\n",
    "![]()\n",
    "![]( )\n",
]


@pytest.mark.parametrize("markdown", CORPUS)
def test_malformed_corpus_invariants(markdown: str):
    _assert_parser_invariants(markdown)


@pytest.mark.parametrize(
    "attrs, side, width, width_percent, height",
    [
        ("width=abc height=-5 side=weird", "block", None, None, 1),
        ("width=0 height=-3", "block", 1, None, 1),
        ("width=150% height=20", "block", None, 100.0, 20),
        ("width=-25% height=12.5", "block", None, 1.0, None),
        ("width=abc% height=+7", "block", None, None, 7),
        ("width=30% width=40", "block", 40, None, None),
        ("side=RIGHT", "right", None, None, None),
    ],
)
def test_figure_attribute_edges(
    attrs: str,
    side: str,
    width: int | None,
    width_percent: float | None,
    height: int | None,
):
    md = f":::figure{{{attrs}}}\n![alt](pic.png)\n:::\n"
    blocks, _lazy, _index = _assert_parser_invariants(md)
    figure = blocks[0]
    assert isinstance(figure, FigureBlock)
    assert (
        figure.side,
        figure.width,
        figure.width_percent,
        figure.height,
    ) == (side, width, width_percent, height)
    assert blocks_to_plain_text(blocks) == "alt"


def test_empty_figure_and_empty_blocks_leave_no_stray_index_separators():
    assert parse_markdown_blocks(":::figure\n:::\n") == ()
    assert parse_markdown_blocks(":::figure{width=50%}\n:::\n") == ()
    assert parse_markdown_blocks("![]()\n") == ()
    for markdown, expected in (
        (":::figure\n:::\n", ""),
        ("before\n\n:::figure\n:::\n\nafter\n", "before\n\nafter"),
        ("before\n\n```\n```\n\nafter\n", "before\n\nafter"),
        ("before\n\n![]()\n\nafter\n", "before\n\nafter"),
    ):
        blocks = parse_markdown_blocks(markdown)
        index = build_text_index(blocks)
        assert blocks_to_plain_text(blocks) == expected
        assert index.text == expected
        _assert_parser_invariants(markdown)


def test_figure_directives_inside_code_contexts_stay_code():
    for md in (
        "\t:::figure\n\t![a](p.png)\n\t:::\n",
        "    :::figure\n    ![a](p.png)\n    :::\n",
        "~~~\n:::figure\n~~~\n",
        "~~~~\n```\n:::figure\n```\n~~~~\n",
    ):
        blocks, _lazy, _index = _assert_parser_invariants(md)
        assert len(blocks) == 1 and isinstance(blocks[0], CodeBlock)
        assert ":::figure" in "\n".join(blocks[0].lines)

    nested = parse_markdown_blocks(
        ":::figure\n```\n![a](p.png)\nCap\n```\n:::\n"
    )
    assert isinstance(nested[0], FigureBlock)
    assert nested[0].alt == "a" and nested[0].path == "p.png"


def test_figure_caption_alignment_rejection_keeps_display_and_plain_fallback():
    md = ":::figure\n![alt](pic.png)\n# H<tr><td></foo><table># H\n:::\n"
    blocks, lazy, index = _assert_parser_invariants(md)
    figure = blocks[0]
    lazy_figure = lazy[0]
    assert isinstance(figure, FigureBlock) and isinstance(lazy_figure, FigureBlock)
    assert figure.caption == "H# H"
    assert lazy_figure.caption == "H# H"
    assert spans_to_plain(figure.caption_spans) == "H# H"
    assert figure.caption_spans == lazy_figure.caption_spans
    assert figure.sources == ()
    assert index.text == "H# H"
    seg = index.segments[0]
    assert seg.source is None
    assert markdown_for_range(index, md, seg.start, seg.end) == "H# H"


def test_reference_and_autolink_malformed_edges():
    md = "[ok][id] [broken][id [plain]\n\n[id]: https://e.com\n"
    blocks, _lazy, _index = _assert_parser_invariants(md)
    assert blocks_to_plain_text(blocks) == "ok [broken][id [plain]"
    assert [s.href for s in blocks[0].spans if s.kind is InlineKind.LINK] == [
        "https://e.com"
    ]
    missing = parse_markdown_blocks("see [label][ and [label\n")
    assert blocks_to_plain_text(missing) == "see [label][ and [label"
    assert all(s.kind is InlineKind.TEXT for s in missing[0].spans)

    angle = parse_markdown_blocks("<https://example.com and <https://ok.com>\n")
    assert blocks_to_plain_text(angle) == "<https://example.com and https://ok.com"
    links = [s for s in angle[0].spans if s.kind is InlineKind.LINK]
    assert [(s.text, s.href) for s in links] == [
        ("https://example.com", "https://example.com"),
        ("https://ok.com", "https://ok.com"),
    ]


def test_bare_url_trailing_punctuation_and_unbalanced_parens():
    md = (
        "see https://e.com/a. https://e.com/b, https://e.com/c; "
        "https://e.com/d: https://e.com/e! https://e.com/f?\n"
    )
    blocks, _lazy, _index = _assert_parser_invariants(md)
    assert [s.text for s in blocks[0].spans if s.kind is InlineKind.LINK] == [
        "https://e.com/a",
        "https://e.com/b",
        "https://e.com/c",
        "https://e.com/d",
        "https://e.com/e",
        "https://e.com/f",
    ]
    assert blocks_to_plain_text(blocks) == md.rstrip("\n")

    parens = (
        "(https://e.com/x) https://e.com/y) "
        "https://e.com/z(b) https://e.com/w(b))\n"
    )
    blocks, _lazy, _index = _assert_parser_invariants(parens)
    assert [s.text for s in blocks[0].spans if s.kind is InlineKind.LINK] == [
        "https://e.com/x",
        "https://e.com/y",
        "https://e.com/z(b)",
        "https://e.com/w(b)",
    ]
    assert blocks_to_plain_text(blocks) == parens.rstrip("\n")


def test_table_whitespace_and_oversized_cells():
    whitespace = "| A | B |\n|---|---|\n|   | x |\n| `   ` | y |\n"
    blocks, _lazy, index = _assert_parser_invariants(whitespace)
    table = blocks[0]
    assert isinstance(table, TableBlock)
    assert [[spans_to_plain(cell) for cell in row] for row in table.rows] == [
        ["", "x"],
        ["", "y"],
    ]
    assert blocks_to_plain_text(blocks) == "A\n\nB\n\nx\n\ny"
    assert index.text == "A\n\nB\n\nx\n\ny"

    oversized = "| A | B |\n|---|---|\n| x | y | z | w |\n"
    blocks, _lazy, _index = _assert_parser_invariants(oversized)
    table = blocks[0]
    assert isinstance(table, TableBlock)
    assert [[spans_to_plain(cell) for cell in row] for row in table.rows] == [
        ["x", "y"]
    ]


def test_ordered_list_start_edge_values():
    zero = parse_markdown_blocks("0. zero\n1. one\n")
    assert isinstance(zero[0], ListBlock) and zero[0].ordered is True
    assert zero[0].start == 0
    assert blocks_to_plain_text(zero) == "0. zero\n\n1. one"

    negative = parse_markdown_blocks("-3. neg\n-4. neg2\n")
    assert isinstance(negative[0], ParagraphBlock)
    assert blocks_to_plain_text(negative) == "-3. neg -4. neg2"

    huge = parse_markdown_blocks("999999999. huge\n")
    assert isinstance(huge[0], ListBlock) and huge[0].start == 999999999
    assert blocks_to_plain_text(huge) == "999999999. huge"

    merged = parse_markdown_blocks("999999999. huge\n1000000000. next\n")
    assert isinstance(merged[0], ListBlock) and merged[0].start == 999999999
    assert [spans_to_plain(item) for item in merged[0].items] == [
        "huge 1000000000. next"
    ]

    html_lists = parse_html_blocks(
        '<ol start="0"><li>z</li></ol>'
        '<ol start="-5"><li>n</li></ol>'
        '<ol start="999999999"><li>h</li></ol>'
    )
    assert [
        block.start if isinstance(block, ListBlock) else None
        for block in html_lists
    ] == [0, 1, 999999999]


def test_task_list_checkbox_sources_and_empty_items():
    md = "- [ ] todo\n- [x] done\n- plain\n"
    blocks, _lazy, index = _assert_parser_invariants(md)
    tasks = blocks[0]
    assert isinstance(tasks, ListBlock)
    assert [spans_to_plain(item) for item in tasks.items] == [
        "☐ todo",
        "☑ done",
        "plain",
    ]
    assert index.text == "• ☐ todo\n\n• ☑ done\n\n• plain"
    for plain_text, expected in (
        ("• ☐ todo", "- [ ] todo"),
        ("• ☑ done", "- [x] done"),
        ("• plain", "- plain"),
        ("☐ todo", "[ ] todo"),
        ("☑ done", "[x] done"),
        ("☐ ", "[ ] "),
        ("☑ ", "[x] "),
        ("☐", "["),
    ):
        pos = index.text.index(plain_text)
        copied = markdown_for_range(index, md, pos, pos + len(plain_text))
        assert copied.rstrip("\n") == expected

    empty_md = "- [ ] \n- [x] \n"
    empty_blocks, _lazy, empty_index = _assert_parser_invariants(empty_md)
    empty_list = empty_blocks[0]
    assert isinstance(empty_list, ListBlock)
    assert [spans_to_plain(item) for item in empty_list.items] == ["☐ ", "☑ "]
    for seg in empty_index.segments:
        assert seg.source is not None
    for plain_text, expected in (
        ("• ☐ ", "- [ ] "),
        ("• ☑ ", "- [x] "),
    ):
        pos = empty_index.text.index(plain_text)
        copied = markdown_for_range(
            empty_index, empty_md, pos, pos + len(plain_text)
        )
        assert copied.rstrip("\n") == expected

    literal = parse_markdown_blocks("- [ ]\n- [x]\n")
    assert isinstance(literal[0], ListBlock)
    assert [spans_to_plain(item) for item in literal[0].items] == ["[ ]", "[x]"]


def test_inline_html_malformed_and_break_edges():
    malformed = parse_markdown_blocks("a <b>bold <i>it\n")
    spans = malformed[0].spans
    assert spans_to_plain(spans) == "a bold it"
    italic = next(s for s in spans if s.text == "it")
    assert italic.kind is InlineKind.ITALIC
    assert italic.bold is True and italic.italic is True

    mismatched = parse_markdown_blocks("a <b>bold</i> tail\n")
    spans = mismatched[0].spans
    assert spans_to_plain(spans) == "a bold tail"
    bold = next(s for s in spans if s.bold)
    assert bold.text == "bold tail"

    breaks = parse_markdown_blocks("a<wbr>b<br>c<br/>d<BR>\n")
    assert blocks_to_plain_text(breaks) == "ab\nc\nd"


def test_inline_images_empty_and_formatted_alt():
    md = '![inline **alt**](a.png "title") and ![](b.png) and ![*it*](c.png)\n'
    blocks, _lazy, _index = _assert_parser_invariants(md)
    assert blocks_to_plain_text(blocks) == "inline alt and  and it"

    solo = "![**bold**](only.png)\n"
    solo_blocks, _lazy, solo_index = _assert_parser_invariants(solo)
    image = solo_blocks[0]
    assert isinstance(image, ImageBlock)
    assert image.alt == "bold" and image.path == "only.png"
    assert solo_index.text == "bold"
    assert markdown_for_range(solo_index, solo, 0, len(solo_index.text)).rstrip(
        "\n"
    ) == "![**bold**](only.png)"

    empty_alt = "![](only.png)\n"
    empty_blocks, _lazy, empty_index = _assert_parser_invariants(empty_alt)
    image = empty_blocks[0]
    assert isinstance(image, ImageBlock)
    assert image.alt == "" and image.path == "only.png"
    assert empty_index.text == "only.png"
    assert markdown_for_range(
        empty_index, empty_alt, 0, len(empty_index.text)
    ).rstrip("\n") == "![](only.png)"


# -- legacy inline scanner edges --------------------------------------------


def test_parse_inline_angle_autolinks_and_unbalanced_angle():
    link = parse_inline("<https://example.com>")
    assert [(s.kind, s.text, s.href) for s in link] == [
        (InlineKind.LINK, "https://example.com", "https://example.com")
    ]
    mailto = parse_inline("<mailto:a@b.c>")
    assert [(s.kind, s.text, s.href) for s in mailto] == [
        (InlineKind.LINK, "mailto:a@b.c", "mailto:a@b.c")
    ]
    literal = parse_inline("<not a link>")
    assert [(s.kind, s.text) for s in literal] == [
        (InlineKind.TEXT, "<not a link>")
    ]
    assert spans_to_plain(literal) == "<not a link>"

    unbalanced = parse_inline("<https://example.com")
    assert spans_to_plain(unbalanced) == "<https://example.com"
    assert [(s.kind, s.text) for s in unbalanced] == [
        (InlineKind.TEXT, "<"),
        (InlineKind.LINK, "https://example.com"),
    ]


@pytest.mark.parametrize(
    "text, expected_links, expected_plain",
    [
        (
            "https://example.com).",
            ["https://example.com"],
            "https://example.com).",
        ),
        (
            "(https://example.com/x)",
            ["https://example.com/x"],
            "(https://example.com/x)",
        ),
        (
            "https://e.com/a(b)",
            ["https://e.com/a(b)"],
            "https://e.com/a(b)",
        ),
        (
            "https://e.com/a(b))",
            ["https://e.com/a(b)"],
            "https://e.com/a(b))",
        ),
        (
            "https://e.com/a)),",
            ["https://e.com/a"],
            "https://e.com/a)),",
        ),
        (
            "see https://x.y/z?!",
            ["https://x.y/z"],
            "see https://x.y/z?!",
        ),
    ],
)
def test_parse_inline_trailing_paren_and_punctuation_urls(
    text: str, expected_links: list[str], expected_plain: str
):
    spans = parse_inline(text)
    assert spans_to_plain(spans) == expected_plain
    links = [s for s in spans if s.kind is InlineKind.LINK]
    assert [s.text for s in links] == expected_links
    assert all(s.href == s.text for s in links)


def test_parse_inline_malformed_links():
    for text in ("[label]", "[label](", "[label][ref]"):
        spans = parse_inline(text)
        assert spans_to_plain(spans) == text
        assert all(s.kind is InlineKind.TEXT for s in spans)

    unterminated = parse_inline("[label](http://x")
    assert spans_to_plain(unterminated) == "[label](http://x"
    assert [(s.kind, s.text, s.href) for s in unterminated] == [
        (InlineKind.TEXT, "[label](", None),
        (InlineKind.LINK, "http://x", "http://x"),
    ]

    empty_href = parse_inline("[label]()")
    assert [(s.kind, s.text, s.href) for s in empty_href] == [
        (InlineKind.LINK, "label", "")
    ]
    empty_label = parse_inline("[](u)")
    assert [(s.kind, s.text, s.href) for s in empty_label] == [
        (InlineKind.LINK, "", "u")
    ]
    for text in ("[a](b(c)d)", "[a [b](u)", "[unterminated"):
        spans = parse_inline(text)
        assert isinstance(spans, tuple) and spans
        assert all(isinstance(s.text, str) for s in spans)


# -- parse_inline_html malformed/attribute/colour parity --------------------


def _markdown_inline_spans(fragment: str):
    return tuple(
        span
        for block in parse_markdown_blocks(fragment)
        for span in getattr(block, "spans", ())
    )


@pytest.mark.parametrize(
    "fragment",
    [
        "<b>x</b>",
        "<SPAN STYLE='color:#abc'>x</SPAN>",
        "<span style=color:#abc>x</span>",
        '<font color="#aabbccdd">x</font>',
        '<font color="red">x</font>',
        '<span style="color:rgb(255,0,0)">x</span>',
        '<span style="color:rgba(0,0,255,50%)">x</span>',
        '<span style="color:#ff0000 !important; background-color:#0f0">x</span>',
        '<b><span style="font-weight:normal">normal</span>bold</b>',
        "<i>a<b>b</i>c</b>",
        "<b>unclosed",
        "a</b>b",
        "a<wbr>b",
        "a<br>b",
        '<a href="u" title="a > b">x</a>',
        '<a href="">x</a>',
        "<!-- comment -->x",
        '<span style="font-weight:700;font-style:oblique;'
        'text-decoration:line-through;vertical-align:super">x</span>',
        '<span style="vertical-align:super">x</span>',
    ],
)
def test_parse_inline_html_matches_markdown_inline_subset(fragment: str):
    assert parse_inline_html(fragment) == _markdown_inline_spans(fragment)


@pytest.mark.parametrize(
    "declaration, expected",
    [
        ("color:#abc", "#aabbcc"),
        ("color:#abcd", "#ddaabbcc"),
        ("color:#AABBCC", "#aabbcc"),
        ("color:#aabbccdd", "#ddaabbcc"),
        ("color:rgb(255, 0, 0)", "#ff0000"),
        ("color:rgb(100%, 50%, 0%)", "#ff8000"),
        ("color:rgb(300, -5, 0)", "#ff0000"),
        ("color:rgba(255,0,0,0.5)", "#80ff0000"),
        ("color:rgba(100%,0%,0%,50%)", "#80ff0000"),
        ("color:rgba(0,0,255,.5)", "#800000ff"),
        ("color:red", "red"),
        ("color:notacolor", None),
        ("color:#ff0000 !important", "#ff0000"),
        ("color:#12", None),
        ("color:#ggg", None),
        ("color:rgb(1,2)", None),
    ],
)
def test_parse_inline_html_colour_normalisation_matches_block_adapter(
    declaration: str, expected: str | None
):
    fragment = f'<span style="{declaration}">x</span>'
    spans = parse_inline_html(fragment)
    assert len(spans) == 1
    assert spans[0].color == expected
    blocks = parse_html_blocks(f"<p>{fragment}</p>")
    assert isinstance(blocks[0], ParagraphBlock)
    assert tuple(blocks[0].spans) == spans


def test_parse_inline_html_malformed_and_style_fallback():
    for fragment in ("<", "</>", "<!-- unterminated", "<b"):
        spans = parse_inline_html(fragment)
        assert isinstance(spans, tuple)
    assert parse_inline_html('<span style="color:#fff') == ()
    assert parse_inline_html("<!-- unterminated") == ()

    inherited = parse_inline_html(
        '<span style="color:#ff0000">'
        '<span style="color:invalid">x</span></span>'
    )
    assert len(inherited) == 1
    assert inherited[0].text == "x" and inherited[0].color == "#ff0000"

    highlight = parse_inline_html('<span style="background-color:#0f0">x</span>')
    assert highlight[0].highlight == "#00ff00"
    cleared = parse_inline_html(
        '<span style="background-color:#ff0000">'
        '<span style="background-color:transparent">x</span></span>'
    )
    assert cleared[0].text == "x" and cleared[0].highlight is None
