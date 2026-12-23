"""Global ScrollbarBehavior policy and browser-like wheel response contract.

Covers the public API/coercion, every behavior mode on a bare
``MinimalistScrollBar``, ``OverlayScrollArea`` and ``SurfaceScrollArea``
(new widgets + live switching), hover via ``HoverCoordinator`` / real mouse
move, idle fade, suppressed/disabled axes, and ``auto_hide_seconds=None``
precedence.
"""

from __future__ import annotations

import os
from dataclasses import replace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.widgets import (
    FADE_DEFAULT,
    MinimalistScrollBar,
    OverlayScrollArea,
    OverlayScrollbarConfig,
    ScrollbarBehavior,
    ScrollbarPolicy,
    ScrollbarPolicyContext,
    ScrollbarTrigger,
    SurfaceScrollArea,
    overlay_scrollbar_max_inset,
    scrollbar_behavior,
    scrollbar_policy,
    set_scrollbar_behavior,
    set_scrollbar_policy,
)
from sli_ui_toolkit.ui.widgets.helpers.hover_coordinator import hover_coordinator

AREA_CLASSES = (OverlayScrollArea, SurfaceScrollArea)


@pytest.fixture(autouse=True)
def _reset_scrollbar_behavior():
    set_scrollbar_policy(None)
    yield
    set_scrollbar_policy(None)


def _bare_bar(qtbot, *, auto_hide=0.15, overflow=True):
    bar = MinimalistScrollBar(Qt.Orientation.Vertical)
    qtbot.addWidget(bar)
    bar.resize(10, 300)
    bar.setRange(0, 100 if overflow else 0)
    bar.setPageStep(50)
    bar.setSingleStep(10)
    bar.move(500, 500)
    bar.show()
    if auto_hide is not None:
        bar.set_auto_hide(auto_hide)
    return bar


def _make_area(qtbot, cls=OverlayScrollArea, *, auto_hide=0.15, overflow=True, **kwargs):
    kwargs.setdefault("scrollbar_auto_hide", auto_hide)
    area = cls(**kwargs)
    qtbot.addWidget(area)
    content = QWidget()
    if overflow:
        content.setMinimumSize(600, 1200)
    else:
        content.setFixedSize(100, 100)
    area.setWidget(content)
    area.resize(300, 200)
    area.move(100, 100)
    area.show()
    qtbot.waitExposed(area)
    for _ in range(4):
        QApplication.processEvents()
    if overflow:
        qtbot.waitUntil(
            lambda: area.verticalScrollBar().maximum() > 0
            and area.custom_v_scrollbar._available,
            timeout=1500,
        )
    return area, content


def _wheel(angle_y=-120, pixel_y=0):
    return QWheelEvent(
        QPointF(150, 100),
        QPointF(150, 100),
        QPoint(0, pixel_y),
        QPoint(0, angle_y),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )


def _hover_area(area):
    hover_coordinator().reconcile(
        area.viewport().mapToGlobal(QPoint(50, 50))
    )


def _leave_everything():
    hover_coordinator().reconcile(QPoint(5000, 5000))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def test_public_scrollbar_behavior_api_exports_and_coercion(qapp):
    import sli_ui_toolkit.widgets as pub
    from sli_ui_toolkit.ui.widgets.atomic import (
        ScrollbarBehavior as AtomicBehavior,
        scrollbar_behavior as atomic_get,
        set_scrollbar_behavior as atomic_set,
    )
    from sli_ui_toolkit.ui.widgets.helpers import (
        ScrollbarBehavior as HelperBehavior,
        scrollbar_behavior as helper_get,
        set_scrollbar_behavior as helper_set,
    )
    from sli_ui_toolkit.ui.widgets.helpers.scrollbar_policy import (
        ScrollbarBehavior as PolicyBehavior,
    )

    assert (
        pub.ScrollbarBehavior
        is AtomicBehavior
        is HelperBehavior
        is PolicyBehavior
    )
    assert pub.scrollbar_behavior is atomic_get is helper_get is scrollbar_behavior
    assert pub.set_scrollbar_behavior is atomic_set is helper_set is set_scrollbar_behavior
    assert scrollbar_behavior() is ScrollbarBehavior.BROWSER
    assert ScrollbarBehavior.BROWSER == "browser"

    for raw in ("always_visible", "ALWAYS_VISIBLE", " Always_Visible ", "always-visible"):
        set_scrollbar_behavior(raw)
        assert scrollbar_behavior() is ScrollbarBehavior.ALWAYS_VISIBLE
    set_scrollbar_behavior(ScrollbarBehavior.HOVER_HOLD)
    assert scrollbar_behavior() is ScrollbarBehavior.HOVER_HOLD

    for bad in ("", "nope", None, 123, object()):
        with pytest.raises(ValueError):
            set_scrollbar_behavior(bad)


# ---------------------------------------------------------------------------
# Bare MinimalistScrollBar — every mode
# ---------------------------------------------------------------------------


def test_parentless_construction_stays_hidden_until_explicitly_shown(qtbot):
    """A stillborn top-level bar must not map during construction/policy setup."""
    bar = MinimalistScrollBar(Qt.Orientation.Vertical)
    qtbot.addWidget(bar)
    QApplication.processEvents()
    assert bar.parentWidget() is None
    assert bar.isHidden()
    assert not bar.isVisible()

    bar.resize(10, 300)
    bar.move(500, 500)
    bar.setRange(0, 100)
    bar.setPageStep(50)
    bar.set_auto_hide(0.15)
    bar.set_policy(ScrollbarPolicy.always_visible())
    QApplication.processEvents()
    assert bar.isHidden() and not bar.isVisible()

    bar.setRange(0, 0)
    QApplication.processEvents()
    assert bar.isHidden() and not bar.isVisible()
    bar.setRange(0, 100)
    QApplication.processEvents()
    assert bar.isHidden() and not bar.isVisible()

    bar.show()
    assert bar.isVisible() and not bar.isHidden()
    bar.setRange(0, 0)
    QApplication.processEvents()
    assert not bar.isVisible()
    bar.setRange(0, 100)
    QApplication.processEvents()
    assert bar.isVisible()

    set_scrollbar_policy(ScrollbarPolicy.always_visible())
    second = MinimalistScrollBar(Qt.Orientation.Vertical)
    qtbot.addWidget(second)
    second.resize(10, 300)
    second.move(520, 500)
    second.setRange(0, 100)
    QApplication.processEvents()
    assert second.isHidden() and not second.isVisible()
    second.setVisible(True)
    assert second.isVisible() and not second.isHidden()


