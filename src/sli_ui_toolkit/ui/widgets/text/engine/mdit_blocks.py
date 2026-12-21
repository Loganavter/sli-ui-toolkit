"""markdown-it tokens -> the document engine's blocks (CommonMark + GFM).

The base parse is ``markdown-it-py`` (MIT): a full CommonMark token stream
plus the GFM components the controlled parser never had (lheading/setext,
blockquote, thematic break, task lists, strikethrough, autolink, pipe
tables). Our own extensions stay ours, layered on top rather than inside
the parse:

* ``:::figure{...}`` blocks are cut out of the source BEFORE parsing and
  spliced back as ``FigureBlock`` in document order. The splitter is
  fence-aware: a directive line inside a backtick/tilde code fence or an
  indented code block stays code, and a code fence inside a figure body
  keeps its lines together;
* ``{#anchor}`` heading suffixes are read off the heading text here.

Supported markdown mapping:

* headings, setext headings, paragraphs, thematic breaks, blockquotes
  (nested; rendered indented under a left separator rule), fenced and
  indented code blocks, bullet and ordered lists (nested blocks, task-list
  checkboxes, and ordered-list ``start`` numbers preserved on
  ``ListBlock.start``), links, autolinks, emphasis/strong/strikethrough,
  inline code and hard/soft breaks;
* GFM pipe tables with header cells and per-cell alignment
  (``:--``/``--:``/``:-:``) propagated to ``TableBlock.aligns``;
* DOM-like HTML blocks through the ``html_blocks`` adapter;
* inline HTML reuses the ``html_blocks`` inline tag/style rules:
  ``b``/``strong``, ``i``/``em``, ``u``, ``s``/``strike``/``del``,
  ``sub``/``sup``, ``mark``, ``code``, ``a[href]``, ``span``/``font``
  with inline ``style`` declarations (color, font-weight, font-style,
  text-decoration, vertical-align, background-color), and ``br`` as a
  real line break. Inline HTML is malformed-tolerant: unclosed tags close
  at the paragraph end, stray closing tags are ignored, and unsupported
  tags remain transparent (their text keeps the surrounding spans).

Deliberately unsupported / not modelled: inline images inside a text run
degrade to their alt text (only a standalone image becomes ``ImageBlock``);
interactive ``details``/``summary`` content renders as ordinary paragraphs;
``<style>`` class rules are not applied to markdown-inline HTML; HTML
inside fenced/indented code stays literal code. Bare URLs are linkified by
our own tail-trimming rules (the GFM linkify rule needs the separate
linkify-it dependency; the text-token split here is the same rule set the
old scanner applied).
"""

from __future__ import annotations

import re
from dataclasses import replace

from .html_blocks import (
    _INLINE_TAGS,
    _Inline,
    _InlineStyle,
    _Node,
    _inline_html_style,
    _kind_for,
    _normalize_align,
    _parse_declarations,
    _parse_inline_html_events,
    parse_html_blocks,
)
from .markdown import (
    BlockquoteBlock,
    CodeBlock,
    HeadingBlock,
    HelpBlock,
    HrBlock,
    ImageBlock,
    FigureBlock,
    InlineKind,
    InlineSpan,
    ListBlock,
    ParagraphBlock,
    TableBlock,
    parse_inline,
    spans_to_plain,
)

__all__ = ["parse_markdown_blocks"]

_FIGURE_OPEN_RE = re.compile(r"^:::figure(?:\{(?P<attrs>[^}]*)\})?\s*$", re.IGNORECASE)
_FENCE_OPEN_RE = re.compile(r"^ {0,3}(?P<fence>`{3,}|~{3,})(?P<info>.*)$")
_FENCE_CLOSE_RE = re.compile(r"^ {0,3}(?P<fence>`{3,}|~{3,})[ \t]*$")
_ATTR_RE = re.compile(r"(?P<key>[a-zA-Z_]+)\s*=\s*(?P<val>[^\s=]+)")
_IMAGE_RE = re.compile(r"^!\[(?P<alt>[^\]]*)\]\((?P<path>[^)]+)\)\s*$")
_ANCHOR_TAIL_RE = re.compile(r"\s*\{#([-\w:.]+)\}\s*$")
_AUTOLINK_PREFIXES = ("http://", "https://", "www.")
_AUTOLINK_TRAILING = ".,;:!?"


