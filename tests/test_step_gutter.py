"""The ▲/▼ gutter is part of ONE control, not a stack of little stops.

Owner report, 2026-12-04 (the deck's "Upscale Scale" row in REAL Video En-
hancer): the field's bottom underline ran under the whole widget including the
gutter; a step press changed the number but left the field looking dead; and
keyboard navigation treated the two arrows as two stops of their own, so
Up/Down from the field walked INTO the control ("мапинг думает что это
композиция по вертикали") instead of leaving it.

Three answers, one per symptom:

* the underline stops where the gutter starts — the same ``_step_gutter_width()``
  the text margins and the button rects already use, clipped rather than
  re-shaped so the widget (and its border) keeps its full rect;
* a step press paints the FOCUSED underline of the field's own family
  (``_underline_active``), without claiming keyboard focus — the lit state is
  pointer-scoped and cleared on Leave / disable;
* ▲/▼ are ``NoFocus`` (not in the tab chain, invisible to every row scanner),
  the control is ONE canonical focus stop with a declared painted sub-target,
  and Up/Down therefore leave it.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget
from PySide6.QtTest import QTest
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT
from sli_ui_toolkit.managers import (
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)
from sli_ui_toolkit.ui.managers.nav_rows import accepts_keyboard_focus
from sli_ui_toolkit.ui.managers.navigation_model import _declared_sub_targets
from sli_ui_toolkit.ui.managers.theme_manager import ThemeManager
from sli_ui_toolkit.ui.widgets.atomic._step_buttons import StepButton
from sli_ui_toolkit.widgets import DoubleSpinBox, SpinBox, Stepper, TimeLineEdit

FIELD_W = 220
FIELD_H = 29


@pytest.fixture
def light_theme(qapp):
    """The shipped light palette, so the underline tokens resolve to real colours."""
    tm = ThemeManager.get_instance()
    tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    tm.set_theme("light")
    return tm


def _field(cls=SpinBox, *, show: bool = True, value: int = 2):
    field = cls(show_step_buttons=show, field_height=FIELD_H)
    field.setRange(0, 10)
    field.setValue(value)
    field.resize(FIELD_W, FIELD_H)
    field.show()
    QApplication.processEvents()
    # A lone widget takes focus on show; the trim must hold in both states, so
    # the unfocused case is stated explicitly instead of inherited from the OS.
    field.clearFocus()
    QApplication.processEvents()
    return field


def _pixels_of_colour(image, colour_name: str) -> list[tuple[int, int]]:
    hits: list[tuple[int, int]] = []
    for y in range(image.height()):
        for x in range(image.width()):
            if image.pixelColor(x, y).name() == colour_name:
                hits.append((x, y))
    return hits


def _line_end_x(image, colour_name: str, *, rows: range) -> int | None:
    """Rightmost lit pixel of the field's bottom line, scanning only *rows*."""
    ends = [x for (x, y) in _pixels_of_colour(image, colour_name) if y in rows]
    return max(ends) if ends else None


def _line_start_x(image, colour_name: str, *, rows: range) -> int | None:
    starts = [x for (x, y) in _pixels_of_colour(image, colour_name) if y in rows]
    return min(starts) if starts else None


# -- 1. the underline stops at the gutter ----------------------------------


@pytest.mark.parametrize(
    ("cls", "layout_name"),
    [(SpinBox, "vertical"), (Stepper, "horizontal")],
)
def test_the_underline_stops_at_the_gutter_edge(qapp, light_theme, cls, layout_name):
    """The line's last lit pixel sits at the gutter's left edge, not the widget's.

    A pixel proof, not a geometry one: the gutter is 20 px (``SpinBox``) or
    44 px (``Stepper``) wide, and the line has to end one pixel before it. Both
    statuses are checked because a disabled field paints a different token — it
    must be cut in the same place.
    """
    field = _field(cls)
    gutter_left = FIELD_W - field._step_gutter_width()
    assert field._step_gutter_width() > 0, f"{layout_name}: the gutter must be visible for this test"
    bottom_rows = range(FIELD_H - 3, FIELD_H)
    assert field._underline_trim_right() == FIELD_W - field._button_area_rect().left()

    # Enabled, unfocused: the family's plain underline token.
    plain = light_theme.try_get_color("input.underline").name()
    image = field.grab().toImage()
    end = _line_end_x(image, plain, rows=bottom_rows)
    assert end is not None, "no underline painted at all"
    assert end <= gutter_left - 1, f"the underline runs {(gutter_left - end)} px into the {layout_name} gutter"
    assert end >= gutter_left - 3, f"the underline stops {gutter_left - end} px short of the gutter"
    # Nothing of the line colour is left under the gutter.
    assert all(x < gutter_left for (x, _y) in _pixels_of_colour(image, plain))

    # Disabled: a dimmer token, trimmed the same way.
    field.setEnabled(False)
    QApplication.processEvents()
    dim = light_theme.try_get_color("input.underline.disabled").name()
    disabled_image = field.grab().toImage()
    disabled_end = _line_end_x(disabled_image, dim, rows=bottom_rows)
    assert disabled_end is not None, "no disabled underline painted"
    assert disabled_end <= gutter_left - 1, "the disabled underline still runs under the gutter"
    assert disabled_end >= gutter_left - 3, "the disabled underline is cut short of the gutter"
    assert all(x < gutter_left for (x, _y) in _pixels_of_colour(disabled_image, dim))

    # The widget itself was not shrunk: its left edge is untouched.
    assert _line_start_x(image, plain, rows=bottom_rows) == _line_start_x(
        disabled_image, dim, rows=bottom_rows
    )
    field.close()


