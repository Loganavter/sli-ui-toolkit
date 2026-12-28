"""Lazy markdown source-map contract for every display entry point.

Display parsing must not build source geometry; the first copy-as-markdown
call builds it once against the retained normalized source and later copies
reuse the cached index. Layout-only changes neither build nor drop that cache.
"""

from __future__ import annotations

import pytest
from PySide6.QtGui import QGuiApplication

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT
from sli_ui_toolkit.managers import UiFont, UiScale
from sli_ui_toolkit.ui.managers.theme_manager import ThemeManager
from sli_ui_toolkit.ui.widgets.composite.markdown_help_dialog import (
    MarkdownHelpDialog,
    MarkdownHelpSection,
)
from sli_ui_toolkit.ui.widgets.composite.text_scroll import TextScrollArea
from sli_ui_toolkit.ui.widgets.text.engine import canvas as canvas_module
from sli_ui_toolkit.ui.widgets.text.engine import mdit_blocks
from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    BlockquoteBlock,
    ListBlock,
    blocks_to_plain_text,
)
from sli_ui_toolkit.ui.widgets.text.engine.mdit_blocks import parse_markdown_blocks
from sli_ui_toolkit.ui.widgets.text.engine.text_index import build_text_index
from sli_ui_toolkit.widgets import RichTextView, Text

CORPUS = (
    "# Heading {#heading}\n\n"
    "Paragraph with **bold**, *italic*, `code`, ~~strike~~, [link](https://example.invalid), "
    "and <span style=\"color:#ff0000\">html</span>.\n\n"
    "- [ ] todo\n"
    "- [x] done\n"
    "- nested\n"
    "  - child\n\n"
    "3. ordered\n"
    "4. next\n\n"
    "> quoted **body**\n\n"
    "| Name | Value | Note |\n"
    "|:--|--:|---|\n"
    "| `alpha` | **bold** |\n"
    "| short |  | note |\n\n"
    "```python\nprint('hello')\n```\n\n"
    ":::figure{side=right width=320}\n"
    "![Alt text](assets/a.png)\n"
    "Caption with *emphasis*\n"
    ":::\n\n"
    "![Solo](assets/b.png)\n"
)

GEOMETRY_BUILDERS = (
    "inline_geometry",
    "trim_geometry",
    "segment_from_chars",
    "code_source",
    "image_source",
    "list_item_source",
    "list_marker_chars",
    "cell_bounds",
)


@pytest.fixture
def palette(qapp):
    manager = ThemeManager.get_instance()
    manager.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    yield manager
    manager.register_palettes({}, {})


def _geometry_counters(monkeypatch) -> dict[str, int]:
    counts = {name: 0 for name in GEOMETRY_BUILDERS}
    for name in GEOMETRY_BUILDERS:
        real = getattr(mdit_blocks, name)

        def counted(*args, __real=real, __name=name, **kwargs):
            counts[__name] += 1
            return __real(*args, **kwargs)

        monkeypatch.setattr(mdit_blocks, name, counted)
    return counts


def _parse_calls(monkeypatch) -> list[bool]:
    calls: list[bool] = []
    real = canvas_module.parse_markdown_blocks

    def counted(markdown, *args, **kwargs):
        calls.append(bool(kwargs.get("with_sources", True)))
        return real(markdown, *args, **kwargs)

    monkeypatch.setattr(canvas_module, "parse_markdown_blocks", counted)
    return calls


def _walk_blocks(blocks):
    for block in blocks:
        yield block
        if isinstance(block, BlockquoteBlock):
            yield from _walk_blocks(block.children)
        elif isinstance(block, ListBlock):
            for nested in block.nested:
                yield from _walk_blocks(nested)


def _assert_display_source_free(engine) -> None:
    index = engine._document_index
    assert index is not None
    assert all(segment.source is None for segment in index.segments)
    assert all(block.sources == () for block in _walk_blocks(engine._document_blocks))


def _select_all(widget: Text) -> None:
    canvas = widget.canvas()
    assert canvas is not None
    canvas._doc_selection.select_all(len(canvas._document_index.text))


