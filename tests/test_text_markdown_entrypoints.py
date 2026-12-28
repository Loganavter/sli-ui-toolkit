"""One markdown parser across every text/help entry point (U2, 2026-12-27).

``parse_markdown_blocks`` (markdown-it CommonMark+GFM with U1 exact
``SegmentSource`` geometry) is the only markdown parser. ``parse_help_blocks``
is a compatibility alias, and every rich/help surface routes through it.
"""

from __future__ import annotations

import pytest

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT
from sli_ui_toolkit.ui.managers.theme_manager import ThemeManager
from sli_ui_toolkit.ui.widgets.text.engine import canvas as canvas_module
from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    BlockquoteBlock,
    CodeBlock,
    HeadingBlock,
    HrBlock,
    ImageBlock,
    InlineKind,
    ListBlock,
    TableBlock,
    blocks_to_plain_text,
    collect_heading_anchors,
    parse_help_blocks,
)
from sli_ui_toolkit.ui.widgets.text.engine.markdown_copy import markdown_for_range
from sli_ui_toolkit.ui.widgets.text.engine.mdit_blocks import parse_markdown_blocks
from sli_ui_toolkit.ui.widgets.text.engine.text_index import (
    assert_index_matches_blocks,
    build_text_index,
)
from sli_ui_toolkit.widgets import (
    MarkdownHelpDialog,
    RichTextView,
    Text,
    parse_html_blocks,
)
from tests.markdown_corpus import (
    FIGURE_CAPTION_BLOCK_MD,
    STANDALONE_IMAGE_BLOCK_MD,
)

GFM_DOC = """# Install {#install}

A line with **bold**, *italic*, ~~strike~~, `code`, and [a link](https://example.invalid).
Auto: https://example.org/path.

> Quoted paragraph with `inline code`.
> Second quoted line.

---

- [ ] todo item
- [x] done item
- nested:
  - inner item

3. ordered start
4. fourth

| Name | Value |
|:--|--:|
| `alpha` | **bold** |
| beta | ~~gone~~ |

```python
print("hello")
```
""" + "\n" + FIGURE_CAPTION_BLOCK_MD + "\n" + STANDALONE_IMAGE_BLOCK_MD


@pytest.fixture
def palette(qapp):
    manager = ThemeManager.get_instance()
    manager.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    yield manager
    manager.register_palettes({}, {})


def test_alias_exports_and_single_parser(qapp):
    from sli_ui_toolkit import widgets as public
    from sli_ui_toolkit.ui.widgets import text as text_pkg
    from sli_ui_toolkit.ui.widgets.text.engine import document

    assert public.parse_help_blocks is parse_help_blocks
    assert text_pkg.parse_help_blocks is parse_help_blocks
    assert document.parse_help_blocks is parse_help_blocks
    assert public.parse_markdown_blocks is parse_markdown_blocks
    assert text_pkg.parse_markdown_blocks is parse_markdown_blocks
    assert document.parse_markdown_blocks is parse_markdown_blocks

    md = GFM_DOC
    assert parse_help_blocks(md) == parse_markdown_blocks(md)
    blocks = parse_help_blocks(md)
    kinds = {type(b) for b in blocks}
    assert HeadingBlock in kinds
    assert BlockquoteBlock in kinds
    assert HrBlock in kinds
    assert ListBlock in kinds
    assert TableBlock in kinds
    assert CodeBlock in kinds
    assert ImageBlock in kinds

    # No duplicate parser implementation: the alias body forwards only.
    import inspect
    import sli_ui_toolkit.ui.widgets.text.engine.markdown as markdown_module

    src = inspect.getsource(markdown_module.parse_help_blocks)
    assert "parse_markdown_blocks(markdown)" in src
    assert "_line_layout" not in src


