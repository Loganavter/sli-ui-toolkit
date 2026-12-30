"""BaseFlyout show/hide lifecycle — manager notification + focus restore.

Every flyout close funnels through :meth:`hide` (explicit
``start_closing_animation``, FlyoutManager passive dismiss / close_all, host
calls), and every open through :meth:`show` / :meth:`raise_` — the manager
registration stays in sync because these overrides notify it.

The flyout-sibling protocol
---------------------------
A hide must not drag the keyboard back to its anchor when navigation has
just moved focus somewhere *on purpose* — a control that opens its own
flyout, a segmented counter the arrow keys step through. The toolkit knows
its own ``Button`` subclasses by type, and cannot know host classes at all
(AGENTS.md: no host-specific logic here), so a host control declares itself:

    class HostValueCapsule(QWidget):
        flyout_focus_sibling = True          # plain attribute, or

        def flyout_focus_sibling(self) -> bool:   # zero-arg method
            return True

``_restore_focus_policies`` then treats that widget as a deliberate sibling
and leaves focus where it is. The declaration is duck-typed and opt-in: a
widget without it (or whose declaration raises / returns a false value) is
restored to the anchor exactly as before. Toolkit ``Button`` subclasses —
whatever a host calls them — are recognised automatically via ``isinstance``.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QWidget

import traceback
from typing import Any, Callable, cast

from sli_ui_toolkit.ui.managers.nav_rows import accepts_keyboard_focus

from .debug import _flyout_debug, _flyout_debug_enabled


def _is_alive_and_enabled(widget: QWidget | None) -> bool:
    if widget is None:
        return False
    try:
        return bool(widget.isVisible() and widget.isEnabled())
    except RuntimeError:
        return False


def _is_flyout_widget(widget: QWidget | None) -> bool:
    """True when *widget* is a flyout (so a hide must not steal its focus).

    ``isinstance`` against ``BaseFlyout`` (lazy import — this mixin lives in
    the same package), with a duck-typed fallback for anyone importing the
    mixin without ``widget.py`` on the path.
    """
    if widget is None:
        return False
    try:
        from .widget import BaseFlyout

        if isinstance(widget, BaseFlyout):
            return True
    except Exception:
        pass
    return hasattr(widget, "flyout_manager") and hasattr(widget, "_focus_guard_installed")


def _is_toolkit_button(widget: QWidget | None) -> bool:
    """True when *widget* is a toolkit ``Button`` (or a subclass of one).

    Lazy import: ``buttons/button.py`` pulls in theme/style modules that
    import this package, so the mixin module must not import it eagerly.
    A host control that derives from ``Button`` counts — the type is what
    makes it a toolbar sibling, not the class name a host gave it.
    """
    if widget is None:
        return False
    try:
        from sli_ui_toolkit.ui.widgets.buttons.button import Button
    except Exception:
        return False
    return isinstance(widget, Button)


def _is_declared_flyout_sibling(widget: QWidget | None) -> bool:
    """True when *widget* opts into the flyout-sibling protocol.

    The declaration is ``flyout_focus_sibling`` — a truthy attribute or a
    zero-arg method returning a truthy value (see the module docstring for
    the host-facing contract). Duck-typed on purpose: the toolkit must not
    know host classes, and a host must not have to import a marker class to
    keep the keyboard. A declaration that raises is read as "no": the guard
    fails towards restoring focus, never towards silently dropping it.
    """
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
    """Whether a hiding flyout may re-assert focus on its host window.

    A True return permits a widget-level ``setFocus()`` ONLY — never
    ``activateWindow()``: activation tokens go stale across event-loop
    turns by construction (the fade delay proved it), and a denied request
    pages the compositor. Restore is allowed only when the host window is
    the app's active window right now *and* it was active when the flyout
    opened. Every other case is a skip:

    * host already active — restore would be a no-op WM round-trip (the
      hover-frequency stall guard);
    * another app window active (dialog from a flyout row) — yanking focus
      back carries a stale xdg-activation token on Wayland, the compositor
      denies it and marks the host demanding attention ("«App» is ready");
    * nothing active (minimizing / deactivating / never activated) — same
      deny path with no valid focus surface at all; this is the minimize
      case and it must never restore.

    Fail-closed: any uncertainty returns False (not restoring is always
    safe; wrongly restoring pages the compositor).
    """
    try:
        if window is None or window.isActiveWindow():
            return False
        if QApplication.activeWindow() is not window:
            return False
        return bool(window_active_on_show)
    except Exception:
        return False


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
            # Guard must be removed before the fade — otherwise every
            # FocusIn(SettingsDialog/MainWindow) during the fade is bounced
            # back to the flyout's CsdMenuRow, spamming focusChanged and
            # transient probes until the fade finishes.
            if getattr(self, "_focus_guard_installed", False):
                app = QApplication.instance()
                if app is not None:
                    try:
                        app.removeEventFilter(cast(QObject, self))
                    except Exception:
                        pass
                self._focus_guard_installed = False
            self._fade.start_hide_fade(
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
        # Remove focus guard before restoring focus — the guard would
        # redirect focus back into the (about-to-be-hidden) flyout.
        if getattr(self, "_focus_guard_installed", False):
            app = QApplication.instance()
            if app is not None:
                app.removeEventFilter(cast(QObject, self))
            self._focus_guard_installed = False
        # Restore focus BEFORE hiding — setFocus() during hide causes a
        # synchronous focus jump that Qt processes via the event loop,
        # resulting in an intermediate CsdMenuTrigger flash. Restoring
        # before hide avoids this.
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
        self._unregister_nav_section()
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
            # Register as a NavigationSection so arrow keys are routed here
            # instead of to the underlying section.
            self._register_nav_section()
        if getattr(self, "_skip_focus_grab", False):
            return
        # Grab keyboard focus.  Walk the parent chain and temporarily
        # weaken any StrongFocus ancestor so Qt's focus chain doesn't
        # redirect focus away from the flyout.
        self._grab_focus()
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
        """Nearest keyboard-focusable leaf to ref_x (anchor center), else center of flyout."""
        children = [
            c for c in widget.findChildren(QWidget)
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
            # center of flyout — not left edge, so "always leftmost" bug is gone
            try:
                ref_x = widget.mapToGlobal(widget.rect().center()).x()
            except Exception:
                return children[len(children) // 2]
        try:
            return min(children, key=lambda w: abs(w.mapToGlobal(w.rect().center()).x() - ref_x))
        except Exception:
            return children[0]

    def _grab_focus(self) -> None:
        """Grant keyboard focus to this flyout, working around Qt's
        parent-chain focus redirection.

        Weakens every StrongFocus ancestor to NoFocus and stores them on
        ``self._weakened_focus_ancestors`` so they can be restored in
        :meth:`_finish_hide` — no timers, no deferred hacks.

        Saves the previously focused widget so :meth:`_finish_hide` can
        restore focus to it.

        Focuses the first focusable child (keyboard-focusable descendant)
        directly instead of the flyout container itself, skipping the
        extra navigation step.  Falls back to ``self.setFocus()`` when
        no focusable child is found.
        """
        self._weakened_focus_ancestors: list[tuple[QWidget, Qt.FocusPolicy]] = []
        anchor_kbd = getattr(self, "_anchor_keyboard_focus", False)
        w = self.parentWidget()
        chain = []
        while w is not None:
            chain.append(f"{type(w).__name__}({w.focusPolicy().name},win={w.isWindow()})")
            if w.focusPolicy() == Qt.FocusPolicy.StrongFocus:
                self._weakened_focus_ancestors.append((w, w.focusPolicy()))
                w.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            w = w.parentWidget()
        _flyout_debug(
            "[flyout-nav] _grab_focus parent chain: %s", " → ".join(chain)
        )
        # _nearest_focus=True → pick nearest to anchor instead of always first (leftmost)
        if getattr(self, "_nearest_focus", False):
            target = self._nearest_focusable(cast(QWidget, self))
        else:
            target = self._first_focusable(cast(QWidget, self))
        # If the trigger had keyboard focus (arrow/Tab navigation), grant
        # the first child an OtherFocusReason so the focus ring is drawn
        # inside the flyout.  Mouse-opened flyouts keep MouseFocusReason
        # to suppress the ring.
        reason = Qt.FocusReason.OtherFocusReason if anchor_kbd else Qt.FocusReason.MouseFocusReason
        if target is not None:
            _flyout_debug(
                "[flyout-nav] _grab_focus calling setFocus(%s) on %s parent=%s",
                reason.name,
                type(target).__name__,
                type(target.parentWidget()).__name__ if target.parentWidget() else None,
            )
            target.setFocus(reason)
        else:
            cast(QWidget, self).setFocus(reason)
        # Remembered so a fade-in's mid-animation child-hiding (see
        # FlyoutFadeController.sync_container_visibility) — which forces Qt
        # to yank focus off `target` onto the flyout itself, since Qt clears
        # focus from any widget in a subtree that gets hidden — can be
        # undone once the children are shown again (_on_show_animation_finished).
        self._grab_focus_target = target
        self._grab_focus_reason = reason
        # Install a temporary event filter to prevent Qt's focus chain from
        # stealing focus away from the flyout child back to a widget
        # outside the flyout (e.g. CsdMenuTrigger getting TabFocusReason).
        # Removed in _finish_hide.
        if target is not None:
            app = QApplication.instance()
            if app is not None:
                app.installEventFilter(cast(QObject, self))
                self._focus_guard_installed = True

        _flyout_debug(
            "[flyout-nav] _grab_focus weakened=%d/%s target=%s reason=%s anchor_kbd=%s",
            len(self._weakened_focus_ancestors),
            ",".join(type(w).__name__ for w, _ in self._weakened_focus_ancestors),
            f"{type(target).__name__}({target.objectName()})" if target else "self",
            reason.name,
            anchor_kbd,
        )

    @staticmethod
    def _first_focusable(widget: QWidget, *, reverse: bool = False) -> QWidget | None:
        """Return the first (or, with ``reverse=True``, last)
        keyboard-focusable leaf descendant in layout order, or ``None``.

        A "leaf" is a focusable widget with no focusable children — this
        skips containers like QScrollArea and finds the actual interactive
        buttons/rows. Both halves use the shared predicate so the leaf rule
        means the same thing as every other navigation candidate filter.
        """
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

    def focus_first_child(self, ref_x: float | None = None) -> bool:
        """Move keyboard focus to this flyout's first focusable control.

        Public counterpart to :meth:`_grab_focus` for callers that want to
        focus into an already-visible, not-yet-focused flyout on demand
        (e.g. a ``NavigationSection`` entering a linked flyout via
        :func:`~sli_ui_toolkit.managers.NavigationManager.extension_below`)
        without going through the full show()/register/weaken-ancestors
        flow. Returns ``False`` if the flyout has no focusable content.

        With ``_nearest_focus=True`` the nearest to ref_x/anchor is chosen
        instead of always leftmost (fixes "always leftmost" bug).
        """
        if getattr(self, "_nearest_focus", False):
            target = self._nearest_focusable(cast(QWidget, self), ref_x)
        else:
            target = self._first_focusable(cast(QWidget, self))
        if target is None:
            return False
        target.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    def focus_last_child(self, ref_x: float | None = None) -> bool:
        """Same as :meth:`focus_first_child`, landing on the last control.

        Respects _nearest_focus as well — for horizontal flyouts nearest is
        more intuitive than rightmost.
        """
        if getattr(self, "_nearest_focus", False):
            # For nearest mode, last is also nearest (Up/Down both land near anchor)
            target = self._nearest_focusable(cast(QWidget, self), ref_x)
        else:
            target = self._first_focusable(cast(QWidget, self), reverse=True)
        if target is None:
            return False
        target.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    def _restore_focus_policies(self) -> None:
        """Restore focus policies of ancestors weakened by :meth:`_grab_focus`.

        Called from :meth:`_finish_hide` so the window regains StrongFocus
        only after the flyout is actually gone — not on a timer.
        Restores focus to the widget that had it before the flyout opened,
        preferring the anchor widget (the explicit trigger) over the
        captured ``_previous_focus_widget`` which may point to MainWindow
        if focus shifted between the trigger click and ``show()``.
        """
        weakened = getattr(self, "_weakened_focus_ancestors", None)
        if weakened is None:
            _flyout_debug("[flyout-nav] _restore_focus_policies: no weakened list (preview)")
        else:
            for w, policy in weakened:
                w.setFocusPolicy(policy)
            weakened.clear()
        # Prefer _anchor_widget (the explicit trigger passed to show_aligned)
        # over _previous_focus_widget (QApplication.focusWidget() at show()
        # time — may already be MainWindow if focus shifted). Either can
        # reference a widget whose underlying C++ object was since deleted
        # (e.g. its host tore down while this flyout was still open) --
        # querying isVisible()/isEnabled() on that raises RuntimeError from
        # shiboken rather than returning False, so guard both like
        # InterpolationFlyoutController._is_alive_and_visible does.
        anchor = getattr(self, "_anchor_widget", None)
        prev = getattr(self, "_previous_focus_widget", None)
        target = anchor if _is_alive_and_enabled(anchor) else prev
        actual_before = QApplication.focusWidget()
        _flyout_debug(
            "[flyout-nav] _restore_focus_policies: anchor=%s prev=%s target=%s actual_before=%s",
            type(anchor).__name__ if anchor else None,
            type(prev).__name__ if prev else None,
            type(target).__name__ if target else None,
            type(actual_before).__name__ if actual_before else None,
        )
        # Не перетягивать фокус обратно на якорь, если навигация уже увела
        # его на соседний тулбар-виджет (Right/Left внутри одного ToolbarRowsSection).
        # Иначе Right с btn_magnifier → InstancesCounterButton откатывается hide→setFocus(anchor).
        # Для Esc/клика вне фокус уходит на CSD/TitleBar — там восстанавливать к якорю нужно.
        if (
            actual_before is not None
            and actual_before is not target
            and not cast(QWidget, self).isAncestorOf(actual_before)
            and actual_before is not anchor
            and _is_alive_and_enabled(actual_before)
        ):
            # Never steal focus back from ANOTHER flyout that navigation just
            # entered: e.g. a host value capsule's pill opened with Up,
            # after the anchor's FocusOut hid a focus-shown sibling panel
            # (magnifier settings). That hide is a *consequence* of the focus
            # move, not a reason to undo it — without this the panel's
            # `_finish_hide` yanked the keyboard back to the toolbar and the
            # pill's setFocus never stuck (focus landed on the ButtonGroup).
            # The sibling-in-the-same-section check below cannot catch this:
            # the entering flyout lives in its own `_FlyoutNavigationSection`.
            if _is_flyout_widget(actual_before):
                _flyout_debug(
                    "[flyout-nav] _restore_focus_policies: skip — focus already on flyout %s",
                    type(actual_before).__name__,
                )
                return
            # A host control that declared itself a flyout sibling keeps the
            # keyboard: navigation put focus there on purpose, exactly like
            # the flyout case above. The toolkit cannot know host class
            # names, so the control opts in itself (the module docstring
            # carries the contract).
            if _is_declared_flyout_sibling(actual_before):
                _flyout_debug(
                    "[flyout-nav] _restore_focus_policies: skip — focus already on declared sibling %s",
                    type(actual_before).__name__,
                )
                return
            # Проверяем, что actual_before — намеренный сиблинг в том же
            # тулбар-секшене, что и якорь (обе owns==True). CSD/TitleBar —
            # другой секшен, там не skip.
            try:
                from sli_ui_toolkit.managers import NavigationManager as _NMR

                _nav = _NMR.get_instance()
                _anchor_owns = any(spec.owns(anchor) for _, spec in _nav._sections if isinstance(anchor, QWidget))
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
                    _flyout_debug("[flyout-nav] _restore_focus_policies: skip — focus already on sibling %s (same section)", type(actual_before).__name__)
                    return
                # Если оба не в одной секции, но actual_before — живой тулбар-виджет,
                # всё равно считаем намеренным только если обе в одном окне
                # (иначе CSD — не сиблинг, надо восстанавливать)
                if isinstance(actual_before, QWidget) and isinstance(anchor, QWidget):
                    # CSD/TitleBar — разные окна, не скипаем
                    if actual_before.window() is not anchor.window() or type(actual_before).__name__ in ("CustomTitleBar",):
                        pass
                    elif _before_owns_same:
                        return
            except Exception:
                # Фолбэк (секции навигации недоступны): сиблингом считаем
                # только кнопку тулбара — Button и его подклассы, включая
                # хостовые (имя класса ничего не значит, тип — значит)
                if _is_toolkit_button(actual_before):
                    _flyout_debug("[flyout-nav] _restore_focus_policies: skip — focus already on sibling %s", type(actual_before).__name__)
                    return
        if target is not None and _is_alive_and_enabled(target):
            # OtherFocusReason unconditionally would light up the keyboard
            # focus ring on the trigger even when the flyout closed because
            # of an outside mouse click — key off whether the user is
            # currently driving the app with the keyboard or the mouse.
            from sli_ui_toolkit.managers import NavigationManager
            kbd_input = NavigationManager.get_instance().last_input_was_keyboard()
            restore_reason = (
                Qt.FocusReason.OtherFocusReason
                if kbd_input
                else Qt.FocusReason.MouseFocusReason
            )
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

    def _register_nav_section(self) -> None:
        from sli_ui_toolkit.managers import NavigationManager

        manager = NavigationManager.get_instance()
        if not hasattr(self, "_nav_section_registered"):
            self._nav_section_registered = False
        if not self._nav_section_registered:
            section = _FlyoutNavigationSection(cast(QWidget, self))
            manager.register(cast(QObject, self), section)
            self._nav_section_registered = True
            # Only install a focus proxy when the flyout does NOT grab
            # focus itself (grab_focus=False).  When grab_focus=True,
            # _grab_focus() focuses the first child with the correct
            # Mouse/OtherFocusReason — setFocusProxy steals that focus
            # back to the flyout shell with TabFocusReason, and the
            # bootstrap then re-focuses the child via OtherFocusReason,
            # lighting up the focus ring on a mouse-opened flyout.
            window = cast(QWidget, self).window()
            if window is not None and getattr(self, "_skip_focus_grab", False):
                window.setFocusProxy(cast(QWidget, self))
            _flyout_debug(
                "[flyout-nav] registered %s", type(self).__name__,
            )

    def _unregister_nav_section(self) -> None:
        if getattr(self, "_nav_section_registered", False):
            from sli_ui_toolkit.managers import NavigationManager

            window = cast(QWidget, self).window()
            if (
                window is not None
                and window.focusProxy() is self
                and getattr(self, "_skip_focus_grab", False)
            ):
                window.setFocusProxy(None)  # type: ignore[arg-type]  # Qt accepts nullptr to clear the proxy; stubs type the param QWidget-only
            NavigationManager.get_instance().unregister(cast(QObject, self))
            self._nav_section_registered = False
            _flyout_debug(
                "[flyout-nav] unregistered %s", type(self).__name__,
            )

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


class _FlyoutNavigationSection:
    """Minimal NavigationSection for flyouts.

    Consumes all navigation-relevant keys and delivers them directly to the
    flyout's ``keyPressEvent``.  This bypasses ``WA_ShowWithoutActivating``
    which prevents Qt from routing keyboard events to the widget normally.
    """

    _NAV_KEYS: frozenset[int] = frozenset({
        0x01000012,  # Key_Left
        0x01000014,  # Key_Right
        0x01000013,  # Key_Up
        0x01000015,  # Key_Down
    })

    _EXTRA_KEYS: frozenset[int] = frozenset({
        0x01000005,  # Key_Return
        0x01000004,  # Key_Enter
        0x01000000,  # Key_Escape
        0x01000012,  # Key_Left — для value-флайоута хоста в edit-mode (кольцо наверх)
        0x01000014,  # Key_Right
    })

    def __init__(self, flyout: QWidget) -> None:
        self._flyout = flyout

    def owns(self, widget: QObject) -> bool:
        result = widget is self._flyout or self._flyout.isAncestorOf(cast(QWidget, widget))
        if result:
            _flyout_debug(
                "[flyout-nav] owns(%s) → True (flyout=%s)",
                type(widget).__name__, type(self._flyout).__name__,
            )
        return result

    def navigate(self, key: int, widget: QObject) -> bool:
        if key not in self._NAV_KEYS and key not in self._EXTRA_KEYS:
            return False
        # Value-edit contract (plan-nav-coverage-2026-10-19): a control that
        # implements is_editing() owns the arrows ONLY while it is editing;
        # while idle the flyout keeps them for row navigation. Imported lazily —
        # navigation_sections imports navigation_manager, which must be loaded
        # first (this module is imported from the composite package).
        from sli_ui_toolkit.ui.managers.navigation_sections import (
            arrow_gate_open,
            value_control_is_editing,
        )

        widget_is_editing = (
            widget is not None
            and widget is not self._flyout
            and value_control_is_editing(widget)
        )
        # PanelVisibilityFlyout: only intercept Left/Right after explicit Enter,
        # but always allow Up (at top) / Down (at bottom) to leave, even when
        # not yet entered via Enter — otherwise the user is trapped inside
        # after Down via extension_below with preview's _keyboard_navigation_active=False.
        # An editing value control is never blocked (it owns the arrows).
        if getattr(self._flyout, "flyout_group", None) == "toggle":
            if not getattr(self._flyout, "_keyboard_navigation_active", False):
                if key in (0x01000012, 0x01000014) and not widget_is_editing:  # Left/Right
                    return False
                # For Up/Down, let the flyout's own _navigate_focusable decide
                # if it's at the boundary (Up at top / Down at bottom) to return
                # to the anchor. If not at boundary, don't intercept.
                # Fall through to the normal handling below which will check
                # _navigate_focusable and extension_owner.
        # Give the actually-focused descendant first refusal on the
        # non-arrow extra keys (Return/Enter/Escape) -- its own native
        # keyPressEvent may do something specific to it (a combo box
        # opening its own dropdown on Enter) that this flyout's generic
        # handling below doesn't know about at all. Without this, `widget`
        # was accepted as a parameter but never actually used: every key
        # went straight to the flyout's own keyPressEvent, which only
        # special-cases clicking a focused Button -- any other focused
        # control's own Enter handling was silently unreachable.
        #
        # For Left/Right, value-adjusting controls (Slider, host value capsules)
        # get first refusal so keyboard navigation on them stays put *while
        # editing*; while idle the gate refuses and the flyout keeps the key
        # for row navigation. Up/Down stay for row-to-row navigation unless
        # the value control is editing (then, like Left/Right, it owns them).
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QKeyEvent

        if widget is not None and widget is not self._flyout and (
            key in (self._EXTRA_KEYS | {0x01000012, 0x01000014})
            or widget_is_editing
        ):
            if key in (0x01000012, 0x01000014):
                # PanelVisibilityFlyout: only intercept Left/Right after Enter
                if getattr(self._flyout, "flyout_group", None) == "toggle":
                    if (
                        not getattr(self._flyout, "_keyboard_navigation_active", False)
                        and not widget_is_editing
                    ):
                        return False
                # Value-edit gate: an idle value control must NOT eat the arrow
                # (see docs/dev/NAVIGATION.md §1.1) — fall through to row nav.
                if arrow_gate_open(widget):
                    trial = QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier)
                    cast(QWidget, widget).keyPressEvent(trial)
                    if trial.isAccepted():
                        return True
                # Not handled / not editing → fall through to flyout's row navigation
            else:
                child_event = QKeyEvent(
                    QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier,
                )
                cast(QWidget, widget).keyPressEvent(child_event)
                if child_event.isAccepted():
                    _flyout_debug(
                        "[flyout-nav] navigate key=%s → delivered to focused %s (accepted)",
                        hex(key), type(widget).__name__,
                    )
                    return True
        event = QKeyEvent(
            QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier,
        )
        self._flyout.keyPressEvent(event)
        _flyout_debug(
            "[flyout-nav] navigate key=%s → delivered to %s (accepted=%s)",
            hex(key), type(self._flyout).__name__, event.isAccepted(),
        )
        # Reporting True unconditionally here used to trap Up/Down inside
        # any flyout permanently: NavigationManager's own boundary hand-off
        # to an adjacent registered section (_neighbor(), see
        # navigation_manager.py) only triggers when the owning section
        # *declines* the key by returning False. A flyout whose own
        # keyPressEvent already moved focus to its next/previous internal
        # control (or "clicked" a focused row on Enter) did accept the
        # event, so this still reports True for those cases exactly as
        # before -- it only starts reporting False once the flyout's own
        # navigation runs out of children to move to, letting Up/Down
        # escape back out at that boundary instead of being silently
        # swallowed forever.
        return event.isAccepted()

    def focus_first(self, ref_x: float | None = None, *, reason: Qt.FocusReason = Qt.FocusReason.OtherFocusReason) -> bool:  # type: ignore[override]
        # Pass ref_x so nearest_focus flyouts can pick closest to anchor, not leftmost
        try:
            return self._flyout.focus_first_child(ref_x)  # type: ignore[attr-defined]
        except TypeError:
            return self._flyout.focus_first_child()  # type: ignore[attr-defined]

    def focus_last(self, ref_x: float | None = None, *, reason: Qt.FocusReason = Qt.FocusReason.OtherFocusReason) -> bool:  # type: ignore[override]
        try:
            return self._flyout.focus_last_child(ref_x)  # type: ignore[attr-defined]
        except TypeError:
            return self._flyout.focus_last_child()  # type: ignore[attr-defined]

    @property
    def extra_keys(self) -> frozenset[int]:
        return self._EXTRA_KEYS
