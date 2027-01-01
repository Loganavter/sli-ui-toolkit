"""Spatial click-origin realign and zero-hit layer/text fixes (real widgets)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.managers import (
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)
from sli_ui_toolkit.ui.widgets.text import Text


class _Cell(QWidget):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.key_presses: list[int] = []
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._keyboard_focus = False
        self._last_focus_reason = None

    def keyPressEvent(self, event) -> None:  # noqa: N802
        self.key_presses.append(int(event.key()))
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


def _cell(host: QWidget, label: str, x: int, y: int, w: int, h: int) -> _Cell:
    widget = _Cell(label, host)
    widget.setGeometry(x, y, w, h)
    widget.show()
    return widget


def _origin(mgr: NavigationManager):
    origin_fn = getattr(mgr, "click_origin", None)
    assert callable(origin_fn)
    return origin_fn()


def _image_compare_like_surface(qapp, qtbot):
    host = QWidget()
    host.resize(1000, 760)
    toolbar_left = _cell(host, "toolbar-left", 400, 96, 40, 36)
    toolbar_record = _cell(host, "record", 480, 96, 40, 36)
    toolbar_right = _cell(host, "toolbar-right", 580, 96, 40, 36)
    edit1 = _cell(host, "edit1", 100, 620, 120, 34)
    edit2 = _cell(host, "edit2", 300, 620, 120, 34)
    save = _cell(host, "Save Result", 10, 661, 980, 33)
    canvas = _cell(host, "canvas", 0, 156, 1000, 422)
    _show(host, qtbot, qapp)

    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="image-compare",
                rows=[
                    [
                        NavigationControl(toolbar_left),
                        NavigationControl(toolbar_record),
                        NavigationControl(toolbar_right),
                    ],
                    [NavigationControl(edit1), NavigationControl(edit2)],
                    [NavigationControl(save)],
                ],
            )
        ],
        kind="base",
    )
    return {
        "host": host,
        "canvas": canvas,
        "toolbar_left": toolbar_left,
        "toolbar_record": toolbar_record,
        "toolbar_right": toolbar_right,
        "edit1": edit1,
        "edit2": edit2,
        "save": save,
        "node": node,
        "mgr": mgr,
    }


def test_canvas_top_center_down_reaches_save_result_and_up_toolbar(qapp, qtbot):
    built = _image_compare_like_surface(qapp, qtbot)
    canvas = built["canvas"]
    mgr = built["mgr"]
    click_local = QPoint(500, 30)

    _click(canvas, qapp, click_local)
    origin = _origin(mgr)
    assert origin is not None and origin[2] == built["node"].layer_id
    assert mgr._realign.realign_pending is True
    _key(qapp, QApplication.focusWidget() or canvas, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is built["save"], (
        "clicking blank canvas then Down must reach the Save Result row, "
        "not the toolbar row above the click"
    )

    _click(canvas, qapp, click_local)
    _key(qapp, QApplication.focusWidget() or canvas, Qt.Key.Key_Up)
    focused = QApplication.focusWidget()
    assert focused in (
        built["toolbar_left"],
        built["toolbar_record"],
        built["toolbar_right"],
    ), f"Up from canvas must reach the toolbar, got {type(focused).__name__}"

    _click(canvas, qapp, click_local)
    before = QApplication.focusWidget()
    _key(qapp, before or canvas, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is before, (
        "Right from a canvas click has no in-band target (the toolbar is far "
        "above the click y-band) and must be consumed with no focus move"
    )
    assert QApplication.focusWidget() not in (
        built["toolbar_left"],
        built["toolbar_record"],
        built["toolbar_right"],
    )

    _click(canvas, qapp, click_local)
    before = QApplication.focusWidget()
    _key(qapp, before or canvas, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is before
    assert QApplication.focusWidget() not in (
        built["toolbar_left"],
        built["toolbar_record"],
        built["toolbar_right"],
    )


def test_clicking_text_label_above_cards_realigns_to_host_node_and_first_card(
    qapp, qtbot
):
    host = QWidget()
    host.resize(560, 360)
    card1 = _cell(host, "card1", 50, 160, 200, 70)
    card2 = _cell(host, "card2", 300, 160, 200, 70)
    mgr = NavigationManager.get_instance()
    host_node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="cards",
                rows=[[NavigationControl(card1), NavigationControl(card2)]],
            )
        ],
        kind="base",
    )
    label = Text("Pick a session type to begin", host)
    label.setGeometry(40, 40, 320, 28)
    label.show()
    _show(host, qtbot, qapp)
    assert label.focusPolicy() == Qt.FocusPolicy.NoFocus

    _click(label, qapp, QPoint(20, 12))
    origin = _origin(mgr)
    assert origin is not None
    assert origin[2] == host_node.layer_id, (
        "a zero-hit base:Text label must not hijack the click away from the "
        "host base surface"
    )
    assert mgr._realign.realign_pending is True

    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is card1


def test_non_selectable_text_does_not_declare_empty_base_surface_and_selectable_caret_kept(
    qapp, qtbot
):
    host = QWidget()
    host.resize(360, 240)
    label = Text("caption", host)
    label.setGeometry(10, 10, 200, 24)
    selectable = Text("hello selectable", host, selectable=True)
    selectable.setGeometry(10, 80, 240, 28)
    _show(host, qtbot, qapp)

    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(selectable)]],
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
    owners = [layer.owner for layer in mgr.layers]
    assert label not in owners, "a NoFocus non-selectable Text must not publish a base surface"
    assert selectable not in owners, "widgets no longer declare their own base surfaces"
    rows = (
        node.regions[0].rows()
        if callable(node.regions[0].rows)
        else node.regions[0].rows
    )
    assert rows == [[NavigationControl(selectable)]]

    selectable.setFocus(Qt.FocusReason.OtherFocusReason)
    for _ in range(4):
        qapp.processEvents()
    assert QApplication.focusWidget() is selectable
    _key(qapp, selectable, Qt.Key.Key_Right)
    assert selectable._sel_cursor == 1


def test_zero_hit_node_is_skipped_in_favour_of_host_base_node(qapp, qtbot):
    host = QWidget()
    host.resize(520, 320)
    card = _cell(host, "card", 60, 190, 160, 44)
    _show(host, qtbot, qapp)
    mgr = NavigationManager.get_instance()
    host_node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="host",
                rows=[[NavigationControl(card)]],
            )
        ],
        kind="base",
    )
    zero_owner = QWidget(host)
    zero_owner.setGeometry(0, 0, 520, 130)
    no_focus = _Cell("nofocus", zero_owner)
    no_focus.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    no_focus.setGeometry(10, 10, 80, 24)
    no_focus.show()
    zero_owner.show()
    zero_node = mgr.declare_surface(
        zero_owner,
        [
            NavigationRegion(
                layout="rows",
                id="zero",
                rows=[[NavigationControl(no_focus)]],
            )
        ],
        kind="base",
    )
    for _ in range(4):
        qapp.processEvents()
    assert len(mgr.visible_control_hits(zero_node)) == 0

    _click(zero_owner, qapp, QPoint(250, 60))
    origin = _origin(mgr)
    assert origin is not None
    assert origin[2] == host_node.layer_id
    _key(qapp, QApplication.focusWidget() or host, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is card


def test_exact_clicked_control_preference_still_wins(qapp, qtbot):
    host = QWidget()
    host.resize(560, 320)
    card1 = _cell(host, "card1", 50, 120, 180, 60)
    card2 = _cell(host, "card2", 300, 120, 180, 60)
    _show(host, qtbot, qapp)
    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="row",
                rows=[[NavigationControl(card1), NavigationControl(card2)]],
            )
        ],
        kind="base",
    )
    _click(card1, qapp)
    origin = _origin(mgr)
    assert origin is not None
    assert origin[1] is card1
    assert origin[2] == node.layer_id
    assert QApplication.focusWidget() is card1
    _key(qapp, card1, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is card2