def test_a_gutterless_field_keeps_a_full_width_underline(qapp, light_theme):
    """The trim is a gutter rule, not a new default: a plain field still spans itself."""
    field = _field(SpinBox, show=False)
    assert field._step_gutter_width() == 0
    assert field._underline_trim_right() == 0

    plain = light_theme.try_get_color("input.underline").name()
    image = field.grab().toImage()
    end = _line_end_x(image, plain, rows=range(FIELD_H - 3, FIELD_H))
    assert end is not None
    assert end > FIELD_W - 10, "a plain field's line must still reach its own right corner"
    field.close()


# -- 2. a step press lights the field --------------------------------------


def test_a_step_press_lights_the_field_like_focus_does(qapp, light_theme):
    """▲/▼ change the value AND light the field, without claiming keyboard focus.

    The state reused is the field's own focused underline (``input.underline.
    focused``), gated by the press instead of ``hasFocus()`` — so no keyboard
    focus is taken, no focus ring appears on any other widget, and the control
    keeps the "mouse focus is not keyboard modality" rule.
    """
    field = _field(SpinBox)
    holder = QPushButton("holder")
    container = QWidget()
    layout = QVBoxLayout(container)
    layout.addWidget(holder)
    layout.addWidget(field)
    container.resize(240, 160)
    container.show()
    QApplication.processEvents()
    holder.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    assert field.hasFocus() is False
    gutter_left = FIELD_W - field._step_gutter_width()
    bottom_rows = range(FIELD_H - 3, FIELD_H)
    plain = light_theme.try_get_color("input.underline").name()
    lit = light_theme.try_get_color("input.underline.focused").name()

    idle = field.grab().toImage()
    assert field.stepFieldLit() is False
    assert _line_end_x(idle, lit, rows=bottom_rows) is None, "the idle field is already lit"

    reasons: list[Qt.FocusReason] = []

    class _FocusWatch(QObject):
        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.FocusIn:
                reasons.append(event.reason())
            return False

    watch = _FocusWatch()
    field.installEventFilter(watch)
    QTest.mouseClick(
        field,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        field._up_button_rect().center(),
    )
    QApplication.processEvents()
    field.removeEventFilter(watch)

    assert field.value() == 3, "the press must still step the value"
    assert field.stepFieldLit() is True, "a step press leaves the field looking unfocused"
    # Whatever focus the click grants is MOUSE focus, so no keyboard ring is raised
    # on this or any other widget (the NavigationManager policy the report protects).
    assert all(reason == Qt.FocusReason.MouseFocusReason for reason in reasons), reasons

    pressed = field.grab().toImage()
    lit_pixels = _pixels_of_colour(pressed, lit)
    assert lit_pixels, "the field did not paint its active underline"
    # ... and the lit line is trimmed like every other state.
    assert max(x for (x, _y) in lit_pixels) <= gutter_left - 1
    assert not any(x >= gutter_left for (x, _y) in lit_pixels)

    # The light is the field's OWN state, not a side effect of focus: dropping the
    # focus the click granted leaves it lit.
    field.clearFocus()
    QApplication.processEvents()
    assert field.hasFocus() is False
    assert field.stepFieldLit() is True, "the lit state turned out to be focus in disguise"
    assert _pixels_of_colour(field.grab().toImage(), lit), "the underline went dark with the focus"

    # The pointer leaving the control ends the light (it is not a sticky state).
    QApplication.sendEvent(field, QEvent(QEvent.Type.Leave))
    QApplication.processEvents()
    assert field.stepFieldLit() is False
    assert _pixels_of_colour(field.grab().toImage(), lit) == [], "the light survived the pointer leaving"

    # ... and so does disabling the field.
    QTest.mouseClick(
        field,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        field._down_button_rect().center(),
    )
    QApplication.processEvents()
    assert field.stepFieldLit() is True
    field.setEnabled(False)
    QApplication.processEvents()
    assert field.stepFieldLit() is False, "a disabled field must not keep the active look"
    container.close()
    field.close()


# -- 3. the gutter is one nav stop ----------------------------------------


