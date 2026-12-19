"""ConsoleView — where a row breaks: on a natural point, never mid-token when a natural point exists.

Owner report (2026-11-28): a TensorRT engine name arrived as one token and the hand-rolled painter chopped it into
``..._opt-:`` / ``tiling-...`` / ``...dev16.e`` / ``gine.``.

The painter is gone: the rows now come from the text engine (`QTextLayout` with `WordWrap`), so this file pins the
BEHAVIOUR the owner asked for instead of our own span arithmetic - every break lands right after a space or after one
of ``- / \\ . : , ;``, the rows cover the source exactly, and no row is empty. Measured on the engine at 140/200/300/462
px (see the module's history): ``/models/tensorrt/`` | ``rtdetr-l_opt-`` | ``b4_tiling-`` | ``dev16.engine  the `` - the
breaks fall on `/` and `-`, which is what a reader expects from a path.
"""

from __future__ import annotations

import re

from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import QApplication
import pytest

from sli_ui_toolkit.ui.widgets.composite.console_view import ConsoleView

_ENGINE = "/models/tensorrt/rtdetr-l_opt-b4_tiling-dev16.engine"
_SENTENCE = "the quick brown fox jumps over the lazy dog again and again"

#: The characters a break may follow when a row has no space to break at.
_SOFT = set("-/\\.,:;")


@pytest.fixture()
def qapp():
    return QApplication.instance() or QApplication([])


def _rows(qapp, text: str, width: int) -> list[str]:
    """The rows the real widget produces for `text` at `width` px."""
    view = ConsoleView()
    view.resize(width, 420)
    view.show()
    for _ in range(3):
        qapp.processEvents()
    view.setPlainText(text)
    for _ in range(3):
        qapp.processEvents()
    rows = [line.text for line in view.visual_lines()]
    view.deleteLater()
    qapp.processEvents()
    return rows


#: A run of non-soft characters plus the soft character that may end a row.
# `_` is NOT a break point for Qt's word-wrap engine (nor for readers): the
# token "b4_tiling-" stays together. Treating it as soft split one 120 px
# token into two 108 px pieces and hid the Windows width overflow from the skip.
_SOFT_SEGMENT = re.compile(r"[^-/\\.,:; ]*[-/\\.,:;]?")


def _widest_soft_segment(text: str, font) -> float:
    """Width of the widest piece a row may legitimately end on.

    If the font is so wide that one such piece does not fit a row, the engine
    has no soft point to break at and must cut mid-token - the contract below
    cannot hold at that width (measured Windows 11 / PySide6 6.8 at 140 px:
    ``b4_tiling-`` did not fit and the row broke after ``g``).
    """
    metrics = QFontMetricsF(font)
    return max(
        (metrics.horizontalAdvance(segment) for segment in _SOFT_SEGMENT.findall(text) if segment),
        default=0.0,
    )


def _assert_natural_breaks(text: str, rows: list[str]) -> None:
    """Every break follows a space or a soft point; the rows rebuild the source."""
    assert rows, "a line always yields at least one row"
    assert "".join(rows) == text, "the rows must cover the source exactly"
    for row, following in zip(rows, rows[1:]):
        assert row, "no row may be empty"
        assert row[-1] in _SOFT or row[-1] == " ", (
            f"the row broke after {row[-1]!r} (…{row[-12:]!r} | {following[:12]!r}…): a break belongs after a space or "
            f"one of {''.join(sorted(_SOFT))}")


@pytest.mark.parametrize("width", [140, 200, 300])
def test_an_engine_path_breaks_on_its_own_separators(qapp, width):
    """The widths where the path does not fit; at 462 it fits on one row, which proves nothing about breaks."""
    probe = ConsoleView()
    probe.resize(width, 420)
    probe.show()
    try:
        probe.setPlainText(_ENGINE)
        for _ in range(3):
            qapp.processEvents()
        # Measure against the SHOWN view's resolved font and wrap width: before
        # show the layout width can differ by the scrollbar reserve, and on
        # Windows the 120 px "b4_tiling-" segment then slipped past the skip
        # while the real layout only had 118 px.
        widest = _widest_soft_segment(_ENGINE, probe._font)
        capacity = probe._wrap_width if probe._wrap_width is not None else probe._content_width()
    finally:
        probe.deleteLater()
        qapp.processEvents()
    if widest > capacity:
        pytest.skip(
            f"this host's font makes the shortest legitimate row wider than the "
            f"body ({widest:.0f} px for one soft segment vs {capacity} px at "
            f"{width} px), so no wrap can end every row on a soft point; a font "
            f"whose soft segments fit restores the check"
        )
    rows = _rows(qapp, _ENGINE, width)
    _assert_natural_breaks(_ENGINE, rows)
    assert len(rows) > 1, f"the path must not fit at {width} px - the test would prove nothing"


@pytest.mark.parametrize("width", [140, 200, 300])
def test_a_sentence_breaks_only_at_its_spaces(qapp, width):
    rows = _rows(qapp, _SENTENCE, width)
    assert "".join(rows) == _SENTENCE
    for row, following in zip(rows, rows[1:]):
        assert row.endswith(" "), f"{row!r} | {following!r}: a sentence breaks at a space, not inside a word"


def test_a_path_and_a_sentence_together_still_cover_the_source(qapp):
    text = f"{_ENGINE}  {_SENTENCE}"
    rows = _rows(qapp, text, 200)
    _assert_natural_breaks(text, rows)


def test_a_token_without_any_separator_is_still_cut_and_covered(qapp):
    """A wall of one character has no natural point - the engine still has to emit it, in order, without loss."""
    text = "x" * 400
    rows = _rows(qapp, text, 200)
    assert "".join(rows) == text
    assert all(rows), "no empty row"
    assert len(rows) > 1
