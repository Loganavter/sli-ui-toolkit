"""TextCanvas — the painted text surface that IS the editor.

The same painted widget switches between read and edit modes, so both look
identical by construction. Edit mode adds a caret, selection, and
keyboard/mouse input; the host scroll area (``TextScrollArea``) scrolls it
and draws the rounded frame around the visible area.

The class keeps only construction, state, document-mode delegation glue, and
Qt-required method names it doesn't delegate; the concerns live in sibling
mixin modules (same pattern as ``base_flyout``/``buttons``):

- ``editing.py``      — ``_CanvasEditingApi``  buffer/cursor/undo/selection mutation
- ``events.py``        — ``_CanvasEventsApi``   mouse/keyboard/IME event handling
- ``canvas_paint.py``  — ``_CanvasPaintApi``     paintEvent + gutter/fold/line rendering
"""

from __future__ import annotations

import hashlib
import weakref
import warnings
from typing import Any

from PySide6.QtCore import QEvent, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QKeySequence, QGuiApplication
from PySide6.QtWidgets import QSizePolicy, QWidget

import logging
import os
import time
import traceback

from sli_ui_toolkit.core.debug_flags import any_flag
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import UiFont
from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_FONT, AXIS_SCALE, UiMetrics
from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import WidgetTokenTheme
from . import constants
from .document import build_text_index, layout_document, parse_markdown_blocks
from .markdown_copy import _normalize as _normalize_markdown, markdown_for_range
from .selection import DocumentSelection, TextSelection
from sli_ui_toolkit.ui.widgets.text.engine.layout.hit_test import (
    hit_test_link,
    hit_test_pixmap,
    nearest_text_offset,
)
from .canvas_paint import _CanvasPaintApi
from .cursor import CursorTarget, HoverCursor, document_cursor_target
from .editing import Position, _CanvasEditingApi
from .events import _CanvasEventsApi
from .html_blocks import parse_html_blocks

_canvas_logger = logging.getLogger(__name__)

# Canonical toolkit var for TextCanvas repaint/scroll/height traces.
# ``IMGSLI_TRACE`` is the legacy host alias read at these same sites, kept
# so one env var enables both sides of the same trace. Call-time check,
# ``[textview]`` prefix on every line, off by default even under host
# ``--debug``. Never mutates logger levels at import time.
_TEXTVIEW_DEBUG_VARS = ("SLI_TEXTVIEW_DEBUG", "IMGSLI_TRACE")


def _textview_debug_enabled() -> bool:
    """True when TextCanvas tracing was opted in via env."""
    return any_flag(*_TEXTVIEW_DEBUG_VARS)


def _textview_debug(message: str, *args) -> None:
    """Env-gated TextCanvas trace line (already carries its ``[textview]`` prefix)."""
    if _textview_debug_enabled():
        _canvas_logger.debug(message, *args)


