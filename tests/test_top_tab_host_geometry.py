"""TopTabHost must be able to reproduce a stock QTabWidget's geometry (flat pane, no chrome inset)."""
from __future__ import annotations

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.widgets import TopTabHost


def _host(qapp, **options) -> TopTabHost:
    host = TopTabHost(**options)
    for index in range(3):
        host.addTab(QWidget(), f"tab {index}")
    host.resize(600, 400)
    host.show()
    qapp.processEvents()   # a layout without a pass reports construction-time geometry
    return host


def test_default_keeps_the_rounded_pane_inset(qapp):
    host = _host(qapp)
    assert host.pages_stack.geometry().top() > 0
    assert host.pages_stack.geometry().left() >= 2


def test_flat_geometry_matches_a_stock_tab_widget(qapp):
    host = _host(qapp, tab_height=22, pane_radius=0, pane_inset=0, chrome_inset=0)
    origin = host.pages_stack.mapTo(host, QPoint(0, 0))
    # QTabWidget: the stack starts directly under the tab bar and spans the widget's full width.
    assert (origin.x(), origin.y()) == (0, 22)
    size = host.pages_stack.size()
    assert (size.width(), size.height()) == (host.width(), host.height() - 22)


def test_pane_inset_is_independent_of_the_radius(qapp):
    host = _host(qapp, pane_radius=10, pane_inset=0)
    assert host.pages_stack.geometry().left() == 0


def test_non_current_page_is_deferred_then_fitted_on_switch(qapp):
    """Only the current page is laid out on resize; a hidden page is fitted synchronously when shown."""
    from PySide6.QtWidgets import QLabel, QVBoxLayout

    class CountingLayout(QVBoxLayout):
        def __init__(self) -> None:
            super().__init__()
            self.activations = 0

        def activate(self) -> bool:
            self.activations += 1
            return super().activate()

    host = TopTabHost()
    pages: list[QWidget] = []
    layouts: list[CountingLayout] = []
    for index in range(3):
        page = QWidget()
        page.setObjectName(f"page{index}")
        label = QLabel(f"control-{index}", page)
        layout = CountingLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(label)
        page.setLayout(layout)
        host.addTab(page, f"tab {index}")
        pages.append(page)
        layouts.append(layout)
    host.resize(600, 400)
    host.show()
    qapp.processEvents()

    stack_size = host.pages_stack.contentsRect().size()
    assert pages[0].size() == stack_size
    baseline = [layout.activations for layout in layouts]

    # Page 1 is hidden while the host grows: no resize, no layout activation.
    host.resize(760, 460)
    qapp.processEvents()
    stack_size = host.pages_stack.contentsRect().size()
    assert pages[0].size() == stack_size, "the current page stays exact on resize"
    assert layouts[0].activations > baseline[0]
    assert pages[1].size() != stack_size, "a hidden page must not be resized on host resize"
    assert layouts[1].activations == baseline[1], "a hidden page must not be layout-activated"

    # Switching fits the target page in the same turn, before its first paint.
    host.setCurrentIndex(1)
    assert host.currentIndex() == 1
    assert pages[1].size() == stack_size, "exact geometry in the same turn as the switch"
    assert layouts[1].activations > baseline[1]
    assert pages[1].findChild(QLabel).geometry().width() == stack_size.width()
    host.deleteLater()


def test_pane_inset_accepts_four_sides(qapp):
    """A host replacing a `QStackedWidget` that carried `padding:5px 10px` needs unequal gutters.

    Measured on a migrated page: with a uniform inset the pages were 10 px left of the stock baseline and 20 px wider,
    because the stylesheet's padding was the only thing setting that gutter.
    """
    host = _host(qapp, pane_inset=(10, 5, 10, 5))
    margins = host._pane.layout().contentsMargins()
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (10, 5, 10, 5)
    assert (host.pages_stack.x(), host.pages_stack.y()) == (10, 5)
