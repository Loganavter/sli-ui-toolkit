"""MinimalistScrollBar visual tests.

Thickness (idle/hover/drag) switches instantly; idle auto-hide and
hover-leave fade the bar's opacity out smoothly while keeping it mapped for
hover, and any show activity restores full alpha immediately.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import (
    QAbstractAnimation,
    QCoreApplication,
    QEvent,
    QPoint,
    QPointF,
    Qt,
)
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.widgets import (
    MinimalistScrollBar,
    OverlayScrollArea,
    ScrollbarPolicy,
    ScrollbarTrigger,
)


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
    area.move(500, 500)   # keep the offscreen (0, 0) cursor off the area; hover is tested separately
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

def test_hovering_anywhere_over_the_scroll_area_wakes_and_holds_the_bar(qtbot):
    """Browser overlay rule: the pointer anywhere in the scrollable zone shows the bar and keeps it while there.

    Driven through the application-wide `HoverCoordinator` (the same path a real mouse move takes), over a
    nested child widget rather than the viewport itself - the case where per-viewport event filters fail on
    one platform and work on another.
    """
    from sli_ui_toolkit.ui.widgets.helpers.hover_coordinator import hover_coordinator

    area = OverlayScrollArea(scrollbar_auto_hide=0.15)
    qtbot.addWidget(area)
    content = QWidget()
    content.setMinimumHeight(600)
    area.setWidget(content)
    child = QWidget(content)
    child.setGeometry(20, 20, 120, 60)
    area.resize(300, 200)
    area.show()
    qtbot.waitExposed(area)
    bar = area.custom_v_scrollbar
    assert bar._available
    assert not bar.isVisible(), "auto-hide bars start hidden"

    hover_coordinator().reconcile(child.mapToGlobal(child.rect().center()))
    assert bar.isVisible(), "hovering a child inside the scrollable area must show the bar"
    assert bar._anim_alpha == 1.0
    assert bar._wake_hold is True
    assert bar._anim_thickness == float(bar._idle_thickness), \
        "the content hover shows the bar without thickening the thumb as if the pointer were on it"

    # Stationary pointer inside the area keeps it visible past the idle timeout.
    qtbot.wait(350)
    assert bar._anim_alpha == 1.0, "the bar faded while the pointer was still over the scrollable area"

    hover_coordinator().reconcile(QPoint(2000, 2000))
    assert bar._wake_hold is False
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=2000)


def test_hover_does_not_show_a_bar_for_an_axis_that_fits(qtbot):
    from sli_ui_toolkit.ui.widgets.helpers.hover_coordinator import hover_coordinator

    area = OverlayScrollArea(scrollbar_auto_hide=0.15)
    qtbot.addWidget(area)
    content = QWidget()
    content.setFixedSize(200, 100)
    area.setWidget(content)
    area.resize(300, 200)
    area.show()
    qtbot.waitExposed(area)
    assert not area.custom_v_scrollbar._available
    assert not area.custom_h_scrollbar._available

    hover_coordinator().reconcile(content.mapToGlobal(content.rect().center()))
    assert not area.custom_v_scrollbar.isVisible()
    assert not area.custom_h_scrollbar.isVisible()
    assert area.custom_v_scrollbar._wake_hold is False
    assert area.custom_h_scrollbar._wake_hold is False


def test_a_real_mouse_move_over_a_child_wakes_the_area_bar_through_the_app_filter(qtbot):
    """The production path: QTest delivers a MouseMove to a child widget, the app-level HoverCoordinator
    sees it and wakes the area's bar - independent of which widget owns the event on this OS."""
    from PySide6.QtTest import QTest

    area = OverlayScrollArea(scrollbar_auto_hide=0.15)
    qtbot.addWidget(area)
    content = QWidget()
    content.setMinimumHeight(600)
    area.setWidget(content)
    child = QWidget(content)
    child.setGeometry(20, 20, 120, 60)
    area.resize(300, 200)
    area.move(500, 500)          # keep the offscreen (0, 0) cursor off the area
    area.show()
    qtbot.waitExposed(area)
    bar = area.custom_v_scrollbar
    assert bar._available and not bar.isVisible()

    QTest.mouseMove(child, child.rect().center())
    qtbot.wait(50)
    assert bar.isVisible() and bar._anim_alpha == 1.0
    assert bar._wake_hold is True


