"""In-window overlays keep hover ownership on their anchor/owner chain.

A surface reparented onto the host window overlay (``attach_in_window_widget``)
is no longer a Qt descendant of the control it belongs to, so
``QApplication.widgetAt`` returns the overlay/row as the top widget while the
pointer sits over a scroll area.  ``HoverCoordinator`` must still treat the
overlay's anchor as the semantic hover target for the widgets behind it, while
the overlay's own controls keep their own hover and unrelated widgets stay
unhovered.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.config import configure_toolkit
from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import OverlayScrollArea
from sli_ui_toolkit.ui.widgets.helpers import (
    hover_coordinator,
    register_hover_widget,
)
from sli_ui_toolkit.ui.widgets.helpers.scrollbar_policy import ScrollbarPolicy
from sli_ui_toolkit.widgets import Button, ComboBox, SimpleOptionsFlyout


class _OverlayLayer:
    """Minimal in-window overlay layer implementing the host contract."""

    def __init__(self, host: QWidget) -> None:
        self._host = host

    @property
    def host(self) -> QWidget:
        return self._host

    def attach(self, widget: QWidget) -> None:
        if widget is None or widget.parentWidget() is self._host:
            return
        was_visible = widget.isVisible()
        widget.setParent(self._host)
        if was_visible:
            widget.show()
            widget.raise_()
        else:
            widget.hide()

    def anchor_rect(self, anchor: QWidget) -> QRect:
        top_left = anchor.mapToGlobal(QPoint(0, 0)) - self._host.mapToGlobal(
            QPoint(0, 0)
        )
        return QRect(top_left, anchor.size())

    def available_rect(self) -> QRect:
        return self._host.rect()

    def clamp_rect(self, rect: QRect, margin: int = 8) -> QRect:
        bounds = self._host.rect().adjusted(margin, margin, -margin, -margin)
        if bounds.width() <= 0 or bounds.height() <= 0:
            return rect
        width = min(rect.width(), bounds.width())
        height = min(rect.height(), bounds.height())
        x = max(bounds.left(), min(rect.x(), bounds.right() - width + 1))
        y = max(bounds.top(), min(rect.y(), bounds.bottom() - height + 1))
        return QRect(x, y, width, height)

    def contains_global(self, widget: QWidget, global_pos: QPoint) -> bool:
        if widget is None or not widget.isVisible():
            return False
        return widget.rect().contains(widget.mapFromGlobal(global_pos))


class _HoverProbe(QWidget):
    """Registered hover widget outside the anchor chain; records its state."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.hovered = False
        register_hover_widget(self)

    def setHoverActive(self, active: bool) -> None:
        self.hovered = bool(active)


def _pin_cursor(monkeypatch, point: QPoint) -> None:
    """Pin both cursor readers at *point* (the pointer never moves offscreen)."""
    import importlib

    from sli_ui_toolkit.ui.widgets.buttons import events as button_events

    hover_module = importlib.import_module(
        "sli_ui_toolkit.ui.widgets.helpers.hover_coordinator"
    )

    class _CursorAt:
        @staticmethod
        def pos() -> QPoint:
            return point

    monkeypatch.setattr(button_events, "QCursor", _CursorAt)
    monkeypatch.setattr(hover_module, "QCursor", _CursorAt)


def _build_scene(qtbot, policy: ScrollbarPolicy):
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(720, 560)
    layer = _OverlayLayer(host)
    configure_toolkit(overlay_resolver=lambda anchor: layer)

    area = OverlayScrollArea(host, scrollbar_policy=policy)
    area.setGeometry(30, 30, 380, 250)
    content = QWidget()
    content.setMinimumHeight(900)
    area.setWidget(content)

    combo = ComboBox(content)
    combo.addItems([f"item-{i}" for i in range(40)])
    combo.setMaxVisibleItems(8)
    combo.setGeometry(24, 24, 240, 34)

    outsider = _HoverProbe(host)
    outsider.setGeometry(560, 60, 120, 36)
    outsider.show()

    host.show()
    qtbot.waitExposed(host)
    return host, area, content, combo, outsider


def _area_bar(area: OverlayScrollArea):
    return area.custom_v_scrollbar


