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
import inspect
import logging
import weakref
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, cast

import shiboken6
from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QWidget

from .nav_rows import accepts_keyboard_focus, accepts_navigation_focus, group_visual_rows
from .navigation_debug import _key_name, nav_debug, nav_debug_enabled, widget_label
from .spatial_map import (
    NavScope,
    NavSnapshot,
    NavTarget,
    scope_entry,
    select_target,
)
from .navigation_trace import widget_ref

if TYPE_CHECKING:
    from .navigation_manager import NavigationManager

logger = logging.getLogger(__name__)

NODE_KINDS: tuple[str, ...] = ("base", "popup", "flyout", "menu", "combo", "modal")
BASE_LAYER_KIND = "base"
MODAL_LAYER_KIND = "modal"
TRANSIENT_NODE_KINDS: frozenset[str] = frozenset({"popup", "flyout", "menu", "combo"})
REGION_LAYOUTS: tuple[str, ...] = ("rows", "grid", "list", "side-column", "terminal")
REGION_SCOPES: tuple[str, ...] = ("visible", "overlay", "overlay_scoop", "modal")
TITLEBAR_ROLES: tuple[str, ...] = ("min", "max", "close")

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


_OPPOSITE_DIRECTION = {
    "up": "down",
    "down": "up",
    "left": "right",
    "right": "left",
}
_SIDE_DIRECTIONS = {
    "above": ("up", "down"),
    "below": ("down", "up"),
    "left": ("left", "right"),
    "right": ("right", "left"),
}
_ARROW_DIRECTIONS = {
    int(Qt.Key.Key_Up): "up",
    int(Qt.Key.Key_Down): "down",
    int(Qt.Key.Key_Left): "left",
    int(Qt.Key.Key_Right): "right",
}
_DIRECTION_KEYS = {direction: key for key, direction in _ARROW_DIRECTIONS.items()}
_VERTICAL_KEYS = frozenset({int(Qt.Key.Key_Up), int(Qt.Key.Key_Down)})


def _trace_step(manager: object, stage: str, outcome: str, **detail: Any) -> None:
    fn = getattr(manager, "_trace_key_step", None)
    if callable(fn):
        fn(stage, outcome, **detail)


def _trace_layer(manager: object, node: object) -> None:
    fn = getattr(manager, "_trace_key_layer", None)
    if callable(fn):
        fn(node)


def _trace_selection(manager: object, explain: dict[str, Any] | None) -> None:
    fn = getattr(manager, "_trace_key_selection", None)
    if callable(fn):
        fn(explain)


def _trace_expect_focus(manager: object, widget: object) -> None:
    fn = getattr(manager, "_trace_key_expect_focus", None)
    if callable(fn):
        fn(widget)


def _trace_miss(manager: object, reason: str) -> None:
    fn = getattr(manager, "_trace_key_miss", None)
    if callable(fn):
        fn(reason)


def _selection_miss_text(reason_text: object) -> str:
    text = str(reason_text)
    if text.startswith("no target"):
        return text
    return f"no target: {text}"


def _active_key_selection(manager: object) -> dict[str, Any] | None:
    trace = getattr(manager, "_active_key_trace", None)
    if isinstance(trace, dict):
        selection = trace.get("selection")
        if isinstance(selection, dict):
            return selection
    return None


def _trace_capability(
    manager: object,
    capability: str,
    hook: str,
    outcome: str = "consumed",
    *,
    miss: str | None = None,
    route_policy: str | None = None,
    **detail: Any,
) -> None:
    _trace_step(
        manager,
        "capability",
        outcome,
        capability=capability,
        hook=hook,
        **detail,
    )
    if route_policy is not None:
        _trace_step(manager, "route", "policy", policy=route_policy)
    if miss is not None:
        _trace_miss(manager, miss)


class ControlCapability(str, enum.Enum):
    """Declared leaf capabilities (registered per widget class by the toolkit).

    Capabilities are split by semantic meaning: ``TEXT_CARET`` edits a text
    caret, ``SELECTION_CURSOR`` moves a local selection/roving cursor,
    ``DRILL_IN`` enters an attached/linked target, ``DECLARED_KEYS`` owns an
    explicit key set, ``VALUE_EDIT`` owns the Enter/arrow edit mode,
    ``ACTIVATION`` owns Space/Return/Enter and ``PAGE_SCROLL`` owns paging.
    """

    ACTIVATION = "activation"
    VALUE_EDIT = "value-edit"
    TEXT_CARET = "text-caret"
    SELECTION_CURSOR = "selection-cursor"
    DRILL_IN = "drill-in"
    DECLARED_KEYS = "declared-keys"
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


@dataclass
class SelectionPolicy:
    """Declared selection cursor state for a ``SELECTION_CURSOR`` control.

    Moving the selection updates ``current``/``anchor``/``selected`` without
    moving Qt focus unless ``moves_focus`` is explicitly set. At a selection
    edge ``at_edge`` chooses between yielding to the region walk (``"yield"``)
    and consuming the key in place (``"consume"``).
    """

    count: int | Callable[[], int] = 0
    current: int = 0
    anchor: int = 0
    selected: set[int] = field(default_factory=set)
    at_edge: str = "yield"
    moves_focus: bool = False
    wrap: bool = False
    keys: frozenset[int] = field(
        default_factory=lambda: frozenset({int(Qt.Key.Key_Up), int(Qt.Key.Key_Down)})
    )
    on_selection_changed: Callable[["SelectionPolicy"], object] | None = None

    def __post_init__(self) -> None:
        edge = str(self.at_edge).strip().lower()
        if edge not in ("yield", "consume"):
            raise ValueError(
                f"Unknown SelectionPolicy.at_edge {self.at_edge!r}; expected yield or consume"
            )
        object.__setattr__(self, "at_edge", edge)
        object.__setattr__(self, "selected", set(self.selected))
        object.__setattr__(
            self, "keys", frozenset(int(key) for key in self.keys)
        )

    def row_count(self) -> int:
        raw = self.count() if callable(self.count) else self.count
        try:
            return max(0, int(raw))
        except (TypeError, ValueError):
            return 0

    def has_active_selection(self) -> bool:
        """True while this policy holds a local selection Escape can clear."""
        return bool(self.selected)

    def _changed(self) -> None:
        if callable(self.on_selection_changed):
            try:
                self.on_selection_changed(self)
            except Exception:
                logger.exception("SelectionPolicy.on_selection_changed raised")

    def move_for_key(self, key: int, *, extend: bool = False) -> bool:
        """Apply a selection-cursor key; False means the edge was reached."""
        key_int = int(key)
        if key_int not in self.keys:
            return False
        count = self.row_count()
        if count <= 0:
            return False
        if self.current < 0:
            target = 0
        elif key_int == int(Qt.Key.Key_Home):
            target = 0
        elif key_int == int(Qt.Key.Key_End):
            target = count - 1
        elif key_int in (
            int(Qt.Key.Key_Up),
            int(Qt.Key.Key_Left),
            int(Qt.Key.Key_PageUp),
        ):
            safe = max(0, min(count - 1, self.current))
            if safe <= 0:
                if not self.wrap:
                    return False
                target = count - 1
            else:
                target = safe - 1
        else:
            safe = max(0, min(count - 1, self.current))
            if safe >= count - 1:
                if not self.wrap:
                    return False
                target = 0
            else:
                target = safe + 1
        target = max(0, min(count - 1, target))
        if target == self.current:
            return False
        if extend:
            selected = set(range(min(self.anchor, target), max(self.anchor, target) + 1))
        else:
            self.anchor = target
            selected = {target}
        self.current = target
        self.selected = selected
        self._changed()
        return True

    def clear(self) -> bool:
        """Clear the local selection; True when there was selection to clear."""
        if not self.selected:
            return False
        self.selected = set()
        self.anchor = self.current
        self._changed()
        return True


@dataclass(frozen=True)
class AttachmentPolicy:
    """Declarative attached continuation policy for a navigation layer.

    ``key_authority="shared"`` joins the anchor's base directional band (focus
    is never stolen on push); ``"own"`` keeps the layer as its own key owner.
    ``enter_from``/``exit_to_anchor`` are directions; unset values derive from
    the visual ``side``. ``enter_policy`` is ``optional`` (``on_enter`` gates
    entry), ``auto`` (geometry/shared band enters) or ``none`` (no key entry).
    """

    anchor: QWidget | None = None
    side: str = "right"
    enter_from: str | None = None
    exit_to_anchor: str | None = None
    key_authority: str = "own"
    enter_policy: str = "optional"
    on_enter: Callable[[], object] | None = None

    def __post_init__(self) -> None:
        side_norm = str(self.side).strip().lower()
        if side_norm not in _SIDE_DIRECTIONS:
            raise ValueError(
                f"Unknown AttachmentPolicy.side {self.side!r}; "
                "expected above, below, left or right"
            )
        enter = self.enter_from
        exit_ = self.exit_to_anchor
        default_enter, default_exit = _SIDE_DIRECTIONS[side_norm]
        enter_norm = str(enter or default_enter).strip().lower()
        exit_norm = str(exit_ or default_exit).strip().lower()
        for name, value in (("enter_from", enter_norm), ("exit_to_anchor", exit_norm)):
            if value not in _OPPOSITE_DIRECTION:
                raise ValueError(
                    f"Unknown AttachmentPolicy.{name} {value!r}; "
                    "expected up, down, left or right"
                )
        if enter is not None and exit_ is None:
            exit_norm = _OPPOSITE_DIRECTION[enter_norm]
        authority = str(self.key_authority).strip().lower()
        if authority == "shared_with_base":
            authority = "shared"
        if authority not in ("shared", "own", "owned"):
            raise ValueError(
                f"Unknown AttachmentPolicy.key_authority {self.key_authority!r}; "
                "expected shared or own"
            )
        if authority == "owned":
            authority = "own"
        policy = str(self.enter_policy).strip().lower()
        if policy not in ("optional", "auto", "none"):
            raise ValueError(
                f"Unknown AttachmentPolicy.enter_policy {self.enter_policy!r}; "
                "expected optional, auto or none"
            )
        if self.on_enter is not None and not callable(self.on_enter):
            raise TypeError("AttachmentPolicy.on_enter must be callable or None")
        object.__setattr__(self, "side", side_norm)
        object.__setattr__(self, "enter_from", enter_norm)
        object.__setattr__(self, "exit_to_anchor", exit_norm)
        object.__setattr__(self, "key_authority", authority)
        object.__setattr__(self, "enter_policy", policy)


def _normalize_idle_keys(idle_keys: Iterable[int]) -> frozenset[int]:
    normalized = frozenset(int(key) for key in idle_keys)
    forbidden = normalized & frozenset(
        {int(Qt.Key.Key_Up), int(Qt.Key.Key_Down)}
    )
    if forbidden:
        raise ValueError(
            "declared keys may not own Up/Down without an explicit "
            "DECLARED_KEYS allow_up_down=True declaration"
        )
    return normalized


