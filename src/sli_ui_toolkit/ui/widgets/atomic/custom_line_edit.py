"""CustomLineEdit — painted single-line text input.

The field renders its own text through the toolkit painter pipeline
(``ui_font`` / ``QPainter.drawText`` / ``QFontMetrics``) and implements its
own editing (caret, selection, clipboard, undo, IME, horizontal scroll) on a
single content line.

Public surface is the standard line-edit API call sites expect: ``text``/
``setText``, ``textChanged``/``textEdited``/``editingFinished``/
``returnPressed``, ``setPlaceholderText``, ``setValidator``,
``setEchoMode``, ``setClearButtonEnabled``, ``setReadOnly``, ``setMaxLength``,
``selectAll``/``selectionStart``/``selectedText``/``setSelection``,
``copy``/``cut``/``paste``/``undo``/``redo``, ``cursorPosition``.
``EchoMode`` uses the standard integer values.

Opt-in submit preset (``submit_preset=True`` / ``setSubmitPreset``): the
standard single-shot submit-field contract — ``Tab`` on an empty field accepts
the placeholder as starting text (cursor at the end, no selection),
``Enter`` emits ``submitted`` with ``text().strip() or placeholderText()``
and resets the view to the start. Off by default: plain fields keep exact
``QLineEdit`` behavior.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Literal, cast

from PySide6.QtCore import (
    QEvent,
    QMargins,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QGuiApplication,
    QInputMethodEvent,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QResizeEvent,
    QShowEvent,
    QTextLine,
    QValidator,
    QWheelEvent,
)
import time

from PySide6.QtWidgets import QSizePolicy, QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.inspector.spec import InspectSpec, SpecField
from sli_ui_toolkit.ui.managers.ui_font import apply_text_color, apply_ui_font
from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import crisp_stroke_rect
from sli_ui_toolkit.ui.widgets.text.engine.layout.single_line import (
    index_at as line_index_at,
    single_line,
    text_width as line_text_width,
    x_at as line_x_at,
)
from sli_ui_toolkit.ui.widgets.helpers import (
    TokenOverrideMixin,
    UnderlineConfig,
    apply_editable_text_behavior,
    draw_bottom_underline,
    resolve_token,
)

if TYPE_CHECKING:
    from sli_ui_toolkit.ui.widget_descriptor import WidgetDescriptor  # noqa: F401

TextAlignment = Qt.AlignmentFlag | Literal["left", "center", "right"]

_UNDO_LIMIT = 100
_WORD_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
)
#: Fallback only: the live window is the platform's own (see ``_multi_click_interval_ms``).
_MULTI_CLICK_INTERVAL_MS = 900
#: Fallback only: the live gate is the platform's own (see ``_multi_click_distance_px``).
_MULTI_CLICK_DISTANCE_PX = 8


def _multi_click_interval_ms() -> int:
    """The platform's double-click window, in milliseconds.

    Firefox asks the OS for the timing instead of keeping its own number (`widget/windows/nsWindow.cpp:4410`), and so
    does every Qt text control. A hardcoded 900 ms made the same 500 ms second press a word selection in every other
    editor and a caret move here (measured 2026-12-10: this machine reports 400 ms). Read at press time, so a host or
    desktop setting change lands on the next click; the constant is only the no-platform fallback.
    """
    if QGuiApplication.instance() is None:
        return _MULTI_CLICK_INTERVAL_MS
    try:
        hints = QGuiApplication.styleHints()
        if hints is not None:
            return max(1, int(hints.mouseDoubleClickInterval()))
    except Exception:
        pass
    return _MULTI_CLICK_INTERVAL_MS


def _multi_click_distance_px() -> int:
    """The platform's double-click distance, in pixels.

    The same source as the window: Firefox takes the gate from the OS (`SM_CXDOUBLECLK`, `widget/windows/nsWindow.cpp:4365-4367`)
    and Qt exposes it as ``QStyleHints.mouseDoubleClickDistance``. It is 5 px on this host against the field's old 8,
    so a second press 6 px away was a word selection here and a new click in every other editor (measured 2026-12-10).
    The constant is only the no-platform fallback.
    """
    if QGuiApplication.instance() is None:
        return _MULTI_CLICK_DISTANCE_PX
    try:
        hints = QGuiApplication.styleHints()
        if hints is not None:
            return max(1, int(hints.mouseDoubleClickDistance()))
    except Exception:
        pass
    return _MULTI_CLICK_DISTANCE_PX


def value_edit_default_cursor(widget) -> Qt.CursorShape:
    """Mode cursor for a value/text field: arrow when read-only, I-beam otherwise."""
    is_read_only = getattr(widget, "isReadOnly", None)
    if callable(is_read_only) and is_read_only():
        return Qt.CursorShape.ArrowCursor
    return Qt.CursorShape.IBeamCursor


def value_edit_cursor_shape(widget, point) -> Qt.CursorShape:
    """Resolve the field cursor for a local *point*: non-text parts get the arrow.

    Shared by every ``CustomLineEdit`` subclass (SpinBox, Stepper,
    TimeLineEdit): the step gutter and the clear button are controls, not
    text, while the editable body keeps the I-beam and read-only keeps the
    arrow.
    """
    if value_edit_default_cursor(widget) == Qt.CursorShape.ArrowCursor:
        return Qt.CursorShape.ArrowCursor
    local = point.toPoint() if hasattr(point, "toPoint") else point
    if getattr(widget, "_show_step_buttons", False):
        button_area = getattr(widget, "_button_area_rect", None)
        if callable(button_area) and local.x() >= button_area().left():
            return Qt.CursorShape.ArrowCursor
    show_clear = getattr(widget, "_show_clear_button", None)
    clear_rect = getattr(widget, "_clear_button_rect", None)
    if callable(show_clear) and callable(clear_rect) and show_clear():
        if clear_rect().contains(local):
            return Qt.CursorShape.ArrowCursor
    return Qt.CursorShape.IBeamCursor


def sync_value_edit_cursor(widget, point) -> Qt.CursorShape:
    want = value_edit_cursor_shape(widget, point)
    if widget.cursor().shape() != want:
        widget.setCursor(want)
    return want


def reset_value_edit_cursor(widget) -> Qt.CursorShape:
    want = value_edit_default_cursor(widget)
    if widget.cursor().shape() != want:
        widget.setCursor(want)
    return want


class EchoMode:
    """Echo-mode constants (standard integer values)."""

    Normal = 0
    NoEcho = 1
    Password = 2
    PasswordEchoOnEdit = 3


class CustomLineEdit(QWidget, TokenOverrideMixin):
    """Painted single-line text input."""

    inspect_spec: ClassVar[InspectSpec]
    widget_descriptor: ClassVar["WidgetDescriptor"]

    textChanged = Signal(str)
    textEdited = Signal(str)
    editingFinished = Signal()
    returnPressed = Signal()
    selectionChanged = Signal()
    #: Submit-preset submit (see ``setSubmitPreset``): the resolved text —
    #: ``text().strip()``, or the placeholder when the field is empty.
    submitted = Signal(str)

    EchoMode = EchoMode

    RADIUS = 6
    # Horizontal inset only — vertical room comes from HEIGHT so descenders
    # (у, р, g, y) are not clipped.
    H_PADDING = 8
    V_PADDING = 0
    HEIGHT = 32
    # Caret blink period (half on / half off).
    BLINK_MS = 500
    CLEAR_BUTTON_EDGE = 16
    # Wheel scroll step: pixels of horizontal travel per wheel-delta unit
    # (one notch = 120 units ≈ 24 px).
    WHEEL_PX_PER_DELTA = 0.2
    #: How much of the TEXT colour a DISABLED field's underline carries, mixed over the plate it sits on. The line has
    #: to stay a visible edge - a mere alpha drop on the white one (24/255) vanished into the plate - while reading as
    #: grey rather than white. Owner, 2026-11-24: a disabled output-path field kept the white underline of an editable
    #: field, so "not interactive" was invisible. `setDisabledUnderlineColor` overrides the mix outright; the family
    #: token `input.underline.disabled` now comes before the mix, which stays as the no-token fallback (the owner's
    #: BRIDGE note in 867ae73).
    DISABLED_UNDERLINE_MIX = 0.30
    # Underline colour tokens for this field's own family. Before them the
    # field painted the button family's token, so a disabled output-path
    # field kept a bright button underline (reported 2026-11-24). A missing
    # token falls back to the exact pre-token colour, so the family read is
    # safe in either direction.
    UNDERLINE_TOKEN = "input.underline"
    UNDERLINE_FOCUSED_TOKEN = "input.underline.focused"
    UNDERLINE_DISABLED_TOKEN = "input.underline.disabled"
    _CARET_SHORTCUT_KEYS: ClassVar[frozenset[int]] = frozenset(
        {
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
            Qt.Key.Key_Home,
            Qt.Key.Key_End,
        }
    )

    def __init__(
        self,
        parent=None,
        *,
        alignment: TextAlignment = Qt.AlignmentFlag.AlignLeft,
        underline_color: QColor | None = None,
        underline_thickness: float | None = None,
        focused_underline_color: QColor | None = None,
        focused_underline_thickness: float | None = None,
        disabled_underline_color: QColor | None = None,
        underline_vertical_offset: float = 0.0,
        underline_inset_x: float = 0.0,
        submit_preset: bool = False,
    ):
        super().__init__(parent)
        self.theme_manager = ThemeManager.get_instance()
        self._underline_color = underline_color
        self._underline_thickness = self._normalize_thickness(underline_thickness)
        self._focused_underline_color = focused_underline_color
        self._focused_underline_thickness = self._normalize_thickness(
            focused_underline_thickness
        )
        #: A host may state the disabled colour outright; `None` keeps the field's own colour at
        #: `DISABLED_UNDERLINE_ALPHA` (a grey line on every theme, no new palette key to forget).
        self._disabled_underline_color = disabled_underline_color
        #: The underline band's drawing gap: design px lifted above the bottom edge (`vertical_offset` in the
        #: painter config) and shaved off each horizontal end (`inset_x`). Both default to the flush band the
        #: family has always painted; a host states a floating line by passing them here.
        self._underline_vertical_offset = max(0.0, float(underline_vertical_offset))
        self._underline_inset_x = max(0.0, float(underline_inset_x))

        self._text = ""
        self._cursor = 0
        self._anchor: int | None = None
        self._press_pos: QPointF | None = None
        self._dragging = False
        self._click_count = 0
        self._last_click_time = 0.0
        self._last_click_x = 0.0
        self._last_click_y = 0.0
        self._last_click_button: Qt.MouseButton | None = None
        self._drag_happened = False
        self._drag_mode: Literal["char", "word", "all"] = "char"
        self._drag_word_anchor: tuple[int, int] | None = None
        self._margins = [
            scaled_px(self.H_PADDING),
            self.V_PADDING,
            scaled_px(self.H_PADDING),
            self.V_PADDING,
        ]
        self._alignment = self._normalize_alignment(alignment)
        self._placeholder = ""
        self._echo_mode = EchoMode.Normal
        self._read_only = False
        self._max_length = 32767
        self._validator: QValidator | None = None
        self._clear_button_enabled = False
        self._clear_button_hover = False
        self._last_pointer_global: QPoint | None = None
        self._h_offset = 0.0
        self._undo: list[tuple[str, int]] = []
        self._redo: list[tuple[str, int]] = []
        self._text_on_focus = ""
        self._submit_preset = bool(submit_preset)

        self._caret_on = True
        self._blink = QTimer(self)
        self._blink.setInterval(self.BLINK_MS)
        self._blink.timeout.connect(self._toggle_caret)

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setAutoFillBackground(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.IBeamCursor)
        self.setFixedHeight(scaled_px(self.HEIGHT))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setProperty("custom-line-edit", True)
        self.setProperty("class", "primary")
        apply_editable_text_behavior(self)
        apply_ui_font(self)
        self._apply_theme_style()
        try:
            self.theme_manager.theme_changed.connect(self._on_theme_changed)
        except Exception:
            pass
        try:
            # Height/margins are design px (``scaled_px``); the text font is
            # owned by ``apply_ui_font``'s own resync → the scale axis only.
            connect_ui_metrics(self, self.on_scale_changed, axes=frozenset({AXIS_SCALE}))
        except Exception:
            pass

    # -- fonts / scale / theme ---------------------------------------------

    def on_scale_changed(self, *_args: object) -> None:
        self._set_hmargins(self._margins[0], self._margins[2])
        self.setFixedHeight(scaled_px(self.HEIGHT))
        self.updateGeometry()
        self.update()

    def _set_hmargins(self, left: int, right: int) -> None:
        self._margins[0] = int(left)
        self._margins[2] = int(right)

    def _on_theme_changed(self):
        self._apply_theme_style()
        self.update()

    def _apply_theme_style(self):
        # The field's own family owns its text colour; before the token existed the field read
        # ``dialog.text`` and a host could not restyle an input without repainting dialog bodies.
        text = resolve_token(self, "input.text")
        apply_text_color(self, text)
        self.update()

    def _on_token_overrides_changed(self) -> None:
        # An ``input.text`` override has to reach the widget palette too, not
        # only the paint pass (``_apply_theme_style`` is the one owner of it).
        if hasattr(self, "theme_manager"):
            self._apply_theme_style()

    def fontMetrics(self):  # noqa: N802
        return super().fontMetrics()

    # -- state (standard line-edit API) -------------------------------------

    def text(self) -> str:
        return self._text

    def displayText(self) -> str:  # noqa: N802
        return self._text

    def setText(self, text: str | None) -> None:
        new = "" if text is None else str(text)
        self._apply_text(new, cursor=len(new), notify=True, edited=False)

    def clear(self) -> None:
        self.setText("")

    def insert(self, text: str) -> None:
        if self._read_only or not text:
            return
        self._insert_user(str(text))

    def setPlaceholderText(self, text: str) -> None:  # noqa: N802
        self._placeholder = str(text or "")
        self.update()

    def placeholderText(self) -> str:  # noqa: N802
        return self._placeholder

    def setEchoMode(self, mode: int) -> None:  # noqa: N802
        self._echo_mode = int(mode)
        self.update()

    def echoMode(self) -> int:  # noqa: N802
        return self._echo_mode

    def setReadOnly(self, read_only: bool) -> None:  # noqa: N802
        self._read_only = bool(read_only)
        reset_value_edit_cursor(self)
        self.update()

    def isReadOnly(self) -> bool:  # noqa: N802
        return self._read_only

    def setMaxLength(self, length: int) -> None:  # noqa: N802
        self._max_length = max(0, int(length))

    def maxLength(self) -> int:  # noqa: N802
        return self._max_length

    def setValidator(self, validator: QValidator | None) -> None:  # noqa: N802
        self._validator = validator

    def validator(self) -> QValidator | None:  # noqa: N802
        return self._validator

    def _validate_state(self, text: str, pos: int) -> QValidator.State:
        if self._validator is None:
            return QValidator.State.Acceptable
        result = self._validator.validate(text, pos)
        return cast("tuple[QValidator.State, str, int]", result)[0]

    def hasAcceptableInput(self) -> bool:  # noqa: N802
        return self._validate_state(self._text, 0) == QValidator.State.Acceptable

    def setClearButtonEnabled(self, enabled: bool) -> None:  # noqa: N802
        self._clear_button_enabled = bool(enabled)
        self.update()

    def isClearButtonEnabled(self) -> bool:  # noqa: N802
        return self._clear_button_enabled

    # -- submit preset (standard single-shot submit-field contract) -------------

    def setSubmitPreset(self, enabled: bool) -> None:  # noqa: N802
        """Enable the submit preset: Tab-accept + submit-on-Enter.

        With the preset on, ``Tab`` on an empty field accepts the
        placeholder as starting text (cursor at the end, no selection) and
        ``Enter`` emits :attr:`submitted` with ``text().strip()`` (or the
        placeholder when empty), then resets the view to the start.
        Off by default — plain fields keep exact ``QLineEdit`` behavior.
        """
        self._submit_preset = bool(enabled)

    set_submit_preset = setSubmitPreset

    def isSubmitPreset(self) -> bool:  # noqa: N802
        return self._submit_preset

    is_submit_preset = isSubmitPreset

    def _accept_placeholder(self, event: QKeyEvent | None = None) -> bool:
        """Preset Tab path: adopt the placeholder as starting text.

        Returns True when adopted (caller accepts the event); False when
        there is nothing to adopt (no preset / non-empty / no placeholder /
        Ctrl+Alt+Meta held — Tab keeps its default focus-travel meaning).
        """
        if not self._submit_preset or self._read_only:
            return False
        if self._text.strip() or not self._placeholder:
            return False
        if event is not None:
            try:
                modifiers = event.modifiers()
            except Exception:
                modifiers = Qt.KeyboardModifier.NoModifier
            if modifiers & (
                Qt.KeyboardModifier.ControlModifier
                | Qt.KeyboardModifier.AltModifier
                | Qt.KeyboardModifier.MetaModifier
            ):
                return False
        self._apply_text(self._placeholder, cursor=len(self._placeholder), notify=True, edited=False)
        return True

    def _submit_resolved(self) -> None:
        """Preset Enter path: emit the resolved text, rewind the view."""
        self.submitted.emit(self._text.strip() or self._placeholder)
        # Rewind so the text's start is visible after submit (the view
        # otherwise stays pinned to the end where the caret was).
        self.setCursorPosition(0)

    # -- alignment ----------------------------------------------------------

    def setTextAlignment(self, alignment: Qt.AlignmentFlag | str) -> None:
        """Set text alignment using Qt flags or 'left' / 'center' / 'right'."""
        self._alignment = self._normalize_alignment(alignment)
        self.update()

    def textAlignment(self) -> Qt.AlignmentFlag:
        return self._alignment

    def set_text_alignment(self, alignment: Qt.AlignmentFlag | str) -> None:
        self.setTextAlignment(alignment)

    def text_alignment(self) -> Qt.AlignmentFlag:
        return self.textAlignment()

    def setAlignment(self, alignment: Qt.AlignmentFlag | str) -> None:  # noqa: N802
        self.setTextAlignment(alignment)

    def alignment(self) -> Qt.AlignmentFlag:
        return self._alignment

    # -- margins ------------------------------------------------------------

    def setTextMargins(self, left: int, top: int, right: int, bottom: int) -> None:  # noqa: N802
        self._margins = [int(left), int(top), int(right), int(bottom)]
        self.update()

    def textMargins(self) -> QMargins:  # noqa: N802
        return QMargins(*self._margins)

    # -- caret / selection --------------------------------------------------

    def cursorPosition(self) -> int:  # noqa: N802
        return self._cursor

    def setCursorPosition(self, pos: int) -> None:  # noqa: N802
        self._cursor = max(0, min(len(self._text), int(pos)))
        self._clear_selection()
        self._reset_blink()
        self._ensure_caret_visible()
        self.update()

    def selectedText(self) -> str:  # noqa: N802
        bounds = self._selection_bounds()
        if bounds is None:
            return ""
        return self._text[bounds[0] : bounds[1]]

    def hasSelectedText(self) -> bool:  # noqa: N802
        return self._selection_bounds() is not None

    def selectionStart(self) -> int:  # noqa: N802
        bounds = self._selection_bounds()
        return -1 if bounds is None else bounds[0]

    def selectionEnd(self) -> int:  # noqa: N802
        bounds = self._selection_bounds()
        return -1 if bounds is None else bounds[1]

    def selectionLength(self) -> int:  # noqa: N802
        bounds = self._selection_bounds()
        return 0 if bounds is None else bounds[1] - bounds[0]

    def setSelection(self, start: int, length: int) -> None:  # noqa: N802
        start = max(0, min(len(self._text), int(start)))
        end = max(start, min(len(self._text), start + int(length)))
        if end == start:
            self._clear_selection()
            return
        self._anchor = start
        self._cursor = end
        self._sync_selection_state()
        self.update()

    def selectAll(self) -> None:  # noqa: N802
        if not self._text:
            return
        self.setSelection(0, len(self._text))

    def deselect(self) -> None:  # noqa: N802
        self._clear_selection()
        self.update()

    # -- clipboard / undo ---------------------------------------------------

    def copy(self) -> None:
        selected = self.selectedText()
        if selected:
            QGuiApplication.clipboard().setText(selected)

    def cut(self) -> None:
        if self._read_only:
            return
        selected = self.selectedText()
        if not selected:
            return
        QGuiApplication.clipboard().setText(selected)
        self._commit_undo()
        self._replace_selection("")
        self._after_edit(edited=True)

    def paste(self) -> None:
        if self._read_only:
            return
        clip = QGuiApplication.clipboard().text()
        if clip:
            self._insert_user(clip.replace("\n", " "))

    def undo(self) -> None:
        if not self._undo:
            return
        self._redo.append((self._text, self._cursor))
        text, cursor = self._undo.pop()
        self._apply_text(text, cursor=cursor, notify=True, edited=False)

    def redo(self) -> None:
        if not self._redo:
            return
        self._undo.append((self._text, self._cursor))
        text, cursor = self._redo.pop()
        self._apply_text(text, cursor=cursor, notify=True, edited=False)

    def backspace(self) -> None:
        self._edit_backspace()

    def del_(self) -> None:
        self._edit_delete()

    # -- underline (unchanged public surface) -------------------------------

    def setUnderlineColor(self, color: QColor | None) -> None:  # noqa: N802
        self._underline_color = color
        self.setProperty("underlineColor", color)
        self.update()

    set_underline_color = setUnderlineColor

    def underlineColor(self) -> QColor | None:  # noqa: N802
        return self._underline_color

    def setUnderlineThickness(self, thickness: float | None) -> None:  # noqa: N802
        self._underline_thickness = self._normalize_thickness(thickness)
        self.setProperty("underlineThicknessPx", self._underline_thickness)
        self.update()

    set_underline_thickness = setUnderlineThickness

    def underlineThickness(self) -> float | None:  # noqa: N802
        return self._underline_thickness

    def setFocusedUnderlineColor(self, color: QColor | None) -> None:  # noqa: N802
        self._focused_underline_color = color
        self.setProperty("focusedUnderlineColor", color)
        self.update()

    def focusedUnderlineColor(self) -> QColor | None:  # noqa: N802
        return self._focused_underline_color

    def setFocusedUnderlineThickness(self, thickness: float | None) -> None:  # noqa: N802
        self._focused_underline_thickness = self._normalize_thickness(thickness)
        self.setProperty("focusedUnderlineThicknessPx", self._focused_underline_thickness)
        self.update()

    def focusedUnderlineThickness(self) -> float | None:  # noqa: N802
        return self._focused_underline_thickness

    def setDisabledUnderlineColor(self, color: QColor | None) -> None:  # noqa: N802
        """The underline a DISABLED field paints; ``None`` restores the field's own colour, dimmed."""
        self._disabled_underline_color = color
        self.setProperty("disabledUnderlineColor", color)
        self.update()

    set_disabled_underline_color = setDisabledUnderlineColor

    def disabledUnderlineColor(self) -> QColor | None:  # noqa: N802
        return self._disabled_underline_color

    # -- size hints ---------------------------------------------------------

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(0, scaled_px(self.HEIGHT))

    def sizeHint(self) -> QSize:  # noqa: N802
        basis = self._text or self._placeholder or "x"
        width = int(round(self._line_text_width(basis))) + self._margins[0] + self._margins[2] + 4
        return QSize(max(scaled_px(40), width), scaled_px(self.HEIGHT))

    # -- geometry helpers ---------------------------------------------------

    def _content_rect(self) -> QRect:
        left = self._margins[0]
        right = self.width() - self._margins[2]
        clear_w = self._clear_button_reserve()
        right -= clear_w
        if right < left:
            right = left
        top = self._margins[1]
        bottom = self.height() - self._margins[3]
        return QRect(left, top, max(0, right - left), max(0, bottom - top))

    def _disabled_underline_colour(self) -> QColor:
        """The grey a disabled field draws its underline in: its own disabled text mixed into its own plate.

        Both ends are the input family's own tokens now (`input.text.disabled` over `input.background`), so a host's
        palette moves the line together with the field. The mix keeps the pre-token character of the line — a grey
        *line*, not the full text grey — and this derivation is only reached by a palette that predates
        `input.underline.disabled`: the shipped palettes paint that token directly (the owner's BRIDGE note in 867ae73).
        """
        plate = resolve_token(self, "input.background")
        text = resolve_token(self, "input.text.disabled")
        mix = max(0.0, min(1.0, float(self.DISABLED_UNDERLINE_MIX)))
        return QColor(
            int(round(plate.red() + (text.red() - plate.red()) * mix)),
            int(round(plate.green() + (text.green() - plate.green()) * mix)),
            int(round(plate.blue() + (text.blue() - plate.blue()) * mix)),
        )

    def _clear_button_reserve(self) -> int:
        if not self._show_clear_button():
            return 0
        return scaled_px(self.CLEAR_BUTTON_EDGE) + scaled_px(4)

    def _show_clear_button(self) -> bool:
        return self._clear_button_enabled and bool(self._text) and not self._read_only

    def _clear_button_rect(self) -> QRect:
        size = scaled_px(self.CLEAR_BUTTON_EDGE)
        right = self.width() - self._margins[2] - scaled_px(2)
        x = right - size
        y = (self.height() - size) // 2
        return QRect(x, y, size, size)

    def _underline_trim_right(self) -> int:
        """How many px of the widget's right edge the bottom underline must stay out of.

        A field whose right-hand part is NOT text (``StepButtonsMixin``'s ▲/▼ gut-
        ter) reports that width here: the underline ends where the field ends and
        the gutter begins, as if the line were cut off, instead of running under a
        control it does not describe (owner decision 2026-12-04).

        The line is CLIPPED, not re-shaped: the widget keeps its rect and its
        border, and the left corner still wraps the widget's own radius. Every
        underline branch (plain, focused, disabled) honours it because the clip
        wraps the single paint call.
        """
        return 0

    def _underline_active(self) -> bool:
        """Whether the field paints its FOCUSED underline right now.

        Keyboard focus is the default answer; a host widget that can be "active"
        without holding focus (a step press lighting a numeric field) overrides
        it. Keeping this a separate question from ``hasFocus()`` is what lets that
        host light the field without claiming keyboard focus it does not have.
        """
        return self.hasFocus()

    # -- paint --------------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        if not painter.isActive():
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect()
        radius = scaled_px(self.RADIUS)
        rounded = crisp_stroke_rect(QRectF(rect), 1.0)

        # The field plate is the input family's own token (a host may plate its
        # inputs differently from its dialog surfaces); an instance override
        # wins, so one field can plate itself without touching its siblings.
        bg = resolve_token(self, "input.background")
        painter.setBrush(bg)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(rounded, radius, radius)

        panel = self._content_rect()
        painter.setClipRect(QRect(0, 0, self.width(), self.height()))
        self._paint_selection(painter, panel)
        self._paint_text(painter, panel)
        self._paint_caret(painter, panel)
        self._paint_clear_button(painter)

        # Border + underline on top (flat cap, sub-pixel thin).
        thin = QColor(resolve_token(self, "input.border.thin"))
        alpha = max(8, int(thin.alpha() * 0.66))
        thin.setAlpha(alpha)
        pen = QPen(thin)
        pen.setWidthF(0.66)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rounded, radius, radius)

        # Underline state colour. A family token, when the palette defines it,
        # owns the whole colour — alpha included — so a disabled field stops
        # faking "dimmer" with transparency over a still-bright hue. Without
        # the token each branch keeps the exact pre-token pixels; only then
        # does the family prefix below have to fall back to the button colour.
        focused = self._underline_active()
        # ``line_alpha is None`` means "the token owns its alpha"; every
        # fallback keeps the pre-token fade.
        line_color: QColor | None
        line_alpha: int | None
        if not self.isEnabled():
            line_prefix: str | None = None
            if self._disabled_underline_color is not None:
                line_color, line_alpha = self._disabled_underline_color, None
            else:
                disabled = self._token_override(self.UNDERLINE_DISABLED_TOKEN)
                if disabled is None:
                    disabled = self.theme_manager.try_get_color(
                        self.UNDERLINE_DISABLED_TOKEN
                    )
                if disabled is not None:
                    line_color, line_alpha = disabled, None
                else:
                    line_color, line_alpha = self._disabled_underline_colour(), None
            line_thickness = self._underline_thickness or 1.0
        elif focused:
            # The colour is always explicit here: the state fallback is the
            # accent, never the family's plain underline.
            line_prefix = None
            if self._focused_underline_color is not None:
                line_color, line_alpha = self._focused_underline_color, 120
            else:
                focused_token = self._token_override(self.UNDERLINE_FOCUSED_TOKEN)
                if focused_token is None:
                    focused_token = self.theme_manager.try_get_color(
                        self.UNDERLINE_FOCUSED_TOKEN
                    )
                line_color = (
                    focused_token
                    if focused_token is not None
                    else resolve_token(self, "accent")
                )
                line_alpha = None if focused_token is not None else 120
            line_thickness = self._focused_underline_thickness or 1.5
        else:
            line_prefix = "input"
            # Priority: the colour a host set on this instance (constructor or
            # setter) > this instance's token override > the family token; a
            # ``None`` colour lets the underline painter resolve the token.
            token = self._token_override(self.UNDERLINE_TOKEN)
            if token is None:
                token = self.theme_manager.try_get_color(self.UNDERLINE_TOKEN)
            if self._underline_color is None and token is not None:
                line_color, line_alpha = token, None
            else:
                line_color, line_alpha = self._underline_color, 60
            line_thickness = self._underline_thickness or 1.0

        cfg = UnderlineConfig(
            color=line_color,
            alpha=line_alpha,
            thickness=line_thickness,
            arc_radius=float(self.RADIUS),
            vertical_offset=float(self._underline_vertical_offset),
            inset_x=float(self._underline_inset_x),
        )
        trim = max(0, int(self._underline_trim_right()))
        if trim:
            # A right-hand non-text region (the step gutter) ends the field's
            # line with a hard cut at its left edge. Clipping rather than
            # painting a narrower rect keeps the rounded left cap and never
            # lets the band's tip fade bleed into the gutter.
            painter.save()
            painter.setClipRect(QRect(rect.left(), rect.top(), max(1, rect.width() - trim), rect.height()))
        draw_bottom_underline(
            painter,
            rect,
            self.theme_manager,
            cfg,
            token_prefix=line_prefix,
        )
        if trim:
            painter.restore()
        painter.end()

    def _paint_selection(self, painter: QPainter, rect: QRect) -> None:
        bounds = self._selection_bounds()
        if bounds is None or not self.hasFocus():
            return
        lo, hi = bounds
        start_x = self._text_start_x(rect)
        # The PAINTED string is the geometry basis, never the model text: in
        # password mode the field draws ``len(text)`` bullets, whose advance
        # differs from the real characters, so measuring ``_display_text()``
        # here put the highlight beside the dots (offset by exactly the width
        # difference — reported 2026-10-25).
        shown = self._display_text_painted()
        lo = max(0, min(lo, len(shown)))
        hi = max(lo, min(hi, len(shown)))
        line_geo = self._painted_line(shown)
        if line_geo is None:
            return
        x0 = start_x + line_x_at(line_geo, lo)
        x1 = start_x + line_x_at(line_geo, hi)
        if x1 < x0:
            # Bidi paints the later logical index further LEFT; a fill needs
            # the box, not the logical order.
            x0, x1 = x1, x0
        # The wash is the family's own token, which carries its own alpha (it composites over the plate, like
        # `button.default.background`). A palette that predates it keeps the accent wash at the pre-token alpha;
        # an instance override is consulted first either way.
        wash = self._token_override("input.selection.background")
        if wash is None:
            wash = self.theme_manager.try_get_color("input.selection.background")
        if wash is None:
            wash = resolve_token(self, "accent")
            wash.setAlpha(90)
        else:
            wash = QColor(wash)
        line = self._text_line_rect(rect)
        painter.fillRect(QRect(int(x0), line.top(), int(x1 - x0), line.height()), wash)

    def _text_colour(self, *, enabled: bool) -> QColor:
        """The field's text ink: its own family's token, the disabled one when the field is off.

        The disabled state reads `input.text.disabled` instead of fading `dialog.text` with alpha, so "not
        editable" is a palette decision (a host can restyle it) rather than a paint trick. A palette without the
        token keeps the pre-token alpha fade over the enabled ink.
        """
        if enabled:
            return resolve_token(self, "input.text")
        disabled = self._token_override("input.text.disabled")
        if disabled is None:
            disabled = self.theme_manager.try_get_color("input.text.disabled")
        if disabled is not None:
            return QColor(disabled)
        colour = resolve_token(self, "input.text")
        colour.setAlpha(130)
        return colour

    def _paint_text(self, painter: QPainter, rect: QRect) -> None:
        fm = self.fontMetrics()
        shown = self._display_text_painted()
        if shown:
            color = self._text_colour(enabled=self.isEnabled())
            painter.setFont(self.font())
            painter.setPen(color)
            start_x = self._text_start_x(rect)
            y = rect.top() + (rect.height() + fm.ascent() - fm.descent()) // 2
            painter.drawText(QPointF(start_x, y), shown)
        elif self._placeholder and not self._text and not self._read_only:
            placeholder = self._token_override("input.placeholder")
            if placeholder is None:
                placeholder = self.theme_manager.try_get_color("input.placeholder")
            if placeholder is None:
                # A palette without the token keeps the pre-token ink (the enabled colour, faded).
                placeholder = resolve_token(self, "input.text")
                placeholder.setAlpha(120)
            else:
                placeholder = QColor(placeholder)
            painter.setFont(self.font())
            painter.setPen(placeholder)
            start_x = self._text_start_x(rect, for_width=self._line_text_width(self._placeholder))
            y = rect.top() + (rect.height() + fm.ascent() - fm.descent()) // 2
            painter.drawText(QPointF(start_x, y), self._placeholder)

    def _paint_caret(self, painter: QPainter, rect: QRect) -> None:
        if not self.hasFocus() or self._read_only or self._selection_bounds() is not None:
            return
        if not self._caret_on:
            return
        start_x = self._text_start_x(rect)
        # Same basis as the painted text (see _paint_selection).
        line_geo = self._painted_line(self._display_text_painted())
        if line_geo is None:
            return
        cx = start_x + line_x_at(line_geo, self._cursor)
        color = resolve_token(self, "input.text")
        line = self._text_line_rect(rect)
        painter.fillRect(
            QRect(int(cx), line.top(), max(1, scaled_px(1)), line.height()), color
        )

    def _paint_clear_button(self, painter: QPainter) -> None:
        if not self._show_clear_button():
            return
        if not (self._clear_button_hover or self.hasFocus()):
            return
        btn = self._clear_button_rect()
        accent = resolve_token(self, "accent")
        ink = resolve_token(self, "input.text")
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        wash = QColor(accent)
        wash.setAlpha(40 if self._clear_button_hover else 22)
        painter.setBrush(wash)
        painter.drawEllipse(btn)
        pen = QPen(ink)
        pen.setWidthF(1.4)
        painter.setPen(pen)
        m = btn.adjusted(5, 5, -5, -5)
        painter.drawLine(m.topLeft(), m.bottomRight())
        painter.drawLine(m.topRight(), m.bottomLeft())

    # -- text positioning ---------------------------------------------------

    def _display_text(self) -> str:
        return self._text

    def _display_text_painted(self) -> str:
        if self._echo_mode in (EchoMode.Password, EchoMode.NoEcho):
            if self._echo_mode == EchoMode.NoEcho and not self.hasFocus():
                return ""
            return "\u2022" * len(self._text)
        return self._text

    def _max_text_width(self, rect: QRect) -> int:
        return rect.width()

    def _painted_line(self, text: str) -> QTextLine | None:
        """The engine's unwrapped line for *text* in this field's font.

        The painter draws the whole string in one ``drawText`` call; this is
        the same shape, so a click, the caret and the line width all answer
        from the geometry that was actually painted (see
        ``text/engine/layout/single_line.py``). ``None`` for empty text.
        """
        return single_line(text, self.font())

    def _line_text_width(self, text: str) -> float:
        line = self._painted_line(text)
        return 0.0 if line is None else line_text_width(line)

    def _text_start_x(self, rect: QRect, *, for_width: float | None = None) -> float:
        full = self._line_text_width(self._display_text_painted() or self._placeholder)
        total = full if for_width is None else for_width
        avail = rect.width()
        if total <= avail:
            self._h_offset = 0
            if self._alignment & Qt.AlignmentFlag.AlignHCenter:
                return rect.left() + (avail - total) / 2.0
            if self._alignment & Qt.AlignmentFlag.AlignRight:
                return rect.left() + (avail - total)
            return float(rect.left())
        # Overflows: left-align and scroll to keep the caret visible.
        return float(rect.left()) - self._h_offset

    def _caret_x(self, rect: QRect) -> float:
        start_x = self._text_start_x(rect)
        line = self._painted_line(self._display_text_painted())
        if line is None:
            return start_x
        return start_x + line_x_at(line, self._cursor)

    def _ensure_caret_visible(self) -> None:
        rect = self._content_rect()
        line = self._painted_line(self._display_text_painted())
        if line is None:
            self._h_offset = 0
            return
        total = line_text_width(line)
        if rect.width() <= 0:
            # Laid out at zero width (a page that fills its fields before the layout
            # gives them one): there is no viewport to keep the caret inside, and the
            # clamp below would pin the offset to the END of the value. Leave it at
            # the start; the show/resize path settles it.
            self._h_offset = 0
            return
        if total <= rect.width():
            self._h_offset = 0
            return
        caret = line_x_at(line, self._cursor)
        left = self._h_offset
        right = left + rect.width()
        if caret < left:
            self._h_offset = caret
        elif caret > right - 2:
            self._h_offset = caret - rect.width() + 2
        self._h_offset = max(0, min(self._h_offset, total - rect.width()))

    # -- selection model ----------------------------------------------------

    def _selection_bounds(self) -> tuple[int, int] | None:
        if self._anchor is None:
            return None
        if self._anchor == self._cursor:
            return None
        return (min(self._anchor, self._cursor), max(self._anchor, self._cursor))

    def _text_line_rect(self, rect: QRect) -> QRect:
        """Text-height band centred in *rect* (caret/selection, not full height)."""
        fm = self.fontMetrics()
        line_h = fm.ascent() + fm.descent()
        y = rect.top() + (rect.height() - line_h) // 2
        return QRect(rect.left(), y, rect.width(), line_h)

    def _clear_selection(self) -> None:
        self._anchor = None
        self.selectionChanged.emit()

    def _sync_selection_state(self) -> None:
        self.selectionChanged.emit()

    def _word_range(self, pos: int) -> tuple[int, int]:
        line = self._text
        start = end = max(0, min(len(line), pos))
        while start > 0 and line[start - 1] in _WORD_CHARS:
            start -= 1
        while end < len(line) and line[end] in _WORD_CHARS:
            end += 1
        if start == end and end < len(line):
            end += 1
        return (start, end)

    def _press_chain(self, x: float, y: float, button: Qt.MouseButton) -> int:
        """Count a press; the count decides what it selects.

        The window and the distance gate are the platform's, read now (see ``_multi_click_interval_ms`` and
        ``_multi_click_distance_px``). The chain breaks on a different button, on a press past that gate, and on a press
        after a drag — the resets Firefox's own counter applies
        (`widget/windows/nsWindow.cpp:4358-4374`) — so a drag that happened to end under the pointer never turns the
        next press into a word selection. A fourth press keeps counting instead of restarting: Firefox reads 4 as the
        paragraph (`layout/generic/nsIFrame.cpp:5191-5196`); here 4 and above are the whole value.
        """
        now = time.monotonic()
        interval = _multi_click_interval_ms() / 1000.0
        distance = _multi_click_distance_px()
        near = (
            not self._drag_happened
            and button == self._last_click_button
            and abs(x - self._last_click_x) <= distance
            and abs(y - self._last_click_y) <= distance
        )
        if near and now - self._last_click_time <= interval:
            self._click_count += 1
        else:
            self._click_count = 1
        self._last_click_time = now
        self._last_click_x = x
        self._last_click_y = y
        self._last_click_button = button
        self._drag_happened = False
        return self._click_count

    def _break_click_chain(self) -> None:
        """Drop the multi-click chain: a Shift-modified click never arms word/all mode."""
        self._click_count = 0
        self._last_click_time = 0.0
        self._last_click_x = 0.0
        self._last_click_y = 0.0
        self._last_click_button = None
        self._drag_happened = False

    def _set_drag_mode(self, chain: int) -> None:
        """Record the granularity a drag out of this press carries.

        Firefox's MaintainedRange keeps the selecting amount for the whole drag
        (`layout/generic/nsFrameSelection.cpp:1237-1305`): a drag out of a double click grows word by word, out of a
        third press by the whole value, out of a single press by characters.
        """
        if chain >= 3:
            self._drag_mode = "all"
        elif chain == 2:
            self._drag_mode = "word"
        else:
            self._drag_mode = "char"

    def _extend_drag_word(self, pos: int) -> None:
        """Grow a drag that started on a double click to the word the pointer reached."""
        anchor = self._drag_word_anchor
        if anchor is None:
            self._cursor = pos
            return
        reach = self._word_range(pos)
        if pos >= anchor[1]:
            self._anchor = min(anchor[0], reach[0])
            self._cursor = max(anchor[1], reach[1])
        elif pos <= anchor[0]:
            self._anchor = max(anchor[1], reach[1])
            self._cursor = min(anchor[0], reach[0])
        else:
            self._anchor, self._cursor = anchor

    def _accumulate_range(self, rng: tuple[int, int]) -> None:
        """Ctrl+double click ADDS the word to the selection; with one range that is the union of the two."""
        bounds = self._selection_bounds()
        if bounds is None:
            self._set_selection(rng[0], rng[1])
            return
        self._set_selection(min(bounds[0], rng[0]), max(bounds[1], rng[1]))

    def _replace_selection(self, insert: str) -> None:
        bounds = self._selection_bounds()
        if bounds is None:
            self._clear_selection()
            return
        lo, hi = bounds
        self._text = self._text[:lo] + insert + self._text[hi:]
        self._cursor = lo + len(insert)
        self._clear_selection()

    # -- editing ------------------------------------------------------------

    def _accept_candidate(self, candidate: str, cursor: int) -> bool:
        if len(candidate) > self._max_length:
            return False
        if self._validate_state(candidate, cursor) == QValidator.State.Invalid:
            return False
        return True

    def _apply_text(self, new: str, *, cursor: int, notify: bool, edited: bool) -> None:
        if new == self._text and cursor == self._cursor:
            return
        self._text = new
        self._cursor = max(0, min(len(new), cursor))
        self._clear_selection()
        if notify:
            self.textChanged.emit(self._text)
        if edited:
            self.textEdited.emit(self._text)
        self._reset_blink()
        self._ensure_caret_visible()
        self.update()

    def _commit_undo(self) -> None:
        self._undo.append((self._text, self._cursor))
        if len(self._undo) > _UNDO_LIMIT:
            self._undo.pop(0)
        self._redo.clear()

    def _after_edit(self, *, edited: bool) -> None:
        if edited:
            self.textEdited.emit(self._text)
        self.textChanged.emit(self._text)
        self._reset_blink()
        self._ensure_caret_visible()
        self.update()

    def _insert_user(self, text: str) -> None:
        if self._read_only or not text:
            return
        self._commit_undo()
        bounds = self._selection_bounds()
        if bounds is not None:
            lo, hi = bounds
            base = self._text[:lo] + self._text[hi:]
            cursor = lo
            self._clear_selection()
        else:
            base = self._text
            cursor = self._cursor
        candidate = base[:cursor] + text + base[cursor:]
        if not self._accept_candidate(candidate, cursor + len(text)):
            return
        self._text = candidate
        self._cursor = cursor + len(text)
        self._after_edit(edited=True)

    def _edit_backspace(self) -> None:
        if self._read_only:
            return
        if self._selection_bounds() is not None:
            self._commit_undo()
            self._replace_selection("")
            self._after_edit(edited=True)
            return
        if self._cursor == 0:
            return
        self._commit_undo()
        new = self._text[: self._cursor - 1] + self._text[self._cursor :]
        self._text = new
        self._cursor -= 1
        self._after_edit(edited=True)

    def _edit_delete(self) -> None:
        if self._read_only:
            return
        if self._selection_bounds() is not None:
            self._commit_undo()
            self._replace_selection("")
            self._after_edit(edited=True)
            return
        if self._cursor >= len(self._text):
            return
        self._commit_undo()
        self._text = self._text[: self._cursor] + self._text[self._cursor + 1 :]
        self._after_edit(edited=True)

    def _move_caret(self, delta: int, *, extend: bool) -> None:
        new = max(0, min(len(self._text), self._cursor + delta))
        if extend:
            if self._anchor is None:
                self._anchor = self._cursor
            self._cursor = new
            self._sync_selection_state()
        else:
            self._cursor = new
            self._clear_selection()
        self._reset_blink()
        self._ensure_caret_visible()
        self.update()

    def _set_selection(self, anchor: int, cursor: int) -> None:
        self._anchor = max(0, min(len(self._text), anchor))
        self._cursor = max(0, min(len(self._text), cursor))
        self._sync_selection_state()
        self._reset_blink()
        self._ensure_caret_visible()
        self.update()

    def _set_caret(self, pos: int, *, extend: bool) -> None:
        pos = max(0, min(len(self._text), pos))
        if extend:
            if self._anchor is None:
                self._anchor = self._cursor
            self._cursor = pos
            self._sync_selection_state()
        else:
            self._cursor = pos
            self._clear_selection()
        self._reset_blink()
        self._ensure_caret_visible()
        self.update()

    # -- blink --------------------------------------------------------------

    def _reset_blink(self) -> None:
        self._caret_on = True
        if self.hasFocus():
            self._blink.start()

    def _toggle_caret(self) -> None:
        self._caret_on = not self._caret_on
        self.update()

    # -- position <-> index -------------------------------------------------

    def _index_at(self, x: float) -> int:
        """The caret index a click at `x` (widget coordinates) means.

        Answered by the engine's unwrapped line (``QTextLayout`` + ``xToCursor``) — the same shape the painter's
        single ``drawText`` call lays down. Per-character ``horizontalAdvance`` sums are not the painted geometry:
        shaping/kerning belongs to the pair, not to each glyph, so the sums stood 8 px apart from the painted
        boundaries on an encoder command at 14 px and the caret landed LEFT of the click (reported 2026-12-09; the
        field scrolls, so the drift shows on a long command).
        """
        text = self._display_text_painted()
        if not text:
            return 0
        rect = self._content_rect()
        local = x - self._text_start_x(rect)
        if local <= 0.0:
            return 0
        line = self._painted_line(text)
        if line is None:
            return 0
        return max(0, min(len(text), line_index_at(line, local)))

    # -- events -------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._show_clear_button():
            if self._clear_button_rect().contains(event.position().toPoint()):
                self.clear()
                event.accept()
                return
        if event.button() != Qt.MouseButton.LeftButton:
            # Any other button breaks the chain: a right press between two left ones is not a double click.
            self._last_click_button = event.button()
            super().mousePressEvent(event)
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        point = event.position()
        pos = self._index_at(point.x())
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._break_click_chain()
            self._press_pos = point
            self._dragging = False
            self._set_drag_mode(1)
            self._set_caret(pos, extend=True)
            self.update()
            event.accept()
            return
        chain = self._press_chain(point.x(), point.y(), event.button())
        self._press_pos = point
        self._dragging = False
        self._set_drag_mode(chain)
        if chain >= 3:
            self._set_selection(0, len(self._text))
        elif chain == 2:
            rng = self._word_range(pos)
            self._drag_word_anchor = rng
            self._set_selection(rng[0], rng[1])
        elif (
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
            and self._selection_bounds() is not None
        ):
            # Qt delivers the press before the double click it belongs to; dropping the range here would leave that
            # Ctrl+double click nothing to add to.
            pass
        else:
            self._cursor = pos
            self._clear_selection()
            self._reset_blink()
        self.update()
        event.accept()

    def _update_clear_button_hover(self, point) -> None:
        local = point.toPoint() if hasattr(point, "toPoint") else point
        hover = bool(self._show_clear_button() and self._clear_button_rect().contains(local))
        if hover != self._clear_button_hover:
            self._clear_button_hover = hover
            self.update()

    def _refresh_pointer_state(self, point) -> None:
        self._update_clear_button_hover(point)
        sync_value_edit_cursor(self, point)

    def _refresh_pointer_state_from_last(self) -> None:
        if self._last_pointer_global is None:
            return
        self._refresh_pointer_state(self.mapFromGlobal(self._last_pointer_global))

    def _record_pointer_event(self, event) -> None:
        global_position = getattr(event, "globalPosition", None)
        if callable(global_position):
            self._last_pointer_global = global_position().toPoint()

    def enterEvent(self, event) -> None:  # noqa: N802
        global_position = getattr(event, "globalPosition", None)
        if callable(global_position):
            self._last_pointer_global = global_position().toPoint()
            self._refresh_pointer_state(self.mapFromGlobal(self._last_pointer_global))
        else:
            position = getattr(event, "position", None)
            if callable(position):
                point = position().toPoint()
                self._last_pointer_global = self.mapToGlobal(point)
                self._refresh_pointer_state(point)
        super().enterEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._record_pointer_event(event)
        self._refresh_pointer_state(event.position())
        if event.buttons() & Qt.MouseButton.LeftButton and self._press_pos is not None:
            if not self._dragging:
                if (event.position() - self._press_pos).manhattanLength() < 4:
                    event.accept()
                    return
                self._dragging = True
                self._drag_happened = True
                if self._anchor is None:
                    self._anchor = self._cursor
            pos = self._index_at(event.position().x())
            if self._drag_mode == "all":
                self._anchor, self._cursor = 0, len(self._text)
            elif self._drag_mode == "word":
                self._extend_drag_word(pos)
            else:
                self._cursor = pos
            self._sync_selection_state()
            self._ensure_caret_visible()
            self.update()
            # A move this widget acted on is ITS event. Letting it fall through to
            # QWidget.mouseMoveEvent (which ignores) makes Qt re-deliver the same
            # physical move to every ancestor, and an application-wide hover filter
            # reconciles the whole registry once per delivery (measured 2026-12-09:
            # seven passes for a five-deep tree). The label engine accepts its moves
            # and never had this cost.
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._press_pos = None
        self._dragging = False
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            point = event.position()
            pos = self._index_at(point.x())
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self._break_click_chain()
                self._press_pos = point
                self._dragging = False
                self._set_drag_mode(1)
                self._set_caret(pos, extend=True)
                event.accept()
                return
            chain = self._press_chain(point.x(), point.y(), event.button())
            # Qt turns the second press of a sequence into this event, so it has to arm the drag itself — otherwise a
            # drag that follows the double click never starts (and could not keep the word granularity).
            self._press_pos = point
            self._dragging = False
            self._set_drag_mode(chain)
            if chain >= 3:
                self._set_selection(0, len(self._text))
            else:
                rng = self._word_range(pos)
                self._drag_word_anchor = rng
                if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                    self._accumulate_range(rng)
                else:
                    self._set_selection(rng[0], rng[1])
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        """Scroll overflowed text horizontally (``QLineEdit`` parity).

        A vertical wheel moves the line sideways; a horizontal (or
        pixel-scrolling) delta pans directly. When the text fits — or the
        offset is already at the bound in the scroll direction — the event
        is ignored so an enclosing scroller can take it.
        """
        rect = self._content_rect()
        total = self._line_text_width(self._display_text_painted())
        span = total - rect.width()
        if span <= 0:
            event.ignore()
            return
        delta = event.pixelDelta()
        if delta.isNull():
            delta = event.angleDelta()
        step = delta.x() if delta.x() else delta.y()
        if not step:
            event.ignore()
            return
        new_offset = max(0, min(span, self._h_offset - int(round(step * self.WHEEL_PX_PER_DELTA))))
        if new_offset == self._h_offset:
            event.ignore()
            return
        self._h_offset = new_offset
        self.update()
        event.accept()

    def event(self, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.ShortcutOverride:
            if self._claims_shortcut(event):
                event.accept()
                return True
        return super().event(event)

    def _claims_shortcut(self, event) -> bool:
        # Plain printable input must be claimed too: otherwise a window-level
        # single-letter shortcut (e.g. "e") wins the ShortcutOverride and the
        # character is never typed into the focused field.
        if self._is_typing_key(event):
            return True
        if event.key() in self._CARET_SHORTCUT_KEYS or event.key() in (
            Qt.Key.Key_Backspace,
            Qt.Key.Key_Delete,
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
        ):
            return True
        return any(
            event.matches(seq)
            for seq in (
                QKeySequence.StandardKey.Copy,
                QKeySequence.StandardKey.Paste,
                QKeySequence.StandardKey.Cut,
                QKeySequence.StandardKey.Undo,
                QKeySequence.StandardKey.Redo,
                QKeySequence.StandardKey.SelectAll,
            )
        )

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        key = event.key()
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if event.matches(QKeySequence.StandardKey.Copy):
            self.copy()
            return
        if event.matches(QKeySequence.StandardKey.SelectAll):
            self.selectAll()
            return
        if event.matches(QKeySequence.StandardKey.Paste) and not self._read_only:
            self.paste()
            return
        if event.matches(QKeySequence.StandardKey.Cut) and not self._read_only:
            self.cut()
            return
        if event.matches(QKeySequence.StandardKey.Undo) and not self._read_only:
            self.undo()
            return
        if event.matches(QKeySequence.StandardKey.Redo) and not self._read_only:
            self.redo()
            return
        if key == Qt.Key.Key_Backspace:
            self._edit_backspace()
        elif key == Qt.Key.Key_Delete:
            self._edit_delete()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.returnPressed.emit()
            self.editingFinished.emit()
            if self._submit_preset:
                self._submit_resolved()
            QTimer.singleShot(0, self.clearFocus)
        elif key == Qt.Key.Key_Escape:
            self.clearFocus()
        elif key == Qt.Key.Key_Tab and self._accept_placeholder(event):
            pass
        elif self._is_typing_key(event):
            self._insert_user(event.text())
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def _is_typing_key(self, event: QKeyEvent) -> bool:
        if self._read_only:
            return False
        modifiers = event.modifiers() & ~(
            Qt.KeyboardModifier.KeypadModifier | Qt.KeyboardModifier.GroupSwitchModifier
        )
        return (
            modifiers in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier)
            and event.key() != Qt.Key.Key_Shift
            and bool(event.text())
            and (event.text().isprintable() or event.text() == "\t")
        )

    def inputMethodEvent(self, event: QInputMethodEvent) -> None:  # noqa: N802
        if not self._read_only and event.commitString():
            self._insert_user(event.commitString())
        event.accept()

    def inputMethodQuery(self, query):  # noqa: N802
        rect = self._content_rect()
        if query == Qt.InputMethodQuery.ImCursorRectangle:
            x = self._caret_x(rect)
            y = rect.top() + (rect.height() - self.fontMetrics().height()) // 2
            return QRect(int(x), int(y), max(1, scaled_px(1)), self.fontMetrics().height())
        if query == Qt.InputMethodQuery.ImFont:
            return self.font()
        if query == Qt.InputMethodQuery.ImSurroundingText:
            return self._text
        if query == Qt.InputMethodQuery.ImCursorPosition:
            return self._cursor
        if query == Qt.InputMethodQuery.ImAnchorPosition:
            return self._anchor if self._anchor is not None else self._cursor
        return super().inputMethodQuery(query)

    # -- first paint --------------------------------------------------------

    def _rest_view_at_start(self) -> None:
        """An unfocused field shows the START of its value.

        A page fills its fields before it is shown and before the layout gives them a
        width, and `setText` puts the caret at the end (as Qt's own line edit does). The
        offset derived from that caret then survives the layout, so the field opened on
        the TAIL of a value (measured 2026-12-09: a 668 px path first painted in a 495 px
        field at offset 173 of 173). Nothing is lost while editing - the view follows
        the caret again as soon as the field takes focus.
        """
        if self.hasFocus():
            return
        if self._h_offset:
            self._h_offset = 0
            self.update()

    def navigation_caret_command(self, key: int) -> bool:
        """Canonical CARET hook: Left/Right/Home/End move the painted caret.

        Left/Right yield at the caret boundary (and when there is no
        selection) so the surrounding region walk can leave the field; the
        manager-owned CARET capability calls this instead of a widget
        ``keyPressEvent`` arrow map.
        """
        try:
            from sli_ui_toolkit.ui.managers.navigation_manager import (
                NavigationManager,
            )

            mods = NavigationManager.get_instance().current_key_modifiers()
        except Exception:
            mods = Qt.KeyboardModifier.NoModifier
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        gutter_focused = getattr(self, "step_gutter_focused", None)
        in_gutter = False
        if callable(gutter_focused):
            try:
                in_gutter = bool(gutter_focused())
            except Exception:
                in_gutter = False
        key_int = int(key)
        if key_int == int(Qt.Key.Key_Left):
            if in_gutter:
                return False
            if not self.hasSelectedText() and self._cursor <= 0:
                return False
            self._move_caret(-1, extend=shift)
            return True
        if key_int == int(Qt.Key.Key_Right):
            if in_gutter:
                return False
            if not self.hasSelectedText() and self._cursor >= len(self._text):
                return False
            self._move_caret(1, extend=shift)
            return True
        if key_int == int(Qt.Key.Key_Home):
            self._set_caret(0, extend=shift)
            return True
        if key_int == int(Qt.Key.Key_End):
            self._set_caret(len(self._text), extend=shift)
            return True
        return False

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
                    id="line-edit",
                    rows=[[NavigationControl(self)]],
                    edges=edges,
                )
            ],
            kind="base",
        )

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 - Qt API
        super().showEvent(event)
        self._rest_view_at_start()
        self._declare_navigation_surface()

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        self._text_on_focus = self._text
        self._caret_on = True
        self._blink.start()
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        self._blink.stop()
        self._clear_button_hover = False
        super().focusOutEvent(event)
        self.editingFinished.emit()
        self.update()

    def changeEvent(self, event) -> None:  # noqa: N802
        """Repaint on an enable/disable switch: the underline's strength is a function of it.

        Qt repaints a styled widget on its palette change; this one paints itself, so the switch is stated here rather
        than hoped for (owner, 2026-11-24: a disabled field kept the white underline of an editable one).
        """
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange:
            self.update()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.hasFocus():
            self._ensure_caret_visible()
        else:
            self._rest_view_at_start()
        self._refresh_pointer_state_from_last()
        self.update()

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        self._refresh_pointer_state_from_last()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._last_pointer_global = None
        if self._clear_button_hover:
            self._clear_button_hover = False
            self.update()
        reset_value_edit_cursor(self)
        super().leaveEvent(event)

    # -- helper -------------------------------------------------------------

    @staticmethod
    def _normalize_thickness(thickness: float | None) -> float | None:
        return None if thickness is None else max(0.0, float(thickness))

    def _normalize_alignment(self, alignment: Qt.AlignmentFlag | str) -> Qt.AlignmentFlag:
        if isinstance(alignment, str):
            normalized = alignment.strip().lower().replace("-", "_")
            if normalized in {"left", "start", "leading"}:
                horizontal = Qt.AlignmentFlag.AlignLeft
            elif normalized in {"center", "centre", "middle"}:
                horizontal = Qt.AlignmentFlag.AlignHCenter
            elif normalized in {"right", "end", "trailing"}:
                horizontal = Qt.AlignmentFlag.AlignRight
            else:
                raise ValueError(
                    "alignment must be a Qt alignment or one of: left, center, right"
                )
            return horizontal | Qt.AlignmentFlag.AlignVCenter
        if alignment & (
            Qt.AlignmentFlag.AlignLeft
            | Qt.AlignmentFlag.AlignRight
            | Qt.AlignmentFlag.AlignHCenter
            | Qt.AlignmentFlag.AlignJustify
        ):
            return alignment | Qt.AlignmentFlag.AlignVCenter
        return alignment | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter


