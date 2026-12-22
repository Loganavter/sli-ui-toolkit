"""One keyboard-focus ring for hand-painted atomic widgets.

Layer-based widgets (`Button` and friends) get the ring from
``buttons/layers/focus.py``. A widget that owns its own ``paintEvent`` and has
no layer pipeline (``Slider``, ``Switch``) cannot attach that layer, and the
alternative — a second, private ring implementation per widget — is how the
two rings drift apart. Hence this one helper: same accent colour, alpha,
thickness and inset as ``FocusLayer``, pill-shaped by default (the short axis
rounded), or with an explicit corner radius for a widget that has one.

Callers gate on ``widget._keyboard_focus and widget.hasFocus()`` — the modality
flag is set centrally in ``focusInEvent`` via
``sli_ui_toolkit.ui.managers.navigation_manager.resolve_keyboard_focus`` (input
device is the source of truth; the focus reason is only a hint), so a mouse
click never paints a ring.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import UiScale
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import (
    crisp_stroke_rect,
    ensure_antialiasing,
)
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    resolve_optional_token,
    resolve_token,
)


def paint_focus_ring(
    widget: QWidget,
    painter: QPainter,
    theme_manager: ThemeManager | None = None,
    *,
    corner_radius: float | None = None,
) -> bool:
    """Draw the keyboard-focus ring around *widget*; True when it was drawn.

    ``corner_radius=None`` (default) makes the ring pill-shaped — fully rounded
    on the short axis, matching a control with no corner-radius concept of its
    own; pass a number for a control that has one.
    """
    theme = theme_manager or ThemeManager.get_instance()
    factor = UiScale.get_instance().factor()
    thickness = max(1.0, 2.0 * factor)
    ring = crisp_stroke_rect(QRectF(widget.rect()), thickness)
    if ring.width() <= 0 or ring.height() <= 0:
        return False
    radius = (
        float(corner_radius)
        if corner_radius is not None
        else min(ring.width(), ring.height()) / 2.0
    )
    path = QPainterPath()
    path.addRoundedRect(ring, radius, radius)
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
