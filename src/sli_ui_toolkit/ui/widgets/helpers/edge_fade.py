"""Shared clipped-edge fade helper: colour derivation, ramp height and ramp paint.

Two painted surfaces show the same clipped-edge cue - the scroll area's
overlay ramp (``OverlayScrollArea``) and the painted ``ConsoleView`` - and
both used to own a copy of the ramp arithmetic and a fixed 24 px height.
This module is the single implementation they share:

* ``resolve_edge_fade_colour`` answers the colour the content sits on:
  an explicit host override first, then the host's own painted surface or
  surface token, then the hosted content's own painted surface (a custom
  ``painted_surface_colour()`` hook or a ``Text(panel_fill=True)`` body),
  then the nearest ancestor that paints a surface (a ``SurfacePanel``
  token, a custom widget's ``painted_surface_colour()`` hook, a
  token-painted scroll area, a ``Text(panel_fill=True)`` body), and only
  then the widget's palette Window role.  The hook is what lets a
  transparent body over a painted plate (the queue table's scrolling body
  over the table's rounded plate) restate automatically on a theme switch
  without the host threading a colour down.
* ``edge_fade_ramp_height`` derives the ramp thickness from the painted
  line height (font metrics of the content, or an explicit
  ``edge_fade_line_height`` hook) with a design-px cap resolved through
  ``UiScale``; the caller still clamps it to the real hidden overflow.
* ``paint_edge_fade_ramps`` paints the top/bottom solid-to-clear linear
  ramps in one place, so the two widgets cannot drift in alpha or geometry.
"""

from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPalette
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import resolve_optional_token

#: Design-px cap for the ramp. The ramp covers about a line and a half of
#: the content at the current scale/metrics; the cap keeps a huge font or
#: scale from washing a large part of the viewport.
EDGE_FADE_MAX_HEIGHT = 24

#: A ramp of one and a half painted lines reads as the content fading out.
EDGE_FADE_LINE_FACTOR = 1.5

#: Hidden pixels below this are layout rounding, not content continuing
#: past the edge (mirrors the scroll area's gate).
EDGE_FADE_MIN_OVERFLOW = 4


def _valid_colour(value: Any) -> QColor | None:
    if value is None:
        return None
    try:
        colour = QColor(value)
    except Exception:
        return None
    return colour if colour.isValid() else None


def _token_colour(token: Any, widget: QWidget | None = None) -> QColor | None:
    if not token or not isinstance(token, str):
        return None
    try:
        colour = resolve_optional_token(widget, token)
    except Exception:
        colour = None
    return _valid_colour(colour)


def edge_fade_line_height(widget: QWidget | None, content: QWidget | None = None) -> float:
    """The content's painted line height in px, used to size the ramp.

    A host/content may expose ``edge_fade_line_height`` (callable or number)
    to state its own metric - a row grid knows its row height, a console
    knows its font line spacing. Otherwise the content widget's font
    metrics answer, then the host's, and finally the design cap.
    """
    for candidate in (content, widget):
        if candidate is None:
            continue
        hook = getattr(candidate, "edge_fade_line_height", None)
        if hook is not None:
            try:
                value = hook() if callable(hook) else hook
                value = float(value)
                if math.isfinite(value) and value > 0.0:
                    return value
            except Exception:
                pass
        try:
            value = float(candidate.fontMetrics().lineSpacing())
        except Exception:
            continue
        if math.isfinite(value) and value > 0.0:
            return value
    return float(EDGE_FADE_MAX_HEIGHT)


def edge_fade_ramp_height(line_height: float | int | None) -> int:
    """Dynamic ramp height (px) for a painted line height, capped at scaled design px.

    The line height is already in rendered px; the cap is design px resolved
    through ``UiScale`` so a scaled UI gets a proportionally taller cap while
    the line-derived value follows the content's own metrics.
    """
    try:
        line = float(line_height)  # type: ignore[arg-type]
    except Exception:
        line = float(EDGE_FADE_MAX_HEIGHT)
    if not math.isfinite(line) or line <= 0.0:
        line = float(EDGE_FADE_MAX_HEIGHT)
    cap = max(1, int(scaled_px(EDGE_FADE_MAX_HEIGHT)))
    derived = int(round(line * EDGE_FADE_LINE_FACTOR))
    return max(1, min(cap, derived))


