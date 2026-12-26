"""ButtonRow word wrap: long rows break across lines and grow the card.

Mirrors the ``ButtonRow`` elide/marquee tests: paint through the real resolved
path (``RowsContent._resolve_row`` / ``_draw_resolved``) so the assertions
exercise the production painter, not a reimplementation.
"""

from __future__ import annotations

from PySide6.QtGui import QImage

from sli_ui_toolkit.ui.managers.ui_font import ui_font
from sli_ui_toolkit.ui.widgets.buttons import Button, ButtonRegion, ButtonRow
from sli_ui_toolkit.ui.widgets.buttons.content import RowsContent
from sli_ui_toolkit.ui.widgets.text.plain import wrapped_line_count

_LONG = (
    "The quick brown fox jumps over the lazy dog and keeps running far away "
    "and further still through the winding valley."
)


class _Ctx:
    def __init__(self, widget, painter):
        self.widget = widget
        self.painter = painter


def test_wrap_flag_defaults_off() -> None:
    row = ButtonRow(text="a long description", size=12)
    assert row.wrap is False


def test_wrapped_line_count_splits_at_narrow_width() -> None:
    font = ui_font(pixel_size=12)
    assert wrapped_line_count(font, _LONG, 80) >= 2
    # Wide enough for the whole sentence: one line.
    assert wrapped_line_count(font, _LONG, 10_000) == 1
    # Empty text is a single (empty) line regardless of width.
    assert wrapped_line_count(font, "", 80) == 1


def test_wrap_false_is_single_line_parity() -> None:
    """``wrap=False`` keeps the historic one-line metrics exactly."""
    rows = [ButtonRow(text=_LONG, size=12, wrap=False)]
    content = RowsContent(rows=rows)
    assert content.has_wrap is False
    single = ui_font(pixel_size=12)
    from PySide6.QtGui import QFontMetrics

    assert content.measure_height(80) == QFontMetrics(single).lineSpacing()
    assert content.measure_height(10_000) == QFontMetrics(single).lineSpacing()


def test_wrapped_row_reports_more_height_than_single_line() -> None:
    single = RowsContent(rows=[ButtonRow(text=_LONG, size=12, wrap=False)])
    wrapped = RowsContent(rows=[ButtonRow(text=_LONG, size=12, wrap=True)])
    assert wrapped.has_wrap is True
    assert wrapped.measure_height(80) > single.measure_height(80)


def _ink_band_ranges(row: ButtonRow, width: int, height: int) -> list[tuple[int, int]]:
    """Contiguous vertical y-ranges of glyph pixels for one row at ``width``.

    Renders the row over the real painter twice — once with the text and once
    blank — and collects contiguous y-ranges where the two differ, so the
    background fill cancels out and only glyphs remain.
    """
    from dataclasses import replace

    from sli_ui_toolkit.ui.managers.theme_manager import ThemeManager
    from sli_ui_toolkit.ui.widgets.style_bridge import read_widget_style

    def render(text: str) -> QImage:
        host = Button(text="x")
        host.resize(width, height)
        host.show()
        image = QImage(width, height, QImage.Format.Format_ARGB32)
        image.fill(0)
        from PySide6.QtGui import QPainter

        p = QPainter(image)
        style = read_widget_style(host)
        tm = ThemeManager.get_instance()
        paint_row = replace(row, text=text)
        resolved = RowsContent._resolve_row(
            paint_row,
            _Ctx(host, p),
            style,
            tm,
            padded_x=0,
            padded_w=width,
            full_x=0,
            full_w=width,
            y=0,
            height=height,
        )
        RowsContent._draw_resolved(p, resolved, 0.0)
        p.end()
        host.deleteLater()
        return image

    with_text = render(row.text)
    blank = render("")
    ranges: list[tuple[int, int]] = []
    start: int | None = None
    for y in range(height):
        differs = any(
            with_text.pixel(x, y) != blank.pixel(x, y) for x in range(width)
        )
        if differs and start is None:
            start = y
        elif not differs and start is not None:
            ranges.append((start, y - 1))
            start = None
    if start is not None:
        ranges.append((start, height - 1))
    return ranges


def _ink_bands(row: ButtonRow, width: int, height: int) -> int:
    return len(_ink_band_ranges(row, width, height))


def test_wrapped_row_paints_multiple_lines(qapp) -> None:
    """A wrapped row puts ink on ≥2 separate line bands; plain clips to one."""
    del qapp
    wrapped_bands = _ink_bands(ButtonRow(text=_LONG, size=12, wrap=True), 90, 120)
    plain_bands = _ink_bands(ButtonRow(text=_LONG, size=12, wrap=False), 90, 120)
    assert wrapped_bands >= 2
    assert plain_bands == 1


