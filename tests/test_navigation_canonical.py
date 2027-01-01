"""Canonical navigation model contract tests (layers -> regions -> controls)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import inspect

import pytest
import shiboken6
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit import managers as public_managers
from sli_ui_toolkit import widgets as public_widgets
from sli_ui_toolkit.managers import (
    ControlCapability,
    NavigationControl,
    NavigationManager,
    NavigationNode,
    NavigationRegion,
    declare_control_capabilities,
)
from sli_ui_toolkit.widgets import ComboBox, CustomLineEdit, SpinBox, TimeLineEdit


class _Cell(QWidget):
    """Focusable leaf that records any native keyPressEvent delivery."""

    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.key_presses: list[int] = []
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        self.key_presses.append(int(event.key()))
        event.ignore()


class _ValueCell(_Cell):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(label, parent)
        self.events: list[object] = []

    def beginEdit(self) -> None:  # noqa: N802
        self.events.append("begin")

    def commitEdit(self) -> None:  # noqa: N802
        self.events.append("commit")

    def revertEdit(self) -> None:  # noqa: N802
        self.events.append("revert")

    def adjust(self, direction: str) -> None:
        self.events.append(("adjust", direction))


def _show_host(qapp, qtbot, width: int = 640, height: int = 460) -> QWidget:
    host = QWidget()
    host.resize(width, height)
    qtbot.addWidget(host)
    host.show()
    QApplication.setActiveWindow(host)
    qapp.processEvents()
    return host


def _cell(
    host: QWidget,
    label: str,
    x: int = 10,
    y: int = 10,
    *,
    cls: type[_Cell] = _Cell,
) -> _Cell:
    widget = cls(label, host)
    widget.setGeometry(x, y, 80, 28)
    widget.show()
    return widget


def _focus(qapp, widget: QWidget) -> None:
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is widget


def _press(qapp, key) -> None:
    focused = QApplication.focusWidget()
    assert focused is not None
    QTest.keyClick(focused, key)
    qapp.processEvents()


@pytest.fixture(autouse=True)
def _isolate_canonical(qapp, navigation_manager_reset):
    mgr = navigation_manager_reset
    while mgr.pop_layer():
        pass
    yield mgr
    while mgr.pop_layer():
        pass
    mgr._control_edit_states.clear()
    qapp.processEvents()


def _rows(*row_controls: tuple[NavigationControl, ...]) -> NavigationRegion:
    return NavigationRegion(layout="rows", rows=[list(row) for row in row_controls])


def test_public_canonical_api(qapp, qtbot):
    for name in (
        "ControlCapability",
        "NavigationControl",
        "NavigationNode",
        "NavigationRegion",
        "declare_control_capabilities",
    ):
        assert getattr(public_managers, name) is globals()[name]
        assert name in public_managers.__all__
        assert name in public_widgets.__all__
        assert getattr(public_widgets, name) is globals()[name]
    assert {cap.value for cap in ControlCapability} == {
        "activation",
        "value-edit",
        "text-caret",
        "selection-cursor",
        "drill-in",
        "declared-keys",
        "page-scroll",
    }
    for method in ("declare_surface", "push_layer", "pop_layer"):
        assert callable(getattr(NavigationManager, method))
    for prop in ("layers", "top_layer"):
        assert isinstance(getattr(NavigationManager, prop), property)

    host = _show_host(qapp, qtbot)
    cell = _cell(host, "c")
    with pytest.raises(ValueError):
        NavigationNode(cell, "unknown")
    with pytest.raises(ValueError):
        NavigationRegion(layout="unknown")
    with pytest.raises(TypeError):
        NavigationControl("not-a-widget")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        NavigationControl(cell, idle_keys={int(Qt.Key.Key_Up)})
    with pytest.raises(ValueError):
        NavigationControl(
            cell,
            capabilities={ControlCapability.DECLARED_KEYS},
            idle_keys={int(Qt.Key.Key_Up)},
        )
    assert NavigationControl(
        cell,
        capabilities={ControlCapability.DECLARED_KEYS},
        idle_keys={int(Qt.Key.Key_Up)},
        allow_up_down=True,
    ).idle_keys == frozenset({int(Qt.Key.Key_Up)})
    class _Stub:
        pass

    with pytest.raises(ValueError):
        declare_control_capabilities(
            _Stub,
            capabilities={ControlCapability.DECLARED_KEYS},
            idle_keys={Qt.Key.Key_Down},
        )
    declare_control_capabilities(
        _Stub,
        capabilities={ControlCapability.DECLARED_KEYS},
        idle_keys={Qt.Key.Key_Down},
        allow_up_down=True,
    )
    with pytest.raises(TypeError):
        declare_control_capabilities(host)  # type: ignore[arg-type]

    mgr = NavigationManager.get_instance()
    layer = NavigationNode(host, kind="popup", name="bridge")
    assert mgr.push_layer(layer) is layer
    assert mgr.layers == (layer,)
    assert mgr.top_layer is layer
    assert mgr.pop_layer() is True
    assert mgr.layers == ()
    assert mgr.top_layer is None
    for legacy in (
        "navigation_layers",
        "top_navigation_layer",
        "push_navigation_layer",
        "pop_navigation_layer",
        "register",
        "unregister",
        "declare_graph",
        "should_intercept",
        "focus_section_for_owner",
    ):
        assert not hasattr(mgr, legacy), f"legacy manager seam still exposed: {legacy}"


def test_canonical_api_signatures_do_not_expose_legacy_seams():
    forbidden = {"section", "extra_keys", "navigate", "modal", "rows", "saved_focus"}
    declare_params = set(inspect.signature(NavigationManager.declare_surface).parameters)
    push_params = set(inspect.signature(NavigationManager.push_layer).parameters)
    pop_params = set(inspect.signature(NavigationManager.pop_layer).parameters)
    assert declare_params == {
        "self",
        "owner",
        "regions",
        "kind",
        "opener",
        "on_close",
        "alive_check",
    }
    assert push_params == {
        "self",
        "node_or_owner",
        "regions",
        "kind",
        "opener",
        "on_close",
        "alive_check",
    }
    assert pop_params == {"self", "node_or_owner"}
    assert not (declare_params | push_params | pop_params) & forbidden
    cap_params = set(inspect.signature(declare_control_capabilities).parameters)
    assert cap_params == {
        "widget_class",
        "capabilities",
        "idle_keys",
        "allow_up_down",
    }


def test_rows_region_navigation_needs_no_widget_keypress(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    a = _cell(host, "a", 10, 10)
    b = _cell(host, "b", 110, 10)
    c = _cell(host, "c", 10, 50)
    d = _cell(host, "d", 110, 50)
    region = NavigationRegion(
        layout="rows",
        rows=[
            [NavigationControl(a), NavigationControl(b)],
            [NavigationControl(c), NavigationControl(d)],
        ],
    )
    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(host, [region])
    assert node.kind == "base"
    assert node.parent is None
    assert mgr.layers == (node,)
    assert mgr.top_layer is node

    _focus(qapp, a)
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is b
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is d
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is c
    _press(qapp, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is a
    _press(qapp, Qt.Key.Key_End)
    assert QApplication.focusWidget() is c
    _press(qapp, Qt.Key.Key_Home)
    assert QApplication.focusWidget() is a
    _press(qapp, Qt.Key.Key_Right)
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is b
    assert all(not cell.key_presses for cell in (a, b, c, d))


def test_grid_layout_skips_empty_rows_and_destroyed_controls(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    a = _cell(host, "a", 10, 10)
    b = _cell(host, "b", 110, 10)
    c = _cell(host, "c", 10, 90)
    d = _cell(host, "d", 110, 90)
    region = NavigationRegion(
        layout="grid",
        rows=[
            [NavigationControl(a), NavigationControl(b)],
            [],
            [NavigationControl(c), NavigationControl(d)],
        ],
    )
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(host, [region])
    _focus(qapp, a)
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is c
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is d
    _press(qapp, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is b
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is a

    c.deleteLater()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    assert not shiboken6.isValid(c)
    _focus(qapp, a)
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is a, (
        "after c is destroyed only d remains in the next row; d is off-band "
        "from a, so strict band consumes without a declared-row fallback"
    )
    _focus(qapp, d)
    _press(qapp, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is b


def test_side_column_edges_and_yield_policy(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    rail0 = _cell(host, "rail0", 10, 10)
    rail1 = _cell(host, "rail1", 10, 50)
    content0 = _cell(host, "content0", 120, 10)
    content1 = _cell(host, "content1", 220, 10)
    rail = NavigationRegion(
        layout="side-column",
        id="rail",
        rows=[[NavigationControl(rail0)], [NavigationControl(rail1)]],
        edges={"right": "content", "left": "yield"},
    )
    content = NavigationRegion(
        layout="rows",
        id="content",
        rows=[[NavigationControl(content0), NavigationControl(content1)]],
        edges={"left": "rail"},
    )
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(host, [rail, content])
    _focus(qapp, rail0)
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is rail1
    _press(qapp, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is rail0
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is rail0
    assert rail0.key_presses == [int(Qt.Key.Key_Left)]
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is content0
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is content1
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is content0
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is rail0


def test_terminal_region_page_scroll_and_arrow_walk(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    doc = _cell(host, "doc", 10, 10)
    other = _cell(host, "other", 10, 60)
    page_events: list[str] = []
    doc_control = NavigationControl(
        doc,
        capabilities={ControlCapability.PAGE_SCROLL},
        on_page_scroll=page_events.append,
    )
    region = NavigationRegion(
        layout="terminal",
        rows=[[doc_control], [NavigationControl(other)]],
    )
    NavigationManager.get_instance().declare_surface(host, [region])
    _focus(qapp, doc)
    for key, command in (
        (Qt.Key.Key_PageDown, "page-down"),
        (Qt.Key.Key_PageUp, "page-up"),
        (Qt.Key.Key_Home, "home"),
        (Qt.Key.Key_End, "end"),
    ):
        _press(qapp, key)
        assert QApplication.focusWidget() is doc
        assert page_events[-1] == command
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is other
    assert page_events == ["page-down", "page-up", "home", "end"]
    assert doc.key_presses == []


def test_activation_capability_and_auto_repeat_suppression(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    cell = _cell(host, "act", 10, 10)
    triggered: list[str] = []
    control = NavigationControl(
        cell,
        capabilities={ControlCapability.ACTIVATION},
        on_activate=lambda: triggered.append("fired"),
    )
    NavigationManager.get_instance().declare_surface(host, [_rows((control,))])
    _focus(qapp, cell)
    _press(qapp, Qt.Key.Key_Space)
    assert triggered == ["fired"]
    _press(qapp, Qt.Key.Key_Return)
    assert triggered == ["fired", "fired"]
    _press(qapp, Qt.Key.Key_Enter)
    assert len(triggered) == 3
    event = QKeyEvent(
        QEvent.Type.KeyPress,
        int(Qt.Key.Key_Space),
        Qt.KeyboardModifier.NoModifier,
        "",
        True,
    )
    mgr = NavigationManager.get_instance()
    assert mgr.eventFilter(cell, event) is True
    assert len(triggered) == 3
    assert cell.key_presses == []


def test_space_types_in_text_caret_control_not_activation(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    edit = CustomLineEdit()
    edit.setGeometry(10, 10, 240, 32)
    edit.setParent(host)
    edit.show()
    button = _cell(host, "act", 10, 60)
    activated: list[str] = []
    qapp.processEvents()

    NavigationManager.get_instance().declare_surface(
        host,
        [
            _rows(
                (
                    NavigationControl(edit),
                    NavigationControl(
                        button,
                        capabilities={ControlCapability.ACTIVATION},
                        on_activate=lambda: activated.append("fired"),
                    ),
                )
            )
        ],
        kind="base",
    )
    _focus(qapp, edit)
    QTest.keyClicks(edit, "h a")
    qapp.processEvents()
    assert edit.text() == "h a"
    returned: list[bool] = []
    edit.returnPressed.connect(lambda: returned.append(True))
    _press(qapp, Qt.Key.Key_Return)
    assert returned == [True]

    _focus(qapp, button)
    _press(qapp, Qt.Key.Key_Space)
    assert activated == ["fired"]

    spin = SpinBox(host)
    spin.setGeometry(10, 100, 120, 32)
    spin.show()
    time_edit = TimeLineEdit("00:05", host)
    time_edit.setGeometry(150, 100, 120, 32)
    time_edit.show()
    combo = ComboBox(host)
    combo.setGeometry(10, 150, 180, 32)
    combo.addItems(["one", "two"])
    combo.show()
    qapp.processEvents()
    NavigationManager.get_instance().declare_surface(
        host,
        [
            _rows(
                (
                    NavigationControl(spin),
                    NavigationControl(time_edit),
                    NavigationControl(combo),
                )
            )
        ],
        kind="base",
    )
    mgr = NavigationManager.get_instance()
    for field in (spin, time_edit):
        _focus(qapp, field)
        event = QKeyEvent(
            QEvent.Type.KeyPress,
            int(Qt.Key.Key_Space),
            Qt.KeyboardModifier.NoModifier,
            " ",
        )
        assert mgr.eventFilter(field, event) is False
    _focus(qapp, combo)
    _press(qapp, Qt.Key.Key_Space)
    assert combo._expanded is True


def test_value_edit_capability_state_machine(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    value = _cell(host, "value", 10, 10, cls=_ValueCell)
    other = _cell(host, "other", 10, 60)
    control = NavigationControl(value, capabilities={ControlCapability.VALUE_EDIT})
    NavigationManager.get_instance().declare_surface(
        host, [_rows((control,), (NavigationControl(other),))]
    )
    _focus(qapp, value)
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is other
    assert value.events == []
    _focus(qapp, value)
    _press(qapp, Qt.Key.Key_Return)
    assert value.events == ["begin"]
    _press(qapp, Qt.Key.Key_Down)
    _press(qapp, Qt.Key.Key_Left)
    _press(qapp, Qt.Key.Key_Up)
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is value
    assert value.events == [
        "begin",
        ("adjust", "down"),
        ("adjust", "left"),
        ("adjust", "up"),
        ("adjust", "right"),
    ]
    _press(qapp, Qt.Key.Key_Return)
    assert value.events[-1] == "commit"
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is other
    _focus(qapp, value)
    _press(qapp, Qt.Key.Key_Return)
    _press(qapp, Qt.Key.Key_Escape)
    assert value.events[-2:] == ["begin", "revert"]
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is other


def test_escape_reverts_value_edit_before_layer_pop(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    base = _cell(host, "base", 10, 10)
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(host, [_rows((NavigationControl(base),))])
    _focus(qapp, base)
    popup = QWidget(host)
    popup.setGeometry(150, 10, 180, 80)
    value = _cell(popup, "value", 10, 10, cls=_ValueCell)
    popup.show()
    qapp.processEvents()
    closed: list[str] = []
    control = NavigationControl(value, capabilities={ControlCapability.VALUE_EDIT})
    mgr.push_layer(
        popup,
        kind="popup",
        regions=[_rows((control,))],
        on_close=lambda: closed.append("closed"),
    )
    assert QApplication.focusWidget() is value
    _press(qapp, Qt.Key.Key_Return)
    assert value.events[-1] == "begin"
    _press(qapp, Qt.Key.Key_Escape)
    assert value.events[-1] == "revert"
    assert mgr.top_layer is not None and mgr.top_layer.owner is popup
    _press(qapp, Qt.Key.Key_Escape)
    assert closed == ["closed"]
    assert mgr.top_layer is not None
    assert mgr.top_layer.kind == "base"
    assert mgr.layers == (mgr.top_layer,)
    assert QApplication.focusWidget() is base


def test_caret_capability_delegates_and_yields_at_boundary(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    editor = _cell(host, "editor", 10, 10)
    neighbor = _cell(host, "neighbor", 110, 10)
    caret_calls: list[int] = []
    caret_control = NavigationControl(
        editor,
        capabilities={ControlCapability.TEXT_CARET},
        on_caret=lambda key: (caret_calls.append(int(key)), key == int(Qt.Key.Key_Left))[1],
    )
    NavigationManager.get_instance().declare_surface(
        host,
        [_rows((caret_control, NavigationControl(neighbor)))],
    )
    _focus(qapp, editor)
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is editor
    assert caret_calls[-1] == int(Qt.Key.Key_Left)
    _press(qapp, Qt.Key.Key_Right)
    assert caret_calls[-1] == int(Qt.Key.Key_Right)
    assert QApplication.focusWidget() is neighbor
    assert editor.key_presses == []

    class _MethodCaret(_Cell):
        def navigation_caret_command(self, key: int) -> bool:
            self.key_presses.append(int(key))
            return True

    host2 = _show_host(qapp, qtbot)
    method_cell = _MethodCaret("method", host2)
    method_cell.setGeometry(10, 10, 80, 28)
    method_cell.show()
    NavigationManager.get_instance().declare_surface(
        host2,
        [_rows((NavigationControl(method_cell, capabilities={ControlCapability.TEXT_CARET}),))],
    )
    _focus(qapp, method_cell)
    _press(qapp, Qt.Key.Key_Left)
    assert method_cell.key_presses == [int(Qt.Key.Key_Left)]


def test_idle_arrows_capability_and_class_registry(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    idle = _cell(host, "idle", 10, 10)
    below = _cell(host, "below", 10, 60)
    idle_events: list[int] = []
    control = NavigationControl(
        idle,
        capabilities={ControlCapability.DECLARED_KEYS},
        idle_keys={Qt.Key.Key_Left, Qt.Key.Key_Right},
        on_idle_key=lambda key: idle_events.append(int(key)),
    )
    NavigationManager.get_instance().declare_surface(
        host, [_rows((control,), (NavigationControl(below),))]
    )
    _focus(qapp, idle)
    _press(qapp, Qt.Key.Key_Left)
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is idle
    assert idle_events == [int(Qt.Key.Key_Left), int(Qt.Key.Key_Right)]
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is below
    assert idle_events == [int(Qt.Key.Key_Left), int(Qt.Key.Key_Right)]

    class _TimelineStub(_Cell):
        def __init__(self, label: str, parent: QWidget | None = None) -> None:
            super().__init__(label, parent)
            self.idle_hits: list[int] = []

        def handle_idle_key(self, key: int) -> None:
            self.idle_hits.append(int(key))

    declare_control_capabilities(
        _TimelineStub,
        capabilities={ControlCapability.DECLARED_KEYS},
        idle_keys={Qt.Key.Key_Left, Qt.Key.Key_Right},
    )
    host2 = _show_host(qapp, qtbot)
    timeline = _TimelineStub("timeline", host2)
    timeline.setGeometry(10, 10, 80, 28)
    timeline.show()
    NavigationManager.get_instance().declare_surface(
        host2, [_rows((NavigationControl(timeline),))]
    )
    _focus(qapp, timeline)
    _press(qapp, Qt.Key.Key_Right)
    assert timeline.idle_hits == [int(Qt.Key.Key_Right)]
    assert timeline.key_presses == []


def test_layer_stack_top_only_dispatch_escape_and_focus_restore(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    base0 = _cell(host, "base0", 10, 10)
    base1 = _cell(host, "base1", 110, 10)
    mgr = NavigationManager.get_instance()
    base_node = mgr.declare_surface(
        host, [_rows((NavigationControl(base0), NavigationControl(base1)))]
    )
    _focus(qapp, base0)

    popup = QWidget(host)
    popup.setGeometry(150, 120, 240, 120)
    p0 = _cell(popup, "p0", 10, 10)
    p1 = _cell(popup, "p1", 110, 10)
    popup.show()
    qapp.processEvents()
    closed: list[str] = []
    popup_node = mgr.push_layer(
        popup,
        kind="popup",
        regions=[_rows((NavigationControl(p0), NavigationControl(p1)))],
        on_close=lambda: closed.append("popup"),
    )
    assert mgr.layers == (base_node, popup_node)
    assert mgr.top_layer is popup_node
    assert popup_node.parent is base_node
    assert popup_node.opener is base0
    assert QApplication.focusWidget() is p0
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is p1
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is p1
    assert base0.key_presses == [] and base1.key_presses == []
    assert p0.key_presses == [] and p1.key_presses == []
    _press(qapp, Qt.Key.Key_Escape)
    assert closed == ["popup"]
    assert mgr.layers == (base_node,)
    assert mgr.top_layer is base_node
    assert QApplication.focusWidget() is base0

    flyout = QWidget(host)
    flyout.setGeometry(320, 20, 160, 80)
    f0 = _cell(flyout, "f0", 10, 10)
    flyout.show()
    menu = QWidget(host)
    menu.setGeometry(320, 140, 200, 120)
    m0 = _cell(menu, "m0", 10, 10)
    m1 = _cell(menu, "m1", 110, 10)
    menu.show()
    qapp.processEvents()
    flyout_node = mgr.push_layer(
        flyout,
        kind="flyout",
        regions=[_rows((NavigationControl(f0),))],
    )
    assert QApplication.focusWidget() is f0
    menu_closed: list[str] = []
    menu_node = mgr.push_layer(
        menu,
        kind="menu",
        regions=[_rows((NavigationControl(m0), NavigationControl(m1)))],
        on_close=lambda: menu_closed.append("menu"),
    )
    assert menu_node.opener is f0
    assert mgr.layers == (base_node, flyout_node, menu_node)
    assert mgr.top_layer is menu_node
    assert QApplication.focusWidget() is m0
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is m1
    _press(qapp, Qt.Key.Key_Escape)
    assert menu_closed == ["menu"]
    assert mgr.top_layer is flyout_node
    assert QApplication.focusWidget() is f0
    _press(qapp, Qt.Key.Key_Escape)
    assert mgr.top_layer is base_node
    assert QApplication.focusWidget() is base0
    assert base0.key_presses == [] and f0.key_presses == [] and m0.key_presses == []


def test_layer_kinds_modal_policy_and_modal_in_base(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    base0 = _cell(host, "base0", 10, 10)
    base1 = _cell(host, "base1", 110, 10)
    mgr = NavigationManager.get_instance()
    base_node = mgr.declare_surface(
        host, [_rows((NavigationControl(base0), NavigationControl(base1)))]
    )
    _focus(qapp, base0)
    for kind in ("popup", "flyout", "menu", "combo"):
        owner = QWidget(host)
        owner.setGeometry(200, 20, 160, 80)
        cell = _cell(owner, f"k-{kind}", 10, 10)
        owner.show()
        qapp.processEvents()
        node = mgr.push_layer(
            owner, kind=kind, regions=[_rows((NavigationControl(cell),))]
        )
        assert node.kind == kind
        assert mgr.top_layer is node
        _press(qapp, Qt.Key.Key_Escape)
        assert mgr.top_layer is base_node
        assert QApplication.focusWidget() is base0

    modal = QWidget(host)
    modal.setGeometry(200, 140, 180, 100)
    m0 = _cell(modal, "m0", 10, 10)
    m1 = _cell(modal, "m1", 100, 10)
    modal.show()
    qapp.processEvents()
    modal_node = mgr.push_layer(
        modal,
        kind="modal",
        regions=[_rows((NavigationControl(m0), NavigationControl(m1)))],
    )
    assert QApplication.focusWidget() is m0
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is m1
    _press(qapp, Qt.Key.Key_Escape)
    assert mgr.top_layer is modal_node
    assert QApplication.focusWidget() is m1
    base0.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is m1
    assert base0.key_presses == []
    assert mgr.pop_layer(modal_node) is True
    assert mgr.top_layer is base_node
    assert mgr.pop_layer() is True
    assert mgr.layers == ()
    assert mgr.pop_layer() is False


def test_edge_consume_wrap_and_opener_policies(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    a = _cell(host, "a", 10, 10)
    b = _cell(host, "b", 110, 10)
    mgr = NavigationManager.get_instance()
    base = mgr.declare_surface(
        host, [_rows((NavigationControl(a), NavigationControl(b)))]
    )
    _focus(qapp, b)
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is b
    assert b.key_presses == []

    popup = QWidget(host)
    popup.setGeometry(150, 100, 300, 120)
    p0 = _cell(popup, "p0", 10, 10)
    p1 = _cell(popup, "p1", 110, 10)
    wrap = _cell(popup, "wrap", 210, 10)
    popup.show()
    qapp.processEvents()
    popup_node = mgr.push_layer(
        popup,
        kind="popup",
        regions=[
            NavigationRegion(
                layout="rows",
                rows=[
                    [NavigationControl(p0), NavigationControl(p1)],
                    [NavigationControl(wrap)],
                ],
                edges={"down": "wrap", "left": "opener"},
            )
        ],
    )
    assert QApplication.focusWidget() is p0
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is wrap
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is p1
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is p0
    _press(qapp, Qt.Key.Key_Left)
    assert mgr.top_layer is base
    assert popup_node not in mgr.layers
    assert QApplication.focusWidget() is b

    popup2 = QWidget(host)
    popup2.setGeometry(150, 240, 300, 120)
    y0 = _cell(popup2, "y0", 10, 10)
    y1 = _cell(popup2, "y1", 110, 10)
    popup2.show()
    qapp.processEvents()
    mgr.push_layer(
        popup2,
        kind="combo",
        regions=[
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(y0), NavigationControl(y1)]],
                edges={"right": "yield"},
            )
        ],
    )
    assert QApplication.focusWidget() is y0
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is y1
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is y1
    assert y1.key_presses == [int(Qt.Key.Key_Right)]
    _press(qapp, Qt.Key.Key_Escape)
    assert mgr.top_layer is base


def test_tab_and_backtab_policy_by_kind(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    b0 = _cell(host, "b0", 10, 10)
    b1 = _cell(host, "b1", 110, 10)
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(host, [_rows((NavigationControl(b0), NavigationControl(b1)))])
    _focus(qapp, b0)
    _press(qapp, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is b1
    _press(qapp, Qt.Key.Key_Backtab)
    assert QApplication.focusWidget() is b0

    popup = QWidget(host)
    popup.setGeometry(150, 100, 360, 120)
    p0 = _cell(popup, "p0", 10, 10)
    p1 = _cell(popup, "p1", 110, 10)
    p2 = _cell(popup, "p2", 210, 10)
    disabled = _cell(popup, "disabled", 10, 50)
    disabled.setEnabled(False)
    hidden = _cell(popup, "hidden", 110, 50)
    hidden.hide()
    popup.show()
    qapp.processEvents()
    mgr.push_layer(
        popup,
        kind="popup",
        regions=[
            _rows(
                (NavigationControl(p0), NavigationControl(p1)),
                (NavigationControl(p2),),
            )
        ],
    )
    enabled = {p0, p1, p2}
    _focus(qapp, p0)
    _press(qapp, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is p1
    _press(qapp, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is p2
    _press(qapp, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is p0
    _press(qapp, Qt.Key.Key_Backtab)
    assert QApplication.focusWidget() is p2
    assert QApplication.focusWidget() in enabled
    assert all(not cell.key_presses for cell in (b0, b1, p0, p1, p2))


def test_stale_pruning_idempotent_push_and_redeclare(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    a = _cell(host, "a", 10, 10)
    b = _cell(host, "b", 10, 60)
    mgr = NavigationManager.get_instance()
    base = mgr.declare_surface(
        host, [_rows((NavigationControl(a),), (NavigationControl(b),))]
    )
    _focus(qapp, a)
    popup = QWidget(host)
    popup.setGeometry(180, 20, 160, 80)
    p0 = _cell(popup, "p0", 10, 10)
    popup.show()
    qapp.processEvents()
    alive = {"ok": True}
    popup_node = mgr.push_layer(
        popup,
        kind="popup",
        regions=[_rows((NavigationControl(p0),))],
        alive_check=lambda: alive["ok"],
    )
    assert mgr.push_layer(popup, kind="popup") is popup_node
    assert len(mgr.layers) == 2
    alive["ok"] = False
    assert mgr.top_layer is base
    assert mgr.layers == (base,)
    assert QApplication.focusWidget() is a

    popup2 = QWidget(host)
    popup2.setGeometry(180, 140, 160, 80)
    q0 = _cell(popup2, "q0", 10, 10)
    popup2.show()
    qapp.processEvents()
    mgr.push_layer(popup2, kind="popup", regions=[_rows((NavigationControl(q0),))])
    popup2.hide()
    qapp.processEvents()
    assert mgr.top_layer is base
    assert mgr.layers == (base,)
    assert QApplication.focusWidget() is a

    popup3 = QWidget(host)
    popup3.setGeometry(180, 260, 160, 80)
    r0 = _cell(popup3, "r0", 10, 10)
    popup3.show()
    qapp.processEvents()
    mgr.push_layer(popup3, kind="combo", regions=[_rows((NavigationControl(r0),))])
    popup3.deleteLater()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    assert not shiboken6.isValid(popup3)
    assert mgr.top_layer is base
    assert mgr.layers == (base,)
    assert mgr.pop_layer(base) is True
    assert mgr.layers == ()

    base2 = mgr.declare_surface(
        host, [_rows((NavigationControl(a),), (NavigationControl(b),))]
    )
    replaced = mgr.declare_surface(
        host, [_rows((NavigationControl(b),), (NavigationControl(a),))]
    )
    assert replaced is not base2
    assert mgr.layers == (replaced,)
    _focus(qapp, b)
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is b, (
        "redeclared rows are same-y: Down has no strict-band vertical target"
    )
    _press(qapp, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is a, (
        "the replaced surface still navigates by strict-band geometry"
    )