def _parse_attrs(raw: str | None) -> dict[str, str]:
    if not raw:
        return {}
    return {m.group("key"): m.group("val") for m in _ATTR_RE.finditer(raw)}


def _ensure_vendored() -> None:
    """Register the vendored packages under their real import names.

    The vendored tree imports itself absolutely (``from markdown_it...``),
    so it only resolves when it IS the ``markdown_it`` package - register
    both vendored packages under those names before importing, and they
    stay self-contained wherever the toolkit src tree sits on sys.path.
    """
    import importlib.util
    import sys

    for name in ("mdurl", "markdown_it"):
        if name in sys.modules:
            continue
        full = f"sli_ui_toolkit._vendor.{name}"
        spec = importlib.util.find_spec(full)
        if spec is None or spec.loader is None:
            continue
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        sys.modules[full] = module
        spec.loader.exec_module(module)


def _make_parser():
    # Vendored (MIT) - see _vendor/README.md: hosts import the toolkit from
    # a sibling checkout, so its parser must travel with it.
    _ensure_vendored()
    from markdown_it import MarkdownIt

    md = MarkdownIt("commonmark")
    md.enable(["table", "strikethrough"])
    md.options["tasklists"] = True
    md.options["alerts"] = True
    md.options["strikethrough_single_tilde"] = True
    md.options["html"] = True
    return md


_MD = None


def _parser():
    global _MD
    if _MD is None:
        _MD = _make_parser()
    return _MD


# -- figure segments (our extension, cut before the CommonMark parse) -------


def _figure_block(attrs: dict[str, str], body_lines: list[str]) -> FigureBlock:
    """One ``:::figure`` body -> FigureBlock (geometry-free twin of the old parser's)."""
    alt = ""
    path = ""
    caption_parts: list[str] = []
    for raw in body_lines:
        stripped = raw.strip()
        if not stripped:
            continue
        image = _IMAGE_RE.match(stripped)
        if image and not path:
            alt = image.group("alt")
            path = image.group("path").strip()
            continue
        caption_parts.append(stripped)
    side = attrs.get("side", "block").lower()
    if side not in {"block", "center", "left", "right"}:
        side = "block"
    width: int | None = None
    width_percent: float | None = None
    raw_w = attrs.get("width")
    if raw_w is not None:
        raw_w = raw_w.strip()
        if raw_w.endswith("%"):
            try:
                width_percent = max(1.0, min(100.0, float(raw_w[:-1].strip())))
            except ValueError:
                width_percent = None
        else:
            try:
                width = max(1, int(raw_w))
            except ValueError:
                width = None
    height: int | None = None
    raw_h = attrs.get("height")
    if raw_h is not None:
        try:
            height = max(1, int(raw_h.strip()))
        except ValueError:
            height = None
    caption_spans = parse_inline(" ".join(caption_parts)) if caption_parts else ()
    return FigureBlock(
        alt=alt, path=path, caption=spans_to_plain(caption_spans),
        caption_spans=caption_spans,
        side=side, width=width, width_percent=width_percent, height=height,
    )


def _fence_opener(line: str) -> tuple[str, int] | None:
    """CommonMark code-fence opener -> ``(fence_char, length)`` or None."""
    match = _FENCE_OPEN_RE.match(line)
    if match is None:
        return None
    fence = match.group("fence")
    if fence[0] == "`" and "`" in match.group("info"):
        return None
    return fence[0], len(fence)


def _fence_closes(line: str, char: str, length: int) -> bool:
    match = _FENCE_CLOSE_RE.match(line)
    if match is None:
        return False
    fence = match.group("fence")
    return fence[0] == char and len(fence) >= length


def _figure_directive_allowed(line: str) -> bool:
    """A directive at column 0-3; 4+ spaces or a tab is indented code."""
    if line.startswith("\t"):
        return False
    indent = len(line) - len(line.lstrip(" "))
    return indent <= 3


