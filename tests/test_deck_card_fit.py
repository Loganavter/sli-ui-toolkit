"""The deck's card box and picture-slot clips follow the design, not the window.

Two owner reports (2026-12-04) share this file:

* *"нужно убрать скейлинг по ширине и высоте у этих карточек за исключением изменения размера всего интерфейса
  UI"* - a card is ONE design box (`TILE_WIDTH` x `TILE_HEIGHT` resolved through `scaled_px` at the live
  `UiScale` factor); the deck's own width may only pick how many cards stand in a row and leave the excess as
  margin, and `UiScale` is the one scaler allowed to resize a card;
* *"первый кадр как-то криво обрезан - слева и сверху там углы прямоугольные"* - a hosted preview is a CHILD
  widget that paints itself after the tile's `paintEvent` returns, so the slot's rounded plate was covered by the
  child's square corners until the host's own artwork drew over them. The child is now masked to the slot's
  rounded region, and the corner row below reads a real `grab()` of the tile.

Offscreen only: masks and geometry are read from the widgets, and the pixel row samples a `grab()` (the tile's
own paint device), so no window is needed.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.ui.widgets.composite.deck import (FACE_GAP, FACE_NAME_BLOCK, FACE_PAD_BOTTOM, FACE_PAD_TOP,
                                                      FACE_PAD_X, FACE_SLOT, GAP, RAIL_WIDTH, STAGE_MIN_WIDTH,
                                                      TILE_HEIGHT, TILE_WIDTH, TileDeck)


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


@pytest.fixture
def ui_factor():
    """Yield the process-wide `UiScale` and restore it: one singleton is shared with every later test."""
    scale = UiScale.get_instance()
    original = scale.factor()
    yield scale
    scale.set_factor(original)


class _SolidPreview(QWidget):
    """A host-style preview that paints one flat colour, so a corner leak is unmistakable in a grab."""

    COLOUR = QColor(0xE0, 0x10, 0x60)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.COLOUR)
        painter.end()


def _close_enough(a: QColor, b: QColor, tolerance: int = 40) -> bool:
    return all(abs(getattr(a, channel)() - getattr(b, channel)()) <= tolerance
               for channel in ("red", "green", "blue"))


# -- the card box comes from the design, not the window -------------------------------------------------


def test_the_card_box_is_identical_at_two_very_different_deck_widths(qtbot):
    """900 px and 1600 px draw the SAME card; only the column count and the margin differ."""
    narrow = _deck(qtbot, 5, 900)
    wide = _deck(qtbot, 5, 1600)

    narrow_card = narrow.target_rects()["t0"]
    wide_card = wide.target_rects()["t0"]
    assert narrow_card.size() == wide_card.size() == QSize(scaled_px(TILE_WIDTH), scaled_px(TILE_HEIGHT)), (
        "a card must not grow or shrink with the deck's width")
    assert narrow._grid_columns() < wide._grid_columns(), "the width decides how many cards fit a row"
    assert max(rect.right() for rect in wide.target_rects().values()) < wide.width() - scaled_px(TILE_WIDTH), (
        "an excess of space stays as margin instead of stretching the cards")


def test_the_deck_asks_for_one_card_wide_and_never_for_the_grid(qtbot):
    """`sizeHint` still names no width (it fed the page's scroll content); the CARD width is the minimum."""
    deck = _deck(qtbot, 5, 900)
    assert deck.sizeHint().width() == 0, "the deck still does not ask a layout for its grid width"
    assert deck.minimumSizeHint().width() == scaled_px(TILE_WIDTH), (
        "below one card the deck cannot draw without clipping a card")

    deck.open("t0")
    assert deck.minimumSizeHint().width() == (scaled_px(RAIL_WIDTH) + scaled_px(GAP)
                                              + scaled_px(STAGE_MIN_WIDTH)), (
        "an open deck's floor is the rail plus the stage's own minimum")


def test_the_ui_scale_is_the_one_scaler_of_the_card_box(qtbot, ui_factor):
    """A factor change MUST resize the cards: it is the single allowed scaler (the window is not)."""
    deck = _deck(qtbot, 3, 900)
    before = QSize(deck.target_rects()["t0"].size())

    ui_factor.set_factor(1.5)
    qtbot.wait(50)                       # UiMetrics coalesces through a zero timer

    after = deck.target_rects()["t0"]
    assert after.size() != before, "an interface-scale change must resize the card"
    assert after.width() == scaled_px(TILE_WIDTH) == round(TILE_WIDTH * 1.5)
    assert after.height() == scaled_px(TILE_HEIGHT) == round(TILE_HEIGHT * 1.5)
    assert deck.minimumSizeHint().width() == scaled_px(TILE_WIDTH), "the floor follows the same factor"


# -- the face slot is square, so a 1:1 preview fits whole (owner, 2026-12-05) ----------------------------


def test_the_face_slot_is_square_and_the_card_height_is_derived_from_it(qtbot):
    """Owner, 2026-12-05, screenshot of the Decompress card: *"по высоте немного квадратные гифки не влазят,
    где-то на пикселей 8 обрезается"*.

    The face slot was 174x156 (the name strip was bottom-anchored, so the slot took whatever height was left), and
    the deck plays a 1:1 loop COVERED into it: ~10 px cut top and bottom. The slot's side is now the card's inner
    width, and the card's height is the sum of the square slot, the pads and the name strip - one derived number,
    never a separate magic box.
    """
    deck = _deck(qtbot, 3, 900)
    tile = deck.tile("t0")
    slot, name = tile.face_picture_rect(), tile.face_name_rect()

    assert slot.width() == slot.height() == scaled_px(FACE_SLOT), "a square loop must land in a square slot"
    assert slot.width() == scaled_px(TILE_WIDTH) - 2 * scaled_px(FACE_PAD_X), "the side is the face's inner width"
    assert name.top() > slot.bottom(), "the name strip stays whole BELOW the picture"
    assert name.bottom() < tile.height(), "the name strip is inside the card"
    assert TILE_HEIGHT == (FACE_PAD_TOP + FACE_SLOT + FACE_GAP + FACE_NAME_BLOCK + FACE_PAD_BOTTOM), (
        "the card height is derived from the square slot, not a separate number")
    assert deck.target_rects()["t0"].size() == QSize(scaled_px(TILE_WIDTH), scaled_px(TILE_HEIGHT))
    assert tile.height() == scaled_px(TILE_HEIGHT)


def test_five_190_wide_cards_still_stand_in_one_row(qtbot):
    """The square slot grows the card DOWN; it does not narrow it, so five still fit one row."""
    # Five 190 px cards plus four 16 px gaps need 1014 px (a literal 1000 px row is 14 px short of five).
    width = 5 * scaled_px(TILE_WIDTH) + 4 * scaled_px(GAP)
    deck = _deck(qtbot, 5, width)
    rects = deck.target_rects()

    assert len({rect.top() for rect in rects.values()}) == 1, "five cards share one visual row"
    assert all(rect.width() == scaled_px(TILE_WIDTH) for rect in rects.values()), "the width did not shrink"
    assert rects["t4"].right() <= width, "the fifth card is not clipped at the deck's edge"


# -- a preview's rounded corners follow the WIDGET, not a stale slot (owner, 2026-12-05) -----------------


def _assert_corners_follow_after_own_resize(qtbot, deck, tile, picture) -> None:
    """Shrink the host preview on its own, as an aspect-fit surface / even-dimension decoder does, and probe.

    Red before the fix: `_place_pictures` masks the child after placing it, but nothing rebuilt the mask when the
    CHILD itself resized, so the old, larger `QRegion` stayed: the widget's right/bottom corners fell inside the
    stale region's straight edges and painted the preview's square corner over the card (owner circled the bottom
    two). The mask must equal the widget's own rect at every size.
    """
    reduced = QSize(picture.width() - 20, picture.height() - 20)
    picture.resize(reduced)
    picture.update()
    tile.update()
    qtbot.wait(20)

    local = QRect(0, 0, reduced.width(), reduced.height())
    assert picture.mask().boundingRect() == local, "the mask must be rebuilt for the widget's OWN rect"
    for corner in (local.topLeft(), local.topRight(), local.bottomLeft(), local.bottomRight()):
        assert not picture.mask().contains(corner), f"the {corner} corner must stay rounded"

    geometry = picture.geometry()
    image = tile.grab().toImage()
    for corner in (geometry.topLeft(), geometry.topRight(), geometry.bottomLeft(), geometry.bottomRight()):
        assert not _close_enough(image.pixelColor(corner), _SolidPreview.COLOUR), (
            f"the preview paints its square corner at {corner} over the card")


def test_a_face_preview_that_resizes_itself_keeps_all_four_rounded_corners(qtbot):
    deck = _deck(qtbot, 2, 900)
    tile = deck.tile("t0")
    picture = _SolidPreview()
    tile.set_face_picture(picture)
    qtbot.wait(10)

    _assert_corners_follow_after_own_resize(qtbot, deck, tile, picture)


def test_a_header_preview_that_resizes_itself_keeps_all_four_rounded_corners(qtbot):
    deck = _deck(qtbot, 2, 900)
    tile = deck.tile("t0")
    picture = _SolidPreview()
    tile.set_header_picture(picture)
    deck.open("t0")
    qtbot.wait(20)

    _assert_corners_follow_after_own_resize(qtbot, deck, tile, picture)


# -- the hosted picture is cut to its slot from the first paint ----------------------------------------


def test_a_hosted_face_picture_is_masked_to_its_rounded_slot(qtbot):
    deck = _deck(qtbot, 1, 900)
    tile = deck.tile("t0")
    picture = _SolidPreview()
    tile.set_face_picture(picture)
    qtbot.wait(10)

    slot = tile.face_picture_rect()
    local = QRect(0, 0, slot.width(), slot.height())
    mask = picture.mask()
    assert picture.geometry() == slot
    assert not mask.isEmpty(), "an unmasked child paints its square corners over the slot's plate"
    assert mask.boundingRect() == local, "the mask covers exactly the slot"
    assert mask.contains(local.center())
    covered = sum(rect.width() * rect.height() for rect in mask)
    assert covered < local.width() * local.height(), "the corners are genuinely cut, not a full-rect mask"
    for corner in (local.topLeft(), local.topRight(), local.bottomLeft(), local.bottomRight()):
        assert not mask.contains(corner), f"the {corner} corner must be outside a rounded slot"


def test_a_hosted_header_picture_is_masked_to_its_own_slot(qtbot):
    deck = _deck(qtbot, 1, 900)
    tile = deck.tile("t0")
    picture = _SolidPreview()
    tile.set_header_picture(picture)
    deck.open("t0")
    qtbot.wait(10)

    slot = tile.header_picture_rect()
    mask = picture.mask()
    assert picture.geometry() == slot
    assert mask.boundingRect() == QRect(0, 0, slot.width(), slot.height())
    assert not mask.contains(QPoint(0, 0)), "the header slot is rounded too (12 px, the mockup's smaller preview)"


def test_the_preview_paints_inside_its_slot_but_not_its_square_corner(qtbot):
    """The first-frame defect itself, on a real paint: solid child at the slot's top-left corner before playing."""
    deck = _deck(qtbot, 1, 900)
    tile = deck.tile("t0")
    picture = _SolidPreview()
    tile.set_face_picture(picture)
    qtbot.wait(10)

    slot = tile.face_picture_rect()
    image = tile.grab().toImage()
    assert _close_enough(image.pixelColor(slot.center()), _SolidPreview.COLOUR), (
        "the host's preview must still be visible inside its slot")
    assert not _close_enough(image.pixelColor(slot.topLeft()), _SolidPreview.COLOUR), (
        "the child paints over the slot's rounded corner again")


def test_the_picture_mask_follows_a_ui_scale_change(qtbot, ui_factor):
    """The mask is rebuilt with the slot: a factor change leaves no stale square (or stale size) behind."""
    deck = _deck(qtbot, 1, 900)
    tile = deck.tile("t0")
    picture = _SolidPreview()
    tile.set_face_picture(picture)
    qtbot.wait(10)
    before = QSize(picture.mask().boundingRect().size())

    ui_factor.set_factor(1.5)
    qtbot.wait(50)

    slot = tile.face_picture_rect()
    assert picture.geometry() == slot
    assert picture.mask().boundingRect() == QRect(0, 0, slot.width(), slot.height())
    assert picture.mask().boundingRect().size() != before, "the mask must follow the slot, not keep its old size"


# -- the picture rides the morph (owner, 2026-12-05) -----------------------------------------------------


def test_a_hosted_picture_rides_the_open_morph_and_lands_on_the_settled_slot(qtbot):
    """Owner, 2026-12-05, screenshot of an open card: *"справа кропнуто, а слева нет... когда эти же карточки слева
    расположены в столбец, такой проблемы нет"*.

    The hosted picture was placed against the box the card was HEADING FOR (the open stage), so while the card grew
    every frame it was narrower than its own preview: the card cut the picture's right/bottom edge while the 6 px pad
    on the left stayed visible. The rail had no such defect because a closed deck animates nothing. The slot now
    follows the frame the card has, and the settle re-slots (and re-masks) it one more time, so the child never
    overhangs a growing card and the settled child rect is the slot exactly - pad included - for both pictures.
    """
    _theme()
    deck = TileDeck()                       # animated: the open path the app uses
    qtbot.addWidget(deck)
    for index in range(3):
        deck.add_tile(f"t{index}", title=f"Tile {index}", detail=f"{index + 1}x")
    tile = deck.tile("t1")
    face, header = _SolidPreview(), _SolidPreview()
    tile.set_face_picture(face)
    tile.set_header_picture(header)
    deck.resize(760, deck.sizeHint().height())
    deck.show()
    qtbot.waitExposed(deck)
    qtbot.wait(10)

    start_width = tile.width()
    QTest.mouseClick(tile, Qt.MouseButton.LeftButton, pos=tile.rect().center())
    assert deck.current() == "t1", "a click on the face is how the app opens a card"
    target = deck.target_rects()["t1"]

    # Mid-morph, no resize of the deck: the card is between its grid box and the stage box, and it must never cut
    # the picture it hosts. Red-before: the child was already the stage-sized slot here.
    qtbot.waitUntil(lambda: start_width < tile.width() < target.width() - 8, timeout=1500)
    assert face.geometry() == tile.face_picture_rect(), "the child is placed at the slot, never at a final box"
    assert tile.rect().contains(face.geometry()), (
        "a growing card cut the picture's right/bottom edge (owner: 'справа кропнуто, а слева нет')")

    # The settle: one more placement pass, then the child rect IS the slot of the box the card actually has.
    qtbot.waitUntil(lambda: not deck.isAnimating(), timeout=2000)
    qtbot.wait(20)
    assert tile.geometry() == target, "the card settled on its target box"
    pad_x, pad_top = scaled_px(FACE_PAD_X), scaled_px(FACE_PAD_TOP)
    slot = tile.face_picture_rect()
    assert slot.left() == pad_x and slot.top() == pad_top, "the mockup's pad, both sides"
    assert slot.width() == slot.height(), "the face slot is square, so a 1:1 preview fits whole"
    assert slot.width() <= tile.width() - 2 * pad_x, "the slot never overhangs the card's pads"
    assert face.geometry() == slot, "the face picture sits exactly in the settled slot"
    assert header.geometry() == tile.header_picture_rect(), "the header picture does too"
    assert not face.mask().isEmpty() and not header.mask().isEmpty(), "the mask is rebuilt in the same pass"
    assert face.mask().boundingRect() == QRect(0, 0, slot.width(), slot.height())

    # Closing is the same contract in reverse: the child never lingers on the stage-sized slot.
    deck.close()
    qtbot.waitUntil(lambda: tile.width() < target.width() - 8, timeout=1500)
    assert tile.rect().contains(face.geometry()), "the shrinking card must not leave the picture overshooting it"
    qtbot.waitUntil(lambda: not deck.isAnimating(), timeout=2000)
    qtbot.wait(20)
    assert face.geometry() == tile.face_picture_rect()

