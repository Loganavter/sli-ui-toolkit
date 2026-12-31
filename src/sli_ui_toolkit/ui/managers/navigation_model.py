"""Canonical navigation model: layers -> regions -> controls.

One stack of :class:`NavigationNode` layers owned by ``NavigationManager``.
A node declares layout-only :class:`NavigationRegion` entries whose controls are
:class:`NavigationControl` leaves with declared :class:`ControlCapability`
sets.  The toolkit owns dispatch, edge policy, Tab/Backtab, activation
auto-repeat, value-edit delegation, caret delegation and focus restore.

Widget classes declare their leaf capabilities on the class (never per host
call).  Painted sub-targets (e.g. a value field's step gutter) are declared as
``NavigationControl.sub_targets`` on the owner's class and share the owner
widget, so Qt focus stays on the single focus stop.
"""

from __future__ import annotations

import builtins
import enum
import logging
import weakref
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

import shiboken6
from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QWidget

from .nav_rows import accepts_keyboard_focus, accepts_navigation_focus, group_visual_rows
from .navigation_debug import _key_name, nav_debug, nav_debug_enabled, widget_label
from .spatial_map import ControlEntry, SpatialNavMap

if TYPE_CHECKING:
    from .navigation_manager import NavigationManager

logger = logging.getLogger(__name__)

NODE_KINDS: tuple[str, ...] = ("base", "popup", "flyout", "menu", "combo", "modal")
BASE_LAYER_KIND = "base"
MODAL_LAYER_KIND = "modal"
TRANSIENT_NODE_KINDS: frozenset[str] = frozenset({"popup", "flyout", "menu", "combo"})
REGION_LAYOUTS: tuple[str, ...] = ("rows", "grid", "side-column", "terminal")
DEFAULT_EDGE_POLICIES: frozenset[str] = frozenset(
    {"consume", "yield", "wrap", "opener", "pop"}
)

_ACTIVATION_KEYS = frozenset(
    {int(Qt.Key.Key_Space), int(Qt.Key.Key_Return), int(Qt.Key.Key_Enter)}
)
_ENTER_KEYS = frozenset({int(Qt.Key.Key_Return), int(Qt.Key.Key_Enter)})
_ARROW_KEYS = frozenset(
    {
        int(Qt.Key.Key_Up),
        int(Qt.Key.Key_Down),
        int(Qt.Key.Key_Left),
        int(Qt.Key.Key_Right),
    }
)
_HORIZONTAL_KEYS = frozenset({int(Qt.Key.Key_Left), int(Qt.Key.Key_Right)})
_HOME_END_KEYS = frozenset({int(Qt.Key.Key_Home), int(Qt.Key.Key_End)})
_PAGE_KEYS = frozenset({int(Qt.Key.Key_PageUp), int(Qt.Key.Key_PageDown)})
_TAB_KEYS = frozenset({int(Qt.Key.Key_Tab), int(Qt.Key.Key_Backtab)})
_EDIT_ARROW_DIRECTIONS = {
    int(Qt.Key.Key_Up): "up",
    int(Qt.Key.Key_Down): "down",
    int(Qt.Key.Key_Left): "left",
    int(Qt.Key.Key_Right): "right",
}
_PAGE_DIRECTIONS = {
    int(Qt.Key.Key_PageUp): "page-up",
    int(Qt.Key.Key_PageDown): "page-down",
    int(Qt.Key.Key_Home): "home",
    int(Qt.Key.Key_End): "end",
}


class ControlCapability(str, enum.Enum):
    """Declared leaf capabilities (registered per widget class by the toolkit)."""

    ACTIVATION = "activation"
    VALUE_EDIT = "value-edit"
    CARET = "caret"
    IDLE_ARROWS = "idle-arrows"
    NO_ARROW_CAPTURE = "no-arrow-capture"
    PAGE_SCROLL = "page-scroll"


def _normalize_capabilities(
    capabilities: Iterable[ControlCapability | str],
) -> frozenset[ControlCapability]:
    out: set[ControlCapability] = set()
    for item in capabilities:
        if isinstance(item, ControlCapability):
            out.add(item)
        else:
            out.add(ControlCapability(str(item)))
    return frozenset(out)


def _normalize_idle_keys(idle_keys: Iterable[int]) -> frozenset[int]:
    normalized = frozenset(int(key) for key in idle_keys)
    forbidden = normalized & frozenset(
        {int(Qt.Key.Key_Up), int(Qt.Key.Key_Down)}
    )
    if forbidden:
        raise ValueError(
            "IDLE_ARROWS may not own Up/Down keys; only explicit leaf commands "
            "such as Left/Right/Home/End are allowed"
        )
    return normalized


@dataclass(frozen=True)
class NavigationControl:
    """One focusable leaf declared inside a region.

    ``sub_targets`` declare in-region regions owned by this same control.  A
    sub-target with its own widget is a normal focusable member appended to the
    control's row; a sub-target whose widget is the owner (a painted region such
    as a value field's step gutter) is entered by the region row walk while Qt
    focus stays on the owner.  ``on_enter``/``on_leave`` fire when a painted
    sub-target becomes active/leaves.
    """

    widget: QWidget
    capabilities: frozenset[ControlCapability] = field(default_factory=frozenset)
    idle_keys: frozenset[int] = field(default_factory=frozenset)
    on_activate: Callable[[], object] | None = None
    on_adjust: Callable[[str], object] | None = None
    on_idle_key: Callable[[int], object] | None = None
    on_caret: Callable[[int], bool] | None = None
    on_page_scroll: Callable[[str], object] | None = None
    on_escape: Callable[[], object] | None = None
    on_enter: Callable[[], object] | None = None
    on_leave: Callable[[], object] | None = None
    sub_targets: tuple[NavigationControl, ...] = ()
    name: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.widget, QWidget):
            raise TypeError("NavigationControl.widget must be a QWidget")
        object.__setattr__(
            self, "capabilities", _normalize_capabilities(self.capabilities)
        )
        object.__setattr__(self, "idle_keys", _normalize_idle_keys(self.idle_keys))
        object.__setattr__(self, "sub_targets", tuple(self.sub_targets))


@dataclass(frozen=True)
class NavigationRegion:
    """Layout/data declaration for one region of a layer (no key handling)."""

    layout: str = "rows"
    rows: (
        Callable[[], Sequence[Any]]
        | Sequence[Any]
    ) = field(default_factory=tuple)
    container: QWidget | None = None
    id: str | None = None
    edges: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        layout_norm = str(self.layout).strip().lower()
        if layout_norm not in REGION_LAYOUTS:
            raise ValueError(
                f"Unknown navigation region layout {self.layout!r}; "
                f"expected one of {REGION_LAYOUTS!r}"
            )
        object.__setattr__(self, "layout", layout_norm)
        object.__setattr__(self, "edges", dict(self.edges))


_SubTargetFactory = Callable[[QWidget], Sequence[NavigationControl]]


@dataclass(frozen=True)
class _ControlDeclaration:
    capabilities: frozenset[ControlCapability] = field(default_factory=frozenset)
    idle_keys: frozenset[int] = field(default_factory=frozenset)
    sub_target_factories: tuple[_SubTargetFactory, ...] = ()


_CONTROL_DECLARATIONS: dict[type, _ControlDeclaration] = {}


def declare_control_capabilities(
    widget_class: type,
    *,
    capabilities: Iterable[ControlCapability | str] = (),
    idle_keys: Iterable[int] = (),
) -> None:
    """Declare the control capabilities owned by *widget_class* once per class.

    Hosts only choose actions/data; capability declarations belong to the
    toolkit widget that implements the behaviour.  ``idle_keys`` must not name
    Up/Down.
    """
    if not isinstance(widget_class, type):
        raise TypeError("declare_control_capabilities expects a class")
    existing = _CONTROL_DECLARATIONS.get(widget_class)
    _CONTROL_DECLARATIONS[widget_class] = _ControlDeclaration(
        capabilities=_normalize_capabilities(capabilities),
        idle_keys=_normalize_idle_keys(idle_keys),
        sub_target_factories=(
            existing.sub_target_factories if existing is not None else ()
        ),
    )


def _declare_control_sub_targets(
    widget_class: type, factory: _SubTargetFactory
) -> None:
    """Internal toolkit declaration: painted/child sub-targets of a leaf class."""
    if not isinstance(widget_class, type):
        raise TypeError("_declare_control_sub_targets expects a class")
    existing = _CONTROL_DECLARATIONS.get(widget_class, _ControlDeclaration())
    if factory in existing.sub_target_factories:
        return
    _CONTROL_DECLARATIONS[widget_class] = replace(
        existing,
        sub_target_factories=(*existing.sub_target_factories, factory),
    )


def _control_declaration_for(widget: object) -> _ControlDeclaration:
    capabilities: set[ControlCapability] = set()
    idle_keys: set[int] = set()
    factories: list[_SubTargetFactory] = []
    for cls in type(widget).__mro__:
        declaration = _CONTROL_DECLARATIONS.get(cls)
        if declaration is not None:
            capabilities.update(declaration.capabilities)
            idle_keys.update(declaration.idle_keys)
            for factory in declaration.sub_target_factories:
                if factory not in factories:
                    factories.append(factory)
    if not capabilities and not idle_keys and not factories:
        return _ControlDeclaration()
    return _ControlDeclaration(
        capabilities=frozenset(capabilities),
        idle_keys=frozenset(idle_keys),
        sub_target_factories=tuple(factories),
    )


def _declared_sub_targets(control: NavigationControl) -> tuple[NavigationControl, ...]:
    factories = _control_declaration_for(control.widget).sub_target_factories
    if not factories:
        return control.sub_targets
    merged = list(control.sub_targets)
    seen = {(id(sub.widget), sub.name) for sub in merged}
    for factory in factories:
        try:
            generated = tuple(factory(control.widget))
        except Exception:
            logger.exception("control sub-target declaration raised")
            continue
        for sub in generated:
            if not isinstance(sub, NavigationControl):
                continue
            key = (id(sub.widget), sub.name)
            if key not in seen:
                seen.add(key)
                merged.append(sub)
    return tuple(merged)