def _split_figures(markdown: str) -> list[tuple[str, object]]:
    """Split source into ("md", text) and ("figure", FigureBlock) segments in order.

    Fence state is tracked so a ``:::figure`` line inside a backtick/tilde
    code fence (or a 4-space indented code block) never splits the code.
    """
    lines = markdown.split("\n")
    segments: list[tuple[str, object]] = []
    buf: list[str] = []
    fence_char = ""
    fence_len = 0
    i = 0
    while i < len(lines):
        line = lines[i]
        if fence_char:
            if _fence_closes(line, fence_char, fence_len):
                fence_char = ""
            buf.append(line)
            i += 1
            continue
        opener = _fence_opener(line)
        if opener is not None:
            fence_char, fence_len = opener
            buf.append(line)
            i += 1
            continue
        match = (
            _FIGURE_OPEN_RE.match(line.strip())
            if _figure_directive_allowed(line)
            else None
        )
        if match:
            if buf:
                segments.append(("md", "\n".join(buf)))
                buf = []
            attrs = _parse_attrs(match.group("attrs"))
            body: list[str] = []
            i += 1
            body_fence_char = ""
            body_fence_len = 0
            while i < len(lines):
                current = lines[i]
                if body_fence_char:
                    if _fence_closes(current, body_fence_char, body_fence_len):
                        body_fence_char = ""
                    body.append(current)
                    i += 1
                    continue
                inner_opener = _fence_opener(current)
                if inner_opener is not None:
                    body_fence_char, body_fence_len = inner_opener
                    body.append(current)
                    i += 1
                    continue
                if current.strip() == ":::":
                    i += 1
                    break
                body.append(current)
                i += 1
            segments.append(("figure", _figure_block(attrs, body)))
            continue
        buf.append(line)
        i += 1
    if buf:
        segments.append(("md", "\n".join(buf)))
    return segments


# -- inline conversion -------------------------------------------------------


def _autolink_end(text: str, pos: int) -> int:
    n = len(text)
    j = pos
    while j < n and not text[j].isspace() and text[j] != "<":
        j += 1
    while j > pos and text[j - 1] in _AUTOLINK_TRAILING:
        j -= 1
    segment = text[pos:j]
    while segment.endswith(")") and segment.count(")") > segment.count("("):
        j -= 1
        segment = segment[:-1]
    return j


def _emit_styled(
    collector: _Inline,
    text: str,
    style: _InlineStyle,
    *,
    kind: InlineKind | None = None,
    href: str | None = None,
) -> None:
    """Add one styled run; a space right after a hard break is dropped."""
    if not text:
        return
    if (
        collector.spans
        and collector.spans[-1].text.endswith("\n")
        and text[:1] in (" ", "\t")
    ):
        text = text.lstrip(" \t")
        if not text:
            return
    if kind is None:
        kind = _kind_for(style)
    if href is None:
        href = style.href
    collector.add(
        text,
        kind,
        href,
        style.bold,
        style.color,
        style.italic,
        style.underline,
        style.strike,
        style.vertical_align,
        style.highlight,
    )


def _add_inline_text(collector: _Inline, text: str, style: _InlineStyle) -> None:
    """Add a text run, linkifying bare URLs at word boundaries (GFM tail rules)."""
    kind = _kind_for(style)
    pos = 0
    n = len(text)
    while pos < n:
        start = -1
        end = pos
        if kind is InlineKind.TEXT:
            probe = pos
            while probe < n:
                if (probe == 0 or not (text[probe - 1].isalnum() or text[probe - 1] == "_")) \
                        and text.startswith(_AUTOLINK_PREFIXES, probe):
                    start = probe
                    end = _autolink_end(text, probe)
                    break
                probe += 1
        if start == -1:
            _emit_styled(collector, text[pos:], style, kind=kind)
            return
        if start > pos:
            _emit_styled(collector, text[pos:start], style, kind=kind)
        url = text[start:end]
        link_href = ("http://" + url) if url.startswith("www.") else url
        _emit_styled(collector, url, style, kind=InlineKind.LINK, href=link_href)
        pos = end


