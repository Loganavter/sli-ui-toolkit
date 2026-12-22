"""Paint laid-out help document body content."""

from __future__ import annotations

from typing import cast

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import ui_font
from sli_ui_toolkit.ui.widgets.text.engine.layout.constants import (
    BODY_FONT_PX,
    CODE_HEADER_H,
    CODE_LABEL_FONT_PX,
    CODE_PAD_X,
    CODE_RADIUS,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.coords import (
    fragment_index_to_layout,
    normalized_range,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.types import (
    LayoutResult,
    TextFragment,
)


def paint_layout(
    painter: QPainter,
    layout: LayoutResult,
    *,
    selection_start: int | None,
    selection_end: int | None,
    theme: ThemeManager,
    selection_color: QColor | None = None,
    clip: QRectF | None = None,
) -> None:
    """Paint a laid-out body.

    ``selection_color`` lets a caller paint its own selection wash (the
    console's accent at its own alpha) instead of the document default;
    ``None`` keeps the accent-at-80 the document bodies use.

    ``clip`` (content coordinates) is the viewport's slice: fragments,
    pixmaps, tables and code boxes outside it are not painted at all.
    Without it a long document body paid a full walk - save/translate/
    restore per fragment - on EVERY frame, scroll included, which is
    what made a modest changelog lag harder than a sliced console log
    many times its size (measured 2026-12-13). Callers that already
    hand over a slice (the console) pass ``None``.
    """
    sel_a, sel_b = normalized_range(selection_start, selection_end)
    highlight = selection_color
    if highlight is None:
        highlight = theme.try_get_color("accent")
        if highlight is None or not highlight.isValid():
            highlight = QColor(59, 130, 246, 80)
        else:
            highlight = QColor(highlight)
            highlight.setAlpha(80)
    else:
        highlight = QColor(highlight)

    _paint_quote_rules(painter, layout, theme, clip)
    _paint_tables(painter, layout, theme, clip)
    _paint_code_boxes(painter, layout, theme, clip)

    for frag in layout.text_fragments:
        if clip is not None and not frag.rect.intersects(clip):
            continue
        painter.save()
        painter.translate(frag.rect.topLeft())
        frag.layout.draw(painter, QPointF(0, 0))
        if sel_a is not None and sel_b is not None:
            _paint_selection(painter, frag, sel_a, sel_b, highlight)
        painter.restore()

    for pix in layout.pixmaps:
        if clip is not None and not pix.rect.intersects(clip):
            continue
        if pix.pixmap is not None and not pix.pixmap.isNull():
            painter.drawPixmap(pix.rect.topLeft().toPoint(), pix.pixmap)
        else:
            painter.save()
            painter.setPen(theme.try_get_color("dialog.text") or QColor("#000000"))
            # Scale-resolve the fallback alt text (plain drawText would use
            # the raw painter font, i.e. the unscaled design size).
            font = ui_font(pixel_size=BODY_FONT_PX)
            painter.setFont(font)
            painter.drawText(pix.rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop), pix.alt)
            painter.restore()


def _paint_code_boxes(
    painter: QPainter, layout: LayoutResult, theme: ThemeManager, clip: QRectF | None = None
) -> None:
    """Shaded rounded box behind fenced code fragments + the fence language
    label in the box header (``help.code.background`` token; the token
    predates this painter and is only consumed here)."""
    boxes = [f for f in layout.text_fragments
             if f.code and f.code_box is not None and (clip is None or f.code_box.intersects(clip))]
    if not boxes:
        return
    background = theme.try_get_color("help.code.background")
    if background is None or not background.isValid():
        background = QColor(0, 0, 0, 13)
    from sli_ui_toolkit.ui.managers.ui_scale import scaled_px as _scaled_px
    from sli_ui_toolkit.ui.widgets.helpers.paint_contract import ensure_antialiasing

    painter.save()
    ensure_antialiasing(painter)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(background)
    # Every line of a code block shares the same ``code_box`` fragment, so
    # the box would be repainted once per line. The token is
    # semi-transparent — repeated strokes accumulate alpha and the shade
    # would depend on the block's line count. Paint each box exactly once.
    # (QRectF is not hashable; key on its geometry.)
    box_language: dict[tuple[float, float, float, float], str] = {}
    for frag in boxes:
        box = frag.code_box
        if box is None:
            continue
        key = (box.x(), box.y(), box.width(), box.height())
        box_language.setdefault(key, frag.code_language)
    code_radius = 0 if CODE_RADIUS <= 0 else _scaled_px(CODE_RADIUS)
    for key in box_language:
        painter.drawRoundedRect(QRectF(*key), code_radius, code_radius)
    label_color = QColor(theme.try_get_color("dialog.text") or QColor("#000000"))
    label_color.setAlpha(150)
    painter.setPen(label_color)
    painter.setFont(ui_font(pixel_size=CODE_LABEL_FONT_PX))
    for key, language in box_language.items():
        if not language:
            continue
        box = QRectF(*key)
        header = QRectF(
            box.left() + CODE_PAD_X,
            box.top(),
            max(1.0, box.width() - 2 * CODE_PAD_X),
            CODE_HEADER_H,
        )
        painter.drawText(
            header,
            int(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            ),
            language,
        )
    painter.restore()


def _structural_border_color(theme: ThemeManager) -> QColor:
    border = theme.try_get_color("help.separator")
    if border is None or not border.isValid():
        border = theme.try_get_color("dialog.border")
    if border is None or not border.isValid():
        border = QColor(128, 128, 128, 160)
    return border


def _paint_quote_rules(
    painter: QPainter, layout: LayoutResult, theme: ThemeManager, clip: QRectF | None = None
) -> None:
    if not layout.quote_rules:
        return
    border = _structural_border_color(theme)
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(border)
    for rule in layout.quote_rules:
        if clip is not None and not rule.rect.intersects(clip):
            continue
        painter.drawRect(rule.rect)
    painter.restore()


def _paint_tables(painter: QPainter, layout: LayoutResult, theme: ThemeManager, clip: QRectF | None = None) -> None:
    if not layout.tables:
        return
    border = _structural_border_color(theme)
    painter.save()
    pen = painter.pen()
    pen.setColor(border)
    pen.setWidthF(1.0)
    painter.setPen(pen)
    for table in layout.tables:
        if clip is not None and not table.rect.intersects(clip):
            continue
        painter.drawRect(table.rect)
        for row_y in table.row_ys:
            painter.drawLine(
                QPointF(table.rect.left(), row_y), QPointF(table.rect.right(), row_y)
            )
        for col_x in table.col_xs:
            # A colspan cell hides the divider from its top to its bottom.
            gaps = sorted(
                (merged.top(), merged.bottom())
                for merged in table.merged
                if merged.left() < col_x < merged.right()
            )
            if not gaps:
                painter.drawLine(
                    QPointF(col_x, table.rect.top()),
                    QPointF(col_x, table.rect.bottom()),
                )
                continue
            cursor = table.rect.top()
            for gap_top, gap_bottom in gaps:
                seg_top = max(cursor, gap_top)
                seg_bottom = min(gap_bottom, table.rect.bottom())
                if seg_top > cursor:
                    painter.drawLine(QPointF(col_x, cursor), QPointF(col_x, seg_top))
                cursor = max(cursor, seg_bottom)
            if cursor < table.rect.bottom():
                painter.drawLine(
                    QPointF(col_x, cursor), QPointF(col_x, table.rect.bottom())
                )
    painter.restore()


def _paint_selection(
    painter: QPainter,
    frag: TextFragment,
    sel_start: int,
    sel_end: int,
    color: QColor,
) -> None:
    overlap_start = max(sel_start, frag.global_start)
    overlap_end = min(sel_end, frag.global_end)
    if overlap_start >= overlap_end:
        return
    layout = frag.layout
    local_start = fragment_index_to_layout(frag, overlap_start)
    local_end = fragment_index_to_layout(frag, overlap_end)
    if local_end < local_start:
        local_start, local_end = local_end, local_start
    for li in range(layout.lineCount()):
        line = layout.lineAt(li)
        if not line.isValid():
            continue
        line_start = line.textStart()
        line_end = line_start + line.textLength()
        o_start = max(local_start, line_start)
        o_end = min(local_end, line_end)
        if o_start >= o_end:
            continue
        x1, _ = cast(tuple[float, int], line.cursorToX(o_start))
        x2, _ = cast(tuple[float, int], line.cursorToX(o_end))
        rect = QRectF(
            min(x1, x2),
            line.y(),
            abs(x2 - x1),
            line.height(),
        )
        painter.fillRect(rect, color)
