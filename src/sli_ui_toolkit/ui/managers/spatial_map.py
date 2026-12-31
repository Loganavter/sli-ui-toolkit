"""Pure 2D spatial navigation map for window-local control rectangles.

Coordinates are window-local logical pixels (no DPR scaling, no global
coordinates). Rectangles are normalized to ``(x, y, width, height)`` tuples
where containment is half-open: ``x <= px < x + width`` and
``y <= py < y + height``. Input ``QRect``/``QRectF``/``QPoint``/``QPointF``
and plain tuples are accepted and converted to these tuples.

Entries are ordered bottom-to-top: a later entry is topmost. The map partitions
the window into coordinate-compressed cells from the window bounds and every
clipped control edge; each cell belongs to the topmost control covering it,
otherwise it is free. Directional queries use rectangle edges, never center
half-planes: candidates must lie beyond the source edge in the requested
direction (exact touching allowed; optional tolerance admits near-touching).
Control-source queries first prefer controls strictly contained in the source
whose center lies ahead in the requested direction (nested child controls such
as row action buttons), nearest along that direction first. External control
candidates are then ranked by directional gap, perpendicular interval distance
(zero when the perpendicular intervals overlap), perpendicular center distance,
then a stable rect/key/label tie-break. Point-source queries keep perpendicular
alignment ahead of gap and, when the strict edge gate finds no candidate, fall
back to candidates whose center lies strictly in the requested direction from
the point with the same gap/perpendicular score. No candidate means no target;
explicit edge policies such as wrap or consume stay caller-side.
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Protocol

RectTuple = tuple[float, float, float, float]
PointTuple = tuple[float, float]

_DIRECTIONS = ("up", "down", "left", "right")


class _PointSource(Protocol):
    def x(self) -> float: ...

    def y(self) -> float: ...


class _RectSource(Protocol):
    def x(self) -> float: ...

    def y(self) -> float: ...

    def width(self) -> float: ...

    def height(self) -> float: ...


PointLike = Sequence[float] | _PointSource
RectLike = Sequence[float] | _RectSource


@dataclass(frozen=True)
class ControlEntry:
    """One visible control entry in window-local logical pixels.

    ``rect`` is the clipped ``(x, y, width, height)`` rectangle. ``order`` is
    assigned by the map as the input index (later entries are topmost). A
    control may be a widget, a ``NavigationControl``, a string id, or None
    when ``key``/``label`` carries the identity.
    """

    rect: RectTuple
    control: object | None = None
    key: str | None = None
    region_id: str | None = None
    row_idx: int = 0
    label: str = ""
    metadata: Mapping[str, object] = field(default_factory=dict)
    order: int = 0


@dataclass(frozen=True)
class SpatialCell:
    """One coordinate-compressed map cell or synthetic outside-window cell."""

    rect: RectTuple
    entry: ControlEntry | None = None
    region_id: str | None = None

    @property
    def bounds(self) -> RectTuple:
        return self.rect

    @property
    def is_free(self) -> bool:
        return self.entry is None

    @property
    def hit(self) -> ControlEntry | None:
        return self.entry

    @property
    def control(self) -> object | None:
        return None if self.entry is None else self.entry.control

    @property
    def key(self) -> str | None:
        return None if self.entry is None else self.entry.key

    @property
    def label(self) -> str:
        return "" if self.entry is None else self.entry.label

    @property
    def row_idx(self) -> int | None:
        return None if self.entry is None else self.entry.row_idx

    @property
    def metadata(self) -> Mapping[str, object]:
        return {} if self.entry is None else self.entry.metadata


def _number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number, got {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite")
    return result


def _coerce_point(point: PointLike | object) -> PointTuple:
    if isinstance(point, (tuple, list)) or (
        isinstance(point, Sequence) and not isinstance(point, (str, bytes))
    ):
        values = list(point)
        if len(values) != 2:
            raise ValueError("point sequence must have 2 items: (x, y)")
        return _number(values[0], "point.x"), _number(values[1], "point.y")
    x_attr = getattr(point, "x", None)
    y_attr = getattr(point, "y", None)
    if callable(x_attr) and callable(y_attr):
        return _number(x_attr(), "point.x"), _number(y_attr(), "point.y")
    x_value = getattr(point, "x", None)
    y_value = getattr(point, "y", None)
    if x_value is not None and y_value is not None:
        return _number(x_value, "point.x"), _number(y_value, "point.y")
    raise TypeError("point must be (x, y) or expose x()/y()")


def _coerce_rect(rect: RectLike | object) -> RectTuple:
    if isinstance(rect, (tuple, list)) or (
        isinstance(rect, Sequence) and not isinstance(rect, (str, bytes))
    ):
        seq_values = list(rect)
        if len(seq_values) != 4:
            raise ValueError("rect sequence must have 4 items: (x, y, w, h)")
        return (
            _number(seq_values[0], "rect.x"),
            _number(seq_values[1], "rect.y"),
            _number(seq_values[2], "rect.width"),
            _number(seq_values[3], "rect.height"),
        )
    getters = ("x", "y", "width", "height")
    attr_values: list[object] = []
    for name in getters:
        attr = getattr(rect, name, None)
        if callable(attr):
            attr_values.append(attr())
            continue
        if attr is not None:
            attr_values.append(attr)
            continue
        raise TypeError("rect must be (x, y, w, h) or expose x/y/width/height")
    return (
        _number(attr_values[0], "rect.x"),
        _number(attr_values[1], "rect.y"),
        _number(attr_values[2], "rect.width"),
        _number(attr_values[3], "rect.height"),
    )


def _edges(rect: RectTuple) -> tuple[float, float, float, float]:
    x, y, width, height = rect
    return x, y, x + width, y + height


def _center(rect: RectTuple) -> PointTuple:
    x, y, width, height = rect
    return x + width / 2.0, y + height / 2.0


def _intersect(a: RectTuple, b: RectTuple) -> RectTuple | None:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    left = max(ax, bx)
    top = max(ay, by)
    right = min(ax + aw, bx + bw)
    bottom = min(ay + ah, by + bh)
    if right <= left or bottom <= top:
        return None
    return (left, top, right - left, bottom - top)


def _interval_distance(
    a_start: float, a_end: float, b_start: float, b_end: float
) -> float:
    if a_end < b_start:
        return b_start - a_end
    if b_end < a_start:
        return a_start - b_end
    return 0.0


def _strictly_contained(
    candidate: RectTuple, source: RectTuple, tolerance: float
) -> bool:
    if candidate[2] <= 0.0 or candidate[3] <= 0.0:
        return False
    if candidate == source:
        return False
    cl, ct, cr, cb = _edges(candidate)
    sl, st, sr, sb = _edges(source)
    return (
        cl >= sl - tolerance
        and ct >= st - tolerance
        and cr <= sr + tolerance
        and cb <= sb + tolerance
        and not (
            math.isclose(cl, sl, abs_tol=1e-9)
            and math.isclose(ct, st, abs_tol=1e-9)
            and math.isclose(cr, sr, abs_tol=1e-9)
            and math.isclose(cb, sb, abs_tol=1e-9)
        )
    )


def _coerce_direction(direction: str) -> str:
    if not isinstance(direction, str):
        raise TypeError("direction must be a string")
    normalized = direction.strip().lower()
    if normalized not in _DIRECTIONS:
        raise ValueError(
            f"unknown direction: {direction!r} (expected up/down/left/right)"
        )
    return normalized


def _normalize_tolerance(tolerance: float) -> float:
    value = _number(tolerance, "tolerance")
    if value < 0.0:
        raise ValueError("tolerance must be non-negative")
    return value


def _coerce_metadata(raw: object) -> dict[str, object]:
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise TypeError("metadata must be a mapping")
    return dict(raw)


def _coerce_entry(item: object) -> ControlEntry:
    if isinstance(item, ControlEntry):
        return item
    if isinstance(item, Mapping):
        raw_rect = item.get("rect")
        if raw_rect is None:
            try:
                raw_rect = (
                    item["x"],
                    item["y"],
                    item.get("width", item.get("w")),
                    item.get("height", item.get("h")),
                )
            except KeyError as exc:
                raise TypeError(
                    "mapping entry needs rect or x/y/width/height"
                ) from exc
        key_value = item.get("key")
        return ControlEntry(
            rect=_coerce_rect(raw_rect),
            control=item.get("control"),
            key=None if key_value is None else str(key_value),
            region_id=(
                None
                if item.get("region_id") is None
                else str(item.get("region_id"))
            ),
            row_idx=int(item.get("row_idx", 0) or 0),
            label=str(item.get("label", "") or ""),
            metadata=_coerce_metadata(item.get("metadata")),
        )
    if hasattr(item, "rect"):
        raw_rect = getattr(item, "rect")
        key_value = getattr(item, "key", None)
        region_value = getattr(item, "region_id", None)
        return ControlEntry(
            rect=_coerce_rect(raw_rect),
            control=getattr(item, "control", None),
            key=None if key_value is None else str(key_value),
            region_id=None if region_value is None else str(region_value),
            row_idx=int(getattr(item, "row_idx", 0) or 0),
            label=str(getattr(item, "label", "") or ""),
            metadata=_coerce_metadata(getattr(item, "metadata", None)),
        )
    if isinstance(item, (tuple, list)) and len(item) == 4:
        return ControlEntry(rect=_coerce_rect(item))
    raise TypeError(
        "hit entry must be ControlEntry, a hit-like object with rect, a mapping, "
        "or a 4-item rect tuple"
    )


class SpatialNavMap:
    """Immutable window-local spatial map of visible control rectangles."""

    def __init__(
        self,
        window_rect: RectLike,
        entries: Iterable[ControlEntry] = (),
        *,
        tolerance: float = 0.0,
        debug: bool = False,
    ) -> None:
        window = _coerce_rect(window_rect)
        if window[2] < 0.0 or window[3] < 0.0:
            raise ValueError("window_rect width and height must be non-negative")
        self._window = window
        self._tolerance = _normalize_tolerance(tolerance)
        self.debug = bool(debug)
        normalized: list[ControlEntry] = []
        for item in entries:
            entry = _coerce_entry(item)
            clipped = _intersect(_coerce_rect(entry.rect), window)
            if clipped is None:
                continue
            normalized.append(
                replace(
                    entry,
                    rect=clipped,
                    order=len(normalized),
                    row_idx=int(entry.row_idx or 0),
                    label=str(entry.label or ""),
                    metadata=_coerce_metadata(entry.metadata),
                )
            )
        self._entries = tuple(normalized)
        self._xs, self._ys, self._owners = self._build_partition()

    @classmethod
    def from_hits(
        cls,
        hits: Iterable[object],
        window_rect: RectLike,
        *,
        tolerance: float = 0.0,
        debug: bool = False,
    ) -> SpatialNavMap:
        """Build a map from VisibleControlHit-like objects or plain entries."""
        return cls(
            window_rect,
            (_coerce_entry(item) for item in hits),
            tolerance=tolerance,
            debug=debug,
        )

    @property
    def window_rect(self) -> RectTuple:
        return self._window

    @property
    def entries(self) -> tuple[ControlEntry, ...]:
        return self._entries

    @property
    def tolerance(self) -> float:
        return self._tolerance

    def _build_partition(
        self,
    ) -> tuple[
        tuple[float, ...],
        tuple[float, ...],
        tuple[tuple[int | None, ...], ...],
    ]:
        wx, wy, ww, wh = self._window
        if ww <= 0.0 or wh <= 0.0:
            return (), (), ()
        x_edges = {wx, wx + ww}
        y_edges = {wy, wy + wh}
        for entry in self._entries:
            left, top, right, bottom = _edges(entry.rect)
            x_edges.update((left, right))
            y_edges.update((top, bottom))
        xs = tuple(sorted(x_edges))
        ys = tuple(sorted(y_edges))
        nx = len(xs) - 1
        ny = len(ys) - 1
        owners: list[list[int | None]] = [[None] * nx for _ in range(ny)]
        for index, entry in enumerate(self._entries):
            left, top, right, bottom = _edges(entry.rect)
            ix0 = bisect_left(xs, left)
            ix1 = bisect_left(xs, right)
            iy0 = bisect_left(ys, top)
            iy1 = bisect_left(ys, bottom)
            for row_index in range(iy0, iy1):
                row = owners[row_index]
                for column_index in range(ix0, ix1):
                    row[column_index] = index
        return xs, ys, tuple(tuple(row) for row in owners)

    def _cell_indices(self, px: float, py: float) -> tuple[int, int] | None:
        xs = self._xs
        ys = self._ys
        if len(xs) < 2 or len(ys) < 2:
            return None
        if not (xs[0] <= px < xs[-1] and ys[0] <= py < ys[-1]):
            return None
        column = bisect_right(xs, px) - 1
        row = bisect_right(ys, py) - 1
        if column < 0 or column >= len(xs) - 1:
            return None
        if row < 0 or row >= len(ys) - 1:
            return None
        return column, row

    def hit_at(self, point: PointLike) -> ControlEntry | None:
        """Topmost control entry containing *point*, or None."""
        px, py = _coerce_point(point)
        indices = self._cell_indices(px, py)
        if indices is None:
            return None
        column, row = indices
        owner = self._owners[row][column]
        if owner is None:
            return None
        return self._entries[owner]

    def cell_of(self, point: PointLike) -> SpatialCell:
        """Return the compressed cell containing *point*.

        The result carries the compressed ``rect`` bounds, the owning
        ``entry`` (None for a free cell) and its ``region_id`` (None when
        free). Points outside the window return a free zero-size cell at the
        point.
        """
        px, py = _coerce_point(point)
        indices = self._cell_indices(px, py)
        if indices is None:
            return SpatialCell(rect=(px, py, 0.0, 0.0))
        column, row = indices
        xs = self._xs
        ys = self._ys
        owner = self._owners[row][column]
        entry = self._entries[owner] if owner is not None else None
        rect = (
            xs[column],
            ys[row],
            xs[column + 1] - xs[column],
            ys[row + 1] - ys[row],
        )
        return SpatialCell(
            rect=rect,
            entry=entry,
            region_id=None if entry is None else entry.region_id,
        )

    def neighbor_from_point(
        self,
        point: PointLike,
        direction: str,
        *,
        anchor_control: bool = True,
    ) -> ControlEntry | None:
        """Directional neighbor from *point*; None when no candidate exists.

        With ``anchor_control=True`` (default) a point inside a control uses
        that control's rectangle as the source, matching the click-anchors-
        control contract. With ``anchor_control=False`` the raw point is used
        even inside a control. A free point uses the point's window-local
        coordinates as a zero-size source.
        """
        normalized = _coerce_direction(direction)
        px, py = _coerce_point(point)
        if anchor_control:
            hit = self.hit_at((px, py))
            if hit is not None:
                return self._pick_neighbor(
                    normalized, source_rect=hit.rect, point=None, exclude=hit
                )
        return self._pick_neighbor(
            normalized, source_rect=None, point=(px, py), exclude=None
        )

    def neighbor_from_control(
        self, control_or_hit: object, direction: str
    ) -> ControlEntry | None:
        """Directional neighbor from a control entry, widget/control, or key."""
        normalized = _coerce_direction(direction)
        source = self._resolve_entry(control_or_hit)
        if source is None:
            return None
        return self._pick_neighbor(
            normalized,
            source_rect=source.rect,
            point=None,
            exclude=source,
            prefer_contained=True,
        )

    def _resolve_entry(self, target: object) -> ControlEntry | None:
        if isinstance(target, ControlEntry):
            for entry in self._entries:
                if entry is target:
                    return entry
            for entry in self._entries:
                if entry.order == target.order and entry.rect == target.rect:
                    return entry
            for entry in self._entries:
                if (
                    target.key is not None
                    and entry.key == target.key
                ) or (
                    target.control is not None
                    and entry.control is target.control
                ):
                    return entry
            if target.key is not None:
                target = target.key
            elif target.control is not None:
                target = target.control
            else:
                return None
        if isinstance(target, str):
            for entry in self._entries:
                if entry.key == target:
                    return entry
            for entry in self._entries:
                if entry.control == target:
                    return entry
            return None
        for entry in self._entries:
            if entry.control is target:
                return entry
        for entry in self._entries:
            try:
                if entry.control == target:
                    return entry
            except Exception:
                continue
        return None

    def _pick_neighbor(
        self,
        direction: str,
        *,
        source_rect: RectTuple | None,
        point: PointTuple | None,
        exclude: ControlEntry | None,
        prefer_contained: bool = False,
    ) -> ControlEntry | None:
        if source_rect is not None:
            source_left, source_top, source_right, source_bottom = _edges(
                source_rect
            )
            source_cx, source_cy = _center(source_rect)
        else:
            assert point is not None
            px, py = point
        tolerance = self._tolerance
        best_contained_score: tuple[object, ...] | None = None
        best_contained: ControlEntry | None = None
        best_score: tuple[object, ...] | None = None
        best_entry: ControlEntry | None = None
        for entry in self._entries:
            if exclude is not None and entry.order == exclude.order:
                continue
            left, top, right, bottom = _edges(entry.rect)
            if source_rect is not None:
                if prefer_contained and _strictly_contained(
                    entry.rect, source_rect, tolerance
                ):
                    center_x = (left + right) / 2.0
                    center_y = (top + bottom) / 2.0
                    if direction == "down":
                        delta = center_y - source_cy
                        cross = abs(center_x - source_cx)
                    elif direction == "up":
                        delta = source_cy - center_y
                        cross = abs(center_x - source_cx)
                    elif direction == "right":
                        delta = center_x - source_cx
                        cross = abs(center_y - source_cy)
                    else:
                        delta = source_cx - center_x
                        cross = abs(center_y - source_cy)
                    if delta > 0.0:
                        contained_score: tuple[object, ...] = (
                            delta,
                            cross,
                            entry.rect,
                            entry.key or "",
                            entry.label,
                            entry.region_id or "",
                            entry.row_idx,
                            entry.order,
                        )
                        if (
                            best_contained_score is None
                            or contained_score < best_contained_score
                        ):
                            best_contained_score = contained_score
                            best_contained = entry
                if direction == "down":
                    gap = top - source_bottom
                    if gap < -tolerance:
                        continue
                    perp_interval = _interval_distance(
                        source_left, source_right, left, right
                    )
                    perp_distance = abs((left + right) / 2.0 - source_cx)
                elif direction == "up":
                    gap = source_top - bottom
                    if gap < -tolerance:
                        continue
                    perp_interval = _interval_distance(
                        source_left, source_right, left, right
                    )
                    perp_distance = abs((left + right) / 2.0 - source_cx)
                elif direction == "right":
                    gap = left - source_right
                    if gap < -tolerance:
                        continue
                    perp_interval = _interval_distance(
                        source_top, source_bottom, top, bottom
                    )
                    perp_distance = abs((top + bottom) / 2.0 - source_cy)
                else:
                    gap = source_left - right
                    if gap < -tolerance:
                        continue
                    perp_interval = _interval_distance(
                        source_top, source_bottom, top, bottom
                    )
                    perp_distance = abs((top + bottom) / 2.0 - source_cy)
                score = (
                    max(0.0, gap),
                    perp_interval,
                    perp_distance,
                    entry.rect,
                    entry.key or "",
                    entry.label,
                    entry.region_id or "",
                    entry.row_idx,
                    entry.order,
                )
            else:
                if direction == "down":
                    gap = top - py
                    overlaps = left <= px < right
                    perp_distance = abs((left + right) / 2.0 - px)
                elif direction == "up":
                    gap = py - bottom
                    overlaps = left <= px < right
                    perp_distance = abs((left + right) / 2.0 - px)
                elif direction == "right":
                    gap = left - px
                    overlaps = top <= py < bottom
                    perp_distance = abs((top + bottom) / 2.0 - py)
                else:
                    gap = px - right
                    overlaps = top <= py < bottom
                    perp_distance = abs((top + bottom) / 2.0 - py)
                if gap < -tolerance:
                    continue
                score = (
                    0 if overlaps else 1,
                    max(0.0, gap),
                    perp_distance,
                    entry.rect,
                    entry.key or "",
                    entry.label,
                    entry.region_id or "",
                    entry.row_idx,
                    entry.order,
                )
            if best_score is None or score < best_score:
                best_score = score
                best_entry = entry
        if best_contained is not None:
            return best_contained
        if best_entry is not None or source_rect is not None:
            return best_entry
        # Point source with no strict rect-edge candidate: allow candidates
        # whose center lies strictly ahead in the requested direction.
        assert point is not None
        for entry in self._entries:
            if exclude is not None and entry.order == exclude.order:
                continue
            left, top, right, bottom = _edges(entry.rect)
            center_x = (left + right) / 2.0
            center_y = (top + bottom) / 2.0
            if direction == "down":
                if not center_y > py:
                    continue
                gap = top - py
                overlaps = left <= px < right
                perp_distance = abs(center_x - px)
            elif direction == "up":
                if not center_y < py:
                    continue
                gap = py - bottom
                overlaps = left <= px < right
                perp_distance = abs(center_x - px)
            elif direction == "right":
                if not center_x > px:
                    continue
                gap = left - px
                overlaps = top <= py < bottom
                perp_distance = abs(center_y - py)
            else:
                if not center_x < px:
                    continue
                gap = px - right
                overlaps = top <= py < bottom
                perp_distance = abs(center_y - py)
            score = (
                0 if overlaps else 1,
                max(0.0, gap),
                perp_distance,
                entry.rect,
                entry.key or "",
                entry.label,
                entry.region_id or "",
                entry.row_idx,
                entry.order,
            )
            if best_score is None or score < best_score:
                best_score = score
                best_entry = entry
        return best_entry


__all__ = [
    "ControlEntry",
    "PointLike",
    "PointTuple",
    "RectLike",
    "RectTuple",
    "SpatialCell",
    "SpatialNavMap",
]
