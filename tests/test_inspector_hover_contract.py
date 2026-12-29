"""Guard: inspector tree hover is tree-filtered and row signals stay off.

The inspector tree overlay hover must be driven by one ``_TreeHoverFilter``
per tree (tree-level ``WA_Hover``/``childAt`` hit-test), not per-row
enter/leave hover signals or dead filter comments. The controller's
Shift-held pointer pick stays independent of row hover.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QEnterEvent, QHoverEvent, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.inspector.controller import InspectorController
from sli_ui_toolkit.ui.inspector.tree import _TreeHoverFilter, _TreeNodeRow
from sli_ui_toolkit.ui.inspector.view import InspectorWindow
from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState
from sli_ui_toolkit.widgets import Button

ROOT = Path(__file__).resolve().parent.parent
TREE_PY = ROOT / "src" / "sli_ui_toolkit" / "ui" / "inspector" / "tree.py"
CONTROLLER_PY = (
    ROOT / "src" / "sli_ui_toolkit" / "ui" / "inspector" / "controller.py"
)


def _theme(app):
    tm = ThemeManager.get_instance()
    tm.register_palettes(
        {"accent": "#0078d4", "dialog.text": "#111111"},
        {"accent": "#0096ff", "dialog.text": "#dddddd"},
    )
    tm.set_theme("light", app)
    return tm


def _tree_for(row: _TreeNodeRow, page) -> QWidget:
    tree = row.parentWidget()
    while tree is not None and tree.parentWidget() is not page.content_widget:
        parent = tree.parentWidget()
        if parent is None or parent.parentWidget() is page.content_widget:
            break
        tree = parent
    assert tree is not None
    return tree


def _layout_page(win: InspectorWindow, qapp):
    layout_index = {
        name: index for index, name in enumerate(win._pages)
    }["Layout"]
    win._shell.sidebar.setCurrentRow(layout_index)
    win.show()
    qapp.processEvents()
    page = win._pages["Layout"]
    rows = page.content_widget.findChildren(_TreeNodeRow)
    tree = _tree_for(rows[0], page)
    rows.sort(key=lambda row: row.mapTo(tree, row.rect().topLeft()).y())
    return page, tree, rows


def _send_hover(tree: QWidget, pos: QPoint) -> None:
    global_pos = tree.mapToGlobal(pos)
    event = QHoverEvent(
        QEvent.Type.HoverMove,
        QPointF(pos),
        QPointF(global_pos),
        QPointF(pos),
    )
    QApplication.sendEvent(tree, event)


def _send_mouse_move(row: _TreeNodeRow, pos: QPoint) -> None:
    global_pos = row.mapToGlobal(pos)
    event = QMouseEvent(
        QMouseEvent.Type.MouseMove,
        QPointF(pos),
        QPointF(global_pos),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(row, event)


def _send_enter(row: _TreeNodeRow, pos: QPoint) -> None:
    global_pos = row.mapToGlobal(pos)
    event = QEnterEvent(QPointF(pos), QPointF(global_pos), QPointF(global_pos))
    QApplication.sendEvent(row, event)


def _row_is_hovered(row: _TreeNodeRow) -> bool:
    return any(
        ButtonState.HOVERED in row.region_states(region.id)
        for region in row.regions()
    )


def test_tree_hover_filter_is_instantiated_once_per_tree(qapp):
    win = InspectorWindow()
    a = QWidget()
    b = QWidget()
    win.set_layout_nodes((("A", a, 0), ("B", b, 0)))
    _page, tree, rows = _layout_page(win, qapp)

    assert isinstance(getattr(tree, "_hover_filter", None), _TreeHoverFilter)
    assert tree.findChildren(_TreeHoverFilter) == [tree._hover_filter]
    assert tree.testAttribute(Qt.WidgetAttribute.WA_Hover) is True
    assert tree.hasMouseTracking() is True
    assert len(rows) == 2
    assert not hasattr(rows[0], "hovered")
    assert not hasattr(rows[0], "unhovered")

    parent = QWidget()
    child = QWidget(parent)
    win.set_constructor_nodes(
        (("QWidget", parent, 0), ("QWidget", child, 1))
    )
    constructor_page = win._pages["Constructor"]
    constructor_rows = constructor_page.content_widget.findChildren(_TreeNodeRow)
    assert constructor_rows
    constructor_tree = _tree_for(constructor_rows[0], constructor_page)
    assert isinstance(
        getattr(constructor_tree, "_hover_filter", None), _TreeHoverFilter
    )
    assert constructor_tree.findChildren(_TreeHoverFilter) == [
        constructor_tree._hover_filter
    ]
    win.close()


def test_adjacent_row_hover_switch_has_no_intermediate_clear(qapp):
    win = InspectorWindow()
    a = QWidget()
    b = QWidget()
    win.set_layout_nodes((("A", a, 0), ("B", b, 0)))
    _page, tree, rows = _layout_page(win, qapp)
    row_a, row_b = rows
    pos_a = row_a.mapTo(tree, row_a.rect().center())
    pos_b = row_b.mapTo(tree, row_b.rect().center())

    hovered: list[object] = []
    cleared: list[int] = []
    win.widget_hovered.connect(hovered.append)
    win.widget_hover_cleared.connect(lambda: cleared.append(1))

    _send_hover(tree, pos_a)
    qapp.processEvents()
    assert hovered == [a]
    assert cleared == []

    _send_hover(tree, pos_a)
    qapp.processEvents()
    assert hovered == [a]

    _send_hover(tree, pos_b)
    qapp.processEvents()
    assert hovered == [a, b]
    assert cleared == []

    _send_hover(tree, QPoint(10, tree.height() + 20))
    qapp.processEvents()
    assert hovered == [a, b]
    assert cleared == []

    QApplication.sendEvent(tree, QEvent(QEvent.Type.Leave))
    qapp.processEvents()
    assert cleared == [1]

    _send_mouse_move(row_a, row_a.rect().center())
    qapp.processEvents()
    _send_mouse_move(row_b, row_b.rect().center())
    qapp.processEvents()
    assert hovered == [a, b, a, b]
    assert cleared == [1]
    win.close()


def test_single_row_hover_matches_button_hovered_state(qapp):
    win = InspectorWindow()
    a = QWidget()
    b = QWidget()
    win.set_layout_nodes((("A", a, 0), ("B", b, 0)))
    _page, tree, rows = _layout_page(win, qapp)
    row_a, row_b = rows

    hovered: list[object] = []
    cleared: list[int] = []
    win.widget_hovered.connect(hovered.append)
    win.widget_hover_cleared.connect(lambda: cleared.append(1))

    _send_hover(tree, row_a.mapTo(tree, row_a.rect().center()))
    _send_enter(row_a, row_a.rect().center())
    qapp.processEvents()
    assert _row_is_hovered(row_a)
    assert not _row_is_hovered(row_b)
    assert hovered == [a]
    assert cleared == []

    _send_hover(tree, row_b.mapTo(tree, row_b.rect().center()))
    QApplication.sendEvent(row_a, QEvent(QEvent.Type.Leave))
    _send_enter(row_b, row_b.rect().center())
    qapp.processEvents()
    assert not _row_is_hovered(row_a)
    assert _row_is_hovered(row_b)
    assert hovered == [a, b]
    assert cleared == []
    win.close()


def test_shift_pick_keeps_global_pointer_pick_and_does_not_clobber_row_hover(
    qapp, monkeypatch
):
    import sli_ui_toolkit.ui.inspector.controller as controller_module

    host = QWidget()
    layout = QVBoxLayout(host)
    first = Button(text="first")
    second = Button(text="second")
    layout.addWidget(first)
    layout.addWidget(second)
    host.show()
    qapp.processEvents()

    win = InspectorWindow()
    win.set_layout_nodes((("Button", first, 0), ("Button", second, 0)))
    _page, tree, rows = _layout_page(win, qapp)
    row_first, row_second = rows
    pos_first = row_first.mapTo(tree, row_first.rect().center())
    cursor = [first.mapToGlobal(first.rect().center())]
    monkeypatch.setattr(
        controller_module,
        "QCursor",
        SimpleNamespace(pos=lambda: cursor[0]),
    )

    ctrl = InspectorController(qapp, win, _theme(qapp))
    hovered: list[object] = []
    win.widget_hovered.connect(hovered.append)
    try:
        _send_hover(tree, pos_first)
        qapp.processEvents()
        assert hovered == [first]
        assert ctrl._hover_widget is first

        cursor[0] = first.mapToGlobal(first.rect().center())
        shift_press = QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_Shift,
            Qt.KeyboardModifier.ShiftModifier,
        )
        ctrl._handle_key_press(shift_press)
        assert ctrl._shift_held is True
        assert ctrl._hover_timer.isActive()
        assert ctrl._hover_widget is first

        row_tree_center = tree.mapToGlobal(pos_first)
        cursor[0] = row_tree_center
        ctrl._poll_hover()
        assert ctrl._hover_widget is first

        cursor[0] = second.mapToGlobal(second.rect().center())
        ctrl._poll_hover()
        assert ctrl._hover_widget is second

        shift_release = QKeyEvent(
            QEvent.Type.KeyRelease,
            Qt.Key.Key_Shift,
            Qt.KeyboardModifier.NoModifier,
        )
        ctrl._handle_key_release(shift_release)
        assert ctrl._shift_held is False
        assert not ctrl._hover_timer.isActive()
        assert ctrl._hover_widget is None
    finally:
        ctrl.shutdown()
        win.close()


def _call_attr_names(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for sub in ast.walk(node):
        if (
            isinstance(sub, ast.Call)
            and isinstance(sub.func, ast.Attribute)
        ):
            names.add(sub.func.attr)
    return names


def _method(node: ast.ClassDef, name: str) -> ast.FunctionDef:
    for item in node.body:
        if isinstance(item, ast.FunctionDef) and item.name == name:
            return item
    raise AssertionError(f"missing method {name} on {node.name}")


def test_inspector_tree_hover_has_no_row_signal_wiring(qapp):
    source = TREE_PY.read_text(encoding="utf-8")
    module = ast.parse(source, filename=str(TREE_PY))
    classes = {
        node.name: node
        for node in module.body
        if isinstance(node, ast.ClassDef)
    }
    row_class = classes["_TreeNodeRow"]
    for item in row_class.body:
        if isinstance(item, (ast.Assign, ast.AnnAssign)):
            targets = item.targets if isinstance(item, ast.Assign) else [item.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    assert target.id not in {"hovered", "unhovered"}
        if isinstance(item, ast.FunctionDef):
            assert item.name not in {"enterEvent", "leaveEvent"}

    for node in ast.walk(module):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute) or not isinstance(
            func.value, ast.Attribute
        ):
            continue
        signal_name = func.value.attr
        assert not (
            signal_name in {"hovered", "unhovered"}
            and func.attr in {"connect", "emit"}
        ), f"row hover signal wiring reintroduced: {signal_name}.{func.attr}"

    mixin = classes["_PaneTreeMixin"]
    for method_name in ("build_tree", "_render_tree"):
        method = _method(mixin, method_name)
        calls = [
            sub
            for sub in ast.walk(method)
            if isinstance(sub, ast.Call)
            and isinstance(sub.func, ast.Name)
            and sub.func.id == "_TreeHoverFilter"
        ]
        assert calls, f"{method_name} must instantiate _TreeHoverFilter"

    filter_class = classes["_TreeHoverFilter"]
    init = _method(filter_class, "__init__")
    attrs = _call_attr_names(init)
    assert "installEventFilter" in attrs
    assert "setMouseTracking" in attrs
    assert "setAttribute" in attrs
    assert "WA_Hover" in ast.unparse(init)

    forbidden_comments = (
        "filter kept for debug only",
        "Button per-row",
        "per-row enter",
        "hovered/unhovered",
        "compat, unused",
        "unused for overlay",
        "# container._hover_filter = _TreeHoverFilter",
        "# tree._hover_filter = _TreeHoverFilter",
    )
    for phrase in forbidden_comments:
        assert phrase not in source, f"dead hover-filter comment returned: {phrase}"


def test_controller_keeps_shift_pointer_pick():
    source = CONTROLLER_PY.read_text(encoding="utf-8")
    module = ast.parse(source, filename=str(CONTROLLER_PY))
    classes = {
        node.name: node
        for node in module.body
        if isinstance(node, ast.ClassDef)
    }
    controller = classes["InspectorController"]
    poll = _method(controller, "_poll_hover")
    poll_source = ast.unparse(poll)
    assert "QCursor.pos()" in poll_source
    assert "widgetAt" in poll_source
    key_press = _method(controller, "_handle_key_press")
    key_source = ast.unparse(key_press)
    assert "_hover_timer.start()" in key_source
    assert "Key_Shift" in key_source
