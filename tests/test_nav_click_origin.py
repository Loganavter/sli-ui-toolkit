"""Click-origin keyboard navigation: click-time state, visible hits, click-point origin."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from sli_ui_toolkit.managers import (
    ControlCapability,
    NavigationControl,
    NavigationManager,
    NavigationRegion,
    declare_control_capabilities,
)


class _Cell(QWidget):
    def __init__(
        self,
        label: str,
        parent: QWidget | None = None,
        policy: Qt.FocusPolicy = Qt.FocusPolicy.StrongFocus,
    ) -> None:
        super().__init__(parent)
        self.label = label
        self.key_presses: list[int] = []
        self.setFocusPolicy(policy)
        self._keyboard_focus = False
        self._last_focus_reason = None

    def keyPressEvent(self, event) -> None:  # noqa: N802
        self.key_presses.append(int(event.key()))
        event.ignore()


class _IdleCell(_Cell):
    pass


declare_control_capabilities(
    _IdleCell,
    capabilities={ControlCapability.IDLE_ARROWS},
    idle_keys={Qt.Key.Key_Left},
)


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


class _CaretCell(_Cell):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(label, parent)
        self.caret_keys: list[int] = []

    def caret_command(self, key: int) -> bool:
        self.caret_keys.append(int(key))
        return True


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
    qapp.processEvents()


def _click(widget: QWidget, qapp, local: QPoint | None = None) -> None:
    QTest.mouseClick(
        widget,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        local if local is not None else widget.rect().center(),
    )
    qapp.processEvents()


def _key(qapp, widget: QWidget, key: Qt.Key) -> None:
    QTest.keyClick(widget, key)
    qapp.processEvents()


def _cell(
    host: QWidget,
    label: str,
    x: int,
    y: int,
    w: int = 80,
    h: int = 28,
    *,
    policy: Qt.FocusPolicy = Qt.FocusPolicy.StrongFocus,
    cls: type[_Cell] = _Cell,
) -> _Cell:
    widget = cls(label, host)
    widget.setFocusPolicy(policy)
    widget.setGeometry(x, y, w, h)
    widget.show()
    return widget


def _origin(mgr: NavigationManager):
    origin_fn = getattr(mgr, "click_origin", None)
    assert callable(origin_fn), "NavigationManager.click_origin diagnostics missing"
    return origin_fn()


def test_click_wide_control_right_edge_left_uses_click_origin_and_restores_ring(
    qapp, qtbot
):
    host = QWidget()
    host.resize(560, 360)
    _show(host, qtbot, qapp)
    wide = _cell(host, "W", 10, 90, 500, 30)
    near_click = _cell(host, "C", 340, 10, 100, 28)
    far_left = _cell(host, "A", 10, 290, 100, 28)

    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="main",
                rows=[[NavigationControl(wide)]],
                edges={"left": "left"},
            ),
            NavigationRegion(
                layout="rows",
                id="left",
                rows=[
                    [NavigationControl(near_click)],
                    [NavigationControl(far_left)],
                ],
                edges={"right": "main"},
            ),
        ],
        kind="base",
    )

    _click(wide, qapp, QPoint(wide.width() - 3, wide.height() // 2))
    origin = _origin(mgr)
    assert origin is not None
    assert origin[1] is wide or getattr(origin[1], "parentWidget", lambda: None)() is wide
    assert origin[2] == node.layer_id

    _key(qapp, wide, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is near_click, (
        "Left after clicking the wide control's right edge must pick the neighbour "
        "directional from the click point, not from the control centre"
    )
    assert getattr(near_click, "_keyboard_focus", False) is True
    assert getattr(far_left, "_keyboard_focus", False) is False


def test_first_down_uses_click_x_then_second_arrow_uses_control_centre(qapp, qtbot):
    host = QWidget()
    host.resize(560, 300)
    _show(host, qtbot, qapp)
    wide = _cell(host, "W", 10, 20, 500, 30)
    left_target = _cell(host, "L", 150, 120, 100, 28)
    right_target = _cell(host, "R", 450, 120, 110, 28)

    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[
                    [NavigationControl(wide)],
                    [NavigationControl(left_target), NavigationControl(right_target)],
                ],
            )
        ],
        kind="base",
    )

    # Up at the top row is consumed; the first arrow after the click still consumed
    # the click origin, so the follow-up Down uses W's control centre (closer to L).
    _click(wide, qapp, QPoint(wide.width() - 3, wide.height() // 2))
    _key(qapp, wide, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is wide
    _key(qapp, wide, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is left_target, (
        "subsequent arrows must use the focused control's centre again"
    )

    # A fresh click right edge makes Down align to click.x (closer to R).
    _click(wide, qapp, QPoint(wide.width() - 3, wide.height() // 2))
    _key(qapp, wide, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is right_target, (
        "first Down after a click must align columns with click.x"
    )


def test_anchor_owner_label_click_originates_at_nearest_visible_control(qapp, qtbot):
    host = QWidget()
    host.resize(420, 220)
    _show(host, qtbot, qapp)
    anchor = QWidget(host)
    anchor.setGeometry(-4, -4, 1, 1)
    anchor.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    anchor.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    anchor.show()
    b1 = _cell(host, "b1", 20, 20, 80, 28)
    b2 = _cell(host, "b2", 180, 20, 80, 28)
    b3 = _cell(host, "b3", 20, 110, 80, 28)
    b4 = _cell(host, "b4", 180, 110, 80, 28)
    label = QLabel("scope", host)
    label.setGeometry(40, 58, 220, 24)
    label.show()

    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        anchor,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[
                    [NavigationControl(b1), NavigationControl(b2)],
                    [NavigationControl(b3), NavigationControl(b4)],
                ],
            )
        ],
        kind="base",
    )

    hits_fn = getattr(mgr, "visible_control_hits", None)
    assert callable(hits_fn), "NavigationManager.visible_control_hits missing"
    from sli_ui_toolkit.ui.managers import navigation_model

    hit_type = getattr(navigation_model, "VisibleControlHit", None)
    assert hit_type is not None
    hits = hits_fn(node)
    assert all(isinstance(hit, hit_type) for hit in hits)
    assert [hit.control.widget for hit in hits] == [b1, b2, b3, b4]
    assert [hit.row_idx for hit in hits] == [0, 0, 1, 1]
    assert all(hit.region_id == "rows" for hit in hits)
    b1_global = b1.mapToGlobal(QPoint(0, 0))
    assert hits[0].rect.contains(b1_global + QPoint(1, 1))

    b4.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is b4

    _click(label, qapp, QPoint(10, 12))
    origin = _origin(mgr)
    assert origin is not None, "click-time origin state was not captured"
    assert origin[1] is label
    assert origin[2] == node.layer_id
    assert mgr._realign.realign_pending is True

    key_target = QApplication.focusWidget() or host
    _key(qapp, key_target, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is b2, (
        "anchor-owner surface click on a QLabel sibling must originate at the "
        "nearest visible control, then step from there"
    )


def test_visible_control_hits_skip_non_keyboard_and_clip_to_host(qapp, qtbot):
    host = QWidget()
    host.resize(220, 120)
    _show(host, qtbot, qapp)
    a = _cell(host, "a", 10, 10, 80, 28)
    b = _cell(host, "b", 160, 20, 100, 30)
    click_only = _cell(
        host, "click", 10, 70, 60, 24, policy=Qt.FocusPolicy.ClickFocus
    )
    hidden = _cell(host, "hidden", 80, 70, 60, 24)
    hidden.hide()
    disabled = _cell(host, "disabled", 80, 70, 60, 24)
    disabled.setEnabled(False)
    zero = _cell(host, "zero", 0, 0, 0, 0)
    qapp.processEvents()

    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[[NavigationControl(w) for w in (a, b, click_only, hidden, disabled, zero)]],
            )
        ],
        kind="base",
    )

    hits = mgr.visible_control_hits(node)
    assert [hit.control.widget for hit in hits] == [a, b]
    host_global = host.mapToGlobal(QPoint(0, 0))
    clipped = QPoint(
        host_global.x() + host.width() - 1,
        host_global.y() + host.height() - 1,
    )
    assert hits[1].rect.left() == b.mapToGlobal(QPoint(0, 0)).x()
    assert hits[1].rect.right() <= clipped.x()
    assert hits[1].rect.width() < b.width()


def test_clickfocus_only_widget_is_never_a_realign_target(qapp, qtbot):
    host = QWidget()
    host.resize(360, 200)
    _show(host, qtbot, qapp)
    click_only = _cell(
        host, "click", 20, 20, 80, 28, policy=Qt.FocusPolicy.ClickFocus
    )
    tab_cell = _cell(host, "tab", 180, 20, 80, 28, policy=Qt.FocusPolicy.TabFocus)

    mgr = NavigationManager.get_instance()
    node = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[
                    [NavigationControl(click_only)],
                    [NavigationControl(tab_cell)],
                ],
            )
        ],
        kind="base",
    )

    from sli_ui_toolkit.ui.managers.navigation_model import _ControlIndex

    click_pos = click_only.mapToGlobal(click_only.rect().center())
    assert (
        mgr._realign._nearest_control_widget(_ControlIndex(node), click_pos)
        is tab_cell
    )
    assert [hit.control.widget for hit in mgr.visible_control_hits(node)] == [tab_cell]

    _click(click_only, qapp)
    assert QApplication.focusWidget() is click_only
    _key(qapp, click_only, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is tab_cell
    assert QApplication.focusWidget() is not click_only


def test_popup_label_click_stays_in_top_transient_layer(qapp, qtbot):
    host = QWidget()
    host.resize(520, 320)
    _show(host, qtbot, qapp)
    b1 = _cell(host, "b1", 20, 20, 80, 28)
    b2 = _cell(host, "b2", 140, 20, 80, 28)

    popup = QWidget(host)
    popup.setGeometry(60, 120, 300, 110)
    popup.show()
    label = QLabel("popup label", popup)
    label.setGeometry(10, 10, 280, 24)
    label.show()
    p1 = _cell(popup, "p1", 10, 50, 80, 28)
    p2 = _cell(popup, "p2", 170, 50, 80, 28)
    qapp.processEvents()

    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(b1), NavigationControl(b2)]],
            )
        ],
        kind="base",
    )
    popup_node = mgr.push_layer(
        popup,
        kind="popup",
        regions=[
            NavigationRegion(
                layout="rows",
                id="pop",
                rows=[[NavigationControl(p1), NavigationControl(p2)]],
            )
        ],
    )

    _click(label, qapp, QPoint(250, 20))
    origin = _origin(mgr)
    assert origin is not None
    assert origin[2] == popup_node.layer_id
    assert origin[1] is label

    _key(qapp, QApplication.focusWidget() or label, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is p1
    assert mgr.top_layer is popup_node


def test_transient_dismissed_between_click_and_arrow_cancels_realign(qapp, qtbot):
    host = QWidget()
    host.resize(520, 300)
    _show(host, qtbot, qapp)
    a = _cell(host, "a", 20, 20, 80, 28)
    b = _cell(host, "b", 140, 20, 80, 28)
    c = _cell(host, "c", 260, 20, 80, 28)

    popup = QWidget(host)
    popup.setGeometry(0, 0, 160, 100)
    popup.show()
    label = QLabel("pop", popup)
    label.setGeometry(20, 20, 120, 40)
    label.show()
    p1 = _cell(popup, "p1", 10, 70, 50, 24)
    p2 = _cell(popup, "p2", 90, 70, 60, 24)
    qapp.processEvents()

    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(a), NavigationControl(b), NavigationControl(c)]],
            )
        ],
        kind="base",
    )
    c.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is c

    popup_node = mgr.push_layer(
        popup,
        kind="popup",
        regions=[
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(p1), NavigationControl(p2)]],
            )
        ],
        on_close=popup.hide,
    )
    assert popup_node.opener is c

    _click(label, qapp, QPoint(40, 20))
    assert mgr._realign.realign_pending is True
    origin = _origin(mgr)
    assert origin is not None and origin[2] == popup_node.layer_id

    assert mgr.pop_layer(popup_node) is True
    assert mgr._realign.realign_pending is False
    assert mgr.click_origin() is None
    assert QApplication.focusWidget() is c

    _key(qapp, c, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is c, (
        "click realign on the dismissed popup must not re-anchor onto the base "
        "control revealed under the click point"
    )


def test_hidden_transient_without_pop_cancels_on_realign_validation(qapp, qtbot):
    host = QWidget()
    host.resize(420, 220)
    _show(host, qtbot, qapp)
    a = _cell(host, "a", 20, 20, 80, 28)
    b = _cell(host, "b", 140, 20, 80, 28)

    popup = QWidget(host)
    popup.setGeometry(0, 0, 180, 100)
    popup.show()
    label = QLabel("pop", popup)
    label.setGeometry(20, 20, 120, 40)
    label.show()
    p1 = _cell(popup, "p1", 10, 70, 50, 24)
    p2 = _cell(popup, "p2", 90, 70, 60, 24)
    qapp.processEvents()

    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(a), NavigationControl(b)]],
            )
        ],
        kind="base",
    )
    mgr.push_layer(
        popup,
        kind="popup",
        regions=[
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(p1), NavigationControl(p2)]],
            )
        ],
    )

    _click(label, qapp, QPoint(40, 20))
    assert _origin(mgr) is not None

    popup.hide()
    qapp.processEvents()
    focused_before = QApplication.focusWidget()
    assert mgr._realign.realign_to_last_click(mgr, direction="right") is False
    assert mgr._realign.realign_pending is False
    assert mgr.click_origin() is None
    assert QApplication.focusWidget() is focused_before


def test_declare_surface_replacement_preserves_pending_click(qapp, qtbot):
    host = QWidget()
    host.resize(300, 160)
    _show(host, qtbot, qapp)
    a = _cell(host, "a", 10, 10, 80, 28)
    b = _cell(host, "b", 120, 10, 80, 28)

    mgr = NavigationManager.get_instance()
    old_node = mgr.declare_surface(
        host,
        [NavigationRegion(layout="rows", rows=[[NavigationControl(a), NavigationControl(b)]])],
        kind="base",
    )
    _click(a, qapp)
    assert _origin(mgr) is not None
    assert mgr._realign.realign_pending is True
    assert mgr._realign.last_click_layer is old_node

    new_node = mgr.declare_surface(
        host,
        [NavigationRegion(layout="rows", rows=[[NavigationControl(a), NavigationControl(b)]])],
        kind="base",
    )
    assert mgr._realign.realign_pending is True
    assert mgr.click_origin() is not None
    assert mgr._realign.last_click_layer is new_node

    _key(qapp, a, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is b


def test_idle_arrows_value_edit_and_caret_exceptions_unchanged(qapp, qtbot):
    host = QWidget()
    host.resize(420, 120)
    _show(host, qtbot, qapp)
    left = _cell(host, "left", 10, 10, 60, 28)
    idle = _cell(host, "idle", 160, 10, 80, 28, cls=_IdleCell)
    value = _cell(host, "value", 160, 60, 80, 28, cls=_ValueCell)
    caret = _cell(host, "caret", 260, 10, 80, 28, cls=_CaretCell)
    qapp.processEvents()

    mgr = NavigationManager.get_instance()
    idle_events: list[int] = []
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="rows",
                rows=[
                    [
                        NavigationControl(left),
                        NavigationControl(
                            idle,
                            capabilities={ControlCapability.IDLE_ARROWS},
                            idle_keys={Qt.Key.Key_Left},
                            on_idle_key=lambda key: idle_events.append(int(key)),
                        ),
                        NavigationControl(
                            caret,
                            capabilities={ControlCapability.CARET},
                        ),
                    ],
                    [
                        NavigationControl(value, capabilities={ControlCapability.VALUE_EDIT}),
                    ],
                ],
            )
        ],
        kind="base",
    )

    _click(idle, qapp)
    _key(qapp, idle, Qt.Key.Key_Left)
    assert idle_events == [int(Qt.Key.Key_Left)]
    assert QApplication.focusWidget() is idle
    assert getattr(idle, "_keyboard_focus", False) is False
    assert QApplication.focusWidget() is not left

    _click(value, qapp)
    _key(qapp, value, Qt.Key.Key_Return)
    assert "begin" in value.events
    click_pos = value.mapToGlobal(value.rect().center())
    mgr._realign.last_click_pos = click_pos
    mgr._realign.realign_pending = True
    _key(qapp, value, Qt.Key.Key_Left)
    assert ("adjust", "left") in value.events
    assert QApplication.focusWidget() is value

    _click(caret, qapp)
    _key(qapp, caret, Qt.Key.Key_Left)
    assert caret.caret_keys == [int(Qt.Key.Key_Left)]
    assert QApplication.focusWidget() is caret


def test_base_click_then_one_arrow_navigates_and_ring_restores(qapp, qtbot):
    host = QWidget()
    host.resize(360, 120)
    _show(host, qtbot, qapp)
    a = _cell(host, "a", 10, 10, 80, 28)
    b = _cell(host, "b", 120, 10, 80, 28)
    c = _cell(host, "c", 230, 10, 80, 28)

    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(a), NavigationControl(b), NavigationControl(c)]],
            )
        ],
        kind="base",
    )

    _click(a, qapp)
    assert mgr._realign.realign_pending is True
    _key(qapp, a, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is b
    assert getattr(b, "_keyboard_focus", False) is True
    assert mgr.last_input_was_keyboard() is True


def test_realign_to_last_click_direction_is_optional_backcompat(qapp, qtbot):
    host = QWidget()
    host.resize(300, 160)
    _show(host, qtbot, qapp)
    a = _cell(host, "a", 10, 10, 80, 28)
    b = _cell(host, "b", 140, 10, 80, 28)

    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(a), NavigationControl(b)]],
            )
        ],
        kind="base",
    )
    mgr._realign.last_click_pos = b.mapToGlobal(b.rect().center())
    mgr._realign.realign_pending = True
    assert mgr._realign.realign_to_last_click(mgr) is True
    assert QApplication.focusWidget() is b
