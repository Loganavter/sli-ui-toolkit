from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QScrollArea

from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import (
    MINIMAL_SCROLLBAR_WIDTH,
    overlay_scrollbar_max_inset,
)
from sli_ui_toolkit.ui.widgets.atomic.tooltips import PathTooltip
from .debug import _timeline_debug, _timeline_debug_enabled, _next_tick, gutter_debug
from . import theme as timeline_theme
from .i18n import localize_token_for, localize_value_for
from .state import TimelineViewportState, ZOOM_DIFF_EPS
from .theme import resolve_accent_color

def footer_height(widget) -> int:
    return scaled_px(42) + widget.SCROLLBAR_STRIP_HEIGHT


@dataclass(frozen=True, slots=True)
class ContentGeometry:
    """Every timeline rectangle, in CONTENT coordinates — one owner.

    The host scrolls this widget, so a content x becomes a screen x as
    ``x - scroll`` (:func:`to_viewport_x` / :func:`to_viewport_rect` are the
    only place that subtraction happens). ``scroll`` is the host's horizontal
    offset and the only place it is read. ``width`` is the content width (the
    widget's fixed width — what the host scrolls); ``visible_width`` is the
    width of the window the host gives us. ``content_rect`` is that window in
    content coordinates with the vertical-scrollbar lane (the right gutter)
    removed — the area content may paint into. ``band_rect`` is the filmstrip
    band and ``gutter_rect`` the sticky-gutter damage band (``LEFT_GUTTER + 2``
    so the separator and the chevron stay inside it).
    """

    scroll: int
    width: int
    visible_width: int
    gutter: int
    footer_top: int
    content_rect: QRect
    band_rect: QRect
    gutter_rect: QRect


def content_geometry(widget) -> ContentGeometry:
    """The single geometry entry point: every consumer takes its rect here.

    Builds the one snapshot from the host (scroll offset, visible width) and
    the widget's metrics (gutter, footer, vertical offset, right inset). No
    consumer computes ``scroll + viewport`` or ``x - scroll`` on its own any
    more — ``strip_band_rect``, ``gutter_band_rect``, ``sb_strip_rect``,
    ``update_fixed_width``, the paint passes and the playhead inputs all read
    this, and viewport-space conversion is :func:`to_viewport_x` /
    :func:`to_viewport_rect`.
    """
    scroll_area = get_scroll_area(widget)
    scroll = 0
    try:
        if scroll_area is not None and scroll_area.horizontalScrollBar() is not None:
            scroll = int(scroll_area.horizontalScrollBar().value())
    except Exception:
        scroll = 0
    width = max(0, int(widget.width()))
    visible_width = get_viewport_width(widget)
    gutter = int(getattr(widget, "LEFT_GUTTER", 0))
    try:
        footer_top = max(0, int(widget.height() - footer_height(widget)))
    except Exception:
        footer_top = 0
    right = right_inset(widget)
    content_width = max(0, visible_width - right)
    content_rect = QRect(scroll, 0, content_width, footer_top)
    band = QRect(
        scroll + gutter,
        -vertical_scroll_value(widget),
        max(0, content_width - gutter),
        int(getattr(widget, "STRIP_HEIGHT", 0)),
    )
    band_rect = band.intersected(QRect(0, 0, width, footer_top))
    gutter_rect = QRect(scroll, 0, max(0, gutter + 2), footer_top)
    return ContentGeometry(
        scroll=scroll,
        width=width,
        visible_width=visible_width,
        gutter=gutter,
        footer_top=footer_top,
        content_rect=content_rect,
        band_rect=band_rect,
        gutter_rect=gutter_rect,
    )


def to_viewport_x(geo: ContentGeometry, x: float) -> float:
    """Content x -> on-screen x. The only place ``scroll`` is subtracted."""
    return float(x) - float(geo.scroll)


def to_viewport_rect(geo: ContentGeometry, rect: QRect) -> QRect:
    """Content rect -> on-screen rect (same single subtraction)."""
    return QRect(rect).translated(-int(geo.scroll), 0)


def vertical_scrollbar_width(widget) -> int:
    return MINIMAL_SCROLLBAR_WIDTH

def vertical_scrollbar_gutter_width(widget) -> int:
    # Same "max bar width + margin" footprint the rest of the toolkit uses —
    # the bar is centered inside this lane, content leaves it clear.
    return overlay_scrollbar_max_inset()

# Zoom model (Z1): ``widget._zoom_level`` is the single zoom scalar and
# pixels-per-second (pps) derives from it as ``pps = zoom * base_pps``
# where ``base_pps = frame_span * base_tile_width / duration`` (the pps at
# zoom 1.0). Every zoom path must go through ``_commitState``; the wheel
# path commits coalesced steps (see ``TimelineWidget._flush_wheel_zoom``)
# with a cursor anchor so the time under the cursor stays fixed:
# ``scroll = cursor_time * new_pps + LEFT_GUTTER - cursor_viewport_x``.
WHEEL_ZOOM_FACTOR = 1.25
"""Per-tick Ctrl+wheel zoom multiplier (single site; pinned by test)."""

# Metrics for the timeline's own drawn footer scrollbar. The values mirror
# the MinimalistScrollBar's visual language (track padding / hover thumb
# thickness) but are this widget's own, so they stay local.
_INNER_SB_TRACK_PADDING = 8.0
_INNER_SB_THICKNESS = 6.0

def right_inset(widget) -> int:
    return vertical_scrollbar_gutter_width(widget) if widget._v_scrollbar.isVisible() else 0

def content_viewport_bounds(widget) -> tuple[int, int]:
    content_top = 0
    content_bottom = widget.height() - footer_height(widget) - 2
    return content_top, content_bottom

def vertical_scroll_value(widget) -> int:
    return widget._v_scrollbar.value() if widget._v_scrollbar.isVisible() else 0

