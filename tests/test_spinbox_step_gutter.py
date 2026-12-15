"""``SpinBox``/``DoubleSpinBox`` carry Qt's ▲/▼ step gutter.

Why (2026-11-22): a host app deleted its Qt compatibility layer and builds
toolkit widgets directly. Its Designer ``QSpinBox``/``QDoubleSpinBox`` rows had
Qt's default up/down buttons; the migrated settings page showed a bare number,
so mouse stepping was gone. Measured off the host's screenshots: field height
29 px, gutter 20 px wide, arrows stacked (▲ above ▼) in one column — Qt's own
shape, not ``Stepper``'s wide side-by-side gauge.

The gutter is opt-in (``show_step_buttons=True``) so an untouched ``SpinBox``
keeps the geometry and behaviour it always had.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT
from sli_ui_toolkit.ui.managers.theme_manager import ThemeManager
from sli_ui_toolkit.ui.widgets.atomic._step_buttons import StepButton
from sli_ui_toolkit.widgets import DoubleSpinBox, SpinBox, Stepper

HOST_FIELD_HEIGHT = 29
HOST_GUTTER_WIDTH = 20


def _host_field(**kwargs) -> DoubleSpinBox:
    """A ``DoubleSpinBox`` shaped like the host's migrated Designer row."""
    field = DoubleSpinBox(
        show_step_buttons=True,
        field_height=HOST_FIELD_HEIGHT,
        step_button_width=HOST_GUTTER_WIDTH,
        **kwargs,
    )
    field.setRange(0.0, 10.0)
    field.setSingleStep(0.5)
    field.setValue(2.0)
    field.resize(field.sizeHint().width(), field.sizeHint().height())
    field.show()
    return field


def _click_arrow(field, up: bool) -> None:
    """Click the gutter the way the mouse does: at the arrow's own centre.

    The arrows are painted ink now, not child widgets — the press is delivered
    to the host at the same ``_up_button_rect`` / ``_down_button_rect`` geometry
    the paint path uses.
    """
    rect = field._up_button_rect() if up else field._down_button_rect()
    QTest.mouseClick(
        field,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        rect.center(),
    )


# -- geometry ---------------------------------------------------------------


def test_the_host_numbers_are_reachable_by_constructor(qapp):
    field = _host_field()

    assert field.height() == HOST_FIELD_HEIGHT
    assert field._step_gutter_width() == HOST_GUTTER_WIDTH
    assert field.stepButtonsVisible() is True

    field.close()


def test_the_two_arrows_are_stacked_in_one_right_hand_column(qapp):
    field = _host_field()

    up = field._up_button_rect()
    down = field._down_button_rect()

    assert up.left() == down.left() == field.width() - HOST_GUTTER_WIDTH
    assert up.right() == field.width() - 1
    assert up.bottom() < down.top(), "the up arrow must sit above the down arrow"
    assert up.intersected(down).isEmpty()
    assert up.top() == 0 and down.bottom() == field.height() - 1

    field.close()


def test_the_text_area_shrinks_by_exactly_the_gutter(qapp):
    def build(show: bool) -> DoubleSpinBox:
        field = DoubleSpinBox(
            default_value=2.0,
            show_step_buttons=show,
            field_height=HOST_FIELD_HEIGHT,
            step_button_width=HOST_GUTTER_WIDTH,
        )
        field.setRange(0.0, 10.0)
        field.setSingleStep(0.5)
        field.setValue(2.0)
        return field

    plain = build(False)
    gutter = build(True)

    assert plain._step_gutter_width() == 0
    assert gutter.textMargins().right() - plain.textMargins().right() == HOST_GUTTER_WIDTH
    assert plain.textMargins().left() == gutter.textMargins().left()
    assert gutter.sizeHint().width() - plain.sizeHint().width() == HOST_GUTTER_WIDTH

    plain.close()
    gutter.close()


def test_hiding_the_gutter_leaves_a_plain_field(qapp):
    field = _host_field()

    field.setStepButtonsVisible(False)

    assert field._step_gutter_width() == 0
    # The gutter is ink in the host's paint path — hiding it removes no child widgets.
    assert field.findChildren(StepButton) == []

    field.close()


# -- pixels -----------------------------------------------------------------


def _rect_colors(image, rect) -> set[str]:
    return {
        image.pixelColor(x, y).name()
        for x in range(rect.left(), rect.right() + 1)
        for y in range(rect.top(), rect.bottom() + 1)
    }


