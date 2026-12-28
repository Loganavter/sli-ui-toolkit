"""Source geometry for ``mdit_blocks`` (markdown-it -> engine blocks).

All offsets refer to the newline-normalised source (``\\r\\n``/``\\r`` ->
``\\n``), the same string ``markdown_copy.markdown_for_range`` slices.
Coordinates come from the source lines named by markdown-it's ``token.map``
and a forward-only cursor over those lines, so repeated words or labels never
resolve to an earlier occurrence.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

from .markdown import (
    InlineKind,
    InlineSpan,
    SegmentSource,
    SourceRange,
    SpanSource,
)

_EMPTY_SEGMENT = SegmentSource(
    part=SourceRange(0, 0), emit=SourceRange(0, 0), chars=()
)
_ENTITY_RE = re.compile(r"&(?:#[xX][0-9a-fA-F]+|#[0-9]+|[a-zA-Z][a-zA-Z0-9]*);")
_TAG_RE = re.compile(r"<\/?[a-zA-Z][a-zA-Z0-9-]*(?:\s+[^<>]*)?\s*\/?>")
_ESCAPABLE = set("\\`*_{}[]()#+-.!~|$^&'\"<>?/:;=@")


def normalize_source(markdown: str) -> tuple[str, list[str], list[int]]:
    """Newline-normalised source, its lines, and each line's start offset."""
    source = markdown.replace("\r\n", "\n").replace("\r", "\n")
    lines = source.split("\n")
    starts: list[int] = []
    pos = 0
    for line in lines:
        starts.append(pos)
        pos += len(line) + 1
    return source, lines, starts


def _kind_for_style(st) -> InlineKind:
    from .html_blocks import _kind_for

    return _kind_for(st)


@dataclass(frozen=True, slots=True)
class _Tracked:
    span: InlineSpan
    offsets: tuple[int, ...]
    full: SourceRange

    @property
    def text(self) -> SourceRange:
        return SourceRange(self.offsets[0], self.offsets[-1] + 1)


class _NoMatch(Exception):
    """Source divergence from markdown-it's inline token stream."""


