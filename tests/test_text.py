"""Text (P1 plain mode): Label parity, config, modes, selection, elide, marquee."""

from __future__ import annotations

import inspect

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QKeyEvent, QMouseEvent, QPalette
from PySide6.QtWidgets import QApplication

from sli_ui_toolkit.ui.widgets.atomic.label_context_menu import build_label_menu
from sli_ui_toolkit.ui.widgets.atomic.text_labels import (
    LabelVariantSpec,
    get_label_variant,
    register_label_variant,
)
from sli_ui_toolkit.widgets import Text, TextConfig
from sli_ui_toolkit.ui.widgets.atomic.text_labels import Label  # internal: documented Label exception (queue task-text-unification-retirement-2026-10-21)

from sli_ui_toolkit.ui.widgets.text.plain import wrapped_line_count
from sli_ui_toolkit.ui.widgets.text.variants import (
    get_text_variant,
    register_text_variant,
)

_WHITE = QColor(255, 255, 255)


def _grab(widget) -> QImage:
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(_WHITE)
    widget.render(image)
    return image


def _pixel_diff(a: QImage, b: QImage) -> int:
    assert a.size() == b.size()
    return sum(
        1
        for x in range(a.width())
        for y in range(a.height())
        if a.pixelColor(x, y) != b.pixelColor(x, y)
    )


def _mouse(kind, pos: QPointF, buttons=Qt.MouseButton.LeftButton, mods=Qt.KeyboardModifier.NoModifier):
    return QMouseEvent(
        kind,
        pos,
        pos,
        Qt.MouseButton.LeftButton,
        buttons,
        mods,
    )


def _press(widget, x: float, y: float = 10) -> None:
    QApplication.sendEvent(
        widget, _mouse(QEvent.Type.MouseButtonPress, QPointF(x, y))
    )


def _drag(widget, x: float, y: float = 10) -> None:
    QApplication.sendEvent(
        widget,
        _mouse(QEvent.Type.MouseMove, QPointF(x, y)),
    )


def _release(widget, x: float, y: float = 10) -> None:
    QApplication.sendEvent(
        widget,
        _mouse(QEvent.Type.MouseButtonRelease, QPointF(x, y)),
    )


def _key(widget, key: Qt.Key, mods=Qt.KeyboardModifier.NoModifier) -> None:
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, key, mods))


@pytest.mark.parametrize(
    ("text", "kwargs"),
    [
        ("Hello world", {}),
        ("A&B mnemonic", {}),
        ("two\nlines", {}),
        ("caption", {"variant": "caption", "bold": True}),
        ("right", {"alignment": Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter}),
        ("long text wraps here for sure", {"word_wrap": True}),
        ("compact elided label text is long", {"variant": "compact"}),
        ("italic underline", {"italic": True, "underline": True, "pixel_size": 18}),
    ],
)
def test_plain_text_pixels_match_label(qapp, text, kwargs):
    width, height = 220, 60
    label = Label(text, **kwargs)
    label.resize(width, height)
    label.show()
    widget = Text(text, mode="plain", **kwargs)
    widget.resize(width, height)
    widget.show()
    QApplication.processEvents()
    assert _pixel_diff(_grab(label), _grab(widget)) == 0
    label.close()
    widget.close()


@pytest.mark.parametrize(
    ("text", "kwargs", "width"),
    [
        ("Hello world", {}, 220),
        ("long text wraps here for sure", {"word_wrap": True}, 200),
        ("long text wraps here for sure", {"word_wrap": True}, 60),
        ("a b", {"word_wrap": True}, 40),
        ("compact elided label text is long", {"variant": "compact"}, 120),
    ],
)
def test_size_metrics_match_label(qapp, text, kwargs, width):
    label = Label(text, **kwargs)
    widget = Text(text, **kwargs)
    assert widget.minimumSizeHint().toTuple() == label.minimumSizeHint().toTuple()
    assert widget.hasHeightForWidth() == label.hasHeightForWidth()
    assert widget.heightForWidth(width) == label.heightForWidth(width)
    if not kwargs.get("word_wrap"):
        assert widget.sizeHint().toTuple() == label.sizeHint().toTuple()


