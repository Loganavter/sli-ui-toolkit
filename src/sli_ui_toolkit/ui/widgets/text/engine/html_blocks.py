"""HTML -> the document engine's blocks, on the stdlib parser.

``html.parser.HTMLParser`` (Python standard library, PSF licence - zero new
dependencies) drives a small state machine that emits the same ``HelpBlock``
tuple the markdown path produces, so both surfaces paint through ONE engine
(``layout/paint.py``). This replaced ``RichDocumentSurface`` (a raw
``QTextDocument`` painted without any viewport clip): a long HTML/markdown
body paid a full-document draw per frame while scrolling.

The subset is what hosts actually feed (release notes, system/video info
panels, Designer-era markup): paragraphs, headings, lists, pipe-shaped
tables, fenced ``pre``, inline bold/italic/code/link/colour, images.
Inline colour comes from ``style="color:..."`` (on any inline tag) or
``<font color=...>``; hex, ``rgb()``/``rgba()`` and named colours are
normalized to a canonical string on ``InlineSpan.color``, which the
layout applies as a QTextCharFormat foreground. Unknown tags are
transparent; ``script``/``style``/``head`` content is skipped.

This is deliberately a subset adapter, not a browser: it maps:

    blocks: p, div/section/... paragraph boundaries, h1..h6, ul/ol/li,
            table/thead/tbody/tr/td/th, pre/code[class=language-*], img, br
    inline: b/strong, i/em, code, a[href], s (del is not mapped yet),
            u/small/sub/sup (transparent - no visual effect),
            span/font[style="color:..."] and colour names/hex/rgb

It does NOT model: blockquote, figure/figcaption, hr, dl/dt/dd,
colspan/rowspan, nested lists, CSS properties other than inline ``color``
(font-size/weight/family, background, text-align, margins, dimensions,
borders), inline images, tables inside lists, or tag attributes other than
the listed ones (class only on ``code`` inside ``pre``)."""

from __future__ import annotations

import re
from html.parser import HTMLParser

from .markdown import (
    CodeBlock,
    HeadingBlock,
    HelpBlock,
    ImageBlock,
    InlineKind,
    InlineSpan,
    ListBlock,
    ParagraphBlock,
    TableBlock,
)

__all__ = ["parse_html_blocks", "html_to_plain_text"]

_SKIP_TAGS = frozenset({"script", "style", "head", "title", "noscript", "template"})
# Block boundaries: opening one flushes the current paragraph.
_BLOCK_TAGS = frozenset({
    "p", "div", "section", "article", "header", "footer", "main", "aside",
    "nav", "blockquote", "figure", "figcaption", "address", "fieldset",
})
_HEADING_TAGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
_WS_RE = re.compile(r"\s+")
_RGB_RE = re.compile(r"^rgba?\(([^)]*)\)$")
_NAMED_COLOR_RE = re.compile(r"^[a-zA-Z]+$")


def _normalize_color(raw: str | None) -> str | None:
    """Normalize a CSS/Qt colour to ``#rrggbb`` / ``#aarrggbb`` (``None`` when unsupported).

    Hex (3/4/6/8 digits), ``rgb()`` and ``rgba()`` are converted here; a plain
    CSS colour name (``red``) is left for QColor to resolve at paint time.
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
        return text
    return None


def _style_color(style: str) -> str | None:
    """The CSS ``color`` declaration of a style attribute (last one wins)."""
    found: str | None = None
    for declaration in str(style or "").split(";"):
        if ":" not in declaration:
            continue
        name, value = declaration.split(":", 1)
        if name.strip().lower() == "color":
            parsed = _normalize_color(value)
            if parsed is not None:
                found = parsed
    return found


def _tag_color(tag: str, attr: dict[str, str]) -> str | None:
    """Inline colour stated by a tag's ``style`` or ``<font color=...>``."""
    if "style" in attr:
        colour = _style_color(attr["style"])
        if colour is not None:
            return colour
    if tag == "font" and "color" in attr:
        return _normalize_color(attr["color"])
    return None


class _Inline:
    """One inline collector: spans accumulate with HTML whitespace rules."""

    __slots__ = ("spans",)

    def __init__(self) -> None:
        self.spans: list[InlineSpan] = []

    def add(self, text: str, kind: InlineKind, href: str | None, bold: bool,
            color: str | None = None) -> None:
        if not text:
            return
        if self.spans:
            last = self.spans[-1]
            if last.kind is kind and last.href == href and last.bold == bold and last.color == color:
                self.spans[-1] = InlineSpan(kind=kind, text=last.text + text, href=href, bold=bold, color=color)
                return
        self.spans.append(InlineSpan(kind=kind, text=text, href=href, bold=bold, color=color))

    def plain(self) -> str:
        return "".join(span.text for span in self.spans)

    def trimmed(self) -> tuple[InlineSpan, ...]:
        """Spans with leading/trailing whitespace of the whole run removed."""
        out = list(self.spans)
        while out:
            first = out[0].text.lstrip()
            if first:
                if first != out[0].text:
                    out[0] = InlineSpan(kind=out[0].kind, text=first, href=out[0].href, bold=out[0].bold, color=out[0].color)
                break
            out.pop(0)
        while out:
            last = out[-1].text.rstrip()
            if last:
                if last != out[-1].text:
                    out[-1] = InlineSpan(kind=out[-1].kind, text=last, href=out[-1].href, bold=out[-1].bold, color=out[-1].color)
                break
            out.pop()
        return tuple(out)

    def __bool__(self) -> bool:
        return bool(self.spans)


