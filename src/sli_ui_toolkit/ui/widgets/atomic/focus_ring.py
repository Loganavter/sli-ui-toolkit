"""One keyboard-focus ring for hand-painted atomic widgets.

A widget that owns its own ``paintEvent`` and has no layer pipeline (``Slider``,
``Switch``) and a layer-based widget that rings a sub-rect both share
:func:`paint_focus_ring_rect`, so the ring cannot drift on colour, thickness,
inset or antialiasing. ``paint_focus_ring`` keeps the widget-rect entry point.

Callers gate on ``widget._keyboard_focus and widget.hasFocus()`` — the modality
flag is set centrally in ``focusInEvent`` via
``sli_ui_toolkit.ui.managers.navigation_manager.resolve_keyboard_focus`` (input
device is the source of truth; the focus reason is only a hint), so a mouse
click never paints a ring.
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import UiScale
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import (
    crisp_stroke_rect,
    ensure_antialiasing,
    rounded_rect_path,
)
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    resolve_optional_token,
    resolve_token,
)


def paint_focus_ring_rect(
    widget: QWidget,
    painter: QPainter,
    rect: QRect | QRectF,
    *,
    corner_radius: float | None = None,
    theme_manager: ThemeManager | None = None,
) -> bool:
    """Draw the keyboard-focus ring around *rect* in *painter*'s coordinates.

    *widget* supplies the colour tokens; ``corner_radius=None`` makes the ring
    pill-shaped on the short axis; pass a number for a control that has its own
    corner radius. Returns False when the inset rect is empty.
    """
    factor = UiScale.get_instance().factor()
    thickness = max(1.0, 2.0 * factor)
    ring = crisp_stroke_rect(QRectF(rect), thickness)
    if ring.width() <= 0 or ring.height() <= 0:
        return False
    radius = (
        float(corner_radius)
        if corner_radius is not None
        else min(ring.width(), ring.height()) / 2.0
    )
    path = rounded_rect_path(ring, (radius, radius, radius, radius))
    # `focus.ring` first: a host may pin `accent` to its brand ink (RVE sets it white in the dark theme) and the ring
    # would then read as a white outline on a light card face. `accent` stays the fallback for a palette without the
    # token, so an existing host that never sets it keeps its look.
    ring_token = resolve_optional_token(widget, "focus.ring")
    color = QColor(ring_token if ring_token is not None else resolve_token(widget, "accent"))
    color.setAlpha(220)
    painter.save()
    try:
        ensure_antialiasing(painter)
        pen = QPen(color)
        pen.setWidthF(thickness)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
    finally:
        painter.restore()
    return True


def paint_focus_ring(
    widget: QWidget,
    painter: QPainter,
    theme_manager: ThemeManager | None = None,
    *,
    corner_radius: float | None = None,
) -> bool:
    """Draw the keyboard-focus ring around *widget*; True when it was drawn."""
    return paint_focus_ring_rect(
        widget,
        painter,
        widget.rect(),
        corner_radius=corner_radius,
        theme_manager=theme_manager,
    )
