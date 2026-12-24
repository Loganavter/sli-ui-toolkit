"""Plain-mode geometry: font measurement, line layout, painting and selection rects.

``paint_plain_block`` draws single-line unwrapped text with ``QPainter.drawText``
using the painter's current font and ``AlignVCenter``. Wrap, ``wrap_anywhere``
and ``reserve_lines`` go through the shared ``QTextLayout`` built here; its glyph
placement differs by a pixel from ``drawText``, so the default path is never
switched over.
"""

from __future__ import annotations

from typing import cast

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QFont,
    QFontMetrics,
    QFontMetricsF,
    QPainter,
    QTextLayout,
    QTextLine,
    QTextOption,
)

_LINE_SEPARATOR = "\u2028"
_TEXT_WIDTH_FUDGE = 8


def line_height(font: QFont) -> int:
    """Integer line height of ``font``."""
    return QFontMetrics(font).height()


def line_box(font: QFont) -> tuple[int, int, int]:
    """``(ascent, descent, height)`` of ``font`` from one metrics object."""
    metrics = QFontMetrics(font)
    return metrics.ascent(), metrics.descent(), metrics.height()


def text_advance(font: QFont, text: str) -> int:
    """Horizontal advance of ``text``; 0 for empty text."""
    if not text:
        return 0
    return QFontMetrics(font).horizontalAdvance(text)


def measured_text_width(font: QFont, text: str) -> int:
    """Layout-safe width matching ``ui_font.measure_text_width``; 0 for empty."""
    if not text:
        return 0
    metrics = QFontMetrics(font)
    return (
        max(metrics.horizontalAdvance(text), metrics.boundingRect(text).width())
        + _TEXT_WIDTH_FUDGE
    )


def measured_text_extents(font: QFont, text: str) -> tuple[int, int]:
    """``(measured width, bounding height or line height)``; ``(0, 0)`` if empty."""
    if not text:
        return 0, 0
    metrics = QFontMetrics(font)
    bounds = metrics.boundingRect(text)
    width = max(metrics.horizontalAdvance(text), bounds.width()) + _TEXT_WIDTH_FUDGE
    return width, bounds.height() or metrics.height()


def fractional_line_extents(font: QFont) -> tuple[float, float]:
    """Fractional ``(height, descent)`` of ``font`` from one ``QFontMetricsF``."""
    metrics = QFontMetricsF(font)
    return metrics.height(), metrics.descent()


def horizontal_option(alignment: Qt.AlignmentFlag) -> Qt.AlignmentFlag:
    value = int(alignment)
    if value & int(Qt.AlignmentFlag.AlignRight):
        return Qt.AlignmentFlag.AlignRight
    if value & int(Qt.AlignmentFlag.AlignHCenter):
        return Qt.AlignmentFlag.AlignHCenter
    if value & int(Qt.AlignmentFlag.AlignJustify):
        return Qt.AlignmentFlag.AlignJustify
    return Qt.AlignmentFlag.AlignLeft


def build_layout(
    text: str,
    font: QFont,
    width: int,
    wrap: bool,
    alignment: Qt.AlignmentFlag,
    *,
    wrap_anywhere: bool = False,
) -> QTextLayout:
    """Lay out ``text`` at ``width``; ``wrap_anywhere`` breaks long words too."""
    # Same length as ``text`` so cursor offsets map 1:1 onto the display text.
    layout = QTextLayout(text.replace("\n", _LINE_SEPARATOR), font)
    option = QTextOption(horizontal_option(alignment))
    if not wrap:
        mode = QTextOption.WrapMode.NoWrap
    elif wrap_anywhere:
        mode = QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere
    else:
        mode = QTextOption.WrapMode.WordWrap
    option.setWrapMode(mode)
    layout.setTextOption(option)
    layout.beginLayout()
    line_width = max(1, int(width))
    y = 0.0
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(line_width)
        line.setPosition(QPointF(line.x(), y))
        y += line.height()
    layout.endLayout()
    return layout