def _select_text(widget: Text, needle: str) -> None:
    canvas = widget.canvas()
    assert canvas is not None
    text = canvas._document_index.text
    start = text.index(needle)
    canvas._doc_selection.set_range(start, start + len(needle))


def _build_entry(entry: str, md: str):
    if entry == "text_ctor":
        view = Text(md, mode="rich")
        return view, view.canvas()
    if entry == "text_set_markdown":
        view = Text("", mode="rich")
        view.set_markdown(md)
        return view, view.canvas()
    if entry == "text_scroll_area":
        area = TextScrollArea("", mode="rich")
        area.set_markdown(md)
        return area, area.text_widget.canvas()
    if entry == "rich_text_view":
        view = RichTextView()
        view.setMarkdown(md)
        return view, view.label.canvas()
    if entry == "help_dialog":
        section = MarkdownHelpSection(order=0, slug="topic", title="Topic", body_md=md)
        dialog = MarkdownHelpDialog(sections=[section], title="Help")
        return dialog, dialog._pages[0].canvas()
    raise AssertionError(entry)


@pytest.mark.parametrize(
    "entry",
    [
        "text_ctor",
        "text_set_markdown",
        "text_scroll_area",
        "rich_text_view",
        "help_dialog",
    ],
)
@pytest.mark.parametrize("markdown", [CORPUS, CORPUS.replace("\n", "\r\n")])
def test_display_entry_points_parse_without_source_geometry(
    qapp, palette, monkeypatch, entry, markdown
):
    counts = _geometry_counters(monkeypatch)
    owner, engine = _build_entry(entry, markdown)
    try:
        assert counts == {name: 0 for name in GEOMETRY_BUILDERS}, counts
        _assert_display_source_free(engine)
    finally:
        if hasattr(owner, "deleteLater"):
            owner.close()
            owner.deleteLater()
        qapp.processEvents()


def test_direct_parse_default_keeps_eager_sources_and_with_sources_false_strips_them():
    eager = parse_markdown_blocks(CORPUS)
    display = parse_markdown_blocks(CORPUS, with_sources=False)
    assert any(block.sources for block in _walk_blocks(eager))
    assert all(block.sources == () for block in _walk_blocks(display))
    assert blocks_to_plain_text(eager) == blocks_to_plain_text(display)
    eager_index = build_text_index(eager)
    display_index = build_text_index(display)
    assert eager_index.text == display_index.text
    assert eager_index.styles == display_index.styles
    assert eager_index.roles == display_index.roles
    assert all(seg.source is not None for seg in eager_index.segments)
    assert all(seg.source is None for seg in display_index.segments)


def test_first_copy_builds_source_map_once_then_reuses(qapp, palette, monkeypatch):
    counts = _geometry_counters(monkeypatch)
    parses = _parse_calls(monkeypatch)
    view = Text(CORPUS, mode="rich")
    try:
        engine = view.canvas()
        assert counts == {name: 0 for name in GEOMETRY_BUILDERS}, counts
        assert parses == [False]
        _select_text(view, "bold")
        first = view.selected(as_source=True)
        assert first == "**bold**"
        assert parses == [False, True]
        assert sum(counts.values()) > 0
        assert all(value > 0 for value in counts.values()), counts
        cached = engine._source_index
        assert cached is not None
        key = engine._source_index_key
        snapshot = dict(counts)

        second = view.selected(as_source=True)
        assert second == first
        assert counts == snapshot
        assert parses == [False, True]
        assert engine._source_index is cached
        assert engine._source_index_key == key

        _select_text(view, "quoted body")
        assert view.selected(as_source=True) == "> quoted **body**"
        assert counts == snapshot
        assert parses == [False, True]
        assert engine._source_index is cached
    finally:
        view.close()
        view.deleteLater()
        qapp.processEvents()


