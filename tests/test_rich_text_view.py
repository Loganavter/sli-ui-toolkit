"""`RichTextView` — the scrolling rich-text pane a host uses where it had a read-only `QTextEdit`.

Hosts kept stock editors for three panes: release notes (`setMarkdown`), a system panel (`setText`), a video panel
(`setFontPointSize` + `setText` with HTML). The calls are pinned here, plus the two properties that make it a *rich*
view rather than a label: drag selection/copy without a blinking insertion caret (it is read-only), and a body height
that follows the engine's painted content at the viewport width (so a short body never scrolls at all).
"""

from __future__ import annotations

import pytest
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


def test_set_markdown_retains_source_and_copy_as_markdown(qapp):
    from PySide6.QtGui import QGuiApplication

    md = "## Title {#title}\n\n- **one** — first.\n- **two** — second.\n"
    view = _view(qapp)
    view.setMarkdown(md)
    assert view.label.source_markdown() == md
    canvas = _canvas(view)
    text = view.toPlainText()
    start = text.index("one")
    canvas._doc_selection.set_range(start, start + len("one"))
    assert view.label.selected(as_source=True) == "**one**"

    clipboard = QGuiApplication.clipboard()
    clipboard.setText("<stale clipboard>")
    assert view.label.copy_selection_markdown(md) is True
    assert clipboard.text() == "**one**"
    assert view.label.hasSelectedText() is False


def test_markdown_append_updates_source_and_invalidates_copy_map(qapp):
    md = "# One\n\nFirst **bold** line.\n"
    view = _view(qapp)
    view.setMarkdown(md)
    canvas = _canvas(view)
    text = view.toPlainText()
    start = text.index("bold")
    canvas._doc_selection.set_range(start, start + len("bold"))
    assert view.label.selected(as_source=True) == "**bold**"
    assert canvas._source_index is not None

    view.append("Appended **new** line.")
    new_source = md + "\n\nAppended **new** line."
    assert view.label.source_markdown() == new_source
    assert canvas._source_index is None
    text = view.toPlainText()
    start = text.index("new")
    canvas._doc_selection.set_range(start, start + len("new"))
    assert view.label.selected(as_source=True) == "**new**"
    assert view.label.selected_markdown(md) == "new"


def test_markdown_source_clears_on_html_and_plain(qapp):
    md = "# md\n\nbody **bold**\n"
    view = _view(qapp)
    view.setMarkdown(md)
    assert view.label.source_markdown() == md
    view.setHtml("<p>html <b>bold</b></p>")
    assert view.label.source_markdown() == ""
    canvas = _canvas(view)
    text = view.toPlainText()
    start = text.index("bold")
    canvas._doc_selection.set_range(start, start + len("bold"))
    assert view.label.selected(as_source=True) == "bold"

    view.setMarkdown(md)
    view.setPlainText("plain text")
    assert view.label.source_markdown() == ""
    text = view.toPlainText()
    start = text.index("text")
    canvas._doc_selection.set_range(start, start + len("text"))
    assert view.label.selected(as_source=True) == "text"


def test_html_passes_through(qapp):
    view = _view(qapp)
    view.setHtml("<p><b>bold</b> and <i>italic</i></p>")
    assert "bold" in view.toPlainText()
    assert "<" not in view.toPlainText()


def test_html_styling_survives_as_rich_text(qapp):
    """HTML is adapted into the engine's blocks, not shown as tags or flattened to plain: bold, italic and inline
    colour all survive. Pinned on the blocks the adapter produced, which is what the painter consumes."""
    from sli_ui_toolkit.ui.widgets.text.engine.markdown import InlineKind, ParagraphBlock

    view = _view(qapp)
    view.setHtml('<p><b>bold</b> and <i>italic</i> <span style="color:#ff0000">red</span></p>')
    qapp.processEvents()

    blocks = _canvas(view)._document_blocks
    assert blocks and isinstance(blocks[0], ParagraphBlock), blocks
    kinds = {span.kind for span in blocks[0].spans}
    texts = "".join(span.text for span in blocks[0].spans)
    assert InlineKind.BOLD in kinds and InlineKind.ITALIC in kinds, kinds
    assert "bold" in texts and "italic" in texts and "red" in texts, texts
    red = [span for span in blocks[0].spans if "red" in span.text]
    assert red and red[0].color == "#ff0000", [span.color for span in blocks[0].spans]


