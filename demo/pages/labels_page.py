"""Labels & Text page."""

from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout, QWidget

from sli_ui_toolkit.widgets import DropZoneLabel, Text

from demo.components import GalleryPage


def _stack(*widgets) -> QWidget:
    holder = QWidget()
    layout = QVBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    for w in widgets:
        layout.addWidget(w)
    return holder


class LabelsPage(GalleryPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Labels & Text",
            subtitle="Text-варианты, обрезание, drop-zone.",
            source_file=__file__,
            parent=parent,
        )

        self.add_card(
            "Text sizes",
            _stack(
                Text("Title — 18 bold", pixel_size=18, bold=True, mode="plain"),
                Text("Header — 14 bold", pixel_size=14, bold=True, mode="plain"),
                Text("Body — 12", pixel_size=12, mode="plain"),
                Text("Caption — 11", pixel_size=11, mode="plain"),
                Text("Mono — 10", pixel_size=10, mode="plain"),
            ),
        )

        self.add_card(
            "Selectable",
            Text("Этот текст можно выделить мышью.", pixel_size=12, selectable=True, mode="plain"),
        )

        dz = DropZoneLabel("Drop files here")
        dz.setMinimumSize(280, 80)
        self.add_card("DropZoneLabel", dz, "Цель для drag&drop файлов/контента.")

        self.add_stretch()
