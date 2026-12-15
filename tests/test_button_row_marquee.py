"""Shared marquee helper + ButtonRow/Label wiring."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QFont, QImage, QPainter

from sli_ui_toolkit.ui.widgets.atomic import Label
from sli_ui_toolkit.ui.widgets.buttons import Button, ButtonRegion, ButtonRow, VerticalSplit
from sli_ui_toolkit.ui.widgets.helpers.marquee_text import (
    apply_marquee,
    draw_marquee_text,
    text_overflows,
)


def _render(widget, size=(120, 48)) -> QImage:
    widget.resize(*size)
    widget.show()
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    widget.render(image, QPoint(0, 0))
    return image


def test_text_overflows_helper(qapp):
    from PySide6.QtGui import QFontMetrics

    fm = QFontMetrics(QFont())
    assert not text_overflows(fm, "ok", 400)
    assert text_overflows(fm, "x" * 200, 40)


def test_draw_marquee_text_does_not_raise(qapp):
    image = QImage(80, 24, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    painter.setFont(QFont())
    draw_marquee_text(
        painter,
        QRect(0, 0, 80, 24),
        "a long label that will not fit in eighty pixels easily",
        phase=12.0,
    )
    painter.end()


def test_draw_marquee_text_respects_a_caller_clip(qapp):
    """A caller clip (a clipped region's path) survives the marquee's own rect clip.

    The marquee set its clip with a plain REPLACE, dropping whatever the
    button painter had installed for a clip_content region - marquee text
    could paint outside the region's rounded corners (same class as the
    underline trim bug, 2026-12-13).
    """
    image = QImage(80, 24, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    painter.setFont(QFont())
    painter.setClipRect(QRect(0, 0, 40, 24))   # caller's clip: left half only
    draw_marquee_text(
        painter,
        QRect(0, 0, 80, 24),
        "a long label that will not fit in eighty pixels easily",
        phase=12.0,
    )
    painter.end()

    def ink(x_range, y_range):
        return any(image.pixelColor(x, y).alpha() > 0 for x in x_range for y in y_range)

    assert ink(range(0, 40), range(24)), "the marquee drew nothing inside the caller clip"
    assert not ink(range(40, 80), range(24)), "the marquee painted outside the caller clip - replace, not intersect"


def test_button_row_marquee_uses_shared_driver(qapp):
    long_text = "Сравнение изображений " * 4
    btn = Button(
        regions=[
            ButtonRegion(
                id="text",
                rows=[
                    ButtonRow(text="2m ago", size=11, h_align=Qt.AlignmentFlag.AlignLeft),
                    ButtonRow(
                        text=long_text,
                        size=11,
                        h_align=Qt.AlignmentFlag.AlignLeft,
                        marquee=True,
                    ),
                ],
            )
        ],
        split=VerticalSplit(),
        size=(100, 56),
        content_padding=(8, 4, 8, 4),
    )
    btn._rows_compact = True
    _render(btn, size=(100, 56))
    qapp.processEvents()
    driver = btn._marquee_driver
    assert driver._timer.isActive()
    phase0 = driver.phase
    driver._tick()
    assert driver.phase > phase0
    btn.hide()
    assert not driver._timer.isActive()
    btn.deleteLater()


def test_label_marquee_flag(qapp):
    label = Label("A" * 80, marquee=True, pixel_size=12)
    label.resize(60, 24)
    label.show()
    qapp.processEvents()
    _render(label, size=(60, 24))
    qapp.processEvents()
    assert label.marquee() is True
    assert label._marquee_driver._timer.isActive()
    label.setMarquee(False)
    assert not label._marquee_driver._timer.isActive()
    label.deleteLater()


def test_apply_marquee_on_plain_label(qapp):
    from PySide6.QtWidgets import QLabel

    label = QLabel("B" * 80)
    apply_marquee(label)
    label.resize(50, 20)
    label.show()
    qapp.processEvents()
    _render(label, size=(50, 20))
    qapp.processEvents()
    assert label._marquee_driver._timer.isActive()
    label.deleteLater()
