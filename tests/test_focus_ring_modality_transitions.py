"""Focus-ring modality transitions across focus, key and pointer input.

Regression coverage for the offscreen audit on 6f425370:
- F1 scroll panes are never arrow-navigation landing targets.
- F2 a device-modality change re-syncs the focused control's ring without a
  FocusIn.
- F3 the navigation manager's app filter lives for the QApplication lifetime,
  not only while a surface/layer stack is declared.
- F4 a mouse-opened ComboBox driven by keys shows the current-index row ring
  and the field ring; press-and-release arming still suppresses it.
- F5 a non-ringable scroll pane never replaces the last keyboard-focused
  control.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QKeyEvent, QKeySequence, QShortcutEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from sli_ui_toolkit.managers import (
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)
from sli_ui_toolkit.widgets import Button, ComboBox, Slider
from sli_ui_toolkit.ui.managers.nav_rows import is_scroll_pane
from sli_ui_toolkit.ui.managers.navigation_model import _resolve_node_regions
from sli_ui_toolkit.ui.managers.realign import ClickRealignCoordinator
from sli_ui_toolkit.ui.widgets.buttons.layers import FocusLayer
from sli_ui_toolkit.ui.widgets.comboboxes._overlay import _CurrentIndexRingLayer
from sli_ui_toolkit.ui.widgets.composite.simple_options_flyout import (
    SimpleOptionsFlyout,
)
from sli_ui_toolkit.ui.widgets.composite.simple_options_flyout.row import _SimpleRow


def _settle(app: QApplication, rounds: int = 6) -> None:
    for _ in range(rounds):
        app.processEvents()


def _show(qapp, qtbot, widget: QWidget) -> None:
    qtbot.addWidget(widget)
    widget.show()
    try:
        qtbot.waitExposed(widget)
    except Exception:
        pass
    QApplication.setActiveWindow(widget)
    _settle(qapp)


def _press_key(widget: QWidget, key: Qt.Key) -> None:
    QTest.keyClick(widget, key)
    QApplication.processEvents()


def _ring_applies(widget: QWidget) -> bool:
    return bool(FocusLayer().applies(SimpleNamespace(widget=widget)))


def _row_ring(row: QWidget) -> bool:
    return bool(_CurrentIndexRingLayer().applies(SimpleNamespace(widget=row)))


def test_simple_options_flyout_rows_exclude_scroll_pane_and_reach_bicubic(
    qapp, qtbot
):
    host = QWidget()
    host.resize(600, 500)
    anchor = Button(text="Nearest Neighbor", size=(160, 36), parent=host)
    anchor.move(100, 100)
    flyout = SimpleOptionsFlyout(host)
    labels = ["Nearest Neighbor", "Bilinear", "Bicubic", "Lanczos", "EWA Lanczos"]
    flyout.populate(labels, 0)
    _show(qapp, qtbot, host)
    anchor.setFocus(Qt.FocusReason.OtherFocusReason)
    flyout.show_below(anchor)
    _settle(qapp)

    assert flyout._scroll_area.focusPolicy() == Qt.FocusPolicy.NoFocus

    mgr = NavigationManager.get_instance()
    node = mgr.top_layer
    assert node is not None
    controls = [
        control.widget
        for resolved in _resolve_node_regions(node)
        for row in resolved.rows
        for control in row
        if id(control) not in resolved.painted_sub_ids
    ]
    assert len(controls) == 5, [type(w).__name__ for w in controls]
    assert all(isinstance(widget, _SimpleRow) for widget in controls)
    assert not any(isinstance(widget, QScrollArea) for widget in controls)
    assert not any(is_scroll_pane(widget) for widget in controls)

    first = flyout.row_widget(0)
    assert first is not None
    first.setFocus(Qt.FocusReason.OtherFocusReason)
    _settle(qapp)
    assert QApplication.focusWidget() is first

    _press_key(first, Qt.Key.Key_Down)
    focused = QApplication.focusWidget()
    assert isinstance(focused, _SimpleRow) and focused.index == 1

    _press_key(focused, Qt.Key.Key_Down)
    focused = QApplication.focusWidget()
    assert isinstance(focused, _SimpleRow) and focused.index == 2, (
        f"Down x2 must land Bicubic, got {type(focused).__name__} "
        f"{getattr(focused, 'index', None)}"
    )
    assert focused.text == "Bicubic"
    assert getattr(focused, "_keyboard_focus", False) is True


def test_first_down_after_mouse_focus_lights_slider_ring(qapp, qtbot):
    host = QWidget()
    host.resize(420, 220)
    slider = Slider(parent=host)
    slider.setGeometry(40, 60, 160, 28)
    _show(qapp, qtbot, host)

    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                id="panel",
                rows=[[NavigationControl(slider)]],
            )
        ],
        kind="base",
    )
    slider.setFocus(Qt.FocusReason.MouseFocusReason)
    _settle(qapp)
    assert slider.hasFocus()
    assert slider._keyboard_focus is False

    _press_key(slider, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is slider
    assert mgr.last_input_was_keyboard() is True
    assert slider._keyboard_focus is True, (
        "the first Down after pointer focus must light the focused control's ring "
        "without needing a second key or a focus move"
    )


def test_plain_window_tracks_keyboard_and_mouse_modality_without_surface(
    qapp, qtbot
):
    host = QWidget()
    host.resize(300, 200)
    button = Button(text="Action", size=(120, 32), parent=host)
    button.move(40, 40)
    other = QLineEdit(parent=host)
    other.setGeometry(0, 120, 120, 24)
    _show(qapp, qtbot, host)

    mgr = NavigationManager.get_instance()
    assert mgr._event_filter_installed is True, (
        "the modality filter must be installed for the QApplication lifetime, "
        "even with no declared navigation surface"
    )

    other.setFocus(Qt.FocusReason.OtherFocusReason)
    _settle(qapp)
    QTest.mouseClick(
        button, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, button.rect().center()
    )
    _settle(qapp)
    assert mgr.last_input_was_keyboard() is False
    assert getattr(button, "_keyboard_focus", False) is False
    assert _ring_applies(button) is False

    _press_key(button, Qt.Key.Key_Right)
    assert mgr.last_input_was_keyboard() is True
    assert getattr(button, "_keyboard_focus", False) is True
    assert _ring_applies(button) is True, (
        "a real key press in a plain window must light the focused control's ring "
        "without any declared surface/layer"
    )

    QTest.mouseClick(
        button, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, button.rect().center()
    )
    _settle(qapp)
    assert mgr.last_input_was_keyboard() is False
    assert getattr(button, "_keyboard_focus", False) is False
    assert _ring_applies(button) is False

    QTest.keyClick(button, Qt.Key.Key_Control, Qt.KeyboardModifier.ControlModifier)
    _settle(qapp)
    assert mgr.last_input_was_keyboard() is False
    assert getattr(button, "_keyboard_focus", False) is False, (
        "a bare modifier press must not light the focus ring"
    )


def test_shortcut_modality_transition_lights_focused_control(qapp, qtbot):
    host = QWidget()
    host.resize(300, 200)
    button = Button(text="Action", size=(120, 32), parent=host)
    button.move(40, 40)
    _show(qapp, qtbot, host)

    mgr = NavigationManager.get_instance()
    button.setFocus(Qt.FocusReason.MouseFocusReason)
    _settle(qapp)
    assert mgr.last_input_was_keyboard() is False
    assert button._keyboard_focus is False

    QApplication.sendEvent(
        button, QShortcutEvent(QKeySequence("Ctrl+F1"), 0)
    )
    _settle(qapp)
    assert mgr.last_input_was_keyboard() is True
    assert button._keyboard_focus is True
    assert _ring_applies(button) is True


def test_mouse_opened_combo_arrow_keys_ring_bicubic_row_and_field(
    qapp, qtbot
):
    app = QApplication.instance()
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(420, 320)
    other = QLineEdit(parent=host)
    other.setGeometry(0, 0, 140, 24)
    combo = ComboBox(parent=host)
    combo.setGeometry(40, 120, 220, combo.BASE_HEIGHT)
    combo.addItems(["Nearest Neighbor", "Bilinear", "Bicubic", "Lanczos", "EWA Lanczos"])
    combo.setCurrentIndex(0)
    _show(qapp, qtbot, host)
    other.setFocus(Qt.FocusReason.OtherFocusReason)
    _settle(app)

    pos = combo.mapTo(host, combo.rect().center())
    QTest.mouseClick(host.windowHandle(), Qt.MouseButton.LeftButton, pos=pos)
    _settle(app)
    assert combo._expanded, "the real window press must open the dropdown"
    assert combo._pointer_select_armed is False
    assert combo._keyboard_focus is False
    assert _ring_applies(combo) is False
    row0 = combo.dropdown_row_widget(0)
    assert row0 is not None and _row_ring(row0) is False, (
        "a mouse-opened dropdown must not flash the current-index ring"
    )

    _press_key(combo, Qt.Key.Key_Down)
    _press_key(combo, Qt.Key.Key_Down)
    assert combo.currentIndex() == 2
    assert combo.currentText() == "Bicubic"
    assert combo._keyboard_focus is True
    assert combo.hasFocus()
    assert _ring_applies(combo) is True
    slots = [slot for slot in combo._overlay._slots if slot.isVisible()]
    ringed = [slot._item_index for slot in slots if _row_ring(slot)]
    assert ringed == [2], f"ring must be on the Bicubic row only, got {ringed}"

    _press_key(combo, Qt.Key.Key_Return)
    assert not combo._expanded
    assert combo.currentIndex() == 2
    assert combo.hasFocus()
    assert combo._keyboard_focus is True
    assert _ring_applies(combo) is True


def test_press_and_release_arming_suppresses_combo_current_index_ring(qapp, qtbot):
    host = QWidget()
    host.resize(420, 320)
    combo = ComboBox(parent=host)
    combo.setGeometry(40, 120, 220, combo.BASE_HEIGHT)
    combo.addItems(["Nearest Neighbor", "Bilinear", "Bicubic"])
    combo.setCurrentIndex(0)
    _show(qapp, qtbot, host)

    QTest.mousePress(
        combo, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, combo.rect().center()
    )
    _settle(qapp)
    try:
        assert combo._expanded
        assert combo._pointer_select_armed is True
        combo._keyboard_focus = True
        combo.update()
        row0 = combo.dropdown_row_widget(0)
        assert row0 is not None
        assert _row_ring(row0) is False, (
            "the current-index ring must stay suppressed while a press-and-release "
            "selection is armed"
        )
    finally:
        QTest.mouseRelease(
            combo,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            combo.rect().center(),
        )
        _settle(qapp)
    assert combo._pointer_select_armed is False


def test_scroll_pane_focus_never_replaces_last_keyboard_focus(qapp, qtbot):
    host = QWidget()
    host.resize(420, 320)
    button = Button(text="Action", size=(120, 32), parent=host)
    button.setGeometry(40, 40, 120, 32)
    area = QScrollArea(host)
    area.setGeometry(40, 140, 200, 120)
    _show(qapp, qtbot, host)

    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(button)]],
            )
        ],
        kind="base",
    )
    button.setFocus(Qt.FocusReason.OtherFocusReason)
    _settle(qapp)
    _press_key(button, Qt.Key.Key_Right)
    assert mgr.last_input_was_keyboard() is True
    assert mgr.last_keyboard_focus() is button

    area.setFocus(Qt.FocusReason.OtherFocusReason)
    _settle(qapp)
    assert QApplication.focusWidget() is button
    assert mgr.last_keyboard_focus() is button, (
        "a non-ringable scroll pane must not overwrite last_keyboard_focus"
    )
    assert area not in mgr._keyboard_focus_registry


def test_auto_rows_and_realign_skip_scroll_panes_but_explicit_controls_survive(
    qapp, qtbot
):
    host = QWidget()
    host.resize(420, 400)
    outside = Button(text="Outside", size=(100, 30), parent=host)
    outside.setGeometry(20, 20, 100, 30)
    area = QScrollArea(host)
    area.setGeometry(20, 220, 220, 140)
    area.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    inner = QWidget()
    inner_layout = QVBoxLayout(inner)
    inside = Button(text="Inside", size=(100, 30))
    inner_layout.addWidget(inside)
    area.setWidget(inner)
    _show(qapp, qtbot, host)
    area.show()
    inside.show()
    _settle(qapp)

    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [NavigationRegion(layout="rows", id="auto", container=host)],
        kind="base",
    )
    node = mgr.top_layer
    assert node is not None
    controls = [
        control.widget
        for resolved in _resolve_node_regions(node)
        for row in resolved.rows
        for control in row
        if id(control) not in resolved.painted_sub_ids
    ]
    assert area not in controls
    assert not any(is_scroll_pane(widget) for widget in controls)
    assert outside in controls and inside in controls

    click_pos = area.mapToGlobal(QPoint(area.width() // 2, area.height() - 2))
    nearest = ClickRealignCoordinator.nearest_focusable(host, click_pos)
    assert nearest is not None and not is_scroll_pane(nearest), (
        "click realign must never choose a scroll pane as its landing target"
    )

    # Explicit NavigationControl targets stay valid even when they point at a
    # scroll pane; only auto/children collection excludes panes.
    area_host = QWidget()
    area_host.resize(320, 240)
    explicit_area = QScrollArea(area_host)
    explicit_area.setGeometry(10, 10, 200, 120)
    _show(qapp, qtbot, area_host)
    mgr.declare_surface(
        area_host,
        [
            NavigationRegion(
                layout="rows",
                id="explicit",
                rows=[[NavigationControl(explicit_area)]],
            )
        ],
        kind="base",
    )
    explicit_node = mgr.top_layer
    assert explicit_node is not None
    explicit_widgets = [
        control.widget
        for resolved in _resolve_node_regions(explicit_node)
        for row in resolved.rows
        for control in row
        if id(control) not in resolved.painted_sub_ids
    ]
    assert explicit_area in explicit_widgets
