# Text API

`Text` is the unified text display widget: one `QWidget`
(`src/sli_ui_toolkit/ui/widgets/text/text.py:124`), configured like `Button` —
keyword arguments (`src/sli_ui_toolkit/ui/widgets/text/text.py:137`) or a frozen
`TextConfig` (`src/sli_ui_toolkit/ui/widgets/text/text.py:62`), no subclasses. Three modes:

| `mode` | What it paints |
|--------|----------------|
| `"plain"` (default) | Static text. The replacement for the retired public `Label`. |
| `"rich"` | Read-only rich document through the painted engine: markdown, HTML subset, or pre-parsed blocks (TOC / lightbox compose in the host). |
| `"code"` | Editable painted code buffer. |

Set typography and behavior directly, or start from a registered variant when a
shared preset is useful.

```python
from sli_ui_toolkit.widgets import Text, TextConfig

title = Text("Settings", variant="group-title")
body = Text("Ready", pixel_size=12)
caption = Text("Secondary status", pixel_size=11)
custom = Text(
    config=TextConfig(
        text="Pinned",
        pixel_size=10,
        bold=True,
        color_token="accent",
        elide=True,
        minimum_width=80,
    )
)
```

**Common options** (`Text.__init__` kwargs at `src/sli_ui_toolkit/ui/widgets/text/text.py:137`; `TextConfig` carries the same fields at `src/sli_ui_toolkit/ui/widgets/text/text.py:62`):

| Option | Description |
|--------|-------------|
| `text` | Text content (first positional argument). |
| `mode` | `"plain"` (default) / `"rich"` / `"code"`; fixed at construction. |
| `variant` | Optional registered preset name (default `"body"`). |
| `family` | Font family override. |
| `pixel_size` | Font size in pixels. |
| `bold` / `italic` / `underline` / `strike_out` | Font styling flags. |
| `color` / `color_token` | Explicit `QColor` or `ThemeManager` token. |
| `alignment` | Qt alignment flags. |
| `elide` | Elide overflowing text with an ellipsis. |
| `marquee` | Scroll overflowing text left→right in a loop (wins over `elide`). |
| `minimum_width` | Minimum width used by size hints. |
| `expanding` | Use an expanding horizontal size policy. |
| `word_wrap` | Enable wrapped multiline text. |
| `wrap_anywhere` | With `word_wrap=True`, break long unspaced words too (`setWrapAnywhere`). |
| `reserve_lines` | With `word_wrap=True`, reserve at least this many lines of height (`setReserveLines`). |
| `selectable` | Enable mouse/keyboard text selection. |
| `editable` | Editable buffer (`mode="code"`). |
| `resolve_asset` | Document-mode image resolver (callable). |
| `open_external_links` | Open `http(s)` links via `QDesktopServices` (default `True`). |
| `text_key` | Translation key; retranslate repaints from it. |

**Built-in presets** (`src/sli_ui_toolkit/ui/widgets/text/variants.py:25`):

| Variant | Size | Weight | Behavior |
|---------|------|--------|----------|
| `"body"` | 12 px | Normal | Standard body text |
| `"caption"` | 11 px | Normal | Small secondary/status text |
| `"compact"` | 10 px | Normal | Dense elided text |
| `"group-title"` | 13 px | Bold | Section headers |
| `"adaptive"` | 12 px | Normal | Expanding elided text |

Register a custom variant with `register_text_variant(TextVariantSpec(...))`
(`src/sli_ui_toolkit/ui/widgets/text/variants.py:62`) and look it up with
`get_text_variant(name)` (`src/sli_ui_toolkit/ui/widgets/text/variants.py:66`).
Import both from `sli_ui_toolkit.ui.widgets.text` (they are **not** re-exported
from `sli_ui_toolkit.widgets`; the old `register_label_variant` /
`get_label_variant` names are the public re-exports).
`register_label_variant` / `get_label_variant` remain as thin delegations to
those same functions (`src/sli_ui_toolkit/ui/widgets/atomic/text_labels.py:71`,
`src/sli_ui_toolkit/ui/widgets/atomic/text_labels.py:75`), and `LabelVariantSpec`
is the same class object as `TextVariantSpec`
(`src/sli_ui_toolkit/ui/widgets/atomic/text_labels.py:38`).

**Widgets:**

