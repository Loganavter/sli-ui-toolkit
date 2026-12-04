"""`ContextMenu` keyboard parity with `QMenu`: Home/End, paging and type-ahead.

Rows stay the focus targets (no per-row focus proxy), so the painting pipeline's
`FocusLayer` ring follows the keyboard cursor. Every key here is delivered with
`QTest.keyClick` through the real menu widget — no direct handler calls.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
from sli_ui_toolkit.widgets import ContextMenu, ContextMenuAction, ContextMenuSeparator


@pytest.fixture(autouse=True)
def _palettes(qapp):
    manager = ThemeManager.get_instance()
    manager.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    manager.set_theme(FLUENT_DARK)
    yield
    manager.set_theme(FLUENT_LIGHT)


@pytest.fixture
def _keyboard_modality():
    """Keyboard is the last input device, so a programmatic focus grant draws the ring."""
    mgr = NavigationManager.get_instance()
    previous = mgr._last_input_keyboard
    mgr._last_input_keyboard = True
    yield
    mgr._last_input_keyboard = previous


class _ParentSink(QWidget):
    """Records keys the menu declined (Qt propagates an ignored key to its parent)."""

    def __init__(self):
        super().__init__()
        self.keys: list[int] = []

    def keyPressEvent(self, event):  # noqa: N802 - Qt API
        self.keys.append(event.key())
        event.accept()


def _open_menu(qtbot, entries, *, parent=None) -> ContextMenu:
    parent = parent if parent is not None else QWidget()
    parent.resize(640, 480)
    qtbot.addWidget(parent)
    parent.show()
    parent.activateWindow()
    menu = ContextMenu(parent, entries=entries)
    qtbot.addWidget(menu)
    menu.show_aligned(parent, "bottom-left", "top-left", animation="none")
    qtbot.waitExposed(menu)
    return menu


def _focus(row) -> None:
    row.setFocus()
    QApplication.processEvents()


def _accent_pixels(row) -> int:
    """Count accent ink along the row's left edge — the `FocusLayer` ring."""
    image = row.grab().toImage()
    accent = QColor(ThemeManager.get_instance().get_color("accent"))
    count = 0
    for y in range(4, image.height() - 4):
        for x in range(0, 3):
            pixel = image.pixelColor(x, y)
            if (
                abs(pixel.red() - accent.red()) < 40
                and abs(pixel.green() - accent.green()) < 40
                and abs(pixel.blue() - accent.blue()) < 40
                and pixel.alpha() > 40
            ):
                count += 1
    return count


def test_home_end_skip_disabled_rows_and_arrows_stay_in_the_menu(qtbot):
    sink = _ParentSink()
    entries = [
        ContextMenuAction("top_off", "Disabled top", enabled=False),
        ContextMenuAction("alpha", "Alpha"),
        ContextMenuAction("beta", "Beta"),
        ContextMenuAction("bottom_off", "Disabled bottom", enabled=False),
    ]
    menu = _open_menu(qtbot, entries, parent=sink)
    _focus(menu._rows[1])

    QTest.keyClick(menu, Qt.Key.Key_End)
    assert QApplication.focusWidget() is menu._rows[2]
    QTest.keyClick(menu, Qt.Key.Key_Home)
    assert QApplication.focusWidget() is menu._rows[1]
    QTest.keyClick(menu, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is menu._rows[2]
    QTest.keyClick(menu, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is menu._rows[1], "Down wraps over disabled rows"
    assert sink.keys == [], "a modal menu consumes its arrows, even at the edges"


def test_page_keys_move_by_the_visible_page(qtbot):
    entries = [ContextMenuAction(f"a{i}", f"Item {i}") for i in range(8)]
    menu = _open_menu(qtbot, entries)
    _focus(menu._rows[0])

    QTest.keyClick(menu, Qt.Key.Key_PageDown)
    assert QApplication.focusWidget() is menu._rows[-1]
    QTest.keyClick(menu, Qt.Key.Key_PageUp)
    assert QApplication.focusWidget() is menu._rows[0]


def test_typeahead_single_letter_and_two_letter_prefix(qtbot):
    entries = [
        ContextMenuAction("alpha", "Alpha"),
        ContextMenuAction("off", "Able (disabled)", enabled=False),
        ContextMenuAction("another", "Another"),
        ContextMenuAction("aardvark", "Aardvark"),
        ContextMenuAction("gamma", "Gamma"),
    ]
    menu = _open_menu(qtbot, entries)
    _focus(menu._rows[0])

    QTest.keyClick(menu, Qt.Key.Key_A)
    assert QApplication.focusWidget() is menu._rows[2], "one letter cycles from the current row"
    QTest.keyClick(menu, Qt.Key.Key_A)
    assert QApplication.focusWidget() is menu._rows[3], "two quick identical letters search 'aa'"
    QTest.keyClick(menu, Qt.Key.Key_A)
    assert QApplication.focusWidget() is menu._rows[0], "the next single letter cycles again"


def test_typeahead_two_letters_outside_the_window_are_two_searches(qtbot):
    entries = [
        ContextMenuAction("alpha", "Alpha"),
        ContextMenuAction("another", "Another"),
        ContextMenuAction("aardvark", "Aardvark"),
        ContextMenuAction("abacus", "Abacus"),
    ]
    menu = _open_menu(qtbot, entries)
    _focus(menu._rows[2])

    QTest.keyClick(menu, Qt.Key.Key_A)
    assert QApplication.focusWidget() is menu._rows[3]
    qtbot.wait(650)  # past the 600 ms window: the next 'a' is a fresh single-letter search
    QTest.keyClick(menu, Qt.Key.Key_A)
    assert QApplication.focusWidget() is menu._rows[0], "no 'aa' prefix after the window lapsed"


def test_a_menu_with_nothing_to_move_to_yields_its_arrows(qtbot):
    sink = _ParentSink()
    entries = [
        ContextMenuSeparator(),
        ContextMenuAction("off", "Disabled only", enabled=False),
    ]
    menu = _open_menu(qtbot, entries, parent=sink)

    QTest.keyClick(menu, Qt.Key.Key_Down)
    assert sink.keys == [Qt.Key.Key_Down]
    QTest.keyClick(menu, Qt.Key.Key_Up)
    assert sink.keys == [Qt.Key.Key_Down, Qt.Key.Key_Up]


def test_the_focus_ring_follows_the_keyboard_cursor(qtbot, _keyboard_modality):
    entries = [
        ContextMenuAction("alpha", "Alpha"),
        ContextMenuAction("beta", "Beta"),
        ContextMenuAction("gamma", "Gamma"),
    ]
    menu = _open_menu(qtbot, entries)
    _focus(menu._rows[0])

    QTest.keyClick(menu, Qt.Key.Key_Down)
    moved = QApplication.focusWidget()
    assert moved is menu._rows[1]
    QApplication.processEvents()

    assert _accent_pixels(moved) > 5, "the focused row paints the keyboard ring"
    assert _accent_pixels(menu._rows[0]) == 0, "the row the cursor left is plain again"
