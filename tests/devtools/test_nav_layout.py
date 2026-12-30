"""Synthetic geometry selftests for LayoutMap and the geometry-aware monkey."""

from __future__ import annotations

import json
import random

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QPushButton,
    QScrollArea,
    QWidget,
)

from sli_ui_toolkit.devtools import nav_layout, nav_probe  # noqa: E402
from sli_ui_toolkit.devtools.nav_layout import ControlBox, LayoutMap  # noqa: E402
from sli_ui_toolkit.devtools.nav_monkey import NavMonkey, NavScenario  # noqa: E402


class CounterButton(QPushButton):
    def __init__(self, text: str, name: str, parent=None) -> None:
        super().__init__(text, parent)
        self.setObjectName(name)
        self.setMouseTracking(True)
        self.clicks = 0
        self.enters = 0
        self.moves = 0
        self.clicked.connect(self._on_clicked)

    def _on_clicked(self) -> None:
        self.clicks += 1

    def enterEvent(self, event) -> None:  # noqa: N802
        self.enters += 1
        super().enterEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self.moves += 1
        super().mouseMoveEvent(event)


class LayoutFixture(QWidget):
    def __init__(self, *, defect: bool = False) -> None:
        super().__init__()
        self.setObjectName("layout_fixture")
        self.resize(460, 420)
        self.grid = QWidget(self)
        self.grid.setObjectName("grid")
        self.grid.setGeometry(10, 10, 280, 120)
        self.grid_buttons: dict[str, CounterButton] = {}
        for row in range(2):
            for col in range(3):
                button = CounterButton(f"G{row}{col}", f"g{row}{col}", self.grid)
                button.setGeometry(col * 100, row * 60, 80, 40)
                self.grid_buttons[f"g{row}{col}"] = button
        self.partial = CounterButton("Partial", "partial", self)
        self.partial.setGeometry(20, 160, 100, 40)
        self.overlay = QPushButton("Overlay", self)
        self.overlay.setObjectName("overlay")
        self.overlay.setGeometry(20, 160, 65, 40)
        self.overlay.raise_()
        self.disabled_button = CounterButton("Disabled", "disabled", self)
        self.disabled_button.setGeometry(20, 220, 100, 40)
        self.disabled_button.setEnabled(False)
        self.scroll = QScrollArea(self)
        self.scroll.setObjectName("scroll")
        self.scroll.setGeometry(20, 270, 200, 60)
        self.scroll.setWidgetResizable(False)
        content = QWidget()
        content.setObjectName("scroll_content")
        content.setFixedSize(180, 400)
        self.scroll.setWidget(content)
        self.scroll_top = CounterButton("Top", "scroll_top", content)
        self.scroll_top.setGeometry(10, 10, 100, 30)
        self.scroll_deep = CounterButton("Deep", "scroll_deep", content)
        self.scroll_deep.setGeometry(10, 330, 100, 30)


class ArrowBox(QWidget):
    def __init__(self, name: str, parent, geometry, on_key=None) -> None:
        super().__init__(parent)
        self.setObjectName(name)
        self.setGeometry(*geometry)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.on_key = on_key

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self.on_key is not None and self.on_key(self, event):
            return
        event.accept()


class ManyControlsWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("many_controls")
        self.resize(640, 360)
        self.buttons: list[CounterButton] = []
        for row in range(4):
            for col in range(6):
                button = CounterButton(f"M{row}{col}", f"m{row}{col}", self)
                button.setGeometry(20 + col * 100, 20 + row * 70, 80, 40)
                self.buttons.append(button)


