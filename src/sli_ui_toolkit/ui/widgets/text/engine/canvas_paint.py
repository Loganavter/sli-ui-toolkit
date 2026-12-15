"""Rendering pipeline for ``TextCanvas`` — one frame, code and document mode.

``_CanvasPaintApi`` owns ``paintEvent`` and everything it calls: the
document-mode paint path, the code-mode gutter/fold-arrow/line painters.
Mixin preceding ``QWidget`` in ``TextCanvas``'s MRO so its ``paintEvent``
override wins, same trick as ``base_flyout``.
"""

from __future__ import annotations

import bisect
import logging
import time
from dataclasses import replace
from typing import Any, Callable

from sli_ui_toolkit.core.debug_flags import any_flag

from PySide6.QtCore import QRect, QRectF
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter

from sli_ui_toolkit.theme import ThemeManager

from . import constants
from .document import paint_layout
from .editing import Position
from .highlight import python_line_spans, python_span_colors
from .selection import TextSelection
from .painter import _cached_advance, draw_text_line, offset_to_x

_logger = logging.getLogger(__name__)

# Call-time env check per paint (not per line) to avoid 25× getenv per frame.
# Same TextCanvas trace stream as canvas.py (SLI_TEXTVIEW_DEBUG, IMGSLI_TRACE
# legacy alias), permissive any_flag semantics.
_TEXTVIEW_DEBUG_VARS = ("SLI_TEXTVIEW_DEBUG", "IMGSLI_TRACE")


def _debug_enabled() -> bool:
    return any_flag(*_TEXTVIEW_DEBUG_VARS)

_DEBUG_PAINT_EVERY = 1  # log every paint while debugging — zero useful info means throttle hid the storm
_paint_counter = 0
_slow_threshold_ms = 0  # log everything when debug on
_last_paint_ts = 0.0
_burst_start = 0.0
_burst_count = 0
# Theme color cache: avoid try_get_color + QColor alloc per paint at 60 Hz.
# Invalidation is owned by TextCanvas._on_theme_changed (canvas.py), which
# clears these module caches on every theme switch and repaints. The
# dark-mode flip comparison below is only a backstop for a missed signal —
# there is no generation counter (an earlier comment claimed a "generation
# bump" path that never existed; _cached_theme_generation was write-only
# and has been removed).
_cached_foreground: QColor | None = None
_cached_span_colors: dict[str, QColor] | None = None
_cached_selection_color: QColor | None = None
_cached_theme_dark: bool | None = None


