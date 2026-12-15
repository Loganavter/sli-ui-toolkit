"""Layout output model for help document body painting and hit-testing."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QRectF
from PySide6.QtGui import QPixmap, QTextLayout

AssetResolver = Callable[[str], str | Path | QPixmap | None]


@dataclass(frozen=True, slots=True)
class LinkHitBox:
    rect: QRectF
    href: str


@dataclass(frozen=True, slots=True)
class TextFragment:
    rect: QRectF
    global_start: int
    global_end: int
    layout: QTextLayout
    links: tuple[LinkHitBox, ...]
    #: fenced code block: painted inside a shaded rounded box; ``code_box``
    #: is the box rect (rect is the text area), ``code_language`` the fence
    #: language label (header row of the box, may be empty).
    code: bool = False
    code_box: QRectF | None = None
    code_language: str = ""


@dataclass(frozen=True, slots=True)
class PixmapFragment:
    rect: QRectF
    pixmap: QPixmap | None
    alt: str
    source_path: str = ""


@dataclass(frozen=True, slots=True)
class TableGeometry:
    """Border lines for one ``TableBlock`` — outer rect + row/column dividers.

    ``merged`` holds the outer rectangles of cells spanning multiple columns;
    internal vertical dividers crossing them are omitted by the painter.
    """

    rect: QRectF
    row_ys: tuple[float, ...]  # horizontal divider y-positions, between rows
    col_xs: tuple[float, ...]  # vertical divider x-positions, between columns
    merged: tuple[QRectF, ...] = ()


@dataclass(frozen=True, slots=True)
class QuoteRule:
    """Left rule painted for one ``BlockquoteBlock`` (theme separator token)."""

    rect: QRectF


@dataclass(frozen=True, slots=True)
class LayoutResult:
    width: float
    height: float
    text_fragments: tuple[TextFragment, ...]
    pixmaps: tuple[PixmapFragment, ...]
    anchors: dict[str, float]
    tables: tuple[TableGeometry, ...] = ()
    quote_rules: tuple[QuoteRule, ...] = ()
