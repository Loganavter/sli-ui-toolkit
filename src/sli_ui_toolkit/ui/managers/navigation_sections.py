"""Reusable ``NavigationSection`` implementations.

App-specific sections (e.g. a session-picker card grid) stay in the host
app; this module holds sections generic enough to serve any host built on
this toolkit.

Nested sub-sections — design note
--------------------------------
A host sometimes needs a section *inside* another section's row sequence:
BlinkTable's recent-chips picker is a column of toolbar rows with a 2-D chip
grid occupying one vertical slot (``src/ui/widgets/color/recents_nav.py``).
Registering the grid as its own ``NavigationSection`` cannot express that.
``NavigationManager`` only knows registration order, so when the grid declines
a vertical key at its edge the manager hands it to the *adjacent section*
(:meth:`NavigationManager._neighbor` → that section's ``focus_first`` /
``focus_last``) — a whole-section edge, not the row above/below. The host
worked around it by substituting the dialog's section class, i.e. by leaving
the library's model.

Two shapes were open:

(a) a nested registration on the section that walks rows —
    ``ToolbarRowsSection.add_sub_section(row_index, section)``;
(b) a delegation protocol on ``NavigationSection`` (``owns``/``navigate``
    hand a row to a nested navigator).

**Chosen: (a).** A nested section is local state of its parent, not a graph
node: it never enters ``NavigationManager._sections``, so the neighbour walk,
the modal ceiling (``_modal_ceiling`` / ``_effective_section_index``) and the
flyout owner handoff (``extension_owner``) keep seeing exactly one section and
cannot be reached *through* the grid. Shape (b) would teach the manager (or
every section) a new traversal rule for one host case, while the parent is
already the only object that knows its own row order — so it is the only one
that can answer "what is above/below this slot". A third registry is
explicitly not wanted.

Semantics of the chosen shape:

* ``add_sub_section(row_index, section)`` makes the parent walk the row at
  ``row_index`` (0-based, against the live ``_rows()`` list) as ``section``
  instead of as one row. The slot keeps its vertical position, so the nested
  section's top/bottom edges land on the rows at ``row_index - 1`` /
  ``row_index + 1`` (or yield out of the parent at the sequence ends), never on
  the parent's ``focus_first``/``focus_last``.
* The parent owns the nested section's widgets (``owns()``), so no second
  ``register()`` call is needed or wanted — registering it would put the same
  widgets in two sections and reintroduce the neighbour handoff.
* Horizontal keys inside the nested section are never reprocessed by the
  parent's x-walk: if the nested section declines Left/Right at its own edge
  the parent consumes the key (a flat x-sort of a grid's cells would step to
  the next grid *row* instead).
* Nesting contract: the nested section must **decline** (``return False``) an
  Up/Down it cannot use at its edge. ``ToolbarRowsSection`` does; so does
  ``IconListNavSection``. ``AutoNavigationSection`` consumes its edges by
  default (its dialogs must not leak keys to a neighbour), so nesting it
  requires ``yield_at_edges=True`` — the same behaviour, opted into.
* Nothing changes for sections without sub-sections: ``_walk()`` is then just
  the row list, and every code path is the original one.

Design notes live next to the code they constrain: this docstring is canonical
for the *why*; ``docs/dev/NAVIGATION.md`` §5 is the host-facing usage guide.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, cast

import shiboken6

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.ui.managers.nav_rows import accepts_keyboard_focus, group_visual_rows, is_scroll_pane
from sli_ui_toolkit.ui.managers.navigation_debug import _key_name, nav_debug, nav_debug_enabled
from sli_ui_toolkit.ui.managers.navigation_manager import NavigationSection, widget_label

if TYPE_CHECKING:
    # TYPE_CHECKING-only: the composite package's __init__ pulls in a lot
    # (list_panel, timeline_widget, ...) that isn't safe to import eagerly
    # from ui/managers, which loads much earlier in the app's import graph
    # (see docs/legacy/plan_combobox_baseflyout_unification.md §5 for the
    # exact circular-import trap this avoids). `from __future__ import
    # annotations` above makes the IconListWidget annotation below lazy, so
    # this import only ever runs for type checkers, never at runtime.
    from sli_ui_toolkit.ui.widgets.composite.sidebar_nav_list import IconListWidget


_ARROW_KEYS = frozenset(
    {Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right}
)


def _focus_reason() -> Qt.FocusReason:
    """Reason that respects mouse vs keyboard modality for new-tab bootstrap.

    `NavigationManager.last_input_was_keyboard()` tracks the last
    MouseButtonPress vs KeyPress.  A new tab opened from a mouse click
    (session picker card) should land with `MouseFocusReason` so the ring
    stays hidden; a keyboard open (Enter on picker, arrow bootstrap)
    should use `OtherFocusReason` so the ring shows.  Centralized here so
    every `setFocus` in this module follows the same policy instead of
    unconditionally lighting up the ring.
    """
    try:
        from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager

        if not NavigationManager.get_instance().last_input_was_keyboard():
            return Qt.FocusReason.MouseFocusReason
    except Exception:
        pass
    return Qt.FocusReason.OtherFocusReason


def value_control_is_editing(widget) -> bool:
    """Duck-typed edit-mode query (``is_editing() -> bool``).

    A value control that implements the value-edit contract reports ``True``
    only while the user has entered its explicit edit mode (Enter). Controls
    without the attribute are never "editing". Never raises: navigation runs
    from an app-wide event filter, so a broken query must not take arrows down.
    """
    is_editing = getattr(widget, "is_editing", None)
    if not callable(is_editing):
        return False
    try:
        return bool(is_editing())
    except Exception:
        return False


def arrow_gate_open(widget) -> bool:
    """True when navigation arrows may be trial-dispatched to *widget*.

    The value-edit contract: a control that implements ``is_editing()`` only
    receives arrows while it reports edit mode — while it reports not-editing
    the section keeps the arrow for ring navigation (Up/Down rows, Left/Right
    inside a row). A control without the attribute keeps today's behaviour
    (gate open), so nothing else breaks.

    A widget may also opt in while idle with ``accepts_idle_arrows() -> True``
    (a focused timeline: Left/Right seek the playhead instead of stepping a
    slider value, while Up/Down are still ignored in its ``keyPressEvent`` and
    so remain navigation keys). The hook is consulted first; a widget that
    does not implement it keeps the value-edit gate unchanged.
    """
    accepts_idle = getattr(widget, "accepts_idle_arrows", None)
    if callable(accepts_idle):
        try:
            if accepts_idle():
                return True
        except Exception:
            pass
    if getattr(widget, "is_editing", None) is None:
        return True
    return value_control_is_editing(widget)

# [nav-*] trace lines fire on every arrow-key navigate() call. Gated on the
# opt-in nav flag at call time (off by default even under the host's
# --debug) — host-app ``docs/dev/LOGGING.md`` unique-prefix convention, see
# ``navigation_debug`` (``SLI_NAV_DEBUG``, legacy alias ``UI_NAV_DEBUG``).
def _usable_widget(widget: QWidget) -> bool:
    try:
        return bool(widget.isVisible() and widget.isEnabled())
    except RuntimeError:
        return False


def _row_member_index(row: list[Any], widget: QWidget) -> int | None:
    """Index in *row* the keyboard is on: the active sub-target, else the widget.

    Qt focus never leaves the owner when a sub-target is active (that is what
    keeps a composite control one stop), so the owner's index alone would make
    the first Left from the gutter walk past the field.
    """
    for idx, member in enumerate(row):
        if isinstance(member, NavSubTarget) and member.owner is widget and member.is_active():
            return idx
    for idx, member in enumerate(row):
        if member is widget:
            return idx
    return None


def _clear_sub_target_at(row: list[Any], idx: int) -> None:
    if 0 <= idx < len(row) and isinstance(row[idx], NavSubTarget):
        row[idx].clear()


def _deactivate_sub_target(row: list[Any], widget: QWidget) -> None:
    idx = _row_member_index(row, widget)
    if idx is not None:
        _clear_sub_target_at(row, idx)


def sub_target_handles_key(widget, key: int) -> bool:
    """Whether *widget*'s ACTIVE nav sub-target owns *key* right now.

    A ``NavSubTarget`` has no focus widget of its own (that is what keeps the
    control one stop), so the section cannot trial-dispatch the key to it. The
    owner answers through ``nav_sub_target_handles_key(key)``; only an active
    region returns True, so the idle typed-field contract is unchanged. Must
    run BEFORE the widget's own trial dispatch: a typed field accepts Right as
    caret movement, and the section must not mistake that for "handled" and
    then walk off the active region.
    """
    handler = getattr(widget, "nav_sub_target_handles_key", None)
    if not callable(handler):
        return False
    try:
        return bool(handler(key))
    except Exception:
        return False


def _ensure_visible(widget: QWidget) -> None:
    """Make *widget* visible inside its parent QScrollArea, if any.

    Used for help/settings navigation: when the newly focused button is
    below the viewport (tall hub, filtered sidebar, long settings page),
    the scroll area should follow focus — same as Qt's default
    ensureWidgetVisible on focus, but explicit here so AutoNavigation's
    container-focused bootstrap and programmatic focus_first also scroll.
    """
    try:
        from PySide6.QtWidgets import QScrollArea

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
    except Exception:
        pass


class NavSubTarget:
    """A landing INSIDE a control that is not a focus stop of its own.

    A row normally names ``QWidget`` members that take focus. Some composite
    controls own a region keyboard navigation must reach while that region must
    never become a Tab stop or a fresh arrow-scan landing: the ▲/▼ step gutter
    is one surface, and giving its buttons ``TabFocus`` (or a second focusable
    child) is exactly what split the control into stops again.

    Such a control returns a ``NavSubTarget`` from ``nav_sub_targets()``. The
    section inserts it next to its owner in the owner's row, so **Left/Right**
    reach it and Up/Down from the owner still leave the control as one stop.
    Qt focus stays on the owner (``focus()`` only activates the region inside
    it), the arrows keep ``NoFocus``, and the owner answers the arrows through
    ``nav_sub_target_handles_key(key)`` because no second widget receives them.

    Fields are duck-typed but this class is the one shape the toolkit ships:
    ``owner`` (the row member that holds Qt focus), ``name`` (stable label for
    tests/debug), ``focus(reason)``, ``clear()`` and ``is_active()``.
    """

    def __init__(
        self,
        owner: QWidget,
        name: str,
        *,
        focus: Callable[..., bool],
        clear: Callable[[], None],
        is_active: Callable[[], bool],
    ) -> None:
        self.owner = owner
        self.name = name
        self._focus = focus
        self._clear = clear
        self._is_active = is_active

    def focus(self, reason: Qt.FocusReason = Qt.FocusReason.OtherFocusReason) -> bool:
        try:
            return bool(self._focus(reason))
        except Exception:
            return False

    def clear(self) -> None:
        try:
            self._clear()
        except Exception:
            pass

    def is_active(self) -> bool:
        try:
            return bool(self._is_active())
        except Exception:
            return False

    def is_usable(self) -> bool:
        """Same predicate the row walk uses for a widget: alive, visible, enabled."""
        try:
            return self.owner.isVisible() and self.owner.isEnabled()
        except RuntimeError:
            return False


class ToolbarRowsSection:
    """Up/Down between toolbar rows, Left/Right between buttons in a row.

    ``NavigationManager`` leaves Left/Right to native widget handling by
    default (tab bars, spin boxes, ...) — this section opts back in via
    ``extra_keys`` so arrow navigation is symmetric: Down/Up cross rows,
    Left/Right move within the current row's focusable buttons, skipping
    disabled/hidden ones and pointer-only (``ClickFocus``/``NoFocus``)
    controls by construction (``_focusable`` already filters them out, so
    stepping to index ± 1 in that list can never land on one).

    A host's canvas/sliders (or anything else that already binds arrows to
    its own behavior, e.g. pan or value-adjustment) must be excluded from
    ``rows_provider`` — this section only ever claims widgets inside the
    given row containers.

    ``on_exit_left``, if given, is tried when Left is pressed on the
    leftmost focusable control of a row — e.g. handing off to a sidebar
    list to the left of this section's content, mirroring
    ``IconListNavSection``'s own ``on_exit_right``. Neither side needs to
    know the other's type, just a plain callable. ``None`` (the default)
    keeps the original behavior: Left/Right never escape a row, since
    Up/Down already own row-to-row (and, by extension, section-to-section)
    transitions.

    A row can also be walked by a nested section ("row 3 is a 2-D grid, not
    one line of buttons") via :meth:`add_sub_section` — see the module
    docstring's "Nested sub-sections" design note for the chosen shape and
    its contract.
    """

    def __init__(
        self,
        rows_provider: Callable[[], list[QWidget | None]],
        *,
        tag: str = "toolbar-rows",
        on_exit_left: Callable[..., bool] | None = None,
        on_exit_right: Callable[..., bool] | None = None,
    ) -> None:
        self._rows_provider = rows_provider
        self._tag = tag
        self._on_exit_left = on_exit_left
        self._on_exit_right = on_exit_right
        # row index → section that walks that slot instead of one row; see
        # the module docstring's "Nested sub-sections" design note.
        self._sub_sections: dict[int, NavigationSection] = {}
        # row WIDGET → section, the binding that survives a row list that changes between two reads. A host provider
        # that adds or hides a row shifts every index after it; an island bound by index then walks the neighbouring
        # row (measured 2026-12-04: the deck's island sat on `generalUpscaleContainer` while `_walk()` had the deck at
        # the next index, so Down from the stage's close button left the card for the page behind it).
        self._sub_sections_by_row: dict[int, tuple[QWidget, NavigationSection]] = {}

    def add_sub_section(self, row_index: int, section: NavigationSection) -> None:
        """Walk the row at *row_index* as *section* instead of as one row.

        The 0-based index addresses the live row list (``_rows()``, i.e.
        visible rows, visual order), so call it once the rows exist or accept
        that a hidden row above shifts the slot. The slot keeps its vertical
        position: the nested section's Up/Down edges land on the rows at
        ``row_index - 1`` / ``row_index + 1`` and, only at the ends of the
        parent's sequence, yield out of the section.

        Do **not** register *section* with ``NavigationManager`` — the parent
        already owns its widgets, and a second registration would put the same
        widgets into two graph nodes, restoring the neighbour handoff this
        exists to remove. Registering again on the same index replaces the
        previous section (the usual way to rebuild a slot's content).

        *section* must decline (``return False``) Up/Down at the edges where
        the parent should resume; ``AutoNavigationSection`` needs
        ``yield_at_edges=True`` for that (its default consumes, by design).
        """
        if row_index < 0:
            raise ValueError(f"sub-section row index must be >= 0, got {row_index}")
        self._sub_sections[row_index] = section

    def set_row_sub_sections(self, pairs) -> None:
        """Bind nested sections to ROW WIDGETS, replacing every previous binding.

        The row list is a host provider, and a host may add or hide a row between two reads (`nav_rows()` re-reads
        live state, by design). An index binding then points at a neighbour row. A widget binding cannot drift: the slot
        is whatever row IS this widget in the list the walk is about to use. `pairs` is an iterable of
        `(row_widget, section)`.
        """
        self._sub_sections.clear()
        self._sub_sections_by_row = {}
        for row, section in pairs:
            if row is not None and section is not None:
                self._sub_sections_by_row[id(row)] = (row, section)

    def _rows(self) -> list[QWidget]:
        """Visible rows in VISUAL order (top to bottom).

        Rows arrive from ``rows_provider``; for ``NavRowBuilder`` hosts that
        order is already visual, but nothing enforced it, so a host appending
        rows as panels are built could hand them back in a different order and
        Down/Up would step by list index instead of by geometry (the "index
        order instead of visual rows" defect the flyout path had).

        The y-sort is therefore applied ONLY when every row lives in the SAME
        container (a plain toolbar/footer: one parent, geometry is the truth).
        A host whose rows span containers — the video-editor dialog's form
        rows, the export tab's scroll pane, its toolbar and timeline — has an
        explicit order that global y DESTROYS: a scroll pane's rows carry
        global y values that interleave with the sibling containers (measured
        regression 2026-10-19: ``test_export_tab_fields_walk_in_visual_order``
        and ``test_up_walks_rows_in_visual_order`` went red the moment this
        sort was added). Cross-container layouts keep the host's order; the
        sort is stable, so rows sharing a y band keep the host's order too.
        """
        rows = [r for r in self._rows_provider() if r is not None and r.isVisible()]
        if len(rows) < 2:
            return rows

        parents = {r.parentWidget() for r in rows}
        if len(parents) > 1:
            return rows

        def _center_y(widget: QWidget) -> float:
            try:
                return float(widget.mapToGlobal(widget.rect().center()).y())
            except Exception:
                return 0.0

        return sorted(rows, key=_center_y)

    def _row_of(self, widget: QWidget) -> QWidget | None:
        for row in self._rows():
            if row is widget or row.isAncestorOf(widget):
                return row
        return None

    def owns(self, widget: QWidget) -> bool:
        if self._row_of(widget) is not None:
            return True
        if not self._sub_sections and not self._sub_sections_by_row:
            return False
        if self._is_above_rows(widget):
            # Ancestors of the rows are not inside any slot. Without this a
            # nested AutoNavigationSection would claim the whole dialog through
            # its ancestor-bootstrap rule and take the parent's first key.
            return False
        return self._owning_sub_section(widget) is not None

    # ------------------------------------------------------------------
    # Nested sub-sections (see the module docstring's design note)
    # ------------------------------------------------------------------

    def _walk(self) -> list[tuple[QWidget | None, NavigationSection | None]]:
        """The vertical walk: one item per row slot — its row, or its section.

        A sub-section *replaces* its row in the walk (``add_sub_section``), so
        slot indices stay equal to ``_rows()`` indices and the slot's geometry
        (used by ``focus_nearest``) is the row container's. With no
        sub-sections the items are exactly the rows, which is what keeps the
        original behaviour for every existing host.
        """
        rows = self._rows()
        if not self._sub_sections and not self._sub_sections_by_row:
            return [(row, None) for row in rows]
        walk: list[tuple[QWidget | None, NavigationSection | None]] = []
        for idx, row in enumerate(rows):
            sub = self._sub_sections.get(idx)
            if sub is None and self._sub_sections_by_row:
                entry = self._sub_sections_by_row.get(id(row))
                if entry is not None and entry[0] is row:
                    sub = entry[1]
            walk.append((row, sub))
        return walk

    def _is_above_rows(self, widget: QWidget) -> bool:
        for row in self._rows():
            if row is widget or widget.isAncestorOf(row):
                return True
        return False

    def _owning_sub_section(self, widget: QWidget) -> NavigationSection | None:
        for sub in self._sub_sections.values():
            if sub.owns(widget):
                return sub
        for _row, sub in self._sub_sections_by_row.values():
            if sub.owns(widget):
                return sub
        return None

    def _slot_of(
        self,
        walk: list[tuple[QWidget | None, NavigationSection | None]],
        widget: QWidget,
    ) -> int | None:
        """Index in *walk* whose row or sub-section claims *widget*.

        Rows are checked first: a nested section's content normally lives in
        the slot's row container, and that match is the cheap, unambiguous one.
        The sub-section's own ``owns()`` then covers content placed outside the
        row containers (the parent still needs to claim it so the manager does
        not resolve some other section for the key).
        """
        for idx, (row, _sub) in enumerate(walk):
            if row is not None and (row is widget or row.isAncestorOf(widget)):
                return idx
        if not self._sub_sections or self._is_above_rows(widget):
            return None
        for idx, (_row, sub) in enumerate(walk):
            if sub is not None and sub.owns(widget):
                return idx
        return None

    def _focus_next_slot(
        self,
        walk: list[tuple[QWidget | None, NavigationSection | None]],
        start: int,
        step: int,
        reference: QWidget,
        key: int,
        reason: Qt.FocusReason,
    ) -> bool:
        """Land on the next slot that HAS a focusable member, skipping the empty ones.

        A host declares its rows visually, and a visual row can be a plate, a label container or a stage whose
        controls are all hidden — nothing to focus. Regression (app, 2026-12-04): ``outputFileContainer`` was such a
        row, ``_focus_slot`` returned False, the whole SECTION declined, and ``NavigationManager`` jumped to the next
        section — Down from the output field landed on the footer and trapped there. Empty rows are stepped over,
        not treated as the end of the section.
        """
        index = start
        while 0 <= index < len(walk):
            if self._focus_slot(walk[index], reference, key, reason):
                return True
            index += step
        return False

    def _focus_slot(
        self,
        item: tuple[QWidget | None, NavigationSection | None],
        reference: QWidget,
        key: int,
        reason: Qt.FocusReason,
    ) -> bool:
        """Land focus in one walk item, entering a sub-section at its nearest cell."""
        row, sub = item
        if sub is not None:
            pos = reference.mapToGlobal(reference.rect().center())
            focus_nearest = getattr(sub, "focus_nearest", None)
            if callable(focus_nearest) and focus_nearest(pos, reason=reason):
                return True
            ref_x = float(pos.x())
            if key == Qt.Key.Key_Down:
                return bool(sub.focus_first(ref_x, reason=reason))
            return bool(sub.focus_last(ref_x, reason=reason))
        if row is None:
            return False
        return self._focus_near_in(row, reference, reason)

    def _navigate_nested(
        self,
        walk: list[tuple[QWidget | None, NavigationSection | None]],
        slot: int,
        sub: NavigationSection,
        key: int,
        widget: QWidget,
        reason: Qt.FocusReason,
    ) -> bool:
        """Route a key from inside a nested slot, resuming the row walk at its edges."""
        if nav_debug_enabled():
            nav_debug(
                "[nav-%s] nested key=%s widget=%s slot_idx=%d/%d section=%s",
                self._tag, _key_name(key), widget_label(widget), slot, len(walk), type(sub).__name__,
            )
        if sub.navigate(key, widget):
            return True
        if key == Qt.Key.Key_Down and slot < len(walk) - 1:
            return self._focus_next_slot(walk, slot + 1, 1, widget, key, reason)
        if key == Qt.Key.Key_Up and slot > 0:
            return self._focus_next_slot(walk, slot - 1, -1, widget, key, reason)
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            # Declined at the nested section's own horizontal edge: consume,
            # never fall through to the parent's x-walk. That walk sorts a
            # grid's cells into one flat x order, so Right on the last column
            # would step to a cell in the next grid ROW.
            return True
        return False

    def _focusable(self, row: QWidget) -> list[Any]:
        # Sorted by on-screen x, not findChildren()'s construction/reparent
        # order -- a widget added to the row's layout late (e.g. grouped
        # into a sub-container after other buttons were already built) can
        # sit anywhere in the QObject child list regardless of where it
        # actually renders, which would make Left/Right jump to a screen
        # position that doesn't match the arrow direction.
        # A SCROLL PANE IS NOT A LANDING TARGET: its arrows scroll it, so a row move that lands on the pane traps the
        # ring there (measured 2026-12-04 on RVE's encode tab: Down from the tab strip landed on `scrollArea_6`, all
        # four arrows scrolled, and the encoder fields were unreachable from the top).
        items = [c for c in row.findChildren(QWidget)
                 if accepts_keyboard_focus(c) and not is_scroll_pane(c)]
        # A ROW MAY BE THE CONTROL ITSELF (app, 2026-12-04). Hosts declare rows as containers, but a text field's
        # row IS the field (``inputFileText``): ``findChildren()`` sees nothing inside it, ``_focus_in_row`` fails,
        # the section declines, and the manager jumps to the NEXT SECTION - Down from "Select file" skipped a whole
        # page and landed in the footer. When the row accepts keyboard focus it is a focusable member of its own row.
        #
        # BUT ONLY WHEN IT HAS NO FOCUSABLE CHILD. A container that is itself focusable AND holds the row's controls
        # splits the row in two when it is also a member: the tab strip's bar sits between its own tab buttons in the x
        # order, so Right from the second tab landed on the BAR and the bar's Right came back to the same tab - the
        # third, fourth and fifth tabs were unreachable by arrows (measured 2026-12-04: three `unreachable` on every
        # page state). A bar is a stop only when it has nothing inside it.
        if accepts_keyboard_focus(row) and row not in items and not items:
            items.append(row)
        items.sort(key=lambda w: w.mapToGlobal(w.rect().center()).x())
        # A control's own regions (a step gutter) are row members named by the
        # control, not focus stops a scan can find; keep each next to its owner so
        # Left/Right reach it while Up/Down still see ONE control.
        expanded: list[Any] = []
        for item in items:
            expanded.append(item)
            expanded.extend(
                target for target in AutoNavigationSection._sub_targets(item) if target.is_usable()
            )
        return expanded

    @staticmethod
    def _widget_handles(key: int, widget: QWidget) -> bool:
        # Value-edit gate: a control that implements ``is_editing()`` only gets
        # arrows while editing (see ``arrow_gate_open`` / NAVIGATION.md §1.1) -
        # otherwise a focused Slider would eat the navigation keys.
        if not arrow_gate_open(widget):
            if nav_debug_enabled():
                nav_debug(
                    "[nav-rows] trial-dispatch skipped key=%s widget=%s (arrow gate closed)",
                    _key_name(key),
                    widget_label(widget),
                )
            return False
        # A READ-ONLY DOCUMENT is not a vertical arrow sink (app, 2026-12-04): the log console is a read-only
        # QTextEdit, its keyPressEvent accepts Down to move the caret, and the pane could not be left by arrows at all
        # while its own description promised "Up/Down leave the pane". Up/Down are ring navigation there; PageUp/
        # PageDown/Home/End still belong to the document, and Left/Right keep the caret (they are useful in a field).
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            is_read_only = getattr(widget, "isReadOnly", None)
            if callable(is_read_only) and is_read_only():
                if nav_debug_enabled():
                    nav_debug(
                        "[nav-rows] trial-dispatch skipped key=%s widget=%s (read-only document)",
                        _key_name(key),
                        widget_label(widget),
                    )
                return False
        modifiers = Qt.KeyboardModifier.NoModifier
        try:
            from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager

            modifiers = NavigationManager.get_instance().current_key_modifiers()
        except Exception:
            pass
        if nav_debug_enabled():
            nav_debug(
                "[nav-rows] trial-dispatch key=%s mods=%s widget=%s",
                _key_name(key),
                modifiers,
                widget_label(widget),
            )
        event = QKeyEvent(QEvent.Type.KeyPress, key, modifiers)
        widget.keyPressEvent(event)
        accepted = event.isAccepted()
        if nav_debug_enabled():
            nav_debug(
                "[nav-rows] trial-dispatch result key=%s widget=%s accepted=%s",
                _key_name(key),
                widget_label(widget),
                accepted,
            )
        return accepted

    @staticmethod
    def _caret_at_boundary(key: int, widget: QWidget) -> bool:
        """True when a text-entry widget's caret sits at *key*'s edge.

        A line edit (stock ``QLineEdit`` or a ``CustomLineEdit``) accepts
        Left/Right to move the caret; at the edge it must yield to navigation so
        the row can be exited. Duck-typed so the toolkit stays generic. Returns
        False for any widget without a caret (so non-text controls keep the
        "widget handled it" behaviour), or when a selection exists (Left/Right
        then collapse the selection — that is caret movement, not an exit).
        """
        # Duck-typed on purpose: any widget with a caret (QLineEdit, CustomLineEdit,
        # a painted text engine) answers these three; a widget without one raises
        # and keeps the "not handled" verdict.
        field = cast(Any, widget)
        try:
            if field.hasSelectedText():
                return False
        except Exception:
            return False
        try:
            pos = int(field.cursorPosition())
            end = len(str(field.text()))
        except Exception:
            return False
        if key == Qt.Key.Key_Left:
            return pos <= 0
        if key == Qt.Key.Key_Right:
            return pos >= end
        return False

    def _row_focusables(self, row: QWidget) -> list[Any]:
        """The row's focusables MINUS the ones a nested island owns.

        A nested sub-section's owner lives inside its row's widget, so `_focusable(row)` sees the island's controls as
        members of the row too. The row then offers an island member as its own landing target and the way back from the
        island resolves into the row instead of the island (measured on RVE's queue card, 2026-12-04: the table's pin is
        the table's own header, so it belonged to the parent's row scan AND to the island - Down and Up from the table
        both landed on the pin, and the pin's arrows left the card).
        """
        items = self._focusable(row)
        # The islands come from the WALK, not from an attribute: `_sub_sections` is the page subclass's bookkeeping, and
        # a plain `ToolbarRowsSection` (what the app shell registers) does not keep one - reading it there filtered
        # nothing at all (measured 2026-12-04, the queue card's pin stayed in its row).
        try:
            subs = [sub for _row, sub in self._walk() if sub is not None]
        except Exception:  # a host provider that raises mid-walk must not break navigation
            subs = []
        owners = [getattr(section, "_owner", None) for section in subs]
        owners = [owner for owner in owners if owner is not None]
        if not owners:
            return items
        return [item for item in items
                if isinstance(item, NavSubTarget)
                or not any(
                    owner is not None and (owner is item or owner.isAncestorOf(item))
                    for owner in owners
                )]

    def _focus_first_in(self, row: QWidget, reason: Qt.FocusReason) -> bool:
        # Cross-row landings enter at a CONTROL, never inside a sub-target: a
        # vertical move lands on the field, and Right is what reaches the gutter.
        items = [item for item in self._row_focusables(row) if isinstance(item, QWidget)]
        if not items:
            return False
        items[0].setFocus(reason)
        _ensure_visible(items[0])
        return True

    def _focus_near_in(self, row: QWidget, reference: QWidget, reason: Qt.FocusReason) -> bool:
        """Like ``_focus_first_in``, but land on the item horizontally
        closest to ``reference`` on screen, instead of always the first.

        This is the standard 2D directional-navigation rule (tvOS Focus
        Engine, Windows XYFocus, W3C CSS Spatial Navigation, Netflix's TV
        UI): moving Down/Up focuses the nearest candidate in that
        direction rather than a fixed index, so focus lands roughly
        under/above where the user actually was.
        """
        ref_x = reference.mapToGlobal(reference.rect().center()).x()
        return self._focus_near_x(row, ref_x, reason)

    def navigate(self, key: int, widget: QWidget) -> bool:
        from sli_ui_toolkit.ui.managers.nav_graph import focus_reason as _nav_focus_reason
        reason = _nav_focus_reason()
        walk = self._walk()
        slot = self._slot_of(walk, widget)
        if slot is None:
            return False
        row, sub = walk[slot]
        if sub is not None:
            return self._navigate_nested(walk, slot, sub, key, widget, reason)
        if row is None:
            return False
        # An ACTIVE sub-target (a step gutter entered with Right) owns the arrows
        # while it holds the keyboard: Qt focus is still on the owner, so the key
        # cannot be dispatched to a second widget.
        if key in _ARROW_KEYS and sub_target_handles_key(widget, key):
            return True
        idx = slot
        if nav_debug_enabled():
            items = self._focusable(row)
            col = items.index(widget) if widget in items else -1
            nav_debug(
                "[nav-%s] navigate key=%s widget=%s row_idx=%d/%d col_idx=%d/%d",
                self._tag, _key_name(key), widget_label(widget), idx, len(walk), col, len(items),
            )
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            # Give the focused widget itself first refusal — a spinner-like
            # control (e.g. a scroll-driven value button) may want Up/Down
            # to step its own value rather than jump rows. NavigationManager
            # always consumes Up/Down for a widget a section owns (to avoid
            # infinite re-delivery), so the widget's keyPressEvent otherwise
            # never sees these keys at all; trial-dispatch a synthetic event
            # and respect it if accepted — same technique BaseFlyout's own
            # navigation section uses to reach a flyout's keyPressEvent.
            if self._widget_handles(key, widget):
                return True
        if key == Qt.Key.Key_Down:
            # Флайоут-владелец кнопки на стороне "below" (нижняя панель).
            # Для "above" (PanelVisibility/Color) Down не входит — туда входит Up.
            from sli_ui_toolkit.managers import NavigationManager

            extension = NavigationManager.get_instance().extension_for(widget, "below")
            if extension is not None and hasattr(extension, "focus_first_child"):
                if extension.focus_first_child():
                    return True
            if idx < len(walk) - 1:
                return self._focus_next_slot(walk, idx + 1, 1, widget, key, reason)
            if nav_debug_enabled():
                nav_debug('[nav-%s] at bottom idx=%d/%d key=Down — nowhere to scroll down', self._tag, idx, len(walk))
            # Last row — yield (e.g. canvas/no further row below).
            return False
        if key == Qt.Key.Key_Up:
            # Симметрично Down — вход на сторону "above" (верхние панели
            # PanelVisibility/ColorOptions, а также value-пилюля хостового контрола).
            from sli_ui_toolkit.managers import NavigationManager as _NMUp

            _ext_up = _NMUp.get_instance().extension_for(widget, "above")
            if _ext_up is not None and hasattr(_ext_up, "focus_first_child"):
                if _ext_up.focus_first_child():
                    return True
            if idx > 0:
                return self._focus_next_slot(walk, idx - 1, -1, widget, key, reason)
            if nav_debug_enabled():
                nav_debug('[nav-%s] at top idx=%d/%d key=Up — nowhere to scroll up', self._tag, idx, len(walk))
            # First row — yield so NavigationManager can hand off upward
            # (title bar / tab strip).
            return False
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            # Флайоуты сбоку (side="left"/"right") — входят по Left/Right,
            # как "above"→Up и "below"→Down. Библиотека пока только QWidget,
            # поэтому side — метаданная без геометрии.
            from sli_ui_toolkit.managers import NavigationManager as _NMLR

            _side_key = "left" if key == Qt.Key.Key_Left else "right"
            _ext_lr = _NMLR.get_instance().extension_for(widget, _side_key)
            if _ext_lr is not None and hasattr(_ext_lr, "focus_first_child"):
                if _ext_lr.focus_first_child():
                    return True
            # Scrollable value controls (a host value capsule, Slider, SpinBox)
            # handle Left/Right themselves to adjust value — don't steal focus.
            # Same trial-dispatch as Up/Down above.
            if self._widget_handles(key, widget):
                # Text-entry widgets accept Left/Right for caret movement — but
                # at the caret edge (and with no selection) they must YIELD so
                # the row can be exited; otherwise focus is trapped in the field
                # forever ("[nav] consumed (no movement)", gallery filter edit).
                if not self._caret_at_boundary(key, widget):
                    return True
            items = self._row_focusables(row)
            cur = _row_member_index(items, widget)
            if cur is None:
                return False
            step = 1 if key == Qt.Key.Key_Right else -1
            target = cur + step
            if 0 <= target < len(items):
                member = items[target]
                if isinstance(member, NavSubTarget):
                    if member.focus(reason):
                        return True
                else:
                    _clear_sub_target_at(items, cur)
                    member.setFocus(reason)
                    _ensure_visible(member)
                    return True
            _clear_sub_target_at(items, cur)
            if key == Qt.Key.Key_Left and self._on_exit_left is not None:
                try:
                    if self._on_exit_left(reason=reason):
                        return True
                except TypeError:
                    try:
                        if self._on_exit_left():
                            return True
                    except TypeError:
                        return True
                return True
            if key == Qt.Key.Key_Right and self._on_exit_right is not None:
                try:
                    if self._on_exit_right(reason=reason):
                        return True
                except TypeError:
                    try:
                        if self._on_exit_right():
                            return True
                    except TypeError:
                        return True
                return True
            # Row edge (no handoff, or none configured/declined): consume
            # anyway (don't fall through to native handling, which does
            # nothing for a plain Button) rather than wrap into an adjacent
            # row — Up/Down already own row transitions.
            return True
        return False

    def focus_first(self, ref_x: float | None = None, *, reason: Qt.FocusReason) -> bool:
        walk = self._walk()
        if not walk:
            return False
        row, sub = walk[0]
        if sub is not None:
            return bool(sub.focus_first(ref_x, reason=reason))
        if row is None:
            return False
        if ref_x is not None:
            return self._focus_near_x(row, ref_x, reason)
        return self._focus_first_in(row, reason)

    def focus_last(self, ref_x: float | None = None, *, reason: Qt.FocusReason) -> bool:
        walk = self._walk()
        if not walk:
            return False
        row, sub = walk[-1]
        if sub is not None:
            return bool(sub.focus_last(ref_x, reason=reason))
        if row is None:
            return False
        if ref_x is not None:
            return self._focus_near_x(row, ref_x, reason)
        return self._focus_first_in(row, reason)

    def _focus_near_x(self, row: QWidget, ref_x: float, reason: Qt.FocusReason) -> bool:
        items = [item for item in self._row_focusables(row) if isinstance(item, QWidget)]
        if not items:
            return False
        target = min(
            items,
            key=lambda w: abs(w.mapToGlobal(w.rect().center()).x() - ref_x),
        )
        target.setFocus(reason)
        _ensure_visible(target)
        # VERIFY THE MOVE. `setFocus` is a request: a widget that is hidden, disabled or not yet shown ignores it, and the
        # section then reported success after consuming the key - the keyboard stopped dead on a combo while the section
        # believed it had moved (measured 2026-12-04: page.navigate(Down) returned True and focus did not change).
        window = target.window()
        return bool(window is not None and window.focusWidget() is target)

    def focus_nearest(self, pos, *, reason: Qt.FocusReason) -> bool:
        """Land on whichever focusable widget across *all* rows is
        geometrically closest to *pos* (both x and y).

        Distinct from ``focus_first``/``focus_last``: those two always
        pick a *fixed* row (topmost / bottommost) because they model
        "entering this section from above/below" for cross-section
        Up/Down handoff, where ``ref_x`` only ever disambiguates the
        left/right position within that fixed row. A mouse click can land
        on *any* row, not just the first or last, so a click-driven
        re-anchor needs the row nearest the click's y, not a row fixed by
        entry direction.
        """
        walk = self._walk()
        if not walk:
            return False
        slot = min(
            range(len(walk)),
            key=lambda i: abs(self._slot_center_y(walk[i][0]) - pos.y()),
        )
        row, sub = walk[slot]
        if sub is not None:
            focus_nearest = getattr(sub, "focus_nearest", None)
            if callable(focus_nearest) and focus_nearest(pos, reason=reason):
                return True
            return bool(sub.focus_first(pos.x(), reason=reason))
        if row is None:
            return False
        return self._focus_near_x(row, pos.x(), reason)

    @staticmethod
    def _slot_center_y(row: QWidget | None) -> float:
        if row is None:
            return 0.0
        try:
            return float(row.mapToGlobal(row.rect().center()).y())
        except Exception:
            return 0.0

    @property
    def extra_keys(self) -> frozenset[int]:
        # Union with the nested sections' own extra keys so a host that nests
        # a section wanting Enter/Escape still gets them routed: the manager
        # only consults the *registered* section's extra_keys.
        keys: set[int] = {Qt.Key.Key_Left, Qt.Key.Key_Right}
        for sub in self._sub_sections.values():
            keys |= set(getattr(sub, "extra_keys", frozenset()))
        for _row, sub in self._sub_sections_by_row.values():
            keys |= set(getattr(sub, "extra_keys", frozenset()))
        return frozenset(keys)


class IconListNavSection:
    """Up/Down between an ``IconListWidget`` sidebar's rows.

    Mirrors ``ToolbarRowsSection``'s row-to-row model for a single-column
    list: Down/Up step one row, yielding (``return False``) past the first
    or last row for ``NavigationManager``'s own vertical section handoff
    (:meth:`NavigationManager._neighbor`).

    Right is opted into via ``extra_keys`` and, if ``on_exit_right`` was
    given, hands off through it — e.g. "focus the currently active content
    page". This section has no notion of what a "content page" is, same
    separation ``ToolbarRowsSection``'s own ``on_exit_left`` keeps: the
    host wires the two sides together with plain callables, not by either
    section knowing about the other's type.
    """

    def __init__(
        self,
        list_widget: "IconListWidget",
        *,
        on_exit_right: Callable[..., bool] | None = None,
    ) -> None:
        self._list = list_widget
        self._on_exit_right = on_exit_right

    def owns(self, widget: QWidget) -> bool:
        return widget is self._list or self._list.isAncestorOf(widget)

    def navigate(self, key: int, widget: QWidget) -> bool:
        idx = self._list.index_of_button(widget)
        nav_debug(
            "[nav-iconlist] navigate key=%s widget=%s idx=%s count=%d",
            key, widget_label(widget), idx, self._list.count(),
        )
        if key == Qt.Key.Key_Down:
            from sli_ui_toolkit.ui.managers.nav_graph import focus_reason as _nav_focus_reason
            _reason = _nav_focus_reason()
            if idx is None:
                return self.focus_first(reason=_reason)
            if idx < self._list.count() - 1:
                return self._focus_visible(idx + 1, _reason)
            if nav_debug_enabled():
                nav_debug('[nav-iconlist] at bottom idx=%s count=%s key=Down — nowhere to scroll down (consumed)', idx, self._list.count())
            return True
        if key == Qt.Key.Key_Up:
            if idx is None:
                return False
            if idx > 0:
                from sli_ui_toolkit.ui.managers.nav_graph import focus_reason as _nav_focus_reason
                _reason = _nav_focus_reason()
                return self._focus_visible(idx - 1, _reason)
            if nav_debug_enabled():
                nav_debug('[nav-iconlist] at top idx=%s count=%s key=Up — nowhere to scroll up', idx, self._list.count())
            return False
        if key == Qt.Key.Key_Right:
            # Поддержка side="right" флайаутов (Up→above, Down→below уже в ToolbarRowsSection)
            # Для IconList: Right входит в привязанный флайаут справа, если есть side="right"
            from sli_ui_toolkit.managers import NavigationManager as _NMR

            _ext_r = _NMR.get_instance().extension_for(widget, "right")
            if _ext_r is not None:
                if hasattr(_ext_r, "focus_first_child") and _ext_r.focus_first_child():
                    return True
            if self._on_exit_right is not None:
                return bool(self._on_exit_right())
            return False
        if key == Qt.Key.Key_Left:
            from sli_ui_toolkit.managers import NavigationManager as _NML

            _ext_l = _NML.get_instance().extension_for(widget, "left")
            if _ext_l is not None:
                if hasattr(_ext_l, "focus_first_child") and _ext_l.focus_first_child():
                    return True
            return False
        return False

    def _focus_visible(self, visible_idx: int, reason: Qt.FocusReason) -> bool:
        btn = self._list.row_button(visible_idx)
        if btn is None:
            return False
        btn.setFocus(reason)
        _ensure_visible(btn)
        return True

    def focus_first(self, ref_x: float | None = None, *, reason: Qt.FocusReason) -> bool:
        # Entering the list (from a vertical neighbor above, or via a
        # Left-key handoff from content) always lands on whatever row is
        # already selected -- not literally the first/last row -- since
        # this list stays synced 1:1 with the visible content page.
        btn = self._list.current_row_button()
        if btn is not None:
            btn.setFocus(reason)
            _ensure_visible(btn)
            return True
        return self._focus_visible(0, reason)

    def focus_last(self, ref_x: float | None = None, *, reason: Qt.FocusReason) -> bool:
        return self.focus_first(ref_x, reason=reason)

    @property
    def extra_keys(self) -> frozenset[int]:
        return frozenset({Qt.Key.Key_Right})


class AutoNavigationSection:
    """Zero-config navigation for any container — no manual rows.

    Находит все доступные для клавиатуры листы (TabFocus) внутри owner,
    кластеризует по y в ряды, внутри ряда сортирует по x. Up/Down ходят между
    рядами, Left/Right внутри ряда, Up/Down с side="above/below" — во флайаут. Заменяет
    calendar_manager / checkbox_manager и т.д. — один класс вместо 100.

    The row banding is the shared one
    (:func:`sli_ui_toolkit.ui.managers.nav_rows.group_visual_rows`) — the same
    the flyout traversal uses, so "a row is a centre-y band, x inside a row"
    holds on both paths. Focus on *owner* or on a container it lives in (the
    dialog window, a central widget, a page) is a bootstrap: the first arrow
    enters the rows. Claiming that ancestor chain is what makes a dialog whose
    section is registered on an inner container traversable at all — before,
    such a dialog swallowed every arrow key (owner report 2026-10-19: 12×
    Down left focus on the dialog) and ``focus_nearest()`` always returned
    ``False`` because the inherited implementation read row *containers* this
    section never had.

    Использование::

        from sli_ui_toolkit.managers import auto_navigation
        auto_navigation(calendar_widget)  # Up→сверху, Left→слева без 40 строк

    Или декларативно через WidgetDescriptor: owner.widget_descriptor =
    WidgetDescriptor(navigation=AutoNavigationSection(owner))

    ``yield_at_edges`` (default ``False``) switches the vertical edge
    behaviour: instead of consuming a Down on the last row / an Up on the
    first, ``navigate`` returns ``False`` so the caller can continue. A
    standalone dialog section must consume (nothing may leak to a neighbour
    behind it), but a section nested in another section's row slot
    (``ToolbarRowsSection.add_sub_section``) must yield so the parent can land
    on the row above/below — see ``navigation_sections``' module docstring.
    """

    def __init__(
        self,
        owner: QWidget,
        *,
        tag: str = "auto",
        on_exit_left: Callable[..., bool] | None = None,
        on_exit_right: Callable[..., bool] | None = None,
        yield_at_edges: bool = False,
    ) -> None:
        self._owner = owner
        self._tag = tag
        self._on_exit_left = on_exit_left
        self._on_exit_right = on_exit_right
        self._yield_at_edges = yield_at_edges

    # ------------------------------------------------------------------
    # Row discovery
    # ------------------------------------------------------------------

    def _visual_rows(self) -> list[list[Any]]:
        """Rows from the owner's own declaration when it has one, else a rescan of its focusable leaves.

        `owner.nav_rows()` is the host's statement of WHICH rows exist right now - a dock whose open panel replaces the
        tiles, a list that swaps its rows while a filter changes. Without it the scan sees every focusable inside the
        owner, so an open panel shared its walk with the tiles behind it (measured on RVE's deck, 2026-12-04: arrows from
        the Upscale panel landed on other tiles and on the page behind).
        """
        provider = getattr(self._owner, "nav_rows", None)
        if callable(provider):
            try:
                declared = list(provider() or [])
            except Exception:
                declared = []
            rows = []
            for widget in declared:
                # A DECLARED ROW MAY BE AN EXPLICIT BAND (a list of widgets): a grid's band is not one container - the
                # tiles of two visual rows share their parent - so a host that knows its geometry hands the band itself
                # (measured 2026-12-04: the closed deck's five tiles in a 3-column grid became five rows, and Down
                # stepped the list index instead of the tile below).
                if isinstance(widget, (list, tuple)):
                    members = [w for w in widget if w is not None and _usable_widget(w)]
                    if members:
                        rows.append(self._expand_members(members))
                    continue
                if widget is None or not widget.isVisible():
                    continue
                # A declared row that is ITSELF focusable is a row of one: expanding it into its children merged the
                # whole stage panel back into a single row, and Down then left the card after the first control inside it
                # (measured 2026-12-04). Only a container that cannot take focus is expanded.
                if accepts_keyboard_focus(widget):
                    rows.append(self._expand_members([widget]))
                    continue
                members = [w for w in widget.findChildren(QWidget)
                           if accepts_keyboard_focus(w) and w.isVisible() and not is_scroll_pane(w)]
                if members:
                    rows.append(self._expand_members(members))
            if rows:
                return rows

        return self._scan_rows()

    @staticmethod
    def _sub_targets(widget: QWidget) -> list[NavSubTarget]:
        """The owner's navigable regions that are not focus stops (``nav_sub_targets()``)."""
        provider = getattr(widget, "nav_sub_targets", None)
        if not callable(provider):
            return []
        try:
            return [target for target in (provider() or []) if isinstance(target, NavSubTarget)]
        except Exception:
            return []

    def _expand_members(self, members: list[QWidget]) -> list[Any]:
        """Insert each member's sub-targets right after it in the same row.

        A control's own region (a step gutter) is named by the control, never
        found by a focus scan — that is the point of it not being a focus stop.
        Keeping it next to its owner makes Left/Right walk into it while the row
        still reads as ONE control for Up/Down and cross-row landings.
        """
        expanded: list[Any] = []
        for member in members:
            expanded.append(member)
            if isinstance(member, QWidget):
                expanded.extend(
                    target for target in self._sub_targets(member) if target.is_usable()
                )
        return expanded

    def _scan_rows(self) -> list[list[Any]]:
        """Always a fresh scan: dialogs and help hubs rebuild their content
        between key presses, so a cached row could hold a deleted widget or
        miss new ones. ``group_visual_rows`` drops dead widgets, orders rows by
        y and x-sorts inside a row.
        """
        try:
            candidates = [
                w
                for w in self._owner.findChildren(QWidget)
                if shiboken6.isValid(w)  # type: ignore[attr-defined]
                and accepts_keyboard_focus(w)
                and w is not self._owner
                and not is_scroll_pane(w)
            ]
        except Exception:
            return []
        return [self._expand_members(row) for row in group_visual_rows(candidates)]

    @staticmethod
    def _row_index(rows: list[list[Any]], widget: QWidget) -> int | None:
        for idx, row in enumerate(rows):
            if widget in row:
                return idx
        return None

    def owns(self, widget: QWidget) -> bool:
        """The owner, everything inside it, and the containers it lives in.

        The ancestor half is deliberate: focus regularly rests on the dialog
        window (or an intermediate page/central widget) rather than on a
        control, and without claiming it ``NavigationManager`` dropped every
        arrow key for a dialog that registered only an auto section. Siblings
        (a flyout, another page) are not claimed — only widgets *containing*
        the owner.
        """
        try:
            if widget is self._owner or self._owner.isAncestorOf(widget):
                return True
            return widget.isAncestorOf(self._owner)
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Section protocol
    # ------------------------------------------------------------------

    def navigate(self, key: int, widget: QWidget) -> bool:
        from sli_ui_toolkit.ui.managers.nav_graph import focus_reason as _nav_focus_reason

        reason = _nav_focus_reason()
        rows = self._visual_rows()
        row_index = self._row_index(rows, widget)
        if row_index is None:
            # Focus is on the owner, on a container the owner lives in, or on a
            # non-row descendant: the first arrow ENTERS the rows instead of
            # being dropped (the "dialog arrow walk does nothing at all").
            return self._bootstrap(key)
        if key in _ARROW_KEYS and sub_target_handles_key(widget, key):
            return True
        if nav_debug_enabled():
            items = rows[row_index]
            col = items.index(widget) if widget in items else -1
            nav_debug(
                "[nav-%s] navigate key=%s widget=%s row_idx=%d/%d col_idx=%d/%d",
                self._tag, _key_name(key), widget_label(widget), row_index, len(rows), col, len(items),
            )
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            # Give the focused widget itself first refusal — a spinner-like
            # control may want Up/Down to step its own value. Same
            # trial-dispatch the row section uses.
            if ToolbarRowsSection._widget_handles(key, widget):
                return True
        if key == Qt.Key.Key_Down:
            from sli_ui_toolkit.managers import NavigationManager

            extension = NavigationManager.get_instance().extension_for(widget, "below")
            if extension is not None and hasattr(extension, "focus_first_child"):
                if extension.focus_first_child():
                    return True
            if row_index < len(rows) - 1:
                _deactivate_sub_target(rows[row_index], widget)
                return self._focus_near_in_row(rows[row_index + 1], widget, reason)
            if self._yield_at_edges:
                if nav_debug_enabled():
                    nav_debug(
                        "[nav-%s] at bottom row_idx=%s/%s key=Down — yield to parent slot",
                        self._tag, row_index, len(rows),
                    )
                return False
            if nav_debug_enabled():
                nav_debug(
                    "[nav-%s] at bottom row_idx=%s/%s key=Down — nowhere to scroll down (consumed)",
                    self._tag, row_index, len(rows),
                )
            # Bottom row — consume so the manager does not re-deliver.
            return True
        if key == Qt.Key.Key_Up:
            from sli_ui_toolkit.managers import NavigationManager as _NMUp

            ext_up = _NMUp.get_instance().extension_for(widget, "above")
            if ext_up is not None and hasattr(ext_up, "focus_first_child"):
                if ext_up.focus_first_child():
                    return True
            if row_index > 0:
                _deactivate_sub_target(rows[row_index], widget)
                return self._focus_near_in_row(rows[row_index - 1], widget, reason)
            if self._tag == "help-sidebar" or self._yield_at_edges:
                # Help search+list column: Up at its top yields so the manager
                # hands off to the bar above it. A nested section yields for
                # the same reason (its parent resumes the row walk).
                if nav_debug_enabled():
                    nav_debug(
                        "[nav-%s] at top row_idx=%s/%s key=Up — yield to previous section",
                        self._tag, row_index, len(rows),
                    )
                return False
            if nav_debug_enabled():
                nav_debug(
                    "[nav-auto] at top row_idx=%s/%s key=Up — nowhere to scroll up (consumed)",
                    row_index, len(rows),
                )
            return True
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            from sli_ui_toolkit.managers import NavigationManager as _NMLR

            side = "left" if key == Qt.Key.Key_Left else "right"
            ext_lr = _NMLR.get_instance().extension_for(widget, side)
            if ext_lr is not None and hasattr(ext_lr, "focus_first_child"):
                if ext_lr.focus_first_child():
                    return True
            # Value-stepping controls (slider/spinbox/scroll pill) handle
            # Left/Right themselves; a text field does too EXCEPT at the caret
            # edge, where it must yield so the row can be exited.
            if ToolbarRowsSection._widget_handles(key, widget):
                if not ToolbarRowsSection._caret_at_boundary(key, widget):
                    return True
            row = rows[row_index]
            cur = _row_member_index(row, widget)
            if cur is None:
                return False
            step = 1 if key == Qt.Key.Key_Right else -1
            nxt = cur + step
            if 0 <= nxt < len(row):
                member = row[nxt]
                if isinstance(member, NavSubTarget):
                    # The region is INSIDE the focused control: activate it and
                    # keep Qt focus on the owner, so the row stays one stop.
                    if member.focus(reason):
                        return True
                else:
                    _clear_sub_target_at(row, cur)
                    member.setFocus(reason)
                    _ensure_visible(member)
                    return True
            _clear_sub_target_at(row, cur)
            if key == Qt.Key.Key_Left and self._on_exit_left is not None:
                return self._invoke_exit(self._on_exit_left, reason)
            if key == Qt.Key.Key_Right and self._on_exit_right is not None:
                return self._invoke_exit(self._on_exit_right, reason)
            # Row edge: consume rather than wrap into an adjacent row — Up/Down
            # already own row transitions.
            return True
        return False

    def _bootstrap(self, key: int) -> bool:
        """First arrow while focus is not on a row: enter the rows."""
        from sli_ui_toolkit.ui.managers.nav_graph import focus_reason as _nav_focus_reason

        reason = _nav_focus_reason()
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Right):
            return self.focus_first(reason=reason)
        if key == Qt.Key.Key_Up:
            return self.focus_last(reason=reason)
        if key == Qt.Key.Key_Left and self._on_exit_left is not None:
            return self._invoke_exit(self._on_exit_left, reason)
        return False

    def focus_first(self, ref_x: float | None = None, *, reason: Qt.FocusReason) -> bool:
        rows = self._visual_rows()
        if not rows:
            return False
        return self._focus_in_row(rows[0], ref_x, reason)

    def focus_last(self, ref_x: float | None = None, *, reason: Qt.FocusReason) -> bool:
        rows = self._visual_rows()
        if not rows:
            return False
        return self._focus_in_row(rows[-1], ref_x, reason)

    def focus_nearest(self, pos, *, reason: Qt.FocusReason) -> bool:
        """Land on the row nearest *pos*'s y, then the widget nearest its x.

        A click can land on any row (not just the first/last like
        ``focus_first``/``focus_last``), so a click-driven re-anchor needs the
        row nearest the click's y. Returns ``True`` when focus was set.
        """
        rows = self._visual_rows()
        if not rows:
            return False
        row = min(rows, key=lambda r: abs(self._row_center_y(r) - pos.y()))
        return self._focus_in_row(row, pos.x(), reason)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _focus_in_row(self, row: list[Any], ref_x: float | None, reason: Qt.FocusReason) -> bool:
        # Cross-row / click landings ignore sub-targets: a vertical move enters
        # the row at its CONTROL, never inside a region that Left/Right reaches.
        row = [
            w
            for w in row
            if isinstance(w, QWidget)
            and shiboken6.isValid(w)  # type: ignore[attr-defined]
            and w.isVisible()
            and w.isEnabled()
        ]
        if not row:
            return False
        if ref_x is None:
            target = row[0]
        else:
            target = min(row, key=lambda w: abs(self._center_x(w) - ref_x))
        target.setFocus(reason)
        _ensure_visible(target)
        return True

    def _focus_near_in_row(self, row: list[Any], reference: QWidget, reason: Qt.FocusReason) -> bool:
        """Land on the row member horizontally closest to *reference*.

        The standard 2D directional-navigation rule (tvOS Focus Engine,
        Windows XYFocus, W3C CSS Spatial Navigation): Down/Up focuses the
        nearest candidate in that direction instead of a fixed index, so focus
        stays roughly under/above where the user was.
        """
        return self._focus_in_row(row, self._center_x(reference), reason)

    @staticmethod
    def _center_x(widget: QWidget) -> float:
        try:
            return float(widget.mapToGlobal(widget.rect().center()).x())
        except Exception:
            return 0.0

    @staticmethod
    def _row_center_y(row: list[Any]) -> float:
        if not row:
            return 0.0
        try:
            return float(row[0].mapToGlobal(row[0].rect().center()).y())
        except Exception:
            return 0.0

    @staticmethod
    def _invoke_exit(callback: Callable[..., bool], reason: Qt.FocusReason) -> bool:
        """Call a host exit callback, tolerating either call convention."""
        try:
            return bool(callback(reason=reason))
        except TypeError:
            try:
                return bool(callback())
            except TypeError:
                return True

    @property
    def extra_keys(self) -> frozenset[int]:
        return frozenset({Qt.Key.Key_Left, Qt.Key.Key_Right})


__all__ = ["AutoNavigationSection", "IconListNavSection", "NavSubTarget", "ToolbarRowsSection"]
