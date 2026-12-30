"""Placement data for canonical surfaces.

:class:`SurfaceAnchor` describes *what* a surface is anchored to (a widget, a
global cursor position or an explicit rect override) and *how* it should be
placed relative to it (:class:`SurfacePlacement`). It is pure data; the single
placement implementation lives in :mod:`sli_ui_toolkit.ui.surfaces.placement`
and reuses :mod:`sli_ui_toolkit.ui.in_window_surface` helpers.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QPoint, QRect, QSize
from PySide6.QtWidgets import QWidget


@dataclass(frozen=True, slots=True)
class SurfacePlacement:
    """Named-point alignment plus legacy ``position=`` fallback."""

    anchor_point: str = "bottom-center"
    flyout_point: str = "top-center"
    position: str | None = None
    offset: int = 5
    margin: int = 0
    allow_resize: bool = False
    cursor_offset: tuple[int, int] | None = None
    flip: bool = False
    plate_inset: int = 0


@dataclass(frozen=True, slots=True)
class SurfaceAnchor:
    """Where a surface attaches and how the placement pass resolves it."""

    widget: QWidget | None = None
    global_pos: QPoint | None = None
    rect_override: QRect | None = None
    placement: SurfacePlacement = field(default_factory=SurfacePlacement)
    size_override: QSize | None = None

    @classmethod
    def for_widget(
        cls,
        widget: QWidget,
        *,
        anchor_point: str = "bottom-center",
        flyout_point: str = "top-center",
        position: str | None = None,
        offset: int = 5,
        margin: int = 0,
        allow_resize: bool = False,
    ) -> "SurfaceAnchor":
        return cls(
            widget=widget,
            placement=SurfacePlacement(
                anchor_point=anchor_point,
                flyout_point=flyout_point,
                position=position,
                offset=offset,
                margin=margin,
                allow_resize=allow_resize,
            ),
        )

    @classmethod
    def at_global(
        cls,
        pos: QPoint,
        *,
        margin: int = 0,
        cursor_offset: tuple[int, int] | None = None,
        flip: bool = False,
        plate_inset: int = 0,
    ) -> "SurfaceAnchor":
        return cls(
            global_pos=QPoint(pos),
            placement=SurfacePlacement(
                margin=margin,
                cursor_offset=cursor_offset,
                flip=flip,
                plate_inset=plate_inset,
            ),
        )

    @classmethod
    def at_rect(cls, rect: QRect, *, offset: int = 0) -> "SurfaceAnchor":
        return cls(
            rect_override=QRect(rect),
            placement=SurfacePlacement(position="bottom", offset=offset),
        )


__all__ = ["SurfaceAnchor", "SurfacePlacement"]
