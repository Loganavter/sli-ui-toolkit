"""Process-wide text signals must not pin widget wrappers across GC.

``Text`` and its ``TextCanvasCore`` subscribe to the ``ThemeManager`` and
``UiMetrics`` singletons. A bound method connected to a singleton signal keeps
the receiver's Python wrapper alive, which keeps its C++ QObject alive, so every
constructed widget accumulates until a later GC finalises a dead wrapper and
aborts (measured on Windows / PySide6 6.12.1, 2026-12-26). The subscriptions
hold weakrefs instead, and the canvas holds its token parent by weakref too.
"""

from __future__ import annotations

import gc
import weakref

from PySide6.QtWidgets import QApplication

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_FONT, UiMetrics
from sli_ui_toolkit.ui.widgets.text.engine.canvas import TextCanvasCore
from sli_ui_toolkit.widgets import Text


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