def test_typography_and_policy_match_label(qapp):
    kwargs = {"variant": "group-title", "pixel_size": 15, "italic": True}
    label = Label("Typography", **kwargs)
    widget = Text("Typography", **kwargs)
    assert widget.font().pixelSize() == label.font().pixelSize() == 15
    assert widget.font().bold() == label.font().bold()
    assert widget.font().italic() is True
    assert widget.sizePolicy().horizontalPolicy() == label.sizePolicy().horizontalPolicy()
    assert widget.sizePolicy().verticalPolicy() == label.sizePolicy().verticalPolicy()
    assert widget.palette().color(widget.foregroundRole()) == label.palette().color(
        label.foregroundRole()
    )


def test_explicit_color_applies_like_label(qapp):
    color = QColor(12, 200, 90)
    label = Label("Color", color=color)
    widget = Text("Color", color=color)
    assert widget.palette().color(widget.foregroundRole()) == color
    assert label.palette().color(label.foregroundRole()) == color


def test_shared_variant_registry_resolves_for_both_widgets(qapp):
    name = "text-p1-shared"
    register_text_variant(LabelVariantSpec(name, pixel_size=21, bold=True, minimum_width=33))
    try:
        assert get_text_variant(name) == get_label_variant(name)
        widget = Text("shared", variant=name)
        label = Label("shared", variant=name)
        assert widget.font().pixelSize() == label.font().pixelSize() == 21
        assert widget.minimumSizeHint().width() == 33
    finally:
        from sli_ui_toolkit.ui.widgets.atomic import text_labels

        text_labels.LABEL_VARIANTS.pop(name, None)


def test_register_label_variant_is_visible_to_text(qapp):
    name = "text-p1-from-label"
    register_label_variant(LabelVariantSpec(name, pixel_size=27))
    try:
        assert Text("x", variant=name).font().pixelSize() == 27
    finally:
        from sli_ui_toolkit.ui.widgets.atomic import text_labels

        text_labels.LABEL_VARIANTS.pop(name, None)


def test_config_is_equivalent_to_kwargs(qapp):
    config = TextConfig(
        text="from config",
        variant="caption",
        pixel_size=17,
        bold=True,
        word_wrap=True,
        selectable=True,
    )
    via_config = Text(config=config)
    via_kwargs = Text(
        "from config",
        variant="caption",
        pixel_size=17,
        bold=True,
        word_wrap=True,
        selectable=True,
    )
    assert via_config.text() == via_kwargs.text() == "from config"
    assert via_config.font() == via_kwargs.font()
    assert via_config.wordWrap() and via_kwargs.wordWrap()
    assert via_config.isSelectable() and via_kwargs.isSelectable()


def test_config_to_kwargs_covers_constructor_signature():
    params = set(inspect.signature(Text.__init__).parameters) - {"self", "parent", "config"}
    assert set(TextConfig().to_kwargs()) == params


def test_config_is_frozen():
    config = TextConfig(text="x")
    with pytest.raises(AttributeError):
        config.text = "y"  # type: ignore[misc]


@pytest.mark.parametrize("mode", ["rich", "code"])
def test_engine_modes_construct_and_report_mode(qapp, mode):
    assert Text("body", mode=mode).mode() == mode
    assert Text(config=TextConfig(text="body", mode=mode)).mode() == mode


def test_unknown_mode_is_rejected(qapp):
    with pytest.raises(ValueError, match="unknown Text mode"):
        Text("body", mode="markdown")
    with pytest.raises(ValueError, match='expected "plain", "rich" or "code"'):
        Text("body", mode="document")


def test_text_is_exported_from_widgets_package():
    import sli_ui_toolkit.widgets as widgets

    assert widgets.Text is Text
    assert widgets.TextConfig is TextConfig
    assert {"Text", "TextConfig"} <= set(widgets.__all__)


