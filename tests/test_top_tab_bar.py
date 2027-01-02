from __future__ import annotations

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QLabel, QWidget

from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState
from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.constants import TAB_SPACING
from sli_ui_toolkit.widgets import TopTabBar, TopTabHost, TopTabItem


def test_top_tab_bar_selection(qapp):
    bar = TopTabBar()
    bar.add_item("Standard")
    bar.add_item("Manual")
    bar.add_item("Output")

    assert bar.count() == 3
    assert bar.currentIndex() == -1

    bar.setCurrentIndex(1)
    assert bar.currentIndex() == 1
    assert bar._tabs[1].button.isChecked()
    assert ButtonState.CHECKED in bar._tabs[1].button.region_states("_main")
    assert not bar._tabs[0].button.isChecked()

    bar.setTabText(1, "CLI")
    assert bar.tabText(1) == "CLI"
    bar.deleteLater()


def test_top_tab_bar_set_items(qapp):
    bar = TopTabBar()
    bar.set_items([TopTabItem("A"), ("B", "data-b"), "C"])
    assert bar.count() == 3
    assert bar.tabText(0) == "A"
    assert bar.tabData(1) == "data-b"
    bar.deleteLater()


def test_top_tab_bar_keeps_fixed_gap_for_selection_frame(qapp):
    """Selected folder outline must not crowd neighbours — spacing is fixed."""
    bar = TopTabBar()
    bar.add_item("Standard")
    bar.add_item("Manual CLI")
    bar.add_item("Output")
    bar.add_item("Export log")
    bar.setCurrentIndex(0)
    bar.resize(bar.sizeHint())
    bar.show()
    qapp.processEvents()

    assert bar._layout.spacing() == TAB_SPACING
    gaps = []
    for index in range(1, bar.count()):
        prev = bar._tabs[index - 1].button.geometry()
        curr = bar._tabs[index].button.geometry()
        gaps.append(curr.x() - (prev.x() + prev.width()))
    assert gaps == [TAB_SPACING] * (bar.count() - 1)
    assert bar.sizeHint().width() >= sum(
        tab.button.width() for tab in bar._tabs
    ) + TAB_SPACING * (bar.count() - 1)
    bar.deleteLater()


def test_top_tab_label_is_not_falsely_elided(qapp):
    """Width already includes TAB_H_PAD — paint must not subtract it again."""
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtCore import Qt

    from sli_ui_toolkit.ui.managers.ui_font import paint_font
    from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.tab_button import TopTabButton

    text = "Ручной ввод CLI"
    button = TopTabButton(text=text, size=(0, 32), variant="top_tab")
    button.setFixedWidth(button.sizeHint().width())
    fm = QFontMetrics(paint_font(button))
    painted = fm.elidedText(
        text,
        Qt.TextElideMode.ElideRight,
        max(0, button.width() - 4),
    )
    assert painted == text
    button.deleteLater()


def test_top_tab_bar_does_not_overlap_when_squeezed(qapp):
    """Narrow parent must clip the strip, never stack Fixed tabs on each other."""
    bar = TopTabBar()
    for label in ("Стандартный", "Ручной ввод CLI", "Вывод", "Логи"):
        bar.add_item(label)
    needed = bar.sizeHint().width()
    assert needed > 200

    bar.resize(200, bar.sizeHint().height())
    bar.show()
    qapp.processEvents()

    assert bar._strip.width() == needed
    for index in range(1, bar.count()):
        prev = bar._tabs[index - 1].button.geometry()
        curr = bar._tabs[index].button.geometry()
        assert curr.x() - (prev.x() + prev.width()) == TAB_SPACING
    bar.deleteLater()


def test_top_tab_host_qtabwidget_api(qapp):
    host = TopTabHost()
    pages = [QLabel(f"page-{i}") for i in range(3)]
    for i, page in enumerate(pages):
        host.addTab(page, f"Tab {i}")

    assert host.count() == 3
    assert host.currentIndex() == 0
    assert host.currentWidget() is pages[0]
    assert host.indexOf(pages[2]) == 2
    assert host.tabText(1) == "Tab 1"

    host.setCurrentIndex(2)
    assert host.pages_stack.currentIndex() == 2
    assert host.currentWidget() is pages[2]

    host.setCurrentWidget(pages[1])
    assert host.currentIndex() == 1

    host.setTabText(1, "Renamed")
    assert host.tabText(1) == "Renamed"
    assert host._labels[1] == "Renamed"

    host.removeTab(0)
    assert host.count() == 2
    assert host.indexOf(pages[1]) == 0
    host.deleteLater()