class _Cursor:
    def __init__(self, lines: list[str], starts: list[int], first: int, last: int, origin: int,
                 style=None):
        self.style = style
        self.lines = lines
        self.starts = starts
        self.line = first
        self.pos = origin
        self.last = last
        self.pending: list[tuple[str, tuple[int, ...]]] = []

    def at(self) -> int:
        return self.starts[self.line] + self.pos

    def flush(self, out: list[_Tracked], template) -> None:
        if not self.pending:
            return
        text = "".join(part for part, _offsets in self.pending)
        offsets = tuple(o for _p, os in self.pending for o in os)
        span = InlineSpan(
            _kind_for_style(template), text, template.href,
            template.bold, template.color, template.italic,
            template.underline, template.strike,
            template.vertical_align, template.highlight,
        )
        out.append(_Tracked(span, offsets,
                            SourceRange(offsets[0], offsets[-1] + 1)))
        self.pending.clear()

    def add(self, out: list[_Tracked], span: InlineSpan,
            offsets: tuple[int, ...]) -> None:
        if not span.text or not offsets:
            return
        self.flush(out, self.style())
        out.append(_Tracked(span, offsets,
                            SourceRange(offsets[0], offsets[-1] + 1)))

    def add_break(self, out: list[_Tracked], span: InlineSpan,
                  newline_at: int) -> None:
        """Map a hard/soft break's single emitted character to its newline."""
        self.flush(out, self.style())
        out.append(_Tracked(span, (newline_at,),
                            SourceRange(newline_at, newline_at + 1)))

    def next_line(self) -> int:
        nl = self.at() + len(self.lines[self.line]) - self.pos
        self.line += 1
        self.pos = 0
        if self.line <= self.last:
            q = re.match(r"^[ \t]*>[ \t]?", self.lines[self.line])
            if q:
                self.pos = q.end()
            line = self.lines[self.line]
            while self.pos < len(line) and line[self.pos] in " \t":
                self.pos += 1
        return nl

    def skip_spaces(self) -> None:
        if self.line > self.last:
            return
        line = self.lines[self.line]
        while self.pos < len(line) and line[self.pos] in " \t":
            self.pos += 1

    def plain(self, expected: str) -> tuple[int, ...]:
        """Consume decoded *expected* from the source; raise _NoMatch on divergence."""
        offsets: list[int] = []
        want = 0
        while want < len(expected):
            if self.line > self.last:
                raise _NoMatch()
            line = self.lines[self.line]
            base = self.starts[self.line]
            if self.pos >= len(line):
                if self.line >= self.last:
                    raise _NoMatch(f"plain ran off line at {self.at()}")
                self.next_line()
                continue
            ch = line[self.pos]
            if ch == "\\" and self.pos + 1 < len(line) and line[self.pos + 1] in _ESCAPABLE:
                if expected[want] == line[self.pos + 1]:
                    offsets.append(base + self.pos)
                    self.pos += 2
                    want += 1
                    continue
                self.pos += 2
                continue
            entity = _ENTITY_RE.match(line, self.pos)
            if entity is not None:
                decoded = html.unescape(entity.group(0))
                if expected.startswith(decoded, want):
                    offsets.extend([base + self.pos] * len(decoded))
                    self.pos = entity.end()
                    want += len(decoded)
                    continue
                self.pos = entity.end()
                continue
            if ch == expected[want]:
                offsets.append(base + self.pos)
                self.pos += 1
                want += 1
                continue
            if ch in "[]!<" and ch != expected[want]:
                # A link/image/autolink/HTML opener consumed by its own token.
                self.pos += 1
                continue
            raise _NoMatch(f"plain {expected!r} want={want} pos={self.pos} rest={line[self.pos:self.pos+15]!r}")
        return tuple(offsets)

    def markup(self, chars: str) -> int:
        start = self.at()
        if self.line > self.last:
            return start
        line = self.lines[self.line]
        while self.pos < len(line) and line[self.pos] in chars:
            self.pos += 1
        if self.at() == start:
            raise _NoMatch()
        return start


def tilde_run(lines: list[str], line: int, pos: int, last: int) -> int:
    """Length of the consecutive ``~`` delimiter run at ``(line, pos)``."""
    if line > last:
        return 0
    raw = lines[line]
    n = 0
    while pos + n < len(raw) and raw[pos + n] == "~":
        n += 1
    return n


