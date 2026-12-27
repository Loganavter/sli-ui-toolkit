"""Document block model, inline parser and markdown compatibility alias.

``parse_help_blocks`` is a deprecated alias for ``parse_markdown_blocks``
(``mdit_blocks.py``): all markdown, help and rich-text entry points use the
one CommonMark+GFM parser with exact source geometry for copy-as-Markdown.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from enum import Enum
from typing import Iterable


_SCAN_SPECIAL_RE = re.compile(r"[`*\[<hw]")
_SCAN_SPECIAL_CHARS = "`*[<hw"


class InlineKind(str, Enum):
    TEXT = "text"
    BOLD = "bold"
    ITALIC = "italic"
    CODE = "code"
    LINK = "link"
    STRIKE = "strike"


@dataclass(frozen=True, slots=True)
class InlineSpan:
    """One inline run. ``bold`` carries the weight inherited from an
    enclosing ``**…**`` when the run has its own kind (code/link/italic),
    since the layout and selection index style by kind per character.

    ``color`` is an optional CSS/Qt colour string (normalized to
    ``#rrggbb`` / ``#aarrggbb`` by the HTML adapter); ``None`` keeps the
    containing block's ink. It lives in the block model so HTML inline
    colour survives the same adapter path as bold/italic/link.

    The presentation flags cover the HTML/CSS inline subset without
    changing the markdown parser: ``italic``/``underline``/``strike`` are
    explicit booleans so a nested ``style="font-style:normal"`` or
    ``text-decoration:none`` can cancel an ancestor; ``vertical_align`` is
    ``"sub"``/``"sup"``/``None``; ``highlight`` is a normalized CSS
    background colour (``<mark>`` defaults to yellow).
    """

    kind: InlineKind
    text: str
    href: str | None = None
    bold: bool = False
    color: str | None = None
    italic: bool = False
    underline: bool = False
    strike: bool = False
    vertical_align: str | None = None
    highlight: str | None = None


@dataclass(frozen=True, slots=True)
class SourceRange:
    """Absolute ``[start, end)`` character range in the source markdown."""

    start: int
    end: int


@dataclass(frozen=True, slots=True)
class SpanSource:
    """Source geometry of one inline span inside its part's plain text.

    ``plain_start``/``plain_end`` are offsets into the part's plain text (the
    list marker included, when the part is one); ``text`` is the span's text
    range in the source, ``full`` the same range with its markup delimiters
    (``**``, `` ` ``, ``[label](href)``). Copy-as-Markdown uses ``full`` only
    when the whole span is selected, so a partial selection never emits half
    a delimiter.
    """

    plain_start: int
    plain_end: int
    text: SourceRange
    full: SourceRange


@dataclass(frozen=True, slots=True)
class SegmentSource:
    """Source geometry for one selectable part (one text-index segment).

    ``part`` is the part's full structural range (heading line, list item
    line, cell text, whole code/figure fence) — the range copy-as-Markdown
    uses for separators between parts. ``emit`` is the range copied when the
    whole part is selected (it differs from ``part`` where the source carries
    invisible directives, e.g. a heading's ``{#anchor}``). ``chars`` maps the
    part's plain characters to their source offset, so a partial selection
    can be sliced without guessing.
    """

    part: SourceRange
    emit: SourceRange
    chars: tuple[int, ...]
    spans: tuple[SpanSource, ...] = ()


@dataclass(frozen=True, slots=True)
class HeadingBlock:
    level: int
    text: str
    anchor: str | None = None
    sources: tuple[SegmentSource, ...] = ()
    #: Rich inline runs for HTML headings; empty means render ``text`` plain
    #: (the markdown source path keeps its source-mapped plain heading).
    spans: tuple[InlineSpan, ...] = ()
    #: Optional CSS/HTML horizontal alignment: ``left|center|right|justify``.
    align: str = ""


@dataclass(frozen=True, slots=True)
class CodeBlock:
    """Fenced code block (`` ```lang … ``` ``), rendered monospaced.

    ``lines`` are the raw fence body lines, fences excluded.
    """

    lines: tuple[str, ...]
    language: str = ""
    sources: tuple[SegmentSource, ...] = ()


@dataclass(frozen=True, slots=True)
class ParagraphBlock:
    spans: tuple[InlineSpan, ...]
    sources: tuple[SegmentSource, ...] = ()
    #: Optional CSS/HTML horizontal alignment: ``left|center|right|justify``.
    align: str = ""


@dataclass(frozen=True, slots=True)
class ListBlock:
    ordered: bool
    items: tuple[tuple[InlineSpan, ...], ...]
    sources: tuple[SegmentSource, ...] = ()
    #: Nested blocks per item (parallel to ``items``): a nested ``ul``/``ol``,
    #: ``pre``, table, quote, figure, or extra paragraph inside an HTML
    #: ``<li>``. Markdown lists flatten nested items as before (empty).
    nested: tuple[tuple[HelpBlock, ...], ...] = ()
    #: First ordered-list number (CommonMark ``3.`` / HTML ``<ol start=3>``);
    #: ignored for bullet lists. Defaults to 1 for constructors without it.
    start: int = 1


@dataclass(frozen=True, slots=True)
class ImageBlock:
    alt: str
    path: str
    sources: tuple[SegmentSource, ...] = ()


@dataclass(frozen=True, slots=True)
class FigureBlock:
    alt: str
    path: str
    caption: str = ""
    side: str = "block"  # block | center | left | right
    width: int | None = None  # absolute px
    width_percent: float | None = None  # 1..100 of content column
    height: int | None = None
    sources: tuple[SegmentSource, ...] = ()  # absolute px
    #: Rich caption runs from an HTML ``<figcaption>``; empty means
    #: ``caption`` is parsed as markdown inline (the markdown path).
    caption_spans: tuple[InlineSpan, ...] = ()


@dataclass(frozen=True, slots=True)
class TableBlock:
    """Bordered table with an optional (bold) header row.

    ``rows`` is a tuple of rows; each row a tuple of cells; each cell a
    tuple of ``InlineSpan``. Two-column label/value rows (the Image
    Properties shape) are the common case; pipe-table parsing may produce
    any column count. ``header`` cells render bold and are separated from
    the body by a divider line.

    ``caption`` is optional rich caption runs rendered above the grid.
    ``aligns`` and ``colspans`` are parallel to ``(header,) + rows`` when
    header exists (otherwise ``rows``); a missing/short entry falls back to
    left alignment and a column span of one. Row spans are not modelled.
    """

    rows: tuple[tuple[tuple[InlineSpan, ...], ...], ...] = ()
    header: tuple[tuple[InlineSpan, ...], ...] = ()
    #: one source record per cell, in text-index order: header cells first,
    #: then each body row left-to-right (see ``text_index.add_table_cell``).
    sources: tuple[SegmentSource, ...] = ()
    caption: tuple[InlineSpan, ...] = ()
    caption_align: str = ""
    aligns: tuple[tuple[str, ...], ...] = ()
    colspans: tuple[tuple[int, ...], ...] = ()


@dataclass(frozen=True, slots=True)
class BlockquoteBlock:
    """A quoted run: its blocks render indented under a left rule (CommonMark ``>``)."""

    children: tuple[HelpBlock, ...]
    sources: tuple[SegmentSource, ...] = ()


@dataclass(frozen=True, slots=True)
class HrBlock:
    """A thematic break (``---``): a horizontal rule, no text."""

    sources: tuple[SegmentSource, ...] = ()


HelpBlock = (
    HeadingBlock | CodeBlock | ParagraphBlock | ListBlock | ImageBlock | FigureBlock | TableBlock
    | BlockquoteBlock | HrBlock
)


def parse_inline(text: str) -> tuple[InlineSpan, ...]:
    """Split a line into inline spans (bold / italic / code / link / text).

    Hand-written character scanner — no alternation regex, no key wordlist:

    - ``**…**`` → bold; the body is parsed recursively so nested spans work
      (``**a `b` c**`` gives bold text + bold code + bold text — the nested
      spans carry ``bold=True`` for the layout / selection index).
    - ``*…*`` → italic (body parsed recursively).
    - `` `…` `` → inline code; scans to the next backtick, never nests.
    - ``[label](href)`` → link (the label may itself contain inline spans).
    - anything else → text.

    An unterminated delimiter stays literal text; the scanner never raises
    and always advances, so it cannot loop and there is no regex
    backtracking. Source geometry is not part of this API — use
    :func:`_parse_inline_with_source` when copy-as-Markdown needs it.
    """
    spans, _, _, _ = _scan_spans(text, 0, end=None, base=0)
    if not spans:
        return (InlineSpan(InlineKind.TEXT, text),)
    return tuple(spans)


def _parse_inline_with_source(
    text: str, *, base: int = 0
) -> tuple[tuple[InlineSpan, ...], tuple[tuple[int, int, int, int], ...]]:
    """``parse_inline`` plus each span's source geometry.

    Returns ``(spans, sources)``; ``sources[i]`` is
    ``(text_start, text_end, full_start, full_end)`` in absolute source
    coordinates — the span's text range, and the same range with its markup
    delimiters (``**``, `` ` ``, ``[label](href)``). ``base`` shifts the
    offsets when ``text`` is a slice of the source line.
    """
    spans, sources, _, _ = _scan_spans(text, 0, end=None, base=base)
    if not spans:
        source = (base, base + len(text), base, base + len(text))
        return (InlineSpan(InlineKind.TEXT, text),), (source,)
    return tuple(spans), tuple(sources)


def _scan_spans(
    text: str,
    pos: int,
    *,
    end: str | None,
    base: int = 0,
) -> tuple[list[InlineSpan], list[tuple[int, int, int, int]], int, bool]:
    """Scan inline spans from ``pos`` until the ``end`` delimiter (or the end
    of ``text``). Returns ``(spans, sources, new_pos, terminated)``;
    ``terminated`` is True only when the closing delimiter was found and
    consumed. ``sources`` parallels ``spans`` with
    ``(text_start, text_end, full_start, full_end)`` absolute offsets."""
    spans: list[InlineSpan] = []
    sources: list[tuple[int, int, int, int]] = []
    buf: list[str] = []
    buf_start = pos
    n = len(text)

    def put(segment: str, at: int) -> None:
        nonlocal buf_start
        if not buf:
            buf_start = at
        buf.extend(segment)

    def flush() -> None:
        if buf:
            run = "".join(buf)
            spans.append(InlineSpan(InlineKind.TEXT, run))
            start = base + buf_start
            sources.append((start, start + len(run), start, start + len(run)))
            buf.clear()

    search_special = _SCAN_SPECIAL_RE.search
    extra_re = (
        None
        if not end or end[0] in _SCAN_SPECIAL_CHARS
        else re.compile(f"[{re.escape(end[0])}]")
    )
    while pos < n:
        if end is not None and text.startswith(end, pos):
            flush()
            return spans, sources, pos + len(end), True
        ch = text[pos]
        if ch == "`":
            close = text.find("`", pos + 1)
            if close != -1:
                flush()
                spans.append(InlineSpan(InlineKind.CODE, text[pos + 1 : close]))
                sources.append(
                    (base + pos + 1, base + close, base + pos, base + close + 1)
                )
                pos = close + 1
                continue
            put(ch, pos)
            pos += 1
            continue
        if text.startswith("**", pos):
            body, body_src, new_pos, terminated = _scan_spans(
                text, pos + 2, end="**", base=base
            )
            if terminated and body:
                flush()
                bold, bold_src = _as_bold(
                    body, body_src, full=(base + pos, base + new_pos)
                )
                spans.extend(bold)
                sources.extend(bold_src)
                pos = new_pos
                continue
            put("**", pos)
            pos += 2
            continue
        if ch == "*":
            close = _find_single_star(text, pos + 1)
            if close != -1:
                body, body_src, _, _ = _scan_spans(
                    text[pos + 1 : close], 0, end=None, base=base + pos + 1
                )
                flush()
                italic, italic_src = _as_italic(
                    body, body_src, full=(base + pos, base + close + 1)
                )
                spans.extend(italic)
                sources.extend(italic_src)
                pos = close + 1
                continue
            put(ch, pos)
            pos += 1
            continue
        if ch == "[":
            link = _parse_link(text, pos, base=base)
            if link is not None:
                link_spans, link_src, new_pos = link
                flush()
                spans.extend(link_spans)
                sources.extend(link_src)
                pos = new_pos
                continue
            put(ch, pos)
            pos += 1
            continue
        if ch == "<":
            auto = _parse_angle_autolink(text, pos)
            if auto is not None:
                href, new_pos = auto
                flush()
                spans.append(InlineSpan(InlineKind.LINK, href, href=href))
                sources.append((base + pos + 1, base + new_pos - 1, base + pos, base + new_pos))
                pos = new_pos
                continue
        if ch in ("h", "w") and (pos == 0 or not (text[pos - 1].isalnum() or text[pos - 1] == "_")) and _is_autolink_start(text, pos):
            new_pos = _autolink_end(text, pos)
            if new_pos > pos:
                url = text[pos:new_pos]
                href = ("http://" + url) if url.startswith("www.") else url
                flush()
                spans.append(InlineSpan(InlineKind.LINK, url, href=href))
                sources.append((base + pos, base + new_pos, base + pos, base + new_pos))
                pos = new_pos
                continue
        stop = n
        hit = search_special(text, pos + 1, n)
        if hit is not None:
            stop = hit.start()
        if extra_re is not None:
            hit = extra_re.search(text, pos + 1, n)
            if hit is not None and hit.start() < stop:
                stop = hit.start()
        put(text[pos:stop], pos)
        pos = stop

    flush()
    return spans, sources, pos, False


def _find_single_star(text: str, start: int) -> int:
    """Index of the next ``*`` that is NOT part of a ``**`` run, or -1.
    Keeps ``**a*b**`` bold (the interior star stays literal)."""
    n = len(text)
    i = start
    while i < n:
        if text[i] == "*":
            prev_star = i > 0 and text[i - 1] == "*"
            next_star = i + 1 < n and text[i + 1] == "*"
            if not prev_star and not next_star:
                return i
        i += 1
    return -1


def _as_bold(
    spans: list[InlineSpan],
    sources: list[tuple[int, int, int, int]],
    *,
    full: tuple[int, int],
) -> tuple[list[InlineSpan], list[tuple[int, int, int, int]]]:
    """Promote a parsed ``**…**`` body to bold runs (sources merged too)."""
    if not spans:
        return [], []
    if all(span.kind == InlineKind.TEXT and span.href is None for span in spans):
        merged = "".join(s.text for s in spans)
        text = (sources[0][0], sources[-1][1])
        return (
            [InlineSpan(InlineKind.BOLD, merged, bold=True)],
            [(text[0], text[1], full[0], full[1])],
        )
    return [replace(span, bold=True) for span in spans], list(sources)


def _as_italic(
    spans: list[InlineSpan],
    sources: list[tuple[int, int, int, int]],
    *,
    full: tuple[int, int],
) -> tuple[list[InlineSpan], list[tuple[int, int, int, int]]]:
    """Promote a parsed ``*…*`` body to an italic run (plain bodies only;
    nested kinds keep their own look and their own source geometry)."""
    if not spans:
        return [], []
    if all(span.kind == InlineKind.TEXT and span.href is None for span in spans):
        merged = "".join(s.text for s in spans)
        text = (sources[0][0], sources[-1][1])
        return (
            [InlineSpan(InlineKind.ITALIC, merged)],
            [(text[0], text[1], full[0], full[1])],
        )
    return spans, list(sources)


_AUTOLINK_PREFIXES = ("http://", "https://", "www.")
_AUTOLINK_TRAILING = ".,;:!?"


def _is_autolink_start(text: str, pos: int) -> bool:
    return text.startswith(_AUTOLINK_PREFIXES, pos)


def _autolink_end(text: str, pos: int) -> int:
    """End index of the bare URL at *pos* (GFM tail trimming).

    Runs to the next whitespace or ``<``; trailing sentence punctuation and
    unbalanced closing brackets stay outside the link, so ``(see
    https://e.com/x)`` keeps its closing paren as prose.
    """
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


def _parse_angle_autolink(text: str, pos: int) -> tuple[str, int] | None:
    """``<scheme:...>`` at *pos* -> (href, index past ``>``), or None."""
    if pos >= len(text) or text[pos] != "<":
        return None
    close = text.find(">", pos + 1)
    if close == -1:
        return None
    inner = text[pos + 1:close]
    if not inner or any(c.isspace() for c in inner):
        return None
    scheme, sep, _rest = inner.partition(":")
    if not sep or not scheme or not (scheme[0].isalpha() and all(
            c.isalnum() or c in "+-." for c in scheme)):
        return None
    return inner, close + 1


def _parse_link(
    text: str,
    pos: int,
    *,
    base: int = 0,
) -> (
    tuple[
        list[InlineSpan],
        list[tuple[int, int, int, int]],
        int,
    ]
    | None
):
    """Parse ``[label](href)`` at ``pos`` (0-based index of ``[``), or None
    when the shape is not a link. The label is parsed as inline content; every
    label span records the whole link as its ``full`` range, so selecting the
    label copies a usable link."""
    close_bracket = text.find("]", pos + 1)
    if close_bracket == -1 or close_bracket + 1 >= len(text) or text[close_bracket + 1] != "(":
        return None
    close_paren = text.find(")", close_bracket + 2)
    if close_paren == -1:
        return None
    label = text[pos + 1 : close_bracket]
    href = text[close_bracket + 2 : close_paren]
    body, body_src, _, _ = _scan_spans(
        label, 0, end=None, base=base + pos + 1
    )
    if not body:
        body = [InlineSpan(InlineKind.TEXT, label)]
        body_src = [(base + pos + 1, base + close_bracket, base + pos + 1, base + close_bracket)]
    out: list[InlineSpan] = []
    out_src: list[tuple[int, int, int, int]] = []
    full = (base + pos, base + close_paren + 1)
    for span, source in zip(body, body_src):
        if span.kind == InlineKind.TEXT and not span.bold:
            out.append(InlineSpan(InlineKind.LINK, span.text, href=href))
        else:
            out.append(replace(span, href=href))
        out_src.append((source[0], source[1], full[0], full[1]))
    return out, out_src, close_paren + 1






















def parse_help_blocks(markdown: str) -> tuple[HelpBlock, ...]:
    """Deprecated alias for :func:`mdit_blocks.parse_markdown_blocks`.

    Kept for source-compatible imports; every block carries ``sources``
    (``SegmentSource``) aligned one-to-one with the text-index segments so
    copy-as-Markdown maps a selection back to exact page source.
    """
    from .mdit_blocks import parse_markdown_blocks

    return parse_markdown_blocks(markdown)


def collect_heading_anchors(blocks: Iterable[HelpBlock]) -> tuple[tuple[str, str], ...]:
    """Return ``(anchor_id, title)`` for headings that expose an anchor."""
    items: list[tuple[str, str]] = []
    for block in blocks:
        if isinstance(block, HeadingBlock) and block.anchor:
            items.append((block.anchor, block.text))
    return tuple(items)


def spans_to_plain(spans: tuple[InlineSpan, ...]) -> str:
    return "".join(span.text for span in spans)


def blocks_to_plain_text(blocks: Iterable[HelpBlock]) -> str:
    """Flatten parsed blocks to plain text (page-level copy / search)."""
    parts: list[str] = []

    def collect(items: Iterable[HelpBlock]) -> None:
        for block in items:
            if isinstance(block, HeadingBlock):
                parts.append(spans_to_plain(block.spans) if block.spans else block.text)
            elif isinstance(block, CodeBlock):
                parts.append("\n".join(block.lines))
            elif isinstance(block, ParagraphBlock):
                parts.append(spans_to_plain(block.spans))
            elif isinstance(block, ListBlock):
                for index, item in enumerate(block.items, start=1):
                    prefix = (
                        f"{block.start + index - 1}. " if block.ordered else "• "
                    )
                    parts.append(prefix + spans_to_plain(item))
                    if index - 1 < len(block.nested):
                        collect(block.nested[index - 1])
            elif isinstance(block, ImageBlock):
                parts.append(block.alt or block.path)
            elif isinstance(block, FigureBlock):
                parts.append(block.caption or block.alt or block.path)
            elif isinstance(block, TableBlock):
                if block.caption:
                    parts.append(spans_to_plain(block.caption))
                all_rows: list[tuple[tuple[InlineSpan, ...], ...]] = []
                if block.header:
                    all_rows.append(block.header)
                all_rows.extend(block.rows)
                for row in all_rows:
                    # One part per cell — matches the text-index segments
                    # ``build_text_index`` emits per cell (see ``add_table_cell``).
                    for cell in row:
                        parts.append(spans_to_plain(cell))
            elif isinstance(block, BlockquoteBlock):
                # Children flatten like top-level blocks (the quote's own text,
                # no marker) - the text index emits the same segments.
                collect(block.children)
            # HrBlock carries no text and contributes no part.

    collect(blocks)
    return "\n\n".join(part for part in parts if part.strip())
