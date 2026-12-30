"""2D layout map of the controls in a live window, for geometry-aware navigation probes.

``LayoutMap`` snapshots every control under a root window in window coordinates:
its rect and centre, visibility and focus flags, parent/container ids, the
topmost occluder over its unoccluded samples and the visible sample points a
geometry-aware monkey should click (occlusion and sample geometry are computed
lazily on first access, so refreshing performs no hit-tests). Rows and columns are bands by centre with a
tolerant half-size band width; ``nearest``/``neighbors`` answer directional
geometry queries and ``overlaps`` reports significant non-parent overlaps between
enabled focusable controls.

Coordinates are read from the live widgets on ``refresh()`` (``mapTo(window, ...)``)
and every public record is plain JSON-serialisable data (rects, centres, labels)
so a trace replays byte-identically from the same window state.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .nav_probe import _label

_DIRECTIONS = ("Up", "Down", "Left", "Right")


class ControlBox:
    """One mapped control in window coordinates.

    Occlusion and sample geometry (``occluder``, ``visible_rect``,
    ``visible_fraction``, ``sample_points``) is computed lazily on first
    access from the snapshotted widget/rect and cached until the next
    ``LayoutMap.refresh()`` builds fresh boxes.
    """

    def __init__(
        self,
        label: str,
        class_name: str,
        object_name: str,
        text: str,
        rect: tuple[int, int, int, int],
        center: tuple[int, int],
        visible: bool,
        enabled: bool,
        focusable: bool,
        accepts_focus: bool,
        parent: str,
        surface: str,
        occluder: str | None = None,
        visible_rect: tuple[int, int, int, int] | None = None,
        visible_fraction: float = 0.0,
        sample_points: tuple[tuple[int, int], ...] = (),
        widget: Any = None,
        *,
        _window: Any = None,
        _window_rect: tuple[int, int, int, int] = (0, 0, 0, 0),
        _lazy_geometry: bool = False,
    ) -> None:
        self.label = label
        self.class_name = class_name
        self.object_name = object_name
        self.text = text
        self.rect = rect
        self.center = center
        self.visible = visible
        self.enabled = enabled
        self.focusable = focusable
        self.accepts_focus = accepts_focus
        self.parent = parent
        self.surface = surface
        self.widget = widget
        self._window = _window
        self._window_rect = _window_rect
        self._occluder = occluder
        self._visible_rect = visible_rect
        self._visible_fraction = float(visible_fraction)
        self._sample_points = tuple(sample_points)
        self._geometry_ready = not (
            _lazy_geometry and widget is not None and _window is not None
        )

    @property
    def x(self) -> int:
        return self.rect[0]

    @property
    def y(self) -> int:
        return self.rect[1]

    @property
    def width(self) -> int:
        return self.rect[2]

    @property
    def height(self) -> int:
        return self.rect[3]

    @property
    def cx(self) -> int:
        return self.center[0]

    @property
    def cy(self) -> int:
        return self.center[1]

    def _ensure_geometry(self) -> None:
        if self._geometry_ready:
            return
        self._geometry_ready = True
        if not self.visible or self.widget is None or self._window is None:
            return
        try:
            envelopes: list[tuple[int, int, int, int]] = [self._window_rect]
            node = self.widget.parentWidget()
            while node is not None and node is not self._window:
                if _is_scroll_pane(node) and callable(getattr(node, "viewport", None)):
                    try:
                        viewport = node.viewport()
                        v_origin = viewport.mapTo(self._window, viewport.rect().topLeft())
                        envelopes.append((int(v_origin.x()), int(v_origin.y()),
                                          int(viewport.width()), int(viewport.height())))
                    except RuntimeError:
                        envelopes.append((0, 0, 0, 0))
                node = node.parentWidget()
        except RuntimeError:
            return
        points = _grid_points(self.rect)
        unoccluded: list[tuple[int, int]] = []
        blocker_counts: dict[str, int] = {}
        for point in points:
            if not all(_contains(envelope, point) for envelope in envelopes):
                continue
            hit = _hit_widget(self._window, point)
            if _related(self.widget, hit):
                unoccluded.append(point)
            elif hit is not None and not _ancestor_only(hit, self.widget):
                hit_label = _safe_label(hit)
                blocker_counts[hit_label] = blocker_counts.get(hit_label, 0) + 1
        if points:
            self._visible_fraction = len(unoccluded) / len(points)
        self._sample_points = tuple(unoccluded)
        if unoccluded:
            if len(unoccluded) == len(points):
                self._visible_rect = self.rect
            else:
                xs = [p[0] for p in unoccluded]
                ys = [p[1] for p in unoccluded]
                self._visible_rect = (
                    min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
                )
        if blocker_counts:
            self._occluder = sorted(blocker_counts.items(), key=lambda item: (-item[1], item[0]))[0][0]

    @property
    def occluder(self) -> str | None:
        self._ensure_geometry()
        return self._occluder

    @property
    def visible_rect(self) -> tuple[int, int, int, int] | None:
        self._ensure_geometry()
        return self._visible_rect

    @property
    def visible_fraction(self) -> float:
        self._ensure_geometry()
        return self._visible_fraction

    @property
    def sample_points(self) -> tuple[tuple[int, int], ...]:
        self._ensure_geometry()
        return self._sample_points

    def as_dict(self) -> dict:
        return {
            "label": self.label,
            "class_name": self.class_name,
            "object_name": self.object_name,
            "text": self.text,
            "rect": list(self.rect),
            "center": list(self.center),
            "visible": self.visible,
            "enabled": self.enabled,
            "focusable": self.focusable,
            "accepts_focus": self.accepts_focus,
            "parent": self.parent,
            "surface": self.surface,
            "occluder": self.occluder,
            "visible_rect": list(self.visible_rect) if self.visible_rect is not None else None,
            "visible_fraction": round(float(self.visible_fraction), 6),
            "sample_points": [list(point) for point in self.sample_points],
        }


@dataclass
class ContainerBox:
    """One mapped container (scroll pane or control ancestor) in window coordinates."""

    label: str
    class_name: str
    object_name: str
    rect: tuple[int, int, int, int]
    center: tuple[int, int]
    visible: bool
    scroll_pane: bool
    widget: Any = field(default=None, repr=False, compare=False)

    def as_dict(self) -> dict:
        return {
            "label": self.label,
            "class_name": self.class_name,
            "object_name": self.object_name,
            "rect": list(self.rect),
            "center": list(self.center),
            "visible": self.visible,
            "scroll_pane": self.scroll_pane,
        }


def _rect_tuple(rect) -> tuple[int, int, int, int]:
    return (int(rect.x()), int(rect.y()), int(rect.width()), int(rect.height()))


def _center(rect: tuple[int, int, int, int]) -> tuple[int, int]:
    x, y, width, height = rect
    return (x + max(0, width - 1) // 2, y + max(0, height - 1) // 2)


def _intersect(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> tuple[int, int, int, int] | None:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    x1 = max(ax, bx)
    y1 = max(ay, by)
    x2 = min(ax + aw, bx + bw)
    y2 = min(ay + ah, by + bh)
    if x2 <= x1 or y2 <= y1:
        return None
    return (x1, y1, x2 - x1, y2 - y1)


def _overlap_len(a0: int, a1: int, b0: int, b1: int) -> int:
    return max(0, min(a1, b1) - max(a0, b0))


def _contains(rect: tuple[int, int, int, int], point: tuple[int, int]) -> bool:
    x, y, width, height = rect
    px, py = point
    return x <= px < x + width and y <= py < y + height


def _safe_text(widget) -> str:
    for attr in ("text", "currentText", "title"):
        fn = getattr(widget, attr, None)
        if callable(fn):
            try:
                value = fn()
            except Exception:
                continue
            if isinstance(value, str):
                return value
    return ""


def _surface_label(fallback, widget) -> str:
    node = widget.parentWidget()
    while node is not None:
        if callable(getattr(node, "verticalScrollBar", None)):
            try:
                return _label(node)
            except RuntimeError:
                break
        node = node.parentWidget()
    try:
        return _label(fallback)
    except RuntimeError:
        return "<dead>"


def _parent_label(root, widget) -> str:
    parent = widget.parentWidget()
    if parent is None or parent is root.parentWidget():
        try:
            return _label(root)
        except RuntimeError:
            return "<dead>"
    try:
        return _label(parent)
    except RuntimeError:
        return "<dead>"


def _is_scroll_pane(widget) -> bool:
    return callable(getattr(widget, "verticalScrollBar", None))


def _is_control(widget) -> bool:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QAbstractButton,
        QAbstractItemView,
        QAbstractSlider,
        QAbstractSpinBox,
        QComboBox,
        QLineEdit,
        QPlainTextEdit,
        QScrollBar,
        QTextEdit,
    )

    if _is_scroll_pane(widget):
        return False
    if isinstance(widget, QScrollBar):
        return False
    try:
        if isinstance(widget, (QAbstractButton, QAbstractItemView, QAbstractSlider, QAbstractSpinBox,
                               QComboBox, QLineEdit, QPlainTextEdit, QTextEdit)):
            return True
        return widget.focusPolicy() != Qt.FocusPolicy.NoFocus
    except RuntimeError:
        return False


def _hit_widget(window, point: tuple[int, int]):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication

    local = QPoint(int(point[0]), int(point[1]))
    global_point = window.mapToGlobal(local)
    try:
        top = QApplication.widgetAt(global_point)
    except Exception:
        top = None
    if top is None:
        try:
            top = window.childAt(local)
        except RuntimeError:
            top = None
        if top is None:
            try:
                if window.rect().contains(local):
                    top = window
            except RuntimeError:
                top = None
    return top


def _related(target, hit) -> bool:
    if target is None or hit is None:
        return False
    if target is hit:
        return True
    try:
        return bool(target.isAncestorOf(hit))
    except RuntimeError:
        return False


def _ancestor_related(a, b) -> bool:
    if a is None or b is None:
        return False
    if a is b:
        return True
    try:
        return bool(a.isAncestorOf(b) or b.isAncestorOf(a))
    except RuntimeError:
        return False


def _grid_points(rect: tuple[int, int, int, int], *, max_cols: int = 9, max_rows: int = 9) -> list[tuple[int, int]]:
    x, y, width, height = rect
    if width <= 0 or height <= 0:
        return []
    cols = max(1, min(max_cols, width if width < 3 else max(3, width // 8)))
    rows = max(1, min(max_rows, height if height < 3 else max(3, height // 8)))
    points: list[tuple[int, int]] = []
    seen: set[tuple[int, int]] = set()
    cx, cy = _center(rect)
    if x <= cx <= x + width - 1 and y <= cy <= y + height - 1:
        points.append((cx, cy))
        seen.add((cx, cy))
    for row in range(rows):
        py = y + ((2 * row + 1) * height) // (2 * rows)
        py = min(max(py, y), y + height - 1)
        for col in range(cols):
            px = x + ((2 * col + 1) * width) // (2 * cols)
            px = min(max(px, x), x + width - 1)
            if (px, py) in seen:
                continue
            seen.add((px, py))
            points.append((px, py))
    return points


class LayoutMap:
    """Live window-coordinate map of controls and containers under ``root``."""

    def __init__(self, root, window=None, *, include_hidden: bool = True,
                 include_disabled: bool = True, control_filter=None) -> None:
        self.root = root
        self.window = window if window is not None else (root.window() or root)
        self.include_hidden = bool(include_hidden)
        self.include_disabled = bool(include_disabled)
        self.control_filter = control_filter
        self._controls: list[ControlBox] = []
        self._containers: list[ContainerBox] = []
        self._by_widget: dict[int, ControlBox] = {}
        self._container_by_widget: dict[int, ContainerBox] = {}
        self.row_tolerance = 4
        self.column_tolerance = 4
        self.refresh()

    # -- snapshot ------------------------------------------------------------------------------------------------

    def refresh(self) -> "LayoutMap":
        """Rebuild every box and row/column band from live geometry.

        Occlusion and sample geometry (``occluder``, ``visible_rect``,
        ``visible_fraction``, ``sample_points``) is invalidated here and
        recomputed lazily on first access for each control that needs it,
        so refreshing performs no hit-tests on its own.
        """
        from PySide6.QtWidgets import QWidget

        self._controls = []
        self._containers = []
        self._by_widget = {}
        self._container_by_widget = {}
        try:
            window_rect = _rect_tuple(self.window.rect())
            widgets = list(self.root.findChildren(QWidget))
        except RuntimeError:
            return self
        candidate_controls: list[Any] = []
        containers_in_order: list[Any] = []
        for widget in widgets:
            if widget is self.root or widget is self.window:
                continue
            try:
                visible = bool(widget.isVisible())
                enabled = bool(widget.isEnabled())
                width, height = widget.width(), widget.height()
            except RuntimeError:
                continue
            if width <= 0 or height <= 0:
                continue
            if not visible and not self.include_hidden:
                continue
            if not enabled and not self.include_disabled:
                continue
            is_control = self.control_filter(widget) if self.control_filter is not None else _is_control(widget)
            if is_control:
                candidate_controls.append(widget)
            elif _is_scroll_pane(widget) or widget.findChildren(QWidget):
                containers_in_order.append(widget)
        control_ids = {id(widget) for widget in candidate_controls}
        control_ancestors: set[int] = set()
        for widget in candidate_controls:
            node = widget.parentWidget()
            while node is not None and node is not self.root and node is not self.window:
                if id(node) in control_ancestors:
                    break
                control_ancestors.add(id(node))
                node = node.parentWidget()
        ordered_containers = [w for w in containers_in_order
                              if id(w) not in control_ids and (_is_scroll_pane(w) or id(w) in control_ancestors)]
        for widget in ordered_containers:
            try:
                origin = widget.mapTo(self.window, widget.rect().topLeft())
                rect = (int(origin.x()), int(origin.y()), int(widget.width()), int(widget.height()))
                container_box = ContainerBox(
                    label=_label(widget),
                    class_name=type(widget).__name__,
                    object_name=widget.objectName(),
                    rect=rect,
                    center=_center(rect),
                    visible=bool(widget.isVisible()),
                    scroll_pane=_is_scroll_pane(widget),
                    widget=widget,
                )
            except RuntimeError:
                continue
            self._containers.append(container_box)
            self._container_by_widget[id(widget)] = container_box
        for widget in candidate_controls:
            control_box = self._build_control(widget, window_rect)
            if control_box is None:
                continue
            self._controls.append(control_box)
            self._by_widget[id(widget)] = control_box
        heights = sorted(box.height for box in self._controls if box.visible and box.height > 0)
        widths = sorted(box.width for box in self._controls if box.visible and box.width > 0)
        self.row_tolerance = max(4, heights[0] // 2) if heights else 4
        self.column_tolerance = max(4, widths[0] // 2) if widths else 4
        return self

    def _build_control(self, widget, window_rect: tuple[int, int, int, int]) -> ControlBox | None:
        from ..ui.managers.nav_rows import accepts_keyboard_focus

        try:
            origin = widget.mapTo(self.window, widget.rect().topLeft())
            rect = (int(origin.x()), int(origin.y()), int(widget.width()), int(widget.height()))
            visible = bool(widget.isVisible())
            enabled = bool(widget.isEnabled())
            accepts_focus = bool(accepts_keyboard_focus(widget))
            focusable = bool(visible and enabled and accepts_focus)
            class_name = type(widget).__name__
            object_name = widget.objectName()
            label = _label(widget)
            parent = _parent_label(self.root, widget)
            surface = _surface_label(self.window, widget)
            text = _safe_text(widget)
        except RuntimeError:
            return None
        center = _center(rect)
        return ControlBox(
            label=label,
            class_name=class_name,
            object_name=object_name,
            text=text,
            rect=rect,
            center=center,
            visible=visible,
            enabled=enabled,
            focusable=focusable,
            accepts_focus=accepts_focus,
            parent=parent,
            surface=surface,
            widget=widget,
            _window=self.window,
            _window_rect=window_rect,
            _lazy_geometry=True,
        )

    # -- lookup --------------------------------------------------------------------------------------------------

    @property
    def controls(self) -> list[ControlBox]:
        return list(self._controls)

    @property
    def containers(self) -> list[ContainerBox]:
        return list(self._containers)

    @property
    def visible_controls(self) -> list[ControlBox]:
        return [box for box in self._controls if box.visible]

    @property
    def focusable_controls(self) -> list[ControlBox]:
        return [box for box in self._controls if box.focusable]

    def box(self, widget) -> ControlBox | None:
        """The mapped control box for a widget, box or label, or None."""
        if widget is None:
            return None
        if isinstance(widget, ControlBox):
            return widget
        if isinstance(widget, ContainerBox):
            return None
        if isinstance(widget, str):
            for box in self._controls:
                if box.label == widget or box.object_name == widget:
                    return box
            return None
        try:
            return self._by_widget.get(id(widget))
        except RuntimeError:
            return None

    def container(self, widget) -> ContainerBox | None:
        if widget is None:
            return None
        if isinstance(widget, ContainerBox):
            return widget
        if isinstance(widget, str):
            for box in self._containers:
                if box.label == widget or box.object_name == widget:
                    return box
            return None
        return self._container_by_widget.get(id(widget))

    def geometry_of(self, widget) -> tuple[tuple[int, int, int, int] | None, tuple[int, int] | None]:
        """Live window rect and centre for any widget (control, container or plain host)."""
        if widget is None:
            return None, None
        if isinstance(widget, ControlBox):
            return widget.rect, widget.center
        try:
            origin = widget.mapTo(self.window, widget.rect().topLeft())
            rect = (int(origin.x()), int(origin.y()), int(widget.width()), int(widget.height()))
        except RuntimeError:
            return None, None
        if rect[2] <= 0 or rect[3] <= 0:
            return None, None
        return rect, _center(rect)

    # -- sample points -------------------------------------------------------------------------------------------

    def sample_point(self, widget, rng=None) -> tuple[int, int] | None:
        """A window point inside the widget's unoccluded visible region.

        A fully visible control uses its centre; a partially covered control uses a
        deterministic unoccluded sample (or ``rng.choice`` when an RNG is given);
        a fully covered control returns None. Every returned point hit-tests to the
        control (or a descendant of it).
        """
        if widget is None:
            return None
        box = self.box(widget)
        if isinstance(widget, ContainerBox) or (box is None and self.container(widget) is not None):
            return self._sample_plain(widget if not isinstance(widget, ContainerBox) else widget.widget, rng)
        if box is None:
            return self._sample_plain(widget, rng)
        if not box.visible or not box.sample_points:
            return None
        if box.visible_fraction >= 0.999:
            cx, cy = box.center
            if self._point_hits(box.widget, (cx, cy)):
                return (cx, cy)
        points = [point for point in box.sample_points if self._point_hits(box.widget, point)]
        if not points:
            return None
        if rng is not None:
            return rng.choice(points)
        cx, cy = box.center
        points.sort(key=lambda p: ((p[0] - cx) ** 2 + (p[1] - cy) ** 2, p[1], p[0]))
        return points[0]

    def _sample_plain(self, widget, rng=None) -> tuple[int, int] | None:
        if widget is None:
            return None
        try:
            visible = bool(widget.isVisible())
            origin = widget.mapTo(self.window, widget.rect().topLeft())
            rect = (int(origin.x()), int(origin.y()), int(widget.width()), int(widget.height()))
        except RuntimeError:
            return None
        if not visible or rect[2] <= 0 or rect[3] <= 0:
            return None
        cx, cy = _center(rect)
        if self._point_hits(widget, (cx, cy)):
            return (cx, cy)
        points = [point for point in _grid_points(rect) if self._point_hits(widget, point)]
        if not points:
            return None
        if rng is not None:
            return rng.choice(points)
        points.sort(key=lambda p: ((p[0] - cx) ** 2 + (p[1] - cy) ** 2, p[1], p[0]))
        return points[0]

    def _point_hits(self, widget, point: tuple[int, int]) -> bool:
        hit = _hit_widget(self.window, point)
        return _related(widget, hit)

    # -- bands and directional queries ---------------------------------------------------------------------------

    def rows_for(self, controls) -> list[list[ControlBox]]:
        boxes = [self.box(item) or item for item in controls]
        boxes = [box for box in boxes if isinstance(box, ControlBox) and box.visible]
        return _bands(boxes, axis="y", tolerance=self.row_tolerance)

    def columns_for(self, controls) -> list[list[ControlBox]]:
        boxes = [self.box(item) or item for item in controls]
        boxes = [box for box in boxes if isinstance(box, ControlBox) and box.visible]
        return _bands(boxes, axis="x", tolerance=self.column_tolerance)

    @property
    def rows(self) -> list[list[ControlBox]]:
        return self.rows_for(self.visible_controls)

    @property
    def columns(self) -> list[list[ControlBox]]:
        return self.columns_for(self.visible_controls)

    def nearest(self, widget, direction: str, *, controls=None) -> ControlBox | None:
        """Nearest control in ``direction`` by band alignment and centre distance."""
        key = direction.strip().title()
        if key not in _DIRECTIONS:
            raise ValueError(f"unknown direction: {direction!r}")
        source = self.box(widget)
        if source is None:
            return None
        pool = [box for box in (controls if controls is not None else self.visible_controls)
                if isinstance(box, ControlBox) and box is not source and box.widget is not source.widget]
        best: tuple | None = None
        best_box: ControlBox | None = None
        row_ids = {id(box): index for index, row in enumerate(self.rows_for(pool + [source]))
                   for box in row if box is not source}
        col_ids = {id(box): index for index, column in enumerate(self.columns_for(pool + [source]))
                   for box in column if box is not source}
        source_row = None
        for index, row in enumerate(self.rows_for(pool + [source])):
            if any(box is source for box in row):
                source_row = index
                break
        source_col = None
        for index, column in enumerate(self.columns_for(pool + [source])):
            if any(box is source for box in column):
                source_col = index
                break
        for box in pool:
            dx = box.cx - source.cx
            dy = box.cy - source.cy
            if key == "Right":
                advance, cross = dx, dy
            elif key == "Left":
                advance, cross = -dx, dy
            elif key == "Down":
                advance, cross = dy, dx
            else:
                advance, cross = -dy, dx
            if advance <= 0:
                continue
            if key in ("Left", "Right"):
                overlap = _overlap_len(source.y, source.y + source.height,
                                       box.y, box.y + box.height) > 0
                same_band = source_row is not None and row_ids.get(id(box)) == source_row
            else:
                overlap = _overlap_len(source.x, source.x + source.width,
                                       box.x, box.x + box.width) > 0
                same_band = source_col is not None and col_ids.get(id(box)) == source_col
            aligned = same_band or overlap
            if aligned:
                score = (0, 0, advance, abs(cross), box.rect, box.label)
            else:
                score = (1, abs(cross), advance, 0, box.rect, box.label)
            if best is None or score < best:
                best = score
                best_box = box
        return best_box

    def neighbors(self, widget, *, controls=None) -> dict[str, ControlBox | None]:
        return {direction: self.nearest(widget, direction, controls=controls)
                for direction in _DIRECTIONS}

    # -- diagnostics ---------------------------------------------------------------------------------------------

    def overlaps(self, *, min_fraction: float = 0.1) -> list[dict]:
        """Significant overlapping pairs of enabled focusable controls (not parent/child)."""
        pool = [box for box in self._controls if box.visible and box.enabled and box.focusable]
        found: list[dict] = []
        for index, first in enumerate(pool):
            for second in pool[index + 1:]:
                if _ancestor_related(first.widget, second.widget):
                    continue
                intersection = _intersect(first.rect, second.rect)
                if intersection is None:
                    continue
                area = intersection[2] * intersection[3]
                if area <= 0:
                    continue
                smaller = min(first.width * first.height, second.width * second.height)
                fraction = area / smaller if smaller else 0.0
                if fraction < min_fraction:
                    continue
                found.append({
                    "a": first.label,
                    "b": second.label,
                    "intersection": list(intersection),
                    "area": int(area),
                    "fraction_of_smaller": round(float(fraction), 4),
                })
        return found

    def hit_test(self, point) -> ControlBox | None:
        """The topmost mapped control at a window point, or None."""
        if point is None:
            return None
        x, y = int(point[0]), int(point[1])
        hit = _hit_widget(self.window, (x, y))
        if hit is None:
            return None
        exact = self._by_widget.get(id(hit))
        if exact is not None:
            return exact
        node = hit.parentWidget()
        while node is not None:
            box = self._by_widget.get(id(node))
            if box is not None:
                return box
            node = node.parentWidget()
        return None

    def hit_label(self, point) -> str:
        if point is None:
            return "<none>"
        hit = _hit_widget(self.window, (int(point[0]), int(point[1])))
        return _safe_label(hit) if hit is not None else "<none>"

    def as_dict(self) -> dict:
        try:
            size = [int(self.window.width()), int(self.window.height())]
        except RuntimeError:
            size = [0, 0]
        return {
            "size": size,
            "controls": [box.as_dict() for box in self._controls],
            "containers": [box.as_dict() for box in self._containers],
            "rows": [[box.label for box in row] for row in self.rows],
            "columns": [[box.label for box in column] for column in self.columns],
            "row_tolerance": self.row_tolerance,
            "column_tolerance": self.column_tolerance,
            "overlaps": self.overlaps(),
        }


def _bands(boxes: list[ControlBox], *, axis: str, tolerance: float) -> list[list[ControlBox]]:
    if not boxes:
        return []
    if axis == "y":
        ordered = sorted(boxes, key=lambda box: (box.cy, box.cx, box.label))
        coord = lambda box: box.cy
        other = lambda box: box.cx
    else:
        ordered = sorted(boxes, key=lambda box: (box.cx, box.cy, box.label))
        coord = lambda box: box.cx
        other = lambda box: box.cy
    bands: list[list[ControlBox]] = []
    for box in ordered:
        if bands and abs(coord(box) - coord(bands[-1][0])) <= tolerance:
            bands[-1].append(box)
        else:
            bands.append([box])
    for band in bands:
        band.sort(key=lambda box: (other(box), box.label))
    return bands


def _safe_label(widget) -> str:
    if widget is None:
        return "<none>"
    try:
        return _label(widget)
    except RuntimeError:
        return "<dead>"


def _ancestor_only(possible_ancestor, widget) -> bool:
    try:
        return bool(possible_ancestor.isAncestorOf(widget))
    except RuntimeError:
        return False


__all__ = ["ContainerBox", "ControlBox", "LayoutMap"]
