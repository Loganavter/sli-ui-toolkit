from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import (QAbstractAnimation, QEasingCurve, QEvent, QPoint,
                           QRect, QRectF, Qt, QTimer, QVariantAnimation)
from PySide6.QtGui import (QColor, QImage, QPainter, QPixmap,
                           QWheelEvent)
from PySide6.QtWidgets import QApplication, QScrollArea, QScrollBar, QWidget

from sli_ui_toolkit.core.debug_flags import any_flag
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.widgets.helpers import (
    TokenOverrideMixin,
    register_hover_widget,
    resolve_token,
)
from sli_ui_toolkit.ui.widgets.helpers.scrollbar_policy import (
    FADE_DEFAULT,
    ScrollbarPolicy,
    ScrollbarPolicyContext,
    ScrollbarTrigger,
    _register_scrollbar_bar,
    scrollbar_behavior,
    scrollbar_policy,
)
from sli_ui_toolkit.ui.widgets.helpers.edge_fade import (
    EDGE_FADE_MAX_HEIGHT,
    EDGE_FADE_MIN_OVERFLOW,
    edge_fade_line_height,
    edge_fade_ramp_height,
    paint_edge_fade_ramps,
    resolve_edge_fade_colour,
)
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import (
    rounded_rect_path,
    scaled_radius,
    set_rounded_clip,
)

_sdbg_logger = logging.getLogger("sli_ui_toolkit.scrollbar")


def _scrollbar_debug_enabled() -> bool:
    return any_flag("SLI_SCROLLBAR_DEBUG", "IMGSLI_SCROLLBAR_DEBUG")


def _ensure_sdbg_handler() -> None:
    # Rely on toolkit-wide logging configuration (core.logging) instead of
    # installing a direct StreamHandler(sys.stderr) per widget. This avoids
    # duplicate handlers and respects host logging setup. No-op for compat.
    return


def sdbg(message: str) -> None:
    if not _scrollbar_debug_enabled():
        return
    _ensure_sdbg_handler()
    _sdbg_logger.debug("[scrollbar] " + message)

# The bar's fixed widget width — the one public geometry number composites
# need (positioning/reserving). Everything else (gap, margin, thumb
# thicknesses, track padding) is internal to the bar's look and layout and
# stays module-private; the single public value is
# ``overlay_scrollbar_max_inset()`` — max width + gap + margin.
MINIMAL_SCROLLBAR_WIDTH = 10
_MINIMAL_SCROLLBAR_GAP = 0
_OVERLAY_INSET_MARGIN = 4

# Mapped hide paths (idle timeout / hover leave) fade opacity out; thickness
# still switches instantly.
_SCROLLBAR_FADE_OUT_MS = 180

# Sentinel distinguishing "kwarg not passed" from an explicit ``None``
# (``None`` is a meaningful policy value: a persistent, never-hiding bar).
_UNSET: Any = object()


@dataclass
class OverlayScrollbarConfig:
    """Declarative scrollbar policy — alternative to individual kwargs.

    Mirrors ``ButtonConfig``: pass as ``OverlayScrollArea(config=...)`` /
    ``ListPanel(scrollbar_config=...)`` for presets, or tweak one-offs
    through the matching ``set_*`` setters. All fields apply live via
    ``set_scrollbar_config``.
    """

    reserve_space: bool = True
    reserve_width: int = MINIMAL_SCROLLBAR_WIDTH
    gap: int = _MINIMAL_SCROLLBAR_GAP
    auto_hide_seconds: float | None = 1.2
    policy: ScrollbarPolicy | None = None

    def to_kwargs(self) -> dict[str, Any]:
        """Field values keyed by the ``OverlayScrollArea.__init__`` kwarg."""
        return {
            "reserve_scrollbar_space": self.reserve_space,
            "scrollbar_width": self.reserve_width,
            "scrollbar_gap": self.gap,
            "scrollbar_auto_hide": self.auto_hide_seconds,
            "scrollbar_policy": self.policy,
        }
_MINIMAL_SCROLLBAR_THICKNESS_IDLE = 4
_MINIMAL_SCROLLBAR_THICKNESS_HOVER = 6
_MINIMAL_SCROLLBAR_THICKNESS_DRAG = MINIMAL_SCROLLBAR_WIDTH
_MINIMAL_SCROLLBAR_HANDLE_PADDING = 8

# Standard wheel response (no glide): a notch moves
# QApplication.wheelScrollLines() * singleStep(), touchpad pixelDelta moves 1:1.
# The 0.8 viewport span below preserves the existing wheelScrollLines()==0
# page-scroll convention. There is deliberately no minimum notch floor.

# The smallest overflow treated as real hidden content (px). 1-2 px is the
# layout rounding a panel hits when its content measures a hair taller than
# the viewport (owner, 2026-11-24: a 190 px panel needing 192); 3 px is still
# close enough to that rounding that a ramp over it is clutter. Above this
# floor the honest ramp is only a few pixels tall, so a low gate costs no
# false promise: a 4 px ramp says "4 px are hidden", not "24 px are hidden".
_EDGE_FADE_MIN_OVERFLOW = EDGE_FADE_MIN_OVERFLOW

