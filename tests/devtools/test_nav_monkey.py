"""Synthetic offscreen selftests for the stateful scenario runner and seeded monkey.

The fixture window has focusable buttons, click counters, enter/leave hover
tracking, a scroll pane and a slider. Injected defects are built into throwaway
windows so the clean monkey run has a defect-free surface to walk.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from sli_ui_toolkit.devtools import nav_probe  # noqa: E402
from sli_ui_toolkit.devtools.nav_monkey import (  # noqa: E402
    NavMonkey,
    NavScenario,
    ScenarioReport,
    run_monkey,
)


class HoverButton(QPushButton):
    """A button that counts clicks and records enter/leave hover transitions."""

    def __init__(self, text: str, name: str) -> None:
        super().__init__(text)
        self.setObjectName(name)
        self.setMouseTracking(True)
        self.clicks = 0
        self.enters = 0
        self.leaves = 0
        self.moves = 0
        self.clicked.connect(self._on_clicked)

    def _on_clicked(self) -> None:
        self.clicks += 1

    def enterEvent(self, event) -> None:  # noqa: N802
        self.enters += 1
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.leaves += 1
        super().leaveEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self.moves += 1
        super().mouseMoveEvent(event)


class FocusBox(QWidget):
    """A bare focusable box used for focus-steal and focus-drop defects."""

    def __init__(self, name: str, on_key=None) -> None:
        super().__init__()
        self.setObjectName(name)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(100, 22)
        self.on_key = on_key
        self.clicks = 0

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self.on_key is not None and self.on_key(self, event):
            return
        event.accept()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.clicks += 1
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        event.accept()


class FixtureWindow(QWidget):
    """Small test surface: controls, hover targets, scroll pane, slider, optional defect."""

    def __init__(self, defect: str | None = None) -> None:
        super().__init__()
        self.setObjectName("nav_fixture")
        self.defect = defect
        layout = QVBoxLayout(self)
        self.first = HoverButton("First", "first")
        self.second = HoverButton("Second", "second")
        self.third = HoverButton("Third", "third")
        self.disabled = HoverButton("Disabled", "disabled")
        self.disabled.setEnabled(False)
        layout.addWidget(self.first)
        layout.addWidget(self.second)
        layout.addWidget(self.third)
        layout.addWidget(self.disabled)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("scroll")
        self.scroll.setFixedHeight(80)
        self.scroll.setWidgetResizable(False)
        content = QWidget()
        content.setObjectName("scroll_content")
        content.setMinimumSize(200, 500)
        self.scroll.setWidget(content)
        layout.addWidget(self.scroll)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName("slider")
        self.slider.setRange(0, 10)
        self.slider.setValue(5)
        layout.addWidget(self.slider)
        self.covered = None
        self.overlay = None
        self.steal_source = None
        self.steal_target = None
        self.dropper = None
        if defect == "occluded":
            host = QWidget()
            host.setObjectName("stack_host")
            host.setFixedSize(220, 40)
            self.covered = HoverButton("Covered", "covered")
            self.covered.setParent(host)
            self.covered.setGeometry(0, 0, 220, 40)
            self.overlay = QPushButton("Overlay", host)
            self.overlay.setObjectName("overlay")
            self.overlay.setGeometry(0, 0, 220, 40)
            self.overlay.clicked.connect(lambda: None)
            self.overlay.raise_()
            layout.addWidget(host)
            self.stack_host = host
        elif defect == "steal":
            self.steal_source = FocusBox("steal_source")
            self.steal_target = FocusBox("steal_target")
            target = self.steal_target

            def _steal(box, event):
                if event.key() == Qt.Key.Key_Right:
                    QTimer.singleShot(0, target.setFocus)
                    return True
                return False

            self.steal_source.on_key = _steal
            layout.addWidget(self.steal_source)
            layout.addWidget(self.steal_target)
        elif defect == "drop":
            self.dropper = FocusBox("dropper")

            def _drop(box, event):
                if event.key() == Qt.Key.Key_Right:
                    box.clearFocus()
                    return True
                return False

            self.dropper.on_key = _drop
            layout.addWidget(self.dropper)
        self.resize(320, 440)


@pytest.fixture
def make_window(qapp):
    windows: list[FixtureWindow] = []

    def _make(defect: str | None = None) -> FixtureWindow:
        window = FixtureWindow(defect)
        window.show()
        window.activateWindow()
        QApplication.setActiveWindow(window)
        for _ in range(8):
            qapp.processEvents()
        if defect is None:
            window.first.setFocus(Qt.FocusReason.OtherFocusReason)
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


def test_scenario_key_click_move_wheel_land_and_record_traces(qapp, make_window):
    window = make_window()
    probe = _probe(qapp, window)
    scenario = NavScenario(probe, state=lambda: {"first_clicks": window.first.clicks})

    record = scenario.key("Tab")
    assert record["action"] == {"type": "key", "key": "Tab", "modifiers": []}
    assert record["before"] == "HoverButton#first"
    assert record["after"] == "HoverButton#second"
    assert record["outcome"] == "moved-visible"
    assert record["passes"] >= 1
    assert record["state"] == {"first_clicks": 0}

    record = scenario.key("Backtab")
    assert record["after"] == "HoverButton#first"
    assert record["outcome"] == "moved-visible"

    record = scenario.click(window.first)
    assert record["action"]["type"] == "click"
    assert record["widget"] == "HoverButton#first"
    assert record["after"] == "HoverButton#first"
    assert record["outcome"] == "moved-visible"
    assert window.first.clicks == 1
    assert record["state"]["first_clicks"] == 1

    record = scenario.click(window.second, relative=(0.5, 0.5))
    assert record["widget"] == "HoverButton#second"
    assert window.second.clicks == 1

    point = window.third.mapTo(window, window.third.rect().center())
    record = scenario.click((point.x(), point.y()))
    assert record["widget"] == "HoverButton#third"
    assert window.third.clicks == 1

    record = scenario.key("Space")
    assert record["action"]["key"] == "Space"
    assert window.third.clicks == 2

    record = scenario.move(window.first)
    assert record["action"]["type"] == "move"
    assert record["widget"] == "HoverButton#first"
    assert window.first.enters >= 1
    record = scenario.move(window.second)
    assert record["widget"] == "HoverButton#second"
    assert window.first.leaves >= 1
    assert window.second.enters >= 1

    scroll_before = window.scroll.verticalScrollBar().value()
    record = scenario.wheel(window.scroll, -120)
    scroll_after = window.scroll.verticalScrollBar().value()
    assert record["action"]["type"] == "wheel"
    assert record["widget"]
    assert record["scrolled"] is True
    assert record["outcome"] == "handled-scroll"
    assert scroll_after > scroll_before

    record = scenario.quiesce()
    assert record["action"] == {"type": "quiesce"}
    assert record["passes"] >= 1
    record = scenario.wait(2)
    assert record["action"] == {"type": "wait", "ms": 2}

    report = scenario.report()
    assert isinstance(report, ScenarioReport)
    assert report.ok, report.summary()
    assert report.steps == len(report.trace)


def test_scenario_checks_and_traps_are_journaled(qapp, make_window):
    window = make_window()
    probe = _probe(qapp, window)
    scenario = NavScenario(
        probe=probe,
        state=lambda: {"first_clicks": window.first.clicks},
        traps={"whole": window},
    )
    record = scenario.key(
        "Tab",
        expect_focus=window.second,
        expect_state={"first_clicks": 0},
        check=lambda ctx: (ctx["after"] == "HoverButton#second", "second must hold focus"),
    )
    assert [entry["ok"] for entry in record["checks"]] == [True, True, True]
    record = scenario.quiesce(expect_focus="HoverButton#first")
    assert record["checks"][0]["ok"] is False
    report = scenario.report()
    kinds = [finding["kind"] for finding in report.findings]
    assert "check-failed" in kinds
    assert "trap" in kinds
    assert report.ok is False


def test_seeded_monkey_replay_is_byte_identical_and_differs_across_seeds(qapp, make_window):
    rendered = []
    for seed in (7, 7, 8):
        window = make_window()
        monkey = NavMonkey(
            qapp, window, Qt, QTest, root=window, geometry_checks=False,
            state=lambda: {
                "first_clicks": window.first.clicks,
                "second_clicks": window.second.clicks,
                "scroll": window.scroll.verticalScrollBar().value(),
            },
        )
        report = monkey.run(seed=seed, steps=35)
        assert isinstance(report, ScenarioReport)
        assert report.ok, report.summary()
        assert report.seed == seed
        assert report.steps == 35
        assert all({"first_clicks", "second_clicks", "scroll"} <= set(entry["state"]) for entry in report.trace)
        rendered.append(report.canonical())
        window.close()
    assert rendered[0] == rendered[1]
    assert rendered[0] != rendered[2]


def test_run_monkey_convenience_returns_clean_report(qapp, make_window):
    window = make_window()
    probe = _probe(qapp, window)
    report = run_monkey(probe=probe, seed=3, steps=25, root=window, geometry_checks=False)
    assert report.ok, report.summary()
    assert report.seed == 3
    assert report.steps == 25


def test_late_timer_focus_steal_is_a_focus_fight(qapp, make_window):
    window = make_window("steal")
    window.steal_source.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    scenario = NavScenario(_probe(qapp, window))
    record = scenario.key("Right")
    assert record["outcome"] == "focus-fight"
    report = scenario.report()
    assert [finding["kind"] for finding in report.findings] == ["focus-fight"]
    assert report.ok is False


def test_click_on_disabled_button_is_click_disabled(qapp, make_window):
    window = make_window()
    scenario = NavScenario(_probe(qapp, window))
    record = scenario.click(window.disabled)
    assert record["outcome"] == "click-disabled"
    assert record["widget"] == "HoverButton#disabled"
    assert window.disabled.clicks == 0
    report = scenario.report()
    assert "click-disabled" in [finding["kind"] for finding in report.findings]
    assert report.ok is False


def test_click_on_occluded_target_is_click_occluded(qapp, make_window):
    window = make_window("occluded")
    scenario = NavScenario(_probe(qapp, window))
    record = scenario.click(window.covered)
    assert record["outcome"] == "click-occluded"
    assert record["widget"] == "QPushButton#overlay"
    assert window.covered.clicks == 0
    report = scenario.report()
    assert "click-occluded" in [finding["kind"] for finding in report.findings]
    assert report.ok is False


def test_action_leaving_no_focus_is_focus_lost(qapp, make_window):
    window = make_window("drop")
    window.dropper.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    scenario = NavScenario(_probe(qapp, window))
    record = scenario.key("Right")
    assert record["outcome"] == "focus-lost"
    assert record["after"] == "<none>"
    report = scenario.report()
    assert "focus-lost" in [finding["kind"] for finding in report.findings]
    assert report.ok is False


def test_existing_probe_entry_press_and_walk_are_preserved(qapp, make_window):
    window = make_window()
    probe = _probe(qapp, window)
    entry = probe.entry_of(window)
    assert entry is window.first
    move = probe.press("Tab", source=entry)
    assert move["to"] is window.second
    assert move["outcome"] == "moved-visible"
    report = probe.walk(window, entry, budget=24)
    assert report.entry is window.first
    assert report.steps > 0
    assert report.invariants.get("entry-visible") is True
