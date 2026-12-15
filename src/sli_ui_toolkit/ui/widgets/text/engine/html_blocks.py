"""HTML -> the document engine's blocks, on the stdlib parser.

``html.parser.HTMLParser`` (Python standard library, PSF licence - zero new
dependencies) builds a small tolerant tree that is converted into the same
``HelpBlock`` tuple the markdown path produces, so both surfaces paint through
ONE engine (``layout/paint.py``). This is a clean-room subset adapter, not a
browser and not a full QLabel rich-text engine.

Supported HTML/CSS subset
-------------------------

Blocks:

- paragraphs (``p``) and transparent block containers (``div``/``section``/
  ``article``/``header``/``footer``/``main``/``aside``/``nav``/``address``/
  ``fieldset``/``center``) with CSS/``align`` ``text-align``;
- headings ``h1``..``h6`` preserving inline spans (colour, emphasis, links,
  underline/strike/sub/sup/mark);
- ``blockquote`` -> ``BlockquoteBlock`` with recursively parsed child blocks;
- ``hr`` -> ``HrBlock``;
- ``figure``/``figcaption`` -> ``FigureBlock`` and standalone ``img`` ->
  ``ImageBlock``/``FigureBlock``; ``width``/``height`` (px or ``%``),
  ``align``, CSS ``float``/``text-align``, ``width``/``height`` map to the
  existing figure fields, and resolution stays on the host ``resolve_asset``;
- ``pre``/``code[class=language-*]`` -> ``CodeBlock``;
- ``ul``/``ol``/``li`` -> ``ListBlock``; nested ``ul``/``ol`` and other
  blocks inside ``li`` live in ``ListBlock.nested``; ``<li><p>`` paragraphs
  join with a line break in the item's spans; ``<ol start=...>`` sets the
  first item number, while ``type`` is ignored;
- ``table`` -> ``TableBlock`` with ``caption``, ``thead``/``tbody``/``tfoot``
  (first ``thead`` row is the header), per-cell ``align``/CSS
  ``text-align`` and ``colspan`` (layout widens the cell and omits its
  internal vertical dividers). ``rowspan`` is parsed safely but NOT merged:
  the cell stays in its own row, as documented. Row-length padding stays the
  model default.

Inline:

- ``b``/``strong``, ``i``/``em``, ``u``, ``s``/``strike``/``del``,
  ``sub``/``sup``, ``mark`` (yellow default highlight), ``code``,
  ``a[href]``, ``span``, ``font[color]``;
- inline ``style`` declarations and simple ``<style>`` class/element/id
  rules for ``color``, ``font-weight`` (bold/normal/numeric), ``font-style``
  (italic/oblique/normal), ``text-decoration``/``text-decoration-line``
  (underline/line-through/none), ``vertical-align``
  (sub/super/baseline), ``background-color`` (highlight) and ``text-align``;
  hex/rgb/rgba/named colours normalize to a canonical string. Precedence is
  explicit inline style > class style > tag default, invalid values are
  ignored, and nested spans restore the inherited context when they close.

Unsupported / deliberately not modelled: rowspan merging, ``dl``/``dt``/``dd``
description-list semantics and interactive ``details``/``summary`` (their
content stays visible as ordinary paragraphs), ``col``/``colgroup`` width
control, inline images inside a text run (an ``img`` is always a block),
CSS selectors beyond simple class/element/id selectors (descendant, child,
attribute, pseudo-classes and at-rules are ignored), stylesheets linkage
(``<link>``) and CSS properties beyond the list above. Unknown tags are
transparent; ``script``/``style``/``head``/``title``/``noscript``/``template``
content is never rendered as text. Malformed markup never raises: unclosed
tags close at EOF, stray closing tags are ignored, and block tags auto-close
an open paragraph/list item/table cell the way the old state machine did.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from html.parser import HTMLParser

from PySide6.QtGui import QColor

from .markdown import (
    BlockquoteBlock,
    CodeBlock,
    FigureBlock,
    HeadingBlock,
    HelpBlock,
    HrBlock,
    ImageBlock,
    InlineKind,
    InlineSpan,
    ListBlock,
    ParagraphBlock,
    TableBlock,
    spans_to_plain,
)

__all__ = ["parse_html_blocks", "parse_inline_html", "html_to_plain_text"]

_WS_RE = re.compile(r"\s+")
_RGB_RE = re.compile(r"^rgba?\(([^)]*)\)$")
_NAMED_COLOR_RE = re.compile(r"^[a-zA-Z]+$")
_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_IDENT_RE = re.compile(r"^[A-Za-z0-9_-]+$")

_HEADING_TAGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
_VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
})
# Elements whose content is never rendered as text (style is read for CSS).
_NON_RENDERING = frozenset({
    "style", "script", "title", "noscript", "template", "head", "meta",
    "link", "base",
})
_IGNORED_TEXT = frozenset({"style", "script", "title", "noscript", "template"})
_BLOCK_CONTAINERS = frozenset({
    "p", "div", "section", "article", "header", "footer", "main", "aside",
    "nav", "address", "fieldset", "center", "body", "html", "dl", "dt", "dd",
    "details", "summary", "figcaption",
})
_BLOCK_SPECIAL = frozenset({
    "blockquote", "hr", "pre", "table", "ul", "ol", "figure", "img", "li",
})
_ALL_BLOCK_TAGS = _BLOCK_CONTAINERS | _BLOCK_SPECIAL | frozenset(_HEADING_TAGS)
_INLINE_TAGS = frozenset({
    "a", "b", "strong", "i", "em", "code", "span", "u", "s", "strike",
    "del", "small", "sub", "sup", "font", "mark", "br", "wbr",
})


def _normalize_color(raw: str | None) -> str | None:
    """Normalize a CSS/Qt colour to ``#rrggbb`` / ``#aarrggbb`` (``None`` when unsupported).

    Hex (3/4/6/8 digits), ``rgb()`` and ``rgba()`` are converted here; a plain
    CSS colour name (``red``) is validated through QColor and kept as its name
    so the paint path resolves it the same way.
    """
    text = str(raw or "").strip().lower()
    if not text:
        return None
    if text.endswith("!important"):
        text = text[: -len("!important")].strip()
    if text.startswith("#"):
        digits = text[1:]
        if not all(ch in "0123456789abcdef" for ch in digits):
            return None
        if len(digits) == 3:
            digits = "".join(ch * 2 for ch in digits)
        elif len(digits) == 4:
            digits = "".join(ch * 2 for ch in digits)
        if len(digits) == 6:
            return "#" + digits
        if len(digits) == 8:
            # CSS is #rrggbbaa; Qt's 8-digit form is #aarrggbb.
            return "#" + digits[6:8] + digits[0:6]
        return None
    match = _RGB_RE.match(text)
    if match:
        parts = [part.strip() for part in match.group(1).split(",")]
        if len(parts) not in (3, 4):
            return None
        channels: list[int] = []
        for index, part in enumerate(parts):
            try:
                if part.endswith("%"):
                    value = round(float(part[:-1]) * 255 / 100)
                elif index == 3:
                    value = round(float(part) * 255)
                else:
                    value = round(float(part))
            except ValueError:
                return None
            channels.append(max(0, min(255, int(value))))
        if len(channels) == 3:
            return "#%02x%02x%02x" % tuple(channels)
        return "#%02x%02x%02x%02x" % (channels[3], channels[0], channels[1], channels[2])
    if _NAMED_COLOR_RE.match(text):
        return text if QColor(text).isValid() else None
    return None


def _parse_declarations(style: str) -> list[tuple[str, str]]:
    """Split a CSS declaration list into ordered ``(property, value)`` pairs."""
    out: list[tuple[str, str]] = []
    for declaration in str(style or "").split(";"):
        if ":" not in declaration:
            continue
        name, value = declaration.split(":", 1)
        prop = name.strip().lower()
        val = value.strip()
        if val.lower().endswith("!important"):
            val = val[: -len("!important")].strip()
        if prop:
            out.append((prop, val))
    return out


def _style_color(style: str) -> str | None:
    """The CSS ``color`` declaration of a style attribute (last valid wins)."""
    found: str | None = None
    for name, value in _parse_declarations(style):
        if name == "color":
            parsed = _normalize_color(value)
            if parsed is not None:
                found = parsed
    return found


def _normalize_align(raw: str | None) -> str:
    value = str(raw or "").strip().lower()
    if value == "start":
        value = "left"
    elif value == "end":
        value = "right"
    return value if value in {"left", "center", "right", "justify"} else ""


def _parse_weight(raw: str) -> bool | None:
    value = str(raw or "").strip().lower()
    if value in ("bold", "bolder"):
        return True
    if value in ("normal", "lighter"):
        return False
    try:
        number = int(value)
    except ValueError:
        return None
    if 100 <= number <= 900:
        return number >= 600
    return None


def _parse_font_style(raw: str) -> bool | None:
    value = str(raw or "").strip().lower()
    if value in ("italic", "oblique"):
        return True
    if value == "normal":
        return False
    return None


def _apply_text_decoration(value: str, underline: bool, strike: bool) -> tuple[bool, bool] | None:
    tokens = value.strip().lower().split()
    if not tokens:
        return None
    if "none" in tokens:
        return False, False
    recognized = [token for token in tokens if token in ("underline", "line-through", "overline")]
    if not recognized:
        return None
    if all(token == "overline" for token in recognized):
        return None
    return "underline" in tokens, "line-through" in tokens


def _parse_length(raw: str | None) -> tuple[str, float] | None:
    """Parse a CSS/HTML length -> ``("px", n)`` or ``("percent", n)``."""
    text = str(raw or "").strip().lower()
    if not text:
        return None
    if text.endswith("%"):
        try:
            value = float(text[:-1].strip())
        except ValueError:
            return None
        if value <= 0:
            return None
        return ("percent", max(1.0, min(100.0, value)))
    if text.endswith("px"):
        text = text[:-2].strip()
    try:
        value = float(text)
    except ValueError:
        return None
    if value <= 0:
        return None
    return ("px", max(1, int(round(value))))


@dataclass(frozen=True, slots=True)
class _InlineStyle:
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike: bool = False
    vertical_align: str | None = None
    color: str | None = None
    highlight: str | None = None
    code: bool = False
    href: str | None = None
    align: str = ""


@dataclass(frozen=True, slots=True)
class _Selector:
    specificity: int
    tag: str = ""
    cls: str = ""
    ident: str = ""


@dataclass(frozen=True, slots=True)
class _CssRule:
    selectors: tuple[_Selector, ...]
    declarations: tuple[tuple[str, str], ...]
    order: int


@dataclass(slots=True)
class _Node:
    tag: str
    attrs: dict[str, str]
    children: list[_Node]

    def __init__(self, tag: str, attrs: dict[str, str] | None = None) -> None:
        self.tag = tag
        self.attrs = attrs or {}
        self.children = []


def _parse_selectors(prelude: str) -> tuple[_Selector, ...]:
    out: list[_Selector] = []
    for raw in prelude.split(","):
        token = raw.strip()
        if not token or token.startswith("@") or any(ch in token for ch in " \t\r\n>+~[:*"):
            continue
        if token.startswith("#"):
            ident = token[1:]
            if _IDENT_RE.match(ident):
                out.append(_Selector(100, ident=ident))
            continue
        if token.startswith("."):
            cls = token[1:]
            if _IDENT_RE.match(cls):
                out.append(_Selector(10, cls=cls))
            continue
        if "." in token:
            tag, cls = token.split(".", 1)
            if _IDENT_RE.match(tag) and _IDENT_RE.match(cls):
                out.append(_Selector(11, tag=tag.lower(), cls=cls))
            continue
        if _IDENT_RE.match(token):
            out.append(_Selector(1, tag=token.lower()))
    return tuple(out)


def _parse_css(css: str, start_order: int = 0) -> list[_CssRule]:
    """Parse simple ``selector { declarations }`` rules; at-rules skipped."""
    text = _CSS_COMMENT_RE.sub("", str(css or ""))
    rules: list[_CssRule] = []
    order = start_order
    index = 0
    length = len(text)
    while index < length:
        opening = text.find("{", index)
        if opening == -1:
            break
        prelude = text[index:opening].strip()
        depth = 1
        cursor = opening + 1
        while cursor < length and depth:
            if text[cursor] == "{":
                depth += 1
            elif text[cursor] == "}":
                depth -= 1
            cursor += 1
        body = text[opening + 1 : cursor - 1] if depth == 0 else text[opening + 1 :]
        index = cursor
        if prelude.startswith("@"):
            continue
        selectors = _parse_selectors(prelude)
        if not selectors:
            continue
        declarations = tuple(_parse_declarations(body))
        if not declarations:
            continue
        rules.append(_CssRule(selectors=selectors, declarations=declarations, order=order))
        order += 1
    return rules


class _TreeBuilder(HTMLParser):
    """Tolerant tree builder over the stdlib parser."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root")
        self._stack: list[_Node] = [self.root]

    def _close_open(self, tags: frozenset[str] | set[str], *, boundary: frozenset[str] = frozenset()) -> None:
        for index in range(len(self._stack) - 1, 0, -1):
            tag = self._stack[index].tag
            if tag in tags:
                del self._stack[index:]
                return
            if tag in boundary:
                return

    def handle_starttag(self, tag, attrs) -> None:
        tag = tag.lower()
        attr = {k.lower(): (v or "") for k, v in (attrs or [])}
        if tag == "p":
            self._close_open({"p"})
        elif tag in _HEADING_TAGS:
            self._close_open(set(_HEADING_TAGS) | {"p"})
        elif tag in _ALL_BLOCK_TAGS:
            self._close_open({"p"})
        if tag == "li":
            self._close_open({"li"}, boundary=frozenset({"ul", "ol", "table", "blockquote"}))
        elif tag in ("dt", "dd"):
            self._close_open({"dt", "dd"}, boundary=frozenset({"dl"}))
        elif tag == "tr":
            self._close_open(
                {"tr"},
                boundary=frozenset({"table", "thead", "tbody", "tfoot"}),
            )
        elif tag in ("td", "th"):
            self._close_open({"td", "th"}, boundary=frozenset({"tr", "table"}))
        elif tag in ("thead", "tbody", "tfoot"):
            self._close_open({"thead", "tbody", "tfoot"}, boundary=frozenset({"table"}))
        node = _Node(tag, attr)
        self._stack[-1].children.append(node)
        if tag not in _VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag, attrs) -> None:
        self.handle_starttag(tag, attrs)
        tag = tag.lower()
        if tag not in _VOID_TAGS and self._stack[-1].tag == tag:
            self._stack.pop()

    def handle_endtag(self, tag) -> None:
        tag = tag.lower()
        if tag in _VOID_TAGS:
            return
        for index in range(len(self._stack) - 1, 0, -1):
            if self._stack[index].tag == tag:
                del self._stack[index:]
                return

    def handle_data(self, data: str) -> None:
        if not data:
            return
        if self._stack[-1].tag == "style":
            self._stack[-1].children.append(_Node("#rawtext"))
            self._stack[-1].children[-1].attrs["text"] = data
            return
        if any(node.tag in _IGNORED_TEXT for node in self._stack):
            return
        if self._stack[-1].tag in _NON_RENDERING:
            return
        self._stack[-1].children.append(_Node("#text"))
        self._stack[-1].children[-1].attrs["text"] = data

    def close(self) -> None:
        super().close()


