"""Document (markdown) mode is read-only and paints no insertion caret.

Industry-standard non-editable text (browser pages, PDF/text viewers) selects
and copies without a blinking caret: browsers keep caret browsing opt-in, and
`QLabel`/rich viewers show none. A click still focuses the body and updates the
document selection state, but there is no caret timer or caret pixel.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.text.engine.layout.caret import caret_rect
from sli_ui_toolkit.widgets import Text


def _theme(app):
    manager = ThemeManager.get_instance()
    manager.register_palettes(
        {"dialog.text": "#dddddd", "accent": "#0078ff"},
        {"dialog.text": "#dddddd", "accent": "#0078ff"},
    )
    manager.set_theme("dark", app)
    return manager


def _document(app, markup: str = "Hello caret world."):
    widget = Text(markup, mode="document")
    widget.resize(600, 200)
    widget.show()
    for _ in range(6):
        app.processEvents()
    return widget, widget._engine


def _click(app, widget, engine, at: QPoint) -> None:
    event = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(at),
        QPointF(widget.mapToGlobal(at)),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    app.sendEvent(engine, event)
    for _ in range(6):
        app.processEvents()


def test_a_click_in_a_document_places_the_selection_without_a_blinking_caret(qapp):
    app = qapp or QApplication.instance() or QApplication([])
    _theme(app)
    widget, engine = _document(app)
    assert engine._doc_selection.caret() is None, "a fresh document has no selection caret"

    _click(app, widget, engine, QPoint(14, 12))
    assert engine.hasFocus(), "the click focuses the read-only body for selection/copy"
    assert engine._doc_selection.caret() is not None
    assert not engine._caret_blink.isActive(), "a read-only document must not run the caret blink timer"


def test_caret_rect_lands_inside_the_fragment_that_holds_the_offset(qapp):
    app = qapp or QApplication.instance() or QApplication([])
    _theme(app)
    _widget, engine = _document(app)
    layout = engine._document_layout
    assert layout is not None and layout.text_fragments
    frag = layout.text_fragments[0]

    # Geometry helper still backs the navigation scroll target (the visible
    # caret itself is edit-mode only).
    for offset in (frag.global_start, (frag.global_start + frag.global_end) // 2, frag.global_end):
        rect = caret_rect(layout, offset)
        assert rect is not None, f"no caret rect for offset {offset}"
        assert frag.rect.top() <= rect.top() <= frag.rect.bottom(), (offset, rect, frag.rect)
        assert rect.width() > 0 and rect.height() > 0


def test_the_document_paints_no_caret_pixels(qapp):
    app = qapp or QApplication.instance() or QApplication([])
    _theme(app)
    widget, engine = _document(app)
    _click(app, widget, engine, QPoint(14, 12))

    engine._caret_on = True
    on = engine.grab().toImage()
    engine._caret_on = False
    off = engine.grab().toImage()
    assert on == off, "a read-only document must not paint insertion caret pixels"
