"""MinimalistScrollBar instant visual tests.

Thickness (idle/hover/drag) and visibility switch instantly instead of
easing; idle auto-hide hides the bar after inactivity and re-shows it on
scroll activity.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.widgets import MinimalistScrollBar, OverlayScrollArea


def _make_bar(qtbot):
    bar = MinimalistScrollBar(Qt.Orientation.Vertical)
    qtbot.addWidget(bar)
    bar.resize(10, 300)
    bar.setRange(0, 100)
    bar.setPageStep(50)
    # Keep the (0,0) offscreen cursor away from the bar so the hover
    # coordinator never reconciles it as hovered; tests drive hover manually.
    bar.move(500, 500)
    bar.show()
    return bar


def _press(bar, pos, release=False):
    typ = (
        QMouseEvent.Type.MouseButtonRelease
        if release
        else QMouseEvent.Type.MouseButtonPress
    )
    return QMouseEvent(
        typ,
        QPointF(pos),
        pos,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton if release else Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )


def test_thickness_eases_on_hover(qtbot):
    bar = _make_bar(qtbot)
    assert bar._anim_thickness == 4.0
    bar.setHoverActive(True)
    assert bar._anim_thickness == 6.0  # instant, not eased
    bar.setHoverActive(False)
    assert bar._anim_thickness == 4.0


def test_thickness_eases_on_drag(qtbot):
    bar = _make_bar(qtbot)
    handle = bar._get_handle_rect()
    bar.mousePressEvent(_press(bar, handle.center()))
    assert bar._is_dragging
    assert bar._anim_thickness == 10.0
    bar.mouseReleaseEvent(_press(bar, handle.center(), release=True))
    assert bar._anim_thickness == 4.0


def test_animated_visible_fades_out_then_hides(qtbot):
    bar = _make_bar(qtbot)
    bar.set_animated_visible(False)
    assert not bar.isVisible()  # instant hide, no fade
    assert bar._anim_alpha == 0.0


def test_animated_visible_fades_in(qtbot):
    bar = _make_bar(qtbot)
    bar.set_animated_visible(False)
    assert not bar.isVisible()
    bar.set_animated_visible(True)
    assert bar.isVisible()
    assert bar._anim_alpha == 1.0


def test_auto_hide_fades_after_idle(qtbot):
    bar = _make_bar(qtbot)
    bar.set_auto_hide(0.2)
    bar._poke()
    qtbot.wait(50)
    assert bar.isVisible()
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=2000)
    # FADED, not unmapped: a hidden widget cannot be hovered, and the gutter is where a reader reaches for it.
    assert bar.isVisible(), "an auto-hidden bar stays mapped so its enterEvent can bring it back"


def test_scroll_activity_reshows_hidden_bar(qtbot):
    bar = _make_bar(qtbot)
    bar.set_auto_hide(0.2)
    bar._poke()
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=2000)
    bar.setValue(20)  # scroll activity
    assert bar.isVisible()
    qtbot.waitUntil(lambda: bar._anim_alpha == 1.0, timeout=1500)


def test_overlay_area_bar_autohides_and_reshows(qtbot):
    area = OverlayScrollArea()
    qtbot.addWidget(area)
    content = QWidget()
    content.setMinimumHeight(600)
    area.setWidget(content)
    area.resize(300, 200)
    area.show()
    qtbot.waitExposed(area)
    bar = area.custom_v_scrollbar
    # An auto-hiding bar does not appear on creation: it is available, and the first real scroll brings it up.
    assert bar._available
    assert not bar.isVisible(), "the bar must not flash on the first layout"
    area.verticalScrollBar().setValue(100)  # scroll activity shows it
    assert bar.isVisible()
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=3000)
    assert bar.isVisible(), "a faded bar stays mapped - that is what makes the hover possible"

def test_a_faded_bar_comes_back_on_hover(qtbot):
    """The owner's report (2026-12-04): after scrolling the bar vanished, and hovering where it should be did nothing.

    It was UNMAPPED on idle, so no `enterEvent` could ever reach it. A faded bar stays visible at alpha 0 and its
    hover brings it back.
    """
    bar = _make_bar(qtbot)
    bar.set_auto_hide(0.2)
    bar._poke()
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=2000)
    assert bar.isVisible()
    bar.setHoverActive(True)          # what enterEvent does on the strip
    assert bar._anim_alpha == 1.0, "hovering the gutter must bring the faded bar back"

def _send_mouse_move(area: OverlayScrollArea, area_point: QPoint) -> None:
    pos = area.viewport().mapFrom(area, area_point)
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(pos),
        pos,
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    area.eventFilter(area.viewport(), event)


def test_content_hover_does_not_wake_the_bar_but_its_own_strip_does(qtbot):
    """A hidden auto-hide bar must not flash when the pointer enters the content; only its edge strip wakes it."""
    area = OverlayScrollArea()
    qtbot.addWidget(area)
    content = QWidget()
    content.setMinimumHeight(600)
    area.setWidget(content)
    area.resize(300, 200)
    area.show()
    qtbot.waitExposed(area)
    bar = area.custom_v_scrollbar
    assert bar._available
    assert not bar.isVisible(), "auto-hide bars start hidden"
    _send_mouse_move(area, QPoint(150, 100))
    assert not bar.isVisible(), "moving into the content / over it must not show the hidden bar"
    assert bar._anim_alpha == 0.0 or not bar.isVisible()
    _send_mouse_move(area, bar.geometry().center())
    assert bar.isVisible(), "hovering the bar's own strip brings it back"
    assert bar._anim_alpha == 1.0
