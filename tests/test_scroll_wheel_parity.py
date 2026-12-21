"""Wheel over a scroll bar must scroll like the wheel over the content.

Every custom scroll host in the toolkit owns a `MinimalistScrollBar` child
above or beside its content. Without the host's event filter, the bar takes
the wheel through the stock `QScrollBar` handler - a different distance per
notch than the content's own `wheelEvent`. These tests pin the parity for
each host; `OverlayScrollArea` applies the standard notch immediately.
"""

from __future__ import annotations

from types import SimpleNamespace

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget


def _wheel(widget, angle_y: int = -120):
    centre = QPointF(widget.rect().center())
    event = QWheelEvent(
        centre,
        QPointF(widget.mapToGlobal(centre.toPoint())),
        QPoint(0, 0),
        QPoint(0, angle_y),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(widget, event)
    return event


def test_overlay_bars_wheel_over_viewport_bar_and_horizontal_only_match(qtbot):
    from sli_ui_toolkit.widgets import OverlayScrollArea

    area = OverlayScrollArea()
    qtbot.addWidget(area)
    content = QWidget()
    content.setMinimumHeight(1200)
    area.setWidget(content)
    area.resize(300, 200)
    area.show()
    qtbot.waitExposed(area)
    QApplication.processEvents()
    native = area.verticalScrollBar()
    assert native.maximum() > 0

    native.setValue(0)
    _wheel(area.viewport())
    over_body = native.value()
    native.setValue(0)
    _wheel(area.custom_v_scrollbar)
    over_bar = native.value()
    assert over_body > 0
    assert over_bar == over_body

    horizontal = OverlayScrollArea(widget_resizable=False)
    qtbot.addWidget(horizontal)
    wide = QWidget()
    wide.setFixedSize(2000, 100)
    horizontal.setWidget(wide)
    horizontal.resize(300, 140)
    horizontal.show()
    qtbot.waitExposed(horizontal)
    QApplication.processEvents()
    h_native = horizontal.horizontalScrollBar()
    assert h_native.maximum() > 0
    _wheel(horizontal.viewport())
    over_wide_body = h_native.value()
    h_native.setValue(0)
    _wheel(horizontal.custom_h_scrollbar)
    over_wide_bar = h_native.value()
    assert over_wide_body > 0
    assert over_wide_bar == over_wide_body
    horizontal.close()


def test_text_scroll_area_wheel_over_bar_matches_body(qtbot):
    from sli_ui_toolkit.ui.widgets.composite.text_scroll import TextScrollArea

    area = TextScrollArea("\n".join(f"line {i}" for i in range(200)), mode="code")
    qtbot.addWidget(area)
    area.resize(320, 180)
    area.show()
    qtbot.waitExposed(area)
    QApplication.processEvents()
    bar = area.verticalScrollBar()
    assert bar.maximum() > 0

    def notch(widget) -> int:
        bar.setValue(0)
        QApplication.processEvents()
        _wheel(widget)
        qtbot.wait(30)
        return bar.value()

    over_body = notch(area.viewport())
    over_bar = notch(bar)
    assert over_body > 0
    assert over_bar == over_body


def test_console_view_wheel_over_bar_matches_body(qtbot):
    from sli_ui_toolkit.ui.widgets.composite.console_view import ConsoleView

    view = ConsoleView()
    qtbot.addWidget(view)
    view.resize(420, 200)
    view.show()
    qtbot.waitExposed(view)
    for i in range(80):
        view.append(f"log line {i}")
    QApplication.processEvents()
    bar = view._vbar
    assert bar.maximum() > 0

    def notch(widget) -> int:
        bar.setValue(0)
        QApplication.processEvents()
        _wheel(widget)
        QApplication.processEvents()
        return bar.value()

    over_body = notch(view)
    over_bar = notch(bar)
    assert over_body > 0
    assert over_bar == over_body


def test_top_tab_bar_wheel_over_overflow_bar_matches_tabs(qtbot):
    from sli_ui_toolkit.widgets import TopTabBar

    bar = TopTabBar()
    qtbot.addWidget(bar)
    for i in range(12):
        bar.add_item(f"Tab {i}")
    bar.resize(300, bar.sizeHint().height())
    bar.show()
    qtbot.waitExposed(bar)
    QApplication.processEvents()
    assert bar._h_scroll.maximum() > 0

    def notch(widget) -> int:
        bar.set_scroll_offset(0)
        QApplication.processEvents()
        _wheel(widget)
        QApplication.processEvents()
        return bar.scroll_offset()

    over_tabs = notch(bar)
    over_bar = notch(bar._h_scroll)
    assert over_tabs > 0
    assert over_bar == over_tabs


def test_combo_overlay_wheel_over_its_bar_moves_one_row(qtbot):
    from sli_ui_toolkit.widgets import ComboBox

    host = QWidget()
    qtbot.addWidget(host)
    other = QLineEdit(parent=host)
    combo = ComboBox(parent=host)
    combo.setGeometry(0, 40, 200, 33)
    combo.addItems([str(i) for i in range(20)])
    combo.setMaxVisibleItems(5)
    host.resize(300, 200)
    host.show()
    qtbot.waitExposed(host)
    other.setFocus(Qt.FocusReason.OtherFocusReason)
    combo.showDropdown()
    qtbot.waitUntil(lambda: combo._overlay is not None and combo._overlay.custom_v_scrollbar.isVisible())

    overlay = combo._overlay
    combo._scroll_offset = 0
    overlay._sync_scrollbar()
    QApplication.processEvents()
    event = _wheel(overlay.custom_v_scrollbar)
    assert event.isAccepted()
    assert combo._scroll_offset == 1
    combo.hideDropdown()


def _timeline_model(groups: int = 10, tracks_per_group: int = 2):
    def keyframe(timestamp, value):
        return SimpleNamespace(timestamp=float(timestamp), value=float(value), interpolation="linear")

    def channel(label, keyframes):
        return SimpleNamespace(kind="scalar", label=label, keyframes=list(keyframes), interpolate_values=True)

    def track(track_id, label, channels):
        return SimpleNamespace(id=track_id, kind="scalar", label=label, channels=dict(channels))

    def group(label, tracks):
        return SimpleNamespace(label=label, tracks=dict(tracks))

    built = {}
    for g in range(groups):
        per_group = {}
        for t in range(tracks_per_group):
            keyframes = [
                keyframe(i, i % 2) for i in range(0, 101, 5)
            ]
            per_group[f"t{g}_{t}"] = track(
                f"t{g}_{t}",
                f"Track {g}-{t}",
                {"v": channel("v", keyframes)},
            )
        built[f"g{g}"] = group(f"Group {g}", per_group)
    return SimpleNamespace(
        groups=built,
        sample_timestamps=[0.0, 100.0],
        get_duration=lambda: 100.0,
    )


def test_timeline_wheel_over_v_scrollbar_matches_body(qtbot):
    from sli_ui_toolkit.ui.widgets.composite.timeline_widget import viewport as timeline_viewport
    from sli_ui_toolkit.widgets import TimelineWidget

    widget = TimelineWidget()
    qtbot.addWidget(widget)
    widget._fps = 10
    widget._duration = 100.0
    widget._total_frames = 1001
    widget._timeline_model = _timeline_model()
    widget._rebuild_row_layout()
    widget.resize(800, 300)
    widget.show()
    qtbot.waitExposed(widget)
    widget.fit_view()
    QApplication.processEvents()
    timeline_viewport.update_vertical_scrollbar(widget)
    QApplication.processEvents()
    bar = widget._v_scrollbar
    assert bar.isVisible() and bar.maximum() > 0

    def notch(target) -> int:
        bar.setValue(0)
        QApplication.processEvents()
        _wheel(target)
        QApplication.processEvents()
        return bar.value()

    over_body = notch(widget)
    over_bar = notch(bar)
    assert over_body > 0
    assert over_bar == over_body