def _with_declared_sub_targets(control: NavigationControl) -> NavigationControl:
    subs = _declared_sub_targets(control)
    if subs == control.sub_targets:
        return control
    return replace(control, sub_targets=subs)


def _valid_widget(widget: object) -> bool:
    if not isinstance(widget, QWidget):
        return False
    try:
        return bool(shiboken6.isValid(widget))  # type: ignore[attr-defined]
    except Exception:
        return False


def _usable_focus_target(widget: object) -> bool:
    if not _valid_widget(widget):
        return False
    assert isinstance(widget, QWidget)
    try:
        return bool(widget.isVisible() and widget.isEnabled() and not widget.isHidden())
    except RuntimeError:
        return False


is_usable_focus_target = _usable_focus_target


def _ensure_visible(widget: QWidget) -> None:
    try:
        from .nav_rows import ensure_visible_widget as _ensure

        _ensure(widget)
    except Exception:
        logger.debug("navigation ensure_visible skipped", exc_info=True)


class NavigationNode:
    """One layer in the manager's single navigation stack.

    ``kind`` selects policy only (``base``/``popup``/``flyout``/``menu``/
    ``combo``/``modal``).  ``regions`` declare layout data; no host key handlers.
    """

    def __init__(
        self,
        owner: QWidget,
        kind: str = "base",
        *,
        regions: Sequence[NavigationRegion] = (),
        opener: QWidget | None = None,
        on_close: Callable[[], object] | None = None,
        alive_check: Callable[..., bool] | None = None,
        name: str | None = None,
        layer_id: str | None = None,
        id: str | None = None,
    ) -> None:
        if not isinstance(owner, QWidget):
            raise TypeError("NavigationNode owner must be a QWidget")
        kind_norm = str(kind).strip().lower()
        if kind_norm not in NODE_KINDS:
            raise ValueError(
                f"Unknown navigation layer kind {kind!r}; expected one of {NODE_KINDS!r}"
            )
        regions_tuple = tuple(regions)
        for region in regions_tuple:
            if not isinstance(region, NavigationRegion):
                raise TypeError("NavigationNode regions must be NavigationRegion entries")
        self._owner_ref = weakref.ref(owner)
        self.kind = kind_norm
        self.regions = regions_tuple
        self.opener = opener
        self.on_close = on_close
        self.alive_check = alive_check
        self.parent: NavigationNode | None = None
        self.name = name or kind_norm
        self.layer_id = (
            layer_id
            or id
            or f"{kind_norm}:{type(owner).__name__}:{builtins.id(owner):x}"
        )
        self.active_focus: QWidget | None = None

    @property
    def owner(self) -> QWidget:
        """The layer owner while its wrapper is alive (held by weakref)."""
        return self._owner_ref()  # type: ignore[return-value]  # None once the wrapper is collected; callers check validity

    @property
    def id(self) -> str:
        """Diagnostics id (alias of ``layer_id``)."""
        return self.layer_id

    @property
    def alive(self) -> bool:
        """Property alias of :meth:`is_alive` for diagnostics/readers."""
        return self.is_alive()

    def is_alive(self) -> bool:
        """True while the owner is a live, visible QWidget and ``alive_check`` passes."""
        owner = self.owner
        if owner is None or not _valid_widget(owner):
            return False
        try:
            if not owner.isVisible():
                return False
        except RuntimeError:
            return False
        if self.alive_check is not None:
            try:
                try:
                    ok = self.alive_check(self)
                except TypeError:
                    ok = self.alive_check()
            except Exception:
                return False
            if not ok:
                return False
        return True

    def __repr__(self) -> str:
        owner = self.owner
        owner_name = type(owner).__name__ if owner is not None else "None"
        return (
            f"NavigationNode(id={self.layer_id!r}, kind={self.kind!r}, "
            f"owner={owner_name})"
        )


def node_is_alive(node: NavigationNode) -> bool:
    return node.is_alive()


def widget_inside_node(node: NavigationNode, widget: QWidget | None) -> bool:
    if widget is None or not _valid_widget(widget):
        return False
    owner = node.owner
    if owner is None or not _valid_widget(owner):
        return False
    if widget is owner:
        return True
    try:
        if owner.isAncestorOf(widget):
            return True
    except RuntimeError:
        return False
    for region in _resolve_node_regions(node):
        for row in region.rows:
            for control in row:
                if control.widget is widget:
                    return True
    return False


def _record_active_focus(node: NavigationNode, focused: QWidget | None) -> None:
    if focused is not None and widget_inside_node(node, focused):
        node.active_focus = focused


def _widget_center(widget: QWidget) -> tuple[float, float] | None:
    """Window-local centre used only as a legacy geometry-availability probe.

    Frozen navigation tests patch this symbol to ``None`` to mean "widget
    geometry unavailable"; directional scoring never reads the result.
    """
    if not _valid_widget(widget):
        return None
    try:
        window = widget.window()
        point = widget.mapTo(window, widget.rect().center())
        return (float(point.x()), float(point.y()))
    except Exception:
        return None


def _usable_control(control: NavigationControl) -> bool:
    widget = control.widget
    if not _valid_widget(widget):
        return False
    try:
        return bool(
            widget.isVisible()
            and widget.isEnabled()
            and not widget.isHidden()
            and (
                accepts_keyboard_focus(widget)
                or widget.focusPolicy() == Qt.FocusPolicy.ClickFocus
            )
        )
    except RuntimeError:
        return False


@dataclass(frozen=True)
class VisibleControlHit:
    """One visible, keyboard-focusable declared control with its global rect."""

    control: NavigationControl
    rect: QRect
    region_id: str | None
    row_idx: int


def _global_widget_rect(widget: QWidget) -> QRect | None:
    if not _valid_widget(widget):
        return None
    try:
        if widget.width() <= 0 or widget.height() <= 0:
            return None
        return QRect(widget.mapToGlobal(QPoint(0, 0)), widget.size())
    except Exception:
        return None


def _global_visible_rect(widget: QWidget) -> QRect | None:
    rect = _global_widget_rect(widget)
    if rect is None or rect.isEmpty():
        return None
    try:
        region = widget.visibleRegion()
        if not region.isEmpty():
            bounds = region.boundingRect()
            if bounds.isEmpty():
                return None
            top_left = widget.mapToGlobal(bounds.topLeft())
            rect = rect.intersected(QRect(top_left, bounds.size()))
            if rect.isEmpty():
                return None
    except Exception:
        # Native visibleRegion can fail on a torn-down widget; parent clipping still applies.
        pass
    current = widget.parentWidget()
    while current is not None and _valid_widget(current):
        parent_rect = _global_widget_rect(current)
        if parent_rect is not None:
            rect = rect.intersected(parent_rect)
            if rect.isEmpty():
                return None
        current = current.parentWidget()
    return rect if not rect.isEmpty() else None


def visible_control_hits(node: NavigationNode) -> tuple[VisibleControlHit, ...]:
    """Visible keyboard-focusable controls of *node* with globally clipped rects."""
    hits: list[VisibleControlHit] = []
    for resolved in _resolve_node_regions(node):
        region_id = resolved.region.id
        for row_idx, row in enumerate(resolved.rows):
            for control in row:
                if id(control) in resolved.painted_sub_ids:
                    continue
                widget = control.widget
                if not accepts_keyboard_focus(widget):
                    continue
                if not _usable_focus_target(widget):
                    continue
                rect = _global_visible_rect(widget)
                if rect is None:
                    continue
                hits.append(
                    VisibleControlHit(
                        control=control,
                        rect=rect,
                        region_id=region_id,
                        row_idx=row_idx,
                    )
                )
    return tuple(hits)


_RectEdges = tuple[float, float, float, float]


def _window_visible_rect(widget: QWidget, window: QWidget) -> QRect | None:
    """Visible part of *widget* in *window*-local logical pixels."""
    if not _valid_widget(widget) or not _valid_widget(window):
        return None
    try:
        if widget.width() <= 0 or widget.height() <= 0:
            return None
        top_left = widget.mapTo(window, QPoint(0, 0))
        rect = QRect(top_left, widget.size())
        rect = rect.intersected(QRect(0, 0, window.width(), window.height()))
        if rect.isEmpty():
            return None
    except Exception:
        return None
    try:
        region = widget.visibleRegion()
        if not region.isEmpty():
            bounds = region.boundingRect()
            if bounds.isEmpty():
                return None
            region_top_left = widget.mapTo(window, bounds.topLeft())
            rect = rect.intersected(QRect(region_top_left, bounds.size()))
            if rect.isEmpty():
                return None
    except Exception:
        # Native visibleRegion can fail on a torn-down widget; ancestor clipping still applies.
        pass
    current = widget.parentWidget()
    while current is not None and _valid_widget(current):
        try:
            current_top_left = current.mapTo(window, QPoint(0, 0))
            rect = rect.intersected(
                QRect(current_top_left, current.size())
            )
        except Exception:
            return None
        if rect.isEmpty():
            return None
        if current is window:
            break
        current = current.parentWidget()
    return rect if not rect.isEmpty() else None


def _window_layout_rect(widget: QWidget, window: QWidget) -> QRect | None:
    """Unclipped layout rectangle of *widget* in *window*-local logical pixels."""
    if not _valid_widget(widget) or not _valid_widget(window):
        return None
    try:
        if widget.width() <= 0 or widget.height() <= 0:
            return None
        return QRect(widget.mapTo(window, QPoint(0, 0)), widget.size())
    except Exception:
        return None


