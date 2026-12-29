"""The step-button gutter shared by toolkit inputs that take a number.

``TimeLineEdit`` grew this first (▲/▼ on the right, hold-to-repeat, a pressed
overlay); a numeric stepper needs exactly the same affordance. Keeping the
geometry, the repeat timers and the painting in one place is what stops the
next numeric control from being a bare text field — the complaint that started
this (2026-10-25: the AI settings page showed ``SpinBox`` rows that read as
plain line edits, with no way to step a value by mouse).

A host widget mixes this in and implements two hooks:

* ``_step(delta)`` — apply one step (``+1`` up, ``-1`` down);
* ``_step_gutter_width()`` — how much horizontal room the text must leave.

Optional host hooks: ``_step_button_enabled(delta)`` (default: always enabled —
a numeric host turns it off at its own bound) and ``_sync_text_margins()``.

Two gutters exist, and a host picks one with ``STEP_LAYOUT``: ``"horizontal"``
(``TimeLineEdit``, ``Stepper`` — two square buttons side by side) and
``"vertical"`` (``SpinBox`` — one narrow column, ▲ above ▼, the shape Qt's own
``QSpinBox`` has). The paint, the repeat timers and the pressed overlay are the
same code in both.

The arrows are NOT child widgets. Since 2026-12-15 the mixin paints the glyphs,
the hover/pressed overlay, the press ripple and the gutter decoration directly
in the host's paint path (``_paint_step_gutter``) using the toolkit's painter /
``resolve_token`` / ``scaled_px`` helpers, and routes pointer press / move /
release through the host using the same ``_button_area_rect`` /
``_up_button_rect`` / ``_down_button_rect`` geometry. No ``StepButton`` is
instantiated by a default host — the affordance is ink on the field, not a
stack of little QWidget stops — while the public ``StepButton`` export stays
for hosts that build a standalone arrow button.

One control, one stop. The arrows are pointer-only: no row scanner can land on
them (there is no child widget to land on), and ``nav_rows()`` answers one row,
so Up/Down from the field leave the whole control instead of walking into ▲
then ▼ (either layout — a vertical pair used to read as a vertical
composition). The gutter is still a keyboard target inside that one stop:
``nav_sub_targets()`` names it, Right from the field enters it, Up/Down there
step the value, Left returns to the field. The gutter is also where the field's
bottom underline ends (``_underline_trim_right``), and a step press lights the
field's own active look (``stepFieldLit``) without claiming keyboard focus.

The host keeps ownership of its own text/validation; this module only owns the
gutter geometry, the repeat behaviour, the gutter paint and those three
contract answers.
"""

# token-family: input — this mixin paints the step gutter of the toolkit's input
# widgets (SpinBox / DoubleSpinBox / TimeLineEdit / Stepper), so the input
# family's border token is its own; only the text-colour read is a borrow.
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QTimer, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.buttons import Button
from sli_ui_toolkit.ui.widgets.buttons.context import DrawContext
from sli_ui_toolkit.ui.widgets.buttons.layers._base import Layer
from sli_ui_toolkit.ui.widgets.buttons.layers.ripple import (
    RippleEffect,
    wave_alpha,
    wave_edge_band,
    wave_edge_step,
    wave_geometry,
)
from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState
from sli_ui_toolkit.ui.widgets.helpers import resolve_token
from sli_ui_toolkit.ui.widgets.text.plain import paint_plain_block


class StepButtonOverlayLayer(Layer):
    def applies(self, ctx: DrawContext) -> bool:
        return ButtonState.HOVERED in ctx.states or ButtonState.PRESSED in ctx.states

    def draw(self, ctx: DrawContext, tm: ThemeManager) -> None:
        color = resolve_token(ctx.widget, "accent")
        color.setAlpha(36 if ButtonState.PRESSED in ctx.states else 22)
        rect = ctx.rect.adjusted(0.0, 0.0, 0.0, -2.0)
        ctx.painter.setPen(Qt.PenStyle.NoPen)
        ctx.painter.setBrush(color)
        ctx.painter.drawRect(rect)


class StepButton(Button):
    """A standalone step arrow that must never forward its press to a text field.

    Kept as a public export for hosts that build their own arrow button. The
    toolkit's ``SpinBox`` / ``DoubleSpinBox`` / ``Stepper`` / ``TimeLineEdit``
    no longer create it — their gutter is painted by ``StepButtonsMixin``.
    """

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        event.accept()

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        event.accept()

    def mouseDoubleClickEvent(self, event):
        super().mouseDoubleClickEvent(event)
        event.accept()