def test_elide_truncates_display_but_keeps_original(qapp):
    text = "a fairly long caption that cannot fit"
    widget = Text(text, elide=True)
    widget.resize(90, 24)
    widget.show()
    QApplication.processEvents()
    assert widget.text() != text
    assert widget.text().endswith("…")
    assert widget.get_original_text() == text
    assert widget.selectedText() == ""


def test_no_elide_keeps_full_text(qapp):
    text = "a fairly long caption that cannot fit"
    widget = Text(text)
    widget.resize(90, 24)
    widget.show()
    QApplication.processEvents()
    assert widget.text() == text


def test_elided_width_for_is_the_exact_floor_for_an_elided_form(qapp):
    text = "A long label that has to elide into a shorter visible form"
    widget = Text(text, elide=True)
    widget.resize(400, 24)
    widget.show()
    QApplication.processEvents()
    sample = text[:3] + "…"
    width = widget.elided_width_for(sample)
    assert width > 0
    widget.resize(width, 24)
    QApplication.processEvents()
    assert widget.text() == sample
    assert widget.elided_width_for("") == 0
    full = widget.elided_width_for(text)
    widget.resize(full, 24)
    QApplication.processEvents()
    assert widget.text() == text


def test_marquee_keeps_full_text_and_drives_a_timer(qapp):
    text = "marquee text that overflows the box"
    widget = Text(text, marquee=True)
    widget.resize(80, 24)
    widget.show()
    QApplication.processEvents()
    assert widget.marquee() is True
    assert widget.text() == text
    driver = getattr(widget, "_marquee_driver", None)
    assert driver is not None
    widget.hide()


def test_marquee_off_has_no_driver(qapp):
    widget = Text("marquee text that overflows the box")
    widget.resize(80, 24)
    widget.show()
    QApplication.processEvents()
    assert widget.marquee() is False
    assert getattr(widget, "_marquee_driver", None) is None


def test_mouse_drag_selects_the_dragged_range(qapp):
    widget = Text("hello world", selectable=True)
    widget.resize(260, 30)
    widget.show()
    QApplication.processEvents()
    x0 = widget.contentsRect().x() + 2
    layout = widget._layout(widget.contentsRect().width())
    end_x = layout.lineAt(0).cursorToX(6)[0]
    _press(widget, x0)
    _drag(widget, end_x)
    _release(widget, end_x)
    assert widget.selectedText() == "hello "


def test_click_without_drag_selects_nothing(qapp):
    widget = Text("hello world", selectable=True)
    widget.resize(260, 30)
    widget.show()
    QApplication.processEvents()
    _press(widget, 40)
    _release(widget, 40)
    assert widget.hasSelectedText() is False
    assert widget.selectedText() == ""


def test_double_click_selects_word(qapp):
    widget = Text("hello world", selectable=True)
    widget.resize(260, 30)
    widget.show()
    QApplication.processEvents()
    layout = widget._layout(widget.contentsRect().width())
    inside_world = layout.lineAt(0).cursorToX(8)[0]
    QApplication.sendEvent(
        widget,
        _mouse(QEvent.Type.MouseButtonDblClick, QPointF(inside_world, 10)),
    )
    assert widget.selectedText() == "world"


