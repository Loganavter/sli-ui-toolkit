"""The tooltip's PLATE sits at one consistent, configurable cursor offset - its shadow margin is not part of the gap.

The bubble's rect carries a transparent shadow margin on every side. Placing the RECT at the offset put the visible plate a
shadow-width further away, so the gap read as 28 px instead of the stated 20 (owner report 2026-11-22). The default gap
is now one pair for every tooltip (`PathTooltip.DEFAULT_OFFSET_PX` = 12, 20 design px), configurable through
`set_tooltip_offset()` / `SLI_TOOLTIP_OFFSET`, and flips above/left near the host edge instead of changing the gap
arbitrarily.
"""
from __future__ import annotations

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.atomic.tooltips import PathTooltip, tooltip_offset


def _bubble(host):
    return [w for w in host.findChildren(QWidget) if type(w).__name__ == "_TooltipBubble"][-1]


def test_the_visible_plate_lands_at_the_cursor_offset(qapp=None):
    app = qapp or QApplication.instance() or QApplication([])
    host = QWidget()
    host.resize(600, 400)
    host.show()
    app.processEvents()

    tip = PathTooltip.get_instance()
    assert tip.offset_px() == PathTooltip.DEFAULT_OFFSET_PX
    assert tooltip_offset() == PathTooltip.DEFAULT_OFFSET_PX
    gap_x = int(scaled_px(tip.offset_px()[0]))
    gap_y = int(scaled_px(tip.offset_px()[1]))
    local = QPoint(100, 100)
    cursor = host.mapToGlobal(local)
    tip.show_tooltip(cursor, "hello", delay_ms=0)
    for _ in range(10):
        app.processEvents()

    bubble = _bubble(host)
    plate = bubble.mapToGlobal(QPoint(bubble.SHADOW_RADIUS, bubble.SHADOW_RADIUS))
    try:
        assert plate.x() - cursor.x() == gap_x, f"plate sits {plate.x() - cursor.x()} px right of cursor, not {gap_x}"
        assert plate.y() - cursor.y() == gap_y, f"plate sits {plate.y() - cursor.y()} px below the cursor, not {gap_y}"
    finally:
        tip.hide_tooltip()
        host.hide()


def test_offset_is_configurable_and_flips_above_left_near_the_host_edge(qapp=None):
    app = qapp or QApplication.instance() or QApplication([])
    host = QWidget()
    host.resize(420, 300)
    host.show()
    app.processEvents()
    tip = PathTooltip.get_instance()
    previous = tip.offset_px()
    try:
        tip.set_offset(10, 16)
        assert tooltip_offset() == (10, 16)
        gap_x = int(scaled_px(10))
        gap_y = int(scaled_px(16))
        local = QPoint(390, 270)
        cursor = host.mapToGlobal(local)
        tip.show_tooltip(cursor, "hello", delay_ms=0)
        for _ in range(10):
            app.processEvents()
        bubble = _bubble(host)
        plate_top_left = bubble.mapToGlobal(QPoint(bubble.SHADOW_RADIUS, bubble.SHADOW_RADIUS))
        plate_w = bubble.width() - 2 * bubble.SHADOW_RADIUS
        plate_h = bubble.height() - 2 * bubble.SHADOW_RADIUS
        plate_right = plate_top_left.x() + plate_w - 1
        plate_bottom = plate_top_left.y() + plate_h - 1
        assert plate_right < cursor.x(), "near the right edge the plate flips to the left of the cursor"
        assert plate_bottom < cursor.y(), "near the bottom edge the plate flips above the cursor"
        assert cursor.x() - (plate_right + 1) == gap_x
        assert cursor.y() - (plate_bottom + 1) == gap_y
        bounds = host.rect().adjusted(8, 8, -8, -8)
        local_plate = host.mapFromGlobal(plate_top_left)
        assert bounds.contains(local_plate)
    finally:
        tip.set_offset(*previous)
        tip.hide_tooltip()
        host.hide()