def vertical_scrollbar_state(widget) -> tuple[bool, QRect | None, int, int]:
    """Pure scrollbar sync computation — reads widget state, mutates nothing.

    Returns ``(should_be_visible, geometry_or_None, max_scroll, viewport_h)``.
    This is the paint-safe half of :func:`update_vertical_scrollbar`: the
    paint path (``render.paint_timeline``) must never apply scrollbar
    geometry — see the paint contract there — but tests and non-paint
    callers can query the desired state through this function without
    touching ``setVisible``/``setGeometry``.
    """
    from . import layout as timeline_layout  # function-level: layout owns the top-level edge (I3)

    content_top, content_bottom = content_viewport_bounds(widget)
    viewport_h = max(0, content_bottom - content_top)
    content_h = max(0, widget.STRIP_HEIGHT + timeline_layout.rows_height(widget))
    max_scroll = max(0, content_h - viewport_h)
    if max_scroll <= 0:
        return False, None, max_scroll, viewport_h
    width = vertical_scrollbar_width(widget)
    gutter_width = vertical_scrollbar_gutter_width(widget)
    geo = content_geometry(widget)
    # The bar is a real child of this (content) widget, so its x is a CONTENT
    # x: the visible window's right edge, minus the lane, centred in it.
    geometry = QRect(
        max(0, geo.scroll + geo.visible_width - gutter_width + (gutter_width - width) // 2),
        content_top,
        width,
        viewport_h,
    )
    return True, geometry, max_scroll, viewport_h


def update_vertical_scrollbar(widget) -> None:
    """Sync the vertical scrollbar to content height (non-paint paths only).

    Applies :func:`vertical_scrollbar_state`: range/steps/value, visibility,
    and geometry. Must never be called from the paint path — scrollbar sync
    lives in ``resizeEvent``/``_onViewportGeometryChanged``/``_on_layout_settle``/
    ``_on_scale_changed``/``_on_host_scroll`` (``widget.py``); the paint
    contract in ``render.paint_timeline`` forbids geometry mutation.
    """
    old_geometry = widget._v_scrollbar.geometry()
    was_visible = widget._v_scrollbar.isVisible()
    should_be_visible, geometry, max_scroll, viewport_h = vertical_scrollbar_state(widget)
    widget._v_scrollbar.blockSignals(True)
    widget._v_scrollbar.setRange(0, max_scroll)
    widget._v_scrollbar.setPageStep(max(1, viewport_h))
    widget._v_scrollbar.setSingleStep(max(scaled_px(12), widget.CHANNEL_ROW_HEIGHT))
    widget._v_scrollbar.setValue(min(widget._v_scrollbar.value(), max_scroll))
    widget._v_scrollbar.blockSignals(False)
    widget._v_scrollbar.setVisible(should_be_visible)
    if should_be_visible and geometry is not None:
        widget._v_scrollbar.setGeometry(geometry)
        widget._v_scrollbar.raise_()
    new_geometry = widget._v_scrollbar.geometry()
    if was_visible or widget._v_scrollbar.isVisible():
        dirty = QRect(old_geometry)
        if not dirty.isNull():
            dirty = dirty.united(new_geometry)
        else:
            dirty = QRect(new_geometry)
        if not dirty.isNull():
            widget.update(dirty.adjusted(-4, -4, 4, 4))

THUMB_ASPECT_FALLBACK = 16.0 / 9.0
"""Frozen tile aspect when snapshots carry no size metadata (I1).

The ONLY aspect used for geometry. Thumbnail pixmaps never size the
grid — arrival order and pixmap dimensions cannot move it.
"""

_SNAPSHOT_SIZE_PROBE_COUNT = 8
"""Leading snapshots scanned for frame-size metadata by the freeze."""

# Attribute pairs probed (in order) for per-snapshot frame dimensions.
_SNAPSHOT_SIZE_ATTR_PAIRS = (
    ("width", "height"),
    ("w", "h"),
    ("frame_width", "frame_height"),
    ("thumb_width", "thumb_height"),
    ("image_width", "image_height"),
    ("video_width", "video_height"),
)


def _snapshot_thumb_aspect(widget) -> float:
    """Probe snapshot metadata for the frame aspect; fallback ``16/9``.

    Data-independent by construction: reads ``widget._snapshots`` only,
    never ``widget._thumbnails``. Accepts attribute pairs (``width`` /
    ``height`` et al.), mapping keys, a ``size`` tuple, or a QSize-like
    ``size`` object. First positive finite aspect wins; anything missing
    or degenerate falls back to :data:`THUMB_ASPECT_FALLBACK`.
    """
    snaps = getattr(widget, "_snapshots", None) or []
    try:
        candidates = list(snaps)[:_SNAPSHOT_SIZE_PROBE_COUNT]
    except TypeError:
        return THUMB_ASPECT_FALLBACK
    for snap in candidates:
        width: Any = None
        height: Any = None
        for w_attr, h_attr in _SNAPSHOT_SIZE_ATTR_PAIRS:
            try:
                width, height = getattr(snap, w_attr, None), getattr(snap, h_attr, None)
            except Exception:
                width, height = None, None
            if width is not None and height is not None:
                break
        if (width is None or height is None) and isinstance(snap, dict):
            width, height = snap.get("width"), snap.get("height")
        if width is None or height is None:
            try:
                size = getattr(snap, "size", None)
            except Exception:
                size = None
            if size is not None:
                try:
                    if hasattr(size, "width") and hasattr(size, "height"):
                        width, height = size.width(), size.height()
                    else:
                        width, height = size[0], size[1]
                except Exception:
                    width, height = None, None
        try:
            w = float(width) if width is not None else 0.0
            h = float(height) if height is not None else 0.0
        except (TypeError, ValueError):
            continue
        if w > 0.0 and h > 0.0 and math.isfinite(w) and math.isfinite(h):
            return w / h
    return THUMB_ASPECT_FALLBACK


def _frozen_aspect_key(widget) -> tuple:
    """Data-independent freeze key: snapshot store identity + ingest inputs.

    ``widget._snapshots`` is re-listed on every ``set_data`` (fresh
    ``id``), so any ingest invalidates; in-place length changes and new
    ``_total_frames`` / ``_duration`` / ``_fps`` invalidate too. Never
    contains thumbnail state — arrivals, evictions, and clears keep the
    key (and the frozen aspect) stable.
    """
    snaps = getattr(widget, "_snapshots", None) or []
    try:
        count = len(snaps)
    except TypeError:
        count = 0
    return (
        id(snaps),
        count,
        getattr(widget, "_total_frames", 0),
        getattr(widget, "_duration", 0.0),
        getattr(widget, "_fps", 0),
    )


def frozen_thumb_aspect(widget) -> float:
    """Ingest-frozen tile aspect (I1 stability anchor).

    First-computed-wins per :func:`_frozen_aspect_key`: the first geometry
    read after a ``set_data`` probes snapshot metadata once and caches it
    on ``widget._frozen_thumb_aspect``; later reads reuse it until ingest
    inputs change. Best-effort seam inside ``viewport.py`` — the ideal seam
    is an explicit freeze in ``interaction.ingest_data`` / ``widget.set_data``
    (T-life wave; reported as HANDOFF). ``STRIP_HEIGHT`` stays live (a
    metric, not data), so :func:`get_base_tile_width` still tracks UiScale.
    """
    try:
        key = _frozen_aspect_key(widget)
    except Exception:
        return THUMB_ASPECT_FALLBACK
    try:
        cached = getattr(widget, "_frozen_thumb_aspect", None)
    except Exception:
        cached = None
    if (
        isinstance(cached, tuple)
        and len(cached) == 2
        and cached[0] == key
        and isinstance(cached[1], float)
        and math.isfinite(cached[1])
        and cached[1] > 0.0
    ):
        return cached[1]
    aspect = _snapshot_thumb_aspect(widget)
    try:
        widget._frozen_thumb_aspect = (key, aspect)
    except Exception:
        pass
    return aspect


def get_thumb_aspect_ratio(widget) -> float:
    """Frozen tile aspect — geometry entry kept for callers.

    Never reads ``widget._thumbnails`` / ``widget._thumb_indices`` (I1):
    thumbnail arrivals, evictions, and clears cannot move the grid.
    """
    return frozen_thumb_aspect(widget)


def thumbnail_for_rep(widget, rep_frame: int) -> QPixmap | None:
    """Exact-match thumbnail lookup for a rep frame (I2, canonical).

    Returns ``widget._thumbnails[int(rep_frame)]`` or ``None`` when the rep
    is absent. No ``bisect``, no ``idx[0]`` fallback: render draws a
    placeholder on ``None`` and never a neighbor. This is the ONLY
    ``_thumbnails`` content reader in the geometry/viewport layer.
    """
    try:
        store = widget._thumbnails
    except AttributeError:
        return None
    try:
        return store.get(int(rep_frame))
    except (TypeError, ValueError, AttributeError):
        return None


def get_base_tile_width(widget) -> float:
    return max(1.0, widget.STRIP_HEIGHT * get_thumb_aspect_ratio(widget))

def frame_span(widget) -> int:
    return max(1, widget._total_frames - 1)

def logical_width_for_zoom(widget, zoom: float) -> float:
    """Content width at *zoom* without touching widget state.

    Single formula behind :func:`get_logical_width`,
    :func:`_snapshot_with_zoom` and :func:`update_fixed_width`, so a
    zoom-aware width (the pre-clamp widen in :func:`commit_zoom`) can never
    disagree with the live one.
    """
    base = get_base_tile_width(widget)
    return max(1.0, float(frame_span(widget)) * float(base) * float(zoom))

def get_logical_width(widget) -> float:
    return logical_width_for_zoom(widget, widget._zoom_level)

def get_slot_width(widget) -> float:
    if widget._total_frames <= 1:
        return 1.0
    return get_logical_width(widget) / frame_span(widget)

def strip_block_layout(
    widget,
    *,
    content_start_x: float,
    start_x: float,
    end_x: float,
    overscan_blocks: int = 0,
) -> list[tuple[float, float, int]]:
    """Fixed-width thumbnail block layout — one source of truth for paint
    (``render.draw_thumbnail_strip``) and generation priority
    (``get_visible_thumbnail_frame_indices``).

    Returns ``[(block_x, draw_w, rep_frame)]`` for blocks intersecting
    ``[start_x, end_x)``. ``draw_w`` is CONSTANT (NLE-style): ``base_tile``
    while collapsed (``slot_width < base_tile``), else ``slot_width``
    (zoomed-in 1:1, one frame per block) — zoom changes frames-per-block,
    never block width. ``rep_frame`` is the block's representative frame
    (floor of its start position), clamped to ``[0, total-1]``; thumbnail
    lookup is exact-match only via :func:`thumbnail_for_rep` (I2) — render
    draws a placeholder on ``None``, never a neighbor.
    """
    total = widget._total_frames
    if total <= 0:
        return []
    logical_width = get_logical_width(widget)
    slot_width = get_slot_width(widget)
    base_tile = get_base_tile_width(widget)
    if logical_width <= 0 or slot_width <= 0 or base_tile <= 0:
        return []
    draw_w = base_tile if slot_width < base_tile else slot_width
    frames_per_block = draw_w / slot_width  # >= 1 by construction
    overscan_w = max(0, int(overscan_blocks)) * draw_w
    start_x = max(content_start_x, start_x - overscan_w)
    end_x = min(content_start_x + logical_width, end_x + overscan_w)
    if end_x <= start_x:
        return []
    first_block = max(0, int((start_x - content_start_x) / draw_w))
    last_block_excl = int(math.ceil((end_x - content_start_x) / draw_w))
    blocks: list[tuple[float, float, int]] = []
    for i in range(first_block, last_block_excl):
        rep = min(total - 1, int(i * frames_per_block))
        blocks.append((content_start_x + i * draw_w, draw_w, rep))
    return blocks

def get_base_pixels_per_second(widget) -> float:
    """pps at zoom 1.0 — the ``base_pps`` of the ``pps = zoom * base_pps`` invariant."""
    duration = widget.get_total_duration()
    if duration <= 0 or widget._total_frames <= 1:
        return 50.0
    return (float(frame_span(widget)) * get_base_tile_width(widget)) / float(duration)

def pixels_per_second_for_zoom(widget, zoom: float) -> float:
    """pps for an arbitrary zoom without touching widget state."""
    return float(zoom) * get_base_pixels_per_second(widget)

def clamp_zoom(widget, zoom: float) -> float:
    """Clamp *zoom* to ``[min_zoom, 1.0]``, snapping to min within 1%.

    Single clamping site for the wheel path so the range can never drift
    between call sites (mirrors the pre-coalescing wheel clamp).
    """
    min_zoom = calculate_min_zoom(widget)
    clamped = max(min_zoom, min(float(zoom), 1.0))
    if math.isclose(clamped, min_zoom, rel_tol=0.01):
        clamped = min_zoom
    return clamped

def cursor_time_at_x(widget, content_x: float) -> float:
    """Time under a content-x cursor via the ``pos_to_float_index`` mapping.

    *content_x* is in widget (content) coordinates, e.g.
    ``event.position().x()`` of a wheel event delivered to the widget.
    """
    if widget._total_frames <= 0:
        return 0.0
    fps = max(1, int(getattr(widget, "_fps", 60)))
    return float(pos_to_float_index(widget, float(content_x))) / float(fps)

def anchor_scroll_for_zoom(
    widget,
    cursor_viewport_x: float,
    cursor_time: float,
    new_pps: float,
) -> int:
    """Scrollbar value keeping *cursor_time* under the cursor after zoom.

    Anchor math: ``scroll = cursor_time * new_pps + LEFT_GUTTER -
    cursor_viewport_x``. Lower-clamped at 0; the caller clamps the upper
    end to the live scrollbar range.
    """
    target = float(cursor_time) * float(new_pps) + float(widget.LEFT_GUTTER) - float(cursor_viewport_x)
    return max(0, int(round(target)))


def _snapshot_with_zoom(widget, zoom: float) -> TimelineViewportState:
    """Pure viewport snapshot identical to :func:`current_state` but at *zoom*.

    Single construction site for zoomed snapshots: ``current_state``,
    ``recompute_fitted_state`` and ``commit_zoom`` all build through here,
    so the zoomed geometry (``content_width`` at the new zoom) can never
    drift between call sites. Reads the live scrollbar *after* any
    programmatic ``setValue`` so the snapshot carries the post-commit
    scroll position.
    """
    geo = content_geometry(widget)
    right = max(0, geo.visible_width - geo.content_rect.width())
    if widget._total_frames > 0:
        logical = logical_width_for_zoom(widget, float(zoom))
        content_width = int(
            math.ceil(float(widget.LEFT_GUTTER) + float(logical) + float(right))
        )
    else:
        content_width = 0
    return TimelineViewportState(
        zoom=float(zoom),
        min_zoom=float(calculate_min_zoom(widget)),
        left_gutter=int(widget.LEFT_GUTTER),
        content_width=int(content_width),
        viewport_width=int(geo.visible_width),
        scroll_x=int(geo.scroll),
    )


def current_state(widget) -> TimelineViewportState:
    """Snapshot current viewport state from widget fields and helpers."""
    return _snapshot_with_zoom(widget, float(widget._zoom_level))


def recompute_fitted_state(widget) -> TimelineViewportState:
    """Return current state with zoom clamped to min_zoom if fitted."""
    cur = current_state(widget)
    if cur.is_fitted() and abs(cur.zoom - cur.min_zoom) > ZOOM_DIFF_EPS:
        return _snapshot_with_zoom(widget, cur.min_zoom)
    return cur


def commit_state(widget, nxt: TimelineViewportState, source: str = "") -> bool:
    """Diff ``nxt`` against ``widget._state`` and emit typed signals.

    ``ZOOM_DIFF_EPS`` for zoom/min_zoom, ``==`` for px geometry. Calls
    ``updateGeometry`` + ``update`` and emits ``zoomChanged(float)`` only
    when zoom changed, ``viewportChanged`` /
    ``viewportChangedState(object)`` when zoom or geometry changed
    (``"gutterDrag"`` included: a gutter-width change is pure geometry,
    so it emits the viewport family and never ``zoomChanged``).
    Returns ``True`` if any emit happened. This is the only
    ``widget._zoom_level`` write site besides ``__init__``.
    """
    old: TimelineViewportState | None = getattr(widget, "_state", None)
    eps = ZOOM_DIFF_EPS
    has_zoom = nxt.has_zoom_changed(old, eps=eps)
    has_geometry = nxt.has_geometry_changed(old)
    min_zoom_changed = old is not None and abs(nxt.min_zoom - old.min_zoom) > eps
    if min_zoom_changed:
        has_geometry = True
    widget._zoom_level = float(nxt.zoom)
    widget._last_min_zoom = float(nxt.min_zoom)
    if old is not None and not has_zoom and not has_geometry:
        widget._state = nxt
        return False
    if int(widget.LEFT_GUTTER) != int(nxt.left_gutter):
        widget.LEFT_GUTTER = int(nxt.left_gutter)
    widget._state = nxt
    _timeline_debug("_commitState source=%s zoom %s->%s min %s eps %s has_zoom=%s has_geom=%s", source, getattr(old, "zoom", None), nxt.zoom, nxt.min_zoom, eps, has_zoom, has_geometry)
    try:
        widget.updateGeometry()
    except Exception:
        pass
    widget.update()
    emitted = False
    if has_zoom:
        try:
            widget.zoomChanged.emit(float(nxt.zoom))
        except Exception:
            pass
        emitted = True
    if has_zoom or has_geometry:
        try:
            widget.viewportChanged.emit()
        except Exception:
            pass
        try:
            widget.viewportChangedState.emit(nxt)
        except Exception:
            pass
        emitted = True
    return emitted


def refresh_viewport_state(widget) -> None:
    """Silently re-snapshot ``widget._state`` from live fields (no emits).

    Write-through cache for paths that mutate geometry without a
    viewport notification today (gutter drag, thumbnail updates,
    fit_view): keeps ``TimelineViewportState`` authoritative for readers
    like ``_on_host_scroll`` while ``commit_state`` remains the only emit
    path. Deliberately a no-op while ``_state`` is ``None`` so the first
    ``commit_state(old=None)`` still emits.
    """
    if widget._state is None:
        return
    try:
        nxt = current_state(widget)
    except Exception:
        return
    widget._state = nxt
    widget._last_min_zoom = float(nxt.min_zoom)


def commit_zoom(
    widget, new_zoom: float, *, cursor_x: float | None, source: str
) -> None:
    """Single zoom-commit sequence shared by the API and wheel paths.

    ``cursor_x`` selects the cursor policy: a content-coords x (the wheel
    path passes the event position) anchors the time under that x, while
    ``None`` (the event-less API path) anchors the viewport-center time.
    Either way the time under the anchor stays fixed via
    :func:`anchor_scroll_for_zoom`.

    Sequence (the unified E1 body): pps for the new zoom, live scrollbar
    read, cursor-time at the anchor, anchor target, content widen to the
    NEW zoom (``update_fixed_width(widget, new_zoom)``) so the clamp below
    sees the post-widen range, synchronous scrollbar ``setValue`` (signals
    blocked across widen + setValue, clamped to that range), pure zoomed
    snapshot, one :func:`commit_state` (the ``_zoom_level`` write plus the
    only emit), ``update_fixed_width`` (now a no-op width-wise, keeps the
    post-commit paint invalidation), one synchronous gutter-band repaint
    covering the scroll correction. Callers own clamping (``clamp_zoom``)
    and the silent no-change early-out (``<= ZOOM_DIFF_EPS``); coalescing
    (tick accumulation, one flush per window, ``"wheelZoom"`` vs
    ``"wheelZoomCoalesced"`` source) stays in the wheel path.
    """
    new_zoom = float(new_zoom)
    new_pps = pixels_per_second_for_zoom(widget, new_zoom)
    # An explicit zoom (API or wheel) supersedes the deferred ingest fit: the
    # caller has just framed the view, so the settle flush must not re-frame it
    # within the ingest window (measured before this line: ``set_data`` then
    # ``set_zoom(0.5)`` snapped back to ``min_zoom`` ~120 ms later).
    try:
        widget._needs_fit_view = False
    except Exception:
        pass
    scroll_area = get_scroll_area(widget)
    scrollbar = None
    geo = content_geometry(widget)
    scroll_old = int(geo.scroll)
    if _timeline_debug_enabled():
        try:
            _old_zoom = float(getattr(widget, "_zoom_level", -1.0))
        except Exception:
            _old_zoom = -1.0
        _ztick = _next_tick()
        gutter_debug(
            "tick=%s zoom-commit source=%s zoom %s->%s cursor_x=%s",
            _ztick, source, _old_zoom, new_zoom, cursor_x,
        )
    if scroll_area is not None:
        scrollbar = scroll_area.horizontalScrollBar()
    if cursor_x is None:
        cursor_viewport_x = float(geo.visible_width) / 2.0
        cursor_time = cursor_time_at_x(widget, float(scroll_old) + cursor_viewport_x)
    else:
        cursor_time = cursor_time_at_x(widget, float(cursor_x))
        cursor_viewport_x = float(cursor_x) - float(scroll_old)
    target = anchor_scroll_for_zoom(widget, cursor_viewport_x, cursor_time, new_pps)
    # Widen to the NEW zoom BEFORE clamping the anchor target: the target is a
    # content-x offset at the new zoom, but the host scrollbar still spans the
    # OLD content width, so clamping against that range silently drops it — a
    # zoom-in straight from a fitted view has range 0 and pins the scroll (and
    # the centre) at 0. ``update_fixed_width(widget, new_zoom)`` applies the
    # post-widen width without writing ``_zoom_level``; the QScrollArea's own
    # widget-resize filter updates the bar range synchronously, so the range
    # read below is the real post-widen one.
    #
    # The host bar's SIGNALS STAY LIVE here; only OUR ``host_scroll`` slot is
    # suppressed for the duration (``_zoom_scroll_guard``). Blocking the bar's
    # signals (the old body) also blocked Qt's own ``valueChanged`` slot, so
    # the QScrollArea never moved the content widget: the bar value advanced
    # while the widget stayed one commit behind, and every paint mixed the new
    # value (``content_geometry``) with the old widget position — the sticky
    # gutter and the strip slid one step right and snapped back on the next
    # tick (measured 2026-12-08 on a 60-tick burst: ``widget.x()`` was one
    # 105 px step behind ``-hbar.value()`` on 56 of 60 turns).
    guard = getattr(widget, "_zoom_scroll_guard", 0)
    widget._zoom_scroll_guard = int(guard) + 1
    sync_scroll = int(target)
    try:
        update_fixed_width(widget, new_zoom)
        if scrollbar is not None:
            try:
                lo = int(scrollbar.minimum())
                hi = int(scrollbar.maximum())
            except Exception:
                lo, hi = 0, int(target)
            target = max(lo, min(int(target), hi))
            scrollbar.setValue(int(target))
            try:
                sync_scroll = int(scrollbar.value())
            except Exception:
                sync_scroll = int(target)
        else:
            sync_scroll = int(target)
    finally:
        widget._zoom_scroll_guard = int(guard)
    if _timeline_debug_enabled():
        gutter_debug(
            "tick=%s zoom-scroll source=%s scroll_old=%s target=%s clamped=%s",
            _next_tick(), source, scroll_old, target, sync_scroll,
        )
    try:
        nxt = _snapshot_with_zoom(widget, new_zoom)
    except Exception:
        return
    # Through the widget's named entry (not commit_state directly): tests
    # and subclasses reach into / override _commitState, and the method
    # stays the single observable commit funnel.
    widget._commitState(nxt, source)
    update_fixed_width(widget)
    # Synchronous correction paint: setValue moved the content widget
    # window synchronously while every correction paint below
    # (_commitState -> update, update_fixed_width -> update) is async,
    # leaving ~1 frame of gutter displaced per step. repaint() paints
    # the gutter band now, in the same call stack. Band-only (not a
    # full repaint) to keep the coalesced budget: one commit + one
    # sync band repaint per window. Correction-only: no state change.
    if _timeline_debug_enabled():
        try:
            _band = gutter_band_rect(widget, sync_scroll)
        except Exception:
            _band = None
        try:
            _live = int(scrollbar.value()) if scrollbar is not None else sync_scroll
        except Exception:
            _live = sync_scroll
        gutter_debug(
            "tick=%s zoom-band source=%s scroll_old=%s target=%s live=%s drift=%s band=%s",
            _next_tick(), source, scroll_old, sync_scroll, _live,
            (_live != sync_scroll), _band,
        )
    try:
        widget.repaint(gutter_band_rect(widget, sync_scroll))
    except Exception:
        pass


def _strip_visible_span(widget) -> tuple[float, float, float] | None:
    """Visible strip span — single source for the block-window helpers.

    Returns ``(content_start_x, start_x, end_x)``: the damage-independent
    visible content interval both :func:`get_visible_thumbnail_frame_indices`
    and :func:`visible_strip_block_range` feed into the SAME
    :func:`strip_block_layout`, so prune/fetch windows can never disagree
    about "which blocks are on screen". ``None`` when empty/degenerate
    (fail-open: callers return ``[]`` / ``(0, 0)``, never raise).
    """
    if widget._total_frames <= 0:
        return None
    logical_width = get_logical_width(widget)
    slot_width = get_slot_width(widget)
    base_tile = get_base_tile_width(widget)
    if logical_width <= 0 or slot_width <= 0 or base_tile <= 0:
        return None
    content_start_x = float(widget.LEFT_GUTTER)
    geo = content_geometry(widget)
    start_x = max(content_start_x, float(geo.scroll))
    content_right = float(geo.content_rect.x() + geo.content_rect.width())
    end_x = min(content_right, content_start_x + logical_width)
    if end_x <= start_x:
        return None
    return (content_start_x, start_x, end_x)


def get_visible_thumbnail_frame_indices(
    widget,
    *,
    overscan_blocks: int = 1,
) -> list[int]:
    span = _strip_visible_span(widget)
    if span is None:
        return []
    content_start_x, start_x, end_x = span
    blocks = strip_block_layout(
        widget,
        content_start_x=content_start_x,
        start_x=start_x,
        end_x=end_x,
        overscan_blocks=overscan_blocks,
    )
    seen: set[int] = set()
    out: list[int] = []
    for _, _, rep in blocks:
        if rep not in seen:
            seen.add(rep)
            out.append(rep)
    return out


def visible_strip_block_range(
    widget,
    *,
    overscan_blocks: int = 1,
) -> tuple[int, int]:
    """Block-unit visible window shared by prune and fetch (I3).

    Returns ``(first_block, last_block_excl)``: the
    :func:`strip_block_layout` block indices covering the visible strip
    span plus ``overscan_blocks`` on each side. Derived FROM the same
    layout call (block indices recovered from the returned ``block_x``
    positions), never recomputed in frames — margins in frames are
    forbidden, so prune/fetch express keep-margins in blocks against this
    range. ``(0, 0)`` when empty/degenerate. Negative overscan clamps to
    zero via ``strip_block_layout``.
    """
    span = _strip_visible_span(widget)
    if span is None:
        return (0, 0)
    content_start_x, start_x, end_x = span
    blocks = strip_block_layout(
        widget,
        content_start_x=content_start_x,
        start_x=start_x,
        end_x=end_x,
        overscan_blocks=overscan_blocks,
    )
    if not blocks:
        return (0, 0)
    draw_w = blocks[0][1]
    if draw_w <= 0:
        return (0, 0)
    first = int(round((blocks[0][0] - content_start_x) / draw_w))
    first = max(0, first)
    return (first, first + len(blocks))

def compute_total_frames(widget) -> int:
    duration = widget.get_total_duration()
    if duration <= 0:
        return 0
    return max(1, int(math.ceil(duration * widget._fps)) + 1)

def get_viewport_width(widget) -> int:
    """Visible content width: how much of the content is on screen.

    The host ``QScrollArea``'s viewport when the timeline is hosted (the
    normal case — the host scrolls the content widget, so its viewport is the
    visible window). Without a scroll host the visible extent is what the
    widget actually shows, clipped by every ancestor and by the window
    (``visibleRegion``); that is the width the host gave us, not the content's
    own fixed width. The old ``parent().width()`` fallback reported the
    content width back whenever a container was laid out around the fixed
    widget — a fitted view then read ``min_zoom == current zoom`` and refused
    to zoom out (measured ~0.5). An unrealized widget has no visible region
    yet, so its own width is the only honest answer there.
    """
    scroll_area = get_scroll_area(widget)
    if scroll_area is not None:
        try:
            return max(0, int(scroll_area.viewport().width()))
        except Exception:
            return 0
    # No host scroll area: this widget is the window onto the content, so its
    # own width IS the visible width (see ``update_fixed_width``: without a
    # host the width is never pinned to the content). The old parent chain
    # reported a container's width — the content's own fixed width whenever a
    # container was laid out around it — which froze ``min_zoom`` at the
    # current zoom and refused to zoom out (measured ~0.5 in the report).
    try:
        return max(0, int(widget.width()))
    except Exception:
        return 0

def calculate_min_zoom(widget) -> float:
    """Min zoom: the precisely-fitted zoom (content == available width).

    Uses ``frame_span`` (``total - 1``) exactly like
    :func:`get_logical_width`, so ``get_logical_width`` at min zoom equals
    the available viewport width — never off by one tile.
    """
    if widget._total_frames <= 0:
        return 0.1
    geo = content_geometry(widget)
    viewport_width = max(1, geo.content_rect.width() - geo.gutter)
    content_at_zoom1 = frame_span(widget) * get_base_tile_width(widget)
    if content_at_zoom1 <= 0:
        return 1.0
    return viewport_width / content_at_zoom1

def fit_view(widget) -> None:
    """Fit the whole recording: commit min zoom, then sync width/paint.

    The zoom write travels the single commit path (``commit_state`` owns
    ``widget._zoom_level``) with ``source="fitView"``; callers that need
    a silent follow-up (``widget.fit_view``'s write-through,
    ``_on_layout_settle``'s ``"settleFit"`` commit) stay silent
    no-change re-commits.

    A completed fit SATISFIES the deferred one: ingest arms a settle-gated
    fit (``_needs_fit_view``, 120 ms out), so an explicit ``fit_view`` before
    that flush must retire the flag — otherwise the flush re-fits and throws
    away any zoom/scroll committed in between.
    """
    try:
        widget._needs_fit_view = False
    except Exception:
        pass
    nxt = _snapshot_with_zoom(widget, calculate_min_zoom(widget))
    # Through the widget's named entry (see commit_zoom): keeps
    # _commitState overrides / spies observable.
    widget._commitState(nxt, "fitView")
    # Remember the zoom a fit produced: "is the view fitted?" must not be
    # re-derived from ``_last_min_zoom``, which other handlers update mid-drag
    # (measured: the live-resize pass then thought the view was user-zoomed and
    # skipped the re-fit, leaving a horizontal scrollbar).
    try:
        widget._fitted_zoom = float(widget._zoom_level)
    except Exception:
        pass
    update_fixed_width(widget)
    widget.update()

def update_fixed_width(widget, zoom: float | None = None) -> None:
    """Sync the content widget's fixed width to *zoom* (default: live zoom).

    ``zoom`` lets a zoom commit widen the content to the NEW zoom before the
    scrollbar range is read, without writing ``widget._zoom_level`` outside
    :func:`commit_state`.

    Only a host scroll area needs a fixed content width — it is what the host
    scrolls. Without one the widget IS the window onto the content (the paint
    clips to its own width), so its width is the host's and the visible width;
    pinning it to the content width made ``min_zoom`` follow the content and a
    timeline without a ``QScrollArea`` could not zoom out.
    """
    if widget._total_frames <= 0:
        return
    if get_scroll_area(widget) is None:
        widget.update()
        return
    geo = content_geometry(widget)
    right = max(0, geo.visible_width - geo.content_rect.width())
    zoom_level = float(widget._zoom_level) if zoom is None else float(zoom)
    content_width = int(
        math.ceil(geo.gutter + logical_width_for_zoom(widget, zoom_level) + right)
    )
    final_width = max(content_width, max(1, geo.visible_width - right) + right)
    if widget.width() != final_width:
        widget._suppress_resize_recalc = True
        try:
            if _timeline_debug_enabled():
                gutter_debug(
                    "tick=%s fixed-width %s->%s gutter=%s logical=%.1f zoom=%.6f",
                    _next_tick(), widget.width(), final_width,
                    widget.LEFT_GUTTER, logical_width_for_zoom(widget, zoom_level),
                    zoom_level,
                )
            widget.setFixedWidth(final_width)
        finally:
            widget._suppress_resize_recalc = False
    widget.update()

def format_time(seconds: float, step: float | None = None) -> str:
    seconds = round(float(seconds), 6)
    m = int(seconds // 60)
    s = int(seconds % 60)
    frac = max(0.0, seconds - math.floor(seconds))

    decimals = 1
    if step is not None and step > 0:
        if step >= 1.0:
            decimals = 0
        else:
            decimals = max(1, min(3, int(math.ceil(-math.log10(step) - 1e-9))))

    if decimals <= 0:
        return f"{m}:{s:02d}" if m > 0 else f"{s}"

    frac_text = f"{frac:.{decimals}f}".split(".")[1]
    if m > 0:
        return f"{m}:{s:02d}.{frac_text}"
    return f"{s}.{frac_text}"

def choose_ruler_step(duration: float, logical_width: float) -> float:
    if duration <= 0 or logical_width <= 0:
        return 1.0
    min_label_spacing_px = scaled_px(72.0)
    for step in (
        0.001,
        0.002,
        0.005,
        0.01,
        0.02,
        0.05,
        0.1,
        0.2,
        0.25,
        0.5,
        1.0,
        2.0,
        5.0,
        10.0,
        15.0,
        30.0,
        60.0,
    ):
        if (step / duration) * logical_width >= min_label_spacing_px:
            return step
    return 60.0

def choose_ruler_subdivisions(
    major_step: float,
    duration: float,
    logical_width: float,
) -> int:
    if major_step <= 0 or duration <= 0 or logical_width <= 0:
        return 1
    major_px = (major_step / duration) * logical_width
    if major_px >= 360:
        return 10
    if major_px >= 180:
        return 5
    if major_px >= 96:
        return 4
    if major_px >= 64:
        return 2
    return 1

def pos_to_frame(widget, x: float) -> int:
    """Map a content-x pixel to the nearest frame index (quantize contract).

    QUANTIZE RULE (canonical — the single rounding contract for the
    timeline geometry): geometry is float end-to-end
    (``visual_pos_from_index`` / ``layout.time_to_x`` never truncate);
    the ONLY frame quantization is nearest-frame ``int(round(...))``
    here and in :func:`frame_to_pos`; strip block reps are
    ``floor``-of-block-start by construction
    (:func:`strip_block_layout`); integer pixel snapping happens only
    at paint (``int()`` hairline ``drawLine`` calls in ``render.py`` /
    ``primitives.py``), never in geometry. Consequence:
    ``time_to_x -> pos_to_frame -> visual_pos_from_index`` round-trips
    within half a slot (pinned by test).
    """
    if widget._total_frames <= 0:
        return 0
    logical_width = get_logical_width(widget)
    if logical_width <= 0:
        return 0
    ratio = (x - widget.LEFT_GUTTER) / logical_width
    frame = int(round(ratio * frame_span(widget)))
    return max(0, min(frame, widget._total_frames - 1))

def pos_to_float_index(widget, x: float) -> float:
    if widget._total_frames <= 0:
        return 0.0
    logical_width = get_logical_width(widget)
    if logical_width <= 0:
        return 0.0
    ratio = (float(x) - widget.LEFT_GUTTER) / logical_width
    index = ratio * frame_span(widget)
    return max(0.0, min(index, float(widget._total_frames - 1)))

def frame_to_pos(widget, frame: int) -> int:
    """Pixel x of *frame* via the quantize contract (nearest, not floor).

    Same ``int(round(...))`` quantization as :func:`pos_to_frame` (see
    the rule there): the float position
    ``LEFT_GUTTER + frame * slot_width`` snaps to the nearest pixel.
    ``pos_to_frame(frame_to_pos(f)) == f`` whenever a frame owns at
    least one pixel (slot >= 1px); in the collapsed sub-pixel regime
    the round trip holds within half a slot.
    """
    if widget._total_frames <= 0:
        return widget.LEFT_GUTTER
    return int(round(widget.LEFT_GUTTER + frame * get_slot_width(widget)))

def visual_pos_from_index(widget, float_index: float) -> float:
    """Float content-x of a (possibly fractional) frame index.

    Pure float mapping per the quantize contract — no ``int()`` of its
    own; callers needing a frame snap go through :func:`pos_to_frame`.
    """
    if widget._total_frames <= 0:
        return float(widget.LEFT_GUTTER)
    return widget.LEFT_GUTTER + float_index * get_slot_width(widget)

def get_scroll_area(widget):
    parent = widget.parent()
    while parent:
        if isinstance(parent, QScrollArea):
            return parent
        parent = parent.parent()
    return None

def get_inner_sb_handle_rect(widget, sb_rect: QRectF) -> QRectF:
    scroll_area = get_scroll_area(widget)
    if scroll_area is None:
        return QRectF()
    h_bar = scroll_area.horizontalScrollBar()
    if h_bar.maximum() <= h_bar.minimum():
        return QRectF()
    total = h_bar.maximum() - h_bar.minimum() + h_bar.pageStep()
    if total <= 0:
        return QRectF()
    padding = _INNER_SB_TRACK_PADDING
    track_w = sb_rect.width() - padding * 2
    if track_w <= 0:
        return QRectF()
    handle_w = max(20.0, (h_bar.pageStep() / total) * track_w)
    scroll_range = h_bar.maximum() - h_bar.minimum()
    ratio = (h_bar.value() - h_bar.minimum()) / scroll_range
    handle_x = sb_rect.left() + padding + ratio * (track_w - handle_w)
    thickness = _INNER_SB_THICKNESS
    handle_y = sb_rect.top() + (sb_rect.height() - thickness) / 2.0
    return QRectF(handle_x, handle_y, handle_w, thickness)

def draw_inner_scrollbar(
    widget,
    painter: QPainter,
    sb_rect: QRectF,
    idle_color: QColor | None = None,
    hover_color: QColor | None = None,
) -> None:
    if sb_rect.height() < 4:
        return
    handle_rect = get_inner_sb_handle_rect(widget, sb_rect)
    if handle_rect.isEmpty():
        return
    if idle_color is None:
        idle_color = timeline_theme.scrollbar_idle_color(widget)
    if hover_color is None:
        hover_color = timeline_theme.scrollbar_hover_color(widget)
    if widget._sb_dragging:
        color = resolve_accent_color(widget)
    elif sb_rect.contains(QPointF(widget.mapFromGlobal(widget.cursor().pos()))):
        color = hover_color
    else:
        color = idle_color
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    radius = handle_rect.height() / 2.0
    painter.drawRoundedRect(handle_rect, radius, radius)
    painter.restore()

def strip_band_rect(widget) -> QRect:
    """The GPU filmstrip band's area, in ``TimelineWidget`` coordinates.

    The columns right of the gutter across the thumbnail row, clipped to the
    visible content area: the strip scrolls up with the vertical content
    offset and the footer (ruler, scrollbar) is never covered, so the band
    cannot hide the parent's own QPainter chrome. Empty when the content area
    has no width (nothing to render).

    Geometry comes from :func:`content_geometry` — the band is a child of this
    widget (which the host scrolls), so its rect is in CONTENT coordinates and
    both edges carry the scroll offset (the P0 frame invariant: on screen its
    left edge is the gutter and its width is the visible content width).
    """
    return QRect(content_geometry(widget).band_rect)


def strip_band_view(widget) -> tuple[int, float]:
    """The band's view for the current tick: ``(scroll_x, zoom)``.

    ``scroll_x`` is the host scroll area's horizontal offset, ``zoom`` the
    committed zoom level — plain data, no frame/track knowledge.
    """
    return int(content_geometry(widget).scroll), float(getattr(widget, "_zoom_level", 1.0))


def sb_strip_rect(widget) -> QRectF:
    """The inner (footer) scrollbar strip, in CONTENT coordinates."""
    geo = content_geometry(widget)
    return QRectF(
        geo.scroll + geo.gutter,
        geo.footer_top,
        max(0.0, float(geo.content_rect.width() - geo.gutter)),
        widget.SCROLLBAR_STRIP_HEIGHT,
    )

def update_hover_tooltip(widget, pos) -> None:
    point = QPointF(pos)
    for rect, text in widget._hover_points:
        if rect.contains(point):
            widget._hover_tooltip_text = text
            widget._hover_tooltip_pos = widget.mapToGlobal(pos)
            if not widget._tooltip_timer.isActive():
                widget._tooltip_timer.start()
            return
    widget._tooltip_timer.stop()
    widget._hover_tooltip_text = None
    widget._hover_tooltip_pos = None
    PathTooltip.get_instance().hide_tooltip()

def show_hover_tooltip(widget) -> None:
    if widget._hover_tooltip_text and widget._hover_tooltip_pos is not None:
        PathTooltip.get_instance().show_tooltip(
            widget._hover_tooltip_pos,
            widget._hover_tooltip_text,
        )

def is_on_gutter_handle(widget, x: int) -> bool:
    geo = content_geometry(widget)
    return abs(to_viewport_x(geo, x) - geo.gutter) <= widget.GUTTER_RESIZE_MARGIN


def damage_pad() -> float:
    """Single cull-pad constant, owned by ``layout`` (wave A).

    SUPERVISOR-DEDUP: resolves ``layout.DAMAGE_PAD`` when wave A lands it;
    until then falls back to the identical value 12.0 — never two live
    pads, never a second definition site.
    """
    from . import layout as timeline_layout  # function-level: layout owns the top-level edge (I3)

    return float(getattr(timeline_layout, "DAMAGE_PAD", 12.0))


def clamp_gutter_width(widget, raw_x: float) -> float:
    """Clamp a gutter-drag x to ``[MIN_LEFT_GUTTER, MAX_LEFT_GUTTER]``.

    Single clamping site for the gutter-drag path (mirrors
    ``clamp_zoom``): design range 140–320 px, read off the live widget
    fields so the UiScale-applied values stay authoritative.
    """
    lo = float(getattr(widget, "MIN_LEFT_GUTTER", 140))
    hi = float(getattr(widget, "MAX_LEFT_GUTTER", 320))
    return max(lo, min(float(raw_x), hi))


@dataclass(frozen=True, slots=True)
class RowGutterWindow:
    """One-pass lane+gutter row window (Phase 2B seam, wave C consumes).

    ``start``/``end``/``y_at_start`` mirror
    ``layout.visible_row_window`` exactly (``widget._row_layout[start:end]``
    holds the rows intersecting the viewport; ``y_at_start`` is the
    widget-space y of row ``start``). ``gutter_rects`` holds one
    ``(top, bottom)`` widget-space-y pair per row in ``[start:end]``,
    aligned to the same rows the lane pass paints. The gutter x-band is
    implicit: ``[gutter_x, gutter_x + gutter_width]`` where ``gutter_x``
    is the sticky offset (== horizontal scroll) and ``gutter_width`` is
    the live ``LEFT_GUTTER``.
    """

    start: int
    end: int
    y_at_start: float
    gutter_x: float
    gutter_width: float
    gutter_rects: tuple[tuple[float, float], ...]


def _row_height_for_kind(widget, kind: str) -> float:
    if kind == "group":
        return float(widget.GROUP_HEADER_HEIGHT)
    if kind == "track_single":
        return float(widget.TRACK_ROW_HEIGHT)
    return float(widget.CHANNEL_ROW_HEIGHT)


def visible_row_gutter_window(
    widget,
    rows_top: float,
    rows_bottom: float,
    *,
    content_top: float = 0.0,
    scroll_offset: float = 0.0,
) -> RowGutterWindow:
    """Wrap ``layout.visible_row_window`` with aligned gutter rects.

    Consumes (never reimplements) the frozen ``visible_row_window``
    geometry: ``(start, end, y_at_start)`` come straight from layout, and
    the ``(top, bottom)`` pairs are accumulated from ``y_at_start`` with
    the widget's own row-height constants — the same constants the lane
    and sticky-gutter paint passes step with, so gutter rect ``i`` always
    covers lane row ``start + i``.
    """
    from . import layout as timeline_layout  # function-level: layout owns the top-level edge (I3)

    start, end, y_at_start = timeline_layout.visible_row_window(
        widget, rows_top, rows_bottom, content_top=content_top
    )
    rects: list[tuple[float, float]] = []
    y = float(y_at_start)
    for item in widget._row_layout[start:end]:
        row_h = _row_height_for_kind(widget, item[0])
        rects.append((y, y + row_h))
        y += row_h
    return RowGutterWindow(
        start=int(start),
        end=int(end),
        y_at_start=float(y_at_start),
        gutter_x=float(scroll_offset),
        gutter_width=float(widget.LEFT_GUTTER),
        gutter_rects=tuple(rects),
    )


def gutter_band_rect(widget, scroll: int | None = None) -> QRect:
    """Gutter damage band in content coords, chevron/gradient-covering.

    ``[scroll, scroll + LEFT_GUTTER + 2] x [0, footer_top]``: the sticky
    overlay paints the gutter at ``gx = scroll`` with a ``LEFT_GUTTER + 2``
    clip, the group chevron lives at ``gx + 8 .. gx + 26`` (inside), the
    wash/edge gradients span the full gutter rect, and the ``+ 2`` covers
    the 1 px separator drawn at ``gx + LEFT_GUTTER``.

    The rect is :attr:`ContentGeometry.gutter_rect`; *scroll* is the
    correction-repaint offset (``commit_zoom`` repaints the band at the scroll
    value it just committed, and tests probe other offsets) and only shifts the
    geometry-owned rect. Same geometry as
    ``widget.gutter_band_rect_for_scroll`` (which delegates here).
    """
    geo = content_geometry(widget)
    rect = QRect(geo.gutter_rect)
    if scroll is not None and int(scroll) != geo.scroll:
        rect = rect.translated(int(scroll) - geo.scroll, 0)
    return rect


def hover_points_for_rows(
    widget,
    group,
    track,
    channel,
    points: list[tuple[float, float, Any]],
) -> list[tuple[QRectF, str]]:
    """Build hover hit-rects + tooltips for explicit points (no damage cull).

    ``points`` is ``[(x, y, keyframe)]`` in widget-space px; returns one
    ``(QRectF(x - 6, y - 6, 12, 12), tooltip)`` pair per point — the same
    12 px hit shape the segment passes use. Pure w.r.t. damage: unlike the
    ``render`` segment loops (which only append points inside
    ``[start_x, end_x]``), this helper covers every row passed in, so
    tooltips stay populated under narrow ``event.rect()`` repaints.
    RENDER-INTEGRATION (one line, supervisor wires at merge — render.py is
    wave A's file): in ``segments._draw_keyframe_segments`` replace the
    damage-gated ``widget._hover_points.append(...)`` calls with
    ``widget._hover_points.extend(hover_points_for_rows(widget, group,
    track, channel, all_points))`` computed over the full row window.
    """
    out: list[tuple[QRectF, str]] = []
    for x, y, keyframe in points:
        out.append(
            (
                QRectF(float(x) - 6.0, float(y) - 6.0, 12.0, 12.0),
                tooltip_for_keyframe(widget, group, track, channel, keyframe),
            )
        )
    return out

def tooltip_for_keyframe(widget, group, track, channel, keyframe) -> str:
    from . import layout as timeline_layout  # function-level: layout owns the top-level edge (I3)

    if track.kind == "color":
        # Fail-open: missing comps (e.g. no alpha "a") evaluate to None via
        # the guarded helper instead of crashing on .get() misses.
        r = timeline_layout._channel_value_at_timestamp(track.channels.get("r"), keyframe.timestamp)
        g = timeline_layout._channel_value_at_timestamp(track.channels.get("g"), keyframe.timestamp)
        b = timeline_layout._channel_value_at_timestamp(track.channels.get("b"), keyframe.timestamp)
        a = timeline_layout._channel_value_at_timestamp(track.channels.get("a"), keyframe.timestamp)
        if None not in {r, g, b}:
            value_text = f"rgba({int(r)}, {int(g)}, {int(b)}, {int(a if a is not None else 255)})"
            return (
                f"{group.label} / {track.label}"
                f"\nTime: {format_time(keyframe.timestamp)}"
                f"\nColor: {value_text}"
            )
    return (
        f"{group.label} / {track.label}"
        f"\nTime: {format_time(keyframe.timestamp)}"
        f"\n{localize_token_for(widget, channel.label)}: {localize_value_for(widget, keyframe.value)}"
    )