def test_select_all_and_copy_shortcuts(qapp):
    widget = Text("copy me", selectable=True)
    widget.resize(200, 30)
    widget.show()
    QApplication.processEvents()
    QGuiApplication.clipboard().setText("")
    _key(widget, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert widget.selectedText() == "copy me"
    _key(widget, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert QGuiApplication.clipboard().text() == "copy me"


def test_non_selectable_ignores_mouse_selection(qapp):
    widget = Text("hello world")
    widget.resize(260, 30)
    widget.show()
    QApplication.processEvents()
    _press(widget, 5)
    _drag(widget, 80)
    _release(widget, 80)
    assert widget.hasSelectedText() is False


def test_selection_is_painted_and_changes_pixels(qapp):
    widget = Text("highlight this", selectable=True)
    widget.resize(260, 30)
    widget.show()
    QApplication.processEvents()
    plain = _grab(widget)
    widget.selectAll()
    selected = _grab(widget)
    assert _pixel_diff(plain, selected) > 0
    highlight = widget.palette().color(QPalette.ColorRole.Highlight)
    assert any(
        selected.pixelColor(x, y) == highlight
        for x in range(selected.width())
        for y in range(selected.height())
    )


def test_selection_changed_signal_fires_only_on_change(qapp):
    widget = Text("signal", selectable=True)
    emitted: list[bool] = []
    widget.selectionChanged.connect(lambda: emitted.append(True))
    widget.selectAll()
    widget.selectAll()
    assert len(emitted) == 1


def test_set_selection_matches_qlabel_semantics(qapp):
    label = Label("set selection", selectable=True)
    widget = Text("set selection", selectable=True)
    for target in (label, widget):
        target.setSelection(4, 9)
    assert widget.selectedText() == label.selectedText() == "selection"
    widget.setSelection(-1, 3)
    assert widget.hasSelectedText() is False


def test_selection_feeds_build_label_menu(qapp):
    widget = Text("copy menu", selectable=True)
    entries, _callback = build_label_menu(widget)  # type: ignore[arg-type]
    copy_entry = entries[0]
    assert copy_entry.enabled is False
    widget.selectAll()
    entries, _callback = build_label_menu(widget)  # type: ignore[arg-type]
    assert entries[0].enabled is True


def test_set_text_clears_selection(qapp):
    widget = Text("before", selectable=True)
    widget.selectAll()
    widget.setText("after")
    assert widget.hasSelectedText() is False
    assert widget.text() == "after"


def test_context_menu_opens_only_for_selectable_text(qapp, monkeypatch):
    from PySide6.QtGui import QContextMenuEvent

    from sli_ui_toolkit.ui.widgets.text import text as text_module

    opened: list[object] = []
    monkeypatch.setattr(
        text_module,
        "open_label_context_menu",
        lambda widget, pos: opened.append(widget),
    )
    event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPointF(5, 5).toPoint())

    selectable = Text("menu me", selectable=True)
    QApplication.sendEvent(selectable, event)
    assert opened == [selectable]

    plain = Text("menu me")
    QApplication.sendEvent(plain, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPointF(5, 5).toPoint()))
    assert opened == [selectable]


def test_hover_cursor_is_ibeam_only_over_glyphs(qapp):
    """Plain mode follows the glyph-hit rule: I-beam over characters, Arrow
    over the empty widget space to their right.

    Falsification: the pre-change ``setSelectable`` sets I-beam widget-wide,
    so the empty-space assertion fails on the old code.
    """
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest

    widget = Text("hello", selectable=True)
    widget.resize(260, 30)
    widget.show()
    QApplication.processEvents()
    x0 = widget.contentsRect().x()
    y = widget.contentsRect().height() // 2
    QTest.mouseMove(widget, pos=QPoint(x0 + 3, y))
    QApplication.processEvents()
    assert widget.cursor().shape() == Qt.CursorShape.IBeamCursor
    QTest.mouseMove(widget, pos=QPoint(240, y))
    QApplication.processEvents()
    assert widget.cursor().shape() == Qt.CursorShape.ArrowCursor


def test_plain_glyph_hit_rule_bounds():
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QFont

    from sli_ui_toolkit.ui.widgets.text.plain import build_layout, hit_glyph

    font = QFont()
    layout = build_layout("ab\ncd", font, 400, False, Qt.AlignmentFlag.AlignLeft)
    first = layout.lineAt(0)
    assert hit_glyph(layout, QPointF(first.x() + 1, first.y() + 1)) is True
    assert hit_glyph(layout, QPointF(first.x() + first.naturalTextWidth() + 50, first.y() + 1)) is False
    assert hit_glyph(layout, QPointF(first.x() + 1, -5)) is False
    assert hit_glyph(build_layout("", font, 400, False, Qt.AlignmentFlag.AlignLeft), QPointF(1, 1)) is False


