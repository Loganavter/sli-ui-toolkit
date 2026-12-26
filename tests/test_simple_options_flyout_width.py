"""SimpleOptionsFlyout sizes to content, not a hardcoded width floor."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.ui.widgets.composite.simple_options_flyout import SimpleOptionsFlyout
from sli_ui_toolkit.ui.widgets.text import Text


def test_populate_sizes_to_longest_label_not_180(qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 300)
    host.show()

    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)
    labels = ["RGB", "R", "SSIM"]
    flyout.populate(labels, current_index=0)

    longest_row = max(
        flyout._rows_layout.itemAt(i).widget().sizeHint().width()
        for i in range(len(labels))
    )
    margins = flyout.content_layout.contentsMargins()
    expected = longest_row + margins.left() + margins.right() + flyout.MARGIN * 2

    assert flyout.width() == expected
    assert flyout.width() < 180


def test_mode_picker_labels_stay_near_text_width(qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 300)
    host.show()

    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)
    labels = ["Off", "Highlight", "Grayscale", "Edge Comparison", "SSIM Map"]
    flyout.populate(labels, current_index=0)

    edge_row = flyout._rows_layout.itemAt(3).widget()
    label_w = edge_row.label.sizeHint().width()
    assert edge_row.findChildren(Text) == [], "the label is painted, not a child widget"
    # Outer widget includes shadow halo; opaque panel should stay close to the label.
    opaque = flyout.container.width()
    assert opaque <= label_w + 28  # row pad 16 + content margins 4 + slack
    assert flyout.width() < label_w * 1.6


def test_edge_comparison_label_is_not_elided_at_the_row_size_hint(qtbot):
    """A row sized from its own hint must fit the full label advance (no clip)."""
    from types import SimpleNamespace

    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QFontMetrics

    from sli_ui_toolkit.theme import ThemeManager
    from sli_ui_toolkit.ui.managers.ui_font import measure_text_width
    from sli_ui_toolkit.ui.widgets.composite.simple_options_flyout.row import (
        _RowLabelLayer,
    )
    from sli_ui_toolkit.ui.widgets.text.elide import elide_to_width

    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 300)
    host.show()

    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)
    labels = ["Off", "Highlight", "Grayscale", "Edge Comparison", "SSIM Map"]
    flyout.populate(labels, current_index=0)

    row = flyout._rows_layout.itemAt(3).widget()
    assert row.text == "Edge Comparison"
    font = row.label.font()
    metrics = QFontMetrics(font)
    label_hint = row.label.sizeHint()
    assert label_hint.width() == measure_text_width(metrics, "Edge Comparison")
    assert label_hint.width() > metrics.horizontalAdvance("Edge Comparison")

    row_width = row.sizeHint().width()
    assert row_width >= label_hint.width() + 2 * row._row_pad()
    inner = max(0, row_width - 2 * row._row_pad())
    shown, elided = elide_to_width("Edge Comparison", font, inner)
    assert not elided
    assert shown == "Edge Comparison" and "…" not in shown

    row.resize(row.sizeHint())
    painter = _RecordingPainter()
    ctx = SimpleNamespace(
        widget=row,
        rect=QRectF(0, 0, row_width, row.sizeHint().height()),
        painter=painter,
    )
    _RowLabelLayer().draw(ctx, ThemeManager.get_instance())
    assert painter.texts and painter.texts[-1] == "Edge Comparison"
    assert "…" not in painter.texts[-1]

    assert flyout.content_width_hint() >= row_width
    assert flyout.width() >= row_width + 2 * flyout.MARGIN


class _RecordingPainter:
    """Capture the string the label layer hands to ``drawText``."""

    def __init__(self):
        self.texts: list[str] = []

    def setFont(self, font):  # noqa: N802 - Qt spelling kept
        self.font = font

    def setPen(self, color):  # noqa: N802 - Qt spelling kept
        self.color = color

    def drawText(self, rect, flags, text):  # noqa: N802 - Qt spelling kept
        self.texts.append(text)


def test_show_below_grows_for_long_label_above_anchor(qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(500, 400)
    host.show()

    combo = QWidget(host)
    combo.setFixedSize(80, 28)
    combo.move(40, 40)
    combo.show()

    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)
    flyout.populate(["A very long interpolation mode label"], current_index=0)
    flyout.show_below(combo, exact_width_match=True)
    qtbot.wait(20)

    assert flyout.width() > 80 + flyout.MARGIN * 2


def test_show_below_match_card_width_excludes_shadow(qtbot):
    """match_card_width=True matches the opaque card (not the halo)."""
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(500, 400)
    host.show()

    anchor = QWidget(host)
    anchor.move(40, 40)
    anchor.show()

    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)
    flyout.populate(["Sort: Rank", "Sort: Name", "Sort: Date"], current_index=0)
    # geometry.update_size takes max(content_width_hint, anchor_width): an
    # anchor narrower than the rows would let a wider host font win the tie and
    # break the equality this test is about (measured Windows 11 / PySide6 6.8,
    # 2026-12-11 in test_show_below_default_matches_outer). Size the anchor from
    # the rendered row hint so the card-vs-halo contract holds on every host.
    anchor.setFixedSize(max(140, flyout.content_width_hint()), 28)
    flyout.show_below(anchor, match_card_width=True)
    qtbot.wait(20)

    assert flyout.container.width() == anchor.width()
    assert flyout.width() == anchor.width() + flyout.MARGIN * 2


def test_show_below_default_matches_outer(qtbot):
    """Default behavior unchanged: outer width equals the anchor."""
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(500, 400)
    host.show()

    anchor = QWidget(host)
    anchor.setFixedSize(140, 28)
    anchor.move(40, 40)
    anchor.show()

    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)
    flyout.populate(["Sort: Rank", "Sort: Name", "Sort: Date"], current_index=0)
    flyout.show_below(anchor)
    qtbot.wait(20)

    # "The outer equals the anchor" is only satisfiable while the rows fit that
    # width: the card may not clip its labels, so a wider font stack wins the
    # tie (measured Windows 11 / PySide6 6.8, 2026-12-11: the rows needed the
    # whole 140 px the anchor has, outer 156 = rows + 2 * MARGIN).
    needed = flyout.minimumSizeHint().width()
    if needed > anchor.width():
        pytest.skip(
            f"this host's font needs {needed} px for the three rows, the anchor "
            f"is {anchor.width()} px wide; an anchor wider than the rows "
            f"restores the equality"
        )
    assert flyout.width() == 140
    assert flyout.container.width() == 140 - flyout.MARGIN * 2


def test_show_below_content_mode_ignores_wide_anchor(qtbot):
    """width_mode="content": tight card on the widest row, anchor ignored."""
    import pytest

    host = QWidget()
    qtbot.addWidget(host)
    host.resize(500, 400)
    host.show()

    anchor = QWidget(host)
    anchor.setFixedSize(200, 28)
    anchor.move(40, 40)
    anchor.show()

    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)
    flyout.populate(["A", "Bb", "Ccc"], current_index=0)
    flyout.show_below(anchor, width_mode="content")
    qtbot.wait(20)

    assert flyout.isVisible()
    assert flyout.container.width() == flyout.content_width_hint()
    assert flyout.width() == flyout.content_width_hint() + flyout.MARGIN * 2
    assert flyout.width() < 200
    # Uniform rows: every row spans the same (content-driven) width.
    widths = {
        flyout._rows_layout.itemAt(i).widget().width() for i in range(3)
    }
    assert len(widths) == 1

    with pytest.raises(ValueError):
        flyout.show_below(anchor, width_mode="sideways")


def test_show_below_anchor_mode_is_default(qtbot):
    """No flag change: wide anchor still forces at least its own width."""
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(500, 400)
    host.show()

    anchor = QWidget(host)
    anchor.setFixedSize(200, 28)
    anchor.move(40, 40)
    anchor.show()

    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)
    flyout.populate(["A", "Bb", "Ccc"], current_index=0)
    flyout.show_below(anchor)
    qtbot.wait(20)

    assert flyout.width() == 200
