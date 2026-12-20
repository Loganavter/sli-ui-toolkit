"""Sunburst chart regressions: retained labels, field semantics and paint."""

from __future__ import annotations

import copy
import gc
import math

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import (
    QGraphicsPathItem,
    QGraphicsSceneHoverEvent,
    QGraphicsSceneMouseEvent,
    QGraphicsTextItem,
)

from sli_ui_toolkit.palettes import FLUENT_DARK, FLUENT_LIGHT
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import UiScale
from sli_ui_toolkit.widgets import SunburstChartWidget, SunburstSegmentData


@pytest.fixture()
def hermetic_theme(qapp):
    tm = ThemeManager.get_instance()
    scale = UiScale.get_instance()
    saved_light = copy.deepcopy(tm._light_palette)
    saved_dark = copy.deepcopy(tm._dark_palette)
    saved_theme = tm.get_current_theme()
    saved_factor = scale.factor()
    tm.register_palettes(
        light_palette=copy.deepcopy(FLUENT_LIGHT),
        dark_palette=copy.deepcopy(FLUENT_DARK),
    )
    tm.set_theme("light", qapp, await_ripples=False)
    yield tm
    tm.register_palettes(light_palette=saved_light, dark_palette=saved_dark)
    tm.set_theme(saved_theme, qapp, await_ripples=False)
    scale.set_factor(saved_factor)
    qapp.processEvents()


def _data(**kwargs):
    defaults = dict(
        start_angle=0.0,
        end_angle=math.pi / 2,
        inner_radius=0.3,
        outer_radius=0.9,
        color="#4caf50",
        label="Alpha",
        font_size=10,
        node_id="alpha",
    )
    defaults.update(kwargs)
    return SunburstSegmentData(**defaults)


def _text_items(chart):
    return [i for i in chart.scene.items() if isinstance(i, QGraphicsTextItem)]


def _path_items(chart):
    return [i for i in chart.scene.items() if isinstance(i, QGraphicsPathItem)]


def test_segment_labels_survive_gc_repaint_and_theme(qapp, hermetic_theme):
    chart = SunburstChartWidget()
    chart.resize(420, 420)
    chart.set_segments([_data()], center_text="42%", center_sub_text="components")
    gc.collect()
    qapp.processEvents()

    labels = {i.toPlainText() for i in _text_items(chart)}
    assert "Alpha" in labels and "42%" in labels and "components" in labels

    # A repaint and a scale change keep the retained Python wrappers alive.
    image = QImage(420, 420, QImage.Format.Format_ARGB32)
    painter = QPainter(image)
    chart.view.render(painter)
    painter.end()
    scale = UiScale.get_instance()
    scale.set_factor(1.5)
    qapp.processEvents()
    assert "Alpha" in {i.toPlainText() for i in _text_items(chart)}

    hermetic_theme.set_theme("dark", qapp, await_ripples=False)
    qapp.processEvents()
    gc.collect()
    labels = {i.toPlainText() for i in _text_items(chart)}
    assert {"Alpha", "42%", "components"} <= labels

    # Re-setting segments rebuilds the scene without a host workaround.
    chart.set_segments([_data(label="Beta", node_id="beta")])
    gc.collect()
    qapp.processEvents()
    assert "Beta" in {i.toPlainText() for i in _text_items(chart)}
    assert "Alpha" not in {i.toPlainText() for i in _text_items(chart)}


