"""CustomLineEdit — the platform's click model: window, chain, drag granularity, accumulation, half-glyph rule.

Port of the model Firefox implements (research cell: mozilla-central `260512a3`; the evidence table is
`FIREFOX-SELECTION-MODEL.md`). Every test pins the click window and the clock, so nothing here reads the host's mouse
settings — the platform value is the source in production and is never asserted against.
"""

from __future__ import annotations

import types

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QTextLayout, QTextOption
from PySide6.QtWidgets import QApplication

from sli_ui_toolkit.ui.widgets.atomic import custom_line_edit as click_model
from sli_ui_toolkit.widgets import CustomLineEdit

LEFT = Qt.MouseButton.LeftButton
#: Pinned platform double-click window and distance; the host's own values are never asserted.
PLATFORM_MS = 400
PLATFORM_PX = 5
CTRL = Qt.KeyboardModifier.ControlModifier


class _Clock:
    """A monotonic clock the test moves by hand (the field reads it through the module's ``time``)."""

    def __init__(self) -> None:
        self.seconds = 1000.0

    def __call__(self) -> float:
        return self.seconds

    def advance(self, ms: float) -> None:
        self.seconds += ms / 1000.0


@pytest.fixture
def click(qapp, monkeypatch):
    """Pin the click window and the distance gate; return the clock the test drives."""
    clock = _Clock()
    monkeypatch.setattr(click_model, "time", types.SimpleNamespace(monotonic=clock))
    monkeypatch.setattr(click_model, "_multi_click_interval_ms", lambda: PLATFORM_MS)
    monkeypatch.setattr(click_model, "_multi_click_distance_px", lambda: PLATFORM_PX)
    return clock


def _field(qtbot, text: str) -> CustomLineEdit:
    field = CustomLineEdit()
    qtbot.addWidget(field)
    field.resize(600, 30)
    field.setText(text)
    return field


def _painted_x(field: CustomLineEdit, index: int) -> float:
    """Widget x of caret *index* on the line the painter shapes (an independent layout, same font)."""
    layout = QTextLayout(field.text(), field.font())
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.NoWrap)
    layout.setTextOption(option)
    layout.beginLayout()
    line = layout.createLine()
    line.setLineWidth(10_000_000)
    layout.endLayout()
    x = line.cursorToX(index)
    if isinstance(x, tuple):
        x = x[0]
    return field._text_start_x(field._content_rect()) + float(x)


def _send(
    widget,
    kind: QEvent.Type,
    x: float,
    y: float = 10.0,
    *,
    button: Qt.MouseButton = LEFT,
    modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
) -> None:
    buttons = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseButtonRelease else button
    if kind == QEvent.Type.MouseMove:
        buttons = LEFT
    event = QMouseEvent(kind, QPointF(x, y), QPointF(x, y), button, buttons, modifiers)
    QApplication.sendEvent(widget, event)


