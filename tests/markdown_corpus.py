"""Shared markdown table, parser block-shape and text parity test corpora."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QImage, QRegion
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.ui.widgets.text.engine.markdown import TableBlock
from sli_ui_toolkit.ui.widgets.text.engine.mdit_blocks import parse_markdown_blocks
from sli_ui_toolkit.ui.widgets.text.engine.text_index import (
    assert_index_matches_blocks,
    build_text_index,
)

TABLE_SHORT_ROW_MD = "| a | b | c |\n|---|---|---|\n| x |\n"
TABLE_EMPTY_ROW_MD = "| a | b | c |\n|---|---|---|\n|   |\n"
TABLE_WHITESPACE_CELL_ROW_MD = "| a | b | c |\n|---|---|---|\n|  | y |\n"
TABLE_CRLF_ESCAPED_PIPE_MD = "|  a  |   |\r\n|---|---|\r\n| `x\\|y` |  |\r\n"
TABLE_CRLF_ESCAPED_PIPE_COPY = "a  |   |\n|---|---|\n| `x\\|y`"
TABLE_MULTI_SHORT_ROWS_MD = "| a | b | c |\n|---|---|---|\n| x |\n| p | q |\n"
TABLE_EXTRA_CELLS_MD = "| a | b |\n|---|---|\n| x | y | z |\n"
TABLE_MIXED_SHORT_ROW_MD = "| a | b | c |\n|---|---|---|\n| **x** |  | z |\n| q |\n"
TABLE_TRAILING_EMPTY_CELLS_MD = "| a | b | c |\n|---|---|---|\n| x |  |  |\n"
TABLE_INLINE_MIXED_CELLS_MD = "| a | b | c |\n|---|---|---|\n| **x** |  | `z` |\n"
TABLE_FULL_WIDTH_MD = "| a | b | c |\n|---|---|---|\n| x | y | z |\n"
TABLE_ALIGNED_INLINE_MD = "| A | B |\n|:--|--:|\n| `x` | ~~y~~ |\n"
TABLE_ALIGNED_CELLS_MD = (
    "| left | center | right |\n|:--|:-:|--:|\n| `a` | **b** | ~~c~~ |\n"
)
TABLE_CODE_ESCAPE_MD = "| A | B |\n|---|---|\n| `str \\| None` | `x` |\n"
TABLE_HEADER_MD = (
    "| Param | Meaning |\n"
    "|---|---|\n"
    "| `alpha` | allow alpha editing |\n"
    "| hover | keep hover overlays |\n"
)
TABLE_SHORT_ROW_PADDED_MD = "| A | B | C |\n|---|---|---|\n| 1 | 2 |\n"
TABLE_ESCAPED_PIPE_HEADER_MD = "| a | b\\|c |\n|---|---|\n"
TABLE_NO_DELIMITER_MD = "| a | b |\n| c | d |\n"


@dataclass(frozen=True)
class TableEdgeCase:
    """One parsed short/empty pipe-table case: markdown, plain text, segments, full copy."""

    markdown: str
    plain: str
    segments: tuple[tuple[int, str], ...]
    copy: str


TABLE_EMPTY_CELL_CASES = (
    TableEdgeCase(
        TABLE_EMPTY_ROW_MD,
        "a\n\nb\n\nc",
        ((0, "a"), (1, "b"), (2, "c")),
        "a | b | c",
    ),
    TableEdgeCase(
        TABLE_WHITESPACE_CELL_ROW_MD,
        "a\n\nb\n\nc\n\ny",
        ((0, "a"), (1, "b"), (2, "c"), (4, "y")),
        "a | b | c |\n|---|---|---|\n|  | y",
    ),
    TableEdgeCase(
        TABLE_CRLF_ESCAPED_PIPE_MD,
        "a\n\nx|y",
        ((0, "a"), (2, "x|y")),
        TABLE_CRLF_ESCAPED_PIPE_COPY,
    ),
)

TABLE_PLAIN_TEXT_CASES = (
    (TABLE_TRAILING_EMPTY_CELLS_MD, "a\n\nb\n\nc\n\nx"),
    (TABLE_SHORT_ROW_MD, "a\n\nb\n\nc\n\nx"),
    (TABLE_INLINE_MIXED_CELLS_MD, "a\n\nb\n\nc\n\nx\n\nz"),
    (TABLE_FULL_WIDTH_MD, "a\n\nb\n\nc\n\nx\n\ny\n\nz"),
)

TABLE_GEOMETRY_MARKDOWN = (
    TABLE_ALIGNED_INLINE_MD,
    TABLE_CODE_ESCAPE_MD,
    TABLE_SHORT_ROW_MD,
    TABLE_EMPTY_ROW_MD,
    TABLE_WHITESPACE_CELL_ROW_MD,
    TABLE_CRLF_ESCAPED_PIPE_MD,
    TABLE_MULTI_SHORT_ROWS_MD,
    TABLE_MIXED_SHORT_ROW_MD,
    TABLE_FULL_WIDTH_MD,
)

HEADING_INLINE_ANCHOR_MD = "# **Bold** and `code` [link](https://x.y) {#slug}\n"
TASK_LIST_MD = "- [ ] todo\n- [x] done\n"
NESTED_LIST_MD = "- outer\n  - inner\n    - deep\n- outer2\n"
ORDERED_START_LIST_MD = "3. third\n4. fourth\n"
FIGURE_CAPTION_BLOCK_MD = (
    ":::figure{side=right width=320}\n"
    "![Alt text](assets/a.png)\n"
    "Caption with *emphasis*\n"
    ":::\n"
)
STANDALONE_IMAGE_BLOCK_MD = "![Solo](assets/b.png)\n"


def parse_table_markdown(markdown: str) -> tuple[tuple, TableBlock]:
    """Parse *markdown* and return its blocks plus the first ``TableBlock``."""
    blocks = parse_markdown_blocks(markdown)
    table = next(block for block in blocks if isinstance(block, TableBlock))
    return blocks, table


def parse_indexed_markdown(markdown: str):
    """Parse *markdown*, build its plain-text index, and assert their agreement."""
    blocks = parse_markdown_blocks(markdown)
    index = build_text_index(blocks)
    assert_index_matches_blocks(blocks, index)
    return blocks, index


def normalized_markdown(markdown: str) -> str:
    """The newline-normalised source offsets and copy-as-Markdown use."""
    return markdown.replace("\r\n", "\n").replace("\r", "\n")


def assert_segment_geometry(
    index,
    markdown: str,
    *,
    allow_missing_source: bool = False,
) -> None:
    """Check every segment's source geometry against *markdown*."""
    from sli_ui_toolkit.ui.widgets.text.engine.markdown_copy import markdown_for_range

    source = normalized_markdown(markdown)
    for seg in index.segments:
        src = seg.source
        if src is None:
            assert allow_missing_source, repr(index.text[seg.start : seg.end])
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


