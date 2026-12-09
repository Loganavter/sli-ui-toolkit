"""One unwrapped line of text, shaped once for geometry questions.

``QTextLayout`` with NoWrap and a single line is the shape the painter's own
``drawText(text)`` call produces — glyph positions and kerning included. Two
surfaces need that one line and must agree on it: the code canvas
(``engine/events.py``, point → column) and the toolkit's painted line edit
(``atomic/custom_line_edit.py``, click → column, caret → x, line width and
horizontal scroll). Answering either with per-glyph ``QFontMetrics`` sums
drifts from what is painted, so the line is shaped here, once per
(text, font) pair.

The cache is bounded FIFO (oldest dropped) and OWNS the layout: a
``QTextLine`` is only a view into its layout's C++ store, so dropping the
layout would leave the returned line dangling.
"""

from __future__ import annotations

from typing import cast

from PySide6.QtGui import QFont, QTextLayout, QTextLine, QTextOption

#: NoWrap needs a width the line can never exceed; a cap for graceful
#: degradation, not a wrap point.
_SINGLE_LINE_WIDTH = 10_000_000
_SINGLE_LINE_CACHE_MAX = 512
_cache: dict[tuple[str, str], QTextLayout] = {}


def single_line(text: str, font: QFont) -> QTextLine | None:
    """The ``QTextLine`` the painter's ``drawText`` shapes for *text*.

    Same font, one unwrapped line — i.e. the glyph positions the painter
    actually draws. ``None`` when the layout produced no valid line.
    """
    key = (text, font.key())
    layout = _cache.get(key)
    if layout is None:
        layout = QTextLayout(text, font)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.NoWrap)
        layout.setTextOption(option)
        layout.beginLayout()
        line = layout.createLine()
        if line.isValid():
            line.setLineWidth(_SINGLE_LINE_WIDTH)
        layout.endLayout()
        if len(_cache) >= _SINGLE_LINE_CACHE_MAX:
            _cache.pop(next(iter(_cache)))
        _cache[key] = layout
    if layout.lineCount() <= 0:
        return None
    line = layout.lineAt(0)
    return line if line.isValid() else None


def index_at(line: QTextLine, x: float) -> int:
    """Caret position (between characters) nearest to line-local *x*."""
    result = line.xToCursor(float(x))
    if isinstance(result, tuple):  # some PySide6 builds return (pos, edge)
        result = result[0]
    return max(0, min(int(cast(float, result)), int(line.textLength())))


def x_at(line: QTextLine, index: int) -> float:
    """x of the caret at *index*, in the line's own coordinates.

    Bidi returns ``(left, right)``; the caret is the left edge, the same
    choice ``layout/caret.py`` makes for the document body.
    """
    result = line.cursorToX(max(0, min(int(index), int(line.textLength()))))
    if isinstance(result, tuple):
        result = result[0]
    return float(cast(float, result))


def text_width(line: QTextLine) -> float:
    """Painted width of *line* up to its last glyph (no trailing block gap)."""
    return float(line.naturalTextWidth())
