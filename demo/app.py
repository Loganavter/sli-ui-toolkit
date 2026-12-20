"""SLI UI Toolkit demo — gallery-style main window."""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sli_ui_toolkit.icons import configure_icon_resolver
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.widgets import Button, IconListItem, IconListWidget, Text

from demo.icon_resolver import DEMO_NAMED_ICONS, NAV_ICONS, demo_icon_resolver
from demo.pages import build_pages


class _Header(QWidget):
    """Compact top strip painted with the toolkit's surface tokens."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._manager = ThemeManager.get_instance()
        self._manager.theme_changed.connect(self._on_theme_changed)
        self._read_colors()

    def _read_colors(self) -> None:
        surface = self._manager.try_get_color("surface.background")
        border = self._manager.try_get_color("dialog.border")
        self._surface = (
            QColor(surface)
            if surface is not None
            else QColor(self.palette().window().color())
        )
        self._border = QColor(border) if border is not None else self._surface.darker(110)

    def _on_theme_changed(self, *_args) -> None:
        self._read_colors()
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._surface)
        painter.setPen(self._border)
        painter.drawLine(0, self.height() - 1, self.width() - 1, self.height() - 1)
        painter.end()


class MainWindow(QWidget):
    """Sidebar navigation + stacked page view."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("SLI UI Toolkit — Gallery")
        self.resize(1100, 760)

        # Resolve icon names through the demo resolver even when MainWindow is
        # constructed directly (tests), so nav glyphs follow theme changes.
        configure_icon_resolver(demo_icon_resolver, named_icons=DEMO_NAMED_ICONS)

        self._theme_manager = ThemeManager.get_instance()
        self._current_theme = self._theme_manager.get_current_theme()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self._nav = IconListWidget()
        self._nav.setFixedWidth(220)
        self._nav.setIconSize(QSize(20, 20))
        self._nav.enable_minimal_scrollbar()

        self._stack = QStackedWidget()

        pages = build_pages()
        nav_items: list[IconListItem] = []
        for title, page in pages:
            self._stack.addWidget(page)
            nav_items.append(IconListItem(title, icon=NAV_ICONS.get(title)))
        self._nav.set_items(nav_items)
        self._nav.currentRowChanged.connect(self._stack.setCurrentIndex)
        if self._nav.count() > 0:
            self._nav.setCurrentRow(0)

        body.addWidget(self._nav)
        body.addWidget(self._stack, 1)

        body_wrap = QWidget()
        body_wrap.setLayout(body)
        root.addWidget(body_wrap, 1)

        self._theme_manager.theme_changed.connect(self._on_theme_changed)

    def _build_header(self) -> QWidget:
        header = _Header()
        layout = QHBoxLayout(header)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(8)

        layout.addWidget(Text("Gallery", pixel_size=14, bold=True, mode="plain"))
        layout.addStretch()

        self._theme_button = Button(text=self._theme_label(), variant="surface")
        self._theme_button.clicked.connect(self._toggle_theme)
        layout.addWidget(self._theme_button)
        return header

    def _theme_label(self) -> str:
        return "Switch to Dark" if self._current_theme == "light" else "Switch to Light"

    def _toggle_theme(self) -> None:
        self._current_theme = "dark" if self._current_theme == "light" else "light"
        self._theme_manager.set_theme(self._current_theme, QApplication.instance())

    def _on_theme_changed(self) -> None:
        self._theme_button.setText(self._theme_label())
        self.update()
