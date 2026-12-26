"""Parity for RadioButton caption measurement, elision and painted ink."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, Qt

from sli_ui_toolkit.ui.managers.ui_font import paint_font
from sli_ui_toolkit.ui.managers.ui_scale import UiScale
from sli_ui_toolkit.ui.widgets.atomic.radio import RadioButton
from sli_ui_toolkit.ui.widgets.helpers import resolve_token
from sli_ui_toolkit.ui.widgets.text.elide import elide_to_width
from tests.w4_label_parity import (
    assert_ink_matches_reference,
    grab,
    light_theme,  # noqa: F401
    ui_scale,  # noqa: F401
)

TEXT = "Choose upscaling engine"


def _pair(*, width=220, checked=False, enabled=True):
    radio = RadioButton(TEXT)
    blank = RadioButton("")
    for w in (radio, blank):
        w.setChecked(checked)
        w.setEnabled(enabled)
        w.set_hover_progress(0.0)
        w.setFixedSize(width, 36)
    grab(radio)
    grab(blank)
    return radio, blank


def _avail(radio) -> QRect:
    r = radio._text_rect_available(
        radio.rect(),
        radio._indicator_rect(radio.rect()),
    )
    return QRect(int(r.left()), int(r.top()), int(r.width()), int(r.height()))


def test_geometry_and_hover_hit_rect(light_theme, ui_scale):  # noqa: F811
    # Give the row spare width beyond its natural hint: a caption that fills
    # the available text rect reaches width-2 (PADDING_H) on DirectWrite.
    natural = RadioButton(TEXT).sizeHint().width()
    radio, _ = _pair(width=natural + 40)
    hint = radio.sizeHint()
    assert hint.width() > 0 and hint.height() > 0
    assert radio.minimumSizeHint() == hint
    ind = radio._indicator_rect(radio.rect())
    avail = _avail(radio)
    assert radio.hoverHitTest(QPointF(ind.center())) is True
    assert radio.hoverHitTest(QPointF(avail.left() + 4, 18)) is True
    assert radio.hoverHitTest(QPointF(radio.width() - 2, 18)) is False


def test_label_ink_matches_shared_painter_enabled_and_disabled(light_theme, ui_scale):  # noqa: F811
    align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
    for enabled in (True, False):
        radio, blank = _pair(enabled=enabled)
        color = resolve_token(
            radio, "checkbox.text.disabled" if not enabled else "checkbox.text"
        )
        avail = _avail(radio)
        shown, _ = elide_to_width(TEXT, paint_font(radio), avail.width())
        assert_ink_matches_reference(
            radio, blank, shown, paint_font(radio), color, align, region=avail
        )
    radio, blank = _pair(checked=True)
    avail = _avail(radio)
    shown, _ = elide_to_width(TEXT, paint_font(radio), avail.width())
    assert_ink_matches_reference(
        radio, blank, shown, paint_font(radio), resolve_token(radio, "checkbox.text"),
        align, region=avail,
    )


def test_narrow_caption_elides_with_shared_helper(light_theme, ui_scale):  # noqa: F811
    radio, blank = _pair(width=66)
    avail = _avail(radio)
    shown, elided = elide_to_width(TEXT, paint_font(radio), avail.width())
    assert elided and shown != TEXT and shown.endswith("…")
    assert_ink_matches_reference(
        radio, blank, shown, paint_font(radio),
        resolve_token(radio, "checkbox.text"),
        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, region=avail,
    )


def test_size_hint_follows_ui_scale(light_theme):  # noqa: F811
    scale = UiScale.get_instance()
    original = scale.factor()
    try:
        scale.set_factor(1.0)
        h1 = RadioButton(TEXT).sizeHint()
        scale.set_factor(1.5)
        h15 = RadioButton(TEXT).sizeHint()
    finally:
        scale.set_factor(original)
    assert h15.width() > h1.width()
    assert h15.height() > h1.height()
