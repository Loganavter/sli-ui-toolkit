"""SurfaceHost — the per-window owner of canonical surface infrastructure.

One host exists per top-level window (resolved by :class:`SurfaceManager`).
It owns the single overlay-layer binding, the shared shadow/rounded-clip/fade/
focus-ring painting path, the single focus save/restore + navigation-section
bridge, the single focus-guard event filter, and the single deferred
callback scheduler used for anchor snapshots/repositions.
"""

# token-family: flyout

from __future__ import annotations

import logging
import traceback
from typing import Any, Callable, cast

import shiboken6
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QApplication as _QApp, QWidget

from sli_ui_toolkit.ui.in_window_surface import (
    clamp_surface_rect,
    create_shadow_surface,
    paint_shadowed_surface,
)
from sli_ui_toolkit.ui.managers.nav_rows import accepts_keyboard_focus
from sli_ui_toolkit.ui.widgets.buttons.layers.background import rounded_rect_path
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import (
    crisp_stroke_rect,
    scaled_radius,
)
from sli_ui_toolkit.ui.widgets.helpers.rounded_clip import RoundedClipEffect
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import resolve_token

from ._debug import _flyout_debug, _flyout_debug_enabled
from .fade import FlyoutFadeController
from .geometry import cursor_surface_rect
from .policy import SurfaceFocus

logger = logging.getLogger(__name__)


def _is_alive_and_enabled(widget: QWidget | None) -> bool:
    if widget is None:
        return False
    try:
        return bool(widget.isVisible() and widget.isEnabled())
    except RuntimeError:
        return False


def _is_flyout_widget(widget: QWidget | None) -> bool:
    """True when *widget* is a surface (so a hide must not steal its focus)."""
    if widget is None:
        return False
    try:
        from .surface import Surface

        if isinstance(widget, Surface):
            return True
    except Exception:
        pass
    return hasattr(widget, "flyout_manager") and hasattr(widget, "_focus_guard_installed")


def _is_toolkit_button(widget: QWidget | None) -> bool:
    if widget is None:
        return False
    try:
        from sli_ui_toolkit.ui.widgets.buttons.button import Button
    except Exception:
        return False
    return isinstance(widget, Button)


def _is_declared_flyout_sibling(widget: QWidget | None) -> bool:
    if widget is None:
        return False
    try:
        declared = getattr(widget, "flyout_focus_sibling", False)
        if callable(declared):
            return bool(declared())
        return bool(declared)
    except Exception:
        return False


def should_restore_host_focus(window, *, window_active_on_show: bool) -> bool:
    """Whether a hiding surface may re-assert focus on its host window.

    Permits a widget-level ``setFocus()`` only — never ``activateWindow()``:
    restore is allowed only when the host window is the app's active window
    right now *and* it was active when the surface opened.
    """
    try:
        if window is None or window.isActiveWindow():
            return False
        if QApplication.activeWindow() is not window:
            return False
        return bool(window_active_on_show)
    except Exception:
        return False


def first_focusable(widget: QWidget, *, reverse: bool = False) -> QWidget | None:
    children = widget.findChildren(QWidget)
    if reverse:
        children = list(reversed(children))
    for child in children:
        if accepts_keyboard_focus(child):
            has_focusable_child = any(
                accepts_keyboard_focus(c) for c in child.findChildren(QWidget)
            )
            if not has_focusable_child:
                return child
    return None


