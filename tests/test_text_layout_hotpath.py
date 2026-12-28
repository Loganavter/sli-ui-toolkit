"""Per-layout-pass formatting cache and run-boundary hotpath for text layout.

The checks pin exact format/link/geometry equivalence and cache invalidation
rather than absolute timings.
"""

from __future__ import annotations

import gc

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QTextCharFormat, QTextLayout
from PySide6.QtWidgets import QApplication

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT
from sli_ui_toolkit.ui.managers.theme_manager import ThemeManager
from sli_ui_toolkit.ui.widgets.text.engine.layout import builder as builder_module
from sli_ui_toolkit.ui.widgets.text.engine.layout import text_layout as text_layout_module
from sli_ui_toolkit.ui.widgets.text.engine.layout.builder import layout_document
from sli_ui_toolkit.ui.widgets.text.engine.layout.text_layout import (
    _LayoutPassCache,
    _run_bounds,
    build_text_layout,
    styles_from_spans,
)
from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    InlineKind,
    parse_help_blocks,
    parse_inline,
)
from sli_ui_toolkit.ui.widgets.text.engine.text_index import (
    CharStyle,
    TextRole,
    TextRoleKind,
    build_text_index,
)
from sli_ui_toolkit.ui.widgets.text.text import Text

SAMPLE = """# Heading one

A paragraph with **bold**, *italic*, `inline code`, [a link](help://target),
<span style="color:#123456;background-color:#abcdef">highlight</span>, <sub>sub</sub>, <sup>sup</sup>, <del>strike</del>, <u>under</u>.

| Col | Val |
|---|---:|
| `a` | [l](help://cell) |

> Quoted text with **emphasis**.

```python
print('hello')
```
"""


def _fmt_values(fmt: QTextCharFormat) -> tuple:
    return (
        fmt.foreground().color().name(QColor.NameFormat.HexArgb),
        fmt.background().color().name(QColor.NameFormat.HexArgb),
        int(fmt.fontWeight()),
        bool(fmt.fontItalic()),
        bool(fmt.fontStrikeOut()),
        bool(fmt.fontUnderline()),
        str(fmt.underlineStyle()),
        tuple(fmt.fontFamilies()),
        str(fmt.verticalAlignment()),
        fmt.font().key(),
    )


def _layout_signature(layout: QTextLayout, links) -> tuple:
    lines = []
    for i in range(layout.lineCount()):
        line = layout.lineAt(i)
        if not line.isValid():
            continue
        start = line.textStart()
        end = start + line.textLength()
        lines.append(
            (
                round(line.y(), 4),
                round(line.height(), 4),
                start,
                end,
                round(line.cursorToX(start)[0], 4),
                round(line.cursorToX(end)[0], 4),
            )
        )
    ranges = [
        (fr.start, fr.length, _fmt_values(fr.format))
        for fr in sorted(layout.formats(), key=lambda fr: fr.start)
    ]
    return (
        round(layout.boundingRect().width(), 4),
        round(layout.boundingRect().height(), 4),
        tuple(lines),
        tuple(ranges),
        tuple(
            (
                round(box.rect.x(), 4),
                round(box.rect.y(), 4),
                round(box.rect.width(), 4),
                round(box.rect.height(), 4),
                box.href,
            )
            for box in links
        ),
    )


def _result_signature(result) -> tuple:
    return (
        round(result.width, 4),
        round(result.height, 4),
        tuple(
            (
                round(f.rect.x(), 4),
                round(f.rect.y(), 4),
                round(f.rect.width(), 4),
                round(f.rect.height(), 4),
                f.global_start,
                f.global_end,
                f.code,
                f.code_language,
                _layout_signature(f.layout, f.links),
            )
            for f in result.text_fragments
        ),
        tuple(sorted(result.anchors.items())),
        tuple((t.rect, t.row_ys, t.col_xs, t.merged) for t in result.tables),
        tuple((q.rect,) for q in result.quote_rules),
    )


@pytest.fixture
def palette(qapp):
    manager = ThemeManager.get_instance()
    manager.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    manager.set_theme("light", qapp, await_ripples=False)
    yield manager
    manager.set_theme("light", qapp, await_ripples=False)
    manager.register_palettes({}, {})


def test_run_bounds_uses_equality_for_distinct_equal_objects():
    styles = [CharStyle(InlineKind.BOLD), CharStyle(InlineKind.BOLD), CharStyle(InlineKind.TEXT)]
    roles = [TextRole(TextRoleKind.BODY)] * 3
    assert _run_bounds(styles, roles) == [(0, 2), (2, 3)]


def test_run_bounds_empty_and_mixed_roles():
    assert _run_bounds([], []) == []
    style = CharStyle(InlineKind.TEXT)
    roles = [TextRole(TextRoleKind.BODY), TextRole(TextRoleKind.HEADING, 2), TextRole(TextRoleKind.HEADING, 2)]
    assert _run_bounds([style] * 3, roles) == [(0, 1), (1, 3)]


