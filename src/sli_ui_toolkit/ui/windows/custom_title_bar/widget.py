"""CustomTitleBar — the window title bar (thin facade).

The class keeps the signals, sizing constants, construction, and the
bar-level wiring (corner mask, flyout sweep, drag). The window-control
buttons are a real self-contained child widget (``WindowControlsCluster``
in ``window_controls.py``) owning its own state; zones/balance live in
``zones.py``, drag in ``drag.py``, fill/paint in ``appearance.py``.
"""

from __future__ import annotations

import shiboken6

from typing import Any

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QSizePolicy,
    QSpacerItem,
    QWidget,
)

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_metrics import connect_weak_slot, AXIS_FONT, AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_FONT, AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.ui.widgets.atomic.image_label import ImageLabel
from sli_ui_toolkit.ui.widgets.buttons import Button
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import TokenOverrideMixin
from sli_ui_toolkit.ui.widgets.text import Text
from sli_ui_toolkit.ui.windows.window_controls import WindowControlsHandle

from .appearance import _TitleBarAppearanceApi
from .drag import _TitleBarDragApi
from .window_controls import WindowControlsCluster
from .zones import (
    TitleAlign,
    _ensure_titlebar_label_variant,
    _zone_host,
    _TitleBarLayoutApi,
)


class _LayoutBalanceSpacer:
    """Layout-native fixed-width pad for the centered-title balance.

    The old chrome used zero-width QWidget spacers (``_left_balance`` /
    ``_balance_spacer``) purely to reserve width in the stretch pair. A
    QSpacerItem carries the same fixed width as a layout item with no
    QWidget, no paint and no event surface, so the bar owns two fewer
    visual-only children while ``_sync_balance_spacer`` and the geometry
    tests keep the same ``width()`` / ``setFixedWidth()`` call shape.
    """

    __slots__ = ("_item",)

    def __init__(self, item: QSpacerItem) -> None:
        self._item = item

    def width(self) -> int:
        return self._item.sizeHint().width()

    def setFixedWidth(self, width: int) -> None:
        self._item.changeSize(
            int(width), 0, QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )


