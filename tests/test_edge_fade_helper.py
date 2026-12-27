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
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPalette
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QWidget

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import UiScale
from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import (
    _EdgeFade,
    OverlayScrollArea,
    SurfaceScrollArea,
)
from sli_ui_toolkit.ui.widgets.atomic.surface_panel import SurfacePanel
from sli_ui_toolkit.ui.widgets.composite.console_view import ConsoleLine, ConsoleView
from sli_ui_toolkit.ui.widgets.composite.dialog_shell import SidebarDialogShell
from sli_ui_toolkit.ui.widgets.helpers import (
    EDGE_FADE_MAX_HEIGHT,
    apply_edge_fades,
    edge_fade_ramp_height,
    enable_edge_fade,
    resolve_edge_fade_colour,
)
from sli_ui_toolkit.ui.widgets.text.text import Text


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


def test_overlay_ramp_height_caps_at_design_height_for_large_font(qapp):
    # Explicit 20 px face: a large content line hits the design cap on every
    # host font (the default runner font's line spacing is 14 px).
    font = QFont()
    font.setPixelSize(20)
    _host, area, _content = _overflow_area(qapp, font=font, overflow=120)
    assert area.edge_fade_ramp_height() == EDGE_FADE_MAX_HEIGHT
    area.set_edge_fade_enabled(True)
    _process(qapp)
    assert area._edge_fade.ramp_heights() == (0, _EdgeFade.HEIGHT)


def test_overlay_ramp_height_follows_ui_scale(qapp):
    font = QFont()
    font.setPixelSize(20)
    _host, area, _content = _overflow_area(qapp, font=font, overflow=120)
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


def _channel_diff(left: QColor, right: QColor) -> int:
    return max(
        abs(left.red() - right.red()),
        abs(left.green() - right.green()),
        abs(left.blue() - right.blue()),
    )


def _fade_pixel(host: QWidget, area: OverlayScrollArea, *, from_bottom: int = 1) -> QColor:
    image = host.grab().toImage()
    viewport = area.viewport()
    rect = viewport.rect()
    origin = area.mapTo(host, rect.topLeft())
    x = origin.x() + rect.width() // 2
    y = origin.y() + rect.height() - from_bottom
    return image.pixelColor(x, y)


def _overflow_in(host: QWidget, *, area_geometry=(10, 10, 280, 160), content_colour="#000000"):
    area = OverlayScrollArea(host)
    area.setGeometry(*area_geometry)
    content = QLabel()
    content.setStyleSheet(f"background: {content_colour};")
    content.setMinimumHeight(800)
    area.setWidget(content)
    host.show()
    for _ in range(8):
        QApplication.processEvents()
    area.set_edge_fade_enabled(True)
    for _ in range(8):
        QApplication.processEvents()
    assert area._edge_fade is not None
    return area


def test_palette_dialog_gray_backdrop_paints_gray_fade_not_host_window_role(qapp):
    """The Properties dialog chain: a gray painted dialog whose transparent
    scroll host keeps the app's darker Window palette. The ancestor dialog's
    painted palette role must win over the transparent child's reset one."""
    palette = qapp.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#1f232a"))
    qapp.setPalette(palette)

    dialog = QDialog()
    dialog.resize(320, 240)
    dialog.setStyleSheet("QDialog { background-color: #2c313c; }")
    area = _overflow_in(dialog)
    gray = QColor("#2c313c")

    assert dialog.palette().color(QPalette.ColorRole.Window) == gray
    assert area.palette().color(QPalette.ColorRole.Window) == QColor("#1f232a")
    sheet_pixel = dialog.grab().toImage().pixelColor(2, 2)
    assert sheet_pixel == gray, "fixture must visibly paint the dialog gray"

    assert area.edge_fade_colour() == gray
    assert area._edge_fade._colour == gray
    fade_pixel = _fade_pixel(dialog, area)
    assert _channel_diff(fade_pixel, gray) <= 8, (
        f"fade painted {fade_pixel.name()} over a {gray.name()} backdrop")


