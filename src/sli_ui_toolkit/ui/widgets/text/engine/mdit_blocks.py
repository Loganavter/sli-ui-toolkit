"""markdown-it tokens -> the document engine's blocks (CommonMark + GFM).

The base parse is ``markdown-it-py`` (MIT): a full CommonMark token stream
plus GFM (lheading/setext, blockquote, thematic break, task lists,
strikethrough, autolink, pipe tables). ``parse_help_blocks`` forwards here,
so help, ``Text`` and rich-text panes share one parser. Our own extensions
stay ours, layered on top rather than inside the parse:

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
import threading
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
    SegmentSource,
    SourceRange,
    SpanSource,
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
    _parse_inline_with_source,
)
from .mdit_sources import (
    cell_bounds,
    code_source,
    empty_segment,
    image_source,
    inline_geometry,
    list_item_source,
    list_marker_chars,
    normalize_source,
    segment_from_chars,
    trim_geometry,
)

__all__ = ["parse_markdown_blocks", "prewarm_markdown"]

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
_WARM_LOCK = threading.RLock()


def prewarm_markdown() -> None:
    """Load the vendored markdown-it parser once before the first rich document.

    Idempotent and safe to call from multiple threads; repeated calls after the
    first are a no-op. Skipping it leaves parsing lazy with identical output.
    """
    global _MD
    with _WARM_LOCK:
        if _MD is None:
            _MD = _make_parser()


def _parser():
    global _MD
    if _MD is None:
        with _WARM_LOCK:
            if _MD is None:
                _MD = _make_parser()
    return _MD


# -- figure segments (our extension, cut before the CommonMark parse) -------


def _figure_block(
    attrs: dict[str, str],
    body_lines: list[str],
    *,
    line_indices: list[int],
    lines: list[str],
    starts: list[int],
    open_index: int,
    close_index: int | None,
    with_sources: bool = True,
) -> FigureBlock:
    """One ``:::figure`` body -> FigureBlock (source geometry when requested)."""
    alt = ""
    path = ""
    caption_parts: list[str] = []
    caption_indices: list[int] = []
    image_line: int | None = None
    image_match: re.Match[str] | None = None
    for index, raw in zip(line_indices, body_lines):
        stripped = raw.strip()
        if not stripped:
            continue
        image = _IMAGE_RE.match(stripped)
        if image and not path:
            alt = image.group("alt")
            path = image.group("path").strip()
            image_line = index
            image_match = image
            continue
        caption_parts.append(stripped)
        caption_indices.append(index)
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
    caption_raw = " ".join(caption_parts)
    caption_spans = parse_inline(caption_raw) if caption_parts and with_sources else ()
    part = SourceRange(0, 0)
    if with_sources:
        part_end = (
            starts[close_index] + len(lines[close_index])
            if close_index is not None
            else (
                starts[line_indices[-1]] + len(lines[line_indices[-1]])
                if line_indices
                else starts[open_index] + len(lines[open_index])
            )
        )
        part = SourceRange(starts[open_index], part_end)
    chars: list[int] = []
    span_sources: tuple[SpanSource, ...] = ()
    plain = ""
    if caption_raw:
        cap_tokens = [t for t in _parser().parse(caption_raw) if t.type == "inline"]
        cap_children = cap_tokens[0].children if cap_tokens else ()
        caption_spans = _inline_spans(cap_children)
        plain = spans_to_plain(caption_spans)
        if with_sources:
            mapped_list: list[int] = []
            for position, index in enumerate(caption_indices):
                raw_line = lines[index]
                indent = len(raw_line) - len(raw_line.lstrip())
                begin = starts[index] + indent
                mapped_list.extend(range(begin, begin + len(caption_parts[position])))
                if position < len(caption_indices) - 1:
                    mapped_list.append(starts[index] + len(raw_line))
            mapped = tuple(mapped_list)
            cap_lines = caption_raw.split("\n")
            cap_starts: list[int] = []
            pos = 0
            for line_text in cap_lines:
                cap_starts.append(pos)
                pos += len(line_text) + 1
            cap_geom = inline_geometry(
                cap_children, caption_spans, cap_lines, cap_starts,
                0, len(cap_lines) - 1, 0,
            )
            if cap_geom is not None:
                cap_chars, cap_fulls = cap_geom
                chars = [mapped[o] for o in cap_chars if o < len(mapped)]
                cursor = 0
                full_pos = 0
                sources: list[SpanSource] = []
                for span in caption_spans:
                    n = len(span.text)
                    if cursor + n > len(chars) or full_pos >= len(cap_fulls):
                        break
                    full = cap_fulls[full_pos]
                    sources.append(SpanSource(
                        plain_start=cursor,
                        plain_end=cursor + n,
                        text=SourceRange(chars[cursor], chars[cursor + n - 1] + 1),
                        full=SourceRange(
                            mapped[full.start],
                            mapped[full.end - 1] + 1 if full.end > full.start else mapped[0],
                        ),
                    ))
                    cursor += n
                    full_pos += n
                span_sources = tuple(sources)
            else:
                chars = []
                span_sources = ()
    elif with_sources and (alt or path) and image_line is not None and image_match is not None:
        raw_line = lines[image_line]
        indent = len(raw_line) - len(raw_line.lstrip())
        if alt:
            start = starts[image_line] + indent + image_match.start("alt")
        else:
            group = image_match.group("path")
            start = (
                starts[image_line] + indent + image_match.start("path")
                + (len(group) - len(group.lstrip()))
            )
        plain = alt or path
        chars = list(range(start, start + len(plain)))
        span_sources = (SpanSource(
            plain_start=0, plain_end=len(plain),
            text=SourceRange(chars[0], chars[-1] + 1), full=part,
        ),)
    figure_sources = (
        (SegmentSource(part=part, emit=part, chars=tuple(chars), spans=span_sources),)
        if with_sources and chars and plain else ()
    )
    return FigureBlock(
        alt=alt, path=path, caption=spans_to_plain(caption_spans),
        caption_spans=caption_spans,
        side=side, width=width, width_percent=width_percent, height=height,
        sources=figure_sources,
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


def _split_figures(
    markdown: str, lines: list[str], starts: list[int], *, with_sources: bool = True
) -> list[tuple]:
    """Split source into md and figure segments with their source line ranges.

    Fence state is tracked so a ``:::figure`` line inside a backtick/tilde
    code fence (or a 4-space indented code block) never splits the code.
    """
    segments: list[tuple] = []
    buf: list[str] = []
    seg_start = 0
    fence_char = ""
    fence_len = 0
    i = 0
    while i < len(lines):
        line = lines[i]
        if not buf:
            seg_start = i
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
                segments.append(("md", "\n".join(buf), seg_start, i - 1))
                buf = []
            attrs = _parse_attrs(match.group("attrs"))
            open_index = i
            body: list[str] = []
            body_indices: list[int] = []
            i += 1
            body_fence_char = ""
            body_fence_len = 0
            while i < len(lines):
                current = lines[i]
                if body_fence_char:
                    if _fence_closes(current, body_fence_char, body_fence_len):
                        body_fence_char = ""
                    body.append(current)
                    body_indices.append(i)
                    i += 1
                    continue
                inner_opener = _fence_opener(current)
                if inner_opener is not None:
                    body_fence_char, body_fence_len = inner_opener
                    body.append(current)
                    body_indices.append(i)
                    i += 1
                    continue
                if current.strip() == ":::":
                    close_index: int | None = i
                    i += 1
                    break
                body.append(current)
                body_indices.append(i)
                i += 1
            else:
                close_index = None
            segments.append((
                "figure",
                _figure_block(
                    attrs, body, line_indices=body_indices,
                    lines=lines, starts=starts,
                    open_index=open_index,
                    close_index=close_index,
                    with_sources=with_sources,
                ),
                open_index,
                (close_index if close_index is not None else i - 1),
            ))
            continue
        buf.append(line)
        i += 1
    if buf:
        segments.append(("md", "\n".join(buf), seg_start, i - 1))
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


class _ParseContext:
    """Source lines/offsets for one markdown-it parse (offsets in the md segment)."""

    def __init__(
        self,
        lines: list[str],
        starts: list[int],
        base: int = 0,
        *,
        with_sources: bool = True,
    ):
        self.lines = lines
        self.starts = [s + base for s in starts]
        self.base = base
        self.with_sources = with_sources

    def inline_source(
        self, inline, spans: tuple[InlineSpan, ...], origin: int
    ) -> tuple[tuple[int, ...], tuple[SourceRange, ...]] | None:
        if inline is None or not inline.map:
            return None
        first, last = int(inline.map[0]), int(inline.map[1]) - 1
        if first > last or last >= len(self.lines):
            return None
        return inline_geometry(
            inline.children, spans, self.lines, self.starts,
            first, last, origin,
        )

    def first_origin(self, first: int, *, quote_prefix: bool = True) -> int:
        if first >= len(self.lines):
            return 0
        raw = self.lines[first]
        if quote_prefix:
            match = re.match(r"^[ \t]*(?:>[ \t]?)*", raw)
            return match.end() if match else 0
        return len(raw) - len(raw.lstrip(" \t"))

    def content_origin(
        self, first: int, inline_content: str, *, block: str = "paragraph"
    ) -> int:
        """Column where *inline_content* begins on source line *first*.

        Only markers consumed by *block* are skipped: a heading's ``### ``,
        a list item's ``- `` / ``3. `` / task box, or a blockquote's ``> ``.
        A heading such as ``### 1. Bootstrap`` keeps its ``1. `` in content.
        """
        if first >= len(self.lines):
            return 0
        raw = self.lines[first]
        pos = 0
        n = len(raw)
        quote = re.match(r"^[ \t]*(?:>[ \t]?)*", raw)
        if quote:
            pos = quote.end()
        if block in ("heading_atx", "heading_any"):
            hashes = re.match(r"#{1,6}[ \t]+", raw[pos:])
            if hashes:
                pos += hashes.end()
        elif block == "list_item":
            marker = re.match(r"(?:[-*+]|\d{1,9}[.)])[ \t]+", raw[pos:])
            if marker:
                pos += marker.end()
                task = re.match(r"\[[ xX]\][ \t]+", raw[pos:])
                if task:
                    pos += task.end()
        if inline_content and raw.startswith(inline_content[:1], pos):
            return pos
        return self.first_origin(first)

    def part_from_lines(self, first: int, last: int, *, trim_first: bool = True) -> SourceRange:
        if trim_first:
            raw = self.lines[first]
            lead = len(raw) - len(raw.lstrip(" \t"))
            lo = self.starts[first] + lead
        else:
            lo = self.starts[first]
        hi = self.starts[last] + len(self.lines[last])
        return SourceRange(lo, hi)


def _convert_blocks(
    cursor: _Cursor, ctx: _ParseContext, stop: tuple[str, ...] = ()
) -> tuple[HelpBlock, ...]:
    blocks: list[HelpBlock] = []
    while (tok := cursor.peek()) is not None and tok.type not in stop:
        t = tok.type
        if t == "paragraph_open":
            cursor.next()
            inline = cursor.next()
            cursor.next()  # paragraph_close
            children = inline.children if inline else ()
            spans = _inline_spans(children)
            trimmed = _trimmed(spans)
            if _is_image_only(inline):
                src = _image_src(inline)
                if src is not None:
                    alt = "".join(
                        c.content for c in (children or ())
                        if c.type == "image" for c in (c.children or ()) if c.type == "text"
                    )
                    sources: tuple[SegmentSource, ...] = ()
                    if ctx.with_sources:
                        first, last = (
                            (int(inline.map[0]), int(inline.map[1]) - 1)
                            if inline and inline.map else (0, 0)
                        )
                        part = (
                            ctx.part_from_lines(first, last)
                            if last < len(ctx.lines) else SourceRange(0, 0)
                        )
                        origin = ctx.content_origin(
                            first, inline.content if inline else "", block="paragraph"
                        )
                        raw = ctx.lines[first] if first < len(ctx.lines) else ""
                        img = _IMAGE_RE.match(raw.strip())
                        if img is not None:
                            raw_start = ctx.starts[first] + (len(raw) - len(raw.lstrip()))
                            seg = image_source(
                                part, alt, src, raw, ctx.starts[first],
                                raw_start + img.start("alt") if alt else None,
                                raw_start + img.start("path"),
                            )
                            if seg is not None:
                                sources = (seg,)
                        else:
                            raw_geom = ctx.inline_source(inline, spans, origin)
                            if raw_geom is not None:
                                chars, fulls = raw_geom
                                full = fulls[0] if fulls else part
                                text = alt or src
                                if text and chars and len(chars) == len(text):
                                    span = SpanSource(
                                        0, len(text),
                                        SourceRange(chars[0], chars[-1] + 1), full,
                                    )
                                    sources = (SegmentSource(
                                        part=full, emit=full, chars=chars, spans=(span,),
                                    ),)
                    if src.strip() or alt.strip():
                        blocks.append(ImageBlock(alt=alt, path=src, sources=sources))
                    continue
            if trimmed:
                sources = ()
                if ctx.with_sources:
                    first, last = (
                        (int(inline.map[0]), int(inline.map[1]) - 1)
                        if inline and inline.map else (0, 0)
                    )
                    part = (
                        ctx.part_from_lines(first, last)
                        if last < len(ctx.lines) else SourceRange(0, 0)
                    )
                    origin = ctx.content_origin(
                        first, inline.content if inline else "", block="paragraph"
                    )
                    raw_chars, raw_fulls = ctx.inline_source(inline, spans, origin) or ((), ())
                    trim = trim_geometry(raw_chars, raw_fulls, spans, trimmed)
                    seg = segment_from_chars(part, trimmed, *trim) if trim else None
                    if seg is not None:
                        sources = (seg,)
                blocks.append(ParagraphBlock(spans=trimmed, sources=sources))
        elif t.startswith("heading_open"):
            level = int(tok.tag[1:])
            heading_open = cursor.next()
            inline = cursor.next()
            cursor.next()  # heading_close
            raw_spans = _inline_spans(inline.children if inline else ())
            spans = _trimmed(raw_spans)
            text = spans_to_plain(spans)
            anchor = None
            match = _ANCHOR_TAIL_RE.search(text)
            if match:
                anchor = match.group(1)
                spans = _trimmed(_truncate_spans(spans, match.start()))
                text = spans_to_plain(spans)
            if text:
                sources = ()
                if ctx.with_sources:
                    first, last = (
                        (int(inline.map[0]), int(inline.map[1]) - 1)
                        if inline and inline.map else (0, 0)
                    )
                    if heading_open.markup == "=" or last > first:
                        # Setext heading: title on first line, underline on last.
                        part = SourceRange(
                            ctx.starts[first] + ctx.content_origin(
                                first, inline.content if inline else "", block="heading_setext"
                            ),
                            ctx.starts[last] + len(ctx.lines[last]),
                        )
                    else:
                        part = ctx.part_from_lines(first, first)
                    emit = part
                    if anchor:
                        raw = ctx.lines[first]
                        brace = raw.rfind("{#")
                        if brace != -1:
                            emit = SourceRange(part.start, ctx.starts[first] + brace)
                            while emit.end > emit.start and raw[emit.end - ctx.starts[first] - 1] == " ":
                                emit = SourceRange(emit.start, emit.end - 1)
                    raw_chars, raw_fulls = ctx.inline_source(
                        inline, raw_spans,
                        ctx.content_origin(
                            first, inline.content if inline else "", block="heading_any"
                        ),
                    ) or ((), ())
                    trim = trim_geometry(raw_chars, raw_fulls, raw_spans, spans)
                    seg = segment_from_chars(part, spans, *trim, emit=emit) if trim else None
                    if seg is not None and emit.end < part.end:
                        seg = replace(
                            seg,
                            spans=tuple(
                                replace(sp, full=SourceRange(
                                    min(sp.full.start, emit.end),
                                    min(sp.full.end, emit.end),
                                ))
                                for sp in seg.spans
                            ),
                        )
                    if seg is not None:
                        sources = (seg,)
                blocks.append(HeadingBlock(
                    level=level, text=text, anchor=anchor, spans=spans,
                    sources=sources,
                ))
        elif t == "fence" or t == "code_block":
            cursor.next()
            language = (tok.info or "").strip()
            body_lines = tuple(tok.content.splitlines())
            sources = ()
            if ctx.with_sources:
                first, last = int(tok.map[0]), int(tok.map[1]) - 1
                part = SourceRange(
                    ctx.starts[first],
                    ctx.starts[min(last, len(ctx.lines) - 1)] + len(ctx.lines[min(last, len(ctx.lines) - 1)]),
                )
                body_starts: list[int] = []
                if t == "fence":
                    # Token content preserves blank lines; splitlines() drops a
                    # single trailing newline only, so walk the source lines and
                    # match body lines in order up to the closing fence.
                    remaining = list(body_lines)
                    for index in range(first + 1, min(last + 1, len(ctx.lines))):
                        raw = ctx.lines[index]
                        stripped = raw.lstrip(" ")
                        lead = len(raw) - len(stripped)
                        if remaining and stripped == remaining[0]:
                            body_starts.append(ctx.starts[index] + min(lead, 3))
                            remaining.pop(0)
                        elif not stripped:
                            body_starts.append(ctx.starts[index])
                        if not remaining:
                            break
                else:
                    for index in range(first, min(last + 1, len(ctx.lines))):
                        raw = ctx.lines[index]
                        indent = len(raw) - len(raw.lstrip(" "))
                        body_starts.append(
                            ctx.starts[index] + min(indent, 4) if raw.strip()
                            else ctx.starts[index]
                        )
                body_starts = body_starts[: len(body_lines)]
                if len(body_starts) < len(body_lines):
                    body_starts = [
                        ctx.starts[first + 1 + i] for i in range(len(body_lines))
                    ]
                seg = code_source(body_lines, tuple(body_starts), part)
                if seg is not None:
                    sources = (seg,)
            if any(body_lines):
                blocks.append(CodeBlock(
                    lines=body_lines, language=language,
                    sources=sources,
                ))
        elif t == "hr":
            cursor.next()
            blocks.append(HrBlock())
        elif t == "blockquote_open":
            cursor.next()
            children = _convert_blocks(cursor, ctx, stop=("blockquote_close",))
            cursor.next()  # blockquote_close
            if children:
                blocks.append(BlockquoteBlock(children=children))
        elif t in ("bullet_list_open", "ordered_list_open"):
            blocks.extend(_convert_list(cursor, ctx))
        elif t == "table_open":
            blocks.append(_convert_table(cursor, ctx))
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


def _convert_list(cursor: _Cursor, ctx: _ParseContext) -> tuple[HelpBlock, ...]:
    opener = cursor.next()
    ordered = opener.type == "ordered_list_open"
    start = _list_start(opener) if ordered else 1
    items: list[tuple[InlineSpan, ...]] = []
    item_sources: list[SegmentSource] = []
    nested: list[tuple[HelpBlock, ...]] = []
    while (tok := cursor.peek()) is not None and tok.type not in (
            "bullet_list_close", "ordered_list_close"):
        if tok.type == "list_item_open":
            item_token = cursor.next()
            item_line = int(item_token.map[0]) if item_token.map else 0
            item_spans, item_source, nested_blocks = _convert_list_item(
                cursor, ctx, item_line=item_line
            )
            meta = item_token.meta if isinstance(item_token.meta, dict) else {}
            checked = meta.get("checked")
            if checked is not None:
                marker = "☑ " if checked else "☐ "
                item_spans = (InlineSpan(InlineKind.TEXT, marker),) + item_spans
                if ctx.with_sources:
                    line = item_token.map[0] if item_token.map else 0
                    raw = ctx.lines[line] if line < len(ctx.lines) else ""
                    box = (
                        list_marker_chars(
                            raw, ctx.starts[line], 0, checked=bool(checked)
                        )
                        if line < len(ctx.lines)
                        else ()
                    )
                    box_range = SourceRange(box[0], box[-1] + 1) if box else SourceRange(0, 0)
                    quote_prefix = re.match(r"^[ \t]*(?:>[ \t]?)*", raw)
                    indent = quote_prefix.end() if quote_prefix else 0
                    marker_prefix = re.match(
                        r"^[ \t]*(?:>[ \t]?)*(?:(?:\d+[.)])|[-*+])[ \t]+", raw
                    )
                    marker_len = len(marker_prefix.group(0)) - indent if marker_prefix else 0
                    if item_source is None:
                        marker_chars = (
                            list_marker_chars(raw, ctx.starts[line], marker_len)
                            if marker_len
                            else ()
                        )
                        part = SourceRange(
                            ctx.starts[line] + (len(raw) - len(raw.lstrip())),
                            ctx.starts[line] + len(raw),
                        )
                        marker_span = (
                            SpanSource(
                                0, len(marker_chars),
                                SourceRange(marker_chars[0], marker_chars[-1] + 1),
                                SourceRange(marker_chars[0], marker_chars[-1] + 1),
                            )
                            if marker_chars
                            else None
                        )
                        item_source = SegmentSource(
                            part=part, emit=part,
                            chars=marker_chars,
                            spans=(marker_span,) if marker_span is not None else (),
                        )
                    if item_source is not None:
                        before = tuple(
                            sp for sp in item_source.spans if sp.plain_start < marker_len
                        )
                        after = tuple(
                            replace(
                                sp,
                                plain_start=sp.plain_start + len(marker),
                                plain_end=sp.plain_end + len(marker),
                            )
                            for sp in item_source.spans if sp.plain_start >= marker_len
                        )
                        box_span = (
                            SpanSource(
                                marker_len, marker_len + len(marker),
                                box_range, box_range,
                            )
                            if box
                            else None
                        )
                        item_source = SegmentSource(
                            part=item_source.part, emit=item_source.emit,
                            chars=(
                                item_source.chars[:marker_len]
                                + box
                                + item_source.chars[marker_len:]
                            ),
                            spans=before + ((box_span,) if box_span is not None else ()) + after,
                        )
            if item_spans or nested_blocks:
                items.append(item_spans)
                nested.append(nested_blocks)
                # ``build_text_index`` emits this item's segment first, then
                # the segments of its nested blocks in document order.
                if ctx.with_sources:
                    item_sources.append(item_source or empty_segment())
        elif tok.type in ("bullet_list_open", "ordered_list_open"):
            parsed = _convert_list(cursor, ctx)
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
        sources=tuple(item_sources) if ctx.with_sources else (),
        nested=tuple(nested) if has_nested else (),
        start=start,
    ),)


def _convert_list_item(
    cursor: _Cursor, ctx: _ParseContext, *, item_line: int,
) -> tuple[tuple[InlineSpan, ...], SegmentSource | None, tuple[HelpBlock, ...]]:
    """One item: its own paragraphs joined into spans, plus nested blocks."""
    spans: list[InlineSpan] = []
    groups: list[tuple[tuple[InlineSpan, ...], tuple[int, ...], tuple[SourceRange, ...]]] = []
    group_last_lines: list[int] = []
    nested_blocks: list[HelpBlock] = []
    last_line = item_line
    while (tok := cursor.peek()) is not None and tok.type != "list_item_close":
        if tok.type == "paragraph_open":
            cursor.next()
            inline = cursor.next()
            cursor.next()
            raw_spans = _inline_spans(inline.children if inline else ())
            part = _trimmed(raw_spans)
            if part:
                if spans:
                    spans.append(InlineSpan(InlineKind.TEXT, "\n\n"))
                spans.extend(part)
                if ctx.with_sources:
                    first_line = int(inline.map[0]) if inline and inline.map else item_line
                    last_line = max(last_line, int(inline.map[1]) - 1 if inline and inline.map else first_line)
                    src = ctx.inline_source(
                        inline, raw_spans,
                        ctx.content_origin(first_line, inline.content, block="list_item")
                        if inline and inline.map else 0,
                    ) or ((), ())
                    trim = trim_geometry(src[0], src[1], raw_spans, part)
                    if trim:
                        groups.append((part, trim[0], trim[1]))
                        group_last_lines.append(last_line)
        elif tok.type == "inline":
            cursor.next()
            raw_spans = _inline_spans(tok.children)
            part = _trimmed(raw_spans)
            if part:
                if spans:
                    spans.append(InlineSpan(InlineKind.TEXT, "\n\n"))
                spans.extend(part)
                if ctx.with_sources:
                    first_line = int(tok.map[0]) if tok.map else item_line
                    last_line = max(last_line, int(tok.map[1]) - 1 if tok.map else first_line)
                    src = ctx.inline_source(
                        tok, raw_spans,
                        ctx.content_origin(first_line, tok.content, block="list_item") if tok.map else 0,
                    ) or ((), ())
                    trim = trim_geometry(src[0], src[1], raw_spans, part)
                    if trim:
                        groups.append((part, trim[0], trim[1]))
                        group_last_lines.append(last_line)
        elif tok.type in ("bullet_list_open", "ordered_list_open"):
            nested_blocks.extend(_convert_list(cursor, ctx))
        else:
            nested_blocks.extend(
                _convert_blocks(cursor, ctx, stop=("list_item_close",))
            )
            break
    cursor.next()     # list_item_close
    source: SegmentSource | None = None
    if ctx.with_sources and spans and groups:
        raw = ctx.lines[item_line] if item_line < len(ctx.lines) else ""
        marker_prefix = re.match(
            r"^[ \t]*(?:>[ \t]?)*(?:(?:\d+[.)])|[-*+])[ \t]+", raw
        )
        quote_prefix = re.match(r"^[ \t]*(?:>[ \t]?)*", raw)
        indent = quote_prefix.end() if quote_prefix else 0
        marker_len = len(marker_prefix.group(0)) - indent if marker_prefix else 0
        marker_chars = list_marker_chars(raw, ctx.starts[item_line], marker_len)
        if marker_chars and len(marker_chars) == marker_len:
            mrange = SourceRange(marker_chars[0], marker_chars[-1] + 1)
            marker_span = SpanSource(0, marker_len, mrange, mrange)
        else:
            marker_chars = ()
            marker_span = None
        nl_at = ctx.starts[min(last_line, len(ctx.lines) - 1)] + len(
            ctx.lines[min(last_line, len(ctx.lines) - 1)]
        )
        seps: list[tuple[int, int]] = []
        for prev_line in group_last_lines[:-1]:
            first_nl = ctx.starts[min(prev_line, len(ctx.lines) - 1)] + len(
                ctx.lines[min(prev_line, len(ctx.lines) - 1)]
            )
            blank_line = min(prev_line + 1, len(ctx.lines) - 1)
            second_nl = ctx.starts[blank_line] + len(ctx.lines[blank_line])
            if second_nl <= first_nl:
                second_nl = first_nl
            seps.append((first_nl, second_nl))
        last_group = groups[-1]
        last_te = last_group[1][-1] + 1 if last_group[1] else nl_at
        item_part = SourceRange(
            ctx.starts[item_line] + (len(raw) - len(raw.lstrip())),
            max(last_te, nl_at, *(pair[1] + 1 for pair in seps)),
        )
        source = list_item_source(
            item_part, marker_chars, marker_span,
            tuple(groups), tuple(seps),
        )
    return tuple(spans), source, tuple(nested_blocks)


def _cell_align(token) -> str:
    style = (token.attrs or {}).get("style") or ""
    align = ""
    for prop, raw in _parse_declarations(style):
        if prop == "text-align":
            parsed = _normalize_align(raw)
            if parsed:
                align = parsed
    return align


def _pipe_cell_columns(line: str) -> list[tuple[int, int]]:
    """``(col0, col1)`` for each cell's raw extent in a GFM pipe row."""
    n = len(line)
    lo, hi = 0, n
    while lo < hi and line[lo] in " \t":
        lo += 1
    while hi > lo and line[hi - 1] in " \t":
        hi -= 1
    if hi > lo and line[lo] == "|":
        lo += 1
    if hi > lo and line[hi - 1] == "|":
        hi -= 1
    cols: list[tuple[int, int]] = []
    cell_start = lo
    i = lo
    while i < hi:
        if line[i] == "\\" and i + 1 < hi and line[i + 1] == "|":
            i += 2
            continue
        if line[i] == "|":
            cols.append((cell_start, i))
            cell_start = i + 1
        i += 1
    cols.append((cell_start, hi))
    return cols


