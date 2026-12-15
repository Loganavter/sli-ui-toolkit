"""ButtonRow optional inline HTML: coloured spans in a painted button row.

The queue row's Properties line uses it for per-stage accent dots
(``<span style="color:#a855f7">●</span>``). ``text`` stays the plain string
used by sizing/elision callers; ``html`` paints through the same inline HTML
subset as ``Text.set_html`` / the document engine.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter

from sli_ui_toolkit.ui.widgets.buttons import Button, ButtonRow
from sli_ui_toolkit.ui.widgets.text.engine.html_blocks import parse_inline_html


class _Ctx:
    def __init__(self, widget, painter):
        self.widget = widget
        self.painter = painter


def _paint_row(row: ButtonRow, width: int = 300) -> QImage:
    from sli_ui_toolkit.ui.managers.theme_manager import ThemeManager
    from sli_ui_toolkit.ui.widgets.buttons.content import RowsContent
    from sli_ui_toolkit.ui.widgets.style_bridge import read_widget_style

    host = Button(text="x")
    host.resize(width, 24)
    host.show()
    image = QImage(width, 24, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    try:
        style = read_widget_style(host)
        tm = ThemeManager.get_instance()
        resolved = RowsContent._resolve_row(
            row, _Ctx(host, painter), style, tm,
            padded_x=0, padded_w=width, full_x=0, full_w=width, y=0, height=24,
        )
        RowsContent._draw_resolved(painter, resolved, 0.0)
    finally:
        painter.end()
        host.deleteLater()
    return image


def _colors(image: QImage) -> set[str]:
    return {
        image.pixelColor(x, y).name().lower()
        for y in range(image.height())
        for x in range(image.width())
        if image.pixelColor(x, y).alpha() > 0
    }


def test_parse_inline_html_keeps_color_and_style_spans() -> None:
    spans = parse_inline_html(
        '<span style="color:#a855f7">●</span> Denoise <span style="color:#10b981">●</span> Deblur'
    )
    assert [span.text for span in spans] == ["●", " Denoise ", "●", " Deblur"]
    assert [span.color for span in spans if span.text == "●"] == ["#a855f7", "#10b981"]


def test_button_row_html_paints_colored_spans(qapp) -> None:
    del qapp
    row = ButtonRow(
        text="● Denoise  ● Deblur",
        html=(
            '<span style="color:#a855f7">●</span> Denoise  '
            '<span style="color:#10b981">●</span> Deblur'
        ),
        size=10,
        color=QColor("#cccccc"),
        elide=True,
    )
    image = _paint_row(row, width=260)
    colors = _colors(image)
    assert "#a855f7" in colors and "#10b981" in colors, colors
    assert "#cccccc" in colors, "plain text pixels must keep the row's base color"


def test_button_row_html_elides_a_long_row(qapp) -> None:
    from sli_ui_toolkit.ui.managers.ui_font import ui_font
    from sli_ui_toolkit.ui.widgets.buttons.content import _elide_html_spans

    del qapp
    long_html = (
        '<span style="color:#f43f5e">●</span> '
        + "Upscale 2x " * 40
    )
    spans = parse_inline_html(long_html)
    elided = _elide_html_spans(spans, ui_font(pixel_size=10), 120)
    elided_text = "".join(span.text for span in elided)
    assert elided_text.endswith("…")
    assert len(elided_text) < len("".join(span.text for span in spans))
    image = _paint_row(
        ButtonRow(
            text="● " + "Upscale 2x " * 40,
            html=long_html,
            size=10,
            color=QColor("#cccccc"),
            elide=True,
        ),
        width=120,
    )
    assert "#f43f5e" in _colors(image)


def test_html_is_keyword_only_and_positional_rows_stay_compatible(qapp) -> None:
    del qapp
    row = ButtonRow("Title", 14, "bold")
    assert (row.text, row.size, row.weight, row.family, row.html) == ("Title", 14, "bold", None, None)
