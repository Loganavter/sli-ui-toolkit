"""The band's rectangle lives in ONE coordinate frame (owner report 2026-11-04).

The band is a child of the timeline widget, which the host scrolls, so its rect
is in CONTENT coordinates: both edges carry the scroll offset. Before this fix
the left edge was the gutter in content coords and the right edge was
``scroll + viewport`` in viewport coords, so the width became ``visible +
scroll`` (measured: scroll 8236 -> width 9140 for a 904-wide area) — the cells
stretched up to 10x (the owner's "~350 px cells") and the band slid under the
sticky gutter.

The invariant pinned here is the SCREEN one: at any scroll, the band's on-screen
left edge is the gutter and its width is the visible content width.
"""

from __future__ import annotations

from types import SimpleNamespace

from PySide6.QtWidgets import QScrollArea


def _zoom_host(qapp, *, zoom: float = 0.02, vw: int = 1100):
    from sli_ui_toolkit.ui.widgets.composite.timeline_widget.widget import (
        TimelineWidget,
    )

    snaps = [SimpleNamespace(timestamp=float(i)) for i in range(120)]
    area = QScrollArea()
    area.setWidgetResizable(False)
    widget = TimelineWidget()
    widget.resize(vw, 240)
    area.setWidget(widget)
    area.resize(vw, 240)
    area.show()
    qapp.processEvents()
    widget.set_data(snaps, fps=30)
    widget.fit_view()
    widget._commitState(widget._current_state(), source="test")
    qapp.processEvents()
    widget.set_zoom(zoom)
    qapp.processEvents()
    return area, widget


def test_the_band_stays_at_the_gutter_and_keeps_its_width(qapp):
    from sli_ui_toolkit.ui.widgets.composite.timeline_widget import (
        viewport as timeline_viewport,
    )

    area, widget = _zoom_host(qapp)
    try:
        bar = area.horizontalScrollBar()
        assert bar.maximum() > 0, "the probe needs a scrolled view"
        gutter = int(widget.LEFT_GUTTER)
        widths, on_screen_x = [], []
        for value in (0, 500, bar.maximum() // 2, bar.maximum()):
            bar.setValue(value)
            qapp.processEvents()
            rect = timeline_viewport.strip_band_rect(widget)
            widths.append(rect.width())
            on_screen_x.append(rect.x() - bar.value())
        assert len(set(widths)) == 1, (
            f"the band width followed the scroll position: {widths}"
        )
        assert set(on_screen_x) == {gutter}, (
            f"the band left the gutter on screen: {on_screen_x} (gutter {gutter})"
        )
        visible = int(timeline_viewport.get_viewport_width(widget)) - gutter
        assert widths[0] <= visible + 1, (
            f"the band is wider than the visible content: {widths[0]} > {visible}"
        )
    finally:
        area.close()
        area.deleteLater()


def _vertical_scrolled_widget(qapp, *, height: int = 240):
    """A live timeline whose internal vertical scrollbar can be scrolled."""
    from sli_ui_toolkit.ui.widgets.composite.timeline_widget.widget import (
        TimelineWidget,
    )

    snaps = [SimpleNamespace(timestamp=float(i)) for i in range(120)]
    widget = TimelineWidget()
    widget.resize(800, height)
    widget.show()
    qapp.processEvents()
    widget.set_data(snaps, fps=30)
    widget._layout_settle.cancel()
    widget.fit_view()
    qapp.processEvents()
    bar = widget._v_scrollbar
    bar.setRange(0, 400)
    bar.setVisible(True)
    return widget, bar


def test_vertical_scroll_moves_the_band_up_and_keeps_the_footer_clear(qapp):
    """The strip row's band follows the vertical scroll, never pinned at y=0.

    Red before the fix: ``content_geometry`` intersected the negative-y band
    with the widget rect, so ``top()`` stayed 0 and ``height()`` shrank — the
    band stayed at absolute widget coordinates while the strip scrolled up.
    """
    from sli_ui_toolkit.ui.widgets.composite.timeline_widget import (
        viewport as timeline_viewport,
    )

    widget, bar = _vertical_scrolled_widget(qapp)
    try:
        strip = int(widget.STRIP_HEIGHT)
        footer_top = widget.height() - timeline_viewport.footer_height(widget)
        for value in (0, 20, strip - 8, strip, strip + 5):
            bar.setValue(value)
            rect = timeline_viewport.strip_band_rect(widget)
            assert rect.top() == -value, (
                f"the band stayed pinned at widget y=0 at scroll {value}: {rect}"
            )
            assert rect.height() == strip, (
                f"the band shrank instead of scrolling at {value}: {rect}"
            )
            assert rect.top() + rect.height() == strip - value, rect
            assert rect.top() + rect.height() <= footer_top, (
                f"the band covers the footer at scroll {value}: {rect}"
            )
            assert rect.width() > 0
    finally:
        widget.close()
        widget.deleteLater()


def test_painter_strip_top_agrees_with_the_band_rect(qapp, monkeypatch):
    """The QPainter fallback's strip top is the geometry owner's band top."""
    from sli_ui_toolkit.ui.widgets.composite.timeline_widget import (
        render as timeline_render,
    )
    from sli_ui_toolkit.ui.widgets.composite.timeline_widget import (
        viewport as timeline_viewport,
    )
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QPaintEvent

    widget, bar = _vertical_scrolled_widget(qapp)
    captured: dict = {}
    original = timeline_render.draw_thumbnail_strip

    def _spy(*args, **kwargs):
        captured.update(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(timeline_render, "draw_thumbnail_strip", _spy)
    try:
        bar.setValue(30)
        widget.paintEvent(QPaintEvent(QRect(0, 0, widget.width(), widget.height())))
        assert captured, "the strip paint pass did not run"
        assert captured["strip_top"] == timeline_viewport.strip_band_rect(widget).top() == -30
    finally:
        widget.close()
        widget.deleteLater()


def test_a_range_change_does_not_retire_the_deferred_fit(qapp):
    """``rangeChanged`` is wired to host_scroll; our own width write fires it."""
    from sli_ui_toolkit.ui.widgets.composite.timeline_widget import (
        interaction as timeline_interaction,
    )

    area, widget = _zoom_host(qapp)
    try:
        widget._needs_fit_view = True
        # a range change (min, max) — not a user scroll
        timeline_interaction.host_scroll(widget, 0, 300)
        assert widget._needs_fit_view is True, (
            "a range change retired the protected ingest fit"
        )
        # a real scroll step still retires it (the value must actually move:
        # a no-op step returns early, which is correct)
        area.horizontalScrollBar().setValue(area.horizontalScrollBar().maximum() // 2)
        qapp.processEvents()
        timeline_interaction.host_scroll(widget)
        assert widget._needs_fit_view is False
    finally:
        area.close()
        area.deleteLater()
