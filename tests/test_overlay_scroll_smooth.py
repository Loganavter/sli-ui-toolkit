"""OverlayScrollArea wheel response tests.

Discrete wheel notches move immediately by the standard Qt step
(``wheelScrollLines() * singleStep()``, no custom floor and no glide);
touchpad ``pixelDelta`` moves 1:1. External setValue simply sets the value.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import OverlayScrollArea


def _build_area(qtbot, content_h=2000):
    area = OverlayScrollArea()
    qtbot.addWidget(area)
    host = QWidget()
    host.resize(300, 400)
    host.setMinimumHeight(content_h)
    area.setWidget(host)
    area.resize(300, 400)
    area.show()
    qtbot.waitExposed(area)
    return area


def _wheel(angle_y=-120, pixel_y=0):
    return QWheelEvent(
        QPointF(150, 200),
        QPointF(150, 200),
        QPoint(0, pixel_y),
        QPoint(0, angle_y),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )


def test_wheel_notch_moves_immediately(qtbot):
    area = _build_area(qtbot)
    native = area.verticalScrollBar()
    assert native.maximum() == 1600
    samples: list[int] = []
    native.valueChanged.connect(samples.append)
    QApplication.sendEvent(area.viewport(), _wheel())
    assert native.value() == 60  # wheelScrollLines(3) * singleStep(20)
    assert samples == [60]


def test_wheel_notches_accumulate_exactly_without_glide(qtbot):
    area = _build_area(qtbot)
    native = area.verticalScrollBar()
    QApplication.sendEvent(area.viewport(), _wheel())
    QApplication.sendEvent(area.viewport(), _wheel())
    assert native.value() == 120


def test_external_setvalue_is_not_fought_after_wheel(qtbot):
    area = _build_area(qtbot)
    native = area.verticalScrollBar()
    QApplication.sendEvent(area.viewport(), _wheel())
    assert native.value() == 60
    native.setValue(500)
    qtbot.wait(50)
    assert native.value() == 500


def test_touchpad_pixel_delta_is_one_to_one(qtbot):
    area = _build_area(qtbot)
    native = area.verticalScrollBar()
    samples: list[int] = []
    native.valueChanged.connect(samples.append)
    # Negative pixel delta = finger down = scroll down (Qt convention).
    QApplication.sendEvent(area.viewport(), _wheel(pixel_y=-25))
    assert native.value() == 25
    assert samples == [25]


def test_wheel_over_the_overlay_bar_takes_the_same_step(qtbot):
    """The wheel over the floating bar must match the viewport's step."""
    area = _build_area(qtbot)
    native = area.verticalScrollBar()
    QApplication.sendEvent(area.viewport(), _wheel())
    over_viewport = native.value()
    native.setValue(0)
    QApplication.sendEvent(area.custom_v_scrollbar, _wheel())
    assert native.value() == over_viewport == 60


def test_wheel_over_the_overlay_bar_accumulates_immediately(qtbot):
    area = _build_area(qtbot)
    native = area.verticalScrollBar()
    QApplication.sendEvent(area.custom_v_scrollbar, _wheel())
    QApplication.sendEvent(area.custom_v_scrollbar, _wheel())
    assert native.value() == 120


def test_no_scroll_range_ignores_wheel(qtbot):
    area = _build_area(qtbot, content_h=300)  # content fits the viewport
    native = area.verticalScrollBar()
    assert native.maximum() == 0
    QApplication.sendEvent(area.viewport(), _wheel())
    qtbot.wait(30)
    assert native.value() == 0
