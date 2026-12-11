"""`RichTextView` — the scrolling rich-text pane a host uses where it had a read-only `QTextEdit`.

Hosts kept stock editors for three panes: release notes (`setMarkdown`), a system panel (`setText`), a video panel
(`setFontPointSize` + `setText` with HTML). The calls are pinned here, plus the two properties that make it a *rich*
view rather than a label: a real caret that blinks while focused and disappears on focus out, and a body height that
follows the engine's painted content at the viewport width (so a short body never scrolls at all).
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QContextMenuEvent, QFontInfo, QFontMetricsF, QMouseEvent


def _view(qapp, size=(400, 120)):
    from sli_ui_toolkit.widgets import RichTextView

    view = RichTextView()
    view.resize(*size)
    view.show()
    qapp.processEvents()
    return view


def _canvas(view):
    canvas = view.label.canvas()
    assert canvas is not None
    return canvas


def _pixel_size(font) -> int:
    """The font's pixel size, however the platform reports it.

    `QFontInfo` resolves the font through the platform engine, and DirectWrite
    (Windows, PySide6 6.8, measured 2026-12-11) answers -1 for a font that
    carries an explicit pixel size - five assertions here read -1 while the
    pane's own `QFont` still says 12/15/16. The fallback keeps the guard: a
    pane that converted the size to POINTS has `pointSize()` set and
    `pixelSize()` -1 on every platform, so the assertion still fails.
    """
    resolved = QFontInfo(font).pixelSize()
    return font.pixelSize() if resolved < 0 else resolved


def _mouse(kind, point, *, button, buttons):
    return QMouseEvent(
        kind,
        QPointF(point),
        QPointF(point),  # global: the widget is the event target, no window offset needed
        button,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )


# -- content ------------------------------------------------------------


def test_plain_text_becomes_readable_lines(qapp):
    view = _view(qapp)
    view.setText("first\nsecond")
    assert "first" in view.toPlainText() and "second" in view.toPlainText()
    assert "\n" in view.toPlainText(), "a newline is a line break, not a space"


def test_markdown_is_rendered(qapp):
    view = _view(qapp)
    view.setMarkdown("# Heading\n\nbody text")
    plain = view.toPlainText()
    assert "Heading" in plain and "body" in plain


def test_html_passes_through(qapp):
    view = _view(qapp)
    view.setHtml("<p><b>bold</b> and <i>italic</i></p>")
    assert "bold" in view.toPlainText()
    assert "<" not in view.toPlainText()


def test_html_styling_survives_as_rich_text(qapp):
    """HTML is rendered by Qt's rich layout, not shown as tags or flattened to plain."""
    view = _view(qapp)
    view.setHtml('<p><span style="color:#ff0000">red</span> plain</p>')
    qapp.processEvents()
    image = view.label.grab().toImage()
    reds = sum(
        1
        for y in range(image.height())
        for x in range(image.width())
        if image.pixelColor(x, y).red() > 180 and image.pixelColor(x, y).green() < 90
    )
    assert reds > 20, "the inline colour of the HTML body must reach the painted surface"


def test_plain_text_reads_through_the_markup(qapp):
    # A structural dumper (and the host's own glue) asks for plain text; returning the stored HTML made a migrated pane
    # report its whole markup as content.
    view = _view(qapp)
    view.setHtml("<p><b>bold</b></p><p>second</p>")
    plain = view.toPlainText()
    assert "<" not in plain
    assert "bold" in plain and "second" in plain
    assert view.text() == plain


# -- caret and selection ------------------------------------------------


