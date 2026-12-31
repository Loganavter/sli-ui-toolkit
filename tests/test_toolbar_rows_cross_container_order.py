"""Canonical row order: geometric auto rows vs explicit cross-container order."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea, QVBoxLayout, QWidget

from sli_ui_toolkit.managers import (
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)


def _host(qtbot) -> QWidget:
    host = QWidget()
    host.resize(400, 400)
    qtbot.addWidget(host)
    host.show()
    qtbot.waitExposed(host)
    return host


def test_auto_container_rows_follow_visual_geometry(qtbot) -> None:
    """One container: geometry decides visual row order."""
    host = _host(qtbot)
    target = QWidget(host)
    target.setGeometry(0, 0, 200, 200)
    target.show()
    bottom = QWidget(target)
    top = QWidget(target)
    for widget, y in ((bottom, 40), (top, 0)):
        widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        widget.setGeometry(0, y, 120, 20)
        widget.show()
    QApplication.processEvents()
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [NavigationRegion(layout="rows", container=target)],
        kind="base",
    )

    bottom.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    QTest.keyClick(bottom, Qt.Key.Key_Up)
    QApplication.processEvents()
    assert QApplication.focusWidget() is top


def test_cross_container_rows_keep_the_host_order(qtbot) -> None:
    """Explicit rows do not override strict-band vertical direction."""
    host = _host(qtbot)
    outer = QVBoxLayout(host)
    outer.setContentsMargins(0, 0, 0, 0)
    pane = QScrollArea(host)
    inner = QWidget()
    pane.setWidget(inner)
    pane.setWidgetResizable(True)
    pane.show()
    inner_layout = QVBoxLayout(inner)
    pane_row = QWidget(inner)
    pane_row.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    inner_layout.addWidget(pane_row)
    sibling = QWidget(host)
    sibling.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    outer.addWidget(sibling)
    outer.addWidget(pane)
    pane_row.show()
    sibling.show()
    QApplication.processEvents()
    mgr = NavigationManager.get_instance()
    mgr.declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[
                    [NavigationControl(pane_row)],
                    [NavigationControl(sibling)],
                ],
            )
        ],
        kind="base",
    )

    pane_row.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    QTest.keyClick(pane_row, Qt.Key.Key_Down)
    QApplication.processEvents()
    assert QApplication.focusWidget() is pane_row, (
        "sibling lies behind/above pane_row: declared row order must not "
        "bypass the strict-band axis gate"
    )
