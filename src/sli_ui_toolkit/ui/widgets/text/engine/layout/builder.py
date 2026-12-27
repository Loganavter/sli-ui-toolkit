"""Block layout: measure help document body and produce a LayoutResult."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFont, QFontMetrics, QFontMetricsF, QPixmap, QTextOption

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import ui_font
from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    BlockquoteBlock,
    CodeBlock,
    FigureBlock,
    HeadingBlock,
    HelpBlock,
    HrBlock,
    ImageBlock,
    InlineSpan,
    ListBlock,
    ParagraphBlock,
    TableBlock,
    parse_inline,
    spans_to_plain,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.constants import (
    BLOCK_SPACING,
    BODY_FONT_PX,
    CAPTION_FONT_PX,
    CAPTION_SPACING,
    CODE_HEADER_H,
    CODE_PAD_X,
    CODE_PAD_Y,
    H1_FONT_PX,
    H2_FONT_PX,
    H3_FONT_PX,
    H4_FONT_PX,
    H5_FONT_PX,
    H6_FONT_PX,
    HR_HEIGHT,
    HR_MARGIN,
    LIST_INDENT,
    PARAGRAPH_TAB_STOP_PX,
    QUOTE_INDENT,
    QUOTE_RULE_WIDTH,
    QUOTE_RULE_X,
    SIDE_FIGURE_SPACING,
    SIDE_FIGURE_V_MARGIN,
    TABLE_CELL_PAD_X,
    TABLE_CELL_PAD_Y,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.segment_map import (
    build_segment_map,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.text_layout import (
    _LayoutPassCache,
    build_text_layout,
    styles_from_spans,
    text_layout_height,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.types import (
    AssetResolver,
    LayoutResult,
    PixmapFragment,
    QuoteRule,
    TableGeometry,
    TextFragment,
)
from sli_ui_toolkit.ui.widgets.text.engine.structure import (
    LayoutItem,
    SideFigureGroup,
    group_side_figures,
)
from sli_ui_toolkit.ui.widgets.text.engine.text_index import (
    DocumentTextIndex,
    TextSegment,
)


def layout_document(
    blocks: tuple[HelpBlock, ...],
    text_index: DocumentTextIndex,
    width: float,
    theme: ThemeManager,
    resolve_asset: AssetResolver | None = None,
    tab_stop_px: float = PARAGRAPH_TAB_STOP_PX,
    body_pixel_size: int | None = None,
    body_family: str | None = None,
    body_bold: bool = False,
) -> LayoutResult:
    builder = _LayoutBuilder(
        blocks=blocks,
        width=max(1.0, width),
        theme=theme,
        resolve_asset=resolve_asset,
        text_index=text_index,
        tab_stop_px=tab_stop_px,
        body_pixel_size=body_pixel_size,
        body_family=body_family,
        body_bold=body_bold,
    )
    builder.layout_items(group_side_figures(blocks))
    return builder.finish()


@dataclass
class _LayoutBuilder:
    blocks: tuple[HelpBlock, ...]
    width: float
    theme: ThemeManager
    resolve_asset: AssetResolver | None
    text_index: DocumentTextIndex
    tab_stop_px: float = PARAGRAPH_TAB_STOP_PX
    body_pixel_size: int | None = None
    body_family: str | None = None
    body_bold: bool = False
    y: float = 0.0
    text_fragments: list[TextFragment] = field(default_factory=list)
    pixmaps: list[PixmapFragment] = field(default_factory=list)
    anchors: dict[str, float] = field(default_factory=dict)
    tables: list[TableGeometry] = field(default_factory=list)
    quote_rules: list[QuoteRule] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._segment_map = build_segment_map(self.text_index)
        # Block dataclasses compare by value: repeated blocks (for example the
        # same "### Fixed" heading in a changelog) are equal, so tuple.index()
        # aliased every later copy to the first copy's text segment. Resolve by
        # object identity so each block owns its own selectable offsets.
        self._block_indices = {id(block): i for i, block in enumerate(self.blocks)}
        self._pass_cache = _LayoutPassCache()
        self._line_heights: dict[str, float] = {}
        self._fonts: dict[tuple, QFont] = {}
        self._font_keys: dict[int, str] = {}

    def _block_index(self, block: HelpBlock) -> int:
        return self._block_indices[id(block)]

    def _segment_for(
        self,
        block_index: int,
        *,
        list_item_index: int | None = None,
        caption: bool = False,
    ) -> TextSegment | None:
        key = (block_index, list_item_index, caption)
        return self._segment_map.get(key)

    def finish(self) -> LayoutResult:
        # `_advance` / `_finish_block` charge BLOCK_SPACING after every block, including the last
        # one; that trailing gap separates blocks, not the content from the host's edge. Leaving
        # it in the height gave every rich host an extra ~half line of empty bottom band (a
        # one-line tooltip reserved 10 px of blank plate below its text against 4 px above it -
        # measured 2026-12-19). The host owns outer padding (`set_doc_inset`).
        height = max(0.0, self.y - BLOCK_SPACING) if self.y > 0.0 else 0.0
        return LayoutResult(
            width=self.width,
            height=height,
            text_fragments=tuple(self.text_fragments or []),
            pixmaps=tuple(self.pixmaps or []),
            anchors=dict(self.anchors or {}),
            tables=tuple(self.tables or []),
            quote_rules=tuple(self.quote_rules or []),
        )

    def _cached_font(self, key: tuple, make) -> QFont:
        font = self._fonts.get(key)
        if font is None:
            font = make()
            self._fonts[key] = font
            self._font_keys[id(font)] = font.key()
        return font

    def _body_font(self) -> QFont:
        # `body_pixel_size` is already resolved: `set_rich_font` stores the face's
        # pixel size and `set_body_style` resolves its design px once. Passing it to
        # `ui_font(pixel_size=...)` scaled it again (measured 2026-12-23: 16 design
        # px at 1.5 stored 24 and laid out at 36; tooltip body 18 -> 27).
        def make() -> QFont:
            font = ui_font(pixel_size=BODY_FONT_PX, family=self.body_family)
            if self.body_pixel_size:
                font.setPixelSize(int(self.body_pixel_size))
            if self.body_bold:
                font.setBold(True)
            return font

        return self._cached_font(("body", self.body_family, self.body_pixel_size, self.body_bold), make)

    def _bold_body_font(self) -> QFont:
        def make() -> QFont:
            font = QFont(self._body_font())
            font.setBold(True)
            return font

        return self._cached_font(
            ("bold_body", self.body_family, self.body_pixel_size, self.body_bold),
            make,
        )

    def _heading_font(self, level: int) -> QFont:
        sizes = {
            1: H1_FONT_PX,
            2: H2_FONT_PX,
            3: H3_FONT_PX,
            4: H4_FONT_PX,
            5: H5_FONT_PX,
            6: H6_FONT_PX,
        }

        def make() -> QFont:
            font = ui_font(pixel_size=sizes.get(level, H3_FONT_PX))
            font.setBold(True)
            return font

        return self._cached_font(("heading", level), make)

    def _caption_font(self) -> QFont:
        return self._cached_font(("caption",), lambda: ui_font(pixel_size=CAPTION_FONT_PX))

    def _code_font(self) -> QFont:
        return self._cached_font(
            ("code",), lambda: ui_font(pixel_size=BODY_FONT_PX, family="monospace")
        )

    def _layout_segment(
        self,
        segment: TextSegment,
        *,
        x: float,
        max_width: float,
        base_font: QFont,
        color_token: str = "label.text",
        caption_spans: tuple[InlineSpan, ...] | None = None,
        wrap_mode: QTextOption.WrapMode = QTextOption.WrapMode.WordWrap,
        code_tint: bool = True,
        align: str = "",
    ) -> float:
        if caption_spans:
            text = spans_to_plain(caption_spans)
            styles, roles = styles_from_spans(caption_spans)
        else:
            text = self.text_index.text[segment.start : segment.end]
            styles = self.text_index.styles[segment.start : segment.end]
            roles = self.text_index.roles[segment.start : segment.end]
        if not text:
            return 0.0
        # QTextLayout treats "\n" as a *soft* break: the newline only
        # produces a line when wrapping is forced, otherwise the whole text
        # lands in one line with the newlines swallowed. Split the segment
        # on "\n" and emit one fragment per line so hard breaks always hold
        # (code blocks keep their line structure). Empty lines reserve the
        # font's line height without a fragment.
        # QTextLayout gives a line the rounded-up font height; the metrics
        # lineSpacing can be a pixel smaller (DejaVu Sans 10 pt: 15 vs 16), so
        # an empty line in a split segment would otherwise pull every line
        # after it off the rendered grid.
        font_key = self._font_keys.get(id(base_font)) or base_font.key()
        line_height = self._line_heights.get(font_key)
        if line_height is None:
            line_height = float(max(1, math.ceil(QFontMetricsF(base_font).height())))
            self._line_heights[font_key] = line_height
        running = 0.0
        start = 0
        for idx, ch in enumerate(text):
            if ch != "\n":
                continue
            if idx > start:
                running += self._layout_part(
                    text[start:idx],
                    styles[start:idx],
                    roles[start:idx],
                    x=x,
                    max_width=max_width,
                    base_font=base_font,
                    color_token=color_token,
                    wrap_mode=wrap_mode,
                    segment_start=segment.start + start,
                    y_offset=running,
                    code_tint=code_tint,
                    align=align,
                )
            else:
                running += line_height
            start = idx + 1
        if start < len(text):
            running += self._layout_part(
                text[start:],
                styles[start:],
                roles[start:],
                x=x,
                max_width=max_width,
                base_font=base_font,
                color_token=color_token,
                wrap_mode=wrap_mode,
                segment_start=segment.start + start,
                y_offset=running,
                code_tint=code_tint,
                align=align,
            )
        return running

    def _layout_part(
        self,
        text: str,
        styles,
        roles,
        *,
        x: float,
        max_width: float,
        base_font: QFont,
        color_token: str,
        wrap_mode: QTextOption.WrapMode,
        segment_start: int,
        y_offset: float,
        code_tint: bool = True,
        align: str = "",
    ) -> float:
        layout, links = build_text_layout(
            text,
            styles,
            roles,
            base_font=base_font,
            theme=self.theme,
            color_token=color_token,
            width=max_width,
            tab_stop_px=self.tab_stop_px,
            wrap_mode=wrap_mode,
            code_tint=code_tint,
            align=align,
            _pass_cache=self._pass_cache,
        )
        natural = text_layout_height(layout)
        rect = QRectF(x, self.y + y_offset, max_width, natural)
        self.text_fragments.append(
            TextFragment(
                rect=rect,
                global_start=segment_start,
                global_end=segment_start + len(text),
                layout=layout,
                links=links,
            )
        )
        return natural

    def _advance(self, height: float) -> None:
        self.y += height + BLOCK_SPACING

    def _finish_block(self) -> None:
        self.y += BLOCK_SPACING

    def _fit_image_width(
        self,
        *,
        px: int | None = None,
        percent: float | None = None,
    ) -> int:
        content_w = max(1, int(self.width))
        if percent is not None:
            frac = max(1.0, min(100.0, float(percent))) / 100.0
            return max(1, min(content_w, int(round(content_w * frac))))
        if px is None:
            return content_w
        return max(1, min(int(px), content_w))

    def _figure_target_box(self, block: FigureBlock) -> tuple[int, int | None]:
        """Return ``(max_w, max_h)`` for KeepAspectRatio fitting."""
        content_w = max(1, int(self.width))
        has_w = block.width is not None or block.width_percent is not None
        max_w = (
            self._fit_image_width(px=block.width, percent=block.width_percent)
            if has_w
            else content_w
        )
        max_h = max(1, int(block.height)) if block.height is not None else None
        return max_w, max_h

    def layout_items(self, items: list[LayoutItem]) -> None:
        for item in items:
            if isinstance(item, SideFigureGroup):
                self._layout_side_figure(item)
            elif isinstance(item, HeadingBlock):
                self._layout_heading(item)
            elif isinstance(item, CodeBlock):
                self._layout_code(item)
            elif isinstance(item, ParagraphBlock):
                self._layout_paragraph(item)
            elif isinstance(item, ListBlock):
                self._layout_list(item)
            elif isinstance(item, ImageBlock):
                self._layout_image(item)
            elif isinstance(item, FigureBlock):
                self._layout_figure(item)
            elif isinstance(item, TableBlock):
                self._layout_table(item)
            elif isinstance(item, BlockquoteBlock):
                self._layout_blockquote(item)
            elif isinstance(item, HrBlock):
                self._layout_hr(item)

    def _layout_heading(self, block: HeadingBlock, *, x_offset: float = 0.0,
                        item_base: int = 0, block_index: int | None = None) -> None:
        if block.anchor:
            self.anchors[block.anchor] = self.y
        segment = self._segment_for(
            self._block_index(block) if block_index is None else block_index,
            list_item_index=item_base or None)
        if segment is None:
            return
        h = self._layout_segment(
            segment,
            x=x_offset,
            max_width=max(1.0, self.width - x_offset),
            base_font=self._heading_font(block.level),
            align=block.align,
        )
        self._advance(h)

    def _layout_paragraph(self, block: ParagraphBlock, *, x_offset: float = 0.0,
                          item_base: int = 0, block_index: int | None = None) -> None:
        segment = self._segment_for(
            self._block_index(block) if block_index is None else block_index,
            list_item_index=item_base or None)
        if segment is None:
            return
        h = self._layout_segment(
            segment,
            x=x_offset,
            max_width=max(1.0, self.width - x_offset),
            base_font=self._body_font(),
            align=block.align,
        )
        self._advance(h)

    def _layout_blockquote(self, block: BlockquoteBlock, *, x_offset: float = 0.0,
                           block_index: int | None = None, item_base: int = 0) -> None:
        """Quoted children, indented by QUOTE_INDENT under a left rule.

        Segment keys mirror the text index's namespacing (child ``i`` at
        ``(item_base + i + 1)*10000`` under the quote's own block index) so
        selection and caret resolve through the same layout. Nested quotes
        indent and paint their own rule inside the parent's span.
        """
        parent_index = self._block_index(block) if block_index is None else block_index
        top = self.y
        nested = x_offset + QUOTE_INDENT
        for child_no, child in enumerate(block.children):
            base = (item_base + child_no + 1) * 10000
            self._layout_nested_block(
                child,
                x_offset=nested,
                item_base=base,
                block_index=parent_index,
            )
        bottom = max(top, self.y - BLOCK_SPACING)
        if bottom > top:
            self.quote_rules.append(
                QuoteRule(
                    rect=QRectF(
                        x_offset + QUOTE_RULE_X,
                        top,
                        QUOTE_RULE_WIDTH,
                        bottom - top,
                    )
                )
            )

    def _layout_hr(self, block: HrBlock) -> None:
        """A thematic break: one hairline across the column, block spacing around."""
        from .types import TableGeometry

        self.tables.append(TableGeometry(
            rect=QRectF(0.0, self.y + HR_MARGIN, self.width, HR_HEIGHT),
            row_ys=(), col_xs=(),
        ))
        self.y += HR_MARGIN + HR_HEIGHT
        self._finish_block()

    def _layout_code(self, block: CodeBlock, *, x_offset: float = 0.0,
                     item_base: int = 0, block_index: int | None = None) -> None:
        """Fenced code block: monospace text inside a shaded rounded box
        (``help.code.background`` token), fence language label in the box
        header. Non-wrapping layout so indentation and line structure
        survive; long lines wrap anywhere rather than being clipped."""
        segment = self._segment_for(
            self._block_index(block) if block_index is None else block_index,
            list_item_index=item_base or None)
        if segment is None:
            return
        language = block.language
        header_h = CODE_HEADER_H if language else 0.0
        box_top = self.y
        self.y = box_top + header_h + CODE_PAD_Y
        frag_start = len(self.text_fragments)
        text_h = self._layout_segment(
            segment,
            x=x_offset + CODE_PAD_X,
            max_width=max(1.0, self.width - x_offset - 2 * CODE_PAD_X),
            base_font=self._code_font(),
            wrap_mode=QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere,
            # The box is the fence's background — no per-character CODE tint,
            # which would darken the glyphs a second time (and `setFormats`
            # on a laid-out QTextLayout breaks its drawing).
            code_tint=False,
        )
        from dataclasses import replace

        box = QRectF(
            x_offset,
            box_top,
            self.width - x_offset,
            header_h + text_h + 2 * CODE_PAD_Y,
        )
        for index in range(frag_start, len(self.text_fragments)):
            self.text_fragments[index] = replace(
                self.text_fragments[index],
                code=True,
                code_box=box,
                code_language=language,
            )
        self.y = box_top + header_h + text_h + 2 * CODE_PAD_Y
        self._finish_block()

    def _layout_list(self, block: ListBlock, *, x_offset: float = 0.0,
                     item_base: int = 0, block_index: int | None = None) -> None:
        resolved_index = self._block_index(block) if block_index is None else block_index
        for item_index, _item in enumerate(block.items):
            segment = self._segment_for(
                resolved_index, list_item_index=item_base + item_index)
            if segment is not None:
                h = self._layout_segment(
                    segment,
                    x=x_offset + LIST_INDENT,
                    max_width=max(1.0, self.width - x_offset - LIST_INDENT),
                    base_font=self._body_font(),
                )
                self._advance(h)
            if item_index < len(block.nested):
                nested_base = (item_base + item_index + 1) * 10000
                nested_x = x_offset + LIST_INDENT
                for child in block.nested[item_index]:
                    self._layout_nested_block(
                        child,
                        x_offset=nested_x,
                        item_base=nested_base,
                        block_index=resolved_index,
                    )

    def _layout_nested_block(
        self,
        child: HelpBlock,
        *,
        x_offset: float,
        item_base: int,
        block_index: int,
    ) -> None:
        """One block nested in a list item (or blockquote), sharing the
        parent's text-index block index and base namespace."""
        if isinstance(child, ParagraphBlock):
            self._layout_paragraph(child, x_offset=x_offset, item_base=item_base,
                                   block_index=block_index)
        elif isinstance(child, HeadingBlock):
            self._layout_heading(child, x_offset=x_offset, item_base=item_base,
                                 block_index=block_index)
        elif isinstance(child, CodeBlock):
            self._layout_code(child, x_offset=x_offset, item_base=item_base,
                              block_index=block_index)
        elif isinstance(child, ListBlock):
            self._layout_list(child, x_offset=x_offset, item_base=item_base,
                              block_index=block_index)
        elif isinstance(child, BlockquoteBlock):
            self._layout_blockquote(
                child,
                x_offset=x_offset,
                block_index=block_index,
                item_base=item_base,
            )
        elif isinstance(child, ImageBlock):
            self._layout_image(child)
        elif isinstance(child, FigureBlock):
            self._layout_figure(child, block_index=block_index)
        elif isinstance(child, TableBlock):
            self._layout_table(child, block_index=block_index)
        elif isinstance(child, HrBlock):
            self._layout_hr(child)

    def _layout_table(self, block: TableBlock, *, block_index: int | None = None) -> None:
        """Bordered N-column table with an optional bold header row.

        Column widths come from the widest cell per column (header cells
        measured in the bold body font). Every column except the last is
        capped at 60% of the remaining width; the last column takes the
        rest — the same rule the two-column label/value table used, so the
        Image Properties look is unchanged. Cells with a ``colspan`` occupy
        the horizontal span of their columns; row spans are not modelled.
        """
        all_rows: list[tuple[tuple[InlineSpan, ...], ...]] = []
        if block.header:
            all_rows.append(block.header)
        all_rows.extend(block.rows)
        if not all_rows:
            return
        if block_index is None:
            block_index = self._block_index(block)
        font = self._body_font()
        bold_font = self._bold_body_font()
        body_metrics = QFontMetrics(font)
        bold_metrics = QFontMetrics(bold_font)

        # Normalise colspan per row and derive the physical grid width.
        row_spans: list[tuple[int, ...]] = []
        grid_cols = 0
        for row_index, row in enumerate(all_rows):
            spans_row = (
                block.colspans[row_index] if row_index < len(block.colspans) else ()
            )
            spans: list[int] = []
            for cell_index_in_row, _cell in enumerate(row):
                span = spans_row[cell_index_in_row] if cell_index_in_row < len(spans_row) else 1
                try:
                    span = int(span)
                except (TypeError, ValueError):
                    span = 1
                spans.append(max(1, min(span, 100)))
            row_spans.append(tuple(spans))
            grid_cols = max(grid_cols, sum(spans))
        if grid_cols <= 0:
            return

        col_widths = [0.0] * grid_cols
        spanning_requirements: list[tuple[int, int, float]] = []
        for row_index, row in enumerate(all_rows):
            is_header = row_index == 0 and bool(block.header)
            metrics = bold_metrics if is_header else body_metrics
            gcol = 0
            for col_index, cell in enumerate(row):
                span = row_spans[row_index][col_index]
                natural = float(metrics.horizontalAdvance(spans_to_plain(cell)))
                if span == 1:
                    col_widths[gcol] = max(col_widths[gcol], natural)
                else:
                    spanning_requirements.append((gcol, span, natural))
                gcol += span
        for gcol, span, natural in spanning_requirements:
            end = min(grid_cols, gcol + span)
            if end <= gcol:
                continue
            have = sum(col_widths[gcol:end])
            if natural > have:
                col_widths[end - 1] += natural - have

        # Divider x-positions between grid columns; the last column takes the rest.
        col_xs: list[float] = []
        cursor = 0.0
        for gcol in range(grid_cols - 1):
            col_w = min(
                col_widths[gcol],
                max(1.0, (self.width - cursor) * 0.6),
            )
            cursor += col_w + 2 * TABLE_CELL_PAD_X
            col_xs.append(cursor)

        # Optional rich caption above the grid.
        caption_segment = self._segment_for(block_index, caption=True)
        if caption_segment is not None:
            cap_h = self._layout_segment(
                caption_segment,
                x=0.0,
                max_width=self.width,
                base_font=font,
                align=block.caption_align or "center",
            )
            if cap_h > 0.0:
                self.y += cap_h + CAPTION_SPACING

        table_top = self.y
        row_ys: list[float] = []
        merged_rects: list[QRectF] = []
        logical_count = max(len(row) for row in all_rows)
        for row_index, row in enumerate(all_rows):
            row_top = self.y
            is_header = row_index == 0 and bool(block.header)
            row_h = 0.0
            row_aligns = block.aligns[row_index] if row_index < len(block.aligns) else ()
            gcol = 0
            merged_meta: list[tuple[float, float, int, int]] = []
            for col_index, cell in enumerate(row):
                span = row_spans[row_index][col_index]
                start_gcol = gcol
                end_gcol = min(grid_cols, gcol + span)
                gcol += span
                if span > 1:
                    left_edge = 0.0 if start_gcol == 0 else col_xs[start_gcol - 1]
                    right_edge = (
                        self.width if end_gcol >= grid_cols else col_xs[end_gcol - 1]
                    )
                    merged_meta.append((left_edge, right_edge, start_gcol, end_gcol))
                list_item_index = row_index * logical_count + col_index
                seg = self._segment_for(
                    block_index, list_item_index=list_item_index
                )
                if seg is None:
                    continue
                x = (
                    TABLE_CELL_PAD_X
                    if start_gcol == 0
                    else col_xs[start_gcol - 1] + TABLE_CELL_PAD_X
                )
                if end_gcol < grid_cols:
                    right = col_xs[end_gcol - 1] - TABLE_CELL_PAD_X
                else:
                    right = self.width - TABLE_CELL_PAD_X
                align = row_aligns[col_index] if col_index < len(row_aligns) else ""
                self.y = row_top + TABLE_CELL_PAD_Y
                h = self._layout_segment(
                    seg,
                    x=x,
                    max_width=max(1.0, right - x),
                    base_font=bold_font if is_header else font,
                    align=align,
                )
                row_h = max(row_h, h)
            row_h += 2 * TABLE_CELL_PAD_Y
            self.y = row_top + row_h
            if row_index < len(all_rows) - 1:
                row_ys.append(self.y)
            for left_edge, right_edge, _start, _end in merged_meta:
                merged_rects.append(
                    QRectF(left_edge, row_top, right_edge - left_edge, row_h)
                )

        table_bottom = self.y
        self.tables.append(
            TableGeometry(
                rect=QRectF(0.0, table_top, self.width, table_bottom - table_top),
                row_ys=tuple(row_ys),
                col_xs=tuple(col_xs),
                merged=tuple(merged_rects),
            )
        )
        self._finish_block()

    def _layout_image(self, block: ImageBlock) -> None:
        pix_h = self._place_pixmap(
            block.path,
            block.alt,
            max_w=self._fit_image_width(),
            max_h=None,
            x=0.0,
            center=False,
        )
        self.y += pix_h
        self._finish_block()

    def _layout_figure(self, block: FigureBlock, *, block_index: int | None = None) -> None:
        center = block.side == "center"
        max_w, max_h = self._figure_target_box(block)
        pix_w, pix_h = self._place_pixmap_sized(
            block.path,
            block.alt,
            max_w=max_w,
            max_h=max_h,
            x=0.0,
            center=center,
        )
        self.y += pix_h
        segment = self._segment_for(
            self._block_index(block) if block_index is None else block_index, caption=True)
        if segment is not None:
            self.y += CAPTION_SPACING
            cap_x = 0.0
            cap_w = float(self.width)
            if center:
                cap_x = max(0.0, (self.width - pix_w) / 2.0)
                cap_w = float(pix_w)
            cap_h = self._layout_segment(
                segment,
                x=cap_x,
                max_width=cap_w,
                base_font=self._caption_font(),
                color_token="label.text.muted",
                caption_spans=(
                    block.caption_spans
                    or (parse_inline(block.caption) if block.caption else None)
                ),
            )
            self.y += cap_h
        self._finish_block()

    def _layout_side_figure(self, group: SideFigureGroup) -> None:
        max_w, max_h = self._figure_target_box(group.figure)
        # Probe scaled size for column split (same rules as paint).
        _probe, figure_w, _figure_h = self._scaled_pixmap(
            group.figure.path, max_w=max_w, max_h=max_h
        )
        min_text_w = max(80.0, self.width * 0.35)
        side_by_side = figure_w + SIDE_FIGURE_SPACING + min_text_w <= self.width
        if not side_by_side:
            self._layout_side_figure_stacked(group, max_w, max_h)
            return

        self.y += SIDE_FIGURE_V_MARGIN
        row_y = self.y
        text_x = 0.0
        text_w = self.width
        fig_x = 0.0
        if group.figure.side == "left":
            text_x = figure_w + SIDE_FIGURE_SPACING
            text_w = max(1.0, self.width - text_x)
            fig_x = 0.0
        else:
            text_w = max(1.0, self.width - figure_w - SIDE_FIGURE_SPACING)
            fig_x = text_w + SIDE_FIGURE_SPACING

        text_start_y = row_y
        self.y = text_start_y
        for para in group.paragraphs:
            segment = self._segment_for(self._block_index(para))
            if segment is None:
                continue
            h = self._layout_segment(
                segment,
                x=text_x,
                max_width=text_w,
                base_font=self._body_font(),
            )
            self.y += h + BLOCK_SPACING
        text_end_y = self.y

        self.y = row_y
        _pix_w, fig_h = self._place_pixmap_sized(
            group.figure.path,
            group.figure.alt,
            max_w=max_w,
            max_h=max_h,
            x=fig_x,
            center=False,
        )
        if group.figure.caption:
            segment = self._segment_for(
                self._block_index(group.figure),
                caption=True,
            )
            if segment is not None:
                self.y = row_y + fig_h + CAPTION_SPACING
                cap_h = self._layout_segment(
                    segment,
                    x=fig_x,
                    max_width=float(figure_w),
                    base_font=self._caption_font(),
                    color_token="label.text.muted",
                    caption_spans=(
                        group.figure.caption_spans
                        or parse_inline(group.figure.caption)
                    ),
                )
                fig_h += CAPTION_SPACING + cap_h

        row_h = max(fig_h, text_end_y - row_y)
        self.y = row_y + row_h + SIDE_FIGURE_V_MARGIN + BLOCK_SPACING

    def _layout_side_figure_stacked(
        self,
        group: SideFigureGroup,
        max_w: int,
        max_h: int | None,
    ) -> None:
        """Narrow column: image then caption then paragraphs at full width."""
        for para in group.paragraphs:
            segment = self._segment_for(self._block_index(para))
            if segment is None:
                continue
            h = self._layout_segment(
                segment,
                x=0.0,
                max_width=self.width,
                base_font=self._body_font(),
            )
            self._advance(h)

        center = group.figure.side == "center"
        _pix_w, pix_h = self._place_pixmap_sized(
            group.figure.path,
            group.figure.alt,
            max_w=max_w,
            max_h=max_h,
            x=0.0,
            center=center,
        )
        self.y += pix_h
        if group.figure.caption:
            self.y += CAPTION_SPACING
            segment = self._segment_for(
                self._block_index(group.figure),
                caption=True,
            )
            if segment is not None:
                cap_h = self._layout_segment(
                    segment,
                    x=0.0,
                    max_width=self.width,
                    base_font=self._caption_font(),
                    color_token="label.text.muted",
                    caption_spans=(
                        group.figure.caption_spans
                        or parse_inline(group.figure.caption)
                    ),
                )
                self.y += cap_h
        self._finish_block()

    def _scaled_pixmap(
        self,
        path: str,
        *,
        max_w: int,
        max_h: int | None,
    ) -> tuple[QPixmap | None, int, int]:
        pix = self._load_pixmap(path)
        content_w = max(1, int(self.width))
        box_w = max(1, min(int(max_w), content_w))
        if pix is None or pix.isNull():
            box_h = max_h if max_h is not None else max(1, int(round(box_w * 9 / 16)))
            return None, box_w, max(1, int(box_h))
        if max_h is None:
            if pix.width() != box_w:
                pix = pix.scaledToWidth(
                    box_w, Qt.TransformationMode.SmoothTransformation
                )
        else:
            box_h = max(1, int(max_h))
            pix = pix.scaled(
                box_w,
                box_h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        return pix, max(1, int(pix.width())), max(1, int(pix.height()))

    def _place_pixmap(
        self,
        path: str,
        alt: str,
        *,
        max_w: int,
        max_h: int | None,
        x: float,
        center: bool,
    ) -> float:
        _w, h = self._place_pixmap_sized(
            path, alt, max_w=max_w, max_h=max_h, x=x, center=center
        )
        return h

    def _place_pixmap_sized(
        self,
        path: str,
        alt: str,
        *,
        max_w: int,
        max_h: int | None,
        x: float,
        center: bool,
    ) -> tuple[float, float]:
        pix, pix_w, pix_h = self._scaled_pixmap(path, max_w=max_w, max_h=max_h)
        draw_x = x
        if center:
            draw_x = max(0.0, (self.width - pix_w) / 2.0)
        rect = QRectF(draw_x, self.y, pix_w, pix_h)
        self.pixmaps.append(
            PixmapFragment(
                rect=rect,
                pixmap=pix,
                alt=alt or path,
                source_path=path,
            )
        )
        return float(pix_w), float(pix_h)

    def _load_pixmap(self, path: str) -> QPixmap | None:
        resolved: str | Path | QPixmap | None = path
        if self.resolve_asset is not None:
            resolved = self.resolve_asset(path)
        if resolved is None:
            return None
        if isinstance(resolved, QPixmap):
            return resolved
        file_path = Path(resolved)
        if not file_path.is_file():
            return None
        pix = QPixmap(str(file_path))
        return pix if not pix.isNull() else None
