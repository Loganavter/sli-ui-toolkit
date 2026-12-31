"""Canonical navigation runtime falsification tests (NavSnapshot + strict band).

Pins the user-visible contract: strict directional band for click-origin and
focused-control geometry, no off-axis or center-fallback winners, no stale
canonical dispatch after a free click, contained-child pre-pass, and declared
scroll-scope entry/scroll walk.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from sli_ui_toolkit.managers import (
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)
from sli_ui_toolkit.ui.managers.navigation_model import build_nav_snapshot
from sli_ui_toolkit.ui.managers.spatial_map import (
    ControlEntry,
    NavPoint,
    NavSnapshot,
    NavTarget,
    SpatialNavMap,
    scope_entry,
    select_target,
)


class _Cell(QWidget):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self._keyboard_focus = False
        self._last_focus_reason = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        event.ignore()


@pytest.fixture(autouse=True)
def _isolate_nav(qapp, navigation_manager_reset):
    mgr = navigation_manager_reset
    yield mgr
    while mgr.pop_layer():
        pass
    mgr.cancel_click_realign()
    qapp.processEvents()


def _show(host: QWidget, qtbot, qapp) -> None:
    qtbot.addWidget(host)
    host.show()
    QApplication.setActiveWindow(host)
    for _ in range(5):
        qapp.processEvents()


def _cell(
    host: QWidget, label: str, x: int, y: int, w: int, h: int
) -> _Cell:
    widget = _Cell(label, host)
    widget.setGeometry(x, y, w, h)
    widget.show()
    return widget


def _click(widget: QWidget, qapp, local: QPoint | None = None) -> None:
    QTest.mouseClick(
        widget,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        local if local is not None else widget.rect().center(),
    )
    for _ in range(5):
        qapp.processEvents()


def _key(qapp, widget: QWidget, key: Qt.Key) -> None:
    QTest.keyClick(widget, key)
    for _ in range(5):
        qapp.processEvents()


def _target(key: str, rect: tuple[int, int, int, int], **kwargs) -> NavTarget:
    kwargs.setdefault("label", key)
    return NavTarget(
        rect=(float(rect[0]), float(rect[1]), float(rect[2]), float(rect[3])),
        control=key,
        key=key,
        label=kwargs.pop("label"),
        **kwargs,
    )


def test_new_tab_create_card_click_left_right_stays_in_picker_band(qapp, qtbot):
    host = QWidget()
    host.resize(1084, 686)
    tab_ws = _cell(host, "workspace_tabs", 20, 10, 160, 30)
    tab_open = _cell(host, "open_picker", 200, 10, 160, 30)
    card1 = _cell(host, "Image Compare", 156, 327, 928, 76)
    card2 = _cell(host, "Multi Compare", 156, 413, 928, 76)
    card3 = _cell(host, "Video Compare", 156, 499, 928, 76)
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="tabs",
                rows=[[NavigationControl(tab_ws), NavigationControl(tab_open)]],
            ),
            NavigationRegion(
                layout="rows",
                id="picker",
                rows=[
                    [NavigationControl(card1)],
                    [NavigationControl(card2)],
                    [NavigationControl(card3)],
                ],
            ),
        ],
        kind="base",
    )
    tab_ws.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is tab_ws

    _click(card1, qapp, QPoint(card1.width() // 2, card1.height() // 2))
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is card1
    assert QApplication.focusWidget() is not tab_ws
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is card1
    assert QApplication.focusWidget() is not tab_open
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is card2
    _key(qapp, QApplication.focusWidget() or card2, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is card1


def test_image_compare_empty_canvas_click_off_band_arrows_have_no_winner(
    qapp, qtbot
):
    host = QWidget()
    host.resize(2000, 1400)
    toolbar_left = _cell(host, "Select an image", 50, 96, 100, 36)
    toolbar_swap = _cell(host, "Swap Images", 600, 96, 60, 36)
    toolbar_add = _cell(host, "Add Img(s) 2", 700, 96, 50, 36)
    minimize = _cell(host, "Minimize", 1880, 10, 80, 36)
    save = _cell(host, "Save Result", 10, 1320, 1980, 36)
    stale = _cell(host, "stale_focus", 900, 600, 80, 30)
    canvas = QWidget(host)
    canvas.setGeometry(0, 156, 2000, 900)
    canvas.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    canvas.show()
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="toolbar",
                rows=[
                    [
                        NavigationControl(toolbar_left),
                        NavigationControl(toolbar_swap),
                        NavigationControl(toolbar_add),
                    ]
                ],
            ),
            NavigationRegion(
                layout="rows",
                id="title",
                rows=[[NavigationControl(minimize)]],
            ),
            NavigationRegion(
                layout="rows",
                id="result",
                rows=[[NavigationControl(save)]],
            ),
            NavigationRegion(
                layout="rows",
                id="stale",
                rows=[[NavigationControl(stale)]],
            ),
        ],
        kind="base",
    )
    stale.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is stale

    app = QApplication.instance()
    for point in (QPoint(1000, 638), QPoint(1450, 638)):
        for key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up):
            seen: list[QWidget] = []

            def _on_focus(_old, new, sink=seen) -> None:
                if new is not None:
                    sink.append(new)

            stale.setFocus(Qt.FocusReason.OtherFocusReason)
            qapp.processEvents()
            stale._keyboard_focus = False
            app.focusChanged.connect(_on_focus)
            try:
                _click(canvas, qapp, point)
                assert NavigationManager.get_instance()._realign.realign_pending is True
                _key(qapp, stale, key)
                assert QApplication.focusWidget() is stale, (
                    f"off-band {key.name} from canvas point {point} must not move focus"
                )
                assert seen == []
                assert getattr(stale, "_keyboard_focus", False) is False
            finally:
                app.focusChanged.disconnect(_on_focus)

    _click(canvas, qapp, QPoint(1000, 638))
    _key(qapp, stale, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is save, (
        "Down from the canvas center stays on the Save Result x-band and moves one step"
    )


def test_free_click_no_in_band_target_consumes_without_stale_dispatch(
    qapp, qtbot
):
    host = QWidget()
    host.resize(500, 360)
    top = _cell(host, "top", 20, 20, 100, 30)
    below = _cell(host, "below", 20, 300, 100, 30)
    stale = _cell(host, "stale", 300, 150, 100, 30)
    blank = QWidget(host)
    blank.setGeometry(0, 0, 500, 360)
    blank.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    blank.show()
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[[NavigationControl(top)], [NavigationControl(stale)], [NavigationControl(below)]],
            )
        ],
        kind="base",
    )
    stale.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    app = QApplication.instance()
    seen: list[QWidget] = []

    def _on_focus(_old, new) -> None:
        if new is not None:
            seen.append(new)

    app.focusChanged.connect(_on_focus)
    try:
        stale._keyboard_focus = False
        _click(blank, qapp, QPoint(250, 80))
        _key(qapp, stale, Qt.Key.Key_Right)
        assert QApplication.focusWidget() is stale
        assert seen == []
        assert getattr(stale, "_keyboard_focus", False) is False
        assert NavigationManager.get_instance()._realign.realign_pending is False
    finally:
        app.focusChanged.disconnect(_on_focus)


def test_contained_child_pre_pass_and_strict_band_rejects_gap_zero_off_axis():
    snapshot = NavSnapshot(
        window_rect=(0.0, 0.0, 900.0, 260.0),
        targets=(
            _target("row", (20, 20, 400, 60)),
            _target("btn_minus", (320, 36, 36, 28)),
            _target("btn_plus", (364, 36, 36, 28)),
            _target("panel_row", (440, 20, 400, 60)),
        ),
    )
    assert select_target(snapshot, "row", "right").key == "btn_minus"
    assert select_target(snapshot, "btn_minus", "right").key == "btn_plus"
    assert select_target(snapshot, "btn_plus", "right").key == "panel_row"
    assert select_target(snapshot, "panel_row", "right") is None

    gap_zero_down = NavSnapshot(
        window_rect=(0.0, 0.0, 600.0, 300.0),
        targets=(
            _target("source", (100, 100, 100, 40)),
            _target("off_axis_down_gap_zero", (400, 140, 50, 40)),
        ),
    )
    assert select_target(gap_zero_down, "source", "down") is None
    gap_zero_right = NavSnapshot(
        window_rect=(0.0, 0.0, 600.0, 300.0),
        targets=(
            _target("source", (100, 100, 100, 40)),
            _target("off_axis_right_gap_zero", (200, 200, 50, 30)),
        ),
    )
    assert select_target(gap_zero_right, "source", "right") is None

    strict_pair = NavSnapshot(
        window_rect=(0.0, 0.0, 600.0, 300.0),
        targets=(
            _target("source", (100, 100, 100, 40)),
            _target("off_axis_down_gap_zero", (400, 140, 50, 40)),
            _target("in_band", (100, 160, 100, 30)),
        ),
    )
    assert select_target(strict_pair, "source", "down").key == "in_band"


def test_spatial_map_strict_point_band_rejects_off_axis_center_fallback():
    nav = SpatialNavMap.from_hits(
        [
            ControlEntry(rect=(100, 100, 80, 40), key="a"),
            ControlEntry(rect=(200, 100, 120, 40), key="b"),
            ControlEntry(rect=(50, 10, 80, 20), key="toolbar"),
        ],
        (0, 0, 400, 300),
    )
    assert nav.neighbor_from_point((190, 160), "right") is None
    assert nav.neighbor_from_point((190, 160), "left") is None
    assert nav.neighbor_from_point((190, 160), "up") is None


def test_scroll_scope_entry_edge_row_and_same_scope_scroll_walk(qapp, qtbot):
    host = QWidget()
    host.resize(500, 360)
    pane = QScrollArea(host)
    pane.setGeometry(20, 20, 300, 120)
    pane.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    inner = QWidget()
    inner.resize(280, 600)
    pane.setWidget(inner)
    buttons: list[_Cell] = []
    for index, y in enumerate((10, 70, 130, 190, 250, 310)):
        button = _Cell(f"b{index}" if index < 5 else "reset_all", inner)
        button.setGeometry(10, y, 200, 30)
        button.show()
        buttons.append(button)
    inner.show()
    pane.show()
    external = _cell(host, "external", 40, 250, 120, 30)
    _show(host, qtbot, qapp)
    assert pane.verticalScrollBar().maximum() > 0
    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="editor",
                rows=[[NavigationControl(button)] for button in buttons]
                + [[NavigationControl(external)]],
            )
        ],
        kind="base",
    )
    snapshot = build_nav_snapshot(node, host)
    scope = next(iter(snapshot.scopes))
    up_target = scope_entry(snapshot, scope, "up")
    down_target = scope_entry(snapshot, scope, "down")
    assert up_target is not None and up_target.widget is buttons[-1]
    assert down_target is not None and down_target.widget is buttons[0]

    external.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    _key(qapp, external, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is buttons[-1], (
        "external Up enters the scroll scope on its declared last row"
    )
    assert pane.verticalScrollBar().value() > 0
    for expected in reversed(buttons[:-1]):
        _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Up)
        assert QApplication.focusWidget() is expected
    assert pane.verticalScrollBar().value() == 0


def test_declared_row_off_band_arrow_is_no_move_and_matches_select_target(
    qapp, qtbot
):
    host = QWidget()
    host.resize(600, 320)
    src = _cell(host, "src", 100, 100, 100, 40)
    off = _cell(host, "off", 400, 150, 40, 30)
    _show(host, qtbot, qapp)
    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[[NavigationControl(src)], [NavigationControl(off)]],
            )
        ],
        kind="base",
    )
    snapshot = build_nav_snapshot(node, host)
    src_target = snapshot.target_for(src)
    assert src_target is not None
    assert select_target(
        snapshot, src_target, "down", exclude=(src_target,)
    ) is None

    src.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    _key(qapp, src, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is src, (
        "declared row order must not bypass the strict band gate: an off-band "
        "next-row control is not a directional target"
    )
    _key(qapp, src, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is src


def test_same_declared_row_off_band_left_right_does_not_jump(qapp, qtbot):
    host = QWidget()
    host.resize(600, 360)
    left = _cell(host, "left", 100, 100, 80, 30)
    far = _cell(host, "far", 400, 300, 80, 30)
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="row",
                rows=[[NavigationControl(left), NavigationControl(far)]],
            )
        ],
        kind="base",
    )
    left.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    _key(qapp, left, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is left, (
        "same declared row must not jump to an off-band column; strict band "
        "is the axis gate, not declared col±1 adjacency"
    )


def test_wrap_policy_ranks_wrapped_row_through_select_target(qapp, qtbot):
    host = QWidget()
    host.resize(500, 240)
    left_off_band = _cell(host, "left_off_band", 20, 100, 50, 28)
    near = _cell(host, "near", 200, 20, 50, 28)
    source = _cell(host, "source", 300, 20, 50, 28)
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="row",
                rows=[
                    [
                        NavigationControl(left_off_band),
                        NavigationControl(near),
                        NavigationControl(source),
                    ]
                ],
                edges={"right": "wrap"},
            )
        ],
        kind="base",
    )
    source.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    _key(qapp, source, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is near, (
        "explicit wrap policy must rank wrapped cells through strict "
        "select_target (near is on the y-band, left_off_band is off-band)"
    )


def test_region_edge_horizontal_entry_uses_declared_column_order(qapp, qtbot):
    host = QWidget()
    host.resize(700, 200)
    source = _cell(host, "source", 520, 40, 80, 28)
    col0_geom_right = _cell(host, "col0_geom_right", 300, 40, 80, 28)
    col1_geom_left = _cell(host, "col1_geom_left", 100, 40, 80, 28)
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="src",
                rows=[[NavigationControl(source)]],
                edges={"left": "dst"},
            ),
            NavigationRegion(
                layout="rows",
                id="dst",
                rows=[
                    [
                        NavigationControl(col0_geom_right),
                        NavigationControl(col1_geom_left),
                    ]
                ],
            ),
        ],
        kind="base",
    )
    source.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    _key(qapp, source, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is col1_geom_left, (
        "horizontal region entry lands the declared entering-edge column "
        "through scope_entry, never a center-x override of select_target"
    )


def test_region_edge_vertical_uses_strict_band_not_first_row(qapp, qtbot):
    host = QWidget()
    host.resize(600, 300)
    source = _cell(host, "source", 100, 20, 80, 28)
    row0_off_band = _cell(host, "row0_off_band", 400, 50, 80, 28)
    row1_in_band = _cell(host, "row1_in_band", 100, 50, 80, 28)
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="src",
                rows=[[NavigationControl(source)]],
                edges={"down": "dst"},
            ),
            NavigationRegion(
                layout="rows",
                id="dst",
                rows=[
                    [NavigationControl(row0_off_band)],
                    [NavigationControl(row1_in_band)],
                ],
            ),
        ],
        kind="base",
    )
    source.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    _key(qapp, source, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is row1_in_band, (
        "vertical region-id entry must use strict-band select_target over the "
        "target region, not the first declared row"
    )


def test_destroyed_control_in_next_row_is_strict_band_no_move(qapp, qtbot):
    host = QWidget()
    host.resize(500, 300)
    a = _cell(host, "a", 10, 10, 80, 28)
    b = _cell(host, "b", 110, 10, 80, 28)
    c = _cell(host, "c", 10, 90, 80, 28)
    d = _cell(host, "d", 110, 90, 80, 28)
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="grid",
                id="grid",
                rows=[
                    [NavigationControl(a), NavigationControl(b)],
                    [NavigationControl(c), NavigationControl(d)],
                ],
            )
        ],
        kind="base",
    )
    c.deleteLater()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    a.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    _key(qapp, a, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is a, (
        "after c is destroyed, d is the only next-row control and is off-band "
        "from a: strict band consumes instead of a declared-row fallback"
    )


def test_same_y_declared_rows_down_strict_no_move(qapp, qtbot):
    host = QWidget()
    host.resize(400, 200)
    right = _cell(host, "right", 110, 10, 80, 28)
    left = _cell(host, "left", 10, 10, 80, 28)
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[[NavigationControl(right)], [NavigationControl(left)]],
            )
        ],
        kind="base",
    )
    right.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    _key(qapp, right, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is right, (
        "same-y declared rows have no vertical strict-band target"
    )


def test_cross_container_off_band_down_strict_no_move(qapp, qtbot):
    host = QWidget()
    host.resize(400, 400)
    qtbot.addWidget(host)
    outer = QVBoxLayout(host)
    outer.setContentsMargins(0, 0, 0, 0)
    pane = QScrollArea(host)
    inner = QWidget()
    pane.setWidget(inner)
    pane.setWidgetResizable(True)
    pane.show()
    inner_layout = QVBoxLayout(inner)
    pane_row = QWidget(inner)
    pane_row.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    inner_layout.addWidget(pane_row)
    sibling = QWidget(host)
    sibling.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    outer.addWidget(sibling)
    outer.addWidget(pane)
    pane_row.show()
    sibling.show()
    _show(host, qtbot, qapp)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[
                    [NavigationControl(pane_row)],
                    [NavigationControl(sibling)],
                ],
            )
        ],
        kind="base",
    )
    pane_row.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    _key(qapp, pane_row, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is pane_row, (
        "sibling lies behind/above pane_row: explicit rows must not bypass "
        "the strict-band axis gate"
    )


def _scoped_cards_host(qapp, qtbot):
    host = QWidget()
    host.resize(600, 420)
    pane = QScrollArea(host)
    pane.setGeometry(20, 20, 360, 220)
    pane.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    inner = QWidget()
    inner.resize(340, 900)
    pane.setWidget(inner)
    cards: list[_Cell] = []
    for index, y in enumerate((10, 100, 190, 280, 370, 460, 550, 640)):
        card = _Cell(f"card{index}", inner)
        card.setGeometry(10, y, 300, 70)
        card.show()
        cards.append(card)
    inner.show()
    pane.show()
    outer = _cell(host, "outer", 40, 300, 140, 30)
    _show(host, qtbot, qapp)
    assert pane.verticalScrollBar().maximum() > 0
    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="cards",
                rows=[[NavigationControl(card)] for card in cards],
            ),
            NavigationRegion(
                layout="rows",
                id="outer",
                rows=[[NavigationControl(outer)]],
            ),
        ],
        kind="base",
    )
    snapshot = build_nav_snapshot(node, host)
    return host, pane, inner, cards, outer, snapshot


def test_free_click_inside_scroll_scope_viewport_realizes_scope_arrow(
    qapp, qtbot
):
    host, pane, inner, cards, outer, snapshot = _scoped_cards_host(qapp, qtbot)
    scope = next(iter(snapshot.scopes))
    viewport = pane.viewport()
    viewport_rect = viewport.geometry()
    assert scope == id(viewport)
    card0 = cards[0].mapTo(host, cards[0].rect().topLeft())
    gap = QPoint(card0.x() + 60, card0.y() + 80)
    assert select_target(
        snapshot, NavPoint(gap.x(), gap.y()), "down", scope=scope
    ).widget is cards[1]
    assert select_target(
        snapshot, NavPoint(gap.x(), gap.y()), "down"
    ).widget is outer
    assert viewport_rect.width() > 0

    outer.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    _click(viewport, qapp, viewport.mapFrom(host, gap))
    _key(qapp, outer, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is cards[1], (
        "free click inside a scroll scope must arrow within that scope"
    )
    assert NavigationManager.get_instance()._realign.last_realign_outcome == "transition"


def test_free_click_inside_scroll_scope_blank_gap_and_blank_right(
    qapp, qtbot
):
    host, pane, inner, cards, outer, snapshot = _scoped_cards_host(qapp, qtbot)
    scope = next(iter(snapshot.scopes))
    card0 = cards[0].mapTo(host, cards[0].rect().topLeft())
    gap_host = QPoint(card0.x() + 60, card0.y() + 80)
    expected_gap = select_target(
        snapshot, NavPoint(gap_host.x(), gap_host.y()), "down", scope=scope
    )
    assert expected_gap is not None and expected_gap.widget is cards[1]

    outer.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    _click(pane.viewport(), qapp, pane.viewport().mapFrom(host, gap_host))
    _key(qapp, outer, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is expected_gap.widget
    assert NavigationManager.get_instance()._realign.last_realign_outcome == "transition"

    outer.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    blank_left = QPoint(25, card0.y() + 30)
    expected_right = select_target(
        snapshot, NavPoint(blank_left.x(), blank_left.y()), "right", scope=scope
    )
    assert expected_right is not None and expected_right.widget is cards[0]
    _click(pane.viewport(), qapp, pane.viewport().mapFrom(host, blank_left))
    _key(qapp, outer, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is cards[0]
    assert NavigationManager.get_instance()._realign.last_realign_outcome == "transition"


def test_free_click_inside_scroll_scope_no_in_band_target_is_free_consume(
    qapp, qtbot
):
    host, pane, inner, cards, outer, snapshot = _scoped_cards_host(qapp, qtbot)
    scope = next(iter(snapshot.scopes))
    # Point in the viewport right of all cards: horizontal band has no candidate.
    viewport = pane.viewport()
    no_band = QPoint(viewport.width() - 10, 40)
    assert (
        select_target(
            snapshot, NavPoint(no_band.x(), no_band.y()), "right", scope=scope
        )
        is None
    )
    outer.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    _click(viewport, qapp, no_band)
    _key(qapp, outer, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is outer
    assert NavigationManager.get_instance()._realign.last_realign_outcome == "free_consume"


def test_free_click_in_scope_boundary_and_declared_control_keep_scope(
    qapp, qtbot
):
    host, pane, inner, cards, outer, snapshot = _scoped_cards_host(qapp, qtbot)
    scope = next(iter(snapshot.scopes))
    # Click a declared control inside the scope: its own scope still applies.
    outer.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    _click(cards[1], qapp, QPoint(40, 30))
    _key(qapp, outer, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is cards[2]
    assert NavigationManager.get_instance()._realign.last_realign_outcome == "transition"

    assert scope_entry(snapshot, scope, "up").widget is cards[-1]
    assert scope_entry(snapshot, scope, "down").widget is cards[0]
