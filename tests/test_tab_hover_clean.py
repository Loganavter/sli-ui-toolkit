"""Hover-ownership regression gates for the tab widgets.

Real widget tabs/close buttons are hovered by Button + HoverCoordinator.
Painted tabs keep one widget-local hover index driven by their own mouse
events. Paint/leave logic never reads the global cursor, and a child Leave
never clears a sibling that is still hovered.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QEnterEvent, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTabBar

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.buttons import Button, default_layers
from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState
from sli_ui_toolkit.widgets import AdaptiveTabStrip, CloseButtonPolicy, TopTabBar


_RS = QTabBar.ButtonPosition.RightSide
_SCOPED_MODULES = (
    "src/sli_ui_toolkit/ui/widgets/composite/top_tab_bar/bar.py",
    "src/sli_ui_toolkit/ui/widgets/composite/top_tab_bar/tab_button.py",
    "src/sli_ui_toolkit/ui/widgets/composite/adaptive_tab_strip/close_button.py",
    "src/sli_ui_toolkit/ui/widgets/composite/adaptive_tab_strip/tab_bar.py",
)


def _enter(widget, local_pos: QPoint) -> None:
    global_pos = widget.mapToGlobal(local_pos)
    QApplication.sendEvent(
        widget,
        QEnterEvent(QPointF(local_pos), QPointF(local_pos), QPointF(global_pos)),
    )


def test_real_tab_hover_state_stays_consistent_with_coordinator(qapp):
    """The bar's bookkeeping must not fabricate Button hover behind its back.

    Setting HOVERED directly left ``_hovered_region`` at None, so the
    coordinator's next clear saw "nothing hovered" and the state stuck.
    """
    bar = TopTabBar(close_policy=CloseButtonPolicy.ALL)
    bar.add_item("One")
    bar.add_item("Two")
    bar.resize(bar.sizeHint())
    bar.show()
    qapp.processEvents()
    tab0 = bar._tabs[0].button
    tab1 = bar._tabs[1].button

    _enter(tab1, tab1.rect().center())
    assert ButtonState.HOVERED in tab1.region_states("_main")
    assert tab1._hovered_region == "_main"
    assert tab1.hoverHitTest(QPointF(tab1.rect().center()))
    tab0.setHoverActive(False)
    assert ButtonState.HOVERED not in tab0.region_states("_main")

    # The painted-bar index helper is not a hover setter for real Buttons.
    bar._set_hover_index(0)
    assert ButtonState.HOVERED in tab1.region_states("_main")
    assert tab1._hovered_region == "_main"
    tab0_hovered = ButtonState.HOVERED in tab0.region_states("_main")
    assert tab0_hovered == (tab0._hovered_region == "_main")
    bar.deleteLater()


def test_child_leave_does_not_clear_another_hovered_child(qapp):
    """Entering a sibling and then leaving the previous one keeps hover lit."""
    bar = TopTabBar()
    bar.add_item("One")
    bar.add_item("Two")
    bar.resize(bar.sizeHint())
    bar.show()
    qapp.processEvents()
    tab0 = bar._tabs[0].button
    tab1 = bar._tabs[1].button

    _enter(tab1, tab1.rect().center())
    assert ButtonState.HOVERED in tab1.region_states("_main")
    # Qt may deliver the new child's Enter before the old child's Leave.
    QApplication.sendEvent(tab0, QEvent(QEvent.Type.Leave))
    assert bar._hovering is True, "leaving tab0 cleared the bar while tab1 is hovered"
    assert ButtonState.HOVERED in tab1.region_states("_main")
    assert tab1._hovered_region == "_main"
    bar.deleteLater()


def test_close_child_leave_does_not_clear_other_tab_hover(qapp, monkeypatch):
    """A Leave from one tab's close child must not touch another tab's hover.

    Old path: the close child's Leave read the global cursor and forced the bar
    to clear every real tab's HOVERED state.
    """
    import sli_ui_toolkit.ui.widgets.composite.top_tab_bar.tab_button as tb_module

    class _FakeCursor:
        point = QPoint(900, 900)

        @classmethod
        def pos(cls):
            return cls.point

    monkeypatch.setattr(tb_module, "QCursor", _FakeCursor, raising=False)

    bar = TopTabBar(close_policy=CloseButtonPolicy.ALL)
    bar.add_item("One")
    bar.add_item("Two")
    bar.resize(bar.sizeHint())
    bar.show()
    qapp.processEvents()
    tab0 = bar._tabs[0].button
    close0 = bar._tabs[0].close_button
    tab1 = bar._tabs[1].button
    _FakeCursor.point = tab0.mapToGlobal(tab0.rect().center())

    _enter(tab1, tab1.rect().center())
    assert ButtonState.HOVERED in tab1.region_states("_main")
    assert tab1._hovered_region == "_main"

    QApplication.sendEvent(close0, QEvent(QEvent.Type.Leave))
    assert ButtonState.HOVERED in tab1.region_states("_main")
    assert tab1._hovered_region == "_main"
    bar.deleteLater()


def _sample_top_pixel(close: Button) -> QColor:
    image = QImage(close.size(), QImage.Format.Format_ARGB32)
    image.fill(QColor("#000000"))
    close.render(image)
    return image.pixelColor(close.width() // 2, 2)


def test_close_slot_darkening_follows_explicit_hover_not_global_cursor(
    qapp, monkeypatch
):
    """Paint darkens from ButtonState.HOVERED only, never from QCursor.pos()."""
    import sli_ui_toolkit.ui.widgets.composite.top_tab_bar.bar as tb_module

    class _FakeCursor:
        point = QPoint(900, 900)

        @classmethod
        def pos(cls):
            return cls.point

    monkeypatch.setattr(tb_module, "QCursor", _FakeCursor, raising=False)

    tm = ThemeManager.get_instance()
    tm.register_palettes(
        {
            "surface.background": "#123456",
            "button.toggle.background.hover": "#654321",
            "Window": "#ffffff",
            "dialog.text": "#111111",
        },
        {
            "surface.background": "#abcdef",
            "button.toggle.background.hover": "#fedcba",
            "Window": "#000000",
            "dialog.text": "#dddddd",
        },
    )
    tm.set_theme("light", qapp)

    bar = TopTabBar(close_policy=CloseButtonPolicy.ALL)
    bar.add_item("One")
    bar.resize(bar.sizeHint())
    bar.show()
    qapp.processEvents()
    bar.setCurrentIndex(0)
    qapp.processEvents()
    close = bar._tabs[0].close_button
    assert close is not None

    baseline = _sample_top_pixel(close)

    # Global cursor moved over the X with no hover event: no darkening.
    _FakeCursor.point = close.mapToGlobal(close.rect().center())
    assert _sample_top_pixel(close) == baseline

    # Explicit hover state darkens even with the global cursor far away.
    _FakeCursor.point = QPoint(900, 900)
    _enter(close, close.rect().center())
    qapp.processEvents()
    assert ButtonState.HOVERED in close.region_states("_main")
    hovered = _sample_top_pixel(close)
    assert hovered != baseline
    assert hovered.red() + hovered.green() + hovered.blue() < (
        baseline.red() + baseline.green() + baseline.blue()
    )

    # Leave clears the explicit state; a cursor parked on the X cannot re-darken.
    QApplication.sendEvent(close, QEvent(QEvent.Type.Leave))
    qapp.processEvents()
    assert ButtonState.HOVERED not in close.region_states("_main")
    _FakeCursor.point = close.mapToGlobal(close.rect().center())
    assert _sample_top_pixel(close) == baseline
    bar.deleteLater()


def test_adaptive_compat_close_button_hover_and_click_still_work(qapp):
    """The real-widget compatibility close slot stays hoverable and clickable."""
    from sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip.close_button import (
        _CloseButtonSlot,
        _CloseButtonTabBackgroundLayer,
    )

    strip = AdaptiveTabStrip(
        add_icon="add",
        close_icon="remove",
        close_policy=CloseButtonPolicy.ALL,
        single_tab_closable=True,
    )
    strip.addTab("Only")
    strip.resize(500, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()

    button = Button(
        "remove",
        size=(28, 28),
        icon_size=16,
        corner_radius=5,
        variant="ghost",
        layers=[_CloseButtonTabBackgroundLayer(), *default_layers()],
    )
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    slot = _CloseButtonSlot(button, parent=strip.tab_bar)
    strip.tab_bar.setTabButton(0, _RS, slot)
    qapp.processEvents()

    clicked: list[bool] = []
    button.clicked.connect(lambda: clicked.append(True))

    _enter(button, button.rect().center())
    qapp.processEvents()
    assert ButtonState.HOVERED in button.region_states("_main")
    assert button._hovered_region == "_main"

    QTest.mouseClick(button, Qt.MouseButton.LeftButton, pos=button.rect().center())
    qapp.processEvents()
    assert clicked == [True]
    strip.deleteLater()


_ALLOWLIST: dict[str, tuple[str, ...]] = {}


def _scan_tab_hover_source(source: str, filename: str = "<module>") -> list[str]:
    """AST-only scan for forbidden hover hacks in *source* (empty allowlist).

    Comments and string literals never trigger; aliases, whitespace and
    attribute forms do. ``_ALLOWLIST`` exists solely so the empty allowlist
    is an explicit contract.
    """
    tree = ast.parse(source, filename=filename)
    offenders: list[str] = []
    assert _ALLOWLIST.get(filename, ()) == ()

    def add(reason: str, lineno: int) -> None:
        offenders.append(f"{filename}:{lineno}: {reason}")

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [alias.name for alias in node.names]
            if isinstance(node, ast.ImportFrom) and node.module:
                names.append(node.module)
            for token in names:
                if token == "QCursor" or token.endswith(".QCursor"):
                    add("QCursor import", node.lineno)
        elif isinstance(node, ast.Attribute):
            if node.attr == "_hovered" and isinstance(node.ctx, (ast.Store, ast.Del)):
                add("direct ._hovered assignment", node.lineno)
            if node.attr in {"_update_hover_region", "set_hover_from_global"}:
                add(f"forbidden attribute {node.attr}", node.lineno)
            if node.attr == "pos" and isinstance(node.value, ast.Call):
                callee = node.value.func
                if (
                    isinstance(callee, ast.Attribute)
                    and callee.attr == "QCursor"
                ) or (isinstance(callee, ast.Name) and callee.id == "QCursor"):
                    add("QCursor.pos()", node.lineno)
                elif (
                    isinstance(callee, ast.Attribute)
                    and callee.attr == "cursor"
                    and isinstance(callee.value, ast.Name)
                ) or (isinstance(callee, ast.Name) and callee.id == "cursor"):
                    add("cursor().pos()", node.lineno)
            if node.attr == "pos" and isinstance(node.value, ast.Name):
                if node.value.id in {"q", "cursor"}:
                    add("QCursor.pos() alias", node.lineno)
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "setattr" and len(node.args) >= 2:
                target = node.args[1]
                if isinstance(target, ast.Constant) and target.value in {
                    "_hovered",
                    "_update_hover_region",
                }:
                    add("setattr private poke", node.lineno)
            if isinstance(func, ast.Name) and func.id == "update_hover_region":
                add("private _update_hover_region call", node.lineno)
            if isinstance(func, ast.Name) and func.id == "set_hover_from_global":
                add("set_hover_from_global call", node.lineno)
            if isinstance(func, ast.Attribute):
                if func.attr == "pos":
                    base = func.value
                    if isinstance(base, ast.Name) and base.id.startswith("QCursor"):
                        add("QCursor.pos()", node.lineno)
                    elif isinstance(base, ast.Attribute) and base.attr == "QCursor":
                        add("QCursor.pos()", node.lineno)
                elif func.attr in {"update_hover_region", "set_hover_from_global"}:
                    base = func.value
                    base_name = (
                        base.id
                        if isinstance(base, ast.Name)
                        else base.attr
                        if isinstance(base, ast.Attribute)
                        else None
                    )
                    if func.attr == "set_hover_from_global" or base_name in {
                        "_update_hover_region",
                        "update_hover_region",
                        "set_hover_from_global",
                    }:
                        add(f"forbidden call {func.attr}", node.lineno)
    return offenders


def test_scoped_tab_hover_modules_forbid_global_cursor_and_private_pokes():
    """Guard the scoped modules against reintroducing the removed hacks."""
    assert _ALLOWLIST == {}, "the tab hover guard allowlist must stay empty"
    root = Path(__file__).resolve().parent.parent
    offenders: list[str] = []
    for relative in _SCOPED_MODULES:
        offenders.extend(_scan_tab_hover_source((root / relative).read_text(encoding="utf-8"), relative))
    assert offenders == [], "\n".join(offenders)


@pytest.mark.parametrize(
    "source",
    (
        "QCursor.pos()",
        "from PySide6.QtGui import QCursor\nx = QCursor.pos()",
        "QtGui.QCursor.pos()",
        "q = QtGui.QCursor; q.pos()",
        "cursor = QCursor\ncursor.pos()",
        "self.cursor().pos()",
        "widget.cursor().pos()",
        "tab.button._hovered = True",
        "tab . _hovered = False",
        "setattr(tab.button, '_hovered', True)",
        "del tab.button._hovered",
        "self.button._update_hover_region(pos)",
        "setattr(button, '_update_hover_region', fn)",
        "update_hover_region = self.button._update_hover_region",
        "update_hover_region(pos)",
        "bar.set_hover_from_global(pos)",
        "set_hover_from_global = bar.set_hover_from_global",
        "set_hover_from_global(pos)",
    ),
)
def test_guard_selftest_catches_forbidden_hover_forms(source):
    """Synthetic red fixtures prove the guard catches alias/whitespace forms."""
    assert _scan_tab_hover_source(source), f"guard missed: {source!r}"


@pytest.mark.parametrize(
    "source",
    (
        "self._hovered_region = None",
        "# comment only: no forbidden hover calls",
        "text = 'plain label'",
        "hovered = self.is_hovered()",
        "self._set_hover_index.__name__",
        "self._set_hover_index(1)",
        "self.update()",
        "def setHoverActive(self, active): pass",
    ),
)
def test_guard_selftest_accepts_clean_hover_forms(source):
    """Clean code and harmless mentions must not trip the guard."""
    assert _scan_tab_hover_source(source) == [], f"guard false-positive: {source!r}"
