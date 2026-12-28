"""Deterministic structural cost contract for markdown display and copy paths.

These checks count calls, not wall-clock time: display parses never invoke
source geometry, layout/appearance changes never parse or build geometry, and
the first copy appears source geometry once while later copies reuse the map.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT
from sli_ui_toolkit.managers import UiFont, UiScale
from sli_ui_toolkit.ui.managers.theme_manager import ThemeManager
from sli_ui_toolkit.ui.widgets.text.engine import canvas as canvas_module
from sli_ui_toolkit.ui.widgets.text.engine import mdit_blocks
from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    BlockquoteBlock,
    ListBlock,
    blocks_to_plain_text,
)
from sli_ui_toolkit.ui.widgets.text.engine.mdit_blocks import parse_markdown_blocks
from sli_ui_toolkit.ui.widgets.text.engine.text_index import build_text_index
from sli_ui_toolkit.widgets import Text

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "docs/user/API_CATALOG.md"
CORPUS = (
    "# Heading {#heading}\n\n"
    "Paragraph with **bold**, *italic*, `code`, [link](https://example.invalid), "
    "and <b>html</b>.\n\n"
    "- [ ] todo\n- [x] done\n- plain item\n\n"
    "| Name | Value |\n|---|---|\n| `alpha` | **bold** |\n| short |  |\n\n"
    "```python\nprint('hello')\n```\n\n"
    ":::figure{side=right width=320}\n![Alt](assets/a.png)\nCaption *em*\n:::\n\n"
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


def _inline_span_container_counts(monkeypatch) -> dict[int, int]:
    counts: dict[int, int] = {}
    real = mdit_blocks._inline_spans

    def counted(children):
        if children:
            key = id(children)
            counts[key] = counts.get(key, 0) + 1
        return real(children)

    monkeypatch.setattr(mdit_blocks, "_inline_spans", counted)
    return counts


def _parse_calls(monkeypatch) -> list[bool]:
    calls: list[bool] = []
    real = canvas_module.parse_markdown_blocks

    def counted(markdown, *args, **kwargs):
        calls.append(bool(kwargs.get("with_sources", True)))
        return real(markdown, *args, **kwargs)

    monkeypatch.setattr(canvas_module, "parse_markdown_blocks", counted)
    return calls


def _walk(blocks):
    for block in blocks:
        yield block
        if isinstance(block, BlockquoteBlock):
            yield from _walk(block.children)
        elif isinstance(block, ListBlock):
            for nested in block.nested:
                yield from _walk(nested)


def test_display_parse_has_zero_geometry_and_no_duplicate_inline_spans(monkeypatch):
    counts = _geometry_counters(monkeypatch)
    containers = _inline_span_container_counts(monkeypatch)
    document = CATALOG.read_text(encoding="utf-8")

    blocks = parse_markdown_blocks(document, with_sources=False)

    assert counts == {name: 0 for name in GEOMETRY_BUILDERS}, counts
    assert all(block.sources == () for block in _walk(blocks))
    assert containers, "the corpus must contain inline containers"
    assert max(containers.values()) == 1, "a container must call _inline_spans once"
    assert len(containers) > 0

    counts = _geometry_counters(monkeypatch)
    containers.clear()
    parse_markdown_blocks(document)
    assert max(containers.values()) == 1, "eager parsing must not duplicate _inline_spans"
    assert counts["inline_geometry"] > 0


def test_display_parse_strips_sources_while_public_default_stays_eager():
    eager = parse_markdown_blocks(CORPUS)
    display = parse_markdown_blocks(CORPUS, with_sources=False)
    assert any(block.sources for block in _walk(eager))
    assert all(block.sources == () for block in _walk(display))
    assert blocks_to_plain_text(eager) == blocks_to_plain_text(display)
    eager_index = build_text_index(eager)
    display_index = build_text_index(display)
    assert eager_index.text == display_index.text
    assert eager_index.styles == display_index.styles
    assert eager_index.roles == display_index.roles


def test_layout_width_scale_and_theme_never_parse_or_build_geometry(
    qapp, palette, monkeypatch
):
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

        for width in (840, 520, 700):
            view.resize(width, 400)
            qapp.processEvents()
        engine.set_doc_inset((16, 8, 16, 8))
        qapp.processEvents()
        scale.set_factor(1.25 if old_scale < 1.25 else 1.0)
        qapp.processEvents()
        font.set_family("monospace" if old_family != "monospace" else "sans-serif")
        qapp.processEvents()
        palette.set_theme("dark", qapp, await_ripples=False)
        qapp.processEvents()
        engine.set_asset_resolver(lambda path: None)
        qapp.processEvents()
        engine._relayout_document()
        qapp.processEvents()

        assert parses == [False]
        assert counts == {name: 0 for name in GEOMETRY_BUILDERS}, counts
    finally:
        scale.set_factor(old_scale)
        font.set_family(old_family)
        palette.set_theme("light", qapp, await_ripples=False)
        view.close()
        view.deleteLater()
        qapp.processEvents()


def test_first_copy_builds_geometry_at_most_once_and_second_copy_reuses(
    qapp, palette, monkeypatch
):
    counts = _geometry_counters(monkeypatch)
    parses = _parse_calls(monkeypatch)
    containers = _inline_span_container_counts(monkeypatch)
    view = Text(CORPUS, mode="rich")
    try:
        engine = view.canvas()
        assert parses == [False]
        counts.update({name: 0 for name in GEOMETRY_BUILDERS})
        containers.clear()
        text = engine._document_index.text
        start = text.index("bold")
        engine._doc_selection.set_range(start, start + len("bold"))

        first = view.selected(as_source=True)
        assert first == "**bold**"
        assert parses == [False, True]
        assert counts["inline_geometry"] > 0
        assert max(containers.values()) == 1, "geometry build must not duplicate inline spans"
        snapshot = dict(counts)
        container_snapshot = dict(containers)

        second = view.selected(as_source=True)
        assert second == first
        assert parses == [False, True]
        assert counts == snapshot
        assert containers == container_snapshot
    finally:
        view.close()
        view.deleteLater()
        qapp.processEvents()
