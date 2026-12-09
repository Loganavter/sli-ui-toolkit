"""Code-canvas caret geometry must use the same per-segment advances as painting.

``draw_text_line`` advances a bold ``defclass`` segment with the bold font,
while the caret/selection used one ``horizontalAdvance(line[:col])`` with the
regular font. On a proportional font the two ends of the same line drift by
2-4 px, so the caret stood inside the previous glyph. These tests drive the
real ``_paint_line`` through a recording painter and compare its caret rect
against the x ``draw_text_line`` returns for the same line.
"""

from __future__ import annotations

import pytest
from PySide6.QtGui import QColor, QFont, QFontMetrics

from sli_ui_toolkit.ui.widgets.text.engine.canvas import TextCanvasCore
from sli_ui_toolkit.ui.widgets.text.engine.highlight import python_line_spans
from sli_ui_toolkit.ui.widgets.text.engine.painter import draw_text_line

_TEXT_X = 20
_Y = 40
_BASE = QColor(0, 0, 0)
_COLORS = {
    "comment": QColor(90, 100, 110),
    "string": QColor(40, 120, 50),
    "keyword": QColor(0, 100, 200),
    "builtin": QColor(0, 90, 180),
    "number": QColor(170, 30, 40),
    "decorator": QColor(120, 90, 30),
    "defclass": QColor(110, 60, 190),
}


class _Pen:
    """Minimal QPen stand-in: ``draw_text_line`` only reads ``color()``."""

    def __init__(self, color: QColor) -> None:
        self._color = QColor(color)

    def color(self) -> QColor:
        return self._color


class _RecordingPainter:
    """Duck-typed painter: records the geometry the paint path asks for."""

    def __init__(self, font: QFont) -> None:
        self._font = QFont(font)
        self._pen = _Pen(_BASE)
        self.rects: list = []
        self.draws: list[tuple[int, str]] = []

    def font(self) -> QFont:
        return self._font

    def pen(self) -> _Pen:
        return self._pen

    def setFont(self, font: QFont) -> None:  # noqa: N802 - Qt API name
        self._font = QFont(font)

    def setPen(self, color) -> None:  # noqa: N802 - Qt API name
        self._pen = _Pen(color)

    def drawText(self, x: int, y: int, text: str) -> None:  # noqa: N802 - Qt API name
        self.draws.append((x, text))

    def fillRect(self, rect, color) -> None:  # noqa: N802 - Qt API name
        self.rects.append(rect)


def _canvas(line: str) -> TextCanvasCore:
    canvas = TextCanvasCore(line)
    # A proportional font makes the bold/regular advance difference visible;
    # the paint path itself is font-agnostic.
    font = QFont("DejaVu Sans")
    font.setPixelSize(14)
    canvas._font = font
    canvas._metrics = QFontMetrics(font)
    canvas._line_height = canvas._metrics.lineSpacing()
    canvas._editing = True
    canvas._cursor = (0, len(line))
    canvas._caret_placed = True
    canvas._caret_on = True
    canvas.hasFocus = lambda: True  # type: ignore[method-assign]
    canvas._text_x = lambda: _TEXT_X  # type: ignore[method-assign]
    return canvas


def _painted_end(line: str, font: QFont, up_to: int | None = None) -> int:
    """Where painting stops, optionally at a span boundary of the full line.

    Truncating the line alone would reshape the last segment (``render_frame``
    becomes ``render_fram``), so pass the full line's spans that end at the
    boundary instead.
    """
    spans = python_line_spans(line)
    if up_to is not None:
        spans = tuple(s for s in spans if s[1] <= up_to)
        line = line[:up_to]
    painter = _RecordingPainter(font)
    return draw_text_line(painter, _TEXT_X, _Y, line, spans, _BASE, _COLORS, font)


@pytest.mark.parametrize(
    "line",
    [
        "class Renderer(Base):",  # defclass span is painted bold
        "return value",  # keyword span, regular advance
        "plain text here",  # no spans at all
    ],
)
def test_caret_at_line_end_matches_painted_end(qapp, line: str) -> None:
    """The caret at the end of a line sits exactly where painting stopped."""
    canvas = _canvas(line)
    painted_end = _painted_end(line, canvas._font)

    painter = _RecordingPainter(canvas._font)
    canvas._paint_line(painter, _Y, line, 0, _BASE, _COLORS, QColor(0, 100, 200, 70))

    caret_rects = [r for r in painter.rects if r.width() == 2]
    assert len(caret_rects) == 1
    assert caret_rects[0].x() == painted_end


def test_selection_edges_use_the_same_segment_advances(qapp) -> None:
    """A selection across a bold defclass name ends where the painted text ends."""
    line = "def render_frame(Widget):"
    canvas = _canvas(line)
    canvas._cursor = (0, len(line))
    # 4 = end of "def " gap, 16 = end of "render_frame" (the bold span)
    canvas._selection.set_range((0, 4), (0, 16))

    painter = _RecordingPainter(canvas._font)
    canvas._paint_line(painter, _Y, line, 0, _BASE, _COLORS, QColor(0, 100, 200, 70))

    # Selection highlight is the wide rect; the caret is hidden while selected.
    assert all(r.width() != 2 for r in painter.rects)
    assert len(painter.rects) == 1
    hi_rect = painter.rects[0]
    assert hi_rect.x() == _painted_end(line, canvas._font, up_to=4)
    assert hi_rect.x() + hi_rect.width() == _painted_end(line, canvas._font, up_to=16)