def test_gfm_constructs_and_sources_on_all_entrypoints(qapp, palette):
    md = GFM_DOC
    expected = parse_markdown_blocks(md)
    display_expected = parse_markdown_blocks(md, with_sources=False)

    text_ctor = Text(md, mode="rich")
    text_method = Text("", mode="rich")
    text_method.set_markdown(md)
    text_engine = Text("", mode="rich")
    text_engine.canvas().set_document(md)
    pane = RichTextView()
    pane.setMarkdown(md)
    from sli_ui_toolkit.ui.widgets.composite.markdown_help_dialog import (
        MarkdownHelpSection,
    )

    section = MarkdownHelpSection(order=0, slug="install", title="Install", body_md=md)
    dialog = MarkdownHelpDialog(sections=[section], title="Help")

    for view in (text_ctor, text_method, text_engine, pane):
        canvas = view.label.canvas() if hasattr(view, "label") else view.canvas()
        assert canvas._document_blocks == display_expected
        assert all(not block.sources for block in canvas._document_blocks)
        plain = view.plain_text() if hasattr(view, "plain_text") else view.toPlainText()
        assert plain == blocks_to_plain_text(expected)
        assert "~~strike~~" not in plain
        assert "strike" in plain
        assert "todo item" in plain
        assert "Quoted paragraph" in plain
        assert "Caption with emphasis" in plain

    assert ("install", "Install") in collect_heading_anchors(expected)
    assert len(dialog._pages) == 1
    dialog_page = dialog._pages[0]
    assert isinstance(dialog._pages[0].canvas()._document_blocks, tuple)
    assert "strike" in dialog_page.plain_text()
    assert "Caption with emphasis" in dialog_page.plain_text()


def test_catalog_markdown_help_dialog_toc_uses_unified_parser():
    from sli_ui_toolkit.ui.widgets.composite.markdown_help_dialog import (
        build_toc_markdown,
    )

    md = "### One {#one}\n\nBody\n\n### Two {#two}\n\nBody\n"
    toc = build_toc_markdown(md, title="On this page")
    assert "- [One](#one)" in toc
    assert "- [Two](#two)" in toc


def test_copy_as_markdown_source_slices_exact_across_entrypoints(qapp, palette):
    md = "## Title {#title}\n\nA **bold** and ~~struck~~ line.\n\n- [x] done\n"
    expected = parse_markdown_blocks(md)
    display_expected = parse_markdown_blocks(md, with_sources=False)
    index = build_text_index(expected)
    assert_index_matches_blocks(expected, index)

    view = Text(md, mode="rich")
    view.resize(600, 400)
    view.show()
    qapp.processEvents()
    engine = view.canvas()
    assert engine._document_blocks == display_expected

    for plain, source in (
        ("Title", "## Title"),
        ("bold", "**bold**"),
        ("struck", "~~struck~~"),
        ("• ☑ done", "- [x] done"),
    ):
        start = index.text.index(plain)
        assert markdown_for_range(index, md, start, start + len(plain)).rstrip("\n") == source

    plain_text = view.plain_text()
    assert "Title" in plain_text
    assert "bold" in plain_text
    assert "struck" in plain_text
    assert ("title", "Title") in collect_heading_anchors(expected)


def test_rich_text_view_and_text_share_one_layout_and_cache(qapp, palette, monkeypatch):
    calls: list[tuple] = []
    real = canvas_module.layout_document

    def counted(*args, **kwargs):
        calls.append((args, kwargs))
        return real(*args, **kwargs)

    monkeypatch.setattr(canvas_module, "layout_document", counted)
    md = "# One\n\n" + "\n\n".join(f"Paragraph {i} with words." for i in range(20))
    view = Text(md, mode="rich")
    view.resize(500, 300)
    view.show()
    qapp.processEvents()
    first = len(calls)
    assert first > 0
    calls.clear()
    view.set_markdown(md + "\n\nMore.")
    assert len(calls) == 1
    calls.clear()
    view.set_markdown(md + "\n\nMore.")
    assert len(calls) == 1
    engine = view.canvas()
    cached = engine._document_layout
    engine._relayout_document()
    assert engine._document_layout is cached
    assert len(calls) == 1

    pane = RichTextView()
    pane.resize(500, 300)
    pane.show()
    qapp.processEvents()
    calls.clear()
    pane.setMarkdown(md)
    assert len(calls) == 1


def test_html_and_preparsed_blocks_still_work(qapp, palette):
    blocks = parse_markdown_blocks("# From blocks\n\nBody with `code`.\n")
    view = Text("", mode="rich")
    view.set_blocks(blocks)
    assert "From blocks" in view.plain_text()
    assert view.source_markdown() == ""

    html = "<h1>From HTML</h1><p>Body <b>bold</b>.</p>"
    html_blocks = parse_html_blocks(html)
    assert html_blocks
    view.set_html(html)
    assert "From HTML" in view.plain_text()

    pane = RichTextView()
    pane.setHtml(html)
    assert "From HTML" in pane.toPlainText()
    pane.setPlainText("line 1\nline 2")
    assert "line 1" in pane.toPlainText()