def test_html_inline_color_normalizes_hex_rgb_and_font_color(qapp):
    from sli_ui_toolkit.ui.widgets.text.engine.html_blocks import parse_html_blocks
    from sli_ui_toolkit.ui.widgets.text.engine.markdown import ParagraphBlock

    parsed = parse_html_blocks(
        '<p><span style="color:#abc">hex3</span> '
        '<span style="color:rgba(255, 0, 0, 0.5)">half</span> '
        '<font color="purple">named</font> '
        '<span style="color:not-a-colour">plain</span></p>'
    )
    assert parsed and isinstance(parsed[0], ParagraphBlock), parsed
    spans = parsed[0].spans
    colours = {span.text.strip(): span.color for span in spans}
    assert colours["hex3"] == "#aabbcc", colours
    assert colours["half"] == "#80ff0000", colours
    assert colours["named"] == "purple", colours
    assert colours["plain"] is None, colours


def test_html_inline_color_is_painted(qapp):
    from PySide6.QtGui import QColor
    from sli_ui_toolkit.ui.widgets.text.engine.layout.text_layout import styles_from_spans
    from sli_ui_toolkit.ui.widgets.text.engine.html_blocks import parse_html_blocks
    from sli_ui_toolkit.ui.widgets.text.engine.markdown import ParagraphBlock

    blocks = parse_html_blocks('<p><span style="color:#ff0000">red</span> tail</p>')
    assert isinstance(blocks[0], ParagraphBlock)
    styles, _roles = styles_from_spans(blocks[0].spans)
    assert styles[0].color == "#ff0000" and styles[-1].color is None

    view = _view(qapp)
    view.setHtml('<p><span style="color:#ff0000">red</span> tail</p>')
    qapp.processEvents()
    image = _canvas(view).grab().toImage()
    red_pixels = sum(
        1
        for y in range(image.height())
        for x in range(image.width())
        if (c := image.pixelColor(x, y)).red() > 180 and c.green() < 90 and c.blue() < 90
    )
    assert red_pixels > 0, "the inline colour was not painted by the document engine"


def test_plain_text_reads_through_the_markup(qapp):
    # A structural dumper (and the host's own glue) asks for plain text; returning the stored HTML made a migrated pane
    # report its whole markup as content.
    view = _view(qapp)
    view.setHtml("<p><b>bold</b></p><p>second</p>")
    plain = view.toPlainText()
    assert "<" not in plain
    assert "bold" in plain and "second" in plain
    assert view.text() == plain


# -- selection (read-only: no insertion caret) -------------------------


