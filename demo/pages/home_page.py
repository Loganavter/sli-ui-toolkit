"""Home page — gallery landing page with a responsive section grid."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QGridLayout, QSizePolicy, QWidget

from sli_ui_toolkit import __version__
from sli_ui_toolkit.i18n import tr
from sli_ui_toolkit.widgets import CustomGroupWidget, Text

from demo.components import GalleryPage
from demo.typography import DESCRIPTION

# (tile heading key, tile description key, sidebar registry title)
_SECTIONS = [
    ("nav.buttons", "home.tile.buttons", "Buttons"),
    ("nav.inputs", "home.tile.inputs", "Basic Inputs"),
    ("nav.comboboxes", "home.tile.comboboxes", "ComboBoxes"),
    ("nav.labels", "home.tile.labels", "Labels & Text"),
    ("nav.lists", "home.tile.lists", "Lists & Items"),
    ("nav.composites", "home.tile.composites", "Composites"),
    ("nav.tabs", "home.tile.tabs", "Tabs & Layout"),
    ("nav.flyouts", "home.tile.flyouts", "Flyouts"),
    ("nav.dialogs", "home.tile.dialogs", "Dialogs"),
    ("nav.feedback", "home.tile.feedback", "Feedback"),
    ("nav.charts", "home.tile.charts", "Charts"),
    ("nav.console", "home.tile.console", "Console"),
    ("nav.misc", "home.tile.misc", "Misc"),
]


class _SectionTile(CustomGroupWidget):
    """Grid tile that shrinks with its column instead of forcing an extra one."""

    def __init__(self, title: str, title_key: str, parent: QWidget | None = None) -> None:
        super().__init__(title_text=title, parent=parent)
        self._title_key = title_key

    def set_translator(self, tr_func, *, defer_when_hidden: bool = False) -> None:
        self._sli_translator = tr_func
        self._sli_defer_when_hidden = defer_when_hidden

    def retranslate(self, lang: str) -> None:
        from sli_ui_toolkit.i18n import get_current_language, translator_for

        self.set_title(translator_for(self)(self._title_key, lang or get_current_language()))

    def minimumSizeHint(self) -> QSize:
        hint = super().minimumSizeHint()
        return QSize(0, hint.height())


class HomePage(GalleryPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="SLI UI Toolkit",
            subtitle=(
                "A gallery of reusable PySide6 widgets. "
                "Choose a section in the sidebar to explore it."
            ),
            source_file=__file__,
            parent=parent,
            title_key="page.home.title",
            subtitle_key="page.home.subtitle",
        )

        grid_holder = QWidget()
        grid = QGridLayout(grid_holder)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        grid.setContentsMargins(0, 0, 0, 0)
        for column in range(3):
            grid.setColumnStretch(column, 1)

        from sli_ui_toolkit.i18n import get_current_language

        lang = get_current_language()
        for idx, (title_key, desc_key, _registry_title) in enumerate(_SECTIONS):
            tile = _SectionTile(tr(title_key, lang), title_key=title_key)
            tile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            body = Text(
                text=tr(desc_key, lang),
                text_key=desc_key,
                pixel_size=DESCRIPTION,
                mode="plain",
                word_wrap=True,
            )
            body.setMinimumWidth(0)
            body.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            tile.add_widget(body)
            grid.addWidget(tile, idx // 3, idx % 3, Qt.AlignmentFlag.AlignTop)

        self.add_card(
            "Sections",
            grid_holder,
            source_file=__file__,
            title_key="page.home.sections",
        )
        self.add_card(
            "Version",
            Text(
                text=f"SLI UI Toolkit v{__version__}",
                pixel_size=DESCRIPTION,
                mode="plain",
            ),
            source_file=__file__,
            title_key="home.version",
        )
        self.add_stretch()