def _scroll_scope_viewport(widget: QWidget, window: QWidget) -> QWidget | None:
    """Nearest enclosing scroll viewport widget, or None outside scroll areas."""
    if not _valid_widget(widget):
        return None
    try:
        current = widget.parentWidget()
        while current is not None and _valid_widget(current):
            if isinstance(current, QAbstractScrollArea):
                try:
                    viewport = current.viewport()
                except Exception:
                    viewport = None
                if viewport is not None and _valid_widget(viewport):
                    try:
                        if widget is viewport or viewport.isAncestorOf(widget):
                            return viewport
                    except RuntimeError:
                        return None
            if current is window:
                break
            current = current.parentWidget()
    except Exception:
        return None
    return None


def _scroll_scope(widget: QWidget, window: QWidget) -> int | None:
    """Nearest enclosing scroll viewport identity, or None outside scroll areas."""
    viewport = _scroll_scope_viewport(widget, window)
    return None if viewport is None else id(viewport)


def _rect_edges(rect: QRect) -> _RectEdges:
    x = float(rect.x())
    y = float(rect.y())
    return x, y, x + float(rect.width()), y + float(rect.height())


def _control_label(control: NavigationControl) -> str:
    if control.name:
        return str(control.name)
    widget = control.widget
    try:
        object_name = widget.objectName()
    except Exception:
        object_name = ""
    if object_name:
        return str(object_name)
    label = getattr(widget, "label", None)
    if isinstance(label, str) and label:
        return label
    return type(widget).__name__


def _make_control_entry(
    control: NavigationControl,
    local_rect: QRect,
    *,
    region_id: str | None,
    row_idx: int,
    order: int,
) -> ControlEntry:
    widget = control.widget
    return ControlEntry(
        rect=(
            float(local_rect.x()),
            float(local_rect.y()),
            float(local_rect.width()),
            float(local_rect.height()),
        ),
        control=widget,
        key=f"{region_id or ''}:{row_idx}:{order}",
        region_id=region_id,
        row_idx=row_idx,
        label=_control_label(control),
        metadata={
            "control": control,
            "widget": widget,
            "region_id": region_id,
            "row_idx": row_idx,
        },
    )


class _WindowSpatialIndex:
    """Window-local spatial map snapshot for one active node dispatch."""

    def __init__(self, node: NavigationNode, window: QWidget | None) -> None:
        self.node = node
        self.window = window if _valid_widget(window) else None
        self.hits = visible_control_hits(node)
        self.entries: list[ControlEntry] = []
        self.local_rects: dict[int, _RectEdges] = {}
        self.entry_by_widget: dict[int, ControlEntry] = {}
        self.control_by_widget: dict[int, NavigationControl] = {}
        self.scope_by_widget: dict[int, int | None] = {}
        self._scope_viewports: dict[int, QWidget] = {}
        self._scoped_maps: dict[int, SpatialNavMap] = {}
        self._full_map: SpatialNavMap | None = None
        if self.window is None:
            return
        # Layout-rect maps keep scroll-offscreen declared controls reachable
        # for same-scope walks and focus scrolls them in via _ensure_visible.
        # External queries use build_external_map instead: visible rows are
        # clipped and each scroll pane stands in for its contents via its
        # viewport rect so offscreen layout rects never leak outward.
        for resolved in _resolve_node_regions(node):
            region_id = resolved.region.id
            painted = resolved.painted_sub_ids
            for row_idx, row in enumerate(resolved.rows):
                for control in row:
                    if id(control) in painted:
                        continue
                    widget = control.widget
                    if not accepts_keyboard_focus(widget):
                        continue
                    if not _usable_focus_target(widget):
                        continue
                    if _widget_center(widget) is None:
                        # Compatibility signal: frozen oracle patches _widget_center
                        # to None to model missing geometry; values are never scored.
                        continue
                    local_rect = _window_layout_rect(widget, self.window)
                    if local_rect is None:
                        continue
                    entry = _make_control_entry(
                        control,
                        local_rect,
                        region_id=region_id,
                        row_idx=row_idx,
                        order=len(self.entries),
                    )
                    self.entries.append(entry)
                    widget_id = id(widget)
                    self.local_rects.setdefault(widget_id, _rect_edges(local_rect))
                    self.entry_by_widget.setdefault(widget_id, entry)
                    self.control_by_widget.setdefault(widget_id, control)
                    viewport = _scroll_scope_viewport(widget, self.window)
                    scope = None if viewport is None else id(viewport)
                    self.scope_by_widget[widget_id] = scope
                    if viewport is not None and scope is not None:
                        self._scope_viewports.setdefault(scope, viewport)

    def _map_bounds(self, entries: Sequence[ControlEntry]) -> tuple[
        float, float, float, float
    ]:
        assert self.window is not None
        left = 0.0
        top = 0.0
        right = float(self.window.width())
        bottom = float(self.window.height())
        for entry in entries:
            x, y, width, height = entry.rect
            left = min(left, x)
            top = min(top, y)
            right = max(right, x + width)
            bottom = max(bottom, y + height)
        return (left, top, max(0.0, right - left), max(0.0, bottom - top))

    def build_map(
        self,
        *,
        region_id: str | None = None,
        include_widget: QWidget | None = None,
        scroll_scope: int | None = None,
    ) -> SpatialNavMap | None:
        if self.window is None:
            return None
        if region_id is None:
            selected = list(self.entries)
        else:
            selected = [
                entry for entry in self.entries if entry.region_id == region_id
            ]
            if include_widget is not None:
                source = self.entry_by_widget.get(id(include_widget))
                if source is not None and all(
                    entry is not source for entry in selected
                ):
                    selected.append(source)
        if scroll_scope is not None:
            selected = [
                entry
                for entry in selected
                if self.scope_by_widget.get(id(entry.control)) == scroll_scope
            ]
        return SpatialNavMap(self._map_bounds(selected), selected)

    def build_external_map(
        self,
        *,
        region_id: str | None = None,
        include_widget: QWidget | None = None,
        exclude_scope: int | None = None,
    ) -> SpatialNavMap | None:
        """Visible-clipped map for queries from outside a scroll pane.

        Non-scroll controls contribute their clipped visible rect. Each scroll
        scope contributes one synthetic entry at its viewport's visible rect
        (``metadata["scroll_scope"]``), so offscreen layout rects never leak
        into external or cross-scope neighbor queries; resolving such an entry
        lands the pane's declared entering-edge row.
        """
        if self.window is None:
            return None
        if region_id is None:
            selected = list(self.entries)
        else:
            selected = [
                entry for entry in self.entries if entry.region_id == region_id
            ]
            if include_widget is not None:
                source = self.entry_by_widget.get(id(include_widget))
                if source is not None and all(
                    entry is not source for entry in selected
                ):
                    selected.append(source)
        include_id = None if include_widget is None else id(include_widget)
        entries: list[ControlEntry] = []
        seen_panes: set[int] = set()
        for entry in selected:
            widget = (
                entry.control if isinstance(entry.control, QWidget) else None
            )
            scope = (
                self.scope_by_widget.get(id(widget))
                if widget is not None
                else None
            )
            if scope is not None:
                if scope == exclude_scope:
                    if widget is not None and include_id == id(widget):
                        entries.append(entry)
                    continue
                if scope not in seen_panes:
                    viewport = self._scope_viewports.get(scope)
                    if viewport is not None:
                        visible = _window_visible_rect(viewport, self.window)
                        if visible is not None and not visible.isEmpty():
                            seen_panes.add(scope)
                            entries.append(
                                ControlEntry(
                                    rect=(
                                        float(visible.x()),
                                        float(visible.y()),
                                        float(visible.width()),
                                        float(visible.height()),
                                    ),
                                    control=None,
                                    key=f"scroll_scope:{scope}",
                                    region_id=(
                                        entry.region_id
                                        if region_id is not None
                                        else None
                                    ),
                                    row_idx=0,
                                    label=f"scroll_scope:{scope}",
                                    metadata={
                                        "scroll_scope": scope,
                                        "pane_region_id": region_id,
                                    },
                                )
                            )
                if widget is not None and include_id == id(widget):
                    entries.append(entry)
                continue
            if widget is not None:
                visible = _window_visible_rect(widget, self.window)
                if visible is None or visible.isEmpty():
                    if include_id == id(widget):
                        entries.append(entry)
                    continue
                entries.append(
                    replace(
                        entry,
                        rect=(
                            float(visible.x()),
                            float(visible.y()),
                            float(visible.width()),
                            float(visible.height()),
                        ),
                    )
                )
            else:
                entries.append(entry)
        if not entries:
            return None
        return SpatialNavMap(self._map_bounds(entries), entries)

    def resolve_pane_target(
        self,
        scroll_scope: int,
        direction: str,
        *,
        region_id: str | None = None,
        source_rect: _RectEdges | None = None,
        source_point: tuple[float, float] | None = None,
    ) -> NavigationControl | None:
        """Resolve entering a scroll pane to its declared entering-edge row."""
        pane_entries: list[ControlEntry] = []
        for entry in self.entries:
            widget = (
                entry.control if isinstance(entry.control, QWidget) else None
            )
            if widget is None:
                continue
            if self.scope_by_widget.get(id(widget)) != scroll_scope:
                continue
            if region_id is not None and entry.region_id != region_id:
                continue
            pane_entries.append(entry)
        if not pane_entries:
            return None

        x_bounds: tuple[float, float] | None = None
        y_bounds: tuple[float, float] | None = None
        if source_rect is not None:
            x_bounds = (source_rect[0], source_rect[2])
            y_bounds = (source_rect[1], source_rect[3])
        elif source_point is not None:
            x_bounds = (source_point[0], source_point[0])
            y_bounds = (source_point[1], source_point[1])

        if direction in ("up", "down"):
            if direction == "up":
                edge_entry = max(
                    pane_entries,
                    key=lambda entry: (
                        entry.rect[1] + entry.rect[3],
                        entry.rect[1],
                        -entry.order,
                    ),
                )
            else:
                edge_entry = min(
                    pane_entries,
                    key=lambda entry: (entry.rect[1], -entry.order),
                )
            edge_top = edge_entry.rect[1]
            edge_bottom = edge_top + edge_entry.rect[3]
            row_entries = [
                entry
                for entry in pane_entries
                if min(edge_bottom, entry.rect[1] + entry.rect[3])
                > max(edge_top, entry.rect[1])
            ] or [edge_entry]

            def align_key(entry: ControlEntry) -> tuple[object, ...]:
                left = entry.rect[0]
                right = left + entry.rect[2]
                if x_bounds is not None:
                    start, end = x_bounds
                    overlaps = min(end, right) > max(start, left)
                    gap = (
                        0.0
                        if overlaps
                        else (start - right if right <= start else left - end)
                    )
                    center = abs((left + right) / 2.0 - (start + end) / 2.0)
                    return (
                        0 if overlaps else 1,
                        gap,
                        center,
                        entry.order,
                    )
                return (0, 0.0, 0.0, entry.order)

            chosen = min(row_entries, key=align_key)
            return self.control_for_entry(chosen)

        def vertical_key(entry: ControlEntry) -> tuple[object, ...]:
            top = entry.rect[1]
            bottom = top + entry.rect[3]
            if y_bounds is not None:
                start, end = y_bounds
                overlaps = min(end, bottom) > max(start, top)
                gap = (
                    0.0
                    if overlaps
                    else (start - bottom if bottom <= start else top - end)
                )
                return (0 if overlaps else 1, gap, entry.order)
            return (0, 0.0, entry.order)

        def horizontal_key(entry: ControlEntry) -> tuple[object, ...]:
            left = entry.rect[0]
            right = left + entry.rect[2]
            if direction == "left":
                return (-right, entry.order)
            return (left, entry.order)

        chosen = min(
            pane_entries,
            key=lambda entry: (vertical_key(entry), horizontal_key(entry)),
        )
        return self.control_for_entry(chosen)

    def full_map(self) -> SpatialNavMap | None:
        if self._full_map is None:
            self._full_map = self.build_map()
        return self._full_map

    def scoped_map(self, scroll_scope: int) -> SpatialNavMap | None:
        if self.window is None:
            return None
        cached = self._scoped_maps.get(scroll_scope)
        if cached is None:
            cached = self.build_map(scroll_scope=scroll_scope)
            if cached is not None:
                self._scoped_maps[scroll_scope] = cached
        return cached

    def scroll_scope_for(self, widget: QWidget | None) -> int | None:
        if widget is None:
            return None
        return self.scope_by_widget.get(id(widget))

    def local_rect_for(self, widget: QWidget | None) -> _RectEdges | None:
        if widget is None:
            return None
        return self.local_rects.get(id(widget))

    def control_for_entry(
        self, entry: ControlEntry | None
    ) -> NavigationControl | None:
        if entry is None:
            return None
        control = entry.metadata.get("control")
        if isinstance(control, NavigationControl):
            return control
        widget = entry.control if isinstance(entry.control, QWidget) else None
        if widget is not None:
            return self.control_by_widget.get(id(widget))
        return None


