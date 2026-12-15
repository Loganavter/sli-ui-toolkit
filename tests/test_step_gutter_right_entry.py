"""The ▲/▼ gutter is entered by going RIGHT, and is still one stop.

Owner request 2026-12-04 (the deck's "Upscale Scale" row in REAL Video
Enhancer): the arrows must be reachable only by going right, not by up/down.
The first half landed in ``tests/test_step_gutter.py`` — ▲/▼ are ``NoFocus``,
``nav_rows()`` answers one row, and Up/Down from the field leave the whole
control. This file pins the second half: the gutter is a keyboard TARGET
inside that one stop.

* Right at the field's caret edge hands the row's Right member to the gutter:
  an ``AutoNavigationSection``/``ToolbarRowsSection`` row is
  ``[field, NavSubTarget("step-gutter")]``, the target is not a QWidget and
  never appears in a focus scan, and Qt focus stays on the field.
* Up/Down while the target is active step through the same ``_step`` the
  buttons call (``SpinBox`` by 1, ``Stepper`` by its ``step``).
* Left returns to the field; at the left caret edge the next Left leaves the
  control as it always did.
* A mouse press on an arrow is unchanged: it does not move focus, and it lights
  the pointer state (``stepFieldLit``), never the keyboard one
  (``stepGutterFocused``).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from sli_ui_toolkit.ui.managers.nav_rows import accepts_keyboard_focus
from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
from sli_ui_toolkit.ui.managers.navigation_sections import (
    AutoNavigationSection,
    NavSubTarget,
    ToolbarRowsSection,
)
from sli_ui_toolkit.ui.widgets.atomic._step_buttons import StepButton
from sli_ui_toolkit.widgets import SpinBox, Stepper

FIELD_W = 220
FIELD_H = 29


def _field(cls, step: int):
    if cls is Stepper:
        field = Stepper(default_value=2, step=step, field_height=FIELD_H)
    else:
        field = SpinBox(default_value=2, show_step_buttons=True, field_height=FIELD_H)
    field.setRange(0, 10)
    field.resize(FIELD_W, FIELD_H)
    return field


@pytest.fixture(
    params=[("vertical", SpinBox, 1), ("horizontal", Stepper, 2)],
    ids=["spinbox-vertical", "stepper-horizontal"],
)
def card(qapp, qtbot, request):
    """A deck-style vertical stack (above / spin / below) with the section wired."""
    _layout_name, cls, step = request.param
    field = _field(cls, step)

    container = QWidget()
    container.resize(260, 180)
    qtbot.addWidget(container)
    layout = QVBoxLayout(container)
    above = QPushButton("above")
    below = QPushButton("below")
    layout.addWidget(above)
    layout.addWidget(field)
    layout.addWidget(below)
    container.show()
    qtbot.waitExposed(container)
    QApplication.processEvents()

    field.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    field.setCursorPosition(len(field.text()))

    section = AutoNavigationSection(container, tag="step-gutter-right")
    manager = NavigationManager.get_instance()
    manager.register(container, section)
    QApplication.processEvents()
    try:
        yield SimpleNamespace(
            field=field,
            container=container,
            above=above,
            below=below,
            section=section,
            manager=manager,
            step=step,
        )
    finally:
        manager.unregister(container)
        container.close()
        field.close()


def _target_in(section, field) -> NavSubTarget:
    """The gutter target the section's own row declares for *field*."""
    if isinstance(section, ToolbarRowsSection):
        members = section._row_focusables(field.parentWidget())
    else:
        rows = section._visual_rows()
        members = next(row for row in rows if field in row)
    targets = [member for member in members if isinstance(member, NavSubTarget)]
    assert len(targets) == 1, f"the field's row must name ONE gutter target, got {targets}"
    return targets[0]


def _right(field) -> None:
    QTest.keyClick(field, Qt.Key.Key_Right)
    QApplication.processEvents()


def _key(field, key) -> None:
    QTest.keyClick(field, key)
    QApplication.processEvents()


# -- 1. Right enters the gutter as ONE target, not a focus stop -------------


def test_right_from_the_field_lands_on_one_gutter_target(card):
    field = card.field
    target = _target_in(card.section, field)
    assert target.owner is field
    assert target.name == "step-gutter"
    assert target.is_active() is False

    _right(field)

    # The landing IS the section's target: not a second widget, not an arrow.
    assert target.is_active() is True, "Right did not land on the gutter target"
    assert field.stepGutterFocused() is True
    assert QApplication.focusWidget() is field, "the gutter became a second focus stop"
    assert field.findChildren(StepButton) == []
    # Keyboard entry is not the pointer-light state.
    assert field.stepFieldLit() is False


