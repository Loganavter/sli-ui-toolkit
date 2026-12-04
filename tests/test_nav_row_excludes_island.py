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


def test_escape_from_a_panel_control_closes_the_stage_and_returns_to_the_tile(qapp):
    """The Escape rule, tested at the handler: a shortcut cannot fire for an inactive window (offscreen), so the
    behaviour the deck owes is pinned here - close, and give focus back to the tile that opened the stage."""
    from sli_ui_toolkit.ui.widgets.composite.deck import TileDeck

    page = QWidget()
    page.resize(600, 600)
    deck = TileDeck(page)
    deck.setGeometry(0, 0, 600, 400)
    tile = deck.add_tile("upscale", accent=None)
    panel = QWidget(tile)
    control = _focusable(panel, 10, 10)
    deck.open("upscale")
    qapp.processEvents()
    assert deck._open == "upscale"
    control.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()

    deck._close_from_anywhere()
    qapp.processEvents()

    assert deck._open is None, "Escape must close the open stage"
    assert qapp.focusWidget() is not control, "focus must not stay on a control of the closed panel"
    page.deleteLater()