class _HtmlBlockParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[HelpBlock] = []
        self._para = _Inline()
        self._fmt: list[tuple[str, str | None, str | None]] = []  # (tag, href, color)
        self._skip = 0
        self._list: dict | None = None                        # {ordered, items, cur}
        self._heading: int | None = None
        self._pre: list[str] | None = None
        self._pre_lang = ""
        self._table: dict | None = None                       # {rows, header, cur_row, cell, in_head}
        self._heading_inline = _Inline()

    # -- inline state ------------------------------------------------------

    def _current_format(self) -> tuple[InlineKind, str | None, bool, str | None]:
        kind = InlineKind.TEXT
        href: str | None = None
        bold = False
        color: str | None = None
        for tag, tag_href, tag_color in self._fmt:
            if tag in ("b", "strong"):
                bold = True
                if kind is InlineKind.TEXT:
                    kind = InlineKind.BOLD
            elif tag in ("i", "em"):
                if kind in (InlineKind.TEXT, InlineKind.BOLD):
                    kind = InlineKind.ITALIC
            elif tag == "code":
                kind = InlineKind.CODE
            elif tag == "a":
                kind = InlineKind.LINK
                href = tag_href
            if tag_color is not None:
                color = tag_color
        return kind, href, bold, color

    def _collector(self) -> _Inline | None:
        if self._heading is not None:
            return self._heading_inline
        if self._table is not None and self._table["cell"] is not None:
            return self._table["cell"]
        if self._list is not None and self._list["cur"] is not None:
            return self._list["cur"]
        return self._para

    def _add_text(self, text: str) -> None:
        if self._skip or self._pre is not None:
            return
        text = _WS_RE.sub(" ", text.replace("\xa0", " "))
        collector = self._collector()
        if collector is None:
            return
        # A whitespace-only run between blocks is not content.
        if not text.strip() and not collector:
            return
        kind, href, bold, color = self._current_format()
        collector.add(text, kind, href, bold, color)

    # -- block flushing ------------------------------------------------------

    def _flush_para(self) -> None:
        spans = self._para.trimmed()
        self._para = _Inline()
        if spans:
            self.blocks.append(ParagraphBlock(spans=spans))

    def _flush_heading(self) -> None:
        if self._heading is None:
            return
        text = self._heading_inline.plain().strip()
        level = self._heading
        self._heading = None
        self._heading_inline = _Inline()
        if text:
            self.blocks.append(HeadingBlock(level=level, text=text))

    def _flush_list(self) -> None:
        if self._list is None:
            return
        items = tuple(item.trimmed() for item in self._list["items"] if item.trimmed())
        ordered = bool(self._list["ordered"])
        self._list = None
        if items:
            self.blocks.append(ListBlock(ordered=ordered, items=items))

    def _flush_table(self) -> None:
        if self._table is None:
            return
        rows = self._table["rows"]
        header = self._table["header"]
        self._table = None
        if rows or header:
            self.blocks.append(TableBlock(rows=tuple(rows), header=tuple(header)))

    def _flush_pre(self) -> None:
        if self._pre is None:
            return
        lines = tuple(self._pre)
        language = self._pre_lang
        self._pre = None
        self._pre_lang = ""
        while lines and not lines[-1].strip():
            lines = lines[:-1]
        self.blocks.append(CodeBlock(lines=lines, language=language))

    def _flush_all(self) -> None:
        self._flush_para()
        self._flush_heading()
        self._flush_list()
        self._flush_table()
        self._flush_pre()

    # -- parser hooks --------------------------------------------------------

    def handle_starttag(self, tag, attrs) -> None:
        tag = tag.lower()
        attr = {k.lower(): (v or "") for k, v in (attrs or [])}
        if tag in _SKIP_TAGS:
            self._skip += 1
            return
        if self._skip:
            return
        if tag == "br":
            collector = self._collector()
            if collector is not None:
                kind, href, bold, color = self._current_format()
                collector.add("\n", kind, href, bold, color)
            return
        if tag in _HEADING_TAGS:
            self._flush_all()
            self._heading = _HEADING_TAGS[tag]
            self._heading_inline = _Inline()
            return
        if tag in ("ul", "ol"):
            self._flush_para()
            self._flush_heading()
            if self._list is None:
                self._list = {"ordered": tag == "ol", "items": [], "cur": None}
            return
        if tag == "li":
            if self._list is None:
                self._flush_para()
                self._list = {"ordered": False, "items": [], "cur": None}
            else:
                self._end_list_item()
            self._list["cur"] = _Inline()
            return
        if tag == "pre":
            self._flush_all()
            self._pre = []
            self._pre_lang = ""
            return
        if tag == "table":
            self._flush_all()
            self._table = {"rows": [], "header": [], "cur_row": None, "cell": None,
                           "in_head": False, "row_is_head": False}
            return
        if tag == "thead":
            if self._table is not None:
                self._table["in_head"] = True
            return
        if tag == "tbody":
            if self._table is not None:
                self._table["in_head"] = False
            return
        if tag == "tr":
            if self._table is not None:
                self._table["cur_row"] = []
                self._table["row_is_head"] = bool(self._table["in_head"])
            return
        if tag in ("td", "th"):
            if self._table is not None:
                if tag == "th":
                    self._table["row_is_head"] = True
                self._table["cell"] = _Inline()
            return
        if tag == "img":
            self._flush_para()
            self.blocks.append(ImageBlock(alt=attr.get("alt", ""), path=attr.get("src", "")))
            return
        if tag == "hr":
            self._flush_all()
            return
        if tag == "code" and self._pre is not None:
            self._fmt.append((tag, None, None))
            klass = attr.get("class", "")
            for token in klass.split():
                if token.startswith("language-"):
                    self._pre_lang = token[len("language-"):]
                    break
            return
        if tag in _BLOCK_TAGS:
            self._flush_para()
            self._flush_heading()
            return
        if tag == "a":
            self._fmt.append((tag, attr.get("href") or None, _tag_color(tag, attr)))
            return
        if tag in ("b", "strong", "i", "em", "code", "span", "u", "s", "small", "sub", "sup", "font"):
            self._fmt.append((tag, None, _tag_color(tag, attr)))
            return
        # Unknown inline/container tag: transparent.

    def handle_endtag(self, tag) -> None:
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            if self._skip:
                self._skip -= 1
            return
        if self._skip:
            return
        if tag in _HEADING_TAGS:
            self._flush_heading()
            return
        if tag in ("ul", "ol"):
            self._end_list_item()
            self._flush_list()
            return
        if tag == "li":
            self._end_list_item()
            return
        if tag == "pre":
            self._pop_fmt("code")
            self._flush_pre()
            return
        if tag == "thead":
            if self._table is not None:
                self._table["in_head"] = False
            return
        if tag == "tbody":
            pass
            return
        if tag == "tr":
            if self._table is not None and self._table["cur_row"] is not None:
                row = tuple(cell.trimmed() for cell in self._table["cur_row"])
                if self._table["row_is_head"] and not self._table["rows"] and not self._table["header"]:
                    self._table["header"] = list(row)
                elif any(cell for cell in row):
                    self._table["rows"].append(row)
                self._table["cur_row"] = None
            return
        if tag in ("td", "th"):
            if self._table is not None and self._table["cell"] is not None:
                if self._table["cur_row"] is not None:
                    self._table["cur_row"].append(self._table["cell"])
                self._table["cell"] = None
            return
        if tag == "table":
            self._flush_table()
            return
        if tag in _BLOCK_TAGS or tag in ("p", "div"):
            self._flush_para()
            return
        self._pop_fmt(tag)

    def handle_data(self, data: str) -> None:
        if self._pre is not None:
            self._pre.append(data)
            return
        self._add_text(data)

    def close(self) -> None:
        super().close()
        self._flush_all()

    def _pop_fmt(self, tag: str) -> None:
        for index in range(len(self._fmt) - 1, -1, -1):
            if self._fmt[index][0] == tag:
                del self._fmt[index:]
                return

    def _end_list_item(self) -> None:
        if self._list is None or self._list["cur"] is None:
            return
        self._list["items"].append(self._list["cur"])
        self._list["cur"] = None