def _convert_table(cursor: _Cursor, ctx: _ParseContext) -> TableBlock:
    cursor.next()     # table_open
    header_row: tuple[tuple[InlineSpan, ...], ...] = ()
    header_aligns: tuple[str, ...] = ()
    header_sources: tuple[SegmentSource, ...] = ()
    rows: list[tuple[tuple[InlineSpan, ...], ...]] = []
    body_aligns: list[tuple[str, ...]] = []
    row_sources: list[tuple[SegmentSource, ...]] = []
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
            cells: list[tuple[InlineSpan, ...]] = []
            cell_sources: list[SegmentSource] = []
            head_row = section == "head"
            while (cell := cursor.peek()) is not None and cell.type != "tr_close":
                if cell.type in ("th_open", "td_open"):
                    if cell.type == "th_open":
                        head_row = True
                    cell_align = _cell_align(cell)
                    cursor.next()
                    inline = cursor.next()
                    cursor.next()  # th_close/td_close
                    raw_spans = _inline_spans(inline.children if inline else ())
                    row_spans = _trimmed(raw_spans)
                    cells.append(row_spans)
                    row.append(row_spans)
                    row_aligns.append(cell_align)
                    if ctx.with_sources:
                        line_index = int(inline.map[0]) if inline and inline.map else 0
                        raw = ctx.lines[line_index] if line_index < len(ctx.lines) else ""
                        columns = _pipe_cell_columns(raw)
                        col_index = len(cells) - 1
                        if col_index < len(columns):
                            c0, c1 = columns[col_index]
                            if c0 > c1:
                                c0 = c1
                            part = cell_bounds(raw, ctx.starts[line_index], c0, c1)
                            origin = c0 + (len(raw[c0:c1]) - len(raw[c0:c1].lstrip(" \t")))
                            raw_chars, raw_fulls = ctx.inline_source(inline, raw_spans, origin) or ((), ())
                            trim = trim_geometry(raw_chars, raw_fulls, raw_spans, row_spans)
                            seg = segment_from_chars(part, row_spans, *trim) if trim else None
                            cell_sources.append(seg or empty_segment())
                        else:
                            cell_sources.append(empty_segment())
                else:
                    cursor.next()
            cursor.next()     # tr_close
            if row:
                if head_row and not header_row and not rows:
                    header_row = tuple(row)
                    header_aligns = tuple(row_aligns)
                    header_sources = tuple(cell_sources)
                else:
                    rows.append(tuple(row))
                    body_aligns.append(tuple(row_aligns))
                    row_sources.append(tuple(cell_sources))
        else:
            cursor.next()
    cursor.next()     # table_close
    aligns: tuple[tuple[str, ...], ...] = (
        ((header_aligns,) if header_row else ()) + tuple(body_aligns)
    )
    col_count = max(
        (len(header_row), *(len(row) for row in rows)), default=0
    )
    all_sources: list[SegmentSource] = []
    if ctx.with_sources:
        if header_row:
            all_sources.extend(header_sources)
            all_sources.extend([empty_segment()] * (col_count - len(header_sources)))
        for cells_src in row_sources:
            all_sources.extend(cells_src)
            all_sources.extend([empty_segment()] * (col_count - len(cells_src)))
    return TableBlock(
        rows=tuple(rows), header=header_row, aligns=aligns,
        sources=tuple(all_sources) if ctx.with_sources else (),
    )


def parse_markdown_blocks(
    markdown: str, *, with_sources: bool = True
) -> tuple[HelpBlock, ...]:
    """CommonMark+GFM markdown -> engine blocks, with our figure extension.

    Figure segments are cut from the source first and spliced back in
    document order; everything else goes through markdown-it. All offsets in
    ``sources`` are against the newline-normalised source. ``with_sources=False``
    skips all source-geometry construction for display-only parsing; the default
    remains eager for direct parser callers.
    """
    _source, lines, starts = normalize_source(str(markdown or ""))
    out: list[HelpBlock] = []
    for segment in _split_figures(_source, lines, starts, with_sources=with_sources):
        kind, payload, first_line, last_line = segment
        if kind == "figure":
            if payload.alt or payload.path or payload.caption:
                out.append(payload)  # type: ignore[arg-type]
        elif isinstance(payload, str) and payload.strip():
            seg_lines = lines[first_line : last_line + 1]
            seg_starts = starts[first_line : last_line + 1]
            ctx = _ParseContext(
                seg_lines, seg_starts, with_sources=with_sources
            )
            out.extend(_convert_blocks(_Cursor(_parser().parse(payload)), ctx))
    return tuple(out)
