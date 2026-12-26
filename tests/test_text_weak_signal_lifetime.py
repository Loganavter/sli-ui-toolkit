"""Process-wide signals must not pin widget wrappers across GC.

``Text``, ``TextCanvasCore``, and every widget subscribing to ``UiMetrics`` /
``ThemeManager`` / ``UiFont`` / ``UiScale`` singletons used to connect bound
methods or destroy-time cleanup closures that held the widget strongly. That
kept the Python wrapper (and therefore its C++ QObject) alive, so every
constructed widget accumulated until a later GC finalised a dead wrapper and
aborted (measured on Windows / PySide6 6.12.1, 2026-12-26). All singleton
subscriptions now hold weakrefs, and the canvas holds its token parent weakly.
"""

from __future__ import annotations

import gc
import weakref

from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import UiFont
from sli_ui_toolkit.ui.managers.ui_metrics import (
    AXIS_FONT,
    AXIS_SCALE,
    UiMetrics,
    connect_ui_metrics,
    connect_weak_slot,
)
from sli_ui_toolkit.ui.widgets.text.engine.canvas import TextCanvasCore
from sli_ui_toolkit.widgets import Button, Switch, Text


def test_rich_text_and_engine_are_collected_after_theme_and_scale_signals(qapp):
    widget = Text("# Title\n\nBody.\n", mode="rich")
    widget.resize(640, 480)
    widget.show()
    QApplication.processEvents()
    engine = widget._engine
    assert isinstance(engine, TextCanvasCore)
    assert engine._token_widget is widget

    ThemeManager.get_instance().theme_changed.emit()
    metrics = UiMetrics.get_instance()
    metrics.emit_appearance({AXIS_FONT})
    metrics._flush()
    QApplication.processEvents()
    assert widget.text() == "Title\n\nBody."

    widget_ref = weakref.ref(widget)
    engine_ref = weakref.ref(engine)
    del widget, engine
    for _ in range(3):
        gc.collect()
    assert widget_ref() is None, "singleton subscriptions pinned the Text wrapper"
    assert engine_ref() is None, "singleton subscriptions pinned the engine wrapper"


def test_widget_token_parent_is_held_by_weakref(qapp):
    widget = Text("caption")
    engine = TextCanvasCore("caption")
    engine.set_token_widget(widget)
    assert engine._token_widget is widget
    widget_ref = weakref.ref(widget)
    del widget
    for _ in range(3):
        gc.collect()
    assert widget_ref() is None
    assert engine._token_widget is None


def test_connect_ui_metrics_and_theme_slot_do_not_pin_widget(qapp):
    widget = QWidget()
    calls: list[int] = []
    connect_ui_metrics(widget, lambda: calls.append(1), axes=frozenset({AXIS_SCALE}))
    connect_weak_slot(ThemeManager.get_instance().theme_changed, widget, "update")
    metrics = UiMetrics.get_instance()
    metrics.emit_appearance({AXIS_SCALE})
    metrics._flush()
    ThemeManager.get_instance().theme_changed.emit()
    QApplication.processEvents()
    assert calls == [1]

    ref = weakref.ref(widget)
    del widget
    for _ in range(3):
        gc.collect()
    assert ref() is None, "the appearance bus pinned the widget wrapper"


def test_button_and_switch_are_collected_after_singleton_signals(qapp):
    button = Button("click")
    switch = Switch()
    button.show()
    switch.show()
    QApplication.processEvents()
    ThemeManager.get_instance().theme_changed.emit()
    UiFont.get_instance().font_changed.emit()
    metrics = UiMetrics.get_instance()
    metrics.emit_appearance({AXIS_FONT, AXIS_SCALE})
    metrics._flush()
    QApplication.processEvents()

    button_ref, switch_ref = weakref.ref(button), weakref.ref(switch)
    del button, switch
    for _ in range(3):
        gc.collect()
    assert button_ref() is None, "Button's singleton slots pinned its wrapper"
    assert switch_ref() is None, "Switch's font/theme subscriptions pinned its wrapper"