def test_bare_bar_browser_mode_activity_hover_and_idle(qtbot):
    set_scrollbar_behavior("browser")
    bar = _bare_bar(qtbot, auto_hide=0.15)
    bar._poke()
    assert bar.isVisible() and bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)

    bar.setHoverActive(True)
    assert bar._anim_alpha == 1.0
    qtbot.wait(300)
    assert bar._anim_alpha == 1.0, "hovering the bar holds it in browser mode"
    bar.setHoverActive(False)
    bar._restart_idle_timer()
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)


def test_bare_bar_always_visible_and_suppressed(qtbot):
    set_scrollbar_behavior("always_visible")
    bar = _bare_bar(qtbot, auto_hide=0.1)
    assert bar.isVisible() and bar._anim_alpha == 1.0
    qtbot.wait(250)
    assert bar.isVisible() and bar._anim_alpha == 1.0
    bar.setHoverActive(True)
    assert bar._anim_thickness == 6.0 and bar._anim_alpha == 1.0
    bar.setHoverActive(False)
    assert bar._anim_thickness == 4.0
    bar.set_suppressed(True)
    assert not bar.isVisible() and bar._anim_alpha == 0.0
    qtbot.wait(150)
    assert not bar.isVisible()
    bar.set_suppressed(False)
    assert bar.isVisible() and bar._anim_alpha == 1.0
    bar.set_auto_hide(None)
    assert bar.isVisible() and bar._anim_alpha == 1.0


def test_bare_bar_always_visible_tracks_range_overflow(qtbot):
    set_scrollbar_behavior("always_visible")
    bar = _bare_bar(qtbot, overflow=False)
    assert not bar.isVisible()
    bar.setRange(0, 100)
    QApplication.processEvents()
    assert bar.isVisible() and bar._anim_alpha == 1.0
    bar.setRange(0, 0)
    QApplication.processEvents()
    assert not bar.isVisible() and bar._anim_alpha == 0.0


def test_bare_bar_always_hidden_never_shows_but_scrolls(qtbot):
    set_scrollbar_behavior("always_hidden")
    bar = _bare_bar(qtbot, auto_hide=0.1)
    assert not bar.isVisible() and bar._anim_alpha == 0.0
    bar._poke()
    bar.setHoverActive(True)
    bar.set_wake_hold(True)
    bar.set_auto_hide(None)
    bar.show()
    bar.setVisible(True)
    assert not bar.isVisible() and bar._anim_alpha == 0.0
    bar.setValue(42)
    assert bar.value() == 42
    bar.set_suppressed(True)
    bar.set_suppressed(False)
    assert not bar.isVisible()


def test_bare_bar_scroll_only_no_hover_reveal_or_hold(qtbot):
    set_scrollbar_behavior("scroll_only")
    bar = _bare_bar(qtbot, auto_hide=0.15)
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)

    bar.setHoverActive(True)
    bar.set_wake_hold(True)
    qtbot.wait(250)
    assert bar._anim_alpha == 0.0, "hover over the bar must not reveal it"
    bar.setHoverActive(False)
    bar.set_wake_hold(False)

    bar.setValue(20)
    assert bar._anim_alpha == 1.0
    bar.setHoverActive(True)
    bar.set_wake_hold(True)
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    assert bar._hovered is True and bar._wake_hold is True, (
        "scroll_only fades on idle despite the pointer remaining"
    )
    bar.setHoverActive(False)
    bar.set_wake_hold(False)


def test_bare_bar_hover_fade_fades_while_pointer_stays_and_hides_on_leave(qtbot):
    set_scrollbar_behavior("hover_fade")
    bar = _bare_bar(qtbot, auto_hide=0.15)
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)

    bar.setHoverActive(True)
    assert bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    assert bar._hovered is True

    bar.setValue(20)
    assert bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    bar.setHoverActive(False)

    bar.setHoverActive(True)
    assert bar._anim_alpha == 1.0
    bar.setHoverActive(False)
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    assert bar.isVisible(), "leaving fades out but keeps the bar mapped in hover_fade"


def test_bare_bar_hover_hold_holds_and_hides_on_leave(qtbot):
    set_scrollbar_behavior("hover_hold")
    bar = _bare_bar(qtbot, auto_hide=0.15)
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)

    bar.setHoverActive(True)
    assert bar._anim_alpha == 1.0
    qtbot.wait(350)
    assert bar._anim_alpha == 1.0, "hover_hold keeps the bar for the whole hover"
    bar.setValue(20)
    assert bar._anim_alpha == 1.0
    qtbot.wait(200)
    assert bar._anim_alpha == 1.0
    bar.setHoverActive(False)
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    assert bar.isVisible(), "leaving fades out but keeps the bar mapped in hover_hold"

    bar.setValue(30)
    assert bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)


@pytest.mark.parametrize(
    "mode",
    [
        ScrollbarBehavior.BROWSER,
        ScrollbarBehavior.SCROLL_ONLY,
        ScrollbarBehavior.HOVER_FADE,
        ScrollbarBehavior.HOVER_HOLD,
    ],
)
def test_auto_hide_none_persists_in_fading_modes_until_always_hidden(qtbot, mode):
    set_scrollbar_behavior(mode)
    bar = _bare_bar(qtbot, auto_hide=0.1)
    bar.set_auto_hide(None)
    bar._poke()
    assert bar.isVisible() and bar._anim_alpha == 1.0
    qtbot.wait(250)
    assert bar.isVisible() and bar._anim_alpha == 1.0
    set_scrollbar_behavior("always_hidden")
    assert not bar.isVisible() and bar._anim_alpha == 0.0
    qtbot.wait(150)
    assert not bar.isVisible()


