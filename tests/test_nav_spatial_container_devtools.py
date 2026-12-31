"""Devtools spatial neighbor pools must see declared leaves, not their focusable Surface.

A host flyout can be a StrongFocus Surface container whose only navigation
members are its child controls. Discovery sees both the container and its
children; runtime canonical layers declare only the leaves. Without filtering
the container out of the devtools neighbor pool, an arrow above the flyout
expects the container rect (nearer edge) while the runtime focuses the first
child, reporting a false `wrong-neighbor`.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton, QWidget  # noqa: E402

from sli_ui_toolkit.devtools import nav_probe  # noqa: E402
from sli_ui_toolkit.devtools.nav_layout import LayoutMap  # noqa: E402


class FocusBox(QWidget):
    def __init__(self, name: str, parent: QWidget, geometry, moves=None) -> None:
        super().__init__(parent)
        self.setObjectName(name)
        self.setGeometry(*geometry)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.moves = dict(moves or {})

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = {
            Qt.Key.Key_Left: "Left",
            Qt.Key.Key_Right: "Right",
            Qt.Key.Key_Up: "Up",
            Qt.Key.Key_Down: "Down",
        }.get(event.key())
        target = self.moves.get(key) if key is not None else None
        if target is not None:
            target.setFocus(Qt.FocusReason.OtherFocusReason)
            event.accept()
            return
        event.accept()


class ContainerFixture(QWidget):
    """Focusable Surface + child leaves, beside ordinary controls."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("container_fixture")
        self.resize(420, 380)

        self.btn_guides = FocusBox("btn_guides", self, (40, 20, 120, 30))
        self.side_button = FocusBox("side_button", self, (240, 20, 100, 30))

        # StrongFocus Surface container: top edge at y=52 (gap 2 from btn_guides),
        # child slider top edge at y=60 (gap 10), matching the host W3 geometry.
        self.surface = FocusBox("magnifier_surface", self, (40, 52, 200, 120))
        self.child_slider = FocusBox("child_slider", self.surface, (10, 8, 180, 30))
        self.child_button = FocusBox("child_button", self.surface, (10, 56, 180, 30))
        self.btn_guides.moves = {"Down": self.child_slider, "Right": self.side_button}
        self.child_slider.moves = {"Down": self.child_button, "Up": self.btn_guides}
        self.child_button.moves = {"Up": self.child_slider}
        self.side_button.moves = {"Left": self.btn_guides}

        # Non-focusable layout container: never a control, keeps its leaf usable.
        self.plain_group = QWidget(self)
        self.plain_group.setObjectName("plain_group")
        self.plain_group.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.plain_group.setGeometry(260, 220, 120, 60)
        self.plain_child = FocusBox("plain_child", self.plain_group, (10, 10, 100, 30))

        # A focusable container with no included control descendant stays a leaf.
        self.empty_focus_container = FocusBox("empty_focus_container", self, (40, 220, 120, 40))


@pytest.fixture
def make_window(qapp):
    windows: list[QWidget] = []

    def _make() -> QWidget:
        window = ContainerFixture()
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


def _map_widgets(nav) -> list:
    return [getattr(entry.control, "widget", None) or entry.control for entry in nav.entries]


def test_layout_map_spatial_map_excludes_focusable_container_with_child(make_window):
    window = make_window()
    layout = LayoutMap(window, window)
    nav = layout.spatial_map()
    widgets = _map_widgets(nav)

    assert window.surface not in widgets
    assert window.child_slider in widgets
    assert window.child_button in widgets
    assert window.btn_guides in widgets
    assert window.empty_focus_container in widgets
    assert window.plain_child in widgets
    assert layout.nearest(window.btn_guides, "Down").widget is window.child_slider


def test_probe_spatial_map_for_excludes_focusable_container_with_child(make_window):
    window = make_window()
    nav = nav_probe.spatial_map_for(window)
    widgets = _map_widgets(nav)

    assert window.surface not in widgets
    assert window.child_slider in widgets
    assert window.child_button in widgets
    assert window.btn_guides in widgets
    assert window.empty_focus_container in widgets
    assert window.plain_child in widgets
    expected = nav_probe.expected_neighbor(nav, "Down", source=window.btn_guides)
    assert expected is not None and expected.control is window.child_slider


def test_probe_press_agrees_with_filtered_neighbor_pool(qapp, make_window):
    window = make_window()
    probe = nav_probe.NavProbe(qapp, window, Qt, QTest)
    probe.quiesce()
    move = probe.press("Down", source=window.btn_guides)
    assert move["to"] is window.child_slider
    assert move["expected"] == "FocusBox#child_slider"
    assert move["wrong_neighbor"] is False
    assert move["outcome"] == "moved-visible"


def test_layout_diagnostics_still_list_focusable_container(make_window):
    window = make_window()
    layout = LayoutMap(window, window)
    surface_box = layout.box(window.surface)
    assert surface_box is not None
    assert surface_box in layout.controls
    assert surface_box in layout.visible_controls
    assert any(surface_box in row for row in layout.rows)
    assert any(surface_box in column for column in layout.columns)
    assert surface_box.label in [entry["label"] for entry in layout.as_dict()["controls"]]