def test_copy_selection_markdown_builds_once_and_preserves_clipboard_contract(
    qapp, palette, monkeypatch
):
    counts = _geometry_counters(monkeypatch)
    parses = _parse_calls(monkeypatch)
    view = Text(CORPUS, mode="rich")
    try:
        engine = view.canvas()
        text = engine._document_index.text
        start = text.index("• ☐ todo")
        end = text.index("• ☑ done") + len("• ☑ done")
        engine._doc_selection.set_range(start, end)
        clipboard = QGuiApplication.clipboard()
        clipboard.setText("<stale clipboard>")

        assert view.copy_selection_markdown(CORPUS) is True
        expected = "- [ ] todo\n- [x] done"
        assert clipboard.text() == expected
        assert view.hasSelectedText() is False
        assert parses == [False, True]
        snapshot = dict(counts)
        cached = engine._source_index

        engine._doc_selection.set_range(start, end)
        assert view.copy_selection_markdown(CORPUS) is True
        assert clipboard.text() == expected
        assert counts == snapshot
        assert parses == [False, True]
        assert engine._source_index is cached

        clipboard.setText("<unchanged>")
        assert view.copy_selection_markdown(CORPUS) is False
        assert clipboard.text() == "<unchanged>"
        assert counts == snapshot
        assert parses == [False, True]
    finally:
        view.close()
        view.deleteLater()
        qapp.processEvents()


def test_layout_only_changes_do_not_build_or_drop_source_map(qapp, palette, monkeypatch):
    counts = _geometry_counters(monkeypatch)
    parses = _parse_calls(monkeypatch)
    view = Text(CORPUS, mode="rich")
    view.resize(600, 400)
    view.show()
    qapp.processEvents()
    scale = UiScale.get_instance()
    font = UiFont.get_instance()
    old_scale = scale.factor()
    old_family = font.family()
    try:
        engine = view.canvas()
        _select_text(view, "bold")
        assert view.selected(as_source=True) == "**bold**"
        assert parses == [False, True]
        assert sum(counts.values()) > 0
        cached = engine._source_index
        key = engine._source_index_key
        snapshot = dict(counts)

        view.resize(840, 520)
        qapp.processEvents()
        engine.set_doc_inset((18, 10, 18, 10))
        qapp.processEvents()
        palette.set_theme("dark", qapp, await_ripples=False)
        qapp.processEvents()
        scale.set_factor(1.25 if old_scale < 1.25 else 1.0)
        qapp.processEvents()
        font.set_family("monospace" if old_family != "monospace" else "sans-serif")
        qapp.processEvents()
        engine.set_asset_resolver(lambda path: None)
        qapp.processEvents()
        _select_text(view, "italic")
        qapp.processEvents()
        engine.reset_selection()
        qapp.processEvents()

        assert counts == snapshot
        assert parses == [False, True]
        assert engine._source_index is cached
        assert engine._source_index_key == key

        _select_text(view, "bold")
        assert view.selected(as_source=True) == "**bold**"
        assert counts == snapshot
        assert parses == [False, True]
        assert engine._source_index is cached
    finally:
        scale.set_factor(old_scale)
        font.set_family(old_family)
        palette.set_theme("light", qapp, await_ripples=False)
        view.close()
        view.deleteLater()
        qapp.processEvents()


def test_layout_only_changes_while_map_is_absent_do_not_build(qapp, palette, monkeypatch):
    counts = _geometry_counters(monkeypatch)
    parses = _parse_calls(monkeypatch)
    view = Text(CORPUS, mode="rich")
    view.resize(600, 400)
    view.show()
    qapp.processEvents()
    scale = UiScale.get_instance()
    font = UiFont.get_instance()
    old_scale = scale.factor()
    old_family = font.family()
    try:
        engine = view.canvas()
        assert parses == [False]
        assert counts == {name: 0 for name in GEOMETRY_BUILDERS}, counts
        _select_text(view, "bold")

        view.resize(840, 520)
        qapp.processEvents()
        engine.set_doc_inset((18, 10, 18, 10))
        palette.set_theme("dark", qapp, await_ripples=False)
        qapp.processEvents()
        scale.set_factor(1.25 if old_scale < 1.25 else 1.0)
        qapp.processEvents()
        font.set_family("monospace" if old_family != "monospace" else "sans-serif")
        qapp.processEvents()
        engine.reset_selection()
        qapp.processEvents()

        assert counts == {name: 0 for name in GEOMETRY_BUILDERS}, counts
        assert parses == [False]

        _select_text(view, "bold")
        assert view.selected(as_source=True) == "**bold**"
        assert parses == [False, True]
        assert sum(counts.values()) > 0
    finally:
        scale.set_factor(old_scale)
        font.set_family(old_family)
        palette.set_theme("light", qapp, await_ripples=False)
        view.close()
        view.deleteLater()
        qapp.processEvents()