class StripWindow(QWidget):
    """One-row or one-column strip of focusable boxes with configurable key moves."""

    def __init__(self, *, horizontal: bool = True, overrides: dict[int, dict[str, str]] | None = None) -> None:
        super().__init__()
        self.setObjectName("strip_row" if horizontal else "strip_column")
        if horizontal:
            self.resize(380, 100)
        else:
            self.resize(140, 260)
        self.boxes: list[ArrowBox] = []
        self.by_name: dict[str, ArrowBox] = {}
        for index in range(3):
            geometry = ((20 + index * 120, 20, 80, 40) if horizontal
                        else (20, 20 + index * 70, 80, 40))
            name = f"item{index}"
            box = ArrowBox(name, self, geometry)
            self.boxes.append(box)
            self.by_name[name] = box
        forward, backward = ("Right", "Left") if horizontal else ("Down", "Up")
        key_names = {
            Qt.Key.Key_Right: "Right",
            Qt.Key.Key_Left: "Left",
            Qt.Key.Key_Up: "Up",
            Qt.Key.Key_Down: "Down",
        }
        mapping: dict[int, dict[str, str]] = {}
        for index in range(3):
            moves: dict[str, str] = {}
            if index > 0:
                moves[backward] = f"item{index - 1}"
            if index < 2:
                moves[forward] = f"item{index + 1}"
            if overrides and index in overrides:
                moves.update(overrides[index])
            mapping[index] = moves
        for index, box in enumerate(self.boxes):
            def _make(source=mapping[index]):
                def _on_key(box, event):
                    target = source.get(key_names.get(event.key(), ""))
                    if target is not None:
                        self.by_name[target].setFocus(Qt.FocusReason.OtherFocusReason)
                        return True
                    return False
                return _on_key
            box.on_key = _make()


class CleanGridWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("clean_grid")
        self.resize(260, 160)
        self.boxes: dict[str, ArrowBox] = {}
        for row in range(2):
            for col in range(2):
                name = f"b{row}{col}"
                self.boxes[name] = ArrowBox(name, self, (20 + col * 120, 20 + row * 70, 80, 40))
        mapping = {
            "b00": {"Right": "b01", "Down": "b10"},
            "b01": {"Left": "b00", "Down": "b11"},
            "b10": {"Right": "b11", "Up": "b00"},
            "b11": {"Left": "b10", "Up": "b01"},
        }
        key_names = {
            Qt.Key.Key_Right: "Right",
            Qt.Key.Key_Left: "Left",
            Qt.Key.Key_Up: "Up",
            Qt.Key.Key_Down: "Down",
        }
        for name, box in self.boxes.items():
            def _make(source=mapping[name]):
                def _on_key(box, event):
                    target = source.get(key_names.get(event.key(), ""))
                    if target is not None:
                        self.boxes[target].setFocus(Qt.FocusReason.OtherFocusReason)
                        return True
                    return False
                return _on_key
            box.on_key = _make()


class RedJumpWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("red_jump")
        self.resize(440, 120)
        self.left = ArrowBox("left", self, (20, 20, 80, 40))
        self.middle = ArrowBox("middle", self, (160, 20, 80, 40))
        self.right = ArrowBox("right", self, (300, 20, 80, 40))

        def _on_key(box, event):
            if event.key() == Qt.Key.Key_Right:
                self.left.setFocus(Qt.FocusReason.OtherFocusReason)
                return True
            return False

        self.middle.on_key = _on_key


class WrapGridWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("wrap_grid")
        self.resize(260, 160)
        self.top_left = ArrowBox("top_left", self, (20, 20, 80, 40))
        self.top_right = ArrowBox("top_right", self, (160, 20, 80, 40))
        self.bottom_left = ArrowBox("bottom_left", self, (20, 90, 80, 40))
        self.bottom_right = ArrowBox("bottom_right", self, (160, 90, 80, 40))

        def _on_key(box, event):
            if event.key() == Qt.Key.Key_Right:
                self.bottom_left.setFocus(Qt.FocusReason.OtherFocusReason)
                return True
            return False

        self.top_right.on_key = _on_key


class DropJumpWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("drop_jump")
        self.resize(320, 120)
        self.left = ArrowBox("drop_left", self, (20, 20, 80, 40))
        self.right = ArrowBox("drop_right", self, (200, 20, 80, 40))

        def _on_key(box, event):
            if event.key() == Qt.Key.Key_Right:
                box.clearFocus()
                return True
            return False

        self.left.on_key = _on_key