def _inline_spans(children) -> tuple[InlineSpan, ...]:
    """Inline token children -> spans (markdown + the HTML inline subset)."""
    collector = _Inline()
    # Entries are (key, href, html_node): markdown tags key as "md:<tag>",
    # inline HTML tags as "html:<tag>". Recomputing the style from the stack
    # keeps nested HTML/markdown overrides in source order.
    stack: list[tuple[str, str | None, _Node | None]] = []
    supported_html = _INLINE_TAGS - {"br", "wbr"}

    def current_style() -> _InlineStyle:
        style = _InlineStyle()
        for key, href, node in stack:
            if key == "md:strong":
                style = replace(style, bold=True)
            elif key == "md:em":
                style = replace(style, italic=True)
            elif key == "md:s":
                style = replace(style, strike=True)
            elif key == "md:code":
                style = replace(style, code=True)
            elif key == "md:a":
                style = replace(style, href=href)
            elif node is not None:
                style = _inline_html_style(node, style)
        return style

    def flush_open(key: str) -> None:
        for index in range(len(stack) - 1, -1, -1):
            if stack[index][0] == key:
                del stack[index:]
                return

    i = 0
    tokens = list(children or ())
    while i < len(tokens):
        tok = tokens[i]
        ttype = tok.type
        if ttype == "text":
            _add_inline_text(collector, tok.content, current_style())
        elif ttype == "code_inline":
            style = replace(current_style(), code=True)
            _emit_styled(collector, tok.content, style, kind=InlineKind.CODE)
        elif ttype == "softbreak":
            _emit_styled(collector, " ", current_style())
        elif ttype == "hardbreak":
            _emit_styled(collector, "\n", current_style())
        elif ttype in ("strong_open", "em_open", "s_open", "link_open"):
            tag = {"strong_open": "strong", "em_open": "em",
                   "s_open": "s", "link_open": "a"}[ttype]
            href = (tok.attrs or {}).get("href") if ttype == "link_open" else None
            stack.append((f"md:{tag}", href, None))
        elif ttype in ("strong_close", "em_close", "s_close", "link_close"):
            tag = {"strong_close": "strong", "em_close": "em",
                   "s_close": "s", "link_close": "a"}[ttype]
            flush_open(f"md:{tag}")
        elif ttype == "image":
            alt = "".join(
                c.content for c in (tok.children or ())
                if c.type in ("text", "code_inline")
            )
            _emit_styled(collector, alt, current_style())
        elif ttype == "html_inline":
            for event, tag, attrs in _parse_inline_html_events(tok.content):
                if tag == "br":
                    _emit_styled(collector, "\n", current_style())
                elif tag == "wbr":
                    continue
                elif event == "start" and tag in supported_html:
                    stack.append((f"html:{tag}", None, _Node(tag, attrs)))
                elif event == "end":
                    flush_open(f"html:{tag}")
        i += 1
    return tuple(collector.spans)


def _truncate_spans(
    spans: tuple[InlineSpan, ...], limit: int
) -> tuple[InlineSpan, ...]:
    """First *limit* plain characters of a span run, spans preserved."""
    out: list[InlineSpan] = []
    remaining = max(0, limit)
    for span in spans:
        if remaining <= 0:
            break
        if len(span.text) <= remaining:
            out.append(span)
            remaining -= len(span.text)
        else:
            out.append(replace(span, text=span.text[:remaining]))
            remaining = 0
    return tuple(out)


# -- block conversion ---------------------------------------------------------


