"""A long tooltip wraps inside a width cap instead of painting one line across the window.

Measured 2026-12-13 on a real warning tooltip: a 190-character paragraph in a `<p>` painted as a
single line wider than the host, because the bubble's label never wrapped and the placement clamp
only MOVES an oversized bubble. The text column is now capped (design px, and never wider than
the host) and the label wraps inside it; short tooltips keep their natural one-line size.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.atomic.tooltips import PathTooltip, _TooltipBubble

LONG_PLAIN = (
    "Warning: the selected bit depth (8 bit) is below the source video's (10 bit). "
    "This can shift colours in the output. In most cases we recommend using the source "
    "bit depth. If you know what you are doing, you can turn this warning off in the settings."
)
LONG_HTML = (
    "<html><head/><body><p><b>Pixel Format</b></p>"
    "<p>- Defines how color information is stored for each pixel in a video frame.</p>"
    f"<p><b>{LONG_PLAIN}</b></p></body></html>"
)


def _show(qapp, host_width: int, text: str):
    app = qapp or QApplication.instance() or QApplication([])
    host = QWidget()
    host.resize(host_width, 600)
    host.show()
    app.processEvents()
    tip = PathTooltip.get_instance()
    tip.show_tooltip(host.mapToGlobal(QPoint(40, 40)), text, delay_ms=0)
    for _ in range(10):
        app.processEvents()
    bubbles = [w for w in host.findChildren(QWidget) if type(w).__name__ == "_TooltipBubble"]
    assert bubbles, "no tooltip bubble was created"
    bubble = bubbles[-1]
    tip.hide_tooltip()
    host.hide()
    return bubble


def test_a_long_paragraph_wraps_at_the_width_cap(qapp=None):
    bubble = _show(qapp, 1600, LONG_PLAIN)
    cap = scaled_px(_TooltipBubble.MAX_CONTENT_WIDTH_PX) + 2 * bubble.SHADOW_RADIUS
    assert bubble.width() <= cap, f"bubble {bubble.width()}px wide past the {cap}px cap - no wrap"
    long_height = bubble.height()

    short = _show(qapp, 1600, "hello")
    # The bubble is a reused singleton: compare the recorded heights, not the live widget.
    assert long_height > short.height(), "the long text did not wrap onto more lines"


def test_a_long_html_document_wraps_at_the_width_cap(qapp=None):
    bubble = _show(qapp, 1600, LONG_HTML)
    cap = scaled_px(_TooltipBubble.MAX_CONTENT_WIDTH_PX) + 2 * bubble.SHADOW_RADIUS
    assert bubble.width() <= cap, f"rich-text bubble {bubble.width()}px wide past the {cap}px cap"
    assert bubble.label.wordWrap(), "the bubble label does not wrap rich text"


def test_a_narrow_host_caps_the_bubble_to_its_own_width(qapp=None):
    host_width = 420
    bubble = _show(qapp, host_width, LONG_PLAIN)
    # Host bounds keep an 8px margin on each side (see PathTooltip._show_now).
    assert bubble.width() <= host_width - 16, (
        f"bubble {bubble.width()}px overflows a {host_width}px host")


def test_a_short_tooltip_keeps_its_natural_size(qapp=None):
    bubble = _show(qapp, 1600, "hello")
    cap = scaled_px(_TooltipBubble.MAX_CONTENT_WIDTH_PX)
    assert bubble.width() < cap // 2, "a short tooltip was stretched to the cap"
    assert bubble.label.height() < 40, "a short tooltip gained wrapped lines"


def test_a_short_tooltip_does_not_wrap_on_a_fractional_advance(qapp, monkeypatch):
    from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics, QFontMetricsF
    from PySide6.QtWidgets import QWidget

    from sli_ui_toolkit.ui.widgets.atomic import tooltips as tooltips_module

    font = QFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
    text = "Queue menu"
    for px in range(10, 31):
        font.setPixelSize(px)
        if QFontMetrics(font).horizontalAdvance(text) < (
            QFontMetricsF(font).horizontalAdvance(text) - 1e-6
        ):
            break
    else:
        import pytest

        pytest.skip("host fixed font has no fractional advance in the scanned sizes")

    monkeypatch.setattr(tooltips_module, "ui_font", lambda *a, **k: QFont(font))
    bubble = _show(qapp, 1600, text)
    layout = bubble.label.canvas()._document_layout
    lines = [frag.layout.lineCount() for frag in layout.text_fragments]
    assert lines == [1], (
        f"{text!r} wrapped at {font.pixelSize()}px although the bubble was sized "
        f"for the whole line: {lines}"
    )


def test_a_short_tooltip_stays_one_line_at_a_scaled_ui(qapp):
    from sli_ui_toolkit.ui.managers import UiScale

    scale = UiScale.get_instance()
    before = scale.factor()
    try:
        scale.set_factor(1.5)
        bubble = _show(qapp, 1600, "Queue menu")
        layout = bubble.label.canvas()._document_layout
        lines = [frag.layout.lineCount() for frag in layout.text_fragments]
        assert lines == [1], f"a scaled short tooltip wrapped: {lines}"
    finally:
        scale.set_factor(before)
