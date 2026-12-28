"""Engine and Text API contract edges.

Pins the validation, clamping, fallback and mode-guard edges around the
document text index, the selection bounds helpers, ``Text`` and
``RichTextView.setMarkdown``. These are the boundaries the happy-path suites do
not exercise: invalid construction, reversed or out-of-range offsets,
separator offsets, multi-line code segments, hand-built source geometry,
mode mismatches, source/selection resets and normalized search spans.
"""

from __future__ import annotations

import pytest

from PySide6.QtGui import QGuiApplication

from sli_ui_toolkit.managers import UiScale
from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    BlockquoteBlock,
    CodeBlock,
    FigureBlock,
    HeadingBlock,
    HrBlock,
    ImageBlock,
    InlineKind,
    ListBlock,
    ParagraphBlock,
    SegmentSource,
    SourceRange,
    TableBlock,
    blocks_to_plain_text,
    parse_inline,
)
from sli_ui_toolkit.ui.widgets.text.engine.text_index import (
    CharStyle,
    DocumentTextIndex,
    TextRole,
    TextRoleKind,
    TextSegment,
    assert_index_matches_blocks,
    build_text_index,
    plain_text_from_index,
    segment_bounds_at_offset,
    word_bounds_at_offset,
)
from sli_ui_toolkit.widgets import RichTextView, Text, TextConfig, parse_markdown_blocks


def _index(text: str, segments: tuple[TextSegment, ...] = ()) -> DocumentTextIndex:
    style = CharStyle(InlineKind.TEXT)
    role = TextRole(TextRoleKind.BODY)
    return DocumentTextIndex(
        text=text,
        styles=(style,) * len(text),
        roles=(role,) * len(text),
        segments=segments,
    )


def _show(widget, width: int = 420, height: int = 320):
    widget.resize(width, height)
    widget.show()
    QGuiApplication.processEvents()
    return widget


def _select(widget: Text, needle: str) -> tuple[int, int]:
    canvas = widget.canvas()
    assert canvas is not None
    text = widget.plain_text()
    start = text.index(needle)
    end = start + len(needle)
    canvas._doc_selection.set_range(start, end)
    return start, end


# -- DocumentTextIndex -------------------------------------------------------


@pytest.mark.parametrize(
    ("styles", "roles"),
    [
        ((CharStyle(InlineKind.TEXT),), (TextRole(TextRoleKind.BODY),) * 2),
        ((CharStyle(InlineKind.TEXT),) * 2, (TextRole(TextRoleKind.BODY),)),
        ((), ()),
    ],
)
def test_document_text_index_rejects_mismatched_lengths(styles, roles):
    with pytest.raises(ValueError, match="text, styles, and roles must have equal length"):
        DocumentTextIndex(text="ab", styles=styles, roles=roles)


def test_document_text_index_accepts_equal_lengths_and_empty_segments():
    index = _index("abc")
    assert index.text == "abc"
    assert len(index.styles) == len(index.roles) == 3
    assert index.segments == ()


def test_slice_plain_clamps_bounds_and_returns_empty_for_reversed_ranges():
    index = _index("abcdef")
    assert index.slice_plain(0, 3) == "abc"
    assert index.slice_plain(-5, 3) == "abc"
    assert index.slice_plain(2, 99) == "cdef"
    assert index.slice_plain(0, 100) == "abcdef"
    assert index.slice_plain(-100, 100) == "abcdef"
    assert index.slice_plain(99, 100) == ""
    assert index.slice_plain(-5, -1) == ""
    assert index.slice_plain(4, 1) == ""
    assert index.slice_plain(3, 3) == ""


# -- bounds helpers ----------------------------------------------------------


def test_word_bounds_handle_empty_end_punctuation_and_cyrillic():
    assert word_bounds_at_offset("", 0) is None
    assert word_bounds_at_offset("hello", 5) == (0, 5)
    assert word_bounds_at_offset("hello", 999) == (0, 5)
    assert word_bounds_at_offset("hello", -10) == (0, 5)
    assert word_bounds_at_offset("hi!", 2) == (2, 2)
    assert word_bounds_at_offset("hi!", 3) == (2, 2)
    assert word_bounds_at_offset("a, b", 1) == (1, 1)
    assert word_bounds_at_offset("a, b", 2) == (2, 2)
    assert word_bounds_at_offset("a, b", 3) == (3, 4)
    assert word_bounds_at_offset("foo_bar baz", 4) == (0, 7)
    assert word_bounds_at_offset("привет мир", 2) == (0, 6)
    assert word_bounds_at_offset("привет мир", 9) == (7, 10)


