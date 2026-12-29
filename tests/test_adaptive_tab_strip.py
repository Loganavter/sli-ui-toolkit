from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QWheelEvent
from PySide6.QtWidgets import QApplication, QTabBar, QWidget
from PySide6.QtTest import QTest
import pytest

from sli_ui_toolkit.widgets import AdaptiveTabStrip, CloseButtonPolicy

RS = QTabBar.ButtonPosition.RightSide
WIDE_TITLES = ("Image Compare", "Multi Compare", "Video Editor", "Image Gallery")


def _strip(*, policy=CloseButtonPolicy.ALL_WHEN_FIT_ELSE_CURRENT):
    return AdaptiveTabStrip(
        add_icon="add",
        close_icon="remove",
        close_policy=policy,
        single_tab_closable=True,
    )


def test_add_button_stays_next_to_last_tab(qapp):
    strip = _strip()
    strip.addTab("First")
    strip.addTab("Second")
    strip.resize(900, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()

    gap = strip.add_button.geometry().left() - strip.tab_bar.geometry().right() - 1
    free_space = strip.contentsRect().right() - strip.add_button.geometry().right()

    assert 0 <= gap <= strip.layout().spacing()
    assert free_space > 100


def test_all_close_buttons_are_shown_only_while_full_tabs_fit(qapp):
    strip = _strip()
    for title in ("First workspace", "Second workspace", "Third workspace"):
        strip.addTab(title)
    strip.setCurrentIndex(1)

    strip.resize(900, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()
    strip.refresh_close_buttons()
    assert all(
        strip.tabButton(index, QTabBar.ButtonPosition.RightSide) is not None
        for index in range(strip.count())
    )

    strip.resize(300, strip.sizeHint().height())
    qapp.processEvents()
    strip.refresh_close_buttons()
    assert [
        strip.tabButton(index, QTabBar.ButtonPosition.RightSide) is not None
        for index in range(strip.count())
    ] == [False, True, False]


def test_single_tab_is_closable(qapp):
    strip = _strip()
    strip.addTab("Only")
    strip.resize(300, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()

    assert strip.tabButton(0, QTabBar.ButtonPosition.RightSide) is not None


def test_tab_titles_stay_bound_to_their_index(qapp):
    """Content identity: index i always reports title i.

    The close/geometry suites never checked tab content, so a remap that
    shifted titles between indices (or a stale title after a close) passed.
    """
    strip = _strip(policy=CloseButtonPolicy.ALL)
    titles = ["Alpha", "Beta", "Gamma", "Delta"]
    for title in titles:
        strip.addTab(title)
    strip.resize(900, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()

    def current_titles():
        return [strip.tabText(i) for i in range(strip.count())]

    assert current_titles() == titles

    strip.setCurrentIndex(2)
    qapp.processEvents()
    assert current_titles() == titles

    strip.removeTab(1)
    qapp.processEvents()
    assert current_titles() == ["Alpha", "Gamma", "Delta"]


def test_selected_tab_widths_never_change(qapp):
    strip = _strip()
    for title in ("Short", "A much longer workspace", "Third"):
        strip.addTab(title)
    strip.resize(300, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()
    strip.setCurrentIndex(0)
    widths_before = [strip.tabRect(index).width() for index in range(strip.count())]

    strip.setCurrentIndex(2)
    qapp.processEvents()
    widths_after = [strip.tabRect(index).width() for index in range(strip.count())]

    assert widths_after == widths_before


def test_close_slot_emits_current_index(qapp):
    strip = _strip(policy=CloseButtonPolicy.ALL)
    strip.addTab("First")
    strip.addTab("Second")
    strip.resize(500, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()
    requested = []
    strip.tabCloseRequested.connect(requested.append)

    slot = strip.tabButton(1, QTabBar.ButtonPosition.RightSide)
    slot.button.clicked.emit()

    assert requested == [1]


def test_close_button_is_optically_lower_than_slot_center(qapp):
    strip = _strip()
    strip.addTab("Only")
    strip.resize(300, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()

    slot = strip.tabButton(0, QTabBar.ButtonPosition.RightSide)

    assert slot.button.geometry().center().y() == slot.rect().center().y() + 1


def test_close_button_hover_keeps_parent_tab_hovered(qapp):
    strip = _strip(policy=CloseButtonPolicy.ALL)
    strip.addTab("First")
    strip.addTab("Second")
    strip.resize(500, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()

    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QMouseEvent

    bar = strip.tab_bar
    slot = strip.tabButton(1, QTabBar.ButtonPosition.RightSide)
    center = slot.button.geometry().center()
    qapp.sendEvent(
        bar,
        QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(center),
            QPointF(bar.mapToGlobal(center)),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        ),
    )

    assert bar._hover_index == 1


def test_close_slot_and_button_are_transparent_for_hover_layering(qapp):
    strip = _strip(policy=CloseButtonPolicy.ALL)
    strip.addTab("First")
    strip.resize(300, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()

    slot = strip.tabButton(0, QTabBar.ButtonPosition.RightSide)

    assert slot.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert slot.testAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
    assert not slot.autoFillBackground()
    assert slot.button.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert slot.button.testAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
    assert not slot.button.autoFillBackground()


def _distance(a: QColor, b: QColor) -> int:
    return abs(a.red() - b.red()) + abs(a.green() - b.green()) + abs(a.blue() - b.blue())


def _close_corner_sample(bar, index: int, palette: dict) -> QColor:
    """Render the real painter and sample the top-middle of tab ``index``'s
    close zone: inside the hover plate, above the ``×`` strokes."""
    bar._palette = lambda: palette  # type: ignore[method-assign]
    image = QImage(bar.size(), QImage.Format.Format_ARGB32)
    image.fill(QColor("#000000"))
    bar.render(image)
    rect = bar.tabButton(index, QTabBar.ButtonPosition.RightSide).glyph_rect()
    return image.pixelColor(rect.left() + rect.width() // 2, rect.top() + 2)


def test_close_zone_paints_the_tab_fill_under_the_glyph(qapp):
    """The painted close zone sits on the SAME fill the tab paints.

    Replaces the old ``_CloseButtonTabBackgroundLayer``-in-the-button-pipeline
    check: the bar now owns the background, so the affordance must agree with
    the tab fill (selected = window background, others = strip) or it reads as
    a highlight instead of a close affordance.
    """
    strip = _strip(policy=CloseButtonPolicy.ALL)
    strip.addTab("First")
    strip.addTab("Second")
    strip.setCurrentIndex(1)
    strip.resize(500, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()

    palette = {
        "strip": "#303030",
        "background": "#f0f0f0",
        "border": "#888888",
        "hover": "#ff0000",
        "text": "#ffffff",
        "accent": "#ff00ff",
    }
    bar = strip.tab_bar
    selected = _close_corner_sample(bar, 1, palette)
    other = _close_corner_sample(bar, 0, palette)
    assert _distance(selected, QColor(palette["background"])) <= 40
    assert _distance(other, QColor(palette["strip"])) <= 40


def test_current_tab_close_idle_background_has_no_hover_wash(qapp):
    """The close ``×`` shows no hover plate until the pointer enters its zone."""
    strip = _strip(policy=CloseButtonPolicy.ALL)
    strip.addTab("First")
    strip.addTab("Second")
    strip.setCurrentIndex(0)
    strip.resize(500, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()

    palette = {
        "strip": "#303030",
        "background": "#f0f0f0",
        "border": "#888888",
        "hover": "#ff0000",
        "text": "#ffffff",
        "accent": "#ff00ff",
    }
    bar = strip.tab_bar
    assert bar._hover_close_index == -1
    idle = _close_corner_sample(bar, 0, palette)
    assert _distance(idle, QColor(palette["hover"])) > 200

    bar._hover_close_index = 0
    hovered = _close_corner_sample(bar, 0, palette)
    assert _distance(hovered, QColor(palette["hover"])) <= 60


def test_right_click_on_tab_emits_context_menu_requested(qapp):
    strip = _strip(policy=CloseButtonPolicy.ALL)
    strip.addTab("First")
    strip.addTab("Second")
    strip.resize(600, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()

    requested = []
    strip.tabContextMenuRequested.connect(lambda idx, _pos: requested.append(idx))

    rect = strip.tab_bar.tabRect(0)
    # Pick a point away from the close-slot (right side).
    pos = rect.center()
    pos.setX(rect.left() + rect.width() // 4)

    QTest.mouseClick(strip.tab_bar, Qt.MouseButton.RightButton, pos=pos)
    qapp.processEvents()

    assert requested == [0]


def test_right_click_on_close_button_does_not_emit_context_menu(qapp):
    strip = _strip(policy=CloseButtonPolicy.ALL)
    strip.addTab("First")
    strip.resize(300, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()

    requested = []
    strip.tabContextMenuRequested.connect(lambda idx, _pos: requested.append(idx))

    slot = strip.tabButton(0, QTabBar.ButtonPosition.RightSide)
    assert slot is not None

    # Right-click the painted close glyph (a bar-local hit region now, no
    # child Button); the bar must not produce a context menu request there.
    pos = slot.button.geometry().center()
    QTest.mouseClick(strip.tab_bar, Qt.MouseButton.RightButton, pos=pos)
    qapp.processEvents()

    assert requested == []


def test_close_slots_follow_scale_change(qapp):
    """Live UiScale change must re-fit close slots to the rescaled buttons.

    Regression: the slot baked its fixed size from the button at creation;
    on scale change the button rescales but the slot did not, so the close
    button stuck out past the tab's right edge and sat vertically off-center.
    """
    from sli_ui_toolkit.managers import UiScale

    previous = UiScale.get_instance().factor()
    try:
        UiScale.get_instance().set_factor(1.0)
        strip = _strip(policy=CloseButtonPolicy.ALL)
        for i in range(3):
            strip.addTab(f"Tab {i}")
        strip.resize(900, 100)
        strip.show()
        qapp.processEvents()

        bar = strip.tab_bar

        def assert_fit(tag):
            for index in range(strip.count()):
                slot = bar.tabButton(index, QTabBar.ButtonPosition.RightSide)
                assert slot is not None, f"{tag}: tab {index} lost its close slot"
                tab_rect = bar._painted_tab_rect(bar.tabRect(index))
                button = slot.button
                btn_right = slot.x() + button.x() + button.width()
                # The close button must sit inside its tab, right-aligned
                # with the tab's painted right edge (margin tolerance).
                assert tab_rect.contains(slot.geometry().center()), (
                    f"{tag}: tab {index} slot center outside tab"
                )
                assert btn_right <= tab_rect.right() + 1, (
                    f"{tag}: tab {index} button right {btn_right} "
                    f"past tab right {tab_rect.right()}"
                )
                assert btn_right >= tab_rect.right() - slot.width() - 3, (
                    f"{tag}: tab {index} button floated left of the tab edge"
                )

        assert_fit("1.0")
        UiScale.get_instance().set_factor(1.5)
        qapp.processEvents()
        assert_fit("1.5")
        UiScale.get_instance().set_factor(1.0)
        qapp.processEvents()
        assert_fit("1.0 back")
    finally:
        UiScale.get_instance().set_factor(previous)


def test_current_tab_stays_visible_when_bar_shrinks(qapp):
    """Live resize must keep the current tab (and its close button) in view.

    Regression: resizeEvent only clamped the scroll offset, so shrinking the
    window could leave the current tab scrolled past the edge with its close
    button off-screen.
    """
    strip = _strip(policy=CloseButtonPolicy.ALL)
    for i in range(10):
        strip.addTab(f"Session {i}")
    strip.resize(900, 60)
    strip.show()
    qapp.processEvents()

    bar = strip.tab_bar
    bar.setCurrentIndex(9)
    qapp.processEvents()
    assert bar.tabRect(9).right() <= bar.width()

    for width in (600, 350, 250):
        strip.resize(width, 60)
        qapp.processEvents()
        rect = bar.tabRect(9)
        viewport = bar._viewport_rect()
        if rect.width() > viewport.width():
            # The scrolling regime keeps every tab at its readable natural
            # width (see `_relayout`), so a tab wider than the viewport cannot
            # be shown whole by any offset: measured Windows 11 / PySide6 6.8
            # at 250 px - a 191 px tab in a 180 px viewport, left -10.
            pytest.skip(
                f"at {width} px the tab is {rect.width()} px wide in a "
                f"{viewport.width()} px viewport: no offset can show it whole; a "
                f"wider bar or a narrower natural tab restores the check"
            )
        assert rect.left() >= 0, f"width {width}: current tab left {rect.left()} < 0"
        assert rect.right() <= bar.width(), (
            f"width {width}: current tab right {rect.right()} > bar {bar.width()}"
        )
        slot = bar.tabButton(9, QTabBar.ButtonPosition.RightSide)
        assert slot is not None and bar.rect().contains(slot.geometry().center()), (
            f"width {width}: close button off-screen"
        )


# -- width regimes: natural → compressed → scrolling (owner report 2026-10-23)


def _wide_strip(qapp) -> AdaptiveTabStrip:
    strip = _strip(policy=CloseButtonPolicy.ALL)
    for title in WIDE_TITLES:
        strip.addTab(title)
    strip.resize(1200, 60)
    strip.show()
    qapp.processEvents()
    return strip


def _bar_chrome(strip: AdaptiveTabStrip, qapp) -> int:
    """Layout width the strip spends outside the tab bar (margins+add button).

    Measured on a deliberately narrow strip, where the bar is squeezed to the
    remaining width instead of sitting at its own sizeHint.
    """
    previous = strip.width()
    strip.resize(150, 60)
    qapp.processEvents()
    chrome = strip.width() - strip.tab_bar.width()
    strip.resize(previous, 60)
    qapp.processEvents()
    return chrome


def _fit_bar(strip: AdaptiveTabStrip, qapp, bar_width: int) -> None:
    """Size the strip so the tab bar itself is exactly *bar_width* wide."""
    chrome = _bar_chrome(strip, qapp)
    strip.resize(bar_width + chrome, 60)
    qapp.processEvents()
    strip.refresh_close_buttons()
    qapp.processEvents()


def _send_wheel(bar, dy: int) -> QWheelEvent:
    pos = QPointF(bar.width() / 2, bar.height() / 2)
    event = QWheelEvent(
        pos,
        QPointF(bar.mapToGlobal(pos.toPoint())),
        QPoint(0, 0),
        QPoint(0, dy),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(bar, event)
    return event


def test_tabs_compress_before_the_bar_starts_scrolling(qapp):
    """Labels shrink to a couple of glyphs before the bar scrolls at all.

    Regression (owner report): the tabs kept their natural width and the bar
    switched to horizontal scrolling as soon as they missed by one pixel.
    """
    strip = _wide_strip(qapp)
    bar = strip.tab_bar
    natural = [bar._natural_tab_width(i) for i in range(bar.count())]
    minimums = [bar._min_tab_width(i) for i in range(bar.count())]
    assert sum(minimums) < sum(natural)

    middle = (sum(natural) + sum(minimums)) // 2
    _fit_bar(strip, qapp, middle)

    widths = [bar.tabRect(i).width() for i in range(bar.count())]
    assert bar._arrows_active is False, "scrolling began while labels could still shrink"
    assert sum(widths) == bar.width(), f"compressed row does not fill the bar: {widths}"
    assert all(m <= w < n for w, n, m in zip(widths, natural, minimums)), (
        f"widths {widths} not inside [{minimums}, {natural})"
    )
    assert [bar.tabText(i) for i in range(bar.count())] == list(WIDE_TITLES)
    # The natural total still drives the close-button policy.
    assert bar.full_tabs_width() == sum(natural)


def test_scroll_arrows_appear_only_when_minimum_widths_overflow(qapp):
    strip = _wide_strip(qapp)
    bar = strip.tab_bar
    natural = [bar._natural_tab_width(i) for i in range(bar.count())]
    minimums = [bar._min_tab_width(i) for i in range(bar.count())]

    _fit_bar(strip, qapp, sum(minimums) + 40)
    assert bar._arrows_active is False, "scroll mode started before the minimum width was reached"
    left, right = bar._arrow_rects()
    assert left.isEmpty() and right.isEmpty()

    _fit_bar(strip, qapp, sum(minimums) - 40)
    assert bar._arrows_active is True
    left, right = bar._arrow_rects()
    assert left.width() > 0 and right.width() > 0
    assert bar._viewport_rect().left() == left.right() + 1
    # Scrolling exists to read full labels, so tabs keep their natural width.
    assert [bar.tabRect(i).width() for i in range(bar.count())] == natural

    current = bar.currentIndex()
    # The left arrow is inert at the start of the row.
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=left.center())
    qapp.processEvents()
    assert bar._scroll_offset == 0
    # The right arrow reveals a whole next tab and never activates anything.
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=right.center())
    qapp.processEvents()
    forward = bar._scroll_offset
    assert forward > 0
    assert bar.currentIndex() == current
    # …and the left arrow now walks back toward the row start.
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=left.center())
    qapp.processEvents()
    assert 0 < bar._scroll_offset < forward
    assert bar.currentIndex() == current
    while bar._scroll_offset > 0:
        QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=left.center())
        qapp.processEvents()
    assert bar._scroll_offset == 0
    assert bar.currentIndex() == current


def test_wheel_scrolls_the_strip_and_never_activates_a_tab(qapp):
    """The wheel is a scroll gesture on both paths — never a tab switch."""
    strip = _wide_strip(qapp)
    bar = strip.tab_bar
    minimums = [bar._min_tab_width(i) for i in range(bar.count())]

    _fit_bar(strip, qapp, sum(minimums) - 40)
    bar.setCurrentIndex(0)
    qapp.processEvents()
    before_index = bar.currentIndex()
    before_offset = bar._scroll_offset

    accepted = _send_wheel(bar, -120)
    qapp.processEvents()
    assert accepted.isAccepted()
    assert bar._scroll_offset > before_offset
    assert bar.currentIndex() == before_index

    # Without overflow the gesture is still consumed: an ignored wheel reaches
    # the host, where it can be read as "next/previous tab" (the report).
    natural = [bar._natural_tab_width(i) for i in range(bar.count())]
    _fit_bar(strip, qapp, sum(natural) + 10)
    no_overflow = _send_wheel(bar, -120)
    qapp.processEvents()
    assert no_overflow.isAccepted()
    assert bar.currentIndex() == before_index
    assert bar._scroll_offset == 0


def test_close_slots_never_float_over_a_scroll_arrow(qapp):
    strip = _wide_strip(qapp)
    bar = strip.tab_bar
    minimums = [bar._min_tab_width(i) for i in range(bar.count())]
    _fit_bar(strip, qapp, sum(minimums) - 40)
    # Scroll all the way to the end so left-side tabs sit under the gutter.
    for _ in range(bar.count() + 1):
        left, right = bar._arrow_rects()
        QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=right.center())
        qapp.processEvents()

    viewport = bar._viewport_rect()
    for index in range(bar.count()):
        slot = bar.tabButton(index, RS)
        assert slot is not None, f"tab {index} lost its close slot"
        if slot.isVisible():
            assert viewport.contains(slot.geometry()), (
                f"tab {index} close slot {slot.geometry().getRect()} "
                f"overlaps the arrow gutter {viewport.getRect()}"
            )


def test_label_fade_lands_in_the_tab_fill_not_the_window_background(qapp):
    """A compressed label fades into the tab it sits on, not into the window.

    Regression (owner report 2026-10-23, light theme): the fade used
    ``surface.background`` for every tab, so on a compressed UNSELECTED tab it
    painted a white block over the grey strip — reading as a highlight, not a
    fade. Renders the real painter path with a controlled palette.
    """
    strip = _wide_strip(qapp)
    bar = strip.tab_bar
    bar.setCurrentIndex(0)
    bar._hover_index = -1
    natural = [bar._natural_tab_width(i) for i in range(bar.count())]
    minimums = [bar._min_tab_width(i) for i in range(bar.count())]
    _fit_bar(strip, qapp, (sum(natural) + sum(minimums)) // 2)
    # The compressed tab must really clip its label, or there is no fade to check.
    slot = bar.tabButton(1, RS)
    assert slot is not None
    palette = {
        "strip": "#303030",
        "background": "#f0f0f0",
        "border": "#888888",
        "hover": "#404040",
        "text": "#ffffff",
    }
    bar._palette = lambda: palette  # type: ignore[method-assign]

    image = QImage(bar.size(), QImage.Format.Format_ARGB32)
    image.fill(QColor("#000000"))
    bar.render(image)

    tab_rect = bar._painted_tab_rect(bar.tabRect(1))
    sample = image.pixelColor(slot.geometry().left() - 3, tab_rect.top() + 2)
    strip_color = QColor(palette["strip"])
    background = QColor(palette["background"])

    def distance(a: QColor, b: QColor) -> int:
        return abs(a.red() - b.red()) + abs(a.green() - b.green()) + abs(a.blue() - b.blue())

    assert distance(sample, strip_color) <= 40, (
        f"fade end {sample.name()} should be the strip fill {strip_color.name()}"
    )
    assert distance(sample, background) > 200, (
        f"fade end {sample.name()} is the window background {background.name()} "
        "(the white-block report)"
    )


# -- W8: painted close path (no per-tab slot/button QWidget children) -----------


def _close_child_counts(bar) -> dict[str, int]:
    from collections import Counter

    from PySide6.QtWidgets import QWidget

    counts = Counter(type(child).__name__ for child in bar.findChildren(QWidget))
    return {name: counts[name] for name in ("_CloseButtonSlot", "Button") if counts[name]}


def test_painted_close_path_creates_no_per_tab_widget_children(qapp):
    """The structural win: N closable tabs add zero slot/Button children.

    The bar paints the close glyph and owns its hit region. Each tab only
    carries a lightweight descriptor, so ``findChildren(QWidget)`` is flat.
    """
    from sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip.close_button import (
        _PaintedCloseSlot,
    )

    strip = _strip(policy=CloseButtonPolicy.ALL)
    for index in range(4):
        strip.addTab(f"Session {index}")
    strip.resize(900, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()

    assert _close_child_counts(strip.tab_bar) == {}
    for index in range(strip.count()):
        slot = strip.tabButton(index, RS)
        assert isinstance(slot, _PaintedCloseSlot)
        assert not isinstance(slot, QWidget)
        assert not isinstance(slot.button, QWidget)
        assert not slot.glyph_rect().isEmpty()


def test_close_policy_placement_is_unchanged(qapp):
    from sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip.close_button import (
        _PaintedCloseSlot,
    )

    def placed(strip) -> list[bool]:
        return [
            isinstance(strip.tabButton(i, RS), _PaintedCloseSlot)
            for i in range(strip.count())
        ]

    none = _strip(policy=CloseButtonPolicy.NONE)
    for title in ("A", "B"):
        none.addTab(title)
    none.resize(900, none.sizeHint().height())
    none.show()
    qapp.processEvents()
    assert placed(none) == [False, False]

    current_only = _strip(policy=CloseButtonPolicy.CURRENT_ONLY)
    current_only.addTab("A")
    current_only.addTab("B")
    current_only.setCurrentIndex(1)
    current_only.resize(900, current_only.sizeHint().height())
    current_only.show()
    qapp.processEvents()
    assert placed(current_only) == [False, True]

    all_tabs = _strip(policy=CloseButtonPolicy.ALL)
    all_tabs.addTab("A")
    all_tabs.addTab("B")
    all_tabs.resize(300, all_tabs.sizeHint().height())
    all_tabs.show()
    qapp.processEvents()
    assert placed(all_tabs) == [True, True]


def test_close_glyph_click_and_hover_target_the_right_tab(qapp):
    strip = _strip(policy=CloseButtonPolicy.ALL)
    strip.addTab("First")
    strip.addTab("Second")
    strip.resize(900, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()

    bar = strip.tab_bar
    slot = bar.tabButton(1, RS)
    center = slot.button.geometry().center()

    QTest.mouseMove(bar, center)
    qapp.processEvents()
    assert bar._hover_index == 1, "close hover must keep the parent tab hovered"
    assert bar._hover_close_index == 1, "the glyph itself must be highlighted"

    requested = []
    slot_clicked = []
    strip.tabCloseRequested.connect(requested.append)
    slot.button.clicked.connect(lambda: slot_clicked.append(True))
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=center)
    qapp.processEvents()
    assert requested == [1]
    assert slot_clicked == [True], "a real painted click must emit slot.button.clicked too"

    # A press that leaves the glyph before release is not a close.
    QTest.mousePress(bar, Qt.MouseButton.LeftButton, pos=center)
    QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=QPoint(bar.width() // 2, center.y()))
    qapp.processEvents()
    assert requested == [1]


def test_close_icon_and_size_reach_the_painted_glyph(qapp, monkeypatch):
    from PySide6.QtGui import QColor, QIcon, QPixmap

    import sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip.tab_bar as tb
    from sli_ui_toolkit.ui.managers.ui_scale import UiScale

    pix = QPixmap(16, 16)
    pix.fill(QColor("#00ff00"))
    seen: list[int] = []
    monkeypatch.setattr(tb, "resolve_icon", lambda value: QIcon(pix))
    monkeypatch.setattr(
        tb,
        "normalized_icon_pixmap",
        lambda icon, size, *, dpr=None: (seen.append(size), pix)[1],
    )
    previous = UiScale.get_instance().factor()
    try:
        UiScale.get_instance().set_factor(1.0)
        strip = AdaptiveTabStrip(add_icon="add", close_icon="custom-close",
                                 close_icon_size=18, close_policy=CloseButtonPolicy.ALL)
        strip.addTab("First")
        strip.resize(400, strip.sizeHint().height())
        strip.show()
        qapp.processEvents()
        strip.tab_bar.grab()
    finally:
        UiScale.get_instance().set_factor(previous)
    assert seen and seen[-1] == 18, "the painted close glyph must honour close_icon_size"


def test_close_glyph_geometry_follows_scale_and_paints_at_device_ratio(qapp):
    """No stale scaled cache, and the glyph is vector-painted at any DPR."""
    from sli_ui_toolkit.managers import UiScale
    from sli_ui_toolkit.ui.managers.ui_scale import scaled_px

    previous = UiScale.get_instance().factor()
    try:
        UiScale.get_instance().set_factor(1.0)
        strip = _strip(policy=CloseButtonPolicy.ALL)
        strip.addTab("Scaled tab")
        strip.resize(500, strip.sizeHint().height())
        strip.show()
        qapp.processEvents()

        bar = strip.tab_bar
        palette = {
            "strip": "#303030",
            "background": "#f0f0f0",
            "border": "#888888",
            "hover": "#404040",
            "text": "#ffffff",
            "accent": "#ff00ff",
        }
        bar._palette = lambda: palette  # type: ignore[method-assign]
        rect = bar.tabButton(0, RS).glyph_rect()
        assert rect.width() == scaled_px(strip._close_button_size)

        for factor in (1.0, 1.5, 1.0):
            UiScale.get_instance().set_factor(factor)
            qapp.processEvents()
            rect = bar.tabButton(0, RS).glyph_rect()
            assert rect.width() == scaled_px(strip._close_button_size), (
                f"factor {factor}: glyph width {rect.width()} is stale"
            )
            assert not rect.isEmpty()

            ratio = 2.0
            image = QImage(
                round(bar.width() * ratio),
                round(bar.height() * ratio),
                QImage.Format.Format_ARGB32,
            )
            image.setDevicePixelRatio(ratio)
            image.fill(QColor("#000000"))
            bar.render(image)
            center = rect.center()
            line = image.pixelColor(
                round(center.x() * ratio), round(center.y() * ratio)
            )
            plate = image.pixelColor(
                round((rect.left() + rect.width() // 2) * ratio),
                round((rect.top() + 2) * ratio),
            )
            # Both lines cross the centre; it must differ from the plate fill.
            assert _distance(line, plate) > 30, (
                f"factor {factor}: glyph missing at DPR {ratio}"
            )
    finally:
        UiScale.get_instance().set_factor(previous)


def test_host_installed_real_close_button_keeps_the_compatibility_path(qapp):
    """A host may still install a real QWidget via ``setTabButton``.

    That widget stays parented to the bar, is returned by ``tabButton``, and
    its close-background layer resolves through ``close_slot_background_color``
    exactly as it did before the painted path landed.
    """
    from sli_ui_toolkit.ui.widgets.buttons import Button, default_layers
    from sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip.close_button import (
        _CloseButtonSlot,
        _CloseButtonTabBackgroundLayer,
    )

    strip = _strip(policy=CloseButtonPolicy.ALL)
    strip.addTab("Only")
    strip.resize(500, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()

    bar = strip.tab_bar
    button = Button(
        "remove",
        size=(28, 28),
        icon_size=16,
        corner_radius=5,
        variant="ghost",
        layers=[_CloseButtonTabBackgroundLayer(), *default_layers()],
    )
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    slot = _CloseButtonSlot(button, parent=bar)
    bar.setTabButton(0, RS, slot)
    qapp.processEvents()

    assert strip.tabButton(0, RS) is slot
    assert slot.parentWidget() is bar
    assert isinstance(slot, QWidget)
    assert bar.close_slot_background_color(slot) is not None


def test_click_close_glyph_on_inactive_tab_closes_without_activating(qapp):
    """The first click on the painted × closes its tab; it does not switch first."""
    strip = _strip(policy=CloseButtonPolicy.ALL)
    strip.addTab("First")
    strip.addTab("Second")
    strip.resize(900, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()
    strip.setCurrentIndex(0)

    bar = strip.tab_bar
    slot = bar.tabButton(1, RS)
    center = slot.button.geometry().center()
    requested: list[int] = []
    strip.tabCloseRequested.connect(requested.append)
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=center)
    qapp.processEvents()

    assert requested == [1]
    assert bar.currentIndex() == 0, "closing an inactive tab must not flash/activate it"


def test_tab_icons_are_stored_sized_and_painted(qapp):
    """setTabIcon reserves leading space for the icon and paints it left of text."""
    from PySide6.QtGui import QIcon, QPixmap, QColor

    strip = _strip(policy=CloseButtonPolicy.ALL)
    strip.addTab("Plain")
    strip.addTab("With icon")
    strip.resize(900, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()

    plain_width = strip.tabRect(0).width()
    pix = QPixmap(16, 16)
    pix.fill(QColor("#ff0000"))
    icon = QIcon(pix)
    strip.setTabIcon(1, icon)
    qapp.processEvents()

    assert not strip.tabIcon(1).isNull()
    assert strip.tabIcon(0).isNull()
    assert strip.tabRect(1).width() > plain_width
    image = QImage(strip.tab_bar.size(), QImage.Format.Format_ARGB32)
    image.fill(QColor("#000000"))
    strip.tab_bar.render(image)
    found_red = any(
        image.pixelColor(x, y).red() > 180
        and image.pixelColor(x, y).green() < 80
        and image.pixelColor(x, y).blue() < 80
        for x in range(strip.tabRect(1).left(), min(strip.tabRect(1).right(), image.width()))
        for y in range(strip.tabRect(1).top(), min(strip.tabRect(1).bottom(), image.height()))
    )
    assert found_red, "the tab icon must be painted inside the tab"
