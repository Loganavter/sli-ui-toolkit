"""Parity for SimpleOptionsFlyout's shared label paint and size hints."""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QPalette

from sli_ui_toolkit.ui.managers.ui_font import ui_font
from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.ui.widgets.composite.simple_options_flyout.row import _SimpleRow
from sli_ui_toolkit.ui.widgets.helpers import resolve_token
from sli_ui_toolkit.ui.widgets.text.elide import elide_to_width
from tests.w4_label_parity import (
    assert_ink_matches_reference,
    diff_pixels,
    grab,
    ink_bounds,
    light_theme,  # noqa: F401
    ui_scale,  # noqa: F401
)

TEXT = "A painted option label"


def _row(*, text=TEXT, current=False, width=220, height=36):
    row = _SimpleRow(1, text, current, height, ui_font())
    row.setHoverActive(False)
    row.resize(width, scaled_px(height))
    grab(row)
    return row


def _blank(*, current=False, width=220, height=36, enabled=True):
    row = _row(text="", current=current, width=width, height=height)
    row.setEnabled(enabled)
    grab(row)
    return row


def _label_rect(row):
    pad = row._row_pad()
    return QRect(pad, 0, row.width() - 2 * pad, row.height())


def test_row_size_and_label_hint(light_theme, ui_scale):  # noqa: F811
    row = _row()
    assert row.height() == scaled_px(36)
    assert row.sizeHint().height() == scaled_px(36)
    assert row.label.sizeHint().width() > 0
    assert row.label.text() == TEXT
    assert row.minimumSizeHint() == row.sizeHint()
    assert row.layout().contentsMargins().left() == row._row_pad()


def test_label_ink_matches_shared_painter(light_theme, ui_scale):  # noqa: F811
    for current in (False, True):
        row = _row(current=current)
        blank = _blank(current=current)
        rect = _label_rect(row)
        font = row.label.font()
        shown, _ = elide_to_width(TEXT, font, max(0, rect.width()))
        align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        ink = assert_ink_matches_reference(
            row, blank, shown, font,
            resolve_token(row, "dialog.text"), align, region=rect,
        )
        assert ink_bounds(ink) is not None
    row = _row(current=True)
    blank = _blank(current=True)
    rect = _label_rect(row)
    font = row.label.font()
    shown, _ = elide_to_width(TEXT, font, max(0, rect.width()))
    row.setEnabled(False)
    blank.setEnabled(False)
    disabled = row.palette().color(
        QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText
    )
    assert_ink_matches_reference(
        row, blank, shown, font, disabled,
        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
        region=rect,
    )


def test_narrow_row_elides_label_with_shared_helper(light_theme, ui_scale):  # noqa: F811
    row = _row(width=70)
    blank = _blank(width=70)
    rect = _label_rect(row)
    shown, elided = elide_to_width(TEXT, row.label.font(), max(0, rect.width()))
    assert elided and shown != TEXT and shown.endswith("…")
    assert_ink_matches_reference(
        row, blank, shown, row.label.font(),
        resolve_token(row, "dialog.text"),
        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
        region=rect,
    )
    assert len(diff_pixels(grab(row), grab(blank))) > 0


def test_content_width_follows_ui_scale(qtbot):
    from PySide6.QtWidgets import QWidget

    from sli_ui_toolkit.ui.widgets.composite.simple_options_flyout.widget import (
        SimpleOptionsFlyout,
    )

    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 300)
    host.show()
    scale = UiScale.get_instance()
    original = scale.factor()
    try:
        widths = {}
        for factor in (1.0, 1.5):
            scale.set_factor(factor)
            flyout = SimpleOptionsFlyout(parent_widget=host)
            flyout.populate(["Short", "A much longer option label"])
            widths[factor] = flyout.content_width_hint()
            flyout.hide()
    finally:
        scale.set_factor(original)
    assert widths[1.5] > widths[1.0]
