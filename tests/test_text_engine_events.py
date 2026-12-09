"""Code-canvas click → column must follow the *rendered* line geometry.

``_pos_from_point`` used to sum per-glyph ``horizontalAdvance`` values. On a
variable-width (proportional) font that sum ignores the kerning/shaping the
painter's single ``drawText`` call applies, so it drifts right along the line
and every boundary answers a column left of the one the glyphs actually stand
at (measured on an encoder line at ``ui_font(14)``: 890 px summed vs 866 px
painted — 17 of 18 boundaries off).

These tests pin the contract against an independent ``QTextLayout`` of the very
same string/font: a click 2 px left of a painted boundary, and a click exactly
on it, must return the column that laid-out line assigns to that point. The
pre-fix implementation fails all six parametrisations: the first boundary it
gets wrong is col=1 (its left-biased sum disagrees with the painted line's
nearest boundary); the sum-drift itself first shows at col=5 at 18 px
(measured, recorded in ``DONE.md``).
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QTextLayout, QTextLine, QTextOption
from PySide6.QtTest import QTest

from sli_ui_toolkit.ui.managers.ui_font import ui_font
from sli_ui_toolkit.ui.widgets.text.engine import constants
from sli_ui_toolkit.ui.widgets.text.engine.canvas import TextCanvasCore

# A long proportional-font line shaped like the encoder row that exposed the
# bug: punctuation, spaces and narrow glyphs ('l', 'i', ':') on one line.
LINE = "To: AVATAR  |  Encoder: libx264  |  preset: slow  |  crf: 18  |  pix_fmt: yuv420p"


def _canvas(pixel_size: int) -> TextCanvasCore:
    canvas = TextCanvasCore(LINE)
    font = ui_font(pixel_size=pixel_size)
    # Mirror the host path (``Text._apply_engine_style``): the code canvas gets
    # the UI family + pixel size, i.e. a proportional face, where per-glyph
    # sums and the painted line diverge.
    canvas.set_font_style(
        family=font.family(),
        pixel_size=pixel_size,
        bold=False,
        italic=False,
        underline=False,
        strike_out=False,
    )
    assert canvas._lines == [LINE]
    canvas.resize(1400, 80)
    return canvas


def _laid_out_layout(canvas: TextCanvasCore) -> QTextLayout:
    """Independent layout of the canvas line — the geometry the painter shapes.

    Returns the layout (not the ``QTextLine``): a line is only a view into its
    layout, so dropping the layout makes the line's C++ pointer dangle.
    """
    layout = QTextLayout(LINE, canvas._font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.NoWrap)
    layout.setTextOption(option)
    layout.beginLayout()
    line = layout.createLine()
    line.setLineWidth(10_000_000)
    layout.endLayout()
    assert line.isValid()
    return layout


def _cursor_x(line: QTextLine, col: int) -> float:
    return float(line.cursorToX(col)[0])


def _x_to_cursor(line: QTextLine, x: float) -> int:
    result = line.xToCursor(x)
    if isinstance(result, tuple):  # PySide6 returned (pos, edge) on some builds
        result = result[0]
    return int(result)


@pytest.mark.parametrize("pixel_size", [12, 14, 18])
def test_click_left_of_every_painted_boundary_returns_the_painted_column(
    qapp, pixel_size: int
) -> None:
    canvas = _canvas(pixel_size)
    layout = _laid_out_layout(canvas)
    line = layout.lineAt(0)
    text = canvas._lines[0]
    text_x = canvas._text_x()
    y = constants.PAD + canvas._line_height // 2

    for col in range(1, len(text) + 1):
        # Painted boundary: where the painter draws the caret for ``col``.
        boundary = _cursor_x(line, col)
        click_x = int(round(text_x + boundary - 2.0))
        # What the rendered line says sits under the pointer.
        expected = _x_to_cursor(line, float(click_x - text_x))
        hit = canvas._pos_from_point(QPoint(click_x, y))
        assert hit == (0, expected), (
            f"px={pixel_size} click 2px left of painted boundary col={col} "
            f"(x={boundary:.2f}) hit {hit} instead of (0, {expected})"
        )


@pytest.mark.parametrize("pixel_size", [12, 14, 18])
def test_click_on_every_painted_boundary_returns_that_boundary_column(
    qapp, pixel_size: int
) -> None:
    canvas = _canvas(pixel_size)
    layout = _laid_out_layout(canvas)
    line = layout.lineAt(0)
    text = canvas._lines[0]
    text_x = canvas._text_x()
    y = constants.PAD + canvas._line_height // 2

    for col in range(0, len(text) + 1):
        click_x = int(round(text_x + _cursor_x(line, col)))
        hit = canvas._pos_from_point(QPoint(click_x, y))
        assert hit == (0, col), (
            f"px={pixel_size} click on painted boundary col={col} hit {hit}"
        )


def test_end_to_end_click_at_the_line_tail_places_the_caret_on_the_painted_column(
    qapp,
) -> None:
    """The real mouse path routes through ``_pos_from_point`` — prove it there."""
    canvas = _canvas(14)
    canvas.setCursor = lambda *_a, **_k: None  # not the subject of this test
    canvas.set_editing(True)
    canvas.show()
    qapp.processEvents()

    layout = _laid_out_layout(canvas)
    line = layout.lineAt(0)
    text = canvas._lines[0]
    text_x = canvas._text_x()
    y = constants.PAD + canvas._line_height // 2
    col = len(text) - 3
    click_x = int(round(text_x + _cursor_x(line, col) - 2.0))
    expected = _x_to_cursor(line, float(click_x - text_x))

    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=QPoint(click_x, y))
    assert canvas._cursor == (0, expected)
    canvas.close()