def render_widget_image(
    widget: QWidget,
    fill: QColor | None = None,
    *,
    draw_children: bool = True,
) -> QImage:
    """Render *widget* into an ARGB32 image filled with *fill*."""
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(fill if fill is not None else QColor(0, 0, 0, 0))
    if draw_children:
        widget.render(image, QPoint(0, 0), QRegion(), QWidget.RenderFlag.DrawChildren)
    else:
        widget.render(image)
    return image


def pixel_diff(a: QImage, b: QImage) -> int:
    """Count pixels whose ARGB32 bytes differ between two same-sized images."""
    assert a.size() == b.size()
    fmt = QImage.Format.Format_ARGB32
    a = a.convertToFormat(fmt)
    b = b.convertToFormat(fmt)
    raw_a, raw_b = bytes(a.constBits()), bytes(b.constBits())
    stride = a.bytesPerLine()
    n = 0
    for y in range(a.height()):
        ra = raw_a[y * stride : (y + 1) * stride]
        rb = raw_b[y * stride : (y + 1) * stride]
        for x in range(a.width()):
            i = x * 4
            if ra[i : i + 4] != rb[i : i + 4]:
                n += 1
    return n


def images_identical(a: QImage, b: QImage) -> bool:
    """Whether two same-sized images have byte-identical ARGB32 pixels."""
    assert a.size() == b.size()
    fmt = QImage.Format.Format_ARGB32
    a = a.convertToFormat(fmt)
    b = b.convertToFormat(fmt)
    return bytes(a.constBits()) == bytes(b.constBits())


def assert_render_parity(
    widget: QWidget,
    reference: QWidget,
    *,
    fill: QColor | None = None,
    draw_children: bool = True,
) -> QImage:
    """Assert *widget* and *reference* render identical pixels; return the reference image."""
    painted = render_widget_image(reference, fill, draw_children=draw_children)
    assert (
        pixel_diff(
            render_widget_image(widget, fill, draw_children=draw_children),
            painted,
        )
        == 0
    )
    return painted