def parse_html_blocks(html: str) -> tuple[HelpBlock, ...]:
    """Parse host HTML into the document engine's blocks (see module docstring)."""
    parser = _HtmlBlockParser()
    parser.feed(str(html or ""))
    parser.close()
    return tuple(parser.blocks)


def html_to_plain_text(html: str) -> str:
    """The plain-text flattening a log console's ``setHtml`` needs.

    Blocks join with blank lines, ``<br>``/list items with single breaks -
    the same readable shape ``QTextDocument.toPlainText()`` produced, without
    importing Qt text classes for a string conversion.
    """
    parser = _HtmlBlockParser()
    parser.feed(str(html or ""))
    parser.close()
    parts: list[str] = []
    for block in parser.blocks:
        if isinstance(block, ParagraphBlock):
            parts.append("".join(span.text for span in block.spans))
        elif isinstance(block, HeadingBlock):
            parts.append(block.text)
        elif isinstance(block, ListBlock):
            for index, item in enumerate(block.items):
                marker = f"{index + 1}. " if block.ordered else "• "
                parts.append(marker + "".join(span.text for span in item))
        elif isinstance(block, CodeBlock):
            parts.append("\n".join(block.lines))
        elif isinstance(block, TableBlock):
            for row in (block.header,) + block.rows:
                if row:
                    parts.append(" | ".join("".join(span.text for span in cell) for cell in row))
        elif isinstance(block, ImageBlock):
            parts.append(block.alt)
    return "\n".join(part for part in parts if part != "").strip("\n")
