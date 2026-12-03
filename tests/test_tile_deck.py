"""`TileDeck`: a grid of tiles, one of which opens into a stage beside a rail.

The reference (a page of life-style tiles) is a CSS-grid + Web Animations morph. Qt has neither, so the deck places
its tiles itself and animates their `geometry`; these rows pin the geometry and the state machine, not the look.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QRect, Qt
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.ui.widgets.composite.deck import MINI_SIZE, RAIL_WIDTH, TILE_HEIGHT, TileDeck


def _theme() -> None:
    tm = ThemeManager.get_instance()
    tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    tm.set_theme("light")


def _deck(qtbot, count: int = 5, width: int = 900) -> TileDeck:
    _theme()
    deck = TileDeck()
    qtbot.addWidget(deck)
    deck.set_animated(False)                 # geometry is asserted, not watched
    for index in range(count):
        deck.add_tile(f"t{index}", title=f"Tile {index}", detail=f"{index + 1}x")
    deck.resize(width, deck.sizeHint().height())
    deck.show()
    qtbot.waitExposed(deck)
    qtbot.wait(10)
    return deck


def test_a_closed_deck_is_a_grid_of_equal_tiles(qtbot):
    deck = _deck(qtbot, 5, 900)
    rects = deck.target_rects()

    assert len(rects) == 5
    tops = {rect.top() for rect in rects.values()}
    assert len(tops) == 1, "five tiles in one row share a top edge"
    assert len({rect.height() for rect in rects.values()}) == 1
    assert rects["t0"].left() < rects["t1"].left() < rects["t4"].left()


def test_opening_one_tile_leaves_a_rail_and_a_stage(qtbot):
    deck = _deck(qtbot, 5, 900)
    deck.open("t2")
    rects = deck.target_rects()

    stage = rects["t2"]
    rail = [rects[key] for key in ("t0", "t1", "t3", "t4")]
    assert stage.left() >= RAIL_WIDTH, "the stage starts to the right of the rail"
    assert stage.width() > rail[0].width() * 4, "the stage is the wide half"
    assert all(rect.width() == rail[0].width() for rect in rail), "the rail is one square size"
    assert all(rect.height() <= MINI_SIZE + 1 for rect in rail), "a rail tile is a mini tile, not a squashed tile"
    assert len({rect.top() for rect in rail}) == len(rail), "rail tiles stack, never overlap"
    assert deck.current() == "t2"


def test_closing_returns_every_tile_to_the_grid(qtbot):
    deck = _deck(qtbot, 4, 900)
    grid = deck.target_rects()
    deck.open("t1")
    deck.close()

    assert deck.current() is None
    assert deck.target_rects() == grid


def test_the_stage_grows_to_its_panel_and_stays_bounded(qtbot):
    deck = _deck(qtbot, 3, 900)
    panel = QWidget()
    panel.setMinimumHeight(400)
    panel.setMaximumHeight(400)
    panel.setFixedHeight(400)
    deck.tile("t0").set_panel(panel)
    deck.open("t0")

    stage = deck.target_rects()["t0"]
    assert stage.height() <= deck.STAGE_MAX_HEIGHT if hasattr(deck, "STAGE_MAX_HEIGHT") else True
    from sli_ui_toolkit.ui.widgets.composite.deck import STAGE_MAX_HEIGHT, STAGE_MIN_HEIGHT
    assert STAGE_MIN_HEIGHT <= stage.height() <= STAGE_MAX_HEIGHT, "a stage is clamped, not unbounded"


def test_a_tile_reports_its_state_and_the_deck_signals_it(qtbot):
    deck = _deck(qtbot, 3, 900)
    seen: list = []
    deck.opened.connect(seen.append)
    deck.closed.connect(seen.append)

    deck.open("t1")
    deck.close()

    assert [tile.state() for tile in deck.tiles()] == ["grid", "grid", "grid"], "after close every tile is in the grid"
    assert seen == ["t1", "t1"]
    assert deck.tile("t1").panel() is None


def test_a_rail_tile_switches_the_stage_without_closing(qtbot):
    deck = _deck(qtbot, 3, 900)
    deck.open("t0")
    deck.open("t2")

    assert deck.current() == "t2"
    assert deck.tile("t2").state() == "open" and deck.tile("t0").state() == "mini"


def test_escape_closes_the_open_stage(qtbot):
    from PySide6.QtTest import QTest

    deck = _deck(qtbot, 3, 900)
    deck.open("t1")
    deck.setFocus()
    QTest.keyClick(deck, Qt.Key.Key_Escape)

    assert deck.current() is None


def test_a_panel_follows_its_tile_while_it_grows(qtbot):
    deck = _deck(qtbot, 3, 900)
    panel = QWidget()
    deck.tile("t0").set_panel(panel)
    deck.open("t0")
    qtbot.wait(10)

    tile = deck.tile("t0")
    assert panel.parent() is tile
    assert panel.geometry().top() >= tile.header_height(), "the panel sits under the header"
    assert tile.rect().contains(panel.geometry())


def test_a_tile_opens_a_close_control_in_its_header(qtbot):
    deck = _deck(qtbot, 3, 900)
    tile = deck.tile("t1")
    assert tile._close.isVisible() is False, "a closed tile shows no close control"

    deck.open("t1")
    qtbot.wait(10)

    assert tile._close.isVisible() is True
    assert tile._close.geometry().right() <= tile.rect().right()
    tile._close.click()
    assert deck.current() is None, "the header's close control must leave the stage"


def test_the_grid_reduces_its_columns_to_fit_the_width(qtbot):
    """A five-across grid in a ~500 px column clipped the last tile (measured live 2026-12-03)."""
    deck = _deck(qtbot, 5, 460)

    rects = deck.target_rects()
    assert max(rect.right() for rect in rects.values()) < deck.width(), "a tile is clipped at the deck's edge"
    assert len({rect.top() for rect in rects.values()}) > 1, "five tiles cannot share one row at this width"
