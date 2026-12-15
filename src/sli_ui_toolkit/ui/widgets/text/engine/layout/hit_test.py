"""Pointer hit-testing on laid-out help document body."""

from __future__ import annotations

from PySide6.QtCore import QPointF

from sli_ui_toolkit.ui.widgets.text.engine.layout.coords import (
    fragment_layout_to_index,
    line_for_y,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.types import LayoutResult


def hit_test_text_offset(
    layout: LayoutResult,
    pos: QPointF,
) -> int | None:
    """Offset of the glyph under *pos*, or None on empty space.

    The text zone is where glyphs stand — not the fragment's full block
    width: past the last glyph (whitespace counts by its advance width),
    on an empty line, or below the content is a miss. Both document
    document surfaces (``Text``'s document mode) share this, so hover
    cursor and click selection behave identically everywhere.
    """
    for frag in layout.text_fragments:
        if not frag.rect.contains(pos):
            continue
        local = pos - frag.rect.topLeft()
        line = line_for_y(frag.layout, local.y())
        if line is None or not line.isValid():
            continue
        try:
            line_len = int(line.textLength())
        except Exception:
            line_len = 1
        if line_len <= 0:
            continue
        try:
            span_top = float(line.y())
            span_h = float(line.height())
        except Exception:
            span_top, span_h = 0.0, 0.0
        if span_h > 0 and not (span_top <= local.y() < span_top + span_h):
            continue
        try:
            end_x = float(line.naturalTextWidth())
        except Exception:
            end_x = None
        if end_x is not None and local.x() > end_x:
            continue
        rel = line.xToCursor(local.x())
        if isinstance(rel, tuple):
            rel = rel[0]
        if rel < 0:
            continue
        offset = fragment_layout_to_index(frag, rel)
        return max(frag.global_start, min(offset, frag.global_end))
    return None


def nearest_text_offset(layout: LayoutResult, pos: QPointF) -> int | None:
    """Text offset for a drag extension, clamped to the nearest glyph line.

    The strict hit-test above answers whether a glyph stands under the pointer
    (hover cursor, click placement). A drag gesture has a different job: once
    the press is anchored on text, crossing the spacing between two blocks or
    running past the end of a short line must keep extending to the nearest
    line boundary instead of freezing the selection mid-gesture. That is what
    lets a selection span separate heading blocks.
    """
    if not layout.text_fragments:
        return None
    strict = hit_test_text_offset(layout, pos)
    if strict is not None:
        return strict

    # Pick the fragment nearest to the pointer. A fragment whose vertical band
    # contains the pointer wins (past-the-end drags on that line); otherwise
    # the vertical gap is split between the blocks above and below it.
    best_fragment = None
    best_distance: tuple[float, float] | None = None
    for frag in layout.text_fragments:
        top, bottom = frag.rect.top(), frag.rect.bottom()
        if top <= pos.y() <= bottom:
            dy = 0.0
        else:
            dy = min(abs(pos.y() - top), abs(pos.y() - bottom))
        if frag.rect.left() <= pos.x() <= frag.rect.right():
            dx = 0.0
        else:
            dx = min(abs(pos.x() - frag.rect.left()), abs(pos.x() - frag.rect.right()))
        distance = (dy, dx)
        if best_distance is None or distance < best_distance:
            best_distance = distance
            best_fragment = frag
    assert best_fragment is not None

    # Between blocks the nearest fragment is on one side of the pointer: snap
    # to that block's edge, never to a character at the pointer's x (which
    # could collapse the selection back to its anchor).
    if pos.y() < best_fragment.rect.top():
        return best_fragment.global_start
    if pos.y() > best_fragment.rect.bottom():
        return best_fragment.global_end

    local = pos - best_fragment.rect.topLeft()
    line = line_for_y(best_fragment.layout, local.y())
    if line is None or not line.isValid():
        return best_fragment.global_start
    try:
        end_x = float(line.naturalTextWidth())
    except Exception:
        end_x = float(best_fragment.rect.width())
    local_x = max(0.0, min(float(local.x()), max(0.0, end_x)))
    rel = line.xToCursor(local_x)
    if isinstance(rel, tuple):
        rel = rel[0]
    offset = fragment_layout_to_index(best_fragment, max(0, int(rel)))
    return max(best_fragment.global_start, min(offset, best_fragment.global_end))


def hit_test_link(layout: LayoutResult, pos: QPointF) -> str | None:
    for frag in layout.text_fragments:
        if not frag.rect.contains(pos):
            continue
        local = pos - frag.rect.topLeft()
        for link in frag.links:
            if link.rect.contains(local):
                return link.href
    return None


def hit_test_pixmap(layout: LayoutResult, pos: QPointF) -> str | None:
    """Return the source asset path for a help figure under *pos*, if any."""
    for frag in reversed(layout.pixmaps):
        if frag.rect.contains(pos) and frag.source_path:
            return frag.source_path
    return None