def test_text_has_inspector_descriptor(qapp):
    assert Text.inspect_spec.family == "Text"
    assert Text.widget_descriptor.family == "Text"
    assert Text.widget_descriptor.inspect.docs == "docs/user/LABELS_API.md"


_DOC = "# Title\n\nSome **bold** words and a [link](help://x).\n"


def test_document_mode_pixels_match_the_engine_it_hosts(qapp):
    """Parity: ``Text(mode="rich")`` paints exactly what a bare TextCanvas
    paints for the same markdown at the same size (delegation is transparent).

    Falsification: a Text that hosts no engine, or sizes it wrongly, paints
    nothing or differs by pixels.
    """
    from sli_ui_toolkit.ui.widgets.text.engine.canvas import TextCanvasCore as TextCanvas

    widget = Text(_DOC, mode="rich")
    widget.resize(360, 200)
    widget.show()
    QApplication.processEvents()

    reference = TextCanvas("")
    reference.set_document(_DOC)
    reference.resize(360, 200)
    reference.show()
    QApplication.processEvents()

    assert widget.text().startswith("Title")
    painted = _grab(reference)
    assert any(
        painted.pixelColor(x, y) != _WHITE
        for x in range(0, painted.width(), 3)
        for y in range(0, painted.height(), 3)
    )
    assert _pixel_diff(_grab(widget), painted) == 0


def test_document_selection_api(qapp):
    widget = Text(_DOC, mode="rich", selectable=True)
    widget.resize(360, 200)
    widget.show()
    QApplication.processEvents()
    assert widget.hasSelectedText() is False
    widget.select_all_text()
    assert widget.hasSelectedText() is True
    assert "bold" in widget.selected_plain_text()
    assert "bold" in widget.selectedText()
    widget.clear_selection()
    assert widget.selected_plain_text() == ""


def test_document_set_markdown_replaces_content(qapp):
    widget = Text("", mode="rich")
    widget.set_markdown("# Other\n\nbody")
    assert "body" in widget.text()
    widget.setText("# Third\n\nlast")
    assert "last" in widget.text()


def test_document_signals_forward_from_engine(qapp):
    widget = Text(_DOC, mode="rich")
    links: list[str] = []
    images: list[str] = []
    widget.linkActivated.connect(links.append)
    widget.imageActivated.connect(images.append)
    widget._engine.linkActivated.emit("help://x")
    widget._engine.imageActivated.emit("img.png")
    assert links == ["help://x"]
    assert images == ["img.png"]


def test_code_mode_edit_switch_and_selection(qapp):
    widget = Text("a = 1\nb = 2", mode="code", editable=True)
    widget.resize(260, 120)
    widget.show()
    QApplication.processEvents()
    assert widget.is_editing() is True
    widget.selectAll()
    assert widget.selectedText() == "a = 1\nb = 2"
    widget.set_editing(False)
    assert widget.is_editing() is False
    assert Text("x", mode="code").is_editing() is False


def test_engine_fills_the_widget_and_plain_mode_hosts_none(qapp):
    widget = Text("body", mode="code")
    widget.resize(200, 80)
    widget.show()
    QApplication.processEvents()
    assert widget._engine.geometry() == widget.rect()
    assert Text("body")._engine is None


def test_mode_guards_reject_wrong_mode_calls(qapp):
    with pytest.raises(RuntimeError, match='mode="rich"'):
        Text("x", mode="code").set_markdown("# y")
    with pytest.raises(RuntimeError, match='mode="code"'):
        Text(_DOC, mode="rich").set_editing(True)
    with pytest.raises(RuntimeError, match='mode="rich"'):
        Text("plain").anchor_y("title")
    assert Text(_DOC, mode="rich").anchor_y("no-such-anchor") is None


