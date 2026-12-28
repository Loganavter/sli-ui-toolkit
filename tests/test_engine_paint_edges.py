"""Paint edges for the code canvas and document body.

These tests cover what the pixel-parity suites do not: gutter map swaps and
width cache invalidation, fold-arrow disabled/empty/non-empty states, visible
slice bounds at scroll edges, code box geometry and label painting without a
fence language, selection geometry across wrapped and code lines, and the
visible-row paint count on a large code buffer. All assertions are counts,
geometry and signals; no wall-clock timing is measured.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QColor, QImage, QRegion

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.text import Text
from sli_ui_toolkit.ui.widgets.text.engine import canvas_paint as canvas_paint_module
from sli_ui_toolkit.ui.widgets.text.engine import constants
from sli_ui_toolkit.ui.widgets.text.engine.canvas import TextCanvasCore
from sli_ui_toolkit.ui.widgets.text.engine.layout import constants as layout_constants
from sli_ui_toolkit.ui.widgets.text.engine.layout.builder import layout_document
from sli_ui_toolkit.ui.widgets.text.engine.layout.paint import (
    _paint_code_boxes,
    _paint_selection,
)
from sli_ui_toolkit.ui.widgets.text.engine.markdown import parse_help_blocks
from sli_ui_toolkit.ui.widgets.text.engine.text_index import build_text_index


@pytest.fixture
def palette(qapp):
    manager = ThemeManager.get_instance()
    manager.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    manager.set_theme("light", qapp, await_ripples=False)
    yield manager
    manager.set_theme("light", qapp, await_ripples=False)
    manager.register_palettes({}, {})


class _GutterPainter:
    def __init__(self) -> None:
        self._font = None
        self._pen = None
        self.fonts: list = []
        self.pens: list = []
        self.texts: list[tuple[int, int, str]] = []
        self.lines: list[tuple[int, int, int, int]] = []

    def setFont(self, font) -> None:  # noqa: N802 - Qt API name
        self._font = font
        self.fonts.append(font)

    def font(self):
        return self._font

    def setPen(self, pen) -> None:  # noqa: N802 - Qt API name
        self._pen = QColor(pen) if isinstance(pen, QColor) else pen
        self.pens.append(self._pen)

    def pen(self):
        return self._pen

    def drawText(self, x: int, y: int, text: str) -> None:  # noqa: N802 - Qt API name
        self.texts.append((x, y, text))

    def drawLine(self, x1: int, y1: int, x2: int, y2: int) -> None:  # noqa: N802 - Qt API name
        self.lines.append((x1, y1, x2, y2))


class _SelectionPainter:
    def __init__(self) -> None:
        self.rects: list = []
        self.colors: list = []

    def fillRect(self, rect, color) -> None:  # noqa: N802 - Qt API name
        self.rects.append(rect)
        self.colors.append(QColor(color))


class _BoxPainter:
    def __init__(self) -> None:
        self.rounded_rects: list = []
        self.radii: list = []
        self.texts: list = []
        self.pens: list = []
        self.fonts: list = []
        self.render_hints: list = []

    def save(self) -> None:
        pass

    def restore(self) -> None:
        pass

    def setPen(self, pen) -> None:  # noqa: N802 - Qt API name
        self.pens.append(pen)

    def setBrush(self, brush) -> None:  # noqa: N802 - Qt API name
        self._brush = brush

    def setFont(self, font) -> None:  # noqa: N802 - Qt API name
        self.fonts.append(font)

    def setRenderHint(self, *args) -> None:  # noqa: N802 - Qt API name
        self.render_hints.append(args)

    def drawRoundedRect(self, rect, radius_x, radius_y) -> None:  # noqa: N802 - Qt API name
        self.rounded_rects.append(rect)
        self.radii.append((radius_x, radius_y))

    def drawText(self, *args) -> None:  # noqa: N802 - Qt API name
        self.texts.append(args)


def test_gutter_line_number_map_changes_labels_and_width(qapp):
    canvas = TextCanvasCore("a\nb\nc\nd")
    canvas.set_line_number_start(1)
    clip = QRect(0, 0, 220, canvas.height())

    base_painter = _GutterPainter()
    canvas._paint_gutter(base_painter, QColor("black"), clip_rect=clip)
    assert [text for _x, _y, text in base_painter.texts] == ["1", "2", "3", "4"]
    base_width = canvas._gutter_width()

    canvas.set_line_number_map({0: "100", 2: "x"})
    mapped_painter = _GutterPainter()
    canvas._paint_gutter(mapped_painter, QColor("black"), clip_rect=clip)
    assert [text for _x, _y, text in mapped_painter.texts] == ["100", "2", "x", "4"]

    mapped_width = canvas._gutter_width()
    assert mapped_width > base_width
    for x, _y, label in mapped_painter.texts:
        expected_x = (
            mapped_width
            - constants.GUTTER_PAD
            - canvas._metrics.horizontalAdvance(label)
        )
        assert x == expected_x

    canvas.set_line_number_map(None)
    assert canvas._gutter_width() == base_width
    restored_painter = _GutterPainter()
    canvas._paint_gutter(restored_painter, QColor("black"), clip_rect=clip)
    assert [text for _x, _y, text in restored_painter.texts] == ["1", "2", "3", "4"]

    canvas.set_line_number_map({0: "99"})
    canvas.set_line_number_start(None)
    disabled_painter = _GutterPainter()
    canvas._paint_gutter(disabled_painter, QColor("black"), clip_rect=clip)
    assert disabled_painter.texts == []
    assert canvas._gutter_width() == 0


def test_fold_arrows_follow_disabled_empty_and_non_empty_states(qapp):
    canvas = TextCanvasCore("a\nb\nc\nd")
    assert canvas._fold_lines is None
    assert canvas._fold_arrow_reserve() == 0

    canvas.set_line_number_start(1)
    width_without_folding = canvas._gutter_width()
    disabled_painter = _GutterPainter()
    canvas._paint_fold_arrows(disabled_painter, QColor("black"))
    assert disabled_painter.texts == []

    canvas.set_fold_lines(set())
    assert canvas._fold_lines == set()
    reserve = canvas._fold_arrow_reserve()
    assert reserve > 0
    assert canvas._gutter_width() == width_without_folding + reserve
    empty_painter = _GutterPainter()
    canvas._paint_fold_arrows(empty_painter, QColor("black"))
    assert empty_painter.texts == []

    canvas.set_fold_lines({2, 0, -1, 99})
    arrows_painter = _GutterPainter()
    canvas._paint_fold_arrows(arrows_painter, QColor("black"))
    assert [text for _x, _y, text in arrows_painter.texts] == [
        canvas._FOLD_ARROW,
        canvas._FOLD_ARROW,
    ]
    baseline = constants.PAD + canvas._metrics.ascent()
    assert [y for _x, y, _text in arrows_painter.texts] == [
        baseline,
        baseline + 2 * canvas._line_height,
    ]
    assert all(x == constants.GUTTER_PAD for x, _y, _text in arrows_painter.texts)
    assert arrows_painter.pens[-1].alpha() == 150
    assert canvas._gutter_width() == width_without_folding + reserve

    supplied = {1}
    canvas.set_fold_lines(supplied)
    supplied.add(3)
    assert canvas._fold_lines == {1}

    canvas.set_fold_lines(None)
    assert canvas._fold_arrow_reserve() == 0
    assert canvas._gutter_width() == width_without_folding


def test_visible_slice_bounds_at_scroll_edges(qapp, palette):
    paragraphs = "\n\n".join(
        f"Paragraph {i} " + "word " * 8 for i in range(20)
    )
    view = Text(paragraphs, mode="rich")
    view.resize(240, 600)
    view.show()
    qapp.processEvents()
    canvas = view.canvas()
    layout = canvas._document_layout
    assert layout is not None
    tops = list(canvas._document_tops)
    assert len(tops) == len(layout.text_fragments) >= 10
    assert tops == sorted(tops)
    top_inset = canvas._doc_inset[1]

    def exposed_slice(clip_top: float, height: int):
        return canvas._visible_slice(
            QRect(0, int(clip_top) + top_inset, 240, height), top_inset
        )

    top_slice = exposed_slice(0.0, 80)
    assert top_slice.text_fragments == layout.text_fragments[: len(top_slice.text_fragments)]
    assert top_slice.text_fragments[0].rect.top() == tops[0]
    assert len(top_slice.text_fragments) < len(tops)

    boundary_index = next(
        index
        for index, top in enumerate(tops)
        if 2 <= index < len(tops) - 2 and float(int(top)) == top
    )
    boundary = tops[boundary_index]
    starts_at_boundary = exposed_slice(boundary, 1)
    assert [f.rect.top() for f in starts_at_boundary.text_fragments] == [boundary]

    ends_at_boundary = exposed_slice(boundary - 1.0, 1)
    assert [f.rect.top() for f in ends_at_boundary.text_fragments] == [
        tops[boundary_index - 1]
    ]

    middle_slice = exposed_slice(boundary, 120)
    middle_tops = [f.rect.top() for f in middle_slice.text_fragments]
    assert middle_tops[0] == boundary
    assert middle_tops[-1] < boundary + 120
    assert len(middle_tops) < len(tops)

    bottom_slice = exposed_slice(max(0.0, layout.height - 120.0), 120)
    assert bottom_slice.text_fragments[-1].rect.top() == tops[-1]
    assert len(bottom_slice.text_fragments) < len(tops)

    above_slice = canvas._visible_slice(QRect(0, -40, 240, 60), top_inset)
    assert above_slice.text_fragments[0].rect.top() == tops[0]

    full_slice = canvas._visible_slice(
        QRect(0, top_inset, 240, int(layout.height) + top_inset + 10), top_inset
    )
    assert full_slice is layout
    view.close()


def test_code_box_without_language_has_no_header_and_no_label(qapp, palette):
    for language in ("", "python"):
        markdown = f"```{language}\nline one\nline two\n```\n"
        blocks = parse_help_blocks(markdown)
        result = layout_document(
            blocks, build_text_index(blocks), 400.0, palette
        )
        fragments = result.text_fragments
        assert len(fragments) == 2
        assert all(fragment.code for fragment in fragments)
        assert all(fragment.code_language == language for fragment in fragments)
        assert all(fragment.code_box is not None for fragment in fragments)

        boxes = {
            (
                fragment.code_box.x(),
                fragment.code_box.y(),
                fragment.code_box.width(),
                fragment.code_box.height(),
            )
            for fragment in fragments
        }
        assert len(boxes) == 1
        box_x, box_y, box_w, box_h = next(iter(boxes))
        header_h = layout_constants.CODE_HEADER_H if language else 0.0
        expected_h = (
            sum(fragment.rect.height() for fragment in fragments)
            + 2 * layout_constants.CODE_PAD_Y
            + header_h
        )
        assert box_h == pytest.approx(expected_h)
        assert box_w == pytest.approx(400.0)
        assert box_x == pytest.approx(0.0)
        assert fragments[0].rect.y() == pytest.approx(
            box_y + header_h + layout_constants.CODE_PAD_Y
        )

        painter = _BoxPainter()
        _paint_code_boxes(painter, result, palette)
        assert len(painter.rounded_rects) == 1
        if language:
            assert len(painter.texts) == 1
            assert language in painter.texts[0]
        else:
            assert painter.texts == []


def test_selection_paint_spans_wrapped_and_code_lines(qapp, palette):
    paragraph_text = (
        "A long paragraph that must wrap onto several painted lines at this "
        "narrow width so the selection crosses a wrapped line boundary. "
    ) * 2
    code_lines = [f"code line {index}" for index in range(4)]
    markdown = (
        paragraph_text
        + "\n\n```python\n"
        + "\n".join(code_lines)
        + "\n```\n"
    )
    blocks = parse_help_blocks(markdown)
    result = layout_document(blocks, build_text_index(blocks), 220.0, palette)

    paragraph = next(fragment for fragment in result.text_fragments if not fragment.code)
    code_fragments = [fragment for fragment in result.text_fragments if fragment.code]
    assert paragraph.layout.lineCount() >= 3
    assert len(code_fragments) == 4

    first_line = paragraph.layout.lineAt(0)
    second_line = paragraph.layout.lineAt(1)
    start_local = first_line.textStart() + max(1, first_line.textLength() // 2)
    end_local = second_line.textStart() + max(1, second_line.textLength() // 2)
    selection_start = paragraph.global_start + start_local
    selection_end = paragraph.global_start + end_local

    wrapped_painter = _SelectionPainter()
    _paint_selection(
        wrapped_painter,
        paragraph,
        selection_start,
        selection_end,
        QColor(255, 0, 0, 80),
    )
    assert len(wrapped_painter.rects) == 2
    first_rect, second_rect = wrapped_painter.rects
    first_end_x = first_line.cursorToX(
        first_line.textStart() + first_line.textLength()
    )[0]
    second_end_x = second_line.cursorToX(end_local)[0]
    assert first_rect.x() == pytest.approx(first_line.cursorToX(start_local)[0])
    assert first_rect.right() == pytest.approx(first_end_x)
    assert first_rect.y() == pytest.approx(first_line.y())
    assert first_rect.height() == pytest.approx(first_line.height())
    assert second_rect.x() == pytest.approx(0.0)
    assert second_rect.width() == pytest.approx(second_end_x)
    assert second_rect.y() == pytest.approx(second_line.y())
    assert second_rect.height() == pytest.approx(second_line.height())

    code_start = code_fragments[0].global_start + 2
    code_end = code_fragments[2].global_start + 2
    painted: list[tuple[object, list]] = []
    for fragment in result.text_fragments:
        painter = _SelectionPainter()
        _paint_selection(
            painter, fragment, code_start, code_end, QColor(255, 0, 0, 80)
        )
        painted.append((fragment, painter.rects))

    assert [
        fragment for fragment, rects in painted if rects
    ] == code_fragments[:3]
    for fragment, rects in painted:
        if not rects:
            continue
        assert len(rects) == 1
        line = fragment.layout.lineAt(0)
        rect = rects[0]
        line_end_x = line.cursorToX(line.textStart() + line.textLength())[0]
        if fragment is code_fragments[0]:
            assert rect.x() == pytest.approx(line.cursorToX(2)[0])
            assert rect.right() == pytest.approx(line_end_x)
        elif fragment is code_fragments[1]:
            assert rect.x() == pytest.approx(0.0)
            assert rect.width() == pytest.approx(line_end_x)
        else:
            assert rect.x() == pytest.approx(0.0)
            assert rect.width() == pytest.approx(line.cursorToX(2)[0])
        assert rect.y() == pytest.approx(line.y())
        assert rect.height() == pytest.approx(line.height())


def test_code_canvas_paint_counts_are_bounded_to_visible_rows(qapp):
    total_lines = 300
    canvas = TextCanvasCore(
        "\n".join(f"line {index:03d}" for index in range(total_lines))
    )
    canvas.set_line_number_start(1)
    canvas.set_fold_lines({0})
    width, height = 360, 170
    canvas.resize(width, height)
    line_height = canvas._line_height

    line_calls: list[int] = []
    original_line = canvas._paint_line

    def counted_line(painter, y, line, line_index, *rest):
        line_calls.append(line_index)
        return original_line(painter, y, line, line_index, *rest)

    gutter_calls: list[int] = []
    original_gutter_text = canvas._gutter_text

    def counted_gutter(index):
        gutter_calls.append(index)
        return original_gutter_text(index)

    canvas._paint_line = counted_line
    canvas._gutter_text = counted_gutter

    cache_names = (
        "_cached_foreground",
        "_cached_span_colors",
        "_cached_selection_color",
        "_cached_theme_dark",
    )
    saved_cache = {
        name: getattr(canvas_paint_module, name) for name in cache_names
    }
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    tops = (0, line_height * 120, canvas.height() - height)
    try:
        for top in tops:
            line_calls.clear()
            gutter_calls.clear()
            image.fill(QColor("white"))
            canvas.render(
                image, QPoint(0, 0), QRegion(0, top, width, height)
            )
            expected_first = max(0, (top - constants.PAD) // line_height)
            expected_last = min(
                total_lines - 1,
                (top + height - constants.PAD) // line_height + 1,
            )
            expected = list(range(expected_first, expected_last + 1))
            assert line_calls == expected
            assert gutter_calls == expected
            assert line_calls
            assert len(line_calls) <= height // line_height + 2
            assert max(line_calls) < total_lines
    finally:
        for name, value in saved_cache.items():
            setattr(canvas_paint_module, name, value)

    canvas._paint_line = original_line
    canvas._gutter_text = original_gutter_text