@pytest.fixture
def make_widget(qapp):
    windows: list[QWidget] = []

    def _make(cls, **kwargs):
        window = cls(**kwargs)
        window.show()
        window.activateWindow()
        QApplication.setActiveWindow(window)
        for _ in range(8):
            qapp.processEvents()
        windows.append(window)
        return window

    yield _make
    for window in windows:
        try:
            window.close()
        except RuntimeError:
            pass


def _probe(qapp, window):
    probe = nav_probe.NavProbe(qapp, window, Qt, QTest)
    probe.quiesce()
    return probe


def _box_map(layout: LayoutMap) -> dict[str, ControlBox]:
    return {box.object_name: box for box in layout.controls}


def test_layout_map_grid_geometry_rows_columns_nearest_and_json(make_widget):
    window = make_widget(LayoutFixture)
    layout = LayoutMap(window.grid, window)
    boxes = _box_map(layout)
    assert set(boxes) == {"g00", "g01", "g02", "g10", "g11", "g12"}
    g00 = boxes["g00"]
    assert g00.rect == (10, 10, 80, 40)
    assert g00.center == (49, 29)
    assert boxes["g12"].rect == (210, 70, 80, 40)
    assert boxes["g12"].center == (249, 89)
    assert g00.visible and g00.enabled and g00.focusable and g00.accepts_focus
    assert g00.parent == "QWidget#grid"
    assert g00.surface == "LayoutFixture#layout_fixture"
    assert g00.text == "G00"
    assert g00.class_name == "CounterButton"
    assert g00.sample_points and layout.sample_point(window.grid_buttons["g00"]) == g00.center

    rows = layout.rows
    assert len(rows) == 2
    assert [[box.object_name for box in row] for row in rows] == [["g00", "g01", "g02"], ["g10", "g11", "g12"]]
    columns = layout.columns
    assert len(columns) == 3
    assert [[box.object_name for box in column] for column in columns] == [
        ["g00", "g10"], ["g01", "g11"], ["g02", "g12"],
    ]

    assert layout.nearest(window.grid_buttons["g00"], "Right").object_name == "g01"
    assert layout.nearest(window.grid_buttons["g00"], "Down").object_name == "g10"
    assert layout.nearest(window.grid_buttons["g11"], "Left").object_name == "g10"
    assert layout.nearest(window.grid_buttons["g11"], "Up").object_name == "g01"
    assert layout.nearest(window.grid_buttons["g11"], "Right").object_name == "g12"
    assert layout.nearest(window.grid_buttons["g02"], "Right") is None
    assert layout.nearest(window.grid_buttons["g00"], "Up") is None
    neighbors = layout.neighbors(window.grid_buttons["g00"])
    assert neighbors["Right"].object_name == "g01"
    assert neighbors["Down"].object_name == "g10"
    assert neighbors["Left"] is None and neighbors["Up"] is None
    assert layout.overlaps() == []

    payload = layout.as_dict()
    encoded = json.dumps(payload, sort_keys=True)
    assert '"g00"' in encoded
    assert payload["rows"] == [["CounterButton#g00", "CounterButton#g01", "CounterButton#g02"],
                               ["CounterButton#g10", "CounterButton#g11", "CounterButton#g12"]]


