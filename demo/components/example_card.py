"""ExampleCard — wraps a widget sample with title + 'View source' footer.

Built only on sli_ui_toolkit primitives: CustomGroupWidget (border + title),
Text (texts), no raw QFrame/QLabel.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QMouseEvent
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget

from sli_ui_toolkit.widgets import CustomGroupWidget, Text


class _SourceLink(Text):
    def __init__(self, source_path: str | None, parent: QWidget | None = None) -> None:
        super().__init__(
            "View source", mode="plain", pixel_size=11,
            color_token="accent", parent=parent,
        )
        self._source_path = source_path
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._source_path and event.button() == Qt.MouseButton.LeftButton:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._source_path))
        super().mousePressEvent(event)


class ExampleCard(CustomGroupWidget):
    """Bordered card: title via CustomGroupWidget, widget body, source-link footer."""

    def __init__(
        self,
        title: str,
        widget: QWidget,
        source_file: str | None = None,
        description: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(title_text=title, parent=parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        if description:
            desc = Text(description, pixel_size=11, mode="plain")
            desc.setWordWrap(True)
            self.add_widget(desc)

        widget_row_host = QWidget()
        widget_row = QHBoxLayout(widget_row_host)
        widget_row.setContentsMargins(0, 6, 0, 6)
        widget_row.setSpacing(8)
        widget_row.addWidget(widget)
        widget_row.addStretch()
        self.add_widget(widget_row_host)

        if source_file:
            resolved = str(Path(source_file).resolve())
            self.add_widget(_SourceLink(resolved, self))

    def minimumSizeHint(self) -> QSize:
        # CustomGroupWidget mirrors sizeHint() into minimumSizeHint(). For a
        # word-wrapped description sizeHint() is the full one-line width, so
        # every card wedged the page open at its longest sentence. Text wraps
        # at any width; only the height is a real constraint.
        hint = super().minimumSizeHint()
        return QSize(0, hint.height())