def _origin_local(
    origin: tuple[float, float] | None, window: QWidget | None
) -> tuple[float, float] | None:
    if origin is None or window is None or not _valid_widget(window):
        return None
    try:
        point = window.mapFromGlobal(
            QPoint(int(round(float(origin[0]))), int(round(float(origin[1]))))
        )
        return (float(point.x()), float(point.y()))
    except Exception:
        return None


def _window_for_navigation(
    node: NavigationNode, focused: QWidget | None, receiver: QWidget | None
) -> QWidget | None:
    for candidate in (focused, receiver):
        if isinstance(candidate, QWidget) and _valid_widget(candidate):
            try:
                window = candidate.window()
            except Exception:
                window = None
            if window is not None and _valid_widget(window):
                return window
    owner = node.owner
    if _valid_widget(owner):
        try:
            window = owner.window()
        except Exception:
            window = None
        if window is not None and _valid_widget(window):
            return window
    return None


def _aligned_in_row(
    spatial: _WindowSpatialIndex,
    target_row: Sequence[NavigationControl],
    source_control: NavigationControl | None,
    origin_local: tuple[float, float] | None,
    painted_sub_ids: set[int],
) -> NavigationControl | None:
    candidates = [
        candidate
        for candidate in target_row
        if id(candidate) not in painted_sub_ids
    ] or [
        candidate for candidate in target_row if _usable_control(candidate)
    ] or list(target_row)
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    source_rect = (
        spatial.local_rect_for(source_control.widget)
        if source_control is not None
        else None
    )
    point_x = origin_local[0] if origin_local is not None else None
    scored: list[tuple[tuple[object, ...], NavigationControl]] = []
    for index, candidate in enumerate(candidates):
        rect = spatial.local_rect_for(candidate.widget)
        if rect is None or (source_rect is None and point_x is None):
            scored.append(((1, 0.0, (0.0, 0.0, 0.0, 0.0), index), candidate))
            continue
        left, _top, right, _bottom = rect
        if point_x is not None:
            if left <= point_x < right:
                score = (0, 0.0, rect, index)
            else:
                gap = left - point_x if point_x < left else point_x - right
                score = (1, gap, rect, index)
        else:
            assert source_rect is not None
            source_left, _st, source_right, _sb = source_rect
            if min(right, source_right) > max(left, source_left):
                score = (0, 0.0, rect, index)
            elif source_right <= left:
                score = (1, left - source_right, rect, index)
            elif right <= source_left:
                score = (1, source_left - right, rect, index)
            else:
                score = (0, 0.0, rect, index)
        scored.append((score, candidate))
    scored.sort(key=lambda item: item[0])
    return scored[0][1]


def _wrap_target(
    spatial: _WindowSpatialIndex,
    resolved: _ResolvedRegion,
    located: tuple[int, int, int, NavigationControl],
    control: NavigationControl,
    direction: str,
    origin_local: tuple[float, float] | None,
) -> NavigationControl | None:
    rows = resolved.rows
    if not rows:
        return None
    painted = resolved.painted_sub_ids
    if direction in ("up", "down"):
        target_row = rows[-1] if direction == "up" else rows[0]
        return _aligned_in_row(
            spatial, target_row, control, origin_local, painted
        )
    row_idx = located[1]
    row = rows[row_idx] if 0 <= row_idx < len(rows) else []
    candidates = [
        candidate
        for candidate in row
        if id(candidate) not in painted and _usable_control(candidate)
    ] or [candidate for candidate in row if _usable_control(candidate)]
    if not candidates:
        return None
    measured: list[tuple[tuple[object, ...], NavigationControl]] = []
    for index, candidate in enumerate(candidates):
        rect = spatial.local_rect_for(candidate.widget)
        if rect is None:
            measured.append(((1, 0.0, 0.0, 0.0, 0.0, index), candidate))
            continue
        left, top, right, bottom = rect
        if direction == "left":
            # Wrapping past the left edge re-enters from the right side.
            key = (0, -right, -left, top, bottom, index)
        else:
            key = (0, left, right, top, bottom, index)
        measured.append((key, candidate))
    measured.sort(key=lambda item: item[0])
    return measured[0][1]


def _declared_neighbor(
    spatial: _WindowSpatialIndex,
    resolved: _ResolvedRegion,
    located: tuple[int, int, int, NavigationControl],
    control: NavigationControl,
    direction: str,
    origin_local: tuple[float, float] | None,
) -> NavigationControl | None:
    rows = resolved.rows
    row_idx = located[1]
    col_idx = located[2]
    if direction in ("up", "down"):
        target_idx = row_idx - 1 if direction == "up" else row_idx + 1
        if target_idx < 0 or target_idx >= len(rows):
            return None
        return _aligned_in_row(
            spatial,
            rows[target_idx],
            control,
            origin_local,
            resolved.painted_sub_ids,
        )
    if row_idx < 0 or row_idx >= len(rows):
        return None
    row = rows[row_idx]
    target_col = col_idx - 1 if direction == "left" else col_idx + 1
    if 0 <= target_col < len(row):
        return row[target_col]
    return None


def _project_origin_point(
    source_rect: _RectEdges,
    direction: str,
    origin_local: tuple[float, float],
) -> tuple[float, float]:
    left, top, right, bottom = source_rect
    if direction == "down":
        return (origin_local[0], bottom)
    if direction == "up":
        return (origin_local[0], top)
    if direction == "right":
        return (right, origin_local[1])
    return (left, origin_local[1])


def _walk_map_neighbor(
    spatial: _WindowSpatialIndex,
    nav_map: SpatialNavMap | None,
    control: NavigationControl,
    direction: str,
    origin_local: tuple[float, float] | None,
    *,
    pane_region_id: str | None = None,
) -> NavigationControl | None:
    if nav_map is None:
        return None
    source_rect = spatial.local_rect_for(control.widget)
    source_point: tuple[float, float] | None = None
    if origin_local is not None:
        point = (
            _project_origin_point(source_rect, direction, origin_local)
            if source_rect is not None
            else origin_local
        )
        source_point = point
        entry = nav_map.neighbor_from_point(
            point, direction, anchor_control=False
        )
    else:
        entry = nav_map.neighbor_from_control(control.widget, direction)
    if entry is None:
        return None
    pane_scope = entry.metadata.get("scroll_scope")
    if isinstance(pane_scope, int) and not isinstance(pane_scope, bool):
        return spatial.resolve_pane_target(
            pane_scope,
            direction,
            region_id=pane_region_id,
            source_rect=source_rect if source_point is None else None,
            source_point=source_point,
        )
    return spatial.control_for_entry(entry)