CustomLineEdit.inspect_spec = InspectSpec(
    family="CustomLineEdit",
    state=(
        SpecField("text", "text"),
        SpecField("placeholder", "placeholderText"),
        SpecField("alignment", "textAlignment"),
        SpecField("underline_color", "underlineColor"),
        SpecField("underline_thickness", "underlineThickness"),
        SpecField("focused_underline_color", "focusedUnderlineColor"),
        SpecField("focused_underline_thickness", "focusedUnderlineThickness"),
        SpecField("disabled_underline_color", "disabledUnderlineColor"),
    ),
    token_family=(
        "input.background",
        "input.border.thin",
        "input.text",
        "input.text.disabled",
        "input.placeholder",
        "input.selection.background",
        "accent",
    ),
    docs="docs/user/INPUTS_API.md",
)

from sli_ui_toolkit.ui.widget_descriptor import InspectSection, WidgetDescriptor

CustomLineEdit.widget_descriptor = WidgetDescriptor(
    family=CustomLineEdit.inspect_spec.family,
    inspect=InspectSection(
        config=getattr(CustomLineEdit.inspect_spec, "config", ()),
        state=CustomLineEdit.inspect_spec.state,
        token_family=getattr(CustomLineEdit.inspect_spec, "token_family", ()),
        regions=getattr(CustomLineEdit.inspect_spec, "regions", False),
        layers=getattr(CustomLineEdit.inspect_spec, "layers", False),
        docs=getattr(CustomLineEdit.inspect_spec, "docs", ""),
    ),
)

from sli_ui_toolkit.ui.managers.navigation_model import (  # noqa: E402
    ControlCapability as _ControlCapability,
    declare_control_capabilities as _declare_control_capabilities,
)

_declare_control_capabilities(
    CustomLineEdit,
    capabilities={_ControlCapability.CARET},
)