class _CanvasPaintApi:
    _FOLD_ARROW = "▸"  # ▸

    # Declared here only so mypy can resolve them across the mixin split —
    # the real assignments live in TextCanvas.__init__ (canvas.py), sibling
    # mixins, or QWidget itself (later in the MRO). Plain annotations only
    # (no `= value`) so nothing is created at import time. QWidget-provided
    # names are ``Any`` (a precise Callable would clash with QWidget's own
    # definition when the mixin precedes it in the MRO).
    _lines: list[str]
    _editing: bool
    _cursor: Position
    _caret_on: bool
    _caret_placed: bool
    _selection: TextSelection
    _line_height: int
    _metrics: QFontMetrics
    _font: QFont
    _text_x: Callable[[], int]
    _gutter_width: Callable[[], int]
    _gutter_text: Callable[[int], str]
    _fold_lines: set[int] | None
    _line_number_start: int | None
    _document_layout: Any
    _doc_selection: Any
    _doc_inset: tuple[int, int, int, int]
    height: Any
    rect: Any
    hasFocus: Any
    palette: Any
    _selection_bounds: Callable[[], tuple[Position, Position] | None]
    _text_color: QColor | None

    def paintEvent(self, event) -> None:  # noqa: N802
        # Debug probe: use WARNING so it shows with default host log level.
        # No file IO on hot path — logger only (prevents 170 ms block).
        dbg = _debug_enabled()
        t0 = time.perf_counter() if dbg else 0
        global _paint_counter
        if self._document_layout is not None:
            self._paint_document(event.rect())
            if dbg:
                dt = (time.perf_counter() - t0) * 1000
                _paint_counter += 1
                from .highlight import python_line_spans as _pls

                info = _pls.cache_info() if hasattr(_pls, "cache_info") else None
                msg = (
                    f"TextCanvas paint doc paint#{_paint_counter} lines={len(self._lines)} "
                    f"h={self.height()} clip={getattr(event, 'rect', lambda: self.rect())()} dt={dt:.2f}ms cache={info}"
                )
                _logger.warning(msg)
            return
        painter = QPainter(self)  # type: ignore[call-overload] # self is the QWidget at runtime via the TextCanvas MRO
        tm = ThemeManager.get_instance()
        # Cached theme colors — cleared by TextCanvas._on_theme_changed;
        # the dark-flip comparison is a backstop, not the primary path.
        global _cached_foreground, _cached_span_colors, _cached_selection_color, _cached_theme_dark
        cur_dark = bool(tm.is_dark())
        # Invalidate if theme dark flipped or cache empty; accent change is covered by span_colors cache key.
        if _cached_foreground is None or _cached_span_colors is None or _cached_theme_dark != cur_dark:
            fg = tm.try_get_color("WindowText")
            if fg is None or not fg.isValid():
                fg = QColor(0, 0, 0)
            _cached_foreground = fg
            _cached_span_colors = python_span_colors(tm)
            sel = tm.try_get_color("accent")
            if sel is None or not sel.isValid():
                sel = QColor("#007acc")
            else:
                sel = QColor(sel)
            sel.setAlpha(70)
            _cached_selection_color = sel
            _cached_theme_dark = cur_dark
        foreground = _cached_foreground
        if self._text_color is not None:
            foreground = self._text_color
        colors = _cached_span_colors  # type: ignore[assignment]
        selection_color = _cached_selection_color  # type: ignore[assignment]
        assert selection_color is not None  # set above when the cache fills
        # Prime painter font/pen for cross-line batching (draw_text_line seeds from current state)
        painter.setFont(self._font)
        painter.setPen(foreground)
        self._paint_gutter(painter, foreground, clip_rect=getattr(event, "rect", lambda: self.rect())())
        # gutter leaves pen on separator; restore for text lines
        painter.setPen(foreground)
        # Clip to the exposed rect — painting every line for a 2k-line file
        # on every scroll tick is O(N) and makes the Code view lag badly.
        # The QScrollArea moves the canvas; only the viewport slice is exposed.
        clip = getattr(event, "rect", lambda: self.rect())() if event is not None else self.rect()
        first = max(0, (clip.y() - constants.PAD) // max(1, self._line_height))
        last = min(
            len(self._lines) - 1,
            (clip.y() + clip.height() - constants.PAD) // max(1, self._line_height) + 1,
        )
        # gutter already paints its own visible slice, but fold arrows are
        # cheap — still draw them (few lines). Lines: only the visible span.
        y0 = constants.PAD + self._metrics.ascent() + first * self._line_height
        y = y0
        for line_index in range(first, last + 1):
            line = self._lines[line_index]
            self._paint_line(
                painter, y, line, line_index, foreground, colors, selection_color
            )
            y += self._line_height
        self._paint_fold_arrows(painter, foreground)
        if dbg:
            dt = (time.perf_counter() - t0) * 1000
            _paint_counter += 1
            from .highlight import python_line_spans as _pls

            info = _pls.cache_info() if hasattr(_pls, "cache_info") else None
            # Detect repaint storm: >10 paints in <200ms with same clip
            global _last_paint_ts, _burst_start, _burst_count
            now = time.perf_counter()
            if now - _burst_start > 0.2:
                _burst_start = now
                _burst_count = 0
            _burst_count += 1
            interval = (now - _last_paint_ts) * 1000 if _last_paint_ts else 0
            _last_paint_ts = now
            msg = (
                f"TextCanvas paint code paint#{_paint_counter} N={len(self._lines)} "
                f"visible=[{first}..{last}] ({max(0, last-first+1)}) h={self.height()} clip={clip} dt={dt:.2f}ms interval={interval:.1f}ms burst={_burst_count} cache={info}"
            )
            _logger.warning(msg)

    def _paint_document(self, exposed) -> None:
        painter = QPainter(self)  # type: ignore[call-overload]
        left, top, _right, _bottom = self._doc_inset
        painter.translate(left, top)
        selection_start = selection_end = None
        rng = self._doc_selection.paint_range()
        if rng is not None:
            selection_start, selection_end = rng
        # The exposed slice, cut by bisect over the layout's fragment tops
        # (rebuilt with the layout in `_relayout_document`): only the
        # fragments the viewport shows reach the painter. The canvas is a
        # full-height widget inside a scroll area, so its own rect would
        # slice nothing - the event's rect is the viewport's part. Tables
        # and pixmaps stay whole (few, and painter-clipped by Qt).
        layout = self._visible_slice(exposed, top)
        paint_layout(
            painter,
            layout,
            selection_start=selection_start,
            selection_end=selection_end,
            theme=ThemeManager.get_instance(),
        )
        # A read-only document still carries a caret: a click places it, it blinks while the body owns focus, and it is
        # the only feedback a plain click gets (the selection highlight needs a drag).
        selection = getattr(self, "_doc_selection", None)
        offset = selection.caret() if selection is not None else None
        if (
            selection is not None
            and offset is not None
            and selection.paint_range() is None
            and self.hasFocus()
            and bool(getattr(self, "_caret_on", True))
        ):
            from .layout.caret import caret_rect
            from .layout.hit_test import hit_test_link

            rect = caret_rect(self._document_layout, offset)
            # No caret on a link: the pointer there is a hand, the click
            # opens the href - a blinking text cursor inside a link span
            # promises editing that read-only document mode never offers
            # (browser rule; reported 2026-12-13 on the home changelog).
            if rect is not None and hit_test_link(self._document_layout, rect.center()):
                rect = None
            caret_colour = ThemeManager.get_instance().try_get_color("dialog.text")
            if caret_colour is None or not caret_colour.isValid():
                caret_colour = ThemeManager.get_instance().try_get_color("WindowText")
            if (caret_colour is None or not caret_colour.isValid()) and rect is not None:
                # No theme at all (a bare test harness): the widget palette
                # is the ink the retired rich surface painted with.
                from PySide6.QtGui import QPalette

                caret_colour = self.palette().color(QPalette.ColorRole.WindowText)
            if rect is not None and caret_colour is not None and caret_colour.isValid():
                painter.fillRect(rect, caret_colour)

    def _visible_slice(self, exposed, top: int):
        """The laid-out body restricted to the exposed viewport's fragments."""
        layout = self._document_layout
        tops = getattr(self, "_document_tops", None)
        if layout is None or not tops:
            return layout
        clip_top = float(exposed.y() - top)
        clip_bottom = clip_top + float(exposed.height())
        first = max(0, bisect.bisect_right(tops, clip_top) - 1)
        last = min(len(tops), bisect.bisect_left(tops, clip_bottom))
        if first == 0 and last >= len(tops):
            return layout
        return replace(layout, text_fragments=layout.text_fragments[first:last])

    def _fold_arrow_reserve(self) -> int:
        """Constant gutter space for the fold arrow (0 when folding is
        disabled). Reserved for the whole view — the text's left offset
        never moves when rows expand/collapse."""
        if self._fold_lines is None:
            return 0
        return self._metrics.horizontalAdvance(self._FOLD_ARROW) + 4

    def _paint_fold_arrows(self, painter: QPainter, foreground: QColor) -> None:
        """VS Code-style disclosure arrows: in the gutter, left of the line
        number, inside the reserved constant offset."""
        if not self._fold_lines:
            return
        color = QColor(foreground)
        color.setAlpha(150)
        painter.setPen(color)
        painter.setFont(self._font)
        y = constants.PAD + self._metrics.ascent()
        for index in sorted(self._fold_lines):
            if 0 <= index < len(self._lines):
                painter.drawText(
                    constants.GUTTER_PAD,
                    y + index * self._line_height,
                    self._FOLD_ARROW,
                )

    def _paint_gutter(self, painter: QPainter, foreground: QColor, clip_rect=None) -> None:
        """VS Code-style line-number gutter (only when a start is set):
        right-aligned muted numbers + a thin separator on its right edge."""
        if self._line_number_start is None:
            return
        width = self._gutter_width()
        text_color = QColor(foreground)
        text_color.setAlpha(120)
        separator = QColor(foreground)
        separator.setAlpha(50)
        painter.setFont(self._font)
        painter.setPen(text_color)
        clip = clip_rect if clip_rect is not None else self.rect()
        first = max(0, (clip.y() - constants.PAD) // max(1, self._line_height))
        last = min(
            len(self._lines) - 1,
            (clip.y() + clip.height() - constants.PAD) // max(1, self._line_height) + 1,
        )
        y = constants.PAD + self._metrics.ascent() + first * self._line_height
        for index in range(first, last + 1):
            number = self._gutter_text(index)
            num_width = self._metrics.horizontalAdvance(number)
            painter.drawText(width - constants.GUTTER_PAD - num_width, y, number)
            y += self._line_height
        painter.setPen(separator)
        # Separator previously spanned the whole 80k widget — clipped to viewport
        painter.drawLine(width - 1, clip.y(), width - 1, clip.y() + clip.height())

    def _paint_line(
        self,
        painter: QPainter,
        y: int,
        line: str,
        line_index: int,
        base_color: QColor,
        colors,
        selection_color: QColor,
    ) -> None:
        sel_lo, sel_hi = self._selection_range_for_line(line_index, line)
        spans = python_line_spans(line)
        # No per-line getenv — _debug_enabled already checked per paint
        if self._editing and sel_lo < sel_hi:
            # Same measurement as the painted segments: a bold defclass name
            # advances wider than the regular font, and Qt shapes a segment
            # differently from the concatenation of its glyph advances.
            # A plain horizontalAdvance(line[:col]) put the highlight edge
            # 1-4 px inside the glyphs it was meant to cover.
            x0 = self._text_x() + offset_to_x(line, sel_lo, spans, colors, self._font)
            x1 = self._text_x() + offset_to_x(line, sel_hi, spans, colors, self._font)
            painter.fillRect(
                QRect(x0, y - self._metrics.ascent(), x1 - x0, self._line_height),
                selection_color,
            )
        draw_text_line(
            painter,
            self._text_x(),
            y,
            line,
            spans,
            base_color,
            colors,
            self._font,
        )
        # The caret is hidden while a selection is active: during a drag
        # the cursor rides the mouse inside the selected range, and after
        # release the caret would sit at the selection's focus edge — the
        # highlight alone should read as the selection. It is also hidden
        # while blinked off and once an empty-space click drops it (until
        # the next text click / edit / arrow move re-places it).
        if (
            self._editing
            and self.hasFocus()
            and not self._selection.active()
            and getattr(self, "_caret_placed", True)
            and getattr(self, "_caret_on", True)
            and self._cursor[0] == line_index
        ):
            cx = self._text_x() + offset_to_x(
                line, self._cursor[1], spans, colors, self._font
            )
            painter.fillRect(
                QRect(cx, y - self._metrics.ascent(), 2, self._line_height),
                base_color,
            )

    def _selection_range_for_line(self, line_index: int, line: str) -> tuple[int, int]:
        rng = self._selection_bounds()
        if rng is None:
            return (0, 0)
        (lo_line, lo_col), (hi_line, hi_col) = rng
        if lo_line > line_index or hi_line < line_index:
            return (0, 0)
        start = lo_col if lo_line == line_index else 0
        end = hi_col if hi_line == line_index else len(line)
        return (start, end)
