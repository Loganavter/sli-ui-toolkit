"""Auto-row canonical regions must walk VISUAL ROWS — the dialog case.

The legacy auto-rows section claimed ancestor containers and walked rows by
geometry. The canonical model expresses the same layout with a
``NavigationRegion(layout="rows", container=...)`` on the dialog's base
surface: focus on the dialog itself bootstraps into the first row, Up/Down
move between visual rows without changing column, and click realign lands on
the nearest row/control.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.managers import (
    NavigationManager,
    NavigationRegion,
)


class _Focusable(QWidget):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)


def _dialog_with_rows(qtbot):
    """Dialog → container(owner) → three rows with deterministic geometry.

    centre points: Row1-full x=60 y=22 · Row2-left x=40 y=62 ·
    Row2-right x=110 y=62 · Row3-tail x=40 y=102.
    Columns overlap their adjacent rows so strict directional-band navigation
    reaches each declared visual row; off-band row order is not a fallback.
    """
    dialog = QWidget()
    dialog.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    dialog.resize(400, 300)
    qtbot.addWidget(dialog)

    container = QWidget(dialog)
    container.setGeometry(0, 0, 400, 300)

    row1 = _Focusable("Row1-full", container)
    row1.setGeometry(10, 10, 100, 24)
    row2_left = _Focusable("Row2-left", container)
    row2_left.setGeometry(10, 50, 60, 24)
    row2_right = _Focusable("Row2-right", container)
    row2_right.setGeometry(80, 50, 60, 24)
    row3 = _Focusable("Row3-right-aligned", container)
    row3.setGeometry(10, 90, 60, 24)

    dialog.show()
    qtbot.waitExposed(dialog)
    for w in container.findChildren(QWidget):
        w.show()
    QApplication.processEvents()

    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        dialog,
        [NavigationRegion(layout="rows", container=container)],
        kind="base",
    )
    return {
        "dialog": dialog,
        "container": container,
        "manager": mgr,
        "row1": row1,
        "row2_left": row2_left,
        "row2_right": row2_right,
        "row3": row3,
    }


def _press(key) -> None:
    focused = QApplication.focusWidget()
    assert focused is not None
    QApplication.sendEvent(
        focused,
        QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier),
    )
    QApplication.processEvents()


def _label() -> str:
    focused = QApplication.focusWidget()
    return getattr(focused, "label", type(focused).__name__ if focused else "<none>")


def test_down_from_dialog_bootstraps_and_walks_rows(qapp, qtbot):
    """Down on the dialog itself enters the rows, then steps row by row."""
    built = _dialog_with_rows(qtbot)
    built["dialog"].setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is built["dialog"], (
        "test setup: the dialog must hold focus (the live report's state)"
    )

    _press(Qt.Key.Key_Down)
    assert _label() == "Row1-full", _label()

    # Down keeps the COLUMN: full row's centre (60) is nearest Row2-left (40).
    _press(Qt.Key.Key_Down)
    assert _label() == "Row2-left", _label()

    _press(Qt.Key.Key_Down)
    assert _label() == "Row3-right-aligned", _label()

    # At the bottom edge Down must NOT step sideways (Row3 has no sibling).
    _press(Qt.Key.Key_Down)
    assert _label() == "Row3-right-aligned", _label()


def test_up_from_right_half_goes_to_row_above_not_sideways(qapp, qtbot):
    built = _dialog_with_rows(qtbot)
    built["row2_right"].setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()

    _press(Qt.Key.Key_Up)
    assert _label() == "Row1-full", _label()
    assert _label() != "Row2-left", "Up moved sideways inside the row"

    # At the top edge Up stays in the row (default consume).
    _press(Qt.Key.Key_Up)
    assert _label() == "Row1-full", _label()


def test_right_moves_inside_the_row_only(qapp, qtbot):
    built = _dialog_with_rows(qtbot)
    built["row2_left"].setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()

    _press(Qt.Key.Key_Right)
    assert _label() == "Row2-right", _label()

    # At the row's right edge Right stays put (no wrap into another row).
    _press(Qt.Key.Key_Right)
    assert _label() == "Row2-right", _label()

    _press(Qt.Key.Key_Left)
    assert _label() == "Row2-left", _label()


def test_click_realign_lands_nearest_row_and_control(qapp, qtbot):
    built = _dialog_with_rows(qtbot)
    mgr = built["manager"]

    tail_pos = built["row3"].mapToGlobal(QPoint(5, 5))
    mgr._realign.last_click_pos = tail_pos
    mgr._realign.realign_pending = True
    assert mgr._realign.realign_to_last_click(mgr) is True
    assert QApplication.focusWidget() is built["row3"]

    right_pos = built["row2_right"].mapToGlobal(QPoint(5, 5))
    mgr._realign.last_click_pos = right_pos
    mgr._realign.realign_pending = True
    assert mgr._realign.realign_to_last_click(mgr) is True
    assert QApplication.focusWidget() is built["row2_right"]
    assert QApplication.focusWidget() is not built["row2_left"]


def test_empty_and_single_row_surfaces_keep_their_behaviour(qapp, qtbot):
    empty = QWidget()
    empty.setGeometry(0, 0, 100, 100)
    qtbot.addWidget(empty)
    empty.show()
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        empty,
        [NavigationRegion(layout="rows", container=empty)],
        kind="base",
    )
    assert empty.isVisible()
    one_row = _dialog_with_rows(qtbot)
    only = one_row["row3"]
    for name in ("row1", "row2_left", "row2_right"):
        one_row[name].hide()
    QApplication.processEvents()
    only.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert _label() == "Row3-right-aligned"
    _press(Qt.Key.Key_Down)
    assert _label() == "Row3-right-aligned", "single row: Down must be consumed, not move"