def code_span(
    lines: list[str],
    starts: list[int],
    first: int,
    pos: int,
    last: int,
    content: str,
) -> tuple[SourceRange, tuple[int, ...], int, int] | None:
    """Locate a CommonMark code span and align *content* to source offsets.

    Handles multi-line spans (newlines normalise to spaces), backtick fences
    of any length, one leading/trailing padding space, and backslash-escaped
    pipes in GFM table cells.
    """
    if first > last:
        return None
    fence_start = first
    fence_pos = pos
    raw_line = lines[fence_start]
    if fence_pos >= len(raw_line) or raw_line[fence_pos] != "`":
        return None
    n = 0
    while fence_pos + n < len(raw_line) and raw_line[fence_pos + n] == "`":
        n += 1
    fence = "`" * n
    opener_end = fence_pos + n
    # Find the closing run of exactly n backticks across lines.
    body: list[tuple[int, int, int]] = []  # (line, col_start, col_end)
    line_no = fence_start
    col = opener_end
    close_line = -1
    close_col = -1
    while line_no <= last:
        raw = lines[line_no]
        if line_no > fence_start and col == 0:
            pass
        run = 0
        j = col
        while j < len(raw):
            if raw[j] == "`":
                run += 1
                j += 1
            else:
                if run == n:
                    close_line, close_col = line_no, j - n
                    break
                run = 0
                j += 1
        if run == n:
            close_line, close_col = line_no, j - n
        if close_line != -1:
            break
        body.append((line_no, col, len(raw)))
        line_no += 1
        col = 0
    if close_line == -1:
        return None
    if close_col > col:
        body.append((close_line, col, close_col))
    # Continuation lines of a paragraph inside a list/quote lose their
    # structural indent before the soft break becomes a single space.
    cont_indent = 0
    if len(body) > 1:
        cont_line = lines[body[1][0]]
        cont_indent = min(4, len(cont_line) - len(cont_line.lstrip(" ")))
    # Build normalised raw characters (line endings -> single space,
    # hard-break trailing spaces/backslash omitted) with source offsets.
    norm: list[tuple[str, int]] = []
    for index, (ln, c0, c1) in enumerate(body):
        raw = lines[ln]
        lead = cont_indent if index > 0 else 0
        begin = c0 + lead if index > 0 else c0
        segment = raw[begin:c1]
        if index + 1 < len(body):
            # CommonMark strips trailing spaces before a soft/hard break and
            # a trailing backslash; the break becomes one space.
            segment = segment.rstrip()
            if segment.endswith("\\"):
                segment = segment[:-1]
            if segment.startswith(" "):
                segment = segment.lstrip(" ")
            if segment:
                norm.extend((ch, starts[ln] + begin + k) for k, ch in enumerate(segment))
            nl_at = starts[ln] + len(raw)
            norm.append((" ", nl_at))
        else:
            norm.extend((ch, starts[ln] + begin + k) for k, ch in enumerate(segment))
    norm_text = "".join(ch for ch, _o in norm)
    stripped = norm_text
    pad = 0
    if len(stripped) >= 2 and stripped[0] == " " and stripped[-1] == " " and stripped.strip(" "):
        stripped = stripped[1:-1]
        pad = 1
    # Align *content* against the normalised source, skipping escaped pipes
    # (GFM table cells unescape ``\|`` to ``|`` before inline parsing).
    offsets: list[int] = []
    j = pad
    want = 0
    while want < len(content) and j < len(norm):
        ch, off = norm[j]
        if ch == content[want]:
            offsets.append(off)
            want += 1
            j += 1
            continue
        if ch == "\\" and j + 1 < len(norm) and norm[j + 1][0] == content[want]:
            offsets.append(norm[j + 1][1])
            want += 1
            j += 2
            continue
        return None
    if want < len(content):
        return None
    full = SourceRange(starts[fence_start] + fence_pos, starts[close_line] + close_col + n)
    return full, tuple(offsets), close_line, close_col + n


