"""Markdown adapter (markdown-it tokens -> engine blocks) and document selection.

The first group pins the CommonMark/GFM converter's data model (headings keep
inline spans, lists keep nested order and task state) and its index text.
The second group is the regression for selecting across the separate heading
blocks: strict glyph hit-testing still answers None in the block gap and past
a short heading's text, while a drag extension clamps to the nearest block
edge so the selection does not freeze or collapse.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent

from sli_ui_toolkit.ui.widgets.text.engine.layout.hit_test import (
    hit_test_text_offset,
    nearest_text_offset,
)
from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    BlockquoteBlock,
    CodeBlock,
    HeadingBlock,
    HrBlock,
    InlineKind,
    ListBlock,
    ParagraphBlock,
    TableBlock,
    blocks_to_plain_text,
    spans_to_plain,
)
from sli_ui_toolkit.ui.widgets.text.engine.mdit_blocks import (
    parse_markdown_blocks,
)
from sli_ui_toolkit.ui.widgets.text.engine.text_index import (
    assert_index_matches_blocks,
    build_text_index,
)

MD_HEADINGS = "# Heading One\n## Heading Two\n\nBody text here.\n"


def _mouse(kind, point, *, button, buttons):
    return QMouseEvent(
        kind,
        QPointF(point),
        QPointF(point),
        button,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )


def _canvas(view):
    if hasattr(view, "label"):
        return view.label.canvas()
    return view.canvas()


def _heading_view(qapp, kind: str):
    from sli_ui_toolkit.widgets import RichTextView, Text

    if kind == "text":
        view = Text("", mode="document")
        view.resize(520, 320)
        view.show()
        qapp.processEvents()
        view.set_markdown(MD_HEADINGS)
    else:
        view = RichTextView()
        view.resize(520, 320)
        view.show()
        qapp.processEvents()
        view.setMarkdown(MD_HEADINGS)
    qapp.processEvents()
    return view


def _drag(canvas, start: QPointF, end: QPointF) -> None:
    canvas.mousePressEvent(
        _mouse(
            QEvent.Type.MouseButtonPress,
            start,
            button=Qt.MouseButton.LeftButton,
            buttons=Qt.MouseButton.LeftButton,
        )
    )
    canvas.mouseMoveEvent(
        _mouse(
            QEvent.Type.MouseMove,
            end,
            button=Qt.MouseButton.NoButton,
            buttons=Qt.MouseButton.LeftButton,
        )
    )
    canvas.mouseReleaseEvent(
        _mouse(
            QEvent.Type.MouseButtonRelease,
            end,
            button=Qt.MouseButton.LeftButton,
            buttons=Qt.MouseButton.NoButton,
        )
    )


# -- markdown-it adapter ----------------------------------------------------


def test_commonmark_gfm_features_map_to_engine_blocks():
    blocks = parse_markdown_blocks(
        "Title\n=====\n\n"
        "> quoted **bold**\n\n"
        "before\n\n---\n\nafter\n\n"
        "| A | B |\n|---|---|\n| `x` | ~~y~~ |\n\n"
        "see https://example.com/x and [docs][d]\n\n"
        "[d]: https://example.com/docs\n"
    )
    assert isinstance(blocks[0], HeadingBlock) and blocks[0].text == "Title"
    quote = next(block for block in blocks if isinstance(block, BlockquoteBlock))
    assert len(quote.children) == 1 and isinstance(quote.children[0], ParagraphBlock)
    assert any(isinstance(block, HrBlock) for block in blocks)
    table = next(block for block in blocks if isinstance(block, TableBlock))
    assert [spans_to_plain(cell) for cell in table.header] == ["A", "B"]
    assert [[spans_to_plain(cell) for cell in row] for row in table.rows] == [["x", "y"]]
    assert any(
        span.kind is InlineKind.STRIKE
        for row in table.rows for cell in row for span in cell
    )
    links = [
        span.href
        for block in blocks if isinstance(block, ParagraphBlock)
        for span in block.spans if span.kind is InlineKind.LINK
    ]
    assert "https://example.com/x" in links
    assert "https://example.com/docs" in links

    index = build_text_index(blocks)
    assert_index_matches_blocks(blocks, index)


def test_heading_keeps_inline_spans_and_strips_anchor_directive():
    blocks = parse_markdown_blocks(
        "# **Bold** and `code` [link](https://x.y) {#slug}\n"
    )
    heading = blocks[0]
    assert isinstance(heading, HeadingBlock)
    assert heading.text == "Bold and code link"
    assert heading.anchor == "slug"
    kinds = {span.kind for span in heading.spans}
    assert {InlineKind.BOLD, InlineKind.CODE, InlineKind.LINK} <= kinds
    assert all("{#" not in span.text for span in heading.spans)

    index = build_text_index(blocks)
    assert index.text == "Bold and code link"
    assert index.styles[index.text.index("code")].kind is InlineKind.CODE
    assert index.styles[index.text.index("Bold")].bold is True
    assert_index_matches_blocks(blocks, index)


def test_nested_lists_keep_order_nesting_and_item_content():
    blocks = parse_markdown_blocks(
        "- outer\n  - inner\n    - deep\n- outer2\n"
    )
    top = blocks[0]
    assert isinstance(top, ListBlock)
    assert [spans_to_plain(item) for item in top.items] == ["outer", "outer2"]
    assert top.nested and isinstance(top.nested[0][0], ListBlock)
    inner = top.nested[0][0]
    assert [spans_to_plain(item) for item in inner.items] == ["inner"]
    assert inner.nested and isinstance(inner.nested[0][0], ListBlock)
    deep = inner.nested[0][0]
    assert [spans_to_plain(item) for item in deep.items] == ["deep"]

    index = build_text_index(blocks)
    assert index.text == blocks_to_plain_text(blocks)
    assert index.text.index("outer") < index.text.index("inner") < index.text.index("deep") < index.text.index("outer2")


def test_list_items_keep_other_nested_blocks_and_task_state():
    blocks = parse_markdown_blocks(
        "- item\n\n  > quote\n\n  ```py\n  x = 1\n  ```\n- next\n"
    )
    first = blocks[0]
    assert isinstance(first, ListBlock)
    assert [spans_to_plain(item) for item in first.items] == ["item", "next"]
    assert [type(child) for child in first.nested[0]] == [BlockquoteBlock, CodeBlock]
    index = build_text_index(blocks)
    assert_index_matches_blocks(blocks, index)

    tasks = parse_markdown_blocks("- [ ] todo\n- [x] done\n")[0]
    assert isinstance(tasks, ListBlock)
    assert [spans_to_plain(item) for item in tasks.items] == ["☐ todo", "☑ done"]
    assert_index_matches_blocks((tasks,), build_text_index((tasks,)))


# -- selection across separate heading blocks -------------------------------


@pytest.mark.parametrize("kind", ["text", "rich"])
def test_drag_selection_spans_separate_heading_blocks(qapp, kind):
    view = _heading_view(qapp, kind)
    try:
        canvas = _canvas(view)
        layout = canvas._document_layout
        index = canvas._document_index
        inset_left, inset_top = canvas._doc_inset[0], canvas._doc_inset[1]
        first, second = layout.text_fragments[0], layout.text_fragments[1]
        assert index.text[first.global_start:first.global_end] == "Heading One"
        assert index.text[second.global_start:second.global_end] == "Heading Two"

        start = QPointF(
            inset_left + first.rect.left() + 2,
            inset_top + first.rect.top() + 10,
        )
        # Past the short heading's last glyph: the strict hit-test is a miss,
        # but a drag extension must still land at that heading's end.
        end = QPointF(
            inset_left + second.rect.left() + second.rect.width() - 2,
            inset_top + second.rect.top() + 10,
        )
        assert hit_test_text_offset(
            layout, canvas._doc_layout_pos(end.toPoint())
        ) is None
        _drag(canvas, start, end)
        assert canvas.selected_plain_text() == "Heading One\n\nHeading Two"
    finally:
        view.close()
        view.deleteLater()


def test_drag_across_block_gap_does_not_collapse_the_selection(qapp):
    view = _heading_view(qapp, "rich")
    try:
        canvas = _canvas(view)
        layout = canvas._document_layout
        first, second = layout.text_fragments[0], layout.text_fragments[1]
        inset_left, inset_top = canvas._doc_inset[0], canvas._doc_inset[1]
        start = QPointF(
            inset_left + first.rect.left() + 2,
            inset_top + first.rect.top() + 10,
        )
        midpoint_layout_y = (first.rect.bottom() + second.rect.top()) / 2
        in_gap = QPointF(
            inset_left + first.rect.left() + 2,
            inset_top + midpoint_layout_y - 1,
        )
        canvas.mousePressEvent(
            _mouse(
                QEvent.Type.MouseButtonPress,
                start,
                button=Qt.MouseButton.LeftButton,
                buttons=Qt.MouseButton.LeftButton,
            )
        )
        canvas.mouseMoveEvent(
            _mouse(
                QEvent.Type.MouseMove,
                in_gap,
                button=Qt.MouseButton.NoButton,
                buttons=Qt.MouseButton.LeftButton,
            )
        )
        assert canvas.selected_plain_text() == "Heading One"
        below_gap = QPointF(in_gap.x(), inset_top + midpoint_layout_y + 1)
        canvas.mouseMoveEvent(
            _mouse(
                QEvent.Type.MouseMove,
                below_gap,
                button=Qt.MouseButton.NoButton,
                buttons=Qt.MouseButton.LeftButton,
            )
        )
        selected = canvas.selected_plain_text()
        assert selected.startswith("Heading One")
        assert selected.endswith("\n\n")
    finally:
        view.close()
        view.deleteLater()


def test_nearest_text_offset_clamps_off_glyph_drags(qapp):
    view = _heading_view(qapp, "text")
    try:
        canvas = _canvas(view)
        layout = canvas._document_layout
        first, second = layout.text_fragments[0], layout.text_fragments[1]
        gap_mid = (first.rect.bottom() + second.rect.top()) / 2
        past_end = QPointF(second.rect.right() - 2, second.rect.center().y())

        assert hit_test_text_offset(layout, past_end) is None
        assert nearest_text_offset(layout, past_end) == second.global_end
        assert nearest_text_offset(
            layout, QPointF(first.rect.left() + 2, gap_mid - 1)
        ) == first.global_end
        assert nearest_text_offset(
            layout, QPointF(first.rect.left() + 2, gap_mid + 1)
        ) == second.global_start
        below = QPointF(first.rect.left() + 2, layout.height + 40)
        assert nearest_text_offset(layout, below) == layout.text_fragments[-1].global_end
        above = QPointF(first.rect.left() + 2, first.rect.top() - 40)
        assert nearest_text_offset(layout, above) == first.global_start
    finally:
        view.close()
        view.deleteLater()
