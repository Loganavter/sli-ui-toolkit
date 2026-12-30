"""The ▲/▼ gutter is entered by going RIGHT, and is still one stop.

The gutter is a canonical painted sub-target of the field's single
``NavigationControl`` (``NavigationControl.sub_targets``), not a second focus
stop and not a widget child:

* Right at the field's caret edge enters the sub-target: the field's row is
  ``[field, step-gutter]``, Qt focus stays on the field, and no arrow child
  exists.
* Up/Down while the sub-target is active step through the same ``_step`` the
  pointer handler calls (``SpinBox`` by 1, ``Stepper`` by its ``step``).
* Left returns to the field; at the left caret edge the next Left leaves the
  control as before.
* A mouse press on an arrow does not move focus and lights the pointer state
  (``stepFieldLit``), never the keyboard one (``stepGutterFocused``).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from sli_ui_toolkit.managers import (
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)
from sli_ui_toolkit.ui.managers.nav_rows import accepts_keyboard_focus
from sli_ui_toolkit.ui.managers.navigation_model import _declared_sub_targets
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


def _declare_rows(container: QWidget, rows) -> None:
    NavigationManager.get_instance().declare_surface(
        container,
        [NavigationRegion(layout="rows", rows=rows)],
        kind="base",
    )


@pytest.fixture(
    params=[("vertical", SpinBox, 1), ("horizontal", Stepper, 2)],
    ids=["spinbox-vertical", "stepper-horizontal"],
)
def card(qapp, qtbot, request):
    """A deck-style vertical stack (above / spin / below) with a canonical surface."""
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
    _declare_rows(
        container,
        [
            [NavigationControl(above)],
            [NavigationControl(field)],
            [NavigationControl(below)],
        ],
    )

    field.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    field.setCursorPosition(len(field.text()))
    try:
        yield SimpleNamespace(
            field=field,
            container=container,
            above=above,
            below=below,
            manager=NavigationManager.get_instance(),
            step=step,
        )
    finally:
        container.close()
        field.close()


def _target_in(field) -> NavigationControl:
    """The declared canonical sub-target for *field*'s gutter."""
    subs = _declared_sub_targets(NavigationControl(field))
    targets = [sub for sub in subs if sub.name == "step-gutter"]
    assert len(targets) == 1, f"the field must declare ONE gutter sub-target, got {subs}"
    return targets[0]


def _right(field) -> None:
    QTest.keyClick(field, Qt.Key.Key_Right)
    QApplication.processEvents()


def _key(field, key) -> None:
    QTest.keyClick(field, key)
    QApplication.processEvents()


# -- 1. Right enters the gutter as ONE painted sub-target -------------------


def test_right_from_the_field_lands_on_one_gutter_target(card):
    field = card.field
    target = _target_in(field)
    assert target.widget is field
    assert target.name == "step-gutter"
    assert field.stepGutterFocused() is False

    _right(field)

    assert field.stepGutterFocused() is True, "Right did not enter the gutter sub-target"
    assert QApplication.focusWidget() is field, "the gutter became a second focus stop"
    assert field.findChildren(StepButton) == []
    # Keyboard entry is not the pointer-light state.
    assert field.stepFieldLit() is False


def test_the_gutter_target_is_not_a_focus_stop(card):
    field = card.field
    assert field.findChildren(StepButton) == []
    stops = [child for child in field.findChildren(QWidget) if accepts_keyboard_focus(child)]
    assert stops == [], f"a step arrow is still a keyboard stop: {stops}"

    target = _target_in(field)
    assert isinstance(target, NavigationControl)
    assert target.widget is field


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

    QTest.mouseClick(
        field,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        field._up_button_rect().center(),
    )
    QApplication.processEvents()
    assert field.value() == before
    assert field.stepGutterFocused() is True, "a mouse step moved the keyboard target"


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
    _right(field)
    assert field.stepGutterFocused() is True

    _key(field, Qt.Key.Key_Left)

    assert field.stepGutterFocused() is False, "Left stayed on the gutter"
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
    _declare_rows(
        row,
        [[NavigationControl(left), NavigationControl(field)]],
    )

    field.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    field.setCursorPosition(len(field.text()))
    try:
        _right(field)
        assert field.stepGutterFocused() is True
        _key(field, Qt.Key.Key_Left)
        assert field.stepGutterFocused() is False
        assert QApplication.focusWidget() is field

        field.setCursorPosition(0)
        _key(field, Qt.Key.Key_Left)
        assert QApplication.focusWidget() is left, "Left at the caret edge did not leave the control"
    finally:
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