class _Inline:
    """One inline collector: spans accumulate with HTML whitespace rules."""

    __slots__ = ("spans",)

    def __init__(self) -> None:
        self.spans: list[InlineSpan] = []

    def add(
        self,
        text: str,
        kind: InlineKind,
        href: str | None = None,
        bold: bool = False,
        color: str | None = None,
        italic: bool = False,
        underline: bool = False,
        strike: bool = False,
        vertical_align: str | None = None,
        highlight: str | None = None,
    ) -> None:
        if not text:
            return
        span = InlineSpan(
            kind=kind,
            text=text,
            href=href,
            bold=bold,
            color=color,
            italic=italic,
            underline=underline,
            strike=strike,
            vertical_align=vertical_align,
            highlight=highlight,
        )
        if self.spans:
            last = self.spans[-1]
            if (
                last.kind is kind
                and last.href == href
                and last.bold == bold
                and last.color == color
                and last.italic == italic
                and last.underline == underline
                and last.strike == strike
                and last.vertical_align == vertical_align
                and last.highlight == highlight
            ):
                self.spans[-1] = replace(last, text=last.text + text)
                return
        self.spans.append(span)

    def clear(self) -> None:
        self.spans.clear()

    def plain(self) -> str:
        return "".join(span.text for span in self.spans)

    def trimmed(self) -> tuple[InlineSpan, ...]:
        """Spans with leading/trailing whitespace of the whole run removed."""
        out = list(self.spans)
        while out:
            first = out[0].text.lstrip()
            if first:
                if first != out[0].text:
                    out[0] = replace(out[0], text=first)
                break
            out.pop(0)
        while out:
            last = out[-1].text.rstrip()
            if last:
                if last != out[-1].text:
                    out[-1] = replace(out[-1], text=last)
                break
            out.pop()
        return tuple(out)

    def __bool__(self) -> bool:
        return bool(self.spans)