def test_segment_bounds_without_segments_returns_none():
    assert segment_bounds_at_offset(_index("abc"), 0) is None
    assert segment_bounds_at_offset(_index(""), 0) is None


def test_segment_bounds_resolve_separators_and_clamp_offsets():
    blocks = (
        HeadingBlock(level=1, text="Head"),
        ParagraphBlock(spans=parse_inline("body text")),
    )
    index = build_text_index(blocks)
    assert index.text == "Head\n\nbody text"
    assert segment_bounds_at_offset(index, 2) == (0, 4)
    assert segment_bounds_at_offset(index, 4) == (0, 4)
    assert segment_bounds_at_offset(index, 5) == (0, 4)
    assert segment_bounds_at_offset(index, 6) == (6, 15)
    assert segment_bounds_at_offset(index, len(index.text)) == (6, 15)
    assert segment_bounds_at_offset(index, -10) == (0, 4)
    assert segment_bounds_at_offset(index, 999) == (6, 15)

    leading_separator = _index("\n\nabc", (TextSegment(2, 5, 0),))
    assert segment_bounds_at_offset(leading_separator, 0) == (2, 5)
    assert segment_bounds_at_offset(leading_separator, 1) == (2, 5)


def test_segment_bounds_resolve_the_current_line_inside_code_blocks():
    index = build_text_index((CodeBlock(lines=("alpha", "beta", "gamma")),))
    assert index.text == "alpha\nbeta\ngamma"
    assert segment_bounds_at_offset(index, 0) == (0, 5)
    assert segment_bounds_at_offset(index, 2) == (0, 5)
    assert segment_bounds_at_offset(index, 5) == (0, 5)
    assert segment_bounds_at_offset(index, 6) == (6, 10)
    assert segment_bounds_at_offset(index, 10) == (6, 10)
    assert segment_bounds_at_offset(index, 11) == (11, 16)
    assert segment_bounds_at_offset(index, len(index.text)) == (11, 16)


def test_assert_index_matches_blocks_reports_expected_and_got_text():
    blocks = parse_markdown_blocks("# Alpha\n\nBody\n")
    index = build_text_index(blocks)
    assert_index_matches_blocks(blocks, index)

    other = parse_markdown_blocks("# Beta\n\nOther\n")
    with pytest.raises(AssertionError) as excinfo:
        assert_index_matches_blocks(other, index)
    message = str(excinfo.value)
    assert message.startswith("text index mismatch:")
    assert "expected: 'Beta\\n\\nOther'" in message
    assert "got: 'Alpha\\n\\nBody'" in message


# -- build_text_index source geometry and plain text -------------------------


def test_build_text_index_drops_mismatched_source_geometry_on_hand_built_blocks():
    text = "Hello world."
    mismatched = SegmentSource(
        part=SourceRange(0, len(text)),
        emit=SourceRange(0, len(text)),
        chars=(0, 1),
    )
    matched = SegmentSource(
        part=SourceRange(0, len(text)),
        emit=SourceRange(0, len(text)),
        chars=tuple(range(len(text))),
    )
    for source, dropped in ((mismatched, True), (matched, False)):
        block = ParagraphBlock(
            spans=parse_inline("Hello **world**."),
            sources=(source,),
        )
        index = build_text_index((block,))
        assert len(index.segments) == 1
        segment = index.segments[0]
        assert (segment.start, segment.end) == (0, len(text))
        assert (segment.source is None) is dropped
        assert plain_text_from_index(index) == index.text == text

    code_mismatch = SegmentSource(
        part=SourceRange(0, 3),
        emit=SourceRange(0, 3),
        chars=(0,),
    )
    code_index = build_text_index(
        (CodeBlock(lines=("a", "b"), sources=(code_mismatch,)),)
    )
    assert code_index.segments[0].source is None
    assert plain_text_from_index(code_index) == code_index.text == "a\nb"

    list_mismatch = SegmentSource(
        part=SourceRange(0, 6),
        emit=SourceRange(0, 6),
        chars=(0, 1),
    )
    list_index = build_text_index(
        (ListBlock(ordered=False, items=(parse_inline("item"),), sources=(list_mismatch,)),)
    )
    assert list_index.segments[0].source is None
    assert plain_text_from_index(list_index) == list_index.text == "• item"


