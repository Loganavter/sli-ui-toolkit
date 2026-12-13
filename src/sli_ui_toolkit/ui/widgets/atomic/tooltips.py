from __future__ import annotations

import html
import time

import shiboken6
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QCursor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import ui_font
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from ..helpers import draw_rounded_shadow

class _TooltipBubble(QWidget):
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
        # HTML is the one setting (`mode="document"` + `set_html`): the same body `RichTextView`
        # paints, so rich tooltip documents and plain lines share one text surface.
        from sli_ui_toolkit.ui.widgets.text.text import Text

        self.label = Text(
            mode="document", parent=self, word_wrap=True, color_token="tooltip.text"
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
        metrics = QFontMetrics(ui_font())
        flat = self.label.text()
        natural = max(
            (metrics.horizontalAdvance(line) for line in flat.split("\n")), default=0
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
        draw_rounded_shadow(
            painter,
            geo,
            steps=self.SHADOW_RADIUS,
            radius=self.CONTENT_RADIUS,
        )
        tm = ThemeManager.get_instance()
        painter.setBrush(tm.get_color("surface.background"))
        painter.setPen(QPen(tm.get_color("tooltip.border"), 1))
        painter.drawRoundedRect(geo, self.CONTENT_RADIUS, self.CONTENT_RADIUS)
        painter.end()

def _is_tab_bar_like(watched) -> bool:
    return hasattr(watched, "tabAt") and hasattr(watched, "tabToolTip")


def _point_in(watched, event):
    """The event's point in `watched`'s coordinates, or None when the event carries none."""
    raw = event.pos() if hasattr(event, "pos") else None
    if raw is None:
        return None
    return raw.toPoint() if hasattr(raw, "toPoint") else raw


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
        # forward those to QObject.eventFilter — PySide rejects the call.
        if not isinstance(watched, QObject):
            return False
        t = event.type()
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
            # Cursor moved onto a NEW tooltip target while a session is live:
            # show instantly instead of re-paying the whole hover delay (Qt
            # re-delays the next widget's ToolTip event).
            if _should_handle_tooltip_widget(watched):
                text = watched.toolTip() if hasattr(watched, "toolTip") else ""
                if text and PathTooltip.get_instance().session_active():
                    PathTooltip.get_instance().show_tooltip(
                        QCursor.pos(), text, delay_ms=0
                    )
            return False
        if t == QEvent.Type.Leave:
            # Qt sends Leave(old) then Enter(new) synchronously while handling
            # one mouse move, so only SCHEDULE the close: a neighbour's Enter
            # in the same dispatch still finds the tooltip up and hands over
            # instantly. With no Enter the close completes on the next tick.
            PathTooltip.get_instance().defer_hide_tooltip()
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
            if _should_handle_tooltip_widget(watched):
                # The hand-over while a session is live: the fact under the cursor, not only the widget's own line.
                per_point = None
                try:
                    per_point = _per_point_tooltip(watched, watched.mapFromGlobal(QCursor.pos()))
                except Exception:
                    per_point = None
                text = per_point if per_point is not None else (
                    watched.toolTip() if hasattr(watched, "toolTip") else "")
                if text and PathTooltip.get_instance().session_active():
                    PathTooltip.get_instance().show_tooltip(
                        QCursor.pos(), text, delay_ms=0
                    )
            return False
        if t == QEvent.Type.Leave:
            # Same as the per-widget filter: Qt delivers Leave(old) before
            # Enter(new) in one dispatch, so defer the close to keep the
            # hand-over instant.
            PathTooltip.get_instance().defer_hide_tooltip()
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
    #: A tooltip "session": once a tooltip is SHOWN, the next target's tooltip
    #: appears INSTANTLY while the cursor travels between targets (the naive
    #: per-widget wake-up made a 2px move to a neighbour pay the whole delay
    #: again). The session is only a hand-over aid: a COMPLETED close ends it,
    #: so the next hover after a close pays the full show delay again — the
    #: uniform behaviour the product owner asked for. ``SESSION_IDLE_MS`` is
    #: the upper bound on how long a shown-but-not-yet-closed tooltip keeps the
    #: session armed; the close itself ends it immediately.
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
        self._pending_pos: QPoint | None = None
        self._pending_text: str = ""
        self._pending_delay_ms = 0
        self._show_timer = QTimer(self)
        self._show_timer.setSingleShot(True)
        self._show_timer.timeout.connect(self._show_pending_tooltip)
        #: Monotonic ms until which a shown tooltip keeps the "session" alive.
        self._session_until_ms = 0.0
        #: Deferred close for the hand-over: ``defer_hide_tooltip`` only
        #: schedules ``hide_tooltip`` for the next event-loop tick so a
        #: same-dispatch ``Enter`` on a neighbour can still show instantly.
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._complete_deferred_hide)
        self.theme_manager = ThemeManager.get_instance()
        self.theme_manager.theme_changed.connect(self._apply_style)

    @staticmethod
    def _now_ms() -> float:
        return time.monotonic() * 1000.0

    def session_active(self) -> bool:
        """True while a shown tooltip may still hand over to a neighbour.

        A caller may use this to show the next tooltip INSTANTLY (``delay_ms=0``)
        instead of re-paying the whole wake-up delay. The session starts when a
        tooltip is shown and ends when that tooltip's close completes — a
        closed tooltip does not keep the session alive.
        """
        return self._now_ms() < self._session_until_ms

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
        # transparent, only the plate is seen). Place the plate, not the rect.
        inset = int(getattr(label, "SHADOW_RADIUS", 0) or 0)
        bounds = host.rect().adjusted(8, 8, -8, -8)
        # The text column may not take more than the host gives it: the design cap alone would
        # still overflow a narrow window, and the placement clamp below only MOVES a too-wide
        # bubble (its right edge then leaves the window).
        available = bounds.width() - 2 * inset if bounds.width() > 0 else None
        label.set_text(text, available)

        local_pos = host.mapFromGlobal(pos) + QPoint(0, 20) - QPoint(inset, inset)

        def _placed_rect() -> QRect:
            placed = QRect(local_pos, label.size())
            if bounds.width() > 0 and bounds.height() > 0:
                x = max(bounds.left(), min(placed.x(), bounds.right() - placed.width() + 1))
                y = max(bounds.top(), min(placed.y(), bounds.bottom() - placed.height() + 1))
                placed.moveTo(x, y)
            return placed

        # Provisional show at the pinned width: the document engine only lays out at its true
        # width once visible there, and `sync_height` then reads its real height. Both geometry
        # passes run synchronously before any paint is delivered, so this never flashes tall.
        label.setGeometry(_placed_rect())
        label.show()
        label.sync_height()
        label.setGeometry(_placed_rect())
        label.raise_()
        # A show supersedes any close still pending from a Leave: cancel it so
        # the hand-over bubble is not hidden under us.
        self._hide_timer.stop()
        # Arm/extend the session: the cursor is now "in" tooltip territory.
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

        delay = self._show_delay_ms if delay_ms is None else max(0, int(delay_ms))
        # A live session (hand-over from a tooltip that is still up) shows the
        # next tooltip INSTANTLY — no re-creation gap. A completed close has
        # ended the session, so a fresh hover pays ``_show_delay_ms`` again.
        if delay_ms is None and self.session_active():
            delay = 0
        # A new show supersedes a close still pending from a Leave.
        self._hide_timer.stop()
        self._pending_pos = QPoint(pos)
        self._pending_text = str(text)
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
        # A completed close ENDS the session: the next tooltip pays the full
        # show delay again (the product owner's rule). The hand-over is not
        # lost — `defer_hide_tooltip` keeps the session alive until the
        # same-dispatch Enter on the neighbour target has been handled.
        self._session_until_ms = 0.0

    def defer_hide_tooltip(self) -> None:
        """Schedule ``hide_tooltip()`` for the end of the current tick.

        Qt's ``QApplicationPrivate::dispatchEnterLeave`` sends ``Leave(old)``
        and then ``Enter(new)`` synchronously while handling a single mouse
        move. Deferring the close by one tick keeps the session (and the
        bubble) alive across that dispatch, so the neighbour's ``Enter`` still
        hands over instantly; when no ``Enter`` follows, the close completes on
        the next tick and the session ends.
        """
        self._hide_timer.start(0)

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
            if t == QEvent.Type.Leave:
                # The cursor left the host window; defer like a widget Leave so
                # a same-dispatch Enter on the destination still hands over.
                self.defer_hide_tooltip()
            elif t in (
                QEvent.Type.Resize,
                QEvent.Type.Move,
                QEvent.Type.Hide,
                QEvent.Type.Close,
                QEvent.Type.WindowStateChange,
            ):
                self.hide_tooltip()
        return super().eventFilter(watched, event)