def _kind_for(style: _InlineStyle) -> InlineKind:
    if style.code:
        return InlineKind.CODE
    if style.href:
        return InlineKind.LINK
    if style.strike:
        return InlineKind.STRIKE
    if style.italic:
        return InlineKind.ITALIC
    if style.bold:
        return InlineKind.BOLD
    return InlineKind.TEXT


class _Converter:
    def __init__(self, rules: list[_CssRule]) -> None:
        self._rules = rules

    # -- CSS cascade -------------------------------------------------------

    def _matching_rules(self, node: _Node) -> list[_CssRule]:
        tag = node.tag.lower()
        classes = set((node.attrs.get("class") or "").split())
        ident = node.attrs.get("id") or ""
        matched: list[_CssRule] = []
        for rule in self._rules:
            for selector in rule.selectors:
                if selector.tag and selector.tag != tag:
                    continue
                if selector.cls and selector.cls not in classes:
                    continue
                if selector.ident and selector.ident != ident:
                    continue
                matched.append(rule)
                break
        matched.sort(key=lambda rule: rule.order)
        return matched

    def _iter_declarations(self, node: _Node):
        matched = self._matching_rules(node)
        # CSS specificity: element < class < id; stable within a level.
        ordered: list[tuple[int, int, int, tuple[tuple[str, str], ...]]] = []
        for rule in matched:
            best = 0
            tag = node.tag.lower()
            classes = set((node.attrs.get("class") or "").split())
            ident = node.attrs.get("id") or ""
            for selector in rule.selectors:
                if selector.tag and selector.tag != tag:
                    continue
                if selector.cls and selector.cls not in classes:
                    continue
                if selector.ident and selector.ident != ident:
                    continue
                best = max(best, selector.specificity)
            if best:
                ordered.append((best, rule.order, 0, rule.declarations))
        ordered.sort(key=lambda entry: (entry[0], entry[1]))
        for _spec, _order, _seq, declarations in ordered:
            for prop, value in declarations:
                yield prop, value
        inline = node.attrs.get("style") or ""
        for prop, value in _parse_declarations(inline):
            yield prop, value

    def _apply_node(self, node: _Node, parent: _InlineStyle) -> _InlineStyle:
        style = replace(parent)
        tag = node.tag.lower()
        if tag in ("b", "strong"):
            style = replace(style, bold=True)
        elif tag in ("i", "em"):
            style = replace(style, italic=True)
        elif tag == "u":
            style = replace(style, underline=True)
        elif tag in ("s", "strike", "del"):
            style = replace(style, strike=True)
        elif tag == "sub":
            style = replace(style, vertical_align="sub")
        elif tag == "sup":
            style = replace(style, vertical_align="sup")
        elif tag == "mark":
            style = replace(style, highlight="#ffff00")
        elif tag == "code":
            style = replace(style, code=True)
        elif tag == "a":
            href = node.attrs.get("href")
            style = replace(style, href=href if href else None)
        elif tag == "font":
            colour = _normalize_color(node.attrs.get("color"))
            if colour is not None:
                style = replace(style, color=colour)
        align_attr = _normalize_align(node.attrs.get("align"))
        if align_attr:
            style = replace(style, align=align_attr)

        for prop, raw in self._iter_declarations(node):
            value = raw.strip()
            if not value or value.lower() in ("inherit", "unset", "initial"):
                continue
            if prop == "color":
                colour = _normalize_color(value)
                if colour is not None:
                    style = replace(style, color=colour)
            elif prop == "font-weight":
                weight = _parse_weight(value)
                if weight is not None:
                    style = replace(style, bold=weight)
            elif prop == "font-style":
                italic = _parse_font_style(value)
                if italic is not None:
                    style = replace(style, italic=italic)
            elif prop in ("text-decoration", "text-decoration-line"):
                decorations = _apply_text_decoration(
                    value, style.underline, style.strike
                )
                if decorations is not None:
                    underline, strike = decorations
                    style = replace(style, underline=underline, strike=strike)
            elif prop == "vertical-align":
                lowered = value.lower()
                if lowered in ("sub", "super"):
                    style = replace(style, vertical_align=("sub" if lowered == "sub" else "sup"))
                elif lowered == "baseline":
                    style = replace(style, vertical_align=None)
            elif prop == "background-color":
                if value.lower() in ("none", "transparent"):
                    style = replace(style, highlight=None)
                else:
                    colour = _normalize_color(value)
                    if colour is not None:
                        style = replace(style, highlight=colour)
            elif prop == "text-align":
                align = _normalize_align(value)
                if align:
                    style = replace(style, align=align)
        return style

    def _resolve_prop(self, node: _Node, names: tuple[str, ...], parser, initial=None):
        value = initial
        for prop, raw in self._iter_declarations(node):
            if prop in names:
                parsed = parser(raw)
                if parsed is not None:
                    value = parsed
        return value

    def _resolve_length(
        self, node: _Node, prop: str
    ) -> tuple[str, float] | None:
        attr_name = prop if prop in ("width", "height") else ""
        initial = _parse_length(node.attrs.get(attr_name)) if attr_name else None
        return self._resolve_prop(node, (prop,), _parse_length, initial)

    def _own_align(self, node: _Node) -> str:
        align = _normalize_align(node.attrs.get("align"))
        for prop, raw in self._iter_declarations(node):
            if prop == "text-align":
                parsed = _normalize_align(raw)
                if parsed:
                    align = parsed
        return align

    def _resolve_float(self, node: _Node) -> str:
        def parse(raw: str):
            value = raw.strip().lower()
            return value if value in ("left", "right", "none") else None

        value = self._resolve_prop(node, ("float",), parse, None)
        return value or ""

    # -- inline collection -------------------------------------------------

    def _append_text(self, collector: _Inline, text: str, style: _InlineStyle) -> None:
        if not text:
            return
        normalized = _WS_RE.sub(" ", text.replace("\xa0", " "))
        if not normalized:
            return
        if not normalized.strip() and not collector:
            return
        if collector.spans and normalized.startswith(" "):
            last = collector.spans[-1].text
            if last.endswith(" ") or last.endswith("\n"):
                normalized = normalized[1:]
                if not normalized:
                    return
        kind = _kind_for(style)
        collector.add(
            normalized,
            kind,
            style.href,
            style.bold,
            style.color,
            style.italic,
            style.underline,
            style.strike,
            style.vertical_align,
            style.highlight,
        )

    def _append_inline_node(self, node: _Node, ctx: _InlineStyle, collector: _Inline) -> None:
        if node.tag == "#text":
            self._append_text(collector, node.attrs.get("text", ""), ctx)
            return
        if node.tag == "#rawtext" or node.tag in _NON_RENDERING:
            return
        if node.tag == "br":
            kind = _kind_for(ctx)
            collector.add(
                "\n",
                kind,
                ctx.href,
                ctx.bold,
                ctx.color,
                ctx.italic,
                ctx.underline,
                ctx.strike,
                ctx.vertical_align,
                ctx.highlight,
            )
            return
        if node.tag in ("img", "hr"):
            return
        child_ctx = self._apply_node(node, ctx)
        for child in node.children:
            self._append_inline_node(child, child_ctx, collector)

    def _collect_inline(self, nodes: list[_Node], ctx: _InlineStyle) -> _Inline:
        collector = _Inline()
        for node in nodes:
            self._append_inline_node(node, ctx, collector)
        return collector

    # -- blocks ------------------------------------------------------------

    def convert(self, nodes: list[_Node]) -> list[HelpBlock]:
        return self._convert_children(nodes, _InlineStyle(), "")

    def _is_block_node(self, node: _Node) -> bool:
        if node.tag == "#text":
            return False
        if node.tag in _ALL_BLOCK_TAGS:
            return True
        if node.tag in _INLINE_TAGS or node.tag in _NON_RENDERING:
            return False
        return any(self._is_block_node(child) for child in node.children)

    def _convert_children(
        self, nodes: list[_Node], ctx: _InlineStyle, align: str
    ) -> list[HelpBlock]:
        out: list[HelpBlock] = []
        inline = _Inline()

        def flush_inline() -> None:
            spans = inline.trimmed()
            if spans:
                out.append(ParagraphBlock(spans=spans, align=align))
            inline.clear()

        for node in nodes:
            if node.tag == "#text":
                self._append_text(inline, node.attrs.get("text", ""), ctx)
                continue
            if node.tag == "#rawtext" or node.tag in _NON_RENDERING:
                continue
            if node.tag == "br":
                self._append_inline_node(node, ctx, inline)
                continue
            if node.tag == "img":
                flush_inline()
                out.extend(self._image_blocks(node, ctx, None))
                continue
            if self._is_block_node(node):
                flush_inline()
                out.extend(self._convert_block(node, ctx, align))
            else:
                self._append_inline_node(node, ctx, inline)
        flush_inline()
        return out

    def _convert_block(
        self, node: _Node, ctx: _InlineStyle, inherited_align: str
    ) -> list[HelpBlock]:
        tag = node.tag.lower()
        if tag in _NON_RENDERING or tag == "#rawtext":
            return []
        if tag == "hr":
            return [HrBlock()]
        if tag in _HEADING_TAGS:
            style = self._apply_node(node, ctx)
            spans = self._collect_inline(node.children, style).trimmed()
            if not spans:
                return []
            text = spans_to_plain(spans)
            return [HeadingBlock(
                level=_HEADING_TAGS[tag],
                text=text,
                spans=spans,
                align=style.align or inherited_align,
            )]
        if tag == "blockquote":
            style = self._apply_node(node, ctx)
            children = tuple(self._convert_children(
                node.children, style, style.align or inherited_align
            ))
            return [BlockquoteBlock(children=children)] if children else []
        if tag == "pre":
            return [self._code_block(node)]
        if tag == "table":
            block = self._parse_table(node, ctx, inherited_align)
            return [block] if block is not None else []
        if tag in ("ul", "ol"):
            return self._parse_list(node, ctx, inherited_align)
        if tag == "figure":
            return self._parse_figure(node, ctx, inherited_align)
        if tag == "img":
            return self._image_blocks(node, ctx, None)
        if tag in _ALL_BLOCK_TAGS or tag not in _INLINE_TAGS:
            style = self._apply_node(node, ctx)
            align = style.align or inherited_align
            return self._convert_children(node.children, style, align)
        # An inline tag in block position (malformed) is transparent text.
        return self._convert_children([node], ctx, inherited_align)

    # -- code --------------------------------------------------------------

    def _raw_text(self, node: _Node) -> str:
        parts: list[str] = []

        def walk(current: _Node) -> None:
            for child in current.children:
                if child.tag == "#text":
                    parts.append(child.attrs.get("text", ""))
                elif child.tag == "br":
                    parts.append("\n")
                elif child.tag in _NON_RENDERING or child.tag == "#rawtext":
                    continue
                else:
                    walk(child)

        walk(node)
        return "".join(parts)

    @staticmethod
    def _language_of(node: _Node) -> str:
        def klass_language(attrs: dict[str, str]) -> str:
            for token in (attrs.get("class") or "").split():
                if token.startswith("language-"):
                    return token[len("language-"):]
            return ""

        language = klass_language(node.attrs)
        if language:
            return language

        def walk(current: _Node) -> str:
            for child in current.children:
                if child.tag == "#text" or child.tag in _NON_RENDERING:
                    continue
                found = klass_language(child.attrs)
                if found:
                    return found
                nested = walk(child)
                if nested:
                    return nested
            return ""

        return walk(node)

    def _code_block(self, node: _Node) -> CodeBlock:
        raw = self._raw_text(node).replace("\r\n", "\n").replace("\r", "\n")
        # HTML ignores a single leading newline right after <pre>.
        if raw.startswith("\n"):
            raw = raw[1:]
        lines = raw.split("\n")
        while lines and not lines[-1].strip():
            lines.pop()
        return CodeBlock(lines=tuple(lines), language=self._language_of(node))

    # -- lists -------------------------------------------------------------

    @staticmethod
    def _list_start(node: _Node, ordered: bool) -> int:
        if not ordered:
            return 1
        raw = (node.attrs.get("start") or "").strip()
        if not raw:
            return 1
        try:
            value = int(raw)
        except ValueError:
            return 1
        return value if value >= 0 else 1

    def _parse_list(
        self, node: _Node, ctx: _InlineStyle, inherited_align: str
    ) -> list[HelpBlock]:
        ordered = node.tag.lower() == "ol"
        start = self._list_start(node, ordered)
        list_style = self._apply_node(node, ctx)
        list_align = list_style.align or inherited_align
        items: list[tuple[InlineSpan, ...]] = []
        nested: list[tuple[HelpBlock, ...]] = []
        for child in node.children:
            if child.tag in ("#text", "#rawtext") or child.tag in _NON_RENDERING:
                continue
            if child.tag == "li":
                item = self._parse_li(child, list_style, list_align)
                if item is None:
                    continue
                spans, nested_blocks = item
                items.append(spans)
                nested.append(nested_blocks)
            elif child.tag in ("ul", "ol"):
                # Malformed list directly inside a list: keep its items visible
                # as nested blocks on the preceding item (or append one).
                parsed = self._parse_list(child, list_style, list_align)
                if parsed:
                    if nested:
                        nested[-1] = nested[-1] + tuple(parsed)
                    else:
                        items.append((InlineSpan(InlineKind.TEXT, ""),))
                        nested.append(tuple(parsed))
            elif self._is_block_node(child):
                parsed = self._convert_block(child, list_style, list_align)
                if parsed:
                    if nested:
                        nested[-1] = nested[-1] + tuple(parsed)
                    else:
                        items.append((InlineSpan(InlineKind.TEXT, ""),))
                        nested.append(tuple(parsed))
            else:
                inline = _Inline()
                self._append_inline_node(child, list_style, inline)
                spans = inline.trimmed()
                if spans:
                    items.append(spans)
                    nested.append(())
        if not items:
            return []
        has_nested = any(blocks for blocks in nested)
        return [ListBlock(
            ordered=ordered,
            items=tuple(items),
            nested=tuple(nested) if has_nested else (),
            start=start,
        )]

    def _parse_li(
        self, node: _Node, list_style: _InlineStyle, inherited_align: str
    ) -> tuple[tuple[InlineSpan, ...], tuple[HelpBlock, ...]] | None:
        li_style = self._apply_node(node, list_style)
        align = li_style.align or inherited_align
        inline = _Inline()
        nested_blocks: list[HelpBlock] = []

        for child in node.children:
            if child.tag == "#text":
                self._append_text(inline, child.attrs.get("text", ""), li_style)
                continue
            if child.tag == "#rawtext" or child.tag in _NON_RENDERING:
                continue
            if child.tag in ("p", "div", "section"):
                p_style = self._apply_node(child, li_style)
                collector = self._collect_inline(child.children, p_style)
                if inline and collector.spans:
                    kind = _kind_for(li_style)
                    inline.add(
                        "\n",
                        kind,
                        li_style.href,
                        li_style.bold,
                        li_style.color,
                        li_style.italic,
                        li_style.underline,
                        li_style.strike,
                        li_style.vertical_align,
                        li_style.highlight,
                    )
                for span in collector.spans:
                    inline.spans.append(span)
                continue
            if child.tag == "br":
                self._append_inline_node(child, li_style, inline)
                continue
            if self._is_block_node(child):
                if child.tag in ("ul", "ol"):
                    nested_blocks.extend(self._parse_list(child, li_style, align))
                else:
                    nested_blocks.extend(self._convert_block(child, li_style, align))
                continue
            self._append_inline_node(child, li_style, inline)

        spans = inline.trimmed()
        if not spans and not nested_blocks:
            return None
        return spans, tuple(nested_blocks)

    # -- images and figures ------------------------------------------------

    def _resolve_size_pair(
        self, figure: _Node | None, img: _Node
    ) -> tuple[int | None, float | None, int | None]:
        width_value = self._resolve_length(img, "width")
        if width_value is None and figure is not None:
            width_value = self._resolve_length(figure, "width")
        height_value = self._resolve_length(img, "height")
        if height_value is None and figure is not None:
            height_value = self._resolve_length(figure, "height")
        width: int | None = None
        width_percent: float | None = None
        if width_value is not None:
            if width_value[0] == "percent":
                width_percent = width_value[1]
            else:
                width = int(width_value[1])
        height: int | None = None
        if height_value is not None and height_value[0] == "px":
            height = int(height_value[1])
        return width, width_percent, height

    def _figure_side(self, figure: _Node | None, img: _Node) -> str:
        nodes = ([figure] if figure is not None else []) + [img]
        for current in nodes:
            floated = self._resolve_float(current)
            if floated in ("left", "right"):
                return floated
        for current in nodes:
            align = self._own_align(current)
            if align in ("left", "center", "right"):
                return align
        return "block"

    def _image_blocks(
        self,
        img: _Node,
        ctx: _InlineStyle,
        figure: _Node | None,
        *,
        caption_spans: tuple[InlineSpan, ...] = (),
        caption: str = "",
    ) -> list[HelpBlock]:
        alt = img.attrs.get("alt", "")
        path = img.attrs.get("src", "")
        width, width_percent, height = self._resolve_size_pair(figure, img)
        side = self._figure_side(figure, img)
        if figure is not None or width is not None or width_percent is not None \
                or height is not None or side != "block":
            return [FigureBlock(
                alt=alt,
                path=path,
                caption=caption,
                side=side,
                width=width,
                width_percent=width_percent,
                height=height,
                caption_spans=caption_spans,
            )]
        return [ImageBlock(alt=alt, path=path)]

    def _parse_figure(
        self, node: _Node, ctx: _InlineStyle, inherited_align: str
    ) -> list[HelpBlock]:
        figure_style = self._apply_node(node, ctx)
        img_node: _Node | None = None
        caption_node: _Node | None = None

        def search(current: _Node) -> None:
            nonlocal img_node, caption_node
            for child in current.children:
                if child.tag == "img" and img_node is None:
                    img_node = child
                elif child.tag == "figcaption" and caption_node is None:
                    caption_node = child
                elif child.tag not in ("#text", "#rawtext") and child.tag not in _NON_RENDERING:
                    if child.tag != "figure":
                        search(child)

        search(node)
        if img_node is None:
            return self._convert_children(
                node.children, figure_style, figure_style.align or inherited_align
            )
        caption_spans: tuple[InlineSpan, ...] = ()
        if caption_node is not None:
            caption_style = self._apply_node(caption_node, figure_style)
            caption_spans = self._collect_inline(
                caption_node.children, caption_style
            ).trimmed()
        else:
            # Text outside the image counts as a caption when no figcaption
            # element is present.
            inline = _Inline()
            for child in node.children:
                if child.tag in ("img", "figcaption"):
                    continue
                self._append_inline_node(child, figure_style, inline)
            caption_spans = inline.trimmed()
        caption = spans_to_plain(caption_spans)
        return self._image_blocks(
            img_node,
            figure_style,
            node,
            caption_spans=caption_spans,
            caption=caption,
        )

    # -- tables ------------------------------------------------------------

    def _parse_table(
        self, node: _Node, ctx: _InlineStyle, inherited_align: str
    ) -> TableBlock | None:
        table_style = self._apply_node(node, ctx)
        table_align = table_style.align or inherited_align
        caption_node: _Node | None = None
        head_rows: list[_Node] = []
        body_rows: list[_Node] = []
        foot_rows: list[_Node] = []

        def collect_rows(container: _Node, target: list[_Node]) -> None:
            for child in container.children:
                if child.tag == "#text" or child.tag == "#rawtext" or child.tag in _NON_RENDERING:
                    continue
                if child.tag == "tr":
                    target.append(child)
                elif child.tag not in ("table",):
                    collect_rows(child, target)

        for child in node.children:
            if child.tag in ("#text", "#rawtext") or child.tag in _NON_RENDERING:
                continue
            if child.tag == "caption" and caption_node is None:
                caption_node = child
            elif child.tag == "thead":
                collect_rows(child, head_rows)
            elif child.tag == "tfoot":
                collect_rows(child, foot_rows)
            elif child.tag == "tbody":
                collect_rows(child, body_rows)
            elif child.tag == "tr":
                body_rows.append(child)
            elif child.tag in ("col", "colgroup"):
                continue
            else:
                collect_rows(child, body_rows)

        def parse_row(row_node: _Node):
            row_style = self._apply_node(row_node, table_style)
            row_align = row_style.align or table_align
            cells: list[tuple[InlineSpan, ...]] = []
            aligns: list[str] = []
            spans: list[int] = []
            has_th = False
            for child in row_node.children:
                if child.tag not in ("td", "th"):
                    continue
                if child.tag == "th":
                    has_th = True
                cell_style = self._apply_node(child, row_style)
                cell_spans = self._collect_inline(child.children, cell_style).trimmed()
                cells.append(cell_spans)
                aligns.append(cell_style.align or row_align)
                raw_span = child.attrs.get("colspan", "1").strip()
                try:
                    span = int(raw_span)
                except ValueError:
                    span = 1
                spans.append(max(1, min(span, 100)))
            if not cells:
                return None
            if not any(cell_spans for cell_spans in cells):
                # Empty row: skip only when every cell has no text at all; a
                # row of empty cells is still kept if it has multiple cells.
                if len(cells) < 2:
                    return None
            return cells, aligns, spans, has_th

        parsed_head = [r for r in (parse_row(n) for n in head_rows) if r is not None]
        parsed_body = [r for r in (parse_row(n) for n in body_rows) if r is not None]
        parsed_foot = [r for r in (parse_row(n) for n in foot_rows) if r is not None]

        header = None
        if parsed_head:
            header = parsed_head[0]
            ordered_body = parsed_head[1:] + parsed_body + parsed_foot
        else:
            ordered_body = parsed_body + parsed_foot
            if ordered_body and ordered_body[0][3]:
                header = ordered_body[0]
                ordered_body = ordered_body[1:]

        header_cells: tuple[tuple[InlineSpan, ...], ...] = ()
        header_aligns: tuple[str, ...] = ()
        header_spans: tuple[int, ...] = ()
        if header is not None:
            header_cells = tuple(header[0])
            header_aligns = tuple(header[1])
            header_spans = tuple(header[2])

        rows: list[tuple[tuple[InlineSpan, ...], ...]] = []
        aligns_rows: list[tuple[str, ...]] = []
        spans_rows: list[tuple[int, ...]] = []
        if header is not None:
            aligns_rows.append(header_aligns)
            spans_rows.append(header_spans)
        for cells, aligns, spans, _has_th in ordered_body:
            rows.append(tuple(cells))
            aligns_rows.append(tuple(aligns))
            spans_rows.append(tuple(spans))

        caption_spans: tuple[InlineSpan, ...] = ()
        caption_align = ""
        if caption_node is not None:
            caption_style = self._apply_node(caption_node, table_style)
            caption_spans = self._collect_inline(
                caption_node.children, caption_style
            ).trimmed()
            caption_align = caption_style.align or "center"
        if not header_cells and not rows:
            if not caption_spans:
                return None
        return TableBlock(
            rows=tuple(rows),
            header=header_cells,
            caption=caption_spans,
            caption_align=caption_align,
            aligns=tuple(aligns_rows),
            colspans=tuple(spans_rows),
        )