def test_layout_map_occluder_overlap_sampling_scroll_and_refresh(make_widget):
    window = make_widget(LayoutFixture)
    layout = LayoutMap(window)
    boxes = _box_map(layout)
    partial = boxes["partial"]
    overlay = boxes["overlay"]
    assert partial.rect == (20, 160, 100, 40)
    assert partial.center == (69, 179)
    assert partial.occluder == "QPushButton#overlay"
    assert 0.0 < partial.visible_fraction < 1.0
    assert partial.visible_rect is not None
    point = layout.sample_point(window.partial)
    assert point is not None
    assert point[0] > 84
    assert point != partial.center
    assert layout.hit_test(point) is partial
    assert layout.hit_test(layout.geometry_of(window.overlay)[1]) is overlay
    assert layout.hit_test(point).widget is window.partial
    rng_point = layout.sample_point(window.partial, rng=random.Random(3))
    assert rng_point in partial.sample_points and layout.hit_test(rng_point) is partial

    overlap_pairs = layout.overlaps()
    assert any({entry["a"], entry["b"]} == {"CounterButton#partial", "QPushButton#overlay"}
               for entry in overlap_pairs)

    disabled = boxes["disabled"]
    assert not disabled.enabled
    assert not disabled.focusable
    assert not disabled.accepts_focus
    assert disabled.visible

    scroll_container = layout.container(window.scroll)
    assert scroll_container is not None
    assert scroll_container.scroll_pane is True
    assert scroll_container.label == "QScrollArea#scroll"
    assert scroll_container in layout.containers
    top_box = boxes["scroll_top"]
    deep_box = boxes["scroll_deep"]
    assert top_box.surface == "QScrollArea#scroll"
    assert top_box.visible and top_box.visible_fraction > 0
    assert deep_box.visible_fraction == 0.0
    assert deep_box.sample_points == ()
    assert layout.sample_point(window.scroll_deep) is None

    json.dumps(layout.as_dict(), sort_keys=True)

    window.grid.move(30, 40)
    layout.refresh()
    boxes = _box_map(layout)
    assert boxes["g00"].rect == (30, 40, 80, 40)
    window.grid_buttons["g01"].hide()
    layout.refresh()
    hidden = layout.box(window.grid_buttons["g01"])
    assert hidden.visible is False
    assert hidden.sample_points == ()
    assert layout.sample_point(window.grid_buttons["g01"]) is None
    assert [box.object_name for box in layout.rows[0]] == ["g00", "g02"]
    window.grid_buttons["g01"].show()
    layout.refresh()
    assert len(layout.rows) >= 2
    assert layout.box(window.grid_buttons["g01"]).visible is True
    window.resize(520, 460)
    layout.refresh()
    assert layout.as_dict()["size"] == [520, 460]


def test_geometry_aware_click_move_wheel_and_trace(make_widget, qapp):
    window = make_widget(LayoutFixture)
    scenario = NavScenario(_probe(qapp, window))
    record = scenario.click(window.partial)
    assert window.partial.clicks == 1
    assert record["outcome"] == "moved-visible"
    assert record["widget"] == "CounterButton#partial"
    geometry = record["geometry"]
    assert geometry["source"] == "layout"
    assert geometry["point"][0] > 84
    assert geometry["target"] == "CounterButton#partial"
    assert geometry["target_rect"] == [20, 160, 100, 40]
    assert geometry["target_center"] == [69, 179]
    assert geometry["hit"] == "CounterButton#partial"
    assert geometry["hit_control"] == "CounterButton#partial"
    assert geometry["after_center"] is not None
    assert "click-occluded" not in [finding["kind"] for finding in scenario.report().findings]

    record = scenario.move(window.partial)
    assert window.partial.enters >= 1
    assert record["geometry"]["source"] == "layout"
    assert record["geometry"]["hit"] == "CounterButton#partial"
    assert record["geometry"]["point"][0] > 84

    scroll_before = window.scroll.verticalScrollBar().value()
    record = scenario.wheel(window.scroll, -120)
    assert record["scrolled"] is True
    assert window.scroll.verticalScrollBar().value() > scroll_before
    assert record["geometry"]["source"] == "layout"
    assert record["geometry"]["point"] is not None
    report = scenario.report()
    assert report.ok, report.summary()

    explicit = NavScenario(_probe(qapp, window))
    record = explicit.click(window.partial, pos=(10, 10))
    assert record["geometry"]["source"] == "explicit"
    assert record["outcome"] == "click-occluded"
    assert "click-occluded" in [finding["kind"] for finding in explicit.report().findings]