def test_button_height_for_width_grows_for_wrapped_region(qapp) -> None:
    """The Button reports (and can grow to) the wrapped height."""
    del qapp
    card = Button(
        regions=[ButtonRegion(id="text", rows=[ButtonRow(text=_LONG, size=12, wrap=True)])],
        size=(0, 76),
    )
    assert card.hasHeightForWidth() is True
    assert card.heightForWidth(90) > card.heightForWidth(10_000)
    # The fixed design height is relaxed into a floor so a layout can stretch it.
    assert card.minimumHeight() == 76
    assert card.maximumHeight() > 76
    card.deleteLater()


def test_button_single_line_card_is_unchanged(qapp) -> None:
    """A non-wrapping card keeps the historic fixed-size behaviour."""
    del qapp
    card = Button(
        regions=[ButtonRegion(id="text", rows=[ButtonRow(text="Short", size=12)])],
        size=(0, 76),
    )
    assert card.hasHeightForWidth() is False
    assert card.minimumHeight() == 76
    assert card.maximumHeight() == 76
    card.deleteLater()


_WORD = "Шумоподавление"
_PHRASE = "Two short lines here"


def _word_wrap_width(font):
    """A measured width where _WORD fits whole but wrap_anywhere must break it.

    DirectWrite resolves glyph advances differently from FreeType, so a fixed
    80 px premise fails on Windows (1 line instead of 2). Derive the width
    from ``QFontMetricsF`` and verify the premise through the production
    layout counter before asserting anything about paint.
    """
    import pytest
    from PySide6.QtGui import QFontMetricsF

    advance = QFontMetricsF(font).horizontalAdvance(_WORD)
    for width in range(int(advance) - 1, max(0, int(advance * 0.5) - 1), -1):
        if (
            wrapped_line_count(font, _WORD, width) == 1
            and wrapped_line_count(font, _WORD, width, wrap_anywhere=True) == 2
        ):
            return width
    pytest.skip(
        f"this host's font cannot put {_WORD!r} on 1 ordinary / 2 wrap-anywhere "
        f"lines (advance {advance:.1f} px); a font with narrower glyphs restores it"
    )


def _two_line_width(font, text: str) -> int:
    """A measured width where *text* wraps into exactly 2 lines."""
    import pytest
    from PySide6.QtGui import QFontMetricsF

    advance = QFontMetricsF(font).horizontalAdvance(text)
    for width in range(int(advance) - 1, 0, -1):
        if wrapped_line_count(font, text, width) == 2:
            return width
    pytest.skip(
        f"this host's font cannot wrap {text!r} into 2 lines (advance "
        f"{advance:.1f} px); a narrower font restores the premise"
    )


def test_wrap_anywhere_breaks_a_single_long_word_in_measurement_and_ink(qapp) -> None:
    del qapp
    font = ui_font(pixel_size=12)
    width = _word_wrap_width(font)
    assert wrapped_line_count(font, _WORD, width) == 1
    assert wrapped_line_count(font, _WORD, width, wrap_anywhere=True) == 2
    ordinary = ButtonRow(text=_WORD, size=12, wrap=True)
    anywhere = ButtonRow(text=_WORD, size=12, wrap=True, wrap_anywhere=True)
    assert _ink_bands(ordinary, width, 120) == 1
    assert _ink_bands(anywhere, width, 120) == 2


def test_reserve_lines_equalizes_height_and_keeps_first_line_at_top(qapp) -> None:
    del qapp
    from PySide6.QtGui import QFontMetrics

    font = ui_font(pixel_size=12)
    line_h = QFontMetrics(font).lineSpacing()
    width = _two_line_width(font, _PHRASE)
    assert wrapped_line_count(font, "Short", width) == 1
    one = ButtonRow(text="Short", size=12, wrap=True, reserve_lines=2)
    two = ButtonRow(text=_PHRASE, size=12, wrap=True, reserve_lines=2)
    assert wrapped_line_count(font, two.text, width) == 2
    one_content = RowsContent(rows=[one])
    two_content = RowsContent(rows=[two])
    assert one_content.measure_height(width) == 2 * line_h
    assert two_content.measure_height(width) == 2 * line_h
    bands = _ink_band_ranges(one, width, 2 * line_h)
    assert bands and max(y1 for _y0, y1 in bands) < line_h
    card_one = Button(regions=[ButtonRegion(id="text", rows=[one])], size=(0, 30))
    card_two = Button(regions=[ButtonRegion(id="text", rows=[two])], size=(0, 30))
    assert card_one.heightForWidth(width) == card_two.heightForWidth(width)
    card_one.deleteLater()
    card_two.deleteLater()