_INLINE_STYLE_CONVERTER = _Converter([])


def _inline_html_style(node: _Node, parent: _InlineStyle) -> _InlineStyle:
    """Apply the inline HTML tag/style rules of this adapter to *node*.

    Shared with the markdown-it adapter so inline HTML in markdown follows
    the same tag defaults and inline ``style`` cascade as HTML bodies.
    """
    return _INLINE_STYLE_CONVERTER._apply_node(node, parent)


def _parse_inline_html_events(
    fragment: str,
) -> tuple[tuple[str, str, dict[str, str]], ...]:
    """Tag events of an inline HTML fragment: ``(kind, tag, attrs)``.

    ``kind`` is ``"start"``, ``"end"`` or ``"void"``; comments, declarations
    and stray text yield no events, and malformed markup never raises.
    """
    events: list[tuple[str, str, dict[str, str]]] = []

    class _TagParser(HTMLParser):
        def handle_starttag(self, tag, attrs) -> None:
            events.append((
                "start",
                tag.lower(),
                {key.lower(): (value or "") for key, value in (attrs or [])},
            ))

        def handle_startendtag(self, tag, attrs) -> None:
            events.append((
                "void",
                tag.lower(),
                {key.lower(): (value or "") for key, value in (attrs or [])},
            ))

        def handle_endtag(self, tag) -> None:
            events.append(("end", tag.lower(), {}))

    parser = _TagParser(convert_charrefs=True)
    try:
        parser.feed(fragment)
        parser.close()
    except Exception:
        return ()
    return tuple(events)


