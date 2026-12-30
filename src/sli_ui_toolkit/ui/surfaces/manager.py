"""SurfaceManager — the canonical window-scoped surface manager.

One instance owns the single app-wide surface event filter (outside press,
wheel, deactivate, anchor move, Escape), the single registration/z-order list
with layer policy, link families, show policy, and close/reposition actions.
``FlyoutManager`` is a thin compatibility adapter over this class.
"""

import logging
from dataclasses import dataclass, replace
from typing import Callable, Optional, Protocol, Set

import shiboken6
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QTimer, Qt
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.in_window_surface import attach_in_window_widget
from sli_ui_toolkit.ui.managers.flyout_policy import (
    CallableShowPolicy,
    ChainShowPolicy,
    ExclusiveShowPolicy,
    FlyoutShowPolicy,
)
from sli_ui_toolkit.ui.managers.layer_stack import LayerStack

from .host import SurfaceHost
from .policy import (
    DismissTrigger,
    SurfaceKind,
    SurfacePolicy,
    SurfacePolicyDefaults,
)

logger = logging.getLogger(__name__)


@dataclass
class _SurfaceStack:
    kind: SurfaceKind
    parent_window: QWidget
    host: SurfaceHost
    anchor_getter: Callable[[], object | None]
    spacing_getter: Callable[[], int]
    alignment_getter: Callable[[], str] | None = None


class ManagedFlyout(Protocol):
    def isVisible(self) -> bool: ...
    def hide(self) -> None: ...


