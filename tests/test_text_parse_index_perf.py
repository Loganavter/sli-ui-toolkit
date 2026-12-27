"""Parse/index equivalence for the span-wise text index and pipe-table scanner.

The base-commit digests below pin exact ``parse_help_blocks`` / ``build_text_index``
/ ``markdown_for_range`` output on a synthetic markup corpus and two repository
documents; they are byte-for-byte contracts, not timing assertions.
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

:::figure{side=right width=320}
![Alt text](assets/a.png)
Caption with *emphasis*
:::

![Solo](assets/b.png)

> quoted paragraph
"""

GOLDEN = {
    "synthetic": (
        "ef647e5bac3da03cc70ef712b63c2a1cfbb6e2e1a5420033773d38a0fecb65db",
        "33eaf9ad3f1b534c7f369bd3d9a51ff1709a6520c8f6f8c7cb333a3fc929720e",
        "69b0c70bd53e1616bf094af27b434fc9a5f67222fc137b1f90583189828ff94c",
        "ba0f241d0b7c8335d881c8b06be06551f0f30ba07ed5ce8ce181a11acaf72fd6",
    ),
    "catalog": (
        "394563e2507aa18007adcfaac673a3f9b531a1b0053b5b98ea96ae7de5cd0438",
        "f6b003b2f375f62d84947478f53a28245dff8947b4f50dbf3cef2ebab697ccc8",
        "1cadf8205bcf59f28846908f14a463461b66bee584970c674f6977f62254754a",
        "230364c76e7c1b36d65adfe5a18353d61197b18fb9a90803b421ee9454dc63e2",
    ),
    "readme": (
        "18ac0892ce3b5e9cf5887f8b5110736478875aa0b804cc057e874e968208b19d",
        "446676155424c7c9607d6543e2b3014c2697909c88cbd27523116bc97c700ef5",
        "e7609bd6a69d918a08aa4eda31575f9126af5ee551b4ba81888377ddcf7d04fe",
        "939bc8fa953e941161365f22cc2b31b0d48f595c2a01357842df98ee86ae4162",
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
    assert len(index.segments) == 25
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
    assert len(tables) == 2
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
    assert escaped_source.chars == (266, 267, 269)
    assert SYNTHETIC[267] == "\\" and SYNTHETIC[268] == "|" and SYNTHETIC[269] == "b"
    # Short rows are padded without source geometry on the padding cells.
    assert spans_to_plain(header_table.rows[1][1]) == ""
    assert spans_to_plain(header_table.rows[1][2]) == "short"
    assert spans_to_plain(header_table.rows[2][1]) == "x"
    assert header_table.sources[7].chars == ()
    assert header_table.sources[11].chars == ()
    # Second table has no separator row, so its first row is a body row.
    assert tables[1].header == ()
    assert len(tables[1].rows) == 2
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
    assert [spans_to_plain(c) for c in blocks[0].header] == ["a\\b", "c\\|d"]
    assert [spans_to_plain(c) for c in blocks[0].rows[0]] == ["e\\f", "g|h"]
    index = build_text_index(blocks)
    assert "a\\b" in index.text
    assert "e\\f" in index.text


def test_crlf_and_whitespace_only_pipe_cells():
    markdown = "|  a  |   |\r\n|---|---|\r\n| `x\\|y` |  |\r\n"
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
        "a  |   |\n|---|---|\n| `x\\|y`"
    )