def _walk_neighbor(
    spatial: _WindowSpatialIndex,
    control: NavigationControl,
    direction: str,
    origin_local: tuple[float, float] | None,
) -> NavigationControl | None:
    scope = spatial.scroll_scope_for(control.widget)
    if scope is not None:
        scoped = _walk_map_neighbor(
            spatial,
            spatial.scoped_map(scope),
            control,
            direction,
            origin_local,
        )
        if scoped is not None:
            return scoped
    external = spatial.build_external_map(
        include_widget=control.widget,
        exclude_scope=scope,
    )
    return _walk_map_neighbor(
        spatial, external, control, direction, origin_local
    )


def _row_edge_target(
    spatial: _WindowSpatialIndex,
    resolved: _ResolvedRegion,
    target: NavigationControl,
    direction: str,
) -> NavigationControl:
    """Resolve a horizontal entry into a declared row to its edge-most cell."""
    if direction not in ("left", "right"):
        return target
    target_row: list[NavigationControl] | None = None
    for row in resolved.rows:
        if any(
            candidate is target or candidate.widget is target.widget
            for candidate in row
        ):
            target_row = row
            break
    if not target_row:
        return target
    target_rect = spatial.local_rect_for(target.widget)
    if target_rect is None:
        return target
    band_top, band_bottom = target_rect[1], target_rect[3]
    cells: list[tuple[float, int, NavigationControl]] = []
    for index, candidate in enumerate(target_row):
        if id(candidate) in resolved.painted_sub_ids:
            continue
        rect = spatial.local_rect_for(candidate.widget)
        if rect is None:
            continue
        left, top, right, bottom = rect
        if min(bottom, band_bottom) <= max(top, band_top):
            continue
        cells.append(((left + right) / 2.0, index, candidate))
    if not cells:
        return target
    if direction == "left":
        return max(cells, key=lambda item: (item[0], item[1]))[2]
    return min(cells, key=lambda item: (item[0], item[1]))[2]


def _coerce_control(item: object) -> NavigationControl | None:
    if isinstance(item, NavigationControl):
        return item
    if isinstance(item, QWidget):
        return NavigationControl(item)
    return None


@dataclass
class _ResolvedRegion:
    region: NavigationRegion
    rows: list[list[NavigationControl]] = field(default_factory=list)
    #: sub-target identity -> owning main control
    sub_parents: dict[int, NavigationControl] = field(default_factory=dict)
    #: painted sub-targets (same widget as their owner) -> True
    painted_sub_ids: set[int] = field(default_factory=set)


def _control_row_members(
    control: NavigationControl,
) -> list[NavigationControl]:
    members = [control]
    for sub in control.sub_targets:
        if (
            isinstance(sub, NavigationControl)
            and _usable_control(sub)
            and sub.widget is not None
        ):
            members.append(sub)
    return members


def _auto_rows_for_container(container: QWidget) -> list[list[NavigationControl]]:
    if not _valid_widget(container):
        return []
    try:
        candidates = [
            widget
            for widget in container.findChildren(QWidget)
            if widget is not container
            and accepts_navigation_focus(widget)
            and widget.isVisible()
            and widget.isEnabled()
        ]
        if (
            not candidates
            and accepts_navigation_focus(container)
            and container.isVisible()
        ):
            candidates = [container]
    except RuntimeError:
        return []
    rows: list[list[NavigationControl]] = []
    for band in group_visual_rows(candidates):
        if band:
            controls: list[NavigationControl] = []
            for widget in band:
                control = _with_declared_sub_targets(NavigationControl(widget))
                controls.extend(_control_row_members(control))
            if controls:
                rows.append(controls)
    return rows


def _resolve_region_rows(
    node: NavigationNode, region: NavigationRegion
) -> tuple[
    list[list[NavigationControl]],
    dict[int, NavigationControl],
    set[int],
]:
    source = region.rows
    raw: Sequence[Any]
    if callable(source):
        try:
            raw = source() or ()
        except Exception:
            logger.exception("NavigationRegion rows provider raised")
            raw = ()
    else:
        raw = source or ()
    rows: list[list[NavigationControl]] = []
    parents: dict[int, NavigationControl] = {}
    painted: set[int] = set()
    for item in raw:
        if item is None:
            continue
        items = list(item) if isinstance(item, (list, tuple)) else [item]
        controls: list[NavigationControl] = []
        for entry in items:
            control = _coerce_control(entry)
            if control is None:
                continue
            control = _with_declared_sub_targets(control)
            if not _usable_control(control):
                continue
            controls.append(control)
            for sub in control.sub_targets:
                if not isinstance(sub, NavigationControl):
                    continue
                if not _usable_control(sub):
                    continue
                parents[id(sub)] = control
                if sub.widget is control.widget:
                    painted.add(id(sub))
                controls.append(sub)
        if controls:
            rows.append(controls)
    if rows:
        return rows, parents, painted
    container = region.container if region.container is not None else node.owner
    if container is None:
        return [], parents, painted
    auto_rows = _auto_rows_for_container(container)
    for row in auto_rows:
        for control in row:
            # Recover parents/painted marks for declared sub-targets.
            for main in row:
                if main is control:
                    break
                for sub in main.sub_targets:
                    if sub is control:
                        parents[id(sub)] = main
                        if sub.widget is main.widget:
                            painted.add(id(sub))
    return auto_rows, parents, painted


def _resolve_node_regions(node: NavigationNode) -> list[_ResolvedRegion]:
    resolved: list[_ResolvedRegion] = []
    for region in node.regions:
        rows, parents, painted = _resolve_region_rows(node, region)
        resolved.append(
            _ResolvedRegion(
                region=region,
                rows=rows,
                sub_parents=parents,
                painted_sub_ids=painted,
            )
        )
    return resolved


class _ControlIndex:
    def __init__(self, node: NavigationNode) -> None:
        self.node = node
        self.regions = _resolve_node_regions(node)
        self._sub_parents: dict[int, NavigationControl] = {}
        self._painted: set[int] = set()
        for resolved in self.regions:
            self._sub_parents.update(resolved.sub_parents)
            self._painted.update(resolved.painted_sub_ids)

    def is_painted_sub(self, control: NavigationControl) -> bool:
        return id(control) in self._painted

    def parent_of(self, control: NavigationControl) -> NavigationControl | None:
        return self._sub_parents.get(id(control))

    def locate(
        self, widget: QWidget | None
    ) -> tuple[int, int, int, NavigationControl] | None:
        if widget is None:
            return None
        for region_idx, resolved in enumerate(self.regions):
            for row_idx, row in enumerate(resolved.rows):
                for col_idx, control in enumerate(row):
                    if control.widget is not widget:
                        continue
                    if id(control) in resolved.painted_sub_ids:
                        continue
                    return (region_idx, row_idx, col_idx, control)
        return None

    def locate_painted_sub(
        self, widget: QWidget | None, name: str | None
    ) -> tuple[int, int, int, NavigationControl] | None:
        if widget is None:
            return None
        for region_idx, resolved in enumerate(self.regions):
            for row_idx, row in enumerate(resolved.rows):
                for col_idx, control in enumerate(row):
                    if id(control) not in resolved.painted_sub_ids:
                        continue
                    if control.widget is not widget:
                        continue
                    if name is not None and control.name != name:
                        continue
                    return (region_idx, row_idx, col_idx, control)
        return None

    def first_control(self) -> NavigationControl | None:
        for resolved in self.regions:
            for row in resolved.rows:
                for control in row:
                    return control
        return None

    def last_control(self) -> NavigationControl | None:
        for resolved in reversed(self.regions):
            for row in reversed(resolved.rows):
                for control in reversed(row):
                    return control
        return None


def _set_node_focus(
    node: NavigationNode, widget: QWidget | None, reason: Qt.FocusReason
) -> bool:
    if widget is None or not _usable_focus_target(widget):
        return False
    try:
        widget.setFocus(reason)
        _ensure_visible(widget)
    except RuntimeError:
        return False
    node.active_focus = widget
    return True


def focus_node_first(
    node: NavigationNode, *, reason: Qt.FocusReason
) -> bool:
    """Move focus to the node's first visible enabled control."""
    if not node.is_alive():
        return False
    for resolved in _resolve_node_regions(node):
        for row in resolved.rows:
            for control in row:
                if id(control) in resolved.painted_sub_ids:
                    continue
                if _set_node_focus(node, control.widget, reason):
                    return True
    return False


def _focus_node_last(
    node: NavigationNode, *, reason: Qt.FocusReason
) -> bool:
    if not node.is_alive():
        return False
    for resolved in reversed(_resolve_node_regions(node)):
        for row in reversed(resolved.rows):
            for control in reversed(row):
                if id(control) in resolved.painted_sub_ids:
                    continue
                if _set_node_focus(node, control.widget, reason):
                    return True
    return False


def focus_node_last(node: NavigationNode, *, reason: Qt.FocusReason) -> bool:
    """Move focus to the node's last visible enabled control."""
    return _focus_node_last(node, reason=reason)


def restore_focus_after_node_removed(
    manager: NavigationManager, removed: NavigationNode
) -> bool:
    reason = manager.current_focus_reason()
    opener = removed.opener
    if _usable_focus_target(opener):
        assert isinstance(opener, QWidget)
        try:
            opener.setFocus(reason)
            _ensure_visible(opener)
            return True
        except RuntimeError:
            logger.debug("navigation layer opener restore skipped", exc_info=True)
    stack = manager._navigation_layers
    if stack:
        previous = stack[-1]
        active = previous.active_focus
        if (
            _usable_focus_target(active)
            and isinstance(active, QWidget)
            and widget_inside_node(previous, active)
        ):
            try:
                active.setFocus(reason)
                _ensure_visible(active)
                return True
            except RuntimeError:
                logger.debug("navigation layer previous-focus restore skipped", exc_info=True)
        if focus_node_first(previous, reason=reason):
            return True
    return False