def test_read_only_click_focuses_without_a_blinking_caret(qapp):
    """A read-only pane selects and copies, but paints no insertion caret.

    Industry-standard read-only text (browser pages, PDF/text viewers): a click
    focuses the pane for selection/copy, not editing. The old document caret
    timer and pixels are gone; edit/code mode keeps its own caret.
    """
    view = _view(qapp)
    view.setText("alpha beta gamma delta")
    qapp.processEvents()
    canvas = _canvas(view)
    canvas.setFocus()
    left, top, _right, _bottom = view.padding()
    canvas.mousePressEvent(_mouse(QEvent.Type.MouseButtonPress, QPoint(left + 3, top + 8),
                                  button=Qt.MouseButton.LeftButton, buttons=Qt.MouseButton.LeftButton))
    canvas.mouseReleaseEvent(_mouse(QEvent.Type.MouseButtonRelease, QPoint(left + 3, top + 8),
                                    button=Qt.MouseButton.LeftButton, buttons=Qt.MouseButton.NoButton))
    qapp.processEvents()
    assert canvas.hasFocus()
    assert not canvas._caret_blink.isActive(), "a read-only pane must not run the caret blink timer"

    on = canvas.grab().toImage()
    canvas._toggle_caret_blink()
    qapp.processEvents()
    off = canvas.grab().toImage()
    assert on == off, "a read-only document must not paint insertion caret pixels"
    canvas.clearFocus()
    qapp.processEvents()
    assert not canvas._caret_blink.isActive()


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
    point = QPoint(left + 3, top + 8)
    canvas.mousePressEvent(_mouse(QEvent.Type.MouseButtonPress, point,
                                  button=Qt.MouseButton.LeftButton, buttons=Qt.MouseButton.LeftButton))
    canvas.mouseReleaseEvent(_mouse(QEvent.Type.MouseButtonRelease, point,
                                    button=Qt.MouseButton.LeftButton, buttons=Qt.MouseButton.NoButton))
    canvas.mouseDoubleClickEvent(
        _mouse(
            QEvent.Type.MouseButtonDblClick,
            point,
            button=Qt.MouseButton.LeftButton,
            buttons=Qt.MouseButton.LeftButton,
        )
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
    from sli_ui_toolkit.ui.widgets.text.engine.layout.constants import BLOCK_SPACING

    metrics = QFontMetricsF(_canvas(view)._font)
    # QTextLayout's line box is lineSpacing = height + leading; the old
    # height - ascent - descent formula dropped the separator's leading on
    # hosts whose metrics carry it separately (Windows fallback engine: 2 px).
    leading = max(0.0, metrics.leading())
    # The block layout's height includes the trailing block spacing after the
    # last block (the same spacing that separates blocks above it).
    allowed = view.padding()[3] + metrics.descent() + leading + 2 + BLOCK_SPACING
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
    assert _canvas(view)._body_pixel_size == 12
    view.setTextPixelSize(15)
    assert _canvas(view)._body_pixel_size == 15


def test_a_size_set_before_the_content_still_reaches_the_body(qapp):
    """A Designer sets the size before the glue sets the text; the size must survive that order."""
    view = _view(qapp)
    view.setTextPixelSize(13)
    view.setText("body")
    assert _canvas(view)._body_pixel_size == 13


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


def test_markdown_renders_at_the_pane_font_not_qts_default(qapp):
    """`setMarkdown` lays out with the pane's own size, never a conversion default.

    The retired path converted markdown through a temporary document at Qt's
    stock 9 pt, so the changelog body landed at 12 px while the system pane
    beside it was 16 px. Blocks carry no baked size: the body pixel size the
    pane stated is what layout uses.
    """
    view = _view(qapp)
    view.setTextPixelSize(16)
    view.setMarkdown("# Heading\n\nbody text")
    assert _canvas(view)._body_pixel_size == 16, "the markdown body must lay out at the pane's 16 px"
    assert _canvas(view)._document_blocks, "markdown must land as engine blocks"
    assert "Heading" in view.toPlainText() and "body" in view.toPlainText()


def test_a_scale_change_moves_the_markdown_body(qapp):
    """Blocks carry no baked size, so changing the document font moves every body block."""
    from sli_ui_toolkit.managers import UiScale

    view = _view(qapp)
    view.setTextPixelSize(16)
    view.setMarkdown("body text")
    scale = UiScale.get_instance()
    before = scale.factor()
    try:
        scale.set_factor(1.5)
        qapp.processEvents()
        assert _canvas(view)._body_pixel_size == 24, "the body size did not follow the scale"
    finally:
        scale.set_factor(before)


def test_a_scaled_body_is_laid_out_at_its_resolved_size_once(qapp):
    """A resolved body px is painted as-is, not pushed through UiScale a second time."""
    from PySide6.QtGui import QFont

    from sli_ui_toolkit.managers import UiScale

    view = _view(qapp)
    view.setTextPixelSize(16)
    view.setMarkdown("body text")
    scale = UiScale.get_instance()
    before = scale.factor()
    try:
        scale.set_factor(1.5)
        qapp.processEvents()
        engine = _canvas(view)
        assert engine._body_pixel_size == 24
        fragment = engine._document_layout.text_fragments[0]
        laid_out = QFont(fragment.layout.font()).pixelSize()
        assert laid_out == 24, (
            f"the stored 24 px body was laid out at {laid_out} px (scaled a second time)"
        )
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
    view.setText("body")
    before = _canvas(view)._body_pixel_size
    scale = UiScale.get_instance()
    old = scale.factor()
    try:
        scale.set_factor(1.5)
        qapp.processEvents()
        after = _canvas(view)._body_pixel_size
        assert before == 16
        assert after == 24, f"the point pin bypassed UiScale: {before} -> {after}"
    finally:
        scale.set_factor(old)


# -- markdown / Text parity, layout-only source cache, append invalidation --

PARITY_CORPUS = (
    (
        "heading",
        "# Heading {#heading}\n\n"
        "A **bold** paragraph with *italic* text and `code`.\n",
    ),
    (
        "table",
        "| Name | Value |\n"
        "|:--|--:|\n"
        "| `alpha` | **bold** |\n"
        "| short | note |\n",
    ),
    (
        "list",
        "- **one** — first.\n"
        "- [x] done\n"
        "  - nested\n\n"
        "3. ordered\n"
        "4. next\n",
    ),
    ("code", "```python\nprint('hello')\n```\n"),
    (
        "link",
        "See [docs](https://example.invalid) and autolink https://example.org/path.\n",
    ),
    (
        "figure",
        ":::figure{side=right width=240}\n"
        "![Alt](assets/a.png)\n"
        "Caption with *emphasis*\n"
        ":::\n",
    ),
    (
        "inline_html",
        'Inline <b>bold</b>, <i>italic</i> and <span style="color:#ff0000">red</span> tail.\n',
    ),
    (
        "crlf",
        "# CRLF {#crlf}\r\n\r\n"
        "- **one** — first.\r\n"
        "- **two** — second.\r\n\r\n"
        "| A | B |\r\n"
        "|---|---|\r\n"
        "| `x` | **y** |\r\n",
    ),
)

_GEOMETRY_BUILDERS = (
    "inline_geometry",
    "trim_geometry",
    "segment_from_chars",
    "code_source",
    "image_source",
    "list_item_source",
    "list_marker_chars",
    "cell_bounds",
)


def _geometry_counters(monkeypatch) -> dict[str, int]:
    from sli_ui_toolkit.ui.widgets.text.engine import mdit_blocks

    counts = {name: 0 for name in _GEOMETRY_BUILDERS}
    for name in _GEOMETRY_BUILDERS:
        real = getattr(mdit_blocks, name)

        def counted(*args, __real=real, __name=name, **kwargs):
            counts[__name] += 1
            return __real(*args, **kwargs)

        monkeypatch.setattr(mdit_blocks, name, counted)
    return counts


def _parity_pair(markdown: str, width: int = 520):
    from PySide6.QtWidgets import QApplication

    from sli_ui_toolkit.widgets import RichTextView, Text

    pane = RichTextView(padding=(8, 8, 8, 8))
    pane.resize(width, 480)
    pane.show()
    QApplication.processEvents()
    pane.setMarkdown(markdown)
    QApplication.processEvents()
    pane_engine = pane.label.canvas()
    assert pane_engine is not None

    reference = Text(markdown, mode="rich")
    reference.resize(pane_engine.width(), pane_engine.height())
    reference.show()
    QApplication.processEvents()
    reference.resize(pane_engine.width(), pane_engine.height())
    QApplication.processEvents()
    ref_engine = reference.canvas()
    assert ref_engine is not None
    return pane, pane_engine, reference, ref_engine


def _layout_signature(layout):
    fragments = tuple(
        (
            round(fragment.rect.x(), 3),
            round(fragment.rect.y(), 3),
            round(fragment.rect.width(), 3),
            round(fragment.rect.height(), 3),
            fragment.global_start,
            fragment.global_end,
            fragment.code,
            fragment.code_language,
            tuple(
                (
                    round(link.rect.x(), 3),
                    round(link.rect.y(), 3),
                    round(link.rect.width(), 3),
                    round(link.rect.height(), 3),
                    link.href,
                )
                for link in fragment.links
            ),
        )
        for fragment in layout.text_fragments
    )
    pixmaps = tuple(
        (
            round(pixmap.rect.x(), 3),
            round(pixmap.rect.y(), 3),
            round(pixmap.rect.width(), 3),
            round(pixmap.rect.height(), 3),
            pixmap.alt,
            pixmap.source_path,
        )
        for pixmap in layout.pixmaps
    )
    anchors = tuple(
        (name, round(y, 3)) for name, y in sorted(layout.anchors.items())
    )
    return (round(layout.width, 3), round(layout.height, 3), fragments, pixmaps, anchors)


def _render_engine(engine):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QColor, QImage, QRegion
    from PySide6.QtWidgets import QWidget

    image = QImage(engine.size(), QImage.Format.Format_ARGB32)
    image.fill(QColor("#ffffff"))
    engine.render(image, QPoint(0, 0), QRegion(), QWidget.RenderFlag.DrawChildren)
    return image


def _engine_pixels_equal(a, b) -> bool:
    from PySide6.QtGui import QImage

    assert a.size() == b.size()
    fmt = QImage.Format.Format_ARGB32
    a = a.convertToFormat(fmt)
    b = b.convertToFormat(fmt)
    return bytes(a.constBits()) == bytes(b.constBits())


def _select_in_label(label, needle: str, *, length: int | None = None):
    from sli_ui_toolkit.widgets import Text

    assert isinstance(label, Text)
    canvas = label.canvas()
    assert canvas is not None
    text = label.plain_text()
    start = text.index(needle)
    end = start + (len(needle) if length is None else length)
    canvas._doc_selection.set_range(start, end)
    return start, end


@pytest.mark.parametrize(
    ("name", "markdown"),
    PARITY_CORPUS,
    ids=[name for name, _markdown in PARITY_CORPUS],
)
def test_rich_text_view_set_markdown_matches_text_rich_geometry_and_pixels(
    qapp, name, markdown
):
    for width in (360, 560):
        pane, pane_engine, reference, ref_engine = _parity_pair(markdown, width)
        try:
            pane_index = pane_engine._document_index
            ref_index = ref_engine._document_index
            assert pane_index is not None and ref_index is not None
            assert pane_index.text == ref_index.text
            assert pane_index.styles == ref_index.styles
            assert pane_index.roles == ref_index.roles
            assert pane.label.plain_text() == reference.plain_text()
            assert pane.label.source_markdown() == markdown
            assert reference.source_markdown() == markdown

            pane_layout = pane_engine._document_layout
            ref_layout = ref_engine._document_layout
            assert _layout_signature(pane_layout) == _layout_signature(ref_layout)
            for anchor in pane_layout.anchors:
                assert pane.label.anchor_y(anchor) == reference.anchor_y(anchor)

            if width == 360:
                assert _engine_pixels_equal(
                    _render_engine(pane_engine), _render_engine(ref_engine)
                )
                pane.label.select_all_text()
                pane_source = pane.label.selected(as_source=True)
                assert pane_source == pane.label.selected_markdown(markdown)
                reference.select_all_text()
                assert pane_source == reference.selected(as_source=True)
        finally:
            pane.close()
            pane.deleteLater()
            reference.close()
            reference.deleteLater()
            qapp.processEvents()


def test_rich_text_view_scale_font_theme_keep_anchors_and_source_cache(
    qapp, monkeypatch
):
    from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT
    from sli_ui_toolkit.managers import UiFont, UiScale
    from sli_ui_toolkit.theme import ThemeManager
    from sli_ui_toolkit.ui.widgets.text.engine import canvas as canvas_module

    filler = " ".join(["filler"] * 28)
    md = (
        "Intro paragraph that wraps across the measure.\n\n"
        "## One {#one}\n\n"
        f"{filler}\n\n"
        "## Two {#two}\n\n"
        "Body with **bold** tail.\n"
    )
    counts = _geometry_counters(monkeypatch)
    parses: list[bool] = []
    real_parse = canvas_module.parse_markdown_blocks

    def counted_parse(markdown, *args, **kwargs):
        parses.append(bool(kwargs.get("with_sources", True)))
        return real_parse(markdown, *args, **kwargs)

    monkeypatch.setattr(canvas_module, "parse_markdown_blocks", counted_parse)

    manager = ThemeManager.get_instance()
    manager.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    scale = UiScale.get_instance()
    font = UiFont.get_instance()
    old_scale = scale.factor()
    old_family = font.family()
    pane = _view(qapp, size=(420, 360))
    try:
        pane.setMarkdown(md)
        qapp.processEvents()
        engine = _canvas(pane)
        assert parses == [False]
        assert counts == {name: 0 for name in _GEOMETRY_BUILDERS}, counts
        anchors = engine._document_layout.anchors
        assert list(anchors) == ["one", "two"]
        assert anchors["one"] < anchors["two"]

        _select_in_label(pane.label, "bold")
        assert pane.label.selected(as_source=True) == "**bold**"
        assert parses == [False, True]
        assert sum(counts.values()) > 0
        cached = engine._source_index
        assert cached is not None
        key = engine._source_index_key
        geometry_snapshot = dict(counts)
        parse_snapshot = list(parses)
        selection_range = engine._doc_selection.range()
        assert selection_range is not None

        pane.resize(620, 420)
        qapp.processEvents()
        pane.set_padding((6, 4, 6, 4))
        qapp.processEvents()
        scale.set_factor(old_scale * 1.5)
        qapp.processEvents()
        font.set_family("monospace" if old_family != "monospace" else "sans-serif")
        qapp.processEvents()
        manager.set_theme("dark", qapp, await_ripples=False)
        qapp.processEvents()

        layout = engine._document_layout
        one_y = pane.label.anchor_y("one")
        two_y = pane.label.anchor_y("two")
        assert one_y is not None and two_y is not None
        assert 0 < one_y < two_y
        assert list(layout.anchors) == ["one", "two"]
        inset_top = engine._doc_inset[1]
        assert one_y == max(0, int(round(layout.anchors["one"]))) + inset_top
        assert two_y == max(0, int(round(layout.anchors["two"]))) + inset_top

        assert counts == geometry_snapshot
        assert parses == parse_snapshot
        assert engine._source_index is cached
        assert engine._source_index_key == key
        assert engine._doc_selection.range() == selection_range
        assert pane.label.selected(as_source=True) == "**bold**"
        assert engine._source_index is cached
    finally:
        scale.set_factor(old_scale)
        font.set_family(old_family)
        manager.set_theme("light", qapp, await_ripples=False)
        qapp.processEvents()
        pane.close()
        pane.deleteLater()
        qapp.processEvents()


def test_rich_text_view_append_markdown_invalidates_old_source_and_copy(qapp):
    md = "# One\n\nFirst **bold** line.\n"
    pane = _view(qapp)
    try:
        pane.setMarkdown(md)
        qapp.processEvents()
        engine = _canvas(pane)
        _select_in_label(pane.label, "bold")
        assert pane.label.selected(as_source=True) == "**bold**"
        old_cache = engine._source_index
        assert old_cache is not None

        appended = "Appended **new** line."
        pane.append(appended)
        qapp.processEvents()
        new_source = md + "\n\n" + appended
        assert pane.label.source_markdown() == new_source
        assert engine._source_index is None
        assert "new" in pane.toPlainText()
        assert "**new**" not in pane.toPlainText()

        _select_in_label(pane.label, "new")
        assert pane.label.selected_markdown(md) == "new"
        assert pane.label.selected(as_source=True) == "**new**"
        assert engine._source_index is not None
        assert engine._source_index is not old_cache

        _select_in_label(pane.label, "bold")
        assert pane.label.selected(as_source=True) == "**bold**"
    finally:
        pane.close()
        pane.deleteLater()
        qapp.processEvents()
