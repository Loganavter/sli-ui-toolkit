"""Tests for the generic snapshot compositing helpers."""

from __future__ import annotations

import math

import pytest
from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.ui.widgets.helpers.snapshot_alpha import (
    SnapshotAlphaOverlay,
    render_widget_snapshot,
)


class _ColorChild(QWidget):
    def __init__(self, colour: QColor, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._colour = QColor(colour)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._colour)
        painter.end()


class _PartialChild(QWidget):
    """Paint the left half only; the right half stays transparent."""

    def __init__(self, colour: QColor, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._colour = QColor(colour)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        rect = self.rect()
        left_half = QRect(rect.x(), rect.y(), rect.width() // 2, rect.height())
        painter.fillRect(left_half, self._colour)
        painter.end()


class _UpdateCounterOverlay(SnapshotAlphaOverlay):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.update_count = 0

    def update(self, *args):
        self.update_count += 1
        super().update(*args)


def _transparent_image(width: int, height: int) -> QImage:
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    return image


def test_overlay_attributes_and_alpha_clamping(qapp):
    overlay = SnapshotAlphaOverlay()
    assert overlay.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    assert overlay.testAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
    frame = QPixmap(10, 10)
    frame.fill(QColor(255, 0, 0))
    assert overlay.alpha() == 1.0
    overlay.set_frame(frame, -0.5)
    assert overlay.alpha() == 0.0
    overlay.set_frame(frame, 2.5)
    assert overlay.alpha() == 1.0
    overlay.set_frame(frame, 0.25)
    assert overlay.alpha() == 0.25


def test_overlay_set_alpha_skips_unchanged_value(qapp):
    overlay = _UpdateCounterOverlay()
    overlay.set_alpha(1.0)
    assert overlay.update_count == 0
    overlay.set_alpha(0.5)
    assert overlay.update_count == 1
    overlay.set_alpha(0.5)
    assert overlay.update_count == 1
    overlay.set_alpha(2.0)
    assert overlay.alpha() == 1.0
    assert overlay.update_count == 2
    overlay.set_alpha(-1.0)
    assert overlay.alpha() == 0.0
    assert overlay.update_count == 3


def test_overlay_null_frame_and_zero_alpha_paint_nothing(qapp):
    overlay = SnapshotAlphaOverlay()
    overlay.resize(16, 16)
    image = QImage(16, 16, QImage.Format.Format_ARGB32_Premultiplied)
    green = QColor(0, 255, 0, 255)
    image.fill(green)
    overlay.render(image)
    assert image.pixelColor(8, 8) == green

    frame = QPixmap(16, 16)
    frame.fill(QColor(255, 0, 0))
    overlay.set_frame(frame, 0.0)
    overlay.render(image)
    assert image.pixelColor(8, 8) == green


def test_overlay_draws_frame_at_requested_alpha(qapp):
    overlay = SnapshotAlphaOverlay()
    overlay.resize(20, 20)
    frame = QPixmap(20, 20)
    frame.fill(QColor(255, 0, 0))
    overlay.set_frame(frame, 0.5)
    image = _transparent_image(20, 20)
    overlay.render(image)
    pixel = image.pixelColor(10, 10)
    assert pixel.alpha() in (127, 128)
    assert pixel.red() > 200


def test_overlay_preserves_logical_size_with_dpr_frame(qapp):
    overlay = SnapshotAlphaOverlay()
    overlay.resize(20, 20)
    frame = QPixmap(40, 40)
    frame.setDevicePixelRatio(2.0)
    frame.fill(QColor(0, 0, 255))
    overlay.set_frame(frame, 1.0)
    image = QImage(40, 40, QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(2.0)
    image.fill(Qt.GlobalColor.transparent)
    overlay.render(image)
    assert image.pixelColor(0, 0).alpha() == 255
    assert image.pixelColor(39, 39).alpha() == 255
    assert image.pixelColor(39, 39).blue() == 255


def test_overlay_scales_mismatched_frame_to_fill_widget(qapp):
    overlay = SnapshotAlphaOverlay()
    overlay.resize(20, 20)
    frame = QPixmap(10, 10)
    frame.fill(QColor(255, 0, 0))
    overlay.set_frame(frame, 1.0)
    image = _transparent_image(20, 20)
    overlay.render(image)
    assert image.pixelColor(1, 1).alpha() == 255
    assert image.pixelColor(19, 19).alpha() == 255
    assert image.pixelColor(10, 10).red() > 200


@pytest.mark.parametrize(
    ("size", "dpr"),
    [
        (QSize(0, 20), 1.0),
        (QSize(20, 0), 1.0),
        (QSize(-1, 20), 1.0),
        (QSize(20, -5), 1.0),
        (QSize(20, 20), 0.0),
        (QSize(20, 20), -1.0),
        (QSize(20, 20), math.nan),
        (QSize(20, 20), math.inf),
    ],
)
def test_render_widget_snapshot_returns_null_for_invalid_input(qapp, size, dpr):
    widget = QWidget()
    widget.resize(20, 20)
    assert render_widget_snapshot(widget, logical_size=size, dpr=dpr).isNull()


@pytest.mark.parametrize("dpr", [1.0, 1.5, 2.0])
def test_render_widget_snapshot_device_size_and_dpr(qapp, dpr):
    host = QWidget()
    host.resize(40, 20)
    child = _ColorChild(QColor(255, 0, 0), host)
    child.setGeometry(0, 0, 40, 20)
    host.show()
    qapp.processEvents()
    try:
        snap = render_widget_snapshot(
            host, logical_size=QSize(40, 20), dpr=dpr, fill=QColor(0, 255, 0)
        )
    finally:
        host.hide()
    assert not snap.isNull()
    assert snap.width() == int(round(40 * dpr))
    assert snap.height() == int(round(20 * dpr))
    assert snap.devicePixelRatio() == dpr
    assert snap.deviceIndependentSize().toSize() == QSize(40, 20)


def test_snapshot_uses_fill_not_window_background(qapp):
    host = QWidget()
    host.resize(30, 20)
    palette = host.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor(0, 0, 255))
    palette.setColor(host.backgroundRole(), QColor(0, 0, 255))
    host.setPalette(palette)
    partial = _PartialChild(QColor(255, 0, 0), host)
    partial.setGeometry(5, 5, 20, 10)
    host.show()
    qapp.processEvents()
    try:
        snap = render_widget_snapshot(
            host, logical_size=QSize(30, 20), dpr=1.0, fill=QColor(0, 255, 0)
        )
        clear = render_widget_snapshot(host, logical_size=QSize(30, 20), dpr=1.0)
    finally:
        host.hide()
    image = snap.toImage()
    assert image.pixelColor(7, 8).red() > 200
    gap = image.pixelColor(1, 1)
    assert gap.alpha() == 255
    assert gap.green() > 200 and gap.red() == 0 and gap.blue() == 0
    inner_gap = image.pixelColor(22, 8)
    assert inner_gap.alpha() == 255
    assert inner_gap.green() > 200 and inner_gap.blue() == 0
    clear_image = clear.toImage()
    assert clear_image.pixelColor(1, 1).alpha() == 0
    assert clear_image.pixelColor(22, 8).alpha() == 0
    assert clear_image.pixelColor(7, 8).red() > 200


def test_hidden_child_is_not_rendered_until_shown(qapp):
    host = QWidget()
    host.resize(20, 20)
    child = _ColorChild(QColor(255, 0, 0), host)
    child.setGeometry(0, 0, 20, 20)
    host.show()
    qapp.processEvents()
    try:
        visible = render_widget_snapshot(
            host, logical_size=QSize(20, 20), dpr=1.0, fill=QColor(0, 255, 0)
        )
        child.hide()
        qapp.processEvents()
        hidden = render_widget_snapshot(
            host, logical_size=QSize(20, 20), dpr=1.0, fill=QColor(0, 255, 0)
        )
        child.show()
        qapp.processEvents()
        restored = render_widget_snapshot(
            host, logical_size=QSize(20, 20), dpr=1.0, fill=QColor(0, 255, 0)
        )
    finally:
        host.hide()
    assert visible.toImage().pixelColor(10, 10).red() > 200
    assert hidden.toImage().pixelColor(10, 10).green() > 200
    assert restored.toImage().pixelColor(10, 10).red() > 200


def test_snapshot_scales_fill_and_child_at_fractional_dpr(qapp):
    host = QWidget()
    host.resize(20, 10)
    child = _ColorChild(QColor(255, 0, 0), host)
    child.setGeometry(10, 0, 10, 10)
    host.show()
    qapp.processEvents()
    try:
        snap = render_widget_snapshot(
            host, logical_size=QSize(20, 10), dpr=1.5, fill=QColor(0, 255, 0)
        )
    finally:
        host.hide()
    image = snap.toImage()
    assert image.pixelColor(7, 7).green() > 200
    assert image.pixelColor(22, 7).red() > 200