def inline_geometry(
    children,
    spans: tuple[InlineSpan, ...],
    lines: list[str],
    starts: list[int],
    first: int,
    last: int,
    origin: int,
) -> tuple[tuple[int, ...], tuple[SourceRange, ...]] | None:
    """Per-character source offsets and enclosing full ranges per emitted span.

    Returns ``None`` when the source cannot be aligned exactly.
    """
    from dataclasses import replace as _replace

    from .html_blocks import (
        _INLINE_TAGS,
        _InlineStyle,
        _Node,
        _inline_html_style,
        _kind_for,
        _parse_inline_html_events,
    )

    out: list[_Tracked] = []
    # stack: (key, href, node, open_start, close_end, is_angle)
    stack: list[tuple[str, str | None, _Node | None, int, int, bool]] = []
    pair_ranges: list[SourceRange] = []
    supported_html = _INLINE_TAGS - {"br", "wbr"}
    tokens = list(children or ())
    cur = _Cursor(lines, starts, first, last, origin, lambda: style())

    def style():
        st = _InlineStyle()
        for key, href, node, _s, _e, _a in stack:
            if key == "md:strong":
                st = _replace(st, bold=True)
            elif key == "md:em":
                st = _replace(st, italic=True)
            elif key == "md:s":
                st = _replace(st, strike=True)
            elif key == "md:code":
                st = _replace(st, code=True)
            elif key == "md:a":
                st = _replace(st, href=href)
            elif node is not None:
                st = _inline_html_style(node, st)
        return st

    def flush_open(key: str) -> SourceRange:
        for index in range(len(stack) - 1, -1, -1):
            if stack[index][0] == key:
                _k, _h, _n, start, end, _a = stack[index]
                del stack[index:]
                return SourceRange(start, end)
        raise _NoMatch(f"unmatched close {key}")

    def markup_delims(chars: str, count: int) -> int:
        start = cur.at()
        if cur.line > cur.last:
            raise _NoMatch()
        line = cur.lines[cur.line]
        for _ in range(count):
            if cur.pos >= len(line) or line[cur.pos] not in chars:
                raise _NoMatch(f"expected {chars!r} at {cur.at()}")
            cur.pos += 1
        pair_ranges.append(SourceRange(start, cur.at()))
        return start

    try:
        for tok in tokens:
            ttype = tok.type
            if ttype == "text":
                if not tok.content:
                    continue
                chunks = cur.plain(tok.content)
                cur.pending.append((tok.content, chunks))
            elif ttype == "code_inline":
                while cur.line <= cur.last:
                    line = cur.lines[cur.line]
                    if cur.pos >= len(line):
                        cur.next_line()
                        continue
                    if line[cur.pos] == "`":
                        break
                    cur.skip_spaces()
                    if cur.pos < len(line) and line[cur.pos] == "`":
                        break
                    if cur.pos >= len(line):
                        cur.next_line()
                        continue
                    raise _NoMatch(f"expected code fence at {cur.at()}")
                code = code_span(cur.lines, cur.starts, cur.line, cur.pos,
                                 cur.last, tok.content)
                if code is None:
                    return None
                full, code_offsets, end_line, end_pos = code
                pair_ranges.append(full)
                cur.line, cur.pos = end_line, end_pos
                st = style()
                span = InlineSpan(
                    InlineKind.CODE, tok.content, st.href,
                    st.bold, st.color, st.italic,
                    st.underline, st.strike, st.vertical_align, st.highlight,
                )
                cur.add(out, span, code_offsets)
            elif ttype in ("softbreak", "hardbreak"):
                nl = cur.next_line()
                content = " " if ttype == "softbreak" else "\n"
                cur.add_break(out, InlineSpan(InlineKind.TEXT, content), nl)
            elif ttype in ("strong_open", "em_open", "s_open", "link_open"):
                cur.flush(out, style())
                tag = {"strong_open": "strong", "em_open": "em",
                       "s_open": "s", "link_open": "a"}[ttype]
                if tag == "a":
                    if cur.line > cur.last:
                        return None
                    line = cur.lines[cur.line]
                    base = cur.starts[cur.line]
                    if line[cur.pos : cur.pos + 1] == "<":
                        open_start = base + cur.pos
                        cur.pos += 1
                        is_angle = True
                    else:
                        bracket = line.find("[", cur.pos)
                        if bracket == -1:
                            return None
                        prefix = line[cur.pos:bracket]
                        if any(ch.isalnum() for ch in prefix):
                            return None
                        open_start = base + bracket
                        cur.pos = bracket + 1
                        is_angle = False
                    stack.append((f"md:{tag}", (tok.attrs or {}).get("href"),
                                  None, open_start, -1, is_angle))
                else:
                    if tag == "s":
                        open_start = markup_delims("~", tilde_run(cur.lines, cur.line, cur.pos, cur.last))
                    else:
                        open_start = markup_delims("*_", 2 if tag == "strong" else 1)
                    stack.append((f"md:{tag}", None, None, open_start, -1, False))
            elif ttype in ("strong_close", "em_close", "s_close", "link_close"):
                tag = {"strong_close": "strong", "em_close": "em",
                       "s_close": "s", "link_close": "a"}[ttype]
                key = f"md:{tag}"
                if not any(e[0] == key for e in stack):
                    return None
                cur.flush(out, style())
                entry = next(e for e in stack if e[0] == key)
                is_angle = entry[5]
                if tag == "a":
                    if cur.line > cur.last:
                        return None
                    line = cur.lines[cur.line]
                    base = cur.starts[cur.line]
                    if is_angle:
                        gt = line.find(">", cur.pos)
                        if gt == -1:
                            return None
                        cur.pos = gt + 1
                    else:
                        tail = line[cur.pos:]
                        close_bracket = tail.find("]")
                        if close_bracket == -1:
                            return None
                        after = tail[close_bracket + 1 :]
                        if after.startswith("("):
                            close_paren = line.find(")", cur.pos + close_bracket + 1)
                            if close_paren == -1:
                                return None
                            cur.pos = close_paren + 1
                        elif after.strip():
                            # Reference link suffix ``[id]`` / ``[][id]``.
                            label_close = after.find("]")
                            if label_close == -1:
                                raise _NoMatch(f"unclosed reference label at {cur.at()}")
                            cur.pos = cur.pos + close_bracket + 1 + label_close + 1
                        else:
                            cur.pos = cur.pos + close_bracket + 1
                else:
                    if tag == "s":
                        markup_delims("~", tilde_run(cur.lines, cur.line, cur.pos, cur.last))
                    else:
                        markup_delims("*_", 2 if tag == "strong" else 1)
                end = cur.at()
                old = flush_open(key)
                pair_ranges.append(SourceRange(old.start, end))
            elif ttype == "image":
                if cur.line > cur.last:
                    return None
                line = cur.lines[cur.line]
                base = cur.starts[cur.line]
                bang = line.find("!", cur.pos)
                if bang == -1:
                    return None
                bracket = line.find("[", bang)
                close = line.find("]", bracket + 1) if bracket != -1 else -1
                paren = line.find(")", close + 1) if close != -1 else -1
                if paren == -1:
                    return None
                full = SourceRange(base + bang, base + paren + 1)
                pair_ranges.append(full)
                cur.pos = paren + 1
                alt = tok.content
                alt_offsets: tuple[int, ...] = ()
                if alt:
                    alt_children = tok.children or ()
                    from .mdit_blocks import _inline_spans

                    alt_spans = _inline_spans(alt_children)
                    alt_line = cur.line
                    alt_origin = bracket + 1
                    alt_last = line.count("\n", 0, close) + alt_line
                    alt_geom = inline_geometry(
                        alt_children, alt_spans, cur.lines, cur.starts,
                        alt_line, min(alt_last, cur.last), alt_origin,
                    )
                    if alt_geom is None:
                        return None
                    alt_offsets = alt_geom[0]
                    alt = "".join(s.text for s in alt_spans)
                    if len(alt_offsets) != len(alt):
                        return None
                st = style()
                span = InlineSpan(
                    _kind_for(st), alt, st.href,
                    st.bold, st.color, st.italic,
                    st.underline, st.strike, st.vertical_align, st.highlight,
                )
                cur.add(out, span, alt_offsets)
            elif ttype == "html_inline":
                cur.flush(out, style())
                if cur.line > cur.last:
                    return None
                line = cur.lines[cur.line]
                base = cur.starts[cur.line]
                matched = _TAG_RE.match(line, cur.pos)
                if matched is None:
                    return None
                content = matched.group(0)
                full = SourceRange(base + cur.pos, base + matched.end())
                pair_ranges.append(full)
                cur.pos = matched.end()
                for event, tag, attrs in _parse_inline_html_events(content):
                    if tag == "br":
                        cur.add_break(out, InlineSpan(InlineKind.TEXT, "\n"), full.start)
                    elif tag == "wbr":
                        continue
                    elif event == "start" and tag in supported_html:
                        stack.append((f"html:{tag}", None, _Node(tag, attrs),
                                      full.start, full.end, False))
                    elif event == "end":
                        for idx in range(len(stack) - 1, -1, -1):
                            if stack[idx][0] == f"html:{tag}":
                                entry = stack[idx]
                                del stack[idx:]
                                pair_ranges.append(SourceRange(entry[3], full.end))
                                break
            else:
                return None
        cur.flush(out, style())
    except _NoMatch:
        return None

    # Every markup pair is in stack (unclosed tags included); collect their
    # ranges and pick the smallest enclosing one per span.
    for _k, _h, _n, start, end, _a in stack:
        if end >= start:
            pair_ranges.append(SourceRange(start, end))
    enriched: list[_Tracked] = []
    for item in out:
        lo, hi = item.text.start, item.text.end
        best: SourceRange | None = None
        for rg in pair_ranges:
            if rg.start <= lo and hi <= rg.end and rg.end > rg.start:
                if best is None or (rg.end - rg.start) < (best.end - best.start):
                    best = rg
        full = best or SourceRange(lo, hi)
        enriched.append(_Tracked(item.span, item.offsets, full))
    # Flatten to one source offset and one enclosing full range per emitted
    # plain character, then cut at the exact span boundaries of _inline_spans
    # (which merges adjacent equal-style runs and drops whitespace after breaks).
    char_offsets: list[int] = []
    char_fulls: list[SourceRange] = []
    for item in enriched:
        if len(item.offsets) != len(item.span.text):
            return None
        char_offsets.extend(item.offsets)
        char_fulls.extend([item.full] * len(item.offsets))
    if len(char_offsets) != sum(len(span.text) for span in spans):
        return None
    pair_set = set(pair_ranges)
    # For linkified bare URLs (a single plain token split into TEXT/LINK/TEXT),
    # each span's full range is its own text range when no markup encloses it.
    pos = 0
    for span in spans:
        n = len(span.text)
        lo, hi = char_offsets[pos], char_offsets[pos + n - 1] + 1
        first_full = char_fulls[pos]
        if first_full not in pair_set or not (first_full.start <= lo and hi <= first_full.end):
            char_fulls[pos:pos + n] = [SourceRange(lo, hi)] * n
        pos += n
    return tuple(char_offsets), tuple(char_fulls)