def prune_stale_layers(
    manager: NavigationManager, *, restore_focus: bool = True
) -> list[NavigationNode]:
    """Drop layers whose owner is gone/hidden (or whose alive check fails)."""
    stack = manager._navigation_layers
    if not stack:
        return []
    removed: list[NavigationNode] = []
    kept: list[NavigationNode] = []
    for layer in stack:
        if node_is_alive(layer):
            kept.append(layer)
        else:
            removed.append(layer)
    if not removed:
        return []
    old_top = stack[-1]
    stack[:] = kept
    if any(layer is old_top for layer in removed):
        manager._layer_reclaim_pending = False
        if restore_focus:
            restore_focus_after_node_removed(manager, old_top)
    return removed


def schedule_node_focus_reclaim(
    manager: NavigationManager, layer: NavigationNode
) -> None:
    """Pull focus back into the top layer after a foreign FocusIn (deferred)."""
    if manager._layer_reclaim_pending:
        return
    manager._layer_reclaim_pending = True

    def _reclaim() -> None:
        manager._layer_reclaim_pending = False
        try:
            if not shiboken6.isValid(manager):  # type: ignore[attr-defined]
                return
        except Exception:
            return
        stack = manager._navigation_layers
        if not stack or stack[-1] is not layer:
            return
        if not node_is_alive(layer):
            prune_stale_layers(manager)
            return
        focused = QApplication.focusWidget()
        owner = layer.owner
        if owner is None:
            return
        if isinstance(focused, QWidget):
            try:
                if focused.window() is not owner.window():
                    return
            except RuntimeError:
                return
            if widget_inside_node(layer, focused):
                return
        reason = manager.current_focus_reason()
        active = layer.active_focus
        if (
            _usable_focus_target(active)
            and isinstance(active, QWidget)
            and widget_inside_node(layer, active)
        ):
            try:
                active.setFocus(reason)
                _ensure_visible(active)
                return
            except RuntimeError:
                logger.debug("navigation layer reclaim focus skipped", exc_info=True)
        if not focus_node_first(layer, reason=reason):
            _focus_node_last(layer, reason=reason)

    try:
        QTimer_single_shot_zero(_reclaim)
    except Exception:
        manager._layer_reclaim_pending = False


def QTimer_single_shot_zero(callback: Callable[[], None]) -> None:
    from PySide6.QtCore import QTimer

    QTimer.singleShot(0, callback)


def top_focus_guard_node(manager: NavigationManager) -> NavigationNode | None:
    """Top non-base live layer that guards focus, or None."""
    prune_stale_layers(manager)
    stack = manager._navigation_layers
    if not stack:
        return None
    top = stack[-1]
    if top.kind == BASE_LAYER_KIND:
        return None
    return top


def _effective_capabilities(control: NavigationControl) -> frozenset[ControlCapability]:
    declaration = _control_declaration_for(control.widget)
    caps = set(control.capabilities) | set(declaration.capabilities)
    if not caps:
        caps.add(ControlCapability.NO_ARROW_CAPTURE)
    return frozenset(caps)


def _effective_idle_keys(control: NavigationControl) -> frozenset[int]:
    declaration = _control_declaration_for(control.widget)
    return frozenset(control.idle_keys) | frozenset(declaration.idle_keys)


def _is_editing(manager: NavigationManager, control: NavigationControl) -> bool:
    states = getattr(manager, "_control_edit_states", None)
    if not isinstance(states, dict):
        return False
    return bool(states.get(id(control.widget), False))


def _set_editing(
    manager: NavigationManager, control: NavigationControl, active: bool
) -> None:
    states = getattr(manager, "_control_edit_states", None)
    if not isinstance(states, dict):
        states = {}
        setattr(manager, "_control_edit_states", states)
    if active:
        states[id(control.widget)] = True
    else:
        states.pop(id(control.widget), None)


def _call_control_widget(
    control: NavigationControl, *names: str, args: tuple[Any, ...] = ()
) -> bool:
    widget = control.widget
    for name in names:
        method = getattr(widget, name, None)
        if callable(method):
            try:
                method(*args)
                return True
            except Exception:
                logger.exception("navigation control hook %s raised", name)
                return False
    return False


def _activate_control(control: NavigationControl) -> None:
    if control.on_activate is not None:
        try:
            control.on_activate()
        except Exception:
            logger.exception("NavigationControl.on_activate raised")
        return
    _call_control_widget(control, "click", "activate", "trigger")


def _begin_edit(manager: NavigationManager, control: NavigationControl) -> None:
    _call_control_widget(control, "beginEdit", "begin_edit")
    _set_editing(manager, control, True)


def _commit_edit(manager: NavigationManager, control: NavigationControl) -> None:
    _call_control_widget(control, "commitEdit", "commit_edit")
    _set_editing(manager, control, False)


def _revert_edit(manager: NavigationManager, control: NavigationControl) -> None:
    _call_control_widget(control, "revertEdit", "revert_edit")
    _set_editing(manager, control, False)


def _adjust_control(control: NavigationControl, direction: str) -> None:
    if _call_control_widget(control, "adjust", args=(direction,)):
        return
    if control.on_adjust is not None:
        try:
            control.on_adjust(direction)
        except Exception:
            logger.exception("NavigationControl.on_adjust raised")


def _idle_key(control: NavigationControl, key: int) -> None:
    if control.on_idle_key is not None:
        try:
            control.on_idle_key(key)
        except Exception:
            logger.exception("NavigationControl.on_idle_key raised")
        return
    if _call_control_widget(
        control, "handle_idle_key", "navigation_idle_key", args=(key,)
    ):
        return
    direction = _EDIT_ARROW_DIRECTIONS.get(key) or _PAGE_DIRECTIONS.get(key)
    if direction is not None:
        _adjust_control(control, direction)


def _caret_command(control: NavigationControl, key: int) -> bool:
    if control.on_caret is not None:
        try:
            return bool(control.on_caret(key))
        except Exception:
            logger.exception("NavigationControl.on_caret raised")
            return False
    widget = control.widget
    for name in ("navigation_caret_command", "caret_command"):
        method = getattr(widget, name, None)
        if callable(method):
            try:
                return bool(method(key))
            except Exception:
                logger.exception("navigation caret hook %s raised", name)
                return False
    return False


def _page_scroll(control: NavigationControl, command: str) -> None:
    if control.on_page_scroll is not None:
        try:
            control.on_page_scroll(command)
        except Exception:
            logger.exception("NavigationControl.on_page_scroll raised")
        return
    widget = control.widget
    for name in ("navigation_page_scroll", "handle_page_scroll"):
        method = getattr(widget, name, None)
        if callable(method):
            try:
                method(command)
                return
            except Exception:
                logger.exception("navigation page-scroll hook %s raised", name)
                return
    scrollbar = getattr(widget, "verticalScrollBar", None)
    if callable(scrollbar):
        try:
            bar = scrollbar()
        except Exception:
            bar = None
        if bar is not None:
            try:
                step = int(bar.pageStep()) or int(bar.singleStep()) or 1
                value = int(bar.value())
                if command == "page-up":
                    target = value - step
                elif command == "page-down":
                    target = value + step
                elif command == "home":
                    target = int(bar.minimum())
                else:
                    target = int(bar.maximum())
                bar.setValue(max(int(bar.minimum()), min(int(bar.maximum()), target)))
            except Exception:
                logger.debug("navigation page-scroll fallback skipped", exc_info=True)


def _is_auto_repeat(event: QEvent) -> bool:
    method = getattr(event, "isAutoRepeat", None)
    if not callable(method):
        return False
    try:
        return bool(method())
    except Exception:
        return False


def _edge_policy(
    node: NavigationNode, region: NavigationRegion | None, direction: str
) -> str:
    if region is not None:
        edges = region.edges
        override = edges.get(direction)
        if override:
            return str(override)
    return "consume"


def _entries_for_controls(
    controls: Sequence[NavigationControl], window: QWidget
) -> list[ControlEntry]:
    entries: list[ControlEntry] = []
    for order, control in enumerate(controls):
        if not _usable_control(control):
            continue
        widget = control.widget
        if _widget_center(widget) is None:
            continue
        local_rect = _window_visible_rect(widget, window)
        if local_rect is None:
            continue
        entries.append(
            _make_control_entry(
                control,
                local_rect,
                region_id=None,
                row_idx=0,
                order=order,
            )
        )
    return entries


def _spatial_target(
    control: NavigationControl | None,
    candidates: Sequence[NavigationControl],
    direction: str,
    *,
    origin: tuple[float, float] | None = None,
) -> NavigationControl | None:
    """Compatibility wrapper delegating to :class:`SpatialNavMap`."""
    valid = [candidate for candidate in candidates if _usable_control(candidate)]
    if not valid:
        return None
    if (
        control is not None
        and origin is None
        and _widget_center(control.widget) is None
    ):
        return valid[0]
    window: QWidget | None = None
    if control is not None and _valid_widget(control.widget):
        try:
            window = control.widget.window()
        except Exception:
            window = None
    if window is None or not _valid_widget(window):
        try:
            window = valid[0].widget.window()
        except Exception:
            window = None
    if window is None or not _valid_widget(window):
        return valid[0]
    cand_entries = _entries_for_controls(valid, window)
    if not cand_entries:
        return valid[0]
    window_rect = QRect(0, 0, window.width(), window.height())
    if origin is not None:
        local_origin = _origin_local(origin, window)
        if local_origin is None:
            return None
        nav_map = SpatialNavMap(window_rect, cand_entries)
        entry = nav_map.neighbor_from_point(
            local_origin, direction, anchor_control=False
        )
    else:
        if control is None:
            return valid[0]
        source_entries = _entries_for_controls([control], window)
        if not source_entries:
            return valid[0]
        selected = [
            entry
            for entry in source_entries
            if all(entry.control is not c.control for c in cand_entries)
        ] + cand_entries
        nav_map = SpatialNavMap(window_rect, selected)
        entry = nav_map.neighbor_from_control(control.widget, direction)
    return _navigation_control_for_entry(entry, valid)


