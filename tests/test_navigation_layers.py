"""Canonical navigation layer stack: top-layer ownership, focus and pruning."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import shiboken6
from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.managers import (
    NavigationControl,
    NavigationManager,
    NavigationNode,
    NavigationRegion,
)


class _SpyCell(QWidget):
    """Focusable leaf that records keyPressEvent deliveries."""

    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.key_presses: list[int] = []
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        self.key_presses.append(int(event.key()))
        event.ignore()


def _rows(*cells) -> NavigationRegion:
    return NavigationRegion(
        layout="rows",
        rows=[[NavigationControl(cell)] for cell in cells],
    )


def _grid(rows_of_cells) -> NavigationRegion:
    return NavigationRegion(
        layout="grid",
        rows=[
            [NavigationControl(cell) for cell in row] for row in rows_of_cells
        ],
    )


def _show_host(qapp, qtbot, width: int = 520, height: int = 420) -> QWidget:
    host = QWidget()
    host.resize(width, height)
    qtbot.addWidget(host)
    host.show()
    QApplication.setActiveWindow(host)
    qapp.processEvents()
    return host


def _focus(qapp, widget: QWidget) -> None:
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is widget


def _press(qapp, key) -> None:
    focused = QApplication.focusWidget()
    assert focused is not None, "test setup: nothing has focus"
    QTest.keyClick(focused, key)
    qapp.processEvents()


def _base_stack(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    base = [_SpyCell(f"b{i}", host) for i in range(3)]
    for i, cell in enumerate(base):
        cell.setGeometry(20, 20 + i * 44, 90, 30)
        cell.show()
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(host, [_rows(*base)], kind="base")
    QApplication.processEvents()
    return host, mgr, base


def _popup_grid(qapp, host, prefix: str = "p"):
    popup = QWidget(host)
    popup.setGeometry(180, 80, 240, 130)
    row0 = QWidget(popup)
    row0.setGeometry(0, 0, 240, 60)
    row1 = QWidget(popup)
    row1.setGeometry(0, 62, 240, 60)
    cells = {}
    for row_name, row, y in (("0", row0, 8), ("1", row1, 8)):
        for col_name, x in (("0", 12), ("1", 126)):
            label = f"{prefix}{row_name}{col_name}"
            cell = _SpyCell(label, row)
            cell.setGeometry(x, y, 86, 32)
            cell.show()
            cells[label] = cell
    for widget in (popup, row0, row1):
        widget.show()
    QApplication.processEvents()
    return popup, row0, row1, cells


def _single_row_layer(qapp, host, prefix: str, count: int = 2, *, y: int = 0):
    owner = QWidget(host)
    owner.setGeometry(220, 240 + y, 240, 70)
    row = QWidget(owner)
    row.setGeometry(0, 0, 240, 50)
    cells = []
    for i in range(count):
        cell = _SpyCell(f"{prefix}{i}", row)
        cell.setGeometry(12 + i * 110, 8, 88, 32)
        cell.show()
        cells.append(cell)
    owner.show()
    row.show()
    QApplication.processEvents()
    return owner, row, cells


def test_popup_layer_owns_arrows_tab_and_escape_restores_opener(qapp, qtbot):
    host, mgr, base = _base_stack(qapp, qtbot)
    _focus(qapp, base[0])
    popup, row0, row1, cells = _popup_grid(qapp, host)
    closed: list[str] = []
    node = mgr.push_layer(
        popup,
        kind="popup",
        regions=[
            _grid(
                [
                    [cells["p00"], cells["p01"]],
                    [cells["p10"], cells["p11"]],
                ]
            )
        ],
        on_close=lambda: closed.append("closed"),
    )
    assert mgr.layers[-1] is node
    assert mgr.top_layer is node
    assert node.opener is base[0]
    assert QApplication.focusWidget() is cells["p00"]

    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is cells["p01"]
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is cells["p01"]
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is cells["p11"]
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is cells["p11"]
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is cells["p10"]
    _press(qapp, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is cells["p00"]
    _press(qapp, Qt.Key.Key_Home)
    assert QApplication.focusWidget() is cells["p00"]
    _press(qapp, Qt.Key.Key_End)
    assert QApplication.focusWidget() in cells.values()

    _focus(qapp, cells["p00"])
    seen = []
    for _ in range(4):
        _press(qapp, Qt.Key.Key_Tab)
        focused = QApplication.focusWidget()
        assert focused in cells.values()
        seen.append(focused)
    assert set(seen) == set(cells.values())
    assert seen[-1] is cells["p00"]
    _press(qapp, Qt.Key.Key_Backtab)
    assert QApplication.focusWidget() is cells["p11"]

    assert base[0].key_presses == []
    assert all(not base[i].key_presses for i in range(3))
    assert all(not cell.key_presses for cell in cells.values())

    _press(qapp, Qt.Key.Key_Escape)
    assert closed == ["closed"]
    assert len(mgr.layers) == 1
    assert mgr.top_layer is not None and mgr.top_layer.kind == "base"
    assert QApplication.focusWidget() is base[0]


def test_pop_twice_lifo_restores_previous_layer_focus(qapp, qtbot):
    host, mgr, base = _base_stack(qapp, qtbot)
    _focus(qapp, base[0])
    flyout, frow, fcells = _single_row_layer(qapp, host, "f", y=0)
    menu, mrow0, mrow1, mcells = _popup_grid(qapp, host, prefix="m")
    flyout_closed: list[str] = []
    menu_closed: list[str] = []

    flyer = mgr.push_layer(
        flyout,
        kind="flyout",
        regions=[_grid([[fcells[0], fcells[1]]])],
        on_close=lambda: flyout_closed.append("flyout"),
    )
    assert QApplication.focusWidget() is fcells[0]
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is fcells[1]

    menu_layer = mgr.push_layer(
        menu,
        kind="menu",
        regions=[
            _grid(
                [
                    [mcells["m00"], mcells["m01"]],
                    [mcells["m10"], mcells["m11"]],
                ]
            )
        ],
        on_close=lambda: menu_closed.append("menu"),
    )
    assert menu_layer.opener is fcells[1]
    assert QApplication.focusWidget() is mcells["m00"]
    assert mgr.layers == (mgr.layers[0], flyer, menu_layer)
    assert mgr.top_layer is menu_layer

    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is mcells["m01"]
    _press(qapp, Qt.Key.Key_Escape)
    assert menu_closed == ["menu"]
    assert QApplication.focusWidget() is fcells[1]
    assert mgr.top_layer is flyer

    _press(qapp, Qt.Key.Key_Escape)
    assert flyout_closed == ["flyout"]
    assert QApplication.focusWidget() is base[0]
    assert len(mgr.layers) == 1
    assert mgr.top_layer is not None and mgr.top_layer.kind == "base"


def test_nested_layers_route_keys_to_top_only(qapp, qtbot):
    host, mgr, base = _base_stack(qapp, qtbot)
    _focus(qapp, base[0])
    flyout, frow, fcells = _single_row_layer(qapp, host, "f", y=0)
    menu, mrow0, mrow1, mcells = _popup_grid(qapp, host, prefix="n")
    mgr.push_layer(flyout, kind="flyout", regions=[_grid([[fcells[0], fcells[1]]])])
    mgr.push_layer(
        menu,
        kind="menu",
        regions=[
            _grid(
                [
                    [mcells["n00"], mcells["n01"]],
                    [mcells["n10"], mcells["n11"]],
                ]
            )
        ],
    )
    assert mgr.top_layer is not None
    assert mgr.top_layer.owner is menu
    assert QApplication.focusWidget() is mcells["n00"]

    for key in (
        Qt.Key.Key_Right,
        Qt.Key.Key_Down,
        Qt.Key.Key_Left,
        Qt.Key.Key_Up,
        Qt.Key.Key_Tab,
        Qt.Key.Key_Backtab,
    ):
        _press(qapp, key)
        assert QApplication.focusWidget() in mcells.values(), (
            f"{key} must stay in the top menu layer"
        )
    assert all(not cell.key_presses for cell in base)
    assert all(not cell.key_presses for cell in fcells)
    assert all(not cell.key_presses for cell in mcells.values())
    assert mgr.layers[-1].owner is menu
    assert mgr.layers[-2].owner is flyout


def test_modal_layer_blocks_lower_layer_and_foreign_focus(qapp, qtbot):
    host, mgr, base = _base_stack(qapp, qtbot)
    _focus(qapp, base[0])
    owner, row, cells = _single_row_layer(qapp, host, "m", count=2, y=100)
    node = mgr.push_layer(
        owner,
        kind="modal",
        regions=[_grid([[cells[0], cells[1]]])],
    )
    assert QApplication.focusWidget() is cells[0]

    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is cells[1]
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is cells[1]
    assert all(not cell.key_presses for cell in base)

    base[1].setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is cells[1]

    assert mgr.pop_layer(node) is True
    assert mgr.top_layer is not None and mgr.top_layer.kind == "base"
    _focus(qapp, base[0])
    assert QApplication.focusWidget() is base[0]


def test_stale_layer_pruned_when_owner_hidden_or_deleted(qapp, qtbot):
    host, mgr, base = _base_stack(qapp, qtbot)
    _focus(qapp, base[0])
    hidden_owner, hrow, hcells = _single_row_layer(qapp, host, "h", y=0)
    hidden_layer = mgr.push_layer(
        hidden_owner, kind="popup", regions=[_grid([[hcells[0], hcells[1]]])]
    )
    assert mgr.top_layer is hidden_layer
    assert QApplication.focusWidget() is hcells[0]

    hidden_owner.hide()
    qapp.processEvents()
    assert mgr.top_layer is not None and mgr.top_layer.kind == "base"
    assert QApplication.focusWidget() is base[0]
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is base[1]

    deleted_owner, drow, dcells = _single_row_layer(qapp, host, "d", y=50)
    _focus(qapp, base[0])
    deleted_layer = mgr.push_layer(
        deleted_owner, kind="combo", regions=[_grid([[dcells[0], dcells[1]]])]
    )
    assert mgr.top_layer is deleted_layer
    deleted_owner.deleteLater()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    assert not shiboken6.isValid(deleted_owner)
    assert mgr.top_layer is not None and mgr.top_layer.kind == "base"
    assert mgr.pop_layer() is True  # pops the base surface


def test_pop_with_dead_owner_falls_back_to_opener_without_crash(qapp, qtbot):
    host, mgr, base = _base_stack(qapp, qtbot)
    _focus(qapp, base[0])
    owner, row, cells = _single_row_layer(qapp, host, "d", y=0)
    layer = mgr.push_layer(
        owner, kind="flyout", regions=[_grid([[cells[0], cells[1]]])]
    )
    assert QApplication.focusWidget() is cells[0]

    owner.deleteLater()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    assert not shiboken6.isValid(owner)

    assert mgr.pop_layer(layer) is True
    assert QApplication.focusWidget() is base[0]


def test_public_layer_api_and_legacy_aliases_removed(qapp, qtbot):
    host, mgr, base = _base_stack(qapp, qtbot)
    assert mgr.layers and mgr.top_layer is not None
    for legacy in (
        "navigation_layers",
        "top_navigation_layer",
        "push_navigation_layer",
        "pop_navigation_layer",
        "register",
        "unregister",
    ):
        assert not hasattr(mgr, legacy)

    owner = QWidget(host)
    owner.setGeometry(250, 20, 160, 80)
    child = _SpyCell("api", owner)
    child.setGeometry(10, 10, 80, 28)
    owner.show()
    child.show()
    qapp.processEvents()
    import pytest

    with pytest.raises(ValueError):
        NavigationNode(owner, kind="unknown")
    descriptor = NavigationNode(
        owner,
        kind="flyout",
        regions=[_grid([[child]])],
        name="api",
    )
    assert descriptor.id == descriptor.layer_id
    assert descriptor.name == "api"
    assert descriptor.is_alive()
    pushed = mgr.push_layer(descriptor)
    assert pushed is descriptor
    assert mgr.push_layer(owner, kind="popup") is descriptor
    assert mgr.top_layer is descriptor
    assert mgr.pop_layer() is True
    assert mgr.top_layer is not descriptor