def _call_painted_colour(widget: Any) -> QColor | None:
    getter = getattr(widget, "painted_surface_colour", None)
    if not callable(getter):
        return None
    try:
        return _valid_colour(getter())
    except Exception:
        return None


def _own_surface_token(widget: Any) -> str | None:
    token = getattr(widget, "_surface_token", None)
    if isinstance(token, str) and token:
        return token
    getter = getattr(widget, "background_token", None)
    if callable(getter):
        try:
            token = getter()
        except Exception:
            token = None
        if isinstance(token, str) and token:
            return token
    return None


def _panel_fill_colour(widget: Any) -> QColor | None:
    try:
        enabled = getattr(widget, "panel_fill", False)
        if callable(enabled):
            enabled = enabled()
        if not bool(enabled):
            return None
        getter = getattr(widget, "_panel_color", None)
        if callable(getter):
            return _valid_colour(getter())
    except Exception:
        return None
    return None


def _palette_painted_colour(node: QWidget) -> QColor | None:
    """The palette colour *node* actually fills itself with, or ``None``.

    A transparent container does not paint its palette at all; its reset
    ``Window`` role must not override a gray surface painted by an ancestor
    (a styled/top-level dialog or an auto-filling widget). ``backgroundRole``
    is the role Qt fills for an auto-filling widget, not always ``Window``.
    """
    try:
        auto_fill = bool(node.autoFillBackground())
        styled = bool(node.testAttribute(Qt.WidgetAttribute.WA_StyledBackground))
        top_level = bool(node.isWindow())
    except Exception:
        return None
    if not (auto_fill or styled or top_level):
        return None
    try:
        palette = node.palette()
        if auto_fill or styled:
            colour = _valid_colour(palette.color(node.backgroundRole()))
            if colour is not None and colour.alpha() > 0:
                return colour
        colour = _valid_colour(palette.color(QPalette.ColorRole.Window))
        if colour is not None and colour.alpha() > 0:
            return colour
    except Exception:
        return None
    return None


def resolve_edge_fade_colour(
    host: QWidget,
    *,
    override: Any = None,
    token: str | None = None,
    content: QWidget | None = None,
) -> QColor:
    """Resolve the ramp colour from the surface the content actually sits on.

    Order:
    1. explicit colour override (``set_edge_fade_colour``);
    2. an explicit host token (``fade_token`` escape hatch);
    3. a colour the host itself paints (``painted_surface_colour()``);
    4. the host's own surface token (``_surface_token`` / ``background_token()``);
    5. the hosted content's own painted surface: its
       ``painted_surface_colour()`` or a ``Text(panel_fill=True)`` body's
       live panel colour (a transparent content falls through);
    6. the nearest ancestor that paints a surface: its actual
       ``painted_surface_colour()``, its token-painted plate, or a
       ``Text(panel_fill=True)`` body's surface;
    7. the palette colour of the nearest ancestor that actually paints a
       background (auto-fill, styled background, or top-level window), using
       its ``backgroundRole``; a transparent child's reset palette does not
       override it. The theme's ``surface.background`` is the last resort.
    """
    colour = _valid_colour(override)
    if colour is not None:
        return colour
    colour = _token_colour(token, host)
    if colour is not None:
        return colour
    colour = _call_painted_colour(host)
    if colour is not None:
        return colour
    colour = _token_colour(_own_surface_token(host), host)
    if colour is not None:
        return colour
    if content is None:
        getter = getattr(host, "widget", None)
        if callable(getter):
            try:
                content = getter()
            except Exception:
                content = None
    colour = _call_painted_colour(content)
    if colour is not None:
        return colour
    colour = _panel_fill_colour(content)
    if colour is not None:
        return colour

    parent = host.parentWidget() if isinstance(host, QWidget) else None
    while parent is not None:
        colour = _call_painted_colour(parent)
        if colour is not None:
            return colour
        colour = _token_colour(_own_surface_token(parent), parent)
        if colour is not None:
            return colour
        colour = _panel_fill_colour(parent)
        if colour is not None:
            return colour
        parent = parent.parentWidget()

    # Palette fallback: a palette-only host paints its palette background
    # role. Skip transparent children whose palette the style/QSS may have
    # reset, so their darker Window role cannot override a painted ancestor
    # (a styled/top-level dialog's gray surface, an auto-filling plate).
    if isinstance(host, QWidget):
        first_colour: QColor | None = None
        node: QWidget | None = host
        while node is not None:
            try:
                colour = _valid_colour(node.palette().color(QPalette.ColorRole.Window))
            except Exception:
                colour = None
            if first_colour is None and colour is not None:
                first_colour = colour
            painted = _palette_painted_colour(node)
            if painted is not None:
                return painted
            node = node.parentWidget()
        if first_colour is not None:
            return first_colour
    colour = _token_colour("surface.background", host)
    if colour is not None:
        return colour
    return QColor("#000000")