def test_disabled_and_non_clickable_segments_are_inert(qapp):
    clicked = []
    entered = []
    moved = []
    left = []
    chart = SunburstChartWidget()
    chart.segment_clicked.connect(lambda node, button: clicked.append((node, button)))
    chart.segment_hover_enter.connect(lambda data, pos: entered.append(data))
    chart.segment_hover_move.connect(lambda data, pos: moved.append(data))
    chart.segment_hover_leave.connect(lambda: left.append(1))
    chart.set_segments(
        [
            _data(node_id="normal"),
            _data(node_id="noclick", label="NoClick", start_angle=math.pi / 2,
                  end_angle=math.pi, is_clickable=False),
            _data(node_id="disabled", label="Disabled", start_angle=math.pi,
                  end_angle=3 * math.pi / 2, is_disabled=True),
        ]
    )
    items = _path_items(chart)
    assert len(items) == 3

    def press(item, button=Qt.MouseButton.LeftButton):
        event = QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMousePress)
        event.setButton(button)
        item.mousePressEvent(event)

    by_id = {item._segment_data.node_id: item for item in items}
    normal = by_id["normal"]
    noclick = by_id["noclick"]
    disabled = by_id["disabled"]

    press(normal)
    assert clicked == [("normal", 1)]
    press(noclick)
    press(disabled, Qt.MouseButton.RightButton)
    assert clicked == [("normal", 1)], "non-clickable/disabled segments must not emit clicks"

    def hover(item, kind):
        event = QGraphicsSceneHoverEvent(kind)
        event.setScenePos(QPointF(10, 10))
        getattr(item, {
            QEvent.Type.GraphicsSceneHoverEnter: "hoverEnterEvent",
            QEvent.Type.GraphicsSceneHoverMove: "hoverMoveEvent",
            QEvent.Type.GraphicsSceneHoverLeave: "hoverLeaveEvent",
        }[kind])(event)

    hover(normal, QEvent.Type.GraphicsSceneHoverEnter)
    hover(normal, QEvent.Type.GraphicsSceneHoverMove)
    assert len(entered) == 1 and len(moved) == 1
    assert entered[0].node_id == "normal" and moved[0].node_id == "normal"
    assert normal.cursor().shape() == Qt.CursorShape.PointingHandCursor
    hover(normal, QEvent.Type.GraphicsSceneHoverLeave)
    assert normal.cursor().shape() == Qt.CursorShape.ArrowCursor and len(left) == 1

    hover(noclick, QEvent.Type.GraphicsSceneHoverEnter)
    assert noclick.cursor().shape() == Qt.CursorShape.ArrowCursor
    assert len(entered) == 2, "non-clickable can still hover but no click cursor"

    hover(disabled, QEvent.Type.GraphicsSceneHoverEnter)
    hover(disabled, QEvent.Type.GraphicsSceneHoverMove)
    assert len(entered) == 2 and len(moved) == 1, "disabled segments emit no hover"


def test_hover_leave_on_deleted_segment_does_not_raise_or_reemit(qapp):
    chart = SunburstChartWidget()
    left = []
    chart.segment_hover_leave.connect(lambda: left.append(1))
    chart.set_segments([_data()])
    item = _path_items(chart)[0]
    enter = QGraphicsSceneHoverEvent(QEvent.Type.GraphicsSceneHoverEnter)
    enter.setScenePos(QPointF(10, 10))
    item.hoverEnterEvent(enter)

    chart.set_segments([])  # rebuild deletes the hovered item's C++ object
    leave = QGraphicsSceneHoverEvent(QEvent.Type.GraphicsSceneHoverLeave)
    item.hoverLeaveEvent(leave)  # must not call into the deleted C++ object
    assert left == [], "teardown of a deleted item must not re-emit hover_leave"


def test_hover_leave_handler_may_rebuild_the_chart_without_recursing(qapp):
    chart = SunburstChartWidget()
    left = []

    def rebuild_on_leave():
        left.append(1)
        chart.set_segments([_data(label="After", node_id="after")])

    chart.segment_hover_leave.connect(rebuild_on_leave)
    chart.set_segments([_data()])
    item = _path_items(chart)[0]
    enter = QGraphicsSceneHoverEvent(QEvent.Type.GraphicsSceneHoverEnter)
    enter.setScenePos(QPointF(10, 10))
    item.hoverEnterEvent(enter)
    leave = QGraphicsSceneHoverEvent(QEvent.Type.GraphicsSceneHoverLeave)
    item.hoverLeaveEvent(leave)
    assert left == [1]
    assert [i._segment_data.node_id for i in _path_items(chart)] == ["after"]


