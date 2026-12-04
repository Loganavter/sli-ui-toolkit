"""`TileDeck`: a grid of tiles, one of which opens into a stage beside a rail.

The reference (a page of life-style tiles) is a CSS-grid + Web Animations morph. Qt has neither, so the deck places
its tiles itself and animates their `geometry`; these rows pin the geometry and the state machine, not the look.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEasingCurve, QPointF, QRect, Qt
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.composite.deck import (BODY_PAD, GAP, MINI_HEIGHT, MINI_SIZE, RAIL_WIDTH, TILE_HEIGHT,
                                                       TileDeck)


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
    assert all(rect.height() <= scaled_px(MINI_HEIGHT) + 1 for rect in rail), "a rail tile keeps the mini height"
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
    assert tile.panel() is panel, "the host keeps its widget's identity through the scroll area"
    assert tile.scroll_area() is not None and tile.scroll_area().parent() is tile
    assert panel.parent() is tile.scroll_area().viewport(), "the host panel is reparented into the body scroller"
    assert tile.scroll_area().geometry().top() >= tile.header_height(), "the scroller sits under the header"
    assert tile.rect().contains(tile.scroll_area().geometry())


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


# -- the frame's motion (plan-tile-deck-motion-2026-12-04, P1) -----------------------------------------


def _animated_deck(qtbot, count: int = 3, width: int = 900) -> TileDeck:
    """The same deck as `_deck`, but with its geometry animation left on."""
    _theme()
    deck = TileDeck()
    qtbot.addWidget(deck)
    for index in range(count):
        deck.add_tile(f"t{index}", title=f"Tile {index}", detail=f"{index + 1}x")
    deck.resize(width, deck.sizeHint().height())
    deck.show()
    qtbot.waitExposed(deck)
    qtbot.wait(10)
    return deck


def test_the_motion_uses_the_reference_curve_and_a_clamped_duration(qtbot):
    deck = _animated_deck(qtbot, 3)
    deck.open("t0")
    anim = deck._tile_anims["t0"]

    if hasattr(QEasingCurve, "fromCubicBezier"):
        reference = QEasingCurve.fromCubicBezier(QPointF(0.22, 1), QPointF(0.36, 1))
        assert anim.easingCurve().type() == QEasingCurve.Type.BezierSpline
        assert anim.easingCurve().valueForProgress(0.1) == pytest.approx(reference.valueForProgress(0.1), abs=1e-4)
    else:  # PySide6 < 6.12: the documented OutQuint fallback
        assert anim.easingCurve().type() == QEasingCurve.Type.OutQuint
    assert 320 <= anim.duration() <= 400, "the desktop budget maps into the 320-400 ms band"


def test_duration_comes_from_the_style_hint_and_zero_means_no_animation(monkeypatch):
    class _Style:
        def __init__(self, hint: int) -> None:
            self.hint = hint

        def styleHint(self, _hint, *args) -> int:  # noqa: N802 - Qt API
            return self.hint

    for hint, expected in ((0, 0), (200, 360), (50, 320), (1000, 400)):
        monkeypatch.setattr(QApplication, "style", staticmethod(lambda h=hint: _Style(h)))
        assert TileDeck._duration_ms() == expected


def test_morph_is_a_painted_float_property(qtbot):
    """Content progress is a painted property, not an offscreen opacity effect."""
    deck = _deck(qtbot, 1, 900)
    tile = deck.tile("t0")

    assert tile.morph == pytest.approx(1.0)
    tile.setMorph(2.5)
    assert tile.morph == pytest.approx(1.0), "morph is clamped to [0, 1]"
    tile.setMorph(-1.0)
    assert tile.morph == pytest.approx(0.0)
    tile.setMorph(0.0)
    qtbot.wait(10)
    blank = tile.grab().toImage()
    tile.setMorph(1.0)
    qtbot.wait(10)
    full = tile.grab().toImage()
    assert blank != full, "morph changes what the tile paints, not just a stored number"


def test_morph_is_animated_alongside_the_geometry(qtbot):
    deck = _animated_deck(qtbot, 3)
    deck.open("t0")
    tile = deck.tile("t0")

    qtbot.waitUntil(lambda: 0.0 < tile.morph < 1.0, timeout=1500)
    assert deck.isAnimating(), "the frame animation is still running"
    qtbot.wait(400)
    assert tile.morph == pytest.approx(1.0), "a settled tile shows all its content"


def test_a_mid_flight_retarget_starts_from_the_current_geometry(qtbot):
    """`setEndValue` alone re-interpolates from creation's start and jumps; stop + start=current does not."""
    deck = _animated_deck(qtbot, 3)
    deck.open("t0")
    tile = deck.tile("t0")
    anim = deck._tile_anims["t0"]
    original_start = anim.startValue()
    assert original_start is not None, "the tile's animation carries an explicit 'start = current' value"

    qtbot.waitUntil(lambda: tile.geometry() != original_start, timeout=1500)
    current = QRect(tile.geometry())
    assert current != QRect(original_start), "the tile is genuinely mid-flight"
    deck.open("t1")                       # retargets t0 from the stage toward the rail

    assert QRect(anim.startValue()) == current, "the retarget continues from where the tile IS"


def test_the_panel_keeps_its_final_box_while_the_frame_grows(qtbot):
    deck = _deck(qtbot, 3, 900)           # animated off: one settled stage to measure
    panel = QWidget()
    deck.tile("t0").set_panel(panel)
    deck.open("t0")
    tile = deck.tile("t0")
    final_panel = QRect(panel.geometry())
    final_scroll = QRect(tile.scroll_area().geometry())
    final_tile = QRect(tile.geometry())

    tile.resize(final_tile.width() // 2, final_tile.height())   # an intermediate animation frame

    assert panel.geometry() == final_panel, "the panel is laid out once; the frame clips it"
    assert tile.scroll_area().geometry() == final_scroll, "the scroller keeps its final box through the frames"
    assert panel.width() == final_tile.width() - 2 * scaled_px(BODY_PAD)


def test_the_rail_is_a_sibling_column_not_an_overlay(qtbot):
    deck = _deck(qtbot, 5, 900)
    deck.open("t2")
    rects = deck.target_rects()
    stage = rects["t2"]
    rail = [rects[key] for key in ("t0", "t1", "t3", "t4")]

    assert all(rect.right() <= RAIL_WIDTH for rect in rail), "every rail tile stays in the rail's own column"
    assert stage.left() >= RAIL_WIDTH, "the stage is a sibling column, not painted over the rail"
