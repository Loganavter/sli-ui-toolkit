"""Surface show/hide lifecycle — manager notification + host focus delegation.

The focus save/restore algorithms, focus guard filter and navigation-section
bridge live on :class:`SurfaceHost`; this mixin keeps the legacy method names
as thin delegates so existing subclasses and compatibility imports keep
working.
"""

from __future__ import annotations

import traceback
from typing import Any, Callable, cast

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.managers.nav_rows import accepts_keyboard_focus

from ._debug import _flyout_debug, _flyout_debug_enabled
from .host import (
    _SurfaceNavigationSection,
    _is_alive_and_enabled,
    _is_declared_flyout_sibling,
    _is_flyout_widget,
    _is_toolkit_button,
    first_focusable,
    nearest_focusable,
    should_restore_host_focus,
)

_FlyoutNavigationSection = _SurfaceNavigationSection


def _restore_focus_reason() -> tuple[Qt.FocusReason, bool]:
    """Resolve the focus-restore reason from the last input modality."""
    from sli_ui_toolkit.managers import NavigationManager

    kbd_input = bool(NavigationManager.get_instance().last_input_was_keyboard())
    reason = (
        Qt.FocusReason.OtherFocusReason
        if kbd_input
        else Qt.FocusReason.MouseFocusReason
    )
    return reason, kbd_input