def test_live_switch_on_existing_bare_bar_and_new_bar(qtbot):
    bar = _bare_bar(qtbot, auto_hide=0.15)
    bar._poke()
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    set_scrollbar_behavior("always_visible")
    assert bar.isVisible() and bar._anim_alpha == 1.0
    set_scrollbar_behavior("always_hidden")
    assert not bar.isVisible() and bar._anim_alpha == 0.0
    set_scrollbar_behavior("browser")
    bar._poke()
    assert bar.isVisible() and bar._anim_alpha == 1.0

    set_scrollbar_behavior("always_visible")
    fresh = _bare_bar(qtbot, auto_hide=0.15)
    assert fresh.isVisible() and fresh._anim_alpha == 1.0


# ---------------------------------------------------------------------------
# OverlayScrollArea / SurfaceScrollArea — every mode (new + live)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cls", AREA_CLASSES)
def test_area_browser_mode_hover_and_activity(qtbot, cls):
    area, content = _make_area(qtbot, cls, auto_hide=0.15)
    bar = area.custom_v_scrollbar
    assert bar._available and not bar.isVisible()

    _hover_area(area)
    assert bar.isVisible() and bar._anim_alpha == 1.0
    assert bar._wake_hold is True
    assert bar._anim_thickness == float(bar._idle_thickness)
    qtbot.wait(300)
    assert bar._anim_alpha == 1.0

    _leave_everything()
    assert bar._wake_hold is False
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)

    QApplication.sendEvent(area.viewport(), _wheel())
    assert area.verticalScrollBar().value() == 60
    assert bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)


@pytest.mark.parametrize("cls", AREA_CLASSES)
def test_area_always_visible_respects_disabled_axis_and_margins(qtbot, cls):
    set_scrollbar_behavior("always_visible")
    area, _content = _make_area(qtbot, cls, auto_hide=0.1)
    vbar = area.custom_v_scrollbar
    hbar = area.custom_h_scrollbar
    assert vbar.isVisible() and hbar.isVisible()
    assert vbar._anim_alpha == 1.0 and hbar._anim_alpha == 1.0
    qtbot.wait(250)
    assert vbar.isVisible() and vbar._anim_alpha == 1.0

    vbar.setHoverActive(True)
    assert vbar._anim_thickness == 6.0
    vbar.setHoverActive(False)
    assert vbar._anim_thickness == 4.0

    # Layout margin contract preserved: reserve mode keeps its right/bottom strips.
    assert area.viewportMargins().right() == area.scrollbar_width()
    assert area.viewportMargins().bottom() == area.scrollbar_width()

    area.set_horizontal_scrollbar_enabled(False)
    QApplication.processEvents()
    assert not hbar.isVisible()
    assert hbar._suppressed is True
    assert area.viewportMargins().bottom() == 0
    qtbot.wait(150)
    assert not hbar.isVisible()
    assert vbar.isVisible()

    area.set_horizontal_scrollbar_enabled(True)
    QApplication.processEvents()
    assert hbar.isVisible() and hbar._anim_alpha == 1.0
    assert area.viewportMargins().bottom() == area.scrollbar_width()

    area.set_reserve_scrollbar_space(False)
    QApplication.processEvents()
    assert area.overlay_scrollbar_inset() == overlay_scrollbar_max_inset(
        area.scrollbar_width(), area.scrollbar_gap()
    )
    area.custom_v_scrollbar.set_suppressed(True)
    assert not vbar.isVisible()
    area.custom_v_scrollbar.set_suppressed(False)
    assert vbar.isVisible()


@pytest.mark.parametrize("cls", AREA_CLASSES)
def test_area_always_visible_hidden_when_no_overflow(qtbot, cls):
    set_scrollbar_behavior("always_visible")
    area, _content = _make_area(qtbot, cls, overflow=False)
    for _ in range(3):
        QApplication.processEvents()
    assert not area.custom_v_scrollbar.isVisible()
    assert not area.custom_h_scrollbar.isVisible()


@pytest.mark.parametrize("cls", AREA_CLASSES)
def test_area_always_hidden_still_scrolls_and_keeps_reserve_margin(qtbot, cls):
    set_scrollbar_behavior("always_hidden")
    area, content = _make_area(qtbot, cls, auto_hide=0.15)
    vbar = area.custom_v_scrollbar
    hbar = area.custom_h_scrollbar
    assert not vbar.isVisible() and vbar._anim_alpha == 0.0
    assert not hbar.isVisible() and hbar._anim_alpha == 0.0

    _hover_area(area)
    qtbot.wait(50)
    assert not vbar.isVisible() and vbar._anim_alpha == 0.0
    _leave_everything()

    QApplication.sendEvent(area.viewport(), _wheel())
    assert area.verticalScrollBar().value() == 60
    assert not vbar.isVisible()

    area.horizontalScrollBar().setValue(40)
    QApplication.processEvents()
    assert area.horizontalScrollBar().value() == 40
    assert not hbar.isVisible()

    vbar.set_auto_hide(None)
    QApplication.processEvents()
    assert not vbar.isVisible() and not hbar.isVisible()
    assert area.overlay_scrollbar_inset() == 0
    assert area.viewportMargins().right() == area.scrollbar_width()
    assert area.viewportMargins().bottom() == area.scrollbar_width()

    area.set_horizontal_scrollbar_enabled(False)
    QApplication.processEvents()
    assert not hbar.isVisible() and area.viewportMargins().bottom() == 0


@pytest.mark.parametrize("cls", AREA_CLASSES)
def test_area_scroll_only_no_hover_reveal_activity_shows_and_idle_fades(qtbot, cls):
    set_scrollbar_behavior("scroll_only")
    area, content = _make_area(qtbot, cls, auto_hide=0.15)
    bar = area.custom_v_scrollbar
    assert not bar.isVisible() and bar._anim_alpha == 0.0

    _hover_area(area)
    qtbot.wait(50)
    assert not bar.isVisible() and bar._anim_alpha == 0.0
    qtbot.wait(200)
    assert not bar.isVisible()

    QApplication.sendEvent(area.viewport(), _wheel())
    assert area.verticalScrollBar().value() == 60
    assert bar.isVisible() and bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    assert bar._wake_hold is True, "the pointer is still over the content"

    # Faded bar stays mapped; hovering its strip still does not reveal it.
    bar.setHoverActive(True)
    qtbot.wait(200)
    assert bar._anim_alpha == 0.0
    bar.setHoverActive(False)

    _leave_everything()
    QApplication.sendEvent(area.viewport(), _wheel())
    assert bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)