def test_pass_cache_reuses_formats_and_colors(qapp, palette, monkeypatch):
    spans = parse_inline("plain **bold** `code` [link](help://x)")
    styles, roles = styles_from_spans(spans)
    text = "".join(s.text for s in spans)
    font = QFont("DejaVu Sans", 10)
    cache = _LayoutPassCache()

    color_calls: list[str] = []
    real_color = palette.try_get_color

    def counted(token):
        color_calls.append(token)
        return real_color(token)

    monkeypatch.setattr(palette, "try_get_color", counted)
    first = build_text_layout(
        text, styles, roles, base_font=font, theme=palette, width=200.0, _pass_cache=cache
    )
    second = build_text_layout(
        text, styles, roles, base_font=font, theme=palette, width=200.0, _pass_cache=cache
    )
    assert _layout_signature(*first) == _layout_signature(*second)
    assert len(color_calls) <= 4
    assert len(cache._formats) < len(first[0].formats())


def test_layout_document_cache_reuses_across_pass_and_invalidates(qapp, palette, monkeypatch):
    blocks = parse_help_blocks(SAMPLE)
    index = build_text_index(blocks)

    fmt_calls = [0]
    real_fmt = text_layout_module.QTextCharFormat

    class CountedFormat(real_fmt):
        def __init__(self, *args, **kwargs):
            fmt_calls[0] += 1
            super().__init__(*args, **kwargs)

    fm_fmf = [0]
    real_fmf = builder_module.QFontMetricsF

    def counted_fmf(font):
        fm_fmf[0] += 1
        return real_fmf(font)

    monkeypatch.setattr(text_layout_module, "QTextCharFormat", CountedFormat)
    monkeypatch.setattr(builder_module, "QFontMetricsF", counted_fmf)
    first = layout_document(blocks, index, 480.0, palette)
    first_sig = _result_signature(first)
    fmt_calls[0] = 0
    fm_fmf[0] = 0
    second = layout_document(blocks, index, 480.0, palette)
    assert _result_signature(second) == first_sig
    total_ranges = sum(len(f.layout.formats()) for f in second.text_fragments)
    assert fmt_calls[0] <= total_ranges + 40
    assert fm_fmf[0] <= 6

    palette.set_color("link", QColor("#ff11aa"))
    themed = layout_document(blocks, index, 480.0, palette)
    assert _result_signature(themed) != first_sig
    assert any(box.href == "help://target" for f in themed.text_fragments for box in f.links)


def test_format_keepalive_survives_gc_and_theme_switch(qapp, palette):
    blocks = parse_help_blocks(SAMPLE)
    index = build_text_index(blocks)
    result = layout_document(blocks, index, 480.0, palette)
    gc.collect()
    for fragment in result.text_fragments:
        assert all(fmt.isValid() for fmt in fragment.layout._format_keepalive)
        assert len(fragment.layout.formats()) == sum(
            1
            for _style, _role in _run_bounds(
                [index.styles[i] for i in range(fragment.global_start, fragment.global_end)],
                [index.roles[i] for i in range(fragment.global_start, fragment.global_end)],
            )
        )
    palette.set_theme("dark", qapp, await_ripples=False)
    gc.collect()
    for fragment in result.text_fragments:
        assert all(fmt.isValid() for fmt in fragment.layout._format_keepalive)


def test_link_hit_boxes_computed_only_when_present(qapp, palette, monkeypatch):
    font = QFont("DejaVu Sans", 10)
    plain_text = "No links here at all."
    styles = (CharStyle(InlineKind.TEXT),) * len(plain_text)
    roles = (TextRole(TextRoleKind.BODY),) * len(plain_text)
    calls = [0]
    real_cursor_to_x = QTextLayout.lineAt

    def counted_line_at(layout, i):
        calls[0] += 1
        return real_cursor_to_x(layout, i)

    monkeypatch.setattr(QTextLayout, "lineAt", counted_line_at)
    layout, links = build_text_layout(
        plain_text, styles, roles, base_font=font, theme=palette, width=120.0
    )
    assert links == ()
    assert calls[0] == 0

    link_text = "Go [there](help://there) now."
    spans = parse_inline(link_text)
    link_styles, link_roles = styles_from_spans(spans)
    linked, links = build_text_layout(
        "".join(s.text for s in spans),
        link_styles,
        link_roles,
        base_font=font,
        theme=palette,
        width=120.0,
    )
    assert len(links) == 1
    assert links[0].href == "help://there"
    assert links[0].rect.width() > 0


def test_inline_style_parity_direct_and_cached(qapp, palette):
    spans = parse_inline(
        "**bold** *it* `code` [lnk](help://z) "
        "<span style='color:#123456;background-color:#abcdef'>hl</span> "
        "sub<sub>x</sub> sup<sup>y</sup> <del>strike</del> <u>under</u>"
    )
    styles, roles = styles_from_spans(spans)
    text = "".join(s.text for s in spans)
    font = QFont("DejaVu Sans", 10)
    direct = build_text_layout(text, styles, roles, base_font=font, theme=palette, width=240.0)
    cached = build_text_layout(
        text,
        styles,
        roles,
        base_font=font,
        theme=palette,
        width=240.0,
        _pass_cache=_LayoutPassCache(),
    )
    assert _layout_signature(*direct) == _layout_signature(*cached)


