"""Composites page — reusable composite widgets and menu/layout shells."""

from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout, QWidget

from sli_ui_toolkit.widgets import (
    CheckBox,
    CustomGroupBuilder,
    CustomGroupWidget,
    MenuStrip,
    Text,
    entries_from_callbacks,
)

from sli_ui_toolkit.i18n import get_current_language, tr, translatable_callback

from demo.components import GalleryPage
from demo.typography import BODY, CAPTION, DESCRIPTION


class CompositesPage(GalleryPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Composites",
            subtitle="Composite widgets: group builder, MenuStrip/ContextMenu and shells.",
            title_key="page.composites.title",
            subtitle_key="page.composites.subtitle",
            source_file=__file__,
            parent=parent,
        )

        try:
            builder = CustomGroupBuilder()
            lang = get_current_language()
            builder.add(CheckBox(tr("composites.option_a", lang)))
            builder.add(CheckBox(tr("composites.option_b", lang)))
            builder.add(CheckBox(tr("composites.option_c", lang)))
            group = builder.build(title=tr("composites.group.label", lang))
            self.add_card("CustomGroupWidget (via builder)", group, title_key="composites.group.title")
        except Exception:
            simple_group = CustomGroupWidget()
            self.add_card("CustomGroupWidget", simple_group)

        menu_holder = QWidget()
        ml = QVBoxLayout(menu_holder)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(6)
        strip = MenuStrip()
        strip.add_menu(
            tr("composites.menu.file", get_current_language()),
            entries_from_callbacks([
                (tr("composites.menu.new", get_current_language()), "new"),
                (tr("composites.menu.open", get_current_language()), "open"),
            ]),
        )
        strip.add_menu(
            tr("composites.menu.edit", get_current_language()),
            entries_from_callbacks([
                (tr("composites.menu.undo", get_current_language()), "undo"),
                (tr("composites.menu.redo", get_current_language()), "redo"),
            ]),
        )
        menu_status = Text(text="No action yet", mode="plain", pixel_size=CAPTION)

        def _menu_status(lang: str) -> None:
            menu_status.setText(f"{tr('composites.action', lang)} {(getattr(self, '_last_action', None) or ())}")

        def _on_action(*args) -> None:
            self._last_action = args
            _menu_status(get_current_language())

        strip.actionTriggered.connect(_on_action)
        translatable_callback(menu_status, _menu_status)
        ml.addWidget(strip)
        ml.addWidget(menu_status)
        self.add_card(
            "MenuStrip / ContextMenu",
            menu_holder,
            "MenuStrip opens a ContextMenu through the shared entries API.",
            title_key="composites.menu.title", description_key="composites.menu.desc",
        )

        self.add_card(
            "CustomTitleBar / WindowChrome",
            Text(
                text="A frameless window shell is built by the host; the toolkit supplies the title bar and chrome config.",
                text_key="composites.chrome.body", mode="plain", pixel_size=DESCRIPTION, word_wrap=True,
            ),
            "Public classes: sli_ui_toolkit.CustomTitleBar / WindowChrome.",
            description_key="composites.chrome.desc",
        )

        self.add_stretch()
