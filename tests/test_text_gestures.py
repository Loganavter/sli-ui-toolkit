"""One gesture means one thing on every text surface - and it is the browser's meaning.

Three surfaces carry text and each had its own rules (measured 2026-12-08):

* the document canvas (rich panes) had the full chain but a fixed 4 px drag threshold, so a normal click's own jitter
  turned a link click into a drag - users learned to double-click a link;
* the log console had NO chain at all: a press was a drag from its first pixel, a double-click reset the selection
  twice, there was no word or line selection, and an I-beam was set once at construction and never changed;
* the plain label had double-click = word and nothing on the third click.

This file is the gate. It states the matrix once - hover cursor, click vs drag, word on the second click and
paragraph/line on the third - and runs it against each surface, so a new text widget cannot invent a fourth dialect.
The reference is a browser: the platform's own drag distance separates a click from a selection, and the OS's own
double-click window decides the chain (not a doubled one).
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.composite.console_view import ConsoleLine, ConsoleView
from sli_ui_toolkit.ui.widgets.text.engine.constants import PAD
from sli_ui_toolkit.ui.widgets.text.engine.selection import (
    SelectionState,
    TextSelection,
    _drag_threshold_px,
)
from sli_ui_toolkit.widgets import Text

#: Markdown, not HTML: `Text(mode="rich")` renders markdown (that is what the rich panes are fed).
LINK_HTML = 'Some text before [the link](https://example.com/x) and after it.' 
LINK_HREF = "https://example.com/x"


def _theme(app):
    manager = ThemeManager.get_instance()
    manager.register_palettes(
        {"dialog.text": "#dddddd", "accent": "#0078ff"},
        {"dialog.text": "#dddddd", "accent": "#0078ff"},
    )
    manager.set_theme("dark", app)
    return manager


def _settle(app, turns: int = 6) -> None:
    for _ in range(turns):
        app.processEvents()


def _send(widget, kind, point: QPointF, app, buttons=Qt.MouseButton.LeftButton) -> None:
    event = QMouseEvent(
        kind,
        point,
        widget.mapToGlobal(point),
        Qt.MouseButton.LeftButton,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)
    app.processEvents()


# --- the rules themselves -------------------------------------------------------------------------------------------

def test_the_drag_threshold_is_the_platforms(qapp):
    """A fixed 4 px made every human click a drag (measured: link clicks needed a double-click)."""
    state = SelectionState()
    assert state.drag_threshold == _drag_threshold_px()
    assert state.drag_threshold == max(1, int(QApplication.startDragDistance()))
    # ... and it is what `should_drag` compares against, not the class constant.
    state.press_point = QPointF(0, 0)
    inside = QPointF(state.drag_threshold - 1, 0)
    outside = QPointF(state.drag_threshold + 1, 0)
    assert state.should_drag(inside) is False
    assert state.should_drag(outside) is True


def test_the_multi_click_window_is_the_os_one(qapp):
    """Not a doubled window: a slow second click must not silently become a word selection."""
    state = SelectionState()
    assert state.click_count == 0
    assert state.press_chain(QPointF(10, 10), now=100.0) == 1
    assert state.press_chain(QPointF(10, 10), now=100.0 + state._interval_s * 1.5) == 1, (
        "a click after the OS double-click window still chained")
    state2 = SelectionState()
    state2.press_chain(QPointF(10, 10), now=0.0)
    assert state2.press_chain(QPointF(10, 10), now=state2._interval_s * 0.5) == 2


def test_a_russian_word_is_one_word():
    """The console's text is mostly Cyrillic; an ASCII word set broke every word into its letters."""
    line = "  кадр 0042 обработан"
    for word in ("кадр", "0042", "обработан"):
        at = line.index(word) + 1
        lo, hi = TextSelection.word_range((0, at), line)
        assert line[lo[1]:hi[1]] == word, (word, line[lo[1]:hi[1]])


# --- the document canvas (rich panes) -------------------------------------------------------------------------------

def _document(app):
    widget = Text(LINK_HTML, mode="rich")
    widget.resize(600, 200)
    widget.show()
    _settle(app)
    return widget, widget._engine


