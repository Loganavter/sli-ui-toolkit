"""Shared pointer-cursor policy for the painted text surfaces.

Every surface answers the pointer from the same hit-test vocabulary: links
and pictures are a pointing hand, glyphs under the pointer are an I-beam when
the surface promises text interaction, and empty space is the arrow.
``HoverCursor`` owns the single cached shape and the last inside pointer
point, so hover moves, selection drags, leave, and mode or editing toggles
all reset through one path instead of private per-surface fields.
"""

from __future__ import annotations

from enum import Enum
from typing import Callable

from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QWidget

from .layout.hit_test import hit_test_link, hit_test_pixmap, hit_test_text_offset
from .layout.types import LayoutResult


class CursorTarget(Enum):
    """Hit-test answer that decides the pointer shape."""

    EMPTY = "empty"
    GLYPH = "glyph"
    LINK = "link"
    PIXMAP = "pixmap"


def cursor_shape(
    target: CursorTarget, *, glyph_ibeam: bool = True
) -> Qt.CursorShape:
    """Map a hit-test target to the widget cursor shape.

    ``glyph_ibeam`` is the surface's promise to place an I-beam over glyphs:
    read-only document surfaces always do, code mode only while editing.
    Links and pictures are a hand regardless of editing state.
    """
    if target in (CursorTarget.LINK, CursorTarget.PIXMAP):
        return Qt.CursorShape.PointingHandCursor
    if target is CursorTarget.GLYPH and glyph_ibeam:
        return Qt.CursorShape.IBeamCursor
    return Qt.CursorShape.ArrowCursor


def document_cursor_target(
    layout: LayoutResult | None, pos: QPointF
) -> CursorTarget:
    """Strict document hit-test: link or picture first, then glyphs, else empty."""
    if layout is None:
        return CursorTarget.EMPTY
    if hit_test_link(layout, pos) is not None:
        return CursorTarget.LINK
    if hit_test_pixmap(layout, pos) is not None:
        return CursorTarget.PIXMAP
    if hit_test_text_offset(layout, pos) is not None:
        return CursorTarget.GLYPH
    return CursorTarget.EMPTY


class HoverCursor:
    """One widget's hover cursor state: shape cache plus last inside point."""

    def __init__(self) -> None:
        self._shape: Qt.CursorShape | None = None
        self._point: QPointF | None = None

    @property
    def shape(self) -> Qt.CursorShape | None:
        return self._shape

    @property
    def point(self) -> QPointF | None:
        return self._point

    def move(
        self,
        widget: QWidget,
        point: QPointF,
        target: CursorTarget,
        *,
        glyph_ibeam: bool = True,
    ) -> None:
        self._point = QPointF(point)
        self._apply(widget, cursor_shape(target, glyph_ibeam=glyph_ibeam))

    def refresh(
        self,
        widget: QWidget,
        target_at: Callable[[QPointF], CursorTarget],
        *,
        glyph_ibeam: bool = True,
    ) -> None:
        """Recompute from the last inside point after a mode or editing change."""
        if self._point is None:
            self._apply(widget, Qt.CursorShape.ArrowCursor)
            return
        self._apply(
            widget, cursor_shape(target_at(self._point), glyph_ibeam=glyph_ibeam)
        )

    def reset(self, widget: QWidget) -> None:
        """Pointer left: drop hover state and state the mode default explicitly."""
        self._point = None
        self._apply(widget, Qt.CursorShape.ArrowCursor)

    def _apply(self, widget: QWidget, shape: Qt.CursorShape) -> None:
        if self._shape == shape and widget.cursor().shape() == shape:
            return
        self._shape = shape
        widget.setCursor(shape)
