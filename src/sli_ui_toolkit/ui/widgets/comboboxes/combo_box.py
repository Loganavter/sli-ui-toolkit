from __future__ import annotations

from sli_ui_toolkit.ui.inspector.spec import InspectSpec, SpecField  # noqa: E402

import time
from typing import TYPE_CHECKING, Any, ClassVar

from PySide6.QtCore import (
    QEvent,
    QPoint,
    QRect,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QFontMetrics, QMouseEvent
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QBoxLayout,
    QWidget,
)

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import measure_text_width, paint_font
from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import overlay_scrollbar_max_inset
from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_FONT, AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.buttons import Button
from sli_ui_toolkit.ui.widgets.buttons.layers import FocusLayer, RippleLayer
from sli_ui_toolkit.ui.widgets.comboboxes._layers import (
    _ComboFieldBgLayer,
    _ComboFieldContentLayer,
)
from sli_ui_toolkit.ui.widgets.comboboxes._models import _ComboItem
from sli_ui_toolkit.ui.widgets.comboboxes._overlay import (
    _DropdownOverlay,
    apply_elided_tooltip,
)
from sli_ui_toolkit.ui.widgets.comboboxes._search import (
    match_score,
    match_score_normalized,
    normalize_for_search,
    visible_indices_normalized,
)
from sli_ui_toolkit.ui.widgets.helpers.overlay_geometry import field_row_offset


