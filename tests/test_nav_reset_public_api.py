"""De-brittled navigation tests — canonical public API + reset fixture."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.managers import (
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)


def _cell(owner: QWidget, x: int = 0, y: int = 0) -> QWidget:
    child = QWidget(owner)
    child.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    child.setGeometry(x, y, 60, 24)
    return child


def test_navigation_manager_reset_fixture_cleans_via_public_api(
    qapp, qtbot, navigation_manager_reset
):
    mgr = navigation_manager_reset
    assert mgr.layers == ()
    owner = QWidget()
    owner.resize(200, 100)
    qtbot.addWidget(owner)
    child = _cell(owner)
    owner.show()
    child.show()
    qapp.processEvents()
    mgr.declare_surface(
        owner,
        [NavigationRegion(layout="rows", rows=[[NavigationControl(child)]])],
        kind="base",
    )
    assert len(mgr.layers) == 1
    popup = QWidget(owner)
    popup.setGeometry(10, 10, 80, 40)
    popup.show()
    popup_cell = _cell(popup)
    popup_cell.show()
    qapp.processEvents()
    mgr.push_layer(
        popup,
        kind="popup",
        regions=[NavigationRegion(layout="rows", rows=[[NavigationControl(popup_cell)]])],
    )
    assert len(mgr.layers) == 2
    assert mgr.top_layer is not None and mgr.top_layer.kind == "popup"


def test_layers_start_clean_after_fixture_reset(qapp, navigation_manager_reset):
    assert navigation_manager_reset.layers == ()
    assert navigation_manager_reset.top_layer is None


def test_declare_surface_replaces_same_owner_and_kind(
    qapp, qtbot, navigation_manager_reset
):
    mgr = navigation_manager_reset
    owner = QWidget()
    owner.resize(200, 100)
    qtbot.addWidget(owner)
    first = _cell(owner, 10, 10)
    second = _cell(owner, 10, 40)
    owner.show()
    first.show()
    second.show()
    qapp.processEvents()
    node1 = mgr.declare_surface(
        owner,
        [NavigationRegion(layout="rows", rows=[[NavigationControl(first)]])],
        kind="base",
    )
    node2 = mgr.declare_surface(
        owner,
        [NavigationRegion(layout="rows", rows=[[NavigationControl(second)]])],
        kind="base",
    )
    assert node1 is not node2
    assert mgr.layers == (node2,)


def test_push_layer_is_idempotent_by_owner(qapp, qtbot, navigation_manager_reset):
    mgr = navigation_manager_reset
    owner = QWidget()
    owner.resize(200, 100)
    qtbot.addWidget(owner)
    cell = _cell(owner)
    owner.show()
    cell.show()
    qapp.processEvents()
    first = mgr.push_layer(
        owner,
        kind="popup",
        regions=[NavigationRegion(layout="rows", rows=[[NavigationControl(cell)]])],
    )
    second = mgr.push_layer(owner, kind="popup", regions=[])
    assert second is first
    assert mgr.layers.count(first) == 1
    assert mgr.pop_layer() is True
    assert mgr.layers == ()
    assert NavigationManager.get_instance() is mgr
