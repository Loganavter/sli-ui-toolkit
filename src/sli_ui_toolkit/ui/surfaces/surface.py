"""Surface — the single canonical in-window surface primitive.

A Surface is a plain child widget (``Qt.WindowType.Widget`` +
``WA_TranslucentBackground``) of the window's overlay host. All substrate
concerns — attach/placement, stacking, outside/Escape dismiss, focus
save/restore, shadow/rounded-clip/fade/DPR painting — live in the canonical
core (:class:`SurfaceManager`, :class:`SurfaceHost`, the placement/style/
lifecycle/contract mixins in this package). No surface subclass installs its
own global event filter, raise/clamp/fade/focus implementation.

``BaseFlyout`` is a thin compatibility subclass adding the historical builder
and keyboard-map API.
"""

# token-family: flyout

from __future__ import annotations

import logging
from dataclasses import replace
from typing import Any, ClassVar

import shiboken6
from PySide6.QtCore import QEvent, QParallelAnimationGroup, QPropertyAnimation, QRect, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.inspector.spec import InspectSpec, SpecField
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    TokenOverrideMixin,
    resolve_token,
)

from .anchor import SurfaceAnchor
from .contract import _FlyoutManagerApi
from .lifecycle import _FlyoutLifecycleApi
from .placement import _FlyoutPlacementApi
from .policy import DismissTrigger, SurfaceFocus, SurfaceKind, SurfacePolicy
from .style import _FlyoutStyleApi

logger = logging.getLogger(__name__)