def _normalize_declared_keys(
    idle_keys: Iterable[int], *, allow_up_down: bool
) -> frozenset[int]:
    normalized = frozenset(int(key) for key in idle_keys)
    if allow_up_down:
        return normalized
    forbidden = normalized & frozenset(
        {int(Qt.Key.Key_Up), int(Qt.Key.Key_Down)}
    )
    if forbidden:
        raise ValueError(
            "DECLARED_KEYS may not own Up/Down keys without an explicit "
            "allow_up_down=True declaration (document why the widget "
            "implements an explicit Up/Down command)"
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
    selection: SelectionPolicy | None = None
    on_drill_in: Callable[[str], object] | None = None
    sub_targets: tuple[NavigationControl, ...] = ()
    name: str | None = None
    allow_up_down: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.widget, QWidget):
            raise TypeError("NavigationControl.widget must be a QWidget")
        if self.selection is not None and not isinstance(self.selection, SelectionPolicy):
            raise TypeError("NavigationControl.selection must be a SelectionPolicy or None")
        if self.on_drill_in is not None and not callable(self.on_drill_in):
            raise TypeError("NavigationControl.on_drill_in must be callable or None")
        if not isinstance(self.allow_up_down, bool):
            raise TypeError("NavigationControl.allow_up_down must be a bool")
        capabilities = _normalize_capabilities(self.capabilities)
        object.__setattr__(self, "capabilities", capabilities)
        if ControlCapability.DECLARED_KEYS in capabilities:
            keys = _normalize_declared_keys(
                self.idle_keys, allow_up_down=self.allow_up_down
            )
        else:
            keys = _normalize_idle_keys(self.idle_keys)
        object.__setattr__(self, "idle_keys", keys)
        object.__setattr__(self, "sub_targets", tuple(self.sub_targets))


@dataclass(frozen=True)
class NavigationRegion:
    """Layout/data declaration for one region of a layer (no key handling).

    ``owner`` is the region bounds/claim root for canonical declarations
    (``None`` keeps the legacy layer-owner default). ``scope`` is the
    occlusion scope: ``"visible"`` participates normally, a non-empty
    ``"overlay_scoop"``/``"modal"`` region suppresses the surface's visible
    regions for arrows and click-origin. Region ``capabilities`` and callbacks
    are defaults applied to controls that do not declare their own.
    """

    layout: str = "rows"
    rows: (
        Callable[[], Sequence[Any]]
        | Sequence[Any]
    ) = field(default_factory=tuple)
    container: QWidget | None = None
    id: str | None = None
    edges: Mapping[str, str] = field(default_factory=dict)
    owner: QWidget | None = None
    scope: str = "visible"
    capabilities: frozenset[ControlCapability] = field(default_factory=frozenset)
    on_activate: Callable[..., object] | None = None
    on_caret: Callable[..., object] | None = None
    on_escape: Callable[..., object] | None = None

    def __post_init__(self) -> None:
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
        object.__setattr__(self, "layout", layout_norm)
        object.__setattr__(self, "scope", scope_norm)
        object.__setattr__(self, "edges", dict(self.edges))
        object.__setattr__(
            self,
            "capabilities",
            _normalize_capabilities(self.capabilities),
        )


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
    allow_up_down: bool = False,
) -> None:
    """Declare the control capabilities owned by *widget_class* once per class.

    Hosts only choose actions/data; capability declarations belong to the
    toolkit widget that implements the behaviour.  ``idle_keys`` must not name
    Up/Down unless the class declares an explicit ``DECLARED_KEYS`` command
    with ``allow_up_down=True`` (the guard pins the allowlist).
    """
    if not isinstance(widget_class, type):
        raise TypeError("declare_control_capabilities expects a class")
    if not isinstance(allow_up_down, bool):
        raise TypeError("declare_control_capabilities allow_up_down must be a bool")
    existing = _CONTROL_DECLARATIONS.get(widget_class)
    caps = _normalize_capabilities(capabilities)
    if ControlCapability.DECLARED_KEYS in caps:
        keys = _normalize_declared_keys(idle_keys, allow_up_down=allow_up_down)
    else:
        keys = _normalize_idle_keys(idle_keys)
    _CONTROL_DECLARATIONS[widget_class] = _ControlDeclaration(
        capabilities=caps,
        idle_keys=keys,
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


def titlebar_role(widget: object) -> str | None:
    """CSD window-control role of *widget* (``min``/``max``/``close``) or None."""
    if not isinstance(widget, QWidget):
        return None
    raw: object = None
    try:
        raw = widget.property("titlebarRole")
    except Exception:
        raw = None
    if not raw:
        raw = getattr(widget, "titlebar_role", None)
    if not raw:
        raw = getattr(widget, "titlebarRole", None)
    if callable(raw):
        try:
            raw = raw()
        except Exception:
            return None
    if raw is None:
        return None
    role = str(raw).strip().lower()
    return role if role in TITLEBAR_ROLES else None


def ensure_titlebar_focusable(widget: object) -> bool:
    """Make a CSD title-bar role control keyboard-capable by default.

    Window min/max/close controls are navigation leaves even when a host
    constructed them mouse-only (``NoFocus``); the toolkit promotes their
    focus policy instead of asking every dialog to flip it. Returns True when
    the policy changed.
    """
    if not isinstance(widget, QWidget):
        return False
    try:
        if widget.focusPolicy() & Qt.FocusPolicy.TabFocus:
            return False
    except RuntimeError:
        return False
    if titlebar_role(widget) is None:
        return False
    try:
        widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        return True
    except RuntimeError:
        return False


def _region_owner_usable(region: NavigationRegion) -> bool:
    owner = region.owner
    if owner is None:
        return True
    if not _valid_widget(owner):
        return False
    try:
        return not owner.isHidden()
    except RuntimeError:
        return False


def _callable_accepts(callback: Callable[..., object], count: int) -> bool:
    try:
        signature = inspect.signature(callback)
    except (TypeError, ValueError):
        return count == 0
    positional = 0
    for parameter in signature.parameters.values():
        if parameter.kind is inspect.Parameter.VAR_POSITIONAL:
            return True
        if parameter.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ):
            positional += 1
    return positional >= count


def _invoke_region_activate(
    callback: Callable[..., object], control: NavigationControl
) -> None:
    if _callable_accepts(callback, 1):
        callback(control)
    else:
        callback()


def _invoke_region_caret(
    callback: Callable[..., object], key: int, control: NavigationControl
) -> bool:
    if _callable_accepts(callback, 2):
        return bool(callback(key, control))
    if _callable_accepts(callback, 1):
        return bool(callback(key))
    return bool(callback())


def _invoke_region_escape(
    callback: Callable[..., object], control: NavigationControl
) -> object:
    if _callable_accepts(callback, 1):
        return callback(control)
    return callback()


def _invoke_surface_escape(callback: Callable[[], object]) -> object:
    return callback()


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
        surface: object | None = None,
        attachment: AttachmentPolicy | None = None,
    ) -> None:
        if not isinstance(owner, QWidget):
            raise TypeError("NavigationNode owner must be a QWidget")
        if attachment is not None and not isinstance(attachment, AttachmentPolicy):
            raise TypeError("NavigationNode.attachment must be an AttachmentPolicy or None")
        kind_norm = str(kind).strip().lower()
        if kind_norm not in NODE_KINDS:
            raise ValueError(
                f"Unknown navigation layer kind {kind!r}; expected one of {NODE_KINDS!r}"
            )
        converted: list[NavigationRegion] = []
        canonical_regions = False
        for region in regions:
            if isinstance(region, NavigationRegion):
                converted.append(region)
                continue
            convert = getattr(region, "to_navigation_region", None)
            if callable(convert):
                converted.append(convert())
                canonical_regions = True
                continue
            raise TypeError("NavigationNode regions must be NavigationRegion entries")
        self._owner_ref = weakref.ref(owner)
        self.kind = kind_norm
        self.regions = tuple(converted)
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
        self.surface = surface
        self.attachment = attachment
        self.canonical = surface is not None or canonical_regions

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
        if hasattr(node, "real_node_for_widget"):
            real = node.real_node_for_widget(focused)  # type: ignore[attr-defined]
            if isinstance(real, NavigationNode):
                real.active_focus = focused


def _usable_control(control: NavigationControl) -> bool:
    widget = control.widget
    if not _valid_widget(widget):
        return False
    ensure_titlebar_focusable(widget)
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


def _global_clipped_rect(widget: QWidget) -> QRect | None:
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
                rect = _global_clipped_rect(widget)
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


def _window_viewport_rect(viewport: QWidget, window: QWidget) -> QRect | None:
    """Visible viewport boundary clipped to *window* (ignores child coverage)."""
    if not _valid_widget(viewport) or not _valid_widget(window):
        return None
    try:
        if viewport.width() <= 0 or viewport.height() <= 0:
            return None
        top_left = viewport.mapTo(window, QPoint(0, 0))
        rect = QRect(top_left, viewport.size()).intersected(
            QRect(0, 0, window.width(), window.height())
        )
        if rect.isEmpty():
            return None
        current: QWidget | None = viewport.parentWidget()
        while current is not None and _valid_widget(current):
            try:
                origin = current.mapTo(window, QPoint(0, 0))
                rect = rect.intersected(QRect(origin, current.size()))
            except Exception:
                return None
            if rect.isEmpty():
                return None
            if current is window:
                break
            current = current.parentWidget()
        return rect if not rect.isEmpty() else None
    except Exception:
        return None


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


def _scroll_scope_viewport(
    widget: QWidget,
    window: QWidget,
    scroll_containers: Iterable[QWidget] = (),
) -> QWidget | None:
    """Nearest enclosing scroll viewport widget, or None outside scroll areas.

    Explicitly declared ``scroll_containers`` are scopes too: their ``viewport()``
    is used when available, otherwise the container itself is the scope.
    """
    if not _valid_widget(widget):
        return None
    declared = tuple(container for container in scroll_containers if _valid_widget(container))
    try:
        current = widget.parentWidget()
        while current is not None and _valid_widget(current):
            if any(current is container for container in declared):
                try:
                    viewport_fn = getattr(current, "viewport", None)
                    viewport = viewport_fn() if callable(viewport_fn) else None
                except Exception:
                    viewport = None
                if viewport is not None and _valid_widget(viewport):
                    return viewport
                return current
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


def _qrect_tuple(rect: QRect) -> tuple[float, float, float, float]:
    return (
        float(rect.x()),
        float(rect.y()),
        float(rect.width()),
        float(rect.height()),
    )