def test_palette_autofill_host_uses_its_background_role_not_window(qapp):
    host = QWidget()
    host.resize(320, 240)
    host.setAutoFillBackground(True)
    palette = host.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#101010"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#6f7f8f"))
    host.setBackgroundRole(QPalette.ColorRole.Base)
    host.setPalette(palette)
    area = _overflow_in(host)
    surface = QColor("#6f7f8f")

    assert _channel_diff(host.grab().toImage().pixelColor(2, 2), surface) <= 8
    assert area.edge_fade_colour() == surface
    fade_pixel = _fade_pixel(host, area)
    assert _channel_diff(fade_pixel, surface) <= 8, (
        f"fade painted {fade_pixel.name()} over the host's Base surface {surface.name()}")


def test_painted_toolkit_shell_backdrop_follows_live_surface_token(qapp):
    """SidebarDialogShell's painted content_area is a surface ancestor; its
    fade must match what it visibly paints and follow a live token change."""
    manager = ThemeManager.get_instance()
    first = QColor("#3a4a5a")
    manager.set_color("surface.background", first)
    shell = SidebarDialogShell()
    shell.resize(420, 260)
    area = _overflow_in(shell.content_area, area_geometry=(10, 10, 280, 160))
    for _ in range(8):
        qapp.processEvents()

    painted = shell.content_area.grab().toImage().pixelColor(2, 2)
    assert painted == first, "fixture must visibly paint the content_area surface"
    assert area.edge_fade_colour() == first
    fade_pixel = _fade_pixel(shell, area)
    assert _channel_diff(fade_pixel, first) <= 8, (
        f"fade painted {fade_pixel.name()} over {first.name()}")

    second = QColor("#6a5444")
    manager.set_color("surface.background", second)
    for _ in range(8):
        qapp.processEvents()
    painted = shell.content_area.grab().toImage().pixelColor(2, 2)
    assert painted == second, "live token change must repaint the content_area"
    assert area.edge_fade_colour() == second
    fade_pixel = _fade_pixel(shell, area)
    assert _channel_diff(fade_pixel, second) <= 8, (
        f"fade painted {fade_pixel.name()} after live token change, expected {second.name()}")


def test_console_fade_pixels_match_its_painted_surface_and_live_token(qapp):
    manager = ThemeManager.get_instance()
    first = QColor("#44586a")
    manager.set_color("surface.background", first)
    view = ConsoleView(surface_token="surface.background", border=False, corner_radius=0)
    view.resize(320, 120)
    view.append_console_lines(
        [ConsoleLine(f"line {index} the quick brown fox jumps over the lazy dog")
         for index in range(200)])
    view.show()
    view.set_edge_fade_enabled(True)
    view.set_scroll_value(view._vbar.maximum())
    for _ in range(8):
        qapp.processEvents()
    assert view.edge_fade_sides() == (True, False)
    image = QImage(320, 120, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#000000"))
    view.render(image)
    top_pixel = image.pixelColor(160, 0)
    assert view.edge_fade_colour() == first
    assert _channel_diff(top_pixel, first) <= 8, (
        f"console fade painted {top_pixel.name()} over {first.name()}")

    second = QColor("#6a4458")
    manager.set_color("surface.background", second)
    for _ in range(8):
        qapp.processEvents()
    image.fill(QColor("#000000"))
    view.render(image)
    top_pixel = image.pixelColor(160, 0)
    assert view.edge_fade_colour() == second
    assert _channel_diff(top_pixel, second) <= 8, (
        f"console fade painted {top_pixel.name()} after live token change, expected {second.name()}")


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


# -- hosted content's own painted surface ----------------------------------

def _panel_fill_area(app, *, body: str, surface: str, dialog_colour: str = "#1f232a"):
    """A Properties-dialog-like chain: dark dialog/palette, panel-filled Text body."""
    manager = ThemeManager.get_instance()
    manager.set_color("surface.background", QColor(surface))

    dialog = QDialog()
    dialog.resize(340, 240)
    palette = dialog.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor(dialog_colour))
    dialog.setPalette(palette)

    area = OverlayScrollArea(dialog, corner_radius=0)
    area.setGeometry(10, 10, 300, 200)
    content = Text("\n\n".join([body] * 40), mode="rich")
    content.set_panel_fill(True)
    content.setMinimumHeight(area.viewport().height() + 120)
    area.setWidget(content)
    dialog.show()
    _process(app)
    assert area.verticalScrollBar().maximum() >= 100
    return dialog, area, content


