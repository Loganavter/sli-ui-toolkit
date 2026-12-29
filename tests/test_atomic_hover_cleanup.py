"""Hover/pointer ownership regressions for atomic controls and small composites.

Each test pins one former global-cursor or stale-state shortcut:
* Slider: thumb hover comes from coordinator/pointer events, never value change.
* Switch: uncheck re-arms hover from tracked pointer state, not QCursor.pos().
* CustomLineEdit: clear-button hover + cursor work on plain hover and leave.
* SpinBox / TimeLineEdit: shared value-edit cursor resets on leave, survives
  hiding the step gutter, and step hover is resynced when the host moves/resizes.
* DropZoneLabel: hover signal/state is real, not always-False dead state.
* TimelineWidget: inner scrollbar hover is an explicit flag updated by pointer
  events; painting does not read the global cursor.
* TextListWidget: hover row/tooltip is cleared on scroll, model changes and leave.
* MenuStrip: leaving the strip clears the press overlay as well as hover.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QEnterEvent, QImage, QMouseEvent, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea, QVBoxLayout, QWidget

from sli_ui_toolkit.ui.inspector.spec import build_inspection
from sli_ui_toolkit.widgets import (
    ContextMenuAction,
    CustomLineEdit,
    DropZoneLabel,
    MenuStrip,
    Slider,
    SpinBox,
    Switch,
    TextListWidget,
    TimeLineEdit,
)


# -- Slider -----------------------------------------------------------------


def _shown_slider(qapp: QApplication) -> Slider:
    slider = Slider(Qt.Orientation.Horizontal)
    slider.setRange(0, 100)
    slider.setValue(50)
    slider.resize(240, 32)
    slider.show()
    qapp.processEvents()
    return slider


def test_slider_thumb_hover_follows_pointer_move_and_leave(qapp):
    slider = _shown_slider(qapp)
    thumb = slider.thumbCenter()
    groove = slider._groove_rect()
    away = QPoint(int(groove.left() + 2), int(groove.center().y()))
    assert not slider.hoverHitTest(away)
    assert slider.hoverHitTest(thumb)

    QTest.mouseMove(slider, thumb)
    qapp.processEvents()
    assert slider._hovered is True, "thumb hover must light on a real pointer move"

    QTest.mouseMove(slider, away)
    qapp.processEvents()
    assert slider._hovered is False, "moving off the thumb clears hover"

    QTest.mouseMove(slider, thumb)
    qapp.processEvents()
    assert slider._hovered is True

    QApplication.sendEvent(slider, QEvent(QEvent.Type.Leave))
    qapp.processEvents()
    assert slider._hovered is False, "leaving the slider clears thumb hover"
    slider.close()


def test_slider_programmatic_value_change_does_not_mutate_hover(qapp):
    slider = _shown_slider(qapp)
    slider.setHoverActive(False)
    slider.setValue(5)
    assert slider._hovered is False, "programmatic value change must not derive hover from the cursor"
    slider.setHoverActive(True)
    slider.setValue(95)
    assert slider._hovered is True, "programmatic value change must not clear an active hover"
    slider.close()


# -- Switch -----------------------------------------------------------------


def test_switch_uncheck_rearms_hover_from_tracked_pointer_not_global_cursor(qapp):
    switch = Switch()
    switch.resize(switch.sizeHint())
    switch.show()
    qapp.processEvents()
    switch.setChecked(True)
    # Coordinator / enter reports the pointer inside while checked: hover is
    # suppressed on a checked switch, but the pointer fact must be remembered.
    switch.setHoverActive(True)
    assert switch._hover_active is False

    switch.toggle()  # user uncheck
    assert switch.isChecked() is False
    assert switch._hover_active is True, "unchecking under the pointer must re-arm hover"
    switch.close()


def test_switch_uncheck_with_pointer_outside_does_not_invent_hover(qapp):
    switch = Switch()
    switch.resize(switch.sizeHint())
    switch.show()
    qapp.processEvents()
    switch.setChecked(True)
    switch.setHoverActive(False)
    switch.toggle()
    assert switch.isChecked() is False
    assert switch._hover_active is False
    # Programmatic state writes stay independent of any cursor read.
    switch.setChecked(True)
    switch.setChecked(False)
    assert switch.isChecked() is False
    assert switch._hover_active is False
    switch.close()


# -- CustomLineEdit clear button -------------------------------------------


def _shown_edit(qapp: QApplication, *, read_only: bool = False) -> CustomLineEdit:
    edit = CustomLineEdit()
    edit.setClearButtonEnabled(True)
    edit.setText("value")
    edit.setFixedWidth(200)
    edit.setReadOnly(read_only)
    edit.show()
    qapp.processEvents()
    return edit


def test_clear_button_hover_and_cursor_work_without_a_drag(qapp):
    edit = _shown_edit(qapp)
    assert edit.hasMouseTracking() is True
    button = edit._clear_button_rect().center()

    QTest.mouseMove(edit, button)
    qapp.processEvents()
    assert edit._clear_button_hover is True, "plain hover must light the clear button wash"
    assert edit.cursor().shape() == Qt.CursorShape.ArrowCursor, "clear button is not an I-beam area"

    QTest.mouseMove(edit, QPoint(12, edit.height() // 2))
    qapp.processEvents()
    assert edit._clear_button_hover is False
    assert edit.cursor().shape() == Qt.CursorShape.IBeamCursor

    QTest.mouseMove(edit, button)
    qapp.processEvents()
    assert edit._clear_button_hover is True
    QApplication.sendEvent(edit, QEvent(QEvent.Type.Leave))
    qapp.processEvents()
    assert edit._clear_button_hover is False
    assert edit.cursor().shape() == Qt.CursorShape.IBeamCursor, "leave returns the editable mode cursor"
    edit.close()


def test_read_only_field_keeps_arrow_cursor_on_hover_and_leave(qapp):
    edit = _shown_edit(qapp, read_only=True)
    QTest.mouseMove(edit, QPoint(12, edit.height() // 2))
    qapp.processEvents()
    assert edit.cursor().shape() == Qt.CursorShape.ArrowCursor
    QApplication.sendEvent(edit, QEvent(QEvent.Type.Leave))
    qapp.processEvents()
    assert edit.cursor().shape() == Qt.CursorShape.ArrowCursor
    edit.close()


# -- SpinBox / TimeLineEdit shared cursor + step hover ----------------------


def _value_field(cls):
    if cls is SpinBox:
        field = SpinBox(show_step_buttons=True, field_height=29)
        field.setRange(0, 10)
        field.setValue(2)
        field.resize(240, 29)
    else:
        field = TimeLineEdit()
        field.resize(240, 32)
    field.show()
    QApplication.processEvents()
    return field


@pytest.mark.parametrize("cls", [SpinBox, TimeLineEdit])
def test_value_field_leave_returns_mode_cursor(qapp, cls):
    field = _value_field(cls)
    QTest.mouseMove(field, field._up_button_rect().center())
    qapp.processEvents()
    assert field.cursor().shape() == Qt.CursorShape.ArrowCursor

    QApplication.sendEvent(field, QEvent(QEvent.Type.Leave))
    qapp.processEvents()
    assert field.cursor().shape() == Qt.CursorShape.IBeamCursor, "leaving the gutter restores editable I-beam"

    field.setReadOnly(True)
    QTest.mouseMove(field, field.rect().center())
    qapp.processEvents()
    QApplication.sendEvent(field, QEvent(QEvent.Type.Leave))
    qapp.processEvents()
    assert field.cursor().shape() == Qt.CursorShape.ArrowCursor, "read-only keeps its arrow mode cursor"
    field.close()


@pytest.mark.parametrize("cls", [SpinBox, TimeLineEdit])
def test_hiding_step_buttons_retains_field_mode_cursor(qapp, cls):
    field = _value_field(cls)
    QTest.mouseMove(field, field._up_button_rect().center())
    qapp.processEvents()
    assert field.cursor().shape() == Qt.CursorShape.ArrowCursor

    field.setStepButtonsVisible(False)
    qapp.processEvents()
    assert field.cursor().shape() == Qt.CursorShape.IBeamCursor, (
        "hiding the gutter must not unsetCursor() the field's own I-beam"
    )

    field.setReadOnly(True)
    field.setStepButtonsVisible(True)
    field.setStepButtonsVisible(False)
    qapp.processEvents()
    assert field.cursor().shape() == Qt.CursorShape.ArrowCursor
    field.close()


@pytest.mark.parametrize("cls", [SpinBox, TimeLineEdit])
def test_step_hover_clears_when_host_resizes_under_stationary_pointer(qapp, cls):
    field = _value_field(cls)
    QTest.mouseMove(field, field._up_button_rect().center())
    qapp.processEvents()
    assert field._step_hover_delta == 1

    field.resize(120, field.height())
    qapp.processEvents()
    assert field._step_hover_delta == 0, "resize under a stationary pointer must not leave stale gutter hover"
    field.close()


@pytest.mark.parametrize("cls", [SpinBox, TimeLineEdit])
def test_step_hover_clears_when_host_moves_under_stationary_pointer(qapp, cls):
    field = _value_field(cls)
    QTest.mouseMove(field, field._up_button_rect().center())
    qapp.processEvents()
    assert field._step_hover_delta == 1

    field.move(field.x() + 100, field.y())
    qapp.processEvents()
    assert field._step_hover_delta == 0, "move under a stationary pointer must not leave stale gutter hover"
    field.close()


# -- DropZoneLabel ----------------------------------------------------------


def test_drop_zone_hover_enter_leave_updates_state_signal_and_spec(qapp):
    zone = DropZoneLabel("Drop files here")
    zone.resize(220, 100)
    zone.show()
    qapp.processEvents()
    # A shown widget may already be under the offscreen cursor; start clean.
    QApplication.sendEvent(zone, QEvent(QEvent.Type.Leave))
    qapp.processEvents()
    seen: list[bool] = []
    zone.drop_zone_hover_state_changed.connect(seen.append)
    assert zone._hovered is False

    enter = QEnterEvent(QPointF(10, 10), QPointF(10, 10), QPointF(zone.mapToGlobal(QPoint(10, 10))))
    QApplication.sendEvent(zone, enter)
    qapp.processEvents()
    assert zone._hovered is True
    assert seen == [True]
    inspected = {field.name: field.value for field in build_inspection(zone, zone.inspect_spec).state}
    assert inspected["hovered"] is True

    QApplication.sendEvent(zone, QEvent(QEvent.Type.Leave))
    qapp.processEvents()
    assert zone._hovered is False
    assert seen == [True, False]
    inspected = {field.name: field.value for field in build_inspection(zone, zone.inspect_spec).state}
    assert inspected["hovered"] is False
    zone.close()


# -- Timeline inner scrollbar ----------------------------------------------

from sli_ui_toolkit.ui.widgets.composite.timeline_widget import interaction as timeline_interaction
from sli_ui_toolkit.ui.widgets.composite.timeline_widget import viewport as timeline_viewport
from sli_ui_toolkit.ui.widgets.composite.timeline_widget.widget import TimelineWidget


def _snaps(n: int = 120):
    return [SimpleNamespace(timestamp=float(i)) for i in range(n)]


def _hosted_timeline(qapp: QApplication):
    area = QScrollArea()
    area.setWidgetResizable(False)
    widget = TimelineWidget()
    widget.resize(800, 240)
    area.setWidget(widget)
    area.resize(800, 240)
    area.show()
    qapp.processEvents()
    widget.set_data(_snaps(), fps=30)
    widget.fit_view()
    widget._commitState(widget._current_state(), source="test")
    qapp.processEvents()
    widget.set_zoom(0.02)
    qapp.processEvents()
    return area, widget


def _scrollbar_pixel(widget, sb_rect, idle: QColor, hover: QColor) -> QColor:
    handle = timeline_viewport.get_inner_sb_handle_rect(widget, sb_rect)
    assert not handle.isEmpty()
    bounds = widget.rect().united(handle.toRect().adjusted(-2, -2, 2, 2))
    image = QImage(bounds.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor(0, 0, 0, 0))
    painter = QPainter(image)
    painter.translate(-bounds.topLeft())
    timeline_viewport.draw_inner_scrollbar(
        widget, painter, sb_rect, idle_color=idle, hover_color=hover
    )
    painter.end()
    point = handle.center().toPoint() - bounds.topLeft()
    return image.pixelColor(point)


def test_timeline_inner_scrollbar_hover_is_explicit_and_paint_ignores_cursor(qapp, monkeypatch):
    area, widget = _hosted_timeline(qapp)
    try:
        sb_rect = timeline_viewport.sb_strip_rect(widget)
        idle = QColor("#ff0000")
        hover = QColor("#0000ff")

        widget._sb_hover = False
        assert _scrollbar_pixel(widget, sb_rect, idle, hover).name() == "#ff0000"

        def _forbid_cursor_read():
            raise AssertionError("draw_inner_scrollbar must not read the global cursor")

        monkeypatch.setattr(widget, "cursor", _forbid_cursor_read)
        widget._sb_hover = True
        assert _scrollbar_pixel(widget, sb_rect, idle, hover).name() == "#0000ff"
        widget._sb_hover = False
        assert _scrollbar_pixel(widget, sb_rect, idle, hover).name() == "#ff0000"
    finally:
        area.close()
        area.deleteLater()


def test_timeline_inner_scrollbar_hover_follows_pointer_move_and_leave(qapp):
    area, widget = _hosted_timeline(qapp)
    try:
        sb_rect = timeline_viewport.sb_strip_rect(widget)
        center = sb_rect.center().toPoint()
        QTest.mouseMove(widget, center)
        qapp.processEvents()
        assert widget._sb_hover is True

        QTest.mouseMove(widget, QPoint(30, 30))
        qapp.processEvents()
        assert widget._sb_hover is False

        QTest.mouseMove(widget, center)
        qapp.processEvents()
        assert widget._sb_hover is True
        QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))
        qapp.processEvents()
        assert widget._sb_hover is False
    finally:
        area.close()
        area.deleteLater()


def test_timeline_inner_scrollbar_hover_resyncs_when_geometry_shifts(qapp):
    """A stationary pointer must follow the bar when geometry moves it away/back."""
    area, widget = _hosted_timeline(qapp)
    try:
        sb_rect = timeline_viewport.sb_strip_rect(widget)
        pointer = QPoint(int(sb_rect.left() + 8), int(sb_rect.center().y()))
        QTest.mouseMove(widget, pointer)
        qapp.processEvents()
        assert widget._sb_hover is True

        old_gutter = int(widget.LEFT_GUTTER)
        shifted = min(int(widget.MAX_LEFT_GUTTER), old_gutter + 100)
        assert shifted > old_gutter, "test needs room to shift the bar off the pointer"
        widget._commitState(
            widget._current_state().with_left_gutter(shifted),
            "testGeometryShift",
        )
        qapp.processEvents()
        assert widget._sb_hover is False, "a geometry shift must clear stale bar hover without a pointer move"

        widget._commitState(
            widget._current_state().with_left_gutter(old_gutter),
            "testGeometryRestore",
        )
        qapp.processEvents()
        assert widget._sb_hover is True, "sliding the bar back under a stationary pointer restores hover"

        timeline_interaction.host_scroll(widget)
        qapp.processEvents()
        assert widget._sb_hover is True, "host scroll resync keeps an over-bar pointer hovered"
    finally:
        area.close()
        area.deleteLater()


# -- TextListWidget ---------------------------------------------------------


def _list_with_tooltips(qapp: QApplication, rows: int = 30) -> TextListWidget:
    widget = TextListWidget()
    widget.resize(200, 120)
    for index in range(rows):
        widget.addItem(f"row-{index}")
    widget.set_row_tooltip_provider(lambda index: f"tip {index}")
    widget.show()
    qapp.processEvents()
    return widget


def _hover_list_row(list_widget: TextListWidget, row: int, qapp: QApplication) -> None:
    y = list_widget._padding[1] + row * list_widget.row_height() + list_widget.row_height() // 2
    local = QPoint(30, y)
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(local),
        QPointF(list_widget._rows.mapToGlobal(local)),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(list_widget._rows, event)
    qapp.processEvents()


def test_text_list_hover_clears_on_scroll_and_leave(qapp):
    widget = _list_with_tooltips(qapp)
    try:
        _hover_list_row(widget, 1, qapp)
        assert widget._hover_row == 1
        assert widget.toolTip() == "tip 1"

        bar = widget._scroll.verticalScrollBar()
        assert bar.maximum() > 0
        bar.setValue(bar.value() + 40)
        qapp.processEvents()
        assert widget._hover_row is None, "scrolling under a stationary pointer must clear stale hover"
        assert widget.toolTip() == ""

        _hover_list_row(widget, 1, qapp)
        assert widget._hover_row == 1
        QApplication.sendEvent(widget._rows, QEvent(QEvent.Type.Leave))
        qapp.processEvents()
        assert widget._hover_row is None
        assert widget.toolTip() == "", "leaving the rows clears the row tooltip too"
    finally:
        widget.hide()
        widget.deleteLater()
        qapp.processEvents()


@pytest.mark.parametrize("mutation", ["insert", "take", "clear", "set_items"])
def test_text_list_hover_clears_on_model_rebuild(qapp, mutation):
    widget = _list_with_tooltips(qapp)
    try:
        _hover_list_row(widget, 1, qapp)
        assert widget._hover_row == 1
        assert widget.toolTip() == "tip 1"

        if mutation == "insert":
            widget.insertItem(0, "new-first")
        elif mutation == "take":
            widget.takeItem(0)
        elif mutation == "clear":
            widget.clear()
        else:
            widget.setItems(["a", "b", "c", "d"])
        qapp.processEvents()

        assert widget._hover_row is None, f"{mutation} must clear a stale hover row"
        assert widget.toolTip() == "", f"{mutation} must clear a stale row tooltip"
    finally:
        widget.hide()
        widget.deleteLater()
        qapp.processEvents()


# -- MenuStrip --------------------------------------------------------------


def test_menustrip_leave_clears_pressed_index_too(qapp):
    host = QWidget()
    layout = QVBoxLayout(host)
    strip = MenuStrip(host)
    layout.addWidget(strip)
    layout.addStretch(1)
    strip.add_menu("Off", (ContextMenuAction("off.a", "A"),), enabled=False)
    host.resize(500, 120)
    host.show()
    qapp.processEvents()
    try:
        center = strip._triggers[0].rect.center()
        QTest.mouseMove(strip, pos=center)
        qapp.processEvents()
        QTest.mousePress(strip, Qt.MouseButton.LeftButton, pos=center)
        qapp.processEvents()
        assert strip._pressed_index == 0

        QApplication.sendEvent(strip, QEvent(QEvent.Type.Leave))
        qapp.processEvents()
        assert strip._hover_index == -1
        assert strip._pressed_index == -1, "leaving the strip must clear the press overlay"

        QTest.mouseRelease(strip, Qt.MouseButton.LeftButton, pos=center)
        qapp.processEvents()
        assert strip._pressed_index == -1
    finally:
        host.close()
        host.deleteLater()
        qapp.processEvents()
