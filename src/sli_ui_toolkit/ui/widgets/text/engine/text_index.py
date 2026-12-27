"""Unified plain-text stream + per-character metadata for help documents."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    BlockquoteBlock,
    CodeBlock,
    FigureBlock,
    HeadingBlock,
    HelpBlock,
    ImageBlock,
    InlineKind,
    InlineSpan,
    ListBlock,
    ParagraphBlock,
    SegmentSource,
    TableBlock,
    blocks_to_plain_text,
    spans_to_plain,
)


class TextRoleKind(str, Enum):
    BODY = "body"
    HEADING = "heading"
    LIST_MARKER = "list_marker"
    SEPARATOR = "separator"


@dataclass(frozen=True, slots=True)
class CharStyle:
    kind: InlineKind
    href: str | None = None
    bold: bool = False
    #: Optional inline colour (canonical ``#rrggbb`` / ``#aarrggbb`` or CSS name), ``None`` = block ink.
    color: str | None = None
    italic: bool = False
    underline: bool = False
    strike: bool = False
    vertical_align: str | None = None
    highlight: str | None = None


@dataclass(frozen=True, slots=True)
class TextRole:
    kind: TextRoleKind
    heading_level: int = 0


@dataclass(frozen=True, slots=True)
class TextSegment:
    """Contiguous selectable range produced from one logical block part."""

    start: int
    end: int
    block_index: int
    list_item_index: int | None = None
    heading_level: int = 0  # 0 = body/list/caption
    caption: bool = False
    #: source geometry of this part (``parse_markdown_blocks`` fills it); ``None``
    #: for blocks a host builds by hand, which copy-as-Markdown treats as
    #: plain text rather than guessing a source slice.
    source: SegmentSource | None = None


@dataclass(frozen=True, slots=True)
class DocumentTextIndex:
    text: str
    styles: tuple[CharStyle, ...]
    roles: tuple[TextRole, ...]
    segments: tuple[TextSegment, ...] = ()

    def __post_init__(self) -> None:
        n = len(self.text)
        if len(self.styles) != n or len(self.roles) != n:
            raise ValueError("text, styles, and roles must have equal length")

    def slice_plain(self, start: int, end: int) -> str:
        start = max(0, min(start, len(self.text)))
        end = max(start, min(end, len(self.text)))
        return self.text[start:end]


def _is_word_char(ch: str) -> bool:
    return bool(ch) and (ch.isalnum() or ch == "_")


def word_bounds_at_offset(text: str, offset: int) -> tuple[int, int] | None:
    """Return [start, end) word span around *offset*, or None if text is empty."""
    if not text:
        return None
    offset = max(0, min(offset, len(text)))
    if offset == len(text):
        offset -= 1
    if not _is_word_char(text[offset]):
        return offset, offset
    start = offset
    while start > 0 and _is_word_char(text[start - 1]):
        start -= 1
    end = offset + 1
    while end < len(text) and _is_word_char(text[end]):
        end += 1
    return start, end


def segment_bounds_at_offset(
    index: DocumentTextIndex,
    offset: int,
) -> tuple[int, int] | None:
    """Return [start, end) for the text segment (paragraph/heading/item) at *offset*.

    Clicks on inter-block separators resolve to the preceding segment when
    possible (same idea as caret-at-end for word selection). Multi-line
    segments — fenced code blocks — resolve to the CURRENT LINE instead of
    the whole block: triple-clicking code selects the line, like the code
    editor, not the entire fence.
    """
    if not index.segments:
        return None
    n = len(index.text)
    offset = max(0, min(offset, n))
    if offset == n and offset > 0:
        offset -= 1
    for seg in index.segments:
        if seg.start <= offset < seg.end:
            return _segment_or_line_bounds(index, seg, offset)
    preceding: TextSegment | None = None
    for seg in index.segments:
        if seg.end <= offset:
            preceding = seg
        elif seg.start > offset:
            break
    if preceding is not None:
        return preceding.start, preceding.end
    first = index.segments[0]
    return first.start, first.end


def _segment_or_line_bounds(
    index: DocumentTextIndex,
    seg: TextSegment,
    offset: int,
) -> tuple[int, int]:
    """Segment bounds at ``offset``; for multi-line segments (code blocks)
    the current line's bounds instead — triple-click selects the line, not
    the fence. Multi-line segments only ever come from ``add_code`` (no
    other block type emits ``\\n`` inside a segment)."""
    text = index.text
    if "\n" not in text[seg.start:seg.end]:
        return seg.start, seg.end
    offset = max(seg.start, min(offset, seg.end - 1))
    start = offset
    while start > seg.start and text[start - 1] != "\n":
        start -= 1
    end = offset
    while end < seg.end and text[end] != "\n":
        end += 1
    return start, end


def _source_at(
    sources: tuple[SegmentSource, ...], index: int
) -> SegmentSource | None:
    if 0 <= index < len(sources):
        return sources[index]
    return None


class _TextIndexBuilder:
    def __init__(self) -> None:
        self._chars: list[str] = []
        self._styles: list[CharStyle] = []
        self._roles: list[TextRole] = []
        self._segments: list[TextSegment] = []

    def build(self) -> DocumentTextIndex:
        return DocumentTextIndex(
            text="".join(self._chars),
            styles=tuple(self._styles),
            roles=tuple(self._roles),
            segments=tuple(self._segments),
        )

    def _append_char(
        self,
        ch: str,
        *,
        style: CharStyle,
        role: TextRole,
    ) -> None:
        self._chars.append(ch)
        self._styles.append(style)
        self._roles.append(role)

    def _append_plain(
        self,
        text: str,
        *,
        style: CharStyle | None = None,
        role: TextRole | None = None,
    ) -> None:
        if not text:
            return
        base_style = style or CharStyle(InlineKind.TEXT)
        base_role = role or TextRole(TextRoleKind.BODY)
        self._chars.extend(text)
        self._styles.extend([base_style] * len(text))
        self._roles.extend([base_role] * len(text))

    @staticmethod
    def _style_from_span(span: InlineSpan) -> CharStyle:
        return CharStyle(
            span.kind,
            span.href,
            span.bold,
            span.color,
            span.italic,
            span.underline,
            span.strike,
            span.vertical_align,
            span.highlight,
        )

    def _append_spans(
        self,
        spans: tuple[InlineSpan, ...],
        *,
        role: TextRole | None = None,
    ) -> None:
        base_role = role or TextRole(TextRoleKind.BODY)
        for span in spans:
            style = self._style_from_span(span)
            self._append_plain(span.text, style=style, role=base_role)

    def add_block_separator(self) -> None:
        if not self._chars:
            return
        sep_role = TextRole(TextRoleKind.SEPARATOR)
        sep_style = CharStyle(InlineKind.TEXT)
        self._append_char("\n", style=sep_style, role=sep_role)
        self._append_char("\n", style=sep_style, role=sep_role)

    def _begin_segment(self, *, heading_level: int = 0, caption: bool = False) -> int:
        return len(self._chars)

    def _end_segment(
        self,
        start: int,
        *,
        block_index: int,
        list_item_index: int | None = None,
        heading_level: int = 0,
        caption: bool = False,
        source: SegmentSource | None = None,
    ) -> None:
        end = len(self._chars)
        if end > start:
            # Geometry is per-character: a mismatch means the block was built
            # by hand (or edited after parsing), so copy-as-Markdown must not
            # trust it — drop it and let the caller fall back to plain text.
            if source is not None and len(source.chars) != end - start:
                source = None
            self._segments.append(
                TextSegment(
                    start=start,
                    end=end,
                    block_index=block_index,
                    list_item_index=list_item_index,
                    heading_level=heading_level,
                    caption=caption,
                    source=source,
                )
            )

    def add_heading(self, block: HeadingBlock, block_index: int,
                    list_item_index: int | None = None) -> None:
        self.add_block_separator()
        start = self._begin_segment(heading_level=block.level)
        role = TextRole(TextRoleKind.HEADING, heading_level=block.level)
        if block.spans:
            self._append_spans(block.spans, role=role)
        else:
            style = CharStyle(InlineKind.TEXT)
            self._append_plain(block.text, style=style, role=role)
        self._end_segment(
            start,
            block_index=block_index,
            list_item_index=list_item_index,
            heading_level=block.level,
            source=_source_at(block.sources, 0),
        )

    def add_code(self, block: CodeBlock, block_index: int,
                 list_item_index: int | None = None) -> None:
        self.add_block_separator()
        start = self._begin_segment()
        role = TextRole(TextRoleKind.BODY)
        style = CharStyle(InlineKind.CODE)
        for line_index, line in enumerate(block.lines):
            if line_index:
                self._append_char("\n", style=style, role=role)
            self._append_plain(line, style=style, role=role)
        self._end_segment(start, block_index=block_index, list_item_index=list_item_index,
                          source=_source_at(block.sources, 0))

    def add_paragraph(self, block: ParagraphBlock, block_index: int,
                      list_item_index: int | None = None) -> None:
        self.add_block_separator()
        start = self._begin_segment()
        self._append_spans(block.spans)
        self._end_segment(start, block_index=block_index, list_item_index=list_item_index,
                          source=_source_at(block.sources, 0))

    def add_list_item(
        self,
        *,
        ordered: bool,
        index: int,
        spans: tuple[InlineSpan, ...],
        block_index: int,
        list_item_index: int,
        source: SegmentSource | None = None,
        start: int = 1,
    ) -> None:
        self.add_block_separator()
        segment_start = self._begin_segment()
        prefix = (
            f"{start + index - 1}. " if ordered else "• "
        )
        marker_role = TextRole(TextRoleKind.LIST_MARKER)
        marker_style = CharStyle(InlineKind.TEXT)
        self._append_plain(prefix, style=marker_style, role=marker_role)
        self._append_spans(spans)
        self._end_segment(
            segment_start,
            block_index=block_index,
            list_item_index=list_item_index,
            source=source,
        )

    def add_image(self, block: ImageBlock, block_index: int) -> None:
        self.add_block_separator()
        start = self._begin_segment()
        text = block.alt or block.path
        self._append_plain(text)
        self._end_segment(start, block_index=block_index, source=_source_at(block.sources, 0))

    def add_table_cell(
        self,
        *,
        spans: tuple[InlineSpan, ...],
        block_index: int,
        cell_index: int,
        source: SegmentSource | None = None,
    ) -> None:
        """One table cell (header or body); ``cell_index`` enumerates cells
        left-to-right, top-to-bottom (header first, then each row)."""
        if not spans_to_plain(spans).strip():
            return
        self.add_block_separator()
        start = self._begin_segment()
        self._append_spans(spans)
        self._end_segment(
            start,
            block_index=block_index,
            list_item_index=cell_index,
            source=source,
        )

    def add_table_caption(
        self,
        *,
        spans: tuple[InlineSpan, ...],
        block_index: int,
    ) -> None:
        if not spans:
            return
        self.add_block_separator()
        start = self._begin_segment(caption=True)
        self._append_spans(spans)
        self._end_segment(start, block_index=block_index, caption=True)

    def add_figure_caption(self, block: FigureBlock, block_index: int) -> None:
        self.add_block_separator()
        caption = block.caption or block.alt or block.path
        if not caption:
            return
        start = self._begin_segment(caption=True)
        if block.caption_spans:
            self._append_spans(block.caption_spans)
        else:
            self._append_plain(caption)
        self._end_segment(
            start,
            block_index=block_index,
            caption=True,
            source=_source_at(block.sources, 0),
        )


def build_text_index(blocks: tuple[HelpBlock, ...]) -> DocumentTextIndex:
    """Build a unified selectable text stream matching ``blocks_to_plain_text``."""
    builder = _TextIndexBuilder()

    def _add(block: HelpBlock, block_index: int, base: int = 0) -> None:
        # `base` namespaces segment keys inside a quote (see BlockquoteBlock
        # below): the i-th quoted child keys at base + i*10000 (+ item).
        if isinstance(block, HeadingBlock):
            builder.add_heading(block, block_index, list_item_index=base or None)
        elif isinstance(block, CodeBlock):
            builder.add_code(block, block_index, list_item_index=base or None)
        elif isinstance(block, ParagraphBlock):
            builder.add_paragraph(block, block_index, list_item_index=base or None)
        elif isinstance(block, ListBlock):
            for item_index, item in enumerate(block.items, start=1):
                builder.add_list_item(
                    ordered=block.ordered,
                    index=item_index,
                    spans=item,
                    block_index=block_index,
                    list_item_index=base + item_index - 1,
                    source=_source_at(block.sources, item_index - 1),
                    start=block.start,
                )
                if item_index - 1 < len(block.nested):
                    nested_base = (base + item_index) * 10000
                    for child in block.nested[item_index - 1]:
                        _add(child, block_index, base=nested_base)
        elif isinstance(block, ImageBlock):
            builder.add_image(block, block_index)
        elif isinstance(block, FigureBlock):
            builder.add_figure_caption(block, block_index)
        elif isinstance(block, TableBlock):
            if block.caption:
                builder.add_table_caption(spans=block.caption, block_index=block_index)
            all_rows = ([block.header] if block.header else []) + list(block.rows)
            col_count = max((len(row) for row in all_rows), default=0)
            for row_index, row in enumerate(all_rows):
                for col_index, cell in enumerate(row):
                    cell_index = row_index * col_count + col_index
                    builder.add_table_cell(
                        spans=cell,
                        block_index=block_index,
                        cell_index=cell_index,
                        source=_source_at(block.sources, cell_index),
                    )
        elif isinstance(block, BlockquoteBlock):
            for child_no, child in enumerate(block.children):
                _add(child, block_index, base=(base + child_no + 1) * 10000)
        # HrBlock carries no text and no segment.

    for block_index, block in enumerate(blocks):
        _add(block, block_index)
    return builder.build()


def plain_text_from_index(index: DocumentTextIndex) -> str:
    """Return page plain text (same as ``blocks_to_plain_text`` for valid indexes)."""
    return index.text


def assert_index_matches_blocks(blocks: tuple[HelpBlock, ...], index: DocumentTextIndex) -> None:
    expected = blocks_to_plain_text(blocks)
    if index.text != expected:
        raise AssertionError(
            f"text index mismatch:\nexpected: {expected!r}\ngot: {index.text!r}"
        )