def wrapped_line_count(
    font: QFont,
    text: str,
    max_width: int,
    *,
    wrap_anywhere: bool = False,
    reserve_lines: int = 0,
) -> int:
    """Lines ``text`` occupies at ``max_width``, floored at ``reserve_lines``."""
    reserved = max(0, int(reserve_lines))
    if not text:
        return max(1, reserved)
    layout = build_layout(
        text,
        font,
        max(1, int(max_width)),
        True,
        Qt.AlignmentFlag.AlignLeft,
        wrap_anywhere=wrap_anywhere,
    )
    return max(1, layout.lineCount(), reserved)


def block_top(
    rect: QRect, lines: int, font: QFont, reserve_lines: int = 0
) -> float:
    """Y of the first line: at the top when reserved lines exceed actual lines."""
    line_h = QFontMetrics(font).lineSpacing()
    if reserve_lines > lines:
        return float(rect.top())
    return float(rect.top() + max(0, (rect.height() - lines * line_h) // 2))


def paint_plain_block(
    painter: QPainter,
    rect: QRect,
    font: QFont,
    text: str,
    alignment: Qt.AlignmentFlag,
    *,
    wrap: bool = True,
    wrap_anywhere: bool = False,
    reserve_lines: int = 0,
) -> int:
    """Paint a plain block into ``rect``; return the number of lines drawn."""
    if not wrap and not wrap_anywhere and reserve_lines <= 0:
        painter.drawText(
            rect,
            int(horizontal_option(alignment)) | int(Qt.AlignmentFlag.AlignVCenter),
            text,
        )
        return 1
    layout = build_layout(
        text, font, rect.width(), wrap, alignment, wrap_anywhere=wrap_anywhere
    )
    lines = max(1, layout.lineCount())
    top = block_top(rect, lines, font, reserve_lines)
    painter.save()
    painter.setFont(font)
    layout.draw(painter, QPointF(rect.x(), top))
    painter.restore()
    return lines


def hit_test(layout: QTextLayout, local: QPointF) -> int:
    """Cursor position (between characters) under ``local`` (layout space)."""
    count = layout.lineCount()
    if count == 0:
        return 0
    for index in range(count):
        line = layout.lineAt(index)
        if local.y() < line.y() + line.height():
            return int(line.xToCursor(local.x()))
    last = layout.lineAt(count - 1)
    return int(last.textStart() + last.textLength())


def hit_glyph(layout: QTextLayout, local: QPointF) -> bool:
    """True when ``local`` (layout space) lands on a glyph's advance box.

    Strict rule shared with the document/code engines (``_hit_text``): the
    I-beam shows only where characters stand, never across the empty widget.
    """
    count = layout.lineCount()
    if count == 0:
        return False
    for index in range(count):
        line = layout.lineAt(index)
        if local.y() < line.y() + line.height():
            if local.y() < line.y() or line.textLength() == 0:
                return False
            left = line.x()
            return left <= local.x() <= left + line.naturalTextWidth()
    return False


def _cursor_x(line: QTextLine, position: int) -> float:
    # PySide6 returns (x, adjusted_position); the stubs type it as object.
    x, _ = cast(tuple[float, int], line.cursorToX(position))
    return float(x)


def selection_rects(
    layout: QTextLayout, start: int, end: int, origin: QPointF
) -> list[QRectF]:
    rects: list[QRectF] = []
    for index in range(layout.lineCount()):
        line = layout.lineAt(index)
        first = line.textStart()
        last = first + line.textLength()
        lo = max(start, first)
        hi = min(end, last)
        if lo >= hi:
            continue
        x1 = _cursor_x(line, lo)
        x2 = _cursor_x(line, hi)
        rects.append(
            QRectF(
                origin.x() + min(x1, x2),
                origin.y() + line.y(),
                abs(x2 - x1),
                line.height(),
            )
        )
    return rects