@pytest.mark.parametrize("cls", AREA_CLASSES)
def test_area_hover_fade_hover_shows_then_fades_and_leave_hides(qtbot, cls):
    set_scrollbar_behavior("hover_fade")
    area, content = _make_area(qtbot, cls, auto_hide=0.15)
    bar = area.custom_v_scrollbar
    assert not bar.isVisible() and bar._anim_alpha == 0.0

    _hover_area(area)
    assert bar.isVisible() and bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    assert bar._wake_hold is True

    QApplication.sendEvent(area.viewport(), _wheel())
    assert area.verticalScrollBar().value() == 60
    assert bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    assert bar._wake_hold is True

    _leave_everything()
    _hover_area(area)
    assert bar._anim_alpha == 1.0
    _leave_everything()
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    assert bar.isVisible(), "leaving fades out but keeps the bar mapped in hover_fade"


@pytest.mark.parametrize("cls", AREA_CLASSES)
def test_area_hover_hold_holds_over_hover_and_hides_on_leave(qtbot, cls):
    set_scrollbar_behavior("hover_hold")
    area, content = _make_area(qtbot, cls, auto_hide=0.15)
    bar = area.custom_v_scrollbar
    assert not bar.isVisible() and bar._anim_alpha == 0.0

    _hover_area(area)
    assert bar.isVisible() and bar._anim_alpha == 1.0
    qtbot.wait(350)
    assert bar._anim_alpha == 1.0
    QApplication.sendEvent(area.viewport(), _wheel())
    assert area.verticalScrollBar().value() == 60
    qtbot.wait(250)
    assert bar._anim_alpha == 1.0

    _leave_everything()
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    assert bar.isVisible(), "leaving fades out but keeps the bar mapped in hover_hold"

    QApplication.sendEvent(area.viewport(), _wheel())
    assert area.verticalScrollBar().value() == 120
    assert bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)


@pytest.mark.parametrize("cls", AREA_CLASSES)
def test_live_mode_switch_on_existing_and_new_area(qtbot, cls):
    area, _content = _make_area(qtbot, cls, auto_hide=0.15)
    bar = area.custom_v_scrollbar
    hbar = area.custom_h_scrollbar
    assert bar._available and not bar.isVisible()

    set_scrollbar_behavior("always_visible")
    assert bar.isVisible() and bar._anim_alpha == 1.0
    assert hbar.isVisible() and hbar._anim_alpha == 1.0

    set_scrollbar_behavior("always_hidden")
    assert not bar.isVisible() and bar._anim_alpha == 0.0
    assert not hbar.isVisible() and hbar._anim_alpha == 0.0

    set_scrollbar_behavior("scroll_only")
    assert not bar.isVisible() and bar._anim_alpha == 0.0
    QApplication.sendEvent(area.viewport(), _wheel())
    assert bar._anim_alpha == 1.0

    set_scrollbar_behavior("hover_hold")
    _hover_area(area)
    assert bar.isVisible() and bar._anim_alpha == 1.0
    _leave_everything()
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)

    set_scrollbar_behavior("always_visible")
    fresh, _fresh_content = _make_area(qtbot, cls, auto_hide=0.15)
    assert fresh.custom_v_scrollbar.isVisible()
    assert fresh.custom_h_scrollbar.isVisible()

    set_scrollbar_behavior("always_hidden")
    assert not fresh.custom_v_scrollbar.isVisible()
    assert not fresh.custom_h_scrollbar.isVisible()


@pytest.mark.parametrize("cls", AREA_CLASSES)
def test_area_auto_hide_none_precedence_with_always_hidden(qtbot, cls):
    set_scrollbar_behavior("scroll_only")
    area, _content = _make_area(qtbot, cls, auto_hide=None)
    bar = area.custom_v_scrollbar
    assert bar.isVisible() and bar._anim_alpha == 1.0
    qtbot.wait(250)
    assert bar.isVisible() and bar._anim_alpha == 1.0
    set_scrollbar_behavior("always_hidden")
    assert not bar.isVisible() and bar._anim_alpha == 0.0
    set_scrollbar_behavior("browser")
    bar._poke()
    assert bar.isVisible() and bar._anim_alpha == 1.0
    qtbot.wait(250)
    assert bar.isVisible() and bar._anim_alpha == 1.0


def test_retrofitted_stock_scroll_area_follows_global_behavior(qtbot):
    from PySide6.QtWidgets import QScrollArea, QStyleFactory

    import sli_ui_toolkit.ui.widgets.helpers.scrollbar_policy as policy
    from sli_ui_toolkit.widgets import install_scrollbar_policy

    app = QApplication.instance()
    assert app is not None
    set_scrollbar_behavior("always_visible")
    try:
        assert install_scrollbar_policy() is True
        area = QScrollArea()
        qtbot.addWidget(area)
        content = QWidget()
        content.setMinimumSize(400, 1200)
        area.setWidget(content)
        area.resize(250, 180)
        area.show()
        qtbot.waitExposed(area)
        qtbot.waitUntil(
            lambda: isinstance(area.verticalScrollBar(), MinimalistScrollBar)
            and area.verticalScrollBar().maximum() > 0,
            timeout=1500,
        )
        bar = area.verticalScrollBar()
        assert isinstance(bar, MinimalistScrollBar)
        assert bar.isVisible() and bar._anim_alpha == 1.0

        set_scrollbar_behavior("always_hidden")
        assert not bar.isVisible() and bar._anim_alpha == 0.0
        QApplication.sendEvent(area.viewport(), _wheel())
        assert area.verticalScrollBar().value() > 0

        set_scrollbar_behavior("browser")
        bar._poke()
        assert bar.isVisible() and bar._anim_alpha == 1.0
    finally:
        try:
            app.setStyle(QStyleFactory.create("Fusion"))
        except Exception:
            pass
        try:
            policy._STYLE_REF = None
        except Exception:
            pass