class _Cursor:
    def __init__(self, tokens):
        self.tokens = tokens
        self.i = 0

    def peek(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def next(self):
        tok = self.peek()
        if tok is not None:
            self.i += 1
        return tok


def _convert_blocks(cursor: _Cursor, stop: tuple[str, ...] = ()) -> tuple[HelpBlock, ...]:
    blocks: list[HelpBlock] = []
    while (tok := cursor.peek()) is not None and tok.type not in stop:
        t = tok.type
        if t == "paragraph_open":
            cursor.next()
            inline = cursor.next()
            cursor.next()  # paragraph_close
            spans = _inline_spans(inline.children if inline else ())
            trimmed = _trimmed(spans)
            # A lone image becomes an ImageBlock (the old parser's rule).
            if _is_image_only(inline):
                src = _image_src(inline)
                if src is not None:
                    alt = "".join(
                        c.content for c in (inline.children or ())
                        if c.type == "image" for c in (c.children or ()) if c.type == "text"
                    )
                    blocks.append(ImageBlock(alt=alt, path=src))
                    continue
            if trimmed:
                blocks.append(ParagraphBlock(spans=trimmed))
        elif t.startswith("heading_open"):
            level = int(tok.tag[1:])
            cursor.next()
            inline = cursor.next()
            cursor.next()  # heading_close
            spans = _trimmed(_inline_spans(inline.children if inline else ()))
            text = spans_to_plain(spans)
            anchor = None
            match = _ANCHOR_TAIL_RE.search(text)
            if match:
                anchor = match.group(1)
                spans = _trimmed(_truncate_spans(spans, match.start()))
                text = spans_to_plain(spans)
            if text:
                blocks.append(
                    HeadingBlock(level=level, text=text, anchor=anchor, spans=spans)
                )
        elif t == "fence" or t == "code_block":
            cursor.next()
            language = (tok.info or "").strip()
            blocks.append(CodeBlock(lines=tuple(tok.content.splitlines()), language=language))
        elif t == "hr":
            cursor.next()
            blocks.append(HrBlock())
        elif t == "blockquote_open":
            cursor.next()
            children = _convert_blocks(cursor, stop=("blockquote_close",))
            cursor.next()  # blockquote_close
            if children:
                blocks.append(BlockquoteBlock(children=children))
        elif t in ("bullet_list_open", "ordered_list_open"):
            blocks.extend(_convert_list(cursor))
        elif t == "table_open":
            blocks.append(_convert_table(cursor))
        elif t == "html_block":
            cursor.next()
            blocks.extend(parse_html_blocks(tok.content))
        else:
            cursor.next()     # unknown token: skip rather than stall
    return tuple(blocks)


def _trimmed(spans: tuple[InlineSpan, ...]) -> tuple[InlineSpan, ...]:
    from .html_blocks import _Inline

    collector = _Inline()
    collector.spans = list(spans)
    return collector.trimmed()


def _is_image_only(inline) -> bool:
    children = [c for c in (inline.children or ()) if c.type != "text" or c.content.strip()]
    return len(children) == 1 and children[0].type == "image"


def _image_src(inline) -> str | None:
    for child in (inline.children or ()):
        if child.type == "image":
            return (child.attrs or {}).get("src", "")
    return None


def _list_start(opener) -> int:
    raw = (opener.attrs or {}).get("start", 1)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return 1
    return value if value >= 0 else 1


def _convert_list(cursor: _Cursor) -> tuple[HelpBlock, ...]:
    opener = cursor.next()
    ordered = opener.type == "ordered_list_open"
    start = _list_start(opener) if ordered else 1
    items: list[tuple[InlineSpan, ...]] = []
    nested: list[tuple[HelpBlock, ...]] = []
    while (tok := cursor.peek()) is not None and tok.type not in (
            "bullet_list_close", "ordered_list_close"):
        if tok.type == "list_item_open":
            item_token = cursor.next()
            item_spans, nested_blocks = _convert_list_item(cursor)
            meta = item_token.meta if isinstance(item_token.meta, dict) else {}
            checked = meta.get("checked")
            if checked is not None:
                marker = "☑ " if checked else "☐ "
                if item_spans:
                    item_spans = (InlineSpan(InlineKind.TEXT, marker),) + item_spans
                else:
                    item_spans = (InlineSpan(InlineKind.TEXT, marker.rstrip()),)
            if item_spans or nested_blocks:
                items.append(item_spans)
                nested.append(nested_blocks)
        elif tok.type in ("bullet_list_open", "ordered_list_open"):
            parsed = _convert_list(cursor)
            if parsed:
                if nested:
                    nested[-1] = nested[-1] + parsed
                else:
                    items.append((InlineSpan(InlineKind.TEXT, ""),))
                    nested.append(parsed)
        else:
            cursor.next()
    cursor.next()     # the list close
    if not items:
        return ()
    has_nested = any(blocks for blocks in nested)
    return (ListBlock(
        ordered=ordered,
        items=tuple(items),
        nested=tuple(nested) if has_nested else (),
        start=start,
    ),)


def _convert_list_item(
    cursor: _Cursor,
) -> tuple[tuple[InlineSpan, ...], tuple[HelpBlock, ...]]:
    """One item: its own paragraphs joined into spans, plus nested blocks."""
    spans: list[InlineSpan] = []
    nested_blocks: list[HelpBlock] = []
    while (tok := cursor.peek()) is not None and tok.type != "list_item_close":
        if tok.type == "paragraph_open":
            cursor.next()
            inline = cursor.next()
            cursor.next()
            part = _trimmed(_inline_spans(inline.children if inline else ()))
            if part:
                if spans:
                    spans.append(InlineSpan(InlineKind.TEXT, "\n\n"))
                spans.extend(part)
        elif tok.type == "inline":
            cursor.next()
            part = _trimmed(_inline_spans(tok.children))
            if part:
                if spans:
                    spans.append(InlineSpan(InlineKind.TEXT, "\n\n"))
                spans.extend(part)
        elif tok.type in ("bullet_list_open", "ordered_list_open"):
            nested_blocks.extend(_convert_list(cursor))
        else:
            nested_blocks.extend(
                _convert_blocks(cursor, stop=("list_item_close",))
            )
            break
    cursor.next()     # list_item_close
    return tuple(spans), tuple(nested_blocks)


def _cell_align(token) -> str:
    style = (token.attrs or {}).get("style") or ""
    align = ""
    for prop, raw in _parse_declarations(style):
        if prop == "text-align":
            parsed = _normalize_align(raw)
            if parsed:
                align = parsed
    return align


def _convert_table(cursor: _Cursor) -> TableBlock:
    cursor.next()     # table_open
    # The model carries ONE header row (the builder prepends it), not a list.
    header_row: tuple[tuple[InlineSpan, ...], ...] = ()
    header_aligns: tuple[str, ...] = ()
    rows: list[tuple[tuple[InlineSpan, ...], ...]] = []
    body_aligns: list[tuple[str, ...]] = []
    section = "body"
    while (tok := cursor.peek()) is not None and tok.type != "table_close":
        if tok.type == "thead_open":
            section = "head"
            cursor.next()
        elif tok.type == "tbody_open":
            section = "body"
            cursor.next()
        elif tok.type == "tr_open":
            cursor.next()
            row: list[tuple[InlineSpan, ...]] = []
            row_aligns: list[str] = []
            head_row = section == "head"
            while (cell := cursor.peek()) is not None and cell.type != "tr_close":
                if cell.type in ("th_open", "td_open"):
                    if cell.type == "th_open":
                        head_row = True
                    cell_align = _cell_align(cell)
                    cursor.next()
                    inline = cursor.next()
                    cursor.next()  # th_close/td_close
                    row.append(_trimmed(_inline_spans(inline.children if inline else ())))
                    row_aligns.append(cell_align)
                else:
                    cursor.next()
            cursor.next()     # tr_close
            if row:
                if head_row and not header_row and not rows:
                    header_row = tuple(row)
                    header_aligns = tuple(row_aligns)
                else:
                    rows.append(tuple(row))
                    body_aligns.append(tuple(row_aligns))
        else:
            cursor.next()
    cursor.next()     # table_close
    aligns: tuple[tuple[str, ...], ...] = (
        ((header_aligns,) if header_row else ()) + tuple(body_aligns)
    )
    return TableBlock(rows=tuple(rows), header=header_row, aligns=aligns)


def parse_markdown_blocks(markdown: str) -> tuple[HelpBlock, ...]:
    """CommonMark+GFM markdown -> engine blocks, with our figure extension.

    Figure segments are cut from the source first and spliced back in
    document order; everything else goes through markdown-it.
    """
    out: list[HelpBlock] = []
    for kind, payload in _split_figures(str(markdown or "")):
        if kind == "figure":
            out.append(payload)  # type: ignore[arg-type]
        elif isinstance(payload, str) and payload.strip():
            out.extend(_convert_blocks(_Cursor(_parser().parse(payload))))
    return tuple(out)
