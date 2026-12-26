"""Parity for ProgressBar centred caption elision and shared painter."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRect, Qt

from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.ui.widgets.atomic.progress_bar import ProgressBar
from sli_ui_toolkit.ui.widgets.helpers import resolve_token
from sli_ui_toolkit.ui.widgets.text.elide import elide_to_width
from sli_ui_toolkit.ui.widgets.text.plain import text_advance
from tests._raster_parity import pixel_parity_reason
from tests.w4_label_parity import (
    assert_ink_matches_reference,
    grab,
    light_theme,  # noqa: F401
    ui_scale,  # noqa: F401
)

TEXT = "42% complete"


def _pair(*, width=200, height=22):
    bar = ProgressBar(value=42, text=TEXT)
    blank = ProgressBar(value=42, text=None)
    for w in (bar, blank):
        w.setFixedSize(width, height)
    grab(bar)
    grab(blank)
    return bar, blank


def test_size_hint_and_text_presence(light_theme, ui_scale):  # noqa: F811
    plain = ProgressBar(value=42)
    labelled = ProgressBar(value=42, text=TEXT)
    assert labelled.sizeHint().height() >= plain.sizeHint().height()
    assert labelled.sizeHint().width() == scaled_px(ProgressBar.HINT_WIDTH)
    assert labelled.minimumSizeHint().width() == scaled_px(24)


def _shown(bar: ProgressBar) -> str:
    """Text the bar actually paints: elided to int(track rect width) - 4."""
    return elide_to_width(
        TEXT, bar.font(), max(0, int(bar._track_rect().width()) - 4)
    )[0]


def test_centred_label_ink_matches_shared_painter(light_theme, ui_scale):  # noqa: F811
    # A wider DirectWrite font elides "42% complete" at the fixed 200 px width
    # (measured "'42% compl�'"). Derive the width from the label's own advance
    # so the non-elision premise holds on every host font.
    probe = ProgressBar(value=42, text=TEXT)
    width = max(200, int(text_advance(probe.font(), TEXT)) + 16)
    bar, blank = _pair(width=width)
    region = QRect(0, 0, bar.width(), bar.height())
    shown = _shown(bar)
    assert shown == TEXT
    reason = pixel_parity_reason(
        "centred label ink bounds differ on DirectWrite (measured 2026-12-26)"
    )
    if reason:
        pytest.skip(reason)
    assert_ink_matches_reference(
        bar, blank, shown, bar.font(),
        resolve_token(bar, "progress.text"), Qt.AlignmentFlag.AlignCenter,
        region=region,
    )


def test_narrow_label_elides_with_shared_helper(light_theme, ui_scale):  # noqa: F811
    bar, blank = _pair(width=44)
    region = QRect(0, 0, bar.width(), bar.height())
    shown = _shown(bar)
    assert shown != TEXT and shown.endswith("…")
    assert_ink_matches_reference(
        bar, blank, shown, bar.font(),
        resolve_token(bar, "progress.text"), Qt.AlignmentFlag.AlignCenter,
        region=region,
    )


def test_size_hint_follows_ui_scale(light_theme):  # noqa: F811
    scale = UiScale.get_instance()
    original = scale.factor()
    try:
        scale.set_factor(1.0)
        h1 = ProgressBar(text=TEXT).sizeHint()
        scale.set_factor(1.5)
        h15 = ProgressBar(text=TEXT).sizeHint()
    finally:
        scale.set_factor(original)
    assert h15.width() > h1.width()
    assert h15.height() > h1.height()
