"""Shared hover-cursor policy across the painted text surfaces.

The text engine used three private cursor implementations with different
caches and reset shapes: document mode in ``TextCanvasCore``, editing mode
in ``events.py``, and the retained ``HelpDocumentBodyCore``. This module pins
the single-policy behaviour: I-beam only over glyphs, pointing hand over
links and pictures, arrow over empty space, drag tracking, explicit arrow on
leave even when the parent sets another cursor, and cursor refresh on
editing/mode toggles without waiting for a mouse move.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.widgets.composite.text_scroll import TextScrollArea
from sli_ui_toolkit.ui.widgets.text.engine.canvas import TextCanvasCore
from sli_ui_toolkit.ui.widgets.text.engine.constants import PAD
from sli_ui_toolkit.ui.widgets.text.engine.document_canvas import (
    HelpDocumentBodyCore,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.hit_test import (
    hit_test_text_offset,
)
from sli_ui_toolkit.ui.widgets.text.engine.markdown import parse_help_blocks
from sli_ui_toolkit.widgets import Text

LINK_HREF = "https://example.com/x"
DOC = (
    "# Title\n\n"
    "Some text before [the link](https://example.com/x) and after it.\n\n"
    "![alt](pic.png)\n"
)


def _pixmap() -> QPixmap:
    pix = QPixmap(48, 32)
    pix.fill(QColor("#3366cc"))
    return pix


def _settle(app, turns: int = 4) -> None:
    for _ in range(turns):
        app.processEvents()


def _send(
    widget: QWidget,
    kind: QMouseEvent.Type,
    point: QPointF,
    app,
    buttons: Qt.MouseButton = Qt.MouseButton.NoButton,
) -> None:
    event = QMouseEvent(
        kind,
        point,
        widget.mapToGlobal(point.toPoint()),
        Qt.MouseButton.LeftButton,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)
    app.processEvents()


def _move(widget: QWidget, point: QPointF, app, *, buttons=Qt.MouseButton.NoButton) -> None:
    _send(widget, QMouseEvent.Type.MouseMove, point, app, buttons=buttons)


def _leave(widget: QWidget, app) -> None:
    QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))
    app.processEvents()


def _link_point(layout, offset: QPointF) -> QPointF:
    for fragment in layout.text_fragments:
        for link in fragment.links:
            if link.href == LINK_HREF:
                return fragment.rect.topLeft() + link.rect.center() + offset
    raise AssertionError("the document rendered no link")


def _glyph_point(layout, offset: QPointF) -> QPointF:
    for fragment in layout.text_fragments:
        line = fragment.layout.lineAt(0)
        if not line.isValid() or line.textLength() <= 0:
            continue
        local = QPointF(
            fragment.rect.left() + line.x() + 1.0,
            fragment.rect.top() + line.y() + line.height() / 2.0,
        )
        if hit_test_text_offset(layout, local) is not None:
            return local + offset
    raise AssertionError("the document rendered no glyph point")


def _pixmap_point(layout, offset: QPointF) -> QPointF:
    assert layout.pixmaps, "the document rendered no pixmap"
    return layout.pixmaps[0].rect.center() + offset


def _empty_point(layout, offset: QPointF) -> QPointF:
    return QPointF(20.0, float(layout.height) + 30.0) + offset


def _rich_document() -> tuple[Text, TextCanvasCore]:
    widget = Text(DOC, mode="rich", resolve_asset=lambda _path: _pixmap())
    widget.resize(600, 500)
    widget.show()
    QApplication.processEvents()
    engine = widget._engine
    assert engine is not None and engine._document_layout is not None
    return widget, engine


def test_document_engine_cursor_follows_glyph_link_pixmap_and_empty(qapp):
    widget, engine = _rich_document()
    layout = engine._document_layout
    inset = QPointF(PAD, PAD)
    try:
        _move(engine, _glyph_point(layout, inset), qapp)
        assert engine.cursor().shape() == Qt.CursorShape.IBeamCursor
        _move(engine, _link_point(layout, inset), qapp)
        assert engine.cursor().shape() == Qt.CursorShape.PointingHandCursor
        _move(engine, _pixmap_point(layout, inset), qapp)
        assert engine.cursor().shape() == Qt.CursorShape.PointingHandCursor
        _move(engine, _empty_point(layout, inset), qapp)
        assert engine.cursor().shape() == Qt.CursorShape.ArrowCursor
    finally:
        widget.close()


def test_document_engine_leave_resets_to_explicit_arrow(qapp):
    """Leaving a link must not inherit a parent widget's cursor."""
    widget, engine = _rich_document()
    try:
        widget.setCursor(Qt.CursorShape.WaitCursor)
        _move(engine, _link_point(engine._document_layout, QPointF(PAD, PAD)), qapp)
        assert engine.cursor().shape() == Qt.CursorShape.PointingHandCursor
        _leave(engine, qapp)
        assert engine.cursor().shape() == Qt.CursorShape.ArrowCursor
        assert engine._hover_cursor.point is None
    finally:
        widget.close()


def test_document_drag_cursor_tracks_glyphs(qapp):
    widget, engine = _rich_document()
    layout = engine._document_layout
    inset = QPointF(PAD, PAD)
    try:
        glyph = _glyph_point(layout, inset)
        empty = _empty_point(layout, inset)
        _move(engine, empty, qapp)
        assert engine.cursor().shape() == Qt.CursorShape.ArrowCursor
        _send(engine, QMouseEvent.Type.MouseButtonPress, empty, qapp, buttons=Qt.MouseButton.LeftButton)
        _send(engine, QMouseEvent.Type.MouseMove, glyph, qapp, buttons=Qt.MouseButton.LeftButton)
        assert engine.cursor().shape() == Qt.CursorShape.IBeamCursor
        assert engine._doc_selection.range() is not None
        _send(engine, QMouseEvent.Type.MouseMove, empty, qapp, buttons=Qt.MouseButton.LeftButton)
        assert engine.cursor().shape() == Qt.CursorShape.ArrowCursor
        _send(engine, QMouseEvent.Type.MouseButtonRelease, empty, qapp)
    finally:
        widget.close()


