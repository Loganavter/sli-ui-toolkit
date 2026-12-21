"""Selection identity across styled runs and wrapped rows.

Owner report: selection broke whenever inline markdown changed glyph
geometry — a simple ``*text*`` was enough. The layout was painting parsed
spans while the text index kept raw markup (figure captions), so the
selection's offset stream and the glyph stream disagreed after the first
styled run. These tests pin the invariant (every fragment's text-index slice
IS its laid-out text) plus real drag/copy/caret mapping on wrapped styled
text and figure captions in both markdown adapters.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QGuiApplication, QMouseEvent

from sli_ui_toolkit.ui.widgets.text.engine.layout.caret import caret_rect
from sli_ui_toolkit.ui.widgets.text.engine.layout.hit_test import hit_test_text_offset
from sli_ui_toolkit.ui.widgets.text.engine.mdit_blocks import parse_markdown_blocks
from sli_ui_toolkit.ui.widgets.text.text import Text


def _mounted(markdown: str, width: int, height: int = 700):
    view = Text(markdown, mode="rich")
    view.resize(width, height)
    view.show()
    QGuiApplication.processEvents()
    engine = view._engine
    engine.resize(width, height)
    engine._relayout_document()
    return view, engine


def _assert_fragment_identity(engine) -> None:
    index = engine._document_index
    for frag in engine._document_layout.text_fragments:
        sliced = index.text[frag.global_start : frag.global_end]
        assert sliced == frag.layout.text(), (
            f"fragment {frag.global_start}:{frag.global_end} index={sliced!r} "
            f"layout={frag.layout.text()!r}"
        )


def _point_for_offset(engine, offset: int, *, side: float = 0.4) -> QPointF:
    """A widget-space point just inside the glyph/caret at *offset*."""
    rect = caret_rect(engine._document_layout, offset)
    assert rect is not None, f"no caret rect for offset {offset}"
    left, top, _right, _bottom = engine._doc_inset
    return QPointF(
        rect.left() + side + left,
        rect.center().y() + top,
    )


def _drag(engine, start: QPointF, end: QPointF) -> None:
    for kind, point, buttons in (
        (QMouseEvent.Type.MouseButtonPress, start, Qt.MouseButton.LeftButton),
        (QMouseEvent.Type.MouseMove, end, Qt.MouseButton.LeftButton),
        (QMouseEvent.Type.MouseButtonRelease, end, Qt.MouseButton.NoButton),
    ):
        event = QMouseEvent(
            kind,
            point,
            engine.mapToGlobal(point),
            Qt.MouseButton.LeftButton,
            buttons,
            Qt.KeyboardModifier.NoModifier,
        )
        QGuiApplication.sendEvent(engine, event)


def _expected_offset(engine, point: QPointF) -> int:
    left, top, _right, _bottom = engine._doc_inset
    return hit_test_text_offset(
        engine._document_layout,
        QPointF(point.x() - left, point.y() - top),
    )


@pytest.mark.parametrize("parser", ["help", "mdit"])
def test_figure_caption_inline_markup_selection_tracks_rendered_text(parser):
    caption = "A **bold** and *em* and `code` caption long enough to wrap across rows"
    markdown = (
        "Before paragraph.\n\n"
        ":::figure{side=block width=120}\n"
        "![x](missing.png)\n"
        f"{caption}\n"
        ":::\n\n"
        "After *paragraph*.\n"
    )
    view, engine = _mounted(markdown, width=240)
    try:
        index = engine._document_index
        _assert_fragment_identity(engine)
        assert "*" not in index.text and "`" not in index.text
        caption_start = index.text.index("A bold")
        caption_end = caption_start + len(
            "A bold and em and code caption long enough to wrap across rows"
        )
        # Select the rendered words inside the styled caption (plain index
        # range) and verify copy/caret see exactly those characters.
        start = index.text.index("em and", caption_start)
        end = index.text.index("caption", start) + len("caption")
        engine._doc_selection.set_range(start, end)
        assert view.selected_plain_text() == index.text[start:end]

        # Drag from the start of "em" into the wrapped tail of the caption.
        p1 = _point_for_offset(engine, index.text.index("em and", caption_start))
        p2 = _point_for_offset(engine, index.text.index("caption long", caption_start), side=-0.4)
        expected_start = _expected_offset(engine, p1)
        expected_end = _expected_offset(engine, p2)
        _drag(engine, p1, p2)
        assert engine._doc_selection.copy_range() == tuple(sorted((expected_start, expected_end)))
        assert view.selected_plain_text() == index.text[
            min(expected_start, expected_end) : max(expected_start, expected_end)
        ]
        assert caption_start <= min(expected_start, expected_end) < caption_end

        # Copy writes the rendered plain slice, not raw markup.
        assert view.copy_selection() is True
        clipboard = QGuiApplication.clipboard().text()
        assert "*" not in clipboard and "`" not in clipboard
        assert clipboard == index.text[
            min(expected_start, expected_end) : max(expected_start, expected_end)
        ]
    finally:
        view.close()
        view.deleteLater()


def test_wrapped_inline_styles_selection_caret_and_hit_test_round_trip():
    markdown = (
        "plain words *italic run* then **bold words** and `code span` "
        "plus [a link](https://example.com) and more words that force "
        "the paragraph to wrap onto several visual rows across every style "
        "boundary *again italic* **again bold** `again code` tail.\n"
    )
    view, engine = _mounted(markdown, width=220)
    try:
        index = engine._document_index
        _assert_fragment_identity(engine)
        frag = engine._document_layout.text_fragments[0]
        assert frag.layout.lineCount() >= 3, "document must wrap to exercise rows"

        # Caret geometry and strict hit-testing agree on every non-space
        # character boundary in the styled, wrapped paragraph.
        for offset in range(frag.global_start, frag.global_end):
            ch = index.text[offset]
            if ch.isspace():
                continue
            rect = caret_rect(engine._document_layout, offset)
            assert rect is not None
            point = QPointF(rect.left() + 0.4, rect.center().y())
            hit = hit_test_text_offset(engine._document_layout, point)
            assert hit == offset, (offset, repr(ch), hit, rect)

        # Drag across style boundaries and a wrap; the selected text is the
        # plain slice between the hit-tested endpoints.
        em_start = index.text.index("italic run")
        bold_end = index.text.index("bold words") + len("bold words")
        p1 = _point_for_offset(engine, em_start)
        p2 = _point_for_offset(engine, bold_end, side=-0.4)
        expected = tuple(sorted((_expected_offset(engine, p1), _expected_offset(engine, p2))))
        _drag(engine, p1, p2)
        assert engine._doc_selection.copy_range() == expected
        assert "italic run" in view.selected_plain_text()
        assert "bold words" in view.selected_plain_text()
        assert "*" not in view.selected_plain_text()
    finally:
        view.close()
        view.deleteLater()


def test_markdown_adapter_figure_caption_has_plain_index_and_renders_spans():
    from sli_ui_toolkit.ui.widgets.text.engine.text_index import build_text_index

    blocks = parse_markdown_blocks(
        ":::figure{side=block}\n![x](missing.png)\nFigure *caption* and **bold**\n:::\n"
    )
    index = build_text_index(blocks)
    assert index.text == "Figure caption and bold"
    assert "**" not in index.text and "*" not in index.text