| Widget | Description |
|--------|-------------|
| `Text` | The display widget: `plain` / `document` / `code` modes. |
| `TextConfig` | Frozen declarative configuration object for `Text`. |
| `TextScrollArea` | Scroll host for one `Text` (toolkit scrollbar, rounded border overlay); class at `src/sli_ui_toolkit/ui/widgets/composite/text_scroll.py:49`, import from `sli_ui_toolkit.ui.widgets.composite`. |
| `LabelVariantSpec` | Typography/color variant registry entry (alias of `TextVariantSpec`). |
| `DropZoneLabel` | Label with drag-and-drop zone visuals and file accept logic. |

See also [API_CATALOG.md](API_CATALOG.md) for the full widget index.

The internal `Label` subscribes to `ThemeManager.theme_changed` for colour-only re-themes and
disconnects and guards that subscription on Qt destruction, so a destroyed label does not
receive late theme flips after its C++ object is gone.

## `Label` is internal

`Label` and `LabelConfig` are **not** part of the public surface
(text-unification wave C): `from sli_ui_toolkit.widgets import Label` raises
`ImportError`, and neither name appears in `sli_ui_toolkit.widgets.__all__` or
`sli_ui_toolkit.__all__`. The class survives only at
`src/sli_ui_toolkit/ui/widgets/atomic/text_labels.py:79` as an internal, documented
exception (`LabelConfig` at `src/sli_ui_toolkit/ui/widgets/atomic/text_labels.py:48`), for two reasons:

- `DropZoneLabel` subclasses `Label` (`src/sli_ui_toolkit/ui/widgets/atomic/drop_zone_label.py:60`);
- three capabilities `Text` does not cover yet — native text-interaction flags
  (`setTextInteractionFlags`), plain-mode rich text with clickable anchors, and
  inline pixmaps — each tracked as its own ticket.

There are no remaining internal `Label(...)` call sites: `DropZoneLabel` is the
only subclass, and the three named gaps are the only other reason the class
stays. Its own text metrics come from `QLabel.fontMetrics()` (no raw
`QFontMetrics` construction) and its elision uses the shared `elide_to_width`,
so it adds no raw text-layout sites to the AST gate. New host code imports
`Text` and uses `mode="plain"`.

## Text (plain mode)

`mode="plain"` is the `Label` replacement (contract:
`docs/dev/TEXT_UNIFICATION.md`): same keyword options, same variant registry,
same pixels for unselected text.

```python
from sli_ui_toolkit.widgets import Text, TextConfig

caption = Text("Secondary status", variant="caption", elide=True)
note = Text(config=TextConfig(text="Pinned", bold=True, selectable=True))
```

- `elided_width_for(shown)` returns the smallest widget width at which an eliding `Text` paints `shown` in full; the
  10 px elision padding and Qt `elidedText` rounding stay inside the widget, so a host can set a minimum width for a
  shortened label without re-deriving either.
- Every other widget elides through `ui/widgets/text/elide.py` (`elide_to_width`, or `elide_spans_to_width` for
  styled inline spans); a widget never appends its own ellipsis or calls `QFontMetrics.elidedText` directly.
- `mode="rich"` renders a read-only rich document through the painted engine (markdown, HTML via `set_html`, or pre-parsed blocks via `set_blocks`). One markdown behavior everywhere — `Text(md, mode="rich")`, `Text.set_markdown`, `RichTextView.setMarkdown`, `MarkdownHelpDialog` and `parse_help_blocks` all use `parse_markdown_blocks`: CommonMark+GFM with no separate help subset. Display parses skip source geometry; exact source geometry for copy-as-Markdown is built once lazily on the first copy and cached until content changes (layout/theme/scale/font changes keep it); a `selected_markdown(source)` argument that differs from the retained page source falls back to the plain selected text instead of slicing stale offsets:
  `Text(md, mode="rich", resolve_asset=...)`, `set_markdown(md)`,
  `set_blocks(blocks)`, `anchor_y(anchor)` (content y, `None` if absent),
  `scroll_to_text(query)` (selects the first match, returns its content y or
  `None`), `selected_markdown(source)` — the *selected* fragment of the page
  markdown (`selected_plain_text()` when the blocks carry no source),
  `copy_selection()` / `copy_selection_markdown(source)` — copy to the
  clipboard **and drop the selection** (the standard copy rule; host menus call
  these instead of setting the clipboard themselves). `set_resolve_asset(fn)` replaces the
  image resolver and re-lays out. Text never scrolls: wrap it in a
  `QScrollArea`; a change in content height re-lays out the host.
  Markdown uses the markdown-it token adapter: ATX/setext headings, paragraphs,
  nested blockquotes with a left rule, thematic breaks, fenced and indented
  code, nested lists (task checkboxes and ordered-list `start` numbers kept),
  emphasis/strikethrough, links/autolinks, hard/soft breaks, GFM pipe tables
  with per-column alignment, `:::figure{...}` blocks and `{#anchor}` heading
  suffixes. Inline HTML reuses the `set_html` inline style subset (`b`/`strong`,
  `i`/`em`, `u`, `s`/`strike`/`del`, `sub`, `sup`, `mark`, `code`, `a[href]`,
  `span`/`font` inline CSS and `<br>`); inline images inside a text run
  degrade to alt text, interactive `details`/`summary` renders as ordinary
  paragraphs, and `<style>` class rules do not apply to markdown-inline HTML.