class Surface(
    _FlyoutStyleApi,
    _FlyoutPlacementApi,
    _FlyoutLifecycleApi,
    _FlyoutManagerApi,
    TokenOverrideMixin,
    QWidget,
):
    """Canonical in-window transient surface (base widget)."""

    inspect_spec: ClassVar[InspectSpec]

    #: Emitted once the surface is fully hidden (after a fade-out or instantly).
    hidden = Signal()

    wait_for_close_before_show: bool = False
    SHADOW_RADIUS = 8
    CONTENT_RADIUS = 8
    SURFACE_CHROME = True
    SURFACE_PANEL = True
    SURFACE_FOCUS_RING = True
    SURFACE_CONTENT_MARGINS: tuple[int, int, int, int] = (4, 4, 4, 4)
    SURFACE_CONTENT_SPACING = 4
    SURFACE_CONTAINER_OBJECT_NAME = "FlyoutContainer"
    BORDER_TOKEN = "flyout.border"

    #: Data-only policy declaration for subclasses. ``None`` = default flyout.
    surface_policy: ClassVar[SurfacePolicy | None] = None

    def __init__(
        self,
        parent=None,
        *,
        attach_overlay: bool = True,
        pinned: bool = False,
    ):
        if parent is None:
            raise ValueError("Surface requires an in-window parent widget")
        super().__init__(parent)

        from .manager import SurfaceManager

        self.surface_manager = SurfaceManager.get_instance()
        self._policy_override: SurfacePolicy | None = None
        self.pinned = bool(pinned or self._declared_policy().pinned)
        self.close_on_anchor_move = self._declared_policy().close_on_anchor_move

        # One host per top-level window owns the shared substrate services.
        self.surface_host = self.surface_manager.host_for(parent)
        self._fade = self.surface_host.new_fade_controller()
        self._show_animation: (
            QParallelAnimationGroup | QPropertyAnimation | QVariantAnimation | None
        ) = None
        self._hide_animation = None

        self.setWindowFlags(Qt.WindowType.Widget)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        QWidget.hide(self)
        self.overlay_layer = (
            self.surface_manager.attach_surface(self, parent) if attach_overlay else None
        )
        self._anchor_widget: QWidget | None = None
        self._pointer_anchor_widget: QWidget | None = None
        self._surface_anchor: SurfaceAnchor | None = None

        if self.SURFACE_CHROME:
            self._main_layout, self.container, self.content_layout = (
                self.surface_host.build_chrome(
                    self,
                    shadow_radius=self.SHADOW_RADIUS,
                    container_object_name=self.SURFACE_CONTAINER_OBJECT_NAME,
                )
            )
            self._container_clip = getattr(self, "_container_clip", None)
        else:
            self._main_layout = None
            self.container = self
            self.content_layout = None
            self._container_clip = None

        self._background_brush: QBrush | None = None
        self._border_color_override: QColor | None = None
        self._shadow_color: QColor | None = None

        self.theme_manager = ThemeManager.get_instance()
        self.theme_manager.theme_changed.connect(self._apply_base_style)
        self._apply_base_style()

        self.flyout_manager = self.surface_manager.compat_flyout_manager()
        if attach_overlay:
            self.flyout_manager.register_flyout(self)
            self.destroyed.connect(lambda: self.flyout_manager.unregister_flyout(self))

        self._focus_guard_installed = False
        from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_SCALE, connect_ui_metrics
        from sli_ui_toolkit.ui.managers.ui_scale import scaled_px as _sp

        self._focus_ring_base_width = 2
        self._focus_ring_width = _sp(2)
        self._focus_ring_color = None
        self._keyboard_focus = False
        self._last_focus_reason: Qt.FocusReason | None = None
        connect_ui_metrics(
            self, self._on_scale_for_focus_ring, axes=frozenset({AXIS_SCALE})
        )
        self._apply_surface_policy_attrs(self.policy)

    # -- canonical policy / anchor API ------------------------------------

    @classmethod
    def _declared_policy(cls) -> SurfacePolicy:
        if cls.surface_policy is not None:
            return cls.surface_policy
        return SurfacePolicy(kind=SurfaceKind.FLYOUT)

    @property
    def policy(self) -> SurfacePolicy:
        base = self._policy_override or self._declared_policy()
        return replace(
            base,
            pinned=bool(getattr(self, "pinned", base.pinned)),
            close_on_anchor_move=bool(
                getattr(self, "close_on_anchor_move", base.close_on_anchor_move)
            ),
            wait_for_close_before_show=bool(
                getattr(self, "wait_for_close_before_show", base.wait_for_close_before_show)
            ),
        )

    def set_surface_policy(self, policy: SurfacePolicy | None) -> None:
        self._policy_override = policy
        if policy is not None:
            self.pinned = bool(policy.pinned)
            self.close_on_anchor_move = bool(policy.close_on_anchor_move)
            if policy.wait_for_close_before_show:
                self.wait_for_close_before_show = True
        self._apply_surface_policy_attrs(self.policy)

    def _apply_surface_policy_attrs(self, policy: SurfacePolicy) -> None:
        self.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, bool(policy.passthrough)
        )
        if policy.focus is SurfaceFocus.NONE:
            self._skip_focus_grab = True
            self._skip_nav_register = True
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        elif policy.focus is SurfaceFocus.GRAB_SELF:
            self._skip_focus_grab = False
            self._skip_nav_register = False
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        elif policy.focus is SurfaceFocus.GRAB_FIRST:
            self._skip_focus_grab = False
            self._skip_nav_register = False
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        else:
            self._skip_focus_grab = False
            self._skip_nav_register = False
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def restore_focus_on_hide(self) -> bool:
        return self.policy.focus is not SurfaceFocus.NONE

    def show_at(
        self,
        anchor: SurfaceAnchor,
        *,
        policy: SurfacePolicy | None = None,
    ) -> None:
        """Canonical show entry: resolve *anchor* + *policy* and show."""
        if policy is not None:
            self.set_surface_policy(policy)
        self._surface_anchor = anchor
        if anchor.widget is not None:
            pl = anchor.placement
            animation = self.policy.animation
            self.show_aligned(
                anchor.widget,
                pl.anchor_point,
                pl.flyout_point,
                position=pl.position or None,
                offset=pl.offset,
                animation=animation if animation != "none" else None,
                grab_focus=self.policy.focus is not SurfaceFocus.NONE,
            )
            return
        self._show_unanchored(anchor)

    def _compute_unanchored_rect(self, anchor: SurfaceAnchor) -> QRect:
        from sli_ui_toolkit.ui.in_window_surface import clamp_surface_rect

        parent = self.parentWidget()
        size = anchor.size_override or self.size()
        pl = anchor.placement
        if (
            anchor.global_pos is not None
            and parent is not None
            and not self.isWindow()
            and (pl.cursor_offset is not None or pl.flip or pl.plate_inset)
        ):
            offset_x, offset_y = pl.cursor_offset or (0, 0)
            return self.surface_host.place_cursor_rect(
                anchor.global_pos,
                size,
                parent=parent,
                offset_x=offset_x,
                offset_y=offset_y,
                margin=pl.margin,
                inset=pl.plate_inset,
                flip=pl.flip,
            )
        if anchor.rect_override is not None:
            target = QRect(anchor.rect_override.topLeft(), size)
        elif anchor.global_pos is not None:
            if parent is not None and not self.isWindow():
                top_left = parent.mapFromGlobal(anchor.global_pos)
            else:
                top_left = anchor.global_pos
            target = QRect(top_left, size)
        else:
            target = QRect(self.pos(), size)
        available = self.surface_host.available_rect()
        margin = anchor.placement.margin
        if margin:
            available = available.adjusted(margin, margin, -margin, -margin)
        return clamp_surface_rect(target, available)

    def _show_unanchored(self, anchor: SurfaceAnchor) -> None:
        self.surface_host.cancel_fade(self)
        if not self.surface_manager.request_show(self):
            return
        layout = self.container.layout()
        if layout is not None:
            layout.invalidate()
            layout.activate()
            self.container.updateGeometry()
        self.adjustSize()
        rect = self._compute_unanchored_rect(anchor)
        mode = self.policy.animation
        self._fade.fade_out_enabled = "fade" in mode
        self._fade.clear()
        self._fade.set_opacity(self, 1.0)
        self.setGeometry(rect)
        self.show()
        self.raise_()

    def reposition(self) -> None:
        kwargs = getattr(self, "_last_align_kwargs", None)
        if kwargs and self.isVisible():
            anchor_widget = kwargs.get("anchor_widget")
            if anchor_widget is None:
                return
            try:
                if not anchor_widget.isVisible():
                    return
            except RuntimeError:
                return
            fade_out = self._fade.fade_out_enabled
            grab_focus = not getattr(self, "_skip_focus_grab", False)
            self.show_aligned(
                anchor_widget,
                kwargs.get("anchor_point", "bottom-center"),
                kwargs.get("flyout_point", "top-center"),
                position=kwargs.get("position"),
                offset=kwargs.get("offset", 5),
                animation="none",
                grab_focus=grab_focus,
            )
            self._fade.fade_out_enabled = fade_out
            return
        anchor = getattr(self, "_surface_anchor", None)
        if anchor is None or not self.isVisible() or anchor.widget is not None:
            return
        self.setGeometry(self._compute_unanchored_rect(anchor))

    def request_dismiss(self, trigger: DismissTrigger | None = None) -> None:
        del trigger
        self.hide()

    def handle_escape(self) -> bool:
        if DismissTrigger.ESCAPE not in self.policy.dismiss_on:
            return False
        self.request_dismiss(DismissTrigger.ESCAPE)
        return True

    # -- canonical navigation-layer bridge --------------------------------

    def _navigation_layer_kind(self) -> str:
        kind = self.policy.kind
        if kind in (SurfaceKind.OVERLAY, SurfaceKind.MODAL_VEIL):
            return "popup" if DismissTrigger.ESCAPE in self.policy.dismiss_on else "modal"
        if DismissTrigger.ESCAPE not in self.policy.dismiss_on:
            return "modal"
        if kind is SurfaceKind.FLYOUT:
            return "flyout"
        if kind is SurfaceKind.MENU:
            return "menu"
        if kind in (SurfaceKind.DROPDOWN, SurfaceKind.OPTIONS):
            return "combo"
        return "popup"

    def _navigation_layer_opener(self) -> QWidget | None:
        anchor = getattr(self, "_anchor_widget", None)
        if isinstance(anchor, QWidget):
            return anchor
        prev = getattr(self, "_previous_focus_widget", None)
        return prev if isinstance(prev, QWidget) else None

    def _navigation_layer_regions(self) -> tuple[Any, ...]:
        from sli_ui_toolkit.ui.managers.nav_rows import (
            accepts_keyboard_focus,
            group_visual_rows,
            is_scroll_pane,
        )
        from sli_ui_toolkit.ui.managers.navigation_model import (
            NavigationControl,
            NavigationRegion,
        )

        def _rows():
            try:
                children = [
                    child
                    for child in self.findChildren(QWidget)
                    if accepts_keyboard_focus(child)
                    and not is_scroll_pane(child)
                    and child.isVisible()
                ]
            except RuntimeError:
                return []
            return [
                [NavigationControl(widget) for widget in row]
                for row in group_visual_rows(children)
            ]

        edges = {
            "up": "wrap",
            "down": "wrap",
            "left": "wrap",
            "right": "wrap",
        }
        try:
            from sli_ui_toolkit.ui.managers.navigation_manager import (
                NavigationManager,
            )

            side = NavigationManager.get_instance().flyout_side(self)
        except Exception:
            side = None
        if side in ("above", "below", "left", "right"):
            direction = {
                "above": "up",
                "below": "down",
                "left": "left",
                "right": "right",
            }[side]
            edges[direction] = "opener"
        return (
            NavigationRegion(
                layout="rows",
                id="surface-rows",
                rows=_rows,
                edges=edges,
            ),
        )

    def _navigation_layer_on_close(self):
        if DismissTrigger.ESCAPE not in self.policy.dismiss_on:
            return None
        return self.handle_escape

    # -- substrate / rendering --------------------------------------------

    def content_radius_px(self) -> int:
        from sli_ui_toolkit.ui.widgets.helpers.paint_contract import scaled_radius

        if getattr(self, "_content_radius_resolved", False):
            return max(0, int(self.CONTENT_RADIUS))
        return scaled_radius(self.CONTENT_RADIUS)

    def _on_scale_for_focus_ring(self, *_args: object) -> None:
        if not shiboken6.isValid(self):  # type: ignore[attr-defined]  # PySide6-stubs gap
            return
        from sli_ui_toolkit.ui.managers.ui_scale import scaled_px as _sp

        base = getattr(self, "_focus_ring_base_width", 2)
        self._focus_ring_width = _sp(int(base))
        clip = getattr(self, "_container_clip", None)
        if clip is not None:
            clip.set_radius(self.content_radius_px())
        try:
            self.update()
        except RuntimeError:
            return

    def set_focus_ring_width(self, width: int) -> None:
        self._focus_ring_base_width = int(width)
        from sli_ui_toolkit.ui.managers.ui_scale import scaled_px as _sp

        self._focus_ring_width = _sp(int(width))
        self.update()

    def set_focus_ring_color(self, color) -> None:
        self._focus_ring_color = color
        self.update()

    def drop_focus_ring(self) -> None:
        self._keyboard_focus = False
        self._last_focus_reason = Qt.FocusReason.MouseFocusReason
        self.update()

    def focusInEvent(self, event) -> None:  # noqa: N802
        reason = event.reason() if hasattr(event, "reason") else Qt.FocusReason.OtherFocusReason
        try:
            from sli_ui_toolkit.ui.managers.navigation_manager import (
                resolve_keyboard_focus,
            )

            is_kbd = resolve_keyboard_focus(reason)
        except Exception:
            is_kbd = reason not in (
                Qt.FocusReason.MouseFocusReason,
                Qt.FocusReason.MenuBarFocusReason,
                Qt.FocusReason.PopupFocusReason,
            )
        self._keyboard_focus = bool(is_kbd)
        self._last_focus_reason = reason
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event) -> None:  # noqa: N802
        self._keyboard_focus = False
        super().focusOutEvent(event)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        self.surface_host.paint_surface(self, event)

    def eventFilter(self, obj, event):  # noqa: N802 — Qt API
        host = getattr(self, "surface_host", None)
        if host is not None and host.focus_guard_filter(self, obj, event):
            return True
        return super().eventFilter(obj, event)

    def _fade_opacity_proxy(self) -> float:
        return self._fade.opacity

    def add_widget(self, widget):
        if self.content_layout is None:
            raise RuntimeError("this surface kind does not use a content layout")
        self.content_layout.addWidget(widget)


Surface.inspect_spec = InspectSpec(
    family="Surface",
    state=(
        SpecField("pinned", "pinned"),
        SpecField("anchor", "_anchor_widget", private=True),
        SpecField("fade_opacity", "_fade_opacity_proxy", private=True),
        SpecField("visible", "isVisible"),
    ),
    token_family=("surface.background", "flyout.border", "shadow.color", "separator.color"),
    docs="docs/dev/SURFACE_SYSTEM.md",
)

__all__ = ["Surface"]