def test_content_changes_invalidate_and_no_source_modes_fall_back(qapp, palette, monkeypatch):
    counts = _geometry_counters(monkeypatch)
    parses = _parse_calls(monkeypatch)
    md_a = "## Alpha\n\nAlpha **bold** body.\n"
    md_b = "## Bravo\n\nBravo **other** body.\n"
    view = Text(md_a, mode="rich")
    try:
        engine = view.canvas()
        _select_text(view, "bold")
        assert view.selected(as_source=True) == "**bold**"
        first_cache = engine._source_index
        assert first_cache is not None
        first_parses = list(parses)
        first_geometry = dict(counts)

        view.set_markdown(md_b)
        assert engine._source_index is None
        assert engine._source_index_key is None
        assert view.source_markdown() == md_b
        _select_text(view, "other")
        assert view.selected(as_source=True) == "**other**"
        assert engine._source_index is not None and engine._source_index is not first_cache
        assert len(parses) == len(first_parses) + 2
        assert any(value > first_geometry[name] for name, value in counts.items())

        md_text = "## Gamma\n\nGamma **text** body.\n"
        view.setText(md_text)
        assert view.source_markdown() == md_text
        assert engine._source_index is None
        _select_text(view, "text")
        assert view.selected(as_source=True) == "**text**"

        host_blocks = parse_markdown_blocks(
            "## Host\n\nHost **blocks** body.\n", with_sources=False
        )
        view.set_blocks(host_blocks)
        assert view.source_markdown() == ""
        _select_text(view, "blocks")
        assert view.selected(as_source=True) == "blocks"
        assert view.selected_markdown(md_text) == "blocks"

        view.set_html("<h2>HTML</h2><p>HTML <b>host</b> body.</p>")
        assert view.source_markdown() == ""
        _select_text(view, "host")
        assert view.selected(as_source=True) == "host"
        assert view.selected_markdown(md_text) == "host"

        view.canvas().set_blocks((), resolve_asset=None)
        view.canvas().set_document(md_text)
        assert engine._document_source == md_text
        _select_text(view, "text")
        assert view.selected_markdown(md_text) == "**text**"
        view.canvas().set_blocks(host_blocks)
        assert engine._document_source == ""
        assert engine._source_index is None
    finally:
        view.close()
        view.deleteLater()
        qapp.processEvents()


def test_lazy_index_matches_display_index_for_lf_and_crlf(qapp, palette):
    for md in (CORPUS, CORPUS.replace("\n", "\r\n")):
        view = Text(md, mode="rich")
        try:
            engine = view.canvas()
            display = engine._document_index
            _select_all(view)
            copied = view.selected(as_source=True)
            lazy = engine._source_index
            assert lazy is not None
            assert lazy.text == display.text
            assert lazy.styles == display.styles
            assert lazy.roles == display.roles
            assert [
                (
                    seg.start,
                    seg.end,
                    seg.block_index,
                    seg.list_item_index,
                    seg.heading_level,
                    seg.caption,
                )
                for seg in lazy.segments
            ] == [
                (
                    seg.start,
                    seg.end,
                    seg.block_index,
                    seg.list_item_index,
                    seg.heading_level,
                    seg.caption,
                )
                for seg in display.segments
            ]
            assert all(seg.source is not None for seg in lazy.segments)
            assert "\r" not in copied
        finally:
            view.close()
            view.deleteLater()
            qapp.processEvents()