def test_top_tab_host_selected_cover_maps_via_host(qapp):
    host = TopTabHost()
    pages = [QLabel(f"p{i}") for i in range(2)]
    for i, page in enumerate(pages):
        host.addTab(page, f"T{i}")
    host.resize(320, 240)
    host.show()
    qapp.processEvents()

    cover = host._selected_tab_cover_in_pane(host._pane)
    assert cover is not None
    assert cover.width() > 0
    assert cover.top() == 0
    host.deleteLater()


def test_top_tab_host_applies_rounded_content_clip(qapp):
    host = TopTabHost()
    host.addTab(QLabel("page"), "One")
    host.resize(320, 240)
    host.show()
    qapp.processEvents()
    host._apply_content_clip()

    # Masks were removed — they caused neighbour-framebuffer bleed.
    assert host.pages_stack.mask().isEmpty()


def test_close_policy_disabled_by_default(qapp):
    bar = TopTabBar()
    bar.add_item("One")
    bar.add_item("Two")
    assert bar._tabs[0].close_button is None
    assert bar._tabs[1].close_button is None
    bar.deleteLater()


def test_close_button_emits_tab_close_requested_and_does_not_select(qapp):
    from PySide6.QtWidgets import QWidget

    from sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip import (
        CloseButtonPolicy,
    )

    bar = TopTabBar(close_policy=CloseButtonPolicy.ALL)
    bar.add_item("One")
    bar.add_item("Two")
    bar.resize(bar.sizeHint())
    bar.show()
    qapp.processEvents()
    closed = []
    bar.tabCloseRequested.connect(closed.append)

    # close is a real button next to the tab: clicking it closes, not selects
    close0 = bar._tabs[0].close_button
    assert isinstance(close0, QWidget)
    close0.click()
    assert closed == [0]
    assert bar.currentIndex() == -1
    # clicking the tab body selects, no close
    bar._tabs[0].button.click()
    assert closed == [0]
    assert bar.currentIndex() == 0
    bar.deleteLater()


def test_close_buttons_widen_the_strip(qapp):
    from sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip import (
        CloseButtonPolicy,
    )

    plain = TopTabBar()
    plain.add_item("One")
    closable = TopTabBar(close_policy=CloseButtonPolicy.ALL)
    closable.add_item("One")
    assert closable._content_width() > plain._content_width()
    assert closable._tabs[0].close_button.width() == closable._close_size
    plain.deleteLater()
    closable.deleteLater()


