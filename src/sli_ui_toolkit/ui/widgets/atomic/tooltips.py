from __future__ import annotations
from sli_ui_toolkit.ui.managers.ui_metrics import connect_weak_slot

import html
import math
import os
import re
import time

import shiboken6
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QCursor, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import ui_font
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import scaled_radius
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    TokenOverrideMixin,
    resolve_token,
)
from ..helpers import draw_rounded_shadow

class _TooltipBubble(QWidget, TokenOverrideMixin):
    SHADOW_RADIUS = 8
    CONTENT_RADIUS = 5
    #: Widest a tooltip's text column ever gets, DESIGN px. Without a cap a long paragraph
    #: (a warning sentence, a plain-text help line) painted as ONE line across the whole
    #: window - measured 2026-12-13: a 190-character warning stretched past the host's edge
    #: while the bubble's own placement clamp only moved it, never shrank it. The host's
    #: width caps it further in `_show_now`, so a narrow window keeps the bubble inside.
    MAX_CONTENT_WIDTH_PX = 560

    def __init__(self, parent: QWidget):
        if parent is None:
            raise ValueError("_TooltipBubble requires an in-window parent widget")
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Widget)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # The bubble floats over the host: it must never steal hover/click events from the control under it.
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            self.SHADOW_RADIUS,
            self.SHADOW_RADIUS,
            self.SHADOW_RADIUS,
            self.SHADOW_RADIUS,
        )
        layout.setSpacing(0)
        # Local import: `text.text` imports `atomic.label_context_menu`, and this module is
        # loaded through the atomic package - a module-level import would cycle through it.
        # HTML is the one setting (`mode="rich"` + `set_html`): the same body `RichTextView`
        # paints, so rich tooltip documents and plain lines share one text surface.
        from sli_ui_toolkit.ui.widgets.text.text import Text

        self.label = Text(
            mode="rich", parent=self, word_wrap=True, color_token="tooltip.text"
        )
        self.label.setObjectName("TooltipContentWidget")
        self.label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        engine = self.label.canvas()
        if engine is not None:
            engine.set_doc_inset((4, 4, 4, 4))
        self.label.set_rich_font(ui_font())
        layout.addWidget(self.label)
        self.hide()

    def set_text(self, text: str, max_content_width: int | None = None) -> int:
        """Set the body (HTML when it looks like HTML, plain otherwise) and pin its width.

        Returns the chosen content width. The height is NOT settled here: the document engine
        only lays out at its true width once the bubble is shown at that width, so `_show_now`
        calls `sync_height` after the provisional show (probed: a hidden relayout measures
        against the stale zero width and reports several times the real height).
        """
        limit = scaled_px(self.MAX_CONTENT_WIDTH_PX)
        if max_content_width is not None and max_content_width > 0:
            limit = min(limit, int(max_content_width))
        self.label.set_rich_font(ui_font())
        body = str(text)
        # The same HTML sniff `RichTextView.setText` applies (the rule the old QLabel applied):
        # markup goes to the rich path, a plain line is escaped with newlines as `<br>`.
        markup = body if body.lstrip().startswith("<") else html.escape(body).replace("\n", "<br>")
        self.label.set_html(markup)
        metrics = QFontMetricsF(ui_font())
        flat = self.label.text()
        # Fractional advance: integer QFontMetrics.horizontalAdvance reported 86 px for
        # 12 px Fira Mono's "Меню очереди" while the layout needs 86.25, so a width
        # pinned to 86 broke the line at the space inside a bubble sized for one line
        # (measured 2026-12-23). boundingRect covers glyphs wider than their advance.
        natural = max(
            (
                math.ceil(
                    max(
                        metrics.horizontalAdvance(line),
                        metrics.boundingRect(line).width(),
                    )
                )
                for line in flat.split("\n")
            ),
            default=0,
        ) + 8  # the doc inset on both sides
        target = min(natural, limit) if limit > 0 else natural
        target = max(1, int(target))
        self.label.setFixedWidth(target)
        self.adjustSize()
        return target

    def sync_height(self) -> None:
        """Take the engine's laid-out height at the pinned width (the `_sync_height` pattern)."""
        engine = self.label.canvas()
        if engine is None:
            return
        engine.resize(max(1, self.label.width()), max(1, engine.height()))
        height = engine.minimumHeight()
        if height > 0:
            self.label.setFixedHeight(height)
        self.adjustSize()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        geo = self.label.geometry()
        radius = scaled_radius(self.CONTENT_RADIUS)
        draw_rounded_shadow(
            painter,
            geo,
            steps=self.SHADOW_RADIUS,
            radius=radius,
        )
        painter.setBrush(resolve_token(self, "surface.background"))
        painter.setPen(QPen(resolve_token(self, "tooltip.border"), 1))
        painter.drawRoundedRect(geo, radius, radius)
        painter.end()

