"""Nav probe/scenario invariants: no scroll-pane landing, no missing keyboard ring.

Two failures seen in a real host window: an arrow landed on a StrongFocus
``QScrollArea`` (so the next arrow scrolled the pane instead of moving between
controls), and a keyboard landing on a toolkit control had ``_keyboard_focus``
cleared while keyboard modality was active (no focus ring painted). The probe's
discovery used the raw ``accepts_keyboard_focus`` predicate and had no class or
violation for either, so a monkey walk reported ``moved-visible`` on both.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QScrollArea, QVBoxLayout, QWidget

from sli_ui_toolkit.devtools import nav_probe
from sli_ui_toolkit.devtools.nav_layout import LayoutMap
from sli_ui_toolkit.devtools.nav_monkey import NavMonkey, NavScenario
from sli_ui_toolkit.managers import NavigationControl, NavigationRegion
from sli_ui_toolkit.ui.managers.nav_rows import accepts_navigation_focus


class _PaneLandingButton(QPushButton):
    """Focuses a scroll pane on Right, mimicking a broken arrow landing."""

    def __init__(self, pane: QScrollArea, parent: QWidget | None = None) -> None:
        super().__init__("Pane landing", parent)
        self.setObjectName("pane_landing")
        self.pane = pane

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Right:
            self.pane.setFocus(Qt.FocusReason.TabFocusReason)
            event.accept()
            return
        super().keyPressEvent(event)


class _RinglessButton(QPushButton):
    """A ring-capable control whose focus ring is cleared on keyboard focus."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Ringless", parent)
        self.setObjectName("ringless")
        self._keyboard_focus = False

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self._keyboard_focus = False


