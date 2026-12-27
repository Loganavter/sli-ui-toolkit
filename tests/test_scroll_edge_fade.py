"""A clipped scroll edge fades the CONTENT out by alpha, not with a coloured strip.

The owner's correction (2026-11-22): "the fade must be by alpha". A gradient of the surface colour painted over the
content only looks right when that colour is exactly what sits behind it; on a pane whose plate differs by a few levels it
shows as a band. The fade is therefore a `QGraphicsEffect` on the content: the content's own alpha is multiplied by a ramp,
so the text fades into whatever the host paints behind it and there is no colour to guess.

Assertions: the sides follow the scroll position, the effect exists only while enabled, and the pixels agree - a glyph in
the bottom band is measurably lighter with the fade on than with it off.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QLabel, QStackedWidget, QVBoxLayout, QWidget

from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import _EdgeFade, OverlayScrollArea


def _set_overflow(area, app, px: int) -> None:
    """Force an exact vertical overflow so the gate and the ramp height are measurable."""
    area.widget().setMinimumHeight(area.viewport().height() + px)
    for _ in range(6):
        app.processEvents()
    assert area.verticalScrollBar().maximum() == px, (
        f"the fixture must produce a {px} px range, got {area.verticalScrollBar().maximum()}")


def _area(app, rows: int = 40, row_height: int = 20):
    host = QWidget()
    host.resize(320, 220)
    host.setAutoFillBackground(True)
    palette = host.palette()
    palette.setColor(palette.ColorRole.Window, QColor("#ff00ff"))
    host.setPalette(palette)

    area = OverlayScrollArea(host)
    area.setGeometry(10, 10, 300, 200)
    content = QWidget()
    layout = QVBoxLayout(content)
    layout.setSpacing(0)
    layout.setContentsMargins(0, 0, 0, 0)
    for _ in range(rows):
        label = QLabel("HHHH HHHH HHHH")
        label.setStyleSheet("color: #000000; background: transparent;")
        layout.addWidget(label)
    content.setMinimumHeight(rows * row_height)
    area.setWidget(content)
    host.show()
    for _ in range(8):
        app.processEvents()
    return host, area


def _solid_area(app, *, height: int = 800):
    """The same overlay area over a SOLID dark block instead of rows of labels.

    The ramp modulates the CONTENT's alpha, so a band of glyphs measures two
    things at once: the ramp and where this font happened to put its ink. A
    solid block leaves only the ramp - measured Windows 11 / PySide6 6.8
    (2026-12-11): both bands read 0 because a fully opaque glyph sat outside
    the ramp in each of them.
    """
    host = QWidget()
    host.resize(320, 220)
    host.setAutoFillBackground(True)
    palette = host.palette()
    palette.setColor(palette.ColorRole.Window, QColor("#ff00ff"))
    host.setPalette(palette)

    area = OverlayScrollArea(host)
    area.setGeometry(10, 10, 300, 200)
    # A plain label with a painted background, like the label rows above: a
    # bare QWidget with `autoFillBackground` painted nothing in a grab.
    content = QLabel()
    content.setStyleSheet("background: #000000;")
    content.setMinimumSize(280, height)
    area.setWidget(content)
    area.setWidgetResizable(True)
    host.show()
    for _ in range(8):
        app.processEvents()
    return host, area


def _darkest_glyph(host, band: int = 22) -> int:
    image = host.grab().toImage()
    bottom = image.height() - 12
    darkest = 255
    for y in range(bottom - band, bottom):
        for x in range(20, 280):
            darkest = min(darkest, QColor(image.pixelColor(x, y)).lightness())
    return darkest


def test_the_continuing_side_is_faded(qapp):
    _host, area = _area(qapp)
    assert area.edge_fade_sides() == (False, True), "the content continues below, nothing above"

    bar = area.verticalScrollBar()
    bar.setValue(bar.maximum())
    for _ in range(4):
        qapp.processEvents()
    assert area.edge_fade_sides() == (True, False)


def test_content_that_fits_has_no_fade(qapp):
    _host, area = _area(qapp, rows=2)
    assert area.edge_fade_sides() == (False, False)


def test_the_fade_is_an_overlay_and_is_opt_in(qapp):
    """An overlay, not a graphics effect: an effect renders the WHOLE widget into a pixmap per paint, which is seconds per
    frame on a render log (that froze the GUI thread, py-spy: setPlainText -> the whole-log layout pass)."""
    _host, area = _area(qapp)
    assert area.edge_fade_enabled() is False
    assert area._edge_fade is None

    area.set_edge_fade_enabled(True)
    assert area._edge_fade is not None
    assert area._edge_fade.parent() is area
    assert area.viewport().graphicsEffect() is None, "no widget effect - it must stay a cheap overlay"

    area.set_edge_fade_enabled(False)
    assert area._edge_fade is None


def test_the_fade_works_by_alpha(qapp):
    """The decisive one: with the fade on, a glyph in the bottom band is visibly lighter (blended into the host colour)."""
    host, area = _area(qapp)
    without = _darkest_glyph(host)

    area.set_edge_fade_enabled(True)
    for _ in range(8):
        qapp.processEvents()
    with_fade = _darkest_glyph(host)

    assert with_fade > without + 10, (
        f"the fade did not modulate the content's alpha: darkest glyph {without} -> {with_fade}")


def test_the_fade_follows_the_scroll_position(qapp):
    """The bands must move with the scroll - the failure the owner reported was a ramp pinned to the first frame."""
    host, area = _solid_area(qapp)
    area.set_edge_fade_enabled(True)
    for _ in range(8):
        qapp.processEvents()

    def bands() -> tuple[int, int]:
        image = host.grab().toImage()
        geometry = area.geometry()
        top, bottom = geometry.top(), geometry.bottom()

        def darkest(y0: int, y1: int) -> int:
            return min(QColor(image.pixelColor(x, y)).lightness()
                       for y in range(y0, y1) for x in range(20, 280))

        # The outer end of each ramp: the block is solid, so anything darker than
        # the host colour there means the ramp is not applied on that side.
        return darkest(top + 2, top + 8), darkest(bottom - 7, bottom - 1)

    top_band, bottom_band = bands()
    assert bottom_band > top_band, "at the top only the bottom edge may be faded"

    area.verticalScrollBar().setValue(area.verticalScrollBar().maximum())
    for _ in range(8):
        qapp.processEvents()
    top_band, bottom_band = bands()
    assert top_band > bottom_band, "at the end only the top edge may be faded"


def test_a_two_pixel_overflow_is_not_content_beyond_the_edge(qapp):
    """A scroll range smaller than the ramp is layout rounding, not text the reader cannot reach.

    The owner's report (2026-11-24): a 190 px info panel whose content needed 192 px drew the "there is more below" fade
    over text that already fit. The ramp is 24 px; promising 24 px of hidden text over two pixels of rounding is a lie the
    reader cannot check. The threshold lives in `edge_fade_sides`, so every host gets it.
    """
    host, area = _area(qapp, rows=3)
    content = area.widget()
    content.setMinimumHeight(area.viewport().height() + 2)
    for _ in range(6):
        qapp.processEvents()
    bar = area.verticalScrollBar()
    assert bar.maximum() == 2, f"the fixture must produce a 2 px range, got {bar.maximum()}"
    assert area.edge_fade_sides() == (False, False), "two pixels of overflow must not advertise more content"


def test_a_real_remainder_still_fades_the_continuing_side(qapp):
    """The guard must not silence the fade where it is honest: 24 px or more past the edge still fades."""
    host, area = _area(qapp, rows=40)
    for _ in range(6):
        qapp.processEvents()
    assert area.verticalScrollBar().maximum() >= 24
    assert area.edge_fade_sides()[1] is True, "a viewport with real content below must fade its bottom"


def test_six_hidden_pixels_show_a_six_pixel_ramp(qapp):
    """Owner 2026-12-04: text was clipped by 10-20 px with no cue. The cue starts at the first real pixel."""
    _host, area = _area(qapp, rows=3)
    _set_overflow(area, qapp, 6)
    assert area.edge_fade_sides() == (False, True), "6 px of hidden content must not be silent"
    area.set_edge_fade_enabled(True)
    for _ in range(6):
        qapp.processEvents()
    assert area._edge_fade.ramp_heights() == (0, 6), "a 6 px overflow paints a 6 px ramp, not a 24 px one"


def test_no_hidden_pixels_have_no_ramp(qapp):
    """A fitting area carries no ramp child at all (W4 lazy decoration)."""
    _host, area = _area(qapp, rows=2)
    assert area.edge_fade_sides() == (False, False)
    area.set_edge_fade_enabled(True)
    for _ in range(6):
        qapp.processEvents()
    assert area.edge_fade_enabled() is True
    assert area._edge_fade is None, "no edge-fade child until the area first overflows"
    assert area.findChildren(_EdgeFade) == []


def test_the_ramp_is_built_only_on_first_overflow(qapp):
    """Structural count: enabling an enabled-but-fitting area must not map a child.

    The W4 refactor moved construction out of `set_edge_fade_enabled(True)`;
    the child is created on the first range/value change that reports real
    hidden content, and that one child is reused from then on.
    """
    _host, area = _area(qapp, rows=2)
    area.set_edge_fade_enabled(True)
    for _ in range(6):
        qapp.processEvents()
    assert area.findChildren(_EdgeFade) == []

    _set_overflow(area, qapp, 40)
    expected = area.edge_fade_ramp_height()
    assert 0 < expected <= _EdgeFade.HEIGHT
    assert area.findChildren(_EdgeFade) == [area._edge_fade]
    assert area._edge_fade.parent() is area
    assert area._edge_fade.isVisible()
    assert area._edge_fade.ramp_heights() == (0, expected)

    # A scroll that changes which side continues must reuse the same child.
    bar = area.verticalScrollBar()
    bar.setValue(bar.maximum())
    for _ in range(6):
        qapp.processEvents()
    assert area.findChildren(_EdgeFade) == [area._edge_fade]
    assert area._edge_fade.ramp_heights() == (expected, 0)


def test_the_lazy_ramp_paints_and_restates_idempotently(qapp):
    """First show and later theme/scale restates set colour, radius and ramp once on one child."""
    _host, area = _area(qapp, rows=3)
    area.set_edge_fade_enabled(True)
    area.set_edge_fade_colour(QColor("#00ff00"))
    for _ in range(6):
        qapp.processEvents()
    assert area._edge_fade is None, "a restate before overflow must stay lazy too"

    _set_overflow(area, qapp, 12)
    fade = area._edge_fade
    assert fade is not None
    assert fade.ramp_heights() == (0, 12)
    assert fade._colour == QColor("#00ff00")
    assert fade.geometry() == QRect(
        area.viewport().x(), area.viewport().y(),
        area.width() - area.viewport().x(), area.viewport().height(),
    )

    # Theme/scale restate: same child, fresh colour/radius, honest ramp.
    area.set_edge_fade_colour(QColor("#0000ff"))
    area.set_corner_radius(12)
    assert area._edge_fade is fade, "restates must not rebuild the overlay"
    assert fade._colour == QColor("#0000ff")
    assert fade._radius == 12
    assert fade.ramp_heights() == (0, 12)


def test_disabling_drops_the_lazy_child(qapp):
    """Disabling after first overflow tears the child down; re-enabling rebuilds it lazily."""
    _host, area = _area(qapp, rows=3)
    area.set_edge_fade_enabled(True)
    _set_overflow(area, qapp, 30)
    assert area._edge_fade is not None

    area.set_edge_fade_enabled(False)
    assert area._edge_fade is None
    assert area.edge_fade_enabled() is False

    area.set_edge_fade_enabled(True)
    assert area._edge_fade is not None, "the area still overflows, so the enabled ramp returns"
    assert area._edge_fade.ramp_heights() == (0, area.edge_fade_ramp_height())


def test_ramp_sides_follow_the_scroll_position_independently(qapp):
    _host, area = _area(qapp, rows=3)
    _set_overflow(area, qapp, 6)
    area.set_edge_fade_enabled(True)
    for _ in range(6):
        qapp.processEvents()
    assert area._edge_fade.ramp_heights() == (0, 6), "at the top only the bottom ramp"

    bar = area.verticalScrollBar()
    bar.setValue(bar.maximum())
    for _ in range(6):
        qapp.processEvents()
    assert area.edge_fade_sides() == (True, False)
    assert area._edge_fade.ramp_heights() == (6, 0), "at the bottom only the top ramp"


def test_a_large_overflow_caps_the_ramp_at_height(qapp):
    _host, area = _area(qapp, rows=3)
    font = QFont()
    font.setPixelSize(20)
    area.widget().setFont(font)
    qapp.processEvents()
    _set_overflow(area, qapp, 120)
    assert area.edge_fade_hidden_amounts() == (0, 120)
    area.set_edge_fade_enabled(True)
    for _ in range(6):
        qapp.processEvents()
    assert area._edge_fade.ramp_heights() == (0, _EdgeFade.HEIGHT)


def _channel_diff(left, right) -> int:
    return max(
        abs(left.red() - right.red()),
        abs(left.green() - right.green()),
        abs(left.blue() - right.blue()),
    )


def _expected_fade_geometry(area):
    viewport = area.viewport()
    return QRect(
        viewport.x(), viewport.y(),
        max(0, area.width() - viewport.x()), viewport.height(),
    )


def _fade_end_pixel(host, area, *, from_bottom: int = 1, from_right: int = 2):
    image = host.grab().toImage()
    origin = area.mapTo(host, area.viewport().rect().topLeft())
    rect = area.viewport().rect()
    return QColor(image.pixelColor(
        origin.x() + rect.width() - from_right,
        origin.y() + rect.height() - from_bottom,
    ))


def test_width_only_resize_moves_fade_geometry_and_painted_ramp_immediately(qapp):
    """A splitter dragging the pane narrower keeps the vertical range unchanged;
    the ramp must follow the viewport width on the resize itself."""
    host = QWidget()
    host.resize(340, 240)
    area = OverlayScrollArea(host, corner_radius=0)
    area.setGeometry(10, 10, 300, 200)
    content = QLabel()
    content.setStyleSheet("background: #000000;")
    content.setMinimumSize(280, 800)
    area.setWidget(content)
    host.show()
    for _ in range(6):
        qapp.processEvents()
    area.set_edge_fade_enabled(True)
    for _ in range(6):
        qapp.processEvents()
    fade = area._edge_fade
    assert fade is not None
    assert fade.geometry() == _expected_fade_geometry(area)
    original_range = area.verticalScrollBar().maximum()
    original_geometry = fade.geometry()

    area.resize(220, 200)
    for _ in range(2):
        qapp.processEvents()
    assert area.width() != original_geometry.width()
    assert area.verticalScrollBar().maximum() == original_range, (
        "fixture must keep the vertical range unchanged on a width-only resize")
    assert fade.geometry() == _expected_fade_geometry(area)
    assert fade.geometry().width() < original_geometry.width()
    assert fade.grab().width() == fade.geometry().width()
    assert _channel_diff(_fade_end_pixel(host, area), area.edge_fade_colour()) <= 8, (
        "the painted ramp must span the resized viewport width")

    host.resize(420, 220)
    area.resize(400, 200)
    for _ in range(2):
        qapp.processEvents()
    assert fade.geometry() == _expected_fade_geometry(area)
    assert fade.geometry().width() > original_geometry.width()
    assert fade.grab().width() == fade.geometry().width()
    assert _channel_diff(_fade_end_pixel(host, area), area.edge_fade_colour()) <= 8


def test_height_resize_and_reserve_margin_change_restate_fade_geometry(qapp):
    host, area = _solid_area(qapp, height=800)
    area.set_edge_fade_enabled(True)
    for _ in range(6):
        qapp.processEvents()
    fade = area._edge_fade
    assert fade is not None
    assert fade.geometry() == _expected_fade_geometry(area)

    area.resize(320, 160)
    for _ in range(2):
        qapp.processEvents()
    assert fade.geometry() == _expected_fade_geometry(area)
    assert fade.geometry().height() != 200

    previous_viewport_width = area.viewport().width()
    area.set_scrollbar_width(24)
    for _ in range(2):
        qapp.processEvents()
    assert area.viewport().width() < previous_viewport_width
    assert fade.geometry() == _expected_fade_geometry(area)
    assert fade.geometry().height() == area.viewport().height()


def test_live_splitter_like_resize_chain_keeps_fade_on_viewport(qapp):
    """Successive container/content resize events (a splitter drag) must never
    leave the ramp at an old viewport rect, while reusing the one lazy child."""
    host = QWidget()
    host.resize(420, 240)
    area = OverlayScrollArea(host)
    area.setGeometry(10, 10, 380, 200)
    content = QLabel()
    content.setStyleSheet("background: #000000;")
    content.setMinimumSize(360, 800)
    area.setWidget(content)
    area.setWidgetResizable(True)
    host.show()
    for _ in range(6):
        qapp.processEvents()
    area.set_edge_fade_enabled(True)
    for _ in range(6):
        qapp.processEvents()
    fade = area._edge_fade
    assert fade is not None
    children_before = area.findChildren(_EdgeFade)

    for width in (340, 300, 260, 320, 380):
        host.resize(width + 40, 240)
        area.resize(width, 200)
        for _ in range(2):
            qapp.processEvents()
        assert fade.geometry() == _expected_fade_geometry(area), (
            f"fade lagged viewport at host width {width}")
        assert fade.grab().width() == fade.geometry().width()
        assert area.findChildren(_EdgeFade) == children_before


def test_hidden_area_fade_does_not_move_on_delayed_sync(qapp):
    """A hidden area's ramp stays put until Show, so a page switch does not
    change child geometry on the following event-loop turn."""
    host = QWidget()
    host.resize(660, 500)
    pages = QStackedWidget(host)
    pages.setGeometry(0, 0, 640, 480)
    first, second = QWidget(), QWidget()
    layout = QVBoxLayout(second)
    layout.setContentsMargins(0, 0, 0, 0)
    pages.addWidget(first)
    pages.addWidget(second)

    area = OverlayScrollArea(second, widget_resizable=True, content_inset=1)
    content = QLabel("content")
    content.setMinimumSize(280, 800)
    area.setWidget(content)
    area.set_edge_fade_enabled(True)
    layout.addWidget(area)
    host.show()
    pages.setCurrentIndex(0)
    for _ in range(8):
        qapp.processEvents()
    fade = area._edge_fade
    assert fade is not None and area.isVisible() is False
    stale = QRect(fade.geometry())

    area.setGeometry(0, 0, 621, 460)
    area._queue_scrollbar_sync()
    assert fade.geometry() == stale, "the hidden area has not been shown yet"
    for _ in range(3):
        qapp.processEvents()
    assert fade.geometry() == stale, "the 0ms sync restated a hidden ramp from a stale viewport"

    pages.setCurrentIndex(1)
    assert area.isVisible()
    assert fade.geometry() == QRect(
        area.viewport().x(), area.viewport().y(),
        area.width() - area.viewport().x(), area.viewport().height(),
    ), "Show settles the ramp on the page switch itself"
    settled = QRect(fade.geometry())
    for _ in range(4):
        qapp.processEvents()
    assert fade.geometry() == settled, "no child geometry change on the next turn"


def test_page_switch_settles_hidden_nested_fades_in_one_turn(qapp):
    """Nested hidden scroll areas laid out to final size must settle their
    lazy ramps synchronously with the page switch (page-fit invariant)."""
    host = QWidget()
    host.resize(660, 500)
    pages = QStackedWidget(host)
    pages.setGeometry(0, 0, 640, 480)
    first, third = QWidget(), QWidget()
    outer_layout = QVBoxLayout(third)
    outer_layout.setContentsMargins(0, 0, 0, 0)
    pages.addWidget(first)
    pages.addWidget(third)

    tabs = QStackedWidget(third)
    tabs.setObjectName("TopTabStack")
    tab0, tab1 = QWidget(), QWidget()
    tabs.addWidget(tab0)
    tabs.addWidget(tab1)
    outer_layout.addWidget(tabs)
    layout0 = QVBoxLayout(tab0)
    layout0.setContentsMargins(0, 0, 0, 0)
    layout1 = QVBoxLayout(tab1)
    layout1.setContentsMargins(0, 0, 0, 0)

    def add_area(parent, layout, name, content_height):
        area = OverlayScrollArea(parent, widget_resizable=True, content_inset=1)
        area.setObjectName(name)
        content = QLabel("content")
        content.setMinimumSize(280, content_height)
        area.setWidget(content)
        area.set_edge_fade_enabled(True)
        layout.addWidget(area)
        return area

    area3 = add_area(tab0, layout0, "scrollArea_3", 800)
    area5 = add_area(tab1, layout1, "scrollArea_5", 800)
    host.show()
    pages.setCurrentIndex(0)
    for _ in range(8):
        qapp.processEvents()
    assert area3._edge_fade is not None and area5._edge_fade is not None

    tabs.setCurrentIndex(1)
    area3.setGeometry(0, 0, 61, 20)
    area5.setGeometry(0, 0, 621, 460)
    for _ in range(3):
        qapp.processEvents()
    area3._queue_scrollbar_sync()
    area5._queue_scrollbar_sync()

    pages.setCurrentIndex(1)
    before = [QRect(area3._edge_fade.geometry()), QRect(area5._edge_fade.geometry())]
    for _ in range(4):
        qapp.processEvents()
    after = [QRect(area3._edge_fade.geometry()), QRect(area5._edge_fade.geometry())]
    assert before == after, "hidden nested _EdgeFade geometry must not change on the page-switch turn"
    assert after[1] == QRect(
        area5.viewport().x(), area5.viewport().y(),
        area5.width() - area5.viewport().x(), area5.viewport().height(),
    ), "the visible nested area's ramp settles to its final viewport"
