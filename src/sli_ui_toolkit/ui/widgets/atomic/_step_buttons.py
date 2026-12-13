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

One control, one stop. The arrows are pointer-only (``NoFocus``): no row scanner
can land on them, and ``nav_rows()`` answers one row, so Up/Down from the field
leave the whole control instead of walking into ▲ then ▼ (either layout — a
vertical pair used to read as a vertical composition). The gutter is still a
keyboard target inside that one stop: ``nav_sub_targets()`` names it, Right from
the field enters it, Up/Down there step the value, Left returns to the field,
and the buttons never become focus stops. The gutter is also where the field's
bottom underline ends (``_underline_trim_right``), and a step press lights the
field's own active look (``stepFieldLit``) without claiming keyboard focus.

The host keeps ownership of its own text/validation; this module only owns the
buttons, their layout, the repeat behaviour, the gutter paint and those three
contract answers.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QRect, QTimer, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.buttons import Button
from sli_ui_toolkit.ui.widgets.buttons.context import DrawContext
from sli_ui_toolkit.ui.widgets.buttons.layers import ContentLayer, RippleLayer
from sli_ui_toolkit.ui.widgets.buttons.layers._base import Layer
from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState


class StepButtonOverlayLayer(Layer):
    def applies(self, ctx: DrawContext) -> bool:
        return ButtonState.HOVERED in ctx.states or ButtonState.PRESSED in ctx.states

    def draw(self, ctx: DrawContext, tm: ThemeManager) -> None:
        color = QColor(tm.get_color("accent"))
        color.setAlpha(36 if ButtonState.PRESSED in ctx.states else 22)
        rect = ctx.rect.adjusted(0.0, 0.0, 0.0, -2.0)
        ctx.painter.setPen(Qt.PenStyle.NoPen)
        ctx.painter.setBrush(color)
        ctx.painter.drawRect(rect)


