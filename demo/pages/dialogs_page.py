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

from demo.components import GalleryPage


class DialogsPage(GalleryPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Dialogs",
            subtitle="Ready-to-use dialog templates.",
            source_file=__file__,
            parent=parent,
        )

        markdown_btn = Button(text="Open Markdown Help", variant="surface")
        markdown_btn.clicked.connect(self._open_markdown_help)
        self.add_card("MarkdownHelpDialog", markdown_btn, "Documentation with markdown, sections, a TOC, anchors and links.")

        shell_btn = Button(text="Open Sidebar Dialog", variant="surface")
        shell_btn.clicked.connect(self._open_sidebar_dialog)
        self.add_card("SidebarDialogShell", shell_btn, "A shell with a sidebar and QStackedWidget for your own forms.")

        message_btn = Button(text="Open Message Dialog", variant="surface")
        message_btn.clicked.connect(self._open_message_dialog)
        self.add_card(
            "MessageDialog",
            message_btn,
            "A ready dialog with a kind and buttons; BaseDialog + DialogActionBar are the base for custom dialogs.",
        )

        input_btn = Button(text="Open Text Input Dialog", variant="surface")
        input_btn.clicked.connect(self._open_text_input_dialog)
        self.add_card("TextInputDialog", input_btn, "Text input dialog with placeholder and validator support.")

        self.add_stretch()

    def _open_markdown_help(self) -> None:
        sections = (
            MarkdownHelpSection(
                order=1,
                slug="quick-start",
                title="Quick Start",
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
                title="Advanced",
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
        dlg = MarkdownHelpDialog(title="Help", toc_title="On this page", sections=sections, parent=self)
        dlg.exec()

    def _open_message_dialog(self) -> None:
        dialog = MessageDialog(
            self,
            title="Saved",
            text="The toolkit demo dialog has been saved.",
            kind="information",
        )
        dialog.exec()

    def _open_text_input_dialog(self) -> None:
        dialog = TextInputDialog(
            self,
            title="Rename",
            prompt="New name:",
            text="Untitled",
            placeholder="Enter a name",
        )
        if dialog.exec() == TextInputDialog.DialogCode.Accepted:
            self._last_input = dialog.get_text()

    def _open_sidebar_dialog(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Sidebar Dialog")
        dialog.resize(640, 420)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)

        shell = SidebarDialogShell(sidebar_width=160)

        general = ScrollableDialogPage()
        general_layout = general.content_layout
        general_layout.addWidget(Text("General", pixel_size=14, bold=True, mode="plain"))
        general_layout.addWidget(CheckBox("Enable notifications"))
        name_input = CustomLineEdit(underline_color=QColor("#808080"))
        name_input.setPlaceholderText("Profile name")
        general_layout.addWidget(name_input)
        for i in range(10):
            general_layout.addWidget(CheckBox(f"Additional setting {i + 1}"))
        general_layout.addStretch()

        advanced = ScrollableDialogPage()
        advanced_layout = advanced.content_layout
        advanced_layout.addWidget(Text("Advanced", pixel_size=14, bold=True, mode="plain"))
        mode_combo = ComboBox()
        mode_combo.addItems(("Balanced", "Quality", "Performance"))
        advanced_layout.addWidget(mode_combo)
        advanced_layout.addWidget(CheckBox("Write verbose logs"))
        for i in range(8):
            advanced_layout.addWidget(CheckBox(f"Optimization flag {i + 1}"))
        advanced_layout.addStretch()

        about = ScrollableDialogPage()
        about_layout = about.content_layout
        about_layout.addWidget(Text("About", pixel_size=14, bold=True, mode="plain"))
        about_layout.addWidget(Text("SidebarDialogShell does not render markdown. It is a layout shell for your pages.", pixel_size=11, word_wrap=True, mode="plain"))
        about_layout.addWidget(Text("ScrollableDialogPage holds page content when a form does not fit vertically.", pixel_size=11, word_wrap=True, mode="plain"))
        about_layout.addStretch()

        for page in (general, advanced, about):
            shell.pages_stack.addWidget(page)

        shell.sidebar.set_items([
            IconListItem(text="General", icon=None),
            IconListItem(text="Advanced", icon=None),
            IconListItem(text="About", icon=None),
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
        apply_btn = Button(text="Apply", variant="surface")
        close_btn = Button(text="Close", variant="surface")
        apply_btn.clicked.connect(dialog.accept)
        close_btn.clicked.connect(dialog.reject)
        action_layout.addWidget(apply_btn)
        action_layout.addWidget(close_btn)
        layout.addWidget(actions)

        dialog.exec()
