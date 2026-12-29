"""ConsoleView — painted, read-only multi-line console surface.

The console's glyphs are shaped and drawn by the toolkit's text engine: one
``QTextLayout`` per source line (``build_text_layout``, wrapped at the content
width, the line's colour/bold/italic baked into its ``QTextCharFormat``
spans), painted through the engine's ``paint_layout``. What the widget owns is
the console: the line model, max-lines trimming, a ``MinimalistScrollBar``,
follow-the-tail auto-scroll, the selection state, clipboard copy and a themed
right-click menu (Copy / Select all / Clear) through ``ContextMenuMixin``.

The widget owns its own surface (background/border read from
``ThemeManager``), so it needs no QSS. Hosts append :class:`ConsoleLine`
objects through :meth:`ConsoleView.append`; the log/process consoles layer
their level semantics on top.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Iterable

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QTextOption,
    QColor,
    QFont,
    QFontMetrics,
    QFontMetricsF,
    QGuiApplication,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
    QShowEvent,
    QTextLayout,
    QWheelEvent,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import apply_ui_font, pin_font_size
from sli_ui_toolkit.ui.managers.ui_metrics import (
    AXIS_FONT,
    AXIS_SCALE,
    connect_ui_metrics,
)
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import (
    MINIMAL_SCROLLBAR_WIDTH,
    MinimalistScrollBar,
)
from sli_ui_toolkit.ui.widgets.helpers.context_menu import (
    ContextMenuMixin,
    TriggeredCallback,
)
from sli_ui_toolkit.ui.widgets.helpers.edge_fade import (
    EDGE_FADE_MAX_HEIGHT,
    edge_fade_line_height,
    edge_fade_ramp_height,
    paint_edge_fade_ramps,
    resolve_edge_fade_colour,
)
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import (
    crisp_stroke_rect,
    rounded_rect_path,
    set_rounded_clip,
)
from sli_ui_toolkit.ui.widgets.helpers.selection_coordinator import (
    claim_selection,
    release_selection,
)
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    TokenOverrideMixin,
    resolve_token,
)

if TYPE_CHECKING:
    from sli_ui_toolkit.ui.widgets.composite.context_menu.models import (
        ContextMenuEntry,
    )

#: Context-menu action ids (stable for hosts that bind their own translator).
CONSOLE_COPY_ACTION_ID = "console.copy"
CONSOLE_SELECT_ALL_ACTION_ID = "console.select_all"
CONSOLE_CLEAR_ACTION_ID = "console.clear"
from sli_ui_toolkit.ui.widgets.text.engine.layout.coords import (
    fragment_layout_to_index,
    line_for_y,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.hit_test import (
    hit_test_text_offset,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.paint import paint_layout
from sli_ui_toolkit.ui.widgets.text.engine.layout.text_layout import (
    build_text_layout,
    styles_from_spans,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.types import (
    LayoutResult,
    TextFragment,
)
from sli_ui_toolkit.ui.widgets.text.engine.markdown import InlineKind, parse_inline
from sli_ui_toolkit.ui.widgets.text.engine.selection import TextSelection
from sli_ui_toolkit.ui.widgets.text.engine.text_index import (
    CharStyle,
    TextRole,
    TextRoleKind,
)

#: Design-px surface metrics (scaled through ``UiScale`` at read time).
_RADIUS = 6
_PADDING = 6
_BOTTOM_TOLERANCE = 2
#: Design-px cap for the clipped-edge ramp (dynamic painted height comes
#: from the content line height/scale through the shared edge fade helper).
_EDGE_FADE_HEIGHT = EDGE_FADE_MAX_HEIGHT
#: Alpha of the selection wash (the engine's document bodies use 80; the
#: console shipped 90 and a log's low-contrast rows need it).
_SELECTION_ALPHA = 90
#: Bound on the line-layout LOOKUP dict. The prepared layouts themselves are
#: owned by the row table (one per live source line, so memory is bounded by
#: what is on screen); this dict only answers "have I shaped this exact line
#: before" for a line that arrives new, and a trimmed log leaves keys of lines
#: it no longer holds, so past this it is dropped whole. A pass no longer
#: depends on it: see `_ensure_layout`.
_ROW_CACHE_LIMIT = 4096

#: A row's shaping key: `(raw source text, ink rgba, bold, italic, markdown)`.
#: Two lines with the same key are interchangeable, so a stored layout can be
#: reused verbatim. The raw source text is the key's text field (not the
#: rendered plain text), so a markdown line and a plain line never collide.
RowKey = tuple[str, int, bool, bool, bool]
#: One row-table entry: the key that shaped it, the engine layout, its wrapped
#: row count, its first-line ascent and the rendered text length (the two
#: scalars every pass reads).
RowEntry = tuple[RowKey, QTextLayout, int, float, int]


@dataclass(frozen=True)
class ConsoleLine:
    """One logical console line (a source line, before word-wrap).

    ``color`` is the resolved paint color for the whole line (``None`` means
    "use the view's default text token"). ``bold``/``italic`` carry per-line
    emphasis — the consoles use them for errors/commands. ``markdown`` opts the
    line's inline markup (``**bold**``, ``*italic*``, `` `code` ``,
    ``[label](href)``) into rendering through the text engine; ``text`` stays
    the source markup and the default is off.
    """

    text: str
    color: QColor | None = None
    bold: bool = False
    italic: bool = False
    markdown: bool = False


@dataclass(frozen=True)
class VisualLine:
    """A wrapped visual row: a slice of its source line.

    ``start``/``end`` are character offsets into the source line's rendered
    plain text, so a visual row maps back to an exact character range
    (selection, copy and identity checks all use this).
    """

    text: str
    source_index: int
    start: int
    end: int


def _build_console_menu(
    view: "ConsoleView",
) -> tuple[tuple[ContextMenuEntry, ...], TriggeredCallback]:
    """Copy / Select all / Clear entries for the console's right-click menu.

    Consumed by :class:`~sli_ui_toolkit.ui.widgets.helpers.context_menu.ContextMenuMixin`
    (and through it the toolkit ``ContextMenu`` composite, never a raw
    ``QMenu``), so the popup paints in the active theme and keeps the platform
    placement the other toolkit menus use.
    """
    # Imported here, not at module scope: importing the submodule runs
    # ``context_menu/__init__``, which pulls the flyout stack and cycles back
    # through ``composite`` — the console must stay importable on its own.
    from sli_ui_toolkit.ui.widgets.composite.context_menu.models import (
        ContextMenuAction,
    )

    def on_triggered(action_id: str, _data: object) -> None:
        if action_id == CONSOLE_COPY_ACTION_ID:
            view.copy()
        elif action_id == CONSOLE_SELECT_ALL_ACTION_ID:
            view.select_all()
        elif action_id == CONSOLE_CLEAR_ACTION_ID:
            view.clear()

    has_lines = bool(view.lines())
    entries: tuple[ContextMenuEntry, ...] = (
        ContextMenuAction(
            CONSOLE_COPY_ACTION_ID,
            "Copy",
            # The row needs "is anything selected", never the text itself: the
            # join this used to run cost 0.21 ms per 1 000 selected rows (10.5 ms
            # over 50 000) on every right-click (measured 2026-12-08).
            enabled=view.has_selection(),
        ),
        ContextMenuAction(
            CONSOLE_SELECT_ALL_ACTION_ID,
            "Select all",
            enabled=has_lines,
        ),
        ContextMenuAction(
            CONSOLE_CLEAR_ACTION_ID,
            "Clear",
        ),
    )
    return entries, on_triggered


class ConsoleView(ContextMenuMixin, QWidget, TokenOverrideMixin):
    """Painted, read-only console surface (no stock text widget)."""

    def __init__(self, parent: QWidget | None = None, *, max_lines: int | None = None,
                 surface_token: str | None = "surface.background",
                 corner_radius: int | None = None, border: bool = True) -> None:
        super().__init__(parent)
        #: Which theme token the console's own plate is filled with, and its radius. A host that
        #: places the console on a page whose other panes paint `dialog.background` says so here
        #: instead of the console answering with a second plate (2026-12-09: the Logs pane and the
        #: Render Queue pane are the same page and looked like two different surfaces).
        self._surface_token = surface_token
        self._surface_radius = None if corner_radius is None else int(corner_radius)
        #: Whether the plate is outlined. A console placed beside panes that paint a fill only
        #: (a table, a card) reads as a different surface when it keeps its own outline.
        self._surface_border = bool(border)
        self.theme_manager = ThemeManager.get_instance()
        self._lines: list[ConsoleLine] = []
        self._max_lines: int | None = None if max_lines is None else max(0, int(max_lines))
        self._font = apply_ui_font(self)
        self._font_external = False
        self._row_height = 1
        self._pad = scaled_px(_PADDING)
        self._scroll_reserve = scaled_px(MINIMAL_SCROLLBAR_WIDTH)
        self._layout_dirty = True
        #: Bumped whenever `_lines` changes. A pass records the version its row
        #: table was built from, so marking the layout dirty without changing
        #: the lines (a show, a same-size resize) reuses the table instead of
        #: rebuilding it - a rebuild is a pass over every row.
        self._model_version = 0
        self._rows_version: int | None = None
        self._plain_text_cache: str | None = None
        self._wrap_width: int | None = None
        # Every glyph is shaped and drawn by the text engine: one prepared
        # QTextLayout per source line (wrapped at the content width), cached
        # per (text, colour, emphasis) for the life of one wrap width. `_rows`
        # is the engine's own geometry table - paint and hit-testing build
        # `TextFragment`s from it on demand, no second painter exists here.
        self._rows: list[tuple[float, float, int, int, QTextLayout]] = []
        #: Per row `(key, layout, wrapped rows, ascent)`, parallel to `_rows` -
        #: the prepared layout together with what shaped it. The table is the
        #: OWNER of the layouts: a pass reuses a row whose line did not change
        #: instead of re-shaping it (a capped dict used to be the only owner,
        #: and a pass above the cap re-shaped the whole log).
        self._row_entries: list[RowEntry] = []
        self._frag_tops: list[float] = []
        self._line_offsets: list[int] = []
        self._row_count = 0
        #: Rendered top of every visual row (a wrapped QTextLayout row has a
        #: height of its own, which can differ from QFontMetrics.lineSpacing:
        #: DejaVu Sans 10 pt lays rows at 16 px where lineSpacing reports 15).
        #: Row hit-testing and new-line placement read these, not a uniform
        #: `_row_height` grid, so they agree with what the engine paints.
        self._visual_tops: list[float] = []
        self._visual_sources: list[int] = []
        self._total_height = 0.0
        #: key -> (layout, wrapped rows, layout ascent); the rows/ascent are
        #: read on every layout pass, so they ride with the layout.
        self._row_cache: dict[RowKey, tuple[QTextLayout, int, float]] = {}
        #: per-character style runs are identical for every line of the same
        #: length/emphasis; a log has a few distinct lengths, not thousands.
        self._span_cache: dict[tuple[int, bool, bool], tuple[tuple, tuple]] = {}
        self._laid_out_signature: tuple | None = None
        self._appearance_pending = False
        self._appearance_busy = False

        self._readonly_requested = True
        self._v_scroll_policy = None
        self._h_scroll_policy = None
        # Follow-the-tail state: True while the view sits at the bottom, so new lines pin it there. Scrolling away turns
        # it off and coming back turns it on again - one rule, no separate "user scrolled" bookkeeping to get wrong.
        self._follow = True
        self._edge_fade = False
        self._edge_fade_colour: QColor | None = None
        self._sel_anchor: tuple[int, int] | None = None
        self._sel_cursor: tuple[int, int] | None = None
        self._dragging = False
        #: Granularity of the live drag, armed by the press chain: a plain
        #: press drags by character, a double-click by WORD, a triple-click by
        #: LINE. The move used to overwrite a word/line press with a bare
        #: character point, so a double-click drag left the word it started on
        #: ("beta ga" for a drag from `beta` onto `gamma`, measured 2026-12-08).
        self._drag_granularity = "char"
        #: The word/line range the press anchored - the origin a word- or
        #: line-wise drag grows from in both directions.
        self._drag_anchor_bounds: tuple[tuple[int, int], tuple[int, int]] | None = None
        #: The SHARED selection core: the multi-click chain (word/line), the platform drag threshold and the word
        #: bounds are the ones the document canvas uses, so one gesture means one thing on every text surface.
        #: Before this the console had no chain at all: a double-click reset the selection twice, a press was a drag
        #: from its first pixel, and a caret click painted a selection (measured 2026-12-08).
        self._selection = TextSelection()
        self.setMouseTracking(True)

        self._bg_color = QColor("#000000")
        self._border_color = QColor("#000000")
        self._text_color = QColor("#ffffff")

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setAutoFillBackground(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        # No widget-wide I-beam promise: the shape is set by the pointer's own
        # glyph hit-test (arrow in the padding, past line ends, and outside the
        # body) and refreshed during a drag as well as on hover.
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._vbar = MinimalistScrollBar(Qt.Orientation.Vertical, self)
        self._vbar.setVisible(False)
        self._vbar.valueChanged.connect(self._on_scroll_value_changed)
        # A wheel over the bar is still a wheel over the console: route it
        # through the same wheelEvent as the body (stock QScrollBar steps by
        # wheelScrollLines*singleStep, a different distance per notch).
        self._vbar.installEventFilter(self)

        self._refresh_theme()
        try:
            self.theme_manager.theme_changed.connect(self._on_theme_changed)
        except Exception:
            pass
        try:
            # Pads/scroll reserve are design px (``scaled_px``); the painted
            # font follows the appearance bus until a host takes it over via
            # ``set_font`` (``_font_external``) — the bus is the only way a
            # later face/scale change reaches this widget.
            connect_ui_metrics(
                self,
                self._on_metrics_changed,
                axes=frozenset({AXIS_FONT, AXIS_SCALE}),
            )
        except Exception:
            pass

    # -- model API ----------------------------------------------------------

    def append(
        self,
        text: str,
        *,
        color: QColor | None = None,
        bold: bool = False,
        italic: bool = False,
        markdown: bool = False,
    ) -> ConsoleLine:
        """Append a line, following the tail while the view is at the bottom."""
        following = self._should_follow()
        line = ConsoleLine(
            str(text),
            QColor(color) if color is not None else None,
            bool(bold),
            bool(italic),
            bool(markdown),
        )
        self._plain_text_cache = None
        self._lines.append(line)
        self._lines_changed()
        trimmed = self._trim()
        self._grow_layout(1, trimmed)
        if following:
            self.scroll_to_bottom()
        self.update()
        return line

    def append_lines(self, lines: Iterable[str], *, markdown: bool = False) -> int:
        """Append many lines with ONE layout invalidation - the path for a log that arrives in batches.

        `append` per line invalidates (and therefore lays the whole console out) once per line; a render log delivers
        several lines per tick, which is what turned the panel into a freeze.
        """
        texts = [str(line) for line in lines]
        if not texts:
            return 0
        following = self._should_follow()
        self._plain_text_cache = None
        for text in texts:
            self._lines.append(ConsoleLine(text, markdown=bool(markdown)))
        self._lines_changed()
        trimmed = self._trim()
        self._grow_layout(len(texts), trimmed)
        if following:
            self.scroll_to_bottom()
        return len(texts)

    def append_console_lines(self, lines: Iterable[ConsoleLine]) -> int:
        """Append already-classified lines in one batch (colour/bold per line, one layout invalidation).

        The host's log filter decides what a line is - an error, a warning, a phase marker - and this is how that
        decision reaches the paint: `append_lines` takes plain text and paints every row the same.
        """
        pending = list(lines)
        if not pending:
            return 0
        following = self._should_follow()
        self._plain_text_cache = None
        self._lines.extend(pending)
        self._lines_changed()
        trimmed = self._trim()
        self._grow_layout(len(pending), trimmed)
        if following:
            self.scroll_to_bottom()
        return len(pending)

    def set_lines(self, lines: Iterable[ConsoleLine]) -> None:
        """Replace the whole model (theme recolor / bulk rebuild).

        The scroll position is preserved unless the view was already at the
        bottom, in which case it stays pinned there.
        """
        following = self._should_follow()
        prev_value = self._vbar.value()
        self._plain_text_cache = None
        self._lines = list(lines)
        self._lines_changed()
        self._trim()
        self._clear_selection()
        self._mark_dirty()
        self._update_scroll_range()
        if following:
            self.scroll_to_bottom()
        else:
            self._vbar.setValue(min(prev_value, self._vbar.maximum()))
        self.update()

    def clear(self) -> None:
        self._plain_text_cache = None
        self._lines.clear()
        self._lines_changed()
        self._clear_selection()
        self._mark_dirty()
        self._update_scroll_range()
        self._vbar.setValue(0)
        self.update()

    def set_max_lines(self, max_lines: int | None) -> None:
        """Cap the retained lines, trimming oldest first (``None`` = unbounded)."""
        self._max_lines = None if max_lines is None else max(0, int(max_lines))
        if self._trim():
            self._lines_changed()
        self._mark_dirty()
        self._update_scroll_range()
        self.update()

    def set_font(self, font: QFont) -> None:
        """Host-owned face override (see ``_font_external``).

        The host's font is pinned (size asserted into the resolve mask) so
        the console does not pick the size up from its ancestor chain — the
        same trap ``apply_ui_font`` closes for the default path.
        """
        self._font = pin_font_size(QFont(font))
        self._font_external = True
        # The BASE class on purpose: `setFont` below routes through here, so calling the override would recurse.
        QWidget.setFont(self, font)
        self._apply_appearance()

    # PySide6-stubs widened QWidget.setFont's accepted argument types; the console's pinned face is a QFont.
    def setFont(self, font: QFont) -> None:  # type: ignore[override]  # noqa: N802 - Qt spelling
        """A host that sets the font the Qt way (`apply(widget, pt)`, `widget.setFont(...)`) gets the same pinned face.

        The console paints from its own `_font`, so a plain inherited setFont would change nothing visible - the trap
        the toolkit already paid for once with `QLabel`-shaped labels.

        The constructor's own font application arrives HERE before the fields exist (`apply_ui_font` calls `setFont`
        while `_pad` is still unset), so an early call goes to the base class: routing it into `set_font` marked the
        layout dirty and read `self._pad` - measured as the host crashing on boot, with every test still green.
        """
        if not hasattr(self, "_pad"):
            QWidget.setFont(self, font)
            return
        self.set_font(font)

    # -- QTextEdit-compatible surface (a host migrating a log keeps its calls) ---------------------------

    def setPlainText(self, text: str) -> None:  # noqa: N802 - QTextEdit spelling
        """Replace the whole content with `text` (one console line per source line).

        Re-setting the SAME text is a no-op: a host that refreshes its pane on a timer used to pay a full re-wrap of the
        whole log every tick.
        """
        body = str(text)
        if body == getattr(self, "_plain_text_cache", None):
            return
        self._plain_text_cache = body
        self.set_lines([ConsoleLine(line) for line in body.split("\n")])

    def setHtml(self, html: str) -> None:  # noqa: N802
        """Accept a QTextEdit `setHtml` call and show its PLAIN text.

        A painted console has no rich-text engine: a log pane's HTML is the Designer's empty paragraph, and a host that
        passed real markup would lose its formatting here rather than at paint time. Stated in the docstring, not
        silently truncated. The flattening runs on the stdlib HTML parser
        (``html_to_plain_text``) - no Qt text document for a string conversion.
        """
        from sli_ui_toolkit.ui.widgets.text.engine.html_blocks import html_to_plain_text

        self.setPlainText(html_to_plain_text(str(html)))

    def setReadOnly(self, read_only: bool) -> None:  # noqa: N802
        """No-op: a console is always read-only. Present so a migrated `QTextEdit` keeps its call."""
        self._readonly_requested = bool(read_only)

    def setVerticalScrollBarPolicy(self, policy) -> None:  # noqa: N802
        """No-op: the console owns its scrollbar (it appears only when the content overflows)."""
        self._v_scroll_policy = policy

    def setHorizontalScrollBarPolicy(self, policy) -> None:  # noqa: N802
        """No-op: the console wraps lines and never scrolls horizontally."""
        self._h_scroll_policy = policy

    def set_scrollbar_auto_hide(self, seconds: float | None) -> None:
        """Hide the bar after ``seconds`` without scroll activity (``None`` = always visible).

        The bar a console owns is a `MinimalistScrollBar`, and a log pane that is read rather than scrubbed does not need
        a permanent strip down its right edge; the facade `verticalScrollBar()` returns deliberately exposes only the
        value/maximum surface a host pins to the tail with, so the option is stated here (owner, 2026-12-09).
        """
        self._vbar.set_auto_hide(seconds)

    def verticalScrollBar(self) -> "_ConsoleScrollBar":  # noqa: N802
        """A `QScrollBar`-shaped facade over the console's own scroll.

        Hosts pin a log to the bottom with `verticalScrollBar().setValue(maximum())`; without this the call fails on a
        migrated pane. Only the surface a log host uses is provided - value, setValue, maximum, minimum.
        """
        return _ConsoleScrollBar(self)

    def lines(self) -> tuple[ConsoleLine, ...]:
        return tuple(self._lines)

    def text(self, *, separator: str = "\n") -> str:
        return separator.join(self._display_text(line) for line in self._lines)

    # -- scrolling ----------------------------------------------------------

    def scroll_to_bottom(self) -> None:
        self._vbar.setValue(self._vbar.maximum())
        self._follow = True

    def is_at_bottom(self) -> bool:
        return self._vbar.value() >= self._vbar.maximum() - _BOTTOM_TOLERANCE

    def scroll_value(self) -> int:
        return self._vbar.value()

    def set_scroll_value(self, value: int) -> None:
        self._vbar.setValue(int(value))

    def set_auto_follow(self, enabled: bool) -> None:
        """Pin new lines to the bottom (``True``) or leave the scroll where the user put it (``False``).

        This is the sticky-scroll contract the owner asked for (2026-11-22): while the view sits at the bottom it keeps
        itself there as the log grows; scrolling up detaches it, scrolling back to the bottom re-attaches it. The state is
        DERIVED from the scroll position (``_should_follow``), so no separate flag can drift out of sync with what the
        user sees.
        """
        self._follow = bool(enabled)
        if self._follow:
            self.scroll_to_bottom()

    def auto_follow(self) -> bool:
        return bool(self._follow)

    def _should_follow(self) -> bool:
        """Follow when the view is at the bottom AND has not been detached by a scroll away."""
        if not self._follow:
            return False
        if self._vbar.maximum() <= 0:
            return True
        return self.is_at_bottom()

    # -- clipped-edge fade --------------------------------------------------

    def set_edge_fade_enabled(self, enabled: bool) -> None:
        """Fade the content that continues past the top/bottom edge (``False`` by default).

        A painted gradient in the console's own surface colour, drawn over the rows - not a ``QGraphicsEffect``: an
        effect renders the whole widget into an offscreen pixmap on every paint, which a log pane cannot afford (it
        froze the GUI thread, see ``_EdgeFade`` in ``minimalist_scrollbar``). One ``fillRect`` per edge keeps it free.
        The ramp height is derived from the console's painted line height and scale, and its colour is derived from
        the console's own surface (shared helper in ``helpers.edge_fade``).
        """
        enabled = bool(enabled)
        if enabled == self._edge_fade:
            return
        self._edge_fade = enabled
        self.update()

    def edge_fade_enabled(self) -> bool:
        return bool(self._edge_fade)

    def set_edge_fade_colour(self, colour) -> None:
        """Override the ramp colour; ``None`` restores the console's own surface colour."""
        self._edge_fade_colour = QColor(colour) if colour is not None else None
        self.update()

    def painted_surface_colour(self) -> QColor:
        """The exact colour ``paintEvent`` fills the console plate with."""
        return QColor(self._bg_color)

    def edge_fade_colour(self) -> QColor:
        """The ramp colour: explicit override, else the console's own painted surface/token, else ancestors/palette."""
        return resolve_edge_fade_colour(self, override=self._edge_fade_colour)

    def edge_fade_ramp_height(self) -> int:
        """Dynamic ramp height (px) from the console font's line height and UI scale."""
        return edge_fade_ramp_height(edge_fade_line_height(self, None))

    def edge_fade_hidden_amounts(self) -> tuple[int, int]:
        """(top, bottom) - real pixels of log content hidden past each edge."""
        bar = self._vbar
        return (max(0, bar.value() - bar.minimum()),
                max(0, bar.maximum() - bar.value()))

    def edge_fade_ramp_heights(self) -> tuple[int, int]:
        """The (top, bottom) ramp heights actually painted (clamped to hidden overflow)."""
        if not self._edge_fade:
            return (0, 0)
        top, bottom = self.edge_fade_sides()
        ramp = min(self.edge_fade_ramp_height(), max(1, self.height() // 2))
        top_px, bottom_px = self.edge_fade_hidden_amounts()
        return (min(ramp, top_px) if top else 0,
                min(ramp, bottom_px) if bottom else 0)

    def edge_fade_sides(self) -> tuple[bool, bool]:
        """(top, bottom) - the edges where content continues past the viewport."""
        bar = self._vbar
        return (bar.value() > bar.minimum(), bar.value() < bar.maximum())

    # -- geometry / introspection (used by the widget and by tests) ---------

    def visual_lines(self) -> list[VisualLine]:
        """Wrapped visual rows, in paint order, each bound to its source line.

        Derived from the engine layouts (the console no longer keeps its own
        wrap table): every ``QTextLine`` is one painted row, and its character
        range is the slice of the source line it shows.
        """
        self._ensure_layout()
        rows: list[VisualLine] = []
        for source_index, row in enumerate(self._rows):
            layout = row[4]
            text = layout.text()
            for index in range(layout.lineCount()):
                line = layout.lineAt(index)
                start = max(0, int(line.textStart()))
                end = min(len(text), start + int(line.textLength()))
                rows.append(VisualLine(text[start:end], source_index, start, end))
        return rows

    def line_index_at(self, y: int) -> int:
        """Source line index whose row contains pixel ``y`` (-1 when none)."""
        self._ensure_layout()
        if not self._rows:
            return -1
        if y < self._pad:
            return -1
        return self._fragment_at_row(self._row_at(float(y)))

    # -- selection / clipboard ---------------------------------------------

    def select_all(self) -> None:
        if not self._lines:
            return
        last = len(self._lines) - 1
        self._sel_anchor = (0, 0)
        self._sel_cursor = (last, len(self._display_text(self._lines[last])))
        self._sync_selection_claim()
        self.update()

    def _sync_selection_claim(self) -> None:
        if self.has_selection():
            claim_selection(self)
        else:
            release_selection(self)

    def clear_selection(self) -> None:
        """Clear the console selection (public counterpart of ``_clear_selection``)."""
        self._clear_selection()
        self.update()

    def selected_text(self) -> str:
        """The selected plain text, joined across the lines the span covers.

        The two boundary lines are sliced and the middle ones are joined whole.
        The per-line clamp loop this replaced (a `max`/`min` pair and a slice for
        every selected row) cost 0.21 ms per 1 000 rows - 10.5 ms over 50 000 -
        and it is the only work in the console that grows with the selection's
        SPAN rather than with the visible band (measured 2026-12-08: the drag
        handler stays at 0.05 ms and a paint pass at 1.5 ms from a 1-row to a
        50 000-row selection). This form returns the same text 4.5x cheaper.
        """
        bounds = self._selection_bounds()
        if bounds is None:
            return ""
        (start_line, start_char), (end_line, end_char) = bounds
        lines = self._lines
        end_line = min(end_line, len(lines) - 1)
        if start_line > end_line or start_line >= len(lines):
            return ""
        first = self._display_text(lines[start_line])
        start_char = max(0, min(len(first), start_char))
        if start_line == end_line:
            return first[start_char:max(start_char, min(len(first), end_char))]
        last = self._display_text(lines[end_line])
        end_char = max(0, min(len(last), end_char))
        middle = lines[start_line + 1 : end_line]
        return "\n".join(
            [first[start_char:], *(self._display_text(line) for line in middle), last[:end_char]]
        )

    def has_selection(self) -> bool:
        """Whether the selection would copy anything - O(1), no text built.

        Same answer as ``bool(self.selected_text())``, which is what the
        right-click menu asked before: a span across two lines always carries
        its separator, and a span inside one line is non-empty exactly when it
        starts before that line's end. The join it used to run cost 10.5 ms over
        a 50 000-row selection on every right-click (measured 2026-12-08).
        """
        bounds = self._selection_bounds()
        if bounds is None:
            return False
        (start_line, start_char), (end_line, end_char) = bounds
        if start_line != end_line:
            return True
        line = self._line_text(start_line)
        return start_char < len(line) and end_char > start_char

    def copy(self) -> bool:
        """Copy the selection to the clipboard and end the selection gesture.

        Same rule as ``Text.copy_selection``: the copy action drops the wash,
        so a console does not keep a stale selection painted after the menu (or
        Ctrl+C) has done its job. Returns ``False`` when nothing is selected -
        no clipboard write happens in that case.
        """
        selected = self.selected_text()
        if not selected:
            return False
        QGuiApplication.clipboard().setText(selected)
        self._clear_selection()
        self.update()
        return True

    def selected(self, *, as_source: bool = False) -> str:
        """Selected visible plain text (the shared surface read).

        ``as_source`` is part of the one selection protocol every text surface
        exposes; a console log has no source form (its lines ARE plain text), so
        both spellings return the same visible selection.
        """
        return self.selected_text()

    # -- event overrides ----------------------------------------------------

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        was_bottom = self.is_at_bottom()
        pad = scaled_px(_PADDING)
        reserve = scaled_px(MINIMAL_SCROLLBAR_WIDTH)
        if pad != self._pad or reserve != self._scroll_reserve:
            # Row tops are placed from `_pad`: a pad/scale change invalidates
            # the table even when the content width happens to stay the same.
            self._rows_version = None
        self._pad = pad
        self._scroll_reserve = reserve
        self._mark_dirty()
        self._update_scroll_range()
        if was_bottom:
            self.scroll_to_bottom()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        """Re-validate the layout and the scroll range whenever the console becomes visible.

        A pane that lived on a hidden page laid itself out against the width it had while hidden, and a bar shown while
        the ancestor chain is unmapped is never positioned (``_position_scrollbar`` skips it) — the reported first show
        of the Logs tab: a range for a viewport that was gone, the bar at its default rect over the first rows, all of
        it cured only by the next appended line. Qt usually hands a hidden widget its resize event at show time, but not
        every path into a shown page does, so the show itself is the guard.
        """
        super().showEvent(event)
        self._flush_pending_appearance()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.ShowToParent and self._appearance_pending:
            self._flush_pending_appearance()

    def _flush_pending_appearance(self) -> None:
        self._appearance_pending = False
        self._mark_dirty()
        self._update_scroll_range()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt API
        if watched is self._vbar and event.type() == QEvent.Type.Wheel:
            self.wheelEvent(event)
            return bool(event.isAccepted())
        return super().eventFilter(watched, event)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        bar = self._vbar
        if bar.minimum() == bar.maximum():
            event.ignore()
            return
        if not event.pixelDelta().isNull():
            delta = event.pixelDelta().y()
        else:
            delta = event.angleDelta().y() // 2
        if delta:
            bar.setValue(bar.value() - delta)
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self._press_at(
            event.position(),
            extend=bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier),
        )
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        """A double-click is the SAME press path: the chain counts it to a word."""
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseDoubleClickEvent(event)
            return
        self._press_at(
            event.position(),
            extend=bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier),
        )
        event.accept()

    def _press_at(self, position, *, extend: bool = False) -> None:
        """Anchor the gesture: caret, word (2nd click) or whole line (3rd), from the shared chain."""
        point = self._point_at(position.x(), position.y())
        self._selection.press_point = position
        self._selection.dragged = False
        self._dragging = point is not None
        self._drag_anchor_bounds = None
        self._drag_granularity = "char"
        if extend:
            if point is None:
                self._selection.break_chain()
                self._clear_selection()
                self.update()
                return
            anchor = self._sel_anchor
            if anchor is None:
                anchor = self._sel_cursor if self._sel_cursor is not None else (0, 0)
            self._selection.anchor = anchor
            self._selection.extend_click(point, caret=anchor)
            self._sel_anchor = self._selection.anchor
            self._sel_cursor = self._selection.focus
            self._sync_selection_claim()
            self.update()
            return
        count = self._selection.press_chain(position)
        if point is None:
            self._clear_selection()
            self.update()
            return
        line = self._line_text(point[0])
        if count >= 3 and line:
            lo, hi = TextSelection.line_range(point, line)
            self._drag_granularity = "line"
        elif count == 2 and line:
            lo, hi = TextSelection.word_range(point, line)
            self._drag_granularity = "word"
        else:
            lo = hi = point
        self._drag_anchor_bounds = (lo, hi)
        self._selection.anchor, self._selection.focus = lo, hi
        self._sel_anchor, self._sel_cursor = lo, hi
        self._sync_selection_claim()
        self.update()

    def _extend_drag(self, point: tuple[int, int]) -> None:
        """Extend the live drag by the granularity its press armed.

        A double-click anchored a WORD and a triple-click a LINE; the move used
        to replace that extent with a bare character point, so a word drag left
        its word on the first move (`beta ga` for a drag from `beta` onto
        `gamma`, measured 2026-12-08). The document surface keeps this rule in
        `DocumentSelection._mode`; a console selects in (line, char)
        coordinates, so it lives here.
        """
        if self._drag_granularity == "char" or self._drag_anchor_bounds is None:
            self._selection.focus = point
            self._sel_cursor = point
            return
        origin = self._drag_anchor_bounds
        if self._drag_granularity == "word":
            target = TextSelection.word_range(point, self._line_text(point[0]))
        else:
            target = TextSelection.line_range(point, self._line_text(point[0]))
        # Both ranges are ordered, so their union is the min of the starts and
        # the max of the ends - whichever side of the anchor the drag is on.
        lo = min(origin[0], target[0])
        hi = max(origin[1], target[1])
        self._selection.anchor, self._selection.focus = lo, hi
        self._sel_anchor, self._sel_cursor = lo, hi
        self._sync_selection_claim()

    def _line_text(self, index: int) -> str:
        if 0 <= index < len(self._lines):
            return self._display_text(self._lines[index])
        return ""

    @staticmethod
    def _display_text(line: ConsoleLine) -> str:
        """The line's rendered plain text: span text for markdown, source otherwise."""
        if not line.markdown:
            return line.text
        return "".join(span.text for span in parse_inline(line.text))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        position = event.position()
        # The beam follows the real glyph hit-test on every move, including a
        # selection drag: it must not freeze at the press's shape or promise
        # text across the full body width.
        self._update_hover_cursor(position)
        if self._selection.press_point is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            if not self._selection.dragged:
                # The browser rule: inside the platform drag distance this is still a click, so no selection yet.
                if not self._selection.should_drag(position):
                    super().mouseMoveEvent(event)
                    return
                self._selection.dragged = True
            point = self._point_at(position.x(), position.y())
            if point is not None:
                self._extend_drag(point)
                self._sync_selection_claim()
                self.update()
            super().mouseMoveEvent(event)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._selection.end_gesture()
        self._dragging = False
        self._update_hover_cursor(event.position())
        super().mouseReleaseEvent(event)

    def _update_hover_cursor(self, position) -> None:
        """An I-beam only over painted glyphs, the arrow everywhere else."""
        x = float(position.x()) if hasattr(position, "x") else float(position)
        y = float(position.y()) if hasattr(position, "y") else float(position)
        shape = (Qt.CursorShape.IBeamCursor
                 if self._strict_offset_at(x, y) is not None
                 else Qt.CursorShape.ArrowCursor)
        if self.cursor().shape() != shape:
            self.setCursor(shape)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._update_hover_cursor(self.mapFromGlobal(self.cursor().pos()))
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.unsetCursor()
        super().leaveEvent(event)

    def build_context_menu(
        self,
    ) -> tuple[tuple[ContextMenuEntry, ...], TriggeredCallback]:
        """Right-click menu: Copy (with a selection) / Select all / Clear.

        The console had no menu at all (owner report 2026-11-28); it is the
        first consumer of the shared :class:`ContextMenuMixin`, so a second
        toolkit widget only has to return its entries instead of re-copying
        the popup plumbing ``Text`` already had.
        """
        return _build_console_menu(self)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.matches(QKeySequence.StandardKey.Copy) or (
            event.key() == Qt.Key.Key_Insert
            and bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        ):
            self.copy()
            event.accept()
            return
        if event.matches(QKeySequence.StandardKey.SelectAll):
            self.select_all()
            event.accept()
            return
        super().keyPressEvent(event)

    # -- painting -----------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        if not painter.isActive():
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect()
        radius = scaled_px(self._surface_radius if self._surface_radius is not None else _RADIUS)
        rounded = crisp_stroke_rect(QRectF(rect), 1.0)
        painter.setBrush(self._bg_color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(rounded, radius, radius)

        self._ensure_layout()
        # The BODY is clipped to the plate's rounded path, not to the square rect: a row that reaches the corner
        # painted over the rounded plate and past it into the page (measured 2026-12-09 on the Logs tab: the plate's
        # corner read the row's background where the page colour belongs). The border is painted after this block,
        # on the path itself, so it is not cut.
        plate = rounded_rect_path(rounded, (radius, radius, radius, radius))
        painter.save()
        set_rounded_clip(painter, plate)
        offset = self._vbar.value()
        start, end = self._selection_globals()
        if self._rows:
            # The painter is moved to content coordinates: the engine paints a
            # laid-out body at its own positions, and the console owns only
            # which slice of it is on screen.
            painter.save()
            painter.translate(0.0, float(-offset))
            paint_layout(
                painter,
                self._visible_body(offset, self.height()),
                selection_start=start,
                selection_end=end,
                theme=self.theme_manager,
                selection_color=self._selection_wash(),
            )
            painter.restore()

        # The ramp is clipped to the plate's shape built on the FULL rect, not on the 0.5-inset stroke path: the inset
        # left the outermost pixel row half covered, so the row cut by the edge showed at half strength while the ramp
        # below it was solid - the fade read as if it started a pixel below the boundary it is there to soften
        # (measured 2026-12-10 on the Logs tab: the clipped line's own top row painted its ink through).
        outer = rounded_rect_path(QRectF(rect), (radius, radius, radius, radius))
        self._paint_edge_fade(painter, outer)
        painter.restore()

        if not self._surface_border:
            return
        pen = QPen(QColor(self._border_color))
        pen.setWidthF(0.66)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rounded, radius, radius)
        painter.end()

    def _paint_edge_fade(self, painter: QPainter, clip: QPainterPath) -> None:
        """Ramp the surface over the edge that continues (see ``set_edge_fade_enabled``).

        `clip` is the console's own shape on its FULL rect: a ramp clipped to the inset stroke path leaves the
        outermost pixel row of the edge uncovered, and the row the edge cuts then shows its ink at half strength - the
        exact "the fade starts a little below the boundary" the ramp exists to prevent (measured 2026-12-10).
        """
        if not self._edge_fade:
            return
        top, bottom = self.edge_fade_sides()
        if not (top or bottom):
            return
        colour = self.edge_fade_colour()
        if not colour.isValid():
            return
        top_height, bottom_height = self.edge_fade_ramp_heights()
        if top_height <= 0 and bottom_height <= 0:
            return
        painter.save()
        set_rounded_clip(painter, clip)
        paint_edge_fade_ramps(
            painter,
            width=float(self.width()),
            height=float(self.height()),
            colour=colour,
            top_height=top_height,
            bottom_height=bottom_height,
        )
        painter.restore()

    def _selection_wash(self) -> QColor:
        """The console's own selection wash (accent at its own alpha)."""
        accent = QColor(resolve_token(self, "accent"))
        accent.setAlpha(_SELECTION_ALPHA)
        return accent

    def _selection_globals(self) -> tuple[int | None, int | None]:
        """Selection in the engine's body-offset coordinates (None when empty)."""
        bounds = self._selection_bounds()
        if bounds is None or not self._line_offsets:
            return None, None
        (start_line, start_char), (end_line, end_char) = bounds
        if start_line >= len(self._line_offsets) or end_line >= len(self._line_offsets):
            return None, None
        return (
            self._line_offsets[start_line] + start_char,
            self._line_offsets[end_line] + end_char,
        )

    def _row_fragment(self, index: int) -> TextFragment:
        """The engine fragment for one laid-out source line (built on demand)."""
        top, height, start, end, layout = self._rows[index]
        return TextFragment(
            rect=QRectF(float(self._pad), top, float(self._wrap_width or 1), height),
            global_start=start,
            global_end=end,
            layout=layout,
            links=(),
        )

    def _visible_body(self, offset: int, height: int) -> LayoutResult:
        """The slice of the laid-out body the viewport shows.

        The engine paints what it is given; a console keeps a log far larger
        than its viewport, so the slice is cut here rather than by handing the
        painter a clip and walking thousands of fragments per frame. Fragments
        are materialised for the slice only - the row table itself is plain
        numbers, so a layout pass allocates nothing per line.
        """
        if not self._rows:
            return LayoutResult(
                width=float(self._wrap_width or 1),
                height=float(self._content_height()),
                text_fragments=(),
                pixmaps=(),
                anchors={},
            )
        # The painter is translated by -offset, so widget y=0 is content y=offset.
        top = float(offset)
        bottom = top + float(height)
        first = bisect.bisect_right(self._frag_tops, top) - 1
        first = max(0, min(first, len(self._frag_tops) - 1))
        last = bisect.bisect_left(self._frag_tops, bottom)
        last = max(first + 1, min(last, len(self._rows)))
        return LayoutResult(
            width=float(self._wrap_width or 1),
            height=float(self._content_height()),
            text_fragments=tuple(
                self._row_fragment(index) for index in range(first, last)
            ),
            pixmaps=(),
            anchors={},
        )

    # -- layout -------------------------------------------------------------

    def _mark_dirty(self) -> None:
        """Mark the layout stale - NEVER lay out here.

        `_ensure_layout` rebuilds every line's engine layout, so calling it from every append/set turned a log that
        grows during a render into O(n^2): 10 ticks a second over a growing log froze the GUI thread (py-spy:
        setPlainText -> set_lines -> the wrap pass). The layout is rebuilt where it is actually needed (paint, scroll
        range, hit-testing).
        """
        self._layout_dirty = True
        self.update()

    @staticmethod
    def _layout_line_boxes(layout: QTextLayout) -> list[tuple[float, float]]:
        """Per-visual-row ``(y, height)`` inside one source line's layout."""
        boxes: list[tuple[float, float]] = []
        for index in range(layout.lineCount()):
            line = layout.lineAt(index)
            if line.isValid():
                boxes.append((float(line.y()), float(line.height())))
        return boxes

    def _base_line_height(self) -> float:
        """The height Qt gives one line of the console's base font.

        ``QFontMetrics.lineSpacing()`` is smaller on common fonts (DejaVu Sans
        10 pt: 15 vs 16 px), so row accounting that used it silently placed
        wrapped lines and every following source line too high.
        """
        return float(max(1, math.ceil(QFontMetricsF(self._font).height())))

    def _ensure_layout(self) -> None:
        # A width that moved without an event reaching us is dirty too. A pane laid out while hidden (at a construction
        # width or a page width it no longer has) otherwise keeps that wrap until something else marks the layout
        # stale, which is what made a first show carry a range for a viewport that was gone and a tiny thumb — the
        # appended line that finally marked it dirty "fixed everything at once" (reported 2026-11-28).
        width = self._content_width()
        if not self._layout_dirty and width == self._wrap_width:
            return
        if width == self._wrap_width and self._rows_version == self._model_version:
            # Nothing the table depends on moved since it was built (same
            # lines, same width, no cache reset): a "dirty" poke that changed
            # nothing - a show, a same-size resize, a repaint request - must
            # not rebuild a 50 000-row table.
            self._layout_dirty = False
            return
        fm = QFontMetrics(self._font)
        base_line_height = self._base_line_height()
        self._row_height = max(1, int(round(base_line_height)))
        # A line's layout depends on (text, ink, emphasis, width): a log that grows by a few lines per tick then lays out
        # only those lines, and a stale width drops everything.
        if self._wrap_width != width:
            self._row_cache = {}
            self._span_cache = {}
            self._row_entries = []
            self._rows_version = None
            self._wrap_width = width
        rows: list[tuple[float, float, int, int, QTextLayout]] = []
        entries: list[RowEntry] = []
        tops: list[float] = []
        offsets: list[int] = []
        visual_tops: list[float] = []
        visual_sources: list[int] = []
        baseline = float(fm.ascent())
        offset = 0
        rows_total = 0
        total_height = 0.0
        render_y = float(self._pad)
        first_line = True
        # The row table already owns one prepared layout per source line, so a pass compares it against the lines and
        # re-shapes only what changed. An append adds a suffix to the lines and a trim keeps one, so the old table is
        # aligned from its END; but a key carries the line's text, so a misaligned row can only cost a re-shape - it can
        # never hand back a layout for other text. This is what removes the cliff: the dict alone was the owner, its
        # 4096 cap was cleared whole, and every pass above it re-shaped the entire log (3.2 ms at 4096 rows, 277 ms at
        # 4097, 3.4 s at 50 000 - measured 2026-12-08).
        old_rows = self._rows
        old_entries = self._row_entries
        aligned = len(old_entries) == len(old_rows)
        start = max(0, len(old_entries) - len(self._lines))
        default_ink = self._text_ink
        for index, line in enumerate(self._lines):
            colour = line.color
            if colour is not None and colour.isValid():
                ink = colour.rgba()
            else:
                ink = default_ink
            entry: RowEntry | None = None
            if aligned:
                source = start + index
                if source < len(old_entries):
                    candidate = old_entries[source]
                    key = candidate[0]
                    # Compare the fields, do not build a key tuple: a warm
                    # pass touches every row, so one allocation per row is
                    # the difference between 20 ms and 60 ms at 50 000.
                    if (
                        key[0] == line.text
                        and key[1] == ink
                        and key[2] == line.bold
                        and key[3] == line.italic
                        and key[4] == line.markdown
                    ):
                        entry = candidate
            if entry is None:
                layout, line_rows, ascent = self._line_layout(line, width)
                entry = (
                    (line.text, ink, line.bold, line.italic, line.markdown),
                    layout,
                    line_rows,
                    ascent,
                    len(layout.text()),
                )
            else:
                layout, line_rows, ascent = entry[1], entry[2], entry[3]
            text_len = entry[4]
            entries.append(entry)
            boxes = self._layout_line_boxes(layout)
            if not boxes:
                boxes = [(0.0, base_line_height)]
            height = boxes[-1][0] + boxes[-1][1]
            if first_line:
                # The engine draws a layout from its top-left, so the layout's
                # own (fractional) ascent decides where the baseline lands.
                # Shift the first fragment by the difference to the integer
                # ascent the console has always painted at - without it a row
                # sits half a device pixel higher at DPR 2, which changes the
                # antialiasing. Subsequent lines advance by their own laid-out
                # height so every rendered row stays contiguous.
                render_y = float(self._pad) + baseline - ascent
                first_line = False
            rows.append((render_y, height, offset, offset + text_len, layout))
            tops.append(render_y)
            offsets.append(offset)
            for line_y, _line_h in boxes:
                visual_tops.append(render_y + line_y)
                visual_sources.append(index)
            render_y += height
            offset += text_len + 1
            rows_total += len(boxes)
            total_height += height
        self._rows = rows
        self._row_entries = entries
        self._frag_tops = tops
        self._line_offsets = offsets
        self._visual_tops = visual_tops
        self._visual_sources = visual_sources
        self._row_count = rows_total
        self._total_height = total_height
        self._layout_dirty = False
        self._rows_version = self._model_version
        self._laid_out_signature = self._appearance_signature()
        self._update_scroll_range()

    def _grow_layout(self, added: int, trimmed: int) -> None:
        """Keep the row table in step with an append: extend its tail, or take a pass.

        An append used to run the whole-log pass through `_update_scroll_range`
        (0.65 s per line at 10k rows, 3.3 s at 50k), so a drag that met one
        appended line per move paid it per move - the "selection is barely
        alive" report (measured 2026-12-08). Only a trim forces the pass here;
        it re-shapes nothing on its own (see `_ensure_layout`).
        """
        if trimmed or not self._extend_layout(added):
            self._mark_dirty()
        self._update_scroll_range()

    def _extend_layout(self, added: int) -> bool:
        """Lay out only the appended tail, in place; ``False`` means "take a pass".

        The table must be valid for exactly the lines that were already there -
        no pending invalidation, no width the log was not wrapped at, no trim -
        and then each new line costs one row, not one pass.
        """
        if added <= 0 or self._layout_dirty:
            return False
        if self._rows_version is None or self._rows_version != self._model_version - 1:
            return False
        if not self._rows or self._wrap_width != self._content_width():
            return False
        if len(self._rows) != len(self._lines) - added:
            return False
        if len(self._row_entries) != len(self._rows):
            return False
        rows = self._rows
        entries = self._row_entries
        last_top, last_height, _start, end, _layout = rows[-1]
        render_y = last_top + last_height
        offset = end + 1
        base_line_height = self._base_line_height()
        width = int(self._wrap_width)
        rows_total = self._row_count
        total_height = self._total_height
        first_new = len(self._lines) - added
        for source_index in range(first_new, len(self._lines)):
            line = self._lines[source_index]
            layout, line_rows, ascent = self._line_layout(line, width)
            boxes = self._layout_line_boxes(layout)
            if not boxes:
                boxes = [(0.0, base_line_height)]
            line_height = boxes[-1][0] + boxes[-1][1]
            text_len = len(layout.text())
            rows.append(
                (render_y, line_height, offset, offset + text_len, layout)
            )
            entries.append((self._line_key(line), layout, line_rows, ascent, text_len))
            self._frag_tops.append(render_y)
            self._line_offsets.append(offset)
            for line_y, _line_h in boxes:
                self._visual_tops.append(render_y + line_y)
                self._visual_sources.append(source_index)
            render_y += line_height
            offset += text_len + 1
            rows_total += len(boxes)
            total_height += line_height
        self._row_count = rows_total
        self._total_height = total_height
        self._rows_version = self._model_version
        return True

    def _line_key(self, line: ConsoleLine) -> RowKey:
        """The shaping key of one source line: raw text, resolved ink, emphasis, markdown."""
        ink = (
            line.color.rgba()
            if line.color is not None and line.color.isValid()
            else self._text_ink
        )
        return (line.text, ink, line.bold, line.italic, line.markdown)

    def _line_layout(
        self, line: ConsoleLine, width: int
    ) -> tuple[QTextLayout, int, float]:
        """The engine layout for one source line, wrapped at *width*.

        Returns ``(layout, wrapped rows, first-line ascent)`` - the two scalars
        are read on every layout pass and cost more than the lookup.
        """
        key = self._line_key(line)
        cached = self._row_cache.get(key)
        if cached is not None:
            return cached
        entry = self._shape_line(line, width)
        # A trimmed log keeps the cache keys of lines it no longer holds; drop
        # the whole thing at the cap rather than evicting per entry.
        if len(self._row_cache) >= _ROW_CACHE_LIMIT:
            self._row_cache.clear()
        self._row_cache[key] = entry
        return entry

    def _shape_line(
        self, line: ConsoleLine, width: int
    ) -> tuple[QTextLayout, int, float]:
        """Shape one source line through the engine (no cache)."""
        ink = line.color if line.color is not None and line.color.isValid() else self._text_color
        if line.markdown:
            text, styles, roles = self._markdown_styles(line)
        else:
            text = line.text
            styles, roles = self._span_styles(len(text), line.bold, line.italic)
        layout, _links = build_text_layout(
            text,
            styles,
            roles,
            base_font=self._font,
            theme=self.theme_manager,
            width=float(width),
            color=ink,
            # A console must never clip: `WordWrap` keeps an unbreakable token (a hash, a base64 blob, a long engine
            # name) whole and lets it overflow the row, which the old painter never did - it hard-cut at the width.
            # `WrapAtWordBoundaryOrAnywhere` keeps the natural breaks where they exist (space, `-`, `/`, `.`) and only
            # cuts inside the token when there is no boundary at all.
            wrap_mode=QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere,
        )
        rows = max(1, layout.lineCount())
        ascent = 0.0
        first = layout.lineAt(0) if rows else None
        if first is not None and first.isValid():
            ascent = float(first.ascent())
        return (layout, rows, ascent)

    def _markdown_styles(self, line: ConsoleLine) -> tuple[str, tuple, tuple]:
        """Rendered plain text and per-character style/role runs for one markdown line.

        Inline-only (`parse_inline`): delimiters drop out of the displayed text,
        and the line's own bold/italic flags layer over every span's style.
        """
        spans = parse_inline(line.text)
        text = "".join(span.text for span in spans)
        styles, roles = styles_from_spans(spans)
        if line.bold or line.italic:
            styles = tuple(
                replace(
                    style,
                    bold=style.bold or line.bold,
                    italic=style.italic or line.italic,
                )
                for style in styles
            )
        return text, styles, roles

    def _span_styles(self, length: int, bold: bool, italic: bool) -> tuple[tuple, tuple]:
        """Per-character style runs for a uniformly styled line (cached by shape)."""
        key = (length, bold, italic)
        entry = self._span_cache.get(key)
        if entry is None:
            kind = InlineKind.ITALIC if italic else (InlineKind.BOLD if bold else InlineKind.TEXT)
            entry = (
                tuple(CharStyle(kind, None, bold) for _ in range(length)),
                tuple(TextRole(TextRoleKind.BODY) for _ in range(length)),
            )
            self._span_cache[key] = entry
        return entry

    def _content_width(self) -> int:
        return max(1, self.width() - 2 * self._pad - self._scroll_reserve)

    def _content_height(self) -> int:
        """Painted content height in px - one owner for the scroll range and the scrollbar facade."""
        return int(math.ceil(2 * self._pad + self._total_height))

    def _update_scroll_range(self) -> None:
        self._ensure_layout()
        content_height = self._content_height()
        maximum = max(0, content_height - self.height())
        bar = self._vbar
        bar.blockSignals(True)
        bar.setRange(0, maximum)
        bar.setPageStep(max(1, self.height()))
        bar.setSingleStep(self._row_height)
        bar.blockSignals(False)
        if bar.value() > maximum:
            bar.setValue(maximum)
        bar.setVisible(maximum > 0)
        self._position_scrollbar()

    def _position_scrollbar(self) -> None:
        # `isHidden`, not `isVisible`: a page that is BEING shown (the tab switch, the first show of a hidden pane) has
        # already asked for the bar while the ancestor chain is still unmapped, and `isVisible` then skipped the geometry
        # and never retried - the bar was drawn at its default rect over the first rows until the next append.
        if self._vbar.isHidden():
            return
        self._vbar.setGeometry(
            self.width() - self._scroll_reserve,
            self._pad,
            self._scroll_reserve,
            max(1, self.height() - 2 * self._pad),
        )

    # -- point <-> model ----------------------------------------------------

    def _row_at(self, y: float) -> int:
        """Visual row under *y* (clamped to the body - a drag past the edge still selects)."""
        self._ensure_layout()
        rows = self._row_count
        if rows <= 0 or not self._visual_tops:
            return 0
        content_y = y + self._vbar.value()
        row = bisect.bisect_right(self._visual_tops, content_y) - 1
        return max(0, min(row, rows - 1))

    def _fragment_at_row(self, row: int) -> int:
        """Index of the source line that owns visual *row*."""
        if not self._visual_sources:
            return 0
        row = max(0, min(int(row), len(self._visual_sources) - 1))
        return self._visual_sources[row]

    def _strict_offset_at(self, x: float, y: float) -> int | None:
        """Painted-text offset under the pointer, or None on empty space.

        Strict glyph hit-test on the visual row under *y*: the cursor beam
        promises characters, not the full row width / padding / area below.
        """
        self._ensure_layout()
        if not self._rows or not self._visual_tops:
            return None
        content_y = y + self._vbar.value()
        row = bisect.bisect_right(self._visual_tops, content_y) - 1
        if row < 0 or row >= self._row_count:
            return None
        index = self._fragment_at_row(row)
        fragment = self._row_fragment(index)
        return hit_test_text_offset(
            LayoutResult(
                width=fragment.rect.width(),
                height=fragment.rect.height(),
                text_fragments=(fragment,),
                pixmaps=(),
                anchors={},
            ),
            QPointF(float(x), float(content_y)),
        )

    def _point_at(self, x: float, y: float) -> tuple[int, int] | None:
        """(source line, char) under a widget point, through the layout's own mapping."""
        self._ensure_layout()
        if not self._rows:
            return None
        # Fragment rects are content coordinates (the body starts at `_pad`),
        # so a widget point maps into the body by adding the scroll offset - not
        # by subtracting the pad (the paint path translates by -offset only).
        content_y = y + self._vbar.value()
        row = self._row_at(y)
        index = self._fragment_at_row(row)
        fragment = self._row_fragment(index)
        offset = self._strict_offset_at(x, y)
        if offset is None:
            # Empty space (past the last glyph, below the body): land on the
            # nearest row's cursor instead of dropping the gesture.
            frag_index = index
            frag = fragment
            local_x = min(max(x, frag.rect.left()), frag.rect.right())
            local_y = min(max(content_y, frag.rect.top()), frag.rect.bottom() - 0.5)
            line = line_for_y(frag.layout, local_y - frag.rect.top())
            if line is None or not line.isValid():
                return (frag_index, 0)
            cursor = line.xToCursor(local_x - frag.rect.left())
            if isinstance(cursor, tuple):
                cursor = cursor[1]
            local = fragment_layout_to_index(frag, int(cursor))
            return self._offset_to_point(local)
        return self._offset_to_point(offset)

    def _offset_to_point(self, offset: int) -> tuple[int, int]:
        """Body-offset -> (source line, char)."""
        if not self._line_offsets:
            return (0, 0)
        index = bisect.bisect_right(self._line_offsets, offset) - 1
        index = max(0, min(index, len(self._line_offsets) - 1))
        return (index, max(0, offset - self._line_offsets[index]))

    def _selection_bounds(self) -> tuple[tuple[int, int], tuple[int, int]] | None:
        if self._sel_anchor is None or self._sel_cursor is None:
            return None
        if self._sel_anchor == self._sel_cursor:
            return None
        if self._sel_anchor <= self._sel_cursor:
            return (self._sel_anchor, self._sel_cursor)
        return (self._sel_cursor, self._sel_anchor)

    def _clear_selection(self) -> None:
        self._sel_anchor = None
        self._sel_cursor = None
        release_selection(self)

    # -- helpers ------------------------------------------------------------

    def _lines_changed(self) -> None:
        """The line model changed: the row table no longer describes `_lines`."""
        self._model_version += 1

    def _trim(self) -> int:
        """Drop the oldest lines past ``max_lines``; returns how many were dropped.

        The row table is NOT touched here: a dropped line shifts every
        following row's offset, so the mutation paths that can trim fall back
        to a layout pass, which reuses every unchanged row's layout (see
        `_grow_layout`).
        """
        if self._max_lines is None:
            return 0
        excess = len(self._lines) - self._max_lines
        if excess <= 0:
            return 0
        self._lines = self._lines[excess:] if self._max_lines > 0 else []
        self._clear_selection()
        return excess

    def _reset_layout_cache(self) -> None:
        """Drop the engine layouts - their face, ink or width is about to change."""
        self._row_cache = {}
        self._span_cache = {}
        # The row table owns prepared layouts too: a face/ink change must drop
        # them as well, or the next pass would reuse a layout from the old one.
        self._row_entries = []
        self._rows_version = None
        self._mark_dirty()

    def _refresh_theme(self) -> None:
        try:
            self._bg_color = QColor(resolve_token(self, self._surface_token or "surface.background"))
            self._border_color = QColor(resolve_token(self, "input.border.thin"))
            self._text_color = QColor(resolve_token(self, "dialog.text"))
        except Exception:
            self._bg_color = QColor(self.palette().base().color())
            self._border_color = QColor(self.palette().mid().color())
            self._text_color = QColor(self.palette().text().color())
        # The default ink as an int: a layout pass resolves it once per row and
        # `QColor.rgba()` is a bound-method call into C++.
        self._text_ink = self._text_color.rgba()

    def _appearance_signature(self) -> tuple:
        return (
            self._font,
            self._pad,
            self._scroll_reserve,
            self._text_ink,
        )

    def _apply_appearance(self, *, font_change: bool = False, theme_change: bool = False) -> None:
        """Re-derive appearance inputs and coalesce the relayout into at most one pass.

        A hidden console records the pending work instead of shaping any line;
        the first show settles it once (measured 2026-12-27 on 120 lines:
        scale 1.0<->1.25 plus theme dark/light: 720 -> 120 build_text_layout
        calls; 57.1 ms -> 0.6 ms CPU while hidden).
        """
        if self._appearance_busy:
            return
        self._appearance_busy = True
        try:
            if theme_change:
                self._refresh_theme()
            self._pad = scaled_px(_PADDING)
            self._scroll_reserve = scaled_px(MINIMAL_SCROLLBAR_WIDTH)
            if font_change and not self._font_external:
                self._font = apply_ui_font(self)
            signature = self._appearance_signature()
            if (
                signature == self._laid_out_signature
                and not self._layout_dirty
                and self._rows_version == self._model_version
            ):
                self.update()
                return
            self._reset_layout_cache()
            self._mark_dirty()
            if not self.isVisible():
                self._appearance_pending = True
                return
            self._appearance_pending = False
            was_bottom = self.is_at_bottom()
            self._update_scroll_range()
            if was_bottom:
                self.scroll_to_bottom()
            self.update()
        finally:
            self._appearance_busy = False

    def _on_token_overrides_changed(self) -> None:
        self._apply_appearance(theme_change=True)

    def _on_theme_changed(self, *_args) -> None:
        # Every line's ink is a QTextCharFormat inside its engine layout: a new
        # theme means new formats, not just a repaint.
        self._apply_appearance(theme_change=True)

    def _on_metrics_changed(self, *_args) -> None:
        """Face (``AXIS_FONT``) and scale (``AXIS_SCALE``) re-derivation.

        The painted font is cached; re-derive it from the resolver on a face
        change (a host that has NOT taken the font over via ``set_font``),
        then re-run the scale-dependent pad/scroll reserve work.
        """
        self._apply_appearance(font_change=True)

    def _on_scroll_value_changed(self, _value: int) -> None:
        # The scroll moved (wheel, bar drag, keys, a host's setValue): the follow state follows the position, so being
        # at the bottom always means "keep me here" and being away from it always means "leave me alone".
        self._follow = self.is_at_bottom() or self._vbar.maximum() <= 0
        self.update()

    # -- size hints ---------------------------------------------------------

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(0, scaled_px(40))

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(scaled_px(220), scaled_px(120))


__all__ = ["ConsoleLine", "ConsoleView", "VisualLine"]


class _ConsoleScrollBar:
    """The `QScrollBar` subset a log host calls, mapped onto `ConsoleView`'s own scroll state."""

    def __init__(self, view: "ConsoleView") -> None:
        self._view = view

    def value(self) -> int:
        return self._view.scroll_value()

    def setValue(self, value: int) -> None:  # noqa: N802 - QScrollBar spelling
        self._view.set_scroll_value(int(value))

    def minimum(self) -> int:
        return 0

    def maximum(self) -> int:
        content = self._view._content_height()
        return max(0, content - self._view.height())
