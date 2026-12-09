"""OverlayScrollArea's reported width is a single fixed value — the bar's
maximum width plus a small margin — regardless of the thumb's state."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.widgets import OverlayScrollArea, overlay_scrollbar_max_inset


def _make_scrolling_area(qtbot) -> tuple[OverlayScrollArea, QWidget]:
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 300)

    area = OverlayScrollArea(host)
    qtbot.addWidget(area)
    area.set_reserve_scrollbar_space(False)
    area.setGeometry(0, 0, 300, 200)

    content = QWidget()
    content.setMinimumHeight(600)  # overflows the 200px viewport
    area.setWidget(content)

    host.show()  # children created before show() become visible with it
    qtbot.wait(30)  # native range -> custom bar visibility sync is deferred
    return area, host


def test_inset_is_fixed_max_width_plus_margin(qtbot):
    area, _host = _make_scrolling_area(qtbot)

    bar = area.custom_v_scrollbar
    bar._poke()
    assert bar.isVisible()

    expected = overlay_scrollbar_max_inset()
    assert area.overlay_scrollbar_inset() == expected

    # The value is stable across the thumb's states — no live switching.
    bar.setHoverActive(True)
    assert area.overlay_scrollbar_inset() == expected
    bar._is_dragging = True
    assert area.overlay_scrollbar_inset() == expected
    bar._is_dragging = False
    bar.setHoverActive(False)
    assert area.overlay_scrollbar_inset() == expected


def test_bar_keeps_fixed_width(qtbot):
    area, _host = _make_scrolling_area(qtbot)

    bar = area.custom_v_scrollbar
    assert bar.width() == area._scrollbar_width
    assert bar.x() == area.width() - area._scrollbar_width

    bar.setHoverActive(True)
    assert bar.width() == area._scrollbar_width
    bar._is_dragging = True
    assert bar.width() == area._scrollbar_width


def test_inset_collapses_when_nothing_overflows(qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 300)

    area = OverlayScrollArea(host)
    qtbot.addWidget(area)
    area.set_reserve_scrollbar_space(False)
    area.setGeometry(0, 0, 300, 200)
    content = QWidget()
    content.setMinimumHeight(100)  # fits the viewport
    area.setWidget(content)
    host.show()
    qtbot.wait(30)

    assert not area.custom_v_scrollbar.isVisible()
    assert area.overlay_scrollbar_inset() == 0


def test_reserve_mode_reports_nothing(qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 300)

    area = OverlayScrollArea(host)
    qtbot.addWidget(area)
    area.set_reserve_scrollbar_space(True)
    area.setGeometry(0, 0, 300, 200)
    content = QWidget()
    content.setMinimumHeight(600)
    area.setWidget(content)
    host.show()
    qtbot.wait(30)

    bar = area.custom_v_scrollbar
    bar._poke()
    assert bar.isVisible()
    # Reserve mode gives the bar its own viewport margin — the overlay inset
    # reports nothing and the bar keeps its fixed width.
    assert area.overlay_scrollbar_inset() == 0
    assert bar.width() == area._scrollbar_width
    bar.setHoverActive(True)
    assert bar.width() == area._scrollbar_width
    assert area.overlay_scrollbar_inset() == 0


def test_the_reserved_strip_is_the_same_width_whether_or_not_the_bar_is_up(qtbot):
    """A reserved strip is a CONSTANT: the viewport may not shrink the moment the content outgrows it.

    Measured 2026-12-09 on the process page: the General tab's rows stood 8 design px apart between a closed and an
    open stage card, because the area reserved the bar's width only while the axis overflowed - i.e. the width of
    every row depended on the scroll position. The reserve is a promise to the columns BESIDE the bar: one width.
    """
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 400)

    area = OverlayScrollArea(host, reserve_scrollbar_space=True, scrollbar_width=10)
    qtbot.addWidget(area)
    area.setGeometry(0, 0, 300, 200)
    content = QWidget()
    content.setMinimumHeight(120)          # fits: no bar
    area.setWidget(content)
    host.show()
    qtbot.wait(30)
    fitting = area.viewport().width()

    content.setMinimumHeight(900)          # overflows: the bar is up
    qtbot.wait(30)
    overflowing = area.viewport().width()

    assert area.custom_v_scrollbar.isVisible() or area.verticalScrollBar().maximum() > 0, (
        "the second state must actually overflow, or this proves nothing")
    assert overflowing == fitting, (
        f"the reserved strip must not appear with the bar: viewport {fitting} px while it fitted, "
        f"{overflowing} px once it overflows")
    assert area.width() - overflowing == area._scrollbar_width, (
        "the strip is what the difference used to be - it must be held in BOTH states")