class ComboBox(Button):
    """Custom-painted combo box.

    Height contract: the field owns its scaled ``BASE_HEIGHT``. A host may grow
    the field taller by freeing and resizing it, but the size setters clamp
    any request below ``scaled_px(BASE_HEIGHT)`` and ``ensure_design_height()``
    re-asserts the design height after a host constraint pass. Do not pin the
    combo's maximum height below its scaled design height.

    Width mode: ``fit_width=True`` / ``setFitWidth(True)`` (alias
    ``cap_to_row``) caps the field at ``min(row room, enclosing
    QAbstractScrollArea viewport room)`` and re-evaluates on
    Resize/Show/LayoutRequest of the row and pane. Off by default, with
    native geometry untouched.
    """

    inspect_spec: ClassVar[InspectSpec]
    widget_descriptor: ClassVar["WidgetDescriptor"]

    currentIndexChanged = Signal(int)
    currentTextChanged = Signal(str)
    #: Emitted whenever the item list (texts or membership) changes. Hosts that size the field
    #: from `sizeHint()` (RVE's `cap_combo_to_row`) listen so a list filled after construction
    #: re-caps immediately instead of waiting for a layout pass.
    itemsChanged = Signal()

    BASE_HEIGHT = 33
    RADIUS = 6
    #: Stroke width of the field's plate border, DESIGN px (unscaled, like the
    #: paint path's own pen). The plate box (``field_rect``) is NOT shrunk by
    #: it: the stroke is centred on the box's edge, so the hairline lives
    #: inside the field. One constant feeds the pen and the crispness inset so
    #: the drawn edge and the placed popup cannot drift apart.
    FIELD_BORDER_WIDTH = 1.0
    ITEM_VERTICAL_PADDING = 12
    TEXT_HORIZONTAL_PADDING = 12
    #: Right-hand chevron area, DESIGN px. The field's width hint is the longest item + left
    #: padding + this area (no fixed pixel floor), and the painted label stops at the area's left
    #: edge so the chevron never overlaps the last glyph.
    ARROW_AREA = 24

    # Keyboard typeahead window (typing_mode="jump"): keys typed within this
    # interval extend the query; a longer pause starts a new one.
    TYPEAHEAD_TIMEOUT_MS = 900

    def __init__(
        self,
        parent=None,
        *,
        wheel_requires_focus: bool = False,
        typing_mode: str = "jump",
        fit_width: bool = False,
        cap_to_row: bool = False,
    ):
        # Validate before any QWidget work: a bad mode must not leave a
        # half-constructed widget on the appearance bus (its live-scale
        # callback would fire on an object whose fields were never set).
        typing_mode = self._normalize_typing_mode(typing_mode)
        super().__init__(
            text="",
            size=(0, self.BASE_HEIGHT),
            corner_radius=self.RADIUS,
            wheel_requires_focus=wheel_requires_focus,
            layers=[
                _ComboFieldBgLayer(),
                RippleLayer(),
                _ComboFieldContentLayer(),
                FocusLayer(),
            ],
            parent=parent,
        )
        self._theme = ThemeManager.get_instance()
        self._items: list[_ComboItem] = []
        self._current_index = -1
        # While expanded, optional scroll/center target that does not change
        # ``currentIndex`` (Find Action "show me this option" without applying).
        self._dropdown_focus_index: int | None = None
        #: The chevron is the field's affordance, and a host may want it to say "not driving this value any
        #: more": the app dims it when the user hand-edits a command the combo used to build (RVE, 2026-12-10).
        self._chevron_muted = False
        self._expanded = False
        self._max_visible_items = 12
        self._minimum_contents_length = 0
        self._maximum_contents_length = 0
        self._scroll_offset = 0
        self._overlay: _DropdownOverlay | None = None
        self._overlay_parent: QWidget | None = None
        self._search_enabled = True
        self._search_text = ""
        # Typing policy: "jump" (default) is file-manager typeahead — the list
        # keeps every row and the highlight walks to the first match; "filter"
        # is the legacy mode that narrows visible rows and applies the first
        # match immediately. See setTypingMode.
        self._typing_mode = typing_mode
        # Typeahead buffer + its expiry (time.monotonic) and the row the
        # buffer currently points at. The row is HELD in
        # ``_dropdown_focus_index`` (highlight/scroll only) and committed by
        # Enter or a click — never by the keystroke itself.
        self._typeahead_text = ""
        self._typeahead_deadline = 0.0
        self._typing_focus = False
        self._visible_indices_cache: list[int] = []
        self._visible_positions_cache: dict[int, int] = {}
        self._visible_cache_dirty = True
        # Focus context of the dropdown's open/close cycle (see
        # _DropdownOverlay.show_for_owner / _restore_focus_policies):
        # - ``_focus_before_grant``: the widget that held focus immediately
        #   before this field received it. Needed because Qt's own click-focus
        #   policy focuses the field from a real window-level press BEFORE
        #   mousePressEvent runs, so by the time the list opens "the field has
        #   focus" can be the opening click rather than a deliberate focus.
        # - ``_list_driven_by_keyboard``: a key reached this widget while the
        #   list was open, so a close driven by Enter/Space/Escape must keep
        #   the field focused even if the list was opened by the pointer.
        self._focus_before_grant: QWidget | None = None
        self._list_driven_by_keyboard = False
        app = QApplication.instance()
        if isinstance(app, QApplication):
            # Only records grants TO this field; focus moves elsewhere are
            # ignored, so the record survives the row click that commits.
            app.focusChanged.connect(self._on_app_focus_changed)

        # Press-and-release selection: a press on the field (or a row) arms
        # the gesture and the release commits the row under the pointer. The
        # field holds the implicit mouse grab for the whole gesture, so the
        # pointer's own travel arrives HERE, not at the rows — the row under it
        # is derived from real geometry (``_row_index_at_global``), never by
        # moving the cursor (Wayland forbids that: owner request 2026-11-24).
        self._pointer_select_armed = False
        self._pointer_select_index = -1
        # True when the gesture began on the field. The popup parks the
        # anchored row over the field, so a release back over the field must
        # not count as "released over a row" — it is the opening click.
        self._pointer_select_from_field = False
        # A press on the field already opened/closed the list; ``clicked`` on
        # the release is the same click, so ``_on_field_clicked`` must not
        # toggle a second time (the signal itself still reaches the host).
        self._press_toggled = False

        self._fit_width_enabled = False
        self._fit_width_watched: list[QWidget] = []
        self._fit_width_timer: QTimer | None = None
        self._fit_width_applying = False
        self._fit_width_saved_min_width: int | None = None
        self._fit_width_saved_max_width: int | None = None

        # A canonical combo layer owns the open list's arrow/Escape routing.
        self._combo_navigation_layer: Any = None
        self._combo_layer_closing = False
        # True while _cancel_dropdown is hiding the overlay; the Hide event
        # must not re-enter hideDropdown() and clear _index_before_open before
        # the pre-open index has been restored.
        self._cancelling_dropdown = False
        # The value the field showed when the current open dropdown cycle began; Escape restores it so a
        # walked selection is cancelled rather than committed.
        self._index_before_open = -1
        self.clicked.connect(self._on_field_clicked)
        connect_ui_metrics(
            self, self.on_scale_changed, axes=frozenset({AXIS_FONT, AXIS_SCALE})
        )
        if fit_width or cap_to_row:
            self.setFitWidth(True)
        self._sync_field_tooltip()

    # -------- design-height contract --------

    def _design_height_px(self) -> int:
        return scaled_px(self.BASE_HEIGHT)

    def ensure_design_height(self) -> None:
        """Re-assert the combo's scaled design height.

        A host that grew the field taller may call this to return it to
        ``scaled_px(BASE_HEIGHT)``; after any host maximum-size pass it is a
        no-op because the setters already clamp values below the design
        height. Hosts must never pin the maximum height below that value.
        """
        height = self._design_height_px()
        self._design_fixed_size = (0, self.BASE_HEIGHT)
        self._design_min_height = None
        self.setFixedHeight(height)
        if self.height() != height:
            QWidget.resize(self, self.width(), height)
        self.updateGeometry()

    def setMinimumHeight(self, height: int) -> None:  # noqa: N802 - QWidget name
        super().setMinimumHeight(max(int(height), self._design_height_px()))

    def setMaximumHeight(self, height: int) -> None:  # noqa: N802 - QWidget name
        super().setMaximumHeight(max(int(height), self._design_height_px()))

    def setFixedHeight(self, height: int) -> None:  # noqa: N802 - QWidget name
        super().setFixedHeight(max(int(height), self._design_height_px()))

    def setMinimumSize(self, *args: Any) -> None:  # noqa: N802 - QWidget name
        if len(args) == 1 and isinstance(args[0], QSize):
            width, height = args[0].width(), args[0].height()
        elif len(args) == 2:
            width, height = args
        else:
            super().setMinimumSize(*args)
            return
        super().setMinimumSize(width, max(int(height), self._design_height_px()))

    def setMaximumSize(self, *args: Any) -> None:  # noqa: N802 - QWidget name
        if len(args) == 1 and isinstance(args[0], QSize):
            width, height = args[0].width(), args[0].height()
        elif len(args) == 2:
            width, height = args
        else:
            super().setMaximumSize(*args)
            return
        super().setMaximumSize(width, max(int(height), self._design_height_px()))

    def setFixedSize(self, *args: Any) -> None:  # noqa: N802 - QWidget name
        if len(args) == 1 and isinstance(args[0], QSize):
            width, height = args[0].width(), args[0].height()
        elif len(args) == 2:
            width, height = args
        else:
            super().setFixedSize(*args)
            return
        super().setFixedSize(width, max(int(height), self._design_height_px()))

    def resize(self, *args: Any) -> None:
        if len(args) == 1 and isinstance(args[0], QSize):
            width, height = args[0].width(), args[0].height()
        elif len(args) == 2:
            width, height = args
        else:
            super().resize(*args)
            return
        super().resize(width, max(int(height), self._design_height_px()))

    def setGeometry(self, *args: Any) -> None:  # noqa: N802 - QWidget name
        if len(args) == 1 and isinstance(args[0], QRect):
            rect = args[0]
            super().setGeometry(
                QRect(
                    rect.x(),
                    rect.y(),
                    rect.width(),
                    max(rect.height(), self._design_height_px()),
                )
            )
        elif len(args) == 4:
            super().setGeometry(
                args[0],
                args[1],
                args[2],
                max(int(args[3]), self._design_height_px()),
            )
        else:
            super().setGeometry(*args)

    # -------- fit-to-row / cap-to-pane width mode --------

    def fitWidth(self) -> bool:
        """Whether the field follows row/pane room by capping its width."""
        return bool(getattr(self, "_fit_width_enabled", False))

    def setFitWidth(self, enabled: bool) -> None:  # noqa: N802 - public Qt-style name
        enabled = bool(enabled)
        if enabled == self.fitWidth():
            return
        self._fit_width_enabled = enabled
        if enabled:
            self._fit_width_saved_min_width = self.minimumWidth()
            self._fit_width_saved_max_width = self.maximumWidth()
            self._watch_fit_width_ancestors()
            self.updateGeometry()
            self._schedule_fit_width()
            return
        timer = getattr(self, "_fit_width_timer", None)
        if timer is not None:
            timer.stop()
        self._watch_fit_width_ancestors()
        saved_min = self._fit_width_saved_min_width
        saved_max = self._fit_width_saved_max_width
        self._fit_width_saved_min_width = None
        self._fit_width_saved_max_width = None
        if saved_max is not None:
            QWidget.setMaximumWidth(self, saved_max)
        if saved_min is not None:
            QWidget.setMinimumWidth(self, saved_min)
        self.updateGeometry()

    def set_fit_width(self, enabled: bool) -> None:
        self.setFitWidth(enabled)

    def fit_width(self) -> bool:
        return self.fitWidth()

    def capToRow(self) -> bool:
        return self.fitWidth()

    def setCapToRow(self, enabled: bool) -> None:
        self.setFitWidth(enabled)

    def cap_to_row(self) -> bool:
        return self.fitWidth()

    def set_cap_to_row(self, enabled: bool) -> None:
        self.setFitWidth(enabled)

    def _watch_fit_width_ancestors(self) -> None:
        old = set(getattr(self, "_fit_width_watched", ()))
        if not self._fit_width_enabled:
            targets: set[QWidget] = set()
        else:
            targets = set()
            widget: QWidget | None = self
            while widget is not None and widget not in targets:
                targets.add(widget)
                if isinstance(widget, QAbstractScrollArea):
                    try:
                        viewport = widget.viewport()
                    except (RuntimeError, TypeError):
                        viewport = None
                    if viewport is not None:
                        targets.add(viewport)
                try:
                    widget = widget.parentWidget()
                except (RuntimeError, TypeError):
                    widget = None
        for watched in old - targets:
            try:
                watched.removeEventFilter(self)
            except (RuntimeError, TypeError):
                pass
        for watched in targets - old:
            try:
                watched.installEventFilter(self)
            except (RuntimeError, TypeError):
                pass
        self._fit_width_watched = list(targets)

    def _schedule_fit_width(self) -> None:
        if not self.fitWidth():
            return
        # A cell can be enabled before its row/page is parented into the
        # scroll area (constructor-time mode), so refresh the watched ancestor
        # chain on every evaluation instead of trusting the initial one.
        self._watch_fit_width_ancestors()
        self._apply_fit_width()
        timer = getattr(self, "_fit_width_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._apply_fit_width)
            self._fit_width_timer = timer
        if not timer.isActive():
            timer.start(0)

    def _enclosing_scroll_area(self) -> QAbstractScrollArea | None:
        widget = self.parentWidget()
        while widget is not None:
            if isinstance(widget, QAbstractScrollArea):
                return widget
            widget = widget.parentWidget()
        return None

    def _row_room_width(self) -> int | None:
        parent = self.parentWidget()
        if parent is None:
            return None
        layout = parent.layout()
        if layout is None:
            room = parent.width() - max(0, self.x())
            return room if room > 0 else None
        margins = layout.contentsMargins()
        left = margins.left() if margins is not None else 0
        right = margins.right() if margins is not None else 0
        available = parent.width() - left - right
        if available <= 0:
            return None
        horizontal = True
        if isinstance(layout, QBoxLayout):
            horizontal = layout.direction() in (
                QBoxLayout.Direction.LeftToRight,
                QBoxLayout.Direction.RightToLeft,
            )
        if not horizontal:
            return available
        reserved = 0
        item_count = 0
        for index in range(layout.count()):
            item = layout.itemAt(index)
            if item is None:
                continue
            widget = item.widget()
            if widget is self:
                item_count += 1
                continue
            if widget is not None:
                if not widget.isVisibleTo(parent):
                    continue
                reserved += max(0, item.sizeHint().width())
                item_count += 1
                continue
            hint = item.sizeHint()
            if hint.width() > 0:
                reserved += hint.width()
                item_count += 1
        if item_count > 1:
            try:
                reserved += layout.spacing() * (item_count - 1)
            except (RuntimeError, TypeError):
                pass
        room = available - reserved
        return room if room > 0 else None

    def _pane_room_width(self) -> int | None:
        scroll = self._enclosing_scroll_area()
        if scroll is None:
            return None
        try:
            viewport = scroll.viewport()
        except (RuntimeError, TypeError):
            viewport = None
        if viewport is None:
            return None
        pane_width = viewport.width()
        if pane_width <= 0:
            return None
        # Anchor on the row, not the combo's own current position: a layout
        # that centres the field inside a wider row would otherwise feed the
        # shrink back into the left offset and ratchet the field narrower.
        parent = self.parentWidget()
        anchor = parent if parent is not None else self
        try:
            left = anchor.mapTo(viewport, QPoint(0, 0)).x()
        except (RuntimeError, TypeError):
            left = 0
        room = pane_width - max(0, left)
        return room if room > 0 else pane_width

    def _fit_width_cap(self) -> int | None:
        rooms = [
            room
            for room in (self._row_room_width(), self._pane_room_width())
            if room is not None and room > 0
        ]
        return min(rooms) if rooms else None

    def _apply_fit_width(self) -> None:
        if not self.fitWidth() or self._fit_width_applying:
            return
        cap = self._fit_width_cap()
        if cap is None:
            return
        self._fit_width_applying = True
        try:
            changed = False
            if self.minimumWidth() > cap:
                QWidget.setMinimumWidth(self, 0)
                changed = True
            if self.maximumWidth() != cap:
                QWidget.setMaximumWidth(self, cap)
                changed = True
            if self.width() > cap:
                QWidget.resize(self, cap, self.height())
                changed = True
            if changed:
                self.updateGeometry()
        finally:
            self._fit_width_applying = False

    def on_scale_changed(self, *_args: object) -> None:
        # ``Button.on_scale_changed`` re-derives from the live ``UiScale`` and
        # reads no payload; the bus hands the merged axes frozenset, so the
        # factor forwarded below is a no-op.
        super().on_scale_changed(1.0)
        self.updateGeometry()
        # Row height follows the trigger's live field height (and its font
        # floor), so an open list must re-derive its card height/rows instead
        # of leaving a stale popup behind a resized button.
        self._refresh_open_overlay()
        self._sync_field_tooltip()
        if self.fitWidth():
            self._schedule_fit_width()
        self.update()

    def _item_height(self) -> int:
        """The dropdown row's pitch: the TRIGGER's live drawn field height.

        The button is the single source of height. Its own row box
        (``field_row_rect``) and every pooled dropdown row
        (``RowPool.rebind(row_height=...)``) read this one number, so a row
        continues the button instead of sitting on top of it like a separate
        surface (owner report 2026-12-01: a 26 px hover band under a 31 px
        trigger, 2 px missing above and 3 px below).

        A font that does not fit the trigger still raises the row. There is
        deliberately no standalone fixed floor that could disagree with the
        button the row is supposed to continue.
        """
        return max(
            self.field_rect().height(),
            QFontMetrics(paint_font(self)).height()
            + scaled_px(self.ITEM_VERTICAL_PADDING),
        )

    def _typing_query_text(self) -> str:
        """The query the user is currently typing, whichever mode produced it.

        Both typing policies share the field's ``"<query> -> <value>"``
        painted line: a filter narrows the rows, a jump only walks the
        highlight, but the field must show what was typed either way (in jump
        mode the value itself does not move until Enter).
        """
        if self._typing_mode == "jump":
            return self._typeahead_text
        return self._search_text

    def _field_display_text(self) -> str:
        """Exactly what ``_ComboFieldContentLayer`` paints in the field."""
        current_text = self.currentText()
        if not current_text:
            return ""
        query = self._typing_query_text()
        if query and self._expanded:
            return f"{query} -> {current_text}"
        return current_text

    def _sync_field_tooltip(self) -> None:
        """Field tooltip = the full painted value while the label elides.

        Same font and text rect as ``_ComboFieldContentLayer.draw``. Every
        path that can change the painted string or the field width calls
        this explicitly: the field commits its own text through these public
        mutators, and deciding a tooltip from inside a paint layer would make
        painting mutate widget state.
        """
        apply_elided_tooltip(
            self,
            self._field_display_text(),
            max(0, self.field_row_rect().width() - scaled_px(self.TEXT_HORIZONTAL_PADDING)
                - scaled_px(self.ARROW_AREA)),
        )

    @property
    def _typing_focus_index(self) -> int:
        """Row the typeahead buffer points at, or -1 when typing focus is off.

        Unlike ``currentIndex`` this is highlight-only state: the dropdown row
        is scrolled to and ringed, while the field value and
        ``currentIndexChanged`` stay untouched until Enter/click commits it.
        """
        if not self._typing_focus:
            return -1
        index = self._dropdown_focus_index
        return index if index is not None else -1

    @property
    def _focus_row_index(self) -> int:
        """The one row drawn as "this is what a commit takes", or -1.

        Two owners share that role and never overlap: an armed press-and-release
        selection (row under the pointer) wins; otherwise the typeahead
        highlight.
        """
        if self._pointer_select_armed:
            return self._pointer_select_index
        return self._typing_focus_index

    def _invalidate_visible_cache(self) -> None:
        self._visible_cache_dirty = True
        self._visible_indices_cache = []
        self._visible_positions_cache = {}

    def _visible_items(self) -> int:
        return min(len(self._visible_indices()), self._max_visible_items)

    def _max_scroll_offset(self) -> int:
        """Largest legal ``_scroll_offset`` — rows past the visible window.

        The one formula for the list's scroll range: the popup's bar, its
        wheel handler and the item mutators all read this, so a filtered list
        is never clamped by the *total* item count (``removeItem`` used to do
        exactly that) and a list that fits reports 0, not ``count - max``
        clipped to zero by luck.
        """
        return max(0, len(self._visible_indices()) - self._visible_items())

    def _refresh_open_overlay(self) -> None:
        """Re-derive an open popup from the live row count / row height.

        Every consumer of "how tall is the list" reads ``_visible_items() *
        _item_height()``, but the popup's own geometry is a snapshot taken
        when it opened: a filter that narrows the rows (``typing_mode=
        "filter"``), an item mutation, or a font/scale change while the list
        is open otherwise leaves the card at the open-time height while the
        viewport, rows and scrollbar read the new numbers.
        """
        if self._expanded and self._overlay is not None:
            self._overlay.refresh_geometry()

    def _visible_position_for_index(self, index: int) -> int:
        self._visible_indices()
        return self._visible_positions_cache.get(index, 0)

    def _focus_or_current_index(self) -> int:
        if self._dropdown_focus_index is not None and 0 <= self._dropdown_focus_index < len(
            self._items
        ):
            return self._dropdown_focus_index
        return self._current_index

    def _ensure_index_visible(self, index: int) -> None:
        visible = self._visible_indices()
        visible_count = len(visible)
        if visible_count <= self._max_visible_items or index < 0:
            self._scroll_offset = 0
            return
        try:
            visible_position = visible.index(index)
        except ValueError:
            self._scroll_offset = 0
            return
        if visible_position < self._scroll_offset:
            self._scroll_offset = visible_position
        elif visible_position >= self._scroll_offset + self._max_visible_items:
            self._scroll_offset = visible_position - self._max_visible_items + 1

    def _ensure_current_visible(self):
        self._ensure_index_visible(self._focus_or_current_index())

    def _center_index_visible(self, index: int) -> None:
        """Open-time scroll: put ``index`` in the MIDDLE of the visible window.

        A scrollable popup is centred on the field, so the row under the field
        is the middle row of the window — ``_ensure_index_visible`` only keeps
        the row inside the window (bottom edge on an opening), which parked the
        opened list one-to-several rows off the field (owner report 2026-10-22:
        the selected model sat at the bottom / just outside the window).
        Navigation (arrows, wheel, selection changes) keeps using the
        edge-keeping primitive; only an OPEN re-centres.
        """
        visible = self._visible_indices()
        visible_count = len(visible)
        if visible_count <= self._max_visible_items or index < 0:
            self._scroll_offset = 0
            return
        try:
            position = visible.index(index)
        except ValueError:
            self._scroll_offset = 0
            return
        self._scroll_offset = max(
            0,
            min(
                position - self._max_visible_items // 2,
                visible_count - self._max_visible_items,
            ),
        )

    def _center_current_visible(self) -> None:
        self._center_index_visible(self._focus_or_current_index())

    def count(self) -> int:
        return len(self._items)

    def addItem(self, text: str, userData: Any = None):
        self._items.append(_ComboItem(str(text), userData))
        if self._current_index == -1:
            self._current_index = 0
        self._invalidate_visible_cache()
        self._refresh_open_overlay()
        self._sync_field_tooltip()
        self.updateGeometry()
        self.itemsChanged.emit()
        self.update()

    def addItems(self, texts: list[str] | tuple[str, ...]):
        for text in texts:
            self.addItem(text)
        self.updateGeometry()


    def insertItem(self, index: int, text: str, userData: Any = None):
        index = max(0, min(int(index), len(self._items)))
        self._items.insert(index, _ComboItem(str(text), userData))
        if self._current_index == -1:
            self._current_index = 0
        elif index <= self._current_index:
            self._current_index += 1
        self._invalidate_visible_cache()
        self._refresh_open_overlay()
        self._sync_field_tooltip()
        self.updateGeometry()
        self.itemsChanged.emit()
        self.update()

    def removeItem(self, index: int):
        if not (0 <= index < len(self._items)):
            return
        del self._items[index]
        if not self._items:
            # An empty list has no rows to park: close it like clear() does,
            # instead of leaving a shadow-only card open.
            self._current_index = -1
            self.hideDropdown()
        elif self._current_index >= len(self._items):
            self._current_index = len(self._items) - 1
        elif index < self._current_index:
            self._current_index -= 1
        self._invalidate_visible_cache()
        self._scroll_offset = min(self._scroll_offset, self._max_scroll_offset())
        self._refresh_open_overlay()
        self._sync_field_tooltip()
        self.updateGeometry()
        self.update()

    def clear(self):
        self.hideDropdown()
        self._items.clear()
        self._current_index = -1
        self._scroll_offset = 0
        self._search_text = ""
        self._invalidate_visible_cache()
        self._sync_field_tooltip()
        self.updateGeometry()
        self.itemsChanged.emit()
        self.update()

    def currentIndex(self) -> int:
        return self._current_index

    def chevron_muted(self) -> bool:
        """Whether the field's chevron is drawn pale (the combo no longer drives the value beside it)."""
        return self._chevron_muted

    def set_chevron_muted(self, muted: bool) -> None:
        """Draw the affordance pale without disabling the field.

        A host that lets the user overwrite a value the combo built needs to say so on the FIELD, not by greying the
        whole control: the combo still works, it simply is not the source of what is shown any more.
        """
        muted = bool(muted)
        if muted == self._chevron_muted:
            return
        self._chevron_muted = muted
        self.update()

    def currentText(self) -> str:
        if 0 <= self._current_index < len(self._items):
            return self._items[self._current_index].text
        return ""

    def currentData(self) -> Any:
        if 0 <= self._current_index < len(self._items):
            return self._items[self._current_index].data
        return None

    def items(self) -> list[tuple[str, Any]]:
        return [(item.text, item.data) for item in self._items]

    def itemText(self, index: int) -> str:
        if 0 <= index < len(self._items):
            return self._items[index].text
        return ""

    def itemData(self, index: int) -> Any:
        if 0 <= index < len(self._items):
            return self._items[index].data
        return None

    def findText(self, text: str) -> int:
        for idx, item in enumerate(self._items):
            if item.text == text:
                return idx
        return -1

    @staticmethod
    def _normalize_for_search(text: str) -> str:
        return normalize_for_search(text)

    @classmethod
    def _match_score(cls, query: str, text: str) -> int | None:
        return match_score(query, text)

    def _visible_indices(self) -> list[int]:
        if self._visible_cache_dirty:
            normalized_items = [item.normalized_text for item in self._items]
            self._visible_indices_cache = visible_indices_normalized(
                normalized_items,
                search_enabled=self._search_enabled,
                search_text=self._search_text,
            )
            self._visible_positions_cache = {
                item_index: visible_pos for visible_pos, item_index in enumerate(self._visible_indices_cache)
            }
            self._visible_cache_dirty = False
        return self._visible_indices_cache

    @staticmethod
    def _normalize_typing_mode(mode: str) -> str:
        normalized = str(mode).strip().lower()
        if normalized not in ("jump", "filter"):
            raise ValueError(
                f"unknown typing_mode {mode!r}; use 'jump' or 'filter'"
            )
        return normalized

    def typingMode(self) -> str:
        return self._typing_mode

    def setTypingMode(self, mode: str) -> None:
        """Choose how keystrokes pick a row.

        ``"jump"`` (default) — file-manager typeahead: the list is never
        filtered, keys walk a buffer-driven highlight to the first row that
        matches, and Enter/click commits it. ``"filter"`` — legacy: the visible
        rows narrow to the matches and the first match becomes ``currentIndex``
        immediately.
        """
        normalized = self._normalize_typing_mode(mode)
        if normalized == self._typing_mode:
            return
        self._typing_mode = normalized
        self._reset_typeahead()
        # A filter query cannot survive a switch in either direction: "jump"
        # never filters, and a fresh filter mode must start unfiltered.
        self.clearSearch()
        self._invalidate_visible_cache()
        if self._expanded and self._overlay is not None:
            self._ensure_current_visible()
            self._overlay.refresh_geometry()
        self.update()

    def setSearchEnabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if self._search_enabled == enabled:
            return
        self._search_enabled = enabled
        if not enabled:
            self.clearSearch()
            self._reset_typeahead()
        self._invalidate_visible_cache()
        self.update()

    def acceptsTextKeys(self) -> bool:
        """True when unmodified letter/space keys are input for this widget.

        Host keyboard routers use this duck-typed protocol to keep global
        canvas shortcuts (W/A/S/D/Q/E, Space) from swallowing typing aimed at
        the focused field — the ComboBox is a painted Button, not a
        ``QLineEdit``, so type-based text-input checks miss it. Typing is
        disabled as soon as the widget is disabled or search is turned off.
        """
        return bool(self.isEnabled() and self._search_enabled)

    def isSearchEnabled(self) -> bool:
        return self._search_enabled

    def searchText(self) -> str:
        """The active typing query (filter text, or the jump buffer)."""
        return self._typing_query_text()

    def _clear_filter_text(self) -> None:
        """Drop the filter query only (the jump buffer has its own lifetime)."""
        if not self._search_text:
            return
        self._search_text = ""
        self._invalidate_visible_cache()
        self._scroll_offset = 0
        if self._expanded and self._overlay is not None:
            self._ensure_current_visible()
            self._overlay.refresh_geometry()
        self._sync_field_tooltip()
        self.update()

    def clearSearch(self) -> None:
        """End the typing session: drop the query the user typed (either mode).

        Closing the popup is NOT a session end — ``hideDropdown`` calls
        ``_clear_filter_text`` instead — because the jump buffer is
        time-boxed, and a transient close mid-typing must not restart the
        search from one character (owner report 2026-10-22).
        """
        self._reset_typeahead()
        self._sync_field_tooltip()
        self._clear_filter_text()

    def _set_search_text(self, text: str) -> None:
        if not self._search_enabled:
            return
        new_text = str(text)
        if new_text == self._search_text:
            return
        self._search_text = new_text
        self._invalidate_visible_cache()
        visible = self._visible_indices()
        self._scroll_offset = 0
        if visible:
            self.setCurrentIndex(visible[0])
        if self._expanded and self._overlay is not None:
            self._ensure_current_visible()
            self._overlay.refresh_geometry()
        self._sync_field_tooltip()
        self.update()

    def _move_visible_selection(self, step: int) -> bool:
        visible = self._visible_indices()
        if not visible:
            return False
        try:
            current_pos = visible.index(self._current_index)
        except ValueError:
            current_pos = 0
        new_pos = max(0, min(len(visible) - 1, current_pos + step))
        self.setCurrentIndex(visible[new_pos])
        return True

    # -------- typeahead jump (typing_mode="jump") --------

    def _clear_typing_highlight(self) -> None:
        """Drop the walked-row highlight, keep the query buffer.

        Closing the popup is not the end of a typing session: the query is
        time-boxed (``TYPEAHEAD_TIMEOUT_MS``), so a transient close — e.g. the
        flyout manager dismissing this dropdown because another flyout was
        shown, or the focus restoration of that flyout — must not restart the
        search from a single character (owner report 2026-10-22: "one letter
        works, then it stops searching"; the reveal-overlay left open by
        settings navigation dismissed the dropdown between keystrokes).
        """
        if self._typing_focus:
            self._typing_focus = False
            self._dropdown_focus_index = None
            if self._expanded and self._overlay is not None:
                self._overlay.update()

    def _reset_typeahead(self) -> None:
        """End the typing session: query, deadline and highlight."""
        self._typeahead_text = ""
        self._typeahead_deadline = 0.0
        self._clear_typing_highlight()

    def _set_typing_focus(self, index: int) -> None:
        self._typing_focus = True
        self._dropdown_focus_index = index
        self._ensure_index_visible(index)
        if self._expanded and self._overlay is not None:
            self._overlay._sync_scrollbar()
            self._overlay.update()
        self.update()

    def _step_typing_focus(self, step: int) -> bool:
        current = self._typing_focus_index
        visible = self._visible_indices()
        if current < 0 or not visible:
            return False
        try:
            pos = visible.index(current)
        except ValueError:
            pos = 0
        new_pos = max(0, min(len(visible) - 1, pos + step))
        self._set_typing_focus(visible[new_pos])
        return True

    def _typeahead_index(self, query: str, *, cycle: bool) -> int | None:
        """First row matching ``query`` in list order, walking from the anchor.

        ``cycle=True`` (a fresh query) starts one row past the anchor, so
        pressing the same key again advances to the next match like a file
        manager. An extension of the current query starts AT the anchor: the
        row already highlighted must be able to stay put while the query grows.
        Both variants wrap, so "any match" never depends on where the list
        happens to be scrolled.
        """
        norm_query = normalize_for_search(query)
        count = len(self._items)
        if not norm_query or count == 0:
            return None
        anchor = self._typing_focus_index
        if anchor < 0:
            anchor = self._current_index
        anchor = max(0, min(count - 1, anchor))
        start = (anchor + 1) % count if cycle else anchor
        for step in range(count):
            index = (start + step) % count
            if match_score_normalized(norm_query, self._items[index].normalized_text) is not None:
                return index
        return None

    def _handle_typeahead_text(self, text: str) -> bool:
        if not text:
            return False
        now = time.monotonic()
        fresh = not self._typeahead_text or now > self._typeahead_deadline
        self._typeahead_text = text if fresh else self._typeahead_text + text
        self._typeahead_deadline = now + self.TYPEAHEAD_TIMEOUT_MS / 1000.0
        index = self._typeahead_index(self._typeahead_text, cycle=fresh)
        if index is not None:
            self._set_typing_focus(index)
        else:
            # No match still changes the painted query line.
            self.update()
        self._sync_field_tooltip()
        return True

    def _handle_typeahead_backspace(self) -> bool:
        if not self._typeahead_text:
            return False
        now = time.monotonic()
        if now > self._typeahead_deadline:
            self._reset_typeahead()
            return False
        self._typeahead_text = self._typeahead_text[:-1]
        self._typeahead_deadline = now + self.TYPEAHEAD_TIMEOUT_MS / 1000.0
        if not self._typeahead_text:
            self._typing_focus = False
            self._dropdown_focus_index = None
            if self._expanded and self._overlay is not None:
                self._overlay.update()
            self.update()
            self._sync_field_tooltip()
            return True
        index = self._typeahead_index(self._typeahead_text, cycle=False)
        if index is not None:
            self._set_typing_focus(index)
        else:
            self.update()
        self._sync_field_tooltip()
        return True

    def findData(self, data: Any) -> int:
        for idx, item in enumerate(self._items):
            if item.data == data:
                return idx
        return -1

    def setItemText(self, index: int, text: str):
        if not (0 <= index < len(self._items)):
            return
        self._items[index].text = str(text)
        self._items[index].normalized_text = normalize_for_search(text)
        self._invalidate_visible_cache()
        self._sync_field_tooltip()
        # The width hint is the widest ITEM, so filling an empty item with text must re-ask for geometry: a host that
        # adds empty items and fills them from its retranslate() (the Designer's own pattern) otherwise keeps the width
        # of the empty field - measured 100 px where the stock combo was 145, eliding "sudo_scene_detect".
        self.updateGeometry()
        self.itemsChanged.emit()
        self.update()

    def setItemData(self, index: int, data: Any):
        if not (0 <= index < len(self._items)):
            return
        self._items[index].data = data

    def setCurrentData(self, data: Any):
        idx = self.findData(data)
        if idx >= 0:
            self.setCurrentIndex(idx)

    def setCurrentText(self, text: str):
        idx = self.findText(text)
        if idx >= 0:
            self.setCurrentIndex(idx)

    def setCurrentIndex(self, index: int):
        if not (0 <= index < len(self._items)) or index == self._current_index:
            return
        self._current_index = index
        self._ensure_current_visible()
        self._sync_field_tooltip()
        self.update()
        if self._expanded and self._overlay is not None:
            self._overlay._sync_scrollbar()
            self._overlay.update()
        if not self.signalsBlocked():
            self.currentIndexChanged.emit(index)
            self.currentTextChanged.emit(self.currentText())

    def setMaxVisibleItems(self, count: int):
        self._max_visible_items = max(1, int(count))
        if self._expanded and self._overlay is not None:
            self._overlay.show_for_owner()

    def maxVisibleItems(self) -> int:
        return self._max_visible_items

    def setMinimumContentsLength(self, count: int):
        self._minimum_contents_length = max(0, int(count))
        self.updateGeometry()

    def setMaximumContentsLength(self, count: int):
        """Cap the width hint at what the first ``count`` characters of the widest item need.

        ``0`` disables the cap. Items keep their full text and longer values elide with the field
        tooltip still carrying the complete string; shorter lists stay narrower than the cap.
        """
        self._maximum_contents_length = max(0, int(count))
        self.updateGeometry()

    def setSizeAdjustPolicy(self, _policy):
        pass

    def _content_width_hint(self) -> int:
        """Widest item, measured exactly as ``_ComboFieldContentLayer`` paints it.

        Same font (``paint_font``: design size × UiScale), the same left padding and right
        arrow area the paint layer uses, and a width that survives Qt's own elider. A raw
        ``horizontalAdvance`` is what bit the host (2026-11-22): the hint landed on
        ``text + padding``, the painted text rect was narrower, and ``QFontMetrics.elidedText``
        still elides at a limit equal to the advance — "sudo_scene_detect" (advance 106, hint 130,
        measured at scale 1.0) painted as "sudo_scene_dete…". ``measure_text_width`` carries the
        glyph-fudge that makes an exactly-fitting string stay unelided.

        There is no fixed pixel floor: a short list ("mkv", "mp4") gets a short field and the
        longest item decides the width, like the toolkit's text buttons. ``setMaximumContentsLength(n)``
        caps that contribution at the first ``n`` characters of each item. The arrow area is part
        of the content width, so a long item never runs under the chevron. When the dropdown
        will show its overlay scrollbar, the field reserves the scrollbar inset too: the card
        takes the field's width and the rows lose that inset on the right, so without it the
        longest row would elide by exactly the scrollbar's width.
        """
        fm = QFontMetrics(paint_font(self))
        text_width = 0
        cap = self._maximum_contents_length
        for item in self._items:
            text = item.text[:cap] if cap > 0 else item.text
            text_width = max(text_width, measure_text_width(fm, text))
        if self._minimum_contents_length > 0:
            text_width = max(
                text_width, measure_text_width(fm, "M" * self._minimum_contents_length)
            )
        scrollbar_inset = overlay_scrollbar_max_inset() if len(self._items) > self._max_visible_items else 0
        return (text_width + scaled_px(self.TEXT_HORIZONTAL_PADDING)
                + scaled_px(self.ARROW_AREA) + scrollbar_inset)

    def sizeHint(self) -> QSize:
        return QSize(self._content_width_hint(), scaled_px(self.BASE_HEIGHT))

    def minimumSizeHint(self) -> QSize:
        if self.fitWidth():
            # The fit mode caps the field from above; the layout minimum must
            # stay compressible so the row can hand the combo a smaller room
            # instead of expanding the scroll content to the full label width.
            return QSize(0, scaled_px(self.BASE_HEIGHT))
        return QSize(self._content_width_hint(), scaled_px(self.BASE_HEIGHT))

    def _field_rect(self) -> QRect:
        """Deprecated alias of the public ``field_rect()`` (kept for hosts)."""
        return self.field_rect()

    def field_rect(self) -> QRect:
        """The rect the field's plate is actually painted in (widget coords).

        The combo's plate fills the whole widget rect: the border hairline is
        stroked centred on the edge (``FIELD_BORDER_WIDTH``), so it sits inside
        the field rather than shrinking it. Everything that talks about "the
        field" — the painted label and chevron (``_ComboFieldContentLayer``),
        the opening-click containment and the dropdown's placement — reads this
        one rect (see ``Button.field_rect``).
        """
        return super().field_rect()

    def field_row_rect(self) -> QRect:
        """The row-sized box inside the drawn field that holds its label.

        The dropdown parks its anchored row in exactly this box
        (``helpers.overlay_geometry.field_row_offset``), so the painted value
        and the row's own text share one line at every field height and scale.
        """
        field = self.field_rect()
        row_h = self._item_height()
        return QRect(
            field.x(),
            field.y() + field_row_offset(field, row_h),
            field.width(),
            row_h,
        )

    def resizeEvent(self, event):
        if event.size().height() < self._design_height_px():
            QWidget.resize(self, event.size().width(), self._design_height_px())
            return
        super().resizeEvent(event)
        # A pure geometry change only repaints the elided label; it reaches no
        # state hook, so without this the tooltip would keep a decision made
        # at the previous width until the next value change.
        self._sync_field_tooltip()

    def _ensure_overlay(self):
        window = self.window()
        if window is None:
            return
        if self._overlay is None or self._overlay_parent is not window:
            if self._overlay is not None:
                self._overlay.deleteLater()
            self._overlay_parent = window
            self._overlay = _DropdownOverlay(self, window)

    def showDropdown(self, focus_index: int | None = None):
        """Open the dropdown.

        ``focus_index`` scrolls that row into view without changing
        ``currentIndex`` (button label stays put until the user picks a row).
        """
        if self.count() == 0:
            return
        self._ensure_overlay()
        if self._overlay is None:
            return
        if not self._expanded:
            self._index_before_open = self._current_index
        # A stale query (typed, then left alone past the timeout) does not
        # follow the user into a new open; a fresh one is resumed below, so a
        # transient close between keystrokes keeps the query growing.
        if self._typeahead_text and time.monotonic() > self._typeahead_deadline:
            self._reset_typeahead()
        if focus_index is not None and 0 <= int(focus_index) < self.count():
            self._dropdown_focus_index = int(focus_index)
        else:
            self._dropdown_focus_index = None
        self._expanded = True
        self._pressed = False
        # A fresh list starts with no keyboard driving it (see
        # keyPressEvent); a mouse open with typing must not inherit the
        # previous cycle's keyboard modality.
        self._list_driven_by_keyboard = False
        self._center_current_visible()
        self._sync_field_tooltip()
        self._overlay.show_for_owner()
        self._push_dropdown_navigation_layer()
        if self._typeahead_text:
            index = self._typeahead_index(self._typeahead_text, cycle=False)
            if index is not None:
                self._set_typing_focus(index)
        self.update()
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
        window = self.window()
        if window is not None:
            window.installEventFilter(self)

    def dropdown_row_widget(self, index: int):
        """Visible dropdown row for ``index`` after ``showDropdown``, or ``None``."""
        if self._overlay is None:
            return None
        return self._overlay.slot_for_index(index)

    def hideDropdown(self):
        self._drop_dropdown_navigation_layer()
        self._end_pointer_selection()
        if self._overlay is not None:
            self._overlay.clear_hover()
            self._overlay.hide()
        self._expanded = False
        self._pressed = False
        self._index_before_open = -1
        # The query buffer survives the close (it expires on its own timeout);
        # only the highlight is visibility-bound. Explicit ends of the typing
        # session — Escape, Enter/click commit, mode or search changes — call
        # _reset_typeahead().
        self._clear_typing_highlight()
        self._dropdown_focus_index = None
        self._clear_filter_text()
        self._sync_field_tooltip()
        self.update()
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        window = self.window()
        if window is not None:
            window.removeEventFilter(self)

    def _on_field_clicked(self):
        if self._press_toggled:
            # The press that produced this click already opened/closed the
            # list (see mousePressEvent); toggling here would undo it.
            self._press_toggled = False
            return
        if self._expanded:
            self.hideDropdown()
        else:
            self.showDropdown()

    def _on_app_focus_changed(self, old: QWidget | None, now: QWidget | None) -> None:
        """Remember what held focus right before this field took it.

        The signal carries the widget that just LOST focus — the only place
        the pre-grant owner is observable: Qt's click-focus policy in
        ``QWidgetWindow`` runs before the press reaches this widget, so
        ``mousePressEvent`` already sees the field focused. A grant from
        another window is not a widget to return to, so it records ``None``.
        """
        if now is not self:
            return
        self._focus_before_grant = None
        if old is None or old is self or not isinstance(old, QWidget):
            return
        try:
            if old.window() is self.window():
                self._focus_before_grant = old
        except RuntimeError:
            # The previous focus widget was destroyed with its window.
            return

    def _deliberately_focused(self) -> bool:
        """Whether the field holds focus from a user gesture, not a press.

        The wheel policy's promise is about focus the user asked for; the
        pointer press that opens the list is not that grant (see
        ``WheelScrollPolicyMixin``). Active keyboard device modality wins over
        a focus-grant reason; otherwise the unified reason resolver answers, not
        ``_keyboard_focus`` (that flag reads ``False`` for a Tab grant that
        follows mouse input, which would make a Tab-focused list lose the field
        on close).
        """
        if not self.hasFocus():
            return False
        reason = getattr(self, "_last_focus_reason", None)
        try:
            from sli_ui_toolkit.ui.managers.navigation_manager import (
                resolve_gesture_focus,
                resolve_keyboard_focus,
            )
        except Exception:  # degraded, manager module unavailable
            return False
        effective_reason = (
            reason if isinstance(reason, Qt.FocusReason) else Qt.FocusReason.OtherFocusReason
        )
        if resolve_keyboard_focus(effective_reason):
            return True
        return resolve_gesture_focus(reason)

    # -------- press opens, release picks (see _begin_pointer_selection) --------

    def _begin_pointer_selection(self, *, from_field: bool) -> None:
        """Arm a press-and-release selection: the pointer's moves highlight.

        Nothing is committed here; the release commits the row under the
        pointer (``_finish_pointer_selection``). ``from_field`` records where
        the press landed so a release back over the field stays a click.
        """
        self._pointer_select_armed = True
        self._pointer_select_from_field = from_field
        self._pointer_select_index = -1

    def _update_pointer_selection(self, global_pos: QPoint) -> None:
        """Highlight the visible row under ``global_pos``, or none.

        Driven only by the pointer's own motion, hit-tested against the rows'
        real geometry. The field owns the implicit grab for the gesture, so Qt
        delivers no native enter/leave to the rows during it — this is what
        stands in for that, and it needs no cursor control.
        """
        if not self._pointer_select_armed or not self._expanded:
            return
        index = self._row_index_at_global(global_pos)
        if index == self._pointer_select_index:
            return
        self._pointer_select_index = index
        if self._overlay is not None:
            # Rebind so the newly targeted row picks up the highlight look
            # (``_SlotBgLayer`` reads ``owner._focus_row_index``).
            self._overlay.update()

    def _finish_pointer_selection(self, global_pos: QPoint) -> int:
        """End the gesture and return the row under ``global_pos``, or -1.

        Commits nothing itself: the field's and a row's own release path share
        this hit test, and each applies its own commit + close.
        """
        index = (
            self._row_index_at_global(global_pos)
            if self._pointer_select_armed
            else -1
        )
        self._end_pointer_selection()
        return index

    def _commit_pointer_selection(self, global_pos: QPoint) -> bool:
        """Finish an armed gesture: commit the row under the pointer and close.

        Returns whether a row was committed. A release that lands on no row
        commits nothing new and leaves the list open.
        """
        if not self._pointer_select_armed:
            return False
        index = self._finish_pointer_selection(global_pos)
        if index < 0:
            return False
        self.setCurrentIndex(index)
        self._reset_typeahead()
        self.hideDropdown()
        return True

    def _end_pointer_selection(self) -> None:
        """Disarm the gesture and drop its highlight (also on any close)."""
        if not self._pointer_select_armed and self._pointer_select_index < 0:
            return
        self._pointer_select_armed = False
        self._pointer_select_from_field = False
        self._pointer_select_index = -1
        if self._overlay is not None:
            self._overlay.update()

    def _row_index_at_global(self, global_pos: QPoint) -> int:
        """Item index of the visible row under a screen point, or -1."""
        if not self._expanded or self._overlay is None:
            return -1
        if self._pointer_select_from_field and self.field_rect().contains(
            self.mapFromGlobal(global_pos)
        ):
            # The popup parks the anchored row exactly over the field, so a
            # release that returns to the field would hit that row
            # geometrically. It is the opening click, not a row pick: the value
            # is already that row and the list must stay open.
            return -1
        return self._overlay.row_index_at_global_pos(global_pos)

    def mousePressEvent(self, event: QMouseEvent):
        self._press_toggled = False
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.isEnabled()
            and self.count() > 0
        ):
            # A standard list opens on the PRESS, so the pointer can travel over
            # the rows while the button is held and the release picks one. Qt
            # gives the field the implicit grab for that whole travel, which is
            # why those moves are handled here (see _update_pointer_selection).
            self._press_toggled = True
            if self._expanded:
                self.hideDropdown()
            else:
                self.showDropdown()
                self._begin_pointer_selection(from_field=True)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._pointer_select_armed and (event.buttons() & Qt.MouseButton.LeftButton):
            self._update_pointer_selection(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            self._commit_pointer_selection(event.globalPosition().toPoint())
        try:
            # ``clicked`` may fire here (release on the field); the toggle
            # already happened on the press, so the handler for it is a no-op
            # for this gesture — the signal itself still reaches the host.
            super().mouseReleaseEvent(event)
        finally:
            self._press_toggled = False

    def _dropdown_restore_target(self) -> QWidget | None:
        overlay = self._overlay
        if overlay is None:
            return None
        deliberate = bool(getattr(overlay, "_field_focus_was_deliberate", True))
        if deliberate or self._list_driven_by_keyboard:
            return self
        prev = getattr(overlay, "_previous_focus_widget", None)
        if prev is self:
            prev = getattr(self, "_focus_before_grant", None)
        return prev if isinstance(prev, QWidget) else None

    def _sync_dropdown_layer_opener(self) -> None:
        node = self._combo_navigation_layer
        if node is not None:
            node.opener = self._dropdown_restore_target()

    def _push_dropdown_navigation_layer(self) -> None:
        overlay = self._overlay
        if overlay is None:
            return
        from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
        from sli_ui_toolkit.ui.managers.navigation_model import (
            ControlCapability,
            NavigationControl,
            NavigationNode,
            NavigationRegion,
        )

        manager = NavigationManager.get_instance()
        existing = self._combo_navigation_layer
        if existing is not None and any(
            layer is existing for layer in manager._navigation_layers
        ):
            return

        def _field_rows():
            return [[NavigationControl(self, on_activate=self._commit_from_keyboard)]]

        def _item_rows():
            if overlay is None:
                return []
            try:
                slots = [slot for slot in overlay._slots if slot.isVisible()]
            except RuntimeError:
                return []
            rows = []
            for slot in slots:
                index = getattr(slot, "_item_index", -1)
                if index is None or int(index) < 0:
                    continue
                rows.append(
                    [
                        NavigationControl(
                            slot,
                            capabilities={ControlCapability.ACTIVATION},
                            on_activate=lambda i=int(index): self._commit_index(i),
                        )
                    ]
                )
            return rows

        regions = (
            NavigationRegion(layout="rows", id="combo-field", rows=_field_rows),
            NavigationRegion(layout="rows", id="combo-items", rows=_item_rows),
        )
        opener = self._dropdown_restore_target()
        node = NavigationNode(
            overlay,
            "combo",
            regions=(),
            opener=opener,
            on_close=self._on_dropdown_layer_escape,
        )
        manager.push_layer(node)
        node.opener = opener
        node.regions = regions
        if QApplication.focusWidget() is self:
            node.active_focus = self
        self._combo_navigation_layer = node

    def _drop_dropdown_navigation_layer(self) -> None:
        node = self._combo_navigation_layer
        self._combo_navigation_layer = None
        if node is None:
            return
        from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager

        manager = NavigationManager.get_instance()
        if any(layer is node for layer in manager._navigation_layers):
            callback = node.on_close
            node.on_close = None
            try:
                manager.pop_layer(node)
            finally:
                node.on_close = callback

    def _cancel_dropdown(self) -> None:
        """Escape: close the dropdown and restore the value shown when it opened."""
        if self._cancelling_dropdown:
            return
        target = self._index_before_open
        self._cancelling_dropdown = True
        try:
            self._reset_typeahead()
            self.hideDropdown()
            if 0 <= target < self.count() and target != self._current_index:
                self.setCurrentIndex(target)
        finally:
            self._cancelling_dropdown = False

    def _on_dropdown_layer_escape(self) -> None:
        self._combo_layer_closing = True
        try:
            self._cancel_dropdown()
        finally:
            self._combo_layer_closing = False

    def _commit_index(self, index: int) -> None:
        if not self._expanded:
            return
        if 0 <= int(index) < self.count():
            self.setCurrentIndex(int(index))
        self._reset_typeahead()
        self.hideDropdown()

    def _commit_from_keyboard(self) -> None:
        if not self._expanded:
            return
        self._list_driven_by_keyboard = True
        self._sync_dropdown_layer_opener()
        focus = self._typing_focus_index
        if 0 <= focus < self.count():
            self.setCurrentIndex(focus)
        self._reset_typeahead()
        self.hideDropdown()

    def _sync_popup_keyboard_focus(self) -> None:
        if not self._expanded or self._pointer_select_armed:
            return
        try:
            from sli_ui_toolkit.ui.managers.navigation_manager import (
                resolve_keyboard_focus,
            )

            desired = bool(resolve_keyboard_focus(Qt.FocusReason.OtherFocusReason))
        except Exception:
            desired = True
        if desired and not getattr(self, "_keyboard_focus", False):
            self._keyboard_focus = True
            self.update()

    def navigation_caret_command(self, key: int) -> bool:
        if not self._expanded:
            return False
        self._sync_popup_keyboard_focus()
        key_int = int(key)
        if key_int == int(Qt.Key.Key_Down):
            self._list_driven_by_keyboard = True
            self._sync_dropdown_layer_opener()
            if not self._step_typing_focus(1):
                self._move_visible_selection(1)
            return True
        if key_int == int(Qt.Key.Key_Up):
            self._list_driven_by_keyboard = True
            self._sync_dropdown_layer_opener()
            if not self._step_typing_focus(-1):
                self._move_visible_selection(-1)
            return True
        return False

    def keyPressEvent(self, event):
        if self._expanded and event.key() not in (
            Qt.Key.Key_Control,
            Qt.Key.Key_Shift,
            Qt.Key.Key_Alt,
            Qt.Key.Key_Meta,
        ):
            # A key reached the OPEN list: the user is driving it from the
            # keyboard now, so the close must keep the field focused even when
            # the pointer opened it (see _DropdownOverlay._restore_focus_policies).
            self._list_driven_by_keyboard = True
            self._sync_popup_keyboard_focus()
        if self._search_enabled and event.key() == Qt.Key.Key_Backspace:
            if self._typing_mode == "jump":
                if self._handle_typeahead_backspace():
                    event.accept()
                    return
            elif self._search_text:
                self._set_search_text(self._search_text[:-1])
                event.accept()
                return

        event_text = event.text()
        is_plain_text_input = (
            self._search_enabled
            and bool(event_text)
            and event_text.isprintable()
            and not (
                event.modifiers()
                & (
                    Qt.KeyboardModifier.ControlModifier
                    | Qt.KeyboardModifier.AltModifier
                    | Qt.KeyboardModifier.MetaModifier
                )
            )
            and not (event.key() == Qt.Key.Key_Space and not self._search_text and not self._expanded)
        )
        if is_plain_text_input:
            if not self._expanded:
                self.showDropdown()
            if self._typing_mode == "jump":
                self._handle_typeahead_text(event_text)
            else:
                self._set_search_text(self._search_text + event_text)
            event.accept()
            return

        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._expanded:
                # Typeahead is highlight-only: Enter is what turns the walked
                # highlight into the value (a plain arrow-navigated selection
                # already committed through setCurrentIndex).
                self._commit_from_keyboard()
            else:
                self.showDropdown()
            event.accept()
            return

        if event.key() == Qt.Key.Key_Space:
            if self._expanded:
                self.hideDropdown()
            else:
                self.showDropdown()
            event.accept()
            return

        if event.key() == Qt.Key.Key_Escape and self._expanded:
            self._cancel_dropdown()
            event.accept()
            return

        super().keyPressEvent(event)

    def wheelEvent(self, event):
        if not self.shouldHandleWheelEvent(event):
            return
        if not self.isEnabled() or self.count() <= 1:
            event.ignore()
            return
        delta = event.angleDelta().y()
        if delta > 0:
            new_index = (self._current_index - 1 + self.count()) % self.count()
        elif delta < 0:
            new_index = (self._current_index + 1) % self.count()
        else:
            return
        self.setCurrentIndex(new_index)
        event.accept()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if not self._expanded:
            return
        QTimer.singleShot(0, self._hide_dropdown_if_focus_left)

    def _is_dropdown_widget(self, widget) -> bool:
        current = widget
        while current is not None:
            if current is self or current is self._overlay:
                return True
            current = current.parentWidget() if hasattr(current, "parentWidget") else None
        return False

    def _hide_dropdown_if_focus_left(self):
        if not self._expanded:
            return
        app = QApplication.instance()
        next_widget = app.focusWidget() if app is not None else None
        window = self.window()
        if next_widget is not None and self._is_dropdown_widget(next_widget):
            return
        if window is not None and window.isActiveWindow():
            return
        self.hideDropdown()

    def eventFilter(self, watched, event):
        if self.fitWidth() and event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.Show,
            QEvent.Type.LayoutRequest,
            QEvent.Type.Move,
            QEvent.Type.ParentChange,
        ):
            if watched is self and event.type() == QEvent.Type.ParentChange:
                self._watch_fit_width_ancestors()
            self._schedule_fit_width()
        expanded = getattr(self, "_expanded", False)
        overlay = getattr(self, "_overlay", None)
        if not expanded or overlay is None:
            return super().eventFilter(watched, event)

        if watched is self.window() and event.type() in (QEvent.Type.Move, QEvent.Type.Resize):
            self._overlay.show_for_owner()
            return False

        # Outside-click and window/app deactivate dismiss are now handled by
        # FlyoutManager._dismiss_passive — _DropdownOverlay is a registered
        # BaseFlyout (see docs/legacy/plan_combobox_baseflyout_unification.md
        # Phase 2). Hide/Close still needs handling here: FlyoutManager
        # doesn't listen for QEvent.Type.Close at all, and only this combo's
        # own host leaving should collapse it — an app-wide filter would
        # otherwise collapse the list when Find Action's pulse overlay hides
        # after its blink timer.
        if (
            event.type() in (QEvent.Type.Hide, QEvent.Type.Close)
            and watched in (self, self._overlay, self.window())
            and not getattr(self, "_cancelling_dropdown", False)
        ):
            self.hideDropdown()
            return False

        return super().eventFilter(watched, event)