def test_real_mouse_move_drives_hover_hold_and_scroll_only(qtbot):
    set_scrollbar_behavior("hover_hold")
    area, content = _make_area(qtbot, OverlayScrollArea, auto_hide=0.15)
    child = QWidget(content)
    child.setGeometry(10, 10, 100, 50)
    child.show()
    QApplication.processEvents()
    bar = area.custom_v_scrollbar
    assert not bar.isVisible()

    QTest.mouseMove(child, child.rect().center())
    qtbot.wait(50)
    assert bar.isVisible() and bar._anim_alpha == 1.0
    assert bar._wake_hold is True
    qtbot.wait(250)
    assert bar._anim_alpha == 1.0

    set_scrollbar_behavior("scroll_only")
    assert not bar.isVisible() or bar._anim_alpha == 0.0
    QTest.mouseMove(child, child.rect().center() + QPoint(2, 0))
    qtbot.wait(50)
    assert not bar.isVisible() and bar._anim_alpha == 0.0


# ---------------------------------------------------------------------------
# Composable ScrollbarPolicy API
# ---------------------------------------------------------------------------


def test_public_composable_policy_exports_and_presets(qapp):
    import sli_ui_toolkit.widgets as pub
    from sli_ui_toolkit.ui.widgets.atomic import (
        ScrollbarPolicy as AtomicPolicy,
        ScrollbarPolicyContext as AtomicContext,
        ScrollbarTrigger as AtomicTrigger,
        scrollbar_policy as atomic_get,
        set_scrollbar_policy as atomic_set,
    )
    from sli_ui_toolkit.ui.widgets.helpers import (
        ScrollbarPolicy as HelperPolicy,
        ScrollbarPolicyContext as HelperContext,
        ScrollbarTrigger as HelperTrigger,
        scrollbar_policy as helper_get,
        set_scrollbar_policy as helper_set,
    )
    from sli_ui_toolkit.ui.widgets.helpers.scrollbar_policy import (
        FADE_DEFAULT as PolicyFade,
    )

    assert pub.ScrollbarPolicy is AtomicPolicy is HelperPolicy
    assert pub.ScrollbarPolicyContext is AtomicContext is HelperContext
    assert pub.ScrollbarTrigger is AtomicTrigger is HelperTrigger
    assert pub.FADE_DEFAULT is PolicyFade is FADE_DEFAULT
    assert pub.scrollbar_policy is atomic_get is helper_get is scrollbar_policy
    assert pub.set_scrollbar_policy is atomic_set is helper_set is set_scrollbar_policy
    assert [member.value for member in ScrollbarTrigger] == [
        "scroll",
        "hover_widget",
        "hover_bar",
        "drag",
        "always",
    ]

    browser = ScrollbarPolicy.browser()
    assert browser.triggers == frozenset(
        {
            ScrollbarTrigger.SCROLL,
            ScrollbarTrigger.HOVER_WIDGET,
            ScrollbarTrigger.HOVER_BAR,
            ScrollbarTrigger.DRAG,
        }
    )
    assert browser.holds == frozenset(
        {
            ScrollbarTrigger.HOVER_WIDGET,
            ScrollbarTrigger.HOVER_BAR,
            ScrollbarTrigger.DRAG,
        }
    )
    assert browser.fade_seconds is FADE_DEFAULT
    assert browser.hide_on_leave is False and browser.hidden is False
    assert browser.visible_when is None and browser.on_visibility_changed is None
    assert scrollbar_policy() == browser

    always_visible = ScrollbarPolicy.always_visible()
    assert always_visible.triggers == frozenset({ScrollbarTrigger.ALWAYS})
    assert always_visible.holds == frozenset({ScrollbarTrigger.ALWAYS})
    assert always_visible.fade_seconds is None and not always_visible.hidden

    always_hidden = ScrollbarPolicy.always_hidden()
    assert always_hidden.hidden is True

    scroll_only = ScrollbarPolicy.scroll_only()
    assert scroll_only.triggers == frozenset(
        {ScrollbarTrigger.SCROLL, ScrollbarTrigger.DRAG}
    )
    assert scroll_only.holds == frozenset({ScrollbarTrigger.DRAG})

    hover_fade = ScrollbarPolicy.hover_fade()
    assert hover_fade.holds == frozenset({ScrollbarTrigger.DRAG})
    assert hover_fade.hide_on_leave is True

    hover_hold = ScrollbarPolicy.hover_hold()
    assert hover_hold.holds == frozenset(
        {
            ScrollbarTrigger.HOVER_WIDGET,
            ScrollbarTrigger.HOVER_BAR,
            ScrollbarTrigger.DRAG,
        }
    )
    assert hover_hold.hide_on_leave is True

    tweaked = replace(browser, fade_seconds=0.5)
    assert tweaked.fade_seconds == 0.5 and tweaked.triggers == browser.triggers
    assert tweaked != browser

    with pytest.raises(TypeError):
        set_scrollbar_policy("browser")  # type: ignore[arg-type]

    # Legacy shim maps the old enum/string names onto the same presets.
    for name, preset in (
        ("browser", ScrollbarPolicy.browser()),
        ("always_visible", ScrollbarPolicy.always_visible()),
        ("always_hidden", ScrollbarPolicy.always_hidden()),
        ("scroll_only", ScrollbarPolicy.scroll_only()),
        ("hover_fade", ScrollbarPolicy.hover_fade()),
        ("hover_hold", ScrollbarPolicy.hover_hold()),
    ):
        set_scrollbar_behavior(name)
        assert scrollbar_policy() == preset
        assert scrollbar_behavior().value == name
    set_scrollbar_policy(None)


