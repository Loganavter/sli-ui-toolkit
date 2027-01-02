"""Shipped and debug tooltip call sites stay in-window (measured 2027-01-02).

TopTabBar's close hint, MenuStrip's trigger hint and the inspector's debug
cursor label all used native top-level popup/tooltip windows. Next to QRhi on
Wayland/NVIDIA a native Qt.ToolTip (xdg_popup) freezes the host, so every
tooltip surface must be a plain child of the host window.
"""
from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QHelpEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QToolTip, QVBoxLayout, QWidget

from sli_ui_toolkit.ui.inspector import tree as inspector_tree
from sli_ui_toolkit.ui.widgets.atomic.tooltips import PathTooltip, _TooltipBubble
from sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip import CloseButtonPolicy
from sli_ui_toolkit.ui.widgets.composite.menustrip.widget import MenuStrip
from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.bar import TopTabBar
from sli_ui_toolkit.ui.widgets.text.text import Text


@pytest.fixture(autouse=True)
def _forbid_native_tooltips(monkeypatch):
    def _forbidden(*_args, **_kwargs):
        raise AssertionError("native QToolTip must not be used")

    monkeypatch.setattr(QToolTip, "showText", _forbidden)
    monkeypatch.setattr(QToolTip, "hideText", _forbidden)
    tip = PathTooltip.get_instance()
    tip.hide_tooltip()
    yield
    tip.hide_tooltip()


def _bubble(host: QWidget) -> _TooltipBubble:
    bubbles = [w for w in host.findChildren(QWidget) if isinstance(w, _TooltipBubble)]
    assert len(bubbles) == 1
    return bubbles[-1]


def _assert_in_window(widget: QWidget, window: QWidget) -> None:
    assert isinstance(widget, QWidget)
    assert widget.isWindow() is False
    assert widget.parentWidget() is not None
    assert widget.window() is window
    assert not (widget.windowFlags() & Qt.WindowType.ToolTip)
    assert not (widget.windowFlags() & Qt.WindowType.Popup)


def test_tab_close_hint_uses_the_in_window_bubble(qapp):
    host = QWidget()
    host.resize(600, 400)
    layout = QVBoxLayout(host)
    bar = TopTabBar(painted_tabs=True, close_policy=CloseButtonPolicy.ALL)
    layout.addWidget(bar)
    bar.add_item("First")
    bar.add_item("Second")
    bar.resize(bar.sizeHint())
    host.show()
    qapp.processEvents()

    tip = PathTooltip.get_instance()
    close_pos = bar._close_rect(1).center()
    help_event = QHelpEvent(QEvent.Type.ToolTip, close_pos, bar.mapToGlobal(close_pos))
    assert QApplication.sendEvent(bar, help_event) is True
    qapp.processEvents()

    assert tip._is_tooltip_visible()
    bubble = _bubble(host)
    _assert_in_window(bubble, host)
    assert bubble.label.text() == "Close"

    rect = bar._painted_tab_rect(1)
    body_pos = QPoint(rect.left() + 4, rect.center().y())
    assert (
        QApplication.sendEvent(
            bar, QHelpEvent(QEvent.Type.ToolTip, body_pos, bar.mapToGlobal(body_pos))
        )
        is True
    )
    assert not tip._is_tooltip_visible()
    assert not bubble.isVisible()
    tip.hide_tooltip()
    host.close()


def test_menustrip_trigger_tooltip_uses_the_in_window_bubble(qapp):
    host = QWidget()
    host.resize(600, 400)
    layout = QVBoxLayout(host)
    strip = MenuStrip(host)
    layout.addWidget(strip)
    strip.add_menu("File", (), tooltip="Open the file menu")
    strip.add_menu("Help", ())
    host.show()
    qapp.processEvents()

    tip = PathTooltip.get_instance()
    trigger_pos = strip._trigger_region_rect(0).center()
    help_event = QHelpEvent(
        QEvent.Type.ToolTip, trigger_pos, strip.mapToGlobal(trigger_pos)
    )
    assert QApplication.sendEvent(strip, help_event) is True
    qapp.processEvents()

    assert tip._is_tooltip_visible()
    bubble = _bubble(host)
    _assert_in_window(bubble, host)
    assert bubble.label.text() == "Open the file menu"

    empty_pos = strip._trigger_region_rect(1).center()
    assert (
        QApplication.sendEvent(
            strip,
            QHelpEvent(QEvent.Type.ToolTip, empty_pos, strip.mapToGlobal(empty_pos)),
        )
        is True
    )
    assert not tip._is_tooltip_visible()
    assert not bubble.isVisible()
    tip.hide_tooltip()
    host.close()


def test_menustrip_no_trigger_hides_the_bubble(qapp):
    host = QWidget()
    host.resize(600, 400)
    layout = QVBoxLayout(host)
    strip = MenuStrip(host)
    layout.addWidget(strip)
    strip.add_menu("File", (), tooltip="Open the file menu")
    host.show()
    qapp.processEvents()

    tip = PathTooltip.get_instance()
    trigger_pos = strip._trigger_region_rect(0).center()
    QApplication.sendEvent(
        strip, QHelpEvent(QEvent.Type.ToolTip, trigger_pos, strip.mapToGlobal(trigger_pos))
    )
    assert tip._is_tooltip_visible()

    outside = QPoint(strip.width() - 1, strip.height() // 2)
    assert strip._trigger_at(outside) == -1
    assert (
        QApplication.sendEvent(
            strip, QHelpEvent(QEvent.Type.ToolTip, outside, strip.mapToGlobal(outside))
        )
        is True
    )
    assert not tip._is_tooltip_visible()
    tip.hide_tooltip()
    host.close()


def test_inspector_debug_cursor_label_is_an_in_window_child(qapp, monkeypatch):
    monkeypatch.setattr(inspector_tree, "_inspector_debug_enabled", lambda: True)
    host = QWidget()
    host.resize(600, 400)
    layout = QVBoxLayout(host)
    tree = QWidget(host)
    layout.addWidget(tree)
    host.show()
    qapp.processEvents()

    hover_filter = inspector_tree._TreeHoverFilter(None, tree)
    label = hover_filter._cursor_label
    assert isinstance(label, Text)
    _assert_in_window(label, host)
    assert label.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    assert not label.isVisible()

    local = QPoint(40, 30)
    global_pos = tree.mapToGlobal(local)
    move_event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(local),
        QPointF(global_pos),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    assert hover_filter.eventFilter(tree, move_event) is False
    qapp.processEvents()

    assert label.isVisible()
    expected = label.parentWidget().mapFromGlobal(QPoint(global_pos.x() + 16, global_pos.y() + 16))
    assert label.pos() == expected
    assert host.rect().contains(label.geometry())

    QApplication.sendEvent(tree, QEvent(QEvent.Type.Leave))
    assert not label.isVisible()
    host.close()