def parse_html_blocks(html: str) -> tuple[HelpBlock, ...]:
    """Parse host HTML into the document engine's blocks (see module docstring)."""
    builder = _TreeBuilder()
    builder.feed(str(html or ""))
    builder.close()

    rules: list[_CssRule] = []

    def collect_styles(node: _Node) -> None:
        for child in node.children:
            if child.tag == "style":
                css = "".join(
                    grand.attrs.get("text", "")
                    for grand in child.children
                    if grand.tag == "#rawtext"
                )
                rules.extend(_parse_css(css, start_order=len(rules)))
            elif child.tag in ("#text", "#rawtext", "script", "title", "noscript", "template"):
                continue
            else:
                collect_styles(child)

    collect_styles(builder.root)
    blocks = _Converter(rules).convert(builder.root.children)
    return tuple(blocks)


def parse_inline_html(fragment: str) -> tuple[InlineSpan, ...]:
    """Parse a single inline HTML fragment into the engine's inline spans.

    Reuses the block adapter's tag/CSS handling (so an inline fragment in a
    ``ButtonRow.html`` follows the same subset as ``Text.set_html``); block
    boundaries, if malformed input creates any, flatten with newlines.
    """
    blocks = parse_html_blocks(fragment)
    spans: list[InlineSpan] = []

    def append(text: str, kind: InlineKind = InlineKind.TEXT) -> None:
        if text:
            spans.append(InlineSpan(kind, text))

    for block in blocks:
        if spans:
            append("\n")
        if isinstance(block, ParagraphBlock):
            spans.extend(block.spans)
        elif isinstance(block, HeadingBlock):
            spans.extend(block.spans or (InlineSpan(InlineKind.TEXT, block.text),))
        elif isinstance(block, CodeBlock):
            append("\n".join(block.lines), InlineKind.CODE)
        elif isinstance(block, ListBlock):
            for index, item in enumerate(block.items):
                if index:
                    append("\n")
                spans.extend(item)
        else:
            append(spans_to_plain(block.spans) if hasattr(block, "spans") else "")
    return tuple(spans)


