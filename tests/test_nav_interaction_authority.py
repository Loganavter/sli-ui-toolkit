"""Canonical navigation interaction authority (TK1) regression coverage.

Proves the single key/Escape/focus owner and the first-class interaction
primitives: local-mode Escape precedence on a real surface, capability
split/selection declarations, attached continuation surfaces and semantic
edge policies.  These tests are intentionally written against the public
widgets and real ``QTest`` keys, not private helpers.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.managers import (
    AttachmentPolicy,
    ControlCapability,
    NavSurface,
    NavigationControl,
    NavigationManager,
    NavigationNode,
    NavigationRegion,
    NavRegion,
    SelectionPolicy,
    declare_control_capabilities,
)
from sli_ui_toolkit.ui.managers.navigation_model import (
    AttachmentPolicy as ModelAttachmentPolicy,
    SelectionPolicy as ModelSelectionPolicy,
)
from sli_ui_toolkit.widgets import BaseFlyout, Slider


class _Cell(QWidget):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.key_presses: list[int] = []
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._keyboard_focus = False
        self._last_focus_reason = None

    def keyPressEvent(self, event) -> None:  # noqa: N802
        self.key_presses.append(int(event.key()))
        event.ignore()


def _cell(
    parent: QWidget,
    label: str,
    x: int,
    y: int,
    w: int = 80,
    h: int = 28,
) -> _Cell:
    widget = _Cell(label, parent)
    widget.setGeometry(x, y, w, h)
    widget.show()
    return widget


def _host(qtbot, width: int = 560, height: int = 320) -> QWidget:
    host = QWidget()
    host.resize(width, height)
    qtbot.addWidget(host)
    host.show()
    qtbot.waitExposed(host)
    QApplication.setActiveWindow(host)
    QApplication.processEvents()
    return host


def _focus(qapp, widget: QWidget) -> None:
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is widget


def _press(qapp, widget: QWidget, key) -> None:
    QTest.keyClick(widget, key)
    qapp.processEvents()


# ---------------------------------------------------------------------------
# (a)/(b) real BaseFlyout + editing Slider: local mode owns the first Escape
# ---------------------------------------------------------------------------

def test_real_flyout_slider_escape_reverts_edit_before_closing_layer(qapp, qtbot):
    host = _host(qtbot)
    anchor = _cell(host, "anchor", 10, 10, 100, 28)
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [NavigationRegion(layout="rows", rows=[[NavigationControl(anchor)]])],
        kind="base",
    )

    flyout = BaseFlyout(host)
    slider = Slider(Qt.Orientation.Horizontal)
    slider.setRange(0, 100)
    slider.setValue(50)
    flyout.add_row("Opacity", slider)
    _focus(qapp, anchor)
    flyout.show_aligned(
        anchor, "top-left", "top-left", grab_focus=True, register_nav_section=True
    )
    qapp.processEvents()
    _focus(qapp, slider)
    node = mgr.top_layer
    assert node is not None and node.owner is flyout and node.kind == "flyout"
    entry = slider.value()

    _press(qapp, slider, Qt.Key.Key_Return)
    assert slider.is_editing() is True
    _press(qapp, slider, Qt.Key.Key_Right)
    assert slider.value() != entry
    changed = slider.value()

    # First Escape cancels only the local VALUE_EDIT mode.
    _press(qapp, slider, Qt.Key.Key_Escape)
    assert slider.is_editing() is False
    assert slider.value() == entry
    assert flyout.isVisible() is True
    assert mgr.top_layer is node
    assert QApplication.focusWidget() is slider

    # A non-editing second Escape pops the transient layer and restores opener.
    _press(qapp, slider, Qt.Key.Key_Escape)
    assert flyout.isVisible() is False
    assert mgr.top_layer is None or mgr.top_layer.owner is not flyout
    assert QApplication.focusWidget() is anchor
    assert changed != entry


def test_surface_manager_never_consumes_escape_for_a_canonical_layer(qapp, qtbot):
    from sli_ui_toolkit.ui.surfaces.manager import SurfaceManager

    surface_mgr = SurfaceManager.get_instance()
    assert not hasattr(surface_mgr, "_handle_escape_event")

    host = _host(qtbot)
    anchor = _cell(host, "anchor", 10, 10, 100, 28)
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [NavigationRegion(layout="rows", rows=[[NavigationControl(anchor)]])],
        kind="base",
    )
    flyout = BaseFlyout(host)
    slider = Slider(Qt.Orientation.Horizontal)
    slider.setRange(0, 100)
    slider.setValue(50)
    flyout.add_row("Opacity", slider)
    flyout.show_aligned(anchor, "top-left", "top-left", grab_focus=True)
    qapp.processEvents()

    event = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Escape,
        Qt.KeyboardModifier.NoModifier,
    )
    assert surface_mgr.eventFilter(slider, event) is False
    assert mgr.top_layer is not None and mgr.top_layer.owner is flyout


def test_policy_types_are_public_manager_exports():
    import sli_ui_toolkit.managers as public_managers
    import sli_ui_toolkit.ui.managers as ui_managers

    assert AttachmentPolicy is ModelAttachmentPolicy
    assert SelectionPolicy is ModelSelectionPolicy
    assert public_managers.AttachmentPolicy is AttachmentPolicy
    assert public_managers.SelectionPolicy is SelectionPolicy
    assert ui_managers.AttachmentPolicy is AttachmentPolicy
    assert ui_managers.SelectionPolicy is SelectionPolicy
    assert "AttachmentPolicy" in public_managers.__all__
    assert "SelectionPolicy" in public_managers.__all__
    assert "AttachmentPolicy" in ui_managers.__all__
    assert "SelectionPolicy" in ui_managers.__all__


def test_focus_and_hide_authorities_are_deleted():
    from sli_ui_toolkit.ui.surfaces.host import SurfaceHost

    mgr = NavigationManager.get_instance()
    for name in (
        "_restore_surface_opener_on_hide",
    ):
        assert not hasattr(mgr, name), f"duplicate focus authority survived: {name}"
    for name in ("install_focus_guard", "focus_guard_filter"):
        assert not hasattr(SurfaceHost, name), f"focus guard survived: {name}"
    assert not hasattr(ControlCapability, "NO_ARROW_CAPTURE")
    for name in ("TEXT_CARET", "SELECTION_CURSOR", "DRILL_IN", "DECLARED_KEYS"):
        assert hasattr(ControlCapability, name)


def test_selection_policy_cursor_and_escape_locality(qapp, qtbot):
    host = _host(qtbot)
    left = _cell(host, "left", 10, 100, 70, 28)
    search = _cell(host, "search", 100, 100, 120, 28)
    right = _cell(host, "right", 260, 100, 70, 28)
    below = _cell(host, "below", 100, 170, 120, 28)
    changes: list[tuple[int, tuple[int, ...]]] = []
    selection = SelectionPolicy(
        count=3,
        current=0,
        anchor=0,
        at_edge="yield",
        moves_focus=False,
        on_selection_changed=lambda p: changes.append(
            (p.current, tuple(sorted(p.selected)))
        ),
    )
    search_control = NavigationControl(
        search,
        capabilities={ControlCapability.SELECTION_CURSOR},
        selection=selection,
    )
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[
                    [
                        NavigationControl(left),
                        search_control,
                        NavigationControl(right),
                    ],
                    [NavigationControl(below)],
                ],
            )
        ],
        kind="base",
    )

    _focus(qapp, search)
    _press(qapp, search, Qt.Key.Key_Down)
    assert selection.current == 1
    assert selection.selected == {1}
    assert QApplication.focusWidget() is search
    _press(qapp, search, Qt.Key.Key_Down)
    assert selection.current == 2
    assert selection.selected == {2}
    assert QApplication.focusWidget() is search
    assert changes == [(1, (1,)), (2, (2,))]

    # At the selection edge, at_edge="yield" hands the key to the region walk.
    _press(qapp, search, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is below

    # Left/Right are not claimed by a vertical selection cursor.
    _focus(qapp, search)
    _press(qapp, search, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is left
    _focus(qapp, search)
    _press(qapp, search, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is right

    # Local selection mode consumes the first Escape without popping a layer.
    popup = QWidget(host)
    popup.setGeometry(300, 20, 180, 90)
    item = _cell(popup, "item", 10, 10, 100, 28)
    popup.show()
    qapp.processEvents()
    local = SelectionPolicy(count=4, current=2, anchor=1, at_edge="consume")
    local.selected = {1, 2}
    layer_control = NavigationControl(
        item,
        capabilities={ControlCapability.SELECTION_CURSOR},
        selection=local,
    )
    _focus(qapp, search)
    node = mgr.push_layer(
        popup,
        kind="popup",
        regions=[NavigationRegion(layout="rows", rows=[[layer_control]])],
    )
    assert mgr.top_layer is node
    assert QApplication.focusWidget() is item
    _press(qapp, item, Qt.Key.Key_Escape)
    assert local.selected == set()
    assert mgr.top_layer is node
    assert QApplication.focusWidget() is item
    _press(qapp, item, Qt.Key.Key_Escape)
    assert mgr.top_layer is not node
    assert QApplication.focusWidget() is search


def test_drill_in_and_explicit_declared_keys(qapp, qtbot):
    host = _host(qtbot)
    drill = _cell(host, "drill", 10, 10, 100, 28)
    right = _cell(host, "right", 160, 10, 100, 28)
    declared = _cell(host, "declared", 10, 70, 100, 28)
    below = _cell(host, "below", 10, 130, 100, 28)
    drill_hits: list[str] = []
    declared_hits: list[int] = []
    drill_control = NavigationControl(
        drill,
        capabilities={ControlCapability.DRILL_IN},
        on_drill_in=lambda direction: (
            drill_hits.append(direction),
            direction == "right",
        )[1],
    )
    declared_control = NavigationControl(
        declared,
        capabilities={ControlCapability.DECLARED_KEYS},
        idle_keys={Qt.Key.Key_Left},
        on_idle_key=lambda key: declared_hits.append(int(key)),
    )
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[
                    [drill_control, NavigationControl(right)],
                    [declared_control],
                    [NavigationControl(below)],
                ],
            )
        ],
        kind="base",
    )

    _focus(qapp, drill)
    _press(qapp, drill, Qt.Key.Key_Right)
    assert drill_hits == ["right"]
    assert QApplication.focusWidget() is drill
    _press(qapp, drill, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is declared

    _focus(qapp, declared)
    _press(qapp, declared, Qt.Key.Key_Left)
    assert declared_hits == [int(Qt.Key.Key_Left)]
    assert QApplication.focusWidget() is declared
    _press(qapp, declared, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is below


def test_attached_continuation_surface_shares_band_and_restores_without_closing(
    qapp, qtbot
):
    host = _host(qtbot)
    anchor = _cell(host, "anchor", 10, 10, 100, 28)
    base_below = _cell(host, "base-below", 10, 70, 100, 28)
    panel = QWidget(host)
    panel.setGeometry(260, 0, 160, 130)
    entry = _cell(panel, "entry", 10, 10, 100, 28)
    second = _cell(panel, "second", 10, 70, 100, 28)
    panel.show()
    mgr = NavigationManager.get_instance()
    base = mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[
                    [NavigationControl(anchor)],
                    [NavigationControl(base_below)],
                ],
            )
        ],
        kind="base",
    )
    attachment = AttachmentPolicy(
        anchor=anchor,
        side="right",
        key_authority="shared",
        enter_policy="auto",
    )
    node = NavigationNode(
        panel,
        "flyout",
        regions=[
            NavigationRegion(
                layout="rows",
                rows=[
                    [NavigationControl(entry)],
                    [NavigationControl(second)],
                ],
            )
        ],
        opener=anchor,
        attachment=attachment,
    )
    _focus(qapp, anchor)
    mgr.push_layer(node)
    assert mgr.top_layer is node
    assert QApplication.focusWidget() is anchor, (
        "attached continuation must not steal focus when pushed"
    )

    _press(qapp, anchor, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is entry
    _press(qapp, entry, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is second
    _press(qapp, second, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is entry
    _press(qapp, entry, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is anchor
    assert mgr.top_layer is node, "exit_to_anchor must not close the attached surface"

    _focus(qapp, second)
    assert mgr.pop_layer(node) is True
    assert QApplication.focusWidget() is anchor
    assert mgr.top_layer is base


def test_attached_continuation_optional_enter_gate(qapp, qtbot):
    host = _host(qtbot)
    anchor = _cell(host, "anchor", 10, 10, 100, 28)
    right = _cell(host, "base-right", 140, 10, 100, 28)
    panel = QWidget(host)
    panel.setGeometry(320, 0, 160, 80)
    entry = _cell(panel, "entry", 10, 10, 100, 28)
    panel.show()
    allow = [False]
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(anchor), NavigationControl(right)]],
            )
        ],
        kind="base",
    )
    attachment = AttachmentPolicy(
        anchor=anchor,
        side="right",
        key_authority="shared",
        enter_policy="optional",
        on_enter=lambda: allow[0],
    )
    node = NavigationNode(
        panel,
        "flyout",
        regions=[NavigationRegion(layout="rows", rows=[[NavigationControl(entry)]])],
        opener=anchor,
        attachment=attachment,
    )
    _focus(qapp, anchor)
    mgr.push_layer(node)
    _press(qapp, anchor, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is right, (
        "optional enter returning False must yield to the base region walk"
    )
    _focus(qapp, anchor)
    allow[0] = True
    _press(qapp, anchor, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is entry
    assert mgr.top_layer is node


def test_semantic_edges_restore_opener_and_pop_distinct(qapp, qtbot):
    host = _host(qtbot)
    anchor = _cell(host, "anchor", 10, 10, 100, 28)
    panel = QWidget(host)
    panel.setGeometry(260, 0, 180, 90)
    first = _cell(panel, "first", 10, 10, 100, 28)
    panel.show()
    mgr = NavigationManager.get_instance()
    base = mgr.declare_surface(
        host,
        [NavigationRegion(layout="rows", rows=[[NavigationControl(anchor)]])],
        kind="base",
    )
    node = NavigationNode(
        panel,
        "flyout",
        regions=[
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(first)]],
                edges={"left": "restore_opener", "right": "pop"},
            )
        ],
        opener=anchor,
    )
    events: list[str] = []
    node.on_close = lambda: events.append("closed")
    _focus(qapp, anchor)
    mgr.push_layer(node)
    assert QApplication.focusWidget() is first
    _press(qapp, first, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is anchor
    assert mgr.top_layer is node
    assert events == []

    _focus(qapp, first)
    _press(qapp, first, Qt.Key.Key_Right)
    assert events == ["closed"]
    assert mgr.top_layer is base
    assert QApplication.focusWidget() is anchor


def test_nav_surface_accepts_attachment_policy(qapp, qtbot):
    host = _host(qtbot)
    anchor = _cell(host, "anchor", 10, 10, 100, 28)
    panel = QWidget(host)
    panel.setGeometry(260, 0, 180, 90)
    entry = _cell(panel, "entry", 10, 10, 100, 28)
    panel.show()
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [NavigationRegion(layout="rows", rows=[[NavigationControl(anchor)]])],
        kind="base",
    )
    surface = NavSurface(
        panel,
        [NavRegion(id="panel-rows", owner=panel, rows=[[NavigationControl(entry)]])],
        kind="flyout",
        opener=anchor,
        attachment=AttachmentPolicy(
            anchor=anchor,
            side="right",
            key_authority="shared",
            enter_policy="auto",
        ),
    )
    _focus(qapp, anchor)
    node = mgr.push_nav_surface(surface)
    assert node.attachment is surface.attachment
    assert QApplication.focusWidget() is anchor
    _press(qapp, anchor, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is entry
