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
from sli_ui_toolkit.ui.widgets.composite.sunburst_chart.segment_item import (
    SegmentSignals,
    SunburstSegmentItem,
    is_valid_segment,
)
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

# -- extended reliability coverage -------------------------------------------


def _hover_event(kind: QEvent.Type, x: float = 10.0, y: float = 10.0) -> QGraphicsSceneHoverEvent:
    event = QGraphicsSceneHoverEvent(kind)
    event.setScenePos(QPointF(x, y))
    return event


def _mouse_event(kind: QEvent.Type, button: Qt.MouseButton = Qt.MouseButton.LeftButton) -> QGraphicsSceneMouseEvent:
    event = QGraphicsSceneMouseEvent(kind)
    event.setButton(button)
    return event


def _segment_items(chart):
    return [
        item
        for item in chart.scene.items()
        if isinstance(item, SunburstSegmentItem)
    ]


def test_deleted_segment_ignores_all_interaction_events(qapp):
    clicked = []
    entered = []
    moved = []
    left = []
    chart = SunburstChartWidget()
    chart.segment_clicked.connect(lambda node, button: clicked.append((node, button)))
    chart.segment_hover_enter.connect(lambda data, pos: entered.append(data))
    chart.segment_hover_move.connect(lambda data, pos: moved.append(data))
    chart.segment_hover_leave.connect(lambda: left.append(1))
    chart.set_segments([_data()])
    item = _segment_items(chart)[0]
    item.hoverEnterEvent(_hover_event(QEvent.Type.GraphicsSceneHoverEnter))
    assert entered and item._hovered

    chart.set_segments([])
    item.hoverEnterEvent(_hover_event(QEvent.Type.GraphicsSceneHoverEnter))
    item.hoverMoveEvent(_hover_event(QEvent.Type.GraphicsSceneHoverMove))
    item.hoverLeaveEvent(_hover_event(QEvent.Type.GraphicsSceneHoverLeave))
    press = _mouse_event(QEvent.Type.GraphicsSceneMousePress)
    item.mousePressEvent(press)
    assert not press.isAccepted(), "a deleted segment must ignore presses"
    assert len(entered) == 1 and not moved and not clicked and not left


def test_click_handler_may_rebuild_the_chart_without_crashing(qapp):
    chart = SunburstChartWidget()
    clicked = []

    def rebuild_on_click(node_id, button):
        clicked.append((node_id, button))
        chart.set_segments([_data(label="Next", node_id="next")])

    chart.segment_clicked.connect(rebuild_on_click)
    chart.set_segments([_data()])
    item = _segment_items(chart)[0]
    event = _mouse_event(QEvent.Type.GraphicsSceneMousePress)
    item.mousePressEvent(event)
    assert event.isAccepted()
    assert clicked == [("alpha", 1)]
    assert [i._segment_data.node_id for i in _segment_items(chart)] == ["next"]


def test_hover_enter_handler_may_rebuild_the_chart_without_crashing(qapp):
    chart = SunburstChartWidget()
    entered = []

    def rebuild_on_enter(data, pos):
        entered.append((data.node_id, pos))
        chart.set_segments([_data(label="Next", node_id="next")])

    chart.segment_hover_enter.connect(rebuild_on_enter)
    chart.set_segments([_data()])
    item = _segment_items(chart)[0]
    item.hoverEnterEvent(_hover_event(QEvent.Type.GraphicsSceneHoverEnter, 7.0, 8.0))
    assert entered and entered[0][0] == "alpha"
    assert [i._segment_data.node_id for i in _segment_items(chart)] == ["next"]


def test_hover_move_handler_may_rebuild_the_chart_without_crashing(qapp):
    chart = SunburstChartWidget()
    moved = []

    def rebuild_on_move(data, pos):
        moved.append((data.node_id, pos))
        chart.set_segments([_data(label="Next", node_id="next")])

    chart.segment_hover_move.connect(rebuild_on_move)
    chart.set_segments([_data()])
    item = _segment_items(chart)[0]
    item.hoverMoveEvent(_hover_event(QEvent.Type.GraphicsSceneHoverMove, 9.0, 11.0))
    assert moved and moved[0][0] == "alpha"
    assert [i._segment_data.node_id for i in _segment_items(chart)] == ["next"]


def test_right_click_emits_button_three_and_ignores_non_interactive(qapp):
    clicked = []
    chart = SunburstChartWidget()
    chart.segment_clicked.connect(lambda node, button: clicked.append((node, button)))
    chart.set_segments(
        [
            _data(node_id="normal"),
            _data(node_id="noclick", start_angle=math.pi / 2, end_angle=math.pi,
                  is_clickable=False),
            _data(node_id="disabled", start_angle=math.pi, end_angle=3 * math.pi / 2,
                  is_disabled=True),
        ]
    )
    by_id = {item._segment_data.node_id: item for item in _segment_items(chart)}
    right = _mouse_event(QEvent.Type.GraphicsSceneMousePress, Qt.MouseButton.RightButton)
    by_id["normal"].mousePressEvent(right)
    assert right.isAccepted() and clicked == [("normal", 3)]

    for node in ("noclick", "disabled"):
        event = _mouse_event(QEvent.Type.GraphicsSceneMousePress)
        by_id[node].mousePressEvent(event)
        assert not event.isAccepted(), f"{node} must ignore presses"
    assert clicked == [("normal", 3)]