if TYPE_CHECKING:
    from sli_ui_toolkit.ui.managers.navigation_sections import NavSubTarget

    # The mixin is only ever combined with a ``QWidget`` subclass (TimeLineEdit,
    # StepButtons hosts), so the type checker must see that base: without it every
    # ``self.height()`` / ``QTimer(self)`` / ``setFocus(...)`` reads as a misuse of
    # a bare object. At runtime the base stays ``object`` so the MRO of a host is
    # unchanged (``class Host(StepButtonsMixin, CustomLineEdit)``).
    class _StepMixinBase(QWidget):
        #: Host-provided: re-derive the text margins after the gutter moves.
        def _sync_text_margins(self) -> None: ...
else:
    _StepMixinBase = object


class StepButtonsMixin(_StepMixinBase):
    STEP_BUTTON_WIDTH = 22
    STEP_BUTTON_GAP = 0
    STEP_BUTTON_OVERLAP = 1
    STEP_ARROW_SIZE = 22
    #: "horizontal" = ▲/▼ side by side (the width is ``2 × STEP_BUTTON_WIDTH``);
    #: "vertical" = ▲ above ▼ in one ``STEP_BUTTON_WIDTH`` wide column.
    STEP_LAYOUT = "horizontal"
    REPEAT_START_DELAY_MS = 350
    REPEAT_INTERVAL_MS = 70

    #: Lazily built in ``nav_sub_targets()``; see ``_init_step_gutter``.
    _step_gutter_target: NavSubTarget | None

    # -- host hooks ---------------------------------------------------------

    def _step(self, delta: int) -> None:  # pragma: no cover - host implements
        raise NotImplementedError

    def _step_gutter_width(self) -> int:
        if not getattr(self, "_show_step_buttons", False):
            return 0
        if self.STEP_LAYOUT == "vertical":
            return self.STEP_BUTTON_WIDTH
        return self.STEP_BUTTON_WIDTH * 2 + self.STEP_BUTTON_GAP

    def _step_button_enabled(self, delta: int) -> bool:
        """Whether an arrow may still move the value (a numeric host overrides).

        The gutter is drawn and the arrow is inked even when a bound makes it
        inert; a host that keeps its value bounded answers per direction, so
        the field itself says "no more" instead of silently swallowing presses
        (the shape ``QAbstractSpinBox`` gives with its own arrows). The paint
        dims that arrow and the pointer handler refuses to start a hold.
        """
        return True

    # -- navigation / active look ------------------------------------------

    def nav_rows(self) -> list[list[QWidget]]:
        """The step gutter belongs to the FIELD's single keyboard stop.

        ▲/▼ are pointer-only (there is no child widget at all): not in the tab
        chain and never a landing target for a row scanner, so the control
        answers navigation as ONE row. Without this a ``"vertical"`` gutter was
        two rows of its own — ▲ above ▼ — and Up/Down from the field walked
        INTO the arrows instead of leaving the control. Measured 2026-12-04 on
        a deck card whose vertical step pair was read as a composition.

        The gutter is reachable as the one sub-target ``nav_sub_targets()``
        declares (Right enters, Left returns, Up/Down step), so it does not
        need a row of its own here; a typed field keeps Left/Right for caret
        movement except at the caret edge, where the section may hand Right to
        that sub-target (``docs/dev/NAVIGATION.md`` §1.1).
        """
        return [[self]]

    def nav_sub_targets(self) -> list["NavSubTarget"]:
        """The gutter as one Left/Right sub-target of the field's single stop.

        Returned only while the gutter is shown: a bare field has no region to
        enter. The target is not a QWidget, so no row scanner can land on it and
        the field stays the one Tab stop; ``AutoNavigationSection`` inserts it
        next to the field in the field's row. Qt focus never moves — the arrows
        are ink, not focusable widgets — and ``nav_sub_target_handles_key``
        answers Up/Down while the target is active.
        """
        if not getattr(self, "_show_step_buttons", False):
            return []
        target = getattr(self, "_step_gutter_target", None)
        if target is None:
            from sli_ui_toolkit.ui.managers.navigation_sections import NavSubTarget

            target = NavSubTarget(
                self,
                "step-gutter",
                focus=self._focus_step_gutter,
                clear=self._clear_step_gutter,
                is_active=self.step_gutter_focused,
            )
            self._step_gutter_target = target
        return [target]

    def step_gutter_focused(self) -> bool:
        """Whether keyboard navigation is inside the gutter (Right entered it).

        Distinct from ``stepFieldLit()``: that is pointer-scoped and must never
        become a keyboard state. This one is the arrow target's own state and is
        true only while the section has the gutter, not the field's text, as the
        Left/Right member of the row.
        """
        return bool(getattr(self, "_step_gutter_nav_focus", False))

    def stepGutterFocused(self) -> bool:
        return self.step_gutter_focused()

    def nav_sub_target_handles_key(self, key: int) -> bool:
        """Keys the ACTIVE gutter owns, so the section does not walk away.

        The region has no focus widget of its own, so the section asks the
        owner before trial-dispatching the key. Up/Down step by the same
        ``_step`` the pointer handler calls (a held key repeats through Qt's key
        auto-repeat); Left returns to the field; Right stays on the gutter's
        edge. Anything else falls through to the field's own answers
        (PageUp/PageDown, Home/End).
        """
        if not self.step_gutter_focused():
            return False
        if key == Qt.Key.Key_Up:
            self._step(1)
            return True
        if key == Qt.Key.Key_Down:
            self._step(-1)
            return True
        if key == Qt.Key.Key_Left:
            self._clear_step_gutter()
            return True
        if key == Qt.Key.Key_Right:
            return True
        return False

    def _focus_step_gutter(self, reason: Qt.FocusReason = Qt.FocusReason.OtherFocusReason) -> bool:
        if not getattr(self, "_show_step_buttons", False) or not self.isEnabled():
            return False
        is_read_only = getattr(self, "isReadOnly", None)
        if callable(is_read_only) and is_read_only():
            return False
        self._step_gutter_nav_focus = True
        if not self.hasFocus():
            self.setFocus(reason)
        self.update()
        return True

    def _clear_step_gutter(self) -> None:
        if not getattr(self, "_step_gutter_nav_focus", False):
            return
        self._step_gutter_nav_focus = False
        self.update()

    def _underline_trim_right(self) -> int:
        """The field's line stops short of the gutter — derived from the buttons' own rects, plus a small gap.

        The trim is measured from ``_button_area_rect().left()`` rather than
        restating ``_step_gutter_width()``: whatever width the buttons are
        actually laid out at (a host's ``step_button_width``, a future scale
        rule), the line ends at that same edge - flush against the divider,
        neither under the arrows nor short of them. A disabled field's
        dimmer line trims the same way; no gutter, no trim.
        """
        if self._step_gutter_width() <= 0:
            return 0
        try:
            return max(0, self.width() - int(self._button_area_rect().left()))
        except Exception:  # pragma: no cover - a host whose rects need a laid-out widget
            return self._step_gutter_width()

    def _underline_active(self) -> bool:
        """Active = keyboard focus OR a step press lighting the field.

        The *look* is the focused underline (the input family's own focused
        token/thickness), never ``hasFocus()`` itself: a step press must not
        pretend the field owns keyboard focus, so the field stays out of the
        keyboard-focus tracking that drives the ring on other widgets.
        """
        return self.hasFocus() or self.stepFieldLit()

    def stepFieldLit(self) -> bool:
        """Whether a step press is lighting the field's own active look."""
        return bool(getattr(self, "_step_lit", False))

    def step_field_lit(self) -> bool:
        return self.stepFieldLit()

    def _set_step_lit(self, lit: bool) -> None:
        if bool(getattr(self, "_step_lit", False)) == bool(lit):
            return
        self._step_lit = bool(lit)
        self.update()

    # -- lifecycle ----------------------------------------------------------

    def _init_step_gutter(self, visible: bool) -> None:
        self._show_step_buttons = bool(visible)
        #: True while a step press keeps the field in its "active" look (see
        #: ``_set_step_lit``). Pointer-scoped: the Leave handlers clear it.
        self._step_lit = False
        #: True while keyboard navigation is INSIDE the gutter (see
        #: ``nav_sub_targets``). A separate state from ``_step_lit`` on purpose:
        #: the pointer light must not become a keyboard state.
        self._step_gutter_nav_focus = False
        #: Lazily built ``NavSubTarget`` naming the gutter as one region.
        self._step_gutter_target = None
        self._step_repeat_delta = 0
        #: Arrow (−1 down, +1 up, 0 none) under the pointer — hover overlay.
        self._step_hover_delta = 0
        self._repeat_start_timer = QTimer(self)
        self._repeat_start_timer.setSingleShot(True)
        self._repeat_start_timer.setInterval(self.REPEAT_START_DELAY_MS)
        self._repeat_start_timer.timeout.connect(self._start_repeat_timer)
        self._repeat_timer = QTimer(self)
        self._repeat_timer.setInterval(self.REPEAT_INTERVAL_MS)
        self._repeat_timer.timeout.connect(self._repeat_step)
        #: Material-style press wave, painted into the arrow's own rect. Owned
        #: by the host so the gutter needs no child widget to animate.
        self._step_ripple = RippleEffect(self)
        self._step_ripple_delta = 0
        # Hover (button up) drives the arrow overlay, so the host must see moves
        # without a pressed button — the same tracking ``SpinBox`` already uses
        # for its I-beam/arrow cursor split.
        self.setMouseTracking(True)
        self._sync_text_margins()
        self._sync_step_buttons()

    def setStepButtonsVisible(self, visible: bool) -> None:
        self._show_step_buttons = bool(visible)
        if not self._show_step_buttons:
            self._stop_repeat()
            self._clear_step_gutter()
            self._set_step_hover_delta(0)
            self._step_ripple_delta = 0
            if getattr(self, "_step_ripple", None) is not None:
                self._step_ripple.cancel()
        self._set_step_lit(False)
        self._sync_text_margins()
        self._sync_step_buttons()
        self.updateGeometry()
        self.update()
        if not self._show_step_buttons:
            from sli_ui_toolkit.ui.widgets.atomic.custom_line_edit import (
                reset_value_edit_cursor,
            )

            reset_value_edit_cursor(self)
        refresh = getattr(self, "_refresh_pointer_state_from_last", None)
        if callable(refresh):
            refresh()
        self._resync_step_hover_from_pointer()

    def stepButtonsVisible(self) -> bool:
        return self._show_step_buttons

    def set_step_buttons_visible(self, visible: bool) -> None:
        self.setStepButtonsVisible(visible)

    def step_buttons_visible(self) -> bool:
        return self.stepButtonsVisible()

    # -- geometry -----------------------------------------------------------

    def _stacked_button_height(self) -> int:
        """Height of the upper (▲) button in the vertical layout.

        The odd pixel goes to the upper half so both buttons stay at least
        1 px tall in a 29 px field (14 + 15, measured) and the pair covers the
        full height without a seam.
        """
        height = max(1, self.height())
        return max(1, (height + 1) // 2)

    def _up_button_rect(self) -> QRect:
        height = max(1, self.height())
        if self.STEP_LAYOUT == "vertical":
            width = self.STEP_BUTTON_WIDTH
            return QRect(self.width() - width, 0, width, self._stacked_button_height())
        right = self.width()
        left = right - self.STEP_BUTTON_WIDTH * 2 - self.STEP_BUTTON_GAP
        return QRect(left, 0, self.STEP_BUTTON_WIDTH + self.STEP_BUTTON_OVERLAP, height)

    def _down_button_rect(self) -> QRect:
        height = max(1, self.height())
        if self.STEP_LAYOUT == "vertical":
            width = self.STEP_BUTTON_WIDTH
            top = self._stacked_button_height()
            return QRect(self.width() - width, top, width, max(1, height - top))
        right = self.width()
        return QRect(right - self.STEP_BUTTON_WIDTH, 0, self.STEP_BUTTON_WIDTH, height)

    def _button_area_rect(self) -> QRect:
        up_rect = self._up_button_rect()
        if self.STEP_LAYOUT == "vertical":
            return QRect(
                up_rect.left(),
                1,
                max(1, up_rect.width()),
                max(1, self.height() - 2),
            )
        left = up_rect.left()
        return QRect(left, 1, max(1, self.width() - left - 1), max(1, self.height() - 2))

    def _sync_step_buttons(self) -> None:
        """Repaint after an enabled/bound change.

        With no child widgets there is nothing to size or move: the paint path
        reads geometry, hover, press and bound state live. A value/range/font
        change only needs the one repaint that reflects a possibly dimmed arrow.
        """
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync_step_buttons()
        self._resync_step_hover_from_pointer()

    def moveEvent(self, event):
        super().moveEvent(event)
        self._resync_step_hover_from_pointer()

    def setEnabled(self, enabled: bool) -> None:
        super().setEnabled(enabled)
        if not enabled:
            # A disabled field cannot be "active": a lit underline would read as
            # focus on a control that refuses input. It cannot hold the gutter
            # target or a hover/press state either.
            self._set_step_lit(False)
            self._clear_step_gutter()
            self._set_step_hover_delta(0)
            self._step_ripple_delta = 0
            self._stop_repeat()
            if getattr(self, "_step_ripple", None) is not None:
                self._step_ripple.cancel()
        self._sync_step_buttons()

    # -- painting -----------------------------------------------------------

    def _paint_step_gutter(self, painter: QPainter) -> None:
        if not self._show_step_buttons:
            return
        button_area = self._button_area_rect()
        bg = resolve_token(self, "accent")
        bg.setAlpha(22 if self.isEnabled() else 10)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRect(button_area)

        divider = resolve_token(self, "input.border.thin")
        divider.setAlpha(max(32, int(divider.alpha() * 0.75)))
        painter.setPen(QPen(divider, 0.66))
        painter.drawLine(button_area.left(), 4, button_area.left(), self.height() - 5)
        if self.STEP_LAYOUT == "vertical":
            # One column of two arrows: the split between ▲ and ▼ is a
            # horizontal rule, inset so it does not touch the field border.
            split = self._down_button_rect().top()
            painter.drawLine(button_area.left() + 3, split, button_area.right() - 3, split)
        else:
            painter.drawLine(
                self._down_button_rect().left(),
                4,
                self._down_button_rect().left(),
                self.height() - 5,
            )

        # The arrows are painted last, on top of the wash and dividers — the
        # same order the child Button widgets used to be drawn in.
        self._paint_step_arrow(painter, self._up_button_rect(), 1)
        self._paint_step_arrow(painter, self._down_button_rect(), -1)

    def _paint_step_arrow(self, painter: QPainter, rect: QRect, delta: int) -> None:
        """One ▲/▼: overlay, press ripple and glyph, all in the host's paint path."""
        enabled = self.isEnabled() and self._step_button_enabled(delta)
        pressed = self._step_repeat_delta == delta
        hovered = self._step_hover_delta == delta

        # ``StepButtonOverlayLayer``'s accent wash: 36 pressed / 22 hovered,
        # inset two pixels at the bottom exactly as the layer drew it. A bound-
        # disabled arrow is inert, so it gets no hover/press wash either.
        if enabled and (hovered or pressed):
            overlay = resolve_token(self, "accent")
            overlay.setAlpha(36 if pressed else 22)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(overlay)
            painter.drawRect(rect.adjusted(0, 0, 0, -2))

        if enabled:
            self._paint_step_ripple(painter, rect, delta)

        color = QColor(resolve_token(self, "dialog.text"))
        if not enabled:
            color.setAlpha(max(40, int(color.alpha() * 0.4)))
        painter.setPen(color)
        font = QFont(self.font())
        font.setPixelSize(max(1, int(self.STEP_ARROW_SIZE)))
        painter.setFont(font)
        paint_plain_block(
            painter,
            rect,
            font,
            "▲" if delta == 1 else "▼",
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
            wrap=False,
        )

    def _paint_step_ripple(self, painter: QPainter, rect: QRect, delta: int) -> None:
        """Overlay-mode Material wave clipped to the pressed arrow's rect."""
        effect = getattr(self, "_step_ripple", None)
        if effect is None:
            return
        center = effect.center
        if center is None or delta != self._step_ripple_delta:
            return
        rect_f = QRectF(rect)
        pad_px = float(scaled_px(10.0))
        wave_center, radius = wave_geometry(center, rect_f, effect.progress(), pad_px=pad_px)
        if radius <= 0:
            return
        band = wave_edge_band(
            radius, wave_edge_step(center, rect_f, effect.expand_ms(), pad_px=pad_px)
        )
        theme = getattr(self, "theme_manager", None) or ThemeManager.get_instance()
        dark = theme.is_dark()
        peak = 41 if dark else 31
        alpha = int(round(peak * wave_alpha(effect.elapsed_ms(), effect.expand_ms())))
        if alpha <= 0:
            return
        color = QColor(255, 255, 255, alpha) if dark else QColor(0, 0, 0, alpha)
        gradient = QRadialGradient(wave_center, max(0.01, float(radius)))
        gradient.setColorAt(0.0, color)
        solid = 1.0 - max(0.0, min(1.0, band / max(radius, 0.01)))
        gradient.setColorAt(solid, color)
        edge = QColor(color)
        edge.setAlpha(0)
        gradient.setColorAt(1.0, edge)
        painter.save()
        painter.setClipRect(rect)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawEllipse(wave_center, radius, radius)
        painter.restore()

    # -- buttons / repeat ---------------------------------------------------

    def _start_step_hold(self, delta: int) -> None:
        # Ask BEFORE the step: at the last reachable value the press itself
        # disables that arrow, and the light must still show for the press that
        # actually changed the number.
        can_step = self._step_button_enabled(delta)
        self._step(delta)
        if can_step:
            self._set_step_lit(True)
        self._step_repeat_delta = delta
        self._repeat_start_timer.start()
        self.update()

    def _start_repeat_timer(self) -> None:
        if self._step_repeat_delta:
            self._repeat_timer.start()

    def _repeat_step(self) -> None:
        if self._step_repeat_delta:
            self._step(self._step_repeat_delta)

    def _stop_repeat(self) -> None:
        if self._step_repeat_delta:
            self.update()
        self._step_repeat_delta = 0
        self._repeat_start_timer.stop()
        self._repeat_timer.stop()

    # -- events -------------------------------------------------------------

    def _step_delta_at(self, point: QPoint) -> int:
        """Which arrow (+1 up, −1 down) a widget-local point lands on, or 0.

        Checked down-first so the one-pixel overlap of the horizontal gauge
        belongs to ▼ — the z-order the two child buttons used to have.
        """
        if not self._show_step_buttons:
            return 0
        if self._down_button_rect().contains(point):
            return -1
        if self._up_button_rect().contains(point):
            return 1
        return 0

    def _set_step_hover_delta(self, hover: int) -> None:
        if hover != self._step_hover_delta:
            self._step_hover_delta = hover
            self.update()

    def _step_hover_at(self, point: QPoint) -> int:
        delta = self._step_delta_at(point)
        if delta and self.isEnabled() and self._step_button_enabled(delta):
            return delta
        return 0

    def _resync_step_hover_from_pointer(self) -> None:
        global_pos = getattr(self, "_last_pointer_global", None)
        if global_pos is None:
            return
        self._set_step_hover_delta(
            self._step_hover_at(self.mapFromGlobal(global_pos))
        )

    def mousePressEvent(self, event):
        point = event.position().toPoint()
        delta = self._step_delta_at(point) if event.button() == Qt.MouseButton.LeftButton else 0
        if delta and self.isEnabled() and self._step_button_enabled(delta):
            # A step press stays on the field: no child takes focus, and the
            # focus the click grants is mouse focus (the NavigationManager rule
            # the gutter's one-stop contract protects).
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self._step_ripple_delta = delta
            self._step_ripple.trigger(QPointF(event.position()))
            self._start_step_hold(delta)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        point = event.position().toPoint()
        delta = self._step_delta_at(point)
        self._set_step_hover_delta(self._step_hover_at(point))
        held = self._step_repeat_delta
        if held and delta != held:
            # Leaving the pressed arrow mid-hold ends the repeat, the same
            # Leave-to-stop rule the child button's event filter enforced.
            self._stop_repeat()
            self._set_step_lit(False)

    def enterEvent(self, event):
        super().enterEvent(event)
        position = getattr(event, "position", None)
        if callable(position):
            self._set_step_hover_delta(self._step_hover_at(position().toPoint()))

    def mouseReleaseEvent(self, event):
        if self._step_repeat_delta:
            self._stop_repeat()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self._step_delta_at(event.position().toPoint()):
            # A double click on the gutter never reaches the text field's
            # select-word/select-all handler (the old StepButton accepted it).
            self._stop_repeat()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def leaveEvent(self, event):
        """The active look a step press lit is pointer-scoped: leaving ends it."""
        self._set_step_lit(False)
        self._set_step_hover_delta(0)
        if self._step_repeat_delta:
            self._stop_repeat()
        super().leaveEvent(event)

    def focusOutEvent(self, event):
        """Keyboard focus leaving the field leaves the gutter target with it."""
        self._clear_step_gutter()
        self._stop_repeat()
        super().focusOutEvent(event)
