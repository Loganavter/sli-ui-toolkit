"""Painted code-editor editing edges: undo bounds, newline joins, clipboard, caret.

The editing mixin owns a line buffer, a cursor, a normalized selection and the
undo stack. These tests pin the boundary cases the basic typing tests never
reach: multi-step undo and its 100-snapshot cap, cursor/selection restoration,
newline split and merge, deletion at the buffer edges, clipboard operations
with a selection, multi-line replacement and Shift+arrow boundaries. Signals
and the dirty-line marker are checked on both the canvas and the ``Text``
wrapper.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

from sli_ui_toolkit.ui.widgets.text.engine.canvas import TextCanvasCore
from sli_ui_toolkit.ui.widgets.text.text import Text


class _KeyEvent:
    def __init__(self, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
        self._modifiers = modifiers

    def modifiers(self):
        return self._modifiers


def _canvas(text: str = "") -> TextCanvasCore:
    canvas = TextCanvasCore(text)
    canvas.set_editing(True)
    return canvas


def test_undo_multiple_edits_restores_each_prior_state_and_cursor(qapp):
    canvas = _canvas("start")
    canvas._cursor = (0, 5)
    emitted: list[int] = []
    canvas.changed.connect(lambda: emitted.append(1))

    snapshots = [(canvas.text(), canvas._cursor)]
    for typed in (" one", "\nline", " two"):
        canvas.insert_text(typed)
        snapshots.append((canvas.text(), canvas._cursor))

    assert canvas.text() == "start one\nline two"
    assert len(emitted) == 3

    for expected in reversed(snapshots[:-1]):
        canvas._undo_action()
        assert (canvas.text(), canvas._cursor) == expected

    assert canvas._undo == []
    assert len(emitted) == 6
    assert canvas.last_edit_line() == 0

    canvas._undo_action()
    assert (canvas.text(), canvas._cursor) == snapshots[0]
    assert len(emitted) == 6


def test_undo_stack_limit_keeps_the_newest_100_snapshots(qapp):
    canvas = _canvas()
    for _ in range(105):
        canvas.insert_text("x")

    assert canvas.text() == "x" * 105
    assert len(canvas._undo) == 100

    for _ in range(100):
        canvas._undo_action()

    assert canvas.text() == "x" * 5
    assert canvas._cursor == (0, 5)
    assert canvas._undo == []

    canvas._undo_action()
    assert canvas.text() == "x" * 5


def test_undo_restores_cursor_and_clears_selection(qapp):
    canvas = _canvas("abc")
    canvas._cursor = (0, 1)
    canvas.insert_text("X")
    assert canvas.text() == "aXbc"
    assert canvas._cursor == (0, 2)

    canvas.select_all()
    assert canvas._selection.active()

    canvas._undo_action()
    assert canvas.text() == "abc"
    assert canvas._cursor == (0, 1)
    assert canvas._selection.anchor is None
    assert canvas._selection.focus is None
    assert canvas._selection.range() is None
    assert canvas._chain_selecting is None


def test_newline_split_and_backspace_merge_across_lines(qapp):
    canvas = _canvas("alpha beta")
    canvas._cursor = (0, 5)
    emitted: list[int] = []
    canvas.changed.connect(lambda: emitted.append(1))

    canvas._insert_newline()
    assert canvas._lines == ["alpha", " beta"]
    assert canvas.text() == "alpha\n beta"
    assert canvas._cursor == (1, 0)
    assert canvas.last_edit_line() == 1

    canvas._backspace()
    assert canvas._lines == ["alpha beta"]
    assert canvas.text() == "alpha beta"
    assert canvas._cursor == (0, 5)
    assert canvas.last_edit_line() == 0
    assert emitted == [1, 1]


def test_newline_with_active_selection_replaces_the_selection(qapp):
    canvas = _canvas("one two\nthree")
    canvas._cursor = (1, 5)
    canvas._selection.set_range((0, 4), (1, 5))
    emitted: list[int] = []
    canvas.changed.connect(lambda: emitted.append(1))

    canvas._insert_newline()

    assert canvas.text() == "one \n"
    assert canvas._cursor == (1, 0)
    assert canvas._selection.range() is None
    assert canvas.last_edit_line() == 1
    assert emitted == [1]
    assert canvas._undo == [("one two\nthree", (1, 5))]

    canvas._undo_action()
    assert canvas.text() == "one two\nthree"
    assert canvas._cursor == (1, 5)


def test_delete_last_char_and_last_line_boundaries(qapp):
    canvas = _canvas("ab\ncd")
    emitted: list[int] = []
    canvas.changed.connect(lambda: emitted.append(1))

    canvas._cursor = (1, 2)
    canvas._delete()
    assert canvas.text() == "ab\ncd"
    assert canvas._undo == []
    assert emitted == []

    canvas._cursor = (0, 1)
    canvas._delete()
    assert canvas.text() == "a\ncd"
    assert canvas._cursor == (0, 1)
    assert canvas.last_edit_line() == 0
    assert emitted == [1]

    canvas._cursor = (0, 1)
    canvas._delete()
    assert canvas.text() == "acd"
    assert canvas._cursor == (0, 1)
    assert emitted == [1, 1]

    single = _canvas("x")
    single._cursor = (0, 1)
    single._delete()
    assert single.text() == "x"
    assert single._undo == []

    single._cursor = (0, 0)
    single._delete()
    assert single.text() == ""
    assert single._lines == [""]
    assert single._cursor == (0, 0)


def test_backspace_at_buffer_start_is_a_noop_and_joins_lines(qapp):
    canvas = _canvas("\n")
    emitted: list[int] = []
    canvas.changed.connect(lambda: emitted.append(1))

    canvas._cursor = (0, 0)
    canvas._backspace()
    assert canvas.text() == "\n"
    assert canvas._undo == []
    assert emitted == []

    canvas._cursor = (1, 0)
    canvas._backspace()
    assert canvas.text() == ""
    assert canvas._lines == [""]
    assert canvas._cursor == (0, 0)
    assert canvas.last_edit_line() == 0
    assert emitted == [1]


def test_cut_copy_and_paste_with_selection(qapp):
    clipboard = QGuiApplication.clipboard()
    clipboard.setText("seed")
    canvas = _canvas("hello world\nsecond line")
    emitted: list[int] = []
    canvas.changed.connect(lambda: emitted.append(1))

    canvas._cursor = (0, 11)
    canvas._selection.set_range((0, 6), (0, 11))
    canvas._copy_selection()
    assert clipboard.text() == "world"
    assert canvas._selection.range() == ((0, 6), (0, 11))

    clipboard.setText("seed")
    canvas._cut()
    assert clipboard.text() == "world"
    assert canvas.text() == "hello \nsecond line"
    assert canvas._cursor == (0, 6)
    assert canvas._selection.range() is None
    assert canvas.last_edit_line() == 0
    assert emitted == [1]

    canvas._selection.set_range((1, 0), (1, 6))
    canvas._cursor = (1, 6)
    clipboard.setText("two words")
    canvas._paste()
    assert canvas.text() == "hello \ntwo words line"
    assert canvas._cursor == (1, 9)
    assert canvas._selection.range() is None
    assert canvas.last_edit_line() == 1
    assert emitted == [1, 1]

    canvas._selection.set_range((0, 0), (0, 5))
    before = len(emitted)
    assert canvas.copy_selection() is True
    assert clipboard.text() == "hello"
    assert canvas._selection.range() is None
    assert len(emitted) == before

    clipboard.setText("")
    canvas._paste()
    assert canvas.text() == "hello \ntwo words line"
    assert len(emitted) == before


def test_replace_or_insert_multiline_selection(qapp):
    canvas = _canvas("one two\nthree four\nfive")
    canvas._cursor = (2, 4)
    canvas._selection.set_range((0, 4), (2, 4))

    canvas._replace_or_insert("X\nY\nZ")

    assert canvas.text() == "one X\nY\nZ"
    assert canvas._lines == ["one X", "Y", "Z"]
    assert canvas._cursor == (2, 1)
    assert canvas._selection.range() is None
    assert canvas._caret_placed is True


def test_insert_text_multiline_replacement_emits_changed_and_dirty_line(qapp):
    canvas = _canvas("abcdef")
    canvas._cursor = (0, 5)
    canvas._selection.set_range((0, 1), (0, 5))
    emitted: list[int] = []
    canvas.changed.connect(lambda: emitted.append(1))

    canvas.insert_text("X\nY")

    assert canvas.text() == "aX\nYf"
    assert canvas._cursor == (1, 1)
    assert canvas._last_edit_line == 1
    assert canvas.last_edit_line() == 1
    assert emitted == [1]
    assert canvas._undo == [("abcdef", (0, 5))]


def test_read_only_canvas_ignores_insert_text(qapp):
    canvas = TextCanvasCore("alpha")
    emitted: list[int] = []
    canvas.changed.connect(lambda: emitted.append(1))

    canvas.insert_text("X")

    assert canvas.text() == "alpha"
    assert canvas._undo == []
    assert emitted == []


def test_move_cursor_shift_selection_and_boundaries(qapp):
    canvas = _canvas("abcd\nxy")
    no_shift = _KeyEvent()
    shift = _KeyEvent(Qt.KeyboardModifier.ShiftModifier)
    canvas._cursor = (0, 1)

    canvas._move_cursor(1, 0, no_shift)
    assert canvas._cursor == (0, 2)
    assert canvas._selection.range() is None

    canvas._move_cursor(1, 0, shift)
    assert canvas._cursor == (0, 3)
    assert canvas._selection.anchor == (0, 2)
    assert canvas._selection.focus == (0, 3)
    assert canvas._selection.range() == ((0, 2), (0, 3))

    canvas._move_cursor(1, 0, shift)
    assert canvas._cursor == (0, 4)
    canvas._move_cursor(1, 0, shift)
    assert canvas._cursor == (0, 4)
    assert canvas._selection.range() == ((0, 2), (0, 4))

    canvas._move_cursor(0, 1, shift)
    assert canvas._cursor == (1, 2)
    assert canvas._selection.range() == ((0, 2), (1, 2))

    canvas._move_cursor(0, 1, shift)
    assert canvas._cursor == (1, 2)
    assert canvas._selection.range() == ((0, 2), (1, 2))

    canvas._move_cursor(0, -1, no_shift)
    assert canvas._cursor == (0, 2)
    assert canvas._selection.range() is None

    canvas._move_cursor(-10, 0, no_shift)
    assert canvas._cursor == (0, 0)
    canvas._move_cursor(0, -1, no_shift)
    assert canvas._cursor == (0, 0)

    canvas._caret_placed = False
    canvas._move_cursor(1, 0, no_shift)
    assert canvas._caret_placed is True


def test_move_cursor_to_col_home_end_and_shift_extension(qapp):
    canvas = _canvas("abcd\nxy")
    no_shift = _KeyEvent()
    shift = _KeyEvent(Qt.KeyboardModifier.ShiftModifier)
    canvas._cursor = (0, 2)

    canvas._move_cursor_to_col(0, shift)
    assert canvas._cursor == (0, 0)
    assert canvas._selection.range() == ((0, 0), (0, 2))

    canvas._move_cursor_to_col(99, shift)
    assert canvas._cursor == (0, 4)
    assert canvas._selection.anchor == (0, 2)
    assert canvas._selection.focus == (0, 4)
    assert canvas._selection.range() == ((0, 2), (0, 4))

    canvas._move_cursor_to_col(0, no_shift)
    assert canvas._cursor == (0, 0)
    assert canvas._selection.range() is None
    assert canvas._chain_selecting is None

    canvas._caret_placed = False
    canvas._move_cursor_to_col(4, no_shift)
    assert canvas._cursor == (0, 4)
    assert canvas._caret_placed is True

    canvas._cursor = (1, 0)
    canvas._move_cursor_to_col(99, no_shift)
    assert canvas._cursor == (1, 2)


def test_text_wrapper_forwards_text_changed_and_dirty_line(qapp):
    widget = Text("alpha\nbeta", mode="code", editable=True)
    engine = widget._engine
    assert engine is not None
    emitted: list[int] = []
    widget.textChanged.connect(lambda: emitted.append(1))

    engine._cursor = (0, 5)
    engine.insert_text("!")
    assert widget.text() == "alpha!\nbeta"
    assert emitted == [1]
    assert engine.last_edit_line() == 0

    engine._insert_newline()
    assert widget.text() == "alpha!\n\nbeta"
    assert emitted == [1, 1]
    assert engine.last_edit_line() == 1
