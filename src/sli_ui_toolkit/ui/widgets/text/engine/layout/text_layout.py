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
) -> tuple[QTextLayout, tuple[LinkHitBox, ...]]:
    """Lay out one styled run of text.

    ``color`` overrides the base ink for a caller that paints a LIST of rows
    with per-row colour (``ConsoleView``, whose lines carry their own ink);
    such a caller passes no ``color_token`` at all. The document/code paths
    leave ``color`` None and keep resolving ``color_token``. ``align`` is a
    normalized CSS/HTML horizontal alignment (``center|right|justify``;
    empty/``left`` keeps the default left alignment).
    """
    cursor = QTextCharFormat()
    if color is not None and color.isValid():
        cursor.setForeground(color)
    else:
        text_color = theme.try_get_color(color_token) or theme.try_get_color("dialog.text")
        if text_color is not None and text_color.isValid():
            cursor.setForeground(text_color)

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
    i = 0
    while i < len(text):
        style = styles[i]
        role = roles[i]
        j = i + 1
        while j < len(text) and styles[j] == style and roles[j] == role:
            j += 1
        fmt = QTextCharFormat(cursor)
        keepalive.append(fmt)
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
            if code_tint:
                # Per-character tint for inline `` `code` ``. Fence blocks
                # pass code_tint=False: their box is the background, and a
                # second overlay would darken the glyphs.
                code_bg = theme.try_get_color("help.code.background")
                if code_bg is not None and code_bg.isValid():
                    fmt.setBackground(code_bg)
        if style.href:
            # Links take the theme's link colour, not the accent: in the dark
            # theme the accent is the text colour itself, which made links
            # indistinguishable from the body around them.
            link_colour = theme.try_get_color("link")
            if link_colour is None or not link_colour.isValid():
                link_colour = theme.try_get_color("accent")
            if link_colour is not None and link_colour.isValid():
                fmt.setForeground(link_colour)
            if not style.underline:
                fmt.setUnderlineStyle(QTextCharFormat.UnderlineStyle.NoUnderline)
            link_ranges.append((i, j, style.href))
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
        fr = QTextLayout.FormatRange()
        fr.start = i
        fr.length = j - i
        fr.format = fmt
        format_ranges.append(fr)
        i = j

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
    for start, end, href in link_ranges:
        for li in range(layout.lineCount()):
            line = layout.lineAt(li)
            if not line.isValid():
                continue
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
