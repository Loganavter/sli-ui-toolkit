"""`ConsoleView` follow-the-tail and clipped-edge fade.

Owner, 2026-11-22: "при достижении низа скролла, пусть само постоянно держит этот скролл" and a fade at the edge where
the content continues. Both are behaviours, so both are asserted as gestures: the view pins itself at the bottom while
new lines arrive, scrolling away detaches it, scrolling back re-attaches it, and the fade reports which edges are
actually cut.
"""

from __future__ import annotations

import pytest

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from PySide6.QtGui import QColor, QImage

from sli_ui_toolkit.ui.widgets.composite.console_view import ConsoleLine, ConsoleView


@pytest.fixture(autouse=True)
def _palettes(qapp):
    manager = ThemeManager.get_instance()
    manager.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    manager.set_theme(FLUENT_DARK)
    yield
    manager.set_theme(FLUENT_LIGHT)


def _console(qapp, lines: int = 200) -> ConsoleView:
    view = ConsoleView()
    view.resize(320, 120)
    view.show()
    for index in range(lines):
        view.append(f"line {index}")
    qapp.processEvents()
    return view


def test_a_log_started_empty_follows_its_tail(qapp):
    view = _console(qapp)
    assert view.auto_follow() is True
    assert view.is_at_bottom() is True

    view.append_lines([f"more {i}" for i in range(20)])
    qapp.processEvents()
    assert view.is_at_bottom() is True, "the tail stays in view while the user has not touched the scroll"


def test_scrolling_away_detaches_and_scrolling_back_reattaches(qapp):
    view = _console(qapp)
    view.set_scroll_value(0)
    qapp.processEvents()
    assert view.auto_follow() is False
    assert view.is_at_bottom() is False

    view.append("while scrolled up")
    assert view.scroll_value() == 0, "the user's position is not stolen by new lines"

    view.set_scroll_value(view._vbar.maximum())
    qapp.processEvents()
    assert view.auto_follow() is True

    view.append("back at the bottom")
    qapp.processEvents()
    assert view.is_at_bottom() is True, "reaching the bottom re-arms the sticky follow"


def test_set_auto_follow_is_the_explicit_switch(qapp):
    view = _console(qapp)
    view.set_auto_follow(False)
    assert view.auto_follow() is False
    assert view.is_at_bottom() is True, "disabling the follow does not move the view by itself"

    view.set_auto_follow(True)
    assert view.is_at_bottom() is True


def test_the_fade_reports_the_edges_that_are_actually_cut(qapp):
    view = _console(qapp)
    assert view.edge_fade_enabled() is False, "opt-in: a host decides"

    view.set_edge_fade_enabled(True)
    assert view.edge_fade_enabled() is True
    assert view.edge_fade_sides() == (True, False), "at the bottom only the top edge continues"

    view.set_scroll_value(0)
    assert view.edge_fade_sides() == (False, True), "at the top only the bottom edge continues"

    view.set_edge_fade_enabled(False)
    assert view.edge_fade_enabled() is False


def test_content_that_fits_has_no_edge_to_fade(qapp):
    view = ConsoleView()
    view.resize(320, 300)
    view.show()
    view.append("one line")
    qapp.processEvents()
    view.set_edge_fade_enabled(True)
    assert view.edge_fade_sides() == (False, False)


def test_the_ramp_covers_the_pixel_row_the_edge_cuts(qapp):
    """The outermost row at a faded edge IS the surface, not content showing through half a ramp.

    The ramp used to be clipped to the plate path built for the BORDER, which is inset half a pixel (a 0.66 px stroke
    must not be cut), so the first pixel row of the edge was only half covered and the row the edge cuts kept its ink
    at half strength - the fade read as if it began a pixel below the boundary it exists to soften (measured
    2026-12-10 on the Logs tab, where the cut line stayed legible above the ramp).

    The image is filled with the console's own surface, so the plate's antialiased edge cannot be mistaken for content:
    any deviation from that colour is ink the ramp did not wash. `border=False` is the placement the Logs tab uses -
    a console owning its own outline would paint a stroke in the very row this test reads.
    """
    view = ConsoleView(border=False)
    view.resize(320, 120)
    view.append_console_lines([ConsoleLine(f"line {index} the quick brown fox jumps over the lazy dog")
                               for index in range(200)])
    view._ensure_layout()                          # noqa: SLF001 - the paint path lays out on paint, the test states it
    view.set_edge_fade_enabled(True)
    view.set_scroll_value(view._vbar.maximum())
    qapp.processEvents()

    surface = view._bg_color                       # noqa: SLF001 - the surface the ramp is painted in
    image = QImage(320, 120, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(surface)
    view.render(image)

    def deviation(row: int) -> int:
        worst = 0
        for x in range(10, image.width() - 10):
            pixel = image.pixelColor(x, row)
            worst = max(worst, abs(pixel.red() - surface.red()), abs(pixel.green() - surface.green()),
                        abs(pixel.blue() - surface.blue()))
        return worst

    assert any(deviation(row) > 60 for row in range(6, image.height())), (
        "the console painted no text - an empty view would pass this measurement for the wrong reason")
    # 8 levels in any channel is this repo's noise bar: the ramp's own edge is antialiased by half a pixel, and what
    # the fix removed was a leak an order of magnitude larger (a half-covered row shows its ink at ~50 %).
    assert deviation(0) <= 8, (
        f"the row at the edge is {deviation(0)} levels away from the surface: the ramp does not cover it")
