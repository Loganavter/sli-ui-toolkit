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
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.text.engine.html_blocks import parse_html_blocks
from sli_ui_toolkit.ui.widgets.text.engine.layout.builder import layout_document
from sli_ui_toolkit.ui.widgets.text.engine.layout.constants import (
    QUOTE_INDENT,
    QUOTE_RULE_WIDTH,
    QUOTE_RULE_X,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.hit_test import (
    hit_test_text_offset,
    nearest_text_offset,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.paint import paint_layout
from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    BlockquoteBlock,
    CodeBlock,
    FigureBlock,
    HeadingBlock,
    HrBlock,
    InlineKind,
    ListBlock,
    ParagraphBlock,
    TableBlock,
    blocks_to_plain_text,
    parse_help_blocks,
    spans_to_plain,
)
from sli_ui_toolkit.ui.widgets.text.engine.mdit_blocks import (
    parse_markdown_blocks,
)
from sli_ui_toolkit.ui.widgets.text.engine.text_index import (
    assert_index_matches_blocks,
    build_text_index,
)
from tests.markdown_corpus import (
    HEADING_INLINE_ANCHOR_MD,
    NESTED_LIST_MD,
    ORDERED_START_LIST_MD,
    TASK_LIST_MD,
)

_WHITE = QColor(255, 255, 255)


def _layout(blocks, width: float = 400.0):
    index = build_text_index(blocks)
    assert_index_matches_blocks(blocks, index)
    theme = ThemeManager.get_instance()
    return index, layout_document(blocks, index, width, theme), theme


def _render(blocks, width: float = 400.0):
    index, layout, theme = _layout(blocks, width)
    image = QImage(
        max(1, int(width)),
        max(1, int(layout.height) + 2),
        QImage.Format.Format_ARGB32,
    )
    image.fill(_WHITE)
    painter = QPainter(image)
    paint_layout(
        painter,
        layout,
        selection_start=None,
        selection_end=None,
        theme=theme,
    )
    painter.end()
    return index, layout, image, theme


def _ink_bbox(image: QImage, rect: QRectF) -> tuple[int, int] | None:
    xs: list[int] = []
    x0 = max(0, int(rect.left()))
    x1 = min(image.width(), int(rect.right()) + 1)
    y0 = max(0, int(rect.top()))
    y1 = min(image.height(), int(rect.bottom()) + 1)
    for y in range(y0, y1):
        for x in range(x0, x1):
            if image.pixelColor(x, y) != _WHITE:
                xs.append(x)
    if not xs:
        return None
    return min(xs), max(xs)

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
        view = Text("", mode="rich")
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
    blocks = parse_markdown_blocks(HEADING_INLINE_ANCHOR_MD)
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
    blocks = parse_markdown_blocks(NESTED_LIST_MD)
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

    tasks = parse_markdown_blocks(TASK_LIST_MD)[0]
    assert isinstance(tasks, ListBlock)
    assert [spans_to_plain(item) for item in tasks.items] == ["☐ todo", "☑ done"]
    assert_index_matches_blocks((tasks,), build_text_index((tasks,)))


def test_figure_directive_inside_code_fence_stays_code():
    fenced = parse_markdown_blocks(
        "```\n"
        ":::figure{side=right}\n"
        "![alt](pic.png)\n"
        "Cap\n"
        ":::\n"
        "```\n"
    )
    assert len(fenced) == 1 and isinstance(fenced[0], CodeBlock)
    assert fenced[0].lines == (
        ":::figure{side=right}",
        "![alt](pic.png)",
        "Cap",
        ":::",
    )

    normal = parse_markdown_blocks(
        ":::figure{side=right}\n![alt](pic.png)\nCap\n:::\n"
    )
    assert len(normal) == 1 and isinstance(normal[0], FigureBlock)
    assert normal[0].side == "right" and normal[0].caption == "Cap"


def test_inline_html_subset_reuses_html_styles_and_breaks_lines():
    blocks = parse_markdown_blocks(
        'a <b>bold</b> <i>it</i> <u>u</u> <s>s</s> '
        '<span style="color:#ff0000; font-weight:bold">red</span> '
        '<a href="https://x.y">link</a><br>next <foo>raw</foo>\n'
    )
    assert len(blocks) == 1 and isinstance(blocks[0], ParagraphBlock)
    spans = blocks[0].spans
    by_text = {span.text.strip(): span for span in spans if span.text.strip()}
    assert by_text["bold"].kind is InlineKind.BOLD and by_text["bold"].bold
    assert by_text["it"].kind is InlineKind.ITALIC
    assert by_text["u"].underline and by_text["s"].strike
    red = next(span for span in spans if "red" in span.text)
    assert red.bold is True and red.color == "#ff0000"
    link = next(span for span in spans if "link" in span.text)
    assert link.kind is InlineKind.LINK and link.href == "https://x.y"
    assert "raw" in spans_to_plain(spans)
    assert spans_to_plain(spans) == "a bold it u s red link\nnext raw"
    assert build_text_index(blocks).text == "a bold it u s red link\nnext raw"

    malformed = parse_markdown_blocks("before <b>unclosed\n")
    assert "before unclosed" in blocks_to_plain_text(malformed)


def test_gfm_table_alignment_reaches_blocks_and_layout():
    blocks = parse_markdown_blocks(
        "| left | center | right |\n"
        "|:--|:-:|--:|\n"
        "| one | two | three |\n"
    )
    table = blocks[0]
    assert isinstance(table, TableBlock)
    assert table.aligns == (
        ("left", "center", "right"),
        ("left", "center", "right"),
    )

    index, layout, image, _theme = _render(blocks, 480)
    alignment_by_text = {}
    for frag in layout.text_fragments:
        text = index.text[frag.global_start:frag.global_end]
        alignment_by_text[text] = int(frag.layout.textOption().alignment())
    assert alignment_by_text["one"] == int(Qt.AlignmentFlag.AlignLeft)
    assert alignment_by_text["two"] == int(Qt.AlignmentFlag.AlignHCenter)
    assert alignment_by_text["three"] == int(Qt.AlignmentFlag.AlignRight)

    frag_by_text = {
        index.text[f.global_start:f.global_end]: f for f in layout.text_fragments
    }
    left_bbox = _ink_bbox(image, frag_by_text["one"].rect)
    center_bbox = _ink_bbox(image, frag_by_text["two"].rect)
    right_bbox = _ink_bbox(image, frag_by_text["three"].rect)
    assert left_bbox and center_bbox and right_bbox
    assert center_bbox[0] > frag_by_text["two"].rect.left() + 5
    assert right_bbox[1] > frag_by_text["three"].rect.right() - 10


def test_ordered_list_start_is_kept_by_both_parsers_and_html():
    for parse in (parse_markdown_blocks, parse_help_blocks):
        blocks = parse(ORDERED_START_LIST_MD)
        first = blocks[0]
        assert isinstance(first, ListBlock)
        assert first.ordered is True and first.start == 3
        assert blocks_to_plain_text(blocks) == "3. third\n\n4. fourth"
        index = build_text_index(blocks)
        assert index.text == "3. third\n\n4. fourth"
        assert_index_matches_blocks(blocks, index)

    html_blocks = parse_html_blocks('<ol start="3"><li>third</li></ol>')
    assert isinstance(html_blocks[0], ListBlock)
    assert html_blocks[0].start == 3
    assert blocks_to_plain_text(html_blocks) == "3. third"


def test_inline_code_and_image_inside_link_keep_target():
    blocks = parse_markdown_blocks(
        "[`code`](https://e.com) [![alt](pic.png)](https://img.example)\n"
    )
    spans = blocks[0].spans
    code = next(span for span in spans if span.text == "code")
    assert code.kind is InlineKind.CODE and code.href == "https://e.com"
    alt = next(span for span in spans if span.text == "alt")
    assert alt.kind is InlineKind.LINK and alt.href == "https://img.example"


def test_blockquote_layout_paints_outer_and_nested_left_rules():
    blocks = parse_markdown_blocks(
        "> outer\n>\n> inner\n> > nested\n"
    )
    index, layout, image, _theme = _render(blocks, 400)
    assert len(layout.quote_rules) == 2
    outer_rule = min(layout.quote_rules, key=lambda rule: rule.rect.x())
    inner_rule = max(layout.quote_rules, key=lambda rule: rule.rect.x())
    assert outer_rule.rect.left() == pytest.approx(QUOTE_RULE_X)
    assert outer_rule.rect.width() == pytest.approx(QUOTE_RULE_WIDTH)
    assert inner_rule.rect.left() == pytest.approx(QUOTE_INDENT + QUOTE_RULE_X)
    assert outer_rule.rect.height() > inner_rule.rect.height()
    assert inner_rule.rect.top() >= outer_rule.rect.top()
    for rule in (outer_rule, inner_rule):
        pixel = image.pixelColor(
            round(rule.rect.center().x()), round(rule.rect.center().y())
        )
        assert pixel != _WHITE
    nested_frag = next(
        frag for frag in layout.text_fragments
        if index.text[frag.global_start:frag.global_end] == "nested"
    )
    assert nested_frag.rect.left() >= 2 * QUOTE_INDENT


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


def test_repeated_equal_blocks_keep_distinct_selection_offsets(qapp):
    """Repeated headings in a changelog are distinct blocks, not aliases.

    Regression for the RVE Home changelog drag: markdown-it produces equal
    ``### Fixed`` ``HeadingBlock`` dataclasses on every release. A value-based
    ``blocks.index(block)`` lookup laid every later copy out with the first
    copy's text-index offsets, so dragging between list items skipped the
    repeated headings in the viewport and painted matching headings far below
    the selection.
    """
    from sli_ui_toolkit.widgets import RichTextView

    markdown = (
        "# RVE 2.4.1\n"
        "### Fixed\n"
        " - first item\n"
        "# RVE 2.4.0\n"
        "### Fixed\n"
        " - second item\n"
    )
    view = RichTextView()
    view.resize(520, 320)
    view.show()
    qapp.processEvents()
    try:
        view.setMarkdown(markdown)
        qapp.processEvents()
        canvas = _canvas(view)
        layout = canvas._document_layout
        index = canvas._document_index
        fixed_frags = [f for f in layout.text_fragments if f.layout.text() == "Fixed"]
        assert len(fixed_frags) == 2
        first = index.text.find("Fixed")
        second = index.text.find("Fixed", first + len("Fixed"))
        assert second > first
        assert [f.global_start for f in fixed_frags] == [first, second]

        def point_at(frag, fraction: float) -> QPointF:
            line = frag.layout.lineAt(0)
            x = line.cursorToX(int(fraction * line.textLength()))[0]
            return QPointF(
                canvas._doc_inset[0] + frag.rect.left() + x,
                canvas._doc_inset[1] + frag.rect.top() + line.y() + line.height() / 2,
            )

        second_item = next(
            f for f in layout.text_fragments if "second item" in f.layout.text()
        )
        _drag(canvas, point_at(fixed_frags[1], 0.0), point_at(second_item, 1.0))
        selected = canvas.selected_plain_text()
        assert selected.startswith("Fixed")
        assert "second item" in selected
        assert "first item" not in selected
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
