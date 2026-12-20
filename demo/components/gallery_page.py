"""GalleryPage — scrollable container that hosts ExampleCard widgets per page.

Uses OverlayScrollArea from the toolkit instead of raw QScrollArea. Page and
section headings use declarative translation keys so an on-the-fly language
switch retransmits them through ``install_translator`` on the main window.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QFrame, QVBoxLayout, QWidget

from sli_ui_toolkit.widgets import OverlayScrollArea, Text

from demo.components.example_card import ExampleCard
from demo.typography import PAGE_SUBTITLE, PAGE_TITLE, SECTION


class _PageContent(QWidget):
    """Content widget that never forces the page wider than its viewport."""

    def minimumSizeHint(self) -> QSize:
        hint = super().minimumSizeHint()
        return QSize(0, hint.height())


class GalleryPage(OverlayScrollArea):
    def __init__(
        self,
        title: str,
        subtitle: str | None = None,
        source_file: str | None = None,
        parent: QWidget | None = None,
        *,
        title_key: str | None = None,
        subtitle_key: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._source_file = source_file
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        container = _PageContent()
        self.setWidget(container)
        self._layout = QVBoxLayout(container)
        self._layout.setContentsMargins(28, 24, 28, 24)
        self._layout.setSpacing(20)

        header = Text(
            text=title,
            text_key=title_key,
            pixel_size=PAGE_TITLE,
            bold=True,
            mode="plain",
            word_wrap=True,
        )
        self._layout.addWidget(header)

        if subtitle:
            sub = Text(
                text=subtitle,
                text_key=subtitle_key,
                pixel_size=PAGE_SUBTITLE,
                mode="plain",
                word_wrap=True,
            )
            self._layout.addWidget(sub)

        self._layout.addSpacing(6)

    def add_section(self, title: str, *, title_key: str | None = None) -> None:
        section = Text(
            text=title,
            text_key=title_key,
            pixel_size=SECTION,
            bold=True,
            mode="plain",
            word_wrap=True,
        )
        self._layout.addSpacing(6)
        self._layout.addWidget(section)

    def add_card(
        self,
        title: str,
        widget: QWidget,
        description: str | None = None,
        source_file: str | None = None,
        *,
        title_key: str | None = None,
        description_key: str | None = None,
    ) -> ExampleCard:
        card = ExampleCard(
            title=title,
            widget=widget,
            source_file=source_file or self._source_file,
            description=description,
            title_key=title_key,
            description_key=description_key,
        )
        self._layout.addWidget(card)
        return card

    def add_stretch(self) -> None:
        self._layout.addStretch(1)