def _target_rect_edges(
    rect: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    x, y, width, height = rect
    return x, y, x + width, y + height


def _target_layout_rect(target: NavTarget) -> tuple[float, float, float, float]:
    if target.layout_rect is not None:
        return target.layout_rect
    return target.rect


def build_nav_snapshot(
    node: NavigationNode,
    window: QWidget | None,
    *,
    source_rect: tuple[float, float, float, float] | None = None,
    active_sub_target: object | None = None,
) -> NavSnapshot:
    """Publish one window-local ``NavSnapshot`` for *node* and *window*.

    Every declared usable control contributes one target: normal controls use
    their clipped visible rectangle; scroll-scope controls carry both the
    clipped visible rectangle and the unclipped layout rectangle and are
    reached through their scope query or through :func:`scope_entry`. Each
    scroll scope contributes only its visible viewport boundary in
    ``snapshot.scopes`` so offscreen content never spills over outer controls.
    """
    if not _valid_widget(window):
        return NavSnapshot(
            window=None,
            window_rect=(0.0, 0.0, 0.0, 0.0),
            active_sub_target=active_sub_target,
            source_rect=source_rect,
        )
    assert isinstance(window, QWidget)
    window_rect = (0.0, 0.0, float(window.width()), float(window.height()))
    targets: list[NavTarget] = []
    scope_viewports: dict[int, QWidget] = {}
    scope_region: dict[int, str | None] = {}
    scope_order: dict[int, int] = {}
    scroll_containers = _surface_scroll_containers(node)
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
                layout_q = _window_layout_rect(widget, window)
                if layout_q is None:
                    continue
                layout_rect = _qrect_tuple(layout_q)
                visible_q = _window_visible_rect(widget, window)
                visible_rect = None if visible_q is None else _qrect_tuple(visible_q)
                viewport = _scroll_scope_viewport(
                    widget, window, scroll_containers
                )
                scope = None if viewport is None else id(viewport)
                if scope is None:
                    if visible_rect is None:
                        continue
                    effective = visible_rect
                else:
                    effective = visible_rect if visible_rect is not None else layout_rect
                order = len(targets)
                target = NavTarget(
                    rect=effective,
                    widget=widget,
                    key=f"{region_id or ''}:{row_idx}:{order}",
                    region_id=region_id,
                    row_idx=row_idx,
                    scroll_scope=scope,
                    capabilities=_effective_capabilities(control),
                    sub_targets=tuple(control.sub_targets),
                    order=order,
                    label=_control_label(control),
                    control=control,
                    metadata={
                        "region_id": region_id,
                        "row_idx": row_idx,
                        "widget": widget,
                        "control": control,
                    },
                    layout_rect=layout_rect,
                    visible_rect=visible_rect,
                )
                targets.append(target)
                if scope is not None and viewport is not None:
                    if scope not in scope_viewports:
                        scope_viewports[scope] = viewport
                        scope_region[scope] = region_id
                        scope_order[scope] = order
    scopes: dict[int, NavScope] = {}
    for scope, viewport in scope_viewports.items():
        visible_q = _window_viewport_rect(viewport, window)
        if visible_q is None:
            continue
        scopes[scope] = NavScope(
            scope_id=scope,
            rect=_qrect_tuple(visible_q),
            region_id=scope_region.get(scope),
            order=scope_order.get(scope, 0),
            viewport=viewport,
        )
    return NavSnapshot(
        window=window,
        window_rect=window_rect,
        targets=tuple(targets),
        edges={},
        active_sub_target=active_sub_target,
        source_rect=source_rect,
        scopes=scopes,
    )


def _snapshot_for_control(
    snapshot: NavSnapshot, control: NavigationControl
) -> tuple[NavTarget | None, tuple[float, float, float, float] | None]:
    target = snapshot.target_for(control.widget)
    if target is None:
        return None, None
    return target, _target_layout_rect(target)


def _row_snapshot(
    snapshot: NavSnapshot, targets: Sequence[NavTarget]
) -> NavSnapshot:
    """Filtered snapshot for a declared-row policy (strict band still applies)."""
    normalized = []
    for target in targets:
        rect = _target_layout_rect(target)
        normalized.append(
            replace(
                target,
                rect=rect,
                layout_rect=rect,
                visible_rect=None,
                scroll_scope=None,
            )
        )
    return NavSnapshot(
        window=snapshot.window,
        window_rect=snapshot.window_rect,
        targets=tuple(normalized),
        active_sub_target=snapshot.active_sub_target,
        edges=snapshot.edges,
        source_rect=snapshot.source_rect,
        scopes={},
    )


def _row_targets(
    snapshot: NavSnapshot,
    row: Sequence[NavigationControl],
    resolved: _ResolvedRegion,
    *,
    exclude_widget: object | None = None,
) -> list[NavTarget]:
    targets: list[NavTarget] = []
    for candidate in row:
        if id(candidate) in resolved.painted_sub_ids:
            continue
        if not _usable_control(candidate):
            continue
        if exclude_widget is not None and candidate.widget is exclude_widget:
            continue
        target = snapshot.target_for(candidate.widget)
        if target is not None:
            targets.append(target)
    return targets


def _region_view(
    snapshot: NavSnapshot, resolved: _ResolvedRegion
) -> NavSnapshot:
    allowed = {
        id(control.widget)
        for row in resolved.rows
        for control in row
        if id(control) not in resolved.painted_sub_ids
    }
    targets = tuple(
        target for target in snapshot.targets if id(target.widget) in allowed
    )
    scope_ids = {
        target.scroll_scope
        for target in targets
        if target.scroll_scope is not None
    }
    scopes = {
        scope_id: scope
        for scope_id, scope in snapshot.scopes.items()
        if scope_id in scope_ids
    }
    return NavSnapshot(
        window=snapshot.window,
        window_rect=snapshot.window_rect,
        targets=targets,
        active_sub_target=snapshot.active_sub_target,
        edges=snapshot.edges,
        source_rect=snapshot.source_rect,
        scopes=scopes,
    )


def _endpoint_target(
    snapshot: NavSnapshot,
    resolved: _ResolvedRegion,
    located: tuple[int, int, int, NavigationControl],
    key: int,
    source_rect: tuple[float, float, float, float] | None,
    source_target: NavTarget | None,
    *,
    explain: dict[str, Any] | None = None,
) -> NavTarget | None:
    """Home/End endpoint policy routed through the one strict-band primitive."""
    rows = resolved.rows
    if not rows or source_rect is None:
        return None
    current_row = located[1]
    target_row_idx = 0 if key == int(Qt.Key.Key_Home) else len(rows) - 1
    if target_row_idx == current_row or target_row_idx < 0 or target_row_idx >= len(rows):
        return None
    direction = "up" if target_row_idx < current_row else "down"
    targets = _row_targets(snapshot, rows[target_row_idx], resolved)
    if not targets:
        return None
    row_snapshot = _row_snapshot(snapshot, targets)
    return select_target(
        row_snapshot,
        source_rect,
        direction,
        exclude=(source_target,) if source_target is not None else None,
        explain=explain,
    )


def _wrap_policy_target(
    snapshot: NavSnapshot,
    resolved: _ResolvedRegion,
    located: tuple[int, int, int, NavigationControl] | None,
    control: NavigationControl,
    direction: str,
    source_rect: tuple[float, float, float, float] | None,
    *,
    explain: dict[str, Any] | None = None,
) -> NavTarget | None:
    """Explicit wrap policy: cyclic declared row/column, ranked by select_target."""
    if located is None or source_rect is None:
        return None
    rows = resolved.rows
    if not rows:
        return None
    row_idx = located[1]
    if direction in ("up", "down"):
        if len(rows) <= 1:
            return None
        step = 1 if direction == "down" else -1
        target_row_idx = (row_idx + step) % len(rows)
        targets = _row_targets(
            snapshot,
            rows[target_row_idx],
            resolved,
            exclude_widget=control.widget,
        )
        if not targets:
            return None
        row_snapshot = _row_snapshot(snapshot, targets)
        top = min(target.rect[1] for target in row_snapshot.targets)
        bottom = max(target.rect[1] + target.rect[3] for target in row_snapshot.targets)
        sx, sy, sw, sh = source_rect
        if direction == "down":
            synthetic = (sx, top - sh - 1.0, sw, sh)
        else:
            synthetic = (sx, bottom + 1.0, sw, sh)
        selected = select_target(
            row_snapshot, synthetic, direction, explain=explain
        )
        if selected is None:
            tolerance = max(
                1.0,
                float(
                    snapshot.window_rect[2]
                    + snapshot.window_rect[3]
                    + abs(sw)
                    + abs(sh)
                    + 1.0
                ),
            )
            selected = select_target(
                row_snapshot,
                synthetic,
                direction,
                band_tolerance=tolerance,
                explain=explain,
            )
        return selected
    if row_idx < 0 or row_idx >= len(rows):
        return None
    targets = _row_targets(
        snapshot,
        rows[row_idx],
        resolved,
        exclude_widget=control.widget,
    )
    if not targets:
        return None
    row_snapshot = _row_snapshot(snapshot, targets)
    left = min(target.rect[0] for target in row_snapshot.targets)
    right = max(target.rect[0] + target.rect[2] for target in row_snapshot.targets)
    sx, sy, sw, sh = source_rect
    if direction == "right":
        synthetic = (left - sw - 1.0, sy, sw, sh)
    else:
        synthetic = (right + 1.0, sy, sw, sh)
    selected = select_target(
        row_snapshot, synthetic, direction, explain=explain
    )
    if selected is None:
        tolerance = max(
            1.0,
            float(
                snapshot.window_rect[2]
                + snapshot.window_rect[3]
                + abs(sw)
                + abs(sh)
                + 1.0
            ),
        )
        selected = select_target(
            row_snapshot,
            synthetic,
            direction,
            band_tolerance=tolerance,
            explain=explain,
        )
    return selected


def _containment_exit_control(
    snapshot: NavSnapshot,
    resolved: _ResolvedRegion,
    control: NavigationControl,
    direction: str,
) -> NavigationControl | None:
    """Nested-control exit: a containing parent extends past the source side."""
    source_target = snapshot.target_for(control.widget)
    if source_target is None:
        return None
    sx, sy, sw, sh = _target_layout_rect(source_target)
    s_left, s_top, s_right, s_bottom = sx, sy, sx + sw, sy + sh
    for row in resolved.rows:
        for candidate in row:
            if candidate is control or id(candidate) in resolved.painted_sub_ids:
                continue
            target = snapshot.target_for(candidate.widget)
            if target is None:
                continue
            cx, cy, cw, ch = _target_layout_rect(target)
            c_left, c_top, c_right, c_bottom = cx, cy, cx + cw, cy + ch
            if not (
                c_left <= s_left
                and c_top <= s_top
                and c_right >= s_right
                and c_bottom >= s_bottom
            ):
                continue
            if c_left == s_left and c_top == s_top and c_right == s_right and c_bottom == s_bottom:
                continue
            if direction == "left" and c_left < s_left:
                return candidate
            if direction == "right" and c_right > s_right:
                return candidate
            if direction == "up" and c_top < s_top:
                return candidate
            if direction == "down" and c_bottom > s_bottom:
                return candidate
    return None


def _control_for_widget(
    resolved: _ResolvedRegion, widget: object | None
) -> NavigationControl | None:
    if widget is None:
        return None
    for row in resolved.rows:
        for candidate in row:
            if candidate.widget is widget:
                return candidate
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


def _node_is_canonical(node: NavigationNode) -> bool:
    return bool(getattr(node, "canonical", False)) or getattr(node, "surface", None) is not None


def _surface_scroll_containers(node: NavigationNode) -> tuple[QWidget, ...]:
    surface = getattr(node, "surface", None)
    if surface is None:
        return ()
    raw = getattr(surface, "scroll_containers", ()) or ()
    containers: list[QWidget] = []
    for widget in raw:
        if isinstance(widget, QWidget) and _valid_widget(widget):
            containers.append(widget)
    return tuple(containers)


def _is_canonical_scroll_container(
    widget: QWidget, scroll_containers: Iterable[QWidget]
) -> bool:
    return any(widget is container for container in scroll_containers)


def _apply_region_defaults(
    region: NavigationRegion, control: NavigationControl
) -> NavigationControl:
    """Apply region capabilities/callback defaults to *control*."""
    caps = set(control.capabilities) | set(region.capabilities)
    if region.on_activate is not None:
        caps.add(ControlCapability.ACTIVATION)
    on_activate = control.on_activate
    if on_activate is None and region.on_activate is not None:
        region_activate = region.on_activate

        def on_activate(ctrl: NavigationControl = control) -> None:
            _invoke_region_activate(region_activate, ctrl)
    on_caret = control.on_caret
    if on_caret is None and region.on_caret is not None:
        region_caret = region.on_caret

        def on_caret(key: int, ctrl: NavigationControl = control) -> bool:
            return _invoke_region_caret(region_caret, key, ctrl)
    if (
        frozenset(caps) == control.capabilities
        and on_activate is control.on_activate
        and on_caret is control.on_caret
    ):
        return control
    return replace(
        control,
        capabilities=frozenset(caps),
        on_activate=on_activate,
        on_caret=on_caret,
    )


def _control_row_members(
    control: NavigationControl,
    region: NavigationRegion | None = None,
) -> list[NavigationControl]:
    members = [control]
    for sub in control.sub_targets:
        if (
            isinstance(sub, NavigationControl)
            and _usable_control(sub)
            and sub.widget is not None
        ):
            members.append(
                _apply_region_defaults(region, sub) if region is not None else sub
            )
    return members


def _auto_rows_for_container(
    container: QWidget,
    *,
    canonical: bool = False,
    scroll_containers: Iterable[QWidget] = (),
) -> list[list[NavigationControl]]:
    if not _valid_widget(container):
        return []
    excluded = tuple(scroll_containers)
    try:
        raw_candidates = [
            widget
            for widget in container.findChildren(QWidget)
            if widget is not container
            and not _is_canonical_scroll_container(widget, excluded)
        ]
        for widget in raw_candidates:
            ensure_titlebar_focusable(widget)
        candidates = [
            widget
            for widget in raw_candidates
            if accepts_navigation_focus(widget)
            and widget.isVisible()
            and widget.isEnabled()
        ]
        if canonical:
            candidates = [
                widget
                for widget in candidates
                if not any(
                    other is not widget and widget.isAncestorOf(other)
                    for other in candidates
                )
            ]
        if not candidates:
            ensure_titlebar_focusable(container)
        if (
            not candidates
            and not _is_canonical_scroll_container(container, excluded)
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
    canonical = _node_is_canonical(node)
    scroll_containers = _surface_scroll_containers(node)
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
            if canonical and _is_canonical_scroll_container(
                control.widget, scroll_containers
            ):
                continue
            control = _with_declared_sub_targets(control)
            control = _apply_region_defaults(region, control)
            if not _usable_control(control):
                continue
            controls.append(control)
            for sub in control.sub_targets:
                if not isinstance(sub, NavigationControl):
                    continue
                if canonical and _is_canonical_scroll_container(
                    sub.widget, scroll_containers
                ):
                    continue
                sub = _apply_region_defaults(region, sub)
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
    auto_rows = _auto_rows_for_container(
        container,
        canonical=canonical,
        scroll_containers=scroll_containers,
    )
    if canonical:
        auto_rows = [
            [_apply_region_defaults(region, control) for control in row]
            for row in auto_rows
        ]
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


def _resolve_node_regions(
    node: NavigationNode, *, include_occluded: bool = False
) -> list[_ResolvedRegion]:
    resolved: list[_ResolvedRegion] = []
    for region in node.regions:
        if not _region_owner_usable(region):
            continue
        rows, parents, painted = _resolve_region_rows(node, region)
        resolved.append(
            _ResolvedRegion(
                region=region,
                rows=rows,
                sub_parents=parents,
                painted_sub_ids=painted,
            )
        )
    canonical = _node_is_canonical(node)
    if canonical and not include_occluded:
        scoops = [
            item
            for item in resolved
            if item.region.scope != "visible" and item.rows
        ]
        if scoops:
            return scoops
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
    node: NavigationNode,
    widget: QWidget | None,
    reason: Qt.FocusReason,
    *,
    manager: object | None = None,
) -> bool:
    if widget is None or not _usable_focus_target(widget):
        return False
    try:
        if manager is not None:
            _trace_expect_focus(manager, widget)
        widget.setFocus(reason)
        _ensure_visible(widget)
    except RuntimeError:
        return False
    node.active_focus = widget
    if hasattr(node, "real_node_for_widget"):
        real = node.real_node_for_widget(widget)  # type: ignore[attr-defined]
        if isinstance(real, NavigationNode) and real is not node:
            real.active_focus = widget
    return True


def focus_node_first(
    node: NavigationNode,
    *,
    reason: Qt.FocusReason,
    manager: object | None = None,
) -> bool:
    """Move focus to the node's first visible enabled control."""
    if not node.is_alive():
        return False
    for resolved in _resolve_node_regions(node):
        for row in resolved.rows:
            for control in row:
                if id(control) in resolved.painted_sub_ids:
                    continue
                if _set_node_focus(node, control.widget, reason, manager=manager):
                    return True
    return False


def _focus_node_last(
    node: NavigationNode,
    *,
    reason: Qt.FocusReason,
    manager: object | None = None,
) -> bool:
    if not node.is_alive():
        return False
    for resolved in reversed(_resolve_node_regions(node)):
        for row in reversed(resolved.rows):
            for control in reversed(row):
                if id(control) in resolved.painted_sub_ids:
                    continue
                if _set_node_focus(node, control.widget, reason, manager=manager):
                    return True
    return False


def focus_node_last(
    node: NavigationNode,
    *,
    reason: Qt.FocusReason,
    manager: object | None = None,
) -> bool:
    """Move focus to the node's last visible enabled control."""
    return _focus_node_last(node, reason=reason, manager=manager)


def restore_focus_after_node_removed(
    manager: NavigationManager, removed: NavigationNode
) -> bool:
    reason = manager.current_focus_reason()
    opener = removed.opener
    if removed.attachment is not None and removed.attachment.anchor is not None:
        if _usable_focus_target(removed.attachment.anchor):
            opener = removed.attachment.anchor
    if _usable_focus_target(opener):
        assert isinstance(opener, QWidget)
        if manager.set_navigation_focus(opener, reason=reason):
            return True
    stack = manager._navigation_layers
    if stack:
        previous = stack[-1]
        active = previous.active_focus
        if (
            _usable_focus_target(active)
            and isinstance(active, QWidget)
            and widget_inside_node(previous, active)
        ):
            if manager.set_navigation_focus(active, reason=reason):
                return True
        if focus_node_first(previous, reason=reason, manager=manager):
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
        previous_cause = getattr(manager, "_active_focus_cause_override", None)
        setter = getattr(manager, "_trace_push_focus_cause", None)
        if callable(setter):
            setter("guard-redirect")
        else:
            manager._active_focus_cause_override = "guard-redirect"  # type: ignore[attr-defined]
        try:
            if (
                _usable_focus_target(active)
                and isinstance(active, QWidget)
                and widget_inside_node(layer, active)
            ):
                if manager.set_navigation_focus(active, reason=reason):
                    return
            if not focus_node_first(layer, reason=reason, manager=manager):
                _focus_node_last(layer, reason=reason, manager=manager)
        finally:
            popper = getattr(manager, "_trace_pop_focus_cause", None)
            if callable(popper):
                popper(previous_cause)
            else:
                manager._active_focus_cause_override = previous_cause  # type: ignore[attr-defined]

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
    if top.attachment is not None:
        return None
    return top


def _effective_capabilities(control: NavigationControl) -> frozenset[ControlCapability]:
    declaration = _control_declaration_for(control.widget)
    return frozenset(set(control.capabilities) | set(declaration.capabilities))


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
    _call_control_widget(control, "activate", "click", "trigger")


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
    for name in (
        "navigation_caret_command",
        "navigation_selection_command",
        "caret_command",
    ):
        method = getattr(widget, name, None)
        if callable(method):
            try:
                return bool(method(key))
            except Exception:
                logger.exception("navigation caret hook %s raised", name)
                return False
    return False


def _selection_policy_for(control: NavigationControl) -> SelectionPolicy | None:
    if control.selection is not None:
        return control.selection
    provider = getattr(control.widget, "navigation_selection_policy", None)
    if not callable(provider):
        return None
    try:
        policy = provider()
    except Exception:
        logger.exception("navigation_selection_policy raised")
        return None
    return policy if isinstance(policy, SelectionPolicy) else None


def _local_escape_command(control: NavigationControl) -> bool:
    provider = getattr(control.widget, "navigation_escape", None)
    if not callable(provider):
        return False
    try:
        return bool(provider())
    except Exception:
        logger.exception("navigation_escape raised")
        return False


def _drill_in_command(
    manager: NavigationManager, control: NavigationControl, key: int
) -> bool:
    direction = _ARROW_DIRECTIONS.get(int(key))
    if direction is None:
        return False
    if control.on_drill_in is not None:
        try:
            return bool(control.on_drill_in(direction))
        except Exception:
            logger.exception("NavigationControl.on_drill_in raised")
            return False
    widget = control.widget
    for name in ("navigation_drill_in", "handle_drill_in"):
        method = getattr(widget, name, None)
        if callable(method):
            try:
                return bool(method(direction))
            except Exception:
                logger.exception("navigation drill-in hook %s raised", name)
                return False
    attached = _attached_layer_for(
        manager, anchor_widget=control.widget, direction=direction
    )
    if attached is not None:
        return _enter_attached_layer(
            manager,
            attached,
            anchor_widget=control.widget,
            direction=direction,
            reason=manager.current_focus_reason(),
        )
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


def _apply_region_policy(
    manager: NavigationManager,
    node: NavigationNode,
    index: _ControlIndex,
    region: NavigationRegion | None,
    direction: str,
    *,
    reason: Qt.FocusReason,
    control: NavigationControl | None,
    snapshot: NavSnapshot,
    resolved: _ResolvedRegion,
    located: tuple[int, int, int, NavigationControl] | None,
    source_target: NavTarget | None,
    source_rect: tuple[float, float, float, float] | None,
) -> bool:
    policy = _edge_policy(node, region, direction)
    real_node = _real_node_for(node, control)
    _trace_step(manager, "policy", policy, direction=direction)
    if policy == "yield":
        _trace_step(
            manager, "route", "policy", policy="yield", direction=direction
        )
        _trace_miss(manager, "yield")
        return False
    if policy == "restore_opener":
        manager._clear_active_sub_targets()
        restored = _restore_opener_without_pop(manager, real_node, reason)
        _trace_step(
            manager,
            "route",
            "opener",
            policy="restore_opener",
            direction=direction,
            target=widget_ref(QApplication.focusWidget()) if restored else None,
        )
        return restored
    if policy == "enter":
        anchor_widget = control.widget if control is not None else real_node.owner
        attached = _attached_layer_for(
            manager, anchor_widget=anchor_widget, direction=direction
        )
        if attached is None:
            _trace_step(
                manager,
                "route",
                "attached",
                policy="enter",
                direction=direction,
                target=None,
            )
            _trace_miss(manager, "no attached layer to enter")
            return True
        entered = _enter_attached_layer(
            manager,
            attached,
            anchor_widget=anchor_widget,
            direction=direction,
            reason=reason,
        )
        _trace_step(
            manager,
            "route",
            "attached",
            policy="enter",
            direction=direction,
            target=widget_ref(QApplication.focusWidget()) if entered else None,
        )
        if not entered:
            _trace_miss(manager, "attached layer entry refused")
        return entered
    if policy in ("opener", "pop"):
        manager._clear_active_sub_targets()
        popped = bool(manager.pop_layer(real_node))
        _trace_step(
            manager,
            "route",
            "opener",
            policy=policy,
            direction=direction,
            target=widget_ref(QApplication.focusWidget()) if popped else None,
        )
        if not popped:
            _trace_miss(manager, f"policy={policy} did not pop")
        return popped
    if policy == "consume":
        _trace_step(
            manager, "route", "policy", policy="consume", direction=direction
        )
        selection = _active_key_selection(manager)
        explicit_consume = (
            region is not None and region.edges.get(direction) == "consume"
        )
        if (
            not explicit_consume
            and isinstance(selection, dict)
            and selection.get("reason")
        ):
            _trace_miss(
                manager, _selection_miss_text(selection.get("reason"))
            )
        else:
            _trace_miss(manager, "edge=consume")
        return True
    if policy == "wrap":
        if control is None:
            _trace_step(
                manager, "route", "wrap", policy="wrap", direction=direction,
                target=None,
            )
            _trace_miss(manager, "wrap without control")
            return True
        wrap_explain: dict[str, Any] = {}
        target = _wrap_policy_target(
            snapshot,
            resolved,
            located,
            control,
            direction,
            source_rect,
            explain=wrap_explain,
        )
        _trace_selection(manager, wrap_explain)
        if target is None:
            _trace_step(
                manager, "route", "wrap", policy="wrap", direction=direction,
                target=None, selection=wrap_explain,
            )
            reason_text = str(wrap_explain.get("reason") or "no wrap target")
            _trace_miss(manager, _selection_miss_text(reason_text))
            return True
        target_control = _control_for_widget(resolved, target.widget)
        if target_control is None:
            _trace_step(
                manager, "route", "wrap", policy="wrap", direction=direction,
                target=widget_ref(target.widget), selection=wrap_explain,
            )
            _trace_miss(manager, "wrap target is not a control")
            return True
        target_control = _normalize_index_control(index, target_control)
        if target_control is None:
            _trace_step(
                manager, "route", "wrap", policy="wrap", direction=direction,
                target=widget_ref(target.widget), selection=wrap_explain,
            )
            _trace_miss(manager, "wrap target is not in the control index")
            return True
        _trace_step(
            manager,
            "route",
            "wrap",
            policy="wrap",
            direction=direction,
            target=widget_ref(target_control.widget),
            selection=wrap_explain,
        )
        if control is not None:
            return _focus_transition(
                manager, node, index, control, target_control, reason
            )
        return _set_node_focus(
            node, target_control.widget, reason, manager=manager
        )
    target_resolved = next(
        (
            candidate
            for candidate in index.regions
            if candidate.region.id == policy
        ),
        None,
    )
    if target_resolved is None:
        _trace_step(
            manager,
            "route",
            "policy",
            policy=policy,
            direction=direction,
            target=None,
        )
        _trace_miss(manager, f"target region {policy!r} not declared")
        return True
    selected: NavTarget | None = None
    region_explain: dict[str, Any] = {}
    if direction in ("left", "right"):
        selected = scope_entry(snapshot, policy, direction, explain=region_explain)
        _trace_selection(manager, region_explain)
    else:
        source_for: object | None = source_target if source_target is not None else source_rect
        if source_for is not None:
            selected = select_target(
                snapshot,
                source_for,
                direction,
                exclude=(source_target,) if source_target is not None else None,
                region_id=policy,
                explain=region_explain,
            )
            _trace_selection(manager, region_explain)
        if selected is None:
            region_explain = {}
            selected = scope_entry(snapshot, policy, direction, explain=region_explain)
            _trace_selection(manager, region_explain)
    if selected is not None and selected.is_scope_boundary:
        region_explain = {}
        selected = scope_entry(
            snapshot,
            selected.scroll_scope or 0,
            direction,
            explain=region_explain,
        )
        _trace_selection(manager, region_explain)
    if selected is None:
        _trace_step(
            manager,
            "route",
            "explicit-edge",
            policy=policy,
            direction=direction,
            explicit_edge=policy,
            target=None,
            selection=region_explain,
        )
        reason_text = str(region_explain.get("reason") or "no region target")
        _trace_miss(manager, _selection_miss_text(reason_text))
        return True
    target_control = _control_for_widget(target_resolved, selected.widget)
    if target_control is None and isinstance(
        selected.control, NavigationControl
    ):
        target_control = selected.control
    if target_control is None:
        _trace_step(
            manager,
            "route",
            "explicit-edge",
            policy=policy,
            direction=direction,
            explicit_edge=policy,
            target=widget_ref(selected.widget),
            selection=region_explain,
        )
        _trace_miss(manager, "region target has no matching control")
        return True
    target_control = _normalize_index_control(index, target_control)
    if target_control is None:
        _trace_step(
            manager,
            "route",
            "explicit-edge",
            policy=policy,
            direction=direction,
            explicit_edge=policy,
            target=widget_ref(selected.widget),
            selection=region_explain,
        )
        _trace_miss(manager, "region target control is not in the control index")
        return True
    _trace_step(
        manager,
        "route",
        "explicit-edge",
        policy=policy,
        direction=direction,
        explicit_edge=policy,
        target=widget_ref(target_control.widget),
        selection=region_explain,
    )
    if control is not None:
        return _focus_transition(
            manager, node, index, control, target_control, reason
        )
    return _set_node_focus(
        node, target_control.widget, reason, manager=manager
    )


def _cycle_node_tab(
    node: NavigationNode,
    *,
    backward: bool,
    reason: Qt.FocusReason,
    manager: object | None = None,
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
            return _focus_node_last(
                node, reason=reason, manager=manager
            ) or focus_node_first(node, reason=reason, manager=manager)
        return focus_node_first(node, reason=reason, manager=manager)
    focused = QApplication.focusWidget()
    if focused in ring:
        step = -1 if backward else 1
        target = ring[(ring.index(focused) + step) % len(ring)]
    else:
        target = ring[-1] if backward else ring[0]
    return _set_node_focus(node, target, reason, manager=manager)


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
    _set_node_focus(node, control.widget, reason, manager=manager)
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
    _trace_expect_focus(manager, target.widget)
    if index.is_painted_sub(target):
        return _activate_painted_sub(manager, node, target, reason)
    setter = getattr(manager, "_deactivate_sub_target", None)
    if callable(setter):
        setter(id(target.widget))
    return _set_node_focus(node, target.widget, reason, manager=manager)


def _real_node_for(
    node: NavigationNode, control: NavigationControl | None
) -> NavigationNode:
    if hasattr(node, "real_node_for_widget"):
        widget = control.widget if control is not None else None
        real = node.real_node_for_widget(widget)  # type: ignore[attr-defined]
        if isinstance(real, NavigationNode):
            return real
    return node


def _restore_opener_without_pop(
    manager: NavigationManager,
    node: NavigationNode,
    reason: Qt.FocusReason,
) -> bool:
    opener = node.opener
    attachment = getattr(node, "attachment", None)
    if attachment is not None and isinstance(attachment.anchor, QWidget):
        if _usable_focus_target(attachment.anchor):
            opener = attachment.anchor
    if not _usable_focus_target(opener):
        return False
    assert isinstance(opener, QWidget)
    previous = getattr(manager, "_focus_guard_return_target", None)
    manager._focus_guard_return_target = opener
    try:
        _trace_expect_focus(manager, opener)
        return manager.set_navigation_focus(opener, reason=reason)
    finally:
        manager._focus_guard_return_target = previous


def _attached_layer_for(
    manager: NavigationManager,
    *,
    anchor_widget: QWidget | None = None,
    direction: str | None = None,
) -> NavigationNode | None:
    for node in reversed(manager._navigation_layers):
        attachment = getattr(node, "attachment", None)
        if attachment is None or not node.is_alive():
            continue
        if direction is not None and attachment.enter_from != direction:
            continue
        if anchor_widget is not None:
            matched = attachment.anchor is anchor_widget or node.opener is anchor_widget
            if not matched:
                continue
        return node
    return None


def _enter_attached_layer(
    manager: NavigationManager,
    attached: NavigationNode,
    *,
    anchor_widget: QWidget | None,
    direction: str,
    reason: Qt.FocusReason,
) -> bool:
    attachment = getattr(attached, "attachment", None)
    if attachment is None or not attached.is_alive():
        return False
    if attachment.enter_policy == "none":
        return False
    if attachment.enter_policy == "optional" and callable(attachment.on_enter):
        try:
            allowed = bool(attachment.on_enter())
        except Exception:
            logger.exception("AttachmentPolicy.on_enter raised")
            return False
        if not allowed:
            return False
    elif attachment.enter_policy == "auto" and callable(attachment.on_enter):
        try:
            attachment.on_enter()
        except Exception:
            logger.exception("AttachmentPolicy.on_enter raised")
    window = _window_for_navigation(attached, anchor_widget, None)
    if window is not None and _valid_widget(anchor_widget):
        assert isinstance(anchor_widget, QWidget)
        source_q = _window_layout_rect(anchor_widget, window)
        if source_q is not None:
            source_rect = _qrect_tuple(source_q)
            snapshot = build_nav_snapshot(
                attached, window, source_rect=source_rect
            )
            target = select_target(snapshot, source_rect, direction)
            if (
                target is not None
                and isinstance(target.widget, QWidget)
                and _usable_focus_target(target.widget)
            ):
                return _set_node_focus(
                    attached, target.widget, reason, manager=manager
                )
    for resolved in _resolve_node_regions(attached):
        for row in resolved.rows:
            for control in row:
                if id(control) in resolved.painted_sub_ids:
                    continue
                if _set_node_focus(
                    attached, control.widget, reason, manager=manager
                ):
                    return True
    return False


class _CompositeNode:
    """Read-only view merging an attached shared layer into its base band."""

    def __init__(self, members: Sequence[NavigationNode]) -> None:
        self._members = tuple(members)
        base = self._members[0]
        latest = self._members[-1]
        self.owner = base.owner
        self.kind = BASE_LAYER_KIND
        self.regions = tuple(
            region for member in self._members for region in member.regions
        )
        self.surface = getattr(base, "surface", None)
        self.opener = base.opener
        self.on_close = None
        self.alive_check = None
        self.parent = base.parent
        self.name = "attached-composite"
        self.layer_id = f"composite:{base.layer_id}:{latest.layer_id}"
        self.active_focus = base.active_focus
        self.attachment = None
        self.canonical = True

    @property
    def members(self) -> tuple[NavigationNode, ...]:
        return self._members

    def is_alive(self) -> bool:
        return any(member.is_alive() for member in self._members)

    def real_node_for_widget(self, widget: QWidget | None) -> NavigationNode:
        if widget is not None and _valid_widget(widget):
            for member in reversed(self._members):
                try:
                    if widget_inside_node(member, widget):
                        return member
                except Exception:
                    continue
        return self._members[0]


def _find_index_control_by_widget(
    index: _ControlIndex, widget: QWidget | None
) -> NavigationControl | None:
    if widget is None:
        return None
    for resolved in index.regions:
        for row in resolved.rows:
            for candidate in row:
                if id(candidate) in resolved.painted_sub_ids:
                    continue
                if candidate.widget is widget:
                    return candidate
    return None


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
) -> bool:
    region_idx, row_idx, col_idx, control = located
    resolved = index.regions[region_idx]
    region = resolved.region
    rows = resolved.rows
    if not rows:
        _trace_step(manager, "route", "policy", policy="empty-region")
        _trace_miss(manager, "region has no rows")
        return True
    row = rows[row_idx]
    target_window = window or _window_for_navigation(
        node,
        control.widget if _valid_widget(control.widget) else None,
        None,
    )
    active_name: object | None = None
    active_map = getattr(manager, "_active_sub_targets", None)
    if isinstance(active_map, dict):
        active_entry = active_map.get(id(control.widget))
        if active_entry is not None:
            active_name = (
                active_entry[0] if isinstance(active_entry, tuple) else active_entry
            )
    snapshot = build_nav_snapshot(
        node, target_window, active_sub_target=active_name
    )
    source_target, source_rect = _snapshot_for_control(snapshot, control)
    if source_rect is not None:
        snapshot = replace(
            snapshot, source_rect=source_rect, edges=dict(region.edges)
        )
    else:
        snapshot = replace(snapshot, edges=dict(region.edges))

    direction_by_key = {
        int(Qt.Key.Key_Up): "up",
        int(Qt.Key.Key_Down): "down",
        int(Qt.Key.Key_Left): "left",
        int(Qt.Key.Key_Right): "right",
    }
    direction = direction_by_key.get(key)
    members = getattr(node, "members", None)
    if members:
        base_node = members[0]
        attached_node = next(
            (
                member
                for member in reversed(members)
                if getattr(member, "attachment", None) is not None
            ),
            None,
        )
    else:
        base_node = node
        attached_node = (
            node
            if getattr(node, "attachment", None) is not None
            and node.kind != BASE_LAYER_KIND
            else None
        )
    attachment = (
        getattr(attached_node, "attachment", None)
        if attached_node is not None
        else None
    )
    focused_attached = False
    if attached_node is not None:
        if hasattr(node, "real_node_for_widget"):
            focused_attached = (
                node.real_node_for_widget(control.widget) is attached_node  # type: ignore[attr-defined]
            )
        else:
            focused_attached = True

    if direction in ("left", "right") and index.is_painted_sub(control):
        if direction == "left":
            parent = index.parent_of(control)
            if parent is not None:
                _trace_step(
                    manager,
                    "route",
                    "policy",
                    policy="painted-sub-return",
                    direction=direction,
                    target=widget_ref(parent.widget),
                )
                return _focus_transition(
                    manager, node, index, control, parent, reason
                )
        _trace_step(
            manager,
            "route",
            "policy",
            policy="painted-sub-edge",
            direction=direction,
            target=None,
        )
        _trace_miss(manager, "painted sub-target consumed at edge")
        return True

    if direction == "right" and not index.is_painted_sub(control):
        painted_sub = next(
            (
                candidate
                for candidate in row
                if candidate is not control
                and id(candidate) in resolved.painted_sub_ids
                and candidate.widget is control.widget
            ),
            None,
        )
        if painted_sub is not None:
            _trace_step(
                manager,
                "route",
                "policy",
                policy="painted-sub-enter",
                direction=direction,
                target=widget_ref(painted_sub.widget),
            )
            return _focus_transition(
                manager, node, index, control, painted_sub, reason
            )

    if direction is not None and attached_node is not None and attachment is not None:
        if (
            focused_attached
            and direction == attachment.exit_to_anchor
            and region.edges.get(direction) is None
        ):
            attached_snapshot = build_nav_snapshot(
                attached_node, target_window, active_sub_target=active_name
            )
            attached_target, attached_rect = _snapshot_for_control(
                attached_snapshot, control
            )
            attached_source = (
                attached_target if attached_target is not None else attached_rect
            )
            attached_found = None
            attached_explain: dict[str, Any] = {}
            if attached_source is not None:
                attached_found = select_target(
                    attached_snapshot,
                    attached_source,
                    direction,
                    exclude=(attached_target,) if attached_target is not None else None,
                    explain=attached_explain,
                )
                _trace_selection(manager, attached_explain)
            if attached_found is not None and attached_found.widget is not control.widget:
                found_widget = (
                    attached_found.widget
                    if isinstance(attached_found.widget, QWidget)
                    else None
                )
                inner_control = _find_index_control_by_widget(index, found_widget)
                if inner_control is not None and inner_control is not control:
                    _trace_step(
                        manager,
                        "route",
                        "attached",
                        policy="exit_to_anchor",
                        direction=direction,
                        target=widget_ref(inner_control.widget),
                        selection=attached_explain,
                    )
                    return _focus_transition(
                        manager, node, index, control, inner_control, reason
                    )
            restored = _restore_opener_without_pop(manager, attached_node, reason)
            _trace_step(
                manager,
                "route",
                "attached",
                policy="exit_to_anchor",
                direction=direction,
                target=widget_ref(QApplication.focusWidget()) if restored else None,
                selection=attached_explain,
            )
            if not restored:
                _trace_miss(manager, "attached exit did not restore focus")
            return True
        if (
            not focused_attached
            and (
                attachment.enter_policy == "none"
                or (
                    direction == attachment.enter_from
                    and attachment.enter_policy == "optional"
                )
            )
        ):
            if (
                attachment.enter_policy == "optional"
                and direction == attachment.enter_from
                and _enter_attached_layer(
                    manager,
                    attached_node,
                    anchor_widget=control.widget,
                    direction=direction,
                    reason=reason,
                )
            ):
                _trace_step(
                    manager,
                    "route",
                    "attached",
                    policy="enter_from",
                    direction=direction,
                    target=widget_ref(QApplication.focusWidget()),
                )
                return True
            base_index = _ControlIndex(base_node)
            base_located = base_index.locate(control.widget)
            if base_located is not None:
                return _navigate_controls(
                    manager,
                    base_node,
                    base_index,
                    base_located,
                    key,
                    reason,
                    origin,
                    window=target_window,
                )
            _trace_step(
                manager,
                "route",
                "attached",
                policy="enter_refused",
                direction=direction,
                target=None,
            )
            _trace_miss(manager, "attached entry refused and no base control")
            return False

    if key in _HOME_END_KEYS:
        endpoint_explain: dict[str, Any] = {}
        endpoint = _endpoint_target(
            snapshot,
            resolved,
            located,
            key,
            source_rect,
            source_target,
            explain=endpoint_explain,
        )
        _trace_selection(manager, endpoint_explain)
        endpoint_direction = "home" if key == int(Qt.Key.Key_Home) else "end"
        if endpoint is None:
            _trace_step(
                manager,
                "route",
                "policy",
                policy="endpoint",
                direction=endpoint_direction,
                target=None,
                selection=endpoint_explain,
            )
            reason_text = str(endpoint_explain.get("reason") or "no endpoint target")
            _trace_miss(manager, _selection_miss_text(reason_text))
            return True
        target_control = _control_for_widget(resolved, endpoint.widget)
        if target_control is None and isinstance(endpoint.control, NavigationControl):
            target_control = endpoint.control
        if target_control is None:
            _trace_step(
                manager,
                "route",
                "policy",
                policy="endpoint",
                direction=endpoint_direction,
                target=widget_ref(endpoint.widget),
                selection=endpoint_explain,
            )
            _trace_miss(manager, "endpoint target has no control")
            return True
        target_control = _normalize_index_control(index, target_control)
        if target_control is None:
            _trace_step(
                manager,
                "route",
                "policy",
                policy="endpoint",
                direction=endpoint_direction,
                target=widget_ref(endpoint.widget),
                selection=endpoint_explain,
            )
            _trace_miss(manager, "endpoint target not in control index")
            return True
        _trace_step(
            manager,
            "route",
            "policy",
            policy="endpoint",
            direction=endpoint_direction,
            target=widget_ref(target_control.widget),
            selection=endpoint_explain,
        )
        return _focus_transition(
            manager, node, index, control, target_control, reason
        )

    if direction is None:
        _trace_step(manager, "route", "policy", policy="non-directional")
        _trace_miss(manager, "key has no direction")
        return True

    region_view = _region_view(snapshot, resolved)
    source_scope = source_target.scroll_scope if source_target is not None else None
    excluded = (source_target,) if source_target is not None else None
    target: NavTarget | None = None
    canonical = _node_is_canonical(node)
    explicit_override = region.edges.get(direction)
    route_kind = "region-spatial"
    selection_explain: dict[str, Any] = {}
    if canonical:
        if source_scope is not None and source_rect is not None:
            target = select_target(
                snapshot,
                source_rect,
                direction,
                exclude=excluded,
                scope=source_scope,
                explain=selection_explain,
            )
            _trace_selection(manager, selection_explain)
            route_kind = "scope"
        elif source_target is not None or source_rect is not None:
            source_for = (
                source_target if source_target is not None else source_rect
            )
            target = select_target(
                region_view,
                source_for,
                direction,
                exclude=excluded,
                explain=selection_explain,
            )
            _trace_selection(manager, selection_explain)
            route_kind = "region-spatial"
        if target is None and explicit_override is None:
            source_for = (
                source_target if source_target is not None else source_rect
            )
            if source_for is not None:
                fallback_explain: dict[str, Any] = {}
                target = select_target(
                    snapshot,
                    source_for,
                    direction,
                    exclude=excluded,
                    explain=fallback_explain,
                )
                _trace_selection(manager, fallback_explain)
                selection_explain = fallback_explain
                route_kind = "layer-spatial"
    else:
        if source_scope is not None and source_rect is not None:
            target = select_target(
                region_view,
                source_rect,
                direction,
                exclude=excluded,
                scope=source_scope,
                explain=selection_explain,
            )
            _trace_selection(manager, selection_explain)
            route_kind = "scope"
        if target is None:
            source_for = (
                source_target if source_target is not None else source_rect
            )
            if source_for is not None:
                layer_explain: dict[str, Any] = {}
                target = select_target(
                    region_view,
                    source_for,
                    direction,
                    exclude=excluded,
                    explain=layer_explain,
                )
                _trace_selection(manager, layer_explain)
                selection_explain = layer_explain
                route_kind = "region-spatial"
    if (
        target is not None
        and target.is_scope_boundary
        and target.scroll_scope == source_scope
    ):
        target = None
    if target is not None and target.is_scope_boundary:
        scope_explain: dict[str, Any] = {}
        target = scope_entry(
            snapshot,
            target.scroll_scope or 0,
            direction,
            explain=scope_explain,
        )
        _trace_selection(manager, scope_explain)
        selection_explain = scope_explain
        route_kind = "scope"
        if target is None:
            _trace_step(
                manager,
                "route",
                route_kind,
                direction=direction,
                explicit_edge=explicit_override,
                target=None,
                selection=selection_explain,
            )
            reason_text = str(scope_explain.get("reason") or "no scope entry")
            _trace_miss(manager, _selection_miss_text(reason_text))
            return True
    if target is not None:
        target_control = _control_for_widget(resolved, target.widget)
        if target_control is None and isinstance(target.control, NavigationControl):
            target_control = target.control
        if target_control is not None:
            target_control = _normalize_index_control(index, target_control)
            if target_control is not None:
                _trace_step(
                    manager,
                    "route",
                    route_kind,
                    direction=direction,
                    explicit_edge=explicit_override,
                    target=widget_ref(target_control.widget),
                    selection=selection_explain,
                )
                return _focus_transition(
                    manager, node, index, control, target_control, reason
                )

    policy = _edge_policy(node, region, direction)
    if policy != "consume":
        return _apply_region_policy(
            manager,
            node,
            index,
            region,
            direction,
            reason=reason,
            control=control,
            snapshot=snapshot,
            resolved=resolved,
            located=located,
            source_target=source_target,
            source_rect=source_rect,
        )
    containment = _containment_exit_control(
        snapshot, resolved, control, direction
    )
    if containment is not None:
        containment = _normalize_index_control(index, containment)
        if containment is not None:
            _trace_step(
                manager,
                "route",
                "containment",
                direction=direction,
                target=widget_ref(containment.widget),
                selection=selection_explain,
            )
            return _focus_transition(
                manager, node, index, control, containment, reason
            )
    return _apply_region_policy(
        manager,
        node,
        index,
        region,
        direction,
        reason=reason,
        control=control,
        snapshot=snapshot,
        resolved=resolved,
        located=located,
        source_target=source_target,
        source_rect=source_rect,
    )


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
    if located is not None:
        region_idx, row_idx, col_idx, control = located
        region_id = index.regions[region_idx].region.id
        locate_outcome = (
            "painted_sub"
            if active_painted is not None or index.is_painted_sub(control)
            else "control"
        )
        _trace_step(
            manager,
            "locate",
            locate_outcome,
            region_id=region_id,
            control_name=_control_label(control),
            row=row_idx,
            col=col_idx,
        )
    else:
        _trace_step(
            manager,
            "locate",
            "not_owned" if inside else "none",
            region_id=None,
            control_name=None,
        )

    if top.kind == BASE_LAYER_KIND and not inside and focused_control is None:
        _trace_step(
            manager, "route", "policy", policy="unhandled", target=None
        )
        _trace_miss(manager, "focused widget is not declared in the owning layer")
        return None

    reason = manager.current_focus_reason()

    if active_painted is not None:
        parent_control = index.parent_of(active_painted) or active_painted
        if key == int(Qt.Key.Key_Up):
            _adjust_control(active_painted, "up")
            _trace_capability(
                manager,
                "painted_sub",
                "adjust",
                route_policy="capability:painted_sub",
                miss="painted sub-target consumed",
                sub_target=active_painted.name,
            )
            return True
        if key == int(Qt.Key.Key_Down):
            _adjust_control(active_painted, "down")
            _trace_capability(
                manager,
                "painted_sub",
                "adjust",
                route_policy="capability:painted_sub",
                miss="painted sub-target consumed",
                sub_target=active_painted.name,
            )
            return True
        if key in (int(Qt.Key.Key_Left), int(Qt.Key.Key_Right)):
            focused_control = active_painted
        else:
            focused_control = parent_control

    if key in _TAB_KEYS:
        backward = key == int(Qt.Key.Key_Backtab)
        tab_direction = "backtab" if backward else "tab"
        if located is not None:
            region = index.regions[located[0]].region
            policy = region.edges.get("backtab" if backward else "tab")
            if policy == "yield":
                _trace_step(
                    manager, "policy", "yield", direction=tab_direction
                )
                _trace_step(
                    manager,
                    "route",
                    "policy",
                    policy="yield",
                    direction=tab_direction,
                    target=None,
                )
                _trace_miss(manager, "yield")
                return False
            if policy == "consume":
                _trace_step(
                    manager, "policy", "consume", direction=tab_direction
                )
                _trace_step(
                    manager,
                    "route",
                    "policy",
                    policy="consume",
                    direction=tab_direction,
                    target=None,
                )
                _trace_miss(manager, "edge=consume")
                return True
        if top.kind in TRANSIENT_NODE_KINDS or top.kind == MODAL_LAYER_KIND:
            moved = _cycle_node_tab(
                top, backward=backward, reason=reason, manager=manager
            )
            _trace_step(
                manager,
                "route",
                "focus-node",
                direction=tab_direction,
                target=widget_ref(QApplication.focusWidget()) if moved else None,
            )
            if not moved:
                _trace_miss(manager, "no control to focus")
            return True
        _trace_step(
            manager,
            "route",
            "policy",
            policy="native-tab",
            direction=tab_direction,
            target=None,
        )
        return False

    if key == int(Qt.Key.Key_Escape):
        if active_painted is not None:
            _deactivate_painted_sub(manager, active_painted)
            _trace_capability(
                manager,
                "painted_sub",
                "cancel",
                route_policy="capability:painted_sub",
                miss="painted sub-target cancel consumed",
                sub_target=active_painted.name,
            )
            return True
        if (
            focused_control is not None
            and ControlCapability.VALUE_EDIT in _effective_capabilities(focused_control)
            and _is_editing(manager, focused_control)
        ):
            _revert_edit(manager, focused_control)
            _trace_capability(
                manager,
                "VALUE_EDIT",
                "revertEdit",
                route_policy="capability:VALUE_EDIT",
                miss="capability VALUE_EDIT consumed",
            )
            return True
        if focused_control is not None and (
            ControlCapability.SELECTION_CURSOR in _effective_capabilities(focused_control)
        ):
            selection_policy = _selection_policy_for(focused_control)
            if (
                selection_policy is not None
                and selection_policy.has_active_selection()
                and selection_policy.clear()
            ):
                _trace_capability(
                    manager,
                    "SELECTION_CURSOR",
                    "clear",
                    route_policy="capability:SELECTION_CURSOR",
                    miss="capability SELECTION_CURSOR consumed",
                )
                return True
        if focused_control is not None and _local_escape_command(focused_control):
            _trace_capability(
                manager,
                "local_escape",
                "navigation_escape",
                route_policy="capability:local_escape",
                miss="local escape consumed",
            )
            return True
        surface_escape = getattr(getattr(top, "surface", None), "on_escape", None)
        if top.kind in TRANSIENT_NODE_KINDS:
            if surface_escape is not None:
                try:
                    result = _invoke_surface_escape(surface_escape)
                except Exception:
                    logger.exception("NavSurface.on_escape raised")
                    result = False
                if result is False:
                    _trace_step(
                        manager, "route", "policy", policy="escape-yield",
                        target=None,
                    )
                    _trace_miss(manager, "yield")
                    return False
                if (
                    manager._navigation_layers
                    and manager._navigation_layers[-1] is top
                ):
                    manager.pop_layer(top)
                else:
                    prune_stale_layers(manager)
                _trace_step(
                    manager,
                    "route",
                    "opener",
                    policy="escape-pop",
                    target=widget_ref(QApplication.focusWidget()),
                )
                return True
            manager.pop_layer(top)
            _trace_step(
                manager,
                "route",
                "opener",
                policy="escape-pop",
                target=widget_ref(QApplication.focusWidget()),
            )
            return True
        if focused_control is not None and focused_control.on_escape is not None:
            try:
                if bool(focused_control.on_escape()):
                    _trace_capability(
                        manager,
                        "on_escape",
                        "NavigationControl.on_escape",
                        route_policy="capability:on_escape",
                        miss="control on_escape consumed",
                    )
                    return True
            except Exception:
                logger.exception("NavigationControl.on_escape raised")
        if located is not None:
            region_escape = index.regions[located[0]].region.on_escape
            if region_escape is not None and focused_control is not None:
                try:
                    result = _invoke_region_escape(region_escape, focused_control)
                    if result is not False:
                        _trace_capability(
                            manager,
                            "on_escape",
                            "NavigationRegion.on_escape",
                            route_policy="capability:region_on_escape",
                            miss="region on_escape consumed",
                        )
                        return True
                except Exception:
                    logger.exception("NavigationRegion.on_escape raised")
        if surface_escape is not None:
            try:
                result = _invoke_surface_escape(surface_escape)
            except Exception:
                logger.exception("NavSurface.on_escape raised")
                return False
            if result is False:
                _trace_step(
                    manager, "route", "policy", policy="escape-yield",
                    target=None,
                )
                _trace_miss(manager, "yield")
                return False
            prune_stale_layers(manager)
            _trace_capability(
                manager,
                "on_escape",
                "NavSurface.on_escape",
                route_policy="capability:surface_on_escape",
                miss="surface on_escape consumed",
            )
            return True
        _trace_step(
            manager,
            "route",
            "policy",
            policy="escape-yield",
            target=None,
        )
        _trace_miss(manager, "yield")
        return False

    if key in _ACTIVATION_KEYS:
        activation_caps = (
            _effective_capabilities(focused_control)
            if focused_control is not None
            else frozenset()
        )
        if (
            key in _ENTER_KEYS
            and focused_control is not None
            and ControlCapability.VALUE_EDIT in activation_caps
        ):
            if _is_editing(manager, focused_control):
                _commit_edit(manager, focused_control)
                hook = "commitEdit"
            else:
                _begin_edit(manager, focused_control)
                hook = "beginEdit"
            _trace_capability(
                manager,
                "VALUE_EDIT",
                hook,
                route_policy="capability:VALUE_EDIT",
                miss="capability VALUE_EDIT consumed",
            )
            return True
        if (
            key == int(Qt.Key.Key_Space)
            and focused_control is not None
            and ControlCapability.TEXT_CARET
            in _control_declaration_for(focused_control.widget).capabilities
        ):
            # Widget-declared TEXT_CARET needs Space for native text input; Enter still activates.
            _trace_capability(
                manager,
                "TEXT_CARET",
                "native text input",
                "yield",
                miss="yield",
            )
            return False
        if (
            focused_control is not None
            and ControlCapability.ACTIVATION in activation_caps
        ):
            if _is_auto_repeat(event):
                _trace_capability(
                    manager,
                    "ACTIVATION",
                    "activate",
                    "ignored",
                    route_policy="capability:ACTIVATION",
                    miss="capability ACTIVATION auto-repeat suppressed",
                    auto_repeat=True,
                )
                return True
            _activate_control(focused_control)
            _trace_capability(
                manager,
                "ACTIVATION",
                "activate",
                route_policy="capability:ACTIVATION",
                miss="capability ACTIVATION consumed",
            )
            return True
        _trace_step(
            manager, "route", "policy", policy="activation-yield", target=None
        )
        _trace_miss(manager, "yield")
        return False

    if focused_control is not None:
        caps = _effective_capabilities(focused_control)
    else:
        caps = frozenset()

    if (
        focused_control is not None
        and ControlCapability.DECLARED_KEYS in caps
        and key in _effective_idle_keys(focused_control)
    ):
        _idle_key(focused_control, key)
        _trace_capability(
            manager,
            "DECLARED_KEYS",
            "handle_idle_key",
            route_policy="capability:DECLARED_KEYS",
            miss="capability DECLARED_KEYS consumed",
        )
        return True

    if (
        focused_control is not None
        and ControlCapability.VALUE_EDIT in caps
        and _is_editing(manager, focused_control)
        and key in _EDIT_ARROW_DIRECTIONS
    ):
        _adjust_control(focused_control, _EDIT_ARROW_DIRECTIONS[key])
        _trace_capability(
            manager,
            "VALUE_EDIT",
            "adjust",
            route_policy="capability:VALUE_EDIT",
            miss="capability VALUE_EDIT consumed",
            direction=_EDIT_ARROW_DIRECTIONS[key],
        )
        return True

    if focused_control is not None and key in (_ARROW_KEYS | _HOME_END_KEYS):
        if (
            ControlCapability.TEXT_CARET in caps
            and key in (_ARROW_KEYS | _HOME_END_KEYS)
            and _caret_command(focused_control, key)
        ):
            _trace_capability(
                manager,
                "TEXT_CARET",
                "navigation_caret_command",
                route_policy="capability:TEXT_CARET",
                miss="capability TEXT_CARET consumed",
            )
            return True
        if ControlCapability.SELECTION_CURSOR in caps:
            selection_policy = _selection_policy_for(focused_control)
            if selection_policy is not None:
                if key in selection_policy.keys:
                    modifiers = manager.current_key_modifiers()
                    extend = bool(
                        modifiers & Qt.KeyboardModifier.ShiftModifier
                    )
                    if selection_policy.move_for_key(key, extend=extend):
                        if selection_policy.moves_focus:
                            manager.set_navigation_focus(
                                focused_control.widget, reason=reason
                            )
                        _trace_capability(
                            manager,
                            "SELECTION_CURSOR",
                            "move_for_key",
                            route_policy="capability:SELECTION_CURSOR",
                            miss="capability SELECTION_CURSOR consumed",
                            moves_focus=bool(selection_policy.moves_focus),
                        )
                        return True
                    if selection_policy.at_edge == "consume":
                        _trace_capability(
                            manager,
                            "SELECTION_CURSOR",
                            "move_for_key",
                            route_policy="capability:SELECTION_CURSOR",
                            miss="capability SELECTION_CURSOR at_edge=consume",
                            at_edge=True,
                        )
                        return True
            elif _caret_command(focused_control, key):
                _trace_capability(
                    manager,
                    "SELECTION_CURSOR",
                    "caret_command",
                    route_policy="capability:SELECTION_CURSOR",
                    miss="capability SELECTION_CURSOR consumed",
                )
                return True
        if (
            ControlCapability.DRILL_IN in caps
            and key in _ARROW_KEYS
            and _drill_in_command(manager, focused_control, key)
        ):
            _trace_capability(
                manager,
                "DRILL_IN",
                "on_drill_in",
                route_policy="capability:DRILL_IN",
                miss="capability DRILL_IN consumed",
            )
            return True

    if (
        focused_control is not None
        and ControlCapability.PAGE_SCROLL in _effective_capabilities(focused_control)
        and key in (_PAGE_KEYS | _HOME_END_KEYS)
    ):
        command = _PAGE_DIRECTIONS.get(key)
        if command is not None:
            _page_scroll(focused_control, command)
            _trace_capability(
                manager,
                "PAGE_SCROLL",
                "navigation_page_scroll",
                route_policy="capability:PAGE_SCROLL",
                miss="capability PAGE_SCROLL consumed",
                command=command,
            )
            return True

    if key in (_ARROW_KEYS | _HOME_END_KEYS):
        if located is not None:
            navigation_window = _window_for_navigation(
                top,
                focused if isinstance(focused, QWidget) else None,
                receiver,
            )
            return _navigate_controls(
                manager,
                top,
                index,
                located,
                key,
                reason,
                origin=origin,
                window=navigation_window,
            )
        arrow_direction = {
            int(Qt.Key.Key_Up): "up",
            int(Qt.Key.Key_Down): "down",
            int(Qt.Key.Key_Left): "left",
            int(Qt.Key.Key_Right): "right",
        }.get(key)
        if top.kind != BASE_LAYER_KIND:
            if arrow_direction is not None and index.regions:
                if _edge_policy(top, index.regions[0].region, arrow_direction) == "yield":
                    _trace_step(
                        manager,
                        "policy",
                        "yield",
                        direction=arrow_direction,
                    )
                    _trace_step(
                        manager,
                        "route",
                        "policy",
                        policy="yield",
                        direction=arrow_direction,
                        target=None,
                    )
                    _trace_miss(manager, "yield")
                    return False
        if focus_node_first(top, reason=reason, manager=manager):
            _trace_step(
                manager,
                "route",
                "focus-node",
                direction=arrow_direction,
                target=widget_ref(QApplication.focusWidget()),
            )
            return True
        _trace_step(
            manager,
            "route",
            "focus-node",
            direction=arrow_direction,
            target=None,
        )
        _trace_miss(manager, "no control to focus")
        if top.kind == BASE_LAYER_KIND:
            return False
        return True

    _trace_step(
        manager, "route", "policy", policy="unhandled-key", target=None
    )
    _trace_miss(manager, "key is not a navigation key in this layer")
    return False


def _shared_base_layer(
    manager: NavigationManager, attached: NavigationNode
) -> NavigationNode | None:
    stack = manager._navigation_layers
    try:
        top_idx = next(i for i, node in enumerate(stack) if node is attached)
    except StopIteration:
        return None
    attachment = attached.attachment
    anchor = attachment.anchor if attachment is not None else None
    if anchor is None:
        anchor = attached.opener
    fallback: NavigationNode | None = None
    for candidate in reversed(stack[:top_idx]):
        if candidate.kind != BASE_LAYER_KIND:
            continue
        if fallback is None:
            fallback = candidate
        if isinstance(anchor, QWidget) and widget_inside_node(candidate, anchor):
            return candidate
    return fallback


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
        _trace_step(manager, "layer_select", "none", reason="no navigation layer")
        _trace_step(
            manager, "route", "policy", policy="unhandled", target=None
        )
        _trace_miss(manager, "no navigation layer")
        return None
    top = stack[-1]
    attachment = getattr(top, "attachment", None)
    if (
        attachment is not None
        and attachment.key_authority == "shared"
        and top.kind != BASE_LAYER_KIND
    ):
        base = _shared_base_layer(manager, top)
        if base is not None:
            composite = _CompositeNode((base, top))
            if key in (
                int(Qt.Key.Key_Escape),
                int(Qt.Key.Key_Tab),
                int(Qt.Key.Key_Backtab),
            ):
                focused = receiver if receiver is not None else QApplication.focusWidget()
                real = composite.real_node_for_widget(
                    focused if isinstance(focused, QWidget) else None
                )
                _trace_layer(manager, real)
                _trace_step(
                    manager,
                    "layer_select",
                    "base" if real.kind == BASE_LAYER_KIND else "top",
                    mode="shared-composite-real",
                    layer_id=getattr(real, "layer_id", None),
                    kind=getattr(real, "kind", None),
                )
                return _dispatch_canonical_node(
                    manager, real, event, key, receiver, origin=origin
                )
            _trace_layer(manager, composite)
            _trace_step(
                manager,
                "layer_select",
                "top",
                mode="shared-composite",
                layer_id=getattr(composite, "layer_id", None),
                kind=getattr(composite, "kind", None),
            )
            return _dispatch_canonical_node(
                manager,
                cast(NavigationNode, composite),
                event,
                key,
                receiver,
                origin=origin,
            )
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
                _trace_layer(manager, top)
                _trace_step(
                    manager,
                    "layer_select",
                    "none",
                    mode="base-not-owner",
                    layer_id=getattr(top, "layer_id", None),
                    kind=getattr(top, "kind", None),
                )
                _trace_step(
                    manager, "route", "policy", policy="unhandled", target=None
                )
                _trace_miss(
                    manager, "focused widget is not owned by any base layer"
                )
                return None
    _trace_layer(manager, top)
    _trace_step(
        manager,
        "layer_select",
        "base" if top.kind == BASE_LAYER_KIND else "top",
        layer_id=getattr(top, "layer_id", None),
        kind=getattr(top, "kind", None),
    )
    return _dispatch_canonical_node(manager, top, event, key, receiver, origin=origin)


__all__ = [
    "AttachmentPolicy",
    "ControlCapability",
    "NavigationControl",
    "NavigationNode",
    "NavigationRegion",
    "SelectionPolicy",
    "VisibleControlHit",
    "declare_control_capabilities",
]
