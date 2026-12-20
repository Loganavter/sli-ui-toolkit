"""Home page — gallery landing page with a responsive section grid."""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QGridLayout, QSizePolicy, QWidget

from sli_ui_toolkit import __version__
from sli_ui_toolkit.widgets import CustomGroupWidget, Text

from demo.components import GalleryPage

_SECTIONS = [
    ("Buttons", "Variants, modes, badges, menus and a live playground."),
    ("Basic Inputs", "Line edits, spinboxes, sliders, checkboxes, switches and radios."),
    ("ComboBoxes", "Standard and scrollable combo boxes."),
    ("Labels & Text", "Plain/rich/code text, RichTextView, ImageLabel and drop zone."),
    ("Lists & Items", "IconListWidget, TextListWidget and EditableListItem."),
    ("Composites", "CustomGroupBuilder, MenuStrip and reusable shells."),
    ("Tabs & Layout", "TopTabHost, AdaptiveTabStrip, ControlRow, Splitter, SurfacePanel."),
    ("Flyouts", "Icon action, indexed, options and text-settings flyouts."),
    ("Dialogs", "MessageDialog, TextInputDialog, markdown help and sidebar shells."),
    ("Feedback", "ProgressBar, LoadingSpinner, toasts and overlay scrollbars."),
    ("Charts", "SunburstChartWidget and TimelineWidget."),
    ("Console", "LogConsoleWidget and ProcessConsoleWidget."),
    ("Misc", "CalendarWidget, PreviewPanel and standalone controls."),
]


class _SectionTile(CustomGroupWidget):
    """Grid tile that shrinks with its column instead of forcing an extra one."""

    def minimumSizeHint(self) -> QSize:
        hint = super().minimumSizeHint()
        return QSize(0, hint.height())


class HomePage(GalleryPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title=f"SLI UI Toolkit v{__version__}",
            subtitle=(
                "A gallery of reusable PySide6 widgets. "
                "Choose a section in the sidebar to explore it."
            ),
            source_file=__file__,
            parent=parent,
        )

        grid_holder = QWidget()
        grid = QGridLayout(grid_holder)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        for column in range(3):
            grid.setColumnStretch(column, 1)

        for idx, (title, desc) in enumerate(_SECTIONS):
            tile = _SectionTile(title_text=title)
            tile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            body = Text(desc, pixel_size=11, mode="plain")
            body.setWordWrap(True)
            body.setMinimumWidth(0)
            body.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            tile.add_widget(body)
            grid.addWidget(tile, idx // 3, idx % 3)

        self.add_card("Sections", grid_holder, source_file=__file__)
        self.add_stretch()
