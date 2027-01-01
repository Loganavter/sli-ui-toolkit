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
from typing import Any, Callable, cast

from sli_ui_toolkit.core.debug_flags import any_flag

from PySide6.QtCore import QEvent, QPointF, QRect, Qt
from PySide6.QtGui import QFont, QFontMetrics, QKeyEvent, QKeySequence
from PySide6.QtWidgets import QWidget

from . import constants
from .cursor import CursorTarget, HoverCursor
from .editing import Position
from .layout.single_line import single_line as _painted_line
from .selection import TextSelection

_logger = logging.getLogger(__name__)

# Same TextCanvas trace stream as canvas.py (SLI_TEXTVIEW_DEBUG, IMGSLI_TRACE
# legacy alias) — call-time check, off by default even under host --debug.
_TEXTVIEW_DEBUG_VARS = ("SLI_TEXTVIEW_DEBUG", "IMGSLI_TRACE")

# The rendered line (one unwrapped QTextLayout per (text, font key), bounded)
# is shared with the painted line edit, which needs the same point → column
# answer; ``layout/single_line.py`` is the one owner of that cache.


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
    _hover_cursor: HoverCursor
    _cursor_target_at: Callable[[QPointF], CursorTarget]
    _document_layout: Any
    update: Any
    setFocus: Any
    _document_mouse_press: Callable[..., None]
    _document_mouse_move: Callable[..., None]
    _document_mouse_release: Callable[..., None]
    _document_key: Callable[..., bool]
    _copy_selection: Callable[[], None]
    select_all: Callable[[], None]
    _paste: Callable[[], None]
    _cut: Callable[[], None]
    _CLAIMED_CARET_KEYS: frozenset[int] = frozenset(
        {
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
            Qt.Key.Key_Home,
            Qt.Key.Key_End,
        }
    )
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
        its advance width — not the full content width: left of the line /
        past line end / outside the lines is empty (Arrow cursor), so the
        I-beam never promises selectable text that is not there. This is a
        cursor/link promise only; a press in empty space still anchors at
        the nearest painted position and can drag a selection.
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
            return False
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
        # A press anywhere starts the gesture: the point maps to the nearest
        # painted boundary, so a drag beginning in the margin / past the line
        # end selects text too. The strict glyph hit-test is only for the
        # I-beam cursor (see _hit_text), not for refusing a selection.
        pos = self._pos_from_point(point)
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._selection.extend_click(pos, caret=self._cursor)
            self._cursor = pos
            self._caret_placed = True
            self._chain_selecting = None
        else:
            count = self._selection.press(pos, point=(point.x(), point.y()))
            self._click_select(pos, count)
        self._press_point = point
        self._drag_extending = False
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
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
        pos = self._pos_from_point(point)
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._selection.extend_click(pos, caret=self._cursor)
            self._cursor = pos
            self._caret_placed = True
            self._chain_selecting = None
        else:
            count = self._selection.press(pos, point=(point.x(), point.y()))
            self._click_select(pos, count)
        self._press_point = point
        self._drag_extending = False
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        # Single debug check per move — logger only, no file IO (hot path)
        dbg = _textview_debug_enabled()
        if dbg and event.buttons() & Qt.MouseButton.LeftButton:
            _logger.warning(
                "drag raw editing=%s anchor=%s buttons=%s pos=%s",
                self._editing,
                self._selection.anchor,
                event.buttons(),
                event.position().toPoint(),
            )
        point = event.position()
        self._hover_cursor.move(
            cast(QWidget, self),
            point,
            self._cursor_target_at(point),
            glyph_ibeam=self._document_layout is not None or self._editing,
        )
        if self._document_layout is not None:
            # Cursor follows the pointer even while dragging a selection: the
            # beam promises glyphs, not the whole pane or the gesture's origin.
            if event.buttons() & Qt.MouseButton.LeftButton:
                self._document_mouse_move(event)
            QWidget.mouseMoveEvent(self, event)  # type: ignore[arg-type]
            return
        if not (event.buttons() & Qt.MouseButton.LeftButton):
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

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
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
            return self._document_layout is not None and any(
                event.matches(seq)
                for seq in (
                    QKeySequence.StandardKey.Copy,
                    QKeySequence.StandardKey.SelectAll,
                )
            )
        if event.key() in self._CLAIMED_CARET_KEYS or event.key() in (
            Qt.Key.Key_Tab,
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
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

    def navigation_caret_command(self, key: int) -> bool:
        """Canonical TEXT_CARET hook: editing-mode buffer caret movement.

        Read-only or document mode yields (no caret movement); the manager's
        TEXT_CARET capability replaces the old ``is_editing`` duck gate.
        """
        if self._document_layout is not None:
            return False
        if not getattr(self, "_editing", False):
            return False
        try:
            from sli_ui_toolkit.ui.managers.navigation_manager import (
                NavigationManager,
            )

            mods = NavigationManager.get_instance().current_key_modifiers()
        except Exception:
            mods = Qt.KeyboardModifier.NoModifier
        event = QKeyEvent(QEvent.Type.KeyPress, int(key), mods)
        key_int = int(key)
        if key_int == int(Qt.Key.Key_Left):
            self._move_cursor(-1, 0, event)
        elif key_int == int(Qt.Key.Key_Right):
            self._move_cursor(1, 0, event)
        elif key_int == int(Qt.Key.Key_Up):
            self._move_cursor(0, -1, event)
        elif key_int == int(Qt.Key.Key_Down):
            self._move_cursor(0, 1, event)
        elif key_int == int(Qt.Key.Key_Home):
            self._move_cursor_to_col(0, event)
        elif key_int == int(Qt.Key.Key_End):
            self._move_cursor_to_col(len(self._lines[self._cursor[0]]), event)
        else:
            return False
        return True

    def keyPressEvent(self, event) -> None:  # noqa: N802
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
        if key == Qt.Key.Key_Backspace:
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
