"""A widget may state its tooltip PER POINT, and the application interceptor asks it first.

Owner, 2026-12-02: one queue row is ONE Button whose parts are REGIONS, and he asked each part to state its own fact
("на кнопке где мы пишем локацию - тултип показывает полный путь ... На кнопке с разрешением - разрешение"). The app's
row answered `tooltip_at(point)`, but `install_application_tooltips` intercepts `QEvent.ToolTip` at the QApplication
level - BEFORE the widget's own `event()` - and that interceptor answered `widget.toolTip()` for every point, so the
whole row showed one line: the row's code was right and the tooltip never reached the screen.

The convention is one method: a widget that defines `tooltip_at(point)` is asked first, with the event's point in its own
coordinates; an empty answer falls back to the widget's tooltip (every other control in the app is unchanged).
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QPoint, QPointF
from PySide6.QtGui import QHelpEvent
from PySide6.QtWidgets import QApplication, QWidget


class _PerPoint(QWidget):
    """A widget with two facts: the left half and the right half say different things."""

    def __init__(self):
        super().__init__()
        self.resize(200, 40)
        self.setToolTip("the widget's own line")

    def tooltip_at(self, point):
        try:
            x = float(point.x())
        except Exception:
            return ""
        return "left fact" if x < 100 else "right fact"


class _Plain(QWidget):
    def __init__(self):
        super().__init__()
        self.resize(100, 30)
        self.setToolTip("plain line")


def _tooltip_event(widget, x: int, y: int) -> QHelpEvent:
    return QHelpEvent(QEvent.Type.ToolTip, QPoint(x, y), widget.mapToGlobal(QPoint(x, y)))


def test_the_interceptor_asks_the_widget_per_point(qapp):
    from sli_ui_toolkit.ui.widgets.atomic.tooltips import _resolve_tooltip_text

    widget = _PerPoint()
    try:
        assert _resolve_tooltip_text(widget, _tooltip_event(widget, 10, 20)) == "left fact"
        assert _resolve_tooltip_text(widget, _tooltip_event(widget, 190, 20)) == "right fact"
    finally:
        widget.deleteLater()


def test_a_widget_without_the_hook_keeps_its_own_tooltip(qapp):
    from sli_ui_toolkit.ui.widgets.atomic.tooltips import _resolve_tooltip_text

    widget = _Plain()
    try:
        assert _resolve_tooltip_text(widget, _tooltip_event(widget, 10, 10)) == "plain line"
    finally:
        widget.deleteLater()


def test_an_empty_per_point_answer_means_NO_tooltip_here(qapp):
    """`""` is an answer, not a hole: a region that states nothing must not inherit the widget's line.

    Owner, 2026-12-02: the "..." and the progress badge carry no fact worth a tooltip, and the row's own line (the job
    state) repeating there is noise. `None` is the fallback answer; an empty string suppresses the tooltip.
    """
    from sli_ui_toolkit.ui.widgets.atomic.tooltips import _resolve_tooltip_text

    class _Silent(_Plain):
        def tooltip_at(self, point):
            return ""

    widget = _Silent()
    try:
        assert _resolve_tooltip_text(widget, _tooltip_event(widget, 5, 5)) == ""
    finally:
        widget.deleteLater()


def test_a_none_answer_falls_back_to_the_widget_line(qapp):
    from sli_ui_toolkit.ui.widgets.atomic.tooltips import _resolve_tooltip_text

    class _Defer(_Plain):
        def tooltip_at(self, point):
            return None

    widget = _Defer()
    try:
        assert _resolve_tooltip_text(widget, _tooltip_event(widget, 5, 5)) == "plain line"
    finally:
        widget.deleteLater()
