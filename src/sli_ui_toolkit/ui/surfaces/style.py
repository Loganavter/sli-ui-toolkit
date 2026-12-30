"""Surface style API — per-instance panel fill / border / shadow overrides.

Same shape as Button's style_api.py: plain setters storing instance overrides,
``None`` falls back to the theme token. The actual painting lives on the
canonical :class:`SurfaceHost` (shadow/rounded clip/focus ring).
"""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor


class _FlyoutStyleApi:
    """Mixin: surface panel fill / border / shadow setters."""

    update: Any
    content_radius_px: Callable[[], int]
    _background_brush: QBrush | None
    _border_color_override: QColor | None
    _shadow_color: QColor | None

    def _apply_base_style(self):
        self.container.style().unpolish(self.container)
        self.container.style().polish(self.container)
        self.container.update()

    def set_background_brush(self, brush: QBrush | QColor | None) -> None:
        """Override the surface panel's fill (color, gradient or texture)."""
        self._background_brush = (
            QBrush(brush) if brush is not None and not isinstance(brush, QBrush) else brush
        )
        self.update()

    def background_brush(self) -> QBrush | None:
        return self._background_brush

    def set_border_color(self, color: QColor | None) -> None:
        """Override the panel's stroke color; ``None`` restores ``flyout.border``."""
        self._border_color_override = QColor(color) if color is not None else None
        self.update()

    def border_color(self) -> QColor | None:
        return self._border_color_override

    def set_shadow_color(self, color: QColor | None) -> None:
        """Tint the drop shadow (e.g. an accent-colored glow)."""
        self._shadow_color = QColor(color) if color is not None else None
        self.update()

    def shadow_color(self) -> QColor | None:
        return self._shadow_color