def test_the_gutter_paints_two_distinct_arrow_regions(qapp):
    """A rendered field shows arrow glyphs in BOTH halves of the gutter.

    Not a full pixel-golden (the palette is host-owned): each half must contain
    at least one colour that is not its own fill, i.e. something was painted
    there — the ▲/▼ the stock control had and the bare number did not. Run
    under a REGISTERED palette so the glyph and the gutter wash both resolve
    instead of falling back to the theme-less black.
    """
    from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT
    from sli_ui_toolkit.ui.managers.theme_manager import ThemeManager

    tm = ThemeManager.get_instance()
    tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    tm.set_theme("light")

    field = _host_field()
    qapp.processEvents()

    image = field.grab().toImage()
    up_rect = field._up_button_rect()
    down_rect = field._down_button_rect()

    up_colors = _rect_colors(image, up_rect)
    down_colors = _rect_colors(image, down_rect)
    assert len(up_colors) > 1, "no ▲ glyph painted in the upper half"
    assert len(down_colors) > 1, "no ▼ glyph painted in the lower half"

    field.close()


# -- behaviour --------------------------------------------------------------


def test_clicking_the_lower_arrow_decreases_by_single_step(qapp):
    field = _host_field()
    assert field.value() == pytest.approx(2.0)

    _click_arrow(field, up=False)

    assert field.value() == pytest.approx(1.5), "the lower arrow steps DOWN by singleStep"

    field.close()


def test_clicking_the_upper_arrow_increases_by_single_step(qapp):
    field = _host_field()

    _click_arrow(field, up=True)

    assert field.value() == pytest.approx(2.5)

    field.close()


def test_an_arrow_is_disabled_at_its_bound(qapp):
    field = _host_field()

    field.setValue(10.0)
    assert field._step_button_enabled(1) is False
    assert field._step_button_enabled(-1) is True

    field.setValue(0.0)
    assert field._step_button_enabled(1) is True
    assert field._step_button_enabled(-1) is False

    field.close()


def test_the_int_variant_steps_by_one(qapp):
    field = SpinBox(default_value=4, show_step_buttons=True, field_height=HOST_FIELD_HEIGHT)
    field.setRange(0, 9)
    field.resize(field.sizeHint().width(), field.sizeHint().height())
    field.show()

    _click_arrow(field, up=False)
    assert field.value() == 3

    _click_arrow(field, up=True)
    assert field.value() == 4

    field.close()


# -- unchanged by default ---------------------------------------------------


def test_a_plain_spinbox_has_no_gutter(qapp):
    field = SpinBox(default_value=5)

    assert field.stepButtonsVisible() is False
    assert field._step_gutter_width() == 0
    assert field.textMargins().left() == field.textMargins().right()
    assert field.height() == 32

    field.close()


def test_stepper_keeps_its_wide_side_by_side_gauge(qapp):
    stepper = Stepper(default_value=3)
    stepper.setRange(1, 8)
    stepper.resize(160, 32)
    stepper.show()

    up = stepper._up_button_rect()
    down = stepper._down_button_rect()

    assert stepper._step_gutter_width() == 44, "Stepper's own gutter is unchanged"
    assert down.left() > up.left(), "Stepper keeps ▲/▼ side by side, not stacked"
    assert up.bottom() == down.bottom()

    stepper.close()