def trim_geometry(
    raw_chars: tuple[int, ...],
    raw_fulls: tuple[SourceRange, ...],
    raw_spans: tuple[InlineSpan, ...],
    trimmed_spans: tuple[InlineSpan, ...],
) -> tuple[tuple[int, ...], tuple[SourceRange, ...]] | None:
    """Restrict per-character geometry to ``_trimmed``'s leading/trailing cut."""
    raw_plain = "".join(s.text for s in raw_spans)
    trim_plain = "".join(s.text for s in trimmed_spans)
    start = raw_plain.find(trim_plain)
    if start == -1 or len(raw_chars) != len(raw_plain):
        return None
    end = start + len(trim_plain)
    chars = raw_chars[start:end]
    fulls = raw_fulls[start:end]
    return chars, fulls


def segment_from_chars(
    part: SourceRange,
    spans: tuple[InlineSpan, ...],
    chars: tuple[int, ...],
    fulls: tuple[SourceRange, ...] | None = None,
    *,
    emit: SourceRange | None = None,
    prefix_chars: tuple[int, ...] = (),
    prefix_spans: tuple[SpanSource, ...] = (),
) -> SegmentSource | None:
    """Build a ``SegmentSource`` from per-character offsets and full ranges."""
    all_chars = prefix_chars + chars
    if len(all_chars) != len(prefix_spans) + sum(len(s.text) for s in spans):
        return None
    cursor = len(prefix_chars)
    span_sources: list[SpanSource] = list(prefix_spans)
    pos = 0
    for span in spans:
        n = len(span.text)
        if n == 0:
            return None
        full = fulls[pos] if fulls else SourceRange(chars[pos], chars[pos + n - 1] + 1)
        span_sources.append(
            SpanSource(
                plain_start=cursor,
                plain_end=cursor + n,
                text=SourceRange(chars[pos], chars[pos + n - 1] + 1),
                full=full,
            )
        )
        cursor += n
        pos += n
    return SegmentSource(
        part=part,
        emit=emit or part,
        chars=all_chars,
        spans=tuple(span_sources),
    )