def _assert_content_hover_held(area: OverlayScrollArea) -> None:
    bar = _area_bar(area)
    assert area._pointer_over_area is True, (
        "the scroll area lost content hover while the pointer stayed on it "
        "through the in-window overlay"
    )
    assert bar._wake_hold is True
    assert bar.isVisible(), "the content-hover scrollbar was torn off"
    assert bar._anim_alpha == 1.0
    assert not bar._fade_running


@pytest.mark.parametrize(
    "policy",
    [ScrollbarPolicy.browser(), ScrollbarPolicy.hover_hold()],
    ids=["browser", "hover_hold"],
)
def test_combo_dropdown_overlay_keeps_scroll_area_content_hover(
    qtbot, qapp, monkeypatch, policy
):
    host, area, _content, combo, outsider = _build_scene(qtbot, policy)
    assert outsider.hovered is False
    assert outsider in hover_coordinator()._widgets

    coord = hover_coordinator()
    field_global = combo.mapToGlobal(combo.rect().center())
    _pin_cursor(monkeypatch, field_global)
    coord.reconcile(field_global)
    _assert_content_hover_held(area)

    transitions: list[bool] = []
    original_set_hover = area.setHoverActive

    def _recording_set_hover(active: bool) -> None:
        transitions.append(bool(active))
        original_set_hover(active)

    area.setHoverActive = _recording_set_hover

    combo.showDropdown()
    qapp.processEvents()
    overlay = combo._overlay
    assert overlay is not None and overlay.isVisible()
    assert overlay.parentWidget() is host, "the dropdown must use the overlay layer"
    top = QApplication.widgetAt(field_global)
    assert top is overlay or (top is not None and overlay.isAncestorOf(top)), (
        "test setup: the pointer must now hit the in-window overlay, not the field"
    )

    coord.reconcile(field_global)
    _assert_content_hover_held(area)
    assert False not in transitions, "the bar was torn off when the overlay opened"
    assert outsider.hovered is False, (
        "a registered widget outside the anchor chain must not gain hover "
        "through the overlay"
    )

    combo.hideDropdown()
    qapp.processEvents()
    coord.reconcile(field_global)
    _assert_content_hover_held(area)
    assert False not in transitions, (
        "the bar was hidden/re-shown across the dropdown open-close cycle "
        "without the pointer moving"
    )
    assert outsider.hovered is False


def test_overlay_rows_and_scrollbar_keep_own_hover(qtbot, qapp, monkeypatch):
    host, area, _content, combo, outsider = _build_scene(
        qtbot, ScrollbarPolicy.browser()
    )
    coord = hover_coordinator()
    field_global = combo.mapToGlobal(combo.rect().center())
    _pin_cursor(monkeypatch, field_global)
    coord.reconcile(field_global)

    combo.showDropdown()
    qapp.processEvents()
    overlay = combo._overlay
    assert overlay is not None and overlay.isVisible()
    assert overlay.custom_v_scrollbar.isVisible()

    slot = overlay.slot_for_index(combo.currentIndex())
    assert slot is not None and slot.isVisible()
    row_global = slot.mapToGlobal(slot.rect().center())
    _pin_cursor(monkeypatch, row_global)
    coord.reconcile(row_global)
    _assert_content_hover_held(area)
    assert slot._hovered_region is not None, "a dropdown row lost its own hover"
    assert outsider.hovered is False

    scrollbar = overlay.custom_v_scrollbar
    bar_global = scrollbar.mapToGlobal(scrollbar.rect().center())
    _pin_cursor(monkeypatch, bar_global)
    coord.reconcile(bar_global)
    _assert_content_hover_held(area)
    assert scrollbar._hovered is True, "the dropdown scrollbar lost its own hover"
    assert outsider.hovered is False

    combo.hideDropdown()


