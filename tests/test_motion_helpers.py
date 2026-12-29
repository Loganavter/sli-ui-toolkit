"""Tests for the generic animation-duration helpers."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QStyle

from sli_ui_toolkit.ui.widgets.helpers import motion
from sli_ui_toolkit.ui.widgets.helpers.motion import (
    motion_duration_from_hint,
    motion_duration_ms,
)


@pytest.mark.parametrize("hint", [0, -1, -200])
def test_non_positive_hint_disables_animation(hint):
    assert motion_duration_from_hint(hint) == 0


def test_desktop_hint_maps_to_default_reference():
    assert motion_duration_from_hint(200) == 360


def test_default_bounds_clamp_short_and_long_hints():
    assert motion_duration_from_hint(100) == 320
    assert motion_duration_from_hint(500) == 400


def test_custom_reference_and_bounds():
    assert (
        motion_duration_from_hint(200, reference_ms=500, min_ms=100, max_ms=600)
        == 500
    )
    assert (
        motion_duration_from_hint(100, reference_ms=500, min_ms=100, max_ms=600)
        == 250
    )
    assert (
        motion_duration_from_hint(200, reference_ms=100, min_ms=320, max_ms=400)
        == 320
    )


def test_scaling_rounds_to_nearest_integer():
    # 3 * 100 / 200 = 1.5 -> 2; 7 * 100 / 200 = 3.5 -> 4.
    assert motion_duration_from_hint(3, reference_ms=100, min_ms=0, max_ms=100) == 2
    assert motion_duration_from_hint(7, reference_ms=100, min_ms=0, max_ms=100) == 4


@pytest.mark.parametrize("hint", [0, 200])
def test_inverted_bounds_raise_value_error(hint):
    with pytest.raises(ValueError):
        motion_duration_from_hint(hint, min_ms=400, max_ms=320)


def test_negative_bounds_raise_value_error():
    with pytest.raises(ValueError):
        motion_duration_from_hint(200, min_ms=-1, max_ms=100)
    with pytest.raises(ValueError):
        motion_duration_from_hint(200, min_ms=0, max_ms=-5)


def _patch_style(monkeypatch, style):
    class _FakeApplication:
        @staticmethod
        def style():
            return style

    monkeypatch.setattr(motion, "QApplication", _FakeApplication)


def test_motion_duration_ms_reads_the_style_hint(monkeypatch):
    seen = []

    class _Style:
        def styleHint(self, which):
            seen.append(which)
            return 100

    _patch_style(monkeypatch, _Style())
    assert motion_duration_ms() == 320
    assert seen == [QStyle.StyleHint.SH_Widget_Animation_Duration]


def test_motion_duration_ms_honours_disabled_hint_and_custom_budget(monkeypatch):
    class _Style:
        def __init__(self, hint):
            self._hint = hint

        def styleHint(self, which):
            return self._hint

    _patch_style(monkeypatch, _Style(0))
    assert motion_duration_ms() == 0

    _patch_style(monkeypatch, _Style(200))
    assert motion_duration_ms(reference_ms=500, min_ms=100, max_ms=600) == 500


def test_motion_duration_ms_falls_back_when_style_raises(monkeypatch):
    class _BrokenApplication:
        @staticmethod
        def style():
            raise RuntimeError("no style")

    monkeypatch.setattr(motion, "QApplication", _BrokenApplication)
    assert motion_duration_ms() == 360


def test_motion_duration_ms_falls_back_when_hint_raises(monkeypatch):
    class _BrokenStyle:
        def styleHint(self, which):
            raise RuntimeError("no hint")

    _patch_style(monkeypatch, _BrokenStyle())
    assert motion_duration_ms() == 360


def test_motion_duration_ms_with_live_style_is_bounded(qapp):
    duration = motion_duration_ms()
    assert duration == 0 or 320 <= duration <= 400