def _trace_click(line: str) -> None:
    """Click trace to a file next to the app.

    Hosts do not route the toolkit logger into their log file (RVE's own
    log is a separate ``log()``), so a logger warning here simply vanishes;
    the file next to the fault-stack dumps is where a reader actually
    looks. Gated by the same env as the paint trace.
    """
    try:
        with open(os.path.join(os.getcwd(), "text-trace.log"), "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


_update_counter = 0
_last_update_ts = 0.0
_SELECTION_EVENTS = frozenset(
    {
        QEvent.Type.MouseButtonPress,
        QEvent.Type.MouseButtonDblClick,
        QEvent.Type.MouseMove,
        QEvent.Type.MouseButtonRelease,
        QEvent.Type.KeyPress,
    }
)

__all__ = ["TextCanvasCore", "Position"]


def connect_weak_slot(
    signal: Any,
    widget: QWidget,
    method_name: str,
    *,
    axes: frozenset[str] | None = None,
) -> None:
    """Subscribe *widget*'s ``method_name`` to a long-lived signal by weakref.

    A bound method connected to a process-wide signal pins the receiver's
    Python wrapper, which in turn keeps its C++ QObject alive; the resulting
    cycle accumulates one live widget per construction until a later GC
    collects a dead wrapper and aborts (measured on Windows / PySide6 6.12.1,
    2026-12-26: +580 live Qt wrappers per 20 rich ``Text`` constructions).
    """
    widget_ref = weakref.ref(widget)

    def _slot(*args: Any) -> None:
        if axes is not None and (not args or not (axes & args[0])):
            return
        target = widget_ref()
        if target is not None:
            getattr(target, method_name)(*args)

    connection = signal.connect(_slot)

    def _disconnect() -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            try:
                signal.disconnect(connection)
            except (RuntimeError, TypeError):
                pass

    widget.destroyed.connect(_disconnect)


class TextCanvasCore(_CanvasPaintApi, _CanvasEventsApi, _CanvasEditingApi, QWidget):
    """Painted monospace text surface with a line-based editing model."""

    changed = Signal()
    #: document mode: a link was clicked (href)
    linkActivated = Signal(str)
    #: document mode: an image was clicked (source asset path)
    imageActivated = Signal(str)
    #: selection (either mode) changed value; not emitted for no-op gestures
    selectionChanged = Signal()
    #: content height (minimum) changed — hosts in a scroll area re-layout
    contentHeightChanged = Signal()

    def __init__(self, text: str):
        super().__init__()
        self._lines = text.split("\n") if text else [""]
        self._editing = False
        self._cursor: Position = (0, 0)
        # The caret paints only while placed: a press anywhere in the canvas
        # anchors at the nearest painted boundary and places the caret; the
        # selection-clearing legacy path is gone (owner report 2026-12-29).
        self._caret_placed = True
        # Caret blink (CustomLineEdit parity): toggled on a timer while
        # focused + editing; the paint gate additionally requires it.
        self._caret_on = True
        self._caret_blink = QTimer(self)
        self._caret_blink.setInterval(500)
        try:
            self._caret_blink.timeout.connect(self._toggle_caret_blink)
        except Exception:
            pass
        self._hover_cursor = HoverCursor()
        self._selection = TextSelection()
        self._undo: list[tuple[str, Position]] = []
        self._chain_selecting: str | None = None
        self._press_point = None
        self._drag_extending = False
        self._line_number_start: int | None = None
        self._line_number_map: dict[int, str] | None = None
        self._fold_lines: set[int] | None = None
        #: display line of the last edit (``_after_edit``) — lets hosts
        #: track dirty state incrementally instead of re-splitting the
        #: whole buffer per keystroke
        self._last_edit_line = 0
        #: cached ``_gutter_width`` — the width depends only on the map /
        #: start / fold set / metrics, and recomputing it by walking the
        #: whole line-number map is O(N) per call (paint calls ``_text_x()``
        #: twice per visible line, so a 5000-line map cost ~20 ms per frame)
        self._gutter_cache: int | None = None
        self._font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self._font.setPixelSize(constants.FONT_PIXEL_SIZE)
        self._metrics = QFontMetrics(self._font)
        self._line_height = self._metrics.lineSpacing()
        self._char_width = self._metrics.horizontalAdvance("0") or self._metrics.averageCharWidth() or 1
        # theme cache generation for canvas_paint invalidation
        self._theme_generation = 0
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self._document_blocks: Any = None
        self._document_index: Any = None
        self._document_source: str = ""
        self._source_index: Any = None
        self._source_index_key: tuple[int, str] | None = None
        self._document_layout: Any = None
        self._document_layout_key: tuple[Any, ...] | None = None
        self._document_generation = 0
        self._layout_theme_generation = 0
        #: Fragment tops of the current document layout, for the paint-time
        #: visible slice (bisect, no full walk - see `_paint_document`).
        self._document_tops: list[float] = []
        self._document_asset_resolver: Any = None
        #: Document-mode content inset (left, top, right, bottom); the page pad
        #: until a host states its own (`set_doc_inset`). HTML and markdown both
        #: land here as blocks - there is one document path now.
        self._doc_inset: tuple[int, int, int, int] = (constants.PAD, constants.PAD,
                                                      constants.PAD, constants.PAD)
        self._doc_selection = DocumentSelection()
        self._body_pixel_size: int | None = None
        self._body_family: str | None = None
        self._body_bold: bool = False
        self._text_color: QColor | None = None
        self._token_widget_ref: weakref.ref[QWidget] | None = None
        self._last_selection_key: tuple[Any, Any] = (None, None)
        self._sync_height()
        try:
            connect_weak_slot(
                ThemeManager.get_instance().theme_changed, self, "_on_theme_changed"
            )
        except Exception:
            pass
        try:
            # The cached font metrics are re-derived from the canvas font.
            connect_weak_slot(
                UiMetrics.get_instance().changed,
                self,
                "_on_scale_changed",
                axes=frozenset({AXIS_FONT, AXIS_SCALE}),
            )
        except Exception:
            pass

    @property
    def _token_widget(self) -> QWidget | None:
        return None if self._token_widget_ref is None else self._token_widget_ref()

    @_token_widget.setter
    def _token_widget(self, widget: QWidget | None) -> None:
        self._token_widget_ref = None if widget is None else weakref.ref(widget)

    def set_token_widget(self, widget: QWidget | None) -> None:
        """Resolve painted tokens through *widget*'s per-instance overrides."""
        self._token_widget = widget
        self._layout_theme_generation += 1
        self.update()

    def _token_theme(self):
        if self._token_widget is not None:
            return WidgetTokenTheme(self._token_widget)
        return ThemeManager.get_instance()

    def _on_theme_changed(self, *_args) -> None:
        self._layout_theme_generation += 1
        try:
            import sli_ui_toolkit.ui.widgets.text.engine.canvas_paint as _cp

            _cp._cached_foreground = None
            _cp._cached_span_colors = None
            _cp._cached_selection_color = None
        except Exception:
            pass
        if self._document_blocks is not None:
            self._relayout_document()
        else:
            self.update()

    def _on_scale_changed(self, *_args) -> None:
        self._layout_theme_generation += 1
        # Scale may affect font metrics; refresh cached widths
        try:
            self._metrics = QFontMetrics(self._font)
            self._line_height = self._metrics.lineSpacing()
            self._char_width = self._metrics.horizontalAdvance("0") or self._metrics.averageCharWidth() or 1
            self._gutter_cache = None
        except Exception:
            pass
        if self._document_blocks is not None:
            # The singleton connections outlive the widget: a canvas whose
            # C++ side is already deleted (GC'd wrapper, scale test teardown)
            # must not raise from the signal into the emitting test.
            try:
                self._relayout_document()
            except RuntimeError:
                pass
        else:
            self._sync_height()
            self.update()

    # -- state --------------------------------------------------------------

    def text(self) -> str:
        return "\n".join(self._lines)

    def line_count(self) -> int:
        """Number of display lines — O(1) (avoids re-joining the buffer)."""
        return len(self._lines)

    def line_text(self, index: int) -> str:
        """The display line at ``index`` — O(1) for hosts that need to
        re-check a single edited line."""
        if 0 <= index < len(self._lines):
            return self._lines[index]
        return ""

    def last_edit_line(self) -> int:
        """Display line of the most recent edit (``_after_edit``), for
        incremental dirty tracking. 0 before any edit."""
        return self._last_edit_line

    def plain_text(self) -> str:
        """Full plain text of the current content (document or code)."""
        if self._document_index is not None:
            return self._document_index.text
        return self.text()

    def selected_plain_text(self) -> str:
        """Selected plain text in either mode ("" when nothing is selected)."""
        if self._document_index is not None:
            rng = self._doc_selection.copy_range()
            if rng is None:
                return ""
            return self._document_index.slice_plain(rng[0], rng[1])
        return self._selected_text() or ""

    def selected_markdown(self, source_markdown: str) -> str:
        """Document mode: the page-source markdown covering the selection.

        Display parsing keeps no source geometry; the first copy builds the
        source-mapped index once and caches it against the document
        generation and normalized source. A different source argument falls
        back to the plain selected text rather than slicing stale offsets.
        """
        if self._document_index is None:
            return ""
        rng = self._doc_selection.copy_range()
        if rng is None:
            return ""
        index = self._lazy_source_index(source_markdown)
        if index is None:
            return self._document_index.slice_plain(rng[0], rng[1])
        return markdown_for_range(index, source_markdown, rng[0], rng[1])

    def _lazy_source_index(self, source_markdown: str) -> Any | None:
        if self._document_index is None:
            return None
        source = str(source_markdown or "")
        if not source:
            return None
        retained = self._document_source
        if not retained:
            if any(seg.source is not None for seg in self._document_index.segments):
                return self._document_index
            return None
        normalized = _normalize_markdown(source)
        retained_normalized = _normalize_markdown(retained)
        if normalized != retained_normalized:
            return None
        key = (
            self._document_generation,
            hashlib.blake2b(
                retained_normalized.encode("utf-8"), digest_size=16
            ).hexdigest(),
        )
        if self._source_index is not None and self._source_index_key == key:
            return self._source_index
        lazy_index = build_text_index(
            parse_markdown_blocks(retained_normalized, with_sources=True)
        )
        if not self._source_index_matches_display(lazy_index):
            return None
        self._source_index = lazy_index
        self._source_index_key = key
        return lazy_index

    def _source_index_matches_display(self, lazy_index) -> bool:
        display = self._document_index
        if display is None:
            return False
        if (
            lazy_index.text != display.text
            or lazy_index.styles != display.styles
            or lazy_index.roles != display.roles
            or len(lazy_index.segments) != len(display.segments)
        ):
            return False
        for lazy_seg, display_seg in zip(lazy_index.segments, display.segments):
            if (
                lazy_seg.start,
                lazy_seg.end,
                lazy_seg.block_index,
                lazy_seg.list_item_index,
                lazy_seg.heading_level,
                lazy_seg.caption,
            ) != (
                display_seg.start,
                display_seg.end,
                display_seg.block_index,
                display_seg.list_item_index,
                display_seg.heading_level,
                display_seg.caption,
            ):
                return False
        return True

    def copy_selection(self) -> bool:
        """Copy the selection to the clipboard and clear the highlight.

        Same contract as ``Text.copy_selection``: a copy ends the selection
        gesture (document and code modes alike), so no wash lingers.
        """
        text = self.selected_plain_text()
        if not text:
            return False
        QGuiApplication.clipboard().setText(text)
        self.reset_selection()
        return True

    def select_all_text(self) -> None:
        """Select the whole content in either mode."""
        if self._document_index is not None:
            self._doc_selection.select_all(len(self._document_index.text))
        else:
            self.select_all()
        self._notify_selection()
        self.update()

    def reset_selection(self) -> None:
        """Drop the selection in either mode (document or code)."""
        self._doc_selection.reset()
        self._selection.clear()
        self._chain_selecting = None
        self._notify_selection()
        self.update()

    def _selection_key(self) -> tuple[Any, ...]:
        return (self._doc_selection.range(), self._selection.range())

    def _notify_selection(self) -> None:
        """Emit ``selectionChanged`` when the effective selection value moved."""
        key = self._selection_key()
        if key == self._last_selection_key:
            return
        self._last_selection_key = key
        self.selectionChanged.emit()

    def event(self, event) -> bool:  # noqa: N802 - Qt API
        handled = super().event(event)
        if event.type() in _SELECTION_EVENTS:
            self._notify_selection()
        return handled

    def set_text(self, text: str) -> None:
        self._lines = text.split("\n") if text else [""]
        self._cursor = (0, 0)
        self._last_edit_line = 0
        self._selection.clear()
        self._chain_selecting = None
        self._document_blocks = None
        self._document_index = None
        self._document_source = ""
        self._source_index = None
        self._source_index_key = None
        self._document_layout = None
        self._document_layout_key = None
        self._document_generation += 1
        self._document_asset_resolver = None
        self._doc_selection.reset()
        self._gutter_cache = None
        self._sync_height()
        self._refresh_hover_cursor()
        self._notify_selection()
        self.update()

    def is_document(self) -> bool:
        return self._document_blocks is not None

    def anchor_y(self, anchor: str) -> int | None:
        """Widget-space y of a heading anchor (``None`` when absent).

        Document mode only. The layout stores anchors in content coordinates;
        the canvas paints content at ``constants.PAD``, so the returned value
        is the y a host scroll area should scroll to. Additive accessor —
        existing read/edit behavior is untouched.
        """
        name = (anchor or "").strip()
        if not name or self._document_layout is None:
            return None
        y = self._document_layout.anchors.get(name)
        if y is None:
            return None
        return max(0, int(round(y)) + self._doc_inset[1])

    def set_document(
        self, markdown: str, *, resolve_asset=None
    ) -> None:
        """Switch to read-only document mode (markdown blocks)."""
        source = str(markdown or "")
        self.set_blocks(
            parse_markdown_blocks(source, with_sources=False) if source else (),
            resolve_asset=resolve_asset,
        )
        self._document_source = source

    def set_blocks(self, blocks, *, resolve_asset=None) -> None:
        """Switch to read-only document mode with already-parsed blocks."""
        self._lines = []
        self._cursor = (0, 0)
        self._last_edit_line = 0
        self._selection.clear()
        self._chain_selecting = None
        self._editing = False
        self._gutter_cache = None
        self._caret_blink.stop()
        self._document_blocks = tuple(blocks)
        self._document_index = build_text_index(self._document_blocks)
        self._document_source = ""
        self._source_index = None
        self._source_index_key = None
        self._doc_selection.index = self._document_index
        self._document_asset_resolver = resolve_asset
        self._document_layout = None
        self._document_layout_key = None
        self._document_generation += 1
        self._doc_selection.reset()
        self._relayout_document()
        self._notify_selection()

    def set_asset_resolver(self, resolver) -> None:
        """Document mode: change the asset resolver and re-layout."""
        self._document_asset_resolver = resolver
        if self._document_blocks is not None:
            self._relayout_document()

    # -- HTML content (adapted into the same blocks) ------------------------

    def set_rich_html(self, html: str) -> None:
        """Document mode: host HTML, adapted into this engine's own blocks.

        HTML used to render through a raw ``QTextDocument`` painted without
        any viewport clip, so a long body paid a full-document draw per
        frame while scrolling; the adapter (``html_blocks``) lands the same
        markup in the blocks the markdown path paints - headers, lists,
        tables, code, links - through the one clipped painter. Inline
        colours have no home in the block model and paint as plain runs.
        """
        self.set_blocks(parse_html_blocks(html))

    def set_rich_font(self, font) -> None:
        """Document body font (the face unstyled runs inherit)."""
        face = QFont(font)
        pixel = face.pixelSize()
        if pixel <= 0 and face.pointSizeF() > 0:
            # A point-sized face (ui_font(point_size=...)) reports pixelSize
            # -1: the blocks lay out in pixels, so convert at the screen DPI
            # (the retired QTextDocument surface accepted the point size as
            # it stood and scaled it itself).
            screen = QGuiApplication.primaryScreen()
            dpi = screen.logicalDotsPerInch() if screen is not None else 96.0
            pixel = max(1, round(face.pointSizeF() * dpi / 72.0))
        self._body_pixel_size = pixel if pixel > 0 else None
        self._body_family = face.family() or None
        self._body_bold = bool(face.bold())
        if self._document_blocks is not None:
            self._relayout_document()

    def set_doc_inset(self, inset: tuple[int, int, int, int]) -> None:
        """Content inset (left, top, right, bottom) around the document body.

        The pane owns its padding; until a host states one the page pad
        (``constants.PAD``) applies.
        """
        self._doc_inset = tuple(max(0, int(v)) for v in inset)  # type: ignore[assignment]
        if self._document_blocks is not None:
            self._relayout_document()

    def set_body_style(self, *, pixel_size: int | None, family: str | None) -> None:
        """Document mode: body text design pixel size / family (``None`` keeps the
        document's design size and UI family). The stored size is resolved pixels,
        matching `set_rich_font` and the layout's contract."""
        self._body_pixel_size = scaled_px(pixel_size) if pixel_size else None
        self._body_family = family
        if self._document_blocks is not None:
            self._relayout_document()

    def set_font_style(
        self,
        *,
        family: str | None,
        pixel_size: int | None,
        bold: bool,
        italic: bool,
        underline: bool,
        strike_out: bool,
    ) -> None:
        """Code mode: the painted buffer's font (monospace base by default)."""
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        if family:
            font.setFamily(family)
        font.setPixelSize(pixel_size or constants.FONT_PIXEL_SIZE)
        font.setBold(bold)
        font.setItalic(italic)
        font.setUnderline(underline)
        font.setStrikeOut(strike_out)
        self._font = font
        self._metrics = QFontMetrics(font)
        self._line_height = self._metrics.lineSpacing()
        self._char_width = self._metrics.horizontalAdvance("0") or self._metrics.averageCharWidth() or 1
        self._gutter_cache = None
        self._sync_height()
        self.update()

    def set_text_color(self, color: QColor | None) -> None:
        """Explicit base text color (``None`` keeps the theme foreground)."""
        self._text_color = QColor(color) if color is not None else None
        self.update()

    def scroll_to_text(self, query: str) -> int | None:
        """Document mode: select the first normalized match of ``query`` and
        return its widget-space y (``None`` when absent or empty)."""
        from sli_ui_toolkit.ui.widgets.comboboxes._search import (
            find_normalized,
            normalize_for_search,
        )

        hit = (
            find_normalized(normalize_for_search(query), self._document_index.text)
            if query and self._document_index is not None
            else None
        )
        if hit is None:
            self._doc_selection.reset()
            self._notify_selection()
            self.update()
            return None
        start, end, _norm_pos = hit
        self._doc_selection.set_range(start, end)
        self._notify_selection()
        self.update()
        return self._fragment_top(start)

    def nav_ensure_visible_rect(self):
        """The rect navigation should keep visible when this canvas takes focus.

        The canvas is a full-height widget inside its scroll area, so the
        generic ``ensureWidgetVisible`` could only ever show its top edge -
        every focus landing scrolled the document back to its beginning.
        In document mode the selection offset resolves that rect; in code mode
        it is the visible caret.
        """
        from PySide6.QtCore import QRect

        if self._document_layout is not None:
            from .layout.caret import caret_rect

            caret = self._doc_selection.caret()
            rect = caret_rect(self._document_layout, caret) if caret is not None else None
            if rect is None:
                return None
            left, top, _right, _bottom = self._doc_inset
            return QRect(int(rect.x()) + left, int(rect.y()) + top,
                         max(1, int(rect.width())), max(1, int(rect.height())))
        if self._lines:
            line, _col = self._cursor
            y = constants.PAD + int(line) * max(1, self._line_height)
            return QRect(self._text_x(), y,
                         max(1, self.width() - self._text_x()), max(1, self._line_height))
        return None

    def _fragment_top(self, offset: int) -> int | None:
        if self._document_layout is None:
            return None
        for frag in self._document_layout.text_fragments:
            if frag.global_start <= offset <= frag.global_end:
                return max(0, int(round(frag.rect.top())) + self._doc_inset[1])
        return None

    def _doc_layout_pos(self, point) -> QPointF:
        return QPointF(point) - QPointF(self._doc_inset[0], self._doc_inset[1])

    def _cursor_target_at(self, point: QPointF) -> CursorTarget:
        if self._document_layout is not None:
            return document_cursor_target(
                self._document_layout,
                self._doc_layout_pos(point.toPoint()),
            )
        return (
            CursorTarget.GLYPH
            if self._hit_text(point.toPoint())
            else CursorTarget.EMPTY
        )

    def _refresh_hover_cursor(self) -> None:
        self._hover_cursor.refresh(
            self,
            self._cursor_target_at,
            glyph_ibeam=self._document_layout is not None or self._editing,
        )

    def _doc_drag_offset_at(self, event) -> int | None:
        if self._document_layout is None:
            return None
        return nearest_text_offset(
            self._document_layout, self._doc_layout_pos(event.position().toPoint())
        )

    def _doc_press_offset_at(self, event) -> int | None:
        """The press anchor: nearest painted offset, even from empty space.

        The strict glyph hit-test (``document_cursor_target``) answers the
        cursor promise; a selection gesture starts anywhere, clamping to the
        nearest line boundary so a drag from the margin / past line end
        selects text.
        """
        if self._document_layout is None:
            return None
        return nearest_text_offset(
            self._document_layout, self._doc_layout_pos(event.position().toPoint())
        )

    def _document_mouse_press(self, event) -> None:
        """Press/double-click in document mode: one handler for both, the
        unified chain counter resolves double = word, triple = segment."""
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        self._doc_selection.press(
            self._doc_press_offset_at(event),
            event.position().toPoint(),
            extend=shift,
            caret=self._doc_selection.caret(),
        )
        if _textview_debug_enabled():
            _trace_click(
                f"document press offset={self._doc_selection.press_offset} "
                f"point={event.position().toPoint()}")
        # Remembered for the release: a link activates when press and release
        # land on the same href, however far apart the pointer wandered
        # between them (a real click jitters past the selection drag
        # threshold on Wayland - the release used to read as a drag and the
        # link died silently, reported 2026-12-13 on the home changelog).
        # A Shift+click extends the selection and must never follow a link.
        self._doc_press_shift = shift
        self._doc_press_href = (
            None if shift else (
                hit_test_link(
                    self._document_layout,
                    self._doc_layout_pos(event.position().toPoint()),
                )
                if self._document_layout is not None else None
            )
        )
        self.setFocus()
        self.update()

    def _document_mouse_move(self, event) -> None:
        sel = self._doc_selection
        if (
            event.buttons() & Qt.MouseButton.LeftButton
            and sel.press_offset is not None
            and sel.selection is not None
        ):
            if not sel.dragged:
                if not sel.should_drag(event.position().toPoint()):
                    return
                sel.dragged = True
            offset = self._doc_drag_offset_at(event)
            if offset is not None:
                sel.extend(offset)
                self.update()

    def _document_mouse_release(self, event) -> None:
        sel = self._doc_selection
        if _textview_debug_enabled():
            _trace_click(
                f"document release dragged={sel.dragged} point={event.position().toPoint()} "
                f"press_href={getattr(self, '_doc_press_href', None)} "
                f"caret={self._doc_selection.caret()}")
        if self._document_layout is None:
            sel.end_gesture()
            return
        if getattr(self, "_doc_press_shift", False):
            sel.end_gesture()
            return
        pos = self._doc_layout_pos(event.position().toPoint())
        href = hit_test_link(self._document_layout, pos)
        # Same-link press/release activates even when the pointer wandered
        # past the drag threshold between them (see `_document_mouse_press`):
        # a drag that leaves the link still ends the gesture as a drag.
        press_href = getattr(self, "_doc_press_href", None)
        if href and press_href == href:
            self.linkActivated.emit(href)
            sel.end_gesture()
            return
        if sel.dragged:
            sel.end_gesture()
            return
        if href:
            self.linkActivated.emit(href)
            sel.end_gesture()
            return
        path = hit_test_pixmap(self._document_layout, pos)
        if path:
            self.imageActivated.emit(path)
        sel.end_gesture()

    def _document_key(self, event) -> bool:
        """Handle keys in document mode; True if consumed."""
        if event.matches(QKeySequence.StandardKey.SelectAll):
            if self._document_index is not None:
                self._doc_selection.select_all(len(self._document_index.text))
                self.update()
            return True
        if event.matches(QKeySequence.StandardKey.Copy):
            self.copy_selection()
            return True
        return False

    def _layout_key(self) -> tuple[Any, ...]:
        """Derived inputs of ``layout_document`` for the current live state.

        Computed from live state rather than an invalidation flag so a direct
        ``_relayout_document()`` after a private field change still sees the
        new inputs (and a theme/scale/token write is never missed).
        """
        left, _top, right, _bottom = self._doc_inset
        width = max(1, self.width() - left - right)
        theme = self._token_theme()
        overrides: tuple[tuple[str, tuple[int, int, int, int]], ...] = ()
        token_widget = self._token_widget
        if token_widget is not None and hasattr(token_widget, "token_overrides"):
            overrides = tuple(
                sorted(
                    (key, colour.getRgb())
                    for key, colour in token_widget.token_overrides().items()
                )
            )
        resolver = self._document_asset_resolver
        resolver_key = (
            id(resolver),
            getattr(resolver, "version", None),
            getattr(resolver, "cache_key", None),
        )
        return (
            width,
            self._doc_inset,
            self._document_generation,
            id(self._document_blocks),
            len(self._document_blocks),
            hash(self._document_index.text) if self._document_index is not None else None,
            id(self._document_index),
            self._body_pixel_size,
            self._body_family,
            self._body_bold,
            resolver_key,
            theme.get_current_theme(),
            UiScale.get_instance().factor(),
            UiFont.get_instance().family(),
            self._layout_theme_generation,
            overrides,
        )

    def _relayout_document(self) -> None:
        """(Re)build the document layout when its derived inputs changed."""
        if self._document_blocks is None:
            self._document_layout = None
            self._document_layout_key = None
            return
        key = self._layout_key()
        if self._document_layout is not None and key == self._document_layout_key:
            self.update()
            return
        left, _top, right, _bottom = self._doc_inset
        width = max(1, self.width() - left - right)
        self._document_layout = layout_document(
            self._document_blocks,
            self._document_index,
            width,
            self._token_theme(),  # type: ignore[arg-type]  # WidgetTokenTheme mirrors ThemeManager's token API
            resolve_asset=self._document_asset_resolver,
            body_pixel_size=self._body_pixel_size,
            body_family=self._body_family,
            body_bold=self._body_bold,
        )
        self._document_layout_key = key
        self._document_tops = [frag.rect.top() for frag in self._document_layout.text_fragments]
        self._sync_height()
        self._refresh_hover_cursor()
        self.update()

    def is_editing(self) -> bool:
        return self._editing

    def set_line_number_start(self, start: int | None) -> None:
        """VS Code-style line-number gutter: the number of the first
        visible line (e.g. the class's line in its source file); ``None``
        disables the gutter. Code mode only — document mode never shows it.
        """
        self._line_number_start = start
        self._gutter_cache = None
        self.update()

    def set_line_number_map(self, mapping: dict[int, str] | None) -> None:
        """Explicit gutter text per display line (e.g. real file line
        numbers in a view with collapsed gaps). Lines not in the map fall
        back to ``start + index``. ``None`` clears the override."""
        self._line_number_map = dict(mapping) if mapping else None
        self._gutter_cache = None
        self.update()

    def set_fold_lines(self, lines: set[int] | None) -> None:
        """Display lines that carry a gutter disclosure arrow (collapsed
        code regions, VS Code style — arrow left of the line number). An
        empty set keeps folding enabled (the constant arrow offset stays
        reserved); ``None`` disables it entirely."""
        self._fold_lines = set(lines) if lines is not None else None
        self._gutter_cache = None
        self.update()

    def line_at(self, y: int) -> int:
        """Display line index for a y coordinate in widget space."""
        return max(
            0,
            min(
                len(self._lines) - 1,
                (int(y) - constants.PAD) // max(1, self._line_height),
            ),
        )

    def _gutter_text(self, index: int) -> str:
        if self._line_number_map is not None and index in self._line_number_map:
            return self._line_number_map[index]
        start = self._line_number_start
        return str(start + index) if start is not None else ""

    def _gutter_width(self) -> int:
        """Width of the line-number gutter (0 when disabled).

        Sized from the widest label — with numeric labels (file line
        numbers, gap boundary numbers) the width is identical in every
        collapse state, so the text's left offset never jumps.

        Cached: the width depends only on the map / start / fold set /
        metrics, so walking the whole map again on every call would be
        O(N) per painted line (``_text_x`` runs twice per visible line)."""
        cached = self._gutter_cache
        if cached is not None:
            return cached
        if self._line_number_start is None:
            return 0
        digits = 2
        if self._line_number_map is not None:
            for label in self._line_number_map.values():
                digits = max(digits, len(label))
        else:
            last = self._line_number_start + max(1, len(self._lines)) - 1
            digits = max(digits, len(str(last)))
        width = (
            digits * self._metrics.horizontalAdvance("0")
            + 2 * constants.GUTTER_PAD
            + self._fold_arrow_reserve()
        )
        self._gutter_cache = width
        return width

    def _text_x(self) -> int:
        """Left edge of the code text: page padding + line-number gutter."""
        return constants.PAD + self._gutter_width()

    def set_editing(self, editing: bool) -> None:
        if editing == self._editing:
            return
        self._editing = editing
        if editing:
            self.setFocus()
            self._caret_placed = True
            self._caret_on = True
            if self.hasFocus():
                try:
                    self._caret_blink.start()
                except Exception:
                    pass
            # Register as a real text-input client (native text editors do
            # this by default; custom painted widgets must opt in): the
            # platform input context then treats the widget as an editor
            # — IME hotkeys and keyboard-layout switching keep working
            # while it has focus.
            self.setAttribute(
                Qt.WidgetAttribute.WA_InputMethodEnabled, True
            )
        else:
            self._selection.clear()
            self._chain_selecting = None
            self._drag_extending = False
            try:
                self._caret_blink.stop()
            except Exception:
                pass
            self.setAttribute(
                Qt.WidgetAttribute.WA_InputMethodEnabled, False
            )
        self._refresh_hover_cursor()
        self._notify_selection()
        self.update()

    def focusInEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._caret_on = True
        # Only an editable body paints an insertion caret; a read-only document
        # selects and copies without promising editing (browser/text-viewer rule).
        if getattr(self, "_editing", False):
            try:
                self._caret_blink.start()
            except Exception:
                pass
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event) -> None:  # noqa: N802 - Qt API
        try:
            self._caret_blink.stop()
        except Exception:
            pass
        super().focusOutEvent(event)
        self.update()

    def _toggle_caret_blink(self) -> None:
        """Blink tick: flip the caret phase (painted only when on)."""
        self._caret_on = not self._caret_on
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._hover_cursor.reset(self)
        super().leaveEvent(event)

    def update(self, *args, **kwargs) -> None:  # noqa: N802  # debug probe for repaint storm
        # Call-time env gate, logger only — no file IO on hot path
        if _textview_debug_enabled():
            global _update_counter, _last_update_ts
            _update_counter += 1
            now = time.perf_counter()
            interval = (now - _last_update_ts) * 1000 if _last_update_ts else 0
            _last_update_ts = now
            if _update_counter % 10 == 0 or (interval < 20 and interval != 0):
                stack = "".join(traceback.format_stack()[-7:-3])
                _textview_debug(
                    "[textview] TextCanvas update#%d interval=%.1fms stack:\n%s",
                    _update_counter,
                    interval,
                    stack,
                )
        super().update(*args, **kwargs)

    def repaint(self, *args, **kwargs) -> None:  # noqa: N802
        if _textview_debug_enabled():
            stack = "".join(traceback.format_stack()[-6:-2])
            _textview_debug("[textview] TextCanvas repaint stack:\n%s", stack)
        super().repaint(*args, **kwargs)

    def _sync_height(self) -> None:
        # The content height is a MINIMUM, not a fixed size: the host scroll
        # area stretches the canvas to its viewport (the text view fills the
        # window and only scrolls when the content exceeds it) — a fixed
        # height forced the renderer to expand to the whole document.
        _dbg = _textview_debug_enabled()
        t0 = time.perf_counter() if _dbg else 0
        if self._document_layout is not None:
            _left, top, _right, bottom = self._doc_inset
            h = int(self._document_layout.height) + top + bottom
            self.setMinimumHeight(h)
        else:
            lines = max(1, len(self._lines))
            h = self._line_height * lines + 2 * constants.PAD
            self.setMinimumHeight(h)
            if _dbg and lines > 1000:
                _textview_debug(
                    "[textview] TextCanvas _sync_height N=%d h=%d line_h=%d",
                    lines,
                    h,
                    self._line_height,
                )
        self.updateGeometry()
        self.contentHeightChanged.emit()
        if _dbg and t0:
            dt = (time.perf_counter() - t0) * 1000
            if dt > 5:
                _textview_debug("[textview] TextCanvas _sync_height dt=%.2fms", dt)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._document_blocks is not None:
            self._relayout_document()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._declare_navigation_surface()

    def _declare_navigation_surface(self) -> None:
        import functools
        import weakref

        from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
        from sli_ui_toolkit.ui.managers.navigation_model import NavigationRegion

        edges = {"up": "yield", "down": "yield", "left": "yield", "right": "yield"}
        NavigationManager.get_instance().declare_surface(
            self,
            [
                NavigationRegion(
                    layout="rows",
                    id="text-engine",
                    rows=functools.partial(
                        _weak_canvas_navigation_rows, weakref.ref(self)
                    ),
                    edges=edges,
                )
            ],
            kind="base",
        )


