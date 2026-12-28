"""Table rows shorter than the column count share one plain-text contract.

``blocks_to_plain_text`` emits one part per non-empty cell, while the layout
keys each cell's text-index segment by ``row_index * col_count + col_index``.
Empty cells (including the padded cells of a short pipe row) carry no text
part, so the text index must not emit a block separator for them.
"""

from __future__ import annotations

from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    InlineKind,
    InlineSpan,
    TableBlock,
    blocks_to_plain_text,
)
from sli_ui_toolkit.ui.widgets.text.engine.markdown_copy import markdown_for_range
from sli_ui_toolkit.ui.widgets.text.engine.mdit_blocks import parse_markdown_blocks
from sli_ui_toolkit.ui.widgets.text.engine.text_index import (
    assert_index_matches_blocks,
    build_text_index,
)
from tests.markdown_corpus import (
    TABLE_EMPTY_CELL_CASES,
    TABLE_EXTRA_CELLS_MD,
    TABLE_FULL_WIDTH_MD,
    TABLE_INLINE_MIXED_CELLS_MD,
    TABLE_MIXED_SHORT_ROW_MD,
    TABLE_MULTI_SHORT_ROWS_MD,
    TABLE_PLAIN_TEXT_CASES,
    TABLE_SHORT_ROW_MD,
    parse_table_markdown,
)


def test_short_row_index_matches_blocks():
    md = TABLE_SHORT_ROW_MD
    blocks, table = parse_table_markdown(md)
    assert [len(row) for row in table.rows] == [3]
    assert [ [s.text for s in cell] for cell in table.rows[0] ] == [["x"], [], []]
    index = build_text_index(blocks)
    assert_index_matches_blocks(blocks, index)
    assert index.text == "a\n\nb\n\nc\n\nx"
    assert [(s.list_item_index, index.text[s.start:s.end]) for s in index.segments] == [
        (0, "a"), (1, "b"), (2, "c"), (3, "x"),
    ]
    assert markdown_for_range(index, md, 0, len(index.text)) == (
        "a | b | c |\n|---|---|---|\n| x"
    )


def test_empty_row_and_empty_cells():
    for case in TABLE_EMPTY_CELL_CASES:
        md = case.markdown
        blocks, _table_block = parse_table_markdown(md)
        index = build_text_index(blocks)
        assert_index_matches_blocks(blocks, index)
        assert index.text == case.plain
        assert [(s.list_item_index, index.text[s.start:s.end]) for s in index.segments] == list(case.segments)
        assert markdown_for_range(index, md, 0, len(index.text)) == case.copy


def test_multiple_short_rows_and_extra_cells():
    md = TABLE_MULTI_SHORT_ROWS_MD
    blocks, table = parse_table_markdown(md)
    assert [len(row) for row in table.rows] == [3, 3]
    assert len(table.sources) == 9
    index = build_text_index(blocks)
    assert_index_matches_blocks(blocks, index)
    assert index.text == "a\n\nb\n\nc\n\nx\n\np\n\nq"
    assert [(s.list_item_index, index.text[s.start:s.end]) for s in index.segments] == [
        (0, "a"), (1, "b"), (2, "c"), (3, "x"), (6, "p"), (7, "q"),
    ]
    assert markdown_for_range(index, md, 0, len(index.text)) == (
        "a | b | c |\n|---|---|---|\n| x |\n| p | q"
    )
    for seg in index.segments:
        assert markdown_for_range(index, md, seg.start, seg.end) == index.text[seg.start:seg.end]

    extra = TABLE_EXTRA_CELLS_MD
    blocks, table = parse_table_markdown(extra)
    assert [len(row) for row in table.rows] == [2]
    index = build_text_index(blocks)
    assert_index_matches_blocks(blocks, index)
    assert index.text == "a\n\nb\n\nx\n\ny"


def test_source_alignment_and_partial_selection_never_cross_binds_missing_cells():
    md = TABLE_MIXED_SHORT_ROW_MD
    blocks, table = parse_table_markdown(md)
    index = build_text_index(blocks)
    assert_index_matches_blocks(blocks, index)
    assert len(table.sources) == len(table.header) + sum(len(row) for row in table.rows)
    for seg in index.segments:
        assert seg.source is not None
        assert len(seg.source.chars) == seg.end - seg.start
        assert index.text[seg.start:seg.end] == "".join(
            md[o] for o in seg.source.chars
        )
        assert markdown_for_range(index, md, seg.start, seg.end) in md
    x_start = index.text.index("x")
    assert markdown_for_range(index, md, x_start, x_start + 1) == "**x**"
    q_start = index.text.index("q")
    assert markdown_for_range(index, md, q_start, q_start + 1) == "q"
    assert markdown_for_range(index, md, x_start, q_start + 1) == (
        "**x** |  | z |\n| q"
    )


def test_full_width_table_parity_with_hand_built_empty_cells():
    md = TABLE_FULL_WIDTH_MD
    blocks, table = parse_table_markdown(md)
    index = build_text_index(blocks)
    assert_index_matches_blocks(blocks, index)
    assert index.text == blocks_to_plain_text(blocks) == "a\n\nb\n\nc\n\nx\n\ny\n\nz"
    assert markdown_for_range(index, md, 0, len(index.text)) == (
        "a | b | c |\n|---|---|---|\n| x | y | z"
    )
    empty = (InlineSpan(InlineKind.TEXT, ""),)
    hand = TableBlock(
        header=((InlineSpan(InlineKind.TEXT, "a"),), empty, empty),
        rows=(((InlineSpan(InlineKind.TEXT, "x"),), empty, empty),),
    )
    hand_index = build_text_index((hand,))
    assert_index_matches_blocks((hand,), hand_index)
    assert hand_index.text == "a\n\nx"


def test_hand_built_whitespace_only_cells_match_blocks():
    empty = (InlineSpan(InlineKind.TEXT, ""),)
    for ws in (" ", " \t\n ", "\t", "\n"):
        whitespace = (InlineSpan(InlineKind.TEXT, ws),)
        hand = TableBlock(
            header=((InlineSpan(InlineKind.TEXT, "a"),), whitespace, empty),
            rows=(((InlineSpan(InlineKind.TEXT, "x"),), whitespace),),
        )
        index = build_text_index((hand,))
        assert_index_matches_blocks((hand,), index)
        assert index.text == blocks_to_plain_text((hand,)) == "a\n\nx"
        assert [(s.list_item_index, index.text[s.start:s.end]) for s in index.segments] == [
            (0, "a"), (3, "x"),
        ]

    for md, expected in TABLE_PLAIN_TEXT_CASES:
        parsed = parse_markdown_blocks(md)
        index = build_text_index(parsed)
        assert_index_matches_blocks(parsed, index)
        assert index.text == blocks_to_plain_text(parsed) == expected