def paint_edge_fade_ramps(
    painter: QPainter,
    *,
    width: float,
    height: float,
    colour: QColor | str,
    top_height: float | int,
    bottom_height: float | int,
) -> None:
    """Paint the top/bottom solid-to-clear ramps in one shared implementation."""
    base = QColor(colour)
    if not base.isValid():
        return
    solid = QColor(base)
    solid.setAlpha(255)
    clear = QColor(base)
    clear.setAlpha(0)
    width = float(width)
    height = float(height)
    top = max(0.0, min(float(top_height), height))
    bottom = max(0.0, min(float(bottom_height), height))
    if top > 0.0:
        gradient = QLinearGradient(0.0, 0.0, 0.0, top)
        gradient.setColorAt(0.0, solid)
        gradient.setColorAt(1.0, clear)
        painter.fillRect(QRectF(0.0, 0.0, width, top), gradient)
    if bottom > 0.0:
        gradient = QLinearGradient(0.0, height - bottom, 0.0, height)
        gradient.setColorAt(0.0, clear)
        gradient.setColorAt(1.0, solid)
        painter.fillRect(QRectF(0.0, height - bottom, width, bottom), gradient)


def enable_edge_fade(
    widget: Any,
    enabled: bool = True,
    *,
    colour: Any = None,
    token: str | None = None,
) -> Any:
    """Standard host entry point: turn on the clipped-edge fade on either surface.

    Works on ``OverlayScrollArea`` / ``SurfaceScrollArea`` and ``ConsoleView``
    (both own ``set_edge_fade_enabled``); an optional explicit colour/token is
    the host escape hatch, ``None`` leaves the automatic surface derivation in
    charge.
    """
    setter = getattr(widget, "set_edge_fade_enabled", None)
    if not callable(setter):
        raise TypeError(
            f"{type(widget).__name__} has no edge-fade surface "
            "(expected OverlayScrollArea or ConsoleView)"
        )
    setter(bool(enabled))
    if token is not None:
        set_token = getattr(widget, "set_fade_token", None)
        if callable(set_token):
            set_token(token)
        else:
            set_colour = getattr(widget, "set_edge_fade_colour", None)
            if callable(set_colour):
                set_colour(_token_colour(token, widget))
    if colour is not None:
        set_colour = getattr(widget, "set_edge_fade_colour", None)
        if callable(set_colour):
            set_colour(colour)
    return widget


def apply_edge_fades(root: QWidget, *, colour: Any = None, token: str | None = None) -> int:
    """Enable the edge fade on every clipped-edge surface under ``root`` once.

    One walk for a window or dialog: every ``OverlayScrollArea`` (including
    ``SurfaceScrollArea``) and painted ``ConsoleView`` gets the automatic
    surface-derived ramp.  Idempotent; returns how many were enabled.
    """
    from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import OverlayScrollArea
    from sli_ui_toolkit.ui.widgets.composite.console_view import ConsoleView

    enabled = 0
    seen: set[int] = set()
    for area in root.findChildren(OverlayScrollArea):
        seen.add(id(area))
        if area.edge_fade_enabled():
            continue
        enable_edge_fade(area, True, colour=colour, token=token)
        enabled += 1
    for console in root.findChildren(ConsoleView):
        if id(console) in seen or console.edge_fade_enabled():
            continue
        enable_edge_fade(console, True, colour=colour, token=token)
        enabled += 1
    return enabled


__all__ = [
    "EDGE_FADE_LINE_FACTOR",
    "EDGE_FADE_MAX_HEIGHT",
    "EDGE_FADE_MIN_OVERFLOW",
    "apply_edge_fades",
    "edge_fade_line_height",
    "edge_fade_ramp_height",
    "enable_edge_fade",
    "paint_edge_fade_ramps",
    "resolve_edge_fade_colour",
]