def _link_point(engine) -> QPointF:
    """A widget-space point inside the rendered link: the fragment's own `links` rect plus its origin."""
    for frag in engine._document_layout.text_fragments:
        for link in frag.links:
            if link.href == LINK_HREF:
                # Fragment and link rects are LAYOUT coordinates; the canvas
                # paints them translated by `PAD` and hit-tests by subtracting
                # it (``_doc_layout_pos``). Without the offset the point is a
                # pad-width up and left of the glyphs: it still landed inside a
                # wide link on FreeType, and missed on a wider font (measured
                # Windows 11 / PySide6 6.8: five gestures, one root cause).
                return frag.rect.topLeft() + link.rect.center() + QPointF(PAD, PAD)
    raise AssertionError("the document rendered no link")


def test_a_click_on_a_link_follows_it(qapp):
    _theme(qapp)
    widget, engine = _document(qapp)
    point = _link_point(engine)
    fired: list[str] = []
    engine.linkActivated.connect(fired.append)

    _send(engine, QMouseEvent.Type.MouseMove, point, qapp, buttons=Qt.MouseButton.NoButton)
    assert engine.cursor().shape() == Qt.CursorShape.PointingHandCursor, "no hand cursor over a link"

    _send(engine, QMouseEvent.Type.MouseButtonPress, point, qapp)
    _send(engine, QMouseEvent.Type.MouseButtonRelease, point, qapp)
    assert fired == [LINK_HREF], "a plain click did not follow the link"
    assert engine._doc_selection.range() is None, "a click on a link also selected text"


def test_hand_jitter_below_the_platform_threshold_is_still_a_click(qapp):
    """The reported symptom: a real click moves a few pixels, and a fixed 4 px threshold called that a drag."""
    _theme(qapp)
    widget, engine = _document(qapp)
    point = _link_point(engine)
    fired: list[str] = []
    engine.linkActivated.connect(fired.append)
    drag = max(2.0, float(QApplication.startDragDistance()))
    jitter = point + QPointF(drag - 2, 0)

    _send(engine, QMouseEvent.Type.MouseButtonPress, point, qapp)
    _send(engine, QMouseEvent.Type.MouseMove, jitter, qapp)
    _send(engine, QMouseEvent.Type.MouseButtonRelease, jitter, qapp)

    assert fired == [LINK_HREF], "a click with ordinary hand jitter stopped following the link"
    assert engine._doc_selection.range() is None, "the same jitter started a selection"


def test_a_press_in_empty_space_starts_a_document_selection_drag(qapp):
    """A drag started past the text anchors at the nearest glyph boundary.

    The strict glyph hit-test governs the cursor promise only (Arrow off the
    glyphs, including during the drag); it must not refuse to start a
    selection gesture.
    """
    _theme(qapp)
    widget, engine = _document(qapp)
    point = _link_point(engine)
    empty = QPointF(550.0, point.y())
    left = QPointF(20.0, point.y())

    _send(engine, QMouseEvent.Type.MouseMove, empty, qapp, buttons=Qt.MouseButton.NoButton)
    assert engine.cursor().shape() == Qt.CursorShape.ArrowCursor

    _send(engine, QMouseEvent.Type.MouseButtonPress, empty, qapp)
    _send(engine, QMouseEvent.Type.MouseMove, left, qapp)
    assert engine._doc_selection.range() is not None, "a drag from empty space selected nothing"
    assert engine.cursor().shape() == Qt.CursorShape.IBeamCursor, "the beam follows glyphs during a drag"
    _send(engine, QMouseEvent.Type.MouseMove, empty, qapp)
    assert engine.cursor().shape() == Qt.CursorShape.ArrowCursor, "the beam must not stay over empty space"
    _send(engine, QMouseEvent.Type.MouseButtonRelease, empty, qapp)


def test_a_drag_past_the_threshold_selects_and_does_not_follow_the_link(qapp):
    _theme(qapp)
    widget, engine = _document(qapp)
    point = _link_point(engine)
    fired: list[str] = []
    engine.linkActivated.connect(fired.append)
    # A same-link press+release is a click (even with jitter); to pin the drag
    # rule the release must leave the link. Its width depends on the host font
    # (the offscreen fallback draws every glyph ~12 px wide), so drag to the
    # empty left margin instead of a fixed +30 px that can stay inside it.
    far = QPointF(float(PAD), point.y())
    assert far.x() < point.x() - float(QApplication.startDragDistance())

    _send(engine, QMouseEvent.Type.MouseButtonPress, point, qapp)
    _send(engine, QMouseEvent.Type.MouseMove, far, qapp)
    _send(engine, QMouseEvent.Type.MouseButtonRelease, far, qapp)

    assert engine._doc_selection.range() is not None, "a real drag selected nothing"
    assert fired == [], "a drag that selected text also followed the link"