def test_crlf_lazy_copy_uses_normalized_offsets(qapp, palette):
    list_md = (
        "## Заголовок\r\n\r\n"
        "- **Файл** — имя.\r\n"
        "- **Изображение** — размер.\r\n"
    )
    view = Text(list_md, mode="rich")
    try:
        engine = view.canvas()
        text = engine._document_index.text
        start = text.index("• Файл")
        end = text.index("• Изображение — размер.") + len("• Изображение — размер.")
        engine._doc_selection.set_range(start, end)
        copied = view.selected(as_source=True)
        assert copied == "- **Файл** — имя.\n- **Изображение** — размер.\n"
        assert "\r" not in copied
    finally:
        view.close()
        view.deleteLater()
        qapp.processEvents()

    table_md = "| A | B |\r\n|---|---|\r\n| `x` | **y** |\r\n"
    view = Text(table_md, mode="rich")
    try:
        engine = view.canvas()
        for needle, expected in (("x", "`x`"), ("y", "**y**")):
            _select_text(view, needle)
            copied = view.selected(as_source=True)
            assert copied == expected
            assert "\r" not in copied
    finally:
        view.close()
        view.deleteLater()
        qapp.processEvents()


def test_arbitrary_source_mismatch_falls_back_to_plain_text(qapp, palette, monkeypatch):
    md_a = "## Alpha\n\nAlpha **bold** body.\n"
    md_b = "## Bravo\n\nBravo **bold** body.\n"
    assert len(md_a) == len(md_b)
    view = Text(md_a, mode="rich")
    try:
        engine = view.canvas()
        _select_text(view, "bold")
        counts = _geometry_counters(monkeypatch)
        parses = _parse_calls(monkeypatch)

        assert view.selected_markdown(md_b) == "bold"
        assert all(value == 0 for value in counts.values()), counts
        assert parses == []
        assert engine._source_index is None

        assert view.selected_markdown(md_a) == "**bold**"
        assert parses == [True]
        assert sum(counts.values()) > 0
        cached = engine._source_index

        assert view.selected_markdown(md_b) == "bold"
        assert engine._source_index is cached

        # The same source with different newlines is the same normalized source.
        assert view.selected_markdown(md_a.replace("\n", "\r\n")) == "**bold**"
    finally:
        view.close()
        view.deleteLater()
        qapp.processEvents()


def test_copy_selection_markdown_with_other_source_copies_plain_selection(qapp):
    md_a = "## Alpha\n\nAlpha **bold** body.\n"
    md_b = "## Bravo\n\nBravo **bold** body.\n"
    view = Text(md_a, mode="rich")
    try:
        engine = view.canvas()
        _select_text(view, "bold")
        clipboard = QGuiApplication.clipboard()
        clipboard.setText("<stale clipboard>")
        assert view.copy_selection_markdown(md_b) is True
        assert clipboard.text() == "bold"
        assert view.hasSelectedText() is False
        assert engine._source_index is None
    finally:
        view.close()
        view.deleteLater()
        qapp.processEvents()


def test_scrolling_does_not_build_or_drop_source_map(qapp, palette, monkeypatch):
    md = "\n\n".join(
        f"## Section {index}\n\nParagraph **bold** {index} with words."
        for index in range(40)
    )
    counts = _geometry_counters(monkeypatch)
    parses = _parse_calls(monkeypatch)
    area = TextScrollArea("", mode="rich")
    area.resize(340, 120)
    area.show()
    qapp.processEvents()
    area.set_markdown(md)
    qapp.processEvents()
    try:
        widget = area.text_widget
        engine = widget.canvas()
        bar = area.verticalScrollBar()
        assert bar.maximum() > 0
        assert parses == [False]
        assert counts == {name: 0 for name in GEOMETRY_BUILDERS}, counts

        bar.setValue(bar.maximum() // 3)
        qapp.processEvents()
        assert parses == [False]
        assert counts == {name: 0 for name in GEOMETRY_BUILDERS}, counts

        _select_text(widget, "Section 3")
        assert widget.selected(as_source=True) == "## Section 3"
        assert parses == [False, True]
        cached = engine._source_index
        snapshot = dict(counts)

        bar.setValue(bar.maximum() // 2)
        qapp.processEvents()
        bar.setValue(0)
        qapp.processEvents()
        assert parses == [False, True]
        assert counts == snapshot
        assert engine._source_index is cached
    finally:
        area.close()
        area.deleteLater()
        qapp.processEvents()