class _RingedButton(QPushButton):
    """A control that keeps its keyboard ring on focus."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Ringed", parent)
        self.setObjectName("ringed")
        self._keyboard_focus = True

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self._keyboard_focus = True


@pytest.fixture
def make_window(qapp):
    windows: list[QWidget] = []

    def _make(kind: str) -> QWidget:
        window = QWidget()
        window.setObjectName("invariant_window")
        window.resize(360, 260)
        layout = QVBoxLayout(window)
        pane = QScrollArea()
        pane.setObjectName("strong_pane")
        pane.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        pane.setFixedHeight(120)
        content = QWidget()
        content.setMinimumSize(200, 400)
        pane.setWidget(content)
        layout.addWidget(pane)
        if kind == "pane-landing":
            first = _PaneLandingButton(pane, window)
            second = _RingedButton(window)
        elif kind == "ring-missing":
            first = _RingedButton(window)
            second = _RinglessButton(window)
        else:
            first = _RingedButton(window)
            second = _RingedButton(window)
            first.setObjectName("first")
            second.setObjectName("second")
        layout.addWidget(first)
        layout.addWidget(second)
        window.show()
        window.activateWindow()
        QApplication.setActiveWindow(window)
        for _ in range(8):
            qapp.processEvents()
        first.setFocus(Qt.FocusReason.OtherFocusReason)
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


def test_discovery_excludes_strong_focus_scroll_pane(qapp, make_window):
    window = make_window("clean")
    pane = window.findChild(QScrollArea, "strong_pane")
    assert pane is not None
    assert pane.focusPolicy() & Qt.FocusPolicy.TabFocus
    assert accepts_navigation_focus(pane) is False

    targets = NavMonkey(qapp, window, Qt, QTest, root=window).discover_targets()
    assert pane not in targets
    assert window.findChild(_RingedButton, "first") in targets
    assert window.findChild(_RingedButton, "second") in targets

    probe = _probe(qapp, window)
    assert probe.entry_of(window) is window.findChild(_RingedButton, "first")

    boxes = LayoutMap(window, window)
    assert boxes.container(pane) is not None
    assert boxes.box(pane) is None
    assert all(box.widget is not pane for box in boxes.controls)


def _declare_pane_opt_in(window, pane):
    from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager

    NavigationManager.get_instance().declare_surface(
        window,
        [NavigationRegion(layout="rows", id="pane-caret",
                          rows=[[NavigationControl(pane)]])],
        kind="base",
    )


def test_scenario_key_landing_on_scroll_pane_is_pane_focus_violation(
    qapp, make_window, navigation_manager_reset
):
    window = make_window("pane-landing")
    pane = window.findChild(QScrollArea, "strong_pane")
    _declare_pane_opt_in(window, pane)
    scenario = NavScenario(_probe(qapp, window))

    record = scenario.key("Right")
    assert QApplication.focusWidget() is pane
    assert record["outcome"] == "pane-focus"
    assert "pane-focus" in [finding["kind"] for finding in scenario.report().findings]
    assert scenario.report().ok is False


def test_probe_walk_reports_pane_focus_without_pane_in_denominator(
    qapp, make_window, navigation_manager_reset
):
    window = make_window("pane-landing")
    pane = window.findChild(QScrollArea, "strong_pane")
    _declare_pane_opt_in(window, pane)
    probe = _probe(qapp, window)
    entry = probe.entry_of(window)
    assert entry is window.findChild(_PaneLandingButton, "pane_landing")

    move = probe.press("Right", source=entry)
    assert QApplication.focusWidget() is pane
    assert move["outcome"] == "pane-focus"

    report = probe.walk(window, entry, budget=12)
    assert report.total == 2, f"scroll pane must not be in the control denominator: {report.summary()}"
    assert "pane-focus" in [finding[0] for finding in report.findings]
    assert report.ok is False


def test_scenario_key_on_ringless_control_is_ring_missing_violation(
    qapp, make_window, navigation_manager_reset
):
    window = make_window("ring-missing")
    ringless = window.findChild(_RinglessButton, "ringless")
    mgr = navigation_manager_reset
    mgr.note_keyboard_input(int(Qt.Key.Key_Right))
    scenario = NavScenario(_probe(qapp, window))

    record = scenario.key("Right")
    assert QApplication.focusWidget() is ringless
    assert record["outcome"] == "ring-missing"
    assert "ring-missing" in [finding["kind"] for finding in scenario.report().findings]
    assert scenario.report().ok is False


def test_probe_press_on_ringless_control_reports_ring_missing(qapp, make_window):
    window = make_window("ring-missing")
    ringless = window.findChild(_RinglessButton, "ringless")
    probe = _probe(qapp, window)
    entry = probe.entry_of(window)
    move = probe.press("Right", source=entry)
    assert QApplication.focusWidget() is ringless
    assert move["outcome"] == "ring-missing"


def test_bare_modifiers_and_clicks_do_not_report_ring_missing(
    qapp, make_window, navigation_manager_reset
):
    window = make_window("ring-missing")
    ringless = window.findChild(_RinglessButton, "ringless")
    scenario = NavScenario(_probe(qapp, window))

    record = scenario.key("Shift")
    assert record["outcome"] != "ring-missing"
    assert "ring-missing" not in [finding["kind"] for finding in scenario.report().findings]

    record = scenario.click(ringless)
    assert record["outcome"] != "ring-missing"
    assert "ring-missing" not in [finding["kind"] for finding in scenario.report().findings]


def test_pointer_actions_on_scroll_pane_are_not_pane_focus_violations(
    qapp, make_window, navigation_manager_reset
):
    window = make_window("pane-landing")
    pane = window.findChild(QScrollArea, "strong_pane")
    _declare_pane_opt_in(window, pane)
    scenario = NavScenario(_probe(qapp, window))

    move = scenario.move(pane)
    assert "pane-focus" not in [finding["kind"] for finding in scenario.report().findings]
    assert scenario.report().ok, scenario.report().summary()

    click = scenario.click(pane)
    assert "pane-focus" not in [finding["kind"] for finding in scenario.report().findings]
    assert scenario.report().ok, scenario.report().summary()

    record = scenario.key("Right")
    assert QApplication.focusWidget() is pane
    assert record["outcome"] == "pane-focus"
    assert "pane-focus" in [finding["kind"] for finding in scenario.report().findings]
    assert scenario.report().ok is False


def test_allowed_panes_opt_in_suppresses_pane_focus(
    qapp, make_window, navigation_manager_reset
):
    window = make_window("pane-landing")
    pane = window.findChild(QScrollArea, "strong_pane")
    _declare_pane_opt_in(window, pane)
    probe = nav_probe.NavProbe(qapp, window, Qt, QTest, allowed_panes=(pane,))
    probe.quiesce()
    entry = probe.entry_of(window)
    move = probe.press("Right", source=entry)
    assert QApplication.focusWidget() is pane
    assert move["outcome"] != "pane-focus"
    report = probe.walk(window, entry, budget=12)
    assert "pane-focus" not in [finding[0] for finding in report.findings]


def test_clean_fixture_path_stays_green(qapp, make_window):
    window = make_window("clean")
    probe = _probe(qapp, window)
    entry = probe.entry_of(window)
    move = probe.press("Tab", source=entry)
    assert move["outcome"] == "moved-visible"
    report = probe.walk(window, entry, budget=12)
    assert report.ok, report.summary()
    assert "pane-focus" not in report.outcomes
    assert "ring-missing" not in report.outcomes

    scenario = NavScenario(probe)
    record = scenario.key("Tab")
    assert record["outcome"] == "moved-visible"
    assert scenario.report().ok, scenario.report().summary()