def list_item_source(
    part: SourceRange,
    marker_chars: tuple[int, ...],
    marker_span: SpanSource | None,
    span_groups: tuple[
        tuple[tuple[InlineSpan, ...], tuple[int, ...], tuple[SourceRange, ...]], ...
    ],
    separator_offsets: tuple[tuple[int, int], ...],
    *,
    emit: SourceRange | None = None,
) -> SegmentSource | None:
    """Build one list item's ``SegmentSource`` from its paragraph groups."""
    chars: list[int] = list(marker_chars)
    spans: list[SpanSource] = []
    if marker_span is not None:
        spans.append(marker_span)
    plain = len(marker_chars)
    for index, (group_spans, group_chars, group_fulls) in enumerate(span_groups):
        if index:
            sep_pair = separator_offsets[index - 1] if index - 1 < len(separator_offsets) else (0, 0)
            chars.extend(sep_pair)
            sep = SourceRange(sep_pair[0], sep_pair[1] + 1)
            spans.append(SpanSource(plain, plain + 2, sep, sep))
            plain += 2
        pos = 0
        for span in group_spans:
            n = len(span.text)
            if pos + n > len(group_chars) or pos >= len(group_fulls):
                return None
            chars.extend(group_chars[pos : pos + n])
            spans.append(SpanSource(
                plain, plain + n,
                SourceRange(group_chars[pos], group_chars[pos + n - 1] + 1),
                group_fulls[pos],
            ))
            plain += n
            pos += n
    if len(chars) != plain:
        return None
    return SegmentSource(
        part=part, emit=emit or part, chars=tuple(chars), spans=tuple(spans),
    )