def test_the_arrows_are_not_separate_focus_stops(qapp):
    """Neither arrow carries ``TabFocus``, so no row scanner can land on it."""
    field = _field(SpinBox)

    # The arrows are painted ink: there is no child widget to be a focus stop.
    assert field.findChildren(StepButton) == []
    stops = [child for child in field.findChildren(QWidget) if accepts_keyboard_focus(child)]
    assert stops == [], f"a step arrow is still a keyboard stop: {stops}"

    # ... and the gutter is one declared canonical sub-target, not a row.
    subs = _declared_sub_targets(NavigationControl(field))
    assert [sub.name for sub in subs] == ["step-gutter"]
    assert subs[0].widget is field
    field.close()


def _row_container(field):
    """A vertical stack the way a deck card holds its rows: above / field / below."""
    container = QWidget()
    layout = QVBoxLayout(container)
    above = QPushButton("above")
    below = QPushButton("below")
    layout.addWidget(above)
    layout.addWidget(field)
    layout.addWidget(below)
    container.resize(240, 160)
    container.show()
    QApplication.processEvents()
    NavigationManager.get_instance().declare_surface(
        container,
        [
            NavigationRegion(
                layout="rows",
                rows=[
                    [NavigationControl(above)],
                    [NavigationControl(field)],
                    [NavigationControl(below)],
                ],
            )
        ],
        kind="base",
    )
    return container, above, below


def test_right_from_the_field_reaches_the_gutter_as_one_stop(qapp):
    """The gutter is the field's own right part — one stop, never a second landing.

    Right on the field stays on the control (its arrow keys are caret movement,
    the typed-field contract); the gutter comes in the same control's row. What
    must NOT happen is a landing on an arrow: there is no such stop.
    """
    field = _field(SpinBox)
    container, _above, _below = _row_container(field)
    field.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    field.setCursorPosition(len(field.text()))
    QTest.keyClick(field, Qt.Key.Key_Right)
    QApplication.processEvents()
    focus = QApplication.focusWidget()
    assert focus is field, "Right left the single stop for a gutter that is not a stop of its own"
    assert field.stepGutterFocused() is True
    assert field.findChildren(StepButton) == []
    container.close()
    field.close()


def test_up_and_down_from_the_field_leave_the_whole_control(qapp):
    """Up/Down walk the rows around the control; they never land inside it."""
    field = _field(SpinBox)
    container, above, below = _row_container(field)
    field.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()

    QTest.keyClick(field, Qt.Key.Key_Down)
    QApplication.processEvents()
    assert QApplication.focusWidget() is below, "Down did not leave the spin control"

    QTest.keyClick(below, Qt.Key.Key_Up)
    QApplication.processEvents()
    assert QApplication.focusWidget() is field

    QTest.keyClick(field, Qt.Key.Key_Up)
    QApplication.processEvents()
    assert QApplication.focusWidget() is above, "Up did not leave the spin control"

    assert field.findChildren(StepButton) == []
    container.close()
    field.close()


def test_the_deck_style_leaf_scan_sees_one_control(qapp):
    """The deck's row model (`focusable leaves, sorted by y`) stops splitting the control.

    That scan is what turned a vertical gutter into TWO rows — ▲ above ▼ — so it
    is asserted here directly instead of through a whole deck build.
    """
    field = _field(SpinBox)
    container, _above, _below = _row_container(field)
    QApplication.processEvents()

    leaves = [
        child
        for child in container.findChildren(QWidget)
        if accepts_keyboard_focus(child) and child.isVisible()
    ]
    assert field in leaves
    assert field.findChildren(StepButton) == []
    assert leaves.count(field) == 1
    container.close()
    field.close()


def test_the_stepper_keeps_its_keyboard_and_arrow_extras(qapp):
    """Unchanged by the one-stop rule: PageUp/PageDown step, the wide gauge stays."""
    stepper = Stepper(default_value=3, step=2)
    stepper.setRange(0, 10)
    stepper.resize(160, FIELD_H)
    stepper.show()
    QApplication.processEvents()
    NavigationManager.get_instance().declare_surface(
        stepper,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(stepper)]],
                edges={
                    "up": "yield",
                    "down": "yield",
                    "left": "yield",
                    "right": "yield",
                },
            )
        ],
        kind="base",
    )
    stepper.setFocus()
    QApplication.processEvents()

    QTest.keyClick(stepper, Qt.Key.Key_PageUp)
    assert stepper.value() == 5, "PageUp must still step by the stepper's own step"
    QTest.keyClick(stepper, Qt.Key.Key_PageDown)
    assert stepper.value() == 3

    assert stepper._up_button_rect().left() == FIELD_W - 44 or stepper._step_gutter_width() == 44
    assert stepper._down_button_rect().left() > stepper._up_button_rect().left()
    stepper.close()


@pytest.mark.parametrize("cls", [SpinBox, DoubleSpinBox, TimeLineEdit, Stepper])
def test_default_host_builds_no_stepbutton_children(qapp, cls):
    """Every default gutter is painted ink — no host instantiates a StepButton."""
    field = cls()
    assert field.findChildren(StepButton) == []
    field.close()
