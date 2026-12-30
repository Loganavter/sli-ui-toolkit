from __future__ import annotations
from sli_ui_toolkit.ui.inspector.spec import InspectSpec, SpecField  # noqa: E402

import time
from typing import TYPE_CHECKING, Callable, ClassVar

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPointF, QPropertyAnimation, QRect, QRectF, QSize, Qt, Property
from PySide6.QtGui import QBrush, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import QSlider

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.ui.widgets.helpers import (
    TokenOverrideMixin,
    WheelScrollPolicyMixin,
    register_hover_widget,
    resolve_token,
)
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import (
    crisp_stroke_rect,
    rounded_rect_path,
    set_rounded_clip,
)

if TYPE_CHECKING:
    from sli_ui_toolkit.ui.widget_descriptor import WidgetDescriptor

TrackPainter = Callable[[QPainter, QRectF], None]


class Slider(WheelScrollPolicyMixin, TokenOverrideMixin, QSlider):
    """Rounded-track slider with an animated thumb.

    Supports both orientations (the track/thumb geometry is orientation-aware,
    not just the inherited value semantics), a configurable track thickness
    and thumb radius, and an optional ``track_painter`` hook so callers can
    fill the track with arbitrary content (a gradient, a checkerboard, ...)
    instead of the default flat theme-color track. When a custom painter is
    supplied the usual accent "value fill" overlay can be turned off via
    ``show_value_fill=False`` for content (hue/alpha strips) where the full
    track is always meaningful and there is no "progress" to shade in.
    """

    inspect_spec: ClassVar[InspectSpec]
    widget_descriptor: ClassVar["WidgetDescriptor"]

    TRACK_HEIGHT = 5
    RADIUS = 8
    MARGIN = 10

    # Held-arrow-key step acceleration: a single tap moves by the
    # configured singleStep (fine adjustment), but holding the key ramps
    # the effective step up over _ACCEL_RAMP_SECONDS, so crossing a wide
    # range (e.g. 1..1000) doesn't take dozens of individual key-repeat
    # ticks. Quadratic ease-in keeps the first ~150-200ms of a hold at
    # close to the base step (still feels like discrete nudges) before
    # accelerating hard toward _ACCEL_MAX_MULTIPLIER.
    _ACCEL_RAMP_SECONDS = 1.5
    _ACCEL_MAX_MULTIPLIER = 30.0

    # Keys that adjust the value while EDIT MODE is active. The canonical
    # VALUE_EDIT capability sends arrows through ``adjust(direction)``; WASD is
    # the 2-D-surface convention the owner asked for. None of these adjust the
    # value while merely navigating.
    _WASD_DIRECTIONS: ClassVar[dict[int, str]] = {
        Qt.Key.Key_A: "left",
        Qt.Key.Key_D: "right",
        Qt.Key.Key_W: "up",
        Qt.Key.Key_S: "down",
    }
    _DIRECTION_KEYS: ClassVar[dict[str, int]] = {
        "left": Qt.Key.Key_Left,
        "right": Qt.Key.Key_Right,
        "up": Qt.Key.Key_Up,
        "down": Qt.Key.Key_Down,
    }
    _NAV_ARROWS: ClassVar[frozenset[int]] = frozenset(
        {
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
        }
    )

    def __init__(
        self,
        orientation: Qt.Orientation = Qt.Orientation.Horizontal,
        parent=None,
        *,
        wheel_requires_focus: bool = False,
        track_thickness: float | None = None,
        thumb_radius: float | None = None,
        track_painter: TrackPainter | None = None,
        show_value_fill: bool = True,
    ):
        super().__init__(orientation, parent)
        self.init_wheel_scroll_policy(wheel_requires_focus=wheel_requires_focus)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._hovered = False
        self._pressed = False
        self._keyboard_focus = False
        self._editing = False
        self._edit_entry_value = 0
        self._track_thickness = float(track_thickness) if track_thickness is not None else float(self.TRACK_HEIGHT)
        self._thumb_radius = float(thumb_radius) if thumb_radius is not None else float(self.RADIUS)
        self._track_painter = track_painter
        self._show_value_fill = bool(show_value_fill)
        self._inner_scale_current = 0.50
        self._inner_anim = QPropertyAnimation(self, b"innerScale", self)
        self._inner_anim.setDuration(140)
        self._inner_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.theme_manager = ThemeManager.get_instance()
        self.theme_manager.theme_changed.connect(self.update)
        if self.maximum() == 99 and self.minimum() == 0:
            self.setMaximum(100)

        register_hover_widget(self)
        connect_ui_metrics(self, self.on_scale_changed, axes=frozenset({AXIS_SCALE}))

    def on_scale_changed(self, *_args: object) -> None:
        self.updateGeometry()
        self.update()

    def get_inner_scale(self) -> float:
        return self._inner_scale_current

    def set_inner_scale(self, v: float):
        v = max(0.0, min(1.0, float(v)))
        if abs(v - self._inner_scale_current) > 1e-4:
            self._inner_scale_current = v
            self.update()

    innerScale = Property(float, fget=get_inner_scale, fset=set_inner_scale)

    def setTrackThickness(self, px: float) -> None:
        self._track_thickness = max(1.0, float(px))
        self.updateGeometry()
        self.update()

    def trackThickness(self) -> float:
        return self._track_thickness

    def setThumbRadius(self, px: float) -> None:
        self._thumb_radius = max(1.0, float(px))
        self.updateGeometry()
        self.update()

    def thumbRadius(self) -> float:
        return self._thumb_radius

    def setTrackPainter(self, painter_fn: TrackPainter | None) -> None:
        """Paint the track content with ``painter_fn(painter, rect)`` instead of a flat fill.

        ``rect`` is the track's local, already-rounded-corner-clipped groove
        rect (origin at the widget's groove position) — draw into it like any
        other clipped paint operation (gradients, tiled patterns, ...).
        """
        self._track_painter = painter_fn
        self.update()

    def setShowValueFill(self, enabled: bool) -> None:
        self._show_value_fill = bool(enabled)
        self.update()

    def showValueFill(self) -> bool:
        return self._show_value_fill

    def _is_horizontal(self) -> bool:
        return self.orientation() == Qt.Orientation.Horizontal

    def _target_inner_scale(self) -> float:
        if self._pressed:
            return 0.40
        if self._hovered:
            return 0.60
        return 0.50

    def _animate_inner_to_target(self):
        target = self._target_inner_scale()
        if abs(target - self._inner_scale_current) < 1e-4:
            return
        self._inner_anim.stop()
        self._inner_anim.setStartValue(self._inner_scale_current)
        self._inner_anim.setEndValue(target)
        self._inner_anim.start()

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        fm_h = self.fontMetrics().height()
        pad = scaled_px(5)
        cross = max(
            scaled_px(2 * self._thumb_radius + 2),
            scaled_px(self._track_thickness) + 2 * pad,
            fm_h + pad,
        )
        if self._is_horizontal():
            return QSize(base.width(), max(base.height(), int(round(cross))))
        return QSize(max(base.width(), int(round(cross))), base.height())

    def minimumSizeHint(self) -> QSize:
        sh = self.sizeHint()
        if self._is_horizontal():
            return QSize(60, sh.height())
        return QSize(sh.width(), 60)

    def _groove_rect(self) -> QRectF:
        r = self.rect()
        thickness = scaled_px(self._track_thickness)
        margin = scaled_px(self.MARGIN)
        if self._is_horizontal():
            y = r.center().y() - thickness / 2
            return QRectF(margin, y, max(1.0, r.width() - 2 * margin), thickness)
        x = r.center().x() - thickness / 2
        return QRectF(x, margin, thickness, max(1.0, r.height() - 2 * margin))

    def thumbCenter(self) -> QPoint:
        """Public accessor for the thumb's current center, local coordinates."""
        return self._thumb_center()

    def flyoutAnchorRect(self) -> QRect:
        """Narrow flyout anchoring (see ``surface_anchor_rect``) to a small
        square centered on the thumb, instead of the whole track -- a value
        flyout anchored to this widget then tracks the handle as it moves
        along the track rather than staying pinned to the track's center."""
        center = self._thumb_center()
        r = scaled_px(self._thumb_radius)
        return QRect(center.x() - r, center.y() - r, 2 * r, 2 * r)

    def _thumb_center(self) -> QPoint:
        groove = self._groove_rect()
        span = self.maximum() - self.minimum()
        t = 0.0 if span <= 0 else (self.value() - self.minimum()) / span
        if self._is_horizontal():
            x = groove.left() + groove.width() * t
            return QPoint(int(round(x)), int(round(groove.center().y())))
        # Vertical convention: minimum at the bottom, maximum at the top.
        y = groove.bottom() - groove.height() * t
        return QPoint(int(round(groove.center().x())), int(round(y)))

    def _is_point_in_thumb(self, p: QPoint) -> bool:
        c = self._thumb_center()
        dx = p.x() - c.x()
        dy = p.y() - c.y()
        hit_r = scaled_px(self._thumb_radius) + scaled_px(4)
        return (dx * dx + dy * dy) <= (hit_r * hit_r)

    def hoverHitTest(self, pos) -> bool:
        point = pos.toPoint() if hasattr(pos, "toPoint") else pos
        return self._is_point_in_thumb(point)

    def setHoverActive(self, active: bool) -> None:
        active = bool(active)
        if active != self._hovered:
            self._hovered = active
            self._animate_inner_to_target()
            self.update()

    def _axis_coord(self, pos: QPoint) -> float:
        return pos.x() if self._is_horizontal() else pos.y()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            # The value moves to the pointer FIRST, so a consumer that commits on `sliderPressed` (the preview's
            # timeline scrubber) announces the position the user asked for, not the one the thumb was left at.
            if not self._is_point_in_thumb(e.pos()):
                self._set_value_from_pos(self._axis_coord(e.pos()))
            self._pressed = True
            self._animate_inner_to_target()
            # This widget draws the groove and owns the pointer, so the base class's press handling never runs - and
            # with it the whole drag contract. `setSliderDown(True)` is what emits `sliderPressed`; without it every
            # consumer of the standard signals was silently dead (measured 2026-11-25: the preview timeline moved its
            # thumb and never asked the host to seek).
            self.setSliderDown(True)
            e.accept()
            self.update()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._pressed:
            self._set_value_from_pos(self._axis_coord(e.pos()))
            e.accept()
            self.update()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._pressed:
            self._pressed = False
            self._animate_inner_to_target()
            # The counterpart of the press: `setSliderDown(False)` emits `sliderReleased`.
            self.setSliderDown(False)
            self.update()
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def wheelEvent(self, e):
        if not self.shouldHandleWheelEvent(e):
            return

        angle = e.angleDelta()
        # Prefer the horizontal component when present -- a horizontal
        # trackpad swipe or Shift+wheel reports through angleDelta().x(),
        # not .y() -- so both scroll directions drive the slider regardless
        # of its own orientation, same convention as adaptive_tab_strip's
        # wheelEvent.
        delta = angle.x() if angle.x() != 0 else angle.y()
        if delta == 0:
            return
        # //100 (1 notch == 1% of the range) took ~100 notches to cross the
        # whole slider -- //40 (2.5% per notch, 1 physical mouse click ==
        # 120 units) is a full traverse in ~40 clicks instead. Scaled by
        # notch count so higher-resolution wheels/trackpads (which report
        # several hundred units per gesture) still move proportionally, not
        # by a single low-res-mouse-sized step per event.
        step = max(1, (self.maximum() - self.minimum()) // 40)
        notches = max(1, round(abs(delta) / 120))
        step *= notches
        if delta > 0:
            self.setValue(min(self.maximum(), self.value() + step))
        elif delta < 0:
            self.setValue(max(self.minimum(), self.value() - step))
        e.accept()

    def focusInEvent(self, event):
        # Ring modality resolved centrally via NavigationManager (4.2.4):
        # input device is the source of truth, reason is only a hint.
        reason = getattr(event, "reason", lambda: None)()
        try:
            from sli_ui_toolkit.ui.managers.navigation_manager import (
                resolve_keyboard_focus,
            )

            self._keyboard_focus = resolve_keyboard_focus(reason)
        except Exception:
            # degraded, no manager
            self._keyboard_focus = reason not in (
                Qt.FocusReason.MouseFocusReason,
                Qt.FocusReason.MenuBarFocusReason,
                Qt.FocusReason.PopupFocusReason,
            )
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self._keyboard_focus = False
        if self._editing:
            # Focus leaving the slider ends edit mode with the value as-is
            # (Enter/Esc are the explicit exits; this is the implicit one).
            self._editing = False
        self.update()
        super().focusOutEvent(event)

    def is_editing(self) -> bool:
        """True while the explicit edit mode is active (the value-edit contract)."""
        return self._editing

    def beginEdit(self) -> None:  # noqa: N802 - canonical capability hook
        self._enter_edit_mode()

    def commitEdit(self) -> None:  # noqa: N802 - canonical capability hook
        self._leave_edit_mode(commit=True)

    def revertEdit(self) -> None:  # noqa: N802 - canonical capability hook
        self._leave_edit_mode(commit=False)

    def adjust(self, direction: str) -> None:
        key = self._DIRECTION_KEYS.get(str(direction))
        if key is None:
            return
        event = QKeyEvent(
            QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier
        )
        self._adjust_value_by_arrow(key, event)

    def _enter_edit_mode(self) -> None:
        self._editing = True
        self._edit_entry_value = self.value()
        self.update()

    def _leave_edit_mode(self, *, commit: bool) -> None:
        self._editing = False
        if not commit:
            self.setValue(self._edit_entry_value)
        self.update()

    def showEvent(self, event):  # noqa: N802 - Qt API
        super().showEvent(event)
        self._declare_navigation_surface()

    def _declare_navigation_surface(self) -> None:
        from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
        from sli_ui_toolkit.ui.managers.navigation_model import (
            NavigationControl,
            NavigationRegion,
        )

        edges = {"up": "yield", "down": "yield", "left": "yield", "right": "yield"}
        NavigationManager.get_instance().declare_surface(
            self,
            [
                NavigationRegion(
                    layout="rows",
                    id="slider",
                    rows=[[NavigationControl(self)]],
                    edges=edges,
                )
            ],
            kind="base",
        )

    def keyPressEvent(self, event):
        key = event.key()
        if key in self._NAV_ARROWS:
            # The canonical VALUE_EDIT capability routes arrows to adjust();
            # a direct native arrow never changes the value.
            event.ignore()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._editing:
                self._leave_edit_mode(commit=True)
            else:
                self._enter_edit_mode()
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            if self._editing:
                self._leave_edit_mode(commit=False)
                event.accept()
                return
            super().keyPressEvent(event)
            return
        if self._editing:
            direction = self._WASD_DIRECTIONS.get(key)
            if direction is not None:
                self.adjust(direction)
                event.accept()
                return
            super().keyPressEvent(event)
            return
        super().keyPressEvent(event)

    def _adjust_value_by_arrow(self, arrow_key: int, event) -> None:
        now = time.monotonic()
        if not event.isAutoRepeat():
            self._accel_hold_start = now
        elapsed = now - getattr(self, "_accel_hold_start", now)
        t = min(1.0, elapsed / self._ACCEL_RAMP_SECONDS)
        multiplier = 1.0 + (t * t) * (self._ACCEL_MAX_MULTIPLIER - 1.0)
        base_step = self.singleStep()
        accel_step = max(base_step, int(round(base_step * multiplier)))
        # Borrow QAbstractSlider's own key-to-direction handling
        # (respects orientation/invertedAppearance/invertedControls) by
        # temporarily widening singleStep for this one event instead of
        # reimplementing that mapping here. WASD is translated to its arrow
        # first, so the same path drives both.
        self.setSingleStep(accel_step)
        try:
            if arrow_key == event.key():
                super().keyPressEvent(event)
            else:
                super().keyPressEvent(
                    QKeyEvent(
                        event.type(),
                        arrow_key,
                        event.modifiers(),
                        event.text(),
                        event.isAutoRepeat(),
                        event.count(),
                    )
                )
        finally:
            self.setSingleStep(base_step)

    def _set_value_from_pos(self, coord: float):
        groove = self._groove_rect()
        if self._is_horizontal():
            span_px = groove.width()
            if span_px <= 0:
                return
            t = (coord - groove.left()) / span_px
        else:
            span_px = groove.height()
            if span_px <= 0:
                return
            t = (groove.bottom() - coord) / span_px
        t = max(0.0, min(1.0, t))
        span = self.maximum() - self.minimum()
        new_val = int(round(self.minimum() + t * span))
        self.setValue(new_val)

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        groove = self._groove_rect()
        rectf = crisp_stroke_rect(groove, 1.0)
        corner = (rectf.height() if self._is_horizontal() else rectf.width()) / 2.0

        tm = self.theme_manager
        # The groove, its filled value and the thumb are the slider's own states: the outline used to be the dialog
        # border and the fill the shared accent, so a host could not restyle a slider without repainting dialogs.
        # ``resolve_token`` reads this slider's instance override first, so one slider can differ from its siblings.
        outline = resolve_token(self, "slider.track.unfilled")
        accent = resolve_token(self, "accent")
        disabled = not self.isEnabled()
        if disabled:
            value_color = resolve_token(self, "slider.track.disabled")
        elif self._hovered:
            value_color = resolve_token(self, "slider.track.hover")
        else:
            value_color = resolve_token(self, "slider.track.filled")

        painter.setPen(Qt.PenStyle.NoPen)
        if self._track_painter is not None:
            painter.save()
            clip_path = rounded_rect_path(rectf, (corner, corner, corner, corner))
            set_rounded_clip(painter, clip_path)
            self._track_painter(painter, rectf)
            painter.restore()
        else:
            base_bg = resolve_token(self, "slider.track.unfilled")
            painter.setBrush(QBrush(base_bg))
            painter.drawRoundedRect(rectf, corner, corner)

        if self._show_value_fill:
            span = max(1, self.maximum() - self.minimum())
            t = (self.value() - self.minimum()) / span
            if t > 0.0:
                painter.save()
                if self._is_horizontal():
                    clip_rect = QRectF(rectf.left(), rectf.top(), rectf.width() * t, rectf.height())
                else:
                    fill_h = rectf.height() * t
                    clip_rect = QRectF(rectf.left(), rectf.bottom() - fill_h, rectf.width(), fill_h)
                painter.setClipRect(clip_rect)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(value_color))
                painter.drawRoundedRect(rectf, corner, corner)
                painter.restore()

        painter.setPen(QPen(accent if self._editing else outline, 2 if self._editing else 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rectf, corner, corner)

        center = self._thumb_center()
        outer_r = scaled_px(self._thumb_radius)
        inner_scale = self._inner_scale_current

        # Editing affordance (see NAVIGATION.md §1): an accent border on the
        # groove + an accent thumb ring, so "the ring is on this slider"
        # (focus ring) reads differently from "this slider is being edited".
        # Reuses the focus-ring tokens rather than inventing a new look.
        outer_color = resolve_token(
            self, "slider.thumb.disabled" if disabled else "slider.thumb.outer"
        )
        painter.setPen(QPen(accent if self._editing else outline, 2 if self._editing else 1))
        painter.setBrush(QBrush(outer_color))
        painter.drawEllipse(center, outer_r, outer_r)

        inner_r = max(1.0, float(outer_r) * float(inner_scale))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(value_color))
        painter.drawEllipse(QPointF(float(center.x()), float(center.y())), inner_r, inner_r)

        if self._keyboard_focus and self.hasFocus():
            self._paint_focus_ring(painter, tm)

    def _paint_focus_ring(self, painter: QPainter, tm: ThemeManager) -> None:
        """Keyboard focus ring around the whole widget (shared helper).

        Matches Button's ``FocusLayer`` (accent colour/alpha, thickness, inset)
        — Slider has no layer-pipeline of its own to attach that to; the shared
        ``paint_focus_ring`` keeps this identical to the Switch's ring instead
        of forking a second look.
        """
        from sli_ui_toolkit.ui.widgets.atomic.focus_ring import paint_focus_ring

        paint_focus_ring(self, painter, tm)