class SurfaceManager(QObject):
    _instance: Optional["SurfaceManager"] = None

    def __init__(self):
        super().__init__()
        self._active_flyout: Optional[ManagedFlyout] = None
        self._registered_flyouts: Set[ManagedFlyout] = set()
        self._anchor_snapshots: dict[ManagedFlyout, tuple[tuple[QWidget, QRect], ...]] = {}
        self._pending_anchor_snapshots: Set[int] = set()
        self._event_filter_installed = False
        self._show_policy: FlyoutShowPolicy = ExclusiveShowPolicy()
        self._layer_stack = LayerStack()
        self._links: dict[ManagedFlyout, Set[ManagedFlyout]] = {}
        self._link_parent_of: dict[ManagedFlyout, ManagedFlyout] = {}
        # ``_registered_flyouts`` is a set (no ordering); stacking order
        # within a layer needs registration order as a stable tie-break.
        self._registration_order: dict[ManagedFlyout, int] = {}
        self._registration_counter = 0
        # Sequenced show cycles: a show requested while another flyout is still
        # closing is parked here and replayed on that flyout's ``hidden``.
        self._deferred_show: Optional[ManagedFlyout] = None
        self._armed_closing: Optional[ManagedFlyout] = None
        self._hosts: dict[int, SurfaceHost] = {}
        self._surface_stacks: dict[int, _SurfaceStack] = {}
        self._surface_stack_counter = 0

    @classmethod
    def get_instance(cls) -> "SurfaceManager":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    # -- canonical host / surface API ------------------------------------

    def host_for(self, target) -> SurfaceHost:
        """Resolve the single :class:`SurfaceHost` for the window of *target*."""
        window = target.window() if isinstance(target, QWidget) else None
        key = id(window) if window is not None else 0
        host = self._hosts.get(key)
        if host is not None and shiboken6.isValid(host) and host.window is window:  # type: ignore[attr-defined]  # PySide6-stubs gap
            return host
        host = SurfaceHost(window, self)
        self._hosts[key] = host
        return host

    def attach_surface(self, surface, anchor) -> object | None:
        """Attach *surface* through the one overlay resolver and bind its host."""
        host = getattr(surface, "surface_host", None)
        if host is None:
            host = self.host_for(anchor if anchor is not None else surface)
            surface.surface_host = host
        if anchor is None:
            return None
        layer = attach_in_window_widget(surface, anchor)
        if layer is not None:
            target_host = self.host_for(anchor)
            target_host.bind_overlay_layer(layer)
            if getattr(surface, "surface_host", None) is not target_host:
                surface.surface_host = target_host
            return layer
        return None

    def ensure_overlay_parent(self, surface, anchor_widget) -> None:
        if anchor_widget is None:
            return
        if getattr(surface, "overlay_layer", None) is None:
            surface.overlay_layer = self.attach_surface(surface, anchor_widget)
        overlay = surface.overlay_layer
        if overlay is not None and surface.parentWidget() is not getattr(overlay, "host", None):
            was_visible = surface.isVisible()
            overlay.attach(surface)
            if was_visible:
                surface.show()
                surface.raise_()

    def compat_flyout_manager(self):
        from sli_ui_toolkit.ui.managers.flyout_manager import FlyoutManager

        return FlyoutManager.get_instance()

    def policy_of(self, surface) -> SurfacePolicy:
        policy = getattr(surface, "policy", None)
        if isinstance(policy, SurfacePolicy):
            return policy
        group = getattr(surface, "flyout_group", None)
        kind = SurfaceKind.MENU if group == "context_menu" else SurfaceKind.FLYOUT
        base = SurfacePolicyDefaults.for_kind(kind)
        return replace(
            base,
            pinned=bool(getattr(surface, "pinned", False)),
            close_on_anchor_move=bool(getattr(surface, "close_on_anchor_move", True)),
            wait_for_close_before_show=bool(
                getattr(surface, "wait_for_close_before_show", False)
            ),
        )

    def _layer_index(self, surface) -> int:
        group_attr = "flyout_group"
        group = getattr(surface, group_attr, None)
        if group is None:
            group = getattr(type(surface), group_attr, None)
        if group is not None:
            return self._layer_stack.index_of(group)
        return self.policy_of(surface).layer

    def show(self, surface, *, anchor=None, policy: SurfacePolicy | None = None) -> None:
        if surface not in self._registered_flyouts:
            self.register_flyout(surface)
        if anchor is not None and hasattr(surface, "show_at"):
            surface.show_at(anchor, policy=policy)
            return
        if policy is not None and hasattr(surface, "set_surface_policy"):
            surface.set_surface_policy(policy)
        surface.show()

    def hide(self, surface) -> None:
        surface.hide()

    def reposition(self, surface) -> None:
        reposition = getattr(surface, "reposition", None)
        if callable(reposition):
            reposition()

    def set_show_policy(
        self,
        policy: FlyoutShowPolicy
        | Callable[[object, object], bool]
        | list[FlyoutShowPolicy]
        | tuple[FlyoutShowPolicy, ...]
        | None,
    ) -> None:
        """Install the dismiss / active policy used by ``request_show``.

        Pass ``None`` to restore exclusive defaults. A bare
        ``(showing, other) -> bool`` callable is wrapped as dismiss-only
        (always claims active). A ``list``/``tuple`` of policies is wrapped
        in a ``ChainShowPolicy`` (see its docstring for how the policies are
        combined) — pass higher-priority policies first.
        """
        if policy is None:
            self._show_policy = ExclusiveShowPolicy()
            return
        if isinstance(policy, (list, tuple)):
            self._show_policy = ChainShowPolicy(policy)
            return
        if callable(policy) and not hasattr(policy, "should_dismiss"):
            self._show_policy = CallableShowPolicy(policy)
            return
        self._show_policy = policy  # type: ignore[assignment]

    def show_policy(self) -> FlyoutShowPolicy:
        return self._show_policy

    def set_layer_stack(self, layer_stack: LayerStack | None) -> None:
        """Install the z-order layer stack used by ``ensure_overlay_stacking``.

        Pass ``None`` to restore the default two-layer stack (``base`` /
        ``context_menu``, matching the toolkit's historical hardcoded
        behavior).
        """
        self._layer_stack = layer_stack if layer_stack is not None else LayerStack()

    def layer_stack(self) -> LayerStack:
        return self._layer_stack

    def link(self, parent: ManagedFlyout, child: ManagedFlyout) -> None:
        """Declare ``child`` as part of ``parent``'s family.

        Hiding ``parent`` (via any path — outside click, ``close_all``,
        group-policy dismiss, anchor movement) also hides ``child``,
        recursively. Showing ``parent`` again (e.g. a pinned HUD's
        ``reposition()``, which re-enters ``request_show``) also calls
        ``child.reposition()`` if the child has one and is visible. A child
        can have at most one parent; linking it again replaces the previous
        parent link.
        """
        previous_parent = self._link_parent_of.get(child)
        if previous_parent is not None and previous_parent is not parent:
            self.unlink(previous_parent, child)
        self._links.setdefault(parent, set()).add(child)
        self._link_parent_of[child] = parent

    def unlink(self, parent: ManagedFlyout, child: ManagedFlyout) -> None:
        children = self._links.get(parent)
        if children is not None:
            children.discard(child)
            if not children:
                self._links.pop(parent, None)
        if self._link_parent_of.get(child) is parent:
            self._link_parent_of.pop(child, None)

    def linked_children(self, parent: ManagedFlyout) -> tuple[ManagedFlyout, ...]:
        return tuple(self._links.get(parent, ()))

    def _hide_with_family(self, flyout: ManagedFlyout) -> None:
        try:
            if flyout.isVisible():
                flyout.hide()
        except RuntimeError:
            self._registered_flyouts.discard(flyout)
            return
        except Exception:
            return
        for child in list(self._links.get(flyout, ())):
            self._hide_with_family(child)

    def _reposition_children(self, parent: ManagedFlyout) -> None:
        for child in list(self._links.get(parent, ())):
            try:
                if not child.isVisible():
                    continue
                reposition = getattr(child, "reposition", None)
                if callable(reposition):
                    reposition()
            except RuntimeError:
                self._registered_flyouts.discard(child)
            except Exception:
                continue

    def register_flyout(self, flyout: ManagedFlyout):
        if flyout not in self._registered_flyouts:
            self._registered_flyouts.add(flyout)
            self._registration_counter += 1
            self._registration_order[flyout] = self._registration_counter
            if isinstance(flyout, QWidget):
                host = getattr(flyout, "surface_host", None)
                if host is None:
                    host = self.host_for(flyout)
                    setattr(flyout, "surface_host", host)
                host.register_surface(flyout)
            try:
                destroyed = getattr(flyout, "destroyed", None)
                if destroyed is not None:
                    # Full teardown, not a partial discard: a destroyed
                    # flyout must also clear _active_flyout and the link
                    # maps, exactly like unregister_flyout() does — a bare
                    # _registered_flyouts.discard() leaves a stale active
                    # pointer and dead link entries behind.
                    destroyed.connect(lambda _obj=None, f=flyout: self.unregister_flyout(f))  # type: ignore[attr-defined]
            except Exception:
                pass

    def unregister_flyout(self, flyout: ManagedFlyout):
        self._registered_flyouts.discard(flyout)
        self._anchor_snapshots.pop(flyout, None)
        self._pending_anchor_snapshots.discard(id(flyout))
        self._registration_order.pop(flyout, None)
        host = getattr(flyout, "surface_host", None)
        if host is not None and shiboken6.isValid(host):  # type: ignore[attr-defined]  # PySide6-stubs gap
            try:
                host.unregister_surface(flyout)
            except RuntimeError:
                # Host/window already torn down by Qt teardown.
                pass
        if self._active_flyout is flyout:
            self._active_flyout = None
        for child in list(self._links.pop(flyout, ())):
            self._link_parent_of.pop(child, None)
        parent = self._link_parent_of.pop(flyout, None)
        if parent is not None:
            self.unlink(parent, flyout)

    def request_show(self, flyout: ManagedFlyout) -> bool:
        if flyout not in self._registered_flyouts:
            self.register_flyout(flyout)

        self._install_event_filter()

        surface_policy = self.policy_of(flyout)
        if surface_policy.kind in (
            SurfaceKind.TOAST,
            SurfaceKind.TOOLTIP,
        ) or (
            surface_policy.kind is SurfaceKind.OVERLAY and surface_policy.passthrough
        ):
            self.ensure_overlay_stacking(raised=flyout)
            self._reposition_children(flyout)
            return True

        if self._active_flyout is flyout and flyout.isVisible():
            self._schedule_anchor_snapshot(flyout)
            self.ensure_overlay_stacking(raised=flyout)
            self._reposition_children(flyout)
            return True

        # Pinned HUDs call show_aligned()/reposition() on every anchor move —
        # they must not dismiss unrelated open flyouts or steal "active" on
        # every one of those calls the way a real (user-triggered) flyout
        # opening should.
        if not self._is_pinned(flyout):
            policy = self._show_policy
            for registered in list(self._registered_flyouts):
                if registered is flyout:
                    continue
                try:
                    if not registered.isVisible():
                        continue
                    if policy.should_dismiss(flyout, registered):
                        if self.policy_of(registered).coexist or self.policy_of(flyout).coexist:
                            continue
                        self._hide_with_family(registered)
                except RuntimeError:
                    self._registered_flyouts.discard(registered)
                except Exception:
                    continue

            # Sequenced cycle (opt-in): after the dismissals above (which start
            # the siblings' close animations), if any is still closing, do not
            # start this show yet. The caller (show_aligned) bails on the False
            # return; the manager replays this show once the closing flyout is
            # fully hidden — one cycle closes before the next opens. This also
            # catches a sibling that was already closing before this call (e.g.
            # a popup context menu hidden on action-click, before its handler
            # ran) — its own popup fade is tracked too.
            if self.policy_of(flyout).wait_for_close_before_show:
                closing = self._closing_flyout(exclude=flyout)
                if closing is not None:
                    self._deferred_show = flyout
                    self._arm_deferred_flush(closing)
                    return False

            if policy.should_claim_active(flyout, self._active_flyout):
                self._active_flyout = flyout
            else:
                active = self._active_flyout
                if active is None:
                    self._active_flyout = flyout
                else:
                    try:
                        if not active.isVisible():
                            self._active_flyout = flyout
                    except RuntimeError:
                        self.unregister_flyout(active)
                        self._active_flyout = flyout

        self._schedule_anchor_snapshot(flyout)
        self.ensure_overlay_stacking(raised=flyout)
        self._reposition_children(flyout)
        return True

    # -- sequenced show cycles ------------------------------------------------

    @staticmethod
    def _flyout_is_closing(flyout) -> bool:
        """True while *flyout* is mid close animation.

        Covers both an in-window ``BaseFlyout`` hide fade
        (``_fade.hide_fade_in_progress``) and a popup-surface context menu's
        own fade-out (``_popup_fade_in_progress``) — the two use separate fade
        pipelines, so neither flag alone sees every closing flyout.
        """
        fade = getattr(flyout, "_fade", None)
        if fade is not None and getattr(fade, "hide_fade_in_progress", False):
            return True
        return bool(getattr(flyout, "_popup_fade_in_progress", False))

    def _closing_flyout(self, exclude=None):
        """First registered flyout still mid close animation (hide pending)."""
        for registered in list(self._registered_flyouts):
            if registered is exclude:
                continue
            try:
                if self._flyout_is_closing(registered):
                    return registered
            except RuntimeError:
                self._registered_flyouts.discard(registered)
            except Exception:
                continue
        return None

    def _arm_deferred_flush(self, closing) -> None:
        """Flush the deferred show once *closing* is fully hidden (or gone)."""
        if getattr(self, "_armed_closing", None) is closing:
            return
        self._armed_closing = closing
        # ``hidden`` (in-window fade end), ``aboutToHide`` (popup-menu fade
        # end) and ``destroyed`` (torn down before either) — connect whatever
        # the closing flyout offers.
        for signal_name in ("hidden", "aboutToHide", "destroyed"):
            sig = getattr(closing, signal_name, None)
            if sig is None:
                continue
            try:
                sig.connect(self._on_closing_done)
            except Exception:
                continue

    def _on_closing_done(self, *_args) -> None:
        self._armed_closing = None
        self._flush_deferred_shows()

    def _flush_deferred_shows(self) -> None:
        """Replay the deferred show once no flyout is still closing."""
        flyout = self._deferred_show
        if flyout is None:
            return
        closing = self._closing_flyout(exclude=flyout)
        if closing is not None:
            # Another fade still running — wait for its ``hidden`` too.
            self._arm_deferred_flush(closing)
            return
        self._deferred_show = None
        replay = getattr(flyout, "_last_show_kwargs", None)
        if not replay:
            return
        try:
            flyout.show_aligned(**replay)  # type: ignore[attr-defined]
        except Exception:
            logger.exception("deferred flyout show replay failed")

    def ensure_overlay_stacking(self, raised: ManagedFlyout | None = None) -> None:
        """Keep higher-layer flyouts above every lower-layer in-window flyout.

        Layer membership comes from ``self._layer_stack`` (see
        ``layer_stack.py``); by default only ``context_menu`` sits in a
        layer above ``base``. List open/refresh animations call
        ``raise_()`` on UnifiedFlyout; without this, a higher-layer flyout
        opened mid-animation would sink under a base-layer panel.
        """
        stack = self._layer_stack
        base_index = 0
        above_base: list[tuple[int, int, ManagedFlyout]] = []
        for registered in list(self._registered_flyouts):
            if registered is raised:
                continue
            try:
                if not registered.isVisible():
                    continue
            except RuntimeError:
                self._registered_flyouts.discard(registered)
                continue
            index = self._layer_index(registered)
            if index > base_index:
                # Registration order is the tie-break within a layer --
                # ``_registered_flyouts`` is a plain set, so its iteration
                # order alone is not stable across runs.
                order = self._registration_order.get(registered, 0)
                above_base.append((index, order, registered))
        above_base.sort(key=lambda triple: (triple[0], triple[1]))
        for _, _, item in above_base:
            try:
                raise_fn = getattr(item, "raise_", None)
                if callable(raise_fn):
                    # Use QWidget.raise_ to avoid re-entering ensure_overlay_stacking
                    # if the widget's raise_ is wrapped. ManagedFlyout is a
                    # structural Protocol (isVisible/hide only) so mypy can't
                    # see it's really QWidget-backed at runtime.
                    from PySide6.QtWidgets import QWidget

                    QWidget.raise_(item)  # type: ignore[arg-type]
            except RuntimeError:
                self._registered_flyouts.discard(item)
            except Exception:
                continue
        self._record_host_z_orders()

    def _record_host_z_orders(self, visible_only: bool = True) -> None:
        by_host: dict[int, tuple[SurfaceHost, list[ManagedFlyout]]] = {}
        for registered in list(self._registered_flyouts):
            host = getattr(registered, "surface_host", None)
            if host is None:
                continue
            entry = by_host.get(id(host))
            if entry is None:
                entry = (host, [])
                by_host[id(host)] = entry
            try:
                if registered.isVisible():
                    entry[1].append(registered)
            except RuntimeError:
                continue
        for host, items in by_host.values():
            items.sort(
                key=lambda f: (
                    self._layer_index(f),
                    self._registration_order.get(f, 0),
                )
            )
            host.record_z_order(items)

    def request_hide(self, flyout: ManagedFlyout):
        self._anchor_snapshots.pop(flyout, None)
        if self._active_flyout is flyout:
            self._active_flyout = None
        # Same recursion depth as _hide_with_family: hiding a parent hides
        # grandchildren too, not just direct children.
        for child in list(self._links.get(flyout, ())):
            self._hide_with_family(child)
        if not self._any_visible():
            self._remove_event_filter()

    def close_all(self, *, window: QWidget | None = None, passive: bool = False):
        target_window = window.window() if isinstance(window, QWidget) else window
        for flyout in list(self._registered_flyouts):
            try:
                if not flyout.isVisible():
                    continue
                if self.policy_of(flyout).kind in (
                    SurfaceKind.TOAST,
                    SurfaceKind.TOOLTIP,
                ):
                    continue
                if target_window is not None and isinstance(flyout, QWidget):
                    if flyout.window() is not target_window:
                        continue
                if passive and self._is_pinned(flyout):
                    continue
                self._request_dismiss_surface(flyout)
            except RuntimeError:
                self._registered_flyouts.discard(flyout)
            except Exception:
                continue
        if target_window is None:
            self._active_flyout = None
            self._anchor_snapshots.clear()
            self._pending_anchor_snapshots.clear()
            self._remove_event_filter()
        else:
            active = self._active_flyout
            if isinstance(active, QWidget):
                try:
                    if active.window() is target_window:
                        self._active_flyout = None
                except RuntimeError:
                    self._active_flyout = None
            if not self._any_visible():
                self._remove_event_filter()

    def _is_pinned(self, flyout: ManagedFlyout) -> bool:
        if bool(getattr(flyout, "pinned", False)):
            return True
        policy = getattr(flyout, "policy", None)
        return bool(policy.pinned) if isinstance(policy, SurfacePolicy) else False

    @staticmethod
    def _request_dismiss_surface(flyout) -> None:
        dismiss = getattr(flyout, "request_dismiss", None)
        if callable(dismiss):
            dismiss()
        else:
            flyout.hide()

    def _dismiss_passive(
        self,
        trigger: DismissTrigger | None = None,
        *,
        kinds: frozenset[SurfaceKind] | None = None,
        window: QWidget | None = None,
    ):
        """Close every dismissable (non-``pinned``) visible flyout."""
        any_dismissed = False
        for flyout in list(self._registered_flyouts):
            policy = self.policy_of(flyout)
            if policy.pinned:
                continue
            if kinds is not None and policy.kind not in kinds:
                continue
            if window is not None and isinstance(flyout, QWidget):
                try:
                    if flyout.window() is not window:
                        continue
                except RuntimeError:
                    self._registered_flyouts.discard(flyout)
                    continue
            if trigger is not None and trigger not in policy.dismiss_on:
                continue
            try:
                if flyout.isVisible():
                    self._request_dismiss_surface(flyout)
                    any_dismissed = True
            except RuntimeError:
                self._registered_flyouts.discard(flyout)
            except Exception:
                continue
        if self._active_flyout is not None and not self._is_pinned(self._active_flyout):
            active_policy = self.policy_of(self._active_flyout)
            if trigger is None or trigger in active_policy.dismiss_on:
                self._active_flyout = None
        if any_dismissed and not self._any_visible():
            self._remove_event_filter()

    def close_if_outside(self, global_pos: QPoint) -> bool:
        """Hide every visible flyout when ``global_pos`` is outside all of them.

        Returns True if a close was performed. Hosts can call this from their
        own mouse-press routing so flyouts stay in sync even when a parallel
        app-level closer only knows about a subset (e.g. UnifiedFlyout).
        """
        if self._contains_global(global_pos):
            return False
        if not self._any_visible():
            return False
        self.close_all()
        return True

    def is_flyout_active(self, flyout: ManagedFlyout) -> bool:
        if self._active_flyout is not flyout:
            return False
        try:
            return bool(flyout.isVisible())
        except RuntimeError:
            # C++ side gone without teardown: drop the stale pointer.
            self.unregister_flyout(flyout)
            return False

    def get_active_flyout(self) -> Optional[ManagedFlyout]:
        active = self._active_flyout
        if active is None:
            return None
        try:
            if active.isVisible():
                return active
        except RuntimeError:
            self.unregister_flyout(active)
        return None

    def eventFilter(self, obj, event):
        event_type = event.type()
        if event_type == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape and self._handle_escape_event():
                return True
            return False
        if event_type in (
            QEvent.Type.ApplicationDeactivate,
            QEvent.Type.WindowDeactivate,
        ):
            # Wayland flickers deactivate when closing in-window context menus.
            # Defer and only close if the app is still inactive.
            if getattr(self, "_deactivate_close_scheduled", False):
                return False
            self._deactivate_close_scheduled = True
            deactivated_window = None
            if event_type == QEvent.Type.WindowDeactivate and isinstance(obj, QWidget):
                try:
                    deactivated_window = obj.window()
                except RuntimeError:
                    deactivated_window = None

            def _maybe_close() -> None:
                self._deactivate_close_scheduled = False
                app = QApplication.instance()
                if isinstance(app, QApplication):
                    try:
                        from PySide6.QtCore import Qt

                        # Modal prompts (rename, etc.) deactivate the parent
                        # window while the app stays active. Wayland often
                        # reports activeWindow() is None during that handoff —
                        # closing here would dismiss UnifiedFlyout even though
                        # the host correctly keeps the list open.
                        if app.activeModalWidget() is not None:
                            return
                        if (
                            app.applicationState()
                            == Qt.ApplicationState.ApplicationActive
                        ):
                            self._dismiss_passive(
                                DismissTrigger.DEACTIVATE,
                                kinds=frozenset(
                                    {SurfaceKind.OVERLAY, SurfaceKind.MODAL_VEIL}
                                ),
                                window=deactivated_window,
                            )
                            return
                    except Exception:
                        pass
                self._dismiss_passive(DismissTrigger.DEACTIVATE)

            QTimer.singleShot(0, _maybe_close)
            return False

        if event_type in (
            QEvent.Type.Move,
            QEvent.Type.Resize,
            QEvent.Type.Hide,
            QEvent.Type.Show,
            QEvent.Type.ParentChange,
            QEvent.Type.LayoutRequest,
            QEvent.Type.WindowStateChange,
        ):
            self._close_flyouts_with_moved_anchors()
            self._notify_surface_geometry(obj, event_type)
            return False

        if event_type == QEvent.Type.Wheel:
            if self._active_flyout is not None and self._active_flyout.isVisible():
                try:
                    global_pos = event.globalPosition().toPoint()
                except AttributeError:
                    try:
                        global_pos = event.globalPos()
                    except AttributeError:
                        global_pos = None
                inside = self._is_inside_active_flyout(obj) or (
                    global_pos is not None and self._contains_global(global_pos)
                )
                if not inside:
                    self._dismiss_passive(DismissTrigger.WHEEL)
            return False

        if event_type == QEvent.Type.MouseButtonPress:
            # Right-press must not close flyouts here: context-menu hosts toggle
            # on the same gesture (press/release). Closing first makes the host
            # reopen a fresh menu, so the second right-click appears to do nothing.
            try:
                if event.button() == Qt.MouseButton.RightButton:
                    return False
            except Exception:
                pass
            try:
                global_pos = event.globalPosition().toPoint()
            except AttributeError:
                try:
                    global_pos = event.globalPos()
                except AttributeError:
                    global_pos = None

            active = self._active_flyout
            if (
                global_pos is not None
                and active is not None
                and active.isVisible()
                and not self._is_pinned(active)
            ):
                on_body = False
                on_anchor = False
                try:
                    contains = getattr(active, "contains_global", None)
                    on_body = bool(contains(global_pos)) if contains is not None else False
                except Exception:
                    on_body = False
                try:
                    trigger_hit = getattr(active, "trigger_contains_global", None)
                    on_anchor = (
                        bool(trigger_hit(global_pos)) if trigger_hit is not None else False
                    )
                except Exception:
                    on_anchor = False
                # Click on the trigger while the menu is open: dismiss, and
                # suppress the trigger's ensuing clicked→reopen for this gesture.
                # Use ONE suppress flag only. Setting both poisons the next
                # open: release consumes ``_suppress_next_click`` without
                # clearing ``_suppress_next_context_menu``, so the following
                # click is a no-op (File/Help CSD menus need two clicks).
                if on_anchor and not on_body and self.policy_of(active).allows_anchor_press():
                    is_context_menu = (
                        getattr(active, "flyout_group", None) == "context_menu"
                    )
                    for anchor in self._trigger_widgets(active):
                        try:
                            if is_context_menu:
                                setattr(anchor, "_suppress_next_context_menu", True)
                            else:
                                # Toggle buttons (font settings, interp combo, …)
                                setattr(anchor, "_suppress_next_click", True)
                        except Exception:
                            pass
                    try:
                        self._hide_with_family(active)
                    except Exception:
                        self.close_all()
                    return False

            if global_pos is not None and not self._contains_global(global_pos):
                self._dismiss_passive(DismissTrigger.OUTSIDE_PRESS)
        return False

    def _handle_escape_event(self) -> bool:
        app = QApplication.instance()
        if app is not None and isinstance(app, QApplication):
            modal = app.activeModalWidget()
            if modal is not None:
                return False
        candidates = []
        for flyout in list(self._registered_flyouts):
            try:
                if not flyout.isVisible():
                    continue
            except RuntimeError:
                self._registered_flyouts.discard(flyout)
                continue
            except Exception:
                continue
            if DismissTrigger.ESCAPE not in self.policy_of(flyout).dismiss_on:
                continue
            candidates.append(flyout)
        if not candidates:
            return False
        candidates.sort(
            key=lambda f: (
                self._layer_index(f),
                self._registration_order.get(f, 0),
            )
        )
        top = candidates[-1]
        focused = QApplication.focusWidget()
        focus_inside = False
        if isinstance(top, QWidget) and isinstance(focused, QWidget):
            try:
                focus_inside = focused is top or top.isAncestorOf(focused)
            except RuntimeError:
                focus_inside = False
        if not focus_inside and self._active_flyout is not top:
            return False
        handler = getattr(top, "handle_escape", None)
        if callable(handler):
            try:
                return bool(handler())
            except Exception:
                return False
        try:
            top.hide()
            return True
        except Exception:
            return False

    def _schedule_anchor_snapshot(self, flyout: ManagedFlyout) -> None:
        self._snapshot_anchor_geometry(flyout)
        key = id(flyout)
        if key in self._pending_anchor_snapshots:
            return
        self._pending_anchor_snapshots.add(key)
        host = getattr(flyout, "surface_host", None)
        callback = lambda: self._finish_anchor_snapshot(flyout, key)
        if host is not None:
            host.schedule_once(("anchor-snapshot", key), callback)
        else:
            QTimer.singleShot(0, callback)

    def _finish_anchor_snapshot(self, flyout: ManagedFlyout, key: int) -> None:
        self._pending_anchor_snapshots.discard(key)
        if flyout not in self._registered_flyouts:
            return
        try:
            if flyout.isVisible():
                self._snapshot_anchor_geometry(flyout)
        except RuntimeError:
            self.unregister_flyout(flyout)

    def _snapshot_anchor_geometry(self, flyout: ManagedFlyout) -> None:
        anchors = self._anchor_widgets(flyout)
        snapshots: list[tuple[QWidget, QRect]] = []
        for anchor in anchors:
            try:
                snapshots.append((anchor, self._global_rect(anchor)))
            except RuntimeError:
                continue
        if snapshots:
            self._anchor_snapshots[flyout] = tuple(snapshots)
        else:
            self._anchor_snapshots.pop(flyout, None)

    def _close_flyouts_with_moved_anchors(self) -> None:
        for flyout, snapshots in list(self._anchor_snapshots.items()):
            try:
                if not flyout.isVisible():
                    self._anchor_snapshots.pop(flyout, None)
                    continue
                if self._is_pinned(flyout):
                    # Pinned flyouts reposition instead of closing when their
                    # *own* anchor moves/resizes -- do it here (BaseFlyout.
                    # reposition() is a no-op if never shown/no longer
                    # visible/anchor gone) rather than requiring every
                    # pinned-flyout host to wire its own resize/move handler
                    # for this; hosts that already call reposition()
                    # themselves (e.g. InfoHUD/ZoomIndicator from their own
                    # resize paths) just get a harmless extra no-op call
                    # here. This event filter is installed app-wide (see
                    # _install_event_filter), so it fires on Move/Resize/etc.
                    # of *any* widget anywhere, not just this flyout's own
                    # anchors -- gate on the same snapshot-rect comparison
                    # the non-pinned branch below uses, or every unrelated
                    # layout event in the whole app would re-run this
                    # flyout's full positioning logic.
                    moved = any(
                        self._global_rect(anchor) != previous_rect
                        for anchor, previous_rect in snapshots
                    )
                    if moved:
                        reposition = getattr(flyout, "reposition", None)
                        if callable(reposition):
                            try:
                                reposition()
                            except RuntimeError:
                                self.unregister_flyout(flyout)
                                continue
                        # Refresh so an unmoving anchor doesn't keep
                        # comparing against the pre-move snapshot forever.
                        self._schedule_anchor_snapshot(flyout)
                    continue
                if not self.policy_of(flyout).allows_anchor_move():
                    # Host-owned shells (e.g. an assembled list picker that
                    # re-anchors itself on every refresh) must not be closed
                    # by anchor movement caused by unrelated layout reflows
                    # (a label becoming visible shifts the toolbar → the
                    # trigger combos move by a pixel). Refresh the snapshot
                    # so the same move is not re-detected on the next event;
                    # the shell repositions itself.
                    self._schedule_anchor_snapshot(flyout)
                    continue
                for anchor, previous_rect in snapshots:
                    if self._global_rect(anchor) != previous_rect:
                        self._hide_with_family(flyout)
                        break
            except RuntimeError:
                self.unregister_flyout(flyout)
            except Exception:
                continue

    def _anchor_widgets(self, flyout: ManagedFlyout) -> tuple[QWidget, ...]:
        getter = getattr(flyout, "anchor_widgets", None)
        if getter is not None:
            try:
                anchors = getter()
                return tuple(anchor for anchor in anchors if isinstance(anchor, QWidget))
            except Exception:
                return ()

        anchor = getattr(flyout, "_anchor_widget", None)
        return (anchor,) if isinstance(anchor, QWidget) else ()

    def _trigger_widgets(self, flyout: ManagedFlyout) -> tuple[QWidget, ...]:
        getter = getattr(flyout, "trigger_widgets", None)
        if getter is not None:
            try:
                widgets = getter()
                return tuple(w for w in widgets if isinstance(w, QWidget))
            except Exception:
                return ()
        return self._anchor_widgets(flyout)

    def _global_rect(self, widget: QWidget) -> QRect:
        return QRect(widget.mapToGlobal(QPoint(0, 0)), widget.size())

    def _is_inside_active_flyout(self, obj) -> bool:
        flyout = self._active_flyout
        if flyout is None or not isinstance(obj, QWidget):
            return False
        try:
            widget: QWidget | None = obj
            flyout_widget = flyout if isinstance(flyout, QWidget) else None
            if flyout_widget is None:
                return False
            while widget is not None:
                if widget is flyout_widget:
                    return True
                widget = widget.parentWidget()
        except RuntimeError:
            return False
        return False

    def _contains_global(self, global_pos) -> bool:
        for flyout in list(self._registered_flyouts):
            try:
                if not flyout.isVisible():
                    continue
                if self.policy_of(flyout).kind in (
                    SurfaceKind.TOAST,
                    SurfaceKind.TOOLTIP,
                ):
                    continue
                contains = getattr(flyout, "contains_global", None)
                if contains is not None and contains(global_pos):
                    return True
                anchor_contains = getattr(flyout, "anchor_contains_global", None)
                if anchor_contains is not None and anchor_contains(global_pos):
                    return True
            except RuntimeError:
                self._registered_flyouts.discard(flyout)
            except Exception:
                continue
        return False

    # -- canonical surface stacks (toasts) / geometry notifications ------

    def register_surface_stack(
        self,
        kind: SurfaceKind,
        *,
        parent_window: QWidget,
        anchor_getter: Callable[[], object | None],
        spacing_getter: Callable[[], int],
        alignment_getter: Callable[[], str] | None = None,
    ) -> int:
        """Register a surface stack and return its opaque layout token.

        ``alignment_getter`` resolves the stack's alignment on each layout:
        ``"anchor"`` (default) offsets from the anchor point by ``spacing``;
        ``"center"`` centres each visible surface horizontally in the parent
        window and centres the whole vertically stacked block in the parent.
        Unknown values fall back to ``"anchor"``.
        """
        self._surface_stack_counter += 1
        token = self._surface_stack_counter
        self._surface_stacks[token] = _SurfaceStack(
            kind=kind,
            parent_window=parent_window,
            host=self.host_for(parent_window),
            anchor_getter=anchor_getter,
            spacing_getter=spacing_getter,
            alignment_getter=alignment_getter,
        )
        return token

    def unregister_surface_stack(self, token: int) -> None:
        self._surface_stacks.pop(token, None)

    def layout_surface_stack(self, token: int) -> None:
        stack = self._surface_stacks.get(token)
        if stack is None:
            return
        parent = stack.parent_window
        if not isinstance(parent, QWidget):
            return
        try:
            if not shiboken6.isValid(parent):  # type: ignore[attr-defined]  # PySide6-stubs gap
                return
        except Exception:
            return
        anchor_point = QPoint(0, 0)
        anchor = stack.anchor_getter()
        if isinstance(anchor, QWidget):
            try:
                if shiboken6.isValid(anchor):  # type: ignore[attr-defined]  # PySide6-stubs gap
                    anchor_point = anchor.mapTo(parent, QPoint(0, 0))
            except RuntimeError:
                logger.debug("toast stack anchor vanished during map", exc_info=True)
        try:
            spacing = int(stack.spacing_getter())
        except Exception:
            spacing = 10
        alignment = "anchor"
        if stack.alignment_getter is not None:
            try:
                alignment = str(stack.alignment_getter())
            except Exception:
                alignment = "anchor"
        if alignment not in ("anchor", "center"):
            alignment = "anchor"
        surfaces: list[QWidget] = []
        for surface in list(self._registered_flyouts):
            if not isinstance(surface, QWidget):
                continue
            if getattr(surface, "_surface_stack_token", None) != token:
                continue
            try:
                if not shiboken6.isValid(surface):  # type: ignore[attr-defined]
                    self._registered_flyouts.discard(surface)
                    continue
                if not surface.isVisible():
                    continue
            except RuntimeError:
                self._registered_flyouts.discard(surface)
                continue
            surfaces.append(surface)
        surfaces.sort(key=lambda item: self._registration_order.get(item, 0))
        if alignment == "center":
            total_height = sum(s.height() for s in surfaces) + spacing * max(
                0, len(surfaces) - 1
            )
            at_y = max(0, (parent.height() - total_height) // 2)
            for surface in surfaces:
                try:
                    x = max(0, (parent.width() - surface.width()) // 2)
                    surface.setGeometry(
                        QRect(x, at_y, surface.width(), surface.height())
                    )
                    at_y += surface.height() + spacing
                except RuntimeError:
                    self._registered_flyouts.discard(surface)
        else:
            at_x = anchor_point.x() + spacing
            at_y = anchor_point.y() + spacing
            for surface in surfaces:
                try:
                    surface.setGeometry(
                        QRect(at_x, at_y, surface.width(), surface.height())
                    )
                    at_y += surface.height() + spacing
                except RuntimeError:
                    self._registered_flyouts.discard(surface)
        if surfaces:
            self.ensure_overlay_stacking()
            self._record_host_z_orders()

    def schedule_surface_stack(self, token: int) -> None:
        stack = self._surface_stacks.get(token)
        if stack is None:
            return
        stack.host.schedule_once(
            ("surface-stack", token),
            lambda: self.layout_surface_stack(token),
        )

    def _notify_surface_geometry(self, watched, event_type) -> None:
        for token, stack in list(self._surface_stacks.items()):
            anchor = None
            try:
                anchor = stack.anchor_getter()
            except Exception:
                anchor = None
            if watched is stack.parent_window or (
                isinstance(anchor, QWidget) and watched is anchor
            ):
                self.schedule_surface_stack(token)
        for surface in list(self._registered_flyouts):
            if not isinstance(surface, QWidget):
                continue
            handler = getattr(surface, "handle_host_geometry_event", None)
            if not callable(handler):
                continue
            try:
                if not surface.isVisible():
                    continue
            except RuntimeError:
                self._registered_flyouts.discard(surface)
                continue
            try:
                handler(watched, event_type)
            except RuntimeError:
                self._registered_flyouts.discard(surface)
            except Exception:
                continue

    def _any_visible(self) -> bool:
        for flyout in list(self._registered_flyouts):
            try:
                if flyout.isVisible():
                    return True
            except RuntimeError:
                self._registered_flyouts.discard(flyout)
        return False

    def _install_event_filter(self) -> None:
        if self._event_filter_installed:
            return
        app = QApplication.instance()
        if app is None:
            return
        app.installEventFilter(self)
        self._event_filter_installed = True

    def _remove_event_filter(self) -> None:
        if not self._event_filter_installed:
            return
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        self._event_filter_installed = False
