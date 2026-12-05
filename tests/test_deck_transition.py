"""The deck's open/close transition is a SNAPSHOT transition, not a live-tree animation.

Owner report, 2026-12-05: *"в 1 шаг анимации происходит столько огромных скачков всего интерфейса"* - on the first frame
the names vanished, every card's corner radius flipped, the stage panel appeared at full size while the card was still
small, and the deck's own height stepped mid-flight. The reference is Telegram Desktop's `Ui::PopupMenu` /
`PanelAnimation`: the settled content is grabbed once, the live children are hidden, and every frame paints one image
at an interpolated rect from a single progress value.

These rows pin the measurable invariants of that model:

* zero hosted-picture `setGeometry`/`setMask` while the clock runs;
* the deck's fixed height changes exactly once, BEFORE progress leaves 0;
* no tile state flip and no settling relayout after progress > 0;
* the settled tree is identical to `set_animated(False)` + the same open (geometry AND pixels);
* reduced motion (`SH_Widget_Animation_Duration == 0`) settles in one pass;
* `opened`/`closed`, `nav_rows` and focus are unchanged, and a retarget continues the scalar.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.composite.deck import BODY_PAD, TileDeck


def _theme() -> None:
    tm = ThemeManager.get_instance()
    tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    tm.set_theme("light")


class _Probe(QWidget):
    """A host-owned preview that records every placement together with the deck's transition state."""

    def __init__(self, deck: TileDeck, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._deck = deck
        self.places: list[tuple[float, bool]] = []
        self.masks: list[tuple[float, bool]] = []
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

    def setGeometry(self, *args) -> None:  # noqa: N802 - Qt API
        self.places.append((self._deck.transitionProgress(), self._deck.isAnimating()))
        super().setGeometry(*args)

    def setMask(self, region) -> None:  # noqa: N802 - Qt API
        self.masks.append((self._deck.transitionProgress(), self._deck.isAnimating()))
        super().setMask(region)


def _build(qtbot, *, animated: bool, count: int = 4, width: int = 900, panel: bool = True,
           pictures: bool = True):
    _theme()
    deck = TileDeck()
    qtbot.addWidget(deck)
    for index in range(count):
        deck.add_tile(f"t{index}", title=f"Tile {index}", detail=f"{index + 1}x")
    if panel:
        box = QWidget()
        box.setMinimumHeight(220)
        deck.tile("t0").set_panel(box)
    probes: list[_Probe] = []
    if pictures:
        for tile in deck.tiles():
            face, header = _Probe(deck, tile), _Probe(deck, tile)
            tile.set_face_picture(face)
            tile.set_header_picture(header)
            probes.extend((face, header))
    deck.set_animated(animated)
    deck.resize(width, deck.sizeHint().height())
    deck.show()
    qtbot.waitExposed(deck)
    qtbot.wait(10)
    return deck, probes


def _instrument(deck: TileDeck):
    """Record the calls the snapshot model forbids while the clock is running."""
    states: list[tuple[str, float, bool]] = []
    relayouts: list[tuple[bool, float, bool]] = []
    heights: list[tuple[int, int, float, bool]] = []

    for tile in deck.tiles():
        original = tile._set_state

        def wrapped(state, _tile=tile, _original=original):
            states.append((_tile.tile_id(), deck.transitionProgress(), deck.isAnimating()))
            return _original(state)

        tile._set_state = wrapped  # type: ignore[method-assign]

    original_relayout = deck._relayout

    def relayout(*, animate: bool):
        relayouts.append((animate, deck.transitionProgress(), deck.isAnimating()))
        return original_relayout(animate=animate)

    deck._relayout = relayout  # type: ignore[method-assign]

    original_sync = deck._sync_height

    def sync():
        before = deck.height()
        original_sync()
        if deck.height() != before:
            heights.append((before, deck.height(), deck.transitionProgress(), deck.isAnimating()))

    deck._sync_height = sync  # type: ignore[method-assign]
    return states, relayouts, heights


def _settle(qtbot, deck: TileDeck) -> None:
    qtbot.waitUntil(deck.isAnimating, timeout=1500)
    qtbot.waitUntil(lambda: not deck.isAnimating(), timeout=2500)
    qtbot.wait(20)


# -- §5: the model's counters ---------------------------------------------------------------------------


def test_one_open_and_close_touch_no_hosted_picture_while_the_clock_runs(qtbot):
    deck, probes = _build(qtbot, animated=True)
    states, relayouts, heights = _instrument(deck)

    deck.open("t0")
    _settle(qtbot, deck)
    deck.close()
    _settle(qtbot, deck)

    busy_places = [(progress, running) for probe in probes
                   for progress, running in (*probe.places, *probe.masks) if running]
    assert busy_places == [], (
        "a hosted picture must never be re-placed or re-masked per animation frame; the transition paints a snapshot")
    assert states == [] or all(progress == 0.0 and not running for _id, progress, running in states), (
        "no tile may change its STATE after the first frame has been painted")
    assert all(not running for _animate, _progress, running in relayouts), (
        "a relayout must never re-enter while the transition's clock is running")
    assert all(progress == 0.0 for animate, progress, _running in relayouts if not animate), (
        "no settling `_relayout(animate=False)` after progress left 0")


def test_the_deck_height_changes_exactly_once_per_transition_before_progress_moves(qtbot):
    deck, _probes = _build(qtbot, animated=True)
    _states, _relayouts, heights = _instrument(deck)
    grid_height = deck.height()

    deck.open("t0")
    _settle(qtbot, deck)
    open_height = deck.height()
    deck.close()
    _settle(qtbot, deck)

    assert open_height != grid_height, "this fixture must exercise a real height change"
    assert heights == [
        (grid_height, open_height, 0.0, False),
        (open_height, grid_height, 0.0, False),
    ], f"one step per transition, both at the boundary (progress 0): {heights}"


def test_a_stage_of_the_grids_height_does_not_step_the_deck(qtbot):
    deck, _probes = _build(qtbot, animated=True, count=3)
    _states, _relayouts, heights = _instrument(deck)
    deck.set_stage_max_height(deck.height())
    tile = deck.tile("t0")
    panel = tile.panel()
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(0, 0, 0, 0)
    row = QWidget()
    row.setFixedHeight(deck.height() - tile.header_height() - 2 * scaled_px(BODY_PAD))
    layout.addWidget(row)

    deck.open("t0")
    _settle(qtbot, deck)

    assert heights == [], "both states are the same height, so the deck must not touch its fixed height"


# -- §5: the settled tree is the non-animated tree -------------------------------------------------------


def test_the_settled_transition_is_byte_identical_to_the_non_animated_open(qtbot):
    animated, _ = _build(qtbot, animated=True)
    animated.open("t1")
    _settle(qtbot, animated)

    settled, _ = _build(qtbot, animated=False)
    settled.open("t1")
    qtbot.wait(20)

    assert animated.size() == settled.size()
    for left, right in zip(animated.tiles(), settled.tiles()):
        assert left.geometry() == right.geometry(), f"{left.tile_id()}: the settled box differs"
        assert left.state() == right.state(), f"{left.tile_id()}: the settled state differs"
        if left.face_picture() is not None:
            assert left.face_picture().geometry() == right.face_picture().geometry()
            assert left.face_picture().mask().boundingRect() == right.face_picture().mask().boundingRect()
        if left.header_picture() is not None:
            assert left.header_picture().geometry() == right.header_picture().geometry()
        if left.panel() is not None and right.panel() is not None:
            assert left.panel().geometry() == right.panel().geometry()
            assert left.scroll_area().geometry() == right.scroll_area().geometry()
    assert animated.tile("t1")._close.geometry() == settled.tile("t1")._close.geometry()
    assert animated.grab().toImage() == settled.grab().toImage(), (
        "the transition must settle on exactly the tree a non-animated open produces, pixel for pixel")


# -- §5: reduced motion, input gate, signals, navigation ------------------------------------------------


def test_reduced_motion_settles_in_one_pass(qtbot, monkeypatch):
    class _Style:
        def styleHint(self, _hint, *args) -> int:  # noqa: N802 - Qt API
            return 0

    deck, probes = _build(qtbot, animated=True)
    monkeypatch.setattr(QApplication, "style", staticmethod(lambda: _Style()))

    deck.open("t0")

    assert not deck.isAnimating(), "a zero-duration desktop places the destination without a clock"
    assert deck.tile("t0").geometry() == deck.target_rects()["t0"]
    assert deck.isEnabled(), "nothing was gated, because there was no frame"
    header = deck.tile("t0").header_picture()
    assert header.isVisible(), "the live children are on screen when there is no snapshot"


def test_input_is_gated_for_the_duration_and_focus_comes_back(qtbot):
    deck, _probes = _build(qtbot, animated=True)
    seen: list[str] = []
    deck.opened.connect(seen.append)
    deck.closed.connect(lambda tile_id: seen.append(f"-{tile_id}"))
    tile = deck.tile("t1")
    tile.setFocus(Qt.FocusReason.MouseFocusReason)
    qtbot.wait(10)

    deck.open("t1")
    qtbot.waitUntil(deck.isAnimating, timeout=1500)
    assert not deck.isEnabled(), "no click or hover may land on a half-morphed tree"
    qtbot.waitUntil(lambda: not deck.isAnimating(), timeout=2500)
    qtbot.wait(20)

    assert deck.isEnabled(), "the gate is restored on settle"
    assert QApplication.focusWidget() is tile, "the opener keeps the focus it had before the gate closed"
    assert seen == ["t1"], "opened is emitted exactly once"
    rows = deck.nav_rows()
    assert rows and all(isinstance(row, list) for row in rows), "the card's rows are walkable on settle"

    deck.close()
    qtbot.waitUntil(lambda: not deck.isAnimating(), timeout=2500)
    assert seen == ["t1", "-t1"], "closed is emitted exactly once"


def test_a_retarget_mid_flight_continues_progress_and_lands_on_the_new_stage(qtbot):
    """`change(to)`, not a restart: the scalar keeps running and the destination is re-resolved in place."""
    deck, probes = _build(qtbot, animated=True, count=5)
    _states, _relayouts, _heights = _instrument(deck)

    deck.open("t0")
    qtbot.waitUntil(lambda: deck.transitionProgress() > 0.15, timeout=1500)
    progress = deck.transitionProgress()

    deck.open("t2")

    assert deck.transitionProgress() >= progress, "a retarget never resets the clock to 0"
    qtbot.waitUntil(lambda: not deck.isAnimating(), timeout=2500)
    qtbot.wait(20)
    assert deck.current() == "t2"
    assert deck.tile("t2").geometry() == deck.target_rects()["t2"]
    assert deck.tile("t0").state() == "mini"
    assert all(not running for probe in probes for _progress, running in (*probe.places, *probe.masks)), (
        "a retarget must not go back to per-frame child placement either")


def test_the_composite_is_the_screen_for_the_duration(qtbot):
    deck, probes = _build(qtbot, animated=True)
    deck.open("t1")
    qtbot.waitUntil(deck.isAnimating, timeout=1500)
    qtbot.wait(30)

    assert deck._from_image is not None and deck._to_image is not None, "both frames were grabbed once"
    assert deck._live_paint_suppressed(), "the tiles are behind the snapshot"
    face = deck.tile("t1").face_picture()
    assert not face.isVisible(), "the live hosted children are off screen"
    busy = [(progress, running) for probe in probes for progress, running in (*probe.places, *probe.masks)
            if running]
    assert busy == []
    mid = deck.grab().toImage()
    qtbot.waitUntil(lambda: not deck.isAnimating(), timeout=2500)
    qtbot.wait(20)
    settled = deck.grab().toImage()
    assert mid != settled, "the snapshot frame is not the settled frame"
    assert not mid.isNull()


def test_turning_animation_off_mid_flight_settles_and_restores_the_gate(qtbot):
    """`set_animated(False)` is the host's one-pass escape hatch; it must also release the snapshot and the input gate."""
    deck, _probes = _build(qtbot, animated=True)
    tile = deck.tile("t1")
    tile.setFocus(Qt.FocusReason.MouseFocusReason)
    deck.open("t1")
    qtbot.waitUntil(deck.isAnimating, timeout=1500)
    assert not deck.isEnabled()

    deck.set_animated(False)

    assert not deck.isAnimating()
    assert deck.isEnabled(), "the input gate never outlives the transition"
    assert deck.tile("t1").geometry() == deck.target_rects()["t1"]
    assert QApplication.focusWidget() is tile, "the opener keeps its focus"
    assert deck.tile("t1").header_picture().isVisible(), "the live children are back on screen"