class CustomTitleBar(
    _TitleBarLayoutApi,
    _TitleBarDragApi,
    _TitleBarAppearanceApi,
    TokenOverrideMixin,
    QWidget,
):
    """Window title bar. Mixins precede ``QWidget`` so their overrides
    (``resizeEvent``/``showEvent``/``paintEvent``/``changeEvent``/
    ``eventFilter``/mouse handlers) win the MRO; ``super()`` inside them
    still resolves to QWidget's own methods."""

    minimize_requested = Signal()
    maximize_toggle_requested = Signal()
    close_requested = Signal()

    HEIGHT = 36
    BUTTON_WIDTH = 46
    ICON_SIZE = 16
    APP_ICON_SLOT = 28
    CORNER_RADIUS = 10

    def __init__(
        self,
        parent: QWidget | None = None,
        title: str = "",
        icon: QIcon | None = None,
        minimize_icon: Any = None,
        maximize_icon: Any = None,
        restore_icon: Any = None,
        close_icon: Any = None,
        show_minimize: bool = True,
        show_maximize: bool = True,
        show_close: bool = True,
        defer_close_click: Any = None,
        bg_color: QColor | str | None = None,
        text_color: QColor | str | None = None,
    ):
        super().__init__(parent)
        self._defer_close_click = defer_close_click
        self._bg_color_override = QColor(bg_color) if bg_color is not None else None
        _ensure_titlebar_label_variant()
        self.setObjectName("CustomTitleBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        # Never steal keyboard focus on mouse drag — the bar is a window-
        # chrome handle, not a navigation target.  The buttons inside remain
        # StrongFocus and are reached via NavigationManager (Up from tab strip
        # -> focus_first_button).  Clicking the empty drag surface must keep
        # the previously focused widget (canvas, toolbar, etc.) so that
        # Ctrl+drag to move the window does not leave the focus ring on the
        # title bar's first button.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._maximize_icon = maximize_icon
        self._restore_icon = restore_icon
        self._app_icon_label: ImageLabel | None = None
        self._target_window: QWidget | None = None
        # (signal, slot) pairs installed by attach_window — kept so a
        # re-attach (or destroy) can disconnect exactly our slots.
        self._window_slots: list = []
        self._drag_start_global = None
        self._drag_enabled = True
        self._drag_exclusions: set[int] = set()
        self._title_align: TitleAlign = "center"
        self._title_visible = True
        self._balance_resync_scheduled = False
        self._buttons_relayout_scheduled = False
        self._theme_manager = ThemeManager.get_instance()
        connect_weak_slot(self._theme_manager.theme_changed, self, "_on_theme_changed")

        self._scale = UiScale.get_instance()
        # The ``on_scale_changed`` handler lives in the layout mixin
        # (zones.py) and keeps its raw-signal signature; adapt the bus
        # payload to it here. Font is on the axes because the zone balance
        # re-runs after the centered title Text re-derives its font.
        connect_ui_metrics(
            self, self._on_metrics_changed, axes=frozenset({AXIS_FONT, AXIS_SCALE})
        )
        self._design_height = int(self.HEIGHT)
        self._design_button_width = int(self.BUTTON_WIDTH)
        self._design_icon_slot = int(self.APP_ICON_SLOT)
        self.setFixedHeight(scaled_px(self._design_height))

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

        # Leading chrome stays flush-left. Balance pads sit *inside* the
        # stretch pair so title centering does not shove File/Help when the
        # menu strip width changes (e.g. language switch). The pads are
        # QSpacerItem layout items, not QWidget children.
        # [leading][left_balance][stretch][center][stretch][trailing][right_balance][buttons]
        self._leading_host = _zone_host(self)
        self._layout.addWidget(self._leading_host)

        # Legacy QWidget balance spacers replaced by layout items; the shim
        # keeps the width()/setFixedWidth() call shape used by zones.py.
        self._left_balance_item = QSpacerItem(
            0, 0, QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self._left_balance = _LayoutBalanceSpacer(  # type: ignore[assignment]
            self._left_balance_item
        )
        self._layout.addSpacerItem(self._left_balance_item)

        self._layout.addStretch(1)

        self._center_host = _zone_host(self)
        self._center_host.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        center_layout = self._center_host.layout()
        assert center_layout is not None
        self._title_label = Text(
            title,
            mode="plain",
            variant="titlebar",
            color=QColor(text_color) if text_color is not None else None,
            alignment=Qt.AlignmentFlag.AlignCenter,
            parent=self._center_host,
        )
        self._title_label.setObjectName("CustomTitleBarTitle")
        self._title_label.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )
        center_layout.addWidget(self._title_label)
        self._layout.addWidget(self._center_host)

        self._layout.addStretch(1)

        self._trailing_host = _zone_host(self)
        self._layout.addWidget(self._trailing_host)

        self._balance_spacer_item = QSpacerItem(
            0, 0, QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self._balance_spacer = _LayoutBalanceSpacer(  # type: ignore[assignment]
            self._balance_spacer_item
        )
        self._layout.addSpacerItem(self._balance_spacer_item)

        self._controls = WindowControlsCluster(
            self,
            minimize_icon=minimize_icon,
            maximize_icon=maximize_icon,
            restore_icon=restore_icon,
            close_icon=close_icon,
            show_minimize=show_minimize,
            show_maximize=show_maximize,
            show_close=show_close,
            defer_close_click=defer_close_click,
            design_button_width=self._design_button_width,
            design_height=self._design_height,
            icon_size=self.ICON_SIZE,
            corner_radius=self.CORNER_RADIUS,
        )
        self._controls.minimize_requested.connect(self.minimize_requested.emit)
        self._controls.maximize_toggle_requested.connect(
            self.maximize_toggle_requested.emit
        )
        self._controls.close_requested.connect(self.close_requested.emit)
        for btn in self._controls.buttons():
            self.register_drag_exclusion(btn)

        self._layout.addWidget(self._controls)
        self._controls_handle = self._controls.handle()
        self._apply_title_alignment()
        self._sync_balance_spacer()
        # Install on QApplication so we intercept key events targeting child
        # widgets (event filters only see events for the object they are
        # installed on, not descendants).
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
            # Ensure filter is removed before C++ object is destroyed —
            # otherwise QApplication still dispatches to a deleted wrapper
            # during shutdown (see crash log with super().eventFilter on
            # deleted QObject -> segfault).
            try:
                self.destroyed.connect(self._remove_app_event_filter)
                # Also drop before app teardown — destroyed alone fires too
                # late: Qt already started delivering a posted event with a
                # deleted target, and getWrapperForQObject crashes before
                # Python even enters eventFilter.
                app.aboutToQuit.connect(self._remove_app_event_filter)
            except Exception:
                pass

        if icon is not None:
            self.set_icon(icon)

    def window_controls(self) -> WindowControlsHandle:
        return self._controls_handle

    def _on_metrics_changed(self) -> None:
        """Bus adapter: the mixin's handler takes the raw factor argument."""
        self.on_scale_changed(self._scale.factor())

    # -- keyboard focus helpers --------------------------------------------

    def _focusable_buttons(self) -> list[QWidget]:
        """Visible, enabled, StrongFocus children sorted by on-screen x.

        findChildren() order reflects construction/reparent order, not
        layout position -- a button parented before being grouped into a
        sub-container can land anywhere in the QObject child list
        regardless of where it actually renders, which would make
        focus_first_button()/focus_last_button() land on the wrong end.
        """
        buttons: list[QWidget] = []
        for child in self.findChildren(QWidget):
            if (
                child.isVisible()
                and child.isEnabled()
                and child.focusPolicy() == Qt.FocusPolicy.StrongFocus
                and self.isAncestorOf(child)
                and child is not self
            ):
                buttons.append(child)
        return sorted(buttons, key=lambda w: w.mapToGlobal(w.rect().center()).x())

    def _set_child_focus(self, child: QWidget, reason: Qt.FocusReason | None = None) -> None:
        """Set keyboard focus on *child* via ``setFocusProxy``.

        Qt's focus chain normally redirects ``setFocus()`` on a child
        widget to a StrongFocus ancestor.  ``setFocusProxy`` bypasses
        this by making the child the effective focus target when the
        title bar receives focus.
        """
        if reason is None:
            try:
                from sli_ui_toolkit.ui.managers.nav_graph import focus_reason

                reason = focus_reason()
            except Exception:
                reason = Qt.FocusReason.OtherFocusReason
        self.setFocusProxy(child)
        self.setFocus(reason)
        # Clearing the proxy takes None; the stubs only declare the QWidget overload.
        self.setFocusProxy(None)  # type: ignore[arg-type]

    def focus_first_button(self, reason: Qt.FocusReason | None = None) -> bool:
        """Focus the first focusable button in the title bar."""
        buttons = self._focusable_buttons()
        if buttons:
            self._set_child_focus(buttons[0], reason=reason)
            return True
        return False

    def focus_last_button(self, reason: Qt.FocusReason | None = None) -> bool:
        """Focus the last focusable button in the title bar."""
        buttons = self._focusable_buttons()
        if buttons:
            self._set_child_focus(buttons[-1], reason=reason)
            return True
        return False

    def focus_nearest_button(self, ref_x: float, reason: Qt.FocusReason | None = None) -> bool:
        """Focus whichever button sits closest to global x ``ref_x``.

        Used for a keyboard-driven cross-section handoff (e.g. Up from the
        tab strip) so focus lands near where the user actually was instead
        of always snapping to the leftmost/rightmost button.
        """
        buttons = self._focusable_buttons()
        if not buttons:
            return False
        target = min(
            buttons,
            key=lambda w: abs(w.mapToGlobal(w.rect().center()).x() - ref_x),
        )
        self._set_child_focus(target, reason=reason)
        return True

    def _remove_app_event_filter(self) -> None:
        try:
            app = QApplication.instance()
            if app is not None:
                app.removeEventFilter(self)
        except Exception:
            pass
        # Also detach from target window if still alive
        try:
            w = getattr(self, "_target_window", None)
            if w is not None and shiboken6.isValid(w):  # type: ignore[attr-defined]
                w.removeEventFilter(self)
        except Exception:
            pass

    def attach_window(self, window: QWidget) -> None:
        """Wire the controls cluster + this bar to a real window.

        Idempotent: re-attaching the same window only refreshes state
        (re-connecting would stack duplicate slots and install the event
        filter twice, double-firing every window event). Attaching a
        different window first detaches the previous one. When the target
        is destroyed the bar unpins it (``_target_window`` → None) so
        later calls cannot touch a dead C++ object.
        """
        if self._target_window is window:
            self._controls.refresh_window_state(window)
            return
        if self._target_window is not None:
            self._detach_window()
        self._target_window = window
        minimize_slot = lambda: window.showMinimized()
        maximize_slot = lambda: self._toggle_maximize(window)
        close_slot = window.close
        self._controls.minimize_requested.connect(minimize_slot)
        self._controls.maximize_toggle_requested.connect(maximize_slot)
        self.close_requested.connect(close_slot)
        self._window_slots = [
            (self._controls.minimize_requested, minimize_slot),
            (self._controls.maximize_toggle_requested, maximize_slot),
            (self.close_requested, close_slot),
        ]
        window.installEventFilter(self)
        # Auto-detach when window is destroyed
        try:
            window.destroyed.connect(self._on_target_window_destroyed)
        except Exception:
            pass
        self._controls.refresh_window_state(window)

    def _detach_window(self) -> None:
        """Undo ``attach_window`` wiring (the re-attach path)."""
        for signal, slot in list(getattr(self, "_window_slots", ())):
            try:
                signal.disconnect(slot)
            except Exception:
                pass
        self._window_slots = []
        old = self._target_window
        self._target_window = None
        if old is not None:
            try:
                # stubs gap: shiboken6.isValid missing from PySide6-stubs
                if shiboken6.isValid(old):  # type: ignore[attr-defined]
                    old.removeEventFilter(self)
                    try:
                        old.destroyed.disconnect(self._on_target_window_destroyed)
                    except Exception:
                        pass
            except Exception:
                pass

    def _on_target_window_destroyed(self, _obj=None) -> None:
        """Unpin the dead target: drop our slots and clear the ref."""
        self._window_slots = []
        old = self._target_window
        self._target_window = None
        if old is not None:
            try:
                # stubs gap: shiboken6.isValid missing from PySide6-stubs
                if shiboken6.isValid(old):  # type: ignore[attr-defined]
                    old.removeEventFilter(self)
            except Exception:
                pass
        self._remove_app_event_filter()

    @staticmethod
    def _toggle_maximize(window: QWidget) -> None:
        if window.isMaximized():
            window.showNormal()
        else:
            window.showMaximized()

    def _hide_active_flyouts(self) -> None:
        try:
            from sli_ui_toolkit.managers import FlyoutManager

            mgr = FlyoutManager.get_instance()
            # Coalesce bursts: dialog.show() + capture.grab() can pump 9
            # Resize/Move events in one frame, each would call hide() on the
            # same flyout. Once a flyout is already fading, further hides are
            # no-ops (lifecycle duplicate-suppressed) but still spam
            # should_fade_out. Skip them here systemically for any CSD, not
            # just File menu.
            for flyout in list(getattr(mgr, "_registered_flyouts", ())):
                try:
                    if not flyout.isVisible():
                        continue
                    if getattr(flyout, "flyout_group", None) == "context_menu":
                        continue
                    if getattr(flyout, "pinned", False):
                        continue
                    # Already fading — don't re-enter hide() and don't re-run
                    # should_fade_out/capture.grab() reentrantly.
                    if getattr(getattr(flyout, "_fade", None), "hide_fade_in_progress", False):
                        continue
                    flyout.hide()
                except RuntimeError:
                    mgr._registered_flyouts.discard(flyout)
                except Exception:
                    continue
            # Drop active pointer only if it was not a preserved context menu.
            active = getattr(mgr, "_active_flyout", None)
            if active is not None:
                try:
                    if (
                        not active.isVisible()
                        or getattr(active, "flyout_group", None) != "context_menu"
                    ):
                        mgr._active_flyout = None
                except Exception:
                    mgr._active_flyout = None
        except Exception:
            pass

    def eventFilter(self, obj, event):
        # Guard against calls after C++ deletion during shutdown (bootstrap
        # log shows RuntimeError: Internal C++ object already deleted ->
        # segfault in QCoreApplicationPrivate::sendThroughApplicationEventFilters)
        if not shiboken6.isValid(self):
            return False
        if obj is not None and not shiboken6.isValid(obj):
            return False
        try:
            if not shiboken6.isValid(event):
                return False
        except Exception:
            pass
        target_window = getattr(self, "_target_window", None)
        if obj is target_window and event.type() in (
            event.Type.WindowStateChange,
            event.Type.Resize,
            event.Type.Move,
        ):
            try:
                if target_window is not None and shiboken6.isValid(target_window):
                    self._controls.refresh_window_state(target_window)
                    self._apply_corner_mask()
                    if event.type() in (event.Type.Resize, event.Type.Move):
                        self._hide_active_flyouts()
            except RuntimeError:
                pass
            try:
                return super().eventFilter(obj, event)
            except RuntimeError:
                return False

        # Left/Right arrow navigation between focusable title bar buttons.
        # Installed on QApplication to intercept key events targeting child
        # widgets (Button, CsdMenuTrigger, etc.).
        if event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                focused = QApplication.focusWidget()
                if focused is not None and self.isAncestorOf(focused):
                    buttons = self._focusable_buttons()
                    idx = next(
                        (i for i, b in enumerate(buttons) if b is focused), None
                    )
                    if idx is None and buttons:
                        self._set_child_focus(buttons[0])
                        return True
                    if idx is not None:
                        step = -1 if key == Qt.Key.Key_Left else 1
                        target = idx + step
                        if 0 <= target < len(buttons):
                            self._set_child_focus(buttons[target])
                            return True
                        # Cluster end: fall through (return False) so the key
                        # keeps propagating — NavigationManager owns
                        # cross-section handoffs and a swallowed arrow at
                        # the edge would trap keyboard focus in the bar.
                        return False

        try:
            return super().eventFilter(obj, event)
        except RuntimeError:
            return False


__all__ = ["CustomTitleBar", "TitleAlign"]