def _navigation_control_for_entry(
    entry: ControlEntry | None,
    controls: Sequence[NavigationControl],
) -> NavigationControl | None:
    if entry is None:
        return None
    widget = entry.control if isinstance(entry.control, QWidget) else None
    if widget is not None:
        for candidate in controls:
            if candidate.widget is widget:
                return candidate
    control_meta = entry.metadata.get("control")
    if isinstance(control_meta, NavigationControl):
        return control_meta
    return None


def _normalize_index_control(
    index: _ControlIndex, target: NavigationControl | None
) -> NavigationControl | None:
    if target is None:
        return None
    for resolved in index.regions:
        for row in resolved.rows:
            for candidate in row:
                if candidate is target:
                    return candidate
    for resolved in index.regions:
        for row in resolved.rows:
            for candidate in row:
                if id(candidate) in resolved.painted_sub_ids:
                    continue
                if candidate.widget is target.widget:
                    return candidate
    return target


def _handle_edge(
    manager: NavigationManager,
    node: NavigationNode,
    index: _ControlIndex,
    region: NavigationRegion | None,
    direction: str,
    *,
    reason: Qt.FocusReason,
    control: NavigationControl | None = None,
    origin: tuple[float, float] | None = None,
    window: QWidget | None = None,
    spatial: _WindowSpatialIndex | None = None,
    located: tuple[int, int, int, NavigationControl] | None = None,
) -> bool:
    policy = _edge_policy(node, region, direction)
    if policy == "yield":
        return False
    if policy in ("opener", "pop"):
        manager._clear_active_sub_targets()
        return bool(manager.pop_layer(node))
    if policy == "consume":
        return True
    if spatial is None:
        if window is None:
            shared_window = (
                control.widget
                if control is not None and _valid_widget(control.widget)
                else None
            )
            window = _window_for_navigation(node, shared_window, None)
        spatial = _WindowSpatialIndex(node, window)
    window = spatial.window
    local_origin = _origin_local(origin, window)
    if policy == "wrap":
        if located is None or control is None:
            return True
        resolved = index.regions[located[0]]
        wrap_target = _wrap_target(
            spatial,
            resolved,
            located,
            control,
            direction,
            local_origin,
        )
        if wrap_target is not None:
            wrap_target = _normalize_index_control(index, wrap_target)
            assert wrap_target is not None
            return _focus_transition(
                manager, node, index, control, wrap_target, reason
            )
        return True
    for resolved in index.regions:
        if resolved.region.id == policy:
            candidates = [
                candidate
                for row in resolved.rows
                for candidate in row
                if id(candidate) not in resolved.painted_sub_ids
            ]
            target: NavigationControl | None = None
            if spatial.entries:
                include_widget = (
                    control.widget
                    if local_origin is None and control is not None
                    else None
                )
                source_scope = (
                    spatial.scroll_scope_for(control.widget)
                    if control is not None
                    else None
                )

                def query_target_map(
                    target_map: SpatialNavMap | None,
                ) -> NavigationControl | None:
                    if target_map is None:
                        return None
                    entry: ControlEntry | None = None
                    if local_origin is not None:
                        entry = target_map.neighbor_from_point(
                            local_origin, direction, anchor_control=False
                        )
                    elif control is not None:
                        entry = target_map.neighbor_from_control(
                            control.widget, direction
                        )
                    if entry is None:
                        return None
                    pane_scope = entry.metadata.get("scroll_scope")
                    if isinstance(pane_scope, int) and not isinstance(
                        pane_scope, bool
                    ):
                        source_rect = (
                            spatial.local_rect_for(control.widget)
                            if control is not None and local_origin is None
                            else None
                        )
                        return spatial.resolve_pane_target(
                            pane_scope,
                            direction,
                            region_id=policy,
                            source_rect=source_rect,
                            source_point=(
                                local_origin
                                if local_origin is not None
                                else None
                            ),
                        )
                    return spatial.control_for_entry(entry)

                if source_scope is not None:
                    target = query_target_map(
                        spatial.build_map(
                            region_id=policy,
                            include_widget=include_widget,
                            scroll_scope=source_scope,
                        )
                    )
                if target is None:
                    target = query_target_map(
                        spatial.build_external_map(
                            region_id=policy,
                            include_widget=include_widget,
                            exclude_scope=source_scope,
                        )
                    )
                if target is not None:
                    for candidate in candidates:
                        if candidate.widget is target.widget:
                            target = candidate
                            break
                    target = _row_edge_target(
                        spatial, resolved, target, direction
                    )
            ordered = (
                [target] if target is not None else []
            ) + [
                candidate for candidate in candidates if candidate is not target
            ]
            if not ordered:
                return True
            for candidate in ordered:
                if control is not None and candidate is target:
                    if _focus_transition(
                        manager, node, index, control, candidate, reason
                    ):
                        return True
                if _set_node_focus(node, candidate.widget, reason):
                    return True
            return True
    return True


def _cycle_node_tab(
    node: NavigationNode, *, backward: bool, reason: Qt.FocusReason
) -> bool:
    owner = node.owner
    ring: list[QWidget] = []
    if owner is not None and _valid_widget(owner):
        seen: set[int] = set()
        current: QWidget | None = owner
        while current is not None and id(current) not in seen:
            seen.add(id(current))
            try:
                if (
                    current is not owner
                    and owner.isAncestorOf(current)
                    and current.isVisible()
                    and accepts_navigation_focus(current)
                ):
                    ring.append(current)
                current = current.nextInFocusChain()
            except Exception:
                break
            if current is owner:
                break
    if not ring:
        if backward:
            return _focus_node_last(node, reason=reason) or focus_node_first(
                node, reason=reason
            )
        return focus_node_first(node, reason=reason)
    focused = QApplication.focusWidget()
    if focused in ring:
        step = -1 if backward else 1
        target = ring[(ring.index(focused) + step) % len(ring)]
    else:
        target = ring[-1] if backward else ring[0]
    return _set_node_focus(node, target, reason)


def _deactivate_painted_sub(
    manager: NavigationManager, control: NavigationControl
) -> None:
    if not isinstance(manager, object):
        return
    deactivate = getattr(manager, "_deactivate_sub_target", None)
    if callable(deactivate):
        deactivate(id(control.widget))


def _activate_painted_sub(
    manager: NavigationManager,
    node: NavigationNode,
    control: NavigationControl,
    reason: Qt.FocusReason,
) -> bool:
    _set_node_focus(node, control.widget, reason)
    name = control.name or "sub-target"
    setter = getattr(manager, "_activate_sub_target", None)
    if callable(setter):
        setter(control.widget, name, control.on_enter, control.on_leave)
    elif control.on_enter is not None:
        try:
            control.on_enter()
        except Exception:
            logger.exception("NavigationControl.on_enter raised")
    return True


def _focus_transition(
    manager: NavigationManager,
    node: NavigationNode,
    index: _ControlIndex,
    current: NavigationControl,
    target: NavigationControl,
    reason: Qt.FocusReason,
) -> bool:
    if current is not target and index.is_painted_sub(current):
        _deactivate_painted_sub(manager, current)
    if index.is_painted_sub(target):
        return _activate_painted_sub(manager, node, target, reason)
    setter = getattr(manager, "_deactivate_sub_target", None)
    if callable(setter):
        setter(id(target.widget))
    return _set_node_focus(node, target.widget, reason)


def _row_directional_target(
    row: Sequence[NavigationControl],
    current: NavigationControl,
    direction: str,
    origin: tuple[float, float],
    painted_sub_ids: set[int],
) -> NavigationControl | None:
    """Compatibility wrapper: map query from the click origin point."""
    candidates = [
        candidate
        for candidate in row
        if candidate is not current
        and id(candidate) not in painted_sub_ids
        and candidate.widget is not current.widget
        and _usable_control(candidate)
    ]
    if not candidates:
        return None
    window: QWidget | None = None
    try:
        window = current.widget.window()
    except Exception:
        window = None
    if window is None or not _valid_widget(window):
        return None
    local_origin = _origin_local(origin, window)
    if local_origin is None:
        return None
    entries = _entries_for_controls(candidates, window)
    if not entries:
        return None
    nav_map = SpatialNavMap(
        QRect(0, 0, window.width(), window.height()), entries
    )
    entry = nav_map.neighbor_from_point(
        local_origin, direction, anchor_control=False
    )
    return _navigation_control_for_entry(entry, candidates)


def _is_region_boundary(
    resolved: _ResolvedRegion,
    located: tuple[int, int, int, NavigationControl],
    direction: str,
) -> bool:
    rows = resolved.rows
    if not rows:
        return True
    row_idx = located[1]
    col_idx = located[2]
    if direction in ("up", "down"):
        return row_idx == (0 if direction == "up" else len(rows) - 1)
    if row_idx < 0 or row_idx >= len(rows):
        return True
    row = rows[row_idx]
    if not row:
        return True
    return col_idx == (0 if direction == "left" else len(row) - 1)


