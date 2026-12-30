from __future__ import annotations

import inspect
from weakref import WeakKeyDictionary, ref

import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QPointF, Qt
from PySide6.QtGui import QCursor, QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget


_HOVER_EVENT_TYPES = {
    QEvent.Type.HoverEnter,
    QEvent.Type.HoverMove,
    QEvent.Type.Enter,
    QEvent.Type.MouseMove,
}

_CLEAR_EVENT_TYPES = {
    QEvent.Type.Hide,
    QEvent.Type.WindowDeactivate,
    QEvent.Type.EnabledChange,
}


def _is_alive(widget: QWidget | None) -> bool:
    """True while the shiboken wrapper still owns a live C++ QWidget."""
    if widget is None:
        return False
    try:
        return bool(shiboken6.isValid(widget))  # type: ignore[attr-defined]
    except Exception:
        return False


class HoverCoordinator(QObject):
    """Keeps custom-painted hover state consistent across related widgets.

    Qt delivers enter/leave per widget. Fast pointer motion over dense child
    controls can leave a custom hover animation active when the expected child
    leave never reaches that widget. The coordinator reconciles registered
    widgets against the live pointer; a Leave reconciles only the leaving
    subtree against the pointer and the in-window overlay anchor chain, while
    hiding, disabling or deactivating a window still clears unconditionally.
    """

    def __init__(self) -> None:
        super().__init__()
        # Value is (has_hoverHitTest, has_setHoverActive, accepts_hover_pos),
        # resolved once at registration instead of via hasattr()/signature
        # inspection on every reconcile — these are fixed per widget class and
        # reconcile() runs on every MouseMove in the whole application.
        self._widgets: WeakKeyDictionary[QWidget, tuple[bool, bool, bool]] = (
            WeakKeyDictionary()
        )
        self._installed_app: QCoreApplication | None = None
        # Identity of the last physical input event reconciled. A widget that
        # ignores a mouse move does not stop it: Qt walks the event up the
        # parent chain, and an application filter sees EVERY hop, so one drag
        # step over a text field reconciled the whole registry once per
        # ancestor (measured 2026-12-09: 21 hops x 152 registered widgets =
        # 3344 hover checks per step, ~10.5 ms, constant in text length).
        # Every hop of one physical event carries the same timestamp, global
        # position and window, and reconcile() is a pure function of exactly
        # those, so the tail of the chain is repetition.
        self._last_event_key: tuple[int, int, int, int, int] | None = None

    def register(self, widget: QWidget) -> None:
        self._install()
        self._widgets[widget] = (
            hasattr(widget, "hoverHitTest"),
            hasattr(widget, "setHoverActive"),
            self._accepts_hover_position(widget),
        )
        widget.setMouseTracking(True)
        widget.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        widget_ref = ref(widget)
        widget.destroyed.connect(lambda *_: self._discard_ref(widget_ref))

    @staticmethod
    def _accepts_hover_position(widget: QWidget) -> bool:
        method = getattr(widget, "setHoverActive", None)
        if not callable(method):
            return False
        try:
            parameters = inspect.signature(method).parameters
        except (TypeError, ValueError):
            return False
        return "pos" in parameters

    def unregister(self, widget: QWidget) -> None:
        self._widgets.pop(widget, None)

    def _discard_ref(self, widget_ref) -> None:
        widget = widget_ref()
        if widget is not None:
            self._widgets.pop(widget, None)

    def reconcile(
        self,
        global_pos: QPoint | None = None,
        source_window: QWidget | None = None,
        *,
        root: QWidget | None = None,
    ) -> None:
        """Reconcile registered widgets against the live pointer.

        ``root`` limits the pass to that widget and its descendants (a Leave
        belongs to the subtree that lost the pointer, not to unrelated
        siblings whose own events will arrive separately).
        """
        pos = global_pos if global_pos is not None else QCursor.pos()
        if hasattr(pos, "toPoint"):
            pos = pos.toPoint()
        # One widgetAt() hit-test for the whole reconcile pass, not one per
        # registered widget: with N hover-tracked buttons in a window, doing
        # a per-widget mapFromGlobal()+rect-contains()+widgetAt() on every
        # single MouseMove event (fired continuously during any drag,
        # including ones with nothing to do with these buttons) made hover
        # tracking O(N) expensive-Qt-call work per mouse pixel moved.
        top_widget = QApplication.widgetAt(pos)
        hover_anchors = self._overlay_hover_anchors(top_widget)
        for widget, (has_hit_test, has_set_hover, accepts_pos) in list(
            self._widgets.items()
        ):
            if not _is_alive(widget):
                self._widgets.pop(widget, None)
                continue
            if root is not None and not (widget is root or root.isAncestorOf(widget)):
                continue
            if source_window is not None and widget.window() is not source_window:
                # Hover events in another window normally clear this window's
                # widgets. A popup surface (or a transient overlay in another
                # window) whose anchor lives in this window is the exception:
                # the widgets beneath its anchor keep hover ownership.
                if not any(
                    anchor is widget
                    or widget.isAncestorOf(anchor)
                    or self._in_hover_host(widget, anchor)
                    for anchor in hover_anchors
                ):
                    self._set_hover(widget, has_set_hover, accepts_pos, False)
                    continue
            self._reconcile_widget(
                widget,
                pos,
                top_widget,
                hover_anchors,
                has_hit_test,
                has_set_hover,
                accepts_pos,
            )

    def clear_all(self) -> None:
        for widget, (_, has_set_hover, accepts_pos) in list(self._widgets.items()):
            if not _is_alive(widget):
                self._widgets.pop(widget, None)
                continue
            self._set_hover(widget, has_set_hover, accepts_pos, False)

    def clear_descendants(self, root: QWidget) -> None:
        if not _is_alive(root):
            return
        for widget, (_, has_set_hover, accepts_pos) in list(
            self._widgets.items()
        ):
            if not _is_alive(widget):
                self._widgets.pop(widget, None)
                continue
            if widget is root or root.isAncestorOf(widget):
                self._set_hover(widget, has_set_hover, accepts_pos, False)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        event_type = event.type()
        if event_type in _HOVER_EVENT_TYPES:
            source_window = (
                watched.window() if isinstance(watched, QWidget) else None
            )
            global_pos = self._global_pos_from_event(event)
            if global_pos is None:
                return False
            key = self._physical_event_key(event, source_window)
            if key is not None and key == self._last_event_key:
                return False
            self._last_event_key = key
            self.reconcile(global_pos, source_window=source_window)
        elif event_type == QEvent.Type.Leave:
            # A Leave means "the pointer left THIS widget", not "the pointer left the application":
            # an in-window overlay (combo drop-down, flyout) reparented above the content makes Qt
            # deliver Leave to the covered scroll area while the pointer is still inside it. Clearing
            # descendants here dropped content hover and re-armed HOVER_WIDGET scrollbars on the next
            # move or overlay close. Resolve the real state from the live pointer and the overlay
            # anchor chain instead - one reconciliation path for every hover transition.
            if isinstance(watched, QWidget) and _is_alive(watched):
                pos = QCursor.pos()
                top = QApplication.widgetAt(pos)
                if top is not None and (top is watched or watched.isAncestorOf(top)):
                    # The live pointer is still directly on this widget, so a
                    # real Qt Leave cannot have happened (offscreen/synthetic
                    # sends do this). Honour the Leave and clear the subtree;
                    # a layered overlay is not a descendant, so the in-window
                    # overlay path below still reconciles through its anchor.
                    self.clear_descendants(watched)
                else:
                    # The live pointer may have moved to another window (e.g. a
                    # popup menu closed and the pointer is back over the main
                    # window): scope the reconcile to the window under the
                    # pointer, not the window that emitted the stale Leave.
                    source_window = (
                        top.window()
                        if isinstance(top, QWidget) and _is_alive(top)
                        else None
                    )
                    self.reconcile(
                        pos,
                        source_window=source_window,
                        root=watched,
                    )
            else:
                self.clear_all()
        elif event_type in _CLEAR_EVENT_TYPES:
            if isinstance(watched, QWidget):
                self.clear_descendants(watched)
            else:
                self.clear_all()
        elif event_type == QEvent.Type.ApplicationDeactivate:
            self.clear_all()
        return False

    def _install(self) -> None:
        app = QApplication.instance()
        if app is None or app is self._installed_app:
            return
        if self._installed_app is not None:
            self._installed_app.removeEventFilter(self)
        app.installEventFilter(self)
        self._installed_app = app

    def _reconcile_widget(
        self,
        widget: QWidget,
        global_pos: QPoint,
        top_widget: QWidget | None,
        hover_anchors: tuple[QWidget, ...],
        has_hit_test: bool,
        has_set_hover: bool,
        accepts_pos: bool = False,
    ) -> None:
        if not self._is_reconcilable(widget):
            self._set_hover(widget, has_set_hover, accepts_pos, False)
            return

        in_host = self._in_hover_host(widget, top_widget)
        active = top_widget is not None and (
            top_widget is widget or widget.isAncestorOf(top_widget) or in_host
        )
        # An in-window overlay is reparented onto the window overlay layer, so
        # Qt's top widget is the overlay/row, no longer a descendant of the
        # anchor's host. Its anchor chain is the second hover target that keeps
        # widgets beneath the overlay (e.g. a scroll area with content-hover
        # bars) lit while the overlay's own controls match the first target.
        for anchor in hover_anchors:
            if anchor is widget or widget.isAncestorOf(anchor):
                active = True
                break
            if self._in_hover_host(widget, anchor):
                in_host = True
                active = True
                break
        # A host-lit widget is hovered because the pointer is somewhere on its
        # host card, which may be outside its own regions — the strict
        # hit-test would clear it, so it is skipped while on the host.
        if active and has_hit_test and not in_host:
            local = widget.mapFromGlobal(global_pos)
            active = bool(widget.hoverHitTest(QPointF(local)))  # type: ignore[attr-defined]
        self._set_hover(widget, has_set_hover, accepts_pos, active, global_pos)

    @classmethod
    def _overlay_hover_anchors(
        cls, top_widget: QWidget | None
    ) -> tuple[QWidget, ...]:
        """Anchor chain of an in-window overlay under the pointer.

        Surfaces attached to the host window overlay declare their semantic
        target through ``hover_anchor_widget()`` (``BaseFlyout`` returns its
        anchor, the ComboBox dropdown its owner). Following the chain keeps
        hover ownership for the widgets beneath the overlay while leaving the
        overlay's own controls to the direct top-widget match.
        """
        anchors: list[QWidget] = []
        seen: set[int] = set()
        target = top_widget
        for _ in range(8):
            anchor = cls._nearest_overlay_anchor(target)
            if anchor is None or id(anchor) in seen or anchor is top_widget:
                break
            seen.add(id(anchor))
            anchors.append(anchor)
            target = anchor
        return tuple(anchors)

    @staticmethod
    def _nearest_overlay_anchor(widget: QWidget | None) -> QWidget | None:
        node = widget
        while isinstance(node, QWidget) and _is_alive(node):
            accessor = getattr(node, "hover_anchor_widget", None)
            if callable(accessor):
                try:
                    anchor = accessor()
                except Exception:
                    anchor = None
                if isinstance(anchor, QWidget) and _is_alive(anchor):
                    return anchor
            try:
                node = node.parentWidget()
            except RuntimeError:
                break
        return None

    @staticmethod
    def _in_hover_host(widget: QWidget, top_widget: QWidget | None) -> bool:
        """True when *top_widget* sits inside the widget's declared hover host.

        A composite card declares ``hover_host`` on an embedded action button
        (``Button.setHoverHost``) so hovering anywhere on the card lights the
        button, mirroring the ``widget.isAncestorOf(top_widget)`` rule that
        keeps a card lit while the pointer is over its children. Family
        membership declares extra peer hosts through ``hover_hosts``.
        """
        if top_widget is None:
            return False
        hosts: list[object] = []
        host = getattr(widget, "hover_host", None)
        if isinstance(host, QWidget):
            hosts.append(host)
        extra = getattr(widget, "hover_hosts", None)
        if extra:
            hosts.extend(extra)
        for target in hosts:
            if not isinstance(target, QWidget) or not _is_alive(target):
                continue
            if target is top_widget or target.isAncestorOf(top_widget):
                return True
        return False

    @staticmethod
    def _is_reconcilable(widget: QWidget) -> bool:
        if not _is_alive(widget):
            return False
        return bool(widget.isVisible() and widget.isEnabled())

    @staticmethod
    def _set_hover(
        widget: QWidget,
        has_set_hover: bool,
        accepts_pos: bool,
        active: bool,
        global_pos: QPoint | None = None,
    ) -> None:
        if not has_set_hover or not _is_alive(widget):
            return
        try:
            if active and accepts_pos and global_pos is not None:
                try:
                    widget.setHoverActive(True, QPointF(global_pos))  # type: ignore[attr-defined]
                except TypeError:
                    widget.setHoverActive(active)  # type: ignore[attr-defined]
            else:
                widget.setHoverActive(active)  # type: ignore[attr-defined]
        except RuntimeError:
            # The wrapper is valid but something INSIDE the widget is already torn down (a child, a timer its paint
            # path touches). A teardown sweep must not raise out of an application-wide event filter: the exception
            # lands in Qt's event loop and pytest-qt reports the whole test as a CALL ERROR, hiding its real
            # assertions (measured 2026-12-04: `test_render_queue_tab_rows` passed alone and failed in the full suite).
            return

    @staticmethod
    def _physical_event_key(
        event: QEvent, source_window: QWidget | None
    ) -> tuple[int, int, int, int, int] | None:
        """Identity of the physical input event behind one delivery.

        Returns ``None`` when the event carries no timestamp (nothing to
        correlate against), which disables the skip for that delivery rather
        than risking a wrong one.
        """
        timestamp = getattr(event, "timestamp", None)
        if not callable(timestamp):
            return None
        event_timestamp = int(timestamp())
        if event_timestamp == 0:
            # Synthetic/offscreen events carry timestamp 0; deduping equal
            # keys would skip a later real event reusing the widget address.
            return None
        position = getattr(event, "globalPosition", None)
        point = position().toPoint() if callable(position) else None
        if point is None:
            return None
        return (
            int(event.type().value),
            event_timestamp,
            int(point.x()),
            int(point.y()),
            id(source_window),
        )

    @staticmethod
    def _global_pos_from_event(event: QEvent) -> QPoint | None:
        # Mouse moves and hover moves carry the physical pointer position Qt
        # stamped on the event; use it instead of re-reading the live cursor.
        # Enter and HoverEnter reach this app-wide filter without a usable
        # global position (HoverEnter placeholder measured (-1, -1); Qt also
        # synthesizes Enter after a MouseMove with no globalPosition), so
        # those deliveries are skipped instead of reconciling against a parked
        # cursor and clearing hover the mouse move just set.
        event_type = event.type()
        if event_type in (QEvent.Type.Enter, QEvent.Type.HoverEnter):
            return None
        if isinstance(event, QMouseEvent) or event_type == QEvent.Type.HoverMove:
            position = getattr(event, "globalPosition", None)
            if not callable(position):
                return None
            try:
                point = position().toPoint()
            except (AttributeError, RuntimeError, TypeError):
                return None
            if point.x() == -1 and point.y() == -1:
                return None
            return point
        return QCursor.pos()


_COORDINATOR = HoverCoordinator()


def hover_coordinator() -> HoverCoordinator:
    return _COORDINATOR


def register_hover_widget(widget: QWidget) -> None:
    _COORDINATOR.register(widget)


def unregister_hover_widget(widget: QWidget) -> None:
    _COORDINATOR.unregister(widget)
