"""A row must not offer the controls a nested island owns.

The seam this pins (RVE, 2026-12-04): a nested sub-section's owner lives INSIDE its row's widget, so `_focusable(row)`
saw the island's own controls as members of the row. The row then offered an island member as its landing target and
the way back from the island resolved into the row instead of the island - on the queue card the table's pin is the
table's own header, so it belonged to both, and Down and Up from the table landed on the pin while the pin's arrows left
the card.

Red-before: `_row_focusables` did not exist, and `_focusable(row)` returned the row's own button AND the island's two
buttons - the assertion below fails on that list.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.managers.navigation_sections import AutoNavigationSection, ToolbarRowsSection


def _focusable(parent: QWidget, x: int, y: int) -> QWidget:
    widget = QWidget(parent)
    widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    widget.setGeometry(x, y, 40, 20)
    widget.show()
    return widget


@pytest.fixture
def stand(qapp):
    window = QWidget()
    window.setGeometry(0, 0, 400, 300)
    window.show()

    row = QWidget(window)
    row.setGeometry(0, 0, 400, 60)
    row.show()
    own = _focusable(row, 10, 5)                 # the row's OWN control

    island = QWidget(row)                        # the nested island lives inside the row
    island.setGeometry(0, 30, 400, 60)
    island.show()
    first = _focusable(island, 10, 5)
    second = _focusable(island, 100, 5)
    island.nav_rows = lambda: [island]            # what the toolkit's AutoNavigationSection scans

    section = ToolbarRowsSection(rows_provider=lambda: [row])
    section.add_sub_section(0, AutoNavigationSection(island, yield_at_edges=True))

    yield section, row, own, first, second
    window.close()
    window.deleteLater()
    QApplication.processEvents()


def test_a_row_does_not_offer_the_islands_controls(stand):
    section, row, own, first, second = stand

    raw = section._focusable(row)
    assert set(raw) == {own, first, second}, "the raw scan is what the row used to land on"

    filtered = section._row_focusables(row)
    assert filtered == [own], (
        "the row must offer only its own control; the island's are the island's")