@pytest.mark.parametrize(
    "preset",
    [
        ScrollbarPolicy.browser,
        ScrollbarPolicy.always_visible,
        ScrollbarPolicy.always_hidden,
        ScrollbarPolicy.scroll_only,
        ScrollbarPolicy.hover_fade,
        ScrollbarPolicy.hover_hold,
    ],
)
def test_each_preset_drives_a_bare_bar_through_the_composable_api(qtbot, preset):
    set_scrollbar_policy(preset())
    bar = _bare_bar(qtbot, auto_hide=0.15)
    for _ in range(4):
        QApplication.processEvents()
    if preset.__name__ == "always_visible":
        assert bar.isVisible() and bar._anim_alpha == 1.0
        qtbot.wait(250)
        assert bar._anim_alpha == 1.0
    elif preset.__name__ == "always_hidden":
        assert not bar.isVisible() and bar._anim_alpha == 0.0
        bar._poke()
        assert not bar.isVisible() and bar._anim_alpha == 0.0
    elif preset.__name__ == "scroll_only":
        bar.setHoverActive(True)
        qtbot.wait(50)
        assert bar._anim_alpha == 0.0
        bar.setHoverActive(False)
        bar.setValue(20)
        assert bar._anim_alpha == 1.0
        qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    elif preset.__name__ == "hover_fade":
        bar.setHoverActive(True)
        assert bar._anim_alpha == 1.0
        qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
        bar.setHoverActive(False)
        bar.setHoverActive(True)
        bar.setHoverActive(False)
        qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    elif preset.__name__ == "hover_hold":
        bar.setHoverActive(True)
        assert bar._anim_alpha == 1.0
        qtbot.wait(350)
        assert bar._anim_alpha == 1.0
        bar.setHoverActive(False)
        qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    else:
        bar._poke()
        assert bar._anim_alpha == 1.0
        qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
        bar.setHoverActive(True)
        assert bar._anim_alpha == 1.0
        bar.setHoverActive(False)


def test_custom_policy_built_field_by_field(qtbot):
    # HOVER_BAR only: scroll activity must NOT reveal it, bar hover holds it.
    custom = ScrollbarPolicy(
        triggers=frozenset({ScrollbarTrigger.HOVER_BAR}),
        holds=frozenset({ScrollbarTrigger.HOVER_BAR}),
        fade_seconds=0.1,
    )
    set_scrollbar_policy(custom)
    bar = _bare_bar(qtbot, auto_hide=0.1)
    bar._poke()
    assert bar._anim_alpha == 0.0, "SCROLL is not in this policy's triggers"
    bar.setHoverActive(True)
    assert bar.isVisible() and bar._anim_alpha == 1.0
    qtbot.wait(250)
    assert bar._anim_alpha == 1.0, "HOVER_BAR is in holds"
    bar.setHoverActive(False)
    assert bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)

    # DRAG-only hold with SCROLL trigger: bar shows on scroll and fades unless dragging.
    scroll = ScrollbarPolicy(
        triggers=frozenset({ScrollbarTrigger.SCROLL, ScrollbarTrigger.DRAG}),
        holds=frozenset({ScrollbarTrigger.DRAG}),
        fade_seconds=0.1,
    )
    bar.set_policy(scroll)
    bar.setValue(10)
    assert bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)


def test_visible_when_true_false_none_live_and_context(qtbot):
    seen: list[ScrollbarPolicyContext] = []
    verdict: list[bool | None] = [None]

    def predicate(ctx: ScrollbarPolicyContext) -> bool | None:
        seen.append(ctx)
        return verdict[0]

    policy = ScrollbarPolicy(
        triggers=frozenset({ScrollbarTrigger.SCROLL}),
        holds=frozenset(),
        fade_seconds=0.1,
        visible_when=predicate,
    )
    set_scrollbar_policy(policy)
    bar = _bare_bar(qtbot, auto_hide=0.1)

    bar._poke()
    assert seen, "predicate runs on state changes"
    ctx = seen[-1]
    assert ctx.bar is bar
    assert ctx.orientation == Qt.Orientation.Vertical
    assert ctx.overflowing is True
    assert ctx.hovering_widget is False and ctx.hovering_bar is False
    assert ctx.dragging is False and ctx.scroll_activity is True
    assert ctx.suppressed is False
    assert ctx.active_triggers == frozenset({ScrollbarTrigger.SCROLL})
    assert bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)

    verdict[0] = True
    bar.set_wake_hold(True)
    assert bar.isVisible() and bar._anim_alpha == 1.0
    assert seen[-1].hovering_widget is True
    qtbot.wait(250)
    assert bar._anim_alpha == 1.0, "predicate True forces visible and holds"

    verdict[0] = False
    bar.set_wake_hold(False)
    assert not bar.isVisible() and bar._anim_alpha == 0.0

    verdict[0] = None
    bar.set_wake_hold(True)
    bar._poke()
    assert bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)

    # True forces visibility even without overflow; None defers to overflow.
    empty = _bare_bar(qtbot, auto_hide=0.1)
    empty.setRange(0, 0)
    QApplication.processEvents()
    verdict[0] = True
    empty.set_policy(policy)
    assert empty.isVisible() and empty._anim_alpha == 1.0
    verdict[0] = None
    empty.set_policy(replace(policy, triggers=frozenset({ScrollbarTrigger.SCROLL})))
    assert not empty.isVisible()


def test_context_reports_horizontal_orientation_and_suppressed(qtbot):
    contexts: list[ScrollbarPolicyContext] = []
    policy = ScrollbarPolicy(
        triggers=frozenset({ScrollbarTrigger.ALWAYS}),
        holds=frozenset({ScrollbarTrigger.ALWAYS}),
        fade_seconds=None,
        visible_when=lambda ctx: (contexts.append(ctx), None)[1],
    )
    bar = MinimalistScrollBar(Qt.Orientation.Horizontal)
    qtbot.addWidget(bar)
    bar.resize(300, 10)
    bar.setRange(0, 100)
    bar.setPageStep(50)
    bar.move(500, 500)
    bar.show()
    bar.set_policy(policy)
    ctx = contexts[-1]
    assert ctx.orientation == Qt.Orientation.Horizontal
    assert ctx.overflowing is True
    assert bar.isVisible()
    bar.set_suppressed(True)
    assert contexts[-1].suppressed is True
    assert not bar.isVisible()
    bar.set_suppressed(False)
    assert contexts[-1].suppressed is False
    assert bar.isVisible()


