"""Parse/index equivalence for the span-wise text index and pipe-table scanner.

The digests below pin exact ``parse_markdown_blocks`` (``parse_help_blocks``
alias) / ``build_text_index`` / ``markdown_for_range`` output on a synthetic
markup corpus and two repository documents; they are byte-for-byte contracts,
not timing assertions.
"""

from __future__ import annotations

import hashlib
import pathlib

from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    CodeBlock,
    FigureBlock,
    HeadingBlock,
    InlineKind,
    ListBlock,
    ParagraphBlock,
    SourceRange,
    TableBlock,
    parse_help_blocks,
    parse_inline,
    spans_to_plain,
)
from sli_ui_toolkit.ui.widgets.text.engine.markdown_copy import markdown_for_range
from sli_ui_toolkit.ui.widgets.text.engine.text_index import (
    CharStyle,
    TextRoleKind,
    assert_index_matches_blocks,
    build_text_index,
)
from tests.markdown_corpus import (
    FIGURE_CAPTION_BLOCK_MD,
    STANDALONE_IMAGE_BLOCK_MD,
    TABLE_CRLF_ESCAPED_PIPE_COPY,
    TABLE_CRLF_ESCAPED_PIPE_MD,
)

ROOT = pathlib.Path(__file__).resolve().parent.parent

SYNTHETIC = """# Title {#top}

Plain paragraph with **bold**, *italic*, `code`, [link](help://x),
https://example.com/path. and <mailto:a@b.c>.

## Lists

- **first** `alpha`
- second with [nested](help://y)
3. ordered start
4. fourth

| Name | Value | Notes |
|---|---:|:---:|
| `a\\|b` | **strong** | [ref](u) |
| plain |  | short |
| long cell | x |

No header table:

| A | B |
| C |

```python
line 1
line 2
```
""" + "\n" + FIGURE_CAPTION_BLOCK_MD + "\n" + STANDALONE_IMAGE_BLOCK_MD + "\n> quoted paragraph\n"

GOLDEN = {
    "synthetic": (
        "36c1a9ea1fbf2deccf405db19f3e0ba12ecdd7cf068c559206ff7478df2e3d88",
        "b95a096c21b4af432fe34e08db40724b0797cfba7d8d4b46b2cd43eb39a85d3e",
        "69b0c70bd53e1616bf094af27b434fc9a5f67222fc137b1f90583189828ff94c",
        "b92449f3f3d734f4934376e78fe48d2e4a82f1f115fa94e83974dcf7c6c14dd6",
    ),
    "catalog": (
        "1c5b1c944b4c683580a123732307cb7f92f2458be3d29825e24bb5fd9cf4d3af",
        "4e82830d2ff30d01fb16ced244321e5e717456e036377f0948f4917c481c8377",
        "900610fede224af14cb38fbc84f8a631562cb8b26c868cc85edd8ce11b5c0ec1",
        "72b0251841ba50682cef74f77ae6a4e178dd4b4091960679f074c04ef9fe3b7b",
    ),
    "readme": (
        "29b5779468632f98e90eb142dadacd99f1b404db325555af5b4db4815ec8ecbe",
        "f3e68c0850d7ce73cd516258f8bfe777a6154852dc781befbe0c600e5b9fdf66",
        "e7609bd6a69d918a08aa4eda31575f9126af5ee551b4ba81888377ddcf7d04fe",
        "36440cb72c9189bafc256812531cbef38d77b665c4e70b69691311d2c1e83a3a",
    ),
}


def _digest(value: object) -> str:
    return hashlib.sha256(repr(value).encode("utf-8")).hexdigest()


def _corpus(name: str) -> str:
    if name == "synthetic":
        return SYNTHETIC
    path = ROOT / ("docs/user/API_CATALOG.md" if name == "catalog" else "README.md")
    return path.read_text(encoding="utf-8")


def test_base_golden_digests_synthetic_and_repo_documents():
    for name, expected in GOLDEN.items():
        markdown = _corpus(name)
        blocks = parse_help_blocks(markdown)
        index = build_text_index(blocks)
        q = len(index.text) // 3
        actual = (
            _digest(blocks),
            _digest(index),
            _digest(markdown_for_range(index, markdown, 0, len(index.text))),
            _digest(markdown_for_range(index, markdown, q, q * 2)),
        )
        assert actual == expected, name


def test_parallel_arrays_and_segment_geometry():
    blocks = parse_help_blocks(SYNTHETIC)
    index = build_text_index(blocks)
    assert len(index.text) == len(index.styles) == len(index.roles) == 333
    assert len(index.segments) == 23
    for seg in index.segments:
        assert 0 <= seg.start < seg.end <= len(index.text)
        if seg.source is not None:
            assert len(seg.source.chars) == seg.end - seg.start
    heading = blocks[0]
    assert isinstance(heading, HeadingBlock)
    assert heading.anchor == "top"
    assert heading.sources[0].part == SourceRange(0, 14)
    assert heading.sources[0].emit == SourceRange(0, 7)
    assert index.roles[0].kind == TextRoleKind.HEADING
    assert index.roles[0].heading_level == 1
    assert index.styles[0] == CharStyle(InlineKind.TEXT)


