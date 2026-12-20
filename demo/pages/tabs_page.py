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
            subtitle="TopTabBar/TopTabHost, AdaptiveTabStrip, ControlRow, Splitter and SurfacePanel.",
            source_file=__file__,
            parent=parent,
        )

        host = TopTabHost()
        host.addTab(_text_page("Standard", "A standard page inside TopTabHost."), "Standard")
        host.addTab(_text_page("Advanced", "A second page with the same content."), "Advanced")
        host.setFixedHeight(140)
        self.add_card(
            "TopTabHost",
            host,
            "Painted tabs plus a page stack; API similar to QTabWidget.",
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
        self.add_card("TopTabBar (standalone)", bar_holder, "A tab bar without a stack; the host manages pages itself.")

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
            "Closable, reorderable tabs; close buttons are painted in the strip.",
        )

        row_host = QWidget()
        rl = QVBoxLayout(row_host)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)
        spin = SpinBox(default_value=50)
        spin.setRange(0, 100)
        rl.addWidget(ControlRow(spin, label="Scale", hint="Value 0..100", units="%"))
        rl.addWidget(ControlRow(spin, label="Compact", orientation="horizontal"))
        self.add_card("ControlRow", row_host, "Label, hint and units around a control widget.")

        splitter = Splitter(Qt.Orientation.Horizontal)
        splitter.addWidget(_text_page("Left pane", "Drag the splitter handle."))
        splitter.addWidget(_text_page("Right pane", "Splitter paints its handle through the toolkit."))
        splitter.setFixedHeight(120)
        self.add_card("Splitter", splitter, "Two panes with a themed handle.")

        panel = SurfacePanel(radius=10, background_token="surface.list")
        pl = QHBoxLayout(panel)
        pl.setContentsMargins(14, 14, 14, 14)
        pl.addWidget(Text("SurfacePanel", mode="plain", pixel_size=12, bold=True))
        self.add_card("SurfacePanel", panel, "A panel with a surface token and themed corner radius.")

        self.add_stretch()