def test_fade_seconds_default_none_and_override(qtbot):
    bar = _bare_bar(qtbot, auto_hide=0.05)
    base = ScrollbarPolicy(
        triggers=frozenset({ScrollbarTrigger.SCROLL}),
        holds=frozenset(),
    )
    set_scrollbar_policy(base)
    bar._poke()
    assert bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1000)

    set_scrollbar_policy(replace(base, fade_seconds=None))
    assert bar.isVisible() and bar._anim_alpha == 1.0
    qtbot.wait(200)
    assert bar._anim_alpha == 1.0, "explicit None is persistent (no fade)"

    set_scrollbar_policy(replace(base, fade_seconds=0.35))
    bar._poke()
    assert bar._anim_alpha == 1.0
    qtbot.wait(150)
    assert bar._anim_alpha == 1.0, "fixed override outlives the bar's 0.05s setting"
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)

    # A fixed override also fades a bar whose own auto_hide is None.
    persistent_bar = _bare_bar(qtbot, auto_hide=None)
    persistent_bar.set_policy(replace(base, fade_seconds=0.1))
    persistent_bar._poke()
    qtbot.waitUntil(lambda: persistent_bar._anim_alpha == 0.0, timeout=1500)


def test_hide_on_leave_and_persistent_no_fade(qtbot):
    leave_now = ScrollbarPolicy(
        triggers=frozenset({ScrollbarTrigger.HOVER_WIDGET}),
        holds=frozenset({ScrollbarTrigger.HOVER_WIDGET}),
        fade_seconds=0.15,
        hide_on_leave=True,
    )
    bar = _bare_bar(qtbot, auto_hide=0.15)
    bar.set_policy(leave_now)
    bar.set_wake_hold(True)
    assert bar.isVisible() and bar._anim_alpha == 1.0
    qtbot.wait(250)
    assert bar._anim_alpha == 1.0
    bar.set_wake_hold(False)
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    assert bar.isVisible(), "hide_on_leave fades out while keeping the bar mapped"

    wait_fade = replace(leave_now, hide_on_leave=False)
    bar.set_policy(wait_fade)
    bar.set_wake_hold(True)
    assert bar._anim_alpha == 1.0
    bar.set_wake_hold(False)
    assert bar._anim_alpha == 1.0, "leave waits for the idle fade"
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)

    no_fade = replace(leave_now, fade_seconds=None)
    bar.set_policy(no_fade)
    bar.set_wake_hold(True)
    assert bar._anim_alpha == 1.0
    bar.set_wake_hold(False)
    assert bar._anim_alpha == 1.0, "explicit None does not hide on leave"


def test_hidden_policy_beats_triggers_and_predicate(qtbot):
    policy = replace(
        ScrollbarPolicy.browser(),
        hidden=True,
        visible_when=lambda ctx: True,
    )
    set_scrollbar_policy(policy)
    bar = _bare_bar(qtbot, auto_hide=0.1)
    bar._poke()
    bar.setHoverActive(True)
    bar.set_wake_hold(True)
    bar.show()
    assert not bar.isVisible() and bar._anim_alpha == 0.0
    bar.setValue(42)
    assert bar.value() == 42


def test_layout_and_state_refresh_do_not_resurrect_faded_bar_while_hovered(qtbot):
    """RVE-like policy: content hover reveals once and fades; a paint/layout sync is not a new hover."""
    from PySide6.QtCore import QEvent

    policy = ScrollbarPolicy(
        triggers=frozenset({
            ScrollbarTrigger.SCROLL,
            ScrollbarTrigger.HOVER_WIDGET,
            ScrollbarTrigger.HOVER_BAR,
            ScrollbarTrigger.DRAG,
        }),
        holds=frozenset({ScrollbarTrigger.HOVER_BAR, ScrollbarTrigger.DRAG}),
        fade_seconds=FADE_DEFAULT,
    )
    set_scrollbar_policy(policy)
    area, content = _make_area(qtbot, auto_hide=0.15)
    bar = area.custom_v_scrollbar
    area.setHoverActive(True)
    assert bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)

    for _ in range(3):
        QApplication.sendEvent(content, QEvent(QEvent.Type.LayoutRequest))
        QApplication.sendEvent(area.viewport(), QEvent(QEvent.Type.LayoutRequest))
        area._update_scrollbar_visibility()
        bar.set_available(True)
        QApplication.processEvents()
        assert bar._anim_alpha == 0.0, "layout/state refresh re-showed the faded bar"

    # New user edges still reveal it.
    bar.setValue(20)
    assert bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    area.setHoverActive(False)
    area.setHoverActive(True)
    assert bar._anim_alpha == 1.0


def test_state_refresh_does_not_extend_the_idle_timer(qtbot):
    from PySide6.QtCore import QEvent

    policy = ScrollbarPolicy(
        triggers=frozenset({
            ScrollbarTrigger.SCROLL,
            ScrollbarTrigger.HOVER_WIDGET,
            ScrollbarTrigger.HOVER_BAR,
            ScrollbarTrigger.DRAG,
        }),
        holds=frozenset({ScrollbarTrigger.HOVER_BAR, ScrollbarTrigger.DRAG}),
        fade_seconds=FADE_DEFAULT,
    )
    set_scrollbar_policy(policy)
    area, content = _make_area(qtbot, auto_hide=0.5)
    bar = area.custom_v_scrollbar
    area.setHoverActive(True)
    assert bar._anim_alpha == 1.0 and bar._idle_timer.isActive()
    qtbot.wait(200)
    remaining = bar._idle_timer.remainingTime()
    assert 0 < remaining < 420, remaining
    QApplication.sendEvent(content, QEvent(QEvent.Type.LayoutRequest))
    QApplication.sendEvent(area.viewport(), QEvent(QEvent.Type.LayoutRequest))
    area._update_scrollbar_visibility()
    QApplication.processEvents()
    assert bar._idle_timer.remainingTime() <= remaining + 20, (
        "a layout/availability sync restarted the idle timer"
    )


