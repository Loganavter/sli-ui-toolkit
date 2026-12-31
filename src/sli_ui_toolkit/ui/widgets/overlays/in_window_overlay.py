"""Top-level in-window overlay infrastructure.

The overlay fills its parent window, stays inside Qt's normal widget hierarchy,
and can host arbitrary child widgets from this toolkit or from the host app.
It is a canonical :class:`Surface` (kind ``overlay``, modal policy) so attach,
stacking, dismissal, focus and navigation come from the surface core.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.surfaces import (
    DismissTrigger,
    Surface,
    SurfaceFocus,
    SurfaceKind,
    SurfacePolicy,
)


class OverlaySlot(Enum):
    """Relative widget placement around the anchor center."""

    CENTER = (0, 0)
    UP = (0, -1)
    DOWN = (0, 1)
    LEFT = (-1, 0)
    RIGHT = (1, 0)
    UP_LEFT = (-1, -1)
    UP_RIGHT = (1, -1)
    DOWN_LEFT = (-1, 1)
    DOWN_RIGHT = (1, 1)


@dataclass(slots=True)
class OverlayItem:
    """Registered child widget metadata."""

    key: str | None
    widget: QWidget
    slot: OverlaySlot | None
    distance: int | None
    geometry: QRect | None


class TopLevelInWindowOverlay(Surface):
    """A modal full-parent overlay that can host arbitrary widgets.

    Widgets can be placed either in an ``OverlaySlot`` around the anchor center
    or with an explicit geometry in overlay-local coordinates.
    """

    dismissed = Signal()
    SURFACE_CHROME = False
    SURFACE_PANEL = False
    SURFACE_FOCUS_RING = False
    SHADOW_RADIUS = 0

    def __init__(
        self,
        parent: QWidget,
        *,
        anchor: QWidget | None = None,
        close_on_background: bool = True,
        close_on_escape: bool = True,
        close_on_deactivate: bool = True,
        default_distance: int = 96,
    ):
        if parent is None:
            raise ValueError("TopLevelInWindowOverlay requires an in-window parent widget")
        self._anchor = anchor
        self._close_on_background = close_on_background
        self._close_on_escape = close_on_escape
        self._close_on_deactivate = close_on_deactivate
        self._default_distance = default_distance
        self._items: list[OverlayItem] = []
        self._dismissing = False
        self._navigation_opener: QWidget | None = None
        super().__init__(parent)
        self.setMouseTracking(True)
        dismiss = set()
        if close_on_escape:
            dismiss.add(DismissTrigger.ESCAPE)
        if close_on_background:
            dismiss.add(DismissTrigger.BACKGROUND_PRESS)
        if close_on_deactivate:
            dismiss.add(DismissTrigger.DEACTIVATE)
        self.set_surface_policy(
            SurfacePolicy(
                kind=SurfaceKind.OVERLAY,
                layer=2,
                modal=True,
                focus=SurfaceFocus.GRAB_SELF,
                close_on_anchor_move=False,
                dismiss_on=frozenset(dismiss),
            )
        )

    def set_anchor(self, anchor: QWidget | None) -> None:
        self._anchor = anchor
        if self.isVisible():
            self.reposition()

    def add_widget(
        self,
        widget: QWidget,
        *,
        key: str | None = None,
        slot: OverlaySlot | None = OverlaySlot.CENTER,
        distance: int | None = None,
        geometry: QRect | None = None,
    ) -> QWidget:
        """Add any child widget to the overlay.

        ``geometry`` takes precedence over slot placement. When no explicit
        geometry is supplied, the widget keeps its current size if valid,
        otherwise its ``sizeHint()`` is used.
        """
        widget.setParent(self)
        item = OverlayItem(
            key=key,
            widget=widget,
            slot=slot,
            distance=distance,
            geometry=QRect(geometry) if geometry is not None else None,
        )
        self._items.append(item)
        widget.show()
        if self.isVisible():
            self.reposition()
        return widget

    def remove_widget(self, widget: QWidget) -> None:
        self._items = [item for item in self._items if item.widget is not widget]
        widget.hide()
        widget.setParent(None)

    def clear_widgets(self, *, delete: bool = False) -> None:
        items = list(self._items)
        self._items.clear()
        for item in items:
            item.widget.hide()
            if delete:
                item.widget.deleteLater()
            else:
                item.widget.setParent(None)

    def widget_for_key(self, key: str) -> QWidget | None:
        for item in self._items:
            if item.key == key:
                return item.widget
        return None

    def items(self) -> tuple[OverlayItem, ...]:
        return tuple(self._items)

    def show_overlay(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        self._navigation_opener = QApplication.focusWidget()
        self.setGeometry(parent.rect())
        self.show()
        self.raise_()
        self.reposition()

    def request_dismiss(self, trigger: DismissTrigger | None = None) -> None:
        del trigger
        self.dismiss()

    def dismiss(self, *, emit_signal: bool = True) -> None:
        if self._dismissing:
            return
        self._dismissing = True
        try:
            if emit_signal:
                self.dismissed.emit()
            if self.isVisible():
                self.hide()
        finally:
            self._dismissing = False

    def _navigation_layer_kind(self) -> str:
        if DismissTrigger.ESCAPE not in self.policy.dismiss_on:
            return "modal"
        return "popup"

    def _navigation_layer_regions(self):
        from sli_ui_toolkit.ui.managers.nav_rows import accepts_navigation_focus
        from sli_ui_toolkit.ui.managers.navigation_model import (
            NavigationControl,
            NavigationRegion,
        )

        def _rows():
            rows = []
            for item in list(self._items):
                widget = item.widget
                try:
                    if (
                        widget is not None
                        and accepts_navigation_focus(widget)
                        and widget.isVisible()
                        and widget.isEnabled()
                    ):
                        rows.append([NavigationControl(widget)])
                except RuntimeError:
                    continue
            return rows

        return (NavigationRegion(layout="rows", id="overlay-rows", rows=_rows),)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reposition()

    def handle_host_geometry_event(self, watched, event_type) -> None:
        parent = self.parentWidget()
        if (
            parent is not None
            and watched is parent
            and event_type == QEvent.Type.Resize
        ):
            self.setGeometry(parent.rect())
            self.reposition()

    def reposition(self) -> None:
        center = self._anchor_center()
        for item in self._items:
            if item.geometry is not None:
                item.widget.setGeometry(item.geometry)
                continue
            slot = item.slot or OverlaySlot.CENTER
            distance = item.distance if item.distance is not None else self._default_distance
            size = self._item_size(item.widget)
            dx, dy = slot.value
            target_center = QPoint(center.x() + dx * distance, center.y() + dy * distance)
            rect = QRect(QPoint(0, 0), size)
            rect.moveCenter(target_center)
            item.widget.setGeometry(self._clamp_rect(rect))

    def _item_size(self, widget: QWidget) -> QSize:
        size = widget.size()
        if size.width() <= 0 or size.height() <= 0:
            size = widget.sizeHint()
        if size.width() <= 0 or size.height() <= 0:
            size = QSize(1, 1)
        return size

    def _anchor_center(self) -> QPoint:
        if self._anchor is not None and self._anchor.isVisible():
            top_left = self.mapFromGlobal(self._anchor.mapToGlobal(QPoint(0, 0)))
            return QPoint(
                top_left.x() + self._anchor.width() // 2,
                top_left.y() + self._anchor.height() // 2,
            )
        return QPoint(self.width() // 2, self.height() // 2)

    def _clamp_rect(self, rect: QRect) -> QRect:
        return self.surface_host.clamp_rect(
            rect,
            margin=0,
            allow_resize=True,
            bounds=self.rect(),
        )

    def mousePressEvent(self, event):
        if DismissTrigger.BACKGROUND_PRESS in self.policy.dismiss_on:
            self.dismiss()
            event.accept()
            return
        super().mousePressEvent(event)