def test_docs_quick_start_matches_behavior():
    from pathlib import Path

    labels = Path("docs/user/LABELS_API.md").read_text(encoding="utf-8")
    catalog = Path("docs/user/API_CATALOG.md").read_text(encoding="utf-8")
    assert "parse_help_blocks(markdown) -> tuple[HelpBlock, ...]` — deprecated" in labels
    assert "no separate help subset" in labels
    assert "deprecated alias" in catalog
    assert "deprecated alias of `parse_markdown_blocks`" in catalog


def _fresh_prewarm_probe(warm: bool, md: str) -> dict:
    code = """
import json, sys
from PySide6.QtWidgets import QApplication
app = QApplication([])
from sli_ui_toolkit import FLUENT_LIGHT, FLUENT_DARK
from sli_ui_toolkit.ui.managers.theme_manager import ThemeManager
ThemeManager.get_instance().register_palettes(FLUENT_LIGHT, FLUENT_DARK)
from sli_ui_toolkit import widgets as public
from sli_ui_toolkit.ui.widgets.text.engine import mdit_blocks as M
before_import = "markdown_it" in sys.modules
if __WARM__:
    M.prewarm_markdown()
    M.prewarm_markdown()
after_prewarm = "markdown_it" in sys.modules
md = __MD__
snapshot = set(sys.modules)
view = public.Text(md, mode="rich")
loaded_by_text = sorted(set(sys.modules) - snapshot)
snapshot = set(sys.modules)
blocks = public.parse_markdown_blocks(md)
loaded_by_parse = sorted(set(sys.modules) - snapshot)
print(json.dumps({
    "before_import": before_import,
    "after_prewarm": after_prewarm,
    "mdurl_loaded": "mdurl" in sys.modules,
    "md_not_none": M._MD is not None,
    "loaded_by_parse": loaded_by_parse,
    "loaded_by_text": loaded_by_text,
    "plain": view.plain_text(),
    "blocks": repr(blocks),
}))
""".replace("__WARM__", repr(warm)).replace("__MD__", repr(md))
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path

    env = dict(os.environ)
    env.update(
        QT_QPA_PLATFORM="offscreen",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH=str(Path("src").resolve()),
    )
    out = subprocess.check_output(
        [sys.executable, "-c", code], env=env, text=True
    )
    return json.loads(out)


def test_prewarm_markdown_is_lazy_opt_in_idempotent_and_parity(qapp, palette, monkeypatch):
    import sys
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path

    from sli_ui_toolkit.ui.widgets.text.engine import mdit_blocks as M

    assert "prewarm_markdown" in M.__all__
    md = GFM_DOC
    cold = _fresh_prewarm_probe(False, md)
    warm = _fresh_prewarm_probe(True, md)

    assert cold["before_import"] is False
    assert warm["before_import"] is False
    assert warm["after_prewarm"] is True
    assert warm["mdurl_loaded"] is True
    assert warm["md_not_none"] is True
    assert any("markdown_it" in name or "mdurl" in name for name in cold["loaded_by_text"])
    assert not any("markdown_it" in name or "mdurl" in name for name in cold["loaded_by_parse"])
    assert not any(
        "markdown_it" in name or "mdurl" in name
        for name in warm["loaded_by_parse"] + warm["loaded_by_text"]
    )
    assert warm["blocks"] == cold["blocks"]
    assert warm["plain"] == cold["plain"]

    doc = Path("docs/user/CONFIGURATION.md").read_text(encoding="utf-8")
    assert "from sli_ui_toolkit.ui.widgets.text.engine.mdit_blocks import prewarm_markdown" in doc
    assert "prewarm_markdown()" in doc

    calls: list[int] = []
    real = M._make_parser

    def counted():
        calls.append(1)
        return real()

    monkeypatch.setattr(M, "_MD", None)
    monkeypatch.setattr(M, "_make_parser", counted)
    assert "markdown_it" in sys.modules
    M.prewarm_markdown()
    parser = M._MD
    M.prewarm_markdown()
    assert len(calls) == 1
    assert M._MD is parser

    monkeypatch.setattr(M, "_MD", None)
    calls.clear()
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: M.prewarm_markdown(), range(8)))
    assert len(calls) == 1
    assert M.parse_markdown_blocks(md) == parse_markdown_blocks(md)