def test_caret_blinks_while_focused_and_is_gone_after_focus_out(qapp):
    """The caret is painted only while the surface has focus, and it toggles.

    Falsification: a `QLabel` pane had no caret at all — selected text sat
    in a static wash and nothing blinked.
    """
    view = _view(qapp)
    view.setText("alpha beta gamma delta")
    qapp.processEvents()
    canvas = _canvas(view)
    canvas.setFocus()
    qapp.processEvents()
    assert canvas.hasFocus()
    assert canvas._caret_blink.isActive(), "focus starts the 500 ms blink timer"
    assert canvas._caret_blink.interval() == 500

    canvas._caret_on = True
    canvas.update()
    qapp.processEvents()
    lit = canvas.grab().toImage()
    canvas._toggle_caret_blink()  # the timer's own tick, no wall-clock sleep
    assert canvas._caret_on is False
    qapp.processEvents()
    dark = canvas.grab().toImage()
    assert lit != dark, "blink-off must remove the caret pixels"
    canvas._toggle_caret_blink()

    canvas.clearFocus()
    qapp.processEvents()
    assert not canvas._caret_blink.isActive()
    canvas._caret_on = True
    canvas.update()
    qapp.processEvents()
    assert canvas.grab().toImage() == dark, "an unfocused pane paints no caret"


def test_mouse_drag_selects_text_and_ctrl_c_copies_it(qapp):
    view = _view(qapp)
    view.setText("alpha beta gamma delta")
    qapp.processEvents()
    canvas = _canvas(view)
    left, top, _right, _bottom = view.padding()
    start = QPoint(left + 3, top + 8)
    end = QPoint(left + 90, top + 8)
    canvas.mousePressEvent(_mouse(QEvent.Type.MouseButtonPress, start, button=Qt.MouseButton.LeftButton, buttons=Qt.MouseButton.LeftButton))
    canvas.mouseMoveEvent(_mouse(QEvent.Type.MouseMove, end, button=Qt.MouseButton.NoButton, buttons=Qt.MouseButton.LeftButton))
    canvas.mouseReleaseEvent(_mouse(QEvent.Type.MouseButtonRelease, end, button=Qt.MouseButton.LeftButton, buttons=Qt.MouseButton.NoButton))
    qapp.processEvents()
    assert canvas.selected_plain_text()
    assert canvas.selected_plain_text() in "alpha beta gamma delta"

    copied = canvas.copy_selection()
    assert copied is True
    from PySide6.QtWidgets import QApplication

    clipboard = QApplication.clipboard().text()
    assert clipboard and clipboard in "alpha beta gamma delta"


def test_double_click_selects_a_word(qapp):
    view = _view(qapp)
    view.setText("alpha beta")
    qapp.processEvents()
    canvas = _canvas(view)
    left, top, _right, _bottom = view.padding()
    canvas._rich_mouse_press(
        _mouse(
            QEvent.Type.MouseButtonPress,
            QPoint(left + 3, top + 8),
            button=Qt.MouseButton.LeftButton,
            buttons=Qt.MouseButton.LeftButton,
        ),
        word=True,
    )
    assert canvas.selected_plain_text().strip() in ("alpha", "beta")


# -- geometry -----------------------------------------------------------


def test_short_body_has_a_zero_scroll_range(qapp):
    """A body shorter than the viewport must not scroll it into emptiness."""
    view = _view(qapp, size=(400, 220))
    view.setText("one short line")
    qapp.processEvents()
    qapp.processEvents()
    bar = view.verticalScrollBar()
    assert bar.maximum() == 0, f"short body scrolled {bar.maximum()} px"
    assert view.label.height() < view._scroll.viewport().height()


def test_long_body_scrolls(qapp):
    view = _view(qapp)
    view.setMarkdown("\n\n".join(f"line {index}" for index in range(200)))
    qapp.processEvents()
    qapp.processEvents()
    assert view.label.height() > view.height()
    assert view.verticalScrollBar().maximum() > 0


