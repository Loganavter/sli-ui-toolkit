"""Shared visual-row grouping and focus helpers for keyboard navigation.

One implementation of "what counts as a row" — used by the canonical surface
navigation layer (``Surface._navigation_layer_regions``), auto-row region
scans and click realign. Before this module the flyout had its own copy of the
centre-y banding logic; the rows kept an older approximation, so the same
"navigation follows x order instead of visual rows" defect lived on in one
path after it was fixed in the other.
"""

from __future__ import annotations

from collections.abc import Iterable

import shiboken6
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QScrollArea, QWidget


def accepts_keyboard_focus(widget: QWidget) -> bool:
    """Whether *widget* may take part in keyboard navigation.

    One rule for every candidate filter (row sections, click realign, flyout
    leaves): an enabled, not-explicitly-hidden widget whose focus policy
    carries ``TabFocus``. ``StrongFocus`` and ``WheelFocus`` both carry it;
    ``ClickFocus`` and ``NoFocus`` do not, so a pointer-only control stays
    invisible to the arrow ring. ``isHidden()`` (not ``isVisible()``) is the
    right test here: a child of a not-yet-shown flyout is not visible but has
    not been hidden, and must still count as navigable content.

    Never raises: navigation runs from an application-wide event filter, so a
    widget whose C++ side was torn down mid-walk must not take arrows down.
    """
    try:
        return (
            widget.isEnabled()
            and not widget.isHidden()
            and bool(widget.focusPolicy() & Qt.FocusPolicy.TabFocus)
        )
    except RuntimeError:
        return False


def is_scroll_pane(widget: QWidget) -> bool:
    """Whether *widget* is a scroll pane - a focus stop for Tab, never a landing target for an arrow.

    A pane's arrows scroll it (that is what they are for), so a ring move that lands ON the pane traps the walk: the next
    Down scrolls instead of moving, and every control inside can be reached only from the other side (measured on RVE's
    encode tab, 2026-12-04: the page's Down from the tab strip landed on `scrollArea_6`, all four arrows stayed there,
    and the encoder fields were unreachable from the top). Duck-typed so the toolkit stays generic: anything with a
    `verticalScrollBar` callable is a pane.
    """
    return callable(getattr(widget, "verticalScrollBar", None))


def accepts_navigation_focus(widget: QWidget) -> bool:
    """Normative auto-discovery / arrow-landing rule: a keyboard-focusable
    control that is not a scroll pane.

    Every automatic focus-target path (canonical row scans, auto rows, Tab
    rings, flyout/overlay first/nearest focus, click realign) routes through
    this predicate; ``accepts_keyboard_focus`` keeps the raw focus-policy
    semantics for explicit ``NavigationControl`` opt-ins (a host declaring a
    scroll pane caret control remains usable through the declared controls).
    Import this from ``sli_ui_toolkit.ui.managers.nav_rows``.
    """
    return accepts_keyboard_focus(widget) and not is_scroll_pane(widget)


def group_visual_rows(
    widgets: Iterable[QWidget],
    *,
    tolerance: float | None = None,
) -> list[list[QWidget]]:
    """Group *widgets* into VISUAL rows (centre-y bands), x-sorted inside a row.

    Grouping is by the global centre **y**: widgets whose centre is within
    *tolerance* of the current row's first centre belong to that row, so a
    taller control (a ``Switch`` next to a button) does not split its row.
    Rows come out ordered by y and each row is sorted by x, which makes the
    flat sequence a reading order — Up/Down can then step rows and Left/Right
    step inside a row.

    *tolerance* defaults to half the median widget height (floored at 4 px),
    the value the flyout traversal has used since the 2026-10-19 fix. Pass an
    explicit number to override it.

    Dead (C++-deleted) widgets and widgets whose geometry cannot be read are
    dropped rather than raising: navigation runs from an app-wide event filter
    and a stale child must never take arrow keys down with it.
    """
    live: list[QWidget] = []
    for widget in widgets:
        if not isinstance(widget, QWidget):
            continue
        try:
            if not shiboken6.isValid(widget):  # type: ignore[attr-defined]
                continue
        except Exception:
            continue
        live.append(widget)
    if not live:
        return []

    centers: dict[QWidget, QPoint] = {}
    for widget in live:
        try:
            centers[widget] = widget.mapToGlobal(widget.rect().center())
        except Exception:
            centers[widget] = QPoint(0, 0)

    if tolerance is None:
        heights = sorted(max(1, widget.height()) for widget in live)
        tolerance = max(4, heights[len(heights) // 2] // 2)

    rows: list[list[QWidget]] = []
    for widget in sorted(live, key=lambda w: (centers[w].y(), centers[w].x())):
        if rows and abs(centers[widget].y() - centers[rows[-1][0]].y()) <= tolerance:
            rows[-1].append(widget)
        else:
            rows.append([widget])
    for row in rows:
        row.sort(key=lambda w: centers[w].x())
    return rows


def ensure_visible_widget(widget: QWidget) -> None:
    """Make *widget* visible inside every ancestor scroll area."""
    try:
        # EVERY ancestor scroll area, innermost first - not only the nearest one. A widget can be inside its own pane
        # and that pane still be outside the page: the studio-style nesting (a card's scroll pane inside the page's
        # scroller) has an inner range of 0, so the inner call does nothing and the walk never reaches the outer one.
        # The focus then sits below the window's edge while the harness says the move succeeded (measured 2026-12-04:
        # the deck's 359 px stage panel at a 700 px window - the first Down landed outside the viewport and a person saw
        # nothing change).
        # A widget that owns a caret (the text canvas) answers for its own
        # visible rect: ensureWidgetVisible on a full-height document widget
        # can only ever show its top edge, so every focus landing scrolled
        # the pane back to its very beginning. Its rect is in ITS coordinates,
        # valid only for the nearest scroll area - outer areas get neither
        # the rect (wrong coordinate system) nor the whole-widget fallback.
        rect_fn = getattr(widget, "nav_ensure_visible_rect", None)
        if callable(rect_fn):
            try:
                rect = rect_fn()
            except Exception:
                rect = None
            if rect is None:
                return                      # nothing to show: do not scroll at all
            area = widget.parentWidget()
            while area is not None:
                if isinstance(area, QScrollArea):
                    area.ensureVisible(rect.x(), rect.y(), rect.width(), rect.height())
                    return
                area = area.parentWidget()
            return
        area = widget.parentWidget()
        while area is not None:
            if isinstance(area, QScrollArea):
                area.ensureWidgetVisible(widget, 0, 40)
            area = area.parentWidget()
    except Exception:  # navigation must never break on a dead/foreign scroll subtree
        pass


__all__ = [
    "accepts_keyboard_focus",
    "accepts_navigation_focus",
    "ensure_visible_widget",
    "group_visual_rows",
    "is_scroll_pane",
]
