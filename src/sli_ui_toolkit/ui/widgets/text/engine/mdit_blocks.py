"""markdown-it tokens -> the document engine's blocks (CommonMark + GFM).

The base parse is ``markdown-it-py`` (MIT): a full CommonMark token stream
plus the GFM components the controlled parser never had (lheading/setext,
blockquote, thematic break, task lists, strikethrough, autolink). Our own
extensions stay ours, layered on top rather than inside the parse:

* ``:::figure{...}`` blocks are cut out of the source BEFORE parsing and
  spliced back as ``FigureBlock`` in document order;
* ``{#anchor}`` heading suffixes are read off the heading text here.

Inline conversion walks the token stack (strong/em/s/code/link) into
``InlineSpan`` runs with the same bold-inheritance the markdown scanner
uses. Bare URLs are linkified by our own tail-trimming rules (the GFM
linkify rule needs the separate linkify-it dependency; the text-token
split here is the same rule set the old scanner applied). HTML blocks go
through the ``html_blocks`` adapter like everywhere else; inline HTML
tags are transparent (text between them keeps its own spans).
"""

from __future__ import annotations

import re
from dataclasses import replace

from .html_blocks import _Inline, parse_html_blocks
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
    spans_to_plain,
)

__all__ = ["parse_markdown_blocks"]

_FIGURE_OPEN_RE = re.compile(r"^:::figure(?:\{(?P<attrs>[^}]*)\})?\s*$", re.IGNORECASE)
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
    return FigureBlock(
        alt=alt, path=path, caption=" ".join(caption_parts),
        side=side, width=width, width_percent=width_percent, height=height,
    )


def _split_figures(markdown: str) -> list[tuple[str, object]]:
    """Split source into ("md", text) and ("figure", FigureBlock) segments in order."""
    lines = markdown.split("\n")
    segments: list[tuple[str, object]] = []
    buf: list[str] = []
    i = 0
    while i < len(lines):
        match = _FIGURE_OPEN_RE.match(lines[i].strip())
        if match:
            if buf:
                segments.append(("md", "\n".join(buf)))
                buf = []
            attrs = _parse_attrs(match.group("attrs"))
            body: list[str] = []
            i += 1
            while i < len(lines) and lines[i].strip() != ":::":
                body.append(lines[i])
                i += 1
            if i < len(lines):
                i += 1      # the closing :::
            segments.append(("figure", _figure_block(attrs, body)))
            continue
        buf.append(lines[i])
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


def _add_inline_text(collector: _Inline, text: str, kind: InlineKind,
                     href: str | None, bold: bool) -> None:
    """Add a text run, linkifying bare URLs at word boundaries (GFM tail rules)."""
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
            collector.add(text[pos:], kind, href, bold)
            return
        if start > pos:
            collector.add(text[pos:start], kind, href, bold)
        url = text[start:end]
        link_href = ("http://" + url) if url.startswith("www.") else url
        collector.add(url, InlineKind.LINK, link_href, bold)
        pos = end


def _inline_spans(children) -> tuple[InlineSpan, ...]:
    """Inline token children -> spans (strong/em/s/code/link/image/autolink)."""
    collector = _Inline()
    stack: list[tuple[str, str | None]] = []   # (tag, href)

    def current() -> tuple[InlineKind, str | None, bool]:
        kind = InlineKind.TEXT
        href: str | None = None
        bold = False
        for tag, tag_href in stack:
            if tag in ("strong", "b"):
                bold = True
                if kind is InlineKind.TEXT:
                    kind = InlineKind.BOLD
            elif tag in ("em", "i"):
                if kind in (InlineKind.TEXT, InlineKind.BOLD):
                    kind = InlineKind.ITALIC
            elif tag == "s":
                kind = InlineKind.STRIKE
            elif tag == "code":
                kind = InlineKind.CODE
            elif tag == "a":
                kind = InlineKind.LINK
                href = tag_href
        return kind, href, bold

    def flush_open(tag: str) -> None:
        for index in range(len(stack) - 1, -1, -1):
            if stack[index][0] == tag:
                del stack[index:]
                return

    i = 0
    tokens = list(children or ())
    while i < len(tokens):
        tok = tokens[i]
        ttype = tok.type
        if ttype == "text":
            kind, href, bold = current()
            _add_inline_text(collector, tok.content, kind, href, bold)
        elif ttype == "code_inline":
            _kind, _href, bold = current()
            collector.add(tok.content, InlineKind.CODE, None, bold)
        elif ttype == "softbreak":
            kind, href, bold = current()
            collector.add(" ", kind, href, bold)
        elif ttype == "hardbreak":
            kind, href, bold = current()
            collector.add("\n", kind, href, bold)
        elif ttype in ("strong_open", "em_open", "s_open", "link_open"):
            tag = {"strong_open": "strong", "em_open": "em",
                   "s_open": "s", "link_open": "a"}[ttype]
            href = (tok.attrs or {}).get("href") if ttype == "link_open" else None
            stack.append((tag, href))
        elif ttype in ("strong_close", "em_close", "s_close", "link_close"):
            tag = {"strong_close": "strong", "em_close": "em",
                   "s_close": "s", "link_close": "a"}[ttype]
            flush_open(tag)
        elif ttype == "image":
            alt = "".join(c.content for c in (tok.children or ()) if c.type == "text")
            kind, _href, bold = current()
            collector.add(alt, kind, None, bold)
        elif ttype == "html_inline":
            pass    # transparent: the text tokens around it carry the words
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


def _convert_list(cursor: _Cursor) -> tuple[HelpBlock, ...]:
    opener = cursor.next()
    ordered = opener.type == "ordered_list_open"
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


def _convert_table(cursor: _Cursor) -> TableBlock:
    cursor.next()     # table_open
    # The model carries ONE header row (the builder prepends it), not a list.
    header_row: tuple[tuple[InlineSpan, ...], ...] = ()
    rows: list[tuple[tuple[InlineSpan, ...], ...]] = []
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
            head_row = section == "head"
            while (cell := cursor.peek()) is not None and cell.type != "tr_close":
                if cell.type in ("th_open", "td_open"):
                    if cell.type == "th_open":
                        head_row = True
                    cursor.next()
                    inline = cursor.next()
                    cursor.next()  # th_close/td_close
                    row.append(_trimmed(_inline_spans(inline.children if inline else ())))
                else:
                    cursor.next()
            cursor.next()     # tr_close
            if row:
                if head_row and not header_row and not rows:
                    header_row = tuple(row)
                else:
                    rows.append(tuple(row))
        else:
            cursor.next()
    cursor.next()     # table_close
    return TableBlock(rows=tuple(rows), header=header_row)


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