def test_label_height_follows_the_painted_ink(qapp):
    """The fixed height IS the painted content height (the engine measures it).

    Falsification: a plain-text hint for a rich body claimed 2844 px where
    the pane painted 1776 px, so the pane scrolled through pages of nothing.
    """
    view = _view(qapp, size=(400, 120))
    view.setMarkdown("\n\n".join(f"line {index} of the body text" for index in range(40)))
    qapp.processEvents()
    qapp.processEvents()
    image = view.label.grab().toImage()
    background = image.pixelColor(1, 1)
    ink_rows = [
        y
        for y in range(image.height())
        if any(image.pixelColor(x, y) != background for x in range(image.width()))
    ]
    assert ink_rows, "the body painted nothing"
    empty_below = view.label.height() - (max(ink_rows) + 1)
    # The band under the last ink row is what the last line reserves below its
    # own glyph box - leading plus descent - not a constant: a fixed 4 px was
    # FreeType's descent for this font, and DirectWrite leaves more of the line
    # below the ink (measured Windows 11 / PySide6 6.8: 11 px against the 9 px
    # the constant allowed). The falsification this guards (a 2844 px body
    # against 1776 px of ink) is a whole page, not two pixels.
    metrics = QFontMetricsF(_canvas(view)._rich.font())
    leading = max(0.0, metrics.height() - metrics.ascent() - metrics.descent())
    allowed = view.padding()[3] + metrics.descent() + leading + 1
    assert 0 <= empty_below <= allowed, (
        f"{empty_below} px of empty band below the last ink row "
        f"(the line reserves {allowed:.1f} px: padding + descent + leading)"
    )


# -- API surface --------------------------------------------------------


def test_text_size_in_pixels_is_not_converted_through_dpi(qapp):
    # A host that states pixel sizes cannot use point sizes: `setFontPointSize(12)` rendered 16 px on a 96 dpi screen
    # and every line of a migrated pane grew.
    view = _view(qapp)
    view.setText("body")
    view.setTextPixelSize(12)
    assert _pixel_size(_canvas(view)._rich.font()) == 12
    view.setTextPixelSize(15)
    assert _pixel_size(_canvas(view)._rich.font()) == 15


def test_a_size_set_before_the_content_still_reaches_the_body(qapp):
    """A Designer sets the size before the glue sets the text; the size must survive that order."""
    view = _view(qapp)
    view.setTextPixelSize(13)
    view.setText("body")
    assert _pixel_size(_canvas(view)._rich.font()) == 13


def test_host_call_surface_still_answers(qapp):
    """Every call a migrated `QTextEdit` host makes keeps working."""
    view = _view(qapp)
    view.setHtml("<p>html</p>")
    view.setPlainText("plain")
    view.setText("text")
    view.setMarkdown("# md")
    view.append("appended")
    assert "appended" in view.text()
    view.clear()
    assert view.text() == ""
    view.setReadOnly(True)
    view.setSizeAdjustPolicy(0)
    view.setLineWrapMode(0)
    view.setFontPointSize(10.0)
    view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    assert view.verticalScrollBar() is not None
    assert view.toPlainText() == ""
    assert view.text() == ""
    assert view.padding() == (10, 5, 10, 5)
    view.set_padding((4, 4, 4, 4))
    assert view.padding() == (4, 4, 4, 4)
    # The pane's plate is the pane's own (`SurfacePanel`): the body must not
    # paint a surface over it.
    assert view.label.panel_fill is False


def test_no_stylesheet(qapp):
    view = _view(qapp)
    assert view.styleSheet() == ""
    assert view.label.styleSheet() == ""
    try:
        view.setStyleSheet("color: red")
    except ValueError:
        pass
    else:  # pragma: no cover - the refusal is the contract
        raise AssertionError("a pane stylesheet must be refused")


# -- the pane's own face and right-click menu (owner, 2026-12-01) ----------


def test_markdown_converts_with_the_pane_font_not_qts_default(qapp):
    """`setMarkdown` bakes the conversion document's font into the HTML body style.

    With Qt's stock 9 pt the changelog body landed at 12 px while the system
    pane beside it was 16 px, so the two home panes disagreed even after both
    set the same body size through the right channel.
    """
    view = _view(qapp)
    view.setTextPixelSize(16)
    view.setMarkdown("# Heading\n\nbody text")
    html = _canvas(view)._rich.document().toHtml()
    assert "font-size:16px" in html, "the markdown body must be baked at the pane's 16 px"
    assert "font-size:12px" not in html, "a conversion at Qt's 9 pt default overrode the pane's own size"
    assert _pixel_size(_canvas(view)._rich.document().defaultFont()) == 16


