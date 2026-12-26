"""Console row grid: a wrapped QTextLayout row has its own height.

Owner report: a new line's position was wrong, and the longer the previous
line, the worse it got. ``ConsoleView`` accounted rows as
``lineCount * QFontMetrics.lineSpacing()`` while the text engine paints each
``QTextLine`` at ``QTextLine.height()``. Those differ on common fonts (DejaVu
Sans 10 pt: 16 px vs 15), so every wrapped row of a long previous line added
another pixel of drift and the next source line / hit-test / selection
mapped onto the wrong row.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics, QGuiApplication, QMouseEvent, QTextLayout

from sli_ui_toolkit.ui.widgets.composite.console_view import ConsoleView


def _line_height(font: QFont) -> float:
    layout = QTextLayout("word word", font)
    layout.beginLayout()
    line = layout.createLine()
    line.setLineWidth(500.0)
    layout.endLayout()
    assert line.isValid()
    return float(line.height())


def _font_with_row_height_mismatch() -> tuple[QFont, float, float]:
    """An installed font where QTextLayout rows differ from metrics.lineSpacing.

    Prefer a font whose rows are taller than ``lineSpacing`` (the DejaVu Sans
    case this test was written against), but accept the opposite direction too:
    DirectWrite can resolve ``row_height < lineSpacing``, and the row-accounting
    bug is the mismatch itself, not its sign.
    """
    families = ["DejaVu Sans", "Liberation Sans", "Noto Sans", "Segoe UI", "Arial", ""]
    available = set(QFontDatabase.families())
    fallback: tuple[QFont, float, float] | None = None
    for family in families:
        if family and family not in available:
            continue
        for point_size in (10.0, 12.0, 11.0, 13.0, 9.0, 10.5):
            font = QFont(family) if family else QFont()
            font.setPointSizeF(point_size)
            row_height = _line_height(font)
            spacing = float(QFontMetrics(font).lineSpacing())
            if abs(row_height - spacing) > 0.01:
                if row_height > spacing:
                    return font, row_height, spacing
                if fallback is None:
                    fallback = font, row_height, spacing
    if fallback is not None:
        return fallback
    pytest.skip("no installed font whose QTextLayout row height differs from lineSpacing")


def _glyph_point(view: ConsoleView, layout: QTextLayout, visual_row: int, *, x_in_line: float = 2.0) -> QPointF:
    """A widget-space point inside rendered visual row *visual_row* of *layout*."""
    frag_top = view._rows[0][0] if view._rows and view._rows[0][4] is layout else None
    # Find the owning fragment for this layout.
    for top, _height, _start, _end, fragment_layout in view._rows:
        if fragment_layout is layout:
            frag_top = top
            break
    assert frag_top is not None
    line = layout.lineAt(visual_row)
    assert line.isValid()
    return QPointF(
        float(view._pad) + float(x_in_line),
        float(frag_top) + float(line.y()) + float(line.height()) / 2.0,
    )


def test_long_previous_line_places_next_line_and_hit_test_on_the_rendered_grid():
    font, row_height, line_spacing = _font_with_row_height_mismatch()
    assert abs(row_height - line_spacing) > 0.01
    view = ConsoleView()
    view.resize(340, 1200)
    view.set_font(font)
    previous = "word " * 400  # 2000 chars -> many wrapped rows
    view.append(previous)
    view.append("NEXT LINE")
    view._ensure_layout()
    view.show()
    QGuiApplication.processEvents()
    try:
        assert view.scroll_value() == 0, "make the geometry check independent of scrolling"
        previous_layout = view._rows[0][4]
        previous_rows = previous_layout.lineCount()
        assert previous_rows > 20, "the previous line must wrap into many rows"
        last = previous_layout.lineAt(previous_rows - 1)
        rendered_height = float(last.y()) + float(last.height())
        assert rendered_height == pytest.approx(previous_rows * row_height)

        previous_top = float(view._rows[0][0])
        next_top = float(view._rows[1][0])
        assert view._rows[0][1] == pytest.approx(rendered_height)
        assert next_top == pytest.approx(previous_top + rendered_height)

        # The model's visual row grid agrees with each rendered QTextLine.
        assert view._row_count == previous_rows + 1
        assert len(view._visual_tops) == view._row_count
        for row in range(previous_rows):
            line = previous_layout.lineAt(row)
            expected_top = previous_top + float(line.y())
            assert view._visual_tops[row] == pytest.approx(expected_top)
            assert view._fragment_at_row(row) == 0
        assert view._fragment_at_row(previous_rows) == 1

        # Click on a late wrapped row of the long previous line (the row where
        # accumulated drift used to push the hit out of the fragment and into
        # the following source line).
        target_row = previous_rows - 2
        point = _glyph_point(view, previous_layout, target_row)
        target_line = previous_layout.lineAt(target_row)
        expected_cursor = target_line.xToCursor(float(point.x()) - float(view._pad))
        expected_cursor = int(expected_cursor[0] if isinstance(expected_cursor, tuple) else expected_cursor)
        assert view._point_at(point.x(), point.y()) == (0, expected_cursor)

        # Click on the new line at its rendered row.
        next_layout = view._rows[1][4]
        next_line = next_layout.lineAt(0)
        next_point = QPointF(
            float(view._pad) + 2.0,
            next_top + float(next_line.y()) + float(next_line.height()) / 2.0,
        )
        assert view._point_at(next_point.x(), next_point.y()) == (1, 0)

        # A drag from that late wrapped row to the new line selects the model
        # slice between the rendered endpoints and paints from matching globals.
        anchor = view._point_at(point.x(), point.y())
        focus = view._point_at(next_point.x(), next_point.y())
        assert anchor is not None and focus is not None
        view._sel_anchor = anchor
        view._sel_cursor = focus
        expected = previous[int(anchor[1]) :] + "\n" + "NEXT LINE"[: int(focus[1])]
        assert view.selected_text() == expected
        start_global, end_global = view._selection_globals()
        assert start_global == view._line_offsets[anchor[0]] + anchor[1]
        assert end_global == view._line_offsets[focus[0]] + focus[1]
    finally:
        view.close()
        view.deleteLater()


def test_incremental_append_after_long_line_matches_fresh_layout():
    font, _row_height, _spacing = _font_with_row_height_mismatch()
    lines = ["word " * 400, "NEXT LINE", "third"]
    incremental = ConsoleView()
    incremental.resize(340, 800)
    incremental.set_font(font)
    incremental.append(lines[0])
    incremental._ensure_layout()
    incremental.append(lines[1])
    incremental.append(lines[2])
    incremental._ensure_layout()

    fresh = ConsoleView()
    fresh.resize(340, 800)
    fresh.set_font(font)
    fresh.append_lines(lines)
    fresh._ensure_layout()
    try:
        assert incremental._frag_tops == pytest.approx(fresh._frag_tops)
        assert incremental._visual_tops == pytest.approx(fresh._visual_tops)
        assert incremental._line_offsets == fresh._line_offsets
        assert incremental._row_count == fresh._row_count
        assert incremental._content_height() == fresh._content_height()
    finally:
        incremental.deleteLater()
        fresh.deleteLater()


def test_short_previous_line_keeps_the_default_row_grid():
    view = ConsoleView()
    view.resize(320, 240)
    view.append("short line")
    view.append("NEXT LINE")
    view._ensure_layout()
    try:
        first_layout = view._rows[0][4]
        row_height = float(first_layout.lineAt(0).height())
        assert view._rows[0][1] == pytest.approx(row_height)
        assert view._rows[1][0] == pytest.approx(view._rows[0][0] + row_height)
        assert view._row_count == 2
        y = view._rows[1][0] + row_height / 2.0
        assert view._point_at(float(view._pad) + 1.0, y) == (1, 0)
    finally:
        view.deleteLater()