def test_panel_fill_content_surface_drives_fade_and_live_token_change(qapp):
    manager = ThemeManager.get_instance()
    expected_dark = QColor("#2c313c")
    dialog, area, content = _panel_fill_area(
        qapp, body="document body", surface=expected_dark.name())
    body_pixel = content.grab().toImage().pixelColor(2, 2)
    assert _channel_diff(body_pixel, expected_dark) <= 8, (
        f"fixture must paint the panel fill, got {body_pixel.name()}")

    assert area.edge_fade_colour() == expected_dark
    area.set_edge_fade_enabled(True)
    _process(qapp)
    fade = area._edge_fade
    assert fade is not None
    assert fade._colour == expected_dark
    fade_pixel = _fade_pixel(dialog, area)
    assert _channel_diff(fade_pixel, expected_dark) <= 8, (
        f"fade painted {fade_pixel.name()} over {expected_dark.name()} body")

    for live in ("#4a5c6e", "#3a4a5a"):
        live_colour = QColor(live)
        manager.set_color("surface.background", live_colour)
        _process(qapp)
        painted = content.grab().toImage().pixelColor(2, 2)
        assert _channel_diff(painted, live_colour) <= 8
        assert area.edge_fade_colour() == live_colour
        assert area._edge_fade is fade
        assert fade._colour == live_colour
        fade_pixel = _fade_pixel(dialog, area)
        assert _channel_diff(fade_pixel, live_colour) <= 8, (
            f"fade painted {fade_pixel.name()} after live token change, "
            f"expected {live_colour.name()}")

    manager.set_theme("light")
    expected_light = QColor("#f2f5fa")
    manager.set_color("surface.background", expected_light)
    _process(qapp)
    painted = content.grab().toImage().pixelColor(2, 2)
    assert _channel_diff(painted, expected_light) <= 8
    assert area.edge_fade_colour() == expected_light
    assert area._edge_fade is fade
    assert fade._colour == expected_light
    fade_pixel = _fade_pixel(dialog, area)
    assert _channel_diff(fade_pixel, expected_light) <= 8, (
        f"fade painted {fade_pixel.name()} in light theme, "
        f"expected {expected_light.name()}")


def test_content_painted_surface_colour_hook_wins_over_ancestor_and_palette(qapp):
    class _PaintedContent(QWidget):
        def painted_surface_colour(self):
            return QColor("#3c5a78")

    dialog = QDialog()
    dialog.resize(340, 240)
    palette = dialog.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#1f232a"))
    dialog.setPalette(palette)

    area = OverlayScrollArea(dialog, corner_radius=0)
    area.setGeometry(10, 10, 300, 200)
    content = _PaintedContent()
    content.setMinimumHeight(800)
    area.setWidget(content)
    dialog.show()
    _process(qapp)

    expected = QColor("#3c5a78")
    assert resolve_edge_fade_colour(area, content=content) == expected
    assert area.edge_fade_colour() == expected
    area.set_edge_fade_enabled(True)
    _process(qapp)
    assert area._edge_fade._colour == expected
    fade_pixel = _fade_pixel(dialog, area)
    assert _channel_diff(fade_pixel, expected) <= 8, (
        f"fade painted {fade_pixel.name()} over content surface {expected.name()}")


def test_explicit_overrides_win_over_panel_fill_content(qapp):
    dialog, area, _content = _panel_fill_area(
        qapp, body="document body", surface="#2c313c")

    area.set_edge_fade_colour(QColor("#abcdef"))
    assert area.edge_fade_colour() == QColor("#abcdef")
    area.set_edge_fade_colour(None)
    assert area.edge_fade_colour() == QColor("#2c313c")

    surface_area = SurfaceScrollArea(
        dialog, surface_token="dialog.background", fade_token="surface.background")
    surface_area.setGeometry(10, 10, 300, 200)
    body = Text("\n\n".join(["document body"] * 40), mode="rich")
    body.set_panel_fill(True)
    body.setMinimumHeight(800)
    surface_area.setWidget(body)
    _process(qapp)
    assert surface_area.edge_fade_colour() == QColor("#2c313c"), (
        "an explicit fade_token must win over the content's panel fill")

