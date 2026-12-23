"""Parity for Switch state-text geometry and shared plain-block painting."""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt

from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.ui.widgets.atomic.switch import Switch
from sli_ui_toolkit.ui.widgets.helpers import resolve_token
from tests.w4_label_parity import (
    assert_ink_matches_reference,
    grab,
    light_theme,  # noqa: F401
    ui_scale,  # noqa: F401
)


def _pair(*, checked=False, enabled=True):
    switch = Switch()
    blank = Switch()
    for w in (switch, blank):
        w.setChecked(checked)
        w.setEnabled(enabled)
        w.set_progress(1.0 if checked else 0.0)
        w.set_hover(0.0)
    blank.set_show_state_text(False)
    size = switch.sizeHint()
    for w in (switch, blank):
        w.setFixedSize(size)
    grab(switch)
    grab(blank)
    return switch, blank


def _text_rect(switch) -> QRect:
    from PySide6.QtGui import QFontMetrics

    fm = QFontMetrics(switch.font())
    track_right = scaled_px(switch.RING_GUTTER) + scaled_px(switch.TRACK_WIDTH)
    text_x = int(track_right) + scaled_px(switch.TEXT_SPACING)
    text_y = int((switch.height() + fm.ascent() - fm.descent()) / 2)
    return QRect(text_x, text_y - fm.ascent(), max(0, switch.width() - text_x), fm.height())


def test_size_hint_and_track_geometry(light_theme, ui_scale):  # noqa: F811
    switch, _ = _pair()
    hint = switch.sizeHint()
    assert hint.height() >= scaled_px(switch.TRACK_HEIGHT) + 2 * scaled_px(switch.RING_GUTTER)
    assert hint.width() > scaled_px(switch.TRACK_WIDTH) + 2 * scaled_px(switch.RING_GUTTER)
    switch.set_show_state_text(False)
    assert switch.sizeHint().width() < hint.width()
    switch.set_state_texts("Enabled", "Disabled")
    switch.set_show_state_text(True)
    assert switch.sizeHint().width() > hint.width()


def test_state_text_ink_matches_shared_painter(light_theme, ui_scale):  # noqa: F811
    for checked, enabled in ((False, True), (True, True), (False, False), (True, False)):
        switch, blank = _pair(checked=checked, enabled=enabled)
        text = switch._on_text if checked else switch._off_text
        color = resolve_token(
            switch, "switch.text.disabled" if not enabled else "switch.text"
        )
        assert_ink_matches_reference(
            switch, blank, text, switch.font(), color,
            Qt.AlignmentFlag.AlignLeft, region=_text_rect(switch),
        )


def test_size_hint_follows_ui_scale(light_theme):  # noqa: F811
    scale = UiScale.get_instance()
    original = scale.factor()
    try:
        scale.set_factor(1.0)
        h1 = Switch().sizeHint()
        scale.set_factor(1.5)
        h15 = Switch().sizeHint()
    finally:
        scale.set_factor(original)
    assert h15.width() > h1.width()
    assert h15.height() > h1.height()
