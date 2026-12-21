"""High-resolution wheel streams that mark EVERY event ``ScrollBegin``.

Every event now applies its own delta immediately (standard Qt notch step),
so a stream accumulates exactly in event order with no target, glide or timer.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import OverlayScrollArea


def _build_area(qtbot, content_h=4000):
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


def _wheel(angle_y=-120, pixel_y=0, phase=Qt.ScrollPhase.NoScrollPhase):
    return QWheelEvent(
        QPointF(150, 200),
        QPointF(150, 200),
        QPoint(0, pixel_y),
        QPoint(0, angle_y),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        phase,
        False,
    )


def test_scroll_begin_stream_advances_each_notch_exactly(qtbot):
    area = _build_area(qtbot)
    native = area.verticalScrollBar()
    assert native.maximum() >= 1000
    notches = 10
    for _ in range(notches):
        QApplication.sendEvent(
            area.viewport(), _wheel(phase=Qt.ScrollPhase.ScrollBegin)
        )
    assert native.value() == notches * 60


def test_scroll_begin_stream_accumulates_without_glide_state(qtbot):
    area = _build_area(qtbot)
    native = area.verticalScrollBar()
    notches = 8
    for _ in range(notches):
        QApplication.sendEvent(
            area.viewport(), _wheel(phase=Qt.ScrollPhase.ScrollBegin)
        )
    assert native.value() == notches * 60
    assert not hasattr(area, "_scroll_target")
    assert not hasattr(area, "_scroll_timer")


def test_single_begin_then_update_behaves_as_before(qtbot):
    area = _build_area(qtbot)
    native = area.verticalScrollBar()
    QApplication.sendEvent(
        area.viewport(), _wheel(phase=Qt.ScrollPhase.ScrollBegin)
    )
    assert native.value() == 60
    QApplication.sendEvent(area.viewport(), _wheel(phase=Qt.ScrollPhase.ScrollUpdate))
    assert native.value() == 120


def test_new_gesture_after_settle_continues_from_live(qtbot):
    area = _build_area(qtbot)
    native = area.verticalScrollBar()
    QApplication.sendEvent(area.viewport(), _wheel())
    assert native.value() == 60
    samples: list[int] = []
    native.valueChanged.connect(samples.append)
    QApplication.sendEvent(
        area.viewport(), _wheel(phase=Qt.ScrollPhase.ScrollBegin)
    )
    assert native.value() == 120
    assert samples == [120]


def test_begin_after_gap_is_immediate_and_does_not_rebase(qtbot):
    area = _build_area(qtbot)
    native = area.verticalScrollBar()
    QApplication.sendEvent(area.viewport(), _wheel())
    assert native.value() == 60
    QApplication.sendEvent(
        area.viewport(), _wheel(phase=Qt.ScrollPhase.ScrollBegin)
    )
    assert native.value() == 120


def test_pixel_delta_stays_one_to_one(qtbot):
    area = _build_area(qtbot)
    native = area.verticalScrollBar()
    QApplication.sendEvent(
        area.viewport(), _wheel(angle_y=0, pixel_y=-25, phase=Qt.ScrollPhase.ScrollBegin)
    )
    assert native.value() == 25


def test_high_resolution_stream_accumulates_exact_pixel_deltas(qtbot):
    area = _build_area(qtbot)
    native = area.verticalScrollBar()
    for _ in range(20):
        QApplication.sendEvent(area.viewport(), _wheel(angle_y=0, pixel_y=-7))
    assert native.value() == 140


def test_no_phase_notch_still_uses_single_step_lines(qtbot):
    area = _build_area(qtbot)
    native = area.verticalScrollBar()
    QApplication.sendEvent(area.viewport(), _wheel())
    assert native.value() == 60  # wheelScrollLines(3) * singleStep(20)


def test_no_minimum_notch_floor_applies(qtbot):
    area = _build_area(qtbot)
    native = area.verticalScrollBar()
    native.setSingleStep(4)
    QApplication.sendEvent(area.viewport(), _wheel())
    assert native.value() == 12  # 3 lines * 4 px, not the old 40 px floor
