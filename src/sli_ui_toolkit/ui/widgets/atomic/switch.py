from __future__ import annotations
from sli_ui_toolkit.ui.inspector.spec import InspectSpec, SpecField  # noqa: E402

from typing import TYPE_CHECKING, ClassVar

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRect, QRectF, QSize, Qt, Property, Signal
from PySide6.QtGui import QBrush, QColor, QCursor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from sli_ui_toolkit.i18n import get_current_language, tr, translation_events
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import apply_ui_font
from sli_ui_toolkit.ui.managers.ui_metrics import connect_weak_slot, AXIS_FONT, AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_FONT, AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.helpers import (
    TokenOverrideMixin,
    register_hover_widget,
    resolve_token,
)
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import crisp_stroke_rect
from sli_ui_toolkit.ui.widgets.text.plain import line_box, line_height, paint_plain_block, text_advance

if TYPE_CHECKING:
    from sli_ui_toolkit.ui.widget_descriptor import WidgetDescriptor


class Switch(QWidget, TokenOverrideMixin):
    inspect_spec: ClassVar[InspectSpec]
    widget_descriptor: ClassVar["WidgetDescriptor"]

    checkedChanged = Signal(bool)
    toggled = checkedChanged

    TRACK_WIDTH = 44
    TRACK_HEIGHT = 22
    KNOB_DIAMETER = 12
    PADDING = 2
    KNOB_MARGIN = 2

    TEXT_SPACING = 6

    TRACK_RADIUS = TRACK_HEIGHT // 2

    #: Design px reserved around the track so the keyboard focus ring (drawn on
    #: the widget boundary, ``focus_ring.paint_focus_ring``) cannot overlap the
    #: track: the track used to start at x=0 with the widget height equal to the
    #: track height, so a ring had nowhere to land (owner report 2026-10-19:
    #: "кольцо наползает на геометрию свитча"; the Slider has its own slack and
    #: was fine).
    RING_GUTTER = 2

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._theme = ThemeManager.get_instance()
        self._checked: bool = False
        self._hover: float = 0.0
        self._hover_active: bool = False
        self._progress: float = 0.0
        # Keyboard-focus ring modality (see focusInEvent): the switch paints its
        # own ring, so with no flag it showed NO focus indication at all — the
        # owner's "you cannot tell whether the switch has focus" (2026-10-19).
        self._keyboard_focus: bool = False

        self._show_text: bool = True

        self._on_text: str = "On"
        self._off_text: str = "Off"
        self._initialize_translations()

        self._anim = QPropertyAnimation(self, b"progress", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._hover_anim = QPropertyAnimation(self, b"hover", self)
        self._hover_anim.setDuration(120)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        connect_weak_slot(self._theme.theme_changed, self, "update")
        register_hover_widget(self)
        # State text (On/Off) is painted natively with widget.font(); pin the
        # scaled UI face and re-resolve on a metrics change — the track/knob
        # scale with the factor and the state text with the UI font.
        apply_ui_font(self)
        connect_ui_metrics(
            self, self.on_scale_changed, axes=frozenset({AXIS_FONT, AXIS_SCALE})
        )

    def on_scale_changed(self, *_args: object) -> None:
        self.updateGeometry()
        self.update()

    def get_progress(self) -> float:
        return self._progress

    def set_progress(self, v: float):
        self._progress = max(0.0, min(1.0, float(v)))
        self.update()

    progress = Property(float, fget=get_progress, fset=set_progress)

    def get_hover(self) -> float:
        return self._hover

    def set_hover(self, v: float):
        self._hover = max(0.0, min(1.0, float(v)))
        self.update()

    hover = Property(float, fget=get_hover, fset=set_hover)

    def isChecked(self) -> bool:  # noqa: N802
        return self._checked

    def setChecked(self, checked: bool):  # noqa: N802
        """Set the state PROGRAMMATICALLY: the knob snaps, it never animates.

        Restoring a saved value (the font flyout re-applies its settings on every
        open) must not look like the user flipping the switch: the animation made
        a remembered "on" paint as off for the first frames and slide on
        (owner report 2026-10-22). Only a user gesture animates - see
        :meth:`toggle`.
        """
        self._set_checked_state(checked, animate=False)

    def toggle(self) -> None:
        """Flip the state as a USER gesture (click / key): animate when seen."""
        self._set_checked_state(not self._checked, animate=True)

    def _set_checked_state(self, checked: bool, *, animate: bool) -> None:
        checked = bool(checked)
        if self._checked == checked:
            return
        self._checked = checked
        if animate:
            self._animate_to_state(checked)
        else:
            self._anim.stop()
            self.set_progress(1.0 if checked else 0.0)

        if checked and self._hover > 0.01:
            self._hover_active = False
            self._animate_hover(False)

        self.checkedChanged.emit(checked)

    def set_state_texts(self, on_text: str, off_text: str):
        if on_text != self._on_text or off_text != self._off_text:
            self._on_text = str(on_text)
            self._off_text = str(off_text)
            self.updateGeometry()
            self.update()

    def set_show_state_text(self, show: bool):
        if bool(show) != self._show_text:
            self._show_text = bool(show)
            self.updateGeometry()
            self.update()

    def _initialize_translations(self):
        self._on_text = "On"
        self._off_text = "Off"
        try:
            current_language = get_current_language()
            self._on_text = tr("common.switch.on", current_language, "On")
            self._off_text = tr("common.switch.off", current_language, "Off")
            connect_weak_slot(
                translation_events().language_changed,
                self, "_on_language_changed",
            )
        except Exception:
            pass

    def update_translations(self):
        try:
            current_language = get_current_language()
            self.set_state_texts(
                tr("common.switch.on", current_language, "On"),
                tr("common.switch.off", current_language, "Off"),
            )
        except Exception:
            self.set_state_texts("On", "Off")

    def _on_language_changed(self, lang_code: str):
        self.set_state_texts(
            "On" if not lang_code else self._translate_key("common.switch.on", lang_code, "On"),
            "Off" if not lang_code else self._translate_key("common.switch.off", lang_code, "Off"),
        )

    @staticmethod
    def _translate_key(key: str, lang_code: str, fallback: str) -> str:
        try:
            return tr(key, lang_code, fallback)
        except Exception:
            return fallback

    def sizeHint(self) -> QSize:
        gutter = scaled_px(self.RING_GUTTER)
        base_w = scaled_px(self.TRACK_WIDTH) + gutter * 2
        base_h = scaled_px(self.TRACK_HEIGHT) + gutter * 2
        if self._show_text:
            font = self.font()
            text_w = max(
                text_advance(font, self._on_text),
                text_advance(font, self._off_text),
            )
            base_w += scaled_px(self.TEXT_SPACING) + text_w

            base_h = max(base_h, line_height(font) + gutter * 2)
        return QSize(base_w, base_h)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.pos()):
            self.toggle()
            e.accept()
        else:
            super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.toggle()
            e.accept()
            return
        super().keyPressEvent(e)

    def focusInEvent(self, e):
        # Ring modality resolved centrally via NavigationManager (as Slider):
        # input device is the source of truth, the reason is only a hint — a
        # mouse click must not paint a ring.
        reason = getattr(e, "reason", lambda: None)()
        try:
            from sli_ui_toolkit.ui.managers.navigation_manager import (
                resolve_keyboard_focus,
            )

            self._keyboard_focus = resolve_keyboard_focus(reason)
        except Exception:
            self._keyboard_focus = reason not in (
                Qt.FocusReason.MouseFocusReason,
                Qt.FocusReason.MenuBarFocusReason,
                Qt.FocusReason.PopupFocusReason,
            )
        self.update()
        super().focusInEvent(e)

    def focusOutEvent(self, e):
        self._keyboard_focus = False
        self.update()
        super().focusOutEvent(e)

    def enterEvent(self, e):
        self.setHoverActive(True)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.setHoverActive(False)
        super().leaveEvent(e)

    def hoverHitTest(self, pos) -> bool:
        point = pos.toPoint() if hasattr(pos, "toPoint") else pos
        return self.rect().contains(point)

    def setHoverActive(self, active: bool) -> None:
        if self._checked:
            self._hover_active = False
            if self._hover > 0.01:
                self._animate_hover(False)
            return
        active = bool(active)
        if self._hover_active == active:
            return
        self._hover_active = active
        self._animate_hover(active)

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Override-aware: the switch's own instance may restyle any of these
        # without touching a sibling or the theme.
        accent = resolve_token(self, "accent")
        disabled = not self.isEnabled()

        track_on = accent
        track_off = QColor(0, 0, 0, 0)
        # The hover wash and the disabled track are the switch's own states (they used to be the dialog button's
        # plate and an un-dimmed accent), so a host can restyle a switch without touching dialogs.
        track_hover_overlay = QColor(resolve_token(self, "switch.track.hover"))
        track_hover_overlay.setAlpha(int(100 * self._hover))

        knob_on = resolve_token(self, "switch.knob.on")
        knob_off = resolve_token(self, "switch.knob.off")
        knob_border = resolve_token(self, "switch.knob.border")

        w = self.width()
        h = self.height()

        ascent, descent, height = line_box(self.font())
        text = self._on_text if self._checked else self._off_text
        text_w = text_advance(self.font(), text) if self._show_text else 0
        track_w = scaled_px(self.TRACK_WIDTH)
        track_h = scaled_px(self.TRACK_HEIGHT)
        gutter = scaled_px(self.RING_GUTTER)
        track_rect = QRectF(
            gutter, (h - track_h) / 2.0, float(track_w), float(track_h)
        )
        radius = track_rect.height() / 2.0

        track_color = self._lerp_color(track_off, track_on, self._progress)
        if disabled:
            track_color = resolve_token(self, "switch.track.disabled")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(track_color))
        fill_rect = track_rect.adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(fill_rect, radius - 0.5, radius - 0.5)

        if self._hover > 0.01 and not self._checked and not disabled:
            painter.setBrush(QBrush(track_hover_overlay))
            painter.drawRoundedRect(fill_rect, radius - 0.5, radius - 0.5)

        if not self._checked:
            border_color = resolve_token(self, "switch.track.off.border")
            pen = QPen(border_color)
            pen.setWidthF(1.0)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(crisp_stroke_rect(track_rect, 1.0), radius, radius)

        knob_d = scaled_px(self.KNOB_DIAMETER)
        x_min = scaled_px(self.PADDING) + scaled_px(self.KNOB_MARGIN)
        x_max = track_rect.width() - scaled_px(self.PADDING) - scaled_px(self.KNOB_MARGIN) - knob_d
        x = x_min + (x_max - x_min) * self._progress
        y = track_rect.top() + (track_rect.height() - knob_d) / 2.0

        knob_rect = QRectF(x, y, float(knob_d), float(knob_d))
        knob_color = self._lerp_color(knob_off, knob_on, self._progress)
        painter.setBrush(QBrush(knob_color))
        painter.setPen(QPen(knob_border, 1))
        painter.drawEllipse(knob_rect)

        if self._show_text and text_w > 0:
            text_color = resolve_token(
                self, "switch.text.disabled" if disabled else "switch.text"
            )
            painter.setPen(QPen(text_color))
            text_x = int(track_rect.right()) + scaled_px(self.TEXT_SPACING)
            text_y = int((h + ascent - descent) / 2)
            text_rect = QRect(
                text_x,
                text_y - ascent,
                max(0, w - text_x),
                height,
            )
            paint_plain_block(
                painter, text_rect, self.font(), text,
                Qt.AlignmentFlag.AlignLeft, wrap=False,
            )

        if self._keyboard_focus and self.hasFocus():
            # The switch had no focus indication at all before: it paints itself
            # and never attached Button's FocusLayer (owner report 2026-10-19).
            from sli_ui_toolkit.ui.widgets.atomic.focus_ring import paint_focus_ring

            paint_focus_ring(self, painter, self._theme)

    @staticmethod
    def _lerp(a: float, b: float, t: float) -> float:
        return a + (b - a) * t

    @classmethod
    def _lerp_color(cls, c1: QColor, c2: QColor, t: float) -> QColor:
        return QColor(
            int(cls._lerp(c1.red(), c2.red(), t)),
            int(cls._lerp(c1.green(), c2.green(), t)),
            int(cls._lerp(c1.blue(), c2.blue(), t)),
            int(cls._lerp(c1.alpha(), c2.alpha(), t)),
        )

    def _animate_to_state(self, checked: bool):
        target = 1.0 if checked else 0.0
        self._anim.stop()
        if not self.isVisible():
            # Nothing to animate before the first show (or while the panel is
            # closed): starting from the current 0.0 painted an OFF first frame
            # and slid the knob on afterwards (owner report 2026-10-22: a
            # toggle created already-on must be on in its first frame).
            self.set_progress(target)
            return
        self._anim.setStartValue(self._progress)
        self._anim.setEndValue(target)
        self._anim.start()

        if not checked and self.hoverHitTest(self.mapFromGlobal(QCursor.pos())):
            self.setHoverActive(True)

    def _animate_hover(self, on: bool):
        animation = getattr(self, "_hover_anim", None)
        if animation is None:
            # A hover sweep can reach the control between its registration in `Button.__init__` and the line that builds
            # the animation: a window deactivate during construction then raised AttributeError out of an app-wide event
            # filter, and pytest-qt reported the whole test as a CALL ERROR (measured 2026-12-04, full suite only).
            self.set_hover(1.0 if on else 0.0)
            return
        animation.stop()
        animation.setStartValue(self._hover)
        animation.setEndValue(1.0 if on else 0.0)
        animation.start()