def _is_tab_bar_like(watched) -> bool:
    return hasattr(watched, "tabAt") and hasattr(watched, "tabToolTip")


def _point_in(watched, event):
    """The event's point in `watched`'s coordinates, or None when the event carries none."""
    raw = event.pos() if hasattr(event, "pos") else None
    if raw is None:
        return None
    return raw.toPoint() if hasattr(raw, "toPoint") else raw


def _event_global_pos(event):
    """The cursor's global position from a mouse/hover event, or None for events without one."""
    fn = getattr(event, "globalPosition", None)
    if callable(fn):
        try:
            return fn().toPoint()
        except Exception:
            pass
    fn = getattr(event, "globalPos", None)
    if callable(fn):
        try:
            return fn()
        except Exception:
            pass
    return None


def _per_point_tooltip(watched, point):
    """A widget that states facts PER POINT answers for itself (`tooltip_at(point)`).

    One widget can carry several facts: a queue row is ONE Button whose thumbnail, title, resolution line, path, folder
    glyph and "..." are its REGIONS, and the owner asked for each of them to state its own fact (2026-12-02: the path
    button must show the full path, the resolution button the resolution - and the "..." and the progress badge state
    NOTHING, a tooltip there only repeats what is on screen). Qt's tooltip is per WIDGET, and this application-wide
    interceptor used to answer `widget.toolTip()` for every point of such a control - so a row written to state one
    fact per region showed the SAME line everywhere. The convention is one method and two answers:

    * `None` - this widget/hook has nothing to say, fall back to `widget.toolTip()`;
    * a string (EMPTY INCLUDED) - this is the answer for this point, and an empty string means "no tooltip here", which
      the interceptor must honour instead of falling back.
    """
    hook = getattr(watched, "tooltip_at", None)
    if not callable(hook) or point is None:
        return None
    try:
        text = hook(point)
    except Exception:
        return None
    if text is None:
        return None
    return str(text)


def _resolve_tooltip_text(watched, event) -> str:
    if event.type() == QEvent.Type.ToolTip:
        per_point = _per_point_tooltip(watched, _point_in(watched, event))
        if per_point is not None:
            return per_point
    if _is_tab_bar_like(watched) and event.type() == QEvent.Type.ToolTip:
        raw = event.pos() if hasattr(event, "pos") else None
        if raw is not None:
            pos = raw.toPoint() if hasattr(raw, "toPoint") else raw
            idx = watched.tabAt(pos)
            if idx >= 0:
                text = watched.tabToolTip(idx)
                if text:
                    return text
    return watched.toolTip() if hasattr(watched, "toolTip") else ""


class _TooltipInterceptor(QObject):
    def eventFilter(self, watched, event):
        # App-level filters can see non-QObject watched (e.g. QRhi); never
        # forward those to QObject.eventFilter - PySide rejects the call.
        if not isinstance(watched, QObject):
            return False
        t = event.type()
        if t in (QEvent.Type.MouseMove, QEvent.Type.HoverMove):
            pos = _event_global_pos(event)
            if pos is not None:
                PathTooltip.get_instance().note_mouse_move(pos)
            return False
        if t == QEvent.Type.ToolTip:
            if not _should_handle_tooltip_widget(watched):
                return False
            tooltip_text = _resolve_tooltip_text(watched, event)
            if tooltip_text:
                global_pos = (
                    event.globalPos()
                    if hasattr(event, "globalPos")
                    else watched.mapToGlobal(watched.rect().center())
                )
                PathTooltip.get_instance().show_tooltip(global_pos, tooltip_text)
                return True
            return False
        if t == QEvent.Type.Enter:
            # Cursor came from outside this widget: never hand a live tooltip over instantly (it would follow the
            # pointer); hide the previous bubble and let the next stationary hover raise a fresh one.
            PathTooltip.get_instance().hide_tooltip()
            return False
        if t == QEvent.Type.Leave:
            # Moving off the control hides the tooltip immediately; there is no instant hand-over to a neighbour.
            PathTooltip.get_instance().hide_tooltip()
            return False
        if t in (
            QEvent.Type.Hide,
            QEvent.Type.Close,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.Wheel,
        ):
            PathTooltip.get_instance().hide_tooltip()
        return False