class MinimalistScrollBar(TokenOverrideMixin, QScrollBar):
    def __init__(self, orientation=Qt.Orientation.Vertical, parent=None) -> None:
        super().__init__(orientation, parent)
        self.theme_manager = ThemeManager.get_instance()
        self._is_dragging = False
        self._drag_start_offset = 0
        self._idle_thickness = _MINIMAL_SCROLLBAR_THICKNESS_IDLE
        self._hover_thickness = _MINIMAL_SCROLLBAR_THICKNESS_HOVER
        self._drag_thickness = _MINIMAL_SCROLLBAR_THICKNESS_DRAG
        self._minimum_handle_length = 32
        self._hovered = False
        # Thickness switches instantly on hover/drag/idle; opacity fades out
        # only on the mapped hide paths and snaps back to 1.0 on show.
        self._anim_thickness = float(self._idle_thickness)
        self._anim_alpha = 1.0
        self._fade_anim = QVariantAnimation(self)
        self._fade_anim.setDuration(_SCROLLBAR_FADE_OUT_MS)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_anim.setStartValue(1.0)
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.valueChanged.connect(self._on_fade_step)
        self._fade_anim.finished.connect(self._on_fade_finished)
        self._fade_running = False
        # Idle auto-hide (opt-in): after `_auto_hide_seconds` without scroll
        # activity the bar fades out; any value change / hover / drag brings
        # it back immediately. None keeps the bar always visible.
        self._auto_hide_seconds: float | None = None
        # Owner-suppressed bar (see ``set_suppressed``): scroll activity and a
        # persistent auto-hide policy must not bring it back while the host
        # owns this axis (e.g. a timeline that draws its own footer bar).
        self._suppressed = False
        #: The axis overflows (the host reserves space for a bar) - AVAILABLE is not VISIBLE: an auto-hiding bar appears
        #: only after real activity, so a newly created scrollable widget does not flash its bar once and fade (owner
        #: report 2026-11-22).
        self._available = False
        self._activity_seen = False
        #: Held True while the pointer is anywhere over the owning scroll area: a browser-style overlay
        #: bar stays shown for the whole hover, not only for `auto_hide_seconds` after the last mouse move.
        self._wake_hold = False
        self._policy_override: ScrollbarPolicy | None = None
        # Non-hold triggers that already opened the bar during their current
        # active state. State-refresh calls (layout/range/available syncs)
        # must not re-show a faded bar or restart its idle timer until a new
        # user edge re-arms the trigger.
        self._consumed_triggers: set[ScrollbarTrigger] = set()
        self._last_policy: ScrollbarPolicy | None = None
        self._reported_visible: bool = False
        self._notifying_visibility: bool = False
        self._idle_timer = QTimer(self)
        self._idle_timer.setSingleShot(True)
        self._idle_timer.timeout.connect(self._on_idle_timeout)
        # A parentless bar is a stillborn top-level window until a host
        # reparents it; policy syncs must not map it before an explicit show
        # (on Wayland that flashes the compositor busy cursor).
        self._show_requested = False
        self._update_colors()
        self.theme_manager.theme_changed.connect(self._update_colors)
        self.valueChanged.connect(self._on_activity)
        self.setMouseTracking(True)
        # The hosted TextCanvas sets IBeam while editing — without an
        # explicit cursor the bar would inherit the parent's shape on some
        # platforms and show IBeam over the thumb/track. Keep it Arrow.
        self.setCursor(Qt.CursorShape.ArrowCursor)
        _register_scrollbar_bar(self)
        self.rangeChanged.connect(self._on_range_changed_behavior)
        self._apply_scrollbar_policy()
        register_hover_widget(self)

    def _update_colors(self):
        """Repaint when the palette changes; the handle tokens resolve per paint."""
        self.update()

    def _on_token_overrides_changed(self) -> None:
        self._update_colors()

    def hideEvent(self, event):  # noqa: N802 - Qt API
        self._stop_fade()
        super().hideEvent(event)

    def paintEvent(self, event):
        if self.minimum() == self.maximum():
            return
        if self._anim_alpha <= 0.01:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        handle_rect = self._get_handle_rect()
        if handle_rect.isEmpty():
            return
        if self._is_dragging:
            current_color = QColor(resolve_token(self, "accent"))
        elif self._hovered:
            current_color = QColor(resolve_token(self, "scrollbar.handle.hover"))
        else:
            current_color = QColor(resolve_token(self, "scrollbar.handle"))
        current_color.setAlpha(int(current_color.alpha() * self._anim_alpha))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(current_color)
        radius = min(handle_rect.width(), handle_rect.height()) / 2.0
        painter.drawRoundedRect(handle_rect, radius, radius)

    def _get_handle_rect(self):
        if self.minimum() == self.maximum():
            return QRect()
        current_thickness = self._anim_thickness
        padding = _MINIMAL_SCROLLBAR_HANDLE_PADDING
        total_range = self.maximum() - self.minimum() + self.pageStep()
        scroll_range = self.maximum() - self.minimum()
        if total_range <= 0:
            return QRect()
        if self.orientation() == Qt.Orientation.Vertical:
            groove_len = self.height() - padding * 2
            if groove_len <= 0:
                return QRect()
            handle_len = max(
                (self.pageStep() / total_range) * groove_len,
                self._minimum_handle_length,
            )
            track_len = groove_len - handle_len
            handle_pos_rel = (((self.value() - self.minimum()) / scroll_range * track_len) if scroll_range > 0 else 0)
            handle_y = handle_pos_rel + padding
            handle_x = (self.width() - current_thickness) // 2
            return QRect(int(handle_x), int(handle_y), int(current_thickness), int(handle_len))
        groove_len = self.width() - padding * 2
        if groove_len <= 0:
            return QRect()
        handle_len = max(
            (self.pageStep() / total_range) * groove_len,
            self._minimum_handle_length,
        )
        track_len = groove_len - handle_len
        handle_pos_rel = (((self.value() - self.minimum()) / scroll_range * track_len) if scroll_range > 0 else 0)
        handle_x = handle_pos_rel + padding
        handle_y = (self.height() - current_thickness) // 2
        return QRect(int(handle_x), int(handle_y), int(handle_len), int(current_thickness))

    def mousePressEvent(self, event):
        handle_rect = self._get_handle_rect()
        pos_val = event.pos().y() if self.orientation() == Qt.Orientation.Vertical else event.pos().x()
        handle_start = handle_rect.y() if self.orientation() == Qt.Orientation.Vertical else handle_rect.x()
        sdbg(
            f"press widget={self.__class__.__name__} parent={self.parentWidget().__class__.__name__ if self.parentWidget() else None} "
            f"pos={event.position().toPoint()} rect={self.rect()} handle={handle_rect} value={self.value()}"
        )
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if handle_rect.contains(event.pos()):
            sdbg(f"press -> on-handle (start drag) value={self.value()}")
            self._is_dragging = True
            self._drag_start_offset = pos_val - handle_start
            self._update_state_targets()
            self._poke()
            self.update()
            event.accept()
            return
        padding = _MINIMAL_SCROLLBAR_HANDLE_PADDING
        handle_len = handle_rect.height() if self.orientation() == Qt.Orientation.Vertical else handle_rect.width()
        track_len = ((self.height() if self.orientation() == Qt.Orientation.Vertical else self.width()) - padding * 2 - handle_len)
        new_pos_click = pos_val - padding - (handle_len / 2)
        scroll_range = self.maximum() - self.minimum()
        if track_len > 0:
            new_value = self.minimum() + (new_pos_click / track_len) * scroll_range
            sdbg(f"press -> on-track jump {self.value()} -> {int(new_value)}")
            self.setValue(int(new_value))
            self._is_dragging = True
            self._drag_start_offset = handle_len / 2
            self._update_state_targets()
            self._poke()
            self.update()
        event.accept()

    def mouseMoveEvent(self, event):
        sdbg(
            f"move widget={self.__class__.__name__} dragging={self._is_dragging} "
            f"pos={event.position().toPoint()} rect={self.rect()} value={self.value()} buttons={event.buttons()}"
        )
        if self._is_dragging:
            padding = _MINIMAL_SCROLLBAR_HANDLE_PADDING
            if self.orientation() == Qt.Orientation.Vertical:
                handle_len = self._get_handle_rect().height()
                track_len = (self.height() - padding * 2) - handle_len
                mouse_pos = event.pos().y()
            else:
                handle_len = self._get_handle_rect().width()
                track_len = (self.width() - padding * 2) - handle_len
                mouse_pos = event.pos().x()
            mouse_pos_in_track = mouse_pos - padding - self._drag_start_offset
            scroll_range = self.maximum() - self.minimum()
            if track_len > 0:
                new_value = self.minimum() + (mouse_pos_in_track / track_len) * scroll_range
                self.setValue(int(new_value))
        event.accept()

    def mouseReleaseEvent(self, event):
        sdbg(
            f"release widget={self.__class__.__name__} dragging={self._is_dragging} "
            f"pos={event.position().toPoint()} value={self.value()}"
        )
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_dragging = False
            self._consumed_triggers.discard(ScrollbarTrigger.DRAG)
            self._update_state_targets()
            self._poke()
            self.update()
            event.accept()

    def enterEvent(self, event):
        sdbg(f"enter widget={self.__class__.__name__} rect={self.rect()}")
        if self.policy().hidden:
            self._force_hidden()
        else:
            self.setHoverActive(True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        sdbg(f"leave widget={self.__class__.__name__} rect={self.rect()}")
        self.setHoverActive(False)
        policy = self.policy()
        if (
            not policy.hidden
            and not self._suppressed
            and not policy.hide_on_leave
            and ScrollbarTrigger.HOVER_BAR in policy.holds
            and self._effective_fade_seconds(policy) is not None
            and self.isVisible()
        ):
            self._restart_idle_timer(policy)
        super().leaveEvent(event)

    def hoverHitTest(self, pos) -> bool:
        point = pos.toPoint() if hasattr(pos, "toPoint") else pos
        result = self.rect().contains(point)
        sdbg(f"hoverHitTest widget={self.__class__.__name__} pos={point} rect={self.rect()} -> {result}")
        return result

    def setHoverActive(self, active: bool) -> None:
        active = bool(active)
        policy = self.policy()
        if policy.hidden:
            active = False
        if self._hovered == active:
            return
        self._hovered = active
        self._consumed_triggers.discard(ScrollbarTrigger.HOVER_BAR)
        self._update_state_targets()
        if policy.hidden:
            self._force_hidden()
            self.update()
            return
        if active:
            self._apply_scrollbar_policy()
            self.update()
            return
        fade = self._effective_fade_seconds(policy)
        if policy.visible_when is not None:
            self._apply_scrollbar_policy()
        elif policy.hide_on_leave:
            if fade is None:
                self._apply_scrollbar_policy()
            elif not self._wake_hold:
                self._fade_out_now()
            self.update()
        elif not self._overflowing():
            self._force_hidden()
        else:
            if ScrollbarTrigger.HOVER_BAR in policy.holds and fade is not None:
                if self.isVisible():
                    self._restart_idle_timer(policy)
            self._notify_visibility_changed(policy)
        self.update()

    def _may_map_window(self) -> bool:
        """Whether policy-driven mapping is allowed for this bar's window state.

        A never-shown top-level ``MinimalistScrollBar`` must stay hidden until
        an explicit ``show()`` / ``setVisible(True)``; parented bars (and bars
        already shown once) keep the existing policy visibility semantics.
        """
        return (
            self._show_requested
            or self.parentWidget() is not None
            or not self.isWindow()
        )

    def show(self) -> None:
        self._show_requested = True
        policy = self.policy()
        if policy.hidden or self._suppressed:
            self._force_hidden()
            return
        verdict = self._predicate_verdict(policy)
        if verdict is False:
            self._force_hidden()
            return
        if verdict is True:
            self._show_bar(restart_timer=False, policy=policy)
            return
        if ScrollbarTrigger.ALWAYS in policy.triggers:
            if self._overflowing():
                self._show_bar(restart_timer=False, policy=policy)
            else:
                self._force_hidden()
            return
        super().show()
        self._notify_visibility_changed(policy)

    def setVisible(self, visible: bool) -> None:
        policy = self.policy()
        if visible:
            self._show_requested = True
            if policy.hidden or self._suppressed:
                self._force_hidden()
                return
            verdict = self._predicate_verdict(policy)
            if verdict is False:
                self._force_hidden()
                return
            if verdict is True:
                self._show_bar(restart_timer=False, policy=policy)
                return
            if ScrollbarTrigger.ALWAYS in policy.triggers:
                if self._overflowing():
                    self._apply_scrollbar_policy()
                else:
                    self._force_hidden()
                return
            super().setVisible(True)
            self._notify_visibility_changed(policy)
            return
        if policy.visible_when is not None:
            verdict = self._predicate_verdict(policy)
            if verdict is True:
                self._show_bar(restart_timer=False, policy=policy)
                return
        if (
            ScrollbarTrigger.ALWAYS in policy.triggers
            and not policy.hidden
            and not self._suppressed
            and self._overflowing()
        ):
            self._apply_scrollbar_policy()
            return
        super().setVisible(False)
        self._notify_visibility_changed(policy)

    def hide(self) -> None:
        policy = self.policy()
        if policy.visible_when is not None:
            verdict = self._predicate_verdict(policy)
            if verdict is True:
                self._show_bar(restart_timer=False, policy=policy)
                return
        if (
            ScrollbarTrigger.ALWAYS in policy.triggers
            and not policy.hidden
            and not self._suppressed
            and self._overflowing()
        ):
            self._apply_scrollbar_policy()
            return
        super().hide()
        self._notify_visibility_changed(policy)

    # -------- instant thickness / fade-out hide / auto-hide --------

    def _update_state_targets(self) -> None:
        if self._is_dragging:
            self._anim_thickness = float(self._drag_thickness)
        elif self._hovered:
            self._anim_thickness = float(self._hover_thickness)
        else:
            self._anim_thickness = float(self._idle_thickness)
        self.update()

    def _overflowing(self) -> bool:
        try:
            return bool(
                self._available
                or self.maximum() > self.minimum()
            )
        except RuntimeError:
            return False

    def set_policy(self, policy: ScrollbarPolicy | None) -> None:
        """Override the policy for this bar; ``None`` clears it and follows global."""
        if policy is not None and not isinstance(policy, ScrollbarPolicy):
            raise TypeError(
                "policy must be a ScrollbarPolicy or None, "
                f"got {type(policy).__name__}"
            )
        self._policy_override = policy
        self._apply_scrollbar_policy()

    def policy(self) -> ScrollbarPolicy:
        """Effective policy for this bar (local override else global)."""
        override = self._policy_override
        if override is not None:
            return override
        return scrollbar_policy()

    def own_policy(self) -> ScrollbarPolicy | None:
        """The local policy override, or ``None`` when following the global policy."""
        return self._policy_override

    def _effective_fade_seconds(
        self, policy: ScrollbarPolicy | None = None
    ) -> float | None:
        active = policy if policy is not None else self.policy()
        fade = active.fade_seconds
        if fade is FADE_DEFAULT:
            return self._auto_hide_seconds
        if fade is None:
            return None
        if isinstance(fade, (int, float)):
            return float(fade)
        return self._auto_hide_seconds

    def _trigger_is_active(self, trigger: ScrollbarTrigger) -> bool:
        if trigger is ScrollbarTrigger.SCROLL:
            return bool(self._activity_seen)
        if trigger is ScrollbarTrigger.HOVER_WIDGET:
            return bool(self._wake_hold)
        if trigger is ScrollbarTrigger.HOVER_BAR:
            return bool(self._hovered)
        if trigger is ScrollbarTrigger.DRAG:
            return bool(self._is_dragging)
        return True

    def _active_triggers(self, policy: ScrollbarPolicy) -> frozenset[ScrollbarTrigger]:
        return frozenset(
            trigger
            for trigger in policy.triggers
            if self._trigger_is_active(trigger)
        )

    def _policy_context(self, policy: ScrollbarPolicy) -> ScrollbarPolicyContext:
        return ScrollbarPolicyContext(
            bar=self,
            orientation=self.orientation(),
            overflowing=self._overflowing(),
            hovering_widget=bool(self._wake_hold),
            hovering_bar=bool(self._hovered),
            dragging=bool(self._is_dragging),
            scroll_activity=bool(self._activity_seen),
            suppressed=bool(self._suppressed),
            active_triggers=self._active_triggers(policy),
        )

    def _predicate_verdict(self, policy: ScrollbarPolicy) -> bool | None:
        predicate = policy.visible_when
        if predicate is None:
            return None
        try:
            result = predicate(self._policy_context(policy))
        except Exception:
            return None
        if result is None:
            return None
        return bool(result)

    def _visible_for_callback(self) -> bool:
        try:
            return bool(self.isVisible() and self._anim_alpha > 0.01)
        except RuntimeError:
            return False

    def _notify_visibility_changed(
        self, policy: ScrollbarPolicy | None = None
    ) -> None:
        if self._notifying_visibility:
            return
        visible = self._visible_for_callback()
        if visible == self._reported_visible:
            return
        self._reported_visible = visible
        active = policy if policy is not None else self.policy()
        callback = active.on_visibility_changed
        if callback is None:
            return
        self._notifying_visibility = True
        try:
            callback(visible)
        except Exception:
            pass
        finally:
            self._notifying_visibility = False

    def _stop_fade(self) -> None:
        self._fade_running = False
        anim = getattr(self, "_fade_anim", None)
        if anim is not None and anim.state() != QAbstractAnimation.State.Stopped:
            anim.stop()

    def _on_fade_step(self, value: Any) -> None:
        if not self._fade_running:
            return
        alpha = max(0.0, min(1.0, float(value)))
        if alpha == self._anim_alpha:
            return
        self._anim_alpha = alpha
        self.update()

    def _on_fade_finished(self) -> None:
        if not self._fade_running:
            return
        self._fade_running = False
        if self._anim_alpha != 0.0:
            self._anim_alpha = 0.0
            self.update()
        self._notify_visibility_changed()

    def _start_fade_out(self) -> None:
        if self._anim_alpha <= 0.0:
            self._anim_alpha = 0.0
            self._stop_fade()
            self._notify_visibility_changed()
            return
        if not self.isVisible():
            self._stop_fade()
            self._anim_alpha = 0.0
            self.update()
            self._notify_visibility_changed()
            return
        self._fade_anim.stop()
        self._fade_anim.setStartValue(float(self._anim_alpha))
        self._fade_anim.setEndValue(0.0)
        self._fade_running = True
        self._fade_anim.start()

    def _force_hidden(self) -> None:
        self._idle_timer.stop()
        self._stop_fade()
        self._anim_alpha = 0.0
        try:
            super().setVisible(False)
        except RuntimeError:
            return
        self.update()
        self._notify_visibility_changed()

    def _show_bar(
        self,
        *,
        restart_timer: bool = True,
        policy: ScrollbarPolicy | None = None,
    ) -> None:
        active = policy if policy is not None else self.policy()
        if self._suppressed or active.hidden:
            return
        if not self.isVisible():
            if not self._may_map_window():
                self._stop_fade()
                self._anim_alpha = 1.0
                self.update()
                return
            try:
                super().setVisible(True)
            except RuntimeError:
                return
        self._stop_fade()
        self._anim_alpha = 1.0
        self.update()
        if restart_timer:
            self._restart_idle_timer(active)
            self._consumed_triggers.update(
                self._active_triggers(active) - active.holds
            )
        else:
            self._idle_timer.stop()
        self._notify_visibility_changed(active)

    def _fade_out_now(self) -> None:
        self._idle_timer.stop()
        self._activity_seen = False
        self._start_fade_out()

    def _on_range_changed_behavior(self, *_args) -> None:
        if self._suppressed:
            self._force_hidden()
            return
        policy = self.policy()
        if policy.hidden:
            self._force_hidden()
            return
        if (
            self._policy_override is None
            and policy.visible_when is None
            and policy == ScrollbarPolicy.browser()
        ):
            return
        self._apply_scrollbar_policy()

    def _apply_scrollbar_behavior(self) -> None:
        self._apply_scrollbar_policy()

    def _apply_scrollbar_policy(self) -> None:
        policy = self.policy()
        if policy is not self._last_policy:
            # A live policy swap is a real state change: re-arm triggers so
            # the new policy can reveal the bar even while a hover persists.
            self._consumed_triggers.clear()
            self._last_policy = policy
        self._consumed_triggers.intersection_update(
            self._active_triggers(policy)
        )
        verdict = self._predicate_verdict(policy)
        if policy.hidden or self._suppressed:
            self._force_hidden()
            return
        if verdict is False:
            self._force_hidden()
            return
        if verdict is True:
            self._show_bar(restart_timer=False, policy=policy)
            return
        if not self._overflowing():
            self._force_hidden()
            return
        fade = self._effective_fade_seconds(policy)
        active = self._active_triggers(policy)
        if ScrollbarTrigger.ALWAYS in active or fade is None:
            self._show_bar(restart_timer=False, policy=policy)
            return
        if not active:
            self._force_hidden()
            return
        if active & policy.holds:
            self._show_bar(restart_timer=False, policy=policy)
            return
        if not (active - self._consumed_triggers):
            # The active trigger already opened this bar and was consumed by
            # its idle fade; a layout/range/availability refresh is not a new
            # hover/scroll edge, so leave the bar (and its running fade) alone.
            return
        self._show_bar(restart_timer=True, policy=policy)

    def _restart_idle_timer(self, policy: ScrollbarPolicy | None = None) -> None:
        active = policy if policy is not None else self.policy()
        fade = self._effective_fade_seconds(active)
        if (
            active.hidden
            or self._suppressed
            or fade is None
            or ScrollbarTrigger.ALWAYS in active.triggers
        ):
            self._idle_timer.stop()
            return
        self._idle_timer.start(max(0, int(fade * 1000)))

    def _on_idle_timeout(self) -> None:
        self._activity_seen = False
        if not self.isVisible():
            return
        policy = self.policy()
        if policy.hidden or self._suppressed:
            self._force_hidden()
            return
        verdict = self._predicate_verdict(policy)
        if verdict is False:
            self._force_hidden()
            return
        if verdict is True:
            self._show_bar(restart_timer=False, policy=policy)
            return
        if not self._overflowing():
            self._force_hidden()
            return
        if self._effective_fade_seconds(policy) is None:
            self._show_bar(restart_timer=False, policy=policy)
            return
        active = self._active_triggers(policy)
        if active & policy.holds:
            self._show_bar(restart_timer=False, policy=policy)
            return
        # FADE OUT, do not unmap. A hidden widget cannot be hovered, and the gutter is exactly where a reader reaches
        # for after the bar has gone - measured: with the bar unmapped, entering the strip that should hold it did
        # nothing, because `enterEvent` never arrived (owner decision 2026-12-04). The bar stays mapped, fades to
        # alpha 0, and its own `enterEvent` pokes it back immediately.
        self._start_fade_out()

    def _on_activity(self, *_args) -> None:
        self._activity_seen = True
        self._consumed_triggers.discard(ScrollbarTrigger.SCROLL)
        if self._suppressed:
            return
        self._apply_scrollbar_policy()

    def set_thumb_thickness(self, idle: int | None = None, hover: int | None = None, drag: int | None = None) -> None:
        """Set the thumb's idle / hover / drag thickness in px; ``None`` leaves one alone.

        The three widths were module-private: the bar's *slot* is public (``MINIMAL_SCROLLBAR_WIDTH``) but how thick the
        thumb itself draws was not, so a host that wants a heavier or lighter handle had to fork the bar. Values are
        clamped to the slot's width (a thumb wider than its bar reads as a track), and the change repaints immediately.
        """
        limit = int(MINIMAL_SCROLLBAR_WIDTH)
        changed = False
        for name, value in (("_idle_thickness", idle), ("_hover_thickness", hover), ("_drag_thickness", drag)):
            if value is None:
                continue
            clamped = max(1, min(int(value), limit))
            if getattr(self, name) != clamped:
                setattr(self, name, clamped)
                changed = True
        if changed:
            self._update_state_targets()

    def thumb_thickness(self) -> tuple[int, int, int]:
        """The current idle / hover / drag thickness - for hosts and tests to read back."""
        return (self._idle_thickness, self._hover_thickness, self._drag_thickness)

    def set_available(self, available: bool) -> None:
        """Tell the bar its axis overflows. An auto-hiding bar stays hidden until activity."""
        self._available = bool(available)
        self._apply_scrollbar_policy()

    def set_wake_hold(self, held: bool) -> None:
        """Keep the bar shown while the pointer hovers anywhere over its scroll area."""
        held = bool(held)
        if held == self._wake_hold:
            return
        self._wake_hold = held
        self._consumed_triggers.discard(ScrollbarTrigger.HOVER_WIDGET)
        policy = self.policy()
        if policy.hidden:
            self._force_hidden()
            return
        if self._suppressed:
            return
        fade = self._effective_fade_seconds(policy)
        if held:
            if (
                ScrollbarTrigger.HOVER_WIDGET in policy.triggers
                or ScrollbarTrigger.ALWAYS in policy.triggers
                or policy.visible_when is not None
                or fade is None
            ):
                self._apply_scrollbar_policy()
            return
        if policy.visible_when is not None:
            verdict = self._predicate_verdict(policy)
            if verdict is True:
                self._show_bar(restart_timer=False, policy=policy)
                return
            if verdict is False:
                self._force_hidden()
                return
            if policy.hide_on_leave and fade is not None:
                self._fade_out_now()
                return
            self._apply_scrollbar_policy()
            return
        if policy.hide_on_leave:
            if fade is not None:
                self._fade_out_now()
            elif self._overflowing():
                self._show_bar(restart_timer=False, policy=policy)
            return
        if fade is None:
            if self._overflowing():
                self._show_bar(restart_timer=False, policy=policy)
            return
        if (
            ScrollbarTrigger.HOVER_WIDGET in policy.triggers
            and ScrollbarTrigger.HOVER_WIDGET in policy.holds
            and self.isVisible()
        ):
            self._restart_idle_timer(policy)

    def _poke(self) -> None:
        self._activity_seen = True
        self._consumed_triggers.discard(ScrollbarTrigger.SCROLL)
        self._consumed_triggers.discard(ScrollbarTrigger.DRAG)
        if self._suppressed:
            return
        self._apply_scrollbar_policy()

    def scrub_report(self) -> dict:
        """The bar's own paint/hover state, for the control channel's `state:` verb."""
        return {
            "alpha": round(float(self._anim_alpha), 3),
            "hovered": bool(self._hovered),
            "available": bool(self._available),
            "auto_hide": self._auto_hide_seconds,
            "dragging": bool(self._is_dragging),
            "suppressed": bool(self._suppressed),
            "behavior": scrollbar_behavior().value,
        }

    def set_auto_hide(self, seconds: float | None) -> None:
        """Hide the bar after ``seconds`` without scroll activity.

        Value changes, hovering and dragging count as activity and re-show a
        hidden bar; ``None`` means no fade.
        """
        self._auto_hide_seconds = float(seconds) if seconds is not None else None
        policy = self.policy()
        if policy.hidden or self._suppressed:
            self._force_hidden()
            return
        if ScrollbarTrigger.ALWAYS in policy.triggers:
            self._apply_scrollbar_policy()
            return
        if self._effective_fade_seconds(policy) is None:
            self._apply_scrollbar_policy()
            return
        if policy.visible_when is not None:
            self._apply_scrollbar_policy()
            return
        if self.isVisible():
            active = self._active_triggers(policy)
            if active & policy.holds:
                self._idle_timer.stop()
            else:
                self._restart_idle_timer(policy)

    def set_suppressed(self, suppressed: bool) -> None:
        """Keep the bar hidden regardless of scroll activity.

        Used by a host that draws its own control for this axis: the native
        scrollbar is still the scrolling mechanism, but the overlay thumb
        must never appear. Unsuppressing restores the normal show/hide rules
        on the next visibility sync.
        """
        suppressed = bool(suppressed)
        if self._suppressed == suppressed:
            return
        self._suppressed = suppressed
        if suppressed:
            self._idle_timer.stop()
            self._apply_scrollbar_policy()
            return
        self._activity_seen = True
        self._consumed_triggers.discard(ScrollbarTrigger.SCROLL)
        self._apply_scrollbar_policy()

    def set_animated_visible(self, visible: bool) -> None:
        """Show/hide instantly (kept name for caller compatibility)."""
        policy = self.policy()
        if visible:
            self._show_requested = True
        if policy.hidden or self._suppressed:
            self._force_hidden()
            return
        if ScrollbarTrigger.ALWAYS in policy.triggers:
            self._apply_scrollbar_policy()
            return
        if visible:
            verdict = self._predicate_verdict(policy)
            if verdict is False:
                self._force_hidden()
                return
            if not self.isVisible():
                super().setVisible(True)
            self._stop_fade()
            self._anim_alpha = 1.0
            self.update()
            self._restart_idle_timer(policy)
            self._notify_visibility_changed(policy)
        else:
            if not self.isVisible():
                return
            self._stop_fade()
            self._anim_alpha = 0.0
            super().setVisible(False)
            self.update()
            self._notify_visibility_changed(policy)

def overlay_scrollbar_max_inset(
    bar_width: int = MINIMAL_SCROLLBAR_WIDTH,
    bar_gap: int = _MINIMAL_SCROLLBAR_GAP,
) -> int:
    """The overlay inset when the bar is shown: max bar width + gap + margin.

    The single value ``overlay_scrollbar_inset()`` reports live — this is
    the always-on static estimate for callers that must reserve space before
    the bar's visibility (and thus the live value) is known, e.g. column
    counting that depends on the width but also determines overflow.
    """
    return bar_width + bar_gap + _OVERLAY_INSET_MARGIN


class _EdgeFade(QWidget):
    """Gradient strip at the clipped edge of a scroll viewport.

    Painted as a child of the AREA over the viewport, up to 24 px per side - but never taller than the content actually
    hidden on that side (see `set_overflow`). The colour is the surface the content sits on (see
    `OverlayScrollArea.edge_fade_colour`), so the ramp reads as the content fading out; it is a plain fillRect per visible
    edge, i.e. a fixed cost per paint.

    Why not a `QGraphicsEffect` on the viewport: that renders the widget into an offscreen pixmap on every paint, and the
    pixmap is the WHOLE widget - for a render log with thousands of lines that is seconds per frame, which froze the GUI
    thread at ~80 % CPU (owner, 2026-11-22, window unresponsive after a render). An effect that fades by alpha is only
    affordable on a small, static widget.
    """

    #: Maximum height of a ramp (design px), kept as the class constant for callers/tests; the painted height is
    #: derived per area from the content's painted line height and scale (`edge_fade_ramp_height`).
    HEIGHT = EDGE_FADE_MAX_HEIGHT

    def __init__(self, area: QWidget) -> None:
        super().__init__(area)
        self.setObjectName("ScrollEdgeFade")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._colour = QColor(0, 0, 0)
        self._ramp_height = int(self.HEIGHT)
        #: The area's corner radius: the ramp is clipped to it, so it can never square a rounded plate (reported
        #: 2026-12-10: the band's solid end painted over the plate's bottom corners).
        self._radius = 0
        self._top = False
        self._bottom = False
        self._top_px = 0
        self._bottom_px = 0
        self.hide()

    def set_radius(self, radius: int) -> None:
        radius = max(0, int(radius))
        if radius != self._radius:
            self._radius = radius
            self.update()

    def set_colour(self, colour) -> None:
        colour = QColor(colour)
        if colour.isValid() and colour != self._colour:
            self._colour = colour
            self.update()

    def set_ramp_height(self, height: int) -> None:
        """Set the dynamic ramp height (px) derived from the content line height/scale."""
        height = max(1, int(height))
        if height != self._ramp_height:
            self._ramp_height = height
            self.update()

    def ramp_height(self) -> int:
        return int(self._ramp_height)

    def set_edges(self, top: bool, bottom: bool) -> None:
        """Bool entry point, kept for callers that only know which side continues.

        It states a full-ramp overflow per visible side; use `set_overflow`
        when the real pixel counts are known.
        """
        self.set_overflow(self._ramp_height if top else 0, self._ramp_height if bottom else 0)

    def set_overflow(self, top_px: int, bottom_px: int) -> None:
        """State the real hidden pixels per edge; each ramp is `min(ramp_height, hidden)`.

        The two sides are independent: scrolling to the end makes the top ramp
        follow the scroll position while the bottom one disappears. A side
        below `_EDGE_FADE_MIN_OVERFLOW` is layout rounding, not content.
        """
        top_px, bottom_px = max(0, int(top_px)), max(0, int(bottom_px))
        top = top_px >= _EDGE_FADE_MIN_OVERFLOW
        bottom = bottom_px >= _EDGE_FADE_MIN_OVERFLOW
        if ((top, bottom) == (self._top, self._bottom)
                and (top_px, bottom_px) == (self._top_px, self._bottom_px)
                and self.isVisible() == (top or bottom)):
            return
        self._top, self._bottom = top, bottom
        self._top_px, self._bottom_px = top_px, bottom_px
        if not (top or bottom):
            self.hide()
            return
        if not self.isVisible():
            self.show()
        self.raise_()
        self.update()

    def ramp_heights(self) -> tuple[int, int]:
        """The (top, bottom) ramp heights actually painted, 0 for a quiet edge."""
        return (min(self._ramp_height, self._top_px) if self._top else 0,
                min(self._ramp_height, self._bottom_px) if self._bottom else 0)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        if self._radius > 0:
            # The plate's own shape, not the widget's rect: the band's solid end would otherwise paint over the
            # rounded corners and square them.
            from PySide6.QtCore import QRectF

            radius = float(scaled_radius(self._radius))
            path = rounded_rect_path(QRectF(self.rect()), (radius,) * 4)
            set_rounded_clip(painter, path)
        top_height, bottom_height = self.ramp_heights()
        paint_edge_fade_ramps(
            painter,
            width=float(self.width()),
            height=float(self.height()),
            colour=self._colour,
            top_height=min(top_height, self.height()),
            bottom_height=min(bottom_height, self.height()),
        )


class OverlayScrollArea(QScrollArea):
    def __init__(
        self,
        parent=None,
        *,
        config: OverlayScrollbarConfig | None = None,
        reserve_scrollbar_space: bool | None = None,
        scrollbar_width: int | None = None,
        scrollbar_gap: int | None = None,
        scrollbar_auto_hide: Any = _UNSET,
        scrollbar_policy: ScrollbarPolicy | None = None,
        corner_radius: int | None = None,
        widget_resizable: bool | None = None,
        content_inset: int = 0,
    ):
        """Scroll area with an overlay-style thin scrollbar.

        ``config`` carries the scrollbar policy preset; individual kwargs
        override its fields (``None`` falls back to the config value —
        except ``scrollbar_auto_hide``, where ``None`` is meaningful and
        means "persistent bar", so omit it to fall back).

        Both axes get an overlay bar (vertical + horizontal); each appears
        only while its axis overflows. ``widget_resizable=False`` keeps
        fixed-size content (the area never stretches it to the viewport).

        ``content_inset`` reproduces a stock ``QScrollArea``'s frame inset:
        the stock widget's default ``StyledPanel`` frame shrinks the viewport
        by one pixel on every side, so a host replacing it with this widget
        loses 2 px of content width and every child shifts - measured on a
        migrated page whose content went 1008 -> 1010 px wide. The inset is
        applied together with the bar's reserved margin (this class owns
        ``setViewportMargins``, so a host cannot set its own).
        """
        super().__init__(parent)
        # An overlay area paints nothing behind its content: the host's surface shows through, exactly like the
        # stock area this replaces when the page's stylesheet said `QScrollArea{background:transparent}`. Without the
        # pin the viewport auto-fills the palette `Window` role - measured on a migrated page: half the page turned
        # `dialog.background` (#1f232a) instead of the page colour (#16191d) the moment the page's QSS was deleted.
        self.viewport().setAutoFillBackground(False)
        cfg = config or OverlayScrollbarConfig()
        self._corner_radius = 8 if corner_radius is None else max(0, int(corner_radius))
        self._reserve_scrollbar_space = (
            cfg.reserve_space if reserve_scrollbar_space is None else bool(reserve_scrollbar_space)
        )
        # Opt-in axis ownership: True keeps today's overlay thumb on the
        # horizontal axis; False lets a host draw its own horizontal control
        # (the native scrollbar stays the scrolling mechanism either way).
        self._h_scrollbar_enabled = True
        connect_ui_metrics(
            self, self._on_scale_changed_radius, axes=frozenset({AXIS_SCALE})
        )
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setWidgetResizable(False if widget_resizable is False else True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # The overlay bars stay EAGER: they are public attributes and the wheel-over-bar routing
        # (7b1b97c/1ab4f92) installs an event filter on both at construction. A lazy property would be
        # materialised by `eventFilter`'s `watched in (...)` check on the first viewport event anyway.
        self.custom_v_scrollbar = MinimalistScrollBar(Qt.Orientation.Vertical, self)
        self.custom_h_scrollbar = MinimalistScrollBar(Qt.Orientation.Horizontal, self)
        # Names the control channel can address: the bars are auto-hiding children with no other handle, and
        # "the bar came back on hover" is a claim a probe has to be able to read instead of guessing from a capture.
        self.custom_v_scrollbar.setObjectName("overlayVScrollBar")
        self.custom_h_scrollbar.setObjectName("overlayHScrollBar")
        initial_policy = cfg.policy if scrollbar_policy is None else scrollbar_policy
        if initial_policy is not None:
            self.set_scrollbar_policy(initial_policy)
        # Edge fades are opt-in: a host enables them (RVE does it for every area in one walk) and states the colour the
        # content sits on, because the fade has to end in that colour, not in a guess. The ramp itself is LAZY (W4):
        # a fitting area carries no `_EdgeFade` child at all; one appears on the first real overflow.
        self._edge_fade_enabled = False
        self._edge_fade_colour_override: QColor | None = None
        self._edge_fade: _EdgeFade | None = None
        self.verticalScrollBar().valueChanged.connect(self._sync_edge_fade)
        self.verticalScrollBar().rangeChanged.connect(self._sync_edge_fade)
        try:
            # A derived ramp colour (ancestor plate/token) must follow a live
            # theme switch even when no scroll event arrives.
            ThemeManager.get_instance().theme_changed.connect(
                self._on_edge_fade_theme_changed
            )
        except Exception:
            pass
        self._scrollbar_width = max(
            0, int(cfg.reserve_width if scrollbar_width is None else scrollbar_width)
        )
        self._scrollbar_gap = max(
            0, int(cfg.gap if scrollbar_gap is None else scrollbar_gap)
        )
        self._content_inset = max(0, int(content_inset))
        # State the strip NOW, before the first layout: the visibility pass otherwise waits for the first
        # range change, and the content is painted at the full width for that first frame (the same jump the
        # constant is meant to remove, just earlier and harder to see).
        self.setViewportMargins(
            self._content_inset, self._content_inset, self._content_inset + self._scrollbar_width,
            self._content_inset,
        )
        self._stored_items_count = 0
        self._update_timer = QTimer(self)
        self._update_timer.setSingleShot(True)
        self._update_timer.timeout.connect(self._delayed_update_scrollbar)
        # Re-entrancy guard for the range/value sync below: layout feedback
        # (margins -> viewport -> ranges) can re-emit mid-pass, and each
        # nested pass costs dozens of frames (signal + sdbg env lookups),
        # so ~25 nested passes already exhaust the stack (proven
        # RecursionError in production logs). A nested pass is cut and
        # re-queued deferred instead — the sync is idempotent, so the
        # outer pass plus one timer tick converge on fresh values.
        self._sync_depth = 0
        # Consecutive cut counter (spin breaker below): reset only by a
        # pass that completes with zero cuts of its own, so a perpetually
        # oscillating driver exhausts the budget across ticks instead of
        # renewing it on every unwind.
        self._sync_cuts = 0
        self._sync_entry_cuts = 0
        self.verticalScrollBar().valueChanged.connect(self.custom_v_scrollbar.setValue)
        self.verticalScrollBar().rangeChanged.connect(self.custom_v_scrollbar.setRange)
        self.verticalScrollBar().rangeChanged.connect(lambda *_: self._sync_steps_from_native())
        self.horizontalScrollBar().valueChanged.connect(self.custom_h_scrollbar.setValue)
        self.horizontalScrollBar().rangeChanged.connect(self.custom_h_scrollbar.setRange)
        self.horizontalScrollBar().rangeChanged.connect(lambda *_: self._sync_h_steps_from_native())
        # Custom→native: dragging the floating thumb must move content
        # (previously the thumb set only its own value — dead drag).
        # Same-value setValue() never re-emits, so there is no feedback loop.
        self.custom_v_scrollbar.valueChanged.connect(self._on_custom_v_changed)
        self.custom_h_scrollbar.valueChanged.connect(self._on_custom_h_changed)
        self.custom_v_scrollbar.set_auto_hide(
            cfg.auto_hide_seconds if scrollbar_auto_hide is _UNSET else scrollbar_auto_hide
        )
        self.custom_h_scrollbar.set_auto_hide(
            cfg.auto_hide_seconds if scrollbar_auto_hide is _UNSET else scrollbar_auto_hide
        )
        self.custom_v_scrollbar.setVisible(False)
        self.custom_h_scrollbar.setVisible(False)
        # The overlay bars sit above the viewport and receive the wheel when the
        # pointer is over them. Without this filter their stock QScrollBar
        # wheelEvent consumed the event with Qt's 3-line step, so the wheel
        # moved the viewport at one distance over the content and another over
        # the bar. Route both through this area's wheelEvent for parity.
        self.custom_v_scrollbar.installEventFilter(self)
        self.custom_h_scrollbar.installEventFilter(self)
        self._sync_steps_from_native()
        self._sync_h_steps_from_native()
        self._apply_viewport_mask()
        self.viewport().installEventFilter(self)
        # Browser-style overlay rule: the bar is shown while the pointer is anywhere over this area.
        # `HoverCoordinator` is the application-wide event filter that already reconciles custom
        # hover state from global pointer positions, so this does not depend on which child widget
        # receives the mouse/hover event on a given OS.
        register_hover_widget(self)
        self._pointer_over_area = False

    def _on_custom_v_changed(self, value: int) -> None:
        try:
            self.verticalScrollBar().setValue(int(value))
        except Exception:
            pass

    def _on_custom_h_changed(self, value: int) -> None:
        try:
            self.horizontalScrollBar().setValue(int(value))
        except Exception:
            pass

    def setWidget(self, widget):
        previous = self.widget()
        if previous is not None:
            previous.removeEventFilter(self)
        super().setWidget(widget)
        if widget is not None:
            widget.installEventFilter(self)
            # QScrollArea flips autoFillBackground on for the content widget; an attribute survives polish, a palette
            # does not. `SurfaceScrollArea` paints its own plate and pins this again with its own reasoning.
            widget.setAutoFillBackground(False)
        self._queue_scrollbar_sync()

    def eventFilter(self, watched, event):
        if watched in (self.custom_v_scrollbar, self.custom_h_scrollbar) and event.type() == QEvent.Type.Wheel:
            self.wheelEvent(event)
            return bool(event.isAccepted())
        if watched in (self.viewport(), self.widget()) and event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.Show,
            QEvent.Type.LayoutRequest,
        ):
            self._queue_scrollbar_sync()
        return super().eventFilter(watched, event)

    def setHoverActive(self, active: bool) -> None:
        """`HoverCoordinator` callback: the pointer is anywhere over this scroll area.

        Browser overlay scrollbars appear when the pointer enters the scrollable zone and stay while
        it remains there, independent of which child widget owns the event. The coordinator maps the
        global pointer position against the application's widget tree on every platform, so this
        works for nested content widgets as well as the empty viewport.
        """
        active = bool(active)
        if active == getattr(self, "_pointer_over_area", False):
            return
        self._pointer_over_area = active
        for bar in (self.custom_v_scrollbar, self.custom_h_scrollbar):
            bar.set_wake_hold(bool(active and bar.scrub_report().get("available")))

    def hideEvent(self, event):
        self.setHoverActive(False)
        super().hideEvent(event)

    def set_reserve_scrollbar_space(self, reserve: bool) -> None:
        self._reserve_scrollbar_space = bool(reserve)
        self._update_scrollbar_visibility()

    def reserve_scrollbar_space(self) -> bool:
        return self._reserve_scrollbar_space

    def set_edge_fade_enabled(self, enabled: bool) -> None:
        """Show a gradient at the edge that continues (a cheap overlay, see ``_EdgeFade``).

        Enabling is LAZY (W4): no widget is built here. The ramp child appears
        on the first range/value change that reports real hidden content (or
        on a theme/scale restate of an already-overflowing area). A fitting
        area therefore carries no extra mapped child at all.
        """
        enabled = bool(enabled)
        if enabled == self._edge_fade_enabled:
            return
        self._edge_fade_enabled = enabled
        if not enabled:
            self._discard_edge_fade()
            return
        # No eager `_EdgeFade(self)` here — `_sync_edge_fade` builds it when
        # (and only when) the viewport actually clips content.
        self._sync_edge_fade(force=True)

    def _discard_edge_fade(self) -> None:
        """Tear down the ramp child; enabling again rebuilds it lazily."""
        fade = getattr(self, "_edge_fade", None)
        if fade is not None:
            fade.hide()
            fade.deleteLater()
            self._edge_fade = None

    def _ensure_edge_fade(self) -> _EdgeFade | None:
        """Create the ramp child only once the enabled area really overflows.

        The gate is the same `_EDGE_FADE_MIN_OVERFLOW` the ramp itself uses, so
        an area configured at build time (before its content is laid out) does
        not get a child merely for being enabled. Every update afterwards is
        idempotent: the existing child is reused, never rebuilt.
        """
        if not self._edge_fade_enabled:
            return None
        fade = getattr(self, "_edge_fade", None)
        if fade is None:
            top_px, bottom_px = self.edge_fade_hidden_amounts()
            if top_px < _EDGE_FADE_MIN_OVERFLOW and bottom_px < _EDGE_FADE_MIN_OVERFLOW:
                return None
            fade = _EdgeFade(self)
            self._edge_fade = fade
        return fade

    def scrub_report(self) -> dict:
        """The AREA's overlay bars, for the control channel's `state:` verb on the area itself.

        Both bars carry the same object name in every area, so a probe that asks for `overlayVScrollBar` gets whichever
        area was built first (measured 2026-12-04: the preview's bar answered for `scrollArea_4`, with `available:
        False`, and a hover check on it proved nothing). Asking the AREA removes the ambiguity.
        """
        vertical = self.custom_v_scrollbar
        horizontal = self.custom_h_scrollbar
        return {
            "value": int(self.verticalScrollBar().value()),
            "maximum": int(self.verticalScrollBar().maximum()),
            "v_bar": vertical.scrub_report(),
            "v_rect": [vertical.x(), vertical.y(), vertical.width(), vertical.height()],
            "v_visible": bool(vertical.isVisible()),
            "h_bar": horizontal.scrub_report(),
            "h_rect": [horizontal.x(), horizontal.y(), horizontal.width(), horizontal.height()],
            "h_visible": bool(horizontal.isVisible()),
        }

    def edge_fade_enabled(self) -> bool:
        return bool(self._edge_fade_enabled)

    def _on_edge_fade_theme_changed(self, *_args) -> None:
        """Re-derive the ramp colour from the painted surface after a theme switch."""
        if getattr(self, "_edge_fade_enabled", False) or getattr(self, "_edge_fade", None) is not None:
            self._sync_edge_fade(force=True)

    def set_edge_fade_colour(self, colour) -> None:
        """Override the ramp colour; ``None`` restores the derived surface colour."""
        self._edge_fade_colour_override = QColor(colour) if colour is not None else None
        self._sync_edge_fade(force=True)

    @property
    def _edge_fade_colour(self) -> QColor | None:
        """Effective ramp colour (override or derived); kept readable for probes/tests.

        The actual storage is ``_edge_fade_colour_override``; the public API
        is ``edge_fade_colour()`` and ``set_edge_fade_colour()``.
        """
        override = getattr(self, "_edge_fade_colour_override", None)
        if override is not None:
            return QColor(override)
        return self.edge_fade_colour()

    @_edge_fade_colour.setter
    def _edge_fade_colour(self, colour) -> None:
        self._edge_fade_colour_override = QColor(colour) if colour is not None else None

    def edge_fade_colour(self) -> QColor:
        """The colour the content sits on, derived from the real painted surface.

        Shared helper order: explicit override, host fade token, the host's own
        painted surface/token, the hosted content's painted surface (including
        ``Text(panel_fill=True)``), the nearest ancestor that paints a surface
        (a ``SurfacePanel`` token, a custom plate's
        ``painted_surface_colour()``, a ``Text(panel_fill=True)`` body), then
        the palette Window role.
        """
        return resolve_edge_fade_colour(
            self,
            override=getattr(self, "_edge_fade_colour_override", None),
            token=getattr(self, "_fade_token", None),
            content=self.widget(),
        )

    def edge_fade_ramp_height(self) -> int:
        """Dynamic ramp height (px) from the content line height and UI scale."""
        return edge_fade_ramp_height(edge_fade_line_height(self, self.widget()))

    def edge_fade_hidden_amounts(self) -> tuple[int, int]:
        """(top, bottom) - real pixels of content hidden past each viewport edge."""
        bar = self.verticalScrollBar()
        return (bar.value() - bar.minimum(), bar.maximum() - bar.value())

    def edge_fade_sides(self) -> tuple[bool, bool]:
        """(top, bottom) - the edges where content continues past the viewport.

        An edge counts once `_EDGE_FADE_MIN_OVERFLOW` px are hidden: 1-2 px is layout rounding (owner, 2026-11-24: a
        190 px info panel whose content needed 192, with a 24 px ramp promising hidden text that was not there). The old
        gate demanded `HEIGHT - 1` = 23 px, so 10-20 px of genuinely clipped text showed no cue at all (owner,
        2026-12-04). The gate can be this low because the ramp no longer lies: it paints `min(HEIGHT, hidden)` px, so at
        the floor the strip is 4 px of invisible clutter rather than a 24 px claim about content the reader can reach.
        """
        top_px, bottom_px = self.edge_fade_hidden_amounts()
        return (top_px >= _EDGE_FADE_MIN_OVERFLOW,
                bottom_px >= _EDGE_FADE_MIN_OVERFLOW)

    def _sync_edge_fade(self, *args, force: bool = False) -> None:
        # Lazily builds the overlay on the first real overflow; a fitting area
        # keeps returning None without allocating or laying out a child.
        fade = self._ensure_edge_fade()
        if fade is None:
            return
        visible = self.isVisible()
        viewport = self.viewport()
        # The ramp spans the area's own width, not the viewport's: the strip reserved for the overlay bar is INSIDE the
        # block and the content scrolls under it, so a ramp that stopped at the viewport left a bare column of text
        # beside the bar (reported 2026-12-10). The bar is raised above the ramp on the next two lines, so the bar
        # still paints over it.
        geometry = QRect(viewport.x(), viewport.y(), max(0, self.width() - viewport.x()), viewport.height())
        # A hidden page/tab can be laid out to its final size without a Show or
        # Resize event; restating the ramp then moves the child a turn later
        # (on the 0ms sync) instead of settling with the page switch. Leave a
        # hidden ramp untouched; showEvent settles it once the area is visible.
        if visible and (force or geometry != fade.geometry()):
            fade.setGeometry(geometry)
        fade.set_colour(self.edge_fade_colour())
        fade.set_radius(self._corner_radius)
        fade.set_ramp_height(self.edge_fade_ramp_height())
        fade.set_overflow(*self.edge_fade_hidden_amounts())
        # The bars own the right/bottom edge; keep them above the ramp.
        self.custom_v_scrollbar.raise_()
        self.custom_h_scrollbar.raise_()

    def set_scrollbar_width(self, width: int) -> None:
        """Reserved gutter width (px) for the overlay bar.

        Takes effect on the next visibility sync; when content overflows
        the viewport keeps this many px clear on the right.
        """
        width = max(0, int(width))
        if self._scrollbar_width == width:
            return
        self._scrollbar_width = width
        self._update_scrollbar_visibility()

    def scrollbar_width(self) -> int:
        return self._scrollbar_width

    def set_scrollbar_gap(self, gap: int) -> None:
        """Gap (px) between the bar and the scroll area's right edge."""
        gap = max(0, int(gap))
        if self._scrollbar_gap == gap:
            return
        self._scrollbar_gap = gap
        self._update_scrollbar_visibility()

    def scrollbar_gap(self) -> int:
        return self._scrollbar_gap

    def set_horizontal_scrollbar_enabled(self, enabled: bool) -> None:
        """Show or hide the overlay horizontal thumb (default: shown).

        ``False`` is for hosts that draw their own horizontal control for
        this axis (e.g. a timeline footer bar): the overlay thumb is never
        made visible and no bottom viewport margin is reserved for it. The
        native ``QAbstractScrollArea`` horizontal scrollbar keeps its range,
        value and programmatic control — it is the scrolling mechanism, and
        disabling the overlay does not touch it. The vertical overlay thumb
        is unaffected.
        """
        enabled = bool(enabled)
        if self._h_scrollbar_enabled == enabled:
            return
        self._h_scrollbar_enabled = enabled
        self.custom_h_scrollbar.set_suppressed(not enabled)
        self._update_scrollbar_visibility()

    def horizontal_scrollbar_enabled(self) -> bool:
        return self._h_scrollbar_enabled

    def set_scrollbar_auto_hide(self, seconds: float | None) -> None:
        """Idle auto-hide for the overlay bars (default 1.2s; ``None`` keeps
        them always visible once shown)."""
        self.custom_v_scrollbar.set_auto_hide(seconds)
        self.custom_h_scrollbar.set_auto_hide(seconds)

    def scrollbar_auto_hide_seconds(self) -> float | None:
        return self.custom_v_scrollbar._auto_hide_seconds

    def set_scrollbar_config(self, config: OverlayScrollbarConfig) -> None:
        """Apply a whole scrollbar policy at once (live)."""
        self.set_reserve_scrollbar_space(config.reserve_space)
        self.set_scrollbar_width(config.reserve_width)
        self.set_scrollbar_gap(config.gap)
        self.set_scrollbar_auto_hide(config.auto_hide_seconds)
        self.set_scrollbar_policy(config.policy)

    def scrollbar_config(self) -> OverlayScrollbarConfig:
        """Current scrollbar policy as a config object."""
        return OverlayScrollbarConfig(
            reserve_space=self._reserve_scrollbar_space,
            reserve_width=self._scrollbar_width,
            gap=self._scrollbar_gap,
            auto_hide_seconds=self.custom_v_scrollbar._auto_hide_seconds,
            policy=self.custom_v_scrollbar.own_policy(),
        )

    def _scrollbar_bar_for_axis(self, axis: str) -> MinimalistScrollBar:
        key = str(axis).strip().lower()
        if key == "vertical":
            return self.custom_v_scrollbar
        if key == "horizontal":
            return self.custom_h_scrollbar
        raise ValueError(
            f"unknown scrollbar axis {axis!r}; expected 'vertical' or 'horizontal'"
        )

    def set_scrollbar_policy(
        self,
        policy: ScrollbarPolicy | None,
        *,
        axis: str | None = None,
    ) -> None:
        """Set a local scrollbar policy override for one axis or both.

        ``axis=None`` applies to both axes; ``"vertical"`` / ``"horizontal"``
        target one. ``policy=None`` clears the local override on the selected
        axis so it follows the global policy again.
        """
        if policy is not None and not isinstance(policy, ScrollbarPolicy):
            raise TypeError(
                "policy must be a ScrollbarPolicy or None, "
                f"got {type(policy).__name__}"
            )
        bars: tuple[MinimalistScrollBar, ...]
        if axis is None:
            bars = (self.custom_v_scrollbar, self.custom_h_scrollbar)
        else:
            bars = (self._scrollbar_bar_for_axis(axis),)
        for bar in bars:
            bar.set_policy(policy)

    def scrollbar_policy(self, axis: str = "vertical") -> ScrollbarPolicy:
        """Effective policy for ``axis`` (local override else global)."""
        return self._scrollbar_bar_for_axis(axis).policy()

    def overlay_scrollbar_inset(self) -> int:
        """Content-side clearance (px) content must leave for the bar.

        Non-zero only when ``reserve_scrollbar_space`` is off (the bar
        floats over the viewport instead of getting its own margin) and
        the bar is actually visible (content overflows). Always a single
        fixed value — the bar's maximum width (the state it takes while
        being dragged) plus a small margin — so hosts never need to chase
        the thumb's idle/hover/drag thickness. Callers that lay content
        out manually inside the scroll area can use this to avoid a fixed
        guess at the bar's width, and to skip the inset entirely when
        nothing scrolls.
        """
        if self._reserve_scrollbar_space or not self.custom_v_scrollbar.isVisible():
            return 0
        return self._scrollbar_width + self._scrollbar_gap + _OVERLAY_INSET_MARGIN

    def overlay_horizontal_scrollbar_inset(self) -> int:
        """Bottom clearance for the floating horizontal bar (mirror of
        :meth:`overlay_scrollbar_inset`)."""
        if self._reserve_scrollbar_space or not self.custom_h_scrollbar.isVisible():
            return 0
        return self._scrollbar_width + self._scrollbar_gap + _OVERLAY_INSET_MARGIN

    def set_corner_radius(self, radius: int):
        radius = max(0, int(radius))
        if self._corner_radius == radius:
            return
        self._corner_radius = radius
        self._apply_viewport_mask()
        # The ramp is clipped to the same radius; a host that re-states it on a
        # scale change must not leave the lazy overlay carrying the old radius
        # until the next scroll event. No-op when no ramp exists yet.
        self._sync_edge_fade()

    def _wheel_delta(self, angle: int, bar: QScrollBar) -> int:
        """Standard wheel step for one axis: lines × singleStep, or a page when lines == 0."""
        lines = QApplication.wheelScrollLines()
        step = max(1, int(bar.singleStep()))
        if lines == 0:
            viewport = self.viewport()
            span = (
                viewport.height()
                if bar.orientation() == Qt.Orientation.Vertical
                else viewport.width()
            )
            step = max(step, int(span * 0.8))
        else:
            step = max(step * lines, 1)
        # Qt convention: positive angleDelta (wheel up / finger up) moves
        # the viewport toward the top, i.e. decreases the scroll value.
        return int(round(angle / 120.0 * step))

    def showEvent(self, event):
        super().showEvent(event)
        # Settle the lazy ramp on Show, before the queued 0ms scrollbar sync.
        self._sync_edge_fade()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        """Apply the wheel immediately with Qt's standard per-notch step.

        A discrete notch moves ``wheelScrollLines() * singleStep()`` (no custom
        minimum floor, no animation); touchpad ``pixelDelta`` moves 1:1. A
        horizontal-only strip takes the wheel through the same helper; an axis
        with no scroll range ignores the event.
        """
        native = self.verticalScrollBar()
        if native.minimum() == native.maximum():
            # A strip that only overflows SIDEWAYS takes the wheel itself. Without this the vertical
            # axis had nothing to give and the event was ignored, so a one-line horizontal scroller -
            # a long command in a facts row, a path in a list - could only be moved by dragging a bar
            # that auto-hides (measured 2026-12-09: the owner's "wheel does not work on it").
            horizontal = self.horizontalScrollBar()
            if horizontal.minimum() == horizontal.maximum():
                event.ignore()
                return
            pixel = event.pixelDelta().y() or event.pixelDelta().x()
            if pixel:
                delta = -int(round(pixel))
            else:
                angle = event.angleDelta().y() or event.angleDelta().x()
                if not angle:
                    event.ignore()
                    return
                delta = -self._wheel_delta(angle, horizontal)
            horizontal.setValue(horizontal.value() + delta)
            self.custom_h_scrollbar._poke()   # the same module owns both; the bar shows while it moves
            event.accept()
            return
        pixel = event.pixelDelta().y()
        if pixel:
            delta = -int(round(pixel))
        else:
            angle = event.angleDelta().y()
            if not angle:
                event.ignore()
                return
            delta = -self._wheel_delta(angle, native)
        native.setValue(native.value() + delta)
        self.custom_v_scrollbar._poke()
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_scrollbars()
        self._sync_steps_from_native()
        self._sync_h_steps_from_native()
        self._apply_viewport_mask()
        self._sync_edge_fade()
        self._queue_scrollbar_sync()

    def _queue_scrollbar_sync(self):
        self._update_timer.start(0)

    def _apply_viewport_mask(self):
        viewport = self.viewport()
        if viewport is None:
            return
        radius = scaled_radius(self._corner_radius)
        if radius <= 0:
            viewport.clearMask()
            return
        path = rounded_rect_path(QRectF(viewport.rect()), (float(radius),) * 4)
        from sli_ui_toolkit.ui.windows.rounded_body import mask_widget_to_rounded_path

        mask_widget_to_rounded_path(viewport, path)

    def _on_scale_changed_radius(self, *_args: object) -> None:
        self._apply_viewport_mask()
        self._sync_edge_fade()

    def _enter_sync(self) -> bool:
        """Try entering a sync pass; False when already inside (cut it)."""
        if self._sync_depth > 0:
            try:
                self._sync_cuts += 1
                cuts = self._sync_cuts
            except Exception:
                cuts = 0
            # Spin breaker: a driver that never settles must not pin the
            # 0ms timer forever (that would turn the old crash into a hang).
            # Past the budget the cut stops re-arming; the next external
            # event (resize, value/range change) re-syncs naturally.
            if cuts <= 256:
                sdbg(
                    f"OverlayScrollArea sync re-entered at depth={self._sync_depth} "
                    f"(cut {cuts}, deferred re-sync queued)"
                )
                try:
                    self._queue_scrollbar_sync()
                except Exception:
                    pass
            else:
                sdbg(
                    f"OverlayScrollArea sync spin breaker tripped "
                    f"(cuts={cuts}, no re-arm)"
                )
            return False
        self._sync_depth += 1
        try:
            self._sync_entry_cuts = self._sync_cuts
        except Exception:
            pass
        return True

    def _exit_sync(self) -> None:
        try:
            self._sync_depth = max(0, self._sync_depth - 1)
            # Budget renews only on a pass with zero cuts of its own.
            if self._sync_depth == 0 and self._sync_cuts == self._sync_entry_cuts:
                self._sync_cuts = 0
        except Exception:
            pass

    def _sync_steps_from_native(self):
        if not self._enter_sync():
            return
        try:
            native = self.verticalScrollBar()
            self.custom_v_scrollbar.blockSignals(True)
            self.custom_v_scrollbar.setRange(native.minimum(), native.maximum())
            self.custom_v_scrollbar.setPageStep(native.pageStep())
            self.custom_v_scrollbar.setSingleStep(native.singleStep())
            self.custom_v_scrollbar.setValue(native.value())
            self.custom_v_scrollbar.blockSignals(False)
            self._update_scrollbar_visibility()
        finally:
            self._exit_sync()

    def _sync_h_steps_from_native(self):
        if not self._enter_sync():
            return
        try:
            native = self.horizontalScrollBar()
            self.custom_h_scrollbar.blockSignals(True)
            self.custom_h_scrollbar.setRange(native.minimum(), native.maximum())
            self.custom_h_scrollbar.setPageStep(native.pageStep())
            self.custom_h_scrollbar.setSingleStep(native.singleStep())
            self.custom_h_scrollbar.setValue(native.value())
            self.custom_h_scrollbar.blockSignals(False)
            self._update_scrollbar_visibility()
        finally:
            self._exit_sync()

    def _update_scrollbar_visibility(self, min_items_count=0):
        native_v = self.verticalScrollBar()
        native_h = self.horizontalScrollBar()
        v_show = native_v.maximum() > native_v.minimum()
        # A disabled overlay bar is never shown, so it also reserves no
        # margin — even while the native axis overflows.
        h_show = self._h_scrollbar_enabled and native_h.maximum() > native_h.minimum()
        sdbg(
            f"OverlayScrollArea visibility v_max={native_v.maximum()} v_min={native_v.minimum()} "
            f"h_max={native_h.maximum()} h_min={native_h.minimum()} "
            f"v_show={v_show} h_show={h_show} h_enabled={self._h_scrollbar_enabled} "
            f"reserve={self._reserve_scrollbar_space}"
        )
        # `set_available`, not `set_animated_visible`: the bar's presence is reserved by the host either way, and the
        # widget itself only appears once the user actually scrolls/hovers it.
        self.custom_v_scrollbar.set_available(v_show)
        self.custom_h_scrollbar.set_available(h_show)
        # Keep the browser-style hover hold in step with availability: a bar that starts overflowing
        # while the pointer is already inside the area wakes without waiting for the next mouse move.
        self.custom_v_scrollbar.set_wake_hold(bool(getattr(self, "_pointer_over_area", False) and v_show))
        self.custom_h_scrollbar.set_wake_hold(bool(getattr(self, "_pointer_over_area", False) and h_show))
        # The reserved strip is a CONSTANT, not a courtesy: reserving it only while the axis overflowed
        # made every width depend on the scroll position. Measured 2026-12-09 on the process page: the
        # General tab's content ended 16 px further out with a stage card closed than with it open,
        # because opening the card made the page overflow and the bar then took its 10 design px. A host
        # that asks for a reserve gets one whether or not the bar is up - that is the only way the
        # columns beside it can have one width.
        # The BOTTOM strip stays conditional on purpose: a permanent gutter under content that never
        # scrolls sideways is visible dead space, and the width was the reported defect. A disabled
        # overlay bar (host-owned axis) reserves nothing even on overflow.
        try:
            _rm = self._scrollbar_width if self._reserve_scrollbar_space else 0
            _bm = self._scrollbar_width if (self._reserve_scrollbar_space and h_show) else 0
            _i = self._content_inset
            self.setViewportMargins(_i, _i, _i + _rm, _i + _bm)
        except Exception:
            pass
        self._position_scrollbars()

    def _position_scrollbars(self):
        self._position_v_scrollbar()
        self._position_h_scrollbar()

    def _position_scrollbar(self):
        self._position_v_scrollbar()

    def _position_v_scrollbar(self):
        # Positioned even while hidden: an auto-hiding bar appears later, and a bar whose geometry was never set shows
        # at its construction size (measured: 14 px high against a 10 px reserved width).
        # Anchor to the scroll area's right edge so reserve_scrollbar_space=True
        # places the bar in the reserved gap rather than inside the viewport.
        sdbg(
            f"OverlayScrollArea position area_size={self.size()} viewport={self.viewport().geometry()} "
            f"scrollbar={self.custom_v_scrollbar.geometry()}"
        )
        self.custom_v_scrollbar.setGeometry(
            self.width() - self._scrollbar_width - self._scrollbar_gap,
            self.viewport().y(),
            self._scrollbar_width,
            self.viewport().height(),
        )
        sdbg(f"OverlayScrollArea position -> scrollbar={self.custom_v_scrollbar.geometry()}")

    def _position_h_scrollbar(self):
        if False:  # positioned even while hidden, see _position_v_scrollbar
            sdbg("OverlayScrollArea position: h-bar hidden, not positioned")
            return
        # Anchor to the scroll area's bottom edge (mirror of the right-edge
        # vertical bar); with reserve the bar sits in the margin gap.
        sdbg(
            f"OverlayScrollArea position h area_size={self.size()} viewport={self.viewport().geometry()} "
            f"scrollbar={self.custom_h_scrollbar.geometry()}"
        )
        self.custom_h_scrollbar.setGeometry(
            self.viewport().x(),
            self.height() - self._scrollbar_width - self._scrollbar_gap,
            self.viewport().width(),
            self._scrollbar_width,
        )
        sdbg(f"OverlayScrollArea position h -> scrollbar={self.custom_h_scrollbar.geometry()}")

    def _delayed_update_scrollbar(self):
        self._sync_steps_from_native()
        self._sync_h_steps_from_native()
        self._position_scrollbars()
        self._sync_edge_fade()


class SurfaceScrollArea(TokenOverrideMixin, OverlayScrollArea):
    """Scroll area that paints its surface from a theme token.

    Stock ``QScrollArea`` viewports and ``setWidget``-flipped content
    widgets auto-fill the QPalette ``Window`` role, which hosts keep darker
    than the dialog surface token (dark ``Window`` ``#1e1e1e`` vs
    ``dialog.background`` ``#2b2b2b``) — transparent content then renders on
    a near-black substrate.

    The surface is the scroll area's own ``background-color`` (a
    widget-level stylesheet survives ``QStyle::polish`` at ``show()``,
    which per-widget palettes do not), with the viewport and the content
    widget pinned transparent via attributes. A ``paintEvent`` fill is NOT
    possible here: ``QPainter`` on a ``QAbstractScrollArea`` in its own
    paint event is inactive (Qt special-cases scroll-area painting), and a
    stylesheet on the viewport/content would put ``QStyleSheetStyle`` on
    the blitted path — a full viewport repaint per scroll step (visible
    jerk on relayout-heavy content). The corner mask is disabled for the
    same reason. ``surface_token=None`` clears the stylesheet and lets an
    ancestor that paints the surface (e.g. a pane fill) show through. The
    color is re-read on ``theme_changed`` so palette overrides via
    ``set_color`` take effect.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        surface_token: str | None = "surface.background",
        fade_token: str | None = None,
        corner_radius: int = 0,
        **scroll_area_options,
    ) -> None:
        # Everything OverlayScrollArea accepts (content_inset, reserve policy,
        # scrollbar width/gap, corner radius, widget_resizable) is forwarded:
        # the surface token is the only thing this subclass adds, and a host
        # that replaces a stock scroll area needs both the surface answer and
        # the stock geometry.
        super().__init__(parent, **scroll_area_options)
        # The host states the PLATE's radius: the viewport mask and the edge ramp both follow it, so a rounded plate
        # stays rounded under the fade. A host with a square plate passes 0 (the default).
        self.set_corner_radius(corner_radius)
        self._surface_token: str | None = None
        self.viewport().setAutoFillBackground(False)
        try:
            ThemeManager.get_instance().theme_changed.connect(
                self._on_theme_changed
            )
        except Exception:
            pass
        self._fade_token: str | None = None
        self.set_surface_token(surface_token)
        self.set_fade_token(fade_token)

    def set_surface_token(self, token: str | None) -> None:
        """Switch the surface between token fill and transparent mode."""
        self._surface_token = token
        if token is None:
            self.setStyleSheet("")
        else:
            color = QColor(resolve_token(self, token))
            self.setStyleSheet(f"background-color: {color.name()};")
        # Pin AFTER the stylesheet change: applying a background rule makes
        # QStyleSheetStyle flip autoFillBackground on for the content
        # widget, and clearing it (unpolish) restores the flip — an
        # attribute would otherwise silently come back and paint the Window
        # role again.
        self._pin_content_transparent()

    def set_fade_token(self, token: str | None) -> None:
        """State the colour the edge ramp ends in, as a THEME TOKEN (``None`` = derive it from the surface).

        A scroll area whose content sits on a plate it does not own - a transparent body inside a table that paints the
        frame - can derive that colour through the shared helper's ancestor walk (a painted plate's
        ``painted_surface_colour()`` or a ``SurfacePanel`` token). This remains the host escape hatch for a painted
        surface the walk cannot see, and is re-resolved on every theme switch next to its own surface.
        """
        self._fade_token = token
        self._restate_fade_token()

    def _restate_fade_token(self) -> None:
        # `edge_fade_colour()` reads the live theme token, and the shared
        # helper walks the painted surface; a restate just re-syncs the ramp.
        self._sync_edge_fade(force=True)

    def setWidget(self, widget):  # noqa: N802
        super().setWidget(widget)
        self._pin_content_transparent()

    def _pin_content_transparent(self) -> None:
        content = self.widget()
        if content is not None:
            # QScrollArea.setWidget flips autoFillBackground on for the
            # content widget; an attribute survives polish, unlike palette.
            content.setAutoFillBackground(False)

    def _on_theme_changed(self, *_args) -> None:
        # Bound method, so the connection dies with the widget; a lambda
        # would survive the widget and raise on the deleted C++ view.
        try:
            self.set_surface_token(self._surface_token)
            self._restate_fade_token()
        except RuntimeError:
            pass

    def _on_token_overrides_changed(self) -> None:
        # Re-apply the surface stylesheet so a per-instance override of the
        # surface token takes effect; edge fade re-syncs against the painted plate.
        try:
            self.set_surface_token(self._surface_token)
            self._restate_fade_token()
        except RuntimeError:
            pass