def test_hover_signal_payloads_carry_scene_positions(qapp):
    entered = []
    moved = []
    chart = SunburstChartWidget()
    chart.segment_hover_enter.connect(lambda data, pos: entered.append((data, pos)))
    chart.segment_hover_move.connect(lambda data, pos: moved.append((data, pos)))
    chart.set_segments([_data()])
    item = _segment_items(chart)[0]
    item.hoverEnterEvent(_hover_event(QEvent.Type.GraphicsSceneHoverEnter, 12.0, 34.0))
    item.hoverMoveEvent(_hover_event(QEvent.Type.GraphicsSceneHoverMove, 56.0, 78.0))
    assert entered[0][0].node_id == "alpha" and entered[0][1] == QPointF(12.0, 34.0)
    assert moved[0][0].node_id == "alpha" and moved[0][1] == QPointF(56.0, 78.0)


def test_repeated_set_segments_does_not_accumulate_items_or_labels(qapp):
    chart = SunburstChartWidget()
    for i in range(12):
        chart.set_segments(
            [_data(label=f"Label {i}", node_id=f"n{i}")],
            center_text=f"Center {i}",
            center_sub_text="sub",
        )
        gc.collect()
        qapp.processEvents()
        paths = _segment_items(chart)
        assert len(paths) == 1
        assert paths[0]._segment_data.node_id == f"n{i}"
        labels = [item.toPlainText() for item in _text_items(chart)]
        assert labels.count(f"Label {i}") == 1
        assert labels.count(f"Center {i}") == 1
        assert labels.count("sub") == 1
        assert not any(label.startswith("Label ") and label != f"Label {i}" for label in labels)
        assert chart._center_main_item is not None


def test_theme_switch_updates_defaults_and_preserves_custom_pins(qapp, hermetic_theme):
    chart = SunburstChartWidget()
    chart.set_segments([_data()], center_text="center", center_sub_text="sub")
    item = _segment_items(chart)[0]
    light_bg = chart._bg_color.name()
    light_pen = item.pen().color().name()
    light_center = chart._center_main_item.defaultTextColor().name()

    hermetic_theme.set_theme("dark", qapp, await_ripples=False)
    qapp.processEvents()
    dark_item = _segment_items(chart)[0]
    assert chart._bg_color.name() != light_bg
    assert dark_item.pen().color().name() != light_pen
    assert chart._center_main_item.defaultTextColor().name() != light_center

    chart.set_background_color(QColor("#102030"))
    chart.set_gap_color(QColor("#405060"))
    chart.set_center_text_color(QColor("#708090"))
    hermetic_theme.set_theme("light", qapp, await_ripples=False)
    qapp.processEvents()
    assert chart._bg_color.name() == "#102030"
    assert _segment_items(chart)[0].pen().color().name() == "#405060"
    assert chart._center_main_item.defaultTextColor().name() == "#708090"


def test_gap_and_background_setters_apply_before_and_after_segments(qapp):
    chart = SunburstChartWidget()
    chart.set_background_color(QColor("#010203"))
    chart.set_gap_color(QColor("#aabbcc"))
    chart.set_segments([_data(), _data(start_angle=math.pi / 2, end_angle=math.pi,
                                       node_id="b")])
    items = _segment_items(chart)
    assert len(items) == 2
    assert all(item.pen().color().name() == "#aabbcc" for item in items)
    assert chart.view.backgroundBrush().color().name() == "#010203"

    chart.set_gap_color(QColor("#112233"))
    assert all(item.pen().color().name() == "#112233" for item in _segment_items(chart))


def test_center_text_scale_edges_elision_and_missing_parts(qapp):
    chart = SunburstChartWidget()
    long_text = "Very long center text " * 20
    for scale in (0, -5, float("nan"), float("inf"), "bad", 100):
        chart.set_segments(
            [_data()], center_text=long_text, center_sub_text="sub",
            center_font_scale=scale,
        )
        assert chart._center_main_item is not None
        assert chart._center_sub_item is not None
        assert chart._center_main_item.toPlainText() != long_text
        assert chart._center_main_item.font().pointSize() <= 72

    chart.set_segments([_data()], center_text="", center_sub_text="only sub")
    assert chart._center_main_item is None and chart._center_sub_item is not None
    chart.set_segments([_data()], center_text="only main", center_sub_text="")
    assert chart._center_main_item is not None and chart._center_sub_item is None
    chart.set_segments([_data()], center_text="", center_sub_text="")
    assert chart._center_main_item is None and chart._center_sub_item is None


