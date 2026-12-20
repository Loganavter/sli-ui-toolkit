"""An SVG icon whose stroke WEIGHT is a setting, not a property of the file.

Why: the toolkit ships 42 glyphs with four different weights (38 at `2`, four at `2.6`, two at `1.8`, two at `1`) and a
host's own set is drawn at a fifth. A window built from both reads as "half the icons are thinner" - which is what the
owner reported (2026-12-09). Qt's `QSvgRenderer` has no stroke knob, so the only place to state the weight is the SVG
text itself: this engine rewrites `stroke-width` on the way in and renders the result at whatever size the painter asks
for, so one setting covers every glyph from every set.

Keep the SVG vector: a pixmap built once is answered to every size request and the glyph goes blurry at 1.5x/2.0 exactly
where the app works (`src/ui/icons.py` had to make the same move for the same reason).
"""

from __future__ import annotations

import re

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QIconEngine, QPainter, QPixmap

_STROKE = re.compile(r'stroke-width="[0-9.]+"')

#: The weight every glyph from this process is drawn at, in the SVG's own units, or `None` to keep each file's value.
#: A host states it once (`set_icon_stroke_width`) instead of editing its icon set, and the toolkit's own set follows
#: the same number.
ICON_STROKE_WIDTH: float | None = None

#: Smallest physical stroke (device pixels) the SVG renderer should draw. The toolkit was designed/tested on Wayland
#: at 125-200% scaling, where a 16-20 logical px glyph rasterizes at 20-40 physical px and a 1.0-unit stroke stays
#: visible. At Windows 100% (DPR 1) the same glyph is 16-20 physical px, so 1.0 unit becomes 0.67-0.83 px and Qt's
#: SVG antialiasing fades it to pale grey. Keep the host's stated weight on high-DPI, but raise it optically only
#: when the physical raster is too small (never past the shipped Feather 2.0).
ICON_MIN_PHYSICAL_STROKE_PX = 1.3
_ICON_VIEWBOX_UNITS = 24.0


def icon_stroke_width() -> float | None:
    """The weight in force. A re-exported CONSTANT would be a snapshot of the import, not this value."""
    return ICON_STROKE_WIDTH


def set_icon_stroke_width(width: float | None) -> None:
    """State the glyph weight for the whole process and drop the caches that were built with the old one."""
    global ICON_STROKE_WIDTH
    ICON_STROKE_WIDTH = None if width is None else float(width)
    from sli_ui_toolkit.ui.services import icon_service

    icon_service.invalidate_all()


def stroke_width_for_size(rendered_px: float | None) -> float | None:
    """Design-unit stroke for an icon rasterized at *rendered_px* physical pixels; `None` keeps the file's own."""
    base = ICON_STROKE_WIDTH
    if base is None:
        return None
    try:
        px = float(rendered_px) if rendered_px is not None else 0.0
    except (TypeError, ValueError):
        px = 0.0
    if px <= 0.0:
        return float(base)
    optical = ICON_MIN_PHYSICAL_STROKE_PX * _ICON_VIEWBOX_UNITS / px
    return max(float(base), min(2.0, optical))


def _rewrite_stroke(data: bytes, stroke: float | None) -> QByteArray:
    if stroke is None:
        return QByteArray(data)
    text = _STROKE.sub(f'stroke-width="{stroke:.3f}"', data.decode("utf-8", "replace"))
    return QByteArray(text.encode("utf-8"))


def weighted_svg(path: str, *, rendered_px: float | None = None) -> QByteArray:
    """The file's bytes with every `stroke-width` set to :func:`stroke_width_for_size` (or `None` when unreadable)."""
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return QByteArray()
    if not data:
        return QByteArray()
    return _rewrite_stroke(data, stroke_width_for_size(rendered_px))


class SvgIconEngine(QIconEngine):
    """A vector icon painted from weighted SVG bytes, at the size the painter asks for."""

    def __init__(self, data: QByteArray) -> None:
        super().__init__()
        self._data = bytes(data)

    def clone(self) -> "SvgIconEngine":  # noqa: D401 - Qt's name for it
        return SvgIconEngine(QByteArray(self._data))

    def _renderer(self, rendered_px: float | None = None):
        from PySide6.QtSvg import QSvgRenderer

        return QSvgRenderer(_rewrite_stroke(self._data, stroke_width_for_size(rendered_px)))

    def pixmap(self, size: QSize, mode, state) -> QPixmap:  # noqa: N802 - Qt API
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.transparent)
        renderer = self._renderer(min(size.width(), size.height()))
        if not renderer.isValid():
            return pixmap
        painter = QPainter(pixmap)
        try:
            renderer.render(painter, QRectF(0, 0, size.width(), size.height()))
        finally:
            painter.end()
        return pixmap

    def paint(self, painter: QPainter, rect, mode, state) -> None:  # noqa: N802 - Qt API
        device = painter.device()
        ratio = float(device.devicePixelRatioF()) if device is not None else 1.0
        rendered_px = min(rect.width(), rect.height()) * ratio if hasattr(rect, "width") else None
        renderer = self._renderer(rendered_px)
        if renderer.isValid():
            renderer.render(painter, QRectF(rect))


def weighted_icon(path: str) -> QIcon:
    """A `QIcon` for `path`: a vector engine when a weight is stated, the plain file icon otherwise."""
    if ICON_STROKE_WIDTH is None:
        return QIcon(path)
    data = weighted_svg(path)
    if data.isEmpty():
        return QIcon(path)
    return QIcon(SvgIconEngine(data))