def test_plain_text_from_index_matches_blocks_to_plain_text_for_every_block_type():
    blocks = (
        HeadingBlock(level=2, text="Head"),
        ParagraphBlock(spans=parse_inline("Body **bold**.")),
        CodeBlock(lines=("x = 1",)),
        ListBlock(
            ordered=False,
            items=(parse_inline("one"), parse_inline("two")),
        ),
        ImageBlock(alt="Alt", path="img.png"),
        FigureBlock(alt="Alt2", path="img2.png", caption="Caption"),
        TableBlock(
            header=(parse_inline("h"),),
            rows=((parse_inline("a"),),),
        ),
        BlockquoteBlock(children=(ParagraphBlock(spans=parse_inline("quoted")),)),
        HrBlock(),
    )
    index = build_text_index(blocks)
    expected = blocks_to_plain_text(blocks)
    assert plain_text_from_index(index) == index.text == expected
    assert_index_matches_blocks(blocks, index)


# -- Text error and edge contract -------------------------------------------


@pytest.mark.parametrize("mode", ["document", "markdown", "Rich", ""])
def test_text_invalid_mode_raises_value_error(mode):
    with pytest.raises(ValueError, match="unknown Text mode"):
        Text("x", mode=mode)
    with pytest.raises(ValueError, match="unknown Text mode"):
        Text(config=TextConfig(text="x", mode=mode))


def test_text_valid_modes_are_fixed_at_construction():
    assert Text("x").mode() == "plain"
    assert Text("x", mode="rich").mode() == "rich"
    assert Text("x", mode="code").mode() == "code"
    assert Text("x").canvas() is None
    assert Text("x", mode="rich").canvas() is not None
    assert Text("x", mode="code").canvas() is not None


def test_text_rich_accessors_require_rich_mode(qapp):
    plain = Text("plain")
    code = Text("code", mode="code")
    for widget, mode in ((plain, "plain"), (code, "code")):
        pattern = f'requires mode="rich", not "{mode}"'
        for call in (
            lambda w=widget: w.anchor_y("a"),
            lambda w=widget: w.scroll_to_anchor("a"),
            lambda w=widget: w.scroll_to_text("x"),
            lambda w=widget: w.set_html("<p>x</p>"),
            lambda w=widget: w.set_markdown("# x"),
            lambda w=widget: w.set_blocks(()),
            lambda w=widget: w.selected_markdown("x"),
            lambda w=widget: w.size_hint_from_content(),
        ):
            with pytest.raises(RuntimeError, match=pattern):
                call()


def test_text_code_accessors_require_code_mode(qapp):
    plain = Text("plain")
    rich = Text("# rich", mode="rich")
    for widget, mode in ((plain, "plain"), (rich, "rich")):
        pattern = f'requires mode="code", not "{mode}"'
        with pytest.raises(RuntimeError, match=pattern):
            widget.set_editing(True)
        with pytest.raises(RuntimeError, match=pattern):
            widget.set_line_number_start(1)


def test_text_set_html_and_set_blocks_clear_source_and_selection(qapp):
    md = "# Title {#title}\n\nBody **bold** text.\n"
    for replacement in ("html", "blocks"):
        widget = Text(md, mode="rich")
        try:
            _select(widget, "bold")
            assert widget.hasSelectedText() is True
            assert widget.selected(as_source=True) == "**bold**"
            assert widget.source_markdown() == md

            if replacement == "html":
                widget.set_html("<p>HTML <b>body</b></p>")
                needle = "body"
            else:
                widget.set_blocks(
                    parse_markdown_blocks("## Blocks\n\nNew **body**\n", with_sources=False)
                )
                needle = "body"

            assert widget.source_markdown() == ""
            assert widget.hasSelectedText() is False
            assert widget.selected_plain_text() == ""
            assert widget.selected(as_source=True) == ""

            _select(widget, needle)
            assert widget.selected_plain_text() == needle
            assert widget.selected(as_source=True) == needle
            assert widget.selected_markdown(md) == needle
        finally:
            widget.close()
            widget.deleteLater()
            qapp.processEvents()


