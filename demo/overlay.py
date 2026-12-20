"""In-window overlay layer for the gallery demo.

The toolkit keeps in-window flyouts and ``ContextMenu`` popups inside the host
window by attaching them to a host-provided overlay layer resolved through
``configure_toolkit(overlay_resolver=...)`` (see
``docs/user/CONFIGURATION.md`` and ``docs/user/FLYOUT_SYSTEM.md``). The demo
window owns one layer, exposed as ``window.overlay_layer`` so the resolver in
``demo/main.py`` finds it. Without it, a dropdown created with the anchor
widget as its QWidget parent stays inside that parent and is clipped to the
anchor's bounds.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QPoint, QRect
from PySide6.QtWidgets import QWidget


class DemoOverlayLayer(QObject):
    """Minimal host overlay layer implementing the toolkit's duck-typed contract."""

    def __init__(self, host: QWidget) -> None:
        super().__init__(host)
        self._host = host

    @property
    def host(self) -> QWidget:
        return self._host

    def attach(self, widget: QWidget) -> None:
        if widget is None or widget.parentWidget() is self._host:
            return
        was_visible = widget.isVisible()
        geometry = widget.geometry()
        widget.setParent(self._host)
        if geometry.isValid():
            widget.setGeometry(geometry)
        if was_visible:
            widget.show()
            widget.raise_()
        else:
            widget.hide()

    def anchor_rect(self, anchor: QWidget) -> QRect:
        # Global-difference mapping handles anchors inside child windows whose
        # QObject parent is the host window (mapTo would use the wrong origin).
        top_left = anchor.mapToGlobal(QPoint(0, 0)) - self._host.mapToGlobal(QPoint(0, 0))
        return QRect(top_left, anchor.size())

    def available_rect(self) -> QRect:
        return self._host.rect()

    def clamp_rect(self, rect: QRect, margin: int = 8) -> QRect:
        bounds = self._host.rect().adjusted(margin, margin, -margin, -margin)
        if bounds.width() <= 0 or bounds.height() <= 0:
            return rect
        width = min(rect.width(), bounds.width())
        height = min(rect.height(), bounds.height())
        x = max(bounds.left(), min(rect.x(), bounds.right() - width + 1))
        y = max(bounds.top(), min(rect.y(), bounds.bottom() - height + 1))
        return QRect(x, y, width, height)

    def contains_global(self, widget: QWidget, global_pos: QPoint) -> bool:
        if widget is None or not widget.isVisible():
            return False
        local = widget.mapFromGlobal(global_pos)
        return widget.rect().contains(local)
