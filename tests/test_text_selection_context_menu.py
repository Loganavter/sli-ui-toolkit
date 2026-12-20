"""Shared text selection, context menus and hover-cursor cleanup.

Covers the cross-widget contracts: only one toolkit text surface keeps a
selection at a time; every selectable surface (plain/rich/code Text,
TextScrollArea, RichTextView, ConsoleView) opens the toolkit menu through the
shared helper; menus default to the in-window surface; and the I-beam cursor
is dropped when the pointer leaves a text surface.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from sli_ui_toolkit.config import configure_toolkit
from sli_ui_toolkit.ui.widgets.composite.context_menu.menu import ContextMenu
from sli_ui_toolkit.ui.widgets.composite.context_menu.models import ContextMenuAction
from sli_ui_toolkit.widgets import ConsoleView, RichTextView, Text, TextScrollArea


def _host(qtbot) -> QWidget:
    host = QWidget()
    host.resize(640, 520)
    layout = QVBoxLayout(host)
    layout.setContentsMargins(8, 8, 8, 8)
    layout.setSpacing(8)
    qtbot.addWidget(host)
    host.show()
    return host


def _rich_text() -> Text:
    return Text("# Heading\n\nSelectable **rich** body.", mode="rich")


def _code_scroll() -> TextScrollArea:
    return TextScrollArea('print("hello")', mode="code", editable=True)


def _rich_view() -> RichTextView:
    view = RichTextView()
    view.setMarkdown("# Heading\n\nA **rich** line.")
    view.setFixedHeight(120)
    return view


def _console() -> ConsoleView:
    view = ConsoleView()
    view.append("first line")
    view.append("second line")
    view.setFixedHeight(100)
    return view


def _send_context_menu(widget: QWidget) -> QContextMenuEvent:
    event = QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse,
        QPoint(6, 6),
        widget.mapToGlobal(QPoint(6, 6)),
    )
    QApplication.sendEvent(widget, event)
    return event


def _last_menu(host: QWidget) -> ContextMenu | None:
    menus = host.findChildren(ContextMenu)
    return menus[-1] if menus else None


def test_only_one_text_surface_keeps_a_selection(qtbot):
    host = _host(qtbot)
    plain = Text("alpha beta", selectable=True)
    rich = _rich_text()
    code = _code_scroll()
    view = _rich_view()
    console = _console()
    layout = host.layout()
    for widget in (plain, rich, code, view, console):
        layout.addWidget(widget)
    host.adjustSize()
    qapp = QApplication.instance()
    assert qapp is not None
    qapp.processEvents()

    plain.selectAll()
    assert plain.hasSelectedText()

    code.text_widget.selectAll()
    assert code.text_widget.hasSelectedText()
    assert not plain.hasSelectedText(), "code selection must clear the plain-text selection"

    rich.selectAll()
    assert rich.hasSelectedText()
    assert not code.text_widget.hasSelectedText()

    view.label.selectAll()
    assert view.label.hasSelectedText()
    assert not rich.hasSelectedText()

    console.select_all()
    assert console.has_selection()
    assert not view.label.hasSelectedText()

    plain.selectAll()
    assert plain.hasSelectedText()
    assert not console.has_selection()


def test_every_selectable_text_surface_opens_the_shared_menu(qtbot):
    host = _host(qtbot)
    plain = Text("plain selectable", selectable=True)
    rich = _rich_text()
    code = _code_scroll()
    view = _rich_view()
    console = _console()
    layout = host.layout()
    for widget in (plain, rich, code, view, console):
        layout.addWidget(widget)
    host.adjustSize()
    QApplication.processEvents()

    targets = [
        (plain, ["label.copy", "label.select_all"]),
        (rich, ["label.copy", "label.select_all"]),
        (code.text_widget, ["label.copy", "label.select_all"]),
        (view.label, ["rich_text.copy", "rich_text.select_all", "rich_text.copy_all"]),
        (console, ["console.copy", "console.select_all", "console.clear"]),
    ]
    for widget, expected_ids in targets:
        before = set(host.findChildren(ContextMenu))
        event = _send_context_menu(widget)
        assert event.isAccepted(), f"{type(widget).__name__} did not accept the context menu"
        menus = [menu for menu in host.findChildren(ContextMenu) if menu not in before]
        assert menus, f"{type(widget).__name__} opened no ContextMenu"
        menu = menus[-1]
        try:
            assert menu.isVisible()
            assert not menu.is_popup_surface()
            assert menu.parentWidget() is host
            assert [row._spec.action_id for row in menu._rows] == expected_ids
        finally:
            menu.hide()
            QApplication.processEvents()


def test_context_menu_surface_honors_global_config(qtbot):
    host = _host(qtbot)
    widget = Text("menu surface", selectable=True)
    host.layout().addWidget(widget)
    host.adjustSize()
    QApplication.processEvents()

    configure_toolkit(context_menu_surface="popup")
    before = set(host.findChildren(ContextMenu))
    _send_context_menu(widget)
    menus = [menu for menu in host.findChildren(ContextMenu) if menu not in before]
    assert menus
    try:
        assert menus[-1].is_popup_surface()
    finally:
        menus[-1].hide()
        QApplication.processEvents()

    configure_toolkit(context_menu_surface="in_window")
    before = set(host.findChildren(ContextMenu))
    _send_context_menu(widget)
    menus = [menu for menu in host.findChildren(ContextMenu) if menu not in before]
    assert menus
    try:
        assert not menus[-1].is_popup_surface()
    finally:
        menus[-1].hide()
        QApplication.processEvents()


def test_text_context_menu_builder_override_is_honored(qtbot):
    host = _host(qtbot)
    widget = Text("custom menu", selectable=True)
    host.layout().addWidget(widget)
    host.adjustSize()
    QApplication.processEvents()
    entries = (ContextMenuAction("host.action", "Host action"),)
    widget.set_context_menu_builder(lambda _label: (entries, lambda _aid, _data: None))

    before = set(host.findChildren(ContextMenu))
    _send_context_menu(widget)
    menus = [menu for menu in host.findChildren(ContextMenu) if menu not in before]
    assert menus
    try:
        assert [row._spec.action_id for row in menus[-1]._rows] == ["host.action"]
    finally:
        menus[-1].hide()
        QApplication.processEvents()


def test_hover_cursor_resets_when_pointer_leaves_text_surfaces(qtbot):
    host = _host(qtbot)
    plain = Text("hover me", selectable=True)
    plain.resize(220, 30)
    code = _code_scroll()
    code.setFixedHeight(90)
    console = _console()
    console.setFixedHeight(90)
    layout = host.layout()
    for widget in (plain, code, console):
        layout.addWidget(widget)
    host.adjustSize()
    QApplication.processEvents()

    # Plain Text: move over a glyph to arm the I-beam, then leave.
    QTest.mouseMove(plain, QPoint(12, plain.height() // 2))
    QApplication.processEvents()
    assert plain.cursor().shape() == Qt.CursorShape.IBeamCursor
    QApplication.sendEvent(plain, QEvent(QEvent.Type.Leave))
    QApplication.processEvents()
    assert plain.cursor().shape() != Qt.CursorShape.IBeamCursor

    # Engine canvas (code mode): the canvas owns the hover cursor.
    canvas = code.text_widget.canvas()
    assert canvas is not None
    QTest.mouseMove(canvas, QPoint(20, 16))
    QApplication.processEvents()
    assert canvas.cursor().shape() == Qt.CursorShape.IBeamCursor
    QApplication.sendEvent(canvas, QEvent(QEvent.Type.Leave))
    QApplication.processEvents()
    assert canvas.cursor().shape() != Qt.CursorShape.IBeamCursor

    # Console: move over the body to arm the I-beam, then leave.
    QTest.mouseMove(console, QPoint(20, 20))
    QApplication.processEvents()
    assert console.cursor().shape() == Qt.CursorShape.IBeamCursor
    QApplication.sendEvent(console, QEvent(QEvent.Type.Leave))
    QApplication.processEvents()
    assert console.cursor().shape() != Qt.CursorShape.IBeamCursor