class StepButton(Button):
    """A step arrow: it must never forward its press to the host line edit."""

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
    # ``self.height()`` / ``QTimer(self)`` / ``parent=self`` reads as a misuse of a
    # bare object. At runtime the base stays ``object`` so the MRO of a host is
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
    #: Air (design px) kept between the field underline's clipped end and the gutter's left edge, so the
    #: line stops visibly short of the arrows instead of running into their divider.
    STEP_UNDERLINE_GAP = 4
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

        The gutter is drawn and the arrows are widgets even when a bound makes
        them inert; a host that keeps its value bounded answers per direction,
        so the field itself says "no more" instead of silently swallowing
        presses (the shape ``QAbstractSpinBox`` gives with its own arrows).
        """
        return True

    # -- navigation / active look ------------------------------------------

    def nav_rows(self) -> list[list[QWidget]]:
        """The step gutter belongs to the FIELD's single keyboard stop.

        ▲/▼ are pointer-only (``NoFocus``): not in the tab chain and never a
        landing target for a row scanner, so the control answers navigation as
        ONE row. Without this a ``"vertical"`` gutter was two rows of its own —
        ▲ above ▼ — and Up/Down from the field walked INTO the arrows instead
        of leaving the control (owner, 2026-12-04: "навигация не считает этот
        за единый контрол... мапинг думает что это композиция по вертикали").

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
        keep ``NoFocus`` — and ``nav_sub_target_handles_key`` answers Up/Down
        while the target is active.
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
        ``_step`` the buttons call (a held key repeats through Qt's key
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
        rule), the line ends at that same edge, with ``STEP_UNDERLINE_GAP``
        of air before it (reported 2026-12-13: the line touched the arrow
        column's divider). A disabled field's dimmer line trims the same
        way; no gutter, no trim.
        """
        if self._step_gutter_width() <= 0:
            return 0
        try:
            span = max(0, self.width() - int(self._button_area_rect().left()))
        except Exception:  # pragma: no cover - a host whose rects need a laid-out widget
            span = self._step_gutter_width()
        return span + scaled_px(self.STEP_UNDERLINE_GAP)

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
        self._repeat_start_timer = QTimer(self)
        self._repeat_start_timer.setSingleShot(True)
        self._repeat_start_timer.setInterval(self.REPEAT_START_DELAY_MS)
        self._repeat_start_timer.timeout.connect(self._start_repeat_timer)
        self._repeat_timer = QTimer(self)
        self._repeat_timer.setInterval(self.REPEAT_INTERVAL_MS)
        self._repeat_timer.timeout.connect(self._repeat_step)
        self._up_button = self._create_step_button("▲", 1)
        self._down_button = self._create_step_button("▼", -1)
        self._sync_text_margins()
        self._sync_step_buttons()

    def setStepButtonsVisible(self, visible: bool) -> None:
        self._show_step_buttons = bool(visible)
        if not self._show_step_buttons:
            self.unsetCursor()
            self._stop_repeat()
            self._clear_step_gutter()
        self._set_step_lit(False)
        self._sync_text_margins()
        self._sync_step_buttons()
        self.updateGeometry()
        self.update()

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
        if getattr(self, "_up_button", None) is None:
            # A host can reach this through setValue()/setEnabled() before its
            # own gutter exists; the buttons are created right after.
            return
        visible = self._show_step_buttons
        for button, delta in ((self._up_button, 1), (self._down_button, -1)):
            button.setVisible(visible)
            button.setEnabled(self.isEnabled() and visible and self._step_button_enabled(delta))
        if visible:
            up_rect = self._up_button_rect()
            down_rect = self._down_button_rect()
            self._up_button.setFixedSize(up_rect.size())
            self._down_button.setFixedSize(down_rect.size())
            self._up_button.setGeometry(up_rect)
            self._down_button.setGeometry(down_rect)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync_step_buttons()

    def setEnabled(self, enabled: bool) -> None:
        super().setEnabled(enabled)
        if not enabled:
            # A disabled field cannot be "active": a lit underline would read as
            # focus on a control that refuses input. It cannot hold the gutter
            # target either.
            self._set_step_lit(False)
            self._clear_step_gutter()
        if getattr(self, "_up_button", None) is not None:
            self._sync_step_buttons()

    # -- painting -----------------------------------------------------------

    def _paint_step_gutter(self, painter: QPainter) -> None:
        if not self._show_step_buttons:
            return
        theme_manager = getattr(self, "theme_manager", None) or ThemeManager.get_instance()
        button_area = self._button_area_rect()
        bg = QColor(theme_manager.get_color("accent"))
        bg.setAlpha(22 if self.isEnabled() else 10)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRect(button_area)

        divider = QColor(theme_manager.get_color("input.border.thin"))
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

    # -- buttons / repeat ---------------------------------------------------

    def _create_step_button(self, text: str, delta: int) -> Button:
        button = StepButton(
            text=text,
            variant="ghost",
            size=(self.STEP_BUTTON_WIDTH, self.height() or 32),
            corner_radius=0,
            layers=[StepButtonOverlayLayer(), RippleLayer(), ContentLayer()],
            parent=self,
        )
        button.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        button.setAutoFillBackground(False)
        # Pointer-only child, the same rule the toolkit's tab close buttons and
        # sidebar row buttons follow: the affordance inside a control is not a
        # keyboard stop of its own. This is what makes the gutter disappear from
        # every row scanner (``accepts_keyboard_focus`` needs ``TabFocus``), so
        # Up/Down from the field leave the whole control and ▲/▼ never become
        # two stops (see ``nav_rows``).
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        font = QFont(button.font())
        font.setPixelSize(self.STEP_ARROW_SIZE)
        button.setFont(font)
        button.setCursor(Qt.CursorShape.ArrowCursor)
        button.pressed.connect(lambda d=delta: self._start_step_hold(d))
        button.released.connect(self._stop_repeat)
        button.installEventFilter(self)
        return button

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

    def _start_repeat_timer(self) -> None:
        if self._step_repeat_delta:
            self._repeat_timer.start()

    def _repeat_step(self) -> None:
        if self._step_repeat_delta:
            self._step(self._step_repeat_delta)

    def _stop_repeat(self) -> None:
        self._step_repeat_delta = 0
        self._repeat_start_timer.stop()
        self._repeat_timer.stop()

    # -- events -------------------------------------------------------------

    def leaveEvent(self, event):
        """The active look a step press lit is pointer-scoped: leaving ends it."""
        self._set_step_lit(False)
        super().leaveEvent(event)

    def focusOutEvent(self, event):
        """Keyboard focus leaving the field leaves the gutter target with it."""
        self._clear_step_gutter()
        super().focusOutEvent(event)

    def eventFilter(self, obj, event):
        if obj in {getattr(self, "_up_button", None), getattr(self, "_down_button", None)} and event.type() in {
            QEvent.Type.Leave,
            QEvent.Type.MouseButtonRelease,
        }:
            self._stop_repeat()
            if event.type() == QEvent.Type.Leave:
                self._set_step_lit(False)
        return super().eventFilter(obj, event)
