"""Navigation graph POC — toolkit side."""

from PySide6.QtCore import Qt


def test_focus_reason_centralized(qapp):
    from sli_ui_toolkit.ui.managers.nav_graph import focus_reason
    from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager

    mgr = NavigationManager.get_instance()
    mgr._last_input_keyboard = False
    assert focus_reason() == Qt.FocusReason.MouseFocusReason
    mgr._last_input_keyboard = True
    assert focus_reason() == Qt.FocusReason.OtherFocusReason


def test_toolbar_rows_extra_keys(qapp, qtbot, navigation_manager_reset):
    from sli_ui_toolkit.ui.managers.nav_graph import snapshot, validate
    from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
    from sli_ui_toolkit.ui.managers.navigation_sections import ToolbarRowsSection
    from PySide6.QtWidgets import QWidget

    mgr = navigation_manager_reset
    row = QWidget()
    row.show()
    qtbot.addWidget(row)
    section = ToolbarRowsSection(lambda: [row], tag="test")
    mgr.register(row, section)
    graph = snapshot()
    violations = validate(graph)
    assert not violations
    # extra_keys must contain Left/Right
    assert Qt.Key.Key_Left in graph.nodes[0].extra_keys
    assert Qt.Key.Key_Right in graph.nodes[0].extra_keys
    mgr.unregister(row)


def test_tab_bar_enter_required(qapp):
    from sli_ui_toolkit.widgets import AdaptiveTabStrip

    strip = AdaptiveTabStrip(add_icon="a", close_icon="x")
    strip.addTab("A")
    strip.addTab("B")
    strip.setCurrentIndex(0)
    strip.resize(400, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()
    bar = strip.tab_bar
    bar._focused_index = 0
    bar._move_focus(1)
    assert bar.currentIndex() == 0
    assert bar._focused_index == 1
    bar._activate_focused()
    assert bar.currentIndex() == 1
    strip.hide()


def test_the_focus_scroll_does_not_re_enter(qapp, monkeypatch):
    """`_ensure_visible` scrolls ancestor panes; a scroll runs layout, layout can move focus, and that focus change
    came back here - a loop that reached Python's recursion limit and aborted the press closing a flyout (measured
    2026-12-07). Bringing a widget into view is idempotent, so the inner call has nothing to add."""
    from PySide6.QtWidgets import QWidget

    from sli_ui_toolkit.ui.managers import navigation_sections
    from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager

    widget = QWidget()
    seen: list = []
    manager = NavigationManager.get_instance()

    def re_entering_ensure_visible(target):
        seen.append(target)
        manager._scroll_focus_into_view(None, target)      # the focus change a scroll produces
        manager._scroll_focus_into_view(None, target)

    monkeypatch.setattr(navigation_sections, "_ensure_visible", re_entering_ensure_visible)
    manager._scroll_focus_into_view(None, widget)
    assert seen == [widget], f"one scroll per focus change, got {len(seen)}"
    widget.deleteLater()


def test_the_focus_scroll_ignores_pointer_and_restore_reasons(qapp, monkeypatch):
    """Closing a combobox restored focus (OtherFocusReason) and the page jumped by the ensure margin.

    The visible-focus scroll exists for the keyboard chain (Tab/Backtab/Shortcut arrive with no direct
    `_ensure_visible` call); a mouse click needs no help (the user clicked what they can already see) and
    a popup's focus restore must not shove the page. The FocusIn filter records the reason before the
    focusChanged signal fires, and the scroll gate consumes it.
    """
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QFocusEvent
    from PySide6.QtWidgets import QWidget

    from sli_ui_toolkit.ui.managers import navigation_sections
    from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager

    widget = QWidget()
    seen: list = []
    manager = NavigationManager.get_instance()
    monkeypatch.setattr(navigation_sections, "_ensure_visible", seen.append)

    for reason in (Qt.FocusReason.MouseFocusReason, Qt.FocusReason.OtherFocusReason):
        manager.eventFilter(widget, QFocusEvent(QEvent.Type.FocusIn, reason))
        manager._scroll_focus_into_view(None, widget)
    assert seen == [], f"a pointer/restore focus change scrolled the page: {seen}"

    manager.eventFilter(widget, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason))
    manager._scroll_focus_into_view(None, widget)
    assert seen == [widget], f"a Tab focus change no longer scrolls into view: {seen}"
    widget.deleteLater()