class _ApplicationTooltipInterceptor(QObject):
    def eventFilter(self, watched, event):
        if not isinstance(watched, QObject):
            return False
        t = event.type()
        if t in (QEvent.Type.MouseMove, QEvent.Type.HoverMove):
            # Real pointer motion over any widget (QWindow events included): a tooltip never follows the cursor.
            # Moving beyond the small tolerance hides the bubble / cancels a pending show; Qt's next ToolTip event
            # after the cursor rests schedules a fresh hover delay.
            pos = _event_global_pos(event)
            if pos is not None:
                PathTooltip.get_instance().note_mouse_move(pos)
            return False
        if t == QEvent.Type.ToolTip:
            if not _should_handle_tooltip_widget(watched):
                return False
            tooltip_text = _resolve_tooltip_text(watched, event)
            if tooltip_text:
                global_pos = (
                    event.globalPos()
                    if hasattr(event, "globalPos")
                    else watched.mapToGlobal(watched.rect().center())
                )
                PathTooltip.get_instance().show_tooltip(global_pos, tooltip_text)
                return True
            return False
        if t == QEvent.Type.Enter:
            # Entering another widget is pointer movement too: hide the old bubble; the new target pays its own
            # hover delay via its ToolTip event instead of inheriting an instant hand-over.
            PathTooltip.get_instance().hide_tooltip()
            return False
        if t == QEvent.Type.Leave:
            PathTooltip.get_instance().hide_tooltip()
            return False
        if t in (
            QEvent.Type.Hide,
            QEvent.Type.Close,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.Wheel,
            QEvent.Type.FocusOut,
            QEvent.Type.WindowDeactivate,
        ):
            PathTooltip.get_instance().hide_tooltip()
        return False

def _should_handle_tooltip_widget(watched) -> bool:
    if not isinstance(watched, QWidget):
        return False
    try:
        if not shiboken6.isValid(watched):  # type: ignore[attr-defined]
            return False
    except Exception:
        return False
    if bool(getattr(watched, "_disable_custom_tooltip", False)):
        return False
    if _is_tab_bar_like(watched):
        return True
    if not hasattr(watched, "toolTip"):
        return False
    return bool(watched.toolTip())

def install_custom_tooltip(widget: QWidget):
    if widget is None or getattr(widget, "_custom_tooltip_installed", False):
        return
    interceptor = _TooltipInterceptor(widget)
    widget.installEventFilter(interceptor)
    setattr(widget, "_custom_tooltip_installed", True)
    setattr(widget, "_custom_tooltip_interceptor", interceptor)

def install_application_tooltips(app: QApplication | None):
    if app is None or getattr(app, "_custom_tooltip_installed", False):
        return
    interceptor = _ApplicationTooltipInterceptor(app)
    app.installEventFilter(interceptor)
    setattr(app, "_custom_tooltip_installed", True)
    setattr(app, "_custom_tooltip_interceptor", interceptor)

def set_application_tooltips_enabled(enabled: bool) -> None:
    PathTooltip.get_instance().set_enabled(enabled)

def application_tooltips_enabled() -> bool:
    return PathTooltip.get_instance().is_enabled()

