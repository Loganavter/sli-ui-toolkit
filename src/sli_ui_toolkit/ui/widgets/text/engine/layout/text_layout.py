"""QTextLayout construction and inline style formatting."""

from __future__ import annotations

from typing import cast

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QTextCharFormat,
    QTextLayout,
    QTextOption,
)

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.text.engine.markdown import InlineKind, InlineSpan
from sli_ui_toolkit.ui.widgets.text.engine.layout.constants import (
    PARAGRAPH_TAB_STOP_PX,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.types import LinkHitBox
from sli_ui_toolkit.ui.widgets.text.engine.text_index import (
    CharStyle,
    TextRole,
    TextRoleKind,
)


def styles_from_spans(
    spans: tuple[InlineSpan, ...],
) -> tuple[tuple[CharStyle, ...], tuple[TextRole, ...]]:
    styles: list[CharStyle] = []
    roles: list[TextRole] = []
    for span in spans:
        style = CharStyle(
            span.kind,
            span.href,
            span.bold,
            span.color,
            span.italic,
            span.underline,
            span.strike,
            span.vertical_align,
            span.highlight,
        )
        role = TextRole(TextRoleKind.BODY)
        for _ch in span.text:
            styles.append(style)
            roles.append(role)
    return tuple(styles), tuple(roles)


def text_layout_height(layout: QTextLayout) -> float:
    """Total painted height of a laid-out ``QTextLayout``."""
    height = layout.boundingRect().height()
    if layout.lineCount() == 0:
        return max(0.0, height)
    last = layout.lineAt(layout.lineCount() - 1)
    if not last.isValid():
        return max(0.0, height)
    positioned = last.y() + last.height()
    return max(height, positioned)


def _argb(color: QColor | None) -> str | None:
    return color.name(QColor.NameFormat.HexArgb) if color is not None else None


class _LayoutPassCache:
    """Per-layout-pass colour and character-format cache.

    Scoped to one ``layout_document`` call so palette/theme/font/override
    changes always get fresh colours and formats on the next pass. Cached
    formats are only ever read as templates for ``FormatRange.format``; every
    layout keeps its own reference in ``_format_keepalive``.
    """

    def __init__(self) -> None:
        self._colors: dict[str, QColor | None] = {}
        self._formats: dict[tuple, QTextCharFormat] = {}

    def color(self, theme: ThemeManager, token: str) -> QColor | None:
        if token not in self._colors:
            found = theme.try_get_color(token)
            self._colors[token] = QColor(found) if found is not None else None
        return self._colors[token]

    def format_for(
        self,
        style: CharStyle,
        role: TextRole,
        base_font: QFont,
        font_key: str,
        theme: ThemeManager,
        *,
        code_tint: bool,
        color_token: str,
        color: QColor | None,
    ) -> QTextCharFormat:
        base_ink: QColor | None
        if color is not None and color.isValid():
            base_ink = color
            ink_key = ("c", _argb(base_ink))
        else:
            ink_token = color_token if self.color(theme, color_token) is not None else "dialog.text"
            base_ink = self.color(theme, ink_token)
            ink_key = ("t", ink_token)

        use_code_tint = code_tint and style.kind == InlineKind.CODE
        code_bg = self.color(theme, "help.code.background") if use_code_tint else None
        use_link = bool(style.href)
        link_token: str | None = None
        link_colour: QColor | None = None
        if use_link:
            link_colour = self.color(theme, "link")
            if link_colour is None or not link_colour.isValid():
                link_token = "accent"
                link_colour = self.color(theme, link_token)
            else:
                link_token = "link"

        key = (
            style,
            role,
            font_key,
            ink_key,
            use_code_tint,
            ("t", "help.code.background") if code_bg is not None else None,
            use_link,
            ("t", link_token) if link_token is not None else None,
        )
        fmt = self._formats.get(key)
        if fmt is not None:
            return fmt

        fmt = QTextCharFormat()
        if base_ink is not None and base_ink.isValid():
            fmt.setForeground(base_ink)
        fmt.setFont(base_font)
        if role.kind == TextRoleKind.HEADING:
            fmt.setFontWeight(QFont.Weight.Bold)
        if style.bold or style.kind == InlineKind.BOLD:
            fmt.setFontWeight(QFont.Weight.Bold)
        if style.kind == InlineKind.ITALIC or style.italic:
            fmt.setFontItalic(True)
        if style.kind == InlineKind.STRIKE or style.strike:
            fmt.setFontStrikeOut(True)
        if style.underline:
            fmt.setFontUnderline(True)
        if style.kind == InlineKind.CODE:
            fmt.setFontFamilies(["monospace"])
            if code_bg is not None and code_bg.isValid():
                fmt.setBackground(code_bg)
        if use_link:
            # Links take the theme's link colour, not the accent: in the dark
            # theme the accent is the text colour itself, which made links
            # indistinguishable from the body around them.
            if link_colour is not None and link_colour.isValid():
                fmt.setForeground(link_colour)
            if not style.underline:
                fmt.setUnderlineStyle(QTextCharFormat.UnderlineStyle.NoUnderline)
        if style.color:
            # Explicit inline colour wins over the base/link ink; invalid CSS
            # values are ignored (the block ink stays).
            inline_colour = QColor(style.color)
            if inline_colour.isValid():
                fmt.setForeground(inline_colour)
        if style.highlight:
            # ``<mark>`` / CSS background-color; invalid values ignored.
            highlight = QColor(style.highlight)
            if highlight.isValid():
                fmt.setBackground(highlight)
        if style.vertical_align == "sub":
            fmt.setVerticalAlignment(QTextCharFormat.VerticalAlignment.AlignSubScript)
        elif style.vertical_align == "sup":
            fmt.setVerticalAlignment(QTextCharFormat.VerticalAlignment.AlignSuperScript)
        self._formats[key] = fmt
        return fmt


def _run_bounds(styles: tuple | list, roles: tuple | list) -> list[tuple[int, int]]:
    """Contiguous ``(styles[i], roles[i])`` runs; identity fast path for frozen
    per-character metadata produced by ``build_text_index`` / ``styles_from_spans``.
    """
    n = len(styles)
    bounds: list[tuple[int, int]] = []
    i = 0
    while i < n:
        style = styles[i]
        role = roles[i]
        j = i + 1
        while j < n:
            sj = styles[j]
            rj = roles[j]
            if (sj is style or sj == style) and (rj is role or rj == role):
                j += 1
            else:
                break
        bounds.append((i, j))
        i = j
    return bounds


def build_text_layout(
    text: str,
    styles: tuple[CharStyle, ...],
    roles: tuple,
    *,
    base_font: QFont,
    theme: ThemeManager,
    width: float,
    tab_stop_px: float = PARAGRAPH_TAB_STOP_PX,
    wrap_mode: QTextOption.WrapMode = QTextOption.WrapMode.WordWrap,
    code_tint: bool = True,
    color_token: str = "",
    color: QColor | None = None,
    align: str = "",
    _pass_cache: _LayoutPassCache | None = None,
) -> tuple[QTextLayout, tuple[LinkHitBox, ...]]:
    """Lay out one styled run of text.

    ``color`` overrides the base ink for a caller that paints a LIST of rows
    with per-row colour (``ConsoleView``, whose lines carry their own ink);
    such a caller passes no ``color_token`` at all. The document/code paths
    leave ``color`` None and keep resolving ``color_token``. ``align`` is a
    normalized CSS/HTML horizontal alignment (``center|right|justify``;
    empty/``left`` keeps the default left alignment).
    """
    cache = _pass_cache if _pass_cache is not None else _LayoutPassCache()

    option = QTextOption()
    option.setWrapMode(wrap_mode)
    option.setTabStopDistance(tab_stop_px)
    if align == "center":
        option.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    elif align == "right":
        option.setAlignment(Qt.AlignmentFlag.AlignRight)
    elif align == "justify":
        option.setAlignment(Qt.AlignmentFlag.AlignJustify)

    layout = QTextLayout(text, base_font)
    layout.setTextOption(option)

    format_ranges: list[QTextLayout.FormatRange] = []
    link_ranges: list[tuple[int, int, str]] = []
    # PySide6: ``QTextLayout.FormatRange.format`` holds a *reference* to the
    # QTextCharFormat's C++ object — when the Python wrapper is collected the
    # format dies and the layout draws with dangling formats (missing glyphs,
    # garbage background colors). Keep every wrapper alive for the layout's
    # lifetime.
    keepalive: list[QTextCharFormat] = []
    font_key = base_font.key()
    for i, j in _run_bounds(styles, roles):
        style = styles[i]
        role = roles[i]
        template = cache.format_for(
            style,
            role,
            base_font,
            font_key,
            theme,
            code_tint=code_tint,
            color_token=color_token,
            color=color,
        )
        fmt = QTextCharFormat(template)
        keepalive.append(fmt)
        if style.href:
            link_ranges.append((i, j, style.href))
        fr = QTextLayout.FormatRange()
        fr.start = i
        fr.length = j - i
        fr.format = fmt
        format_ranges.append(fr)

    layout.setFormats(format_ranges)
    layout._format_keepalive = keepalive  # type: ignore[attr-defined]
    layout.beginLayout()
    line_y = 0.0
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        line.setPosition(QPointF(0.0, line_y))
        line_y += line.height()
    layout.endLayout()

    links: list[LinkHitBox] = []
    if link_ranges:
        lines = [layout.lineAt(li) for li in range(layout.lineCount())]
        valid_lines = [line for line in lines if line.isValid()]
        for start, end, href in link_ranges:
            for line in valid_lines:
                line_start = line.textStart()
                line_end = line_start + line.textLength()
                overlap_start = max(start, line_start)
                overlap_end = min(end, line_end)
                if overlap_start >= overlap_end:
                    continue
                x1, _ = cast(tuple[float, int], line.cursorToX(overlap_start))
                x2, _ = cast(tuple[float, int], line.cursorToX(overlap_end))
                top = line.y()
                links.append(
                    LinkHitBox(
                        rect=QRectF(
                            min(x1, x2),
                            top,
                            abs(x2 - x1),
                            line.height(),
                        ),
                        href=href,
                    )
                )

    return layout, tuple(links)