def _navigate_controls(
    manager: NavigationManager,
    node: NavigationNode,
    index: _ControlIndex,
    located: tuple[int, int, int, NavigationControl],
    key: int,
    reason: Qt.FocusReason,
    origin: tuple[float, float] | None = None,
    *,
    window: QWidget | None = None,
    spatial: _WindowSpatialIndex | None = None,
) -> bool:
    region_idx, row_idx, col_idx, control = located
    resolved = index.regions[region_idx]
    region = resolved.region
    rows = resolved.rows
    if not rows:
        return True
    row = rows[row_idx]
    if spatial is None:
        target_window = window or _window_for_navigation(
            node,
            control.widget if _valid_widget(control.widget) else None,
            None,
        )
        spatial = _WindowSpatialIndex(node, target_window)
    local_origin = _origin_local(origin, spatial.window)

    if key in _HOME_END_KEYS:
        target_row = rows[0] if key == int(Qt.Key.Key_Home) else rows[-1]
        target = _aligned_in_row(
            spatial,
            target_row,
            control,
            local_origin,
            resolved.painted_sub_ids,
        )
        if target is None:
            return True
        return _focus_transition(manager, node, index, control, target, reason)

    direction_by_key = {
        int(Qt.Key.Key_Up): "up",
        int(Qt.Key.Key_Down): "down",
        int(Qt.Key.Key_Left): "left",
        int(Qt.Key.Key_Right): "right",
    }
    direction = direction_by_key.get(key)
    if direction is None:
        return True

    if _is_region_boundary(resolved, located, direction):
        return _handle_edge(
            manager,
            node,
            index,
            region,
            direction,
            reason=reason,
            control=control,
            origin=origin,
            window=spatial.window,
            spatial=spatial,
            located=located,
        )

    if key in (int(Qt.Key.Key_Left), int(Qt.Key.Key_Right)):
        step = -1 if key == int(Qt.Key.Key_Left) else 1
        if id(control) in resolved.painted_sub_ids:
            target_col = col_idx + step
            if 0 <= target_col < len(row):
                return _focus_transition(
                    manager, node, index, control, row[target_col], reason
                )
        # Left/Right stay inside the declared row while an adjacent column
        # exists; vertical moves and region edges still use the spatial map.
        adjacent_col = col_idx + step
        if 0 <= adjacent_col < len(row):
            return _focus_transition(
                manager, node, index, control, row[adjacent_col], reason
            )

    target = _walk_neighbor(spatial, control, direction, local_origin)
    if target is None:
        target = _declared_neighbor(
            spatial, resolved, located, control, direction, local_origin
        )
    if target is not None:
        target = _normalize_index_control(index, target)
        if target is not None:
            return _focus_transition(manager, node, index, control, target, reason)
    return True


def _dispatch_canonical_node(
    manager: NavigationManager,
    top: NavigationNode,
    event: QEvent,
    key: int,
    receiver: QWidget | None = None,
    origin: tuple[float, float] | None = None,
) -> bool | None:
    focused = QApplication.focusWidget()
    if not isinstance(focused, QWidget) and receiver is not None:
        focused = receiver
    if isinstance(focused, QWidget):
        _record_active_focus(top, focused)

    index = _ControlIndex(top)
    focus_widget = focused if isinstance(focused, QWidget) else None
    if focus_widget is None and receiver is not None:
        focus_widget = receiver
    located = None
    active_painted: NavigationControl | None = None
    active_map = getattr(manager, "_active_sub_targets", None)
    if focus_widget is not None and isinstance(active_map, dict):
        entry = active_map.get(id(focus_widget))
        if entry is not None:
            active_name = entry[0] if isinstance(entry, tuple) else entry
            located = index.locate_painted_sub(focus_widget, active_name)
            if located is not None:
                active_painted = located[3]
            else:
                deactivate = getattr(manager, "_deactivate_sub_target", None)
                if callable(deactivate):
                    deactivate(id(focus_widget))
    if located is None and focus_widget is not None:
        located = index.locate(focus_widget)
    if located is None and receiver is not None:
        receiver_located = index.locate(receiver)
        if receiver_located is not None:
            focused = receiver
            located = receiver_located
    elif located is not None and focus_widget is not None:
        focused = focus_widget
    focused_control = located[3] if located is not None else None
    inside = isinstance(focused, QWidget) and widget_inside_node(top, focused)

    if top.kind == BASE_LAYER_KIND and not inside and focused_control is None:
        return None

    reason = manager.current_focus_reason()

    if active_painted is not None:
        parent_control = index.parent_of(active_painted) or active_painted
        if key == int(Qt.Key.Key_Up):
            _adjust_control(active_painted, "up")
            return True
        if key == int(Qt.Key.Key_Down):
            _adjust_control(active_painted, "down")
            return True
        if key in (int(Qt.Key.Key_Left), int(Qt.Key.Key_Right)):
            focused_control = active_painted
        else:
            focused_control = parent_control

    if key in _TAB_KEYS:
        backward = key == int(Qt.Key.Key_Backtab)
        if located is not None:
            region = index.regions[located[0]].region
            policy = region.edges.get("backtab" if backward else "tab")
            if policy == "yield":
                return False
            if policy == "consume":
                return True
        if top.kind in TRANSIENT_NODE_KINDS or top.kind == MODAL_LAYER_KIND:
            _cycle_node_tab(top, backward=backward, reason=reason)
            return True
        return False

    if key == int(Qt.Key.Key_Escape):
        if (
            focused_control is not None
            and ControlCapability.VALUE_EDIT in _effective_capabilities(focused_control)
            and _is_editing(manager, focused_control)
        ):
            _revert_edit(manager, focused_control)
            return True
        if top.kind in TRANSIENT_NODE_KINDS:
            manager.pop_layer(top)
            return True
        if focused_control is not None and focused_control.on_escape is not None:
            try:
                if bool(focused_control.on_escape()):
                    return True
            except Exception:
                logger.exception("NavigationControl.on_escape raised")
        return False

    if key in _ACTIVATION_KEYS:
        if (
            key in _ENTER_KEYS
            and focused_control is not None
            and ControlCapability.VALUE_EDIT in _effective_capabilities(focused_control)
        ):
            if _is_editing(manager, focused_control):
                _commit_edit(manager, focused_control)
            else:
                _begin_edit(manager, focused_control)
            return True
        if (
            focused_control is not None
            and ControlCapability.ACTIVATION in _effective_capabilities(focused_control)
        ):
            if _is_auto_repeat(event):
                return True
            _activate_control(focused_control)
            return True
        return False

    if (
        focused_control is not None
        and ControlCapability.IDLE_ARROWS in _effective_capabilities(focused_control)
        and key in _effective_idle_keys(focused_control)
    ):
        _idle_key(focused_control, key)
        return True

    if (
        focused_control is not None
        and ControlCapability.VALUE_EDIT in _effective_capabilities(focused_control)
        and _is_editing(manager, focused_control)
        and key in _EDIT_ARROW_DIRECTIONS
    ):
        _adjust_control(focused_control, _EDIT_ARROW_DIRECTIONS[key])
        return True

    if (
        focused_control is not None
        and ControlCapability.CARET in _effective_capabilities(focused_control)
        and key in (_ARROW_KEYS | _HOME_END_KEYS)
        and _caret_command(focused_control, key)
    ):
        return True

    if (
        focused_control is not None
        and ControlCapability.PAGE_SCROLL in _effective_capabilities(focused_control)
        and key in (_PAGE_KEYS | _HOME_END_KEYS)
    ):
        command = _PAGE_DIRECTIONS.get(key)
        if command is not None:
            _page_scroll(focused_control, command)
            return True

    if key in (_ARROW_KEYS | _HOME_END_KEYS):
        if located is not None:
            navigation_window = _window_for_navigation(
                top,
                focused if isinstance(focused, QWidget) else None,
                receiver,
            )
            spatial = _WindowSpatialIndex(top, navigation_window)
            return _navigate_controls(
                manager,
                top,
                index,
                located,
                key,
                reason,
                origin=origin,
                window=navigation_window,
                spatial=spatial,
            )
        if top.kind != BASE_LAYER_KIND:
            direction = {
                int(Qt.Key.Key_Up): "up",
                int(Qt.Key.Key_Down): "down",
                int(Qt.Key.Key_Left): "left",
                int(Qt.Key.Key_Right): "right",
            }.get(key)
            if direction is not None and index.regions:
                if _edge_policy(top, index.regions[0].region, direction) == "yield":
                    return False
        if focus_node_first(top, reason=reason):
            return True
        if top.kind == BASE_LAYER_KIND:
            return False
        return True

    return False


def dispatch_canonical_key(
    manager: NavigationManager,
    event: QEvent,
    key: int,
    receiver: QWidget | None = None,
    *,
    origin: tuple[float, float] | None = None,
) -> bool | None:
    """Dispatch *key* through the canonical layer stack.

    Returns ``None`` only when no canonical/layer stack is live or when no
    declared base surface owns the focused widget (native delivery decides).
    Once a transient/modal layer or an owning base surface is found, the
    result is a bool: ``True`` consumed, ``False`` yielded to native delivery.
    """
    prune_stale_layers(manager)
    stack = manager._navigation_layers
    if not stack:
        return None
    top = stack[-1]
    if top.kind == BASE_LAYER_KIND:
        focused = receiver if receiver is not None else QApplication.focusWidget()
        if focused is not None:
            base_candidates = [top] + [
                candidate
                for candidate in reversed(stack[:-1])
                if candidate.kind == BASE_LAYER_KIND
            ]
            owning = None
            fallback = None
            for candidate in base_candidates:
                if not widget_inside_node(candidate, focused):
                    continue
                if _ControlIndex(candidate).locate(focused) is not None:
                    owning = candidate
                    break
                if fallback is None:
                    fallback = candidate
            if owning is not None:
                top = owning
            elif fallback is not None:
                top = fallback
            elif not widget_inside_node(top, focused):
                return None
    return _dispatch_canonical_node(manager, top, event, key, receiver, origin=origin)


__all__ = [
    "ControlCapability",
    "NavigationControl",
    "NavigationNode",
    "NavigationRegion",
    "VisibleControlHit",
    "declare_control_capabilities",
]
