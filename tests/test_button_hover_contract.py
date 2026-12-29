"""Hover state contract: flyout close, move teardown, position handoff, row parity."""

from __future__ import annotations

import importlib

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.ui.widgets.buttons import events as button_events
from sli_ui_toolkit.ui.widgets.buttons.capabilities import LongPressCapability
from sli_ui_toolkit.ui.widgets.buttons.family import ButtonFamily
from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState
from sli_ui_toolkit.ui.widgets.helpers import hover_coordinator
from sli_ui_toolkit.widgets import (
    Button,
    ButtonRegion,
    HorizontalSplit,
)

hover_module = importlib.import_module(
    "sli_ui_toolkit.ui.widgets.helpers.hover_coordinator"
)


def _stale_cursor():
    class _Cursor:
        @staticmethod
        def pos() -> QPoint:
            return QPoint(-5000, -5000)

    return _Cursor


def _hovered(button: Button, region_id: str = "_main") -> bool:
    return ButtonState.HOVERED in button.region_states(region_id)


def _send_move(qapp, widget: QWidget, local_pos: QPoint) -> None:
    global_pos = widget.mapToGlobal(local_pos)
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(local_pos),
        QPointF(global_pos),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    qapp.sendEvent(widget, event)
    qapp.processEvents()


def _split_button(qtbot) -> Button:
    button = Button(
        regions=[
            ButtonRegion(id="left", text="L", weight=1.0),
            ButtonRegion(id="right", text="R", weight=1.0),
        ],
        split=HorizontalSplit(),
        size=(120, 36),
    )
    qtbot.addWidget(button)
    button.resize(120, 36)
    button.show()
    qtbot.waitExposed(button)
    return button


# --------------------------------------------------------------------- B7 flyout


@pytest.mark.parametrize("cursor_over", [True, False])
def test_flyout_close_resets_hover_without_reading_global_cursor(
    qapp, qtbot, monkeypatch, cursor_over
):
    button = Button(text="flyout")
    qtbot.addWidget(button)
    button.resize(120, 36)
    button.show()
    qtbot.waitExposed(button)

    from sli_ui_toolkit.ui.widgets.buttons import style_api

    target = button.mapToGlobal(button.rect().center())
    stale = target if cursor_over else button.mapToGlobal(QPoint(5000, 5000))

    class _CursorAt:
        @staticmethod
        def pos() -> QPoint:
            return stale

    monkeypatch.setattr(style_api, "QCursor", _CursorAt, raising=False)
    monkeypatch.setattr(button_events, "QCursor", _CursorAt, raising=False)
    monkeypatch.setattr(hover_module, "QCursor", _CursorAt, raising=False)

    _send_move(qapp, button, button.rect().center())
    assert button._hovered_region == "_main"
    assert _hovered(button)

    button.setFlyoutOpen(True)
    # Pointer leaves while the flyout is open: hover is frozen, then the close
    # must reconcile cleanly instead of leaving a stale state/region pair.
    _send_move(qapp, button, QPoint(500, 500))
    button.setFlyoutOpen(False)

    assert not _hovered(button), "closing the flyout must not carry stale hover"
    assert button._hovered_region is None
    assert button._pressed_region is None

    _send_move(qapp, button, button.rect().center())
    assert button._hovered_region == "_main"
    assert _hovered(button)

    _send_move(qapp, button, QPoint(500, 500))
    assert not _hovered(button)
    assert button._hovered_region is None


# --------------------------------------------------------------------- B8 move


def test_move_clears_hover_press_regions_auto_repeat_and_long_press(qapp, qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 200)
    host.show()
    qtbot.waitExposed(host)

    button = Button(
        "repeat",
        auto_repeat=True,
        auto_repeat_delay=5000,
        long_press=True,
        long_press_ms=5000,
        parent=host,
    )
    button.setGeometry(20, 20, 120, 36)
    button.show()
    qtbot.waitExposed(button)

    _send_move(qapp, button, button.rect().center())
    assert button._hovered_region == "_main"
    assert _hovered(button)

    QTest.mousePress(
        button,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        button.rect().center(),
    )
    assert button._pressed_region == "_main"
    assert ButtonState.PRESSED in button.region_states("_main")
    assert button._auto_repeat_holding
    long_press = button.get_capability(LongPressCapability)
    assert long_press is not None
    assert long_press._lp_timer.isActive()

    button.move(240, 120)

    assert button._hovered_region is None
    assert button._pressed_region is None
    assert not _hovered(button)
    assert ButtonState.PRESSED not in button.region_states("_main")
    assert not button._auto_repeat_holding
    assert not button._auto_repeat_timer.isActive()
    assert not long_press._lp_timer.isActive()


# --------------------------------------------------------------------- B9 position


def test_button_set_hover_active_uses_passed_position_not_cursor(qtbot, monkeypatch):
    button = _split_button(qtbot)
    monkeypatch.setattr(button_events, "QCursor", _stale_cursor(), raising=False)

    left_global = QPointF(button.mapToGlobal(button.rect().center() - QPoint(30, 0)))
    button.setHoverActive(True, left_global)

    assert button._hovered_region == "left"
    assert _hovered(button, "left")


