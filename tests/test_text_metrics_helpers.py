"""Offscreen contract for the shared measurement helpers in ``text/plain.py``."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QFont, QFontMetrics, QFontMetricsF

from sli_ui_toolkit.ui.managers.ui_font import measure_text_width, paint_font
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.atomic.checkbox import CheckBox
from sli_ui_toolkit.ui.widgets.atomic.radio import RadioButton
from sli_ui_toolkit.ui.widgets.atomic.switch import Switch
from sli_ui_toolkit.ui.widgets.text import plain


@pytest.fixture
def font(qapp) -> QFont:
    return QFont("DejaVu Sans", 12)


@pytest.mark.parametrize("text", ["", "Hello", "Edge Comparison", "MMMM…"])
def test_helpers_match_direct_qt(font: QFont, text: str) -> None:
    fm = QFontMetrics(font)
    fmf = QFontMetricsF(font)
    assert isinstance(plain.line_height(font), int)
    assert plain.line_height(font) == fm.height()
    assert plain.line_box(font) == (fm.ascent(), fm.descent(), fm.height())
    assert plain.text_advance(font, text) == (0 if not text else fm.horizontalAdvance(text))
    expected_width = 0 if not text else measure_text_width(fm, text)
    assert plain.measured_text_width(font, text) == expected_width
    expected_height = 0 if not text else (fm.boundingRect(text).height() or fm.height())
    assert plain.measured_text_extents(font, text) == (expected_width, expected_height)
    extents = plain.fractional_line_extents(font)
    assert extents == (fmf.height(), fmf.descent())
    assert isinstance(extents[0], float) and isinstance(extents[1], float)


def test_helper_values_are_non_degenerate(font: QFont) -> None:
    # "DejaVu Sans" is absent on the Windows runner and its fallback can have
    # uniform advances for M and i (measured 64 == 64). Pick an installed
    # proportional face so the non-degeneracy check remains meaningful there.
    from PySide6.QtGui import QFontDatabase

    families = ["DejaVu Sans", "Segoe UI", "Arial", "Liberation Sans", "Noto Sans"]
    families += [f for f in QFontDatabase.families() if f not in families]
    for family in families:
        candidate = QFont(family, 12)
        if plain.text_advance(candidate, "MMMM") > plain.text_advance(candidate, "iiii"):
            font = candidate
            break
    else:
        pytest.skip(
            "no installed proportional font with distinct M/i advances; "
            f"probed {len(families)} families on this host"
        )
    assert plain.text_advance(font, "MMMM") > plain.text_advance(font, "iiii")
    assert plain.measured_text_width(font, "Label") == plain.text_advance(font, "Label") + 8
    ascent, descent, height = plain.line_box(font)
    assert height == plain.line_height(font) and ascent > descent > 0
    assert float(height) - 1 < plain.fractional_line_extents(font)[0] <= float(height)


def test_atomic_widget_geometry_unchanged(qapp) -> None:
    check = CheckBox("Enable option")
    fm = QFontMetrics(paint_font(check))
    tw = fm.horizontalAdvance(check._text) + 10
    pad_h, pad_v = scaled_px(check.PADDING_H), scaled_px(check.PADDING_V)
    indicator, spacing = scaled_px(check.INDICATOR_SIZE), scaled_px(check.SPACING)
    expected_h = max(indicator + 2 * pad_v, fm.height() + 2 * pad_v)
    expected_w = pad_h + indicator + spacing + tw + pad_h
    assert check.sizeHint() == QSize(int(expected_w), int(expected_h))

    radio = RadioButton("Enable option")
    fm = QFontMetrics(paint_font(radio))
    tw = fm.horizontalAdvance(radio._text)
    pad_h, pad_v = scaled_px(radio.PADDING_H), scaled_px(radio.PADDING_V)
    indicator, spacing = scaled_px(radio.INDICATOR_SIZE), scaled_px(radio.SPACING)
    expected_h = max(indicator + 2 * pad_v, fm.height() + 2 * pad_v)
    expected_w = pad_h + indicator + spacing + tw + pad_h + scaled_px(4)
    assert radio.sizeHint() == QSize(int(expected_w), int(expected_h))

    switch = Switch()
    switch.set_state_texts("On", "Off")
    fm = QFontMetrics(switch.font())
    gutter = scaled_px(switch.RING_GUTTER)
    base_w = scaled_px(switch.TRACK_WIDTH) + gutter * 2
    base_h = scaled_px(switch.TRACK_HEIGHT) + gutter * 2
    text_w = max(fm.horizontalAdvance("On"), fm.horizontalAdvance("Off"))
    assert switch.sizeHint() == QSize(
        base_w + scaled_px(switch.TEXT_SPACING) + text_w,
        max(base_h, fm.height() + gutter * 2),
    )