- `set_html(html)` adapts an HTML subset into the same document blocks (one
  painted engine, not QLabel/QTextDocument): paragraphs and headings with
  inline spans, `blockquote` (nested blocks), `hr`, `figure`/`figcaption` and
  sized `img` through the same `resolve_asset` path, lists with nested
  `ul`/`ol` and `<li><p>`, tables with `caption`/`thead`/`tbody`/`tfoot`/
  align/`colspan`, fenced `pre`, and inline `b`/`strong`, `i`/`em`, `u`,
  `s`/`strike`/`del`, `sub`/`sup`, `mark`, `code`, `a[href]`, `span`,
  `font[color]`; inline CSS declarations and simple `<style>` class/element/id
  rules map `color`, `font-weight`, `font-style`, `text-decoration`/
  `text-decoration-line`, `vertical-align`, `background-color` and
  `text-align` (inline > class > tag default; invalid values ignored).
  Unsupported: `rowspan` merging (the cell stays in its row), full CSS/layout
  (font-size, borders, margins, descendant/attribute/pseudo selectors, linked
  stylesheets), `col`/`colgroup` widths, `dl`/`dt`/`dd` semantics and
  interactive `details`/`summary` (content stays visible as paragraphs), and
  inline images (an `img` is always a block).
- `mode="code"` is the painted code editor: `Text(src, mode="code",
  editable=True)`, `set_editing(bool)`, `is_editing()`,
  `set_line_number_start(n)`.
- Both engine modes share `selectedText()`, `hasSelectedText()`,
  `selectAll()`/`select_all_text()`, `clear_selection()` and
  `selected_plain_text()`. Forwarded signals: `textChanged` (code edits),
  `linkActivated(str)`, `imageActivated(str)`, `selectionChanged` (on value
  change, either mode) — signals at `src/sli_ui_toolkit/ui/widgets/text/text.py:127-132`;
  engine-mode accessors at `src/sli_ui_toolkit/ui/widgets/text/text.py:438-639`.
- `textContextMenuRequested(QPoint)` (global position) fires on right-click in
  every mode; the built-in label menu still opens for plain `selectable=True`.
- `open_external_links` (default `True`, ctor kwarg / `TextConfig` field /
  `set_open_external_links`): `http(s)` links in engine modes also open via
  `QDesktopServices`; `linkActivated` is emitted either way.
- Engine typography: code mode honors `pixel_size`, `bold`, `italic`,
  `underline`, `strike_out`, `family` and the variant's `pixel_size`/`bold`;
  rich mode honors `pixel_size` and `family` for body text. `color` /
  `color_token` set the code-mode base color (syntax colors stay).
- Rich-mode ink: the body reads the label family's `label.text` and a figure
  caption `label.text.muted` (it used to borrow `dialog.text` and
  `list_item.text.rating`); a host palette without those keys falls back to
  `WindowText` (`src/sli_ui_toolkit/ui/widgets/text/engine/layout/builder.py:179`,
  `src/sli_ui_toolkit/ui/widgets/text/engine/layout/builder.py:535`,
  `src/sli_ui_toolkit/ui/widgets/text/text.py:1070`).
- Rich-mode height: the layout excludes the `BLOCK_SPACING` charged after the
  last block (`LayoutResult.height` = content bottom minus that trailing gap,
  floored at zero), so text does not reserve an asymmetric blank bottom band;
  interior gaps between blocks remain. Hosts own outer padding (`set_doc_inset`).
  `tests/test_tooltip_height.py`, `tests/test_rich_text_view.py`.
- Plain mode wrapped layout: `wrap_anywhere=True` (setter `setWrapAnywhere`)
  selects `QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere`, so a single long
  word breaks onto multiple lines. `reserve_lines=N` (setter `setReserveLines`)
  makes `heightForWidth` and the size hints report
  `max(wrapped_lines, N) × lineSpacing` and paints the first line at the top of
  the reserved block, leaving the remaining lines blank. Both share
  `ui/widgets/text/plain.py` with `ButtonRow`; defaults (`False`, `0`) keep the
  historic `Label` geometry and paint exactly.
