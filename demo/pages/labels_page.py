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

from sli_ui_toolkit.i18n import translatable_text

from demo.components import GalleryPage
from demo.typography import BODY, CAPTION, DESCRIPTION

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
            title_key="page.labels.title",
            subtitle_key="page.labels.subtitle",
            source_file=__file__,
            parent=parent,
        )

        self.add_card(
            "Text sizes",
            _stack(
                Text(text="Title — 18 bold", text_key="labels.title_sample", mode="plain", pixel_size=18, bold=True),
                Text(text="Header — 14 bold", text_key="labels.header_sample", mode="plain", pixel_size=BODY + 2, bold=True),
                Text(text="Body — 12", text_key="labels.body_sample", mode="plain", pixel_size=BODY),
                Text(text="Caption — 11", text_key="labels.caption_sample", mode="plain", pixel_size=CAPTION),
                Text(text="Mono — 10", text_key="labels.mono_sample", mode="plain", pixel_size=10),
            ),
            title_key="labels.sizes",
        )

        self.add_card(
            "Selectable",
            Text(
                "This text can be selected with the mouse.",
                text_key="labels.selectable.label", mode="plain", pixel_size=BODY, selectable=True,
            ),
            title_key="labels.selectable.title",
        )

        rich = Text(_MARKDOWN, mode="rich")
        rich.setFixedHeight(150)
        self.add_card("Text(mode='rich')", rich, "Markdown rendered by the painted engine.", title_key="labels.rich.title", description_key="labels.rich.desc")

        code = TextScrollArea(_CODE, mode="code", editable=True)
        code.setFixedHeight(170)
        self.add_card(
            "TextScrollArea + Text(mode='code')",
            code,
            "Editable code in a scroll host; text and caret are painted by the toolkit.",
            title_key="labels.code.title", description_key="labels.code.desc",
        )

        view = RichTextView()
        view.setMarkdown(_MARKDOWN)
        view.setFixedHeight(150)
        self.add_card("RichTextView", view, "Read-only rich document with selection and copying.", title_key="labels.view.title", description_key="labels.view.desc")

        image = ImageLabel(pixmap=_swatch())
        self.add_card("ImageLabel", image, "Pixmap is generated in-process; no external assets.", title_key="labels.image.title", description_key="labels.image.desc")

        dz = DropZoneLabel("Drop files here")
        translatable_text(dz, "labels.drop.label")
        dz.setMinimumSize(280, 80)
        self.add_card("DropZoneLabel", dz, "Drop target for files or content.", title_key="labels.drop.title", description_key="labels.drop.desc")

        self.add_stretch()
