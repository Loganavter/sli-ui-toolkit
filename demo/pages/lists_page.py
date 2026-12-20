"""Lists & Items page."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from sli_ui_toolkit.widgets import (
    EditableListItem,
    IconListItem,
    IconListWidget,
    Text,
    TextListWidget,
)

from sli_ui_toolkit.i18n import get_current_language, tr, translatable_callback

from demo.components import GalleryPage
from demo.typography import BODY, CAPTION, DESCRIPTION


class ListsPage(GalleryPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Lists & Items",
            subtitle="Lists and individual list items.",
            title_key="page.lists.title",
            subtitle_key="page.lists.subtitle",
            source_file=__file__,
            parent=parent,
        )

        list_host = QWidget()
        list_layout = QVBoxLayout(list_host)
        list_layout.setContentsMargins(0, 0, 0, 0)
        list_layout.setSpacing(8)
        lw = IconListWidget(icon_size=QSize(24, 24), row_height=40)
        lw.setIconSize(QSize(24, 24))
        lw.set_items([
            IconListItem(
                text=f"{tr('lists.asset_folder', get_current_language())} {i}",
                icon="folder_open", data=f"/project/assets/{i}",
            )
            for i in range(1, 16)
        ])
        lw.enable_minimal_scrollbar()
        lw.setFixedSize(320, 220)
        lw.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        list_status = Text(text="Selected path: -", pixel_size=CAPTION, mode="plain")

        def _list_status(lang: str) -> None:
            item = lw.item(lw.currentRow())
            prefix = tr("lists.selected", lang)
            path = item.data(Qt.ItemDataRole.UserRole) if item else tr("lists.none", lang)
            list_status.setText(f"{prefix} {path}")

        lw.currentItemChanged.connect(lambda *_: _list_status(get_current_language()))
        translatable_callback(list_status, _list_status)
        lw.setCurrentRow(0)
        list_layout.addWidget(lw)
        list_layout.addWidget(list_status)
        self.add_card(
            "IconListWidget",
            list_host,
            "A list of rows with icons, data payload and a minimal scrollbar.",
            title_key="lists.icon.title", description_key="lists.icon.desc",
        )

        text_list = TextListWidget(row_height=26)
        lang = get_current_language()
        text_list.setItems([
            tr("lists.first", lang), tr("lists.second", lang), tr("lists.third", lang)
        ])
        text_list.setFixedSize(260, 100)
        self.add_card(
            "TextListWidget",
            text_list,
            "Painted text rows with selection and a tooltip provider.",
            title_key="lists.text.title", description_key="lists.text.desc",
        )

        nav_host = QWidget()
        nav_layout = QHBoxLayout(nav_host)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(12)
        nav = IconListWidget()
        nav.setIconSize(QSize(20, 20))
        nav.setSelectedIconMode("replace")
        nav.set_items([
            IconListItem(tr("lists.home", get_current_language()), ("photo", "chart")),
            IconListItem(tr("lists.library", get_current_language()), ("folder_open", "download")),
            IconListItem(tr("lists.settings", get_current_language()), ("settings", "sync")),
            IconListItem(tr("lists.about", get_current_language()), ("help", "incognito")),
        ])
        nav.enable_minimal_scrollbar()
        nav.setFixedSize(220, 220)
        stack = QStackedWidget()
        stack.setMinimumSize(220, 160)
        for title in ("Home dashboard", "Library browser", "Settings form", "About page"):
            page = QWidget()
            page_layout = QVBoxLayout(page)
            page_layout.setContentsMargins(0, 0, 0, 0)
            page_layout.addWidget(Text(text=title, pixel_size=BODY, bold=True, mode="plain"))
            page_layout.addWidget(Text(
                text="The page follows currentRowChanged.",
                text_key="lists.follows", pixel_size=CAPTION, mode="plain",
            ))
            page_layout.addStretch()
            stack.addWidget(page)
        nav.currentRowChanged.connect(stack.setCurrentIndex)
        nav.setCurrentRow(0)
        nav_layout.addWidget(nav)
        nav_layout.addWidget(stack, 1)
        self.add_card("IconListWidget driving QStackedWidget", nav_host, "Navigation pattern: IconListWidget drives a QStackedWidget.", title_key="lists.stack.title", description_key="lists.stack.desc")

        item_host = QWidget()
        item_layout = QVBoxLayout(item_host)
        item_layout.setContentsMargins(0, 0, 0, 0)
        item_layout.setSpacing(4)
        edit_status = Text(text="Enabled items: 3", pixel_size=CAPTION, mode="plain")

        def update_edit_status() -> None:
            rows = item_host.findChildren(EditableListItem)
            enabled_count = sum(1 for row in rows if row.is_enabled_checked())
            edit_status.setText(f"{tr('lists.enabled', get_current_language())} {enabled_count}")

        def add_editable_row(text: str) -> None:
            item = EditableListItem(
                text=text,
                checkbox_tooltip=tr("lists.enable_item", get_current_language()),
                delete_tooltip=tr("lists.delete_item", get_current_language()),
            )
            item.delete_clicked.connect(lambda item=item: (item.setParent(None), item.deleteLater(), update_edit_status()))
            item.checkbox.toggled.connect(update_edit_status)
            item.input_field.textChanged.connect(
                lambda _text, item=item: edit_status.setText(
                    f"{tr('lists.edited', get_current_language())} {item.get_text()}"
                )
            )
            item_layout.addWidget(item)

        for key in ("lists.draft", "lists.checklist", "lists.recipe"):
            add_editable_row(tr(key, get_current_language()))
        item_layout.addWidget(edit_status)
        self.add_card("EditableListItem", item_host, "Text editing, checkbox state and the delete signal are wired up.", title_key="lists.editable.title", description_key="lists.editable.desc")

        self.add_stretch()