def test_help_document_body_cursor_matches_document_policy_and_leave(qapp):
    host = QWidget()
    host.resize(600, 500)
    host.setCursor(Qt.CursorShape.WaitCursor)
    canvas = HelpDocumentBodyCore(host)
    canvas.resize(600, 500)
    canvas.show()
    host.show()
    _settle(qapp)
    try:
        canvas.set_asset_resolver(lambda _path: _pixmap())
        canvas.set_blocks(parse_help_blocks(DOC))
        _settle(qapp)
        layout = canvas._layout
        origin = QPointF(0.0, 0.0)
        _move(canvas, _glyph_point(layout, origin), qapp)
        assert canvas.cursor().shape() == Qt.CursorShape.IBeamCursor
        _move(canvas, _link_point(layout, origin), qapp)
        assert canvas.cursor().shape() == Qt.CursorShape.PointingHandCursor
        _move(canvas, _pixmap_point(layout, origin), qapp)
        assert canvas.cursor().shape() == Qt.CursorShape.PointingHandCursor
        _move(canvas, _empty_point(layout, origin), qapp)
        assert canvas.cursor().shape() == Qt.CursorShape.ArrowCursor
        _move(canvas, _link_point(layout, origin), qapp)
        assert canvas.cursor().shape() == Qt.CursorShape.PointingHandCursor
        _leave(canvas, qapp)
        assert canvas.cursor().shape() == Qt.CursorShape.ArrowCursor
        assert canvas._hover_cursor.point is None
    finally:
        canvas.close()
        host.close()


def _editing_setup(app, text: str = "alpha beta\ngamma\n"):
    view = TextScrollArea(text)
    view.resize(400, 220)
    view.show()
    _settle(app)
    return view, view.canvas()


def _code_points(canvas):
    line_y = PAD + canvas._line_height // 2
    glyph = QPointF(canvas._text_x() + canvas._metrics.horizontalAdvance("a"), line_y)
    empty = QPointF(float(canvas.width()) - 10, line_y)
    return glyph, empty


def test_editing_toggle_and_hover_follow_glyphs_without_widget_wide_beam(qapp):
    view, canvas = _editing_setup(qapp)
    try:
        glyph, empty = _code_points(canvas)
        _move(canvas, glyph, qapp)
        assert canvas.cursor().shape() == Qt.CursorShape.ArrowCursor
        canvas.set_editing(True)
        assert canvas.cursor().shape() == Qt.CursorShape.IBeamCursor
        canvas.set_editing(False)
        assert canvas.cursor().shape() == Qt.CursorShape.ArrowCursor

        editor_view = TextScrollArea("alpha\n")
        editor_view.resize(400, 220)
        editor_view.show()
        _settle(qapp)
        editor = editor_view.enter_edit_mode()
        try:
            assert editor.cursor().shape() == Qt.CursorShape.ArrowCursor
            _move(editor, glyph, qapp)
            assert editor.cursor().shape() == Qt.CursorShape.IBeamCursor
            _move(editor, empty, qapp)
            assert editor.cursor().shape() == Qt.CursorShape.ArrowCursor
        finally:
            editor_view.exit_edit_mode()
            editor_view.close()
    finally:
        view.close()


def test_editing_drag_cursor_tracks_glyphs_and_leave_resets_explicit_arrow(qapp):
    view, canvas = _editing_setup(qapp)
    try:
        glyph, empty = _code_points(canvas)
        canvas.set_editing(True)
        _move(canvas, empty, qapp)
        assert canvas.cursor().shape() == Qt.CursorShape.ArrowCursor
        _send(canvas, QMouseEvent.Type.MouseButtonPress, empty, qapp, buttons=Qt.MouseButton.LeftButton)
        _send(canvas, QMouseEvent.Type.MouseMove, glyph, qapp, buttons=Qt.MouseButton.LeftButton)
        assert canvas.cursor().shape() == Qt.CursorShape.IBeamCursor
        _send(canvas, QMouseEvent.Type.MouseMove, empty, qapp, buttons=Qt.MouseButton.LeftButton)
        assert canvas.cursor().shape() == Qt.CursorShape.ArrowCursor
        _send(canvas, QMouseEvent.Type.MouseButtonRelease, empty, qapp)

        view.setCursor(Qt.CursorShape.WaitCursor)
        _move(canvas, glyph, qapp)
        assert canvas.cursor().shape() == Qt.CursorShape.IBeamCursor
        _leave(canvas, qapp)
        assert canvas.cursor().shape() == Qt.CursorShape.ArrowCursor
        assert canvas._hover_cursor.point is None
    finally:
        view.close()


def test_mode_switch_refreshes_cursor_without_waiting_for_move(qapp):
    canvas = TextCanvasCore("")
    canvas.resize(600, 500)
    canvas.set_document(DOC)
    canvas.show()
    _settle(qapp)
    try:
        layout = canvas._document_layout
        link = _link_point(layout, QPointF(PAD, PAD))
        _move(canvas, link, qapp)
        assert canvas.cursor().shape() == Qt.CursorShape.PointingHandCursor

        canvas.set_text("plain text")
        assert canvas.cursor().shape() == Qt.CursorShape.ArrowCursor

        canvas.set_document(DOC)
        assert canvas.cursor().shape() == Qt.CursorShape.PointingHandCursor
    finally:
        canvas.close()
