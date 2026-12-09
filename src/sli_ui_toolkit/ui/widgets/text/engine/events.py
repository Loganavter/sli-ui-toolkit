"""Mouse/keyboard/IME event handling for ``TextCanvas``.

``_CanvasEventsApi`` owns Qt input dispatch: mouse press/move/release,
key press, shortcut-override claiming, and input-method (IME) plumbing.
It is a mixin preceding ``QWidget`` in ``TextCanvas``'s MRO (same trick
``base_flyout`` uses per ``docs/dev/ARCHITECTURE.md``): its
``mousePressEvent``/``keyPressEvent``/``event``/etc. overrides win, while
``super()`` inside them still resolves through to ``QWidget``'s own
methods.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

from sli_ui_toolkit.core.debug_flags import any_flag

from PySide6.QtCore import QEvent, QRect, Qt
from PySide6.QtGui import QFont, QFontMetrics, QKeySequence, QTextLayout, QTextLine, QTextOption
from PySide6.QtWidgets import QWidget

from . import constants
from .editing import Position
from .selection import TextSelection

_logger = logging.getLogger(__name__)

# Same TextCanvas trace stream as canvas.py (SLI_TEXTVIEW_DEBUG, IMGSLI_TRACE
# legacy alias) — call-time check, off by default even under host --debug.
_TEXTVIEW_DEBUG_VARS = ("SLI_TEXTVIEW_DEBUG", "IMGSLI_TRACE")

# Rendered-line geometry cache for hit-testing: (line text, QFont.key()) ->
# QTextLayout. Rebuilding a layout per mouse-move was never needed — a drag
# revisits the same lines — and the painter's per-glyph ``_advance_cache``
# cannot answer this question at all (see ``_pos_from_point``). Bounded;
# oldest entry is dropped when full. The layouts are also what keeps the
# ``QTextLine`` alive: a line is only a view into its layout's C++ store.
_line_layout_cache: dict[tuple[str, str], QTextLayout] = {}
_LINE_LAYOUT_CACHE_MAX = 512
# NoWrap needs a width the line can never exceed; the value is only a cap for
# graceful degradation, not a wrap point.
_LINE_LAYOUT_WIDTH = 10_000_000


def _painted_line(text: str, font: QFont) -> QTextLine | None:
    """The ``QTextLine`` the painter's ``drawText`` shapes for *text*.

    Same font, one unwrapped line — i.e. the glyph positions the canvas
    actually paints. ``None`` when the layout produced no valid line.
    """
    key = (text, font.key())
    layout = _line_layout_cache.get(key)
    if layout is None:
        layout = QTextLayout(text, font)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.NoWrap)
        layout.setTextOption(option)
        layout.beginLayout()
        line = layout.createLine()
        if line.isValid():
            line.setLineWidth(_LINE_LAYOUT_WIDTH)
        layout.endLayout()
        if len(_line_layout_cache) >= _LINE_LAYOUT_CACHE_MAX:
            _line_layout_cache.pop(next(iter(_line_layout_cache)))
        _line_layout_cache[key] = layout
    if layout.lineCount() <= 0:
        return None
    line = layout.lineAt(0)
    return line if line.isValid() else None


def _textview_debug_enabled() -> bool:
    """True when TextCanvas tracing was opted in via env."""
    return any_flag(*_TEXTVIEW_DEBUG_VARS)


class _CanvasEventsApi:
    # Declared here only so mypy can resolve them across the mixin split —
    # the real assignments live in TextCanvas.__init__ (canvas.py), sibling
    # mixins, or QWidget itself (later in the MRO). Plain annotations only
    # (no `= value`) so nothing is created at import time. QWidget-provided
    # names are ``Any`` (a precise Callable would clash with QWidget's own
    # definition when the mixin precedes it in the MRO).
    _lines: list[str]
    _editing: bool
    _cursor: Position
    _caret_placed: bool
    _selection: TextSelection
    _chain_selecting: str | None
    _line_height: int
    _metrics: QFontMetrics
    _font: QFont
    _text_x: Callable[[], int]
    # Owned by ``TextCanvasCore`` (the copy path that also drops the
    # selection) — resolved across the mixin split like the rest.
    copy_selection: Callable[[], bool]
    _press_point: Any
    _drag_extending: bool
    _hover_ibeam: bool | None
    setCursor: Any
    _document_layout: Any
    _rich: Any
    update: Any
    setFocus: Any
    _document_mouse_press: Callable[..., None]
    _document_mouse_move: Callable[..., None]
    _document_mouse_release: Callable[..., None]
    _document_hover_cursor: Callable[..., None]
    _document_key: Callable[..., bool]
    _rich_mouse_press: Callable[..., None]
    _rich_mouse_move: Callable[..., None]
    _rich_key: Callable[..., bool]
    _copy_selection: Callable[[], None]
    select_all: Callable[[], None]
    _paste: Callable[[], None]
    _cut: Callable[[], None]
    _undo_action: Callable[[], None]
    _move_cursor: Callable[..., None]
    _move_cursor_to_col: Callable[..., None]
    _backspace: Callable[[], None]
    _delete: Callable[[], None]
    _insert_newline: Callable[[], None]
    insert_text: Callable[[str], None]

    def _pos_from_point(self, point) -> Position:
        line = max(
            0,
            min(
                len(self._lines) - 1,
                (point.y() - constants.PAD) // max(1, self._line_height),
            ),
        )
        x = point.x() - self._text_x()
        if x <= 0:
            return (line, 0)
        text = self._lines[line]
        if not text:
            return (line, 0)
        # Ask the geometry the canvas PAINTS. The old per-glyph sum of
        # ``horizontalAdvance(ch)`` ignored the kerning/contextual shaping a
        # single ``drawText`` applies to the whole line, so the summed
        # boundaries drifted right along the line (measured on an encoder
        # row at ``ui_font(14)``: 890 px summed vs 866 px painted, 17 of 18
        # boundaries answering one column left). ``QTextLayout`` with the same
        # font shapes exactly what the painter draws, and ``xToCursor`` maps
        # the pointer to the nearest painted boundary. The layout is cached per
        # (text, font key) — see ``_painted_line``.
        geometry = _painted_line(text, self._font)
        if geometry is None:
            return (line, 0)
        col = geometry.xToCursor(float(x))
        if isinstance(col, tuple):  # some PySide6 builds return (pos, edge)
            col = col[0]
        return (line, max(0, min(int(col), len(text))))

    def _hit_text(self, point) -> bool:
        """True when *point* lands on actual glyphs (code mode).

        The text zone is where characters stand — whitespace counts by
        its advance width — not the full content width: past line end /
        outside the lines is empty (clears the caret, Arrow cursor), so
        the I-beam never promises selectable text that is not there.
        """
        lines = self._lines
        if not lines:
            return False
        line_h = max(1, self._line_height)
        line = (point.y() - constants.PAD) // line_h
        if line < 0 or line >= len(lines):
            return False
        text = lines[line]
        if not text:
            return False
        x = point.x() - self._text_x()
        if x < 0:
            return True
        try:
            width = self._metrics.horizontalAdvance(text)
        except Exception:
            return True
        return x <= width

    def _click_select(self, pos: Position, count: int) -> None:
        """Apply a multi-click selection (1 = caret, 2 = word, 3 = line)."""
        self._caret_placed = True
        line = self._lines[pos[0]]
        if count >= 3:
            rng = TextSelection.line_range(pos, line)
            self._chain_selecting = "line"
        elif count == 2:
            rng = TextSelection.word_range(pos, line)
            self._chain_selecting = "word"
        else:
            self._chain_selecting = None
            self._cursor = pos
            self._selection.set_range(pos, pos)
            return
        self._cursor = rng[1]
        self._selection.set_range(rng[0], rng[1])

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._rich is not None:
            # Rich (HTML) body: the same read-only rule as document mode —
            # only the LEFT button starts a selection / places the caret.
            if event.button() != Qt.MouseButton.LeftButton:
                return QWidget.mousePressEvent(self, event)  # type: ignore[arg-type]
            self._rich_mouse_press(event)
            return
        if self._document_layout is not None:
            # Document mode is read-only: only the LEFT button starts a
            # selection gesture. A right-button press opens the host's
            # context menu and must NOT collapse the selection -- the host
            # builds the menu from the live selection right after this press
            # and enables its copy rows from it, so a collapsing press left
            # every copy row disabled (2026-10-21). Same guard as the
            # plain-mode ``Text`` (text.py) and the legacy document core
            # (``engine/document_canvas.py``).
            if event.button() != Qt.MouseButton.LeftButton:
                return QWidget.mousePressEvent(self, event)  # type: ignore[arg-type]
            self._document_mouse_press(event)
            return
        if not self._editing:
            QWidget.mousePressEvent(self, event)  # type: ignore[arg-type]
            return
        self.setFocus()
        point = event.position().toPoint()
        if not self._hit_text(point):
            # Empty space: clear the selection and drop the caret instead
            # of jumping it to the nearest position.
            self._selection.clear()
            self._caret_placed = False
            self._chain_selecting = None
            self._press_point = None
            self._drag_extending = False
            self.update()
            return
        pos = self._pos_from_point(point)
        count = self._selection.press(pos, point=(point.x(), point.y()))
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._cursor = pos
            if self._selection.anchor is None:
                self._selection.anchor = pos
            self._selection.focus = pos
            self._chain_selecting = None
        else:
            self._click_select(pos, count)
        self._press_point = point
        self._drag_extending = False
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if self._rich is not None:
            if event.button() != Qt.MouseButton.LeftButton:
                return QWidget.mouseDoubleClickEvent(self, event)  # type: ignore[arg-type]
            self._rich_mouse_press(event, word=True)
            return
        if self._document_layout is not None:
            if event.button() != Qt.MouseButton.LeftButton:
                return QWidget.mouseDoubleClickEvent(self, event)  # type: ignore[arg-type]
            self._document_mouse_press(event)
            return
        if not self._editing:
            QWidget.mouseDoubleClickEvent(self, event)  # type: ignore[arg-type]
            return        # Qt routes every rapid press to this handler (not
        # mousePressEvent) while within the double-click interval — a fast
        # triple-click arrives here as the 3rd press too. Use the REAL
        # chain count instead of forcing 2, so press 3 selects the line;
        # forcing 2 made a fast triple-click fall back to the word.
        point = event.position().toPoint()
        if not self._hit_text(point):
            self._selection.clear()
            self._caret_placed = False
            self._chain_selecting = None
            self._press_point = None
            self._drag_extending = False
            self.update()
            event.accept()
            return
        pos = self._pos_from_point(point)
        count = self._selection.press(pos, point=(point.x(), point.y()))
        self._click_select(pos, count)
        self._press_point = point
        self._drag_extending = False
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        # Single debug check per move — logger only, no file IO (hot path)
        dbg = _textview_debug_enabled()
        if self._rich is not None:
            if event.buttons() & Qt.MouseButton.LeftButton:
                self._rich_mouse_move(event)
            else:
                self._rich_hover_link(event)
                QWidget.mouseMoveEvent(self, event)  # type: ignore[arg-type]
            return
        if dbg and event.buttons() & Qt.MouseButton.LeftButton:
            _logger.warning(
                "drag raw editing=%s anchor=%s buttons=%s pos=%s",
                self._editing,
                self._selection.anchor,
                event.buttons(),
                event.position().toPoint(),
            )
        if self._document_layout is not None:
            if event.buttons() & Qt.MouseButton.LeftButton:
                self._document_mouse_move(event)
            else:
                # Hover is a move without a button: a link must show the hand and text the beam, or the pane
                # promises nothing about what is clickable (reported 2026-12-08).
                self._document_hover_cursor(event)
            QWidget.mouseMoveEvent(self, event)  # type: ignore[arg-type]
            return
        if not (event.buttons() & Qt.MouseButton.LeftButton):
            # Hover cursor follows the text hit-test (I-beam only where
            # glyphs stand), so empty space never promises selectable text.
            try:
                want_beam = bool(
                    self._editing and self._hit_text(event.position().toPoint())
                )
            except Exception:
                want_beam = False
            try:
                if want_beam != getattr(self, "_hover_ibeam", None):
                    self._hover_ibeam = want_beam
                    self.setCursor(
                        Qt.CursorShape.IBeamCursor
                        if want_beam
                        else Qt.CursorShape.ArrowCursor
                    )
            except Exception:
                pass
            QWidget.mouseMoveEvent(self, event)  # type: ignore[arg-type]
            return
        if (
            self._editing
            and self._selection.anchor is not None
            and event.buttons() & Qt.MouseButton.LeftButton
        ):
            if not self._drag_extending:
                delta = (
                    event.position().toPoint() - self._press_point
                ).manhattanLength()
                if delta < 4:
                    QWidget.mouseMoveEvent(self, event)  # type: ignore[arg-type]
                    return
                self._drag_extending = True
            # No manual 16 ms throttle — Qt coalesces multiple update() into one
            # paint via the event loop (compresses). Manual throttle added
            # 170 ms gaps when the event loop was blocked by theme lookups &
            # file IO. Keep only jitter avoidance.
            pos = self._pos_from_point(event.position().toPoint())
            if dbg:
                _logger.warning("drag hit_test line=%s col=%s", pos[0], pos[1])
            # Avoid redundant update when pos hasn't moved (jitter)
            if pos == getattr(self, "_last_drag_pos", None):
                QWidget.mouseMoveEvent(self, event)  # type: ignore[arg-type]
                return
            self._last_drag_pos = pos
            self._cursor = pos
            if self._chain_selecting == "word":
                rng = TextSelection.word_range(pos, self._lines[pos[0]])
                self._selection.focus = rng[1]
            elif self._chain_selecting == "line":
                self._selection.focus = (pos[0], len(self._lines[pos[0]]))
            else:
                self._selection.focus = pos
            self.update()
        QWidget.mouseMoveEvent(self, event)  # type: ignore[arg-type]

    def _rich_hover_link(self, event) -> None:
        """A link must announce itself: pointing-hand cursor and the href as the tooltip."""
        if self._rich is None:
            return
        href = self._rich.link_at(event.position().toPoint())
        if href:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            if self.toolTip() != href:
                self.setToolTip(href)
        else:
            if self.toolTip():
                self.setToolTip("")
            self.unsetCursor()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._rich is not None:
            if event.button() == Qt.MouseButton.LeftButton and not self._rich.has_selection():
                # A click (not a drag) on an anchor opens it: the surface had no hit-test, so a link in a host's HTML
                # body was inert.
                href = self._rich.link_at(event.position().toPoint())
                if href:
                    self.linkActivated.emit(href)
            QWidget.mouseReleaseEvent(self, event)  # type: ignore[arg-type]
            return
        if self._document_layout is not None:
            # Only a left-button release ends a selection gesture or
            # activates a link/image. A right-button release follows a
            # right-button press, which no longer starts a gesture; letting
            # it through would navigate to the link under the cursor (the
            # legacy document core guarded this the same way).
            if event.button() != Qt.MouseButton.LeftButton:
                return QWidget.mouseReleaseEvent(self, event)  # type: ignore[arg-type]
            self._document_mouse_release(event)
            return
        QWidget.mouseReleaseEvent(self, event)  # type: ignore[arg-type]

    def _claims_shortcut(self, event) -> bool:
        """Whether the canvas consumes the key itself (ShortcutOverride).

        The override must be accepted ONLY for keys the editor handles:
        otherwise the focused canvas would swallow every window-scoped
        shortcut and system hotkey (keyboard layout switching, IME toggles,
        the host's QShortcuts) — a widget that accepts all keys starves
        them."""
        if not getattr(self, "_editing", False):
            # read-only code / document mode: only the selection shortcuts
            return (self._document_layout is not None or self._rich is not None) and any(
                event.matches(seq)
                for seq in (
                    QKeySequence.StandardKey.Copy,
                    QKeySequence.StandardKey.SelectAll,
                )
            )
        if event.key() in (
            Qt.Key.Key_Tab,
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
            Qt.Key.Key_Home,
            Qt.Key.Key_End,
            Qt.Key.Key_Backspace,
            Qt.Key.Key_Delete,
        ):
            return True
        if any(
            event.matches(seq)
            for seq in (
                QKeySequence.StandardKey.Copy,
                QKeySequence.StandardKey.Paste,
                QKeySequence.StandardKey.Cut,
                QKeySequence.StandardKey.Undo,
                QKeySequence.StandardKey.SelectAll,
            )
        ):
            return True
        return self._is_typing_key(event)

    def event(self, event) -> bool:  # noqa: N802
        # Qt's focus traversal eats the Tab key BEFORE keyPressEvent when
        # the window has other focusable widgets — catch it here so Tab
        # indents instead of moving focus. ``getattr`` guards events that
        # arrive before ``__init__`` finishes or during teardown.
        if (
            getattr(self, "_editing", False)
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Tab
            and not (event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        ):
            self.insert_text("    ")
            return True
        if event.type() == QEvent.Type.ShortcutOverride:
            # Claim only the keys the editor handles itself; everything
            # else (window-scoped QShortcuts, system hotkeys like layout
            # switching) keeps working while the canvas has focus.
            if self._claims_shortcut(event):
                event.accept()
            else:
                event.ignore()
            return True
        return QWidget.event(self, event)  # type: ignore[arg-type]

    def _is_typing_key(self, event) -> bool:
        """Whether the key event is plain text input.

        Painted-editor typing gate (``redirectKeyToField`` pattern): only
        unmodified or Shift-modified printable keys count as typing. Keypad
        is irrelevant and ``GroupSwitchModifier`` (X11: the keyboard-layout
        switch key) must be masked out — a layout-switch hotkey press must
        never be eaten as text; it propagates to the host instead."""
        modifiers = event.modifiers() & ~(
            Qt.KeyboardModifier.KeypadModifier
            | Qt.KeyboardModifier.GroupSwitchModifier
        )
        return (
            modifiers
            in (
                Qt.KeyboardModifier.NoModifier,
                Qt.KeyboardModifier.ShiftModifier,
            )
            and event.key() != Qt.Key.Key_Shift
            and bool(event.text())
            and (event.text().isprintable() or event.text() == "\t")
        )

    def inputMethodEvent(self, event) -> None:  # noqa: N802
        """Accept the input context's events so the platform keeps the
        widget as its text-input client (IME/layout machinery), and commit
        strings as text. Preedit-only updates are accepted but not
        rendered — the painted editor has no composition display."""
        if getattr(self, "_editing", False) and event.commitString():
            self.insert_text(event.commitString())
        event.accept()

    def inputMethodQuery(self, query) -> object:  # noqa: N802
        """Feed the input context the geometry/text a native text editor
        exposes (cursor rect, font, surrounding text)."""
        if not getattr(self, "_editing", False):
            return QWidget.inputMethodQuery(self, query)  # type: ignore[arg-type]
        line, col = self._cursor
        if query == Qt.InputMethodQuery.ImCursorRectangle:
            cx = self._text_x() + self._metrics.horizontalAdvance(self._lines[line][:col])
            y = constants.PAD + line * self._line_height
            return QRect(cx, y, 2, self._line_height)
        if query == Qt.InputMethodQuery.ImFont:
            return self._font
        if query == Qt.InputMethodQuery.ImSurroundingText:
            return "\n".join(self._lines)
        if query == Qt.InputMethodQuery.ImCursorPosition:
            return (
                sum((len(line_text) + 1 for line_text in self._lines[:line]), 0) + col
            )
        if query == Qt.InputMethodQuery.ImAnchorPosition:
            anchor = self._selection.anchor
            if anchor is None:
                anchor = self._cursor
            aline, acol = anchor
            return (
                sum((len(line_text) + 1 for line_text in self._lines[:aline]), 0) + acol
            )
        return QWidget.inputMethodQuery(self, query)  # type: ignore[arg-type]

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self._rich is not None:
            if self._rich_key(event):
                return
            QWidget.keyPressEvent(self, event)  # type: ignore[arg-type]
            return
        if self._document_layout is not None:
            if self._document_key(event):
                return
            QWidget.keyPressEvent(self, event)  # type: ignore[arg-type]
            return
        if not getattr(self, "_editing", False):
            QWidget.keyPressEvent(self, event)  # type: ignore[arg-type]
            return
        if event.matches(QKeySequence.StandardKey.Copy):
            # Public path, not ``_copy_selection``: a copy ends the selection
            # gesture. ``_cut`` keeps using the private copy (it replaces the
            # selection right after, so clearing would break it).
            self.copy_selection()
            return
        if event.matches(QKeySequence.StandardKey.SelectAll):
            self.select_all()
            return
        if event.matches(QKeySequence.StandardKey.Paste):
            self._paste()
            return
        if event.matches(QKeySequence.StandardKey.Cut):
            self._cut()
            return
        if event.matches(QKeySequence.StandardKey.Undo):
            self._undo_action()
            return
        key = event.key()
        if key == Qt.Key.Key_Left:
            self._move_cursor(-1, 0, event)
        elif key == Qt.Key.Key_Right:
            self._move_cursor(1, 0, event)
        elif key == Qt.Key.Key_Up:
            self._move_cursor(0, -1, event)
        elif key == Qt.Key.Key_Down:
            self._move_cursor(0, 1, event)
        elif key == Qt.Key.Key_Home:
            self._move_cursor_to_col(0, event)
        elif key == Qt.Key.Key_End:
            self._move_cursor_to_col(len(self._lines[self._cursor[0]]), event)
        elif key == Qt.Key.Key_Backspace:
            self._backspace()
        elif key == Qt.Key.Key_Delete:
            self._delete()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._insert_newline()
        elif key == Qt.Key.Key_Tab:
            self.insert_text("    ")
        elif self._is_typing_key(event):
            self.insert_text(event.text())
        else:
            QWidget.keyPressEvent(self, event)  # type: ignore[arg-type]
