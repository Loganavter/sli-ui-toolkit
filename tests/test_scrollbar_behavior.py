"""Global ScrollbarBehavior policy and browser-like wheel response contract.

Covers the public API/coercion, every behavior mode on a bare
``MinimalistScrollBar``, ``OverlayScrollArea`` and ``SurfaceScrollArea``
(new widgets + live switching), hover via ``HoverCoordinator`` / real mouse
move, idle fade, suppressed/disabled axes, and ``auto_hide_seconds=None``
precedence.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.widgets import (
    MinimalistScrollBar,
    OverlayScrollArea,
    ScrollbarBehavior,
    SurfaceScrollArea,
    overlay_scrollbar_max_inset,
    scrollbar_behavior,
    set_scrollbar_behavior,
)
from sli_ui_toolkit.ui.widgets.helpers.hover_coordinator import hover_coordinator

AREA_CLASSES = (OverlayScrollArea, SurfaceScrollArea)


@pytest.fixture(autouse=True)
def _reset_scrollbar_behavior():
    set_scrollbar_behavior(ScrollbarBehavior.BROWSER)
    yield
    set_scrollbar_behavior(ScrollbarBehavior.BROWSER)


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
    assert bar._anim_alpha == 0.0, "leaving hides immediately in hover_fade"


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
    assert bar._anim_alpha == 0.0, "leaving hides immediately in hover_hold"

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
    assert bar._anim_alpha == 0.0, "leaving hides immediately in hover_fade"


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
    assert bar._anim_alpha == 0.0, "leaving hides immediately in hover_hold"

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
    assert bar._anim_alpha == 0.0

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
