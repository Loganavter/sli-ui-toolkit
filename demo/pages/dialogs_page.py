"""Dialogs page — modal dialogs triggered by buttons."""

from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget

from sli_ui_toolkit.widgets import (
    Button,
    CheckBox,
    ComboBox,
    CustomLineEdit,
    IconListItem,
    Text,
    MarkdownHelpDialog,
    MarkdownHelpSection,
    MessageDialog,
    ScrollableDialogPage,
    SidebarDialogShell,
    TextInputDialog,
)

from sli_ui_toolkit.i18n import get_current_language, tr

from demo.components import GalleryPage
from demo.typography import BODY, CAPTION, DESCRIPTION


class DialogsPage(GalleryPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Dialogs",
            subtitle="Ready-to-use dialog templates.",
            title_key="page.dialogs.title",
            subtitle_key="page.dialogs.subtitle",
            source_file=__file__,
            parent=parent,
        )

        markdown_btn = Button(text="Open Markdown Help", text_key="dialogs.markdown.label", variant="surface")
        markdown_btn.clicked.connect(self._open_markdown_help)
        self.add_card("MarkdownHelpDialog", markdown_btn, "Documentation with markdown, sections, a TOC, anchors and links.", title_key="dialogs.markdown.title", description_key="dialogs.markdown.desc")

        shell_btn = Button(text="Open Sidebar Dialog", text_key="dialogs.shell.label", variant="surface")
        shell_btn.clicked.connect(self._open_sidebar_dialog)
        self.add_card("SidebarDialogShell", shell_btn, "A shell with a sidebar and QStackedWidget for your own forms.", title_key="dialogs.shell.title", description_key="dialogs.shell.desc")

        message_btn = Button(text="Open Message Dialog", text_key="dialogs.message.label", variant="surface")
        message_btn.clicked.connect(self._open_message_dialog)
        self.add_card(
            "MessageDialog",
            message_btn,
            "A ready dialog with a kind and buttons; BaseDialog + DialogActionBar are the base for custom dialogs.",
            description_key="dialogs.message.desc",
        )

        input_btn = Button(text="Open Text Input Dialog", text_key="dialogs.input.label", variant="surface")
        input_btn.clicked.connect(self._open_text_input_dialog)
        self.add_card("TextInputDialog", input_btn, "Text input dialog with placeholder and validator support.", title_key="dialogs.input.title", description_key="dialogs.input.desc")

        self.add_stretch()

    def _open_markdown_help(self) -> None:
        sections = (
            MarkdownHelpSection(
                order=1,
                slug="quick-start",
                title=tr("dialogs.help.quick_start", get_current_language()),
                body_md=(
                    "# Quick Start\n\n"
                    "MarkdownHelpDialog takes sections and builds the left navigation.\n\n"
                    "### Create sections\n\n"
                    "- Headings receive anchors\n"
                    "- Lists are rendered through markdown\n"
                    "- Internal links can point to `help://advanced#events`\n\n"
                    "### Jump example\n\n"
                    "[Open events section](help://advanced#events)"
                ),
            ),
            MarkdownHelpSection(
                order=2,
                slug="advanced",
                title=tr("dialogs.help.advanced", get_current_language()),
                body_md=(
                    "## Advanced\n\n"
                    "### Events\n\n"
                    "`QTextBrowser.anchorClicked` handles relative anchors, external URLs "
                    "and `help://slug#anchor`.\n\n"
                    "### Code\n\n"
                    "```python\n"
                    "MarkdownHelpSection(order=1, slug='intro', title='Intro', body_md='...')\n"
                    "```\n"
                ),
            ),
        )
        lang = get_current_language()
        dlg = MarkdownHelpDialog(
            title=tr("dialogs.help.title", lang), toc_title=tr("dialogs.help.toc", lang),
            sections=sections, parent=self,
        )
        dlg.exec()

    def _open_message_dialog(self) -> None:
        dialog = MessageDialog(
            self,
            title=tr("dialogs.saved.title", get_current_language()),
            text=tr("dialogs.saved.text", get_current_language()),
            kind="information",
        )
        dialog.exec()

    def _open_text_input_dialog(self) -> None:
        dialog = TextInputDialog(
            self,
            title=tr("dialogs.rename", get_current_language()),
            prompt=tr("dialogs.prompt", get_current_language()),
            text=tr("dialogs.untitled", get_current_language()),
            placeholder=tr("dialogs.placeholder", get_current_language()),
        )
        if dialog.exec() == TextInputDialog.DialogCode.Accepted:
            self._last_input = dialog.get_text()

    def _open_sidebar_dialog(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("dialogs.shell.title", get_current_language()))
        dialog.resize(640, 420)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)

        shell = SidebarDialogShell(sidebar_width=160)

        general = ScrollableDialogPage()
        general_layout = general.content_layout
        lang = get_current_language()
        general_layout.addWidget(Text(text=tr("dialogs.general", lang), pixel_size=BODY, bold=True, mode="plain"))
        general_layout.addWidget(CheckBox(tr("dialogs.notifications", lang)))
        name_input = CustomLineEdit(underline_color=QColor("#808080"))
        name_input.setPlaceholderText(tr("dialogs.profile", get_current_language()))
        general_layout.addWidget(name_input)
        for i in range(10):
            general_layout.addWidget(CheckBox(f"{tr('dialogs.extra_setting', get_current_language())} {i + 1}"))
        general_layout.addStretch()

        advanced = ScrollableDialogPage()
        advanced_layout = advanced.content_layout
        advanced_layout.addWidget(Text(text=tr("dialogs.help.advanced", get_current_language()), pixel_size=BODY, bold=True, mode="plain"))
        mode_combo = ComboBox()
        lang = get_current_language()
        mode_combo.addItems((tr("dialogs.balanced", lang), tr("dialogs.quality", lang), tr("dialogs.performance", lang)))
        advanced_layout.addWidget(mode_combo)
        advanced_layout.addWidget(CheckBox(tr("dialogs.verbose", get_current_language())))
        for i in range(8):
            advanced_layout.addWidget(CheckBox(f"{tr('dialogs.optimization', get_current_language())} {i + 1}"))
        advanced_layout.addStretch()

        about = ScrollableDialogPage()
        about_layout = about.content_layout
        about_layout.addWidget(Text(text=tr("dialogs.about.title", get_current_language()), pixel_size=BODY, bold=True, mode="plain"))
        lang = get_current_language()
        about_layout.addWidget(Text(text=tr("dialogs.about.body", lang), pixel_size=CAPTION, word_wrap=True, mode="plain"))
        about_layout.addWidget(Text(text=tr("dialogs.scroll.body", lang), pixel_size=CAPTION, word_wrap=True, mode="plain"))
        about_layout.addStretch()

        for page in (general, advanced, about):
            shell.pages_stack.addWidget(page)

        shell.sidebar.set_items([
            IconListItem(text=tr("dialogs.general", get_current_language()), icon=None),
            IconListItem(text=tr("dialogs.help.advanced", get_current_language()), icon=None),
            IconListItem(text=tr("dialogs.about.title", get_current_language()), icon=None),
        ])
        try:
            shell.sidebar.item_selected.connect(
                lambda idx: shell.pages_stack.setCurrentIndex(idx)
            )
        except AttributeError:
            shell.sidebar.currentRowChanged.connect(shell.pages_stack.setCurrentIndex)
        shell.sidebar.setCurrentRow(0)

        layout.addWidget(shell)

        actions = QWidget(dialog)
        action_layout = QHBoxLayout(actions)
        action_layout.setContentsMargins(0, 0, 0, 0)
        action_layout.setSpacing(8)
        action_layout.addStretch()
        lang = get_current_language()
        apply_btn = Button(text=tr("dialogs.apply", lang), variant="surface")
        close_btn = Button(text=tr("dialogs.close", lang), variant="surface")
        apply_btn.clicked.connect(dialog.accept)
        close_btn.clicked.connect(dialog.reject)
        action_layout.addWidget(apply_btn)
        action_layout.addWidget(close_btn)
        layout.addWidget(actions)

        dialog.exec()
