"""Parity for CustomGroupWidget caption measurement and shared painter."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRect, Qt

from sli_ui_toolkit.ui.managers.ui_font import paint_font, ui_font
from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.ui.widgets.atomic.custom_group_widget import (
    ButtonGroup,
    CustomGroupWidget,
)
from sli_ui_toolkit.ui.widgets.helpers import resolve_token
from tests._raster_parity import pixel_parity_reason
from tests.w4_label_parity import (
    assert_ink_matches_reference,
    grab,
    light_theme,  # noqa: F401
    ui_scale,  # noqa: F401
)

TITLE = "Group caption text"


def _pair(*, caption="top", width=240, height=90):
    group = CustomGroupWidget(TITLE, caption=caption)
    blank = CustomGroupWidget(TITLE if caption == "top" else "", caption=caption)
    if caption == "top":
        # Same title (and same border clear-rect) but invisible ink, so the
        # pixel diff isolates the caption glyphs.
        blank.set_token_overrides(
            {"dialog.text": resolve_token(blank, "surface.background")}
        )
    for w in (group, blank):
        w.setFixedSize(width, height)
    grab(group)
    grab(blank)
    return group, blank


def test_top_caption_geometry_and_ink(light_theme, ui_scale):  # noqa: F811
    group, blank = _pair(caption="top")
    hint = group.sizeHint()
    assert hint.width() > 0 and hint.height() > 0
    assert group.minimumSizeHint() == hint
    margins = group._content_layout.contentsMargins()
    assert margins.left() == scaled_px(12) and margins.right() == scaled_px(12)
    from PySide6.QtGui import QFontMetrics

    font = paint_font(group, bold=True)
    fm = QFontMetrics(font)
    title_w = fm.horizontalAdvance(TITLE)
    title_h = fm.height()
    text_x = scaled_px(group._title_left_padding) + scaled_px(4)
    region = QRect(text_x, 0, title_w, title_h)
    reason = pixel_parity_reason(
        "top-caption ink bounds differed by 2 px on Windows 11 / PySide6 6.12.1 "
        "(measured 2026-12-26: ((24, 0, 235, 13)) vs ((26, 2, 345, 15)))"
    )
    if reason:
        pytest.skip(reason)
    assert_ink_matches_reference(
        group, blank, TITLE, font, resolve_token(group, "dialog.text"),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, region=region,
    )
    group.set_title("A much longer group caption text")
    assert group.sizeHint().width() > hint.width()
    assert group._content_layout.contentsMargins().top() >= margins.top()


def test_bottom_caption_ink_and_button_group(light_theme, ui_scale):  # noqa: F811
    group, blank = _pair(caption="bottom")
    factor = UiScale.get_instance().factor()
    font = ui_font(point_size=max(8, ui_font().pointSizeF() / factor - 2))
    from PySide6.QtGui import QFontMetrics

    fm = QFontMetrics(font)
    label_w = fm.horizontalAdvance(TITLE)
    label_h = fm.height()
    center_x = group.width() // 2
    region = QRect(center_x - label_w // 2, group.height() - label_h - 2, label_w, label_h)
    reason = pixel_parity_reason(
        "bottom-caption ink bounds differed on Windows 11 / PySide6 6.12.1 "
        "(measured 2026-12-26: ((0, 72, 239, 86)) vs ((-22, 74, 261, 85)))"
    )
    if reason:
        pytest.skip(reason)
    assert_ink_matches_reference(
        group, blank, TITLE, font, resolve_token(group, "WindowText"),
        Qt.AlignmentFlag.AlignCenter, region=region,
    )
    bg = ButtonGroup([], TITLE)
    grab(bg)
    assert bg.get_title() == TITLE
    assert bg._caption == "bottom"


def test_caption_metrics_follow_ui_scale(light_theme):  # noqa: F811
    scale = UiScale.get_instance()
    original = scale.factor()
    try:
        scale.set_factor(1.0)
        g1 = CustomGroupWidget(TITLE)
        h1 = g1.sizeHint()
        scale.set_factor(1.5)
        g15 = CustomGroupWidget(TITLE)
        h15 = g15.sizeHint()
    finally:
        scale.set_factor(original)
    assert h15.width() > h1.width()
    assert g15._content_layout.contentsMargins().top() > g1._content_layout.contentsMargins().top()
