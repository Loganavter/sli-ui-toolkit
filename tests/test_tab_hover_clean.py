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


def test_scoped_tab_hover_modules_forbid_global_cursor_and_private_pokes():
    """Guard the scoped modules against reintroducing the removed hacks."""
    root = Path(__file__).resolve().parent.parent
    offenders: list[str] = []

    for relative in _SCOPED_MODULES:
        path = root / relative
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=relative)

        if re.search(r"\bQCursor\b", source) or re.search(
            r"\.\s*_hovered\s*=", source
        ):
            offenders.append(f"{relative}: QCursor or direct ._hovered assignment")
        if "_update_hover_region" in source:
            offenders.append(f"{relative}: private _update_hover_region usage")
        if "set_hover_from_global" in source:
            offenders.append(f"{relative}: set_hover_from_global forwarding")

        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [alias.name for alias in node.names]
                if isinstance(node, ast.ImportFrom) and node.module:
                    names.append(node.module)
                if any(token == "QCursor" or token.endswith(".QCursor") for token in names):
                    offenders.append(f"{relative}:{node.lineno}: QCursor import")
            if isinstance(node, ast.Attribute):
                if node.attr in {"_hovered", "_update_hover_region"}:
                    if isinstance(node.ctx, (ast.Store, ast.Del)):
                        offenders.append(
                            f"{relative}:{node.lineno}: attribute write {node.attr}"
                        )
                if node.attr == "set_hover_from_global":
                    offenders.append(
                        f"{relative}:{node.lineno}: set_hover_from_global reference"
                    )
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id == "setattr" and len(node.args) >= 2:
                    target = node.args[1]
                    if isinstance(target, ast.Constant) and target.value in {
                        "_hovered",
                        "_update_hover_region",
                    }:
                        offenders.append(f"{relative}:{node.lineno}: setattr private poke")
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                if node.value.id == "QCursor" and node.attr == "pos":
                    offenders.append(f"{relative}:{node.lineno}: QCursor.pos()")

    assert offenders == [], "\n".join(offenders)