def test_idle_timeout_fades_out_through_intermediate_alpha(qtbot):
    bar = _make_bar(qtbot)
    bar.set_auto_hide(0.05)
    bar._poke()
    assert bar.isVisible() and bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: 0.0 < bar._anim_alpha < 1.0, timeout=1500)
    assert bar.isVisible(), "fade-out keeps the bar mapped"
    assert bar._fade_anim.state() == QAbstractAnimation.State.Running
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    assert bar.isVisible(), "a finished fade keeps the bar mapped for hover"
    assert bar._fade_anim.state() == QAbstractAnimation.State.Stopped


def test_hover_leave_fade_out_now_animates_to_zero(qtbot):
    bar = _make_bar(qtbot)
    bar.set_auto_hide(1.0)
    bar.set_policy(ScrollbarPolicy.hover_hold())
    bar.setHoverActive(True)
    assert bar.isVisible() and bar._anim_alpha == 1.0
    bar.setHoverActive(False)
    qtbot.waitUntil(lambda: 0.0 < bar._anim_alpha < 1.0, timeout=1500)
    assert bar.isVisible()
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    assert bar.isVisible()
    assert bar._fade_anim.state() == QAbstractAnimation.State.Stopped


def test_show_during_fade_cancels_and_restores_full_alpha(qtbot):
    bar = _make_bar(qtbot)
    bar.set_auto_hide(0.2)
    bar._poke()
    qtbot.waitUntil(lambda: 0.0 < bar._anim_alpha < 1.0, timeout=1500)
    bar.setValue(20)
    assert bar._anim_alpha == 1.0
    assert bar._fade_anim.state() == QAbstractAnimation.State.Stopped
    qtbot.wait(100)
    assert bar._anim_alpha == 1.0


def test_hover_reentry_during_fade_cancels_and_restores_full_alpha(qtbot):
    bar = _make_bar(qtbot)
    bar.set_auto_hide(0.05)
    bar.set_policy(ScrollbarPolicy.browser())
    bar._poke()
    qtbot.waitUntil(lambda: 0.0 < bar._anim_alpha < 1.0, timeout=1500)
    bar.setHoverActive(True)
    assert bar._anim_alpha == 1.0
    assert bar._fade_anim.state() == QAbstractAnimation.State.Stopped


def test_hide_during_fade_stops_animation(qtbot):
    bar = _make_bar(qtbot)
    bar.set_auto_hide(0.05)
    bar._poke()
    qtbot.waitUntil(lambda: 0.0 < bar._anim_alpha < 1.0, timeout=1500)
    bar.hide()
    assert bar._fade_anim.state() == QAbstractAnimation.State.Stopped
    stopped_alpha = bar._anim_alpha
    qtbot.wait(80)
    assert bar._anim_alpha == stopped_alpha


def test_policy_switch_during_fade_cancels_and_restores_full_alpha(qtbot):
    bar = _make_bar(qtbot)
    bar.set_auto_hide(0.05)
    bar._poke()
    qtbot.waitUntil(lambda: 0.0 < bar._anim_alpha < 1.0, timeout=1500)
    bar.set_policy(ScrollbarPolicy.always_visible())
    assert bar.isVisible() and bar._anim_alpha == 1.0
    assert bar._fade_anim.state() == QAbstractAnimation.State.Stopped


def test_no_overflow_and_hidden_stay_instant_even_mid_fade(qtbot):
    policy = ScrollbarPolicy(
        triggers=frozenset({ScrollbarTrigger.SCROLL}),
        holds=frozenset(),
        fade_seconds=0.05,
    )
    bar = _make_bar(qtbot)
    bar.set_auto_hide(0.05)
    bar.set_policy(policy)
    bar._poke()
    qtbot.waitUntil(lambda: 0.0 < bar._anim_alpha < 1.0, timeout=1500)
    bar.setRange(0, 0)
    assert not bar.isVisible()
    assert bar._anim_alpha == 0.0
    assert bar._fade_anim.state() == QAbstractAnimation.State.Stopped

    hidden = _make_bar(qtbot)
    hidden.set_auto_hide(0.05)
    hidden._poke()
    qtbot.waitUntil(lambda: 0.0 < hidden._anim_alpha < 1.0, timeout=1500)
    hidden.set_policy(ScrollbarPolicy.always_hidden())
    assert not hidden.isVisible()
    assert hidden._anim_alpha == 0.0
    assert hidden._fade_anim.state() == QAbstractAnimation.State.Stopped