def _press(field, x: float, *, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
    _send(field, QEvent.Type.MouseButtonPress, x, modifiers=modifiers)


def _double(field, x: float, *, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
    _send(field, QEvent.Type.MouseButtonDblClick, x, modifiers=modifiers)


def _move(field, x: float) -> None:
    _send(field, QEvent.Type.MouseMove, x)


def _release(field, x: float) -> None:
    _send(field, QEvent.Type.MouseButtonRelease, x)


# -- 1. the window is the platform's ---------------------------------------


def test_the_platform_supplies_the_click_window_not_a_constant(click, qtbot, monkeypatch):
    """A second press 500 ms after the first is a word at the platform's 400 ms — the measured everyday case."""
    field = _field(qtbot, "alpha beta")
    x = _painted_x(field, 2)

    _press(field, x)
    caret = field.cursorPosition()
    click.advance(500)
    _press(field, x)
    assert field.selectedText() == "", "500 ms is outside the platform's 400 ms window; the second press moves the caret"
    assert field.cursorPosition() == caret

    # The same pair inside a wider window is a double click: the helper is what the press reads, nothing else.
    monkeypatch.setattr(click_model, "_multi_click_interval_ms", lambda: 1200)
    click.advance(5000)  # start a fresh chain
    _press(field, x)
    click.advance(500)
    _press(field, x)
    assert field.selectedText() == "alpha"


def test_the_click_helpers_read_the_platform_and_fall_back_to_the_constants(monkeypatch):
    class _Hints:
        def mouseDoubleClickInterval(self) -> int:
            return 250

        def mouseDoubleClickDistance(self) -> int:
            return 7

    class _App:
        @staticmethod
        def instance() -> object:
            return object()

        @staticmethod
        def styleHints() -> _Hints:
            return _Hints()

    monkeypatch.setattr(click_model, "QGuiApplication", _App)
    assert click_model._multi_click_interval_ms() == 250
    assert click_model._multi_click_distance_px() == 7

    class _NoApp:
        @staticmethod
        def instance() -> None:
            return None

    monkeypatch.setattr(click_model, "QGuiApplication", _NoApp)
    assert click_model._multi_click_interval_ms() == click_model._MULTI_CLICK_INTERVAL_MS
    assert click_model._multi_click_distance_px() == click_model._MULTI_CLICK_DISTANCE_PX


# -- 2. chain hygiene -------------------------------------------------------


def test_a_fourth_press_keeps_the_whole_value_instead_of_restarting_the_chain(click, qtbot):
    field = _field(qtbot, "alpha beta")
    x = _painted_x(field, 2)

    _press(field, x)  # 1
    _double(field, x)  # 2 -> word
    assert field.selectedText() == "alpha"
    _press(field, x)  # 3 -> whole value
    assert field.selectedText() == "alpha beta"
    _double(field, x)  # 4 -> still the whole value, not a restart at 1
    assert field.selectedText() == "alpha beta"


def test_the_chain_resets_on_another_button_a_far_press_and_a_drag(click, qtbot):
    text = "alpha beta gamma delta"
    field = _field(qtbot, text)
    alpha = _painted_x(field, 2)

    # A right press between two left ones is not a double click.
    _press(field, alpha)
    _send(field, QEvent.Type.MouseButtonPress, alpha, button=Qt.MouseButton.RightButton)
    _press(field, alpha)
    assert field.selectedText() == "", "a press of another button breaks the chain"

    # A press past the 8 px gate is a new click even within the window.
    far = alpha + 20
    _press(field, far)
    _press(field, far + 20)
    assert field.selectedText() == "", "a press 20 px from the previous one starts a new chain"

    # A press after a drag is a new click, though the pointer may have come back to the spot it left.
    _press(field, alpha)
    _move(field, alpha + 60)
    _release(field, alpha + 60)
    _press(field, alpha)
    assert field.selectedText() == "", "a drag breaks the chain"


def test_the_distance_gate_is_the_platforms_too(click, qtbot):
    """The platform's gate is 5 px here, not the field's old 8: a 6 px second press is a new click."""
    field = _field(qtbot, "alpha beta")
    x = _painted_x(field, 2)

    _press(field, x)
    _press(field, x + 3)  # inside the platform's 5 px
    assert field.selectedText() == "alpha"

    click.advance(2000)
    _press(field, x)
    _press(field, x + 6)  # past the platform's 5 px, inside the old 8
    assert field.selectedText() == "", "6 px is a new click at the platform's gate"


# -- 3. drag granularity ----------------------------------------------------


def test_a_drag_keeps_the_granularity_of_the_click_that_started_it(click, qtbot):
    text = "alpha beta gamma"
    field = _field(qtbot, text)
    alpha = _painted_x(field, 2)
    beta = _painted_x(field, 8)

    # Single click: character drag, unchanged.
    _press(field, alpha)
    start = field.cursorPosition()
    _move(field, beta)
    end = field.cursorPosition()
    assert field.selectedText() == text[min(start, end):max(start, end)]
    assert end < 10, "a drag out of a single click must stop inside 'beta', not at its word boundary"
    _release(field, beta)

    # Double click: the drag grows word by word.
    _press(field, alpha)
    _double(field, alpha)
    assert field.selectedText() == "alpha"
    _move(field, beta)
    assert field.selectedText() == "alpha beta"
    _release(field, beta)

    # Third press: the drag carries the whole value.
    click.advance(2000)
    _press(field, alpha)
    _double(field, alpha)
    _press(field, alpha)
    assert field.selectedText() == text
    _move(field, beta)
    assert field.selectedText() == text


# -- 4. accumulate ----------------------------------------------------------


def test_ctrl_double_click_adds_the_word_to_the_selection(click, qtbot):
    field = _field(qtbot, "alpha beta gamma")
    alpha = _painted_x(field, 2)
    beta = _painted_x(field, 8)

    _press(field, alpha)
    _double(field, alpha)
    assert field.selectedText() == "alpha"

    # Qt sends the press first; the range has to survive it for the double click to have something to add to.
    _press(field, beta, modifiers=CTRL)
    _double(field, beta, modifiers=CTRL)
    assert field.selectedText() == "alpha beta", "Ctrl+double click adds the word, the union of the two ranges"

    # Without the modifier the same gesture replaces the selection.
    _press(field, alpha)
    _double(field, alpha)
    assert field.selectedText() == "alpha"


# -- 5. the halfway rule ----------------------------------------------------


def test_a_press_past_the_halfway_point_of_a_glyph_puts_the_caret_after_it(click, qtbot):
    field = _field(qtbot, "MMMMM")
    left = _painted_x(field, 2)
    right = _painted_x(field, 3)
    advance = right - left
    assert advance > 4.0, "the glyph must be wide enough for a 2 % split to be meaningful"

    _press(field, left + advance * 0.49)
    assert field.cursorPosition() == 2, "just before the midpoint the caret stays before the glyph"
    click.advance(2000)  # a separate click, not a chain
    _press(field, left + advance * 0.51)
    assert field.cursorPosition() == 3, "just past the midpoint the caret goes after the glyph"