def _weak_canvas_navigation_rows(ref):
    widget = ref()
    if widget is None:
        return []
    from sli_ui_toolkit.ui.managers.navigation_model import NavigationControl

    return [[NavigationControl(widget)]]


    def navigation_page_scroll(self, command: str) -> None:
        """PAGE_SCROLL for a read-only document hosted in a QScrollArea."""
        if self._document_layout is None and getattr(self, "_editing", False):
            return
        from PySide6.QtWidgets import QScrollArea

        widget: QWidget | None = self.parentWidget()
        while widget is not None and not isinstance(widget, QScrollArea):
            widget = widget.parentWidget()
        if widget is None:
            return
        bar = widget.verticalScrollBar()
        if bar is None:
            return
        value = bar.value()
        if command == "page-up":
            bar.setValue(value - bar.pageStep())
        elif command == "page-down":
            bar.setValue(value + bar.pageStep())
        elif command == "home":
            bar.setValue(bar.minimum())
        elif command == "end":
            bar.setValue(bar.maximum())


from sli_ui_toolkit.ui.managers.navigation_model import (  # noqa: E402
    ControlCapability as _ControlCapability,
    declare_control_capabilities as _declare_control_capabilities,
)

_declare_control_capabilities(
    TextCanvasCore,
    capabilities={
        _ControlCapability.CARET,
        _ControlCapability.PAGE_SCROLL,
    },
)