def _text_ink_bands(widget) -> list[tuple[int, int]]:
    """Y-ranges where ``widget``'s rendered text differs from an empty Text."""
    widget.show()
    blank = Text("", mode="plain", variant=widget.variant())
    blank.setFont(widget.font())
    blank.setPalette(widget.palette())
    blank.resize(widget.size())
    blank.show()
    QApplication.processEvents()
    painted = _grab(widget)
    empty = _grab(blank)
    ranges: list[tuple[int, int]] = []
    start: int | None = None
    for y in range(painted.height()):
        differs = any(
            painted.pixelColor(x, y) != empty.pixelColor(x, y)
            for x in range(painted.width())
        )
        if differs and start is None:
            start = y
        elif not differs and start is not None:
            ranges.append((start, y - 1))
            start = None
    if start is not None:
        ranges.append((start, painted.height() - 1))
    blank.close()
    return ranges


_WORD = "Шумоподавление"
_PHRASE = "Two short lines here"


def _word_wrap_width(font, *, min_tail_chars: int = 1):
    """Measured width where _WORD fits whole but wrap_anywhere must break it.

    DirectWrite's glyph advances differ from FreeType's, so a fixed 80 px
    premise does not hold on Windows; derive the width from QFontMetricsF and
    check the 1-ordinary / 2-wrap-anywhere premise (plus the minimum tail
    length a selection test needs) through the production layout before
    asserting painted ink.
    """
    import pytest
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFontMetricsF

    from sli_ui_toolkit.ui.widgets.text.plain import build_layout

    advance = QFontMetricsF(font).horizontalAdvance(_WORD)
    for width in range(int(advance) - 1, max(0, int(advance * 0.5) - 1), -1):
        if (
            wrapped_line_count(font, _WORD, width) == 1
            and wrapped_line_count(font, _WORD, width, wrap_anywhere=True) == 2
        ):
            layout = build_layout(
                _WORD, font, width, True, Qt.AlignmentFlag.AlignLeft,
                wrap_anywhere=True,
            )
            if layout.lineCount() == 2 and layout.lineAt(1).textLength() >= min_tail_chars:
                return width
    pytest.skip(
        f"this host's font cannot put {_WORD!r} on 1 ordinary / 2 wrap-anywhere "
        f"lines with >= {min_tail_chars} tail chars (advance {advance:.1f} px); "
        f"a narrower font restores the premise"
    )


def _two_line_width(font, text: str) -> int:
    """Measured width where *text* wraps into exactly 2 lines."""
    import pytest
    from PySide6.QtGui import QFontMetricsF

    advance = QFontMetricsF(font).horizontalAdvance(text)
    for width in range(int(advance) - 1, 0, -1):
        if wrapped_line_count(font, text, width) == 2:
            return width
    pytest.skip(
        f"this host's font cannot wrap {text!r} into 2 lines (advance "
        f"{advance:.1f} px); a narrower font restores the premise"
    )


def test_plain_wrap_anywhere_options_and_config(qapp):
    del qapp
    plain = Text(_WORD, word_wrap=True)
    assert plain.wrapAnywhere() is False
    assert plain.reserveLines() == 0
    anywhere = Text(
        config=TextConfig(
            text=_WORD, word_wrap=True, wrap_anywhere=True, reserve_lines=2
        )
    )
    assert anywhere.wrapAnywhere() is True
    assert anywhere.reserveLines() == 2
    plain.setWrapAnywhere(True)
    plain.setReserveLines(3)
    assert plain.wrapAnywhere() is True
    assert plain.reserveLines() == 3
    assert TextConfig().to_kwargs()["wrap_anywhere"] is False
    assert TextConfig().to_kwargs()["reserve_lines"] == 0