if TYPE_CHECKING:
    from sli_ui_toolkit.ui.widget_descriptor import WidgetDescriptor


def _spec_items(w: Any) -> Any:
    return [t for t, _d in w.items()]


ComboBox.inspect_spec = InspectSpec(
    family="ComboBox",
    state=(
        SpecField("current_index", "currentIndex"),
        SpecField("current_text", "currentText"),
        SpecField("count", "count"),
        SpecField("items", _spec_items),
        SpecField("max_visible_items", "maxVisibleItems"),
    ),
    token_family=(
        "input.background",
        "input.border.thin",
        "input.background.hover",
    ),
    docs='docs/user/INPUTS_API.md',
)

from sli_ui_toolkit.ui.widget_descriptor import InspectSection, WidgetDescriptor

ComboBox.widget_descriptor = WidgetDescriptor(
    family=ComboBox.inspect_spec.family,
    inspect=InspectSection(
        config=getattr(ComboBox.inspect_spec, 'config', ()),
        state=ComboBox.inspect_spec.state,
        token_family=getattr(ComboBox.inspect_spec, 'token_family', ()),
        regions=getattr(ComboBox.inspect_spec, 'regions', False),
        layers=getattr(ComboBox.inspect_spec, 'layers', False),
        docs=getattr(ComboBox.inspect_spec, 'docs', ''),
        preview_seed=getattr(ComboBox.inspect_spec, 'preview_seed', None),
        apply_config_refresh=getattr(ComboBox.inspect_spec, 'apply_config_refresh', None),
    ),
)

from sli_ui_toolkit.ui.managers.navigation_model import (  # noqa: E402
    ControlCapability as _ControlCapability,
    declare_control_capabilities as _declare_control_capabilities,
)

_declare_control_capabilities(
    ComboBox,
    capabilities={
        _ControlCapability.ACTIVATION,
        _ControlCapability.CARET,
    },
)
