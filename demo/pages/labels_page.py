"""Labels & Text page — plain/rich/code Text, RichTextView and ImageLabel."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QVBoxLayout, QWidget

from sli_ui_toolkit.widgets import (
    DropZoneLabel,
    ImageLabel,
    RichTextView,
    Text,
    TextScrollArea,
)

from demo.components import GalleryPage

_MARKDOWN = (
    "# Heading\n\n"
    "A **bold** line with an [example link](https://example.com).\n\n"
    "- first item\n"
    "- second item\n"
)
_CODE = (
    'def greet(name):\n'
    '    return f"Hello, {name}!"\n\n'
    'print(greet("toolkit"))\n'
)


def _stack(*widgets: QWidget) -> QWidget:
    holder = QWidget()
    layout = QVBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    for widget in widgets:
        layout.addWidget(widget)
    return holder


def _swatch() -> QPixmap:
    """Generate a pixmap in-process so the demo ships no image assets."""
    pixmap = QPixmap(160, 100)
    pixmap.fill(QColor("#e8eef7"))
    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#4CAF50"))
        painter.drawEllipse(16, 12, 48, 48)
        painter.setPen(QColor("#1f1f1f"))
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "QPixmap")
    finally:
        painter.end()
    return pixmap


class LabelsPage(GalleryPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Labels & Text",
            subtitle="Text in plain/rich/code modes, RichTextView, ImageLabel and drop zone.",
            source_file=__file__,
            parent=parent,
        )

        self.add_card(
            "Text sizes",
            _stack(
                Text("Title — 18 bold", mode="plain", pixel_size=18, bold=True),
                Text("Header — 14 bold", mode="plain", pixel_size=14, bold=True),
                Text("Body — 12", mode="plain", pixel_size=12),
                Text("Caption — 11", mode="plain", pixel_size=11),
                Text("Mono — 10", mode="plain", pixel_size=10),
            ),
        )

        self.add_card(
            "Selectable",
            Text(
                "This text can be selected with the mouse.",
                mode="plain", pixel_size=12, selectable=True,
            ),
        )

        rich = Text(_MARKDOWN, mode="rich")
        rich.setFixedHeight(150)
        self.add_card("Text(mode='rich')", rich, "Markdown rendered by the painted engine.")

        code = TextScrollArea(_CODE, mode="code", editable=True)
        code.setFixedHeight(170)
        self.add_card(
            "TextScrollArea + Text(mode='code')",
            code,
            "Editable code in a scroll host; text and caret are painted by the toolkit.",
        )

        view = RichTextView()
        view.setMarkdown(_MARKDOWN)
        view.setFixedHeight(150)
        self.add_card("RichTextView", view, "Read-only rich document with selection and copying.")

        image = ImageLabel(pixmap=_swatch())
        self.add_card("ImageLabel", image, "Pixmap is generated in-process; no external assets.")

        dz = DropZoneLabel("Drop files here")
        dz.setMinimumSize(280, 80)
        self.add_card("DropZoneLabel", dz, "Drop target for files or content.")

        self.add_stretch()