def test_text_source_markdown_transitions(qapp):
    md_a = "# A\n\nA **bold**.\n"
    md_b = "## B\n\nB *em*.\n"
    widget = Text(md_a, mode="rich")
    try:
        assert widget.source_markdown() == md_a
        widget.set_markdown(md_b)
        assert widget.source_markdown() == md_b
        widget.setText("# C\n\nC text\n")
        assert widget.source_markdown() == "# C\n\nC text\n"
        widget.set_html("<p>html</p>")
        assert widget.source_markdown() == ""
        widget.set_markdown(md_b)
        assert widget.source_markdown() == md_b
        widget.set_blocks(())
        assert widget.source_markdown() == ""
    finally:
        widget.close()
        widget.deleteLater()
        qapp.processEvents()

    assert Text(md_a).source_markdown() == ""
    assert Text(md_a, mode="code").source_markdown() == ""
    assert Text("", mode="rich").source_markdown() == ""


def test_text_selected_as_source_falls_back_to_plain_without_source(qapp):
    plain = Text("hello world", selectable=True)
    plain.setSelection(0, 5)
    assert plain.selectedText() == "hello"
    assert plain.selected(as_source=True) == "hello"

    code = Text("alpha\nbeta", mode="code", editable=True)
    code.selectAll()
    assert code.selected(as_source=True) == code.selectedText() == "alpha\nbeta"

    html_rich = Text("", mode="rich")
    html_rich.set_html("<p>Hello <b>bold</b> text</p>")
    _select(html_rich, "bold")
    assert html_rich.selected(as_source=True) == "bold"

    blocks_rich = Text("", mode="rich")
    blocks_rich.set_blocks((ParagraphBlock(spans=parse_inline("Hello **world**.")),))
    _select(blocks_rich, "world")
    assert blocks_rich.selected(as_source=True) == "world"

    sourced = Text("Hello **world**.", mode="rich")
    _select(sourced, "world")
    assert sourced.selected(as_source=True) == "**world**"
    for widget in (plain, code, html_rich, blocks_rich, sourced):
        widget.close()
        widget.deleteLater()
    qapp.processEvents()


def test_text_selected_markdown_clamps_out_of_range_selections(qapp):
    md = "# Head\n\nBody **bold** tail.\n"
    widget = Text(md, mode="rich")
    try:
        canvas = widget.canvas()
        assert canvas is not None
        text = widget.plain_text()
        tail_start = text.index("tail")
        canvas._doc_selection.set_range(tail_start, 10000)
        clamped_end = widget.selected_markdown(md)
        assert clamped_end.rstrip("\n") == "tail."
        assert "**" not in clamped_end

        canvas._doc_selection.set_range(-999, 4)
        assert widget.selected_markdown(md) == "# Head"

        canvas._doc_selection.set_range(-999, 15)
        assert widget.selected_markdown(md) == "# Head\n\nBody **bold**"

        canvas._doc_selection.set_range(10000, -999)
        assert widget.selected_markdown(md) == md
    finally:
        widget.close()
        widget.deleteLater()
        qapp.processEvents()


def test_scroll_to_text_empty_absent_and_normalized_spans(qapp):
    md = "# Café  Agenda\n\nBody with **bold** code and Ünïcode text.\n"
    widget = _show(Text(md, mode="rich"))
    try:
        for query in ("cafe agenda", "  CAFÉ   AGENDA "):
            y = widget.scroll_to_text(query)
            assert isinstance(y, int) and not isinstance(y, bool)
            assert y >= 0
            assert widget.selected_plain_text() == "Café  Agenda"

        y_span = widget.scroll_to_text("BOLD code")
        assert y_span is not None and y_span >= 0
        assert widget.selected_plain_text() == "bold code"

        for query in ("", "   ", "no such phrase"):
            assert widget.scroll_to_text(query) is None
            assert widget.hasSelectedText() is False
    finally:
        widget.close()
        widget.deleteLater()
        qapp.processEvents()