def test_on_visibility_changed_fires_and_is_guarded(qtbot):
    events: list[bool] = []
    policy = ScrollbarPolicy(
        triggers=frozenset({ScrollbarTrigger.SCROLL}),
        holds=frozenset({ScrollbarTrigger.DRAG}),
        fade_seconds=0.1,
        on_visibility_changed=events.append,
    )
    set_scrollbar_policy(policy)
    bar = _bare_bar(qtbot, auto_hide=0.1)
    bar._poke()
    assert events == [True]
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    assert events == [True, False]

    def boom(visible: bool) -> None:
        raise RuntimeError("callback failure must not break events")

    bar.set_policy(replace(policy, on_visibility_changed=boom))
    bar._poke()
    assert bar.isVisible() and bar._anim_alpha == 1.0
    bar.setValue(5)
    assert bar.value() == 5
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)


def test_per_bar_override_survives_global_and_clears(qtbot):
    set_scrollbar_policy(ScrollbarPolicy.always_hidden())
    bar = _bare_bar(qtbot, auto_hide=0.15)
    assert not bar.isVisible()
    assert bar.own_policy() is None
    assert bar.policy() == ScrollbarPolicy.always_hidden()

    local = ScrollbarPolicy.always_visible()
    bar.set_policy(local)
    assert bar.own_policy() == local
    assert bar.policy() == local
    assert bar.isVisible() and bar._anim_alpha == 1.0

    set_scrollbar_policy(ScrollbarPolicy.scroll_only())
    assert bar.policy() == local
    assert bar.isVisible() and bar._anim_alpha == 1.0

    bar.set_policy(None)
    assert bar.own_policy() is None
    assert bar.policy() == ScrollbarPolicy.scroll_only()
    assert not bar.isVisible() and bar._anim_alpha == 0.0

    with pytest.raises(TypeError):
        bar.set_policy("always_visible")  # type: ignore[arg-type]


def test_per_axis_overrides_on_overlay_area_and_config_forwarding(qtbot):
    set_scrollbar_policy(ScrollbarPolicy.always_hidden())
    area, _content = _make_area(qtbot, OverlayScrollArea, auto_hide=0.15)
    vbar = area.custom_v_scrollbar
    hbar = area.custom_h_scrollbar
    assert not vbar.isVisible() and not hbar.isVisible()

    area.set_scrollbar_policy(ScrollbarPolicy.always_visible(), axis="vertical")
    assert area.scrollbar_policy("vertical") == ScrollbarPolicy.always_visible()
    assert area.scrollbar_policy("horizontal") == ScrollbarPolicy.always_hidden()
    assert vbar.isVisible() and vbar._anim_alpha == 1.0
    assert not hbar.isVisible()

    set_scrollbar_policy(ScrollbarPolicy.scroll_only())
    assert area.scrollbar_policy("vertical") == ScrollbarPolicy.always_visible()
    assert vbar.isVisible() and vbar._anim_alpha == 1.0, "axis override survives global change"
    assert area.scrollbar_policy("horizontal") == ScrollbarPolicy.scroll_only()
    assert not hbar.isVisible()

    area.set_scrollbar_policy(ScrollbarPolicy.always_visible(), axis="horizontal")
    assert hbar.isVisible() and hbar._anim_alpha == 1.0
    area.set_scrollbar_policy(None, axis="vertical")
    assert area.scrollbar_policy("vertical") == ScrollbarPolicy.scroll_only()
    assert not vbar.isVisible()
    assert area.scrollbar_policy("horizontal") == ScrollbarPolicy.always_visible()
    assert hbar.isVisible()

    with pytest.raises(ValueError):
        area.set_scrollbar_policy(None, axis="diagonal")
    with pytest.raises(TypeError):
        area.set_scrollbar_policy("browser")  # type: ignore[arg-type]

    # Config carries a policy and forwards it to both axes.
    set_scrollbar_policy(None)
    preset = ScrollbarPolicy.always_visible()
    configured, _ = _make_area(
        qtbot,
        OverlayScrollArea,
        auto_hide=0.15,
        config=OverlayScrollbarConfig(auto_hide_seconds=0.15, policy=preset),
    )
    assert configured.scrollbar_policy("vertical") == preset
    assert configured.scrollbar_policy("horizontal") == preset
    assert configured.scrollbar_config().policy == preset
    assert configured.custom_v_scrollbar.isVisible()
    assert configured.custom_h_scrollbar.isVisible()
    assert OverlayScrollbarConfig(policy=preset).to_kwargs()["scrollbar_policy"] == preset

    # Host-disabled horizontal axis still wins over an axis policy.
    configured.set_horizontal_scrollbar_enabled(False)
    QApplication.processEvents()
    assert not configured.custom_h_scrollbar.isVisible()
    assert configured.viewportMargins().bottom() == 0
    assert configured.custom_v_scrollbar.isVisible()


def test_live_global_policy_change_existing_and_new_bars(qtbot):
    area, _content = _make_area(qtbot, OverlayScrollArea, auto_hide=0.15)
    bar = area.custom_v_scrollbar
    _leave_everything()
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    set_scrollbar_policy(ScrollbarPolicy.always_visible())
    assert bar.isVisible() and bar._anim_alpha == 1.0
    set_scrollbar_policy(ScrollbarPolicy.always_hidden())
    assert not bar.isVisible() and bar._anim_alpha == 0.0
    set_scrollbar_policy(
        ScrollbarPolicy(
            triggers=frozenset({ScrollbarTrigger.SCROLL}),
            holds=frozenset({ScrollbarTrigger.DRAG}),
            fade_seconds=0.15,
        )
    )
    assert not bar.isVisible()
    QApplication.sendEvent(area.viewport(), _wheel())
    assert bar._anim_alpha == 1.0
    assert area.verticalScrollBar().value() == 60

    fresh = _bare_bar(qtbot, auto_hide=0.15)
    fresh._poke()
    assert fresh.isVisible() and fresh._anim_alpha == 1.0
    qtbot.waitUntil(lambda: fresh._anim_alpha == 0.0, timeout=1500)
