"""Parity for ControlRow's shared plain-text label/hint/units painting."""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QLabel

from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.composite.control_row import ControlRow
from sli_ui_toolkit.ui.widgets.helpers import resolve_token
from sli_ui_toolkit.ui.widgets.text.elide import elide_to_width
from tests.w4_label_parity import (
    assert_ink_matches_reference,
    grab,
    ink_bounds,
    light_theme,  # noqa: F401
    ui_scale,  # noqa: F401
)


def _row(**kwargs):
    return ControlRow(
        QLabel("content"),
        label="Resolution scale factor",
        hint="Higher values sharpen edges",
        units="px",
        **kwargs,
    )


def test_vertical_geometry_and_part_rects(light_theme, ui_scale):  # noqa: F811
    row = _row()
    row.resize(260, 120)
    grab(row)  # resizeEvent settles on show
    hint = row.sizeHint()
    assert hint.width() > 0 and hint.height() > 0
    label_rect = row.label.geometry()
    control_rect = row.control().geometry()
    hint_rect = row.hint.geometry()
    units_rect = row.units.geometry()
    assert label_rect.left() == 0 and label_rect.width() == 260
    assert control_rect.top() == label_rect.top() + label_rect.height() + ControlRow.ROW_SPACING
    assert units_rect.top() == control_rect.top()
    assert hint_rect.top() == control_rect.top() + control_rect.height() + ControlRow.ROW_SPACING
    assert row.label.sizeHint().width() > 0
    assert row.minimumSizeHint() == hint


def test_horizontal_label_column_and_units(light_theme, ui_scale):  # noqa: F811
    row = _row(orientation="horizontal")
    row.resize(300, 60)
    grab(row)
    column = scaled_px(ControlRow.LABEL_COLUMN_WIDTH)
    assert row.label.geometry() == QRect(0, 0, column, row.control().geometry().height())
    assert row.control().geometry().x() == column + ControlRow.LABEL_SPACING
    assert row.units.geometry().right() == 299


def test_painted_label_matches_shared_painter(light_theme, ui_scale):  # noqa: F811
    row = _row()
    row.resize(260, 120)
    grab(row)  # resizeEvent settles the painted part rects on show
    blank = _row()
    blank.set_label("")
    blank.set_hint("")
    blank.set_units("")
    blank.resize(260, 120)
    grab(blank)

    font = row.label.font()
    align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
    rect = row.label.geometry()
    shown, _ = elide_to_width(row.label.text(), font, max(0, rect.width()))
    label_ink = assert_ink_matches_reference(
        row, blank, shown, font,
        resolve_token(row, "dialog.text"), align, region=rect,
    )
    assert ink_bounds(label_ink) is not None
    # Disabled label uses the palette's Disabled WindowText.
    row.setEnabled(False)
    blank.setEnabled(False)
    disabled = row.palette().color(
        QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText
    )
    assert_ink_matches_reference(
        row, blank, shown, font, disabled, align,
        region=rect,
    )


def test_narrow_width_elides_label_with_shared_helper(light_theme, ui_scale):  # noqa: F811
    row = _row()
    row.resize(90, 120)
    blank = _row()
    blank.set_label("")
    blank.set_hint("")
    blank.set_units("")
    blank.resize(90, 120)
    grab(blank)
    grab(row)
    rect = row.label.geometry()
    shown, elided = elide_to_width(
        row.label.text(), row.label.font(), max(0, rect.width())
    )
    assert elided and shown != row.label.text() and shown.endswith("…")
    align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
    assert_ink_matches_reference(
        row, blank, shown, row.label.font(),
        resolve_token(row, "dialog.text"), align, region=rect,
    )


def test_size_hint_follows_ui_scale(light_theme):  # noqa: F811
    from sli_ui_toolkit.ui.managers.ui_scale import UiScale

    scale = UiScale.get_instance()
    original = scale.factor()
    try:
        scale.set_factor(1.0)
        h1 = _row().sizeHint()
        scale.set_factor(1.5)
        h15 = _row().sizeHint()
    finally:
        scale.set_factor(original)
    assert h15.width() > h1.width()
    assert h15.height() > h1.height()
