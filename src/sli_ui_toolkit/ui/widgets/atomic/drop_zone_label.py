from sli_ui_toolkit.ui.inspector.spec import InspectSpec, SpecField  # noqa: E402
import os
from typing import TYPE_CHECKING, ClassVar

from PySide6.QtCore import QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_metrics import (
    AXIS_FONT,
    AXIS_SCALE,
    connect_ui_metrics,
)
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.atomic.focus_ring import paint_focus_ring
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import scaled_radius
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    resolve_optional_token,
    resolve_token,
)
from sli_ui_toolkit.ui.widgets.atomic.text_labels import Label

#: Design-px floor for a drop area — scaled at USE time (and re-derived on the
#: appearance bus) so it follows a live UiScale change.
_DROP_ZONE_MIN_HEIGHT = 80

if TYPE_CHECKING:
    from sli_ui_toolkit.ui.widget_descriptor import WidgetDescriptor

def _file_path_from_url(url: QUrl) -> str:
    path = url.toLocalFile()
    if path:
        return path
    value = url.toString().strip()
    if value.startswith("file:///"):
        path = value[8:].lstrip("/").replace("|", ":", 1).replace("/", os.sep)
        return os.path.normpath(path) if path else ""
    if value.startswith("file://"):
        path = value[7:].replace("|", ":", 1).replace("/", os.sep)
        return os.path.normpath(path) if path else ""
    return ""

def _paths_from_urls_and_uri_list(mime, urls: list) -> list[str]:
    paths = [_file_path_from_url(url) for url in urls]
    if any(paths):
        return paths
    if not mime.hasFormat("text/uri-list"):
        return []
    raw = mime.data("text/uri-list").data().decode("utf-8", errors="replace")
    for line in raw.splitlines():
        part = line.strip()
        if not part or not part.startswith("file:"):
            continue
        path = _file_path_from_url(QUrl(part))
        if path and path not in paths:
            paths.append(path)
    return paths

