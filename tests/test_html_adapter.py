"""HTML subset adapter: inline styles/classes, blockquote/hr/figure/img,
heading spans, tables (caption/align/colspan) and nested lists.

Falsification notes: before this change the adapter flattened headings to
plain text, ignored u/s/del/sub/sup/mark and every CSS property except
inline ``color``, dropped ``blockquote``/``hr``/``figure``/``figcaption``,
rendered ``img`` as an unsized ``ImageBlock`` only, ignored table
caption/thead/tbody/tfoot/align/colspan, and flattened nested lists.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QTextCharFormat

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.text.engine.html_blocks import (
    html_to_plain_text,
    parse_html_blocks,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.builder import layout_document
from sli_ui_toolkit.ui.widgets.text.engine.layout.constants import (
    HR_HEIGHT,
    LIST_INDENT,
    QUOTE_INDENT,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.paint import paint_layout
from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    BlockquoteBlock,
    CodeBlock,
    FigureBlock,
    HeadingBlock,
    HrBlock,
    ImageBlock,
    InlineKind,
    ListBlock,
    ParagraphBlock,
    TableBlock,
    blocks_to_plain_text,
    parse_help_blocks,
    spans_to_plain,
)
from sli_ui_toolkit.ui.widgets.text.engine.text_index import (
    TextRoleKind,
    assert_index_matches_blocks,
    build_text_index,
)

_WHITE = QColor(255, 255, 255)


def _spans(html: str):
    blocks = parse_html_blocks(html)
    assert blocks and isinstance(blocks[0], ParagraphBlock), blocks
    return blocks[0].spans


def _span_for(spans, text: str):
    for span in spans:
        if span.text.strip() == text:
            return span
    raise AssertionError(f"no span {text!r} in {spans!r}")


def _layout(blocks, width: float = 400.0, resolver=None):
    index = build_text_index(blocks)
    assert_index_matches_blocks(blocks, index)
    theme = ThemeManager.get_instance()
    layout = layout_document(
        blocks, index, width, theme, resolve_asset=resolver
    )
    return index, layout, theme


def _render(blocks, width: float = 400.0, resolver=None):
    _index, layout, theme = _layout(blocks, width, resolver)
    image = QImage(max(1, int(width)), max(1, int(layout.height) + 2), QImage.Format.Format_ARGB32)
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
    return layout, image, theme


def _format_at(layout, global_index: int) -> QTextCharFormat:
    for frag in layout.text_fragments:
        if frag.global_start <= global_index < frag.global_end:
            local = global_index - frag.global_start
            for fr in frag.layout.formats():
                if fr.start <= local < fr.start + fr.length:
                    # Copy: FormatRange.format references the layout's C++
                    # format object; keep an owned copy alive across return.
                    return QTextCharFormat(fr.format)
            raise AssertionError(f"no format at {global_index}")
    raise AssertionError(f"no fragment at {global_index}")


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


# -- inline tags, CSS declarations and class rules --------------------------


def test_inline_semantic_tags_underline_strike_sub_sup_mark():
    spans = _spans(
        "<p><u>u</u> <s>s</s> <strike>st</strike> <del>d</del> "
        "<sub>sub</sub> <sup>sup</sup> <mark>mk</mark></p>"
    )
    assert _span_for(spans, "u").underline is True
    for tag_text in ("s", "st", "d"):
        span = _span_for(spans, tag_text)
        assert span.strike is True
        assert span.kind is InlineKind.STRIKE
    assert _span_for(spans, "sub").vertical_align == "sub"
    assert _span_for(spans, "sup").vertical_align == "sup"
    assert _span_for(spans, "mk").highlight == "#ffff00"


def test_inline_css_declarations_and_style_rule_precedence():
    html = (
        "<style>"
        ".red { color: #ff0000; font-weight: bold; }"
        ".ital { font-style: italic; text-decoration: underline; }"
        "p { text-align: right; }"
        "</style>"
        '<p class="red ital" style="color:#0000ff; font-style:normal; '
        'text-decoration-line: line-through; vertical-align: sub">'
        '<span style="color:not-a-colour; font-weight:banana; text-align:nope">x</span>'
        '<span style="color:#00aa00">y</span></p>'
    )
    blocks = parse_html_blocks(html)
    para = blocks[0]
    assert isinstance(para, ParagraphBlock)
    assert para.align == "right"  # class rule without inline text-align
    span_x = _span_for(para.spans, "x")
    # inline colour beats the class rule; invalid inline values are ignored
    assert span_x.color == "#0000ff"
    assert span_x.bold is True  # class red, inline invalid ignored
    assert span_x.italic is False  # inline normal beats class italic
    assert span_x.underline is False  # shorthand line-through replaces underline
    assert span_x.strike is True
    assert span_x.vertical_align == "sub"
    span_y = _span_for(para.spans, "y")
    assert span_y.color == "#00aa00" and span_y.bold is True

    # An invalid inline colour alone leaves the inherited/class colour intact.
    kept = parse_html_blocks(
        '<style>.red{color:#ff0000}</style>'
        '<p class="red"><span style="color:invalid">z</span></p>'
    )[0]
    assert _span_for(kept.spans, "z").color == "#ff0000"

    centered = parse_html_blocks(
        '<p style="text-align:center" class="x">c</p>'
    )[0]
    assert centered.align == "center"


def test_nested_inline_styles_restore_and_unknown_tags_are_transparent():
    spans = _spans(
        '<p><b><span style="font-weight:normal">normal</span>bold</b> '
        '<i><span style="font-style:normal">upright</span>slanted</i> '
        '<span style="color:#ff0000">red '
        '<span style="color:invalid">stillred</span></span> '
        '<span style="text-decoration:underline">under '
        '<span style="text-decoration:none">plain</span></span></p>'
    )
    assert _span_for(spans, "normal").bold is False
    assert _span_for(spans, "bold").bold is True
    assert _span_for(spans, "upright").italic is False
    assert _span_for(spans, "slanted").italic is True
    still = next(s for s in spans if "stillred" in s.text)
    assert "red" in still.text and still.color == "#ff0000"
    assert _span_for(spans, "plain").underline is False

    unknown = _spans("<p>a<unknown>b</unknown>c</p>")
    assert "".join(s.text for s in unknown) == "abc"


def test_inline_styles_reach_layout_formats_and_mark_paints_pixels(qapp):
    blocks = parse_html_blocks(
        "<p><b><i><u><s><sub>a</sub></s></u></i></b> "
        "<mark>m</mark> "
        '<span style="color:#ff0000; vertical-align:super">s</span></p>'
    )
    index, layout, _theme = _layout(blocks, 300)
    fmt_a = _format_at(layout, index.text.index("a"))
    assert fmt_a.fontWeight() == QFont.Weight.Bold
    assert fmt_a.fontItalic() is True
    assert fmt_a.fontUnderline() is True
    assert fmt_a.fontStrikeOut() is True
    assert fmt_a.verticalAlignment() == QTextCharFormat.VerticalAlignment.AlignSubScript
    fmt_m = _format_at(layout, index.text.index("m"))
    assert fmt_m.background().color().name() == "#ffff00"
    fmt_s = _format_at(layout, index.text.index("s", index.text.index("m")))
    assert fmt_s.foreground().color().name() == "#ff0000"
    assert fmt_s.verticalAlignment() == QTextCharFormat.VerticalAlignment.AlignSuperScript

    # Real painted output: the mark highlight is yellow behind the glyph.
    from sli_ui_toolkit.widgets import RichTextView

    view = RichTextView()
    view.resize(260, 80)
    view.show()
    view.setHtml("<p><mark>MARK</mark></p>")
    qapp.processEvents()
    image = view.label.canvas().grab().toImage()
    yellow = sum(
        1
        for y in range(image.height())
        for x in range(image.width())
        if (c := image.pixelColor(x, y)).red() > 200
        and c.green() > 200
        and c.blue() < 120
    )
    assert yellow > 0, "the mark highlight was not painted"
    view.deleteLater()


def test_text_align_changes_painted_line_position():
    blocks = parse_html_blocks(
        '<p align="left">left</p>'
        '<p style="text-align:center">center</p>'
        '<p style="text-align:right">right</p>'
    )
    layout, image, _theme = _render(blocks, 320)
    assert len(layout.text_fragments) == 3
    left_bbox = _ink_bbox(image, layout.text_fragments[0].rect)
    center_bbox = _ink_bbox(image, layout.text_fragments[1].rect)
    right_bbox = _ink_bbox(image, layout.text_fragments[2].rect)
    assert left_bbox and center_bbox and right_bbox
    assert left_bbox[0] < 20
    center = (center_bbox[0] + center_bbox[1]) / 2
    assert 120 < center < 200, center
    assert right_bbox[1] > 300, right_bbox


# -- headings ---------------------------------------------------------------


def test_heading_preserves_inline_spans_and_layout_role():
    blocks = parse_html_blocks(
        '<h2 style="color:#ff0000">Title <b>bold</b> <i>it</i> '
        '<a href="help://x">link</a></h2>'
    )
    heading = blocks[0]
    assert isinstance(heading, HeadingBlock)
    assert heading.level == 2
    assert heading.text == "Title bold it link"
    assert _span_for(heading.spans, "bold").bold is True
    assert _span_for(heading.spans, "it").italic is True
    link = _span_for(heading.spans, "link")
    assert link.href == "help://x" and link.kind is InlineKind.LINK
    assert all(span.color == "#ff0000" for span in heading.spans)

    index, layout, _theme = _layout(blocks, 400)
    heading_chars = [i for i, r in enumerate(index.roles) if r.kind is TextRoleKind.HEADING]
    assert len(heading_chars) == len(heading.text)
    assert all(index.roles[i].heading_level == 2 for i in heading_chars)
    assert index.text == blocks_to_plain_text(blocks)
    fmt = _format_at(layout, index.text.index("bold"))
    assert fmt.fontWeight() == QFont.Weight.Bold
    assert fmt.foreground().color().name() == "#ff0000"
    fmt_it = _format_at(layout, index.text.index("it", index.text.index("bold")))
    assert fmt_it.fontItalic() is True


def test_markdown_heading_model_is_unchanged():
    heading = parse_help_blocks("### One {#one}\n")[0]
    assert isinstance(heading, HeadingBlock)
    assert heading.text == "One"
    assert heading.anchor == "one"
    assert [(s.kind, s.text) for s in heading.spans] == [(InlineKind.TEXT, "One")]
    assert heading.sources
    index = build_text_index((heading,))
    assert index.text == "One"
    assert all(r.kind is TextRoleKind.HEADING for r in index.roles)


# -- blockquote / hr --------------------------------------------------------


def test_blockquote_nests_blocks_and_indents_layout():
    blocks = parse_html_blocks(
        "<blockquote><p>Lead <b>bold</b></p>"
        "<blockquote><p>Inner</p></blockquote>"
        "<ul><li>item</li></ul><hr></blockquote>"
    )
    outer = blocks[0]
    assert isinstance(outer, BlockquoteBlock)
    kinds = [type(child) for child in outer.children]
    assert kinds == [ParagraphBlock, BlockquoteBlock, ListBlock, HrBlock]
    inner_para = outer.children[1].children[0]
    assert isinstance(inner_para, ParagraphBlock)

    index, layout, _theme = _layout(blocks, 420)
    assert "Lead bold" in index.text and "Inner" in index.text
    lead_frag = next(
        f for f in layout.text_fragments
        if index.text[f.global_start:f.global_end].startswith("Lead")
    )
    inner_frag = next(
        f for f in layout.text_fragments
        if index.text[f.global_start:f.global_end].startswith("Inner")
    )
    assert lead_frag.rect.x() == pytest.approx(QUOTE_INDENT)
    assert inner_frag.rect.x() == pytest.approx(2 * QUOTE_INDENT)


def test_hr_maps_to_hr_block_and_paints_a_rule():
    blocks = parse_html_blocks("<p>above</p><hr><p>below</p>")
    assert any(isinstance(block, HrBlock) for block in blocks)
    layout, image, _theme = _render(blocks, 220)
    rule_geometries = [t for t in layout.tables if t.rect.height() == pytest.approx(HR_HEIGHT)]
    assert len(rule_geometries) == 1
    rule = rule_geometries[0]
    y = int(rule.rect.center().y())
    non_white = sum(
        1 for x in range(image.width()) if image.pixelColor(x, y) != _WHITE
    )
    assert non_white > image.width() * 0.8


# -- figures and images -----------------------------------------------------


def test_figure_and_img_attributes_map_to_engine_blocks():
    blocks = parse_html_blocks(
        '<figure style="float:right; width:50%">'
        '<img src="pic.png" alt="Pic" height="80">'
        "<figcaption>Cap <b>bold</b></figcaption></figure>"
        '<img src="plain.png" alt="Plain">'
        '<img src="sized.png" alt="Sized" width="120" align="center" '
        'style="height:40px">'
    )
    figure = blocks[0]
    assert isinstance(figure, FigureBlock)
    assert figure.path == "pic.png" and figure.alt == "Pic"
    assert figure.side == "right"
    assert figure.width_percent == 50.0 and figure.width is None
    assert figure.height == 80
    assert figure.caption == "Cap bold"
    assert _span_for(figure.caption_spans, "bold").bold is True

    plain = blocks[1]
    assert isinstance(plain, ImageBlock) and plain.path == "plain.png"

    sized = blocks[2]
    assert isinstance(sized, FigureBlock)
    assert sized.path == "sized.png"
    assert sized.side == "center"
    assert sized.width == 120 and sized.height == 40

    index, layout, _theme = _layout(
        blocks, 500, resolver=lambda path: path if path else None
    )
    # Resolver path is the existing layout image path; both image kinds use it.
    assert [pix.source_path for pix in layout.pixmaps] == [
        "pic.png", "plain.png", "sized.png"
    ]
    assert index.text == blocks_to_plain_text(blocks)


# -- tables -----------------------------------------------------------------


def test_table_caption_sections_align_and_colspan():
    blocks = parse_html_blocks(
        '<table align="center">'
        "<caption>Cap <i>it</i></caption>"
        '<thead><tr><th align="right">A</th><th>B</th><th>C</th></tr></thead>'
        '<tbody><tr><td colspan="2" style="text-align:center">wide</td>'
        "<td>z</td></tr>"
        "<tr><td><b>a</b></td><td>b</td><td>c</td></tr></tbody>"
        "<tfoot><tr><td>f1</td><td>f2</td><td>f3</td></tr></tfoot>"
        "</table>"
    )
    table = blocks[0]
    assert isinstance(table, TableBlock)
    assert [c[0].text for c in table.header] == ["A", "B", "C"]
    assert [c[0].text for c in table.rows[-1]] == ["f1", "f2", "f3"]
    assert table.caption and spans_to_plain(table.caption) == "Cap it"
    assert table.caption_align == "center"
    assert _span_for(table.caption, "it").italic is True
    assert table.aligns[0][0] == "right"
    assert table.aligns[1][0] == "center"
    # tfoot comes after tbody even though authored last.
    assert [row[0][0].text for row in table.rows] == ["wide", "a", "f1"]
    assert table.colspans[1] == (2, 1)

    index, layout, _theme = _layout(blocks, 460)
    assert "Cap it" in index.text
    assert index.text == blocks_to_plain_text(blocks)
    tables = [t for t in layout.tables if t.rect.height() > HR_HEIGHT]
    assert len(tables) == 1
    geometry = tables[0]
    assert len(geometry.row_ys) == 3  # header + 3 body rows
    assert len(geometry.col_xs) == 2
    assert len(geometry.merged) == 1
    merged = geometry.merged[0]
    # colspan=2 covers columns 0 and 1: its right edge is the second divider.
    assert merged.right() == pytest.approx(geometry.col_xs[1])
    assert merged.width() > geometry.col_xs[0]
    wide_frag = next(
        f for f in layout.text_fragments
        if index.text[f.global_start:f.global_end].strip() == "wide"
    )
    a_frag = next(
        f for f in layout.text_fragments
        if index.text[f.global_start:f.global_end].strip() == "a"
    )
    assert wide_frag.rect.width() > a_frag.rect.width()

    # Painted grid: the vertical divider is absent inside the merged cell row
    # and present in the ordinary row below it.
    _layout2, image, _theme2 = _render(blocks, 460)
    divider_x = int(round(geometry.col_xs[0]))
    merged_y = int(merged.top()) + 2
    ordinary_y = int(geometry.row_ys[1]) + 2
    assert image.pixelColor(divider_x, merged_y) == _WHITE
    assert image.pixelColor(divider_x, ordinary_y) != _WHITE


def test_table_rowspan_is_documented_safe_subset():
    blocks = parse_html_blocks(
        '<table><tr><td rowspan="2">tall</td><td>a</td></tr>'
        "<tr><td>b</td></tr></table>"
    )
    table = blocks[0]
    assert isinstance(table, TableBlock)
    assert len(table.rows) == 2
    # rowspan does not merge rows; every cell stays in its own row.
    assert [row[0][0].text for row in table.rows] == ["tall", "b"]
    assert blocks_to_plain_text(blocks) == "tall\n\na\n\nb"
    index, layout, _theme = _layout(blocks, 360)
    assert index.text == blocks_to_plain_text(blocks)
    assert layout.tables


# -- lists ------------------------------------------------------------------


def test_nested_lists_and_paragraph_items():
    blocks = parse_html_blocks(
        "<ul><li>one<ul><li>inner <b>bold</b></li></ul></li>"
        "<li><p>two</p><p>three</p></li></ul>"
        "<ol><li>x</li></ol>"
    )
    first = blocks[0]
    assert isinstance(first, ListBlock) and first.ordered is False
    assert len(first.items) == 2
    assert "".join(s.text for s in first.items[0]) == "one"
    assert "".join(s.text for s in first.items[1]) == "two\nthree"
    assert first.nested and isinstance(first.nested[0][0], ListBlock)
    nested_item = first.nested[0][0].items[0]
    assert "".join(s.text for s in nested_item) == "inner bold"
    assert _span_for(nested_item, "bold").bold is True
    assert isinstance(blocks[1], ListBlock) and blocks[1].ordered is True

    index, layout, _theme = _layout(blocks, 420)
    assert index.text == blocks_to_plain_text(blocks)
    one_frag = next(
        f for f in layout.text_fragments
        if index.text[f.global_start:f.global_end].startswith("• one")
    )
    inner_frag = next(
        f for f in layout.text_fragments
        if index.text[f.global_start:f.global_end].startswith("• inner")
    )
    assert inner_frag.rect.x() > one_frag.rect.x() + LIST_INDENT / 2


def test_dt_dd_details_content_is_visible_without_special_blocks():
    blocks = parse_html_blocks(
        "<dl><dt>Term</dt><dd>Def</dd></dl>"
        "<details><summary>Sum</summary><p>Body</p></details>"
    )
    assert all(isinstance(block, ParagraphBlock) for block in blocks)
    texts = [blocks_to_plain_text((block,)) for block in blocks]
    assert texts == ["Term", "Def", "Sum", "Body"]


# -- malformed / unknown / plain text ---------------------------------------


def test_malformed_html_is_tolerant_and_skips_non_rendering_content():
    blocks = parse_html_blocks(
        "<div><p>para <b>unclosed<div>block</div>"
        "<unknown>text</unknown><td>stray</td></p>"
        "<script>bad()</script><style>.x{color:red}</style>"
        "<style>.r{color:#ff0000}</style>tail"
    )
    index, layout, _theme = _layout(blocks, 360)
    assert "bad()" not in index.text
    assert ".x{" not in index.text and "color:red" not in index.text
    assert "para" in index.text and "unclosed" in index.text
    assert "block" in index.text and "text" in index.text
    assert "tail" in index.text
    assert index.text == blocks_to_plain_text(blocks)
    # Unclosed inline formatting still reaches EOF; style class still applies.
    unclosed = parse_html_blocks(
        '<style>.r{color:#ff0000}</style><p>a<span class="r">b'
    )
    span_b = _span_for(unclosed[0].spans, "b")
    assert span_b.color == "#ff0000"

    stray = parse_html_blocks("</b></div><p>ok</p>")
    assert blocks_to_plain_text(stray) == "ok"
    assert layout.text_fragments


def test_html_to_plain_text_covers_new_blocks():
    plain = html_to_plain_text(
        "<blockquote><p>Quote</p></blockquote>"
        "<hr>"
        '<figure><img src="a.png" alt="A"><figcaption>Cap</figcaption></figure>'
        "<table><caption>Tab</caption>"
        "<thead><tr><th>H</th></tr></thead>"
        "<tbody><tr><td>v</td></tr></tbody></table>"
        "<ul><li>one<ul><li>inner</li></ul></li></ul>"
        "<pre><code>l1\nl2</code></pre>"
    )
    lines = plain.split("\n")
    assert lines == [
        "Quote",
        "Cap",
        "Tab",
        "H",
        "v",
        "• one",
        "• inner",
        "l1",
        "l2",
    ]


def test_code_block_language_from_pre_or_nested_code():
    from_pre = parse_html_blocks(
        '<pre class="language-python">a = 1\nb = 2</pre>'
    )[0]
    assert isinstance(from_pre, CodeBlock)
    assert from_pre.language == "python"
    assert from_pre.lines == ("a = 1", "b = 2")