def test_plain_wrap_anywhere_height_and_painted_ink(qapp):
    del qapp
    from PySide6.QtGui import QFontMetrics

    ordinary = Text(_WORD, word_wrap=True, pixel_size=12)
    anywhere = Text(_WORD, word_wrap=True, wrap_anywhere=True, pixel_size=12)
    width = _word_wrap_width(ordinary.font())
    line_h = QFontMetrics(ordinary.font()).lineSpacing()
    # The ordinary path uses ``_text_size`` (QFontMetrics.boundingRect) while
    # wrap_anywhere uses ``wrapped_line_count * lineSpacing``; DirectWrite can
    # make the former smaller than lineSpacing. Derive the 1-line height from
    # the widget's own single-line answer, keeping the 1-vs-2-line contract.
    single_h = ordinary.heightForWidth(10_000)
    assert ordinary.heightForWidth(width) == single_h
    assert anywhere.heightForWidth(width) == 2 * line_h
    ordinary.resize(width, 4 * line_h)
    anywhere.resize(width, 4 * line_h)
    assert len(_text_ink_bands(ordinary)) == 1
    assert len(_text_ink_bands(anywhere)) == 2
    ordinary.close()
    anywhere.close()


def test_plain_reserve_lines_sizes_and_top_aligns_paint(qapp):
    del qapp
    from PySide6.QtGui import QFontMetrics

    one = Text("Short", word_wrap=True, reserve_lines=2, pixel_size=12)
    two = Text(_PHRASE, word_wrap=True, reserve_lines=2, pixel_size=12)
    width = _two_line_width(two.font(), _PHRASE)
    line_h = QFontMetrics(one.font()).lineSpacing()
    assert wrapped_line_count(one.font(), "Short", width) == 1
    assert one.heightForWidth(width) == 2 * line_h
    assert two.heightForWidth(width) == 2 * line_h
    assert one.minimumSizeHint().height() == 2 * line_h
    assert one.sizeHint().height() == 2 * line_h
    one.resize(width, 2 * line_h)
    two.resize(width, 2 * line_h)
    bands = _text_ink_bands(one)
    assert bands and max(y1 for _y0, y1 in bands) < line_h
    assert len(_text_ink_bands(two)) == 2
    one.close()
    two.close()


def test_plain_wrap_anywhere_hit_test_uses_same_layout(qapp):
    del qapp
    from PySide6.QtGui import QFontMetrics

    from sli_ui_toolkit.ui.widgets.text.plain import build_layout

    widget = Text(_WORD, word_wrap=True, wrap_anywhere=True, selectable=True, pixel_size=12)
    width = _word_wrap_width(widget.font(), min_tail_chars=2)
    line_h = QFontMetrics(widget.font()).lineSpacing()
    # Derive the drag x from the second laid-out line's glyph end instead of
    # a fixed fraction of width: the tail may be one glyph on some hosts.
    layout = build_layout(
        _WORD, widget.font(), width, True, Qt.AlignmentFlag.AlignLeft,
        wrap_anywhere=True,
    )
    second = layout.lineAt(1)
    assert second.isValid()
    end_x = float(second.cursorToX(second.textStart() + second.textLength())[0])
    # Press at the left edge of the tail line and drag past its last glyph:
    # both coordinates come from the laid-out line, not a fixed pixel guess.
    press_x = 0
    drag_x = min(width - 1, int(end_x) + 2)
    widget.resize(width, 2 * line_h)
    widget.show()
    QApplication.processEvents()
    _press(widget, press_x, line_h + 4)
    _release(widget, press_x, line_h + 4)
    assert widget.selectedText() == ""
    _press(widget, press_x, line_h + 4)
    _drag(widget, drag_x, line_h + 4)
    _release(widget, drag_x, line_h + 4)
    assert len(widget.selectedText()) >= 2
    assert _WORD.endswith(widget.selectedText())
    widget.close()


def test_paint_plain_block_returns_drawn_lines(qapp):
    del qapp
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QImage, QPainter

    from sli_ui_toolkit.ui.managers.ui_font import ui_font
    from sli_ui_toolkit.ui.widgets.text.plain import paint_plain_block

    font = ui_font(pixel_size=12)
    width = _word_wrap_width(font)
    image = QImage(width, 80, QImage.Format.Format_ARGB32)
    image.fill(_WHITE)
    p = QPainter(image)
    assert paint_plain_block(
        p, QRect(0, 0, width, 80), font, _WORD, Qt.AlignmentFlag.AlignLeft,
        wrap=True, wrap_anywhere=True,
    ) == 2
    p.end()