def test_a_scale_change_moves_the_markdown_body(qapp):
    """Markdown is parsed in place, so changing the document font moves every body block."""
    from sli_ui_toolkit.managers import UiScale

    view = _view(qapp)
    view.setTextPixelSize(16)
    view.setMarkdown("body text")
    scale = UiScale.get_instance()
    before = scale.factor()
    try:
        scale.set_factor(1.5)
        qapp.processEvents()
        html = _canvas(view)._rich.document().toHtml()
        assert "font-size:24px" in html, "the baked markdown size did not follow the scale"
    finally:
        scale.set_factor(before)


def test_right_click_opens_the_pane_menu(qapp, monkeypatch):
    """Both home panes are `RichTextView`: a right-click on either body gets a themed menu."""
    from sli_ui_toolkit.ui.widgets.composite.context_menu import menu as menu_module

    seen: list[object] = []
    monkeypatch.setattr(menu_module.ContextMenu, "popup_at", lambda self, pos: seen.append(pos))
    view = _view(qapp)
    view.setText("selectable body")

    event = QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse,
        QPoint(10, 10),
        QPoint(210, 210),
        Qt.KeyboardModifier.NoModifier,
    )
    view.contextMenuEvent(event)

    assert len(seen) == 1, "the pane's own menu must open on a right-click"
    assert event.isAccepted()
    ids = [getattr(entry, "action_id", None) for entry in view.build_context_menu()[0]]
    assert ids == ["rich_text.copy", "rich_text.select_all", "rich_text.copy_all"]


def test_the_old_conversion_path_reproduces_the_report(qapp):
    """Control case: converting at Qt's 9 pt default pins the body at 12 px.

    This is the red side of the fix above - feeding `setHtml` the output of a
    default-font `setMarkdown` gives 12 px even when the pane asked for 16.
    """
    from PySide6.QtGui import QTextDocument

    view = _view(qapp)
    view.setTextPixelSize(16)
    temp = QTextDocument()
    temp.setMarkdown("# Heading\n\nbody text")
    view.setHtml(temp.toHtml())
    html = _canvas(view)._rich.document().toHtml()
    # The old path pins EACH body block at 9 pt = 12 px, overriding the pane's
    # own 16 px default - exactly the mismatch the owner saw between panes.
    assert '<span style=" font-size:9pt;">body text</span>' in html
    assert _pixel_size(_canvas(view)._rich.document().defaultFont()) == 16, (
        "the pane's own default is right - the inline block size is what overrides it"
    )


def test_the_pane_menu_entries_perform_the_copy_actions(qapp):
    """Select all + Copy, and Copy all, write the visible text to the clipboard."""
    from PySide6.QtGui import QGuiApplication

    view = _view(qapp)
    view.setText("first line\nsecond line")
    entries, on_triggered = view.build_context_menu()
    ids = [getattr(entry, "action_id", None) for entry in entries]

    on_triggered(ids[1], None)
    assert view.label.selectedText() == view.toPlainText()
    on_triggered(ids[0], None)
    assert QGuiApplication.clipboard().text() == view.toPlainText()
    assert view.label.selectedText() == "", "copy ends the selection gesture"

    on_triggered(ids[2], None)
    assert QGuiApplication.clipboard().text() == view.toPlainText()


def test_a_host_point_pin_follows_the_scale(qapp):
    """`setFontPointSize` states a DESIGN size; it is not a raw QFont override."""
    from sli_ui_toolkit.managers import UiScale

    view = _view(qapp)
    view.setFontPointSize(12.0)  # 12 pt = 16 px at 1.0
    view.setText("body")  # creates the rich surface
    before = _pixel_size(_canvas(view)._rich.document().defaultFont())
    scale = UiScale.get_instance()
    old = scale.factor()
    try:
        scale.set_factor(1.5)
        qapp.processEvents()
        after = _pixel_size(_canvas(view)._rich.document().defaultFont())
        assert before == 16
        assert after == 24, f"the point pin bypassed UiScale: {before} -> {after}"
    finally:
        scale.set_factor(old)