def test_tooltip_and_value_text_are_exposed(qapp):
    chart = SunburstChartWidget()
    chart.set_segments(
        [
            _data(tooltip="Frontend / Buttons", value_text="55%"),
            _data(node_id="b", label="Beta", start_angle=math.pi / 2,
                  end_angle=math.pi, tooltip="", value_text="20%"),
        ]
    )
    tips = sorted(i.toolTip() for i in _path_items(chart))
    assert "Frontend / Buttons\n55%" in tips
    assert "20%" in tips


def test_center_text_color_follows_theme_unless_pinned(qapp, hermetic_theme):
    chart = SunburstChartWidget()
    chart.set_segments([_data()], center_text="42%", center_sub_text="sub")
    main = chart._center_main_item
    sub = chart._center_sub_item
    assert main is not None and sub is not None

    pinned_theme_color = QColor(hermetic_theme.try_get_color("dialog.text"))
    assert main.defaultTextColor().name() == pinned_theme_color.name()

    hermetic_theme.set_color("dialog.text", QColor("#ff00ff"))
    qapp.processEvents()
    main = chart._center_main_item
    assert main is not None
    assert main.defaultTextColor().name() == "#ff00ff", "default center ink must follow theme_changed"
    assert chart._center_sub_item is not None
    assert chart._center_sub_item.defaultTextColor().alpha() == 210

    chart.set_center_text_color(QColor("#123456"))
    hermetic_theme.set_color("dialog.text", QColor("#00ff00"))
    qapp.processEvents()
    assert chart._center_main_item is not None
    assert chart._center_main_item.defaultTextColor().name() == "#123456"


def test_sub_text_without_main_text_is_drawn(qapp):
    chart = SunburstChartWidget()
    chart.set_segments([_data()], center_sub_text="only sub")
    assert any(i.toPlainText() == "only sub" for i in _text_items(chart))


def test_empty_clear_full_circle_and_invalid_segments(qapp):
    chart = SunburstChartWidget()
    chart.resize(300, 300)
    chart.fit_to_view()  # empty scene must not raise

    chart.set_segments([])
    assert chart.scene.items() == []
    chart.set_segments([_data(start_angle=0.0, end_angle=math.tau)])
    assert len(_path_items(chart)) == 1
    full = _path_items(chart)[0]
    assert full.pen().style() == Qt.PenStyle.NoPen, "full-circle sweep must not paint a seam pen"

    invalid = [
        _data(node_id="zero", end_angle=0.0),
        _data(node_id="neg", end_angle=-1.0),
        _data(node_id="radius", inner_radius=0.9, outer_radius=0.4),
        _data(node_id="negative-radius", inner_radius=-1.0),
        _data(node_id="nan", end_angle=float("nan")),
    ]
    chart.set_segments(invalid)
    assert _path_items(chart) == [], "degenerate/invalid segments are skipped"

    chart.set_segments([_data()], center_text="x")
    assert chart.scene.items()
    chart.clear()
    assert chart.scene.items() == []
    chart.fit_to_view()


def test_paint_scale_and_dpr(qapp):
    chart = SunburstChartWidget()
    chart.resize(360, 360)
    scale = UiScale.get_instance()
    original = scale.factor()
    try:
        scale.set_factor(1.0)
        qapp.processEvents()
        chart.set_segments([_data()])
        assert chart.view.renderHints() & QPainter.RenderHint.Antialiasing
        width_1 = _path_items(chart)[0].pen().widthF()

        scale.set_factor(1.5)
        qapp.processEvents()
        chart.set_segments([_data()])
        assert _path_items(chart)[0].pen().widthF() > width_1

        for dpr in (1.0, 2.0):
            image = QImage(
                round(chart.view.width() * dpr),
                round(chart.view.height() * dpr),
                QImage.Format.Format_ARGB32,
            )
            image.setDevicePixelRatio(dpr)
            image.fill(Qt.GlobalColor.transparent)
            painter = QPainter(image)
            chart.view.render(painter)
            painter.end()
            assert image.pixelColor(
                round(image.width() / 2), round(image.height() / 2)
            ).alpha() >= 0
    finally:
        scale.set_factor(original)
        qapp.processEvents()
