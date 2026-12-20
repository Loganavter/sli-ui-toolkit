"""Tabs & Layout page — tab families and reusable layout primitives."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sli_ui_toolkit.widgets import (
    AdaptiveTabStrip,
    ControlRow,
    SpinBox,
    SurfacePanel,
    Splitter,
    Text,
    TopTabBar,
    TopTabHost,
)

from demo.components import GalleryPage


def _text_page(title: str, body: str) -> QWidget:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(10, 10, 10, 10)
    layout.addWidget(Text(title, mode="plain", pixel_size=14, bold=True))
    layout.addWidget(Text(body, mode="plain", pixel_size=11, word_wrap=True))
    layout.addStretch()
    return page


class TabsPage(GalleryPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Tabs & Layout",
            subtitle="TopTabBar/TopTabHost, AdaptiveTabStrip, ControlRow, Splitter и SurfacePanel.",
            source_file=__file__,
            parent=parent,
        )

        host = TopTabHost()
        host.addTab(_text_page("Standard", "Обычная страница внутри TopTabHost."), "Standard")
        host.addTab(_text_page("Advanced", "Вторая страница с тем же контентом."), "Advanced")
        host.setFixedHeight(140)
        self.add_card(
            "TopTabHost",
            host,
            "Нарисованные вкладки + стек страниц; API как у QTabWidget.",
        )

        bar_holder = QWidget()
        bl = QVBoxLayout(bar_holder)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(6)
        bar = TopTabBar()
        bar.set_items([("First", None), ("Second", None), ("Third", None)])
        bar_status = Text("Current tab: First", mode="plain", pixel_size=11)
        bar.currentChanged.connect(
            lambda index: bar_status.setText(f"Current tab: {bar.tabText(index)}")
        )
        bar.setCurrentIndex(0)
        bl.addWidget(bar)
        bl.addWidget(bar_status)
        self.add_card("TopTabBar (standalone)", bar_holder, "Полоса вкладок без стека — хост управляет страницами сам.")

        strip_holder = QWidget()
        sl = QVBoxLayout(strip_holder)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(6)
        strip = AdaptiveTabStrip(add_icon="add", close_icon="close")
        strip.setMovable(True)
        for name in ("Alpha", "Beta", "Gamma"):
            strip.addTab(name)
        strip_status = Text("Current: Alpha", mode="plain", pixel_size=11)
        strip.currentChanged.connect(
            lambda index: strip_status.setText(f"Current: {strip.tabText(index)}")
        )
        strip.tabCloseRequested.connect(
            lambda index: strip_status.setText(f"Closed: {strip.tabText(index)}")
        )
        strip.addRequested.connect(lambda: strip_status.setText("Add requested"))
        strip.tabMoved.connect(
            lambda _from, to: strip_status.setText(f"Moved to {to}")
        )
        strip.setCurrentIndex(0)
        sl.addWidget(strip)
        sl.addWidget(strip_status)
        self.add_card(
            "AdaptiveTabStrip",
            strip_holder,
            "Closable + reorderable вкладки; кнопки close рисуются в самой полосе.",
        )

        row_host = QWidget()
        rl = QVBoxLayout(row_host)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)
        spin = SpinBox(default_value=50)
        spin.setRange(0, 100)
        rl.addWidget(ControlRow(spin, label="Scale", hint="Значение 0..100", units="%"))
        rl.addWidget(ControlRow(spin, label="Compact", orientation="horizontal"))
        self.add_card("ControlRow", row_host, "Подпись, подсказка и единицы вокруг control-виджета.")

        splitter = Splitter(Qt.Orientation.Horizontal)
        splitter.addWidget(_text_page("Left pane", "Перетащите разделитель."))
        splitter.addWidget(_text_page("Right pane", "Splitter рисует ручку через toolkit."))
        splitter.setFixedHeight(120)
        self.add_card("Splitter", splitter, "Две панели с настраиваемой ручкой.")

        panel = SurfacePanel(radius=10, background_token="surface.list")
        pl = QHBoxLayout(panel)
        pl.setContentsMargins(14, 14, 14, 14)
        pl.addWidget(Text("SurfacePanel", mode="plain", pixel_size=12, bold=True))
        self.add_card("SurfacePanel", panel, "Панель с фоновым токеном и скруглением из темы.")

        self.add_stretch()