def test_flyout_anchored_inside_scroll_area_inherits_content_hover(
    qtbot, qapp, monkeypatch
):
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(720, 560)
    layer = _OverlayLayer(host)
    configure_toolkit(overlay_resolver=lambda anchor: layer)

    area = OverlayScrollArea(host, scrollbar_policy=ScrollbarPolicy.browser())
    area.setGeometry(30, 30, 380, 250)
    content = QWidget()
    content.setMinimumHeight(900)
    area.setWidget(content)
    anchor = Button(text="options", parent=content, size=(160, 34))
    anchor.setGeometry(24, 24, 160, 34)

    outsider = _HoverProbe(host)
    outsider.setGeometry(560, 60, 120, 36)
    outsider.show()

    flyout = SimpleOptionsFlyout(host)
    flyout.populate(["Alpha", "Beta", "Gamma"], 0)
    host.show()
    qtbot.waitExposed(host)

    coord = hover_coordinator()
    anchor_global = anchor.mapToGlobal(anchor.rect().center())
    _pin_cursor(monkeypatch, anchor_global)
    coord.reconcile(anchor_global)
    _assert_content_hover_held(area)

    flyout.show_below(anchor)
    qapp.processEvents()
    assert flyout.isVisible()
    assert flyout.parentWidget() is host, "the flyout must use the overlay layer"
    overlay_global = flyout.mapToGlobal(flyout.rect().center())
    top = QApplication.widgetAt(overlay_global)
    assert top is not None and (
        top is flyout or flyout.isAncestorOf(top)
    ), "test setup: the chosen point must hit the flyout"

    _pin_cursor(monkeypatch, overlay_global)
    coord.reconcile(overlay_global)
    _assert_content_hover_held(area)
    assert outsider.hovered is False, (
        "a widget outside the flyout's anchor chain must stay unhovered"
    )

    flyout.hide()
    qapp.processEvents()
    coord.reconcile(overlay_global)
    _assert_content_hover_held(area)
    assert outsider.hovered is False


def test_opening_dropdown_with_real_leave_events_keeps_content_hover(
    qtbot, qapp, monkeypatch
):
    """Opening the overlay makes Qt send Leave to the covered area while the pointer stays on it.

    The anchor chain alone is not enough: the Leave deliveries themselves used to
    clear the scroll area's hover before any reconcile ran, so the next pointer move
    or overlay close re-armed the HOVER_WIDGET scrollbar flash.
    """
    host, area, content, combo, outsider = _build_scene(
        qtbot, ScrollbarPolicy.browser()
    )
    coord = hover_coordinator()
    field_global = combo.mapToGlobal(combo.rect().center())
    _pin_cursor(monkeypatch, field_global)
    coord.reconcile(field_global)
    _assert_content_hover_held(area)

    transitions: list[bool] = []
    original = area.setHoverActive

    def _recording(active: bool) -> None:
        before = bool(getattr(area, "_pointer_over_area", False))
        original(active)
        after = bool(getattr(area, "_pointer_over_area", False))
        if after != before:
            transitions.append(after)

    area.setHoverActive = _recording
    try:
        combo.showDropdown()
        qapp.processEvents()
        assert combo._overlay is not None and combo._overlay.isVisible()
        # Qt's real event order when the overlay appears under the stationary pointer.
        for widget in (combo, content, area.viewport(), area):
            QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))
        qapp.processEvents()
        _assert_content_hover_held(area)
        assert transitions == [], (
            f"opening the dropdown changed content hover on Leave: {transitions}"
        )
        assert outsider.hovered is False
    finally:
        area.setHoverActive = original
        combo.hideDropdown()
        qapp.processEvents()


@pytest.mark.parametrize(
    "policy",
    [ScrollbarPolicy.browser(), ScrollbarPolicy.hover_hold()],
    ids=["browser", "hover_hold"],
)
def test_moving_outside_dropdown_onto_content_does_not_retrigger_hover(
    qtbot, qapp, monkeypatch, policy
):
    """Open combo -> move onto still-content area: hover stays true, no False/True edge."""
    host, area, content, combo, outsider = _build_scene(qtbot, policy)
    coord = hover_coordinator()
    field_global = combo.mapToGlobal(combo.rect().center())
    _pin_cursor(monkeypatch, field_global)
    coord.reconcile(field_global)
    _assert_content_hover_held(area)

    combo.showDropdown()
    qapp.processEvents()
    overlay = combo._overlay
    assert overlay is not None and overlay.isVisible()
    overlay_rect = QRect(overlay.mapToGlobal(QPoint(0, 0)), overlay.size())

    # A point inside the scroll area's viewport but outside the dropdown card.
    viewport = area.viewport()
    content_global = None
    for local in (
        QPoint(4, viewport.height() - 4),
        QPoint(viewport.width() - 4, viewport.height() - 4),
        QPoint(4, 4),
    ):
        candidate = viewport.mapToGlobal(local)
        top = QApplication.widgetAt(candidate)
        if (
            not overlay_rect.contains(candidate)
            and top is not None
            and (top is area or area.isAncestorOf(top))
        ):
            content_global = candidate
            break
    assert content_global is not None, "fixture could not find content outside the dropdown"

    transitions: list[bool] = []
    original = area.setHoverActive

    def _recording(active: bool) -> None:
        before = bool(getattr(area, "_pointer_over_area", False))
        original(active)
        after = bool(getattr(area, "_pointer_over_area", False))
        if after != before:
            transitions.append(after)

    area.setHoverActive = _recording
    try:
        # Overlay opens under the pointer: Leave reaches the covered area while it stays inside.
        for widget in (combo, content, viewport, area):
            QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))
        qapp.processEvents()
        # Move off the dropdown onto the still-content area: Leave the overlay,
        # then the pointer's move arrives at the content underneath.
        _pin_cursor(monkeypatch, content_global)
        slot = overlay.slot_for_index(combo.currentIndex())
        for widget in (slot, overlay):
            if widget is not None:
                QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))
        coord.reconcile(content_global)
        qapp.processEvents()
        _assert_content_hover_held(area)
        assert transitions == [], (
            f"content hover dropped/re-triggered while moving off the dropdown: {transitions}"
        )
        assert outsider.hovered is False

        # Escape/close with the pointer still on the content must not start a new hover edge.
        combo.hideDropdown()
        qapp.processEvents()
        coord.reconcile(content_global)
        _assert_content_hover_held(area)
        assert transitions == []
    finally:
        area.setHoverActive = original