def test_override_proxy_changes_ink_in_fresh_pass(qapp, palette):
    from sli_ui_toolkit.ui.widgets.helpers.token_overrides import WidgetTokenTheme

    class _Proxy(WidgetTokenTheme):
        def __init__(self, color: QColor) -> None:
            self._override = color

        def try_get_color(self, key: str) -> QColor | None:
            if key == "dialog.text":
                return self._override
            return palette.try_get_color(key)

    spans = parse_inline("hello")
    styles, roles = styles_from_spans(spans)
    font = QFont("DejaVu Sans", 10)
    first = build_text_layout(
        "hello", styles, roles, base_font=font, theme=_Proxy(QColor("#112233")),
        color_token="dialog.text", width=120.0,
    )
    second = build_text_layout(
        "hello", styles, roles, base_font=font, theme=_Proxy(QColor("#aabbcc")),
        color_token="dialog.text", width=120.0,
    )
    for fr in first[0].formats():
        first_ink = fr.format.foreground().color().name()
        break
    for fr in second[0].formats():
        second_ink = fr.format.foreground().color().name()
        break
    assert first_ink == "#112233"
    assert second_ink == "#aabbcc"


def test_widget_pixel_parity_after_gc(qapp, palette):
    doc = SAMPLE * 3
    widget = Text(doc, mode="rich", selectable=True)
    widget.resize(480, 420)
    widget.show()
    QApplication.processEvents()
    gc.collect()

    def grab():
        image = QImage(widget.size(), QImage.Format.Format_ARGB32)
        image.fill(QColor(255, 255, 255))
        widget.render(image)
        return bytes(image.constBits())

    before = grab()
    widget.set_markdown(doc)
    QApplication.processEvents()
    gc.collect()
    assert grab() == before
    widget.close()


def test_width_change_sequence_keeps_per_pass_allocation_bounds(
    qapp, palette, monkeypatch
):
    """Per-pass format/metrics counts scale with fragments, never with pass index.

    ``Text`` re-layouts on every resize tick, so a fresh-width layout must do
    the same bounded work per pass as the first one; a cross-pass accumulation
    would grow per-pass counts (and their total) quadratically in pass count.
    """
    blocks = parse_help_blocks(SAMPLE)
    index = build_text_index(blocks)
    widths = [480.0 - 12.0 * step for step in range(16)]

    fmt_calls = [0]
    real_fmt = text_layout_module.QTextCharFormat

    class _CountedFormat(real_fmt):
        def __init__(self, *args, **kwargs):
            fmt_calls[0] += 1
            super().__init__(*args, **kwargs)

    fmf_calls = [0]
    real_fmf = builder_module.QFontMetricsF

    def _counted_fmf(font):
        fmf_calls[0] += 1
        return real_fmf(font)

    monkeypatch.setattr(text_layout_module, "QTextCharFormat", _CountedFormat)
    monkeypatch.setattr(builder_module, "QFontMetricsF", _counted_fmf)

    per_pass: list[tuple[int, int, int, int]] = []
    for width in widths:
        fmt_calls[0] = 0
        fmf_calls[0] = 0
        result = layout_document(blocks, index, width, palette)
        ranges = sum(len(f.layout.formats()) for f in result.text_fragments)
        per_pass.append(
            (
                len(result.text_fragments),
                ranges,
                fmt_calls[0],
                fmf_calls[0],
            )
        )

    passes = len(widths)
    fragment_counts = [entry[0] for entry in per_pass]
    range_counts = [entry[1] for entry in per_pass]
    fmt_counts = [entry[2] for entry in per_pass]
    fmf_counts = [entry[3] for entry in per_pass]
    assert min(fragment_counts) > 0
    assert min(range_counts) > 0
    assert min(fmt_counts) > 0
    assert min(fmf_counts) > 0

    for fragments, ranges, fmt_n, fmf_n in per_pass:
        assert fmt_n <= ranges + 2 * fragments + 8
        assert fmf_n <= fragments + 8

    max_fragments = max(fragment_counts)
    max_ranges = max(range_counts)
    assert sum(fmt_counts) <= passes * (max_ranges + 2 * max_fragments + 8)
    assert sum(fmf_counts) <= passes * (max_fragments + 8)
    assert max(fmt_counts) - min(fmt_counts) <= 4
    assert max(fmf_counts) - min(fmf_counts) <= 2
    half = passes // 2
    fmt_bound = max_ranges + 2 * max_fragments + 8
    assert sum(fmt_counts[half:]) <= sum(fmt_counts[:half]) + fmt_bound