def html_to_plain_text(html: str) -> str:
    """The plain-text flattening a log console's ``setHtml`` needs.

    Blocks join with single newlines (the readable shape a host's ``setHtml``
    expects), ``<br>``/list items with single breaks, table rows as
    ``cell | cell`` — the same shape ``QTextDocument.toPlainText`` produced,
    without importing Qt text classes for a string conversion.
    """
    blocks = parse_html_blocks(html)
    parts: list[str] = []

    def collect(items: tuple[HelpBlock, ...]) -> None:
        for block in items:
            if isinstance(block, ParagraphBlock):
                parts.append(spans_to_plain(block.spans))
            elif isinstance(block, HeadingBlock):
                parts.append(block.text or spans_to_plain(block.spans))
            elif isinstance(block, ListBlock):
                for index, item in enumerate(block.items):
                    marker = (
                        f"{block.start + index}. " if block.ordered else "• "
                    )
                    parts.append(marker + spans_to_plain(item))
                    if index < len(block.nested):
                        collect(block.nested[index])
            elif isinstance(block, CodeBlock):
                parts.append("\n".join(block.lines))
            elif isinstance(block, TableBlock):
                if block.caption:
                    parts.append(spans_to_plain(block.caption))
                for row in ((block.header,) if block.header else ()) + block.rows:
                    if row:
                        parts.append(
                            " | ".join(spans_to_plain(cell) for cell in row)
                        )
            elif isinstance(block, ImageBlock):
                parts.append(block.alt)
            elif isinstance(block, FigureBlock):
                parts.append(block.caption or block.alt or block.path)
            elif isinstance(block, BlockquoteBlock):
                collect(block.children)
            # HrBlock carries no text.

    collect(blocks)
    return "\n".join(part for part in parts if part != "").strip("\n")
