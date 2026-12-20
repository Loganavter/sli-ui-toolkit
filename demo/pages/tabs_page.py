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

from sli_ui_toolkit.i18n import get_current_language, tr, translatable_callback

from demo.components import GalleryPage
from demo.typography import BODY, CAPTION, DESCRIPTION


def _text_page(title: str, body: str) -> QWidget:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(10, 10, 10, 10)
    layout.addWidget(Text(text=title, mode="plain", pixel_size=BODY, bold=True))
    layout.addWidget(Text(text=body, mode="plain", pixel_size=CAPTION, word_wrap=True))
    layout.addStretch()
    return page


class TabsPage(GalleryPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Tabs & Layout",
            subtitle="TopTabBar/TopTabHost, AdaptiveTabStrip, ControlRow, Splitter and SurfacePanel.",
            title_key="page.tabs.title",
            subtitle_key="page.tabs.subtitle",
            source_file=__file__,
            parent=parent,
        )

        host = TopTabHost()
        lang = get_current_language()
        host.addTab(_text_page(tr("tabs.standard.title", lang), tr("tabs.standard.body", lang)), tr("tabs.standard.title", lang))
        host.addTab(_text_page(tr("tabs.advanced.title", lang), tr("tabs.advanced.body", lang)), tr("tabs.advanced.title", lang))
        host.setFixedHeight(140)
        self.add_card(
            "TopTabHost",
            host,
            "Painted tabs plus a page stack; API similar to QTabWidget.",
            title_key="tabs.host.title", description_key="tabs.host.desc",
        )

        bar_holder = QWidget()
        bl = QVBoxLayout(bar_holder)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(6)
        bar = TopTabBar()
        lang = get_current_language()
        bar_labels = [tr(k, lang) for k in ("tabs.first", "tabs.second", "tabs.third")]
        bar.set_items([(label, None) for label in bar_labels])
        bar_status = Text(text="Current tab: First", mode="plain", pixel_size=CAPTION)

        def _bar_status(lang: str) -> None:
            bar_status.setText(f"{tr('tabs.current', lang)} {bar.tabText(bar.currentIndex())}")

        bar.currentChanged.connect(lambda *_: _bar_status(get_current_language()))
        translatable_callback(bar_status, _bar_status)
        bar.setCurrentIndex(0)
        bl.addWidget(bar)
        bl.addWidget(bar_status)
        self.add_card("TopTabBar (standalone)", bar_holder, "A tab bar without a stack; the host manages pages itself.", title_key="tabs.bar.title", description_key="tabs.bar.desc")

        strip_holder = QWidget()
        sl = QVBoxLayout(strip_holder)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(6)
        strip = AdaptiveTabStrip(add_icon="add", close_icon="close")
        strip.setMovable(True)
        lang = get_current_language()
        self._strip_keys = ["tabs.alpha", "tabs.beta", "tabs.gamma"]
        for key in self._strip_keys:
            strip.addTab(tr(key, lang))
        strip_status = Text(text="Current: Alpha", mode="plain", pixel_size=CAPTION)

        def _set_strip(text: str) -> None:
            strip_status.setText(text)

        strip.currentChanged.connect(
            lambda index: _set_strip(f"{tr('tabs.strip.current', get_current_language())} {strip.tabText(index)}")
        )
        strip.tabCloseRequested.connect(
            lambda index: _set_strip(f"{tr('tabs.strip.closed', get_current_language())} {strip.tabText(index)}")
        )
        strip.addRequested.connect(lambda: _set_strip(tr("tabs.strip.add", get_current_language())))
        strip.tabMoved.connect(
            lambda _from, to: _set_strip(f"{tr('tabs.strip.moved', get_current_language())} {to}")
        )
        strip.setCurrentIndex(0)
        sl.addWidget(strip)
        sl.addWidget(strip_status)
        self.add_card(
            "AdaptiveTabStrip",
            strip_holder,
            "Closable, reorderable tabs; close buttons are painted in the strip.",
            title_key="tabs.strip.title", description_key="tabs.strip.desc",
        )

        row_host = QWidget()
        rl = QVBoxLayout(row_host)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)
        spin = SpinBox(default_value=50)
        spin.setRange(0, 100)
        lang = get_current_language()
        rl.addWidget(ControlRow(spin, label=tr("tabs.control.scale", lang), hint=tr("tabs.control.hint", lang), units="%"))
        rl.addWidget(ControlRow(spin, label=tr("tabs.control.compact", lang), orientation="horizontal"))
        self.add_card("ControlRow", row_host, "Label, hint and units around a control widget.", title_key="tabs.control.title", description_key="tabs.control.desc")

        splitter = Splitter(Qt.Orientation.Horizontal)
        lang = get_current_language()
        splitter.addWidget(_text_page(tr("tabs.left.title", lang), tr("tabs.left.body", lang)))
        splitter.addWidget(_text_page(tr("tabs.right.title", lang), tr("tabs.right.body", lang)))
        splitter.setFixedHeight(120)
        self.add_card("Splitter", splitter, "Two panes with a themed handle.", title_key="tabs.splitter.title", description_key="tabs.splitter.desc")

        panel = SurfacePanel(radius=10, background_token="surface.list")
        pl = QHBoxLayout(panel)
        pl.setContentsMargins(14, 14, 14, 14)
        pl.addWidget(Text(text="SurfacePanel", mode="plain", pixel_size=BODY, bold=True))
        self.add_card("SurfacePanel", panel, "A panel with a surface token and themed corner radius.", title_key="tabs.panel.title", description_key="tabs.panel.desc")

        self.add_stretch()
