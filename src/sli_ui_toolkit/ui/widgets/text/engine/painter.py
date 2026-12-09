"""Segment painting for one painted text line.

``draw_text_line`` walks a line's ``(start, end, kind)`` spans and paints
each segment once — plain text in the base color, spans in theirs — never
overpainting the base text (bold/colored spans would double-draw on top of
it and look uneven). Advances are measured with the font the segment is
DRAWN with: the bold defclass is wider than the regular metrics, and a
regular advance would start the next segment on top of the bold text.
"""

from __future__ import annotations

from typing import Iterable

from functools import lru_cache

from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter

Span = tuple[int, int, str]

_BOLD_KINDS = frozenset({"defclass"})

# Cache for horizontalAdvance — selection of 2 chars on one line still
# repaints 29 visible lines × 5 segments = 145 advances per frame at 100Hz
# drag → 14k advances/s. Monospace 12px advances are pure function of text+bold.
_advance_cache: dict[tuple[str, bool], int] = {}


def _cached_advance(metrics: QFontMetrics, text: str, bold: bool) -> int:
    if not text:
        return 0
    key = (text, bold)
    cached = _advance_cache.get(key)
    if cached is not None:
        return cached
    val = metrics.horizontalAdvance(text)
    # Bounded — 8k entries ~ few KB, enough for visible vocabulary
    if len(_advance_cache) < 8192:
        _advance_cache[key] = val
    return val


def _iter_painted_segments(
    line: str,
    spans: Iterable[Span],
    colors: dict[str, QColor],
    bold_kinds: frozenset[str] = _BOLD_KINDS,
):
    """Yield ``(start, end, bold, color)`` for each substring drawn as one
    ``drawText`` call. Painting and geometry share this walk so a caret or
    selection edge can never be measured with a different segmentation than
    the glyphs it is supposed to sit next to: shaping is a property of the
    substring, so ``advance("def ")`` is not ``advance("def") + advance(" ")``.
    """
    pos = 0
    for start, end, kind in spans:
        if start > pos:
            if line[pos:start]:
                yield (pos, start, False, None)
        color = colors.get(kind)
        if color is None:
            # Preserve the legacy walk: an uncolored span leaves ``pos`` where
            # it was, so the following gap repaints it. Every span kind used
            # by the code view is colored, but geometry must agree regardless.
            continue
        is_bold = kind in bold_kinds
        seg_text = line[start:end]
        if not seg_text:
            pos = end
            continue
        yield (start, end, is_bold, color)
        pos = end
    if pos < len(line) and line[pos:]:
        yield (pos, len(line), False, None)


def _bold_metrics_for(font: QFont, span_list: list[Span], bold_kinds: frozenset[str]):
    """Pre-created bold font/metrics for a line, or ``(None, None)`` when no
    segment is bold. One allocation per line instead of one per segment.
    """
    if not any(k in bold_kinds for _, _, k in span_list):
        return None, None
    bold_font = QFont(font)
    bold_font.setBold(True)
    return bold_font, QFontMetrics(bold_font)


def draw_text_line(
    painter: QPainter,
    x: int,
    y: int,
    line: str,
    spans: Iterable[Span],
    base_color: QColor,
    colors: dict[str, QColor],
    font: QFont,
    *,
    bold_kinds: frozenset[str] = _BOLD_KINDS,
) -> int:
    """Paint one line segment-by-segment; returns the final x position.

    Batching: ``setFont``/``setPen`` are called only when the font or color
    actually changes (was 78 calls per 25-line frame → now ~2-3).
    """
    regular_metrics = QFontMetrics(font)
    span_list = list(spans)
    bold_font, bold_metrics = _bold_metrics_for(font, span_list, bold_kinds)
    # batch state — seed from painter's current font/pen to allow cross-line batching
    try:
        cur_font = painter.font()
    except Exception:
        cur_font = None  # type: ignore[assignment]
    try:
        cur_pen = painter.pen().color()
        if not isinstance(cur_pen, QColor) or not cur_pen.isValid():
            cur_pen = None  # type: ignore[assignment]
    except Exception:
        cur_pen = None  # type: ignore[assignment]

    def _ensure_font(f: QFont) -> None:
        nonlocal cur_font
        if cur_font is not f:
            if cur_font is None or cur_font != f:
                painter.setFont(f)
                cur_font = f

    def _ensure_pen(c: QColor) -> None:
        nonlocal cur_pen
        if cur_pen is None or cur_pen.rgba() != c.rgba():
            painter.setPen(c)
            cur_pen = c

    for start, end, is_bold, color in _iter_painted_segments(
        line, span_list, colors, bold_kinds
    ):
        seg_text = line[start:end]
        seg_font = bold_font if is_bold else font
        seg_metrics = bold_metrics if is_bold else regular_metrics
        _ensure_font(seg_font)  # type: ignore[arg-type]
        _ensure_pen(color if color is not None else base_color)
        painter.drawText(x, y, seg_text)
        x += _cached_advance(seg_metrics, seg_text, bool(is_bold))  # type: ignore[arg-type]
    return x


def offset_to_x(
    line: str,
    offset: int,
    spans: Iterable[Span],
    colors: dict[str, QColor],
    font: QFont,
    *,
    bold_kinds: frozenset[str] = _BOLD_KINDS,
) -> int:
    """x of text *offset* from the line's left edge, measured exactly the way
    :func:`draw_text_line` paints that line.

    The caret and selection used to take one ``horizontalAdvance(line[:col])``
    with the regular font: a bold ``defclass`` segment advanced wider, and
    even plain text drifted because Qt shapes a whole substring differently
    from the concatenation of per-segment advances (measured 2026-12-09:
    105 px caret against 106 px painted end of ``class Renderer(Base):``).
    Walking the same painted segments with their own fonts keeps both ends of
    the line in the same coordinate space without moving painting onto
    QTextLayout — the per-segment advance is what makes 100 Hz drag cheap.
    """
    if offset <= 0 or not line:
        return 0
    offset = min(offset, len(line))
    regular_metrics = QFontMetrics(font)
    span_list = list(spans)
    _, bold_metrics = _bold_metrics_for(font, span_list, bold_kinds)
    x = 0
    for start, end, is_bold, _color in _iter_painted_segments(
        line, span_list, colors, bold_kinds
    ):
        if start >= offset:
            break
        part_end = min(end, offset)
        if part_end <= start:
            continue
        metrics = bold_metrics if is_bold else regular_metrics
        x += _cached_advance(metrics, line[start:part_end], is_bold)  # type: ignore[arg-type]
    return x


def _draw_segment(
    painter: QPainter,
    x: int,
    y: int,
    text: str,
    color,
    font: QFont,
    metrics: QFontMetrics | None = None,
    *,
    bold: bool = False,
) -> int:
    if not text:
        return x
    # Legacy signature compatibility: _draw_segment was previously called with
    # bold= kwarg and no metrics. Keep it working for external callers.
    # Batched path above inlines the draw; this stays for external callers
    # but also batches (no extra overhead if called standalone).
    if metrics is None:
        if bold:
            bf = QFont(font)
            bf.setBold(True)
            painter.setFont(bf)
            metrics = QFontMetrics(bf)
        else:
            painter.setFont(font)
            metrics = QFontMetrics(font)
    else:
        painter.setFont(font)
    is_bold = font.bold() if hasattr(font, "bold") else bold
    painter.setPen(color)
    painter.drawText(x, y, text)
    return x + _cached_advance(metrics, text, is_bold)