def test_the_gutter_target_is_not_a_focus_stop(card):
    field = card.field
    # The mixin still answers ONE row; the arrows are ink, never child stops.
    assert field.nav_rows() == [[field]]
    stops = [child for child in field.findChildren(QWidget) if accepts_keyboard_focus(child)]
    assert stops == [], f"a step arrow is still a keyboard stop: {stops}"
    assert field.findChildren(StepButton) == []

    # The target itself is not a QWidget, so no row scanner can ever find it.
    target = _target_in(card.section, field)
    assert not isinstance(target, QWidget)


# -- 2. Up/Down inside the gutter step by the host's step -------------------


def test_up_and_down_inside_the_gutter_step(card):
    field = card.field
    _right(field)
    assert field.stepGutterFocused() is True

    before = field.value()
    _key(field, Qt.Key.Key_Up)
    assert field.value() == before + card.step, "Up must step by the host's own step"
    assert field.stepGutterFocused() is True, "stepping must not leave the gutter"

    _key(field, Qt.Key.Key_Down)
    assert field.value() == before
    _key(field, Qt.Key.Key_Down)
    assert field.value() == before - card.step
    assert field.stepGutterFocused() is True

    # The same `_step` the pointer path calls: a mouse press moves by the same amount.
    QTest.mouseClick(
        field,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        field._up_button_rect().center(),
    )
    QApplication.processEvents()
    assert field.value() == before
    assert field.stepGutterFocused() is True, "a mouse step must not move the keyboard target"


def test_page_keys_still_answer_from_inside_the_gutter(card):
    """Home/End and PageUp/PageDown keep the field's own answers."""
    field = card.field
    _right(field)
    before = field.value()

    _key(field, Qt.Key.Key_PageUp)
    assert field.value() == before + card.step, "PageUp must keep the field's own step"
    _key(field, Qt.Key.Key_PageDown)
    assert field.value() == before

    field.setCursorPosition(2)
    _key(field, Qt.Key.Key_Home)
    assert field.cursorPosition() == 0, "Home must keep moving the caret"
    _key(field, Qt.Key.Key_End)
    assert field.cursorPosition() == len(field.text())


# -- 3. Left returns to the field; past its edge it leaves -------------------


def test_left_returns_to_the_field(card):
    field = card.field
    target = _target_in(card.section, field)
    _right(field)
    assert target.is_active() is True

    _key(field, Qt.Key.Key_Left)

    assert target.is_active() is False, "Left stayed on the gutter"
    assert field.stepGutterFocused() is False
    assert QApplication.focusWidget() is field
    assert field.stepFieldLit() is False


def test_a_second_left_at_the_caret_edge_leaves_the_control(qapp, qtbot):
    """The row is ``[left button, field, gutter]``: Left returns, then exits."""
    field = _field(SpinBox, 1)
    row = QWidget()
    row.resize(340, 40)
    qtbot.addWidget(row)
    layout = QHBoxLayout(row)
    left = QPushButton("left")
    layout.addWidget(left)
    layout.addWidget(field)
    row.show()
    qtbot.waitExposed(row)
    QApplication.processEvents()

    field.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    field.setCursorPosition(len(field.text()))

    section = ToolbarRowsSection(lambda: [row], tag="step-gutter-row")
    manager = NavigationManager.get_instance()
    manager.register(row, section)
    QApplication.processEvents()
    try:
        assert _target_in(section, field).name == "step-gutter"

        _right(field)
        assert field.stepGutterFocused() is True
        _key(field, Qt.Key.Key_Left)
        assert field.stepGutterFocused() is False
        assert QApplication.focusWidget() is field

        field.setCursorPosition(0)
        _key(field, Qt.Key.Key_Left)
        assert QApplication.focusWidget() is left, "Left at the caret edge did not leave the control"
    finally:
        manager.unregister(row)
        row.close()
        field.close()


# -- 4. Up/Down from the FIELD still leave the whole control -----------------


def test_up_and_down_from_the_field_still_leave_the_control(card):
    field = card.field
    assert field.stepGutterFocused() is False

    _key(field, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is card.below, "Down did not leave the spin control"
    assert field.stepGutterFocused() is False

    _key(card.below, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is field
    assert field.stepGutterFocused() is False

    _key(field, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is card.above, "Up did not leave the spin control"


# -- 5. the mouse is unchanged ------------------------------------------------


def test_a_mouse_press_on_an_arrow_does_not_take_the_keyboard_target(card):
    field = card.field
    field.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    before = field.value()

    QTest.mouseClick(
        field,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        field._up_button_rect().center(),
    )
    QApplication.processEvents()

    assert field.value() == before + card.step
    assert QApplication.focusWidget() is field, "the mouse press moved focus onto an arrow"
    assert field.findChildren(StepButton) == []
    assert field.stepFieldLit() is True, "the pointer press must keep lighting the field"
    assert field.stepGutterFocused() is False, "the pointer light became a keyboard target"
