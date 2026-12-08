"""A zoom tick must scroll the content widget together with its bar.

Measured 2026-12-08 on the video editor's timeline: a fast Ctrl+wheel zoom slid
the whole strip one step to the right and snapped it back, the sticky gutter
("the left panel") jumped, and the strip's frames appeared doubled while the
gesture ran. The paint reads the bar VALUE (``content_geometry``), while Qt
scrolls the CONTENT WIDGET by moving it. ``commit_zoom`` blocked the bar's
signals around its ``setValue`` to keep ``host_scroll`` from re-committing the
still-old zoom, and that also blocked Qt's own ``valueChanged`` slot: the value
advanced, the widget stayed one commit behind, and every paint mixed the new
value with the old position (56 of 60 burst turns were exactly one 105 px step
off).

The invariant: after every zoom commit, the widget's position is
``-bar.value()`` and the geometry the paint uses names the same value.
"""

from __future__ import annotations

from types import SimpleNamespace

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import SurfaceScrollArea


def _host(qapp, *, vw: int = 1100):
    """The host the video editor builds: SurfaceScrollArea + a fitted timeline.

    A stock ``QScrollArea`` does not reproduce the defect (its internal scroll
    path differs); the overlay scroll area is the app's own host and the one
    the owner sees.
    """
    from sli_ui_toolkit.ui.widgets.composite.timeline_widget.widget import (
        TimelineWidget,
    )

    snaps = [SimpleNamespace(timestamp=float(i) / 30.0) for i in range(600)]
    area = SurfaceScrollArea()
    area.set_horizontal_scrollbar_enabled(False)
    area.resize(vw, 240)
    widget = TimelineWidget()
    widget.resize(vw, 240)
    area.setWidget(widget)
    area.show()
    qapp.processEvents()
    widget.set_data(snaps, fps=30, duration=(len(snaps) - 1) / 30.0)
    widget.fit_view()
    widget.update_layout_width()
    qapp.processEvents()
    return area, widget


def _wheel(widget, delta: int) -> None:
    point = QPointF(400.0, 60.0)
    event = QWheelEvent(
        point,
        widget.mapToGlobal(QPoint(400, 60)),
        QPoint(0, 0),
        QPoint(0, int(delta)),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.ControlModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    widget.wheelEvent(event)


def test_every_zoom_tick_scrolls_the_widget_with_its_bar(qapp):
    from sli_ui_toolkit.ui.widgets.composite.timeline_widget import (
        viewport as timeline_viewport,
    )

    area, widget = _host(qapp)
    try:
        bar = area.horizontalScrollBar()
        for tick in range(20):
            _wheel(widget, 120 if (tick // 10) % 2 == 0 else -120)
            qapp.processEvents()  # the coalesced flush (singleShot(0))
            assert widget.x() == -bar.value(), (
                f"tick {tick}: widget.x={widget.x()} but the bar is at "
                f"{bar.value()} — the content did not scroll with its bar"
            )
            assert timeline_viewport.content_geometry(widget).scroll == bar.value(), (
                f"tick {tick}: the paint reads scroll "
                f"{timeline_viewport.content_geometry(widget).scroll}, the bar "
                f"says {bar.value()}"
            )
    finally:
        area.close()
        area.deleteLater()


def test_the_sticky_gutter_stays_on_screen_through_a_zoom_burst(qapp):
    from sli_ui_toolkit.ui.widgets.composite.timeline_widget import (
        viewport as timeline_viewport,
    )

    area, widget = _host(qapp)
    try:
        bar = area.horizontalScrollBar()
        gutter = int(widget.LEFT_GUTTER)
        for tick in range(12):
            _wheel(widget, 120)
            qapp.processEvents()
            geo = timeline_viewport.content_geometry(widget)
            # content_geometry is in CONTENT coordinates; the widget is moved
            # by -scroll, so the sticky gutter lands at the screen gutter.
            on_screen = geo.gutter_rect.x() + widget.x()
            assert on_screen == 0, (
                f"tick {tick}: the sticky gutter is painted at screen x="
                f"{on_screen}, not 0 (bar {bar.value()}, widget.x {widget.x()})"
            )
    finally:
        area.close()
        area.deleteLater()
