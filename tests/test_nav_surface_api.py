"""Public canonical surface API tests (NavSurface / NavRegion inference).

Covers data-only surface declarations, geometry-derived cross-region edges,
explicit semantic edge overrides, overlay-scoop occlusion for arrows and
click-origin, scroll-container exclusion + ``scope_entry``, opener/focus
return and surface-level Escape, CSD title-bar roles, claim/ownership queries,
wrapper-container leaf inference, and layer push/pop with surface nodes.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea, QWidget

from sli_ui_toolkit import managers as public_managers
from sli_ui_toolkit.managers import (
    ControlCapability,
    NavClaim,
    NavRegion,
    NavSurface,
    NavigationControl,
    NavigationManager,
    NavigationRegion,
    claim_widget,
    controls_for_container,
    focus_first_child,
    titlebar_role,
    widget_owner_node,
    widget_region_id,
)
from sli_ui_toolkit.ui.managers import (
    NavRegion as UiNavRegion,
    NavSurface as UiNavSurface,
    nav_surface as nav_surface_module,
)
from sli_ui_toolkit.ui.managers.navigation_model import build_nav_snapshot
from sli_ui_toolkit.ui.managers.spatial_map import scope_entry


class _Cell(QWidget):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.key_presses: list[int] = []
        self._keyboard_focus = False
        self._last_focus_reason = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        self.key_presses.append(int(event.key()))
        event.ignore()


def _show(host: QWidget, qtbot, qapp) -> None:
    qtbot.addWidget(host)
    host.show()
    try:
        qtbot.waitExposed(host)
    except Exception:
        pass
    QApplication.setActiveWindow(host)
    for _ in range(5):
        qapp.processEvents()


def _cell(
    host: QWidget,
    label: str,
    x: int,
    y: int,
    w: int = 80,
    h: int = 28,
) -> _Cell:
    widget = _Cell(label, host)
    widget.setGeometry(x, y, w, h)
    widget.show()
    return widget


def _focus(qapp, widget: QWidget) -> None:
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is widget


def _press(qapp, widget: QWidget, key) -> None:
    QTest.keyClick(widget, key)
    for _ in range(3):
        qapp.processEvents()


@pytest.fixture(autouse=True)
def _isolate_surface(qapp, navigation_manager_reset):
    mgr = navigation_manager_reset
    while mgr.pop_layer():
        pass
    yield mgr
    while mgr.pop_layer():
        pass
    mgr.cancel_click_realign()
    qapp.processEvents()


def test_public_surface_api_exports_and_validation(qapp, qtbot):
    for name in (
        "NavSurface",
        "NavRegion",
        "NavClaim",
        "controls_for_container",
        "claim_widget",
        "widget_owner_node",
        "widget_region_id",
        "titlebar_role",
        "focus_first_child",
    ):
        assert name in public_managers.__all__
        assert hasattr(public_managers, name)
    assert public_managers.NavSurface is UiNavSurface
    assert public_managers.NavRegion is UiNavRegion
    assert NavSurface is nav_surface_module.NavSurface
    assert NavRegion is nav_surface_module.NavRegion
    assert callable(NavigationManager.declare_nav_surface)
    assert callable(NavigationManager.push_nav_surface)
    assert callable(NavigationManager.claim_widget)

    host = _show_host(qapp, qtbot)
    cell = _cell(host, "c", 10, 10)
    with pytest.raises(ValueError):
        NavRegion(id="", owner=host)
    with pytest.raises(TypeError):
        NavRegion(id="bad", owner=object())  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        NavRegion(id="bad-layout", owner=host, layout="unknown")
    with pytest.raises(ValueError):
        NavRegion(id="bad-scope", owner=host, scope="unknown")
    region = NavRegion(id="r", owner=host, rows=[[NavigationControl(cell)]])
    with pytest.raises(TypeError):
        NavSurface(object(), [region])  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        NavSurface(host, [region], kind="bogus")
    with pytest.raises(ValueError):
        NavSurface(host, [region, NavRegion(id="r", owner=host)])
    with pytest.raises(TypeError):
        NavSurface(host, [region], scroll_containers=(object(),))  # type: ignore[arg-type]
    surface = NavSurface(host, [region], opener=cell, on_escape=lambda: None)
    assert surface.region("r") is region
    assert surface.region("missing") is None


def _show_host(qapp, qtbot, width: int = 640, height: int = 480) -> QWidget:
    host = QWidget()
    host.resize(width, height)
    _show(host, qtbot, qapp)
    return host


def test_geometry_derived_edges_across_regions_without_priority(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    top_owner = QWidget(host)
    top_owner.setGeometry(0, 0, 640, 60)
    top_owner.show()
    bottom_owner = QWidget(host)
    bottom_owner.setGeometry(0, 60, 640, 60)
    bottom_owner.show()
    a = _cell(top_owner, "a", 10, 10)
    b = _cell(top_owner, "b", 110, 10)
    c = _cell(bottom_owner, "c", 10, 10)
    d = _cell(bottom_owner, "d", 110, 10)
    surface = NavSurface(
        host,
        [
            NavRegion(
                id="top",
                owner=top_owner,
                rows=[[NavigationControl(a), NavigationControl(b)]],
            ),
            NavRegion(
                id="bottom",
                owner=bottom_owner,
                rows=[[NavigationControl(c), NavigationControl(d)]],
            ),
        ],
    )
    mgr = NavigationManager.get_instance()
    node = mgr.declare_nav_surface(surface)
    assert node.surface is surface
    assert node.regions[0].owner is top_owner
    assert [region.id for region in node.regions] == ["top", "bottom"]

    _focus(qapp, a)
    _press(qapp, a, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is b
    _press(qapp, b, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is d, "Down crosses regions by control geometry"
    _press(qapp, d, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is b
    _press(qapp, b, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is a
    _press(qapp, a, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is c, "Down from a lands on c by x-band"
    _press(qapp, c, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is d
    _press(qapp, d, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is d
    assert all(not cell.key_presses for cell in (a, b, c, d))


def test_geometry_derived_edge_is_strict_band_no_off_axis_move(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    top_owner = QWidget(host)
    top_owner.setGeometry(0, 0, 640, 60)
    top_owner.show()
    bottom_owner = QWidget(host)
    bottom_owner.setGeometry(0, 60, 640, 60)
    bottom_owner.show()
    a = _cell(top_owner, "a", 10, 10)
    off = _cell(bottom_owner, "off", 300, 10)
    surface = NavSurface(
        host,
        [
            NavRegion(id="top", owner=top_owner, rows=[[NavigationControl(a)]]),
            NavRegion(id="bottom", owner=bottom_owner, rows=[[NavigationControl(off)]]),
        ],
    )
    NavigationManager.get_instance().declare_nav_surface(surface)
    _focus(qapp, a)
    _press(qapp, a, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is a
    assert a.key_presses == []


def test_region_edge_overrides_semantics_precede_geometry(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    left_owner = QWidget(host)
    left_owner.setGeometry(0, 0, 200, 80)
    left_owner.show()
    right_owner = QWidget(host)
    right_owner.setGeometry(200, 0, 200, 80)
    right_owner.show()
    a = _cell(left_owner, "a", 10, 10)
    b = _cell(right_owner, "b", 10, 10)
    mgr = NavigationManager.get_instance()
    surface = NavSurface(
        host,
        [
            NavRegion(
                id="left",
                owner=left_owner,
                rows=[[NavigationControl(a)]],
                edges={"right": "consume", "left": "yield"},
            ),
            NavRegion(id="right", owner=right_owner, rows=[[NavigationControl(b)]]),
        ],
    )
    mgr.declare_nav_surface(surface)
    _focus(qapp, a)
    _press(qapp, a, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is a, "explicit consume overrides geometry"
    _press(qapp, a, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is a
    assert a.key_presses == [int(Qt.Key.Key_Left)], "explicit yield reaches native"

    target_surface = NavSurface(
        host,
        [
            NavRegion(
                id="left",
                owner=left_owner,
                rows=[[NavigationControl(a)]],
                edges={"right": "right"},
            ),
            NavRegion(id="right", owner=right_owner, rows=[[NavigationControl(b)]]),
        ],
    )
    mgr.declare_nav_surface(target_surface)
    _focus(qapp, a)
    _press(qapp, a, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is b


def test_overlay_scoop_suppresses_base_regions_for_arrows_and_click_origin(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    base = QWidget(host)
    base.setGeometry(0, 0, 640, 360)
    base.show()
    a = _cell(base, "a", 10, 10)
    b = _cell(base, "b", 200, 10)
    overlay = QWidget(host)
    overlay.setGeometry(0, 0, 640, 360)
    overlay.show()
    o = _cell(overlay, "o", 10, 10)
    surface = NavSurface(
        host,
        [
            NavRegion(
                id="base",
                owner=base,
                rows=[[NavigationControl(a), NavigationControl(b)]],
            ),
            NavRegion(
                id="overlay",
                owner=overlay,
                rows=[[NavigationControl(o)]],
                scope="overlay_scoop",
            ),
        ],
    )
    mgr = NavigationManager.get_instance()
    node = mgr.declare_nav_surface(surface)
    hits = mgr.visible_control_hits(node)
    assert [hit.control.widget for hit in hits] == [o]
    snapshot = build_nav_snapshot(node, host)
    assert [target.widget for target in snapshot.targets] == [o]

    _focus(qapp, o)
    _press(qapp, o, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is o
    assert b.key_presses == []

    # Click-origin uses the same occluded snapshot: clicking base-b's old
    # position on the overlay panel must not land on base b.
    _focus(qapp, a)
    a._keyboard_focus = False
    QTest.mouseClick(
        overlay,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(250, 20),
    )
    for _ in range(4):
        qapp.processEvents()
    assert mgr._realign.realign_pending is True
    _press(qapp, QApplication.focusWidget() or overlay, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is a
    assert QApplication.focusWidget() is not b

    overlay.hide()
    qapp.processEvents()
    hits_after = mgr.visible_control_hits(node)
    assert {hit.control.widget for hit in hits_after} == {a, b}
    _focus(qapp, a)
    _press(qapp, a, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is b


def test_scroll_container_excluded_from_focus_and_scope_entry(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    pane = QScrollArea(host)
    pane.setGeometry(20, 20, 220, 100)
    pane.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    inner = QWidget()
    inner.resize(200, 420)
    pane.setWidget(inner)
    buttons = []
    for index, y in enumerate((10, 70, 130, 190, 250)):
        button = _cell(inner, f"b{index}", 10, y, 160, 30)
        buttons.append(button)
    inner.show()
    pane.show()
    external = _cell(host, "external", 40, 220, 120, 30)
    surface = NavSurface(
        host,
        [
            NavRegion(
                id="editor",
                owner=host,
                rows=[[NavigationControl(external)]]
                + [[NavigationControl(button)] for button in buttons],
            )
        ],
        scroll_containers=(pane,),
    )
    mgr = NavigationManager.get_instance()
    node = mgr.declare_nav_surface(surface)
    snapshot = build_nav_snapshot(node, host)
    assert all(target.widget is not pane for target in snapshot.targets)
    scope = next(iter(snapshot.scopes))
    assert scope_entry(snapshot, scope, "up").widget is buttons[-1]
    assert scope_entry(snapshot, scope, "down").widget is buttons[0]

    assert pane not in [
        control.widget for control in controls_for_container(host, (pane,))
    ]
    inner_controls = controls_for_container(pane, (pane,))
    assert [control.widget for control in inner_controls] == buttons
    assert all(control.widget is not pane for control in inner_controls)

    _focus(qapp, external)
    _press(qapp, external, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is buttons[-1]
    assert pane.verticalScrollBar().value() > 0
    pane.setFocus(Qt.FocusReason.OtherFocusReason)
    for _ in range(3):
        qapp.processEvents()
    assert QApplication.focusWidget() is not pane, "declared scroll container never focuses"


def test_controls_for_container_wrapper_leaves_and_titlebar_roles(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    row = QWidget(host)
    row.setGeometry(10, 10, 500, 60)
    row.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    row.show()
    nested = QWidget(row)
    nested.setGeometry(0, 0, 300, 60)
    nested.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    nested.show()
    role_buttons = []
    for role, x in (("min", 10), ("max", 56), ("close", 102)):
        button = QWidget(nested)
        button.setGeometry(x, 10, 40, 28)
        button.setProperty("titlebarRole", role)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.show()
        role_buttons.append(button)
    leaf = _cell(nested, "leaf", 160, 10)
    pane = QScrollArea(nested)
    pane.setGeometry(260, 5, 60, 40)
    pane.show()

    assert [titlebar_role(button) for button in role_buttons] == ["min", "max", "close"]
    controls = controls_for_container(row)
    widgets = [control.widget for control in controls]
    assert row not in widgets and nested not in widgets and pane not in widgets
    assert widgets == [*role_buttons, leaf]
    for control, button in zip(controls, role_buttons):
        assert control.widget is button
        assert button.focusPolicy() & Qt.FocusPolicy.TabFocus
        assert ControlCapability.ACTIVATION in control.capabilities

    surface = NavSurface(
        host,
        [NavRegion(id="title", owner=row, rows=[controls_for_container(row)])],
    )
    mgr = NavigationManager.get_instance()
    node = mgr.declare_nav_surface(surface)
    assert mgr.visible_control_hits(node)
    _focus(qapp, role_buttons[0])
    _press(qapp, role_buttons[0], Qt.Key.Key_Right)
    assert QApplication.focusWidget() is role_buttons[1]
    assert focus_first_child(surface) is True
    assert QApplication.focusWidget() is role_buttons[0]


def test_surface_escape_and_opener_focus_return_for_layers(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    anchor = _cell(host, "anchor", 10, 10)
    base_surface = NavSurface(
        host,
        [NavRegion(id="base", owner=host, rows=[[NavigationControl(anchor)]])],
    )
    mgr = NavigationManager.get_instance()
    base_node = mgr.declare_nav_surface(base_surface)
    _focus(qapp, anchor)

    popup = QWidget(host)
    popup.setGeometry(300, 100, 220, 100)
    p0 = _cell(popup, "p0", 10, 10)
    popup.show()
    qapp.processEvents()
    events: list[str] = []
    popup_surface = NavSurface(
        popup,
        [NavRegion(id="popup-rows", owner=popup, rows=[[NavigationControl(p0)]])],
        kind="popup",
        opener=anchor,
        on_escape=lambda: events.append("escape"),
    )
    layer = mgr.push_nav_surface(popup_surface)
    assert layer.surface is popup_surface
    assert layer.kind == "popup"
    assert layer.opener is anchor
    assert QApplication.focusWidget() is p0
    _press(qapp, p0, Qt.Key.Key_Escape)
    assert events == ["escape"]
    assert mgr.top_layer is base_node
    assert QApplication.focusWidget() is anchor

    flyout = QWidget(host)
    flyout.setGeometry(300, 220, 220, 100)
    f0 = _cell(flyout, "f0", 10, 10)
    flyout.show()
    qapp.processEvents()
    flyout_surface = NavSurface(
        flyout,
        [NavRegion(id="flyout-rows", owner=flyout, rows=[[NavigationControl(f0)]])],
        kind="flyout",
        opener=anchor,
    )
    mgr.push_nav_surface(flyout_surface)
    assert mgr.top_layer is not None and mgr.top_layer.owner is flyout
    assert QApplication.focusWidget() is f0
    _press(qapp, f0, Qt.Key.Key_Escape)
    assert mgr.top_layer is base_node
    assert QApplication.focusWidget() is anchor


def test_surface_level_escape_base_and_yield(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    cell = _cell(host, "cell", 10, 10)
    events: list[str] = []
    surface = NavSurface(
        host,
        [NavRegion(id="rows", owner=host, rows=[[NavigationControl(cell)]])],
        kind="base",
        on_escape=lambda: events.append("surface"),
    )
    mgr = NavigationManager.get_instance()
    mgr.declare_nav_surface(surface)
    _focus(qapp, cell)
    _press(qapp, cell, Qt.Key.Key_Escape)
    assert events == ["surface"]
    assert cell.key_presses == [], "surface Escape consumes before native delivery"

    yielding = NavSurface(
        host,
        [NavRegion(id="rows", owner=host, rows=[[NavigationControl(cell)]])],
        kind="base",
        on_escape=lambda: False,
    )
    mgr.declare_nav_surface(yielding)
    _focus(qapp, cell)
    _press(qapp, cell, Qt.Key.Key_Escape)
    assert cell.key_presses == [int(Qt.Key.Key_Escape)]

    events.clear()
    region_surface = NavSurface(
        host,
        [
            NavRegion(
                id="rows",
                owner=host,
                rows=[[NavigationControl(cell)]],
                on_escape=lambda: events.append("region"),
            )
        ],
        on_escape=lambda: events.append("surface"),
    )
    mgr.declare_nav_surface(region_surface)
    _focus(qapp, cell)
    _press(qapp, cell, Qt.Key.Key_Escape)
    assert events == ["region"], "leaf region escape runs before surface escape"


def test_base_surface_opener_focus_restores_on_hide(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    anchor = _cell(host, "anchor", 10, 10)
    root = QWidget(host)
    root.setGeometry(200, 80, 240, 120)
    p0 = _cell(root, "p0", 10, 10)
    root.show()
    qapp.processEvents()
    surface = NavSurface(
        root,
        [NavRegion(id="dialog", owner=root, rows=[[NavigationControl(p0)]])],
        kind="base",
        opener=anchor,
    )
    mgr = NavigationManager.get_instance()
    mgr.declare_nav_surface(surface)
    _focus(qapp, p0)
    root.hide()
    for _ in range(4):
        qapp.processEvents()
    assert QApplication.focusWidget() is anchor


def test_claim_ownership_query_precedence(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    title_owner = QWidget(host)
    title_owner.setGeometry(0, 0, 640, 50)
    title_owner.show()
    body_owner = QWidget(host)
    body_owner.setGeometry(0, 50, 640, 300)
    body_owner.show()
    btn = _cell(title_owner, "btn", 10, 10)
    passive = QWidget(body_owner)
    passive.setGeometry(10, 10, 80, 28)
    passive.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    passive.show()
    base_surface = NavSurface(
        host,
        [
            NavRegion(id="title", owner=title_owner, rows=[[NavigationControl(btn)]]),
            NavRegion(id="body", owner=body_owner, rows=[]),
        ],
    )
    mgr = NavigationManager.get_instance()
    base_node = mgr.declare_nav_surface(base_surface)

    exact = claim_widget(btn)
    assert isinstance(exact, NavClaim)
    assert exact.node is base_node
    assert exact.region_id == "title"
    assert exact.control is not None and exact.control.widget is btn
    assert exact.exact is True
    assert widget_owner_node(btn) is base_node
    assert widget_region_id(btn) == "title"
    assert mgr.claim_widget(btn).region_id == "title"
    assert mgr.widget_owner_node(btn) is base_node
    assert mgr.widget_region_id(btn) == "title"

    ancestor = claim_widget(passive)
    assert ancestor is not None
    assert ancestor.node is base_node
    assert ancestor.region_id == "body"
    assert ancestor.exact is False
    assert ancestor.control is None

    child_root = QWidget(host)
    child_root.setGeometry(300, 100, 160, 80)
    child_btn = _cell(child_root, "child", 10, 10)
    child_root.show()
    child_surface = NavSurface(
        child_root,
        [NavRegion(id="child-region", owner=child_root, rows=[[NavigationControl(child_btn)]])],
    )
    child_node = mgr.declare_nav_surface(child_surface)
    child_claim = claim_widget(child_btn)
    assert child_claim is not None
    assert child_claim.node is child_node
    assert child_claim.region_id == "child-region"
    assert child_claim.exact is True

    popup = QWidget(host)
    popup.setGeometry(360, 140, 180, 90)
    p_btn = _cell(popup, "popup-btn", 10, 10)
    popup.show()
    qapp.processEvents()
    popup_surface = NavSurface(
        popup,
        [NavRegion(id="popup-region", owner=popup, rows=[[NavigationControl(p_btn)]])],
        kind="popup",
        opener=btn,
        on_escape=lambda: None,
    )
    popup_node = mgr.push_nav_surface(popup_surface)
    pop_claim = claim_widget(p_btn)
    assert pop_claim is not None
    assert pop_claim.node is popup_node
    assert pop_claim.region_id == "popup-region"
    assert pop_claim.exact is True
    assert claim_widget(btn) is not None and claim_widget(btn).node is base_node
    assert mgr.pop_layer(popup_node) is True


def test_region_capabilities_and_callbacks_defaults(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    cell = _cell(host, "cell", 10, 10)
    events: list[object] = []
    region = NavRegion(
        id="rows",
        owner=host,
        rows=[[NavigationControl(cell)]],
        capabilities={
            ControlCapability.ACTIVATION,
            ControlCapability.TEXT_CARET,
        },
        on_activate=lambda control: events.append(("activate", control.widget)),
        on_caret=lambda key: (events.append(("caret", int(key))), True)[1],
        on_escape=lambda: (events.append("region-escape"), True)[1],
    )
    mgr = NavigationManager.get_instance()
    mgr.declare_nav_surface(NavSurface(host, [region]))
    _focus(qapp, cell)
    _press(qapp, cell, Qt.Key.Key_Space)
    assert events == [("activate", cell)]
    _press(qapp, cell, Qt.Key.Key_Left)
    assert events[-1] == ("caret", int(Qt.Key.Key_Left))
    _press(qapp, cell, Qt.Key.Key_Escape)
    assert events[-1] == "region-escape"
    assert cell.key_presses == []


def test_layer_push_pop_with_surface_declarations_and_owner_cleanup(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    base_cell = _cell(host, "base", 10, 10)
    base_surface = NavSurface(
        host,
        [NavRegion(id="base", owner=host, rows=[[NavigationControl(base_cell)]])],
    )
    mgr = NavigationManager.get_instance()
    base_node = mgr.declare_nav_surface(base_surface)
    _focus(qapp, base_cell)

    nodes = [base_node]
    for index, kind in enumerate(("popup", "flyout", "menu", "combo", "modal")):
        owner = QWidget(host)
        owner.setGeometry(300, 20 + index * 40, 180, 80)
        cell = _cell(owner, f"{kind}-cell", 10, 10)
        owner.show()
        qapp.processEvents()
        surface = NavSurface(
            owner,
            [NavRegion(id=f"{kind}-rows", owner=owner, rows=[[NavigationControl(cell)]])],
            kind=kind,
            opener=base_cell,
        )
        node = mgr.push_nav_surface(surface)
        assert node.kind == kind
        assert node.surface is surface
        assert mgr.top_layer is node
        nodes.append(node)
        if kind == "modal":
            _press(qapp, cell, Qt.Key.Key_Escape)
            assert mgr.top_layer is node, "modal without on_escape is not auto-popped"
            node.on_close = None
            assert mgr.pop_layer(node) is True
        else:
            assert mgr.pop_layer(node) is True
        assert mgr.top_layer is base_node
        assert QApplication.focusWidget() is base_cell
        nodes.pop()

    modal_owner = QWidget(host)
    modal_owner.setGeometry(320, 20, 180, 80)
    modal_cell = _cell(modal_owner, "modal-cell", 10, 10)
    modal_owner.show()
    qapp.processEvents()
    closed: list[str] = []
    modal_surface = NavSurface(
        modal_owner,
        [NavRegion(id="modal", owner=modal_owner, rows=[[NavigationControl(modal_cell)]])],
        kind="modal",
        opener=base_cell,
        on_escape=lambda: (closed.append("closed"), modal_owner.hide())[1],
    )
    modal_node = mgr.push_nav_surface(modal_surface)
    _press(qapp, modal_cell, Qt.Key.Key_Escape)
    assert closed == ["closed"]
    assert mgr.top_layer is base_node
    assert QApplication.focusWidget() is base_cell
    assert modal_node not in mgr.layers

    doomed = QWidget(host)
    doomed.setGeometry(320, 160, 180, 80)
    doomed_cell = _cell(doomed, "doomed", 10, 10)
    doomed.show()
    qapp.processEvents()
    doomed_node = mgr.declare_nav_surface(
        NavSurface(
            doomed,
            [NavRegion(id="doomed", owner=doomed, rows=[[NavigationControl(doomed_cell)]])],
        )
    )
    assert doomed_node in mgr.layers
    doomed.deleteLater()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    assert doomed_node not in mgr.layers
    assert claim_widget(doomed_cell) is None


def test_nav_region_list_declared_directly_uses_canonical_geometry(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    left_owner = QWidget(host)
    left_owner.setGeometry(0, 0, 200, 80)
    left_owner.show()
    right_owner = QWidget(host)
    right_owner.setGeometry(200, 0, 200, 80)
    right_owner.show()
    a = _cell(left_owner, "a", 10, 10)
    b = _cell(right_owner, "b", 10, 10)
    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavRegion(id="left", owner=left_owner, rows=[[NavigationControl(a)]], layout="list"),
            NavRegion(id="right", owner=right_owner, rows=[[NavigationControl(b)]]),
        ],
    )
    assert node.canonical is True
    _focus(qapp, a)
    _press(qapp, a, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is b


def test_nav_region_auto_rows_infer_wrapper_leaves_and_list_layout(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    wrapper = QWidget(host)
    wrapper.setGeometry(10, 10, 400, 60)
    wrapper.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    wrapper.show()
    first = _cell(wrapper, "first", 10, 10)
    second = _cell(wrapper, "second", 120, 10)
    mgr = NavigationManager.get_instance()
    node = mgr.declare_nav_surface(
        NavSurface(
            host,
            [NavRegion(id="auto", owner=wrapper, layout="list")],
        )
    )
    hits = mgr.visible_control_hits(node)
    assert {hit.control.widget for hit in hits} == {first, second}
    assert all(hit.control.widget is not wrapper for hit in hits)
    _focus(qapp, first)
    _press(qapp, first, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is second


def test_nav_surface_accepts_legacy_region_in_surface_and_regions_arg(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    cell = _cell(host, "cell", 10, 10)
    legacy_region = NavigationRegion(
        layout="rows", id="legacy", rows=[[NavigationControl(cell)]]
    )
    surface = NavSurface(host, [legacy_region])
    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(host, surface)
    assert node.surface is surface
    assert node.regions[0].id == "legacy"
    _focus(qapp, cell)
    _press(qapp, cell, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is cell
