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

from demo.components import GalleryPage


class CompositesPage(GalleryPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Composites",
            subtitle="Композитные виджеты: group builder, MenuStrip/ContextMenu и оболочки.",
            source_file=__file__,
            parent=parent,
        )

        try:
            builder = CustomGroupBuilder()
            builder.add(CheckBox("Option A"))
            builder.add(CheckBox("Option B"))
            builder.add(CheckBox("Option C"))
            group = builder.build(title="Group title")
            self.add_card("CustomGroupWidget (via builder)", group)
        except Exception:
            simple_group = CustomGroupWidget()
            self.add_card("CustomGroupWidget", simple_group)

        menu_holder = QWidget()
        ml = QVBoxLayout(menu_holder)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(6)
        strip = MenuStrip()
        strip.add_menu(
            "File",
            entries_from_callbacks([("New", "new"), ("Open", "open")]),
        )
        strip.add_menu(
            "Edit",
            entries_from_callbacks([("Undo", "undo"), ("Redo", "redo")]),
        )
        menu_status = Text("No action yet", mode="plain", pixel_size=11)
        strip.actionTriggered.connect(
            lambda *args: menu_status.setText(f"Action: {args}")
        )
        ml.addWidget(strip)
        ml.addWidget(menu_status)
        self.add_card(
            "MenuStrip / ContextMenu",
            menu_holder,
            "MenuStrip раскрывает ContextMenu через общий entries API.",
        )

        self.add_card(
            "StripBand",
            Text("GPU filmstrip: хост рисует тайлы в QRhi; в gallery показан только описанием.", mode="plain", pixel_size=11),
            "TimelineWidget.enable_strip_band() отдаёт StripBand хосту.",
        )

        self.add_card(
            "CustomTitleBar / WindowChrome",
            Text("Frameless-оболочка окна собирается хостом; toolkit даёт title bar и chrome config.", mode="plain", pixel_size=11),
            "Публичные классы — sli_ui_toolkit.CustomTitleBar / WindowChrome.",
        )

        self.add_stretch()