def test_anchor_y_tracks_width_and_scale_relayouts(qapp):
    filler = " ".join(["filler"] * 24)
    md = (
        "Intro paragraph that wraps across the measure when the pane narrows.\n\n"
        "## One {#one}\n\n"
        f"{filler}\n\n"
        "## Two {#two}\n\n"
        "Tail paragraph.\n"
    )
    widget = _show(Text(md, mode="rich", pixel_size=12), width=640, height=600)
    scale = UiScale.get_instance()
    old_factor = scale.factor()
    try:
        wide_one = widget.anchor_y("one")
        wide_two = widget.anchor_y("two")
        assert wide_one is not None and wide_two is not None
        assert 0 < wide_one < wide_two < widget.size_hint_from_content().height()
        assert widget.anchor_y("  two  ") == wide_two
        assert widget.anchor_y("missing") is None

        widget.resize(220, 600)
        qapp.processEvents()
        narrow_one = widget.anchor_y("one")
        narrow_two = widget.anchor_y("two")
        canvas = widget.canvas()
        assert canvas is not None
        assert narrow_one is not None and narrow_two is not None
        assert 0 < narrow_one < narrow_two
        assert narrow_one > wide_one
        assert narrow_two > wide_two
        layout = canvas._document_layout
        inset_top = canvas._doc_inset[1]
        assert narrow_one == max(0, int(round(layout.anchors["one"]))) + inset_top
        assert narrow_two == max(0, int(round(layout.anchors["two"]))) + inset_top
        narrow_height = widget.size_hint_from_content().height()

        scale.set_factor(old_factor * 1.5)
        qapp.processEvents()
        scaled_one = widget.anchor_y("one")
        scaled_two = widget.anchor_y("two")
        assert scaled_one is not None and scaled_two is not None
        assert 0 < scaled_one < scaled_two
        assert scaled_one > narrow_one
        assert scaled_two > narrow_two
        assert scaled_two - scaled_one > narrow_two - narrow_one
        assert widget.size_hint_from_content().height() > narrow_height
    finally:
        scale.set_factor(old_factor)
        qapp.processEvents()
        widget.close()
        widget.deleteLater()
        qapp.processEvents()


# -- RichTextView.setMarkdown source and selection parity --------------------


def test_rich_text_view_set_markdown_source_and_selection_parity(qapp):
    md = "# Title {#title}\n\nBody with **bold** and `code`.\n"
    pane = _show(RichTextView())
    reference = Text("", mode="rich")
    try:
        pane.setMarkdown(md)
        reference.set_markdown(md)
        qapp.processEvents()
        assert pane.label.source_markdown() == md
        assert reference.source_markdown() == md
        assert pane.label.selected(as_source=True) == ""
        assert reference.selected(as_source=True) == ""

        for needle, expected in (
            ("Title", "# Title"),
            ("bold", "**bold**"),
            ("code", "`code`"),
        ):
            _select(pane.label, needle)
            _select(reference, needle)
            assert pane.label.selected(as_source=True) == expected
            assert reference.selected(as_source=True) == expected

        _select(pane.label, "bold")
        clipboard = QGuiApplication.clipboard()
        clipboard.setText("<stale clipboard>")
        assert pane.label.copy_selection_markdown(pane.label.source_markdown()) is True
        assert clipboard.text() == "**bold**"
        assert pane.label.hasSelectedText() is False

        new_md = "## Replaced {#replaced}\n\nNew **body**.\n"
        _select(pane.label, "Body")
        assert pane.label.hasSelectedText() is True
        pane.setMarkdown(new_md)
        qapp.processEvents()
        assert pane.label.hasSelectedText() is False
        assert pane.label.source_markdown() == new_md
        assert "Replaced" in pane.toPlainText()
        _select(pane.label, "body")
        assert pane.label.selected(as_source=True) == "**body**"
    finally:
        pane.close()
        pane.deleteLater()
        reference.close()
        reference.deleteLater()
        qapp.processEvents()