def empty_segment() -> SegmentSource:
    return _EMPTY_SEGMENT


def code_source(
    body_lines: tuple[str, ...],
    body_starts: tuple[int, ...],
    part: SourceRange,
) -> SegmentSource | None:
    """One ``SegmentSource`` for a code block's single text-index segment."""
    offsets: list[int] = []
    for index, (line, start) in enumerate(zip(body_lines, body_starts)):
        if index:
            offsets.append(body_starts[index - 1] + len(body_lines[index - 1]))
        offsets.extend(range(start, start + len(line)))
    if len(offsets) != sum(len(line) for line in body_lines) + max(0, len(body_lines) - 1):
        return None
    return SegmentSource(part=part, emit=part, chars=tuple(offsets))


def image_source(
    part: SourceRange,
    alt: str,
    path: str,
    raw_line: str,
    line_start: int,
    alt_offset: int | None,
    path_offset: int | None,
) -> SegmentSource | None:
    """One ``SegmentSource`` for a standalone image (alt or path as text)."""
    text = alt or path
    start = alt_offset if alt and alt_offset is not None else path_offset
    if not text or start is None or start + len(text) > line_start + len(raw_line):
        return None
    chars = tuple(range(start, start + len(text)))
    span = SpanSource(
        plain_start=0,
        plain_end=len(text),
        text=SourceRange(start, start + len(text)),
        full=part,
    )
    return SegmentSource(part=part, emit=part, chars=chars, spans=(span,))


def list_marker_chars(
    line: str,
    line_start: int,
    marker_len: int,
    *,
    checked: bool | None = None,
) -> tuple[int, ...]:
    """Source offsets for the plain marker characters emitted by the text index.

    ``"• "`` (or ``"3. "``) maps to the source marker's characters; a task
    checkbox ``"☑ "`` / ``"☐ "`` maps to the ``[x]`` / ``[ ]`` characters,
    with the trailing space included when the source has one after ``]``.
    """
    if checked is not None:
        box = line.find("[")
        if box == -1:
            return ()
        if box + 2 < len(line) and line[box + 2] == "]":
            second = box + 2
            if box + 3 < len(line) and line[box + 3] in " \t":
                second = box + 3
            return (line_start + box, line_start + second)
        return (line_start + box, line_start + min(box + 1, len(line) - 1))
    prefix = re.match(r"^[ \t]*(?:>[ \t]?)*", line)
    start = line_start + (prefix.end() if prefix else 0)
    return tuple(range(start, start + marker_len))


def cell_bounds(line: str, line_start: int, col0: int, col1: int) -> SourceRange:
    """Trimmed source extent of one GFM pipe-table cell."""
    raw = line[col0:col1]
    lead = len(raw) - len(raw.lstrip(" \t"))
    trail = len(raw) - len(raw.rstrip(" \t"))
    start = line_start + col0 + lead
    return SourceRange(start, max(start, line_start + col1 - trail))
