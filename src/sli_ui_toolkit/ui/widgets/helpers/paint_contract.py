"""Canonical paint-boundary helpers for rounded shapes and crisp lines.

Three rules recur in every custom painter and were re-derived per widget:

* design-px corner radii resolve through ``UiScale`` at the paint/layout
  boundary, and an explicit ``0`` corner stays square (``scaled_px`` clamps
  to at least 1, which turns a square corner into a 1 px rounding);
* a rounded ``QPainterPath`` clip or stroke must enable ``Antialiasing`` before
  the path is applied;
* a 1-device-pixel hairline is a strip of ``1 / dpr`` logical px, snapped to
  the device grid, and a stroke centred on a rectangle uses half a pen width
  of inset so the edge lands on whole device pixels.

See ``docs/dev/ROUNDED_AA_CONTRACT.md`` for the full contract.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath

from sli_ui_toolkit.ui.managers.ui_scale import scaled_px

__all__ = [
    "CornerRadii",
    "crisp_stroke_rect",
    "ensure_antialiasing",
    "hairline_rect",
    "rounded_rect_path",
    "scaled_corner_radii",
    "scaled_radius",
    "set_rounded_clip",
]

CornerRadii = tuple[float, float, float, float]


def scaled_radius(value: int | float, *, factor: float | None = None) -> int:
    """Resolve a design-px radius to rendered px, keeping ``0`` as ``0``."""
    numeric = float(value)
    if numeric <= 0.0:
        return 0
    if factor is not None:
        return max(1, int(round(numeric * factor)))
    return scaled_px(numeric)


def scaled_corner_radii(
    radii: tuple[int | float, int | float, int | float, int | float],
    *,
    factor: float | None = None,
) -> tuple[int, int, int, int]:
    """Resolve per-corner design-px radii; each ``0`` corner stays ``0``."""
    if factor is None:
        values = tuple(0 if float(r) <= 0.0 else scaled_px(r) for r in radii)
    else:
        values = tuple(
            0 if float(r) <= 0.0 else max(1, int(round(float(r) * factor)))
            for r in radii
        )
    return (values[0], values[1], values[2], values[3])


def _clamp_radii(rect: QRectF, radii: CornerRadii) -> tuple[float, float, float, float]:
    max_r = min(rect.width(), rect.height()) / 2.0
    tl, tr, br, bl = (max(0.0, float(r)) for r in radii)
    return (min(tl, max_r), min(tr, max_r), min(br, max_r), min(bl, max_r))


def rounded_rect_path(rect: QRectF, radii: CornerRadii) -> QPainterPath:
    """Build a closed path representing a rectangle with per-corner radii.

    Order: (top-left, top-right, bottom-right, bottom-left), clockwise.
    Identical pixel output to ``QPainter.drawRoundedRect`` when all four
    corners are equal and each radius is at most ``min(width, height) / 2``;
    for oversized radii Qt clamps elliptically while this helper clamps both
    axes to the shorter half-side (see ``docs/dev/ROUNDED_AA_CONTRACT.md`` §I).
    """
    tl, tr, br, bl = _clamp_radii(rect, radii)
    path = QPainterPath()
    path.moveTo(rect.left() + tl, rect.top())
    path.lineTo(rect.right() - tr, rect.top())
    if tr > 0:
        path.arcTo(rect.right() - 2 * tr, rect.top(), 2 * tr, 2 * tr, 90.0, -90.0)
    path.lineTo(rect.right(), rect.bottom() - br)
    if br > 0:
        path.arcTo(rect.right() - 2 * br, rect.bottom() - 2 * br, 2 * br, 2 * br, 0.0, -90.0)
    path.lineTo(rect.left() + bl, rect.bottom())
    if bl > 0:
        path.arcTo(rect.left(), rect.bottom() - 2 * bl, 2 * bl, 2 * bl, 270.0, -90.0)
    path.lineTo(rect.left(), rect.top() + tl)
    if tl > 0:
        path.arcTo(rect.left(), rect.top(), 2 * tl, 2 * tl, 180.0, -90.0)
    path.closeSubpath()
    return path


def ensure_antialiasing(painter: QPainter) -> None:
    """Enable AA before a rounded path clip or stroke is applied."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)


def set_rounded_clip(
    painter: QPainter,
    path: QPainterPath,
    *,
    operation: Qt.ClipOperation = Qt.ClipOperation.ReplaceClip,
) -> None:
    """Apply *path* as a rounded clip with antialiasing already enabled."""
    ensure_antialiasing(painter)
    painter.setClipPath(path, operation)


def crisp_stroke_rect(rect: QRectF, pen_width: float = 1.0) -> QRectF:
    """Inset *rect* by half a pen width so a centred stroke lands on whole pixels."""
    inset = max(0.0, float(pen_width)) / 2.0
    return QRectF(rect).adjusted(inset, inset, -inset, -inset)


def hairline_rect(
    *, extents: float, length: float, dpr: float, vertical: bool
) -> QRectF:
    """One *device* px thick strip, centred across *extents*, snapped to the
    device grid.

    A 1-``logical``-px pen at a fractional ratio (125 % / 150 %) straddles
    two device columns and rasterizes as a blurred two-column band — the
    divider then reads as a thicker line that merges with the group border
    next to it. A strip of ``1 / dpr`` logical px whose leading edge is a
    whole number of device px covers exactly one device column, whatever
    the ratio. ``vertical`` says which axis the strip runs along (a vertical
    line in a horizontal splitter's handle).
    """
    ratio = dpr if dpr > 0.0 else 1.0
    thickness = 1.0 / ratio
    center = extents / 2.0
    # floor to the device grid; the epsilon keeps an exact device boundary
    # (e.g. 4.5 * 1.25/1.25) from landing a column early on float error.
    leading_device = math.floor((center - thickness / 2.0) * ratio + 1e-9)
    leading = leading_device / ratio
    if vertical:
        return QRectF(leading, 0.0, thickness, length)
    return QRectF(0.0, leading, length, thickness)