def test_a_step_field_keeps_its_text_cursor_and_an_arrow_over_the_gutter(qapp):
    """Qt's own split, and the toolkit's ``Text`` precedent: I-beam over the text, arrow over the non-text region.

    Pinning one arrow cursor over the whole field (an earlier attempt) cost the text its I-beam, so a value that is
    still edited by hand stopped looking editable (owner, 2026-11-22).
    """
    field = _host_field()
    qapp.processEvents()
    assert field.cursor().shape() == Qt.CursorShape.IBeamCursor, "the text keeps its I-beam"
    # The arrow-over-gutter cursor is the host's region rule, not a child button's.
    assert field.findChildren(StepButton) == []

    gutter_left = field._button_area_rect().left()
    QTest.mouseMove(field, QPoint(gutter_left // 2, field.height() // 2))
    qapp.processEvents()
    assert field.cursor().shape() == Qt.CursorShape.IBeamCursor

    QTest.mouseMove(field, QPoint(gutter_left + 2, field.height() // 2))
    qapp.processEvents()
    assert field.cursor().shape() == Qt.CursorShape.ArrowCursor

    field.setReadOnly(True)
    assert field.cursor().shape() == Qt.CursorShape.ArrowCursor, "a read-only field is not an editor"
    field.close()


def test_a_step_moves_the_value_the_field_can_show(qapp):
    """A whole-number field steps by whole units, so ▲ is never a press that changes nothing on screen.

    The host's migrated rows pass the adapter's fine step (``0.1``) and then pin ``decimals(0)``; with the step left at
    0.1 every press added a tenth under a text that stayed ``2`` (owner decision 2026-11-22).
    """
    field = DoubleSpinBox(show_step_buttons=True, single_step=0.1, decimals=1)
    field.setRange(1.0, 4.0)
    field.setValue(2.0)
    field.setDecimals(0)
    field.resize(field.sizeHint().width(), field.sizeHint().height())
    field.show()
    qapp.processEvents()

    assert field.singleStep() == pytest.approx(1.0), "the step was raised to the shown precision"
    text_before = field.text()
    QTest.mouseClick(field, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, field._up_button_rect().center())
    qapp.processEvents()
    assert field.value() == pytest.approx(3.0)
    assert field.text() != text_before, "the press is visible on screen"

    QTest.mouseClick(field, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, field._down_button_rect().center())
    qapp.processEvents()
    assert field.value() == pytest.approx(2.0)
    field.close()


def test_a_fine_step_survives_a_field_that_shows_that_precision(qapp):
    """The guard must not coarsen a field that really shows tenths (scene-change threshold and friends)."""
    field = DoubleSpinBox(show_step_buttons=True, single_step=0.1, decimals=1)
    field.setRange(0.0, 5.0)
    field.setValue(2.0)
    field.show()
    qapp.processEvents()
    assert field.singleStep() == pytest.approx(0.1)
    QTest.mouseClick(field, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, field._up_button_rect().center())
    qapp.processEvents()
    assert field.value() == pytest.approx(2.1)
    field.close()


# -- no child StepButton widgets (the W1 refactor) --------------------------


@pytest.mark.parametrize("cls", [SpinBox, DoubleSpinBox])
def test_a_fresh_spinbox_has_no_stepbutton_children(qapp, cls):
    """The default gutter is painted ink, never two child StepButton widgets."""
    field = cls(show_step_buttons=True, field_height=HOST_FIELD_HEIGHT)
    assert field.stepButtonsVisible() is True
    assert field.findChildren(StepButton) == []
    field.close()


def test_a_disabled_bound_arrow_never_steps(qapp):
    field = _host_field()
    field.setValue(10.0)  # upper bound: ▲ is inert
    before = field.value()
    _click_arrow(field, up=True)
    qapp.processEvents()
    assert field.value() == before
    field.close()


def test_a_bound_disabled_arrow_shows_no_hover_wash(qapp):
    field = _host_field()
    field.setValue(10.0)
    QTest.mouseMove(field, field._up_button_rect().center())
    qapp.processEvents()
    assert field._step_hover_delta == 0
    field.close()


# -- scale / font change and DPR paint -------------------------------------


def _register_palettes():
    tm = ThemeManager.get_instance()
    tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    tm.set_theme("light")
    return tm


def test_font_and_scale_change_keep_both_arrows_painted(qapp):
    """A font/scale change re-derives the gutter geometry and still paints ▲/▼."""
    _register_palettes()
    field = _host_field()
    qapp.processEvents()
    assert len(_rect_colors(field.grab().toImage(), field._up_button_rect())) > 1
    assert len(_rect_colors(field.grab().toImage(), field._down_button_rect())) > 1

    font = QFont(field.font())
    font.setPixelSize(max(1, font.pixelSize() + 4))
    field.setFont(font)
    field.on_scale_changed()  # the host's scale hook re-syncs margins + geometry
    qapp.processEvents()

    assert field.findChildren(StepButton) == []
    assert field._step_gutter_width() == HOST_GUTTER_WIDTH
    assert len(_rect_colors(field.grab().toImage(), field._up_button_rect())) > 1
    assert len(_rect_colors(field.grab().toImage(), field._down_button_rect())) > 1
    field.close()


def test_gutter_paints_at_the_widget_device_ratio(qapp):
    """``grab()`` renders at the widget's live DPR and keeps the arrow glyphs.

    The paint path hands all scaling to QPainter (no manual dpr arithmetic), so
    at any device ratio the glyph occupies the same LOGICAL arrow rect.
    """
    _register_palettes()
    field = _host_field()
    qapp.processEvents()
    image = field.grab().toImage()
    ratio = float(field.devicePixelRatioF() or 1.0)
    assert image.devicePixelRatio() == pytest.approx(ratio)
    up = field._up_button_rect()
    colors = {
        image.pixelColor(int(x * ratio), int(y * ratio)).name()
        for x in range(up.left(), up.right() + 1)
        for y in range(up.top(), up.bottom() + 1)
    }
    assert len(colors) > 1, "no ▲ glyph painted at the widget's device ratio"
    field.close()