def test_table_cells_escapes_alignment_and_source_slices():
    blocks = parse_help_blocks(SYNTHETIC)
    tables = [b for b in blocks if isinstance(b, TableBlock)]
    assert len(tables) == 1
    header_table = tables[0]
    assert len(header_table.header) == 3
    assert len(header_table.rows) == 3
    assert header_table.sources[0].part == SourceRange(223, 227)
    assert header_table.sources[0].chars == (223, 224, 225, 226)
    # \| is one plain character whose source offset points at the backslash.
    escaped = header_table.rows[0][0]
    assert spans_to_plain(escaped) == "a|b"
    escaped_source = header_table.sources[3]
    assert escaped_source.part == SourceRange(265, 271)
    assert escaped_source.chars == (266, 268, 269)
    assert SYNTHETIC[267] == "\\" and SYNTHETIC[268] == "|" and SYNTHETIC[269] == "b"
    # Short rows keep their own cell count; missing cells are padded by layout.
    assert len(header_table.rows[1]) == 3
    assert spans_to_plain(header_table.rows[1][1]) == ""
    assert spans_to_plain(header_table.rows[1][2]) == "short"
    assert spans_to_plain(header_table.rows[2][1]) == "x"
    assert header_table.sources[7].chars == ()
    assert header_table.sources[11].chars == ()
    # GFM pipe rows without a delimiter row are an ordinary paragraph.
    assert any(
        "| A | B |" in "".join(s.text for s in b.spans)
        for b in blocks
        if isinstance(b, ParagraphBlock)
    )
    index = build_text_index(blocks)
    start = index.text.index("a|b")
    assert markdown_for_range(index, SYNTHETIC, start, start + 3) == "`a\\|b`"


def test_inline_spans_and_styles_survive_span_wise_index():
    spans = parse_inline("**bold** and *italic* and `code` and [link](u) and https://x.com/a.")
    assert [(s.kind, s.text) for s in spans] == [
        (InlineKind.BOLD, "bold"),
        (InlineKind.TEXT, " and "),
        (InlineKind.ITALIC, "italic"),
        (InlineKind.TEXT, " and "),
        (InlineKind.CODE, "code"),
        (InlineKind.TEXT, " and "),
        (InlineKind.LINK, "link"),
        (InlineKind.TEXT, " and "),
        (InlineKind.LINK, "https://x.com/a"),
        (InlineKind.TEXT, "."),
    ]
    blocks = parse_help_blocks("**bold** `code` [link](u)\n")
    index = build_text_index(blocks)
    assert_index_matches_blocks(blocks, index)
    assert index.text == "bold code link"
    assert index.styles[0] == CharStyle(InlineKind.BOLD, bold=True)
    assert index.styles[5] == CharStyle(InlineKind.CODE)
    assert index.styles[10] == CharStyle(InlineKind.LINK, href="u")


def test_lists_code_figures_and_quote_roles():
    blocks = parse_help_blocks(SYNTHETIC)
    assert isinstance(blocks[3], ListBlock)
    assert blocks[3].ordered is False
    assert isinstance(blocks[4], ListBlock)
    assert blocks[4].ordered is True
    assert blocks[4].start == 3
    code = next(b for b in blocks if isinstance(b, CodeBlock))
    assert code.lines == ("line 1", "line 2")
    figure = next(b for b in blocks if isinstance(b, FigureBlock))
    assert figure.caption == "Caption with emphasis"
    assert figure.caption_spans
    index = build_text_index(blocks)
    assert index.text.count("• ") == 2
    assert "3. ordered start" in index.text
    assert "line 1\nline 2" in index.text
    assert index.roles[index.text.index("line 1")].kind == TextRoleKind.BODY
    assert "Caption with emphasis" in index.text


def test_lone_backslash_in_pipe_cell_is_literal_text():
    markdown = "| a\\b | c\\\\|d |\n|---|---|\n| e\\f | g\\|h |\n"
    blocks = parse_help_blocks(markdown)
    assert isinstance(blocks[0], TableBlock)
    assert [spans_to_plain(c) for c in blocks[0].header] == ["a\\b", "c|d"]
    assert [spans_to_plain(c) for c in blocks[0].rows[0]] == ["e\\f", "g|h"]
    index = build_text_index(blocks)
    assert "a\\b" in index.text
    assert "e\\f" in index.text


def test_crlf_and_whitespace_only_pipe_cells():
    markdown = TABLE_CRLF_ESCAPED_PIPE_MD
    blocks = parse_help_blocks(markdown)
    index = build_text_index(blocks)
    assert isinstance(blocks[0], TableBlock)
    assert [spans_to_plain(c) for c in blocks[0].header] == ["a", ""]
    assert [spans_to_plain(c) for c in blocks[0].rows[0]] == ["x|y", ""]
    assert blocks[0].sources[1].chars == ()
    assert blocks[0].sources[3].chars == ()
    start = index.text.index("x|y")
    assert markdown_for_range(index, markdown, start, start + 3) == "`x\\|y`"
    assert markdown_for_range(index, markdown, 0, len(index.text)) == (
        TABLE_CRLF_ESCAPED_PIPE_COPY
    )
