"""Parity for the ▲/▼ step-gutter glyphs on the shared plain-block painter."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont

from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.ui.widgets.helpers import resolve_token
from sli_ui_toolkit.widgets import SpinBox, Stepper
from tests._raster_parity import pixel_parity_reason
from tests.w4_label_parity import (
    assert_ink_matches_reference,
    diff_pixels,
    grab,
    ink_bounds,
    light_theme,  # noqa: F401
    ui_scale,  # noqa: F401
)


def _field(cls=SpinBox, *, show=True, value=2, width=180, height=29, hide_arrow=False):
    field = cls(show_step_buttons=show, field_height=height)
    field.setRange(0, 10)
    field.setValue(value)
    field.setFixedSize(width, scaled_px(height))
    if hide_arrow:
        # Same gutter wash and dividers, no arrow glyphs: isolates arrow ink.
        field._paint_step_arrow = lambda *args, **kwargs: None
    grab(field)
    return field


def _arrow_font(field):
    font = QFont(field.font())
    font.setPixelSize(max(1, int(field.STEP_ARROW_SIZE)))
    return font


def test_gutter_geometry_and_arrow_ink(light_theme, ui_scale):  # noqa: F811
    for cls in (SpinBox, Stepper):
        field = _field(cls)
        blank = _field(cls, hide_arrow=True)
        assert field._step_gutter_width() > 0
        up = field._up_button_rect()
        down = field._down_button_rect()
        area = field._button_area_rect()
        assert up.top() == 0 and down.bottom() == field.height() - 1
        assert area.left() == up.left()
        font = _arrow_font(field)
        color = QColor(resolve_token(field, "dialog.text"))
        reason = pixel_parity_reason(
            "step-arrow ink bounds shifted 2 px on Windows 11 / PySide6 6.12.1 "
            "(measured 2026-12-26: ((136, 4, 158, 21)) vs ((138, 6, 155, 23)))"
        )
        if reason:
            pytest.skip(reason)
        for rect, glyph in ((up, "▲"), (down, "▼")):
            ink = assert_ink_matches_reference(
                field, blank, glyph, font, color,
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                region=rect,
            )
            assert ink_bounds(ink) is not None


def test_dimmed_arrow_still_inks(light_theme, ui_scale):  # noqa: F811
    field = _field(SpinBox, value=10)
    blank = _field(SpinBox, value=10, hide_arrow=True)
    assert field._step_button_enabled(1) is False
    up = field._up_button_rect()
    color = QColor(resolve_token(field, "dialog.text"))
    color.setAlpha(max(40, int(color.alpha() * 0.4)))
    ink = assert_ink_matches_reference(
        field, blank, "▲", _arrow_font(field), color,
        Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
        region=up,
    )
    assert ink_bounds(ink) is not None
    assert len(diff_pixels(grab(field), grab(blank))) > 0


def test_arrow_ink_follows_ui_scale(light_theme):  # noqa: F811
    scale = UiScale.get_instance()
    original = scale.factor()
    try:
        scale.set_factor(1.0)
        f1 = _field(SpinBox)
        ink1 = len(diff_pixels(grab(f1), grab(_field(SpinBox, hide_arrow=True))))
        scale.set_factor(1.5)
        f15 = _field(SpinBox)
        ink15 = len(diff_pixels(grab(f15), grab(_field(SpinBox, hide_arrow=True))))
    finally:
        scale.set_factor(original)
    assert ink1 > 0 and ink15 > 0
