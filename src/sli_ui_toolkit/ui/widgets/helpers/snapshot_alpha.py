"""Generic snapshot compositing helpers.

SnapshotAlphaOverlay composites a pre-rendered pixmap at an opacity, for
fading a whole widget subtree without a per-frame graphics effect.
render_widget_snapshot renders a widget subtree into a DPR-tagged pixmap
without the window background, on an optional explicit fill colour.

Callers own visibility: a hidden child is not painted by QWidget.render(), so
callers that need hidden content in the snapshot must show it before rendering
and restore its previous visibility afterwards (the tile deck keeps that
show/restore workaround locally).

Provenance: extracted from the tile deck's panel snapshot and body grab
(2026-12-29).
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPoint, QPointF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap, QRegion
from PySide6.QtWidgets import QWidget

__all__ = ["SnapshotAlphaOverlay", "render_widget_snapshot"]


class SnapshotAlphaOverlay(QWidget):
    """Paint one snapshot pixmap at an opacity over the parent widget."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._pixmap = QPixmap()
        self._alpha = 1.0

    def set_frame(self, pixmap: QPixmap, alpha: float) -> None:
        self._pixmap = pixmap
        self._alpha = max(0.0, min(1.0, float(alpha)))
        self.update()

    def set_alpha(self, alpha: float) -> None:
        alpha = max(0.0, min(1.0, float(alpha)))
        if alpha == self._alpha:
            return
        self._alpha = alpha
        self.update()

    def alpha(self) -> float:
        return self._alpha

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._pixmap.isNull() or self._alpha <= 0.0:
            return
        painter = QPainter(self)
        painter.setOpacity(self._alpha)
        if self._pixmap.deviceIndependentSize().toSize() == self.size():
            painter.drawPixmap(QPointF(0.0, 0.0), self._pixmap)
        else:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawPixmap(self.rect(), self._pixmap, self._pixmap.rect())
        painter.end()


def render_widget_snapshot(
    widget: QWidget,
    *,
    logical_size: QSize,
    dpr: float,
    fill: QColor | None = None,
) -> QPixmap:
    """Render a widget subtree into a DPR-tagged pixmap.

    Returns a null pixmap for a non-positive logical size or a non-positive or
    non-finite dpr. The pixmap is allocated in device pixels, tagged with dpr,
    filled with fill (or left transparent when fill is None), and rendered with
    DrawChildren only so no palette or window background is painted. Callers
    handle any visibility changes needed before/after rendering.
    """
    width = logical_size.width()
    height = logical_size.height()
    if width <= 0 or height <= 0:
        return QPixmap()
    ratio = float(dpr)
    if not math.isfinite(ratio) or ratio <= 0.0:
        return QPixmap()
    frame = QPixmap(int(round(width * ratio)), int(round(height * ratio)))
    frame.setDevicePixelRatio(ratio)
    frame.fill(fill if fill is not None else QColor(Qt.GlobalColor.transparent))
    painter = QPainter(frame)
    widget.render(painter, QPoint(0, 0), QRegion(), QWidget.RenderFlag.DrawChildren)
    painter.end()
    return frame