def test_seeded_geometry_monkey_replay_is_deterministic(make_widget, qapp):
    rendered = []
    for seed in (11, 11, 12):
        window = make_widget(LayoutFixture)
        window.grid_buttons["g00"].setFocus(Qt.FocusReason.OtherFocusReason)
        monkey = NavMonkey(qapp, window, Qt, QTest, root=window, geometry_checks=True)
        report = monkey.run(seed=seed, steps=20, stop_on_violation=False)
        assert report.seed == seed
        assert all("geometry" in entry and isinstance(entry["geometry"], dict) for entry in report.trace)
        rendered.append(report.canonical())
        window.close()
    assert rendered[0] == rendered[1]
    assert rendered[0] != rendered[2]


def test_clean_grid_arrow_movement_has_no_spatial_jump(make_widget, qapp):
    window = make_widget(CleanGridWindow)
    window.boxes["b00"].setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    scenario = NavScenario(_probe(qapp, window))
    record = scenario.key("Right")
    assert record["after"] == "ArrowBox#b01"
    assert record["geometry"]["arrow"]["ok"] is True
    assert record["geometry"]["arrow"]["direction"] == "Right"
    assert record["violations"] == []
    record = scenario.key("Down")
    assert record["after"] == "ArrowBox#b11"
    assert record["geometry"]["arrow"]["ok"] is True
    record = scenario.key("Left")
    assert record["after"] == "ArrowBox#b10"
    record = scenario.key("Up")
    assert record["after"] == "ArrowBox#b00"
    report = scenario.report()
    assert report.ok, report.summary()
    assert all(finding["kind"] != "spatial-jump" for finding in report.findings)


def test_spatial_jump_red_fixture_opt_out_and_allowed_jump(make_widget, qapp):
    window = make_widget(RedJumpWindow)
    window.middle.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    scenario = NavScenario(_probe(qapp, window))
    record = scenario.key("Right")
    assert record["before"] == "ArrowBox#middle"
    assert record["after"] == "ArrowBox#left"
    assert [violation["kind"] for violation in record["violations"]] == ["spatial-jump"]
    arrow = record["geometry"]["arrow"]
    assert arrow["direction"] == "Right"
    assert arrow["before_rect"] == [160, 20, 80, 40]
    assert arrow["after_rect"] == [20, 20, 80, 40]
    assert arrow["dx"] < 0
    report = scenario.report()
    assert report.ok is False
    finding = next(entry for entry in report.findings if entry["kind"] == "spatial-jump")
    assert finding["detail"]["direction"] == "Right"
    assert finding["detail"]["before_rect"] == [160, 20, 80, 40]
    assert finding["detail"]["after_rect"] == [20, 20, 80, 40]

    opt_window = make_widget(RedJumpWindow)
    opt_window.middle.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    opted = NavScenario(_probe(qapp, opt_window), geometry_checks=False)
    record = opted.key("Right")
    assert record["after"] == "ArrowBox#left"
    assert record["geometry"]["arrow"] is None
    assert opted.report().ok is True

    allowed_window = make_widget(RedJumpWindow)
    allowed_window.middle.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    allowed = NavScenario(
        _probe(qapp, allowed_window),
        allowed_jumps=[("ArrowBox#middle", "Right", "ArrowBox#left")],
    )
    record = allowed.key("Right")
    assert record["geometry"]["arrow"]["allowed"] is True
    assert record["violations"] == []
    assert allowed.report().ok is True

    callback_window = make_widget(RedJumpWindow)
    callback_window.middle.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    callback = NavScenario(
        _probe(qapp, callback_window),
        allowed_jumps=lambda ctx: ctx["direction"] == "Right" and ctx["dx"] < 0,
    )
    callback.key("Right")
    assert callback.report().ok is True


