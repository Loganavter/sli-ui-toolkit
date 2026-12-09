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


def icon_stroke_width() -> float | None:
    """The weight in force. A re-exported CONSTANT would be a snapshot of the import, not this value."""
    return ICON_STROKE_WIDTH


def set_icon_stroke_width(width: float | None) -> None:
    """State the glyph weight for the whole process and drop the caches that were built with the old one."""
    global ICON_STROKE_WIDTH
    ICON_STROKE_WIDTH = None if width is None else float(width)
    from sli_ui_toolkit.ui.services import icon_service

    icon_service.invalidate_all()


def weighted_svg(path: str) -> QByteArray:
    """The file's bytes with every `stroke-width` set to :data:`ICON_STROKE_WIDTH` (or `None` when unreadable)."""
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return QByteArray()
    if not data:
        return QByteArray()
    if ICON_STROKE_WIDTH is None:
        return QByteArray(data)
    text = _STROKE.sub(f'stroke-width="{ICON_STROKE_WIDTH:g}"', data.decode("utf-8", "replace"))
    return QByteArray(text.encode("utf-8"))


class SvgIconEngine(QIconEngine):
    """A vector icon painted from weighted SVG bytes, at the size the painter asks for."""

    def __init__(self, data: QByteArray) -> None:
        super().__init__()
        self._data = data

    def clone(self) -> "SvgIconEngine":  # noqa: D401 - Qt's name for it
        return SvgIconEngine(self._data)

    def _renderer(self):
        from PySide6.QtSvg import QSvgRenderer

        return QSvgRenderer(self._data)

    def pixmap(self, size: QSize, mode, state) -> QPixmap:  # noqa: N802 - Qt API
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.transparent)
        renderer = self._renderer()
        if not renderer.isValid():
            return pixmap
        painter = QPainter(pixmap)
        try:
            renderer.render(painter, QRectF(0, 0, size.width(), size.height()))
        finally:
            painter.end()
        return pixmap

    def paint(self, painter: QPainter, rect, mode, state) -> None:  # noqa: N802 - Qt API
        renderer = self._renderer()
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
