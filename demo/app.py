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

from sli_ui_toolkit.i18n import (
    install_translator,
    tr,
    translatable_callback,
    translatable_tooltip,
)
from sli_ui_toolkit.icons import configure_icon_resolver
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.widgets import Button, IconListItem, IconListWidget, Text

from demo.i18n import configure_demo_i18n, set_language
from demo.icon_resolver import DEMO_NAMED_ICONS, NAV_ICONS, demo_icon_resolver
from demo.overlay import DemoOverlayLayer
from demo.pages import build_pages

# Sidebar labels are keys, not literals: NAV_ICONS is keyed by the English
# registry title so the glyph lookup keeps working after a language switch.
NAV_KEYS = {
    "Home": "nav.home",
    "Buttons": "nav.buttons",
    "Basic Inputs": "nav.inputs",
    "ComboBoxes": "nav.comboboxes",
    "Labels & Text": "nav.labels",
    "Lists & Items": "nav.lists",
    "Composites": "nav.composites",
    "Tabs & Layout": "nav.tabs",
    "Flyouts": "nav.flyouts",
    "Dialogs": "nav.dialogs",
    "Feedback": "nav.feedback",
    "Charts": "nav.charts",
    "Console": "nav.console",
    "Misc": "nav.misc",
}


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
        configure_demo_i18n()
        self.setWindowTitle(tr("app.window.title"))
        self.resize(1100, 760)

        # Host overlay layer for in-window flyouts / ContextMenus; demo/main.py
        # resolves it through configure_toolkit(overlay_resolver=...).
        self.overlay_layer = DemoOverlayLayer(self)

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
        self._nav_keys: list[str] = []
        nav_items: list[IconListItem] = []
        for registry_title, page in pages:
            self._stack.addWidget(page)
            key = NAV_KEYS[registry_title]
            self._nav_keys.append(key)
            nav_items.append(IconListItem(tr(key), icon=NAV_ICONS.get(registry_title)))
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

        # Subtree translator: every existing (and future) Text/Button with a
        # text_key retranslates in place when the global language changes.
        install_translator(self, lambda key, lang: tr(key, language=lang))
        # Non-declarative chrome (nav rows, theme/language buttons) is driven
        # by callbacks tied to this window's lifetime.
        translatable_callback(self, self._apply_language)
        self._apply_language("")

    def _build_header(self) -> QWidget:
        header = _Header()
        layout = QHBoxLayout(header)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(8)

        layout.addWidget(Text(text="", text_key="app.brand", pixel_size=14, bold=True, mode="plain", color_token="dialog.text"))
        layout.addStretch()

        self._theme_button = Button(text="", variant="surface")
        self._theme_button.clicked.connect(self._toggle_theme)

        self._lang_caption = Text(text="", text_key="app.language.caption", pixel_size=11, mode="plain", color_token="dialog.text")
        self._lang_en = Button(text="EN", variant="surface")
        self._lang_ru = Button(text="RU", variant="surface")
        self._lang_en.clicked.connect(lambda: set_language("en"))
        self._lang_ru.clicked.connect(lambda: set_language("ru"))
        translatable_tooltip(self._lang_en, "app.language.en.tooltip")
        translatable_tooltip(self._lang_ru, "app.language.ru.tooltip")

        layout.addWidget(self._theme_button)
        layout.addSpacing(6)
        layout.addWidget(self._lang_caption)
        layout.addWidget(self._lang_en)
        layout.addWidget(self._lang_ru)
        return header

    def _theme_label_key(self) -> str:
        current = self._theme_manager.get_current_theme()
        return "app.theme.to_dark" if current == "light" else "app.theme.to_light"

    def _apply_language(self, lang: str) -> None:
        """Retranslate chrome that is not covered by declarative keys."""
        from sli_ui_toolkit.i18n import get_current_language

        current = lang or get_current_language()
        self._theme_button.setText(tr(self._theme_label_key(), current))
        for row, key in enumerate(self._nav_keys):
            item = self._nav.item(row)
            if item is not None:
                item.setText(tr(key, current))
        self._lang_en.setVariant("default" if current == "en" else "surface")
        self._lang_ru.setVariant("default" if current == "ru" else "surface")

    def _toggle_theme(self) -> None:
        self._current_theme = "dark" if self._current_theme == "light" else "light"
        self._theme_manager.set_theme(self._current_theme, QApplication.instance())
        self._apply_language("")

    def closeEvent(self, event) -> None:  # noqa: N802
        for index in range(self._stack.count()):
            page = self._stack.widget(index)
            shutdown = getattr(page, "shutdown", None)
            if callable(shutdown):
                shutdown()
        super().closeEvent(event)

    def _on_theme_changed(self, *_args) -> None:
        self._apply_language("")
        self.update()
