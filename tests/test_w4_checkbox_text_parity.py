"""Parity for CheckBox caption measurement, elision and painted ink."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, Qt

from sli_ui_toolkit.ui.managers.ui_font import paint_font
from sli_ui_toolkit.ui.managers.ui_scale import UiScale
from sli_ui_toolkit.ui.widgets.atomic.checkbox import CheckBox
from sli_ui_toolkit.ui.widgets.helpers import resolve_token
from sli_ui_toolkit.ui.widgets.text.elide import elide_to_width
from tests.w4_label_parity import (
    assert_ink_matches_reference,
    grab,
    light_theme,  # noqa: F401
    ui_scale,  # noqa: F401
)

TEXT = "Enable super resolution"


def _pair(*, width=220, checked=False, enabled=True):
    box = CheckBox(TEXT, row=True)
    blank = CheckBox("", row=True)
    for w in (box, blank):
        w.setChecked(checked)
        w.setEnabled(enabled)
        w.set_hover_progress(0.0)
        w.set_checked_progress(1.0 if checked else 0.0)
        w.resize(width, 36)
    grab(box)
    grab(blank)
    return box, blank


def _avail(box) -> QRect:
    r = box._text_rect_available(
        box.rect(),
        box._indicator_rect(box.rect()),
    )
    return QRect(int(r.left()), int(r.top()), int(r.width()), int(r.height()))


def test_geometry_and_hover_hit_rect(light_theme, ui_scale):  # noqa: F811
    # PADDING_H is 2 px, so a caption that fills the available text rect ends
    # exactly at width-2 (measured on Windows DirectWrite). Give the row spare
    # width derived from its own size hint so the trailing-space miss holds on
    # every host font.
    natural = CheckBox(TEXT, row=True).sizeHint().width()
    box, _ = _pair(width=natural + 40)
    hint = box.sizeHint()
    assert hint.width() > 0 and hint.height() > 0
    assert box.minimumSizeHint() == hint
    ind = box._indicator_rect(box.rect())
    avail = _avail(box)
    assert box.hoverHitTest(QPointF(ind.center())) is True
    assert box.hoverHitTest(QPointF(avail.left() + 4, 18)) is True
    assert box.hoverHitTest(QPointF(box.width() - 2, 18)) is False


def test_label_ink_matches_shared_painter_enabled_and_disabled(light_theme, ui_scale):  # noqa: F811
    align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
    for enabled in (True, False):
        box, blank = _pair(enabled=enabled)
        color = resolve_token(
            box, "checkbox.text.disabled" if not enabled else "checkbox.text"
        )
        avail = _avail(box)
        font = paint_font(box)
        shown, _ = elide_to_width(TEXT, font, avail.width())
        ink = assert_ink_matches_reference(
            box, blank, shown, font, color, align, region=avail
        )
        assert ink
    # Checked state keeps the label ink identical while the indicator changes.
    box, blank = _pair(checked=True)
    avail = _avail(box)
    font = paint_font(box)
    shown, _ = elide_to_width(TEXT, font, avail.width())
    assert_ink_matches_reference(
        box, blank, shown, font, resolve_token(box, "checkbox.text"),
        align, region=avail,
    )


def test_narrow_caption_elides_with_shared_helper(light_theme, ui_scale):  # noqa: F811
    box, blank = _pair(width=66)
    avail = _avail(box)
    shown, elided = elide_to_width(TEXT, paint_font(box), avail.width())
    assert elided and shown != TEXT and shown.endswith("…")
    assert_ink_matches_reference(
        box, blank, shown, paint_font(box), resolve_token(box, "checkbox.text"),
        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, region=avail,
    )


def test_size_hint_follows_ui_scale(light_theme):  # noqa: F811
    scale = UiScale.get_instance()
    original = scale.factor()
    try:
        scale.set_factor(1.0)
        h1 = CheckBox(TEXT, row=True).sizeHint()
        scale.set_factor(1.5)
        h15 = CheckBox(TEXT, row=True).sizeHint()
    finally:
        scale.set_factor(original)
    assert h15.width() > h1.width()
    assert h15.height() > h1.height()