Switch.inspect_spec = InspectSpec(
    family="Switch",
    state=(
        SpecField("checked", "isChecked"),
        SpecField("hover", "_hover", private=True),
        SpecField("progress", "_progress", private=True),
        SpecField("show_state_text", "_show_text", private=True),
        SpecField("on_text", "_on_text", private=True),
        SpecField("off_text", "_off_text", private=True),
    ),
    token_family=(
        "switch.knob.on",
        "switch.knob.off",
        "switch.track.off.border",
        "switch.track.hover",
        "switch.track.disabled",
        "switch.text",
        "switch.text.disabled",
        "accent",
    ),
    docs='docs/user/INPUTS_API.md',
)

from sli_ui_toolkit.ui.widget_descriptor import InspectSection, WidgetDescriptor
Switch.widget_descriptor = WidgetDescriptor(
    family=Switch.inspect_spec.family,
    inspect=InspectSection(
        config=getattr(Switch.inspect_spec, 'config', ()),
        state=Switch.inspect_spec.state,
        token_family=getattr(Switch.inspect_spec, 'token_family', ()),
        regions=getattr(Switch.inspect_spec, 'regions', False),
        layers=getattr(Switch.inspect_spec, 'layers', False),
        docs=getattr(Switch.inspect_spec, 'docs', ''),
    ),
)