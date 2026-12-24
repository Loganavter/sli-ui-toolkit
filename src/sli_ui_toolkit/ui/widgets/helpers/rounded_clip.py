"""Rounded clipping for flyout / menu content areas."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QGraphicsEffect

from sli_ui_toolkit.ui.widgets.helpers.paint_contract import (
    rounded_rect_path,
    set_rounded_clip,
)


class RoundedClipEffect(QGraphicsEffect):
    """Clip a widget subtree to a rounded rectangle (antialiased)."""

    def __init__(self, radius: float, parent=None):
        super().__init__(parent)
        self._radius = float(radius)

    def set_radius(self, radius: float) -> None:
        self._radius = float(radius)

    def radius(self) -> float:
        return self._radius

    def draw(self, painter: QPainter) -> None:
        src = self.sourceBoundingRect()
        if src.isEmpty():
            return
        clip = rounded_rect_path(src, (self._radius,) * 4)
        painter.save()
        set_rounded_clip(painter, clip, operation=Qt.ClipOperation.IntersectClip)
        self.drawSource(painter)
        painter.restore()
