"""Host-integration parity tests for SpatialNavMap navigation geometry.

Covers nested control containment (row with child buttons), gap-primary
control row ordering, point-source center fallback when the strict rect-edge
gate is empty, scroll-offscreen declared controls, reciprocal vertical walk,
and the preserved Session Picker / Image Compare click-origin sequences.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea, QWidget

from sli_ui_toolkit.managers import (
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)
from sli_ui_toolkit.ui.managers.spatial_map import ControlEntry, SpatialNavMap


class _Cell(QWidget):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self._keyboard_focus = False
        self._last_focus_reason = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        event.ignore()


def _entry(key: str, rect, **kwargs) -> ControlEntry:
    kwargs.setdefault("label", key)
    return ControlEntry(rect=rect, control=key, key=key, **kwargs)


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


def _focus(qapp, widget: QWidget) -> None:
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is widget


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


def _declare(host: QWidget, rows: list[list[QWidget]], region_id: str = "main"):
    mgr = NavigationManager.get_instance()
    return mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id=region_id,
                rows=[[NavigationControl(widget) for widget in row] for row in rows],
            )
        ],
        kind="base",
    )


def test_nested_control_prefers_contained_children_in_direction():
    nav = SpatialNavMap.from_hits(
        [
            _entry("row", (20, 20, 400, 60)),
            _entry("btn_minus", (320, 36, 36, 28)),
            _entry("btn_plus", (364, 36, 36, 28)),
            _entry("panel_row", (440, 20, 400, 60)),
        ],
        (0, 0, 900, 200),
    )
    assert nav.neighbor_from_control("row", "right").key == "btn_minus"
    assert nav.neighbor_from_control("btn_minus", "right").key == "btn_plus"
    assert nav.neighbor_from_control("btn_plus", "right").key == "panel_row"
    assert nav.neighbor_from_control("panel_row", "right") is None
    assert nav.neighbor_from_control("btn_plus", "left").key == "btn_minus"
    assert nav.neighbor_from_control("panel_row", "left").key == "row"


def test_nested_control_widget_walk_right_through_children_and_back(
    qapp, qtbot
):
    host = QWidget()
    host.resize(900, 200)
    row = _Cell("row", host)
    row.setGeometry(20, 20, 400, 60)
    row.show()
    minus = _Cell("btn_minus", row)
    minus.setGeometry(300, 16, 36, 28)
    minus.show()
    plus = _Cell("btn_plus", row)
    plus.setGeometry(344, 16, 36, 28)
    plus.show()
    panel = _cell(host, "panel_row", 440, 20, 400, 60)
    _show(host, qtbot, qapp)
    _declare(host, [[row, minus, plus, panel]])

    _focus(qapp, row)
    _key(qapp, row, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is minus, (
        "Right from a parent row must enter its contained child buttons "
        "nearest along the direction before any external panel control"
    )
    _key(qapp, minus, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is plus
    _key(qapp, plus, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is panel
    _key(qapp, panel, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is panel, "Right at the edge consumes"

    _focus(qapp, panel)
    _key(qapp, panel, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is plus
    _key(qapp, plus, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is minus
    _key(qapp, minus, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is row


def test_gap_primary_prefers_near_row_over_far_wide_overlap():
    nav = SpatialNavMap.from_hits(
        [
            _entry("close", (400, 20, 40, 28)),
            _entry("near_res_row", (450, 54, 140, 30)),
            _entry("far_wide_tab_bar", (0, 120, 700, 30)),
        ],
        (0, 0, 700, 200),
    )
    target = nav.neighbor_from_control("close", "down")
    assert target is not None and target.key == "near_res_row"

    ctx = SpatialNavMap.from_hits(
        [
            _entry("header", (20, 20, 120, 30)),
            _entry("near_strip_restore", (160, 56, 120, 28)),
            _entry("far_action_bar_move", (0, 110, 500, 28)),
        ],
        (0, 0, 520, 180),
    )
    down = ctx.neighbor_from_control("header", "down")
    assert down is not None and down.key == "near_strip_restore"


def test_gap_primary_widget_title_bar_down_lands_near_row(qapp, qtbot):
    host = QWidget()
    host.resize(700, 300)
    close = _cell(host, "close", 400, 20, 40, 28)
    near = _cell(host, "near_res_row", 450, 54, 140, 30)
    far = _cell(host, "far_wide_tab_bar", 0, 120, 700, 30)
    _show(host, qtbot, qapp)
    _declare(host, [[close], [near, far]])

    _focus(qapp, close)
    _key(qapp, close, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is near, (
        "Down from close must prefer the near row's smaller directional gap "
        "over a far wide control whose perpendicular interval overlaps"
    )


def test_point_strict_empty_falls_back_to_directional_center():
    nav = SpatialNavMap.from_hits(
        [
            _entry("a", (100, 100, 80, 40)),
            _entry("b", (200, 100, 120, 40)),
        ],
        (0, 0, 400, 240),
    )
    # Point below the row with x spanning b's left half: no candidate edge
    # lies beyond point.x (strict Right gate empty), but b's center is ahead.
    point = (220, 160)
    target = nav.neighbor_from_point(point, "right", anchor_control=False)
    assert target is not None and target.key == "b"
    assert nav.neighbor_from_point(point, "right").key == "b"

    # No directional centers at all -> None (no nearest-center fallback).
    assert nav.neighbor_from_point((300, 160), "right", anchor_control=False) is None

    # Blank above full-width Session Picker cards: title/subtitle Right in the
    # left half of the card falls back to the first card's center.
    cards = SpatialNavMap.from_hits(
        [
            _entry("image_compare", (156, 327, 928, 76)),
            _entry("multi_compare", (156, 413, 928, 76)),
        ],
        (0, 0, 1084, 686),
    )
    first = cards.neighbor_from_point((300, 205), "right", anchor_control=False)
    assert first is not None and first.key == "image_compare"


def test_point_fallback_widget_label_below_right_lands_spanning_control(
    qapp, qtbot
):
    host = QWidget()
    host.resize(500, 240)
    a = _cell(host, "a", 50, 40, 80, 40)
    b = _cell(host, "b", 150, 40, 120, 40)
    label = QLabel("caption", host)
    label.setGeometry(20, 120, 300, 24)
    label.show()
    _show(host, qtbot, qapp)
    node = _declare(host, [[a, b]])
    mgr = NavigationManager.get_instance()

    _click(label, qapp, QPoint(160, 12))
    assert mgr._realign.realign_pending is True
    from sli_ui_toolkit.ui.managers.realign import build_spatial_map_for_node

    nav_map = build_spatial_map_for_node(mgr, node, host)
    window_point = (180, 132)
    assert nav_map.hit_at(window_point) is None
    expected = nav_map.neighbor_from_point(
        window_point, "right", anchor_control=False
    )
    assert expected is not None and expected.control.widget is b

    _key(qapp, host, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is b, (
        "click below the control row at an x spanning b's left half then Right "
        "must land b via the point center fallback"
    )


def test_runtime_walk_map_excludes_hidden_disabled_and_zero_size(qapp, qtbot):
    from sli_ui_toolkit.ui.managers.navigation_model import _WindowSpatialIndex

    host = QWidget()
    host.resize(500, 300)
    visible = _cell(host, "visible", 40, 40, 160, 30)
    disabled = _cell(host, "disabled", 40, 100, 160, 30)
    disabled.setEnabled(False)
    hidden = _cell(host, "hidden", 40, 160, 160, 30)
    hidden.hide()
    zero = _cell(host, "zero", 40, 210, 0, 0)
    page = QWidget(host)
    page.setGeometry(0, 0, 500, 300)
    page_child = _Cell("hidden_page_child", page)
    page_child.setGeometry(40, 240, 160, 30)
    page_child.show()
    page.hide()
    _show(host, qtbot, qapp)
    node = NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="main",
                rows=[
                    [NavigationControl(widget)]
                    for widget in (visible, disabled, hidden, zero, page_child)
                ],
            )
        ],
        kind="base",
    )
    spatial = _WindowSpatialIndex(node, host)
    nav_map = spatial.full_map()
    assert nav_map is not None
    assert [entry.label for entry in nav_map.entries] == ["visible"]


def _scroll_fixture(qapp, qtbot):
    host = QWidget()
    host.resize(500, 340)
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
    _show(host, qtbot, qapp)
    node = _declare(host, [[button] for button in buttons], region_id="settings")
    return host, pane, buttons, node


def test_scroll_offscreen_controls_enter_runtime_walk_map(qapp, qtbot):
    from sli_ui_toolkit.ui.managers.navigation_model import _WindowSpatialIndex

    host, pane, buttons, node = _scroll_fixture(qapp, qtbot)
    assert pane.verticalScrollBar().maximum() > 0
    spatial = _WindowSpatialIndex(node, host)
    nav_map = spatial.full_map()
    assert nav_map is not None
    labels = [entry.label for entry in nav_map.entries]
    assert labels == ["b0", "b1", "b2", "b3", "b4", "reset_all"], labels
    last_rect = next(
        entry.rect for entry in nav_map.entries if entry.label == "reset_all"
    )
    assert last_rect[1] + last_rect[3] > host.height(), (
        "scroll-offscreen entries keep their unclipped layout rect"
    )
    assert (
        nav_map.window_rect[1] + nav_map.window_rect[3]
        >= last_rect[1] + last_rect[3]
    ), "map bounds cover the window union offscreen entries"
    down = nav_map.neighbor_from_control(buttons[1], "down")
    assert down is not None and down.control is buttons[2]


def test_scroll_offscreen_walk_down_reaches_reset_and_up_retraces(
    qapp, qtbot
):
    host, pane, buttons, _node = _scroll_fixture(qapp, qtbot)
    _focus(qapp, buttons[0])
    scrollbar = pane.verticalScrollBar()
    assert scrollbar.value() == 0

    visited = []
    for _ in range(5):
        _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Down)
        focused = QApplication.focusWidget()
        assert focused is not None
        visited.append(focused)
    assert visited == buttons[1:], (
        "Down must walk every declared row including scroll-offscreen buttons"
    )
    assert buttons[-1] in visited
    assert scrollbar.value() > 0, "focusing offscreen targets must scroll them in"
    viewport_rect = pane.viewport().rect()
    last_local = buttons[-1].mapTo(pane.viewport(), QPoint(0, 0))
    assert viewport_rect.intersects(
        QRect(last_local, buttons[-1].size())
    ), "focused offscreen target is scrolled into the viewport"

    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is buttons[-1], "Down at last row consumes"

    for expected in reversed(buttons[:-1]):
        _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Up)
        assert QApplication.focusWidget() is expected, (
            "Up must retrace the reverse geometry sequence"
        )
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is buttons[0]


def test_region_edge_horizontal_crossing_lands_on_target_row_edge_cell(
    qapp, qtbot
):
    host = QWidget()
    host.resize(750, 260)
    left_root = _Cell("left_row", host)
    left_root.setGeometry(55, 101, 140, 34)
    left_root.show()
    left_minus = _Cell("btn_minus", left_root)
    left_minus.setGeometry(86, 6, 22, 22)
    left_minus.show()
    left_plus = _Cell("btn_plus", left_root)
    left_plus.setGeometry(114, 6, 22, 22)
    left_plus.show()
    right_root = _cell(host, "right_row", 455, 101, 140, 34)
    _show(host, qtbot, qapp)
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="unified-left",
                rows=[
                    [
                        NavigationControl(left_root),
                        NavigationControl(left_minus),
                        NavigationControl(left_plus),
                    ]
                ],
                edges={"left": "consume", "right": "unified-right"},
            ),
            NavigationRegion(
                layout="rows",
                id="unified-right",
                rows=[[NavigationControl(right_root)]],
                edges={"left": "unified-left", "right": "consume"},
            ),
        ],
        kind="base",
    )

    _focus(qapp, left_root)
    _key(qapp, left_root, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is left_minus
    _key(qapp, left_minus, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is left_plus
    _key(qapp, left_plus, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is right_root
    _key(qapp, right_root, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is right_root, "Right at band end consumes"

    _key(qapp, right_root, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is left_plus, (
        "crossing from the right into a declared multi-cell row must land on "
        "the row's rightmost cell, not its backdrop row root"
    )
    _key(qapp, left_plus, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is left_minus
    _key(qapp, left_minus, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is left_root
    _key(qapp, left_root, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is left_root, "Left at band start consumes"


def test_scroll_scope_blocks_outside_hijack_and_keeps_edge_fallback(
    qapp, qtbot
):
    host = QWidget()
    host.resize(1300, 700)
    sidebar = _cell(host, "sidebar", 16, 90, 180, 28)
    footer = _cell(host, "footer_action", 992, 569, 150, 32)
    pane = QScrollArea(host)
    pane.setGeometry(222, 52, 978, 500)
    pane.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    inner = QWidget()
    inner.resize(964, 2925)
    pane.setWidget(inner)
    filter_cell = _Cell("filter", inner)
    filter_cell.setGeometry(0, 0, 952, 32)
    filter_cell.show()
    chord_captures: list[_Cell] = []
    chord_resets: list[_Cell] = []
    for index in range(20):
        y = 52 + index * 40 if index < 12 else 700 + (index - 12) * 40
        capture = _Cell(f"capture_{index}", inner)
        capture.setGeometry(700, y, 150, 32)
        capture.show()
        reset_btn = _Cell(f"chord_reset_{index}", inner)
        reset_btn.setGeometry(870, y, 70, 32)
        reset_btn.show()
        chord_captures.append(capture)
        chord_resets.append(reset_btn)
    reset_all = _Cell("reset_all", inner)
    reset_all.setGeometry(0, 2893, 200, 32)
    reset_all.show()
    inner.show()
    pane.show()
    _show(host, qtbot, qapp)
    assert pane.verticalScrollBar().maximum() > 0
    rows: list[list[NavigationControl]] = [[NavigationControl(filter_cell)]]
    for capture, reset_btn in zip(chord_captures, chord_resets):
        rows.append([NavigationControl(capture), NavigationControl(reset_btn)])
    rows.append([NavigationControl(reset_all)])
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="settings",
                rows=rows,
                edges={"down": "actions"},
            ),
            NavigationRegion(
                layout="rows",
                id="actions",
                rows=[[NavigationControl(footer)]],
            ),
            NavigationRegion(
                layout="rows",
                id="sidebar",
                rows=[[NavigationControl(sidebar)]],
            ),
        ],
        kind="base",
    )

    _focus(qapp, filter_cell)
    scrollbar = pane.verticalScrollBar()
    assert scrollbar.value() == 0
    visited: list[QWidget] = []
    for _ in range(len(chord_captures) + 1):
        _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Down)
        focused = QApplication.focusWidget()
        assert focused is not None
        visited.append(focused)
    assert visited == [*chord_captures, reset_all], (
        "Down must walk the scroll-scoped settings rows only, without jumping "
        "to the outside sidebar or overlapping footer"
    )
    assert sidebar not in visited and footer not in visited
    assert scrollbar.value() > 0

    reversed_visited: list[QWidget] = []
    for _ in range(len(chord_captures) + 1):
        _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Up)
        focused = QApplication.focusWidget()
        assert focused is not None
        reversed_visited.append(focused)
    assert reversed_visited[:-1] == visited[:-1][::-1], (
        "Up must retrace the exact reverse scroll-walk sequence"
    )
    assert reversed_visited[-1] is filter_cell

    _focus(qapp, reset_all)
    _key(qapp, reset_all, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is footer, (
        "with no same-scope target in the direction, the edge query falls back "
        "to the full window map and can leave the scroll page"
    )


def test_reciprocal_vertical_walk_down_up_retraces(qapp, qtbot):
    host = QWidget()
    host.resize(420, 360)
    first = _cell(host, "first", 60, 20, 200, 30)
    second = _cell(host, "second", 60, 120, 200, 30)
    third = _cell(host, "third", 60, 250, 200, 30)
    _show(host, qtbot, qapp)
    _declare(host, [[first], [second], [third]])

    _focus(qapp, first)
    _key(qapp, first, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is second
    _key(qapp, second, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is third
    _key(qapp, third, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is second
    _key(qapp, second, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is first


def test_session_picker_blank_gap_upper_lower_card_sequence_preserved():
    nav = SpatialNavMap.from_hits(
        [
            _entry("card1", (156, 327, 928, 76), row_idx=0),
            _entry("card2", (156, 413, 928, 76), row_idx=1),
            _entry("card3", (156, 499, 928, 76), row_idx=2),
        ],
        (0, 0, 1084, 686),
    )
    blank = nav.neighbor_from_point((620, 205), "down")
    assert blank is not None and blank.key == "card1"
    gap = nav.neighbor_from_point((900, 405), "down")
    assert gap is not None and gap.key == "card2"
    for point in ((600, 350), (600, 395)):
        hit = nav.hit_at(point)
        assert hit is not None and hit.key == "card1"
        assert nav.neighbor_from_point(point, "down").key == "card2"
        assert (
            nav.neighbor_from_point(point, "down", anchor_control=False).key
            == "card2"
        )


def test_canvas_save_result_and_wide_click_x_preserved():
    canvas_map = SpatialNavMap.from_hits(
        [
            _entry("toolbar-left", (400, 96, 40, 36)),
            _entry("toolbar-record", (480, 96, 40, 36)),
            _entry("toolbar-right", (580, 96, 40, 36)),
            _entry("edit1", (100, 620, 120, 34)),
            _entry("edit2", (300, 620, 120, 34)),
            _entry("save", (10, 661, 980, 33)),
        ],
        (0, 0, 1000, 760),
    )
    # Canvas free-space click point (500, 186) then Down still lands Save Result.
    save = canvas_map.neighbor_from_point((500, 186), "down", anchor_control=False)
    assert save is not None and save.key == "save"

    wide_map = SpatialNavMap.from_hits(
        [
            _entry("wide", (100, 100, 300, 40)),
            _entry("tall-overlap", (450, 0, 100, 140)),
            _entry("close-center", (500, 136, 80, 8)),
        ],
        (0, 0, 700, 300),
    )
    # Wide control click point Right keeps perpendicular overlap over center.
    right = wide_map.neighbor_from_point((390, 135), "right", anchor_control=False)
    assert right is not None and right.key == "tall-overlap"


def _scroll_overlap_fixture(qapp, qtbot):
    """Scrolled pane whose offscreen row layout rects spill onto outer rows.

    Mirrors the video editor geometry: a scroll viewport holds rows whose
    unclipped layout rectangles extend across an external export row, a
    toolbar row and a timeline scroll area, and the bottom row sits strictly
    inside the timeline rectangle.
    """
    host = QWidget()
    host.resize(800, 800)
    pane = QScrollArea(host)
    pane.setGeometry(384, 305, 375, 128)
    pane.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    inner = QWidget()
    inner.resize(360, 413)
    pane.setWidget(inner)
    pane_rows = [
        ("row_export_container", 11, 40, 351, 33),
        ("row_export_codec", 11, 105, 351, 33),
        ("row_export_pixel_format", 11, 170, 351, 33),
        ("row_export_quality_mode", 11, 235, 351, 33),
        ("row_export_quality_value", 11, 300, 80, 32),
        ("row_export_preset", 11, 364, 351, 33),
    ]
    rows_by_name: dict[str, _Cell] = {}
    for name, x, y, w, h in pane_rows:
        cell = _Cell(name, inner)
        cell.setGeometry(x, y, w, h)
        cell.show()
        rows_by_name[name] = cell
    inner.show()
    pane.show()

    top_tab = _cell(host, "TopTabBar", 40, 220, 200, 30)
    export_row = _cell(host, "export_row", 373, 466, 397, 48)
    toolbar_frame = _cell(host, "toolbar_frame", 18, 539, 36, 36)
    timeline_area = QScrollArea(host)
    timeline_area.setGeometry(8, 582, 784, 210)
    timeline_area.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    timeline_inner = QWidget()
    timeline_inner.resize(774, 200)
    timeline_area.setWidget(timeline_inner)
    timeline = _Cell("timeline", timeline_inner)
    timeline.setGeometry(0, 0, 770, 190)
    timeline.show()
    timeline_inner.show()
    timeline_area.show()
    _show(host, qtbot, qapp)

    ordered_rows = [
        top_tab,
        rows_by_name["row_export_container"],
        rows_by_name["row_export_codec"],
        rows_by_name["row_export_pixel_format"],
        rows_by_name["row_export_quality_mode"],
        rows_by_name["row_export_quality_value"],
        rows_by_name["row_export_preset"],
        export_row,
        toolbar_frame,
        timeline,
    ]
    _declare(host, [[widget] for widget in ordered_rows], region_id="editor")
    return host, pane, ordered_rows, rows_by_name, timeline


def test_external_vertical_entry_into_scrolled_pane_lands_declared_edge_rows(
    qapp, qtbot
):
    host, pane, _ordered, rows, _timeline = _scroll_overlap_fixture(qapp, qtbot)
    assert pane.verticalScrollBar().maximum() > 0
    container = rows["row_export_container"]
    codec = rows["row_export_codec"]
    preset = rows["row_export_preset"]
    top_tab = _ordered[0]
    export_row = _ordered[7]
    toolbar_frame = _ordered[8]
    timeline = _ordered[9]

    # External Up from below the pane enters its bottom/last declared row.
    pane.verticalScrollBar().setValue(0)
    _focus(qapp, export_row)
    _key(qapp, export_row, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is preset, (
        "Up from an external row below the scroll pane must enter the pane's "
        "last declared row, not a visible-field geometry coincidence"
    )
    assert pane.verticalScrollBar().value() > 0
    viewport_rect = pane.viewport().rect()
    last_local = preset.mapTo(pane.viewport(), QPoint(0, 0))
    assert viewport_rect.intersects(QRect(last_local, preset.size())), (
        "landing on the offscreen entering-edge row must scroll it into view"
    )

    # Same-scope Up continues through the scrolled declared rows in reverse.
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is rows["row_export_quality_value"]
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is rows["row_export_quality_mode"]
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is rows["row_export_pixel_format"]
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is codec
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is container

    # External Down from above the pane enters its first/top declared row.
    _focus(qapp, top_tab)
    _key(qapp, top_tab, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is container, (
        "Down from an external row above the scroll pane must enter the "
        "pane's first declared row"
    )
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is codec
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is rows["row_export_pixel_format"]
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is rows["row_export_quality_mode"]
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is rows["row_export_quality_value"]
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is preset

    # Down from the pane's last row retraces back to the external rows.
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is export_row
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is toolbar_frame
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is timeline


def test_scrolled_pane_offscreen_rows_do_not_hijack_outer_walk_sequence(
    qapp, qtbot
):
    host, _pane, ordered, rows, timeline = _scroll_overlap_fixture(qapp, qtbot)
    top_tab = ordered[0]
    export_row = ordered[7]
    toolbar_frame = ordered[8]
    container = rows["row_export_container"]
    codec = rows["row_export_codec"]
    expected_up = [
        toolbar_frame,
        export_row,
        rows["row_export_preset"],
        rows["row_export_quality_value"],
        rows["row_export_quality_mode"],
        rows["row_export_pixel_format"],
        codec,
        container,
        top_tab,
    ]

    _focus(qapp, timeline)
    visited: list[QWidget] = []
    for _ in range(len(expected_up)):
        _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Up)
        focused = QApplication.focusWidget()
        assert focused is not None
        visited.append(focused)
    assert visited == expected_up, (
        "outer Up from the timeline must keep the declared toolbar/export "
        "order and enter the pane on its last declared row, never a "
        "contained-like offscreen row"
    )
    assert timeline not in visited

    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is top_tab, "Up at the top row consumes"

    for expected in list(reversed(expected_up[:-1])) + [timeline]:
        _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Down)
        assert QApplication.focusWidget() is expected, (
            "Down must retrace the outer sequence and enter the pane on its "
            "first declared row"
        )