def nearest_focusable(widget: QWidget, ref_x: float | None = None) -> QWidget | None:
    children = [
        c
        for c in widget.findChildren(QWidget)
        if accepts_keyboard_focus(c)
        and not any(
            accepts_keyboard_focus(ch) for ch in c.findChildren(QWidget)
        )
    ]
    if not children:
        return None
    if ref_x is None:
        anchor = getattr(widget, "_anchor_widget", None)
        if anchor is not None:
            try:
                ref_x = anchor.mapToGlobal(anchor.rect().center()).x()
            except Exception:
                ref_x = None
    if ref_x is None:
        try:
            ref_x = widget.mapToGlobal(widget.rect().center()).x()
        except Exception:
            return children[len(children) // 2]
    try:
        return min(children, key=lambda w: abs(w.mapToGlobal(w.rect().center()).x() - ref_x))
    except Exception:
        return children[0]


def has_navigable_content(root: QWidget) -> bool:
    return any(accepts_keyboard_focus(child) for child in root.findChildren(QWidget))


class SurfaceHost(QObject):
    """One per top-level window: shared surface substrate owner."""

    def __init__(
        self,
        window: QWidget | None,
        manager,
        *,
        overlay_layer: object | None = None,
    ) -> None:
        super().__init__(window if isinstance(window, QObject) else None)
        self._window = window
        self._manager = manager
        self._overlay_layer = overlay_layer
        self._surfaces: list[object] = []
        self._z_order: list[object] = []
        self._focus_guarded: set[object] = set()
        self._focus_filter_installed = False
        self._pending_deferred: set[object] = set()

    # -- identity / overlay binding ---------------------------------------

    @property
    def window(self) -> QWidget | None:
        return self._window

    @property
    def host(self) -> QWidget | None:
        return self._window

    @property
    def overlay_layer(self) -> object | None:
        return self._overlay_layer

    def bind_overlay_layer(self, layer: object | None) -> None:
        if layer is not None and self._overlay_layer is None:
            self._overlay_layer = layer

    def register_surface(self, surface: object) -> None:
        if surface not in self._surfaces:
            self._surfaces.append(surface)

    def unregister_surface(self, surface: object) -> None:
        if surface in self._surfaces:
            self._surfaces.remove(surface)
        if surface in self._z_order:
            self._z_order.remove(surface)
        self.uninstall_focus_guard(surface)

    @property
    def surfaces(self) -> tuple[object, ...]:
        return tuple(self._surfaces)

    @property
    def z_order(self) -> tuple[object, ...]:
        """Bottom-to-top canonical z-order for this host's visible surfaces."""
        return tuple(self._z_order)

    def record_z_order(self, ordered: list) -> None:
        self._z_order = list(ordered)

    # -- overlay-layer delegation (same contract as host overlay layers) ---

    def anchor_rect(self, anchor: QWidget) -> QRect:
        layer = self._overlay_layer
        if layer is not None and hasattr(layer, "anchor_rect"):
            return layer.anchor_rect(anchor)
        parent = self._window
        if parent is not None:
            top_left = anchor.mapToGlobal(QPoint(0, 0)) - parent.mapToGlobal(
                QPoint(0, 0)
            )
            return QRect(top_left, anchor.size())
        return QRect(anchor.mapToGlobal(QPoint(0, 0)), anchor.size())

    def available_rect(self) -> QRect:
        layer = self._overlay_layer
        if layer is not None and hasattr(layer, "available_rect"):
            return layer.available_rect()
        if self._window is not None:
            return self._window.rect()
        from PySide6.QtGui import QGuiApplication

        screen = QGuiApplication.primaryScreen()
        return screen.availableGeometry() if screen is not None else QRect(0, 0, 1, 1)

    def clamp_rect(
        self,
        rect: QRect,
        margin: int = 8,
        *,
        allow_resize: bool = False,
        bounds: QRect | None = None,
    ) -> QRect:
        layer = self._overlay_layer
        if (
            not allow_resize
            and bounds is None
            and layer is not None
            and hasattr(layer, "clamp_rect")
        ):
            try:
                return layer.clamp_rect(rect, margin=margin)
            except TypeError:
                return layer.clamp_rect(rect)
        available = bounds if bounds is not None else self.available_rect()
        if margin:
            available = available.adjusted(margin, margin, -margin, -margin)
        return clamp_surface_rect(rect, available, allow_resize=allow_resize)

    def place_cursor_rect(
        self,
        cursor_global: QPoint,
        size: QSize,
        *,
        parent: QWidget,
        offset_x: int,
        offset_y: int,
        margin: int = 0,
        inset: int = 0,
        flip: bool = True,
    ) -> QRect:
        available = self.available_rect()
        if margin:
            available = available.adjusted(margin, margin, -margin, -margin)
        cursor_local = parent.mapFromGlobal(cursor_global)
        return cursor_surface_rect(
            cursor_local,
            size,
            available,
            offset_x=offset_x,
            offset_y=offset_y,
            inset=inset,
            flip=flip,
        )

    def contains_global(self, widget: QWidget, global_pos: QPoint) -> bool:
        layer = self._overlay_layer
        if layer is not None and hasattr(layer, "contains_global"):
            return bool(layer.contains_global(widget, global_pos))
        if widget is None or not widget.isVisible():
            return False
        return widget.rect().contains(widget.mapFromGlobal(global_pos))

    def place_rect_relative_to_anchor(
        self,
        surface: QWidget,
        anchor_widget: QWidget,
        size: QSize,
        *,
        position: str,
        offset: int,
    ) -> QRect:
        layer = self._overlay_layer
        if layer is not None and hasattr(layer, "place_rect_relative_to_anchor"):
            return layer.place_rect_relative_to_anchor(
                anchor_widget, size, position=position, offset=offset
            )
        from sli_ui_toolkit.ui.in_window_surface import place_surface_rect

        return place_surface_rect(
            surface,
            anchor_widget,
            size,
            position=position,
            offset=offset,
            margin=0,
            overlay_layer=layer,
        )

    # -- chrome / painting -------------------------------------------------

    def build_chrome(
        self,
        surface: QWidget,
        *,
        shadow_radius: int,
        container_object_name: str,
    ) -> tuple[Any, QWidget, Any]:
        main_layout, container, content_layout = create_shadow_surface(
            surface,
            shadow_radius=shadow_radius,
            container_object_name=container_object_name,
            content_margins=getattr(surface, "SURFACE_CONTENT_MARGINS", (4, 4, 4, 4)),
            content_spacing=int(getattr(surface, "SURFACE_CONTENT_SPACING", 4)),
        )
        container.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        clip = RoundedClipEffect(surface.content_radius_px(), container)  # type: ignore[attr-defined]
        container.setGraphicsEffect(clip)
        surface._container_clip = clip  # type: ignore[attr-defined]
        return main_layout, container, content_layout

    def paint_surface(self, surface: Any, event) -> None:
        """The single shadow / rounded-panel / focus-ring paint path."""
        if not bool(getattr(surface, "SURFACE_PANEL", True)):
            custom = getattr(surface, "paint_overlay_content", None)
            if callable(custom):
                painter = QPainter(surface)
                try:
                    custom(painter)
                finally:
                    painter.end()
            if bool(getattr(surface, "SURFACE_FOCUS_RING", True)):
                self.paint_focus_ring(surface)
            return
        fade = getattr(surface, "_fade", None)
        if fade is not None and fade.cache is not None and fade.opacity < 1.0:
            painter = QPainter(surface)
            painter.setOpacity(fade.opacity)
            painter.drawPixmap(0, 0, fade.cache)
            painter.end()
            return
        painter = QPainter(surface)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = surface.content_radius_px()
        chrome = bool(getattr(surface, "SURFACE_CHROME", True))
        geo = QRect(surface.container.geometry()) if chrome else surface.rect()
        if chrome:
            paint_shadowed_surface(
                painter,
                geo,
                shadow_radius=surface.SHADOW_RADIUS,
                corner_radius=radius,
                shadow_color=getattr(surface, "_shadow_color", None),
            )
        rect = QRectF(geo)
        stroke_rect = crisp_stroke_rect(rect, 1.0)
        r = radius
        path = rounded_rect_path(stroke_rect, (r, r, r, r))
        background = getattr(surface, "_background_brush", None) or QBrush(
            resolve_token(surface, "surface.background")
        )
        border = getattr(surface, "_border_color_override", None) or resolve_token(
            surface, getattr(surface, "BORDER_TOKEN", "flyout.border")
        )
        painter.setBrushOrigin(stroke_rect.topLeft())
        painter.setBrush(background)
        painter.setPen(QPen(border, 1))
        painter.drawPath(path)
        painter.end()
        if bool(getattr(surface, "SURFACE_FOCUS_RING", True)):
            self.paint_focus_ring(surface)

    def paint_focus_ring(self, surface: Any) -> None:
        import logging

        logger = logging.getLogger(__name__)
        if not (getattr(surface, "_keyboard_focus", False) and surface.hasFocus()):
            return
        override = getattr(surface, "_focus_ring_color", None)
        if override is not None:
            try:
                c = QColor(override) if not isinstance(override, QColor) else QColor(override)
                if not c.isValid():
                    raise ValueError("invalid override color")
            except Exception:
                logger.warning(
                    "BaseFlyout: invalid focus ring override color", exc_info=True
                )
                c = QColor(resolve_token(surface, "accent"))
        else:
            c = QColor(resolve_token(surface, "accent"))
            try:
                c.setAlpha(220)
            except Exception:
                pass
        from sli_ui_toolkit.ui.managers.ui_scale import UiScale as _US

        factor = _US.get_instance().factor()
        thickness = max(1.0, 2.0 * factor)
        if getattr(surface, "_focus_ring_base_width", 2) != 2:
            thickness = float(int(getattr(surface, "_focus_ring_width", 2)))
        w = thickness
        p = QPainter(surface)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(c, w))
        p.setBrush(Qt.BrushStyle.NoBrush)
        radius = surface.content_radius_px()
        try:
            geom = surface.container.geometry()
            p.drawRoundedRect(crisp_stroke_rect(QRectF(geom), w), radius, radius)
        except Exception:
            p.drawRoundedRect(
                crisp_stroke_rect(QRectF(surface.rect()), w), radius, radius
            )
        p.end()

    # -- fade pipeline ownership ------------------------------------------

    def new_fade_controller(self) -> FlyoutFadeController:
        return FlyoutFadeController()

    def capture_fade(self, surface: Any) -> None:
        surface._fade.capture(surface)

    def set_fade_opacity(self, surface: Any, value: float) -> None:
        surface._fade.set_opacity(surface, value)

    def clear_fade(self, surface: Any) -> None:
        surface._fade.clear()

    def cancel_fade(self, surface: Any) -> None:
        surface._fade.cancel(surface)

    def start_hide_fade(self, surface: Any, *, on_finished: Callable[[], None], show_animation) -> None:
        surface._fade.start_hide_fade(
            surface, on_finished=on_finished, show_animation=show_animation
        )

    # -- deferred scheduling ----------------------------------------------

    def schedule_once(self, key: object, callback: Callable[[], None]) -> None:
        if key in self._pending_deferred:
            return
        self._pending_deferred.add(key)

        def _run() -> None:
            self._pending_deferred.discard(key)
            try:
                callback()
            except RuntimeError:
                pass

        QTimer.singleShot(0, _run)

    # -- focus guard filter ------------------------------------------------

    def install_focus_guard(self, surface: Any) -> None:
        self._focus_guarded.add(surface)
        surface._focus_guard_installed = True
        if not self._focus_filter_installed:
            app = QApplication.instance()
            if app is not None:
                app.installEventFilter(self)
            self._focus_filter_installed = True

    def uninstall_focus_guard(self, surface: Any) -> None:
        self._focus_guarded.discard(surface)
        surface._focus_guard_installed = False
        if not self._focus_guarded and self._focus_filter_installed:
            self._focus_filter_installed = False
            if not shiboken6.isValid(self):  # type: ignore[attr-defined]  # PySide6-stubs gap
                return
            app = QApplication.instance()
            if app is not None:
                app.removeEventFilter(self)

    def eventFilter(self, obj, event):  # noqa: N802 — Qt API
        if event.type() == QEvent.Type.FocusIn:
            for surface in list(self._focus_guarded):
                if self.focus_guard_filter(surface, obj, event):
                    return True
        return False

    def focus_guard_filter(self, surface: Any, obj, event) -> bool:
        if (
            getattr(surface, "_focus_guard_installed", False)
            and not getattr(getattr(surface, "_fade", None), "hide_fade_in_progress", False)
            and event.type() == QEvent.Type.FocusIn
            and obj is not surface
            and isinstance(obj, QWidget)
            and not surface.isAncestorOf(obj)
            and hasattr(surface, "_grab_focus_target")
            and surface._grab_focus_target is not None
        ):
            target = surface._grab_focus_target
            if shiboken6.isValid(target):  # type: ignore[attr-defined]  # PySide6-stubs gap
                if (
                    getattr(surface, "_focus_redirecting", False)
                    or not surface.isVisible()
                    or not target.isVisible()
                    or not target.isEnabled()
                ):
                    if not surface.isVisible():
                        surface._grab_focus_target = None
                    return False
                surface._focus_redirecting = True
                try:
                    try:
                        _caller = "".join(traceback.format_stack()[-5:-3])
                    except Exception:
                        _caller = ""
                    _flyout_debug(
                        "[flyout-nav] focus guard: redirecting FocusIn(%s id=%s objName=%s) back to %s id=%s (flyout id=%s hide_fade=%s) caller=%s",
                        type(obj).__name__,
                        id(obj),
                        obj.objectName(),
                        type(target).__name__,
                        id(target),
                        id(surface),
                        getattr(getattr(surface, "_fade", None), "hide_fade_in_progress", False),
                        _caller.strip(),
                    )
                    target.setFocus(surface._grab_focus_reason)
                finally:
                    surface._focus_redirecting = False
                return True
        return False

    # -- focus save / restore ---------------------------------------------

    def grab_focus(self, surface: Any) -> None:
        policy = getattr(surface, "policy", None)
        if getattr(policy, "focus", None) is SurfaceFocus.GRAB_SELF:
            anchor_kbd = getattr(surface, "_anchor_keyboard_focus", False)
            reason = (
                Qt.FocusReason.OtherFocusReason
                if anchor_kbd
                else Qt.FocusReason.MouseFocusReason
            )
            surface._weakened_focus_ancestors = []
            surface.setFocus(reason)
            surface._grab_focus_target = None
            surface._grab_focus_reason = reason
            return
        surface._weakened_focus_ancestors = []
        anchor_kbd = getattr(surface, "_anchor_keyboard_focus", False)
        w = surface.parentWidget()
        chain = []
        while w is not None:
            chain.append(f"{type(w).__name__}({w.focusPolicy().name},win={w.isWindow()})")
            if w.focusPolicy() == Qt.FocusPolicy.StrongFocus:
                surface._weakened_focus_ancestors.append((w, w.focusPolicy()))
                w.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            w = w.parentWidget()
        _flyout_debug("[flyout-nav] _grab_focus parent chain: %s", " → ".join(chain))
        if getattr(surface, "_nearest_focus", False):
            target = nearest_focusable(surface)
        else:
            target = first_focusable(surface)
        reason = (
            Qt.FocusReason.OtherFocusReason
            if anchor_kbd
            else Qt.FocusReason.MouseFocusReason
        )
        if target is not None:
            _flyout_debug(
                "[flyout-nav] _grab_focus calling setFocus(%s) on %s parent=%s",
                reason.name,
                type(target).__name__,
                type(target.parentWidget()).__name__ if target.parentWidget() else None,
            )
            target.setFocus(reason)
        else:
            surface.setFocus(reason)
        surface._grab_focus_target = target
        surface._grab_focus_reason = reason
        _flyout_debug(
            "[flyout-nav] _grab_focus weakened=%d/%s target=%s reason=%s anchor_kbd=%s",
            len(surface._weakened_focus_ancestors),
            ",".join(type(w).__name__ for w, _ in surface._weakened_focus_ancestors),
            f"{type(target).__name__}({target.objectName()})" if target else "self",
            reason.name,
            anchor_kbd,
        )

    def restore_focus_policies(self, surface: Any) -> None:
        policy = getattr(surface, "policy", None)
        weakened = getattr(surface, "_weakened_focus_ancestors", None)
        if getattr(policy, "focus", None) is SurfaceFocus.NONE:
            if weakened:
                for w, policy_value in weakened:
                    w.setFocusPolicy(policy_value)
                weakened.clear()
            return
        if weakened is None:
            _flyout_debug("[flyout-nav] _restore_focus_policies: no weakened list (preview)")
        else:
            for w, policy in weakened:
                w.setFocusPolicy(policy)
            weakened.clear()
        anchor = getattr(surface, "_anchor_widget", None)
        prev = getattr(surface, "_previous_focus_widget", None)
        target = anchor if _is_alive_and_enabled(anchor) else prev
        actual_before = QApplication.focusWidget()
        _flyout_debug(
            "[flyout-nav] _restore_focus_policies: anchor=%s prev=%s target=%s actual_before=%s",
            type(anchor).__name__ if anchor else None,
            type(prev).__name__ if prev else None,
            type(target).__name__ if target else None,
            type(actual_before).__name__ if actual_before else None,
        )
        if (
            actual_before is not None
            and actual_before is not target
            and not surface.isAncestorOf(actual_before)
            and actual_before is not anchor
            and _is_alive_and_enabled(actual_before)
        ):
            if _is_flyout_widget(actual_before):
                _flyout_debug(
                    "[flyout-nav] _restore_focus_policies: skip — focus already on flyout %s",
                    type(actual_before).__name__,
                )
                return
            if _is_declared_flyout_sibling(actual_before):
                _flyout_debug(
                    "[flyout-nav] _restore_focus_policies: skip — focus already on declared sibling %s",
                    type(actual_before).__name__,
                )
                return
            try:
                from sli_ui_toolkit.managers import NavigationManager as _NMR

                _nav = _NMR.get_instance()
                _anchor_owns = any(
                    spec.owns(anchor)
                    for _, spec in _nav._sections
                    if isinstance(anchor, QWidget)
                )
                _before_owns_same = False
                for _owner, _spec in _nav._sections:
                    if (
                        isinstance(actual_before, QWidget)
                        and isinstance(anchor, QWidget)
                        and _spec.owns(actual_before)
                        and (_anchor_owns and _spec.owns(anchor))
                    ):
                        _before_owns_same = True
                        break
                if _before_owns_same:
                    _flyout_debug(
                        "[flyout-nav] _restore_focus_policies: skip — focus already on sibling %s (same section)",
                        type(actual_before).__name__,
                    )
                    return
                if isinstance(actual_before, QWidget) and isinstance(anchor, QWidget):
                    if actual_before.window() is not anchor.window() or type(actual_before).__name__ in ("CustomTitleBar",):
                        pass
                    elif _before_owns_same:
                        return
            except Exception:
                if _is_toolkit_button(actual_before):
                    _flyout_debug(
                        "[flyout-nav] _restore_focus_policies: skip — focus already on sibling %s",
                        type(actual_before).__name__,
                    )
                    return
        if target is not None and _is_alive_and_enabled(target):
            from .lifecycle import _restore_focus_reason

            restore_reason, kbd_input = _restore_focus_reason()
            target_reason = getattr(target, "_last_focus_reason", None)
            target_kb = getattr(target, "_keyboard_focus", None)
            _flyout_debug(
                "[flyout-nav] _restore_focus_policies: restore_reason=%s "
                "anchor_reason=%s anchor_kb=%s kbd_input=%s",
                restore_reason.name,
                target_reason.name if target_reason is not None else "None",
                target_kb,
                kbd_input,
            )
            target.setFocus(restore_reason)
            actual_after = QApplication.focusWidget()
            _flyout_debug(
                "[flyout-nav] _restore_focus_policies: setFocus → actual_after=%s",
                type(actual_after).__name__ if actual_after else None,
            )

    def register_nav_section(self, surface: Any) -> None:
        """Push the surface's canonical navigation layer (no focus change).

        The surface itself decides focus through ``grab_focus``; pushing with
        empty regions first keeps preview/no-focus surfaces from stealing
        focus while the layer still owns arrow/Escape routing immediately.
        """
        from sli_ui_toolkit.ui.managers.navigation_model import (
            NavigationNode,
            widget_inside_node,
        )
        from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager

        if getattr(surface, "_skip_nav_register", False):
            return
        manager = NavigationManager.get_instance()
        existing = getattr(surface, "_navigation_layer", None)
        if existing is not None and any(
            layer is existing for layer in manager._navigation_layers
        ):
            surface._nav_section_registered = True
            return
        kind_fn = getattr(surface, "_navigation_layer_kind", None)
        kind = kind_fn() if callable(kind_fn) else "popup"
        opener_fn = getattr(surface, "_navigation_layer_opener", None)
        opener = opener_fn() if callable(opener_fn) else None
        close_fn = getattr(surface, "_navigation_layer_on_close", None)
        on_close = close_fn() if callable(close_fn) else None
        regions_fn = getattr(surface, "_navigation_layer_regions", None)
        regions = tuple(regions_fn()) if callable(regions_fn) else ()
        node = NavigationNode(
            surface,
            kind,
            regions=(),
            opener=opener,
            on_close=on_close,
        )
        manager.push_layer(node)
        node.regions = regions
        focused = QApplication.focusWidget()
        if isinstance(focused, QWidget) and widget_inside_node(node, focused):
            node.active_focus = focused
        surface._navigation_layer = node
        surface._nav_section_registered = True
        window = surface.window()
        if window is not None and getattr(surface, "_skip_focus_grab", False):
            window.setFocusProxy(surface)
        _flyout_debug("[flyout-nav] registered %s", type(surface).__name__)

    def unregister_nav_section(self, surface: Any) -> None:
        if getattr(surface, "_nav_section_registered", False):
            from sli_ui_toolkit.ui.managers.navigation_manager import (
                NavigationManager,
            )

            window = surface.window()
            if (
                window is not None
                and window.focusProxy() is surface
                and getattr(surface, "_skip_focus_grab", False)
            ):
                window.setFocusProxy(None)
            node = getattr(surface, "_navigation_layer", None)
            if node is not None:
                manager = NavigationManager.get_instance()
                focused = QApplication.focusWidget()
                callback = node.on_close
                node.on_close = None
                try:
                    manager.pop_layer(node)
                finally:
                    node.on_close = callback
                if (
                    isinstance(focused, QWidget)
                    and shiboken6.isValid(focused)  # type: ignore[attr-defined]
                    and focused is not surface
                    and not surface.isAncestorOf(focused)
                    and focused.isVisible()
                ):
                    try:
                        focused.setFocus(manager.current_focus_reason())
                    except RuntimeError:
                        logger.debug(
                            "navigation layer focus restore skipped", exc_info=True
                        )
                surface._navigation_layer = None
            surface._nav_section_registered = False
            _flyout_debug("[flyout-nav] unregistered %s", type(surface).__name__)

    def focus_first_child(self, surface: Any, ref_x: float | None = None) -> bool:
        if getattr(surface, "_nearest_focus", False):
            target = nearest_focusable(surface, ref_x)
        else:
            target = first_focusable(surface)
        if target is None:
            return False
        target.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    def focus_last_child(self, surface: Any, ref_x: float | None = None) -> bool:
        if getattr(surface, "_nearest_focus", False):
            target = nearest_focusable(surface, ref_x)
        else:
            target = first_focusable(surface, reverse=True)
        if target is None:
            return False
        target.setFocus(Qt.FocusReason.OtherFocusReason)
        return True


__all__ = [
    "SurfaceHost",
    "first_focusable",
    "has_navigable_content",
    "nearest_focusable",
    "should_restore_host_focus",
]
