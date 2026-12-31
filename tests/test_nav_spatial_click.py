"""Click-origin realign through SpatialNavMap (real widgets, window-local rects)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea, QWidget

from sli_ui_toolkit.managers import (
    NavigationControl,
    NavigationManager,
    NavigationRegion,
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
    try:
        qtbot.waitExposed(host)
    except Exception:
        pass
    QApplication.setActiveWindow(host)
    for _ in range(5):
        qapp.processEvents()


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


def _cell(
    host: QWidget,
    label: str,
    x: int,
    y: int,
    w: int,
    h: int,
) -> _Cell:
    widget = _Cell(label, host)
    widget.setGeometry(x, y, w, h)
    widget.show()
    return widget


def _declare(host: QWidget, rows: list[list[QWidget]]):
    mgr = NavigationManager.get_instance()
    return mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="main",
                rows=[[NavigationControl(widget) for widget in row] for row in rows],
            )
        ],
        kind="base",
    )


def _window_map(mgr: NavigationManager, node, host: QWidget):
    from sli_ui_toolkit.ui.managers.navigation_model import build_nav_snapshot
    from sli_ui_toolkit.ui.managers.spatial_map import ControlEntry, SpatialNavMap

    snapshot = build_nav_snapshot(node, host)
    entries = []
    for target in snapshot.targets:
        rect = target.visible_rect
        if rect is None:
            continue
        entries.append(
            ControlEntry(
                rect=rect,
                control=target.control,
                key=target.key,
                region_id=target.region_id,
                row_idx=target.row_idx,
                label=target.label,
                order=target.order,
            )
        )
    return SpatialNavMap(
        (0.0, 0.0, float(host.width()), float(host.height())), entries
    )


def _picker_cards(qapp, qtbot):
    host = QWidget()
    host.resize(1084, 686)
    card1 = _cell(host, "Image Compare", 156, 327, 928, 76)
    card2 = _cell(host, "Multi Compare", 156, 413, 928, 76)
    card3 = _cell(host, "Video Compare", 156, 499, 928, 76)
    _show(host, qtbot, qapp)
    node = _declare(host, [[card1], [card2], [card3]])
    return host, card1, card2, card3, node


def test_session_picker_blank_above_cards_down_lands_first_card_one_step(
    qapp, qtbot
):
    host, card1, card2, _card3, node = _picker_cards(qapp, qtbot)
    focused = QApplication.focusWidget()
    if focused is not None:
        focused.clearFocus()
        qapp.processEvents()
    app = QApplication.instance()
    seen: list[QWidget] = []

    def _on_focus(_old, new) -> None:
        if new is not None:
            seen.append(new)

    app.focusChanged.connect(_on_focus)
    try:
        _click(host, qapp, QPoint(620, 205))
        _key(qapp, host, Qt.Key.Key_Down)
        assert QApplication.focusWidget() is card1, (
            "blank-above-cards click then Down must land the first card, not the second"
        )
        card_visits = [w for w in seen if isinstance(w, _Cell)]
        assert card_visits == [card1], (
            "one arrow press must perform exactly one focus transition, never "
            "realign-to-card1 then dispatch-to-card2"
        )
    finally:
        app.focusChanged.disconnect(_on_focus)


def test_session_picker_gap_between_cards_down_lands_second_card(qapp, qtbot):
    host, card1, card2, card3, _node = _picker_cards(qapp, qtbot)

    _click(host, qapp, QPoint(900, 405))
    _key(qapp, host, Qt.Key.Key_Down)

    focused = QApplication.focusWidget()
    assert focused is card2, (
        f"gap between card1/card2 then Down must land card2, got {type(focused).__name__}"
    )
    assert focused is not card1 and focused is not card3


def test_session_picker_click_inside_first_card_hit_at_and_down_second(qapp, qtbot):
    host, card1, card2, _card3, node = _picker_cards(qapp, qtbot)
    mgr = NavigationManager.get_instance()
    nav_map = _window_map(mgr, node, host)

    upper = QPoint(556, 347)
    lower = QPoint(556, 387)
    for point in (upper, lower):
        hit = nav_map.hit_at((point.x(), point.y()))
        assert hit is not None, f"click point {point} must map to card1"
        assert hit.control.widget is card1
        assert nav_map.neighbor_from_point((point.x(), point.y()), "down").control.widget is card2

    _click(card1, qapp, QPoint(400, 20))
    _key(qapp, QApplication.focusWidget() or card1, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is card2

    _click(card1, qapp, QPoint(400, 60))
    _key(qapp, QApplication.focusWidget() or card1, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is card2


def test_wide_control_right_prefers_rect_overlap_over_center_distance(qapp, qtbot):
    host = QWidget()
    host.resize(700, 300)
    wide = _cell(host, "wide", 100, 100, 300, 40)
    tall = _cell(host, "tall-overlap", 450, 0, 100, 140)
    close_center = _cell(host, "close-center", 500, 136, 80, 8)
    _show(host, qtbot, qapp)
    node = _declare(host, [[wide, tall, close_center]])
    nav_map = _window_map(NavigationManager.get_instance(), node, host)

    hit = nav_map.hit_at((390, 135))
    assert hit is not None and hit.control.widget is wide

    _click(wide, qapp, QPoint(290, 35))
    _key(qapp, QApplication.focusWidget() or wide, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is tall, (
        "Right from a click point inside a wide control must prefer the rect "
        "overlapping the click y (tall), not the candidate with nearer center y"
    )


def test_multi_column_left_right_follows_rect_edges(qapp, qtbot):
    host = QWidget()
    host.resize(640, 300)
    left = _cell(host, "left", 20, 100, 100, 40)
    middle = _cell(host, "middle", 200, 100, 100, 40)
    right = _cell(host, "right", 380, 100, 100, 40)
    _show(host, qtbot, qapp)
    _declare(host, [[left, middle, right]])

    _click(middle, qapp)
    _key(qapp, QApplication.focusWidget() or middle, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is right

    _click(middle, qapp)
    _key(qapp, QApplication.focusWidget() or middle, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is left


def test_canvas_free_space_down_lands_save_result_below_toolbar(qapp, qtbot):
    host = QWidget()
    host.resize(1000, 760)
    toolbar_left = _cell(host, "toolbar-left", 400, 96, 40, 36)
    toolbar_record = _cell(host, "toolbar-record", 480, 96, 40, 36)
    toolbar_right = _cell(host, "toolbar-right", 580, 96, 40, 36)
    edit1 = _cell(host, "edit1", 100, 620, 120, 34)
    edit2 = _cell(host, "edit2", 300, 620, 120, 34)
    save = _cell(host, "Save Result", 10, 661, 980, 33)
    canvas = _cell(host, "canvas", 0, 156, 1000, 422)
    _show(host, qtbot, qapp)
    _declare(
        host,
        [
            [toolbar_left, toolbar_record, toolbar_right],
            [edit1, edit2],
            [save],
        ],
    )
    app = QApplication.instance()
    seen: list[QWidget] = []

    def _on_focus(_old, new) -> None:
        if new is not None:
            seen.append(new)

    app.focusChanged.connect(_on_focus)
    try:
        _click(canvas, qapp, QPoint(500, 30))
        seen.clear()
        _key(qapp, QApplication.focusWidget() or canvas, Qt.Key.Key_Down)
        assert QApplication.focusWidget() is save, (
            "free-space canvas click then Down must reach Save Result below the toolbar"
        )
        assert edit1 not in seen and edit2 not in seen, (
            "free-space Down must transition directly to the map neighbor"
        )
    finally:
        app.focusChanged.disconnect(_on_focus)


def test_scroll_clipped_hits_are_excluded_and_clipped_rects_used(qapp, qtbot):
    host = QWidget()
    host.resize(600, 420)
    pane = QScrollArea(host)
    pane.setGeometry(50, 100, 300, 150)
    pane.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    inner = QWidget()
    inner.resize(280, 600)
    pane.setWidget(inner)
    first = _Cell("first", inner)
    first.setGeometry(10, 10, 100, 30)
    partial = _Cell("partial", inner)
    partial.setGeometry(10, 120, 100, 60)
    outside = _Cell("outside", inner)
    outside.setGeometry(10, 400, 100, 30)
    for child in (first, partial, outside):
        child.show()
    inner.show()
    pane.show()
    _show(host, qtbot, qapp)
    node = _declare(host, [[first], [partial], [outside]])
    mgr = NavigationManager.get_instance()
    nav_map = _window_map(mgr, node, host)

    widgets = [entry.control.widget for entry in nav_map.entries]
    assert first in widgets and partial in widgets
    assert outside not in widgets, "scroll-clipped control must not enter the map"
    partial_entry = next(
        entry for entry in nav_map.entries if entry.control.widget is partial
    )
    assert 0 < partial_entry.rect[3] < 60, (
        "partially scrolled control rect must be clipped to the visible viewport"
    )
    first_entry = next(
        entry for entry in nav_map.entries if entry.control.widget is first
    )
    assert nav_map.neighbor_from_control(first_entry.control, "down").control.widget is partial
    assert nav_map.neighbor_from_control(partial_entry.control, "down") is None

    _click(first, qapp)
    _key(qapp, QApplication.focusWidget() or first, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is partial


def test_click_maps_global_to_window_local_with_nonzero_window_position(
    qapp, qtbot
):
    host = QWidget()
    host.resize(600, 420)
    host.move(173, 127)
    card1 = _cell(host, "card1", 50, 100, 200, 60)
    card2 = _cell(host, "card2", 50, 170, 200, 60)
    card3 = _cell(host, "card3", 50, 240, 200, 60)
    _show(host, qtbot, qapp)
    assert (host.pos().x(), host.pos().y()) != (0, 0)
    node = _declare(host, [[card1], [card2], [card3]])
    nav_map = _window_map(NavigationManager.get_instance(), node, host)

    entry = next(e for e in nav_map.entries if e.control.widget is card1)
    assert entry.rect[:2] == (50.0, 100.0), (
        "map rects must be window-local, independent of the window position"
    )

    _click(host, qapp, QPoint(60, 50))
    _key(qapp, host, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is card1, (
        "global click coordinates must be mapped to window-local before querying "
        "the map (a raw-global shift would land card3)"
    )


def test_click_inside_already_focused_control_moves_one_neighbor(qapp, qtbot):
    host = QWidget()
    host.resize(400, 360)
    card1 = _cell(host, "card1", 60, 80, 180, 60)
    card2 = _cell(host, "card2", 60, 160, 180, 60)
    card3 = _cell(host, "card3", 60, 240, 180, 60)
    _show(host, qtbot, qapp)
    _declare(host, [[card1], [card2], [card3]])

    card1.setFocus(Qt.FocusReason.OtherFocusReason)
    for _ in range(5):
        qapp.processEvents()
    assert QApplication.focusWidget() is card1

    _click(card1, qapp)
    _key(qapp, QApplication.focusWidget() or card1, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is card2, (
        "a click on the already-focused card must still perform one neighbor "
        "transition, not a double step to card3"
    )


def test_transient_layer_dismissal_still_cancels_pending_click(qapp, qtbot):
    host = QWidget()
    host.resize(520, 300)
    a = _cell(host, "a", 20, 20, 80, 28)
    b = _cell(host, "b", 140, 20, 80, 28)
    popup = QWidget(host)
    popup.setGeometry(0, 0, 180, 120)
    popup.show()
    label = QLabel("pop", popup)
    label.setGeometry(20, 20, 120, 40)
    label.show()
    p1 = _cell(popup, "p1", 10, 80, 60, 24)
    p2 = _cell(popup, "p2", 100, 80, 60, 24)
    _show(host, qtbot, qapp)

    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="base",
                rows=[[NavigationControl(a), NavigationControl(b)]],
            )
        ],
        kind="base",
    )
    b.setFocus(Qt.FocusReason.OtherFocusReason)
    for _ in range(5):
        qapp.processEvents()
    assert QApplication.focusWidget() is b

    popup_node = mgr.push_layer(
        popup,
        kind="popup",
        regions=[
            NavigationRegion(
                layout="rows",
                id="popup",
                rows=[[NavigationControl(p1), NavigationControl(p2)]],
            )
        ],
        on_close=popup.hide,
    )
    _click(label, qapp, QPoint(30, 20))
    assert mgr._realign.realign_pending is True
    assert mgr._realign.last_click_layer is popup_node

    assert mgr.pop_layer(popup_node) is True
    assert mgr._realign.realign_pending is False
    assert mgr.click_origin() is None
    _key(qapp, b, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is b


def test_base_surface_refresh_preserves_map_click_origin(qapp, qtbot):
    host = QWidget()
    host.resize(560, 300)
    top = _cell(host, "top", 20, 20, 100, 30)
    left = _cell(host, "left", 20, 70, 100, 30)
    right = _cell(host, "right", 300, 70, 100, 30)
    _show(host, qtbot, qapp)

    mgr = NavigationManager.get_instance()
    old_node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="main",
                rows=[[NavigationControl(top)], [NavigationControl(left), NavigationControl(right)]],
            )
        ],
        kind="base",
    )
    _click(host, qapp, QPoint(320, 40))
    assert mgr._realign.realign_pending is True
    assert mgr._realign.last_click_layer is old_node

    added = _cell(host, "added", 20, 130, 100, 30)
    new_node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="main",
                rows=[
                    [NavigationControl(top)],
                    [NavigationControl(left), NavigationControl(right)],
                    [NavigationControl(added)],
                ],
            )
        ],
        kind="base",
    )
    assert new_node is not old_node
    assert mgr._realign.realign_pending is True
    assert mgr._realign.last_click_layer is new_node

    _key(qapp, host, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is right
    assert right._keyboard_focus is True
    assert left._keyboard_focus is False