class DropZoneLabel(Label):
    inspect_spec: ClassVar[InspectSpec]
    widget_descriptor: ClassVar["WidgetDescriptor"]

    file_dropped = Signal(str)
    drop_zone_drag_active = Signal(bool)
    drop_zone_hover_state_changed = Signal(bool)
    #: Enter/Space on the focused zone — a host opens its file dialog here
    #: without a pointer. The drag/drop path is untouched.
    activated = Signal()

    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(text, parent, variant="adaptive")
        self.setAcceptDrops(True)
        self.setMouseTracking(False)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumHeight(scaled_px(_DROP_ZONE_MIN_HEIGHT))
        # A drop target must be reachable without a mouse: StrongFocus makes
        # it a tab stop; the ring is keyboard-only (see focusInEvent).
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._keyboard_focus = False
        self.setAccessibleName("File drop zone")
        self.setAccessibleDescription(
            "Drop files here, or press Enter or Space to choose files."
        )
        self._drag_active = False
        self._hovered = False
        self._theme_manager = ThemeManager.get_instance()
        try:
            self._theme_manager.theme_changed.connect(self.update)
        except Exception:
            pass
        # A live scale/font change re-derives the floor (the Label base
        # re-applies its own font but not this derived minimum).
        connect_ui_metrics(
            self,
            self._on_ui_metrics_changed,
            axes=frozenset({AXIS_FONT, AXIS_SCALE}),
        )

    def _on_ui_metrics_changed(self, *_args: object) -> None:
        self.setMinimumHeight(scaled_px(_DROP_ZONE_MIN_HEIGHT))
        self.updateGeometry()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        accent = resolve_token(self, "accent")
        border_normal = resolve_optional_token(self, "dialog.border")
        if border_normal is None or not border_normal.isValid():
            border_normal = resolve_token(self, "separator.color")

        if self._drag_active:
            border_color = QColor(accent)
            fill = QColor(accent)
            fill.setAlpha(40)
        else:
            border_color = QColor(border_normal)
            fill = QColor(0, 0, 0, 0)

        radius = scaled_radius(10.0)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        painter.setBrush(fill)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(rect, radius, radius)

        pen = QPen(border_color, 2.0)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, radius, radius)
        painter.end()

        super().paintEvent(event)
        if self._keyboard_focus and self.hasFocus():
            ring_painter = QPainter(self)
            paint_focus_ring(self, ring_painter, self._theme_manager, corner_radius=radius)
            ring_painter.end()

    def focusInEvent(self, event):  # noqa: N802
        # Same modality contract as Button/Switch: input device is the source
        # of truth, the focus reason is only a hint. A mouse focus must not
        # paint a ring.
        try:
            from sli_ui_toolkit.ui.managers.navigation_manager import (
                resolve_keyboard_focus,
            )

            self._keyboard_focus = resolve_keyboard_focus(event.reason())
        except Exception:
            self._keyboard_focus = False
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):  # noqa: N802
        self._keyboard_focus = False
        super().focusOutEvent(event)
        self.update()

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            if not event.isAutoRepeat():
                self.activated.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def _accept_drag(self, event):
        if event.source() is not None:
            return False
        mime = event.mimeData()
        return mime.hasUrls() or mime.hasFormat("text/uri-list")

    def dragEnterEvent(self, event):
        if not self._accept_drag(event):
            event.ignore()
            return
        event.acceptProposedAction()
        event.accept()
        self._drag_active = True
        self.update()
        self.drop_zone_drag_active.emit(True)

    def dragMoveEvent(self, event):
        if not self._accept_drag(event):
            event.ignore()
            return
        event.acceptProposedAction()
        event.accept()

    def dragLeaveEvent(self, event):
        self._drag_active = False
        self.update()
        self.drop_zone_drag_active.emit(False)
        event.accept()

    def dropEvent(self, event):
        self._drag_active = False
        self.update()
        self.drop_zone_drag_active.emit(False)
        if not self._accept_drag(event):
            event.ignore()
            return

        mime = event.mimeData()
        urls = list(mime.urls()) if mime.hasUrls() else []
        if not urls and mime.hasFormat("text/uri-list"):
            raw = mime.data("text/uri-list").data().decode("utf-8", errors="replace")
            for line in raw.splitlines():
                part = line.strip()
                if part.startswith("file:"):
                    urls.append(QUrl(part))

        paths = _paths_from_urls_and_uri_list(mime, urls)
        if paths and paths[0]:
            local_path = paths[0]
            QTimer.singleShot(0, lambda path=local_path: self.file_dropped.emit(path))
        event.acceptProposedAction()
        event.accept()

    def _set_hovered(self, hovered: bool) -> None:
        hovered = bool(hovered)
        if hovered == self._hovered:
            return
        self._hovered = hovered
        self.drop_zone_hover_state_changed.emit(hovered)

    def enterEvent(self, event):
        self._set_hovered(True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._set_hovered(False)
        super().leaveEvent(event)

DropZoneLabel.inspect_spec = InspectSpec(
    family="DropZoneLabel",
    state=(
        SpecField("text", "get_original_text"),
        SpecField("drag_active", "_drag_active", private=True),
        SpecField("hovered", "_hovered", private=True),
    ),
    token_family=("accent", "dialog.border"),
    docs='docs/user/LABELS_API.md',
)

from sli_ui_toolkit.ui.widget_descriptor import InspectSection, WidgetDescriptor
DropZoneLabel.widget_descriptor = WidgetDescriptor(
    family=DropZoneLabel.inspect_spec.family,
    inspect=InspectSection(
        config=getattr(DropZoneLabel.inspect_spec, 'config', ()),
        state=DropZoneLabel.inspect_spec.state,
        token_family=getattr(DropZoneLabel.inspect_spec, 'token_family', ()),
        regions=getattr(DropZoneLabel.inspect_spec, 'regions', False),
        layers=getattr(DropZoneLabel.inspect_spec, 'layers', False),
        docs=getattr(DropZoneLabel.inspect_spec, 'docs', ''),
    ),
)