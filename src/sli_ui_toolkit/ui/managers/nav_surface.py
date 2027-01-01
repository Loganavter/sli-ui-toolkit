"""Canonical host-facing navigation surface declarations.

A host declares data only: a :class:`NavSurface` per window/root and ordered
:class:`NavRegion` entries inside it.  The toolkit infers the navigation
behaviour on top of the one strict directional-band runtime
(``select_target`` / ``scope_entry`` / ``build_nav_snapshot``):

* geometry-derived up/down/left/right edges from declared control/region
  bounds (explicit region ``edges`` are semantic overrides only — ``opener``,
  ``yield``, ``wrap``, ``consume`` or a region id);
* active-region selection for ``visible`` regions and non-empty
  overlay_scoop/modal regions that suppress the underlying visible regions
  for arrows and click-origin;
* scroll containers excluded from focus/group rows and published as coordinate
  scopes entered through ``scope_entry`` and scrolled into view on focus;
* CSD title-bar role controls (``min``/``max``/``close``) keyboard-capable by
  toolkit default;
* wrapper-container focusable-leaf inference (:func:`controls_for_container`);
* widget claim/ownership queries (:func:`claim_widget`,
  :func:`widget_owner_node`, :func:`widget_region_id`) replacing host-side
  claim registries;
* surface-level Escape (:attr:`NavSurface.on_escape`) and opener focus return
  on layer pop/hide/destruction.

No second scorer lives here: explicit callbacks and edge overrides are
semantic policies around the canonical runtime.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from .nav_rows import accepts_navigation_focus, group_visual_rows, is_scroll_pane
from .navigation_model import (
    NODE_KINDS,
    REGION_LAYOUTS,
    REGION_SCOPES,
    TITLEBAR_ROLES,
    AttachmentPolicy,
    ControlCapability,
    NavigationControl,
    NavigationNode,
    NavigationRegion,
    _normalize_capabilities,
    _resolve_node_regions,
    _valid_widget,
    ensure_titlebar_focusable,
    prune_stale_layers,
    titlebar_role,
)


@dataclass(frozen=True)
class NavRegion:
    """One canonical region declaration (data only, no key handling).

    ``owner`` is the region bounds / claim root.  ``rows`` is a sequence or a
    zero-argument provider returning rows of ``NavigationControl``/widget/
    row-sequence entries; an empty ``rows`` scans ``owner``'s focusable leaves.
    ``scope="overlay_scoop"`` (or ``"modal"``) suppresses the surface's
    visible regions while it is live and non-empty.  ``edges`` holds only
    explicit semantic overrides; geometry derives every other edge.
    """

    id: str
    owner: QWidget
    rows: Sequence[Any] | Callable[[], Sequence[Any]] = field(default_factory=tuple)
    layout: str = "rows"
    scope: str = "visible"
    edges: Mapping[str, str] = field(default_factory=dict)
    capabilities: Iterable[ControlCapability | str] = frozenset()
    on_activate: Callable[..., object] | None = None
    on_caret: Callable[..., object] | None = None
    on_escape: Callable[..., object] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("NavRegion.id must be a non-empty string")
        if not isinstance(self.owner, QWidget):
            raise TypeError("NavRegion.owner must be a QWidget")
        layout_norm = str(self.layout).strip().lower()
        if layout_norm not in REGION_LAYOUTS:
            raise ValueError(
                f"Unknown navigation region layout {self.layout!r}; "
                f"expected one of {REGION_LAYOUTS!r}"
            )
        scope_norm = str(self.scope).strip().lower()
        if scope_norm not in REGION_SCOPES:
            raise ValueError(
                f"Unknown navigation region scope {self.scope!r}; "
                f"expected one of {REGION_SCOPES!r}"
            )
        for name in ("on_activate", "on_caret", "on_escape"):
            callback = getattr(self, name)
            if callback is not None and not callable(callback):
                raise TypeError(f"NavRegion.{name} must be callable or None")
        object.__setattr__(self, "id", self.id.strip())
        object.__setattr__(self, "layout", layout_norm)
        object.__setattr__(self, "scope", scope_norm)
        object.__setattr__(self, "edges", dict(self.edges))
        object.__setattr__(
            self,
            "capabilities",
            _normalize_capabilities(self.capabilities),
        )

    def to_navigation_region(self) -> NavigationRegion:
        """Runtime region carrying the canonical fields and bounds owner."""
        return NavigationRegion(
            layout=self.layout,
            rows=self.rows,
            container=self.owner,
            id=self.id,
            edges=dict(self.edges),
            owner=self.owner,
            scope=self.scope,
            capabilities=_normalize_capabilities(self.capabilities),
            on_activate=self.on_activate,
            on_caret=self.on_caret,
            on_escape=self.on_escape,
        )


@dataclass(frozen=True)
class NavSurface:
    """One canonical surface per window/root: regions plus surface policies.

    ``kind`` is one of ``base``/``popup``/``flyout``/``menu``/``combo``/
    ``modal``.  ``opener`` is the focus-return target.  ``on_escape`` is the
    surface-level Escape action (explicit ``False`` yields, anything else
    consumes).  ``scroll_containers`` are excluded from focus/group rows and
    treated as coordinate scopes.
    """

    root: QWidget
    regions: Iterable[NavRegion | NavigationRegion] = field(default_factory=tuple)
    kind: str = "base"
    opener: QWidget | None = None
    on_escape: Callable[[], object] | None = None
    scroll_containers: Iterable[QWidget] = field(default_factory=tuple)
    attachment: AttachmentPolicy | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.root, QWidget):
            raise TypeError("NavSurface.root must be a QWidget")
        kind_norm = str(self.kind).strip().lower()
        if kind_norm not in NODE_KINDS:
            raise ValueError(
                f"Unknown navigation surface kind {self.kind!r}; "
                f"expected one of {NODE_KINDS!r}"
            )
        if self.opener is not None and not isinstance(self.opener, QWidget):
            raise TypeError("NavSurface.opener must be a QWidget or None")
        if self.on_escape is not None and not callable(self.on_escape):
            raise TypeError("NavSurface.on_escape must be callable or None")
        if self.attachment is not None and not isinstance(
            self.attachment, AttachmentPolicy
        ):
            raise TypeError("NavSurface.attachment must be an AttachmentPolicy or None")
        regions: list[NavRegion | NavigationRegion] = []
        seen_ids: set[str] = set()
        for region in self.regions:
            if not isinstance(region, (NavRegion, NavigationRegion)):
                raise TypeError(
                    "NavSurface.regions must contain NavRegion/NavigationRegion entries"
                )
            region_id = region.id
            if region_id:
                if region_id in seen_ids:
                    raise ValueError(f"duplicate NavRegion id {region_id!r}")
                seen_ids.add(region_id)
            regions.append(region)
        containers: list[QWidget] = []
        for container in self.scroll_containers:
            if not isinstance(container, QWidget):
                raise TypeError("NavSurface.scroll_containers must contain QWidgets")
            containers.append(container)
        object.__setattr__(self, "kind", kind_norm)
        object.__setattr__(self, "regions", tuple(regions))
        object.__setattr__(self, "scroll_containers", tuple(containers))

    def region(self, region_id: str) -> NavRegion | NavigationRegion | None:
        """Return the declared region with *region_id*, or ``None``."""
        for region in self.regions:
            if region.id == region_id:
                return region
        return None


@dataclass(frozen=True)
class NavClaim:
    """Result of the canonical widget -> region/control ownership query."""

    widget: QWidget
    node: NavigationNode
    region: NavigationRegion | None = None
    region_id: str | None = None
    control: NavigationControl | None = None
    exact: bool = False

    @property
    def layer(self) -> NavigationNode:
        """Alias of :attr:`node` (the owning navigation layer)."""
        return self.node

    @property
    def surface(self) -> NavSurface | None:
        surface = getattr(self.node, "surface", None)
        return surface if isinstance(surface, NavSurface) else None


def _region_to_runtime(
    surface: NavSurface, region: NavRegion | NavigationRegion
) -> NavigationRegion:
    if isinstance(region, NavRegion):
        return region.to_navigation_region()
    owner = region.owner if region.owner is not None else surface.root
    return NavigationRegion(
        layout=region.layout,
        rows=region.rows,
        container=(
            region.container
            if region.container is not None
            else (owner if region.owner is not None else surface.root)
        ),
        id=region.id,
        edges=dict(region.edges),
        owner=region.owner,
        scope=region.scope,
        capabilities=_normalize_capabilities(region.capabilities),
        on_activate=region.on_activate,
        on_caret=region.on_caret,
        on_escape=region.on_escape,
    )


def _promote_titlebar_descendants(root: QWidget) -> None:
    if not _valid_widget(root):
        return
    ensure_titlebar_focusable(root)
    try:
        for widget in root.findChildren(QWidget):
            ensure_titlebar_focusable(widget)
    except RuntimeError:
        return


def node_from_surface(
    surface: NavSurface,
    *,
    on_close: Callable[[], object] | None = None,
    alive_check: Callable[..., bool] | None = None,
) -> NavigationNode:
    """Build the runtime ``NavigationNode`` for a canonical ``NavSurface``."""
    if not isinstance(surface, NavSurface):
        raise TypeError("node_from_surface expects a NavSurface")
    _promote_titlebar_descendants(surface.root)
    regions = tuple(_region_to_runtime(surface, region) for region in surface.regions)
    node = NavigationNode(
        surface.root,
        surface.kind,
        regions=regions,
        opener=surface.opener,
        on_close=on_close,
        alive_check=alive_check,
        surface=surface,
        attachment=surface.attachment,
    )
    return node


def _widget_is_inside(ancestor: QWidget, widget: QWidget) -> bool:
    if ancestor is widget:
        return True
    try:
        return bool(ancestor.isAncestorOf(widget))
    except RuntimeError:
        return False


def controls_for_container(
    container: QWidget,
    scroll_containers: Iterable[QWidget] = (),
) -> list[NavigationControl]:
    """Infer one row of focusable leaf controls from a wrapper *container*.

    Wrapper containers that happen to be focusable are not themselves returned
    when focusable descendants exist; declared scroll containers and scroll
    panes are skipped, and CSD title-bar role controls are promoted to
    keyboard focus.  The result is in visual reading order.
    """
    if not isinstance(container, QWidget):
        raise TypeError("controls_for_container expects a QWidget")
    if not _valid_widget(container):
        return []
    excluded = tuple(
        widget
        for widget in scroll_containers
        if isinstance(widget, QWidget) and _valid_widget(widget)
    )
    try:
        descendants = [
            widget
            for widget in container.findChildren(QWidget)
            if widget is not container
            and not any(widget is blocked for blocked in excluded)
            and not is_scroll_pane(widget)
        ]
    except RuntimeError:
        descendants = []
    for widget in descendants:
        ensure_titlebar_focusable(widget)
    candidates = [
        widget
        for widget in descendants
        if accepts_navigation_focus(widget) and not widget.isHidden()
    ]
    if candidates:
        candidate_ids = {id(widget) for widget in candidates}
        leaves: list[QWidget] = []
        for widget in candidates:
            is_wrapper = False
            for other in candidates:
                if other is widget or id(other) not in candidate_ids:
                    continue
                try:
                    if widget.isAncestorOf(other):
                        is_wrapper = True
                        break
                except RuntimeError:
                    continue
            if not is_wrapper:
                leaves.append(widget)
        candidates = leaves
    elif (
        not any(container is blocked for blocked in excluded)
        and not is_scroll_pane(container)
    ):
        ensure_titlebar_focusable(container)
        if accepts_navigation_focus(container) and not container.isHidden():
            candidates = [container]
    if not candidates:
        return []
    ordered = [widget for band in group_visual_rows(candidates) for widget in band]
    controls: list[NavigationControl] = []
    for widget in ordered:
        capabilities: frozenset[ControlCapability] = frozenset()
        if titlebar_role(widget) is not None:
            capabilities = frozenset({ControlCapability.ACTIVATION})
        controls.append(
            NavigationControl(widget, capabilities=capabilities, name=None)
        )
    return controls


def _owner_depth(widget: QWidget, owner: QWidget) -> int:
    if widget is owner:
        return 0
    depth = 1
    try:
        current = widget.parentWidget()
    except RuntimeError:
        return 1_000_000
    while current is not None:
        if current is owner:
            return depth
        try:
            current = current.parentWidget()
        except RuntimeError:
            break
        depth += 1
    return 1_000_000


def _claim_node_rank(node: NavigationNode, widget: QWidget) -> int:
    if getattr(node, "kind", "base") != "base":
        return 0
    owner = node.owner
    if not _valid_widget(owner):
        return 2
    assert isinstance(owner, QWidget)
    try:
        if owner is widget:
            return 1
        if owner is widget.window():
            return 1
        if owner.window() is owner and owner.isAncestorOf(widget):
            return 1
    except RuntimeError:
        return 2
    return 2


def _manager_for(manager: object | None) -> Any:
    if manager is not None:
        return manager
    from .navigation_manager import NavigationManager

    return NavigationManager.get_instance()


def claim_widget(
    widget: QWidget,
    manager: object | None = None,
) -> NavClaim | None:
    """Resolve *widget* to its owning navigation layer/region/control.

    Precedence matches the host canonical claim contract: an exact declared
    control match outranks an ancestor/owner match; then transient layers
    (rank 0), the host root base surface (rank 1), other base layers (rank 2);
    ties go to the topmost layer and the most specific region owner.
    """
    if not isinstance(widget, QWidget) or not _valid_widget(widget):
        return None
    mgr = _manager_for(manager)
    prune_stale_layers(mgr, restore_focus=False)
    layers = list(getattr(mgr, "_navigation_layers", ()))
    best_key: tuple[object, ...] | None = None
    best_claim: NavClaim | None = None
    for layer_index, node in enumerate(layers):
        if not node.is_alive():
            continue
        node_rank = _claim_node_rank(node, widget)
        resolved_regions = _resolve_node_regions(node, include_occluded=True)
        for region_index, resolved in enumerate(resolved_regions):
            region = resolved.region
            owner = region.owner if region.owner is not None else node.owner
            registered_owner: QWidget | None = (
                owner if isinstance(owner, QWidget) and _valid_widget(owner) else None
            )
            region_claim = (
                registered_owner is not None
                and _widget_is_inside(registered_owner, widget)
            )
            owner_depth = (
                _owner_depth(widget, registered_owner)
                if registered_owner is not None
                else 1_000_000
            )
            control_index = 0
            for row in resolved.rows:
                for control in row:
                    idx = control_index
                    control_index += 1
                    if id(control) in resolved.painted_sub_ids:
                        continue
                    if control.widget is not widget:
                        continue
                    key: tuple[object, ...] = (
                        0,
                        node_rank,
                        -layer_index,
                        0,
                        owner_depth,
                        -region_index,
                        idx,
                    )
                    if best_key is None or key < best_key:
                        best_key = key
                        best_claim = NavClaim(
                            widget=widget,
                            node=node,
                            region=region,
                            region_id=region.id,
                            control=control,
                            exact=True,
                        )
            if region_claim and registered_owner is not None:
                key = (
                    1,
                    node_rank,
                    -layer_index,
                    0,
                    owner_depth,
                    -region_index,
                    0,
                )
                if best_key is None or key < best_key:
                    best_key = key
                    best_claim = NavClaim(
                        widget=widget,
                        node=node,
                        region=region,
                        region_id=region.id,
                        control=None,
                        exact=False,
                    )
        node_owner = node.owner
        if isinstance(node_owner, QWidget) and _valid_widget(node_owner):
            if _widget_is_inside(node_owner, widget):
                key = (
                    1,
                    node_rank,
                    -layer_index,
                    1,
                    _owner_depth(widget, node_owner),
                    0,
                    0,
                )
                if best_key is None or key < best_key:
                    best_key = key
                    best_claim = NavClaim(
                        widget=widget,
                        node=node,
                        region=None,
                        region_id=None,
                        control=None,
                        exact=False,
                    )
    return best_claim


def widget_owner_node(
    widget: QWidget,
    manager: object | None = None,
) -> NavigationNode | None:
    """Return the navigation layer that owns *widget*, or ``None``."""
    claim = claim_widget(widget, manager)
    return claim.node if claim is not None else None


def widget_region_id(
    widget: QWidget,
    manager: object | None = None,
) -> str | None:
    """Return the declared region id that owns *widget*, or ``None``."""
    claim = claim_widget(widget, manager)
    return claim.region_id if claim is not None else None


def focus_first_child(
    target: QWidget | NavigationNode | NavSurface,
    manager: object | None = None,
) -> bool:
    """Focus the first visible enabled control of a surface/node/owner."""
    from .navigation_model import focus_node_first

    mgr = _manager_for(manager)
    node: NavigationNode | None
    if isinstance(target, NavigationNode):
        node = target
    elif isinstance(target, NavSurface):
        node = next(
            (
                layer
                for layer in reversed(getattr(mgr, "_navigation_layers", ()))
                if getattr(layer, "surface", None) is target
            ),
            None,
        )
    else:
        node = next(
            (
                layer
                for layer in reversed(getattr(mgr, "_navigation_layers", ()))
                if layer.owner is target
            ),
            None,
        )
    if node is None:
        return False
    return focus_node_first(node, reason=mgr.current_focus_reason())


__all__ = [
    "NavClaim",
    "NavRegion",
    "NavSurface",
    "TITLEBAR_ROLES",
    "claim_widget",
    "controls_for_container",
    "ensure_titlebar_focusable",
    "focus_first_child",
    "node_from_surface",
    "titlebar_role",
    "widget_owner_node",
    "widget_region_id",
]
