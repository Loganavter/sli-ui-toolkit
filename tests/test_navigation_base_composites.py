"""Canonical navigation tests for base-layer composites, value and text controls.

Each test drives real toolkit widgets through ``NavigationManager``'s canonical
layer/region/control model and real ``QTest`` keys: the declared regions and
capabilities (ACTIVATION, VALUE_EDIT, TEXT_CARET, SELECTION_CURSOR,
DECLARED_KEYS, PAGE_SCROLL) own the behaviour instead of widget
``keyPressEvent`` arrow maps.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea, QWidget

import pytest

from sli_ui_toolkit.managers import (
    ControlCapability,
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)
from sli_ui_toolkit.ui.managers.navigation_model import _effective_capabilities
from sli_ui_toolkit.ui.widgets.atomic.custom_line_edit import CustomLineEdit
from sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip.close_button import (
    CloseButtonPolicy,
)
from sli_ui_toolkit.ui.widgets.composite.list_panel import ListPanel
from sli_ui_toolkit.ui.widgets.composite.text_list_widget import TextListWidget
from sli_ui_toolkit.ui.widgets.composite.text_scroll import TextScrollArea
from sli_ui_toolkit.ui.widgets.composite.top_tab_bar import TopTabBar
from sli_ui_toolkit.ui.widgets.text.engine.document_canvas import HelpDocumentBodyCore
from sli_ui_toolkit.ui.widgets.text.text import Text
from sli_ui_toolkit.ui.windows.custom_title_bar.widget import CustomTitleBar
from sli_ui_toolkit.widgets import (
    AdaptiveTabStrip,
    DoubleSpinBox,
    InstancesCounterButton,
    Slider,
    SpinBox,
    Stepper,
    TimeLineEdit,
    TimelineWidget,
)


class _FocusCell(QWidget):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(40, 24)


def _host(qtbot) -> QWidget:
    host = QWidget()
    host.resize(640, 480)
    qtbot.addWidget(host)
    host.show()
    qtbot.waitExposed(host)
    QApplication.setActiveWindow(host)
    return host


def _focus(qapp, widget: QWidget) -> None:
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()


def _press(qapp, widget: QWidget, key, modifier=Qt.KeyboardModifier.NoModifier) -> None:
    QTest.keyClick(widget, key, modifier)
    qapp.processEvents()


def _base_node_for(mgr: NavigationManager, owner: QWidget):
    for node in mgr.layers:
        if node.owner is owner:
            return node
    return None


@pytest.fixture(autouse=True)
def _isolate_layers(qapp, navigation_manager_reset):
    mgr = navigation_manager_reset
    while mgr.pop_layer():
        pass
    yield
    while mgr.pop_layer():
        pass
    qapp.processEvents()


class _KeySink(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.keys: list[int] = []
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        self.keys.append(int(event.key()))
        event.accept()


def test_text_list_declares_rows_region_and_drives_selection_activation_edges(qapp, qtbot):
    sink = _KeySink()
    sink.resize(300, 200)
    qtbot.addWidget(sink)
    sink.show()
    qtbot.waitExposed(sink)
    widget = TextListWidget(sink, row_height=20)
    widget.setGeometry(10, 10, 220, 140)
    for index in range(12):
        widget.addItem(f"row-{index}")
    widget.show()
    qapp.processEvents()
    widget.setSelectionMode("extended")

    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        sink,
        [
            NavigationRegion(
                layout="rows",
                id="text-list",
                rows=[[NavigationControl(widget)]],
                edges={
                    "up": "yield",
                    "down": "yield",
                    "left": "yield",
                    "right": "yield",
                },
            )
        ],
        kind="base",
    )
    assert node is not None and node.kind == "base"
    assert node.regions and node.regions[0].layout == "rows"
    controls = (
        node.regions[0].rows()
        if callable(node.regions[0].rows)
        else node.regions[0].rows
    )
    caps = _effective_capabilities(controls[0][0])
    assert {
        ControlCapability.ACTIVATION,
        ControlCapability.PAGE_SCROLL,
        ControlCapability.SELECTION_CURSOR,
    } <= caps

    _focus(qapp, widget)
    widget.setCurrentRow(0)
    _press(qapp, widget, Qt.Key.Key_Down)
    assert widget.currentRow() == 1
    _press(qapp, widget, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
    assert widget.currentRow() == 2
    assert widget.selectedRows() == [1, 2]

    page = widget.visible_row_count()
    widget.setCurrentRow(0)
    _press(qapp, widget, Qt.Key.Key_PageDown)
    assert widget.currentRow() == page

    activated: list[int] = []
    widget.currentRowChanged.connect(activated.append)
    _press(qapp, widget, Qt.Key.Key_Return)
    assert activated[-1] == widget.currentRow()

    widget.setCurrentRow(0)
    _focus(qapp, widget)
    sink.keys.clear()
    _press(qapp, widget, Qt.Key.Key_Up)
    assert sink.keys == [int(Qt.Key.Key_Up)]


def test_list_panel_declares_panel_and_row_regions_with_activation(qapp, qtbot):
    class _Row(QLabel):
        itemSelected = Signal(int)
        itemSelectionToggled = Signal(int)
        itemRightClicked = Signal(int)

        def __init__(self, spec):
            super().__init__()
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.index = spec.index
            self.full_path = ""
            self.is_current = False
            self.position = spec.position
            self.name_label = self

        def set_selected(self, value):
            self.is_selected = value

        def set_dragging_state(self, value):
            pass

    selected: list[tuple[int, int]] = []
    panel = ListPanel(
        list_num=2,
        item_height=36,
        item_font=None,
        get_current_index=lambda n: 0,
        on_item_selected=lambda *a: selected.append(a),
        on_item_context_menu=lambda *a: None,
        on_reorder=lambda *a: None,
        on_move_between_lists=lambda *a: None,
        on_update_drop_indicator=lambda *a: None,
        on_clear_drop_indicator=lambda *a: None,
    )
    panel.set_row_factory(_Row)
    items = [type("I", (), {"display_name": f"item-{i}", "path": f"/x/{i}", "rating": 0})() for i in range(6)]
    panel.clear_and_rebuild(items, 36, None, current_index=0)
    host = _host(qtbot)
    panel.setParent(host)
    panel.setGeometry(10, 10, 260, 220)
    panel.show()
    qapp.processEvents()

    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="panel",
                rows=lambda: [[panel._navigation_panel_control()]],
                edges={
                    "up": "yield",
                    "down": "yield",
                    "left": "yield",
                    "right": "yield",
                },
            ),
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=panel._navigation_rows,
            ),
        ],
        kind="base",
    )
    assert node is not None
    region_ids = [region.id for region in node.regions]
    assert region_ids == ["panel", "rows"]

    _focus(qapp, panel)
    _press(qapp, panel, Qt.Key.Key_Down)
    assert QApplication.focusWidget().index == 1
    _press(qapp, panel, Qt.Key.Key_End)
    assert QApplication.focusWidget().index == 5
    _press(qapp, panel, Qt.Key.Key_Home)
    assert QApplication.focusWidget().index == 0
    _press(qapp, panel, Qt.Key.Key_PageDown)
    assert QApplication.focusWidget().index == 5
    _press(qapp, panel, Qt.Key.Key_Return)
    assert selected == [(2, 5)]


def test_top_tab_bar_region_drives_cursor_without_activation(qapp, qtbot):
    bar = TopTabBar()
    bar.set_items(["A", "B", "C"])
    bar.setCurrentIndex(0)
    host = _host(qtbot)
    bar.setParent(host)
    bar.show()
    qapp.processEvents()

    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="tab-bar",
                rows=lambda: [[bar._navigation_bar_control()]],
                edges={
                    "up": "yield",
                    "down": "yield",
                    "left": "yield",
                    "right": "yield",
                },
            ),
            NavigationRegion(
                layout="rows",
                id="tabs",
                rows=bar._navigation_tab_rows,
                edges={"up": "yield", "down": "yield"},
            ),
        ],
        kind="base",
    )
    assert node is not None
    assert [region.id for region in node.regions] == ["tab-bar", "tabs"]

    _focus(qapp, bar)
    _press(qapp, bar, Qt.Key.Key_Right)
    assert bar._focused_index == 1
    assert bar.currentIndex() == 0
    _press(qapp, bar, Qt.Key.Key_Return)
    assert bar.currentIndex() == 1
    _press(qapp, bar, Qt.Key.Key_End)
    assert bar._focused_index == 2


def test_adaptive_tab_strip_add_button_handoff_is_a_region_edge(qapp, qtbot):
    strip = AdaptiveTabStrip(
        add_icon="add",
        close_icon="remove",
        close_policy=CloseButtonPolicy.NONE,
    )
    strip.addTab("A")
    strip.addTab("B")
    strip.setCurrentIndex(0)
    strip.resize(400, strip.sizeHint().height())
    host = _host(qtbot)
    strip.setParent(host)
    strip.show()
    qapp.processEvents()
    bar = strip.tab_bar
    bar._focused_index = 0

    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="tabs",
                rows=lambda: [[strip._navigation_tab_control()]],
                edges={
                    "left": "add",
                    "right": "add",
                    "up": "yield",
                    "down": "yield",
                },
            ),
            NavigationRegion(
                layout="rows",
                id="add",
                rows=lambda: [[strip._navigation_add_control()]],
                edges={
                    "left": "tabs",
                    "right": "yield",
                    "up": "yield",
                    "down": "yield",
                },
            ),
        ],
        kind="base",
    )
    assert node is not None
    assert [region.id for region in node.regions] == ["tabs", "add"]

    _focus(qapp, bar)
    _press(qapp, bar, Qt.Key.Key_Right)
    assert bar._focused_index == 1
    assert QApplication.focusWidget() is bar
    _press(qapp, bar, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is strip.add_button
    _press(qapp, strip.add_button, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is bar
    out: list[int] = []
    strip.navigateOutRequested.connect(out.append)
    _focus(qapp, strip.add_button)
    _press(qapp, strip.add_button, Qt.Key.Key_Down)
    assert out == [1]


def _csd_strip_surface(qapp, qtbot, *, explicit_edges: bool):
    host = _host(qtbot)
    title = QWidget(host)
    title.setObjectName("title-bar")
    title.setGeometry(0, 0, 640, 36)
    title_buttons = []
    for i, label in enumerate(("title-left", "title-right")):
        button = _FocusCell(label, title)
        button.setObjectName(label)
        button.setGeometry(8 if i == 0 else 160, 4, 52, 28)
        title_buttons.append(button)

    strip = AdaptiveTabStrip(
        add_icon="add",
        close_icon="remove",
        close_policy=CloseButtonPolicy.NONE,
    )
    strip.addTab("A")
    strip.addTab("B")
    strip.setCurrentIndex(0)
    workspace = QWidget(host)
    workspace.setObjectName("workspace")
    workspace.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    workspace.setGeometry(0, 40, 640, 40)
    workspace.show()
    strip.setParent(workspace)
    strip.setGeometry(0, 0, 640, 40)
    strip.show()
    title.show()
    qapp.processEvents()
    bar = strip.tab_bar
    bar._focused_index = 0

    from sli_ui_toolkit.managers import NavRegion, NavSurface

    tabs_edges = {"up": "title-bar", "down": "title-bar"} if explicit_edges else {}
    add_edges = {"up": "title-bar", "down": "yield"} if explicit_edges else {}
    mgr = NavigationManager.get_instance()
    node = mgr.declare_nav_surface(
        NavSurface(
            host,
            [
                NavRegion(
                    id="title-bar",
                    owner=title,
                    rows=lambda: [[button for button in title_buttons]],
                    edges={"down": "tabs"} if explicit_edges else {},
                ),
                NavRegion(
                    id="tabs",
                    owner=workspace,
                    rows=lambda: [[strip._navigation_tab_control()]],
                    edges=tabs_edges,
                ),
                NavRegion(
                    id="add",
                    owner=workspace,
                    rows=lambda: [[strip._navigation_add_control()]],
                    edges=add_edges,
                ),
            ],
        )
    )
    assert node is not None
    qapp.processEvents()
    return host, title_buttons, strip, bar


@pytest.mark.parametrize("explicit_edges", [True, False])
def test_adaptive_tab_strip_up_reaches_title_bar(qapp, qtbot, explicit_edges):
    from sli_ui_toolkit.ui.managers.nav_surface import widget_region_id

    host, title_buttons, strip, bar = _csd_strip_surface(
        qapp, qtbot, explicit_edges=explicit_edges
    )
    assert host.isVisible()
    mgr = NavigationManager.get_instance()

    _focus(qapp, bar)
    assert widget_region_id(bar, mgr) == "tabs"
    assert bar.navigation_caret_command(int(Qt.Key.Key_Up)) is False
    assert QApplication.focusWidget() is bar
    assert strip._add_button_drill("up") is False
    assert QApplication.focusWidget() is bar
    _press(qapp, bar, Qt.Key.Key_Up)
    if explicit_edges:
        assert QApplication.focusWidget() in title_buttons
        assert widget_region_id(QApplication.focusWidget(), mgr) == "title-bar"
        assert QApplication.focusWidget() is not strip
    else:
        assert QApplication.focusWidget() is bar
        assert widget_region_id(QApplication.focusWidget(), mgr) == "tabs"

    _focus(qapp, strip.add_button)
    assert widget_region_id(strip.add_button, mgr) == "add"
    assert strip._add_button_drill("up") is False
    assert QApplication.focusWidget() is strip.add_button
    _press(qapp, strip.add_button, Qt.Key.Key_Up)
    assert QApplication.focusWidget() in title_buttons
    assert widget_region_id(QApplication.focusWidget(), mgr) == "title-bar"
    assert QApplication.focusWidget() is not bar


def test_adaptive_tab_strip_vertical_arrows_preserve_local_commands(qapp, qtbot):
    from sli_ui_toolkit.ui.managers.nav_surface import widget_region_id

    host, title_buttons, strip, bar = _csd_strip_surface(
        qapp, qtbot, explicit_edges=True
    )
    assert host.isVisible()
    mgr = NavigationManager.get_instance()

    _focus(qapp, bar)
    assert bar.navigation_caret_command(int(Qt.Key.Key_Down)) is False
    assert QApplication.focusWidget() is bar
    _press(qapp, bar, Qt.Key.Key_Down)
    assert QApplication.focusWidget() in title_buttons
    assert widget_region_id(QApplication.focusWidget(), mgr) == "title-bar"

    _focus(qapp, bar)
    _press(qapp, bar, Qt.Key.Key_Right)
    assert bar._focused_index == 1
    assert QApplication.focusWidget() is bar
    _press(qapp, bar, Qt.Key.Key_End)
    assert bar._focused_index == 1
    assert QApplication.focusWidget() is bar
    _press(qapp, bar, Qt.Key.Key_Home)
    assert bar._focused_index == 0
    assert QApplication.focusWidget() is bar
    _press(qapp, bar, Qt.Key.Key_Left)
    assert bar._focused_index == 0
    assert QApplication.focusWidget() is bar

    _focus(qapp, strip.add_button)
    _press(qapp, strip.add_button, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is bar
    out: list[int] = []
    strip.navigateOutRequested.connect(out.append)
    _focus(qapp, strip.add_button)
    _press(qapp, strip.add_button, Qt.Key.Key_Down)
    assert out == [1]


def test_custom_title_bar_rows_region_moves_button_focus(qapp, qtbot):
    bar = CustomTitleBar(title="Canonical")
    bar.resize(520, 36)
    host = _host(qtbot)
    bar.setParent(host)
    bar.show()
    qapp.processEvents()
    buttons = bar._focusable_buttons()
    assert buttons

    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="title-controls",
                rows=bar._navigation_controls,
                edges={
                    "up": "yield",
                    "down": "yield",
                    "left": "yield",
                    "right": "yield",
                },
            )
        ],
        kind="base",
    )
    assert node is not None
    assert node.regions and node.regions[0].layout == "rows"

    assert bar.focus_first_button(Qt.FocusReason.TabFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is buttons[0]
    _press(qapp, buttons[0], Qt.Key.Key_Right)
    assert QApplication.focusWidget() is buttons[1]
    _press(qapp, buttons[1], Qt.Key.Key_Left)
    assert QApplication.focusWidget() is buttons[0]


def test_slider_value_edit_capability_and_idle_arrows_yield(qapp, qtbot):
    slider = Slider(Qt.Orientation.Horizontal)
    slider.setRange(0, 100)
    slider.setValue(50)
    host = _host(qtbot)
    slider.setParent(host)
    slider.show()
    qapp.processEvents()
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="slider",
                rows=[[NavigationControl(slider)]],
                edges={
                    "up": "yield",
                    "down": "yield",
                    "left": "yield",
                    "right": "yield",
                },
            )
        ],
        kind="base",
    )
    _focus(qapp, slider)
    base = slider.value()
    _press(qapp, slider, Qt.Key.Key_Right)
    assert slider.value() == base
    assert slider.is_editing() is False
    _press(qapp, slider, Qt.Key.Key_Return)
    assert slider.is_editing() is True
    _press(qapp, slider, Qt.Key.Key_Right)
    assert slider.value() > base
    committed = slider.value()
    _press(qapp, slider, Qt.Key.Key_Return)
    assert slider.is_editing() is False
    assert slider.value() == committed
    node = _base_node_for(mgr, host)
    assert node is not None and node.kind == "base"


def test_value_fields_idle_arrows_and_caret_boundary(qapp, qtbot):
    host = _host(qtbot)
    row = _FocusCell("row", host)
    row.setGeometry(10, 10, 420, 40)
    row.show()
    field = SpinBox(default_value=5)
    field.setRange(0, 20)
    field.setParent(row)
    field.setGeometry(0, 5, 120, 30)
    neighbor = _FocusCell("neighbor", row)
    neighbor.setGeometry(180, 5, 80, 30)
    field.show()
    neighbor.show()
    qapp.processEvents()
    from sli_ui_toolkit.managers import NavigationControl, NavigationRegion

    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[
                    [
                        NavigationControl(field),
                        NavigationControl(neighbor),
                    ]
                ],
            )
        ],
        kind="base",
    )
    caps = _effective_capabilities(NavigationControl(field))
    assert {
        ControlCapability.TEXT_CARET,
        ControlCapability.DECLARED_KEYS,
    } <= caps

    _focus(qapp, field)
    field.setCursorPosition(0)
    _press(qapp, field, Qt.Key.Key_Right)
    assert field.cursorPosition() == 1
    field.setCursorPosition(len(field.text()))
    _press(qapp, field, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is neighbor

    _focus(qapp, field)
    before = field.value()
    _press(qapp, field, Qt.Key.Key_PageUp)
    assert field.value() == before + 1
    _press(qapp, field, Qt.Key.Key_PageDown)
    assert field.value() == before

    for cls in (DoubleSpinBox, Stepper, TimeLineEdit):
        widget = cls()
        host2 = _host(qtbot)
        widget.setParent(host2)
        widget.show()
        qapp.processEvents()
        mgr.declare_surface(
            host2,
            [
                NavigationRegion(
                    layout="rows",
                    rows=[[NavigationControl(widget)]],
                )
            ],
            kind="base",
        )
        _focus(qapp, widget)
        if isinstance(widget, TimeLineEdit):
            widget.setText("10:20")
            _press(qapp, widget, Qt.Key.Key_PageUp)
            assert widget.text() == "10:21"
        elif isinstance(widget, Stepper):
            widget.setRange(0, 20)
            widget.setValue(5)
            _press(qapp, widget, Qt.Key.Key_PageUp)
            assert widget.value() > 5
        else:
            widget.setRange(0.0, 20.0)
            widget.setValue(5.0)
            _press(qapp, widget, Qt.Key.Key_PageUp)
            assert widget.value() > 5.0


def test_instances_counter_activation_and_caret(qapp, qtbot):
    counter = InstancesCounterButton()
    host = _host(qtbot)
    counter.setParent(host)
    counter.show()
    qapp.processEvents()
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(counter)]],
                edges={
                    "up": "yield",
                    "down": "yield",
                    "left": "yield",
                    "right": "yield",
                },
            )
        ],
        kind="base",
    )
    _focus(qapp, counter)
    adds: list[int] = []
    removes: list[int] = []
    counter.addClicked.connect(lambda: adds.append(1))
    counter.removeClicked.connect(lambda: removes.append(1))
    _press(qapp, counter, Qt.Key.Key_Space)
    _press(qapp, counter, Qt.Key.Key_Up)
    assert adds == [1, 1]
    _press(qapp, counter, Qt.Key.Key_Down)
    assert removes == []
    counter.set_count(2)
    counter.set_can_remove(True)
    _press(qapp, counter, Qt.Key.Key_Down)
    assert removes == [1]
    repeat = QKeyEvent(
        QEvent.Type.KeyPress,
        int(Qt.Key.Key_Space),
        Qt.KeyboardModifier.NoModifier,
        "",
        True,
    )
    _focus(qapp, counter)
    before_adds = len(adds)
    assert NavigationManager.get_instance().eventFilter(counter, repeat) is True
    assert len(adds) == before_adds


def test_timeline_idle_arrows_capability_declared_and_seeks(qapp, qtbot):
    tl = TimelineWidget()
    tl._total_frames = 50
    tl._current_index = 5
    host = _host(qtbot)
    tl.setParent(host)
    tl.resize(500, 200)
    tl.show()
    qapp.processEvents()
    from sli_ui_toolkit.ui.managers.navigation_model import _control_declaration_for

    declaration = _control_declaration_for(tl)
    assert ControlCapability.DECLARED_KEYS in declaration.capabilities
    assert declaration.idle_keys == frozenset(
        {
            int(Qt.Key.Key_Left),
            int(Qt.Key.Key_Right),
            int(Qt.Key.Key_Home),
            int(Qt.Key.Key_End),
        }
    )
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(tl)]],
                edges={
                    "up": "yield",
                    "down": "yield",
                    "left": "yield",
                    "right": "yield",
                },
            )
        ],
        kind="base",
    )
    _focus(qapp, tl)
    _press(qapp, tl, Qt.Key.Key_Right)
    assert tl._current_index == 6
    _press(qapp, tl, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    assert tl._current_index == 16
    _press(qapp, tl, Qt.Key.Key_End)
    assert tl._current_index == 49
    _press(qapp, tl, Qt.Key.Key_Home)
    assert tl._current_index == 0
    _press(qapp, tl, Qt.Key.Key_Up)
    assert tl._current_index == 0


def test_text_and_custom_line_edit_caret_capabilities(qapp, qtbot):
    text = Text("hello world", selectable=True)
    host = _host(qtbot)
    text.setParent(host)
    text.resize(260, 30)
    text.show()
    qapp.processEvents()
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(text)]],
                edges={
                    "up": "yield",
                    "down": "yield",
                    "left": "yield",
                    "right": "yield",
                },
            )
        ],
        kind="base",
    )
    _focus(qapp, text)
    _press(qapp, text, Qt.Key.Key_Right)
    _press(qapp, text, Qt.Key.Key_Right)
    assert text._sel_cursor == 2
    _press(qapp, text, Qt.Key.Key_End, Qt.KeyboardModifier.ShiftModifier)
    assert text.selectedText() == "llo world"

    edit = CustomLineEdit()
    edit.setText("ab")
    row = _FocusCell("row", host)
    row.setGeometry(10, 80, 420, 40)
    row.show()
    edit.setParent(row)
    edit.setGeometry(0, 5, 120, 30)
    neighbor = _FocusCell("neighbor", row)
    neighbor.setGeometry(160, 5, 80, 30)
    edit.show()
    neighbor.show()
    qapp.processEvents()

    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(edit), NavigationControl(neighbor)]],
            )
        ],
        kind="base",
    )
    _focus(qapp, edit)
    edit.setCursorPosition(0)
    _press(qapp, edit, Qt.Key.Key_Right)
    assert edit.cursorPosition() == 1
    edit.setCursorPosition(2)
    _press(qapp, edit, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is neighbor


def test_editable_code_canvas_page_down_scrolls_host_not_swallowed(qapp, qtbot):
    host = _host(qtbot)
    scroll = TextScrollArea("line\n" * 80, mode="code")
    scroll.setParent(host)
    scroll.resize(400, 240)
    scroll.show()
    qapp.processEvents()
    canvas = scroll.enter_edit_mode()
    qapp.processEvents()
    from sli_ui_toolkit.ui.managers.navigation_model import _control_declaration_for

    declaration = _control_declaration_for(canvas)
    assert ControlCapability.TEXT_CARET in declaration.capabilities
    assert ControlCapability.PAGE_SCROLL not in declaration.capabilities
    bar = scroll.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(0)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(canvas)]],
                edges={
                    "up": "yield",
                    "down": "yield",
                    "left": "yield",
                    "right": "yield",
                },
            )
        ],
        kind="base",
    )
    _focus(qapp, canvas)
    _press(qapp, canvas, Qt.Key.Key_PageDown)
    assert bar.value() > 0, "PageDown was swallowed instead of scrolling the host"
    assert bar.value() == min(bar.maximum(), bar.pageStep())


def test_text_engine_caret_only_while_editing_and_document_page_scroll(qapp, qtbot):
    host = _host(qtbot)
    scroll = TextScrollArea("line one\nline two\n", mode="code")
    scroll.setParent(host)
    scroll.resize(400, 240)
    scroll.show()
    qapp.processEvents()
    canvas = scroll.enter_edit_mode()
    qapp.processEvents()
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(canvas)]],
                edges={
                    "up": "yield",
                    "down": "yield",
                    "left": "yield",
                    "right": "yield",
                },
            )
        ],
        kind="base",
    )
    _focus(qapp, canvas)
    _press(qapp, canvas, Qt.Key.Key_Right)
    assert canvas._cursor == (0, 1)
    _press(qapp, canvas, Qt.Key.Key_Down)
    assert canvas._cursor == (1, 1)
    canvas.set_editing(False)
    _focus(qapp, canvas)
    before = canvas._cursor
    _press(qapp, canvas, Qt.Key.Key_Right)
    assert canvas._cursor == before

    from sli_ui_toolkit.ui.widgets.text.engine.markdown import parse_help_blocks

    doc_host = _host(qtbot)
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setParent(doc_host)
    area.resize(320, 200)
    doc = HelpDocumentBodyCore()
    area.setWidget(doc)
    area.show()
    doc.show()
    doc.set_blocks(
        parse_help_blocks(
            "# Title\n\n" + "\n\n".join(f"Paragraph {i} with some body text." for i in range(80))
        )
    )
    qapp.processEvents()
    mgr = NavigationManager.get_instance()
    control = NavigationControl(doc, capabilities={ControlCapability.PAGE_SCROLL})
    node = mgr.declare_surface(
        doc_host,
        [
            NavigationRegion(
                layout="terminal",
                id="help-document",
                rows=[[control]],
            )
        ],
        kind="base",
    )
    assert node is not None
    assert node.regions and node.regions[0].layout == "terminal"
    assert ControlCapability.PAGE_SCROLL in _effective_capabilities(control)
    bar = area.verticalScrollBar()
    bar.setValue(0)
    _focus(qapp, doc)
    _press(qapp, doc, Qt.Key.Key_PageDown)
    assert bar.value() > 0