def test_two_dimensional_row_wrap_right_is_reported_honestly(make_widget, qapp):
    window = make_widget(WrapGridWindow)
    window.top_right.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    scenario = NavScenario(_probe(qapp, window))
    record = scenario.key("Right")
    assert record["after"] == "ArrowBox#bottom_left"
    assert [violation["kind"] for violation in record["violations"]] == ["spatial-jump"]
    assert scenario.report().ok is False


def test_focus_loss_does_not_add_spatial_jump(make_widget, qapp):
    window = make_widget(DropJumpWindow)
    window.left.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    scenario = NavScenario(_probe(qapp, window))
    record = scenario.key("Right")
    assert record["outcome"] == "focus-lost"
    kinds = [finding["kind"] for finding in scenario.report().findings]
    assert "focus-lost" in kinds
    assert "spatial-jump" not in kinds


def test_single_row_strip_clean_left_right_has_no_spatial_jump(make_widget, qapp):
    window = make_widget(StripWindow, horizontal=True)
    layout = LayoutMap(window, window)
    assert len(layout.rows) == 1 and len(layout.columns) == 3
    window.boxes[0].setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    scenario = NavScenario(_probe(qapp, window))
    record = scenario.key("Right")
    assert record["after"] == "ArrowBox#item1"
    assert record["geometry"]["arrow"]["ok"] is True
    assert record["violations"] == []
    record = scenario.key("Left")
    assert record["after"] == "ArrowBox#item0"
    assert record["geometry"]["arrow"]["ok"] is True
    assert record["violations"] == []
    assert scenario.report().ok is True


def test_single_row_strip_reverse_right_is_spatial_jump(make_widget, qapp):
    window = make_widget(StripWindow, horizontal=True, overrides={1: {"Right": "item0"}})
    layout = LayoutMap(window, window)
    assert len(layout.rows) == 1
    window.boxes[1].setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    scenario = NavScenario(_probe(qapp, window))
    record = scenario.key("Right")
    assert record["before"] == "ArrowBox#item1"
    assert record["after"] == "ArrowBox#item0"
    assert [violation["kind"] for violation in record["violations"]] == ["spatial-jump"]
    assert record["geometry"]["arrow"]["ok"] is False
    assert scenario.report().ok is False


def test_single_row_strip_wrap_right_is_flagged_and_allowed_jumps_exempts(make_widget, qapp):
    window = make_widget(StripWindow, horizontal=True, overrides={2: {"Right": "item0"}})
    layout = LayoutMap(window, window)
    assert len(layout.rows) == 1
    window.boxes[2].setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    scenario = NavScenario(_probe(qapp, window))
    record = scenario.key("Right")
    assert record["before"] == "ArrowBox#item2"
    assert record["after"] == "ArrowBox#item0"
    assert [violation["kind"] for violation in record["violations"]] == ["spatial-jump"]
    assert record["geometry"]["arrow"]["dx"] < 0
    assert scenario.report().ok is False

    allowed_window = make_widget(StripWindow, horizontal=True, overrides={2: {"Right": "item0"}})
    allowed_window.boxes[2].setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    allowed = NavScenario(
        _probe(qapp, allowed_window),
        allowed_jumps=[("ArrowBox#item2", "Right", "ArrowBox#item0")],
    )
    record = allowed.key("Right")
    assert record["after"] == "ArrowBox#item0"
    assert record["geometry"]["arrow"]["allowed"] is True
    assert record["violations"] == []
    assert allowed.report().ok is True


def test_single_column_strip_clean_up_down_has_no_spatial_jump(make_widget, qapp):
    window = make_widget(StripWindow, horizontal=False)
    layout = LayoutMap(window, window)
    assert len(layout.columns) == 1 and len(layout.rows) == 3
    window.boxes[0].setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    scenario = NavScenario(_probe(qapp, window))
    record = scenario.key("Down")
    assert record["after"] == "ArrowBox#item1"
    assert record["geometry"]["arrow"]["ok"] is True
    assert record["violations"] == []
    record = scenario.key("Up")
    assert record["after"] == "ArrowBox#item0"
    assert record["geometry"]["arrow"]["ok"] is True
    assert record["violations"] == []
    assert scenario.report().ok is True


