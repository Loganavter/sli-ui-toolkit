"""Cursor-opened context menus sit flush with the pointer (shadow excluded).

The visible card (``menu.container``) must start at the cursor plus the
one-pixel shared inset: the transparent shadow margin around the flyout shell
and the card's internal content padding are never placement offsets.  Both
surfaces (``in_window`` and ``popup``), every cursor entry path (direct
``popup_at``, ``show_context_menu``, ``ContextMenuMixin`` and the label menu)
and submenu anchoring share the same geometry contract.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QRect, QSize
from PySide6.QtGui import QContextMenuEvent, QGuiApplication
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.config import configure_toolkit
from sli_ui_toolkit.ui.widgets.atomic.label_context_menu import (
    open_label_context_menu,
)
from sli_ui_toolkit.ui.widgets.atomic.text_labels import Label
from sli_ui_toolkit.ui.widgets.helpers.context_menu import ContextMenuMixin
from sli_ui_toolkit.widgets import (
    ContextMenu,
    ContextMenuAction,
    show_context_menu,
)

CURSOR_INSET = 1


def _panel_rect(menu: ContextMenu) -> QRect:
    top_left = menu.container.mapToGlobal(QPoint(0, 0))
    return QRect(top_left, menu.container.size())


def _entries() -> tuple[ContextMenuAction, ...]:
    return (
        ContextMenuAction("rename", "Rename"),
        ContextMenuAction("remove", "Remove"),
    )


def _host(qtbot, *, width: int = 640, height: int = 480) -> QWidget:
    host = QWidget()
    host.resize(width, height)
    qtbot.addWidget(host)
    host.show()
    QApplication.processEvents()
    return host


def _assert_flush_with_pointer(menu: ContextMenu, cursor: QPoint) -> None:
    panel = _panel_rect(menu)
    assert panel.topLeft() == cursor + QPoint(CURSOR_INSET, CURSOR_INSET)
    assert menu.contains_global(cursor) is False
    # The card's own content padding is internal, never an outer placement gap.
    first_row = menu._rows[0]
    row_tl = first_row.mapToGlobal(QPoint(0, 0))
    margins = menu.content_layout.contentsMargins()
    assert row_tl == panel.topLeft() + QPoint(margins.left(), margins.top())


def _screen_available() -> QRect:
    screen = QGuiApplication.primaryScreen()
    assert screen is not None
    return screen.availableGeometry()


# -- pure shared helper ------------------------------------------------------


def test_cursor_menu_geometry_body_starts_at_pointer_plus_inset():
    from sli_ui_toolkit.ui.widgets.helpers.overlay_geometry import (
        calculate_cursor_menu_geometry,
    )

    outer = calculate_cursor_menu_geometry(
        cursor=QPoint(100, 80),
        outer_size=QSize(100, 80),
        shadow_radius=8,
        available=QRect(0, 0, 800, 600),
    )
    body = outer.adjusted(8, 8, -8, -8)
    assert body.topLeft() == QPoint(100 + CURSOR_INSET, 80 + CURSOR_INSET)
    assert outer.topLeft() == QPoint(100 + CURSOR_INSET - 8, 80 + CURSOR_INSET - 8)


def test_cursor_menu_geometry_flips_at_far_edges_shadow_excluded():
    from sli_ui_toolkit.ui.widgets.helpers.overlay_geometry import (
        calculate_cursor_menu_geometry,
    )

    outer = calculate_cursor_menu_geometry(
        cursor=QPoint(790, 590),
        outer_size=QSize(100, 80),
        shadow_radius=8,
        available=QRect(0, 0, 800, 600),
    )
    body = outer.adjusted(8, 8, -8, -8)
    assert body.x() + body.width() == 790 - CURSOR_INSET
    assert body.y() + body.height() == 590 - CURSOR_INSET
    assert QRect(0, 0, 800, 600).contains(body)


def test_submenu_geometry_anchors_visible_body_to_row_edge():
    from sli_ui_toolkit.ui.widgets.helpers.overlay_geometry import (
        calculate_submenu_geometry,
    )

    anchor = QRect(100, 80, 120, 32)
    outer = calculate_submenu_geometry(
        anchor_rect=anchor,
        outer_size=QSize(100, 80),
        shadow_radius=8,
        available=QRect(0, 0, 800, 600),
    )
    body = outer.adjusted(8, 8, -8, -8)
    assert body.x() == anchor.x() + anchor.width() + 2
    assert body.y() == anchor.y()


# -- direct surface placement -------------------------------------------------


@pytest.mark.parametrize("surface", ["in_window", "popup"])
def test_context_menu_popup_at_is_flush_for_both_surfaces(qtbot, surface):
    configure_toolkit(context_menu_surface=surface)
    host = _host(qtbot)
    cursor = host.mapToGlobal(QPoint(160, 120))
    menu = ContextMenu(host, entries=_entries(), surface=surface)
    qtbot.addWidget(menu)
    try:
        menu.popup_at(cursor)
        QApplication.processEvents()
        assert menu.isVisible()
        _assert_flush_with_pointer(menu, cursor)
    finally:
        menu.hide()
        QApplication.processEvents()


@pytest.mark.parametrize("surface", ["in_window", "popup"])
def test_show_context_menu_is_flush_for_both_surfaces(qtbot, surface):
    configure_toolkit(context_menu_surface=surface)
    host = _host(qtbot)
    cursor = host.mapToGlobal(QPoint(180, 140))
    menu = show_context_menu(host, cursor, _entries())
    qtbot.addWidget(menu)
    try:
        QApplication.processEvents()
        assert menu.isVisible()
        _assert_flush_with_pointer(menu, cursor)
    finally:
        menu.hide()
        QApplication.processEvents()


@pytest.mark.parametrize("surface", ["in_window", "popup"])
def test_context_menu_mixin_is_flush_for_both_surfaces(qtbot, surface):
    configure_toolkit(context_menu_surface=surface)

    class _MixinHost(ContextMenuMixin, QWidget):
        def build_context_menu(self):
            return _entries(), lambda _action_id, _data: None

    host = _host(qtbot)
    widget = _MixinHost()
    widget.setParent(host)
    widget.setGeometry(20, 20, 300, 200)
    widget.show()
    QApplication.processEvents()

    local = QPoint(90, 70)
    cursor = widget.mapToGlobal(local)
    event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, local, cursor)
    QApplication.sendEvent(widget, event)
    QApplication.processEvents()
    assert event.isAccepted()
    menu = widget._owned_context_menu
    assert menu is not None
    try:
        _assert_flush_with_pointer(menu, cursor)
    finally:
        menu.hide()
        QApplication.processEvents()


@pytest.mark.parametrize("surface", ["in_window", "popup"])
def test_label_context_menu_is_flush_for_both_surfaces(qtbot, surface):
    configure_toolkit(context_menu_surface=surface)
    host = _host(qtbot)
    label = Label("copy me", selectable=True)
    label.setParent(host)
    label.setGeometry(20, 20, 240, 80)
    label.show()
    QApplication.processEvents()

    cursor = label.mapToGlobal(QPoint(60, 30))
    open_label_context_menu(label, cursor)
    QApplication.processEvents()
    menus = host.findChildren(ContextMenu)
    assert menus
    menu = menus[-1]
    try:
        assert menu.isVisible()
        _assert_flush_with_pointer(menu, cursor)
    finally:
        menu.hide()
        QApplication.processEvents()


# -- edge flip / clamp -------------------------------------------------------


@pytest.mark.parametrize("surface", ["in_window", "popup"])
def test_cursor_menu_flips_left_and_up_at_far_edge(qtbot, surface):
    configure_toolkit(context_menu_surface=surface)
    host = _host(qtbot, width=560, height=420)
    if surface == "in_window":
        cursor = host.mapToGlobal(QPoint(host.width() - 20, host.height() - 20))
        bounds = host.rect()
    else:
        available = _screen_available()
        cursor = QPoint(
            available.x() + available.width() - 20,
            available.y() + available.height() - 20,
        )
        bounds = available

    menu = ContextMenu(host, entries=_entries(), surface=surface)
    qtbot.addWidget(menu)
    try:
        menu.popup_at(cursor)
        QApplication.processEvents()
        panel = _panel_rect(menu)
        # Flipped to the left/above the pointer: the body edge sits one inset
        # before the cursor instead of sliding past the window edge.
        assert panel.x() + panel.width() == cursor.x() - CURSOR_INSET
        assert panel.y() + panel.height() == cursor.y() - CURSOR_INSET
        if surface == "in_window":
            local_panel = QRect(host.mapFromGlobal(panel.topLeft()), panel.size())
            assert bounds.contains(local_panel)
        else:
            assert bounds.contains(panel)
    finally:
        menu.hide()
        QApplication.processEvents()


@pytest.mark.parametrize("surface", ["in_window", "popup"])
def test_cursor_menu_near_origin_is_not_pushed_by_shadow(qtbot, surface):
    configure_toolkit(context_menu_surface=surface)
    host = _host(qtbot)
    if surface == "in_window":
        cursor = host.mapToGlobal(QPoint(2, 2))
    else:
        available = _screen_available()
        cursor = QPoint(available.x() + 2, available.y() + 2)

    menu = ContextMenu(host, entries=_entries(), surface=surface)
    qtbot.addWidget(menu)
    try:
        menu.popup_at(cursor)
        QApplication.processEvents()
        _assert_flush_with_pointer(menu, cursor)
    finally:
        menu.hide()
        QApplication.processEvents()


# -- submenu anchoring -------------------------------------------------------


@pytest.mark.parametrize("surface", ["in_window", "popup"])
def test_submenu_anchors_visible_body_to_owner_row(qtbot, surface):
    configure_toolkit(context_menu_surface=surface)
    host = _host(qtbot)
    entries = (
        ContextMenuAction(
            "sort",
            "Sort by",
            children=(
                ContextMenuAction("sort.name", "Name"),
                ContextMenuAction("sort.date", "Date"),
            ),
        ),
        ContextMenuAction("leaf", "Leaf"),
    )
    cursor = host.mapToGlobal(QPoint(120, 100))
    menu = ContextMenu(host, entries=entries, surface=surface)
    qtbot.addWidget(menu)
    try:
        menu.popup_at(cursor)
        QApplication.processEvents()
        menu._rows[0].clicked.emit()
        QApplication.processEvents()
        submenu = menu._open_submenu
        assert submenu is not None
        row = menu._rows[0]
        row_tl = row.mapToGlobal(QPoint(0, 0))
        submenu_panel = _panel_rect(submenu)
        assert submenu_panel.top() == row_tl.y()
        assert submenu_panel.x() == row_tl.x() + row.width() + 2
        assert menu.contains_global(cursor) is False
    finally:
        menu.hide()
        QApplication.processEvents()


@pytest.mark.parametrize("surface", ["in_window", "popup"])
def test_submenu_flips_left_when_right_side_does_not_fit(qtbot, surface):
    configure_toolkit(context_menu_surface=surface)
    host = _host(qtbot, width=420, height=360)
    if surface == "in_window":
        cursor = host.mapToGlobal(QPoint(host.width() - 12, 120))
    else:
        available = _screen_available()
        cursor = QPoint(available.x() + available.width() - 12, available.y() + 120)
    entries = (
        ContextMenuAction(
            "sort",
            "Sort by",
            children=(
                ContextMenuAction("sort.name", "Name"),
                ContextMenuAction("sort.date", "Date"),
            ),
        ),
    )
    menu = ContextMenu(host, entries=entries, surface=surface)
    qtbot.addWidget(menu)
    try:
        menu.popup_at(cursor)
        QApplication.processEvents()
        menu._rows[0].clicked.emit()
        QApplication.processEvents()
        submenu = menu._open_submenu
        assert submenu is not None
        row = menu._rows[0]
        row_tl = row.mapToGlobal(QPoint(0, 0))
        submenu_panel = _panel_rect(submenu)
        assert submenu_panel.x() + submenu_panel.width() == row_tl.x() - 2
        assert submenu_panel.top() == row_tl.y()
    finally:
        menu.hide()
        QApplication.processEvents()