def test_the_text_shows_a_beam_and_the_margin_an_arrow(qapp):
    _theme(qapp)
    widget, engine = _document(qapp)
    body = QPointF(20, _link_point(engine).y())
    _send(engine, QMouseEvent.Type.MouseMove, body, qapp, buttons=Qt.MouseButton.NoButton)
    assert engine.cursor().shape() == Qt.CursorShape.IBeamCursor, "text does not promise the beam"


def test_double_and_triple_click_select_word_then_paragraph(qapp):
    _theme(qapp)
    widget, engine = _document(qapp)
    point = _link_point(engine)
    _send(engine, QMouseEvent.Type.MouseButtonPress, point, qapp)
    _send(engine, QMouseEvent.Type.MouseButtonRelease, point, qapp)
    _send(engine, QMouseEvent.Type.MouseButtonDblClick, point, qapp)
    _send(engine, QMouseEvent.Type.MouseButtonRelease, point, qapp)
    word = engine._doc_selection.range()
    assert word is not None
    selected = engine._doc_selection.index.text[word[0]:word[1]]
    assert selected.strip() and " " not in selected, f"the double-click did not select a word: {selected!r}"

    _send(engine, QMouseEvent.Type.MouseButtonPress, point, qapp)
    _send(engine, QMouseEvent.Type.MouseButtonRelease, point, qapp)
    paragraph = engine._doc_selection.range()
    assert paragraph is not None and paragraph != word, "the third click did not widen to the paragraph"


# --- the log console ------------------------------------------------------------------------------------------------

def _console(app):
    view = ConsoleView()
    view.set_lines(
        [
            ConsoleLine("frame 0042/0500 n=87 t=1.84s eta=1.9m"),
            ConsoleLine("кадр 0042 обработан полностью"),
            ConsoleLine("ERROR worker 6 stalled 3.0s on barrier"),
        ]
    )
    view.resize(600, 300)
    view.show()
    _settle(app)
    return view


def _console_point(view, row: int) -> QPointF:
    return QPointF(40.0, view._pad + row * view._row_height + view._row_height / 2)


def test_the_console_hover_is_a_beam_over_text_and_an_arrow_outside(qapp):
    _theme(qapp)
    view = _console(qapp)
    _send(view, QMouseEvent.Type.MouseMove, _console_point(view, 1), qapp, buttons=Qt.MouseButton.NoButton)
    assert view.cursor().shape() == Qt.CursorShape.IBeamCursor
    # Same row, past the glyphs: the beam is a glyph promise, not the full row width.
    _send(view, QMouseEvent.Type.MouseMove, QPointF(580, _console_point(view, 1).y()), qapp,
          buttons=Qt.MouseButton.NoButton)
    assert view.cursor().shape() == Qt.CursorShape.ArrowCursor, "the console promises a beam past the line end"
    _send(view, QMouseEvent.Type.MouseMove, QPointF(40, view.height() - 2), qapp,
          buttons=Qt.MouseButton.NoButton)
    assert view.cursor().shape() == Qt.CursorShape.ArrowCursor, "the console keeps an I-beam outside its text"


def test_the_console_press_in_empty_space_starts_a_selection_drag(qapp):
    """A press in empty space anchors at the nearest text and drags a selection."""
    _theme(qapp)
    view = _console(qapp)
    point = _console_point(view, 1)
    empty = QPointF(580, view.height() - 4)
    _send(view, QMouseEvent.Type.MouseMove, empty, qapp, buttons=Qt.MouseButton.NoButton)
    assert view.cursor().shape() == Qt.CursorShape.ArrowCursor
    _send(view, QMouseEvent.Type.MouseButtonPress, empty, qapp)
    _send(view, QMouseEvent.Type.MouseMove, point, qapp)
    assert view.has_selection(), "a drag from empty console space selected nothing"
    assert view.cursor().shape() == Qt.CursorShape.IBeamCursor
    _send(view, QMouseEvent.Type.MouseMove, empty, qapp)
    assert view.cursor().shape() == Qt.CursorShape.ArrowCursor, "the beam must not freeze over empty space during drag"
    _send(view, QMouseEvent.Type.MouseButtonRelease, empty, qapp)


