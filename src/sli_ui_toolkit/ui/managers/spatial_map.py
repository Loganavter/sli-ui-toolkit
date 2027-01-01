"""Pure 2D spatial navigation model for window-local control rectangles.

Coordinates are window-local logical pixels (no DPR scaling, no global
coordinates). Rectangles are normalized to ``(x, y, width, height)`` tuples
where containment is half-open: ``x <= px < x + width`` and
``y <= py < y + height``. Input ``QRect``/``QRectF``/``QPoint``/``QPointF``
and plain tuples are accepted and converted to these tuples.

The module publishes one immutable :class:`NavSnapshot` per dispatch and one
target-selection primitive, :func:`select_target`. Both cursor points (a
zero-size rect source) and focused control rectangles use the same strict
directional-band rule: a candidate must be strictly ahead along the requested
axis AND intersect the source's perpendicular interval within tolerance (a
point coordinate must lie inside the candidate's perpendicular span). Ranking
is deterministic: ``(directional gap, perpendicular distance, rect, key,
order)``. Contained children strictly inside a control source are considered
first as a pre-pass. There is no center fallback and no off-axis gap winner;
when no candidate is in band the result is ``None`` and the caller does not
move focus.

Scroll containers are coordinate scopes, not synthetic targets: targets carry
``scroll_scope`` and use their layout rectangle within a scope query, while an
explicit :func:`scope_entry` resolves the declared entering-edge row/column of
a scope. A control outside any scope sees a scope only through its viewport
boundary in :attr:`NavSnapshot.scopes`, never through offscreen content
spilling over outer controls.
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from .navigation_trace import MAX_CANDIDATES, widget_ref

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


@dataclass(frozen=True)
class NavPoint:
    """One window-local cursor point used as a zero-size navigation source."""

    x: float
    y: float

    @property
    def rect(self) -> RectTuple:
        return (float(self.x), float(self.y), 0.0, 0.0)


@dataclass(frozen=True)
class NavTarget:
    """One published navigation target in window-local logical pixels.

    ``rect`` is the clipped visible rectangle for a normal control or the
    layout rectangle inside a scroll scope; ``layout_rect`` and
    ``visible_rect`` keep both projections when the publisher has them.
    ``order`` is the snapshot publication order (later entries are topmost).
    """

    rect: RectTuple = (0.0, 0.0, 0.0, 0.0)
    widget: object | None = None
    key: str = ""
    region_id: str | None = None
    row_idx: int = 0
    scroll_scope: int | None = None
    capabilities: frozenset[object] = field(default_factory=frozenset)
    sub_targets: tuple[object, ...] = ()
    order: int = 0
    label: str = ""
    control: object | None = None
    metadata: Mapping[str, object] = field(default_factory=dict)
    layout_rect: RectTuple | None = None
    visible_rect: RectTuple | None = None
    is_scope_boundary: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "rect", _coerce_rect(self.rect))
        if self.layout_rect is not None:
            object.__setattr__(self, "layout_rect", _coerce_rect(self.layout_rect))
        if self.visible_rect is not None:
            object.__setattr__(
                self, "visible_rect", _coerce_rect(self.visible_rect)
            )
        if not isinstance(self.capabilities, frozenset):
            object.__setattr__(
                self, "capabilities", frozenset(self.capabilities)
            )
        object.__setattr__(self, "sub_targets", tuple(self.sub_targets))


@dataclass(frozen=True)
class NavScope:
    """Visible viewport boundary of one scroll scope in window-local pixels."""

    scope_id: int
    rect: RectTuple
    region_id: str | None = None
    order: int = 0
    viewport: object | None = None


@dataclass(frozen=True)
class NavSnapshot:
    """Immutable window-local navigation publication for one dispatch."""

    window: object | None = None
    window_rect: RectTuple = (0.0, 0.0, 0.0, 0.0)
    targets: tuple[NavTarget, ...] = ()
    active_sub_target: object | None = None
    edges: Mapping[str, str] = field(default_factory=dict)
    source_rect: RectTuple | None = None
    scopes: Mapping[int, NavScope] = field(default_factory=dict)

    def target_for(self, widget: object | None) -> NavTarget | None:
        if widget is None:
            return None
        for target in self.targets:
            if target.widget is widget:
                return target
        return None


def _number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number, got {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite")
    return result


def _coerce_point(point: PointLike | object) -> PointTuple:
    if isinstance(point, NavPoint):
        return _number(point.x, "point.x"), _number(point.y, "point.y")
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


def _source_rect(source: object) -> tuple[RectTuple, bool]:
    """Return ``(window-local rect, is_point)`` for a selection source."""
    if isinstance(source, NavTarget):
        rect = _coerce_rect(source.rect)
    elif isinstance(source, ControlEntry):
        rect = _coerce_rect(source.rect)
    elif isinstance(source, NavPoint):
        return (float(source.x), float(source.y), 0.0, 0.0), True
    elif isinstance(source, (tuple, list)) or (
        isinstance(source, Sequence) and not isinstance(source, (str, bytes))
    ):
        values = list(source)
        if len(values) == 2:
            px, py = _coerce_point(values)
            return (px, py, 0.0, 0.0), True
        if len(values) == 4:
            rect = _coerce_rect(values)
        else:
            raise ValueError("source sequence must be (x, y) or (x, y, w, h)")
    else:
        width_attr = getattr(source, "width", None)
        height_attr = getattr(source, "height", None)
        if callable(width_attr) and callable(height_attr):
            rect = _coerce_rect(source)
        elif callable(getattr(source, "x", None)) or hasattr(source, "x"):
            px, py = _coerce_point(source)
            return (px, py, 0.0, 0.0), True
        else:
            rect = _coerce_rect(source)
    if rect[2] == 0.0 and rect[3] == 0.0:
        return rect, True
    return rect, False


def _normalize_exclude(exclude: object) -> tuple[object, ...]:
    if exclude is None:
        return ()
    if isinstance(exclude, (str, bytes, NavTarget, ControlEntry)):
        return (exclude,)
    if isinstance(exclude, Iterable) and not isinstance(exclude, Mapping):
        return tuple(exclude)
    return (exclude,)


def _is_excluded(target: NavTarget, exclude: tuple[object, ...]) -> bool:
    for item in exclude:
        if item is target:
            return True
        if isinstance(item, NavTarget):
            if item is target:
                return True
            if item.order == target.order and item.key == target.key:
                return True
            if item.widget is not None and item.widget is target.widget:
                return True
        elif isinstance(item, ControlEntry):
            if item.order == target.order and item.key == target.key:
                return True
            if item.control is not None and item.control is target.control:
                return True
            if item.control is not None and item.control is target.widget:
                return True
        elif isinstance(item, str):
            if target.key == item:
                return True
        elif item is not None and (
            item is target.widget or item is target.control
        ):
            return True
        else:
            if getattr(item, "order", None) == target.order and target.key == getattr(item, "key", None):
                return True
    return False


def _boundary_target(scope: NavScope) -> NavTarget:
    return NavTarget(
        rect=scope.rect,
        widget=scope.viewport,
        key=f"scope:{scope.scope_id}",
        region_id=scope.region_id,
        row_idx=-1,
        scroll_scope=scope.scope_id,
        order=scope.order,
        label=f"scope:{scope.scope_id}",
        metadata={"scope_boundary": True, "viewport": scope.viewport},
        is_scope_boundary=True,
    )


def _classify_candidates(
    snapshot: NavSnapshot,
    *,
    region_id: str | None,
    scope: int | None,
    exclude: tuple[object, ...],
) -> list[tuple[NavTarget, RectTuple, str, str]]:
    """Every candidate with its eligibility gate, in selector order.

    Status is eligible, excluded or out_of_scope; the eligible subset and
    order are exactly what the selector scores.
    """
    out: list[tuple[NavTarget, RectTuple, str, str]] = []
    if scope is not None:
        for target in snapshot.targets:
            effective = target.layout_rect if target.layout_rect is not None else target.rect
            if target.is_scope_boundary:
                out.append((target, effective, "out_of_scope", "scope boundary target"))
                continue
            if target.scroll_scope != scope:
                out.append(
                    (
                        target,
                        effective,
                        "out_of_scope",
                        f"scope mismatch (wanted {scope!r}, target {target.scroll_scope!r})",
                    )
                )
                continue
            if region_id is not None and target.region_id != region_id:
                out.append(
                    (target, effective, "out_of_scope", f"region filter {region_id!r}")
                )
                continue
            if _is_excluded(target, exclude):
                out.append(
                    (target, effective, "excluded", "excluded (source or explicit exclude)")
                )
                continue
            out.append((target, effective, "eligible", ""))
        return out
    for target in snapshot.targets:
        effective = target.visible_rect if target.visible_rect is not None else target.rect
        if target.is_scope_boundary or target.scroll_scope is not None:
            why = (
                "scope boundary target"
                if target.is_scope_boundary
                else f"scroll scope {target.scroll_scope!r}"
            )
            out.append((target, effective, "out_of_scope", why))
            continue
        if region_id is not None and target.region_id != region_id:
            out.append(
                (target, effective, "out_of_scope", f"region filter {region_id!r}")
            )
            continue
        if _is_excluded(target, exclude):
            out.append(
                (target, effective, "excluded", "excluded (source or explicit exclude)")
            )
            continue
        out.append((target, effective, "eligible", ""))
    for _scope_id, scope_box in snapshot.scopes.items():
        boundary = _boundary_target(scope_box)
        rect = scope_box.rect
        if region_id is not None and scope_box.region_id != region_id:
            out.append(
                (boundary, rect, "out_of_scope", f"region filter {region_id!r}")
            )
            continue
        if _is_excluded(boundary, exclude):
            out.append(
                (boundary, rect, "excluded", "excluded (source or explicit exclude)")
            )
            continue
        out.append((boundary, rect, "eligible", ""))
    return out


def _band_metrics(
    direction: str,
    source_rect: RectTuple,
    point_source: bool,
    target_rect: RectTuple,
    tolerance: float,
) -> tuple[float, float, bool]:
    """Return ``(raw directional gap, perpendicular distance, perp_ok)``."""
    sx, sy, sw, sh = source_rect
    s_left, s_top, s_right, s_bottom = _edges(source_rect)
    tx, ty, tw, th = target_rect
    t_left, t_top, t_right, t_bottom = _edges(target_rect)
    if direction == "down":
        gap = t_top - s_bottom
        if point_source:
            perp_ok = t_left - tolerance <= sx <= t_right + tolerance
        else:
            perp_ok = (
                _interval_distance(s_left, s_right, t_left, t_right) <= tolerance
            )
        perp_distance = abs((t_left + t_right) / 2.0 - (s_left + s_right) / 2.0)
    elif direction == "up":
        gap = s_top - t_bottom
        if point_source:
            perp_ok = t_left - tolerance <= sx <= t_right + tolerance
        else:
            perp_ok = (
                _interval_distance(s_left, s_right, t_left, t_right) <= tolerance
            )
        perp_distance = abs((t_left + t_right) / 2.0 - (s_left + s_right) / 2.0)
    elif direction == "right":
        gap = t_left - s_right
        if point_source:
            perp_ok = t_top - tolerance <= sy <= t_bottom + tolerance
        else:
            perp_ok = (
                _interval_distance(s_top, s_bottom, t_top, t_bottom) <= tolerance
            )
        perp_distance = abs((t_top + t_bottom) / 2.0 - (s_top + s_bottom) / 2.0)
    else:
        gap = s_left - t_right
        if point_source:
            perp_ok = t_top - tolerance <= sy <= t_bottom + tolerance
        else:
            perp_ok = (
                _interval_distance(s_top, s_bottom, t_top, t_bottom) <= tolerance
            )
        perp_distance = abs((t_top + t_bottom) / 2.0 - (s_top + s_bottom) / 2.0)
    return gap, perp_distance, perp_ok


def _score_band(
    direction: str,
    source_rect: RectTuple,
    point_source: bool,
    target_rect: RectTuple,
    tolerance: float,
) -> tuple[float, float] | None:
    """Return ``(directional gap, perpendicular center distance)`` or None."""
    gap, perp_distance, perp_ok = _band_metrics(
        direction, source_rect, point_source, target_rect, tolerance
    )
    if not perp_ok:
        return None
    if gap < -tolerance:
        return None
    return max(0.0, gap), perp_distance


def _explain_widget(target: NavTarget) -> dict[str, Any]:
    ref = widget_ref(target.widget)
    if ref is not None:
        return ref
    label = target.label or target.key or "target"
    kind = "scope" if target.is_scope_boundary else "target"
    return {"type": kind, "object_name": "", "label": label, "window_rect": None}


def _write_explain(
    explain: dict[str, Any],
    *,
    direction: str,
    source_rect: RectTuple | None,
    point_source: bool | None,
    region_filter: str | None,
    scope: int | None,
    tolerance: float,
    total_candidates: int,
    eligible_count: int,
    reason: str | None,
    records: list[dict[str, Any]],
) -> None:
    explain.clear()
    explain.update(
        {
            "direction": direction,
            "source_rect": (
                None if source_rect is None else [float(v) for v in source_rect]
            ),
            "point_source": point_source,
            "region_filter": region_filter,
            "scope": scope,
            "tolerance": float(tolerance),
            "total_candidates": int(total_candidates),
            "eligible_count": int(eligible_count),
            "reason": reason,
            "candidates": records[:MAX_CANDIDATES],
        }
    )


def _record(
    target: NavTarget,
    rect: RectTuple,
    *,
    verdict: str,
    gap: float | None,
    perp: float | None,
    why: str,
) -> dict[str, Any]:
    return {
        "widget": _explain_widget(target),
        "region_id": target.region_id,
        "key": target.key,
        "rect": [float(v) for v in rect],
        "verdict": verdict,
        "gap": None if gap is None else float(gap),
        "perp": None if perp is None else float(perp),
        "why": why,
    }


def select_target(
    snapshot: NavSnapshot,
    source: NavTarget | NavPoint | RectLike | PointLike | object,
    direction: str,
    *,
    exclude: object = None,
    band_tolerance: float = 0.0,
    region_id: str | None = None,
    scope: int | None = None,
    explain: dict[str, Any] | None = None,
) -> NavTarget | None:
    """Single strict directional-band rule for arrows AND click-origin.

    Eligibility: strictly ahead along ``direction`` (touching allowed; for a
    zero-size/point source the candidate near edge must be at or beyond the
    point) AND the perpendicular intervals intersect within
    ``band_tolerance`` (for a point source the candidate's perpendicular span
    must contain the point coordinate within tolerance). Ranking is
    ``(direction gap, perpendicular distance, rect, key, order)``.
    Strictly-contained children of a control source are considered first
    (pre-pass). No center fallback; no off-axis gap winner: an empty eligible
    set returns ``None`` and the caller leaves focus unchanged.

    When *explain* is a dict it is filled in place from this same selection:
    direction/source/filters/counts/reason and per-candidate verdicts
    (winner, behind, off_band, excluded, out_of_scope). Candidates ahead and
    in band that lose ranking are reported as behind with why="lost rank: ...";
    the verdict vocabulary is fixed so consumers only branch on those five
    values.
    """
    normalized = _coerce_direction(direction)
    tolerance = _normalize_tolerance(band_tolerance)
    resolved_source: object = source
    if isinstance(source, str):
        matched = next(
            (target for target in snapshot.targets if target.key == source),
            None,
        )
        if matched is None:
            if explain is not None:
                _write_explain(
                    explain,
                    direction=normalized,
                    source_rect=None,
                    point_source=None,
                    region_filter=region_id,
                    scope=scope,
                    tolerance=tolerance,
                    total_candidates=len(snapshot.targets),
                    eligible_count=0,
                    reason=f"source key {source!r} not found",
                    records=[],
                )
            return None
        resolved_source = matched
    elif not isinstance(source, (NavTarget, NavPoint, ControlEntry)):
        for candidate in snapshot.targets:
            if candidate.widget is source or candidate.control is source:
                resolved_source = candidate
                break
    source_rect, point_source = _source_rect(resolved_source)
    excluded = list(_normalize_exclude(exclude))
    if isinstance(resolved_source, NavTarget) and not resolved_source.is_scope_boundary:
        excluded.append(resolved_source)
    exclude_tuple = tuple(excluded)
    entries = _classify_candidates(
        snapshot,
        region_id=region_id,
        scope=scope,
        exclude=exclude_tuple,
    )
    work: list[dict[str, Any]] = []
    eligible_work: list[dict[str, Any]] = []
    for target, rect, status, why in entries:
        item: dict[str, Any] = {
            "target": target,
            "rect": rect,
            "status": status,
            "why": why,
            "gap": None,
            "perp": None,
            "verdict": None if status == "eligible" else status,
        }
        work.append(item)
        if status == "eligible":
            eligible_work.append(item)

    def emit(reason: str | None, winner: dict[str, Any] | None) -> None:
        if explain is None:
            return
        ordered = list(work)
        if winner is not None:
            ordered = [winner] + [item for item in work if item is not winner]
        records = [
            _record(
                item["target"],
                item["rect"],
                verdict=str(item["verdict"]),
                gap=item["gap"],
                perp=item["perp"],
                why=str(item["why"]),
            )
            for item in ordered
        ]
        _write_explain(
            explain,
            direction=normalized,
            source_rect=source_rect,
            point_source=point_source,
            region_filter=region_id,
            scope=scope,
            tolerance=tolerance,
            total_candidates=len(work),
            eligible_count=len(eligible_work),
            reason=reason,
            records=records,
        )

    if not eligible_work:
        emit(
            f"no eligible targets (region_filter={region_id!r}, scope={scope!r})",
            None,
        )
        return None

    if not point_source:
        sx, sy, sw, sh = source_rect
        source_cx, source_cy = _center(source_rect)
        best_contained_score: tuple[object, ...] | None = None
        best_contained_item: dict[str, Any] | None = None
        for item in eligible_work:
            target = item["target"]
            rect = item["rect"]
            if target.is_scope_boundary:
                continue
            if not _strictly_contained(rect, source_rect, tolerance):
                continue
            left, top, right, bottom = _edges(rect)
            center_x = (left + right) / 2.0
            center_y = (top + bottom) / 2.0
            if normalized == "down":
                delta = center_y - source_cy
                cross = abs(center_x - source_cx)
            elif normalized == "up":
                delta = source_cy - center_y
                cross = abs(center_x - source_cx)
            elif normalized == "right":
                delta = center_x - source_cx
                cross = abs(center_y - source_cy)
            else:
                delta = source_cx - center_x
                cross = abs(center_y - source_cy)
            if delta <= 0.0:
                continue
            contained_score: tuple[object, ...] = (
                delta,
                cross,
                rect,
                target.key,
                target.order,
            )
            item["contained_score"] = contained_score
            item["contained_delta"] = delta
            item["contained_cross"] = cross
            if (
                best_contained_score is None
                or contained_score < best_contained_score
            ):
                best_contained_score = contained_score
                best_contained_item = item
        if best_contained_item is not None:
            for item in eligible_work:
                gap, perp, perp_ok = _band_metrics(
                    normalized, source_rect, point_source, item["rect"], tolerance
                )
                item["gap"] = gap
                item["perp"] = perp
                if item is best_contained_item:
                    item["verdict"] = "winner"
                    item["why"] = (
                        "strictly contained child: "
                        f"delta={item.get('contained_delta', 0.0):.2f}, "
                        f"cross={item.get('contained_cross', 0.0):.2f}"
                    )
                elif item.get("contained_score") is not None:
                    item["verdict"] = "behind"
                    item["why"] = (
                        "lost contained rank: "
                        f"delta={item.get('contained_delta', 0.0):.2f}, "
                        f"cross={item.get('contained_cross', 0.0):.2f}"
                    )
                elif not perp_ok:
                    item["verdict"] = "off_band"
                    item["why"] = f"off perpendicular band (tolerance={tolerance:g})"
                elif gap < -tolerance:
                    item["verdict"] = "behind"
                    item["why"] = f"behind source: gap={gap:.2f} (< {-tolerance:g})"
                else:
                    item["verdict"] = "behind"
                    item["why"] = (
                        f"lost rank: gap={max(0.0, gap):.2f}, perp={perp:.2f}"
                    )
            emit(None, best_contained_item)
            return best_contained_item["target"]

    best_score: tuple[object, ...] | None = None
    best_item: dict[str, Any] | None = None
    for item in eligible_work:
        target = item["target"]
        rect = item["rect"]
        gap, perp, perp_ok = _band_metrics(
            normalized, source_rect, point_source, rect, tolerance
        )
        item["gap"] = gap
        item["perp"] = perp
        item["perp_ok"] = perp_ok
        if not perp_ok or gap < -tolerance:
            continue
        scored = (max(0.0, gap), perp)
        item["scored"] = scored
        score: tuple[object, ...] = (
            scored[0],
            scored[1],
            rect,
            target.key,
            target.order,
        )
        if best_score is None or score < best_score:
            best_score = score
            best_item = item
    if best_item is not None:
        for item in eligible_work:
            if item is best_item:
                item["verdict"] = "winner"
                item["why"] = (
                    f"selected: gap={item['scored'][0]:.2f}, perp={item['scored'][1]:.2f}"
                )
            elif item.get("scored") is not None:
                item["verdict"] = "behind"
                item["why"] = (
                    f"lost rank: gap={item['scored'][0]:.2f}, perp={item['scored'][1]:.2f}"
                )
            elif not item.get("perp_ok", False):
                item["verdict"] = "off_band"
                item["why"] = f"off perpendicular band (tolerance={tolerance:g})"
            else:
                item["verdict"] = "behind"
                item["why"] = (
                    f"behind source: gap={item['gap']:.2f} (< {-tolerance:g})"
                )
        emit(None, best_item)
        return best_item["target"]

    counts: dict[str, int] = {}
    for item in eligible_work:
        if item.get("scored") is None:
            if not item.get("perp_ok", False):
                item["verdict"] = "off_band"
                item["why"] = f"off perpendicular band (tolerance={tolerance:g})"
            else:
                item["verdict"] = "behind"
                item["why"] = (
                    f"behind source: gap={item['gap']:.2f} (< {-tolerance:g})"
                )
        counts[str(item["verdict"])] = counts.get(str(item["verdict"]), 0) + 1
    parts = ", ".join(
        f"{counts[name]} {name}"
        for name in ("off_band", "behind")
        if counts.get(name)
    )
    reason = (
        f"{parts} (tolerance={tolerance:g})"
        if parts
        else "no in-band target"
    )
    emit(reason, None)
    return None


def scope_entry(
    snapshot: NavSnapshot,
    scope: int | str,
    direction: str,
    *,
    explain: dict[str, Any] | None = None,
) -> NavTarget | None:
    """Declared entering-edge row/column target of a scope.

    A scroll scope (its viewport id) or a declared region id enters on its
    edge row (last declared row when moving up, first row when moving down)
    or its entering edge column for horizontal moves. Focusing the returned
    target scrolls it into view via the runtime's ensure-visible step.

    When *explain* is a dict it is filled in place from this same choice:
    winner is the chosen entering-edge target, non-members are out_of_scope,
    other members are behind (row/cell that lost entry rank) with gap/perp
    filled where the rank measures them.
    """
    normalized = _coerce_direction(direction)
    members: list[tuple[NavTarget, RectTuple, dict[str, Any]]] = []
    work: list[dict[str, Any]] = []
    for target in snapshot.targets:
        effective = target.layout_rect if target.layout_rect is not None else target.rect
        rec: dict[str, Any] = {
            "target": target,
            "rect": effective,
            "gap": None,
            "perp": None,
        }
        work.append(rec)
        if target.is_scope_boundary:
            rec["verdict"] = "out_of_scope"
            rec["why"] = "scope boundary target"
            continue
        if isinstance(scope, str):
            matched = target.region_id == scope
        else:
            matched = target.scroll_scope == scope
        if not matched:
            rec["verdict"] = "out_of_scope"
            rec["why"] = f"outside scope {scope!r}"
            continue
        members.append((target, effective, rec))
    source = snapshot.source_rect

    def emit(
        chosen: NavTarget | None, reason: str | None
    ) -> None:
        if explain is None:
            return
        ordered = list(work)
        if chosen is not None:
            ordered = [
                rec for rec in work if rec["target"] is chosen
            ] + [rec for rec in work if rec["target"] is not chosen]
        records = [
            _record(
                rec["target"],
                rec["rect"],
                verdict=str(rec["verdict"]),
                gap=rec["gap"],
                perp=rec["perp"],
                why=str(rec["why"]),
            )
            for rec in ordered
        ]
        _write_explain(
            explain,
            direction=normalized,
            source_rect=source,
            point_source=False,
            region_filter=scope if isinstance(scope, str) else None,
            scope=None if isinstance(scope, str) else int(scope),
            tolerance=0.0,
            total_candidates=len(work),
            eligible_count=len(members),
            reason=reason,
            records=records,
        )

    if not members:
        emit(None, f"no members in scope {scope!r}")
        return None
    chosen_target: NavTarget | None = None

    if normalized in ("up", "down"):
        if normalized == "up":
            edge_row = max(target.row_idx for target, _, _ in members)
        else:
            edge_row = min(target.row_idx for target, _, _ in members)
        row_members = [
            item for item in members if item[0].row_idx == edge_row
        ]
        if not row_members:
            row_members = members

        def vertical_key(
            item: tuple[NavTarget, RectTuple, dict[str, Any]],
        ) -> tuple[object, ...]:
            target, rect, rec = item
            if source is not None:
                sx, sy, sw, sh = source
                s_left, s_right = sx, sx + sw
                left, _top, right, _bottom = _edges(rect)
                overlaps = min(s_right, right) > max(s_left, left)
                gap = (
                    0.0
                    if overlaps
                    else (s_left - right if right <= s_left else left - s_right)
                )
                center = abs((left + right) / 2.0 - (s_left + s_right) / 2.0)
                rec["gap"] = gap
                rec["perp"] = center
                return (0 if overlaps else 1, gap, center, target.order)
            rec["gap"] = 0.0
            rec["perp"] = 0.0
            return (0, 0.0, 0.0, target.order)

        chosen_item = min(row_members, key=vertical_key)
        chosen_target = chosen_item[0]
        chosen_rec = chosen_item[2]
        for target, _rect, rec in members:
            if target is chosen_target:
                rec["verdict"] = "winner"
                rec["why"] = f"entering edge row={edge_row}"
            else:
                rec["verdict"] = "behind"
                rec["why"] = f"row={target.row_idx} lost to entering edge row={edge_row}"
        emit(chosen_target, None)
        _ = chosen_rec
        return chosen_target

    # Horizontal entry: choose the row aligned with the source y band, then
    # the entering edge cell of that row.
    rows: dict[int, list[tuple[NavTarget, RectTuple, dict[str, Any]]]] = {}
    for item in members:
        rows.setdefault(item[0].row_idx, []).append(item)
    row_items = sorted(rows.items(), key=lambda pair: pair[0])

    def horizontal_row_key(
        pair: tuple[int, list[tuple[NavTarget, RectTuple, dict[str, Any]]]],
    ) -> tuple[object, ...]:
        row_idx, items = pair
        if source is None:
            return (0, 0.0, min(target.order for target, _, _ in items), row_idx)
        sx, sy, sw, sh = source
        s_top, s_bottom = sy, sy + sh
        best_gap = float("inf")
        best_order = min(target.order for target, _, _ in items)
        for target, rect, rec in items:
            _left, top, _right, bottom = _edges(rect)
            overlaps = min(s_bottom, bottom) > max(s_top, top)
            gap = (
                0.0
                if overlaps
                else (s_top - bottom if bottom <= s_top else top - s_bottom)
            )
            rec["gap"] = gap
            if gap < best_gap or (gap == best_gap and target.order < best_order):
                best_gap = gap
                best_order = target.order
        return (0 if best_gap == 0.0 else 1, best_gap, best_order, row_idx)

    chosen_row_idx, chosen_row = min(row_items, key=horizontal_row_key)
    if normalized == "left":
        chosen_target, _, _ = max(chosen_row, key=lambda item: item[0].order)
    else:
        chosen_target, _, _ = min(chosen_row, key=lambda item: item[0].order)
    for target, _rect, rec in members:
        if target is chosen_target:
            rec["verdict"] = "winner"
            rec["why"] = f"entering edge cell of row={chosen_row_idx}"
        else:
            rec["verdict"] = "behind"
            rec["why"] = (
                f"row={target.row_idx} not entering edge cell "
                f"of row={chosen_row_idx}"
            )
    emit(chosen_target, None)
    return chosen_target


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
        self._snapshot = NavSnapshot(
            window=None,
            window_rect=window,
            targets=tuple(
                NavTarget(
                    rect=entry.rect,
                    widget=(
                        getattr(entry.control, "widget", entry.control)
                        if entry.control is not None
                        else None
                    ),
                    key=entry.key or "",
                    region_id=entry.region_id,
                    row_idx=entry.row_idx,
                    order=entry.order,
                    label=entry.label,
                    control=entry.control,
                    metadata=entry.metadata,
                    layout_rect=entry.rect,
                    visible_rect=entry.rect,
                )
                for entry in self._entries
            ),
        )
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
        **_legacy_kwargs: object,
    ) -> ControlEntry | None:
        """Strict directional-band neighbor from the raw point source.

        Extra keyword arguments are absorbed only until the devtools probe
        migrates to ``select_target``; the point is always a zero-size source
        under the canonical rule.
        """
        del _legacy_kwargs
        normalized = _coerce_direction(direction)
        px, py = _coerce_point(point)
        target = select_target(
            self._snapshot,
            NavPoint(px, py),
            normalized,
            band_tolerance=self._tolerance,
        )
        return self._entry_for_target(target)

    def neighbor_from_control(
        self, control_or_hit: object, direction: str
    ) -> ControlEntry | None:
        """Strict directional-band neighbor from a control entry, widget/control, or key."""
        normalized = _coerce_direction(direction)
        source = self._resolve_entry(control_or_hit)
        if source is None:
            return None
        target = self._snapshot.targets[source.order]
        selected = select_target(
            self._snapshot,
            target,
            normalized,
            exclude=(target,),
            band_tolerance=self._tolerance,
        )
        return self._entry_for_target(selected)

    def _entry_for_target(self, target: NavTarget | None) -> ControlEntry | None:
        if target is None or target.is_scope_boundary:
            return None
        if 0 <= target.order < len(self._entries):
            return self._entries[target.order]
        return None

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


__all__ = [
    "ControlEntry",
    "NavPoint",
    "NavScope",
    "NavSnapshot",
    "NavTarget",
    "PointLike",
    "PointTuple",
    "RectLike",
    "RectTuple",
    "SpatialCell",
    "SpatialNavMap",
    "scope_entry",
    "select_target",
]