- Plain mode hover: I-beam only over glyphs, Arrow over empty space (for
  `selectable=True`). A press anywhere in a selectable/document/code surface
  anchors at the nearest painted boundary and starts a drag selection; the
  strict glyph hit-test governs only the cursor/link promise, and the cursor
  shape follows the glyph hit-test during the drag too.
- `selectable=True` adds mouse drag, double-click word selection, `Ctrl+A`,
  `Ctrl+C`, arrow/Home/End keys with Shift, Shift+click extending the current
  anchor (or the pre-click caret when collapsed), and the right-click Copy /
  Select all menu. `selectionChanged` fires on each change. Engine `rich` and
  `code` modes share the same Shift+click rule; in rich mode a Shift+click on
  a link extends the selection instead of activating the link.
- Known gap vs the internal `Label`: `sizeHint()` of a wrapped text is the
  single-line width, not `QLabel`'s area-balanced hint. Layouts should rely on
  `heightForWidth()`, which matches `Label`.
- `register_text_variant` owns the registry (`src/sli_ui_toolkit/ui/widgets/text/variants.py:62`);
  `register_label_variant` delegates to it under the old name
  (`src/sli_ui_toolkit/ui/widgets/atomic/text_labels.py:71`).

## Rich document block model

Hosts that build content for `Text(..., mode="rich").set_blocks(blocks)` or
index help pages (TOC, search) use the public block model and parsers exported
from `sli_ui_toolkit.widgets` (also re-exported from
`sli_ui_toolkit.ui.widgets.text`). These are the same classes and functions
the internal engine (`ui.widgets.text.engine.markdown`, `html_blocks`,
`mdit_blocks`) uses:

```python
from sli_ui_toolkit.widgets import (
    HeadingBlock,
    InlineKind,
    InlineSpan,
    ParagraphBlock,
    RichTextView,
    Text,
    blocks_to_plain_text,
    collect_heading_anchors,
    parse_html_blocks,
    parse_markdown_blocks,
)

md = "# Install {#install}\n\nBody text with **bold** and ~~strike~~.\n"
blocks = parse_markdown_blocks(md)
assert isinstance(blocks[0], HeadingBlock)

view = Text(md, mode="rich")      # or view.set_markdown(md)
pane = RichTextView()
pane.setMarkdown(md)               # same parser, same blocks
assert "Install" in view.plain_text()
assert ("install", "Install") in collect_heading_anchors(blocks)
plain = blocks_to_plain_text(blocks)
```

**Block types** (frozen dataclasses; `HelpBlock` is their union):
`HeadingBlock` (`level`, `text`, optional `anchor`), `ParagraphBlock`,
`CodeBlock` (`lines`, `language`), `ListBlock` (`ordered`, `items`, nested
blocks/start), `ImageBlock` (`alt`, `path`), `FigureBlock` (`alt`, `path`,
`caption`, side/width), `TableBlock` (rows, header, caption, alignments,
colspans), `BlockquoteBlock` (`children`), and `HrBlock`. Inline runs are
`InlineSpan(kind: InlineKind, text: str, ...)` where `InlineKind` is `TEXT`,
`BOLD`, `ITALIC`, `CODE`, `LINK` or `STRIKE`.

**Parsers and helpers:**
- `parse_markdown_blocks(markdown, *, with_sources=True) -> tuple[HelpBlock, ...]`
  — the single markdown-it CommonMark+GFM adapter used by every
  markdown/help entry point (headings, paragraphs, blockquotes, thematic
  breaks, code, lists, task lists, strikethrough, links/autolinks, tables,
  `:::figure`, `{#anchor}`), with `SegmentSource` geometry for exact
  copy-as-Markdown. The default stays eager for direct callers;
  `with_sources=False` skips all source-geometry construction (`sources` stay
  empty) for display parsing.
- `parse_help_blocks(markdown) -> tuple[HelpBlock, ...]` — deprecated
  compatibility alias for `parse_markdown_blocks`; returns identical blocks.
- `parse_html_blocks(html) -> tuple[HelpBlock, ...]` — the HTML subset
  adapter used by `set_html` / `set_blocks` consumers.
- `collect_heading_anchors(blocks) -> tuple[tuple[str, str], ...]` —
  `(anchor_id, title)` pairs for headings that expose an anchor.
- `blocks_to_plain_text(blocks) -> str` — flattened plain text for copy or
  search.

`Text.set_blocks(blocks)` is the rich-mode entry point for pre-parsed blocks;
`set_markdown(md)` / `set_html(html)` remain the source-text entry points.