def test_close_button_lives_inside_the_tab(qapp):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    from sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip import (
        CloseButtonPolicy,
    )

    bar = TopTabBar(close_policy=CloseButtonPolicy.ALL)
    bar.add_item("One")
    bar.resize(bar.sizeHint())
    bar.show()
    qapp.processEvents()

    tab = bar._tabs[0].button
    close = bar._tabs[0].close_button
    assert close is not None
    # the close button is embedded in the tab, at its right edge
    assert close.parentWidget() is tab
    assert tab.rect().contains(close.geometry().center())
    assert close.geometry().right() <= tab.width() - 4
    # A pointer over the embedded close region keeps the whole tab hovered
    # (the close button sits inside the tab's own rect).
    local = close.mapTo(tab, close.rect().center())
    tab.mouseMoveEvent(
        QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(local),
            QPointF(tab.mapToGlobal(local)),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    assert ButtonState.HOVERED in tab.region_states("_main")
    assert tab._hovered_region == "_main"
    assert tab._hovered is True
    bar.deleteLater()


def test_close_slot_background_follows_bar_state(qapp):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QEnterEvent

    from sli_ui_toolkit.theme import ThemeManager

    tm = ThemeManager.get_instance()
    tm.register_palettes(
        {
            "surface.background": "#123456",
            "button.toggle.background.hover": "#654321",
            "Window": "#ffffff",
            "dialog.text": "#111111",
        },
        {
            "surface.background": "#abcdef",
            "button.toggle.background.hover": "#fedcba",
            "Window": "#000000",
            "dialog.text": "#dddddd",
        },
    )
    tm.set_theme("light", qapp)

    from sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip import (
        CloseButtonPolicy,
    )

    bar = TopTabBar(close_policy=CloseButtonPolicy.ALL)
    bar.add_item("One")
    bar.resize(bar.sizeHint())
    bar.show()
    qapp.processEvents()
    tab = bar._tabs[0].button
    tab.setHoverActive(False)
    # unselected, unhovered -> transparent slot
    assert bar.close_slot_background_color_for(tab) is None
    # explicit hover state owned by Button/HoverCoordinator -> hover token
    center = tab.rect().center()
    qapp.sendEvent(
        tab,
        QEnterEvent(QPointF(center), QPointF(center), QPointF(tab.mapToGlobal(center))),
    )
    assert ButtonState.HOVERED in tab.region_states("_main")
    assert bar.close_slot_background_color_for(tab).name() == "#654321"
    assert tab._hovered is True
    qapp.sendEvent(tab, QEvent(QEvent.Type.Leave))
    assert ButtonState.HOVERED not in tab.region_states("_main")
    assert bar.close_slot_background_color_for(tab) is None
    # selected -> tab background token
    bar.setCurrentIndex(0)
    assert bar.close_slot_background_color_for(tab).name() == "#123456"
    bar.deleteLater()


def _host_with_pages(**kwargs) -> TopTabHost:
    host = TopTabHost(**kwargs)
    for name in ("one", "two"):
        page = QWidget()
        page.setObjectName(name)
        host.addTab(page, name)
    return host


def test_a_host_that_paints_no_pane_keeps_the_page_gutter_without_a_frame(qapp):
    """A pane that paints nothing must not stay in the tree as an empty QFrame.

    RVE's hosts pass `pane_fill_token=None`, `pane_radius=0`, `chrome_inset=0` and `TabStyle(border=False)`: the frame
    painted nothing and its only job was the page gutter (the QSS `padding:5px 10px` the Designer's `QStackedWidget`
    carried). `QStackedLayout` ignores the LAYOUT's margins, but honours the WIDGET's `contentsRect`, so the stack can
    own the gutter itself and the frame goes (owner, 2026-11-23: BlinkTable's tabs have no such level).
    """
    from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.pane import TopTabPane
    from sli_ui_toolkit.widgets import TabStyle

    host = _host_with_pages(pane_fill_token=None, pane_radius=0, chrome_inset=0, pane_inset=(10, 5, 10, 5),
                            tab_style=TabStyle(border=False))
    host.resize(400, 300)
    host.show()
    qapp.processEvents()

    assert host._pane is None, "nothing is painted, so there is no frame to keep"
    assert host.findChild(TopTabPane) is None, "the empty frame must not be in the widget tree"
    assert host.pages_stack.parentWidget() is host, "the page stack is the host's own child"
    margins = host.pages_stack.contentsMargins()
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (10, 5, 10, 5), (
        "the stack carries the page gutter as its own contents margins")

    page = host.pages_stack.currentWidget()
    assert page.geometry() == host.pages_stack.contentsRect(), (
        f"the page must sit at the stack's contents rect: page {page.geometry().getRect()} vs "
        f"contents {host.pages_stack.contentsRect().getRect()}")
    host.close()


def test_a_host_with_a_pane_surface_keeps_its_frame(qapp):
    """The default host paints the pane (fill token, rounded radius, a border), so its frame stays and insets the pages."""
    from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.pane import TopTabPane

    host = _host_with_pages(pane_inset=(10, 5, 10, 5))
    host.resize(400, 300)
    host.show()
    qapp.processEvents()

    pane = host.findChild(TopTabPane)
    assert pane is not None, "a host with a pane surface must still have its frame"
    assert host.pages_stack.parentWidget() is pane, "with a frame, the stack lives inside it"
    margins = host.pages_stack.contentsMargins()
    assert (margins.left(), margins.top()) == (0, 0), "with a frame the gutter is the frame's layout margins"
    page = host.pages_stack.currentWidget()
    assert page.geometry().getRect() == (0, 0, host.pages_stack.width(), host.pages_stack.height()), (
        f"with a frame the page fills the stack: {page.geometry().getRect()}")
    host.close()


def test_tab_change_guard_vetoes_a_click_before_any_index_moves(qapp):
    """The host's unsaved-changes question must run BEFORE the switch, not as a revert after it."""
    bar = TopTabBar()
    bar.add_item("Standard")
    bar.add_item("Manual")
    bar.add_item("Output")
    bar.setCurrentIndex(0)
    seen_at_ask: list[tuple[int, int]] = []

    def guard(index: int) -> bool:
        seen_at_ask.append((bar.currentIndex(), index))
        return False

    bar.set_tab_change_guard(guard)
    changed: list[int] = []
    bar.currentChanged.connect(changed.append)
    try:
        bar._tabs[2].button.click()
        assert seen_at_ask == [(0, 2)], "the guard must be asked while the old tab is still current"
        assert bar.currentIndex() == 0, "a vetoed click switched tabs anyway"
        assert changed == [], "a vetoed click still emitted currentChanged"

        # Keyboard activation goes through the same veto.
        bar._set_focused_index(1)
        assert bar._activate_focused() is False
        assert bar.currentIndex() == 0

        # Programmatic switches bypass the guard by design.
        bar.setCurrentIndex(1)
        assert bar.currentIndex() == 1
        assert changed == [1]

        # Allowing the guard lets the very next click through.
        bar.set_tab_change_guard(lambda index: True)
        bar._tabs[2].button.click()
        assert bar.currentIndex() == 2
    finally:
        bar.deleteLater()


# --- painted-tab path (wave W2) -------------------------------------------

def _mouse(bar, kind, pos):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    event = QMouseEvent(
        kind,
        QPointF(pos),
        Qt.MouseButton.LeftButton if kind != QEvent.Type.MouseMove else Qt.MouseButton.NoButton,
        Qt.MouseButton.LeftButton if kind != QEvent.Type.MouseMove else Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    if kind == QEvent.Type.MouseButtonPress:
        bar.mousePressEvent(event)
    elif kind == QEvent.Type.MouseButtonRelease:
        bar.mouseReleaseEvent(event)
    else:
        bar.mouseMoveEvent(event)


def _click(bar, pos):
    from PySide6.QtCore import QEvent

    _mouse(bar, QEvent.Type.MouseButtonPress, pos)
    _mouse(bar, QEvent.Type.MouseButtonRelease, pos)


def test_painted_tabs_own_no_per_tab_child_widgets(qapp):
    """Painted mode paints tabs in the bar; a host factory keeps the child path."""
    from PySide6.QtWidgets import QPushButton

    from sli_ui_toolkit.ui.widgets.buttons import Button
    from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.tab_button import TopTabButton

    bar = TopTabBar(painted_tabs=True)
    for name in ("One", "Two", "Three", "Four"):
        bar.add_item(name)
    assert bar.count() == 4
    assert bar.findChildren(Button) == []
    assert bar.findChildren(TopTabButton) == []
    assert len(bar._painted_rects) == 4

    # The compatibility fallback: passing a factory always yields real child
    # widgets, even when painted_tabs was requested. A host-built button owns
    # its look, so the bar only drives the Qt check state + chrome hooks.
    class FactoryButton(QPushButton):
        def setBorderColor(self, color):
            pass

        def setForegroundColor(self, color):
            pass

        def set_show_indicator(self, show):
            pass

    made: list[QPushButton] = []

    def factory(text, height, style):
        button = FactoryButton(text)
        button.setCheckable(True)
        button.setFixedHeight(height)
        made.append(button)
        return button

    fallback = TopTabBar(tab_factory=factory, painted_tabs=True)
    fallback.add_item("Host-built")
    assert len(made) == 1
    assert fallback.findChildren(QPushButton) == made
    assert fallback._tabs[0].button is made[0]
    fallback.setCurrentIndex(0)
    assert made[0].isChecked()
    bar.deleteLater()
    fallback.deleteLater()


def test_painted_tabs_selection_hover_click_keys_text_and_data(qapp):
    from PySide6.QtCore import QEvent

    bar = TopTabBar(painted_tabs=True)
    for name in ("Standard", "Manual CLI", "Output"):
        bar.add_item(name)
    bar.resize(bar.sizeHint())
    bar.show()
    qapp.processEvents()

    bar.setCurrentIndex(0)
    assert bar._tabs[0].button.isChecked()
    assert not bar._tabs[1].button.isChecked()
    bar.setTabText(0, "Renamed")
    assert bar.tabText(0) == "Renamed"
    bar.setTabData(0, "payload")
    assert bar.tabData(0) == "payload"

    # Hover follows the painted rect (no child button to report it).
    rect1 = bar._painted_tab_rect(1)
    _mouse(bar, QEvent.Type.MouseMove, rect1.center())
    assert bar._hover_index == 1
    assert bar._tabs[1].button._hovered is True

    # A click on a painted tab selects it.
    _click(bar, rect1.center())
    assert bar.currentIndex() == 1

    # Focus moves without selecting; Enter/Space activates the focused tab.
    bar._set_focused_index(2)
    assert bar.currentIndex() == 1
    assert bar._activate_focused() is True
    assert bar.currentIndex() == 2
    bar.deleteLater()


def test_painted_tab_bar_resize_reuses_cached_widths(qapp):
    bar = TopTabBar(painted_tabs=True)
    for name in ("One", "Two", "Three"):
        bar.add_item(name)
    bar.show()
    qapp.processEvents()
    calls: list[int] = []
    real = bar._painted_natural_width

    def measure(index: int) -> int:
        calls.append(index)
        return real(index)

    bar._painted_natural_width = measure
    bar.resize(120, bar.sizeHint().height())
    bar.resize(320, bar.sizeHint().height())
    qapp.processEvents()
    assert calls == [], "a painted bar resize re-measured every tab's font width"
    assert [bar.tabRect(index).width() for index in range(3)] == bar._painted_widths
    bar.deleteLater()


def test_painted_tabs_honour_change_guard_and_close_region(qapp):
    from sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip import (
        CloseButtonPolicy,
    )

    bar = TopTabBar(painted_tabs=True, close_policy=CloseButtonPolicy.ALL)
    for name in ("One", "Two"):
        bar.add_item(name)
    bar.resize(bar.sizeHint())
    bar.show()
    qapp.processEvents()

    bar.setCurrentIndex(0)
    seen: list[tuple[int, int]] = []

    def guard(index):
        seen.append((bar.currentIndex(), index))
        return False

    bar.set_tab_change_guard(guard)
    _click(bar, bar._painted_tab_rect(1).center())
    assert seen == [(0, 1)]
    assert bar.currentIndex() == 0

    # The close affordance emits its own signal and never selects.
    closed: list[int] = []
    bar.tabCloseRequested.connect(closed.append)
    _click(bar, bar._close_rect(1).center())
    assert closed == [1]
    assert bar.currentIndex() == 0
    bar.deleteLater()


def test_painted_tab_bar_accessible_description_follows_focus_and_rename(qapp):
    bar = TopTabBar(painted_tabs=True)
    for name in ("Standard", "Manual", "Output"):
        bar.add_item(name)
    bar.resize(bar.sizeHint())
    bar.show()
    qapp.processEvents()

    bar.setCurrentIndex(0)
    description = bar.accessibleDescription()
    assert "Focused tab: Standard." in description
    assert "Left and Right move between tabs" in description

    bar._set_focused_index(2)
    assert "Focused tab: Output." in bar.accessibleDescription()

    bar.setTabText(2, "Renamed")
    assert "Focused tab: Renamed." in bar.accessibleDescription()

    bar.clear()
    assert "Focused tab" not in bar.accessibleDescription()
    bar.deleteLater()


def test_painted_close_region_offers_tooltip_only_on_the_close_glyph(qapp, monkeypatch):
    from PySide6.QtCore import QEvent, QPoint
    from PySide6.QtGui import QHelpEvent
    from PySide6.QtWidgets import QApplication, QToolTip

    from sli_ui_toolkit.ui.widgets.atomic.tooltips import PathTooltip
    from sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip import CloseButtonPolicy

    def _forbidden(*_args, **_kwargs):
        raise AssertionError("native QToolTip must not be used")

    monkeypatch.setattr(QToolTip, "showText", _forbidden)
    monkeypatch.setattr(QToolTip, "hideText", _forbidden)
    tip = PathTooltip.get_instance()
    tip.hide_tooltip()
    bar = TopTabBar(painted_tabs=True, close_policy=CloseButtonPolicy.ALL)
    bar.add_item("First")
    bar.add_item("Second")
    bar.resize(bar.sizeHint())
    bar.show()
    qapp.processEvents()

    close_pos = bar._close_rect(1).center()
    QApplication.sendEvent(
        bar,
        QHelpEvent(QEvent.Type.ToolTip, close_pos, bar.mapToGlobal(close_pos)),
    )
    assert tip._is_tooltip_visible()
    assert tip._shown_text == "Close"

    rect = bar._painted_tab_rect(1)
    body_pos = QPoint(rect.left() + 4, rect.center().y())
    QApplication.sendEvent(
        bar,
        QHelpEvent(QEvent.Type.ToolTip, body_pos, bar.mapToGlobal(body_pos)),
    )
    assert not tip._is_tooltip_visible()
    tip.hide_tooltip()
    bar.deleteLater()


def test_painted_tabs_scroll_overflow_wheel_and_elide(qapp):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication

    bar = TopTabBar(painted_tabs=True)
    for name in ("One", "Two", "Three", "Four", "Five", "Six"):
        bar.add_item(name)
    bar.resize(190, bar.sizeHint().height())
    bar.show()
    qapp.processEvents()

    maximum = bar.required_width() - bar.width()
    assert maximum > 0, "six tabs must overflow this narrow bar"
    bar.set_scroll_offset(10_000)
    assert bar.scroll_offset() == maximum
    assert bar._painted_tab_rect(0).x() < 0, "scrolled-off tab moves left of the bar"
    bar.set_scroll_offset(0)
    assert bar.scroll_offset() == 0
    assert bar._painted_tab_rect(0).left() >= 0

    pos = QPointF(bar.width() / 2, bar.height() / 2)
    wheel = QWheelEvent(
        pos,
        QPointF(bar.mapToGlobal(pos.toPoint())),
        QPoint(0, 0),
        QPoint(0, -120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(bar, wheel)
    assert bar.scroll_offset() > 0, "the wheel must scroll an overflowing painted strip"

    bar.add_item("A very long label that cannot fit a 30px tab")
    narrow = bar._painted_elided_text(bar.count() - 1, QRect(0, 0, 30, 24))
    assert narrow.endswith("…"), "a squeezed painted label must elide, not clip mid-glyph"
    bar.deleteLater()


def test_painted_tabs_refit_on_font_scale_and_theme(qapp):
    """Scale/font/theme changes re-derive widths; no cached width survives."""
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    from sli_ui_toolkit.managers import UiFont
    from sli_ui_toolkit.theme import ThemeManager

    app = QApplication.instance()
    manager = UiFont.get_instance()
    previous = QFont(app.font())
    try:
        app.setFont(QFont(previous.family(), 10))
        manager.sync_from_application()
        qapp.processEvents()
        qapp.processEvents()

        bar = TopTabBar(painted_tabs=True)
        bar.add_item("Short")
        bar.add_item("A considerably longer tab label")
        before = list(bar._painted_widths)

        app.setFont(QFont(previous.family(), 24))
        manager.sync_from_application()
        qapp.processEvents()
        qapp.processEvents()

        after = list(bar._painted_widths)
        assert after[1] > before[1], "a larger font must widen the painted tab"
        assert bar._painted_tab_rect(1).width() == after[1]

        # A theme change must not leave a stale width behind either.
        ThemeManager.get_instance().theme_changed.emit()
        assert bar._painted_widths == after
        bar.deleteLater()
    finally:
        app.setFont(previous)
        manager.sync_from_application()
        qapp.processEvents()
        qapp.processEvents()