def test_single_column_strip_reverse_down_is_spatial_jump(make_widget, qapp):
    window = make_widget(StripWindow, horizontal=False, overrides={1: {"Down": "item0"}})
    layout = LayoutMap(window, window)
    assert len(layout.columns) == 1
    window.boxes[1].setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    scenario = NavScenario(_probe(qapp, window))
    record = scenario.key("Down")
    assert record["before"] == "ArrowBox#item1"
    assert record["after"] == "ArrowBox#item0"
    assert [violation["kind"] for violation in record["violations"]] == ["spatial-jump"]
    assert record["geometry"]["arrow"]["ok"] is False
    assert scenario.report().ok is False


def test_single_column_strip_wrap_down_is_flagged_and_allowed_jumps_exempts(make_widget, qapp):
    window = make_widget(StripWindow, horizontal=False, overrides={2: {"Down": "item0"}})
    layout = LayoutMap(window, window)
    assert len(layout.columns) == 1
    window.boxes[2].setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    scenario = NavScenario(_probe(qapp, window))
    record = scenario.key("Down")
    assert record["before"] == "ArrowBox#item2"
    assert record["after"] == "ArrowBox#item0"
    assert [violation["kind"] for violation in record["violations"]] == ["spatial-jump"]
    assert record["geometry"]["arrow"]["dy"] < 0
    assert scenario.report().ok is False

    allowed_window = make_widget(StripWindow, horizontal=False, overrides={2: {"Down": "item0"}})
    allowed_window.boxes[2].setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    allowed = NavScenario(
        _probe(qapp, allowed_window),
        allowed_jumps=[("ArrowBox#item2", "Down", "ArrowBox#item0")],
    )
    record = allowed.key("Down")
    assert record["after"] == "ArrowBox#item0"
    assert record["geometry"]["arrow"]["allowed"] is True
    assert record["violations"] == []
    assert allowed.report().ok is True


def test_layout_map_geometry_is_lazy_cached_and_hit_tested_per_control(make_widget, monkeypatch):
    window = make_widget(ManyControlsWindow)
    calls: list[tuple] = []
    original = nav_layout._hit_widget

    def _spy(window_arg, point):
        calls.append((window_arg, point))
        return original(window_arg, point)

    monkeypatch.setattr(nav_layout, "_hit_widget", _spy)
    layout = LayoutMap(window, window)
    assert len(layout.controls) == 24
    assert calls == []

    layout.refresh()
    assert calls == []

    target = window.buttons[0]
    assert len(layout.rows) == 4
    assert len(layout.columns) == 6
    assert layout.nearest(target, "Right") is not None
    assert len(layout.neighbors(target)) == 4
    assert calls == []

    box = layout.box(target)
    assert box._geometry_ready is False
    assert box.occluder is None
    used_first = len(calls)
    assert used_first > 0
    assert box.visible_rect == box.rect
    assert box.visible_fraction == 1.0
    assert box.sample_points
    assert len(calls) == used_first, "repeated geometry field access must be served from cache"

    other = window.buttons[7]
    other_box = layout.box(other)
    assert other_box._geometry_ready is False
    before = len(calls)
    point = layout.sample_point(other)
    assert point is not None
    delta = len(calls) - before
    assert delta > 0
    assert delta < used_first * 3
    assert len(calls) < used_first * 5
    assert sum(1 for candidate in layout.controls if candidate._geometry_ready) == 2

    payload = layout.as_dict()
    assert len(payload["controls"]) == 24
    assert all(candidate._geometry_ready for candidate in layout.controls)

    after_as_dict = len(calls)
    layout.refresh()
    assert len(calls) == after_as_dict, "refresh must invalidate caches without hitting widgets"
    assert all(not candidate._geometry_ready for candidate in layout.controls)