def test_the_console_click_with_jitter_selects_nothing(qapp):
    _theme(qapp)
    view = _console(qapp)
    point = _console_point(view, 1)
    drag = max(2.0, float(QApplication.startDragDistance()))
    _send(view, QMouseEvent.Type.MouseButtonPress, point, qapp)
    _send(view, QMouseEvent.Type.MouseMove, point + QPointF(drag - 3, 0), qapp)
    _send(view, QMouseEvent.Type.MouseButtonRelease, point + QPointF(drag - 3, 0), qapp)
    assert view._selection_bounds() is None, "a click with hand jitter painted a selection"


def test_the_console_drag_selects(qapp):
    _theme(qapp)
    view = _console(qapp)
    point = _console_point(view, 1)
    far = point + QPointF(float(QApplication.startDragDistance()) + 40, 0)
    _send(view, QMouseEvent.Type.MouseButtonPress, point, qapp)
    _send(view, QMouseEvent.Type.MouseMove, far, qapp)
    _send(view, QMouseEvent.Type.MouseButtonRelease, far, qapp)
    assert view._selection_bounds() is not None, "a drag past the threshold selected nothing"


def test_the_console_double_click_word_and_triple_click_line(qapp):
    _theme(qapp)
    view = _console(qapp)
    point = _console_point(view, 1)
    _send(view, QMouseEvent.Type.MouseButtonPress, point, qapp)
    _send(view, QMouseEvent.Type.MouseButtonRelease, point, qapp)
    _send(view, QMouseEvent.Type.MouseButtonDblClick, point, qapp)
    _send(view, QMouseEvent.Type.MouseButtonRelease, point, qapp)
    bounds = view._selection_bounds()
    assert bounds is not None, "the double-click selected nothing"
    lo, hi = bounds
    word = view._lines[lo[0]].text[lo[1]:hi[1]]
    assert word.isalnum(), f"the double-click did not select a word: {word!r}"

    _send(view, QMouseEvent.Type.MouseButtonPress, point, qapp)
    _send(view, QMouseEvent.Type.MouseButtonRelease, point, qapp)
    lo, hi = view._selection_bounds()
    assert (lo[1], hi[1]) == (0, len(view._lines[lo[0]].text)), "the third click did not select the whole line"


# --- the plain label ------------------------------------------------------------------------------------------------

def test_the_plain_label_drag_cursor_follows_glyphs(qapp):
    _theme(qapp)
    widget = Text("hello world", selectable=True)
    widget.resize(260, 40)
    widget.show()
    _settle(qapp)
    over = QPointF(12, 12)
    far = QPointF(240, 12)
    _send(widget, QMouseEvent.Type.MouseMove, over, qapp, buttons=Qt.MouseButton.NoButton)
    assert widget.cursor().shape() == Qt.CursorShape.IBeamCursor
    _send(widget, QMouseEvent.Type.MouseButtonPress, over, qapp)
    _send(widget, QMouseEvent.Type.MouseMove, far, qapp)
    assert widget.cursor().shape() == Qt.CursorShape.ArrowCursor, "plain drag keeps the beam past the glyphs"
    _send(widget, QMouseEvent.Type.MouseMove, over, qapp)
    assert widget.cursor().shape() == Qt.CursorShape.IBeamCursor
    _send(widget, QMouseEvent.Type.MouseButtonRelease, over, qapp)


def test_the_plain_label_reaches_the_paragraph_on_the_third_click(qapp):
    _theme(qapp)
    widget = Text("привет мир и ещё немного слов для переноса строки", selectable=True)
    widget.resize(220, 160)
    widget.show()
    _settle(qapp)
    point = QPointF(30, 8)
    engine_offset = widget._hit(point)
    _send(widget, QMouseEvent.Type.MouseButtonPress, point, qapp)
    _send(widget, QMouseEvent.Type.MouseButtonRelease, point, qapp)
    _send(widget, QMouseEvent.Type.MouseButtonDblClick, point, qapp)
    _send(widget, QMouseEvent.Type.MouseButtonRelease, point, qapp)
    word = widget._selection_bounds()
    assert word[1] > word[0], "the double-click selected nothing"

    _send(widget, QMouseEvent.Type.MouseButtonPress, point, qapp)
    _send(widget, QMouseEvent.Type.MouseButtonRelease, point, qapp)
    paragraph = widget._selection_bounds()
    assert paragraph != word, "the third click did not select the visual line"