class _FlyoutLifecycleApi:
    """Mixin: hide / show / raise_ overrides + the real-hide completion.

    Not a QWidget itself — mixed into BaseFlyout (QWidget stays earlier in
    the MRO so ``super()`` here resolves to QWidget's own methods); relies
    on instance state assigned in ``BaseFlyout.__init__``
    (``flyout_manager``, ``_fade``, ``_show_animation``,
    ``_window_active_on_show``).
    """

    # Declared here only so mypy can resolve them across the mixin split —
    # the real definitions live in BaseFlyout.__init__ (widget.py). Plain
    # annotations only (no `= value`).
    _fade: Any
    _show_animation: Any
    flyout_manager: Any
    surface_host: Any
    hidden: Any
    restore_focus_on_hide: Callable[[], bool]
    parentWidget: Any
    parent: Any

    def hide(self):
        # Caller stack is gated under flyout debug (SLI_FLYOUT_DEBUG /
        # IMGSLI_FLYOUT_DEBUG) — same flag as placement geometry. Previously
        # this was always-on WARNING, which drowned navigation logs.
        # Caller capture is debug-gated like the rest of the journal: a full
        # ``traceback.format_stack()`` per hide is measurable on a hot path, and
        # inside a hide/focus-restore cycle (2026-10-28) it was most of what the
        # stuck GUI thread did.
        _caller = (
            "".join(traceback.format_stack()[-5:-3])
            if _flyout_debug_enabled()
            else ""
        )
        # Systemic: check duplicate first before probing should_fade_out — avoids
        # 9× should_fade_out spam during capture.grab() reentrancy for any CSD.
        if self._fade.hide_fade_in_progress:
            _flyout_debug(
                "[flyout-nav] hide() duplicate-suppressed id=%s caller=%s",
                id(self),
                _caller.strip(),
            )
            return
        should = self._fade.should_fade_out(self)
        if _flyout_debug_enabled():
            _flyout_debug(
                "[flyout-nav] hide() called on %s id=%s fade_in_progress=%s should_fade=%s\nCaller:\n%s",
                type(self).__name__, id(self),
                self._fade.hide_fade_in_progress,
                should,
                "".join(traceback.format_stack()[:-2]),
            )
        _flyout_debug(
            "[flyout-nav] hide() called on %s id=%s fade_in_progress=%s should_fade=%s caller=%s",
            type(self).__name__, id(self),
            self._fade.hide_fade_in_progress,
            should,
            _caller.strip(),
        )
        fm = getattr(self, "flyout_manager", None)
        if fm is not None:
            fm.request_hide(self)

        if should:
            if getattr(self, "_focus_guard_installed", False):
                self.surface_host.uninstall_focus_guard(self)
            self.surface_host.start_hide_fade(
                self,
                on_finished=self._on_hide_fade_finished,
                show_animation=self._show_animation,
            )
            return

        self._finish_hide()

    def _finish_hide(self) -> None:
        """Close the flyout once, even if a focus handler asks again mid-flight.

        ``_restore_focus_policies()`` calls ``setFocus()``, and Qt delivers
        FocusOut/FocusIn **synchronously**: a host handler bound to the anchor's
        focus change may hide this same flyout again. Measured 2026-10-28 in
        Improve-ImgSLI's loupe: ``hide -> _finish_hide -> _restore_focus_policies
        -> FocusOut -> handler -> hide`` is a 10-frame cycle; the dive only ended
        in a RecursionError the host swallowed, so the app froze. The body is
        already hiding the widget and restoring focus — a second pass is a no-op.
        """
        if getattr(self, "_finishing_hide", False):
            _flyout_debug(
                "[flyout-nav] _finish_hide re-entered — ignored %s id=%s",
                type(self).__name__,
                id(self),
            )
            return
        self._finishing_hide = True
        try:
            self._finish_hide_body()
        finally:
            self._finishing_hide = False

    def _finish_hide_body(self) -> None:
        _flyout_debug(
            "[flyout-nav] _finish_hide %s id=%s", type(self).__name__, id(self)
        )
        if getattr(self, "_focus_guard_installed", False):
            self.surface_host.uninstall_focus_guard(self)
        self._restore_focus_policies()
        # _unregister_nav_section() clears window.setFocusProxy(self)
        # synchronously, which makes Qt fall back to focusing the window's
        # first tab-order widget (CsdMenuTrigger) right then and there. It
        # used to run at the top of hide(), well before this method's fade
        # animation finishes -- so that fallback focus jump happened first,
        # and _restore_focus_policies() above only corrected it ~100ms
        # later once the fade completed, producing a visible CsdMenuTrigger
        # flash on every keyboard-driven close (e.g. Escape). Running it
        # after the restore closes that window. (The mid-fade jump itself came
        # from FlyoutFadeController.sync_container_visibility hiding the
        # focused child — that path now hands focus to the flyout before
        # hiding; see animation.sync_container_visibility, measured 2026-10-18.)
        self.surface_host.unregister_nav_section(self)
        QWidget.hide(self)  # type: ignore[arg-type]
        # The flyout is fully hidden (fade done / instant) — let the manager
        # replay any show that was deferred while this one was closing.
        try:
            self.hidden.emit()
        except Exception:
            pass

        # hide() already called request_hide once (before the fade); re-run it
        # after the widget is actually hidden so FlyoutManager re-checks
        # _any_visible() and drops its app-wide event filter when nothing else
        # is open. Idempotent: active flyout and anchor snapshots are already
        # cleared, and linked children are already hidden.
        fm = getattr(self, "flyout_manager", None)
        if fm is not None:
            try:
                fm.request_hide(self)
            except Exception:
                pass

        if not self.restore_focus_on_hide():
            return
        parent = self.parentWidget()
        window = parent.window() if parent is not None else None
        if window is None or window.isActiveWindow():
            # Already the active window (the common case for a
            # hover-driven flyout closing while the user's cursor is still
            # inside the host app) -- activateWindow()/setFocus() would be
            # a no-op WM round-trip in that case, and doing it on every
            # close of a flyout that hides at hover frequency is enough
            # synchronous WM traffic to visibly stall the main thread
            # (observed as an "app not responding" busy-cursor flash).
            return
        if not should_restore_host_focus(
            window,
            window_active_on_show=getattr(self, "_window_active_on_show", False),
        ):
            # Either another window of this app became active while the
            # flyout was open (e.g. a dialog opened from a flyout row), or
            # nothing is active at all (minimizing / deactivating / never
            # activated). Do nothing: on Wayland any activateWindow() issued
            # while the host is not the active window carries a stale
            # xdg-activation token, the compositor rejects it and marks the
            # host demanding attention ("«App» is ready"). A bare setFocus()
            # is equally pointless here — there is no focus to take back.
            # See should_restore_host_focus.
            return
        # Host is (still) the active window: re-assert widget-level focus
        # only. Never activateWindow() here — activation tokens go stale
        # across the fade/event-loop turns by construction, and a denied
        # request pages the compositor. setFocus() consumes no token.
        window.setFocus()

    # Declared here only so mypy can resolve them across the mixin split —
    # the real implementation lives in QWidget itself (later in the MRO) or
    # the sibling _FlyoutManagerApi mixin.

    def _on_hide_fade_finished(self) -> None:
        _flyout_debug(
            "[flyout-nav] _on_hide_fade_finished %s id=%s", type(self).__name__, id(self)
        )
        self.surface_host.uninstall_focus_guard(self) if getattr(self, "_focus_guard_installed", False) else None
        self._fade.on_hide_fade_finished(self, on_finished=self._finish_hide)

    def show(self):
        _flyout_debug(
            "[flyout-nav] show() called on %s id=%s", type(self).__name__, id(self)
        )
        fm = getattr(self, "flyout_manager", None)
        if fm is not None:
            fm.request_show(self)
        # Capture focus BEFORE register/setFocusProxy — they redirect focus
        # to the flyout, losing the original trigger widget.
        self._previous_focus_widget = QApplication.focusWidget()
        _flyout_debug(
            "[flyout-nav] show() _previous_focus_widget=%s anchor_widget=%s anchor_kbd=%s",
            type(self._previous_focus_widget).__name__ if self._previous_focus_widget else None,
            type(getattr(self, "_anchor_widget", None)).__name__ if getattr(self, "_anchor_widget", None) else None,
            getattr(self, "_anchor_keyboard_focus", None),
        )
        window = self.parent().window() if self.parent() else None
        self._window_active_on_show = bool(window is not None and window.isActiveWindow())
        if getattr(self, "_pointer_anchor_locked_for_show", False):
            self._pointer_anchor_locked_for_show = False
        else:
            self._capture_pointer_hover_anchor()
        QWidget.show(self)  # type: ignore[arg-type]
        # show_aligned(grab_focus=False) sets _skip_focus_grab and (for a
        # content-free preview) _skip_nav_register too -- a purely
        # informational flyout (e.g. a value-preview pill) must not steal
        # keyboard focus *or* arrow-key routing from whatever the user was
        # already on. A grab_focus=False flyout that actually holds
        # navigable content keeps _skip_nav_register=False: it is registered
        # without grabbing focus, so arrow keys can still move into it (see
        # placement.show_aligned) instead of skipping over it entirely.
        # register_nav_section=True/False forces the decision either way.
        skip_register = getattr(
            self, "_skip_nav_register", getattr(self, "_skip_focus_grab", False)
        )
        if not skip_register:
            self.surface_host.register_nav_section(self)
        if getattr(self, "_skip_focus_grab", False):
            return
        self.surface_host.grab_focus(self)
        # WA_ShowWithoutActivating suppresses window activation which
        # blocks keyboard events.  Activate the window so the flyout
        # receives keyboard input — UNLESS the flyout opted out via
        # ``_no_window_activate`` (hover-frequency informational pills,
        # e.g. the gallery card capsule: one bare show() per card Enter,
        # and cards also sweep under a stationary cursor during grid
        # scroll). When Qt reports the window inactive mid-gesture (the
        # common Wayland scroll state) every show mints an xdg-activation
        # request with a stale token, and the compositor answers the
        # storm with busy-cursor feedback — same class as the MC
        # wheel-zoom storm and the hide-time focus-restore banner (see
        # should_restore_host_focus). Clicks focus pill buttons naturally,
        # so the pill loses nothing by staying quiet.
        w = self.window()
        if (
            w is not None
            and not w.isActiveWindow()
            and not getattr(self, "_no_window_activate", False)
        ):
            w.activateWindow()

    @staticmethod
    def _nearest_focusable(widget: QWidget, ref_x: float | None = None) -> QWidget | None:
        return nearest_focusable(widget, ref_x)

    def _grab_focus(self) -> None:
        self.surface_host.grab_focus(self)

    @staticmethod
    def _first_focusable(widget: QWidget, *, reverse: bool = False) -> QWidget | None:
        return first_focusable(widget, reverse=reverse)

    def focus_first_child(self, ref_x: float | None = None) -> bool:
        return self.surface_host.focus_first_child(self, ref_x)

    def focus_last_child(self, ref_x: float | None = None) -> bool:
        return self.surface_host.focus_last_child(self, ref_x)

    def _restore_focus_policies(self) -> None:
        self.surface_host.restore_focus_policies(self)

    def _register_nav_section(self) -> None:
        self.surface_host.register_nav_section(self)

    def _unregister_nav_section(self) -> None:
        self.surface_host.unregister_nav_section(self)

    def raise_(self) -> None:  # noqa: N802 — Qt API
        QWidget.raise_(self)  # type: ignore[arg-type]
        fm = getattr(self, "flyout_manager", None)
        if fm is not None and hasattr(fm, "ensure_overlay_stacking"):
            # Skip re-entry when we are the context menu being raised by stacking.
            if getattr(type(self), "flyout_group", None) == "context_menu":
                return
            try:
                fm.ensure_overlay_stacking(raised=self)
            except Exception:
                pass