def test_invalid_color_empty_label_and_nonpositive_font_size(qapp):
    chart = SunburstChartWidget()
    chart.set_segments(
        [
            _data(color="", label="Fallback", font_size=0, node_id="fallback"),
            _data(color="#4caf50", label="No font", font_size=-4, node_id="nofont",
                  start_angle=math.pi / 2, end_angle=math.pi),
        ]
    )
    items = {item._segment_data.node_id: item for item in _segment_items(chart)}
    assert items["fallback"].base_color.name() == "#808080"
    assert items["fallback"].toolTip() == "Fallback"
    assert items["fallback"]._label_item is None
    assert items["nofont"]._label_item is None


def test_is_valid_segment_boundaries(qapp):
    assert is_valid_segment(_data())
    assert is_valid_segment(_data(inner_radius=0.0))
    assert is_valid_segment(_data(start_angle=0.0, end_angle=math.tau))
    assert not is_valid_segment(_data(end_angle=0.0))
    assert not is_valid_segment(_data(start_angle=1.0, end_angle=0.5))
    assert not is_valid_segment(_data(inner_radius=-0.1))
    assert not is_valid_segment(_data(inner_radius=0.9, outer_radius=0.9))
    assert not is_valid_segment(_data(end_angle=float("nan")))
    assert not is_valid_segment(_data(end_angle=float("inf")))
    assert not is_valid_segment(_data(start_angle="bad"))  # type: ignore[arg-type]


def test_clear_theme_switch_and_empty_chart_do_not_resurrect_items(qapp, hermetic_theme):
    chart = SunburstChartWidget()
    chart.set_segments([_data()], center_text="center", center_sub_text="sub")
    chart.clear()
    hermetic_theme.set_theme("dark", qapp, await_ripples=False)
    qapp.processEvents()
    assert chart.scene.items() == []
    assert chart._center_main_item is None and chart._center_sub_item is None
    chart.clear()  # idempotent
    chart.fit_to_view()


def test_fit_to_view_handles_zero_size_hidden_and_empty_scene(qapp):
    chart = SunburstChartWidget()
    chart.resize(0, 0)
    chart.fit_to_view()
    chart.set_segments([_data()], center_text="x")
    chart.fit_to_view()
    chart.resize(320, 320)
    chart.fit_to_view()
    chart.set_segments([])
    chart.fit_to_view()


def test_destroyed_chart_cancels_deferred_fit(qapp):
    import shiboken6

    chart = SunburstChartWidget()
    chart.set_segments([_data()], center_text="x")
    timer = chart._fit_timer
    shiboken6.delete(chart)
    qapp.processEvents()
    assert not shiboken6.isValid(timer)


def test_large_segment_set_and_theme_rebuild(qapp, hermetic_theme):
    chart = SunburstChartWidget()
    segments = [
        _data(
            start_angle=i * math.tau / 48,
            end_angle=(i + 1) * math.tau / 48,
            inner_radius=0.25,
            outer_radius=0.9,
            color="#4caf50" if i % 2 == 0 else "#2196f3",
            label=f"S{i}",
            node_id=f"s{i}",
        )
        for i in range(48)
    ]
    chart.set_segments(segments, center_text="48")
    assert len(_segment_items(chart)) == 48
    hermetic_theme.set_theme("dark", qapp, await_ripples=False)
    qapp.processEvents()
    assert len(_segment_items(chart)) == 48
    assert len([item for item in _text_items(chart) if item.parentItem() is not None]) == 48
    chart.clear()
    assert _segment_items(chart) == []


def test_direct_segment_item_construction(qapp):
    data = _data(label="Direct", tooltip="tip", value_text="55%")
    signals = SegmentSignals()
    item = SunburstSegmentItem(data, signals)
    assert isinstance(item, QGraphicsPathItem)
    assert not item.path().isEmpty()
    assert item._label_item is not None
    assert item._label_item.parentItem() is item
    assert item.toolTip() == "tip\n55%"


def test_background_alpha_composites_over_parent(qapp):
    from PySide6.QtWidgets import QWidget

    class _RedHost(QWidget):
        def paintEvent(self, event):  # noqa: N802
            painter = QPainter(self)
            painter.fillRect(self.rect(), QColor(255, 0, 0))
            painter.end()

    host = _RedHost()
    host.resize(300, 300)
    chart = SunburstChartWidget(host)
    chart.setGeometry(0, 0, 300, 300)
    chart.set_background_color(QColor(0, 0, 255, 128))
    chart.set_segments([])
    host.show()
    qapp.processEvents()

    image = QImage(300, 300, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    host.render(image)
    blended = image.pixelColor(10, 10)
    assert blended.alpha() == 255
    assert abs(blended.red() - 127) <= 3
    assert blended.green() == 0
    assert abs(blended.blue() - 128) <= 3

    chart.set_background_color(QColor(0, 0, 255))
    qapp.processEvents()
    opaque = image
    opaque.fill(Qt.GlobalColor.transparent)
    host.render(opaque)
    solid = opaque.pixelColor(10, 10)
    assert solid.red() == 0 and solid.green() == 0 and solid.blue() == 255