Slider.inspect_spec = InspectSpec(
    family="Slider",
    state=(
        SpecField("value", "value"),
        SpecField("minimum", "minimum"),
        SpecField("maximum", "maximum"),
        SpecField("single_step", "singleStep"),
        SpecField("orientation", "orientation"),
        SpecField("hovered", "_hovered", private=True),
        SpecField("pressed", "_pressed", private=True),
    ),
    token_family=("slider.track.unfilled", "slider.track.filled", "slider.track.hover",
                  "slider.track.disabled", "slider.thumb.outer", "slider.thumb.disabled",
                  "accent"),
    docs='docs/user/INPUTS_API.md',
)

from sli_ui_toolkit.ui.widget_descriptor import InspectSection, WidgetDescriptor
Slider.widget_descriptor = WidgetDescriptor(
    family=Slider.inspect_spec.family,
    inspect=InspectSection(
        config=getattr(Slider.inspect_spec, 'config', ()),
        state=Slider.inspect_spec.state,
        token_family=getattr(Slider.inspect_spec, 'token_family', ()),
        regions=getattr(Slider.inspect_spec, 'regions', False),
        layers=getattr(Slider.inspect_spec, 'layers', False),
        docs=getattr(Slider.inspect_spec, 'docs', ''),
    ),
)

from sli_ui_toolkit.ui.managers.navigation_model import (  # noqa: E402
    ControlCapability as _ControlCapability,
    declare_control_capabilities as _declare_control_capabilities,
)

_declare_control_capabilities(
    Slider,
    capabilities={_ControlCapability.VALUE_EDIT},
)