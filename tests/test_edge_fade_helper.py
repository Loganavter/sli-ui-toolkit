"""Shared clipped-edge fade helper: dynamic ramp size and automatic surface colour.

Covers the two owner reports behind the helper:

* the ramp thickness is derived from the painted content line height and UI
  scale (capped at the scaled design cap, never larger than the hidden
  overflow), instead of a fixed 24 px strip;
* the ramp colour is derived automatically from the surface the content
  sits on: a transparent body over a painted parent plate, a custom
  ``painted_surface_colour()`` ancestor, a palette-only host, the painted
  ``ConsoleView`` plate, and a live theme switch that restates it.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics
from PySide6.QtWidgets import QLabel, QWidget

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import UiScale
from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import (
    _EdgeFade,
    OverlayScrollArea,
)
from sli_ui_toolkit.ui.widgets.atomic.surface_panel import SurfacePanel
from sli_ui_toolkit.ui.widgets.composite.console_view import ConsoleView
from sli_ui_toolkit.ui.widgets.helpers import (
    EDGE_FADE_MAX_HEIGHT,
    apply_edge_fades,
    edge_fade_ramp_height,
    enable_edge_fade,
)


@pytest.fixture(autouse=True)
def _appearance(qapp):
    manager = ThemeManager.get_instance()
    manager.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    manager.set_theme("dark")
    scale = UiScale.get_instance()
    scale.set_factor(1.0)
    yield
    scale.set_factor(1.0)
    manager.set_theme("light")


def _process(app, rounds: int = 8) -> None:
    for _ in range(rounds):
        app.processEvents()


def _overflow_area(app, *, font: QFont | None = None, overflow: int = 120,
                   parent: QWidget | None = None, corner_radius: int = 0):
    host = parent if parent is not None else QWidget()
    if parent is None:
        host.resize(360, 240)
    area = OverlayScrollArea(host, corner_radius=corner_radius)
    area.setGeometry(10, 10, 300, 200)
    content = QWidget()
    if font is not None:
        content.setFont(font)
    area.setWidget(content)
    host.show()
    _process(app)
    content.setMinimumHeight(area.viewport().height() + overflow)
    _process(app)
    assert area.verticalScrollBar().maximum() == overflow, (
        f"fixture must create {overflow}px overflow, got "
        f"{area.verticalScrollBar().maximum()}")
    return host, area, content


# -- dynamic ramp size -----------------------------------------------------

def test_overlay_ramp_height_follows_content_line_height(qapp):
    small = QFont()
    small.setPixelSize(9)
    line = QFontMetrics(small).lineSpacing()
    expected = edge_fade_ramp_height(line)
    assert expected < EDGE_FADE_MAX_HEIGHT, (
        "a small content font must derive a ramp below the design cap")

    _host, area, _content = _overflow_area(qapp, font=small, overflow=120)
    assert area.edge_fade_ramp_height() == expected
    area.set_edge_fade_enabled(True)
    _process(qapp)
    assert area._edge_fade is not None
    assert area._edge_fade.ramp_heights() == (0, expected)

    # The same small content still clamps to its real hidden overflow.
    content = area.widget()
    content.setMinimumHeight(area.viewport().height() + 10)
    _process(qapp)
    assert area.verticalScrollBar().maximum() == 10
    assert area._edge_fade.ramp_heights() == (0, 10), (
        "the dynamic ramp must never be taller than the hidden overflow")


def test_overlay_ramp_height_caps_at_design_height_for_default_font(qapp):
    _host, area, _content = _overflow_area(qapp, overflow=120)
    assert area.edge_fade_ramp_height() == EDGE_FADE_MAX_HEIGHT
    area.set_edge_fade_enabled(True)
    _process(qapp)
    assert area._edge_fade.ramp_heights() == (0, _EdgeFade.HEIGHT)


def test_overlay_ramp_height_follows_ui_scale(qapp):
    _host, area, _content = _overflow_area(qapp, overflow=120)
    area.set_edge_fade_enabled(True)
    _process(qapp)
    assert area._edge_fade.ramp_heights() == (0, EDGE_FADE_MAX_HEIGHT)

    UiScale.get_instance().set_factor(1.25)
    _process(qapp)
    scaled_expected = edge_fade_ramp_height(QFontMetrics(area.widget().font()).lineSpacing())
    assert scaled_expected > EDGE_FADE_MAX_HEIGHT
    assert area.edge_fade_ramp_height() == scaled_expected
    assert area._edge_fade.ramp_height() == scaled_expected
    assert area._edge_fade.ramp_heights() == (0, scaled_expected)


def test_console_ramp_height_follows_font_and_hidden_overflow(qapp):
    view = ConsoleView(border=False)
    view.resize(320, 120)
    small = QFont()
    small.setPixelSize(9)
    view.set_font(small)
    view.append_lines([f"line {index} with some text" for index in range(200)])
    view._ensure_layout()
    expected = edge_fade_ramp_height(QFontMetrics(view._font).lineSpacing())
    assert expected < EDGE_FADE_MAX_HEIGHT
    view.set_edge_fade_enabled(True)
    view.set_scroll_value(view._vbar.maximum())
    _process(qapp)
    assert view.edge_fade_sides() == (True, False)
    assert view.edge_fade_ramp_heights() == (expected, 0)

    # Shrink the hidden overflow below the ramp height: the painted ramp
    # clamps to the real hidden pixels.
    content_height = view._content_height()
    view.resize(320, max(1, content_height - 10))
    view._update_scroll_range()
    view.set_scroll_value(0)
    _process(qapp)
    assert view.edge_fade_hidden_amounts() == (0, 10)
    assert view.edge_fade_ramp_heights() == (0, 10)


# -- automatic colour derivation ------------------------------------------

def test_transparent_body_ramp_matches_parent_plate_and_theme_switch(qapp):
    manager = ThemeManager.get_instance()
    panel = SurfacePanel(background_token="dialog.background", radius=8)
    panel.resize(360, 240)
    area = OverlayScrollArea(panel, corner_radius=8)
    area.setGeometry(10, 10, 300, 200)
    content = QWidget()
    content.setMinimumHeight(800)
    area.setWidget(content)
    panel.show()
    _process(qapp)

    expected_dark = QColor(manager.get_color("dialog.background"))
    assert area.edge_fade_colour() == expected_dark
    area.set_edge_fade_enabled(True)
    _process(qapp)
    fade = area._edge_fade
    assert fade is not None
    assert fade._colour == expected_dark
    image = panel.grab().toImage()
    plate_pixel = image.pixelColor(340, 100)
    assert plate_pixel == expected_dark, "the fixture's parent plate did not paint its token"
    assert fade._colour == plate_pixel
    bottom_edge = image.pixelColor(150, area.y() + area.viewport().y()
                                   + area.viewport().height() - 1)
    assert bottom_edge == expected_dark

    manager.set_theme("light")
    _process(qapp)
    expected_light = QColor(manager.get_color("dialog.background"))
    assert expected_light != expected_dark
    assert area.edge_fade_colour() == expected_light
    assert area._edge_fade is fade, "a theme switch restates the same ramp child"
    assert fade._colour == expected_light
    image = panel.grab().toImage()
    assert image.pixelColor(340, 100) == expected_light
    assert fade._colour == image.pixelColor(340, 100)


def test_painted_surface_colour_hook_wins_over_palette(qapp):
    class _PaintedHost(QWidget):
        def __init__(self, colour: str):
            super().__init__()
            self.colour = QColor(colour)
            self.resize(360, 240)

        def painted_surface_colour(self):
            return QColor(self.colour)

    host = _PaintedHost("#123456")
    area = OverlayScrollArea(host)
    area.setGeometry(10, 10, 300, 200)
    content = QWidget()
    content.setMinimumHeight(800)
    area.setWidget(content)
    host.show()
    _process(qapp)
    assert area.edge_fade_colour() == QColor("#123456")
    area.set_edge_fade_enabled(True)
    _process(qapp)
    assert area._edge_fade._colour == QColor("#123456")


def test_palette_only_host_is_the_fallback_colour(qapp):
    host = QWidget()
    host.resize(360, 240)
    host.setAutoFillBackground(True)
    palette = host.palette()
    palette.setColor(palette.ColorRole.Window, QColor("#ff00ff"))
    host.setPalette(palette)
    area = OverlayScrollArea(host)
    area.setGeometry(10, 10, 300, 200)
    content = QWidget()
    content.setMinimumHeight(800)
    area.setWidget(content)
    host.show()
    _process(qapp)
    assert area.edge_fade_colour() == QColor("#ff00ff")
    area.set_edge_fade_enabled(True)
    _process(qapp)
    assert area._edge_fade._colour == QColor("#ff00ff")


def test_console_edge_fade_colour_is_its_painted_surface_and_restates(qapp):
    manager = ThemeManager.get_instance()
    view = ConsoleView(surface_token="dialog.background", border=False)
    view.resize(320, 120)
    view.append_lines([f"line {index} text" for index in range(200)])
    view.show()
    view.set_edge_fade_enabled(True)
    _process(qapp)
    assert view.painted_surface_colour() == QColor(view._bg_color)
    assert view.edge_fade_colour() == QColor(view._bg_color)
    assert view.edge_fade_colour() == QColor(manager.get_color("dialog.background"))

    manager.set_theme("light")
    _process(qapp)
    assert view.edge_fade_colour() == QColor(view._bg_color)
    assert view.edge_fade_colour() == QColor(manager.get_color("dialog.background"))


# -- no fade when content fits --------------------------------------------

def test_content_that_fits_stays_unfaded_on_both_surfaces(qapp):
    host = QWidget()
    host.resize(360, 240)
    area = OverlayScrollArea(host, corner_radius=0)
    area.setGeometry(10, 10, 300, 200)
    label = QLabel("fits inside the viewport")
    label.setMinimumHeight(40)
    area.setWidget(label)
    host.show()
    _process(qapp)
    area.set_edge_fade_enabled(True)
    _process(qapp)
    assert area.edge_fade_sides() == (False, False)
    assert area._edge_fade is None
    assert area.findChildren(_EdgeFade) == []

    view = ConsoleView(border=False)
    view.resize(320, 240)
    view.append("one short line")
    view.show()
    view.set_edge_fade_enabled(True)
    _process(qapp)
    assert view.edge_fade_sides() == (False, False)
    assert view.edge_fade_ramp_heights() == (0, 0)


def test_apply_edge_fades_covers_both_surfaces_once(qapp):
    root = QWidget()
    root.resize(400, 300)
    area = OverlayScrollArea(root)
    area.setGeometry(10, 10, 180, 120)
    label = QLabel("short")
    area.setWidget(label)
    view = ConsoleView(root, border=False)
    view.setGeometry(200, 10, 180, 120)
    view.append("one line")
    root.show()
    _process(qapp)

    assert apply_edge_fades(root) == 2
    assert area.edge_fade_enabled() is True
    assert view.edge_fade_enabled() is True
    assert apply_edge_fades(root) == 0, "an already-enabled surface is not counted again"

    area.set_edge_fade_enabled(False)
    view.set_edge_fade_enabled(False)
    assert enable_edge_fade(area) is area
    assert area.edge_fade_enabled() is True
