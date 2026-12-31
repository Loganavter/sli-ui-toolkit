"""Pure geometry tests for SpatialNavMap (no widgets, window-local coords)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, QRect

from sli_ui_toolkit.ui.managers.spatial_map import (
    ControlEntry,
    SpatialCell,
    SpatialNavMap,
)


def _entry(key: str, rect, **kwargs) -> ControlEntry:
    kwargs.setdefault("label", key)
    return ControlEntry(rect=rect, control=key, key=key, **kwargs)


def _cards_map(**kwargs) -> SpatialNavMap:
    return SpatialNavMap.from_hits(
        [
            ControlEntry(
                rect=(156, 327, 928, 76),
                control="Image Compare",
                key="image_compare",
                label="Image Compare",
                region_id="cards",
                row_idx=0,
            ),
            ControlEntry(
                rect=(156, 413, 928, 76),
                control="Multi Compare",
                key="multi_compare",
                label="Multi Compare",
                region_id="cards",
                row_idx=1,
            ),
        ],
        (0, 0, 1084, 686),
        **kwargs,
    )


def test_blank_above_cards_down_lands_first_card_not_second():
    nav = _cards_map()
    point = (620, 205)
    assert nav.hit_at(point) is None
    cell = nav.cell_of(point)
    assert cell.is_free
    assert cell.region_id is None
    target = nav.neighbor_from_point(point, "down")
    assert target is not None
    assert target.key == "image_compare"
    assert target.label == "Image Compare"


def test_gap_between_cards_is_free_and_down_lands_second_card():
    nav = _cards_map()
    point = (900, 405)
    assert nav.hit_at(point) is None
    cell = nav.cell_of(point)
    assert cell.is_free
    assert cell.rect == (156.0, 403.0, 928.0, 10.0)
    target = nav.neighbor_from_point(point, "down")
    assert target is not None
    assert target.key == "multi_compare"


def test_session_picker_maximized_blank_down_lands_first_card():
    nav = SpatialNavMap.from_hits(
        [
            {"rect": (76, 247, 1808, 76), "key": "image_compare"},
            {"rect": (76, 333, 1808, 76), "key": "multi_compare"},
        ],
        (0, 0, 1920, 1288),
    )
    target = nav.neighbor_from_point((620, 205), "DOWN")
    assert target is not None
    assert target.key == "image_compare"


def test_click_upper_and_lower_half_of_first_card_and_point_semantics():
    nav = SpatialNavMap.from_hits(
        [
            _entry("card1", (156, 327, 928, 76), row_idx=0),
            _entry("card2", (156, 413, 928, 76), row_idx=1),
            _entry("card3", (156, 499, 928, 76), row_idx=2),
        ],
        (0, 0, 1024, 686),
    )
    for point in ((600, 350), (600, 395)):
        hit = nav.hit_at(point)
        assert hit is not None
        assert hit.key == "card1"
        cell = nav.cell_of(point)
        assert not cell.is_free
        assert cell.key == "card1"
        assert nav.neighbor_from_control(hit, "down").key == "card2"
        assert nav.neighbor_from_point(point, "down").key == "card2"
        assert nav.neighbor_from_point(point, "down").key == (
            nav.neighbor_from_control("card1", "down").key
        )


def test_point_source_uses_strict_point_band_while_control_source_uses_rect_band():
    nav = SpatialNavMap.from_hits(
        [
            _entry("wide", (100, 100, 300, 40)),
            _entry("right_top", (450, 100, 40, 10)),
            _entry("right_bottom", (450, 130, 40, 10)),
        ],
        (0, 0, 600, 300),
    )
    point = (390, 135)
    hit = nav.hit_at(point)
    assert hit is not None and hit.key == "wide"
    assert nav.neighbor_from_control(hit, "right").key == "right_top"
    assert nav.neighbor_from_point(point, "right").key == "right_bottom"
    assert nav.neighbor_from_point((150, 105), "right").key == "right_top"


def test_left_right_multiple_columns_and_wide_control_neighbors():
    columns = SpatialNavMap.from_hits(
        [
            _entry("left", (20, 100, 100, 40)),
            _entry("middle", (200, 100, 100, 40)),
            _entry("right", (380, 100, 100, 40)),
        ],
        (0, 0, 600, 300),
    )
    assert columns.neighbor_from_control("left", "right").key == "middle"
    assert columns.neighbor_from_control("middle", "left").key == "left"
    assert columns.neighbor_from_control("middle", "right").key == "right"
    assert columns.neighbor_from_control("right", "right") is None
    assert columns.neighbor_from_control("left", "left") is None

    wide = SpatialNavMap.from_hits(
        [
            _entry("wide_left_anchor", (0, 200, 10, 40)),
            _entry("wide", (20, 200, 300, 40)),
            _entry("wide_right_target", (350, 200, 20, 40)),
        ],
        (0, 0, 600, 300),
    )
    assert wide.neighbor_from_control("wide", "left").key == "wide_left_anchor"
    assert wide.neighbor_from_control("wide", "right").key == "wide_right_target"
    assert wide.neighbor_from_point((30, 220), "right").key == "wide_right_target"
    assert wide.neighbor_from_point((310, 220), "left").key == "wide_left_anchor"


def test_control_strict_band_rejects_off_axis_smaller_gap():
    nav = SpatialNavMap.from_hits(
        [
            _entry("source", (100, 100, 100, 40)),
            _entry("aligned_far_gap", (100, 160, 100, 30)),
            _entry("off_axis_small_gap", (400, 145, 50, 30)),
        ],
        (0, 0, 600, 300),
    )
    assert nav.neighbor_from_control("source", "down").key == "aligned_far_gap"

    in_band = SpatialNavMap.from_hits(
        [
            _entry("source", (100, 100, 100, 40)),
            _entry("aligned_far_gap", (100, 160, 100, 30)),
            _entry("in_band_small_gap", (100, 145, 100, 30)),
        ],
        (0, 0, 600, 300),
    )
    assert in_band.neighbor_from_control("source", "down").key == (
        "in_band_small_gap"
    )


def test_point_source_keeps_perpendicular_overlap_preference_over_smaller_gap():
    point_nav = SpatialNavMap.from_hits(
        [
            _entry("aligned_far_gap", (100, 180, 100, 20)),
            _entry("off_axis_small_gap", (0, 110, 50, 20)),
        ],
        (0, 0, 600, 300),
    )
    assert point_nav.neighbor_from_point((150, 100), "down").key == (
        "aligned_far_gap"
    )


def test_diagonal_candidates_rank_gap_then_perpendicular_center_distance():
    nav = SpatialNavMap.from_hits(
        [
            _entry("source", (100, 100, 200, 40)),
            _entry("diag_far_center", (300, 150, 20, 20)),
            _entry("diag_near_center", (210, 150, 20, 20)),
            _entry("closer_gap", (100, 145, 100, 20)),
        ],
        (0, 0, 500, 300),
    )
    down = nav.neighbor_from_control("source", "down")
    assert down is not None
    assert down.key == "closer_gap"

    no_gap_tie = SpatialNavMap.from_hits(
        [
            _entry("source", (100, 100, 300, 40)),
            _entry("diag_far_center", (330, 150, 20, 20)),
            _entry("diag_near_center", (210, 150, 20, 20)),
        ],
        (0, 0, 500, 300),
    )
    assert no_gap_tie.neighbor_from_control("source", "down").key == (
        "diag_near_center"
    )


def test_no_candidate_returns_none_without_nearest_center_fallback():
    nav = _cards_map()
    assert nav.neighbor_from_control("image_compare", "down").key == (
        "multi_compare"
    )
    assert nav.neighbor_from_control("multi_compare", "down") is None
    assert nav.neighbor_from_control("image_compare", "up") is None
    assert nav.neighbor_from_control("image_compare", "right") is None
    assert nav.neighbor_from_control("image_compare", "left") is None
    assert nav.neighbor_from_point((900, 405), "down").key == "multi_compare"
    assert nav.neighbor_from_point((620, 205), "up") is None
    assert nav.neighbor_from_point((620, 660), "down") is None
    assert nav.neighbor_from_point((620, 660), "up").key == "multi_compare"


def test_direction_uses_rect_edges_not_centers():
    nav = SpatialNavMap.from_hits(
        [
            _entry("tall_starts_near", (100, 120, 100, 200)),
            _entry("short_starts_farther_closer_center", (100, 130, 100, 10)),
        ],
        (0, 0, 400, 400),
    )
    target = nav.neighbor_from_point((150, 100), "down")
    assert target is not None
    assert target.key == "tall_starts_near"

    opposite = SpatialNavMap.from_hits(
        [
            _entry("above_center_near", (100, 40, 100, 30)),
            _entry("below_edge_candidate", (100, 140, 100, 30)),
        ],
        (0, 0, 400, 300),
    )
    assert opposite.neighbor_from_point((150, 100), "down").key == (
        "below_edge_candidate"
    )
    assert opposite.neighbor_from_point((150, 100), "up").key == (
        "above_center_near"
    )


def test_overlapping_rects_later_entry_is_topmost_deterministically():
    first = (50, 50, 200, 100)
    second = (150, 100, 150, 100)
    nav_ab = SpatialNavMap.from_hits(
        [
            _entry("a", first, region_id="ra", row_idx=1),
            _entry("b", second, region_id="rb", row_idx=2),
        ],
        (0, 0, 400, 300),
    )
    assert nav_ab.hit_at((100, 80)).key == "a"
    assert nav_ab.hit_at((200, 140)).key == "b"
    assert nav_ab.hit_at((280, 180)).key == "b"
    assert nav_ab.cell_of((200, 140)).entry.key == "b"
    assert nav_ab.cell_of((200, 140)).region_id == "rb"

    nav_ba = SpatialNavMap.from_hits(
        [
            _entry("b", second, region_id="rb", row_idx=2),
            _entry("a", first, region_id="ra", row_idx=1),
        ],
        (0, 0, 400, 300),
    )
    hit = nav_ba.hit_at((200, 140))
    assert hit is not None and hit.key == "a"
    assert hit.region_id == "ra"
    assert nav_ba.cell_of((200, 140)).entry.key == "a"


def test_zero_empty_out_of_window_and_clipped_entries():
    nav = SpatialNavMap.from_hits(
        [
            ControlEntry(rect=(10, 10, 0, 20), key="zero_w"),
            ControlEntry(rect=(10, 10, 20, 0), key="zero_h"),
            ControlEntry(rect=(-20, 10, 10, 20), key="outside_left"),
            ControlEntry(rect=(900, 10, 200, 50), key="clipped_right"),
            ControlEntry(rect=(-10, 60, 50, 40), key="clipped_left"),
            ControlEntry(rect=(0, 0, -5, 10), key="negative"),
        ],
        (0, 0, 1000, 300),
    )
    keys = [entry.key for entry in nav.entries]
    assert keys == ["clipped_right", "clipped_left"]
    assert nav.hit_at((950, 20)).key == "clipped_right"
    assert nav.hit_at((1010, 20)) is None
    assert nav.hit_at((0, 80)).key == "clipped_left"
    assert nav.hit_at((-1, 80)) is None
    clipped = nav.hit_at((999.9, 20))
    assert clipped is not None and clipped.rect == (900.0, 10.0, 100.0, 50.0)


def test_window_boundaries_half_open_and_outside_cell():
    nav = SpatialNavMap.from_hits(
        [_entry("box", (10, 10, 20, 20))],
        (0, 0, 100, 80),
    )
    assert nav.hit_at((10, 10)).key == "box"
    assert nav.hit_at((29.9, 29.9)).key == "box"
    assert nav.hit_at((30, 20)) is None
    assert nav.hit_at((20, 30)) is None
    assert nav.hit_at((0, 0)) is None
    assert nav.hit_at((99.9, 79.9)) is None
    assert nav.hit_at((100, 10)) is None
    assert nav.hit_at((-1, 10)) is None
    assert nav.cell_of((0, 0)).rect == (0.0, 0.0, 10.0, 10.0)
    assert nav.cell_of((0, 0)).is_free
    outside = nav.cell_of((100, 10))
    assert outside.is_free
    assert outside.rect == (100.0, 10.0, 0.0, 0.0)
    outside_neg = nav.cell_of((-1, 10))
    assert outside_neg.is_free
    assert outside_neg.rect == (-1.0, 10.0, 0.0, 0.0)
    assert nav.neighbor_from_point((100, 10), "left").key == "box"


def test_scroll_clipping_uses_passed_visible_rect_edges():
    nav = SpatialNavMap.from_hits(
        [
            _entry("clipped_card", (50, 100, 300, 80)),
            _entry("next_card", (50, 220, 300, 40)),
        ],
        (0, 0, 400, 300),
    )
    assert nav.hit_at((100, 170)).key == "clipped_card"
    assert nav.hit_at((100, 200)) is None
    assert nav.cell_of((100, 200)).is_free
    assert nav.neighbor_from_control("clipped_card", "down").key == "next_card"
    assert nav.neighbor_from_point((100, 200), "down").key == "next_card"

    viewport_clipped = SpatialNavMap.from_hits(
        [_entry("tall_card", (50, 220, 300, 200))],
        (0, 0, 400, 300),
    )
    assert viewport_clipped.entries[0].rect == (50.0, 220.0, 300.0, 80.0)
    assert viewport_clipped.hit_at((100, 299)).key == "tall_card"
    assert viewport_clipped.hit_at((100, 305)) is None


def test_coordinate_compressed_cells_split_on_all_rect_edges():
    nav = SpatialNavMap.from_hits(
        [
            _entry("a", (50, 20, 100, 40)),
            _entry("b", (50, 100, 100, 40)),
            _entry("d", (200, 10, 20, 20)),
        ],
        (0, 0, 300, 200),
    )
    assert nav.cell_of((10, 5)).rect == (0.0, 0.0, 50.0, 10.0)
    assert nav.cell_of((160, 25)).rect == (150.0, 20.0, 50.0, 10.0)
    assert nav.cell_of((160, 50)).rect == (150.0, 30.0, 50.0, 30.0)
    assert nav.cell_of((60, 30)).rect == (50.0, 30.0, 100.0, 30.0)
    assert nav.cell_of((60, 30)).key == "a"
    gap_cell = nav.cell_of((60, 80))
    assert gap_cell.is_free
    assert gap_cell.rect == (50.0, 60.0, 100.0, 40.0)
    assert nav.cell_of((60, 110)).key == "b"
    bottom_cell = nav.cell_of((250, 180))
    assert bottom_cell.is_free
    assert bottom_cell.rect == (220.0, 140.0, 80.0, 60.0)
    assert nav.cell_of((210, 20)).key == "d"
    assert nav.cell_of((210, 20)).rect == (200.0, 20.0, 20.0, 10.0)


def test_deterministic_tie_break_rect_then_key_and_repeated_calls():
    nav_a = SpatialNavMap.from_hits(
        [
            _entry("right", (90, 120, 40, 20)),
            _entry("left", (70, 120, 40, 20)),
        ],
        (0, 0, 300, 300),
    )
    nav_b = SpatialNavMap.from_hits(
        [
            _entry("left", (70, 120, 40, 20)),
            _entry("right", (90, 120, 40, 20)),
        ],
        (0, 0, 300, 300),
    )
    for nav in (nav_a, nav_b):
        for _ in range(5):
            assert nav.neighbor_from_point((100, 100), "down").key == "left"

    same_rect = (50, 120, 100, 20)
    keyed_a = SpatialNavMap.from_hits(
        [
            _entry("zeta", same_rect, label="Z"),
            _entry("alpha", same_rect, label="A"),
        ],
        (0, 0, 300, 300),
    )
    keyed_b = SpatialNavMap.from_hits(
        [
            _entry("alpha", same_rect, label="A"),
            _entry("zeta", same_rect, label="Z"),
        ],
        (0, 0, 300, 300),
    )
    for nav in (keyed_a, keyed_b):
        for _ in range(3):
            assert nav.neighbor_from_point((100, 100), "down").key == "alpha"
    assert keyed_a.hit_at((60, 125)).key == "alpha"
    assert keyed_b.hit_at((60, 125)).key == "zeta"


def test_touching_edges_are_allowed_and_tolerance_only_admits_near_touch():
    touching = SpatialNavMap.from_hits(
        [
            _entry("upper", (10, 10, 100, 40)),
            _entry("lower", (10, 50, 100, 40)),
        ],
        (0, 0, 300, 200),
    )
    assert touching.neighbor_from_control("upper", "down").key == "lower"
    assert touching.neighbor_from_control("lower", "up").key == "upper"

    free_touch = SpatialNavMap.from_hits(
        [_entry("target", (50, 80, 100, 20))],
        (0, 0, 300, 200),
    )
    assert free_touch.neighbor_from_point((60, 80), "down").key == "target"

    overlapping = SpatialNavMap.from_hits(
        [
            _entry("upper", (10, 10, 100, 40)),
            _entry("lower", (10, 49, 100, 40)),
        ],
        (0, 0, 300, 200),
    )
    assert overlapping.neighbor_from_control("upper", "down") is None
    assert overlapping.neighbor_from_point((60, 50), "down") is None
    tolerant = SpatialNavMap.from_hits(
        [
            _entry("upper", (10, 10, 100, 40)),
            _entry("lower", (10, 49, 100, 40)),
        ],
        (0, 0, 300, 200),
        tolerance=1.0,
    )
    target = tolerant.neighbor_from_control("upper", "down")
    assert target is not None and target.key == "lower"
    assert tolerant.neighbor_from_control("upper", "up") is None
    assert tolerant.neighbor_from_point((60, 50), "down").key == "lower"


def test_entry_identity_resolution_by_widget_key_and_hit():
    widget_a = object()
    widget_b = object()
    nav = SpatialNavMap.from_hits(
        [
            ControlEntry(rect=(10, 10, 80, 30), control=widget_a, key="a", row_idx=0),
            ControlEntry(rect=(10, 70, 80, 30), control=widget_b, key="b", row_idx=1),
        ],
        (0, 0, 200, 200),
    )
    hit_a = nav.hit_at((20, 20))
    assert hit_a is not None and hit_a.control is widget_a
    assert nav.neighbor_from_control(widget_a, "down").key == "b"
    assert nav.neighbor_from_control("a", "down").key == "b"
    hit_down = nav.neighbor_from_control(hit_a, "down")
    assert hit_down is not None and hit_down.control is widget_b
    assert nav.neighbor_from_control(widget_b, "down") is None
    assert nav.neighbor_from_control(object(), "down") is None


def test_from_hits_duck_object_mapping_entry_and_metadata():
    widget = object()
    duck = SimpleNamespace(
        control=widget,
        rect=QRect(10, 10, 100, 40),
        region_id="cards",
        row_idx=0,
        key="duck_key",
        label="Duck Card",
        metadata={"role": "duck"},
    )
    mapping = {
        "x": 10,
        "y": 80,
        "w": 100,
        "h": 40,
        "control": "mapped",
        "key": "mapped_key",
        "region_id": "cards",
        "row_idx": 1,
        "metadata": {"role": "mapping"},
    }
    plain = ControlEntry(
        rect=(10, 150, 100, 40),
        control="plain",
        key="plain_key",
        region_id="footer",
        row_idx=2,
        label="Plain",
        metadata={"role": "entry"},
    )
    nav = SpatialNavMap.from_hits([duck, mapping, plain], QRect(0, 0, 300, 300))

    hit = nav.hit_at(QPoint(20, 20))
    assert hit is not None
    assert hit.control is widget
    assert hit.key == "duck_key"
    assert hit.label == "Duck Card"
    assert hit.region_id == "cards"
    assert hit.row_idx == 0
    assert hit.metadata == {"role": "duck"}
    cell = nav.cell_of((20, 20))
    assert cell.entry is hit
    assert cell.region_id == "cards"
    assert cell.bounds == cell.rect
    assert cell.hit is hit
    assert cell.control is widget
    assert cell.row_idx == 0
    assert cell.metadata == {"role": "duck"}

    mapped = nav.hit_at((20, 90))
    assert mapped is not None and mapped.key == "mapped_key"
    assert mapped.control == "mapped"
    assert mapped.metadata == {"role": "mapping"}
    assert nav.neighbor_from_control("duck_key", "down").key == "mapped_key"
    assert nav.neighbor_from_control(widget, "down").key == "mapped_key"
    assert nav.neighbor_from_control("mapped_key", "down").key == "plain_key"
    assert nav.neighbor_from_control("plain_key", "down") is None


def test_case_insensitive_direction_and_invalid_inputs():
    nav = _cards_map()
    for direction in ("down", "DOWN", " Down "):
        assert nav.neighbor_from_point((620, 205), direction).key == (
            "image_compare"
        )
        assert nav.neighbor_from_control("image_compare", direction).key == (
            "multi_compare"
        )
    with pytest.raises(ValueError):
        nav.neighbor_from_point((620, 205), "sideways")
    with pytest.raises(ValueError):
        nav.neighbor_from_control("image_compare", "northwest")
    with pytest.raises(TypeError):
        SpatialNavMap((0, 0, 100, 100), tolerance="bad")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        SpatialNavMap((0, 0, 100, 100), tolerance=-1.0)
    with pytest.raises(ValueError):
        SpatialNavMap((-1, 0, -10, 100))
    with pytest.raises(ValueError):
        nav.hit_at((1,))
    with pytest.raises(ValueError):
        nav.hit_at((float("nan"), 1))


def test_empty_map_and_zero_window_cells():
    empty = SpatialNavMap((0, 0, 100, 100))
    assert empty.entries == ()
    assert empty.hit_at((10, 10)) is None
    assert empty.neighbor_from_point((10, 10), "down") is None
    cell = empty.cell_of((10, 10))
    assert isinstance(cell, SpatialCell)
    assert cell.is_free
    assert cell.rect == (0.0, 0.0, 100.0, 100.0)

    zero_window = SpatialNavMap((0, 0, 0, 0), [_entry("ignored", (0, 0, 10, 10))])
    assert zero_window.entries == ()
    assert zero_window.hit_at((0, 0)) is None
    assert zero_window.cell_of((0, 0)).rect == (0.0, 0.0, 0.0, 0.0)


def test_dpr_window_local_logical_ints_floats_and_qt_primitives_match():
    plain = SpatialNavMap.from_hits(
        [
            {"rect": (10, 20, 100, 40), "key": "top"},
            {"rect": (10, 80, 100, 40), "key": "bottom"},
        ],
        (0, 0, 300, 200),
    )
    qt = SpatialNavMap.from_hits(
        [
            {"rect": QRect(10, 20, 100, 40), "key": "top"},
            {"rect": QRect(10, 80, 100, 40), "key": "bottom"},
        ],
        QRect(0, 0, 300, 200),
    )
    assert qt.window_rect == plain.window_rect
    assert plain.entries[0].rect == (10.0, 20.0, 100.0, 40.0)
    assert plain.hit_at((20, 30)) == plain.hit_at((20, 30))
    assert qt.hit_at(QPoint(20, 30)) == plain.hit_at((20, 30))
    assert qt.neighbor_from_control("top", "down").key == "bottom"
    assert qt.neighbor_from_point(QPoint(20, 60), "down").key == "bottom"
    assert qt.cell_of(QPoint(20, 60)).rect == plain.cell_of((20, 60)).rect

    fractional = SpatialNavMap.from_hits(
        [{"rect": (10.5, 20.5, 100.25, 40.25), "key": "frac"}],
        (0.0, 0.0, 300.0, 200.0),
    )
    assert fractional.entries[0].rect == (
        10.5,
        20.5,
        100.25,
        40.25,
    )
    assert fractional.hit_at((10.5, 20.5)).key == "frac"
    assert fractional.hit_at((10.49, 20.5)) is None
    assert fractional.hit_at((110.74, 60.74)).key == "frac"
    assert fractional.hit_at((110.75, 60.75)) is None