def test_coordinator_passes_position_through_to_button_region_hit_test(
    qtbot, monkeypatch
):
    button = _split_button(qtbot)
    monkeypatch.setattr(button_events, "QCursor", _stale_cursor(), raising=False)
    monkeypatch.setattr(hover_module, "QCursor", _stale_cursor(), raising=False)

    right_global = button.mapToGlobal(button.rect().center() + QPoint(30, 0))
    hover_coordinator().reconcile(right_global)

    assert button._hovered_region == "right"
    assert _hovered(button, "right")
    assert not _hovered(button, "left")


def test_synthetic_mouse_move_lights_region_with_cursor_parked_elsewhere(
    qapp, qtbot, monkeypatch
):
    button = _split_button(qtbot)
    monkeypatch.setattr(button_events, "QCursor", _stale_cursor(), raising=False)
    monkeypatch.setattr(hover_module, "QCursor", _stale_cursor(), raising=False)

    left_local = button.rect().center() - QPoint(30, 0)
    _send_move(qapp, button, left_local)

    assert button._hovered_region == "left"
    assert _hovered(button, "left")


def test_hover_host_lights_with_passed_position_not_cursor(qtbot, monkeypatch):
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(200, 120)
    host.show()
    btn = Button(text="restore", parent=host)
    btn.setGeometry(20, 80, 160, 32)
    btn.show()
    btn.setHoverHost(host)
    qtbot.waitExposed(host)
    qtbot.waitExposed(btn)

    monkeypatch.setattr(button_events, "QCursor", _stale_cursor(), raising=False)
    hover_coordinator().reconcile(host.mapToGlobal(QPoint(100, 20)))
    assert btn._hovered_region is not None

    hover_coordinator().reconcile(host.mapToGlobal(QPoint(400, 400)))
    assert btn._hovered_region is None


# --------------------------------------------------------------------- B6 shared family


def test_family_shared_hover_lights_all_regions_and_tracks_coordinator(
    qapp, qtbot, monkeypatch
):
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 160)
    host.show()
    b1 = Button(
        regions=[
            ButtonRegion(id="left", text="L", weight=1.0),
            ButtonRegion(id="right", text="R", weight=1.0),
        ],
        split=HorizontalSplit(),
        size=(120, 36),
        parent=host,
    )
    b2 = Button(text="B2", size=(120, 36), parent=host)
    b1.setGeometry(10, 10, 120, 36)
    b2.setGeometry(200, 10, 120, 36)
    b1.show()
    b2.show()
    qtbot.waitExposed(b1)
    qtbot.waitExposed(b2)
    qapp.processEvents()

    monkeypatch.setattr(button_events, "QCursor", _stale_cursor(), raising=False)
    monkeypatch.setattr(hover_module, "QCursor", _stale_cursor(), raising=False)

    fam = ButtonFamily()
    fam.setSharedHover(True)
    fam.addButton(b1)
    fam.addButton(b2)

    _send_move(qapp, b1, b1.rect().center())
    assert _hovered(b1, "left") and _hovered(b1, "right")
    assert _hovered(b2)

    _send_move(qapp, b2, b2.rect().center())
    assert _hovered(b1, "left") and _hovered(b1, "right")
    assert _hovered(b2)

    _send_move(qapp, host, QPoint(380, 140))
    assert not _hovered(b1, "left") and not _hovered(b1, "right")
    assert not _hovered(b2)


# --------------------------------------------------------------------- B18 row init


def test_composite_row_button_hover_contract_matches_plain_button(qapp):
    from sli_ui_toolkit.ui.widgets.composite.sidebar_nav_list.rows import (
        _make_nav_row_button,
    )

    fast = _make_nav_row_button("Settings", "settings", 44, 24)
    plain = Button(
        icon="settings",
        text="Settings",
        toggle=False,
        size=(0, 44),
        variant="sidebar_nav",
        corner_radius=6,
        icon_size=24,
        gap=fast._gap_px,
        content_align=fast._content_align,
        content_padding=(fast._content_padding[0], 0.0, fast._content_padding[2], 0.0),
    )

    assert fast.hover_host is plain.hover_host is None
    assert fast.hover_hosts == plain.hover_hosts == ()
    assert fast._hovered_region is plain._hovered_region is None
    assert fast._pressed_region is plain._pressed_region is None
    assert fast._flyout_open is plain._flyout_open is False
    assert fast.testAttribute(Qt.WidgetAttribute.WA_Hover) is True
    assert plain.testAttribute(Qt.WidgetAttribute.WA_Hover) is True
    assert fast.hasMouseTracking() and plain.hasMouseTracking()

    coordinator = hover_coordinator()
    assert fast in coordinator._widgets
    assert plain in coordinator._widgets

    fast.setHoverHosts((plain,))
    assert plain in fast.hover_hosts
    fast.setHoverHosts(None)
    assert fast.hover_hosts == ()
