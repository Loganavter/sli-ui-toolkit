"""Data-only policy for the canonical in-window surface primitive.

A :class:`SurfacePolicy` is an immutable value object: it selects behaviour
(kind, layer, coexistence, dismissal triggers, focus mode, animation) but
carries no widget state and no behaviour of its own. Surface implementations
declare a policy (or override it through ``Surface.show_at``); the manager and
host read it instead of per-surface event filters or custom override methods.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import ClassVar


class SurfaceKind(str, Enum):
    """Semantic family of a transient in-window surface."""

    FLYOUT = "flyout"
    MENU = "menu"
    DROPDOWN = "dropdown"
    OPTIONS = "options"
    TOAST = "toast"
    TOOLTIP = "tooltip"
    OVERLAY = "overlay"
    MODAL_VEIL = "modal_veil"


class DismissTrigger(str, Enum):
    """Event classes that may dismiss a visible surface."""

    OUTSIDE_PRESS = "outside_press"
    WHEEL = "wheel"
    ESCAPE = "escape"
    ANCHOR_MOVE = "anchor_move"
    DEACTIVATE = "deactivate"
    ANCHOR_PRESS = "anchor_press"
    BACKGROUND_PRESS = "background_press"
    CLICK = "click"
    TIMER = "timer"


class SurfaceFocus(str, Enum):
    """Focus handling performed when a surface opens and closes."""

    RESTORE_ANCHOR = "restore_anchor"
    NONE = "none"
    GRAB_FIRST = "grab_first"
    GRAB_SELF = "grab_self"


DEFAULT_DISMISS_TRIGGERS: frozenset[DismissTrigger] = frozenset(
    {
        DismissTrigger.OUTSIDE_PRESS,
        DismissTrigger.WHEEL,
        DismissTrigger.ESCAPE,
        DismissTrigger.ANCHOR_MOVE,
        DismissTrigger.DEACTIVATE,
        DismissTrigger.ANCHOR_PRESS,
    }
)

_PASSIVE_TRIGGERS: frozenset[DismissTrigger] = frozenset(
    {
        DismissTrigger.OUTSIDE_PRESS,
        DismissTrigger.WHEEL,
        DismissTrigger.DEACTIVATE,
    }
)

_ANCHOR_TRIGGERS: frozenset[DismissTrigger] = frozenset(
    {
        DismissTrigger.ANCHOR_MOVE,
        DismissTrigger.ANCHOR_PRESS,
    }
)


@dataclass(frozen=True, slots=True)
class SurfacePolicy:
    """Immutable behaviour description for one surface kind.

    ``kind`` only selects defaults; callers override concrete fields.
    ``layer`` is the canonical z-order band (0 = base, 1 = menu/modal, higher
    values above) used when no legacy :class:`LayerStack` group assignment
    applies. ``coexist`` lets a surface stay visible when another opens.
    ``pinned`` exempts it from passive dismiss. ``passthrough`` makes the
    surface mouse-transparent. ``dismiss_on`` names the triggers that close
    it. ``focus`` chooses the focus save/restore mode, ``animation`` the
    canonical enter/exit mode.
    """

    kind: SurfaceKind = SurfaceKind.FLYOUT
    layer: int = 0
    coexist: bool = False
    pinned: bool = False
    modal: bool = False
    passthrough: bool = False
    dismiss_on: frozenset[DismissTrigger] = DEFAULT_DISMISS_TRIGGERS
    focus: SurfaceFocus = SurfaceFocus.RESTORE_ANCHOR
    animation: str = "none"
    close_on_anchor_move: bool = True
    wait_for_close_before_show: bool = False

    def with_layer(self, layer: int) -> "SurfacePolicy":
        return replace(self, layer=int(layer))

    def with_pinned(self, pinned: bool) -> "SurfacePolicy":
        return replace(self, pinned=bool(pinned))

    def with_dismiss(self, *triggers: DismissTrigger) -> "SurfacePolicy":
        return replace(self, dismiss_on=frozenset(triggers))

    def without_dismiss(self, *triggers: DismissTrigger) -> "SurfacePolicy":
        return replace(
            self, dismiss_on=self.dismiss_on.difference(triggers)
        )

    def allows(self, trigger: DismissTrigger) -> bool:
        if self.pinned and trigger not in (
            DismissTrigger.ESCAPE,
            DismissTrigger.ANCHOR_MOVE,
        ):
            return False
        return trigger in self.dismiss_on

    def allows_passive(self) -> bool:
        if self.pinned:
            return False
        return bool(self.dismiss_on & _PASSIVE_TRIGGERS)

    def allows_anchor_move(self) -> bool:
        return (
            self.close_on_anchor_move
            and not self.pinned
            and DismissTrigger.ANCHOR_MOVE in self.dismiss_on
        )

    def allows_anchor_press(self) -> bool:
        return (
            not self.pinned
            and DismissTrigger.ANCHOR_PRESS in self.dismiss_on
        )


@dataclass(frozen=True, slots=True)
class SurfacePolicyDefaults:
    """Default policy per :class:`SurfaceKind` (data only)."""

    defaults: ClassVar[dict[SurfaceKind, SurfacePolicy]] = {}

    @classmethod
    def for_kind(cls, kind: SurfaceKind) -> SurfacePolicy:
        if kind is SurfaceKind.MENU:
            return SurfacePolicy(kind=kind, layer=1)
        if kind in (SurfaceKind.OVERLAY, SurfaceKind.MODAL_VEIL):
            return SurfacePolicy(
                kind=kind,
                layer=2,
                modal=True,
                focus=SurfaceFocus.GRAB_SELF,
                close_on_anchor_move=False,
                dismiss_on=frozenset(
                    {
                        DismissTrigger.ESCAPE,
                        DismissTrigger.BACKGROUND_PRESS,
                        DismissTrigger.DEACTIVATE,
                    }
                ),
            )
        if kind is SurfaceKind.TOAST:
            return SurfacePolicy(
                kind=kind,
                layer=3,
                coexist=True,
                focus=SurfaceFocus.NONE,
                close_on_anchor_move=False,
                dismiss_on=frozenset(
                    {DismissTrigger.CLICK, DismissTrigger.TIMER}
                ),
            )
        if kind is SurfaceKind.TOOLTIP:
            return SurfacePolicy(
                kind=kind,
                layer=4,
                coexist=True,
                passthrough=True,
                focus=SurfaceFocus.NONE,
                close_on_anchor_move=False,
                dismiss_on=frozenset(),
            )
        return SurfacePolicy(kind=kind)


__all__ = [
    "DEFAULT_DISMISS_TRIGGERS",
    "DismissTrigger",
    "SurfaceFocus",
    "SurfaceKind",
    "SurfacePolicy",
    "SurfacePolicyDefaults",
]