def test_context_menu_popup_at_keeps_content_hover(qtbot, qapp, monkeypatch):
    """A cursor-positioned ContextMenu has no explicit placement anchor.

    ``popup_at`` must capture the widget under its opening point automatically
    so the scroll area's content hover survives the menu's Leave events and the
    pointer moving inside the menu (no manual anchor wiring per menu call site).
    """
    from sli_ui_toolkit.widgets import ContextMenu, ContextMenuAction

    host, area, content, combo, outsider = _build_scene(
        qtbot, ScrollbarPolicy.browser()
    )
    coord = hover_coordinator()
    viewport = area.viewport()
    menu_point = viewport.mapToGlobal(QPoint(140, 120))
    top = QApplication.widgetAt(menu_point)
    assert top is not None and (top is area or area.isAncestorOf(top)), (
        "fixture: the menu point must be over the scroll content"
    )
    _pin_cursor(monkeypatch, menu_point)
    coord.reconcile(menu_point)
    _assert_content_hover_held(area)

    transitions: list[bool] = []
    original = area.setHoverActive

    def _recording(active: bool) -> None:
        before = bool(getattr(area, "_pointer_over_area", False))
        original(active)
        after = bool(getattr(area, "_pointer_over_area", False))
        if after != before:
            transitions.append(after)

    area.setHoverActive = _recording
    menu = ContextMenu(
        host,
        entries=(ContextMenuAction("one", "One"), ContextMenuAction("two", "Two")),
        surface="in_window",
    )
    try:
        menu.popup_at(menu_point)
        qapp.processEvents()
        assert menu.isVisible()
        assert menu._anchor_widget is None, "cursor-positioned menu has no explicit placement anchor"
        assert menu.hover_anchor_widget() is not None, "popup_at must capture the underlying hover anchor"
        # Qt delivers Leave to the covered area when the menu maps under the pointer.
        for widget in (combo, content, viewport, area):
            QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))
        qapp.processEvents()
        _assert_content_hover_held(area)
        assert transitions == [], f"opening the context menu changed content hover: {transitions}"

        # Move within the menu (no extra anchor wiring): content hover stays held.
        menu_rect = QRect(menu.mapToGlobal(QPoint(0, 0)), menu.size())
        menu_point_inside = menu_rect.center()
        _pin_cursor(monkeypatch, menu_point_inside)
        coord.reconcile(menu_point_inside)
        qapp.processEvents()
        _assert_content_hover_held(area)
        assert transitions == []

        # Move off the menu onto still-content area: no re-trigger either.
        _pin_cursor(monkeypatch, menu_point)
        coord.reconcile(menu_point)
        qapp.processEvents()
        _assert_content_hover_held(area)
        assert transitions == []

        menu.hide()
        qapp.processEvents()
        _assert_content_hover_held(area)
        assert transitions == []
        assert outsider.hovered is False
    finally:
        area.setHoverActive = original
        menu.hide()
        menu.deleteLater()
        qapp.processEvents()