class PathTooltip(QObject):
    _instance = None
    DEFAULT_SHOW_DELAY_MS = 500
    #: Industrial tooltip placement: the visible plate sits a consistent gap right/below the cursor (or flips
    #: above/left at the host edge). Design px, scaled by UiScale. Configurable through `set_offset()` / the
    #: `SLI_TOOLTIP_OFFSET="x,y"` environment variable so hosts and tests share one number.
    DEFAULT_OFFSET_PX = (12, 20)
    OFFSET_ENV = "SLI_TOOLTIP_OFFSET"
    #: Pointer movement larger than this (design px) hides a shown/pending tooltip: a tooltip never follows the cursor.
    MOVE_HIDE_THRESHOLD_PX = 3
    #: Deprecated hand-over window kept for API compatibility. Instant hand-over is gone: moving the pointer hides
    #: the bubble, and the next stationary hover pays the normal show delay again.
    SESSION_IDLE_MS = 1500

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = PathTooltip()
        return cls._instance

    def __init__(self) -> None:
        if PathTooltip._instance is not None:
            raise RuntimeError("Singleton")
        super().__init__(None)
        self._label: _TooltipBubble | None = None
        self._host: QWidget | None = None
        self._enabled = True
        self._show_delay_ms = self.DEFAULT_SHOW_DELAY_MS
        self._offset_x, self._offset_y = self._initial_offset()
        self._pending_pos: QPoint | None = None
        self._pending_text: str = ""
        self._pending_delay_ms = 0
        self._shown_cursor_pos: QPoint | None = None
        self._shown_text: str = ""
        self._show_timer = QTimer(self)
        self._show_timer.setSingleShot(True)
        self._show_timer.timeout.connect(self._show_pending_tooltip)
        #: Legacy field (kept so old callers can read it); session hand-over is no longer auto-instant.
        self._session_until_ms = 0.0
        #: Legacy timer kept for the deprecated `defer_hide_tooltip` method.
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._complete_deferred_hide)
        self.theme_manager = ThemeManager.get_instance()
        connect_weak_slot(self.theme_manager.theme_changed, self, "_apply_style")

    @classmethod
    def _initial_offset(cls) -> tuple[int, int]:
        raw = os.environ.get(cls.OFFSET_ENV, "").strip()
        if raw:
            parts = [part for part in re.split(r"[,\s]+", raw) if part]
            if len(parts) == 2:
                try:
                    x, y = int(parts[0]), int(parts[1])
                    if x >= 0 and y >= 0:
                        return x, y
                except ValueError:
                    pass
        return cls.DEFAULT_OFFSET_PX

    def set_offset(self, x: int, y: int) -> None:
        """Set the consistent cursor gap in DESIGN px (scaled by UiScale at placement time)."""
        self._offset_x = max(0, int(x))
        self._offset_y = max(0, int(y))

    def offset_px(self) -> tuple[int, int]:
        """The configured cursor gap in DESIGN px."""
        return int(self._offset_x), int(self._offset_y)

    @staticmethod
    def _now_ms() -> float:
        return time.monotonic() * 1000.0

    def _is_tooltip_visible(self) -> bool:
        label = self._label
        return label is not None and self._is_alive(label) and bool(label.isVisible())

    def session_active(self) -> bool:
        """True while a tooltip bubble is currently visible (no instant hand-over: moving hides it)."""
        return self._is_tooltip_visible()

    def _cursor_moved(self, from_pos: QPoint, to_pos: QPoint) -> bool:
        threshold = max(1, int(scaled_px(self.MOVE_HIDE_THRESHOLD_PX)))
        dx = int(to_pos.x()) - int(from_pos.x())
        dy = int(to_pos.y()) - int(from_pos.y())
        return abs(dx) > threshold or abs(dy) > threshold

    def note_mouse_move(self, global_pos) -> None:
        """Industrial tooltip rule: the bubble stays where it appeared while the cursor rests and disappears when
        the pointer moves. Movement beyond the small tolerance hides a shown tooltip and cancels a pending show;
        Qt's next ToolTip event after the cursor rests schedules a fresh hover delay at the new position."""
        pos = QPoint(global_pos)
        if self._is_tooltip_visible() and self._shown_cursor_pos is not None:
            if self._cursor_moved(self._shown_cursor_pos, pos):
                self.hide_tooltip()
        elif self._show_timer.isActive() and self._pending_pos is not None:
            if self._cursor_moved(self._pending_pos, pos):
                self.hide_tooltip()

    def _is_alive(self, widget: QWidget | None) -> bool:
        if widget is None:
            return False
        try:
            widget.objectName()
            return True
        except RuntimeError:
            return False

    def _clear_label_ref(self):
        self._label = None
        self._host = None

    def _resolve_host(self, global_pos: QPoint) -> QWidget | None:
        instance = QApplication.instance()
        if not isinstance(instance, QApplication):
            return None
        app = instance

        widget = QApplication.widgetAt(global_pos)
        if widget is None:
            widget = app.activeWindow()
        if widget is None:
            widgets = app.topLevelWidgets()
            widget = widgets[-1] if widgets else None
        if widget is None:
            return None
        return widget.window()

    def _ensure_label(self, host: QWidget) -> _TooltipBubble:
        if not self._is_alive(self._label):
            self._label = None
        if not self._is_alive(self._host):
            self._host = None

        if self._label is not None and self._host is host:
            return self._label

        if self._host is not None:
            try:
                self._host.removeEventFilter(self)
            except Exception:
                pass

        if self._label is None:
            self._label = _TooltipBubble(host)
            self._label.destroyed.connect(lambda *_: self._clear_label_ref())
            self._label.hide()
        else:
            self._label.setParent(host)

        self._host = host
        self._host.installEventFilter(self)
        self._apply_style()
        return self._label

    def _apply_style(self):
        if not self._is_alive(self._label):
            self._label = None
            return
        label = self._label.label
        # The body's face is the UI font; its ink is the `tooltip.text` color token the
        # `Text` was built with (the engine recolors on theme change itself).
        label.set_rich_font(ui_font())
        label.update()
        self._label.update()

    def _show_now(self, pos: QPoint, text: str) -> None:
        if not self._enabled:
            return
        if not text:
            return

        host = self._resolve_host(pos)
        if host is None:
            return

        label = self._ensure_label(host)

        # The bubble's rect carries a SHADOW_RADIUS margin on every side, so placing the RECT at the offset put the
        # VISIBLE plate a shadow-width further out: the cursor gap read as 28 px instead of the stated 20 (the margin is
        # transparent, only the plate is seen). Place the plate, not the rect: the visible plate sits at a consistent
        # configured gap right/below the cursor and flips above/left when it would leave the host.
        inset = int(getattr(label, "SHADOW_RADIUS", 0) or 0)
        bounds = host.rect().adjusted(8, 8, -8, -8)
        # The text column may not take more than the host gives it: the design cap alone would
        # still overflow a narrow window, and the placement clamp below only MOVES a too-wide
        # bubble (its right edge then leaves the window).
        available = bounds.width() - 2 * inset if bounds.width() > 0 else None
        label.set_text(text, available)
        cursor_local = host.mapFromGlobal(pos)
        gap_x = int(scaled_px(self._offset_x))
        gap_y = int(scaled_px(self._offset_y))

        def _placed_rect() -> QRect:
            plate_w = max(1, int(label.width()) - 2 * inset)
            plate_h = max(1, int(label.height()) - 2 * inset)
            x = cursor_local.x() + gap_x
            y = cursor_local.y() + gap_y
            if bounds.width() > 0 and bounds.height() > 0:
                right = bounds.left() + bounds.width() - 1
                bottom = bounds.top() + bounds.height() - 1
                if x + plate_w - 1 > right:
                    flipped_x = cursor_local.x() - gap_x - plate_w
                    x = flipped_x if flipped_x >= bounds.left() else max(bounds.left(), min(x, right - plate_w + 1))
                else:
                    x = max(bounds.left(), x)
                if y + plate_h - 1 > bottom:
                    flipped_y = cursor_local.y() - gap_y - plate_h
                    y = flipped_y if flipped_y >= bounds.top() else max(bounds.top(), min(y, bottom - plate_h + 1))
                else:
                    y = max(bounds.top(), y)
            return QRect(x - inset, y - inset, int(label.width()), int(label.height()))

        # Provisional show at the pinned width: the document engine only lays out at its true
        # width once visible there, and `sync_height` then reads its real height. Both geometry
        # passes run synchronously before any paint is delivered, so this never flashes tall.
        label.setGeometry(_placed_rect())
        label.show()
        label.sync_height()
        label.setGeometry(_placed_rect())
        label.raise_()
        self._hide_timer.stop()
        self._shown_cursor_pos = QPoint(pos)
        self._shown_text = str(text)
        self._session_until_ms = self._now_ms() + self.SESSION_IDLE_MS

    def _show_pending_tooltip(self) -> None:
        pos = self._pending_pos
        text = self._pending_text
        self._pending_pos = None
        self._pending_text = ""
        self._pending_delay_ms = 0
        if pos is None or not text:
            return
        self._show_now(pos, text)

    def show_tooltip(self, pos: QPoint, text: str, delay_ms: int | None = None):
        if not self._enabled:
            return
        if not text:
            return

        pos = QPoint(pos)
        body = str(text)
        delay = self._show_delay_ms if delay_ms is None else max(0, int(delay_ms))
        # A visible tooltip is NEVER relocated to follow the pointer: a repeated request at the same resting spot
        # for the same text keeps the bubble as it is; a request from a moved spot (or new text) hides the old
        # bubble first and schedules the new one after the hover delay. A pending show restarts only when the spot
        # or the text really changed, so repeated ToolTip events at one spot do not keep pushing the timer back.
        if self._is_tooltip_visible():
            same_spot = self._shown_cursor_pos is not None and not self._cursor_moved(self._shown_cursor_pos, pos)
            if same_spot and body == self._shown_text:
                return
            self.hide_tooltip()
        elif self._show_timer.isActive() and self._pending_pos is not None:
            if self._pending_pos == pos and self._pending_text == body:
                return
            self.hide_tooltip()
        self._hide_timer.stop()
        self._pending_pos = pos
        self._pending_text = body
        self._pending_delay_ms = delay

        if delay <= 0:
            self._show_timer.stop()
            self._show_pending_tooltip()
            return

        self._show_timer.start(delay)

    def hide_tooltip(self):
        # The timers outlive the C++ side during interpreter shutdown: an eventFilter can still call this after Qt
        # deleted the QTimer (measured 2026-12-08 on a leased display - the shutdown traceback buried the exit code of
        # a run that had succeeded). `_is_alive` is the same guard the label and the host already go through.
        if self._is_alive(self._hide_timer):
            self._hide_timer.stop()
        if self._is_alive(self._show_timer):
            self._show_timer.stop()
        self._pending_pos = None
        self._pending_text = ""
        self._pending_delay_ms = 0
        if self._is_alive(self._label):
            self._label.hide()
        else:
            self._label = None
        self._shown_cursor_pos = None
        self._shown_text = ""
        self._session_until_ms = 0.0

    def defer_hide_tooltip(self) -> None:
        """Deprecated alias for `hide_tooltip()`: there is no instant hand-over to preserve across Leave/Enter."""
        self.hide_tooltip()

    def _complete_deferred_hide(self) -> None:
        self.hide_tooltip()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        if not self._enabled:
            self.hide_tooltip()

    def is_enabled(self) -> bool:
        return self._enabled

    def set_show_delay_ms(self, delay_ms: int) -> None:
        self._show_delay_ms = max(0, int(delay_ms))

    def show_delay_ms(self) -> int:
        return int(self._show_delay_ms)

    def eventFilter(self, watched, event):
        if watched is self._host:
            t = event.type()
            if t in (QEvent.Type.MouseMove, QEvent.Type.HoverMove):
                pos = _event_global_pos(event)
                if pos is not None:
                    self.note_mouse_move(pos)
            elif t == QEvent.Type.Leave:
                self.hide_tooltip()
            elif t in (
                QEvent.Type.Resize,
                QEvent.Type.Move,
                QEvent.Type.Hide,
                QEvent.Type.Close,
                QEvent.Type.WindowStateChange,
            ):
                self.hide_tooltip()
        return super().eventFilter(watched, event)


def set_tooltip_offset(x: int, y: int) -> None:
    """Configure the consistent cursor gap (design px) for every application tooltip."""
    PathTooltip.get_instance().set_offset(x, y)


def tooltip_offset() -> tuple[int, int]:
    """The configured cursor gap in design px (see `PathTooltip.DEFAULT_OFFSET_PX`)."""
    return PathTooltip.get_instance().offset_px()
