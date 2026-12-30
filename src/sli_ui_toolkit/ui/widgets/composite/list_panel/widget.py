"""ListPanel - scrollable multi-select list panel with drag&drop.

The panel owns the widget tree (scroll area, rows, drop indicator, marquee
state) and orchestrates its pieces; all decision logic lives outside it
in state-owning objects and pure functions with explicit inputs:

- ``selection.MarqueeSelectionModel`` - the selection set + band semantics
  (the panel only applies visuals);
- ``drag_drop.drop_target_index`` / ``should_hide_indicator`` - insertion
  math and no-op-drop detection (pure, widget-free);
- ``rows`` - the row spec contract and pure item/position transforms.

The panel keeps thin delegator methods with the same public names hosts
and tests rely on.
"""

from __future__ import annotations

from typing import Any, Callable, ClassVar

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QMouseEvent, QPainter
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from sli_ui_toolkit.config import get_dragdrop_service
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.inspector.spec import InspectSpec, SpecField
from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.atomic import OverlayScrollArea
from sli_ui_toolkit.ui.widgets.atomic.focus_ring import paint_focus_ring
from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import (
    OverlayScrollbarConfig,
)
from sli_ui_toolkit.ui.widgets.atomic.tooltips import PathTooltip
from sli_ui_toolkit.ui.widgets.helpers.multi_move import payload_indices
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    TokenOverrideMixin,
    resolve_token,
)
from sli_ui_toolkit.ui.widgets.overlays.marquee_state import (
    MarqueeBandWidget,
    MarqueeState,
)
from sli_ui_toolkit.ui.widgets.virtual_list import VirtualListController

from .drag_drop import _DropIndicator, drop_target_index, should_hide_indicator
from .pool import bind_row, make_row_widget, row_pitch, template_spec
from .rows import (
    ListRowSpec,
    RowFactory,
    apply_item_data,
)
from .selection import (
    MarqueeSelectionModel,
    indices_intersecting_rect,
    sync_row_visuals,
)
from .sizing import constrained_height, deferred_scrollbar_sync, recalculate_and_set_height
from .style import apply_style


class ListPanel(QWidget, TokenOverrideMixin):
    """Scrollable list panel: marquee selection, drag&drop, host-built rows.

    The panel renders whatever widgets ``row_factory`` returns for each
    item; rows must expose the duck-typed protocol the panel relies on:
    ``itemSelected``/``itemSelectionToggled``/``itemRightClicked`` signals,
    ``index``/``full_path``/``is_current``/``position`` attributes, a
    ``name_label`` (and optionally ``rating_label``) for in-place data
    refresh, and — for hosts that support selection/drag visuals —
    ``set_selected(bool)`` / ``set_dragging_state(bool)``.
    """

    # Inspector metadata assigned at module bottom.
    inspect_spec: ClassVar[InspectSpec]
    widget_descriptor: ClassVar[WidgetDescriptor]

    # Panel scrolls after ~7.5 rows of content (compact-density default).
    MAX_VISIBLE_ITEMS = 7

    def __init__(
        self,
        list_num: int,
        item_height: int,
        item_font,
        get_current_index: Callable[[int], int],
        on_item_selected: Callable[[int, int], None],
        on_item_context_menu: Callable[[int, int], None],
        on_reorder: Callable[[int, Any, int], None],
        on_move_between_lists: Callable[[int, Any, int, int], None],
        on_update_drop_indicator: Callable[[QPointF], None],
        on_clear_drop_indicator: Callable[[], None],
        parent=None,
        *,
        scrollbar_config: OverlayScrollbarConfig | None = None,
    ):
        """Host scrollbar policy (app-agnostic, no app defaults baked in).

        ``scrollbar_config`` is an ``OverlayScrollbarConfig`` preset:
        reserve flag + gutter width + gap + auto-hide timeout. ``None``
        keeps toolkit defaults (reserved gutter on overflow only, 1.2s
        fade). When content fits there is no bar and no gutter regardless.
        Per-field runtime tweaks stay available via
        ``panel.scroll_area.set_*``.
        """
        super().__init__(parent)
        self.list_num = list_num
        self.item_height = item_height
        self.item_font = item_font
        self._get_current_index = get_current_index
        self._on_item_selected_cb = on_item_selected
        self._on_item_context_menu_cb = on_item_context_menu
        self._on_reorder = on_reorder
        self._on_move_between_lists = on_move_between_lists
        self._on_update_drop_indicator = on_update_drop_indicator
        self._on_clear_drop_indicator = on_clear_drop_indicator
        self._row_factory: RowFactory | None = None
        self.theme_manager = ThemeManager.get_instance()
        self.drop_indicator_y = -1
        self._container_height = 50
        self._list_type: str = "default"
        self._selection = MarqueeSelectionModel()
        self._marquee_state = None
        self._marquee_band = None

        self.setObjectName("ListPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        # The panel is the keyboard owner: arrows focus host-built rows, and
        # Enter/Space activate through ``_on_item_clicked`` (the click path).
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._keyboard_focus = False
        self._focused_row_index = -1
        self.setAccessibleName("List panel")
        self.setAccessibleDescription(
            "Up and Down move between rows, Home and End jump to the ends, "
            "Page Up and Page Down move a page. Enter or Space activates the "
            "focused row."
        )

        self.layout_outer = QVBoxLayout(self)
        self.layout_outer.setContentsMargins(1, 1, 1, 1)
        self.layout_outer.setSpacing(0)

        self.scroll_area = OverlayScrollArea(
            self, config=scrollbar_config or OverlayScrollbarConfig()
        )
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.set_corner_radius(8)

        self.content_widget = QWidget()

        # Compat shim: hosts still read content_layout.spacing() for panel
        # height math. Rows are positioned absolutely by the virtual-list
        # controller below, not by this layout.
        self.content_layout = QVBoxLayout(self.content_widget)
        # Compact panel padding: design px, scaled by the UiScale factor so
        # the row gaps grow with the rows (see _reapply_scale_padding).
        self._content_margin_px = 4
        self._content_spacing_px = 2
        self._reapply_scale_padding()

        self.scroll_area.setWidget(self.content_widget)
        self.layout_outer.addWidget(self.scroll_area)

        self.drop_overlay = _DropIndicator(self.content_widget)

        self.setMinimumHeight(0)
        self.scroll_area.setMinimumHeight(0)

        self.content_widget.setMouseTracking(True)
        self.content_widget.installEventFilter(self)

        # Virtualized row pool: only the visible window of rows exists as
        # widgets; scrolling/search/refresh rebinds the pooled rows instead
        # of building one widget per item. See ui.widgets.virtual_list.
        self._items: list = []
        self._current_app_index = -1
        self._controller = VirtualListController(
            self.scroll_area, self.content_widget,
            factory=self._make_row_widget,
            bind=self._bind_row,
            row_height=self._row_pitch(),
            widget_height=self.item_height,
            x_margin=scaled_px(self._content_margin_px),
            # Symmetric with the horizontal margin: rows must not hug the
            # content's top edge (the pool positions rows absolutely, so the
            # content_layout's own margins never reach them vertically).
            y_margin=scaled_px(self._content_margin_px),
            overscan=2,
        )

        self._apply_style()
        self.theme_manager.theme_changed.connect(self._apply_style)
        # Row pitch/gaps are design px; rows themselves rebuild per open.
        connect_ui_metrics(self, self._on_scale_changed, axes=frozenset({AXIS_SCALE}))

    # -------- row factory --------

    def set_row_factory(self, factory: RowFactory | None) -> None:
        """Set the callable building one row widget per ``ListRowSpec``.

        ``None`` restores the "no factory" state; building rows then raises
        until a factory is provided.
        """
        self._row_factory = factory

    def row_factory(self) -> RowFactory | None:
        return self._row_factory

    # -------- scrollbar policy --------

    def set_scrollbar_config(self, config: OverlayScrollbarConfig) -> None:
        """Apply a whole scrollbar policy live (reserve/gap/hide)."""
        self.scroll_area.set_scrollbar_config(config)

    def scrollbar_config(self) -> OverlayScrollbarConfig:
        """Current scrollbar policy as a config object."""
        return self.scroll_area.scrollbar_config()

    # -------- scaling / padding --------

    def _reapply_scale_padding(self) -> None:
        self.content_layout.setContentsMargins(
            *[scaled_px(self._content_margin_px)] * 4
        )
        self.content_layout.setSpacing(scaled_px(self._content_spacing_px))

    def _sync_row_metrics(self) -> None:
        # Row pitch AND widget height travel together: the widget height is
        # what the pool stamps onto row geometries and what the content
        # height is measured with. Updating only the pitch leaves pooled
        # rows at the construction height — the content then overflows by
        # the delta and a scrollbar appears over a list that fits.
        self._controller.set_row_height(self._row_pitch())
        self._controller.set_widget_height(self.item_height)
        self._controller.set_x_margin(scaled_px(self._content_margin_px))
        self._controller.set_y_margin(scaled_px(self._content_margin_px))

    def _on_scale_changed(self, *_args: object) -> None:
        # Panel persists across opens (rows rebuild per open); keep the row
        # gaps in step with the interface scale.
        self._reapply_scale_padding()
        self._sync_row_metrics()
        self.recalculate_and_set_height()
        self.updateGeometry()
        self.update()

    def sizeHint(self):
        try:
            width_hint = max(self.scroll_area.sizeHint().width(), 200)
        except Exception:
            width_hint = 200
        return QSize(width_hint, self._container_height)

    def _apply_style(self):
        apply_style(self)

    def _on_token_overrides_changed(self) -> None:
        self._apply_style()
        self._apply_marquee_accent()
        self.update()

    # -------- row building / list content --------

    def _row_pitch(self) -> int:
        return row_pitch(self)

    def _template_spec(self) -> ListRowSpec:
        return template_spec(self)

    def _make_row_widget(self):
        widget = make_row_widget(self)
        # Forward navigation keys from a focused row back to the panel's
        # documented walk; activation keys stay with the row's own handler.
        widget.installEventFilter(self)
        return widget

    def _bind_row(self, index: int, widget) -> None:
        bind_row(self, index, widget)

    def clear_and_rebuild(
        self,
        items,
        item_height,
        item_font,
        list_type: str = "default",
        current_index=-1,
    ):
        PathTooltip.get_instance().hide_tooltip()
        self.clear_drop_indicator()

        self._list_type = list_type
        self.item_height = item_height
        self.item_font = item_font
        self._items = list(items)
        if current_index == -1:
            self._current_app_index = self._get_current_index(self.list_num)
        else:
            self._current_app_index = current_index

        # Virtualized: rebinding the visible window is cheap, so a "rebuild"
        # is just a count change + rebind — no per-row widget churn.
        preserve_scroll = self.isVisible()
        self._sync_row_metrics()
        self._controller.set_count(len(self._items))
        self._controller.rebind(force=True)
        self.recalculate_and_set_height()
        self.clear_selection()
        if not preserve_scroll and self._current_app_index >= 0:
            QTimer.singleShot(0, lambda: self._ensure_visible(self._current_app_index))

    def sync_with_list(
        self,
        items,
        item_height,
        item_font,
        list_type: str = "default",
        current_index=-1,
    ):
        self._list_type = list_type
        self.item_height = item_height
        self.item_font = item_font
        new_items = list(items)
        # Selection survives when the list content is unchanged (paths equal),
        # matching the old in-place refresh semantics; a real content change
        # clears it like a full rebuild.
        old_paths = [getattr(item, "path", "") for item in self._items]
        new_paths = [getattr(item, "path", "") for item in new_items]
        content_changed = old_paths != new_paths

        self._items = new_items
        if current_index == -1:
            self._current_app_index = self._get_current_index(self.list_num)
        else:
            self._current_app_index = current_index

        preserve_scroll = self.isVisible()
        self._sync_row_metrics()
        self._controller.set_count(len(self._items))
        self._controller.rebind(force=True)
        self.recalculate_and_set_height()
        if content_changed:
            self.clear_selection()
        if not preserve_scroll and self._current_app_index >= 0:
            QTimer.singleShot(0, lambda: self._ensure_visible(self._current_app_index))

    def _ensure_visible(self, index):
        self._controller.ensure_visible(index)

    def _item_widgets(self):
        """Materialized (visible-window) row widgets."""
        widgets = []
        start, end = self._controller.window()
        for i in range(start, end):
            widget = self._controller.widget_for_index(i)
            if widget is not None:
                widgets.append(widget)
        return widgets

    # -------- keyboard row walk ------------------------------------------

    def _focusable_rows(self):
        """Materialized rows that can actually take focus, by item index."""
        rows = [
            widget
            for widget in self._item_widgets()
            if not widget.isHidden()
            and widget.focusPolicy() != Qt.FocusPolicy.NoFocus
        ]
        return sorted(rows, key=lambda w: getattr(w, "index", -1))

    def _focused_row(self):
        rows = self._focusable_rows()
        if not rows:
            return None
        index = self._focused_row_index
        if index < 0:
            index = self._current_app_index
        for row in rows:
            if getattr(row, "index", -1) == index:
                return row
        return rows[0]

    def _move_row_focus(self, target: int) -> None:
        rows = self._focusable_rows()
        if not rows:
            return
        target = max(0, min(len(rows) - 1, target))
        row = rows[target]
        self._focused_row_index = getattr(row, "index", -1)
        row.setFocus(Qt.FocusReason.OtherFocusReason)

    def _current_row_position(self, rows) -> int:
        focused = self._focused_row()
        return next((i for i, row in enumerate(rows) if row is focused), 0)

    def _move_row_relative(self, delta: int) -> None:
        rows = self._focusable_rows()
        if not rows:
            return
        self._move_row_focus(self._current_row_position(rows) + int(delta))

    def _activate_focused_row(self) -> None:
        row = self._focused_row()
        if row is not None:
            self._activate_row(row)

    def _activate_row(self, row) -> None:
        click = getattr(row, "click", None)
        if callable(click):
            click()
            return
        self._on_item_clicked(getattr(row, "index", -1))

    # -- canonical navigation surface ----------------------------------------

    def activate(self) -> None:
        self._activate_focused_row()

    def navigation_caret_command(self, key: int) -> bool:
        key_int = int(key)
        rows = self._focusable_rows()
        if not rows:
            return False
        if key_int == int(Qt.Key.Key_Down):
            self._move_row_relative(1)
            return True
        if key_int == int(Qt.Key.Key_Up):
            self._move_row_relative(-1)
            return True
        return False

    def navigation_page_scroll(self, command: str) -> None:
        rows = self._focusable_rows()
        if not rows:
            return
        if command == "home":
            self._move_row_focus(0)
        elif command == "end":
            self._move_row_focus(len(rows) - 1)
        elif command == "page-down":
            self._move_row_focus(self._current_row_position(rows) + self.MAX_VISIBLE_ITEMS)
        elif command == "page-up":
            self._move_row_focus(self._current_row_position(rows) - self.MAX_VISIBLE_ITEMS)

    def _page_scroll_from_row(self, row, command: str) -> None:
        rows = self._focusable_rows()
        if not rows:
            return
        current = next((i for i, r in enumerate(rows) if r is row), 0)
        if command == "home":
            self._move_row_focus(0)
        elif command == "end":
            self._move_row_focus(len(rows) - 1)
        elif command == "page-down":
            self._move_row_focus(current + self.MAX_VISIBLE_ITEMS)
        elif command == "page-up":
            self._move_row_focus(current - self.MAX_VISIBLE_ITEMS)

    def _navigation_rows(self):
        from sli_ui_toolkit.ui.managers.navigation_model import (
            ControlCapability,
            NavigationControl,
        )

        rows = []
        for row in self._focusable_rows():
            control = NavigationControl(
                row,
                capabilities={
                    ControlCapability.ACTIVATION,
                    ControlCapability.PAGE_SCROLL,
                },
                on_activate=lambda r=row: self._activate_row(r),
                on_page_scroll=lambda command, r=row: self._page_scroll_from_row(r, command),
            )
            rows.append([control])
        return rows

    def _navigation_panel_control(self):
        from sli_ui_toolkit.ui.managers.navigation_model import (
            ControlCapability,
            NavigationControl,
        )

        return NavigationControl(
            self,
            capabilities={
                ControlCapability.ACTIVATION,
                ControlCapability.CARET,
                ControlCapability.PAGE_SCROLL,
            },
        )

    def _declare_navigation_surface(self) -> None:
        from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
        from sli_ui_toolkit.ui.managers.navigation_model import NavigationRegion

        edges = {"up": "yield", "down": "yield", "left": "yield", "right": "yield"}
        NavigationManager.get_instance().declare_surface(
            self,
            [
                NavigationRegion(
                    layout="rows",
                    id="panel",
                    rows=lambda: [[self._navigation_panel_control()]],
                    edges=edges,
                ),
                NavigationRegion(
                    layout="rows",
                    id="rows",
                    rows=self._navigation_rows,
                ),
            ],
            kind="base",
        )

    def showEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().showEvent(event)
        self._declare_navigation_surface()

    def focusInEvent(self, event) -> None:  # noqa: N802 - Qt API
        try:
            from sli_ui_toolkit.ui.managers.navigation_manager import (
                resolve_keyboard_focus,
            )

            self._keyboard_focus = resolve_keyboard_focus(event.reason())
        except Exception:
            self._keyboard_focus = False
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._keyboard_focus = False
        super().focusOutEvent(event)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().paintEvent(event)
        if self._keyboard_focus and self.hasFocus():
            painter = QPainter(self)
            paint_focus_ring(self, painter, self.theme_manager)
            painter.end()

    def painted_surface_colour(self) -> QColor:
        """The exact colour the panel's surface filter fills it with."""
        return QColor(resolve_token(self, "surface.background"))

    # -------- sizing --------

    def recalculate_and_set_height(self, max_height: int | None = None):
        return recalculate_and_set_height(self, max_height)

    def _deferred_scrollbar_sync(self):
        deferred_scrollbar_sync(self)

    def _constrained_height(self, height: int, max_height: int | None) -> int:
        return constrained_height(height, max_height)

    # -------- drag&drop --------

    def find_drop_target(self, local_pos_y: int) -> tuple[int, int]:
        """Insertion index + indicator Y — pure math over the visible rows."""
        return drop_target_index(self._row_geometries(), local_pos_y)

    def _should_hide_drop_indicator(self, dest_index: int) -> bool:
        try:
            service = get_dragdrop_service()
        except Exception:
            return False

        if not service or not service.is_dragging():
            return False

        payload = None
        try:
            payload = (
                service.get_source_data()
                if hasattr(service, "get_source_data")
                else None
            )
        except Exception:
            payload = None
        if not payload:
            payload = getattr(service, "_source_data", None)

        return should_hide_indicator(payload, self.list_num, dest_index)

    def update_drop_indicator(self, global_pos: QPointF):
        local_pos = self.content_widget.mapFromGlobal(global_pos.toPoint())
        dest_index, indicator_y = self.find_drop_target(local_pos.y())

        if self._should_hide_drop_indicator(dest_index):
            indicator_y = -1

        if self.drop_indicator_y != indicator_y:
            self.drop_indicator_y = indicator_y
            self._show_overlay_indicator()

    def _show_overlay_indicator(self):
        if self.drop_indicator_y < 0:
            self.drop_overlay.hide()
            return

        x = 2
        width = max(4, self.content_widget.width() - 4)
        height = 3

        y = int(self.drop_indicator_y) - height // 2

        self.drop_overlay.setGeometry(x, y, width, height)
        self.drop_overlay.raise_()
        self.drop_overlay.show()

    def clear_drop_indicator(self):
        if self.drop_indicator_y != -1:
            self.drop_indicator_y = -1
            self.drop_overlay.hide()

    def handle_drop(self, payload: dict, global_pos: QPointF):
        self.clear_drop_indicator()
        source_list_num = payload.get("list_num", -1)
        indices = payload_indices(payload)
        if not indices:
            return

        local_pos = self.content_widget.mapFromGlobal(global_pos.toPoint())
        dest_index, _ = self.find_drop_target(local_pos.y())

        if source_list_num == self.list_num:
            QTimer.singleShot(
                0,
                lambda: self._on_reorder(
                    self.list_num,
                    indices,
                    dest_index,
                ),
            )
        else:
            self._on_move_between_lists(
                source_list_num,
                indices,
                self.list_num,
                dest_index,
            )
        self.clear_selection()

    @property
    def image_number(self) -> int:
        return self.list_num

    @image_number.setter
    def image_number(self, value: int) -> None:
        self.list_num = int(value)

    # -------- selection --------

    def selected_indices(self) -> set[int]:
        return self._selection.indices()

    def clear_selection(self) -> None:
        self._selection.clear()
        self._sync_selection_visuals()

    def set_selected_indices(self, indices) -> None:
        self._selection.set_indices(indices)
        self._sync_selection_visuals()

    def set_items_dragging(self, indices, dragging: bool) -> None:
        wanted = {int(i) for i in (indices or [])}
        for widget in self._item_widgets():
            if widget.index in wanted:
                widget.set_dragging_state(dragging)

    def _sync_selection_visuals(self) -> None:
        sync_row_visuals(self._item_widgets(), self._selection.indices())

    def _on_item_selection_toggled(self, index: int) -> None:
        self._selection.toggle(index)
        self._sync_selection_visuals()

    # -------- marquee selection --------

    def _apply_marquee_accent(self) -> None:
        if self._marquee_state is None:
            return
        accent = resolve_token(self, "accent")
        base = resolve_token(self, "surface.background")
        pastel = QColor(
            int(round(accent.red() * 0.38 + base.red() * 0.62)),
            int(round(accent.green() * 0.38 + base.green() * 0.62)),
            int(round(accent.blue() * 0.38 + base.blue() * 0.62)),
        )
        self._marquee_state.set_accent(pastel)
        if self._marquee_band is not None:
            self._marquee_band.set_accent(pastel)

    def _ensure_marquee_state(self):
        if self._marquee_state is None:
            self._marquee_state = MarqueeState(
                self.content_widget,
                parent=self,
                on_update=self._on_marquee_rect_update,
                on_finish=self._on_marquee_rect_finish,
            )
            self._marquee_band = MarqueeBandWidget(self.scroll_area.viewport())
            self._apply_marquee_accent()
        else:
            # No-op on the state (the band lives in viewport coordinates and
            # needs no viewport clipping); kept so the refresh call site
            # survives unchanged.
            self._marquee_state.set_clip_widget(self.scroll_area.viewport())
        return self._marquee_state

    def _scroll_offset(self) -> QPoint:
        """Live scroll offset (content → viewport translation)."""
        try:
            bar_v = self.scroll_area.verticalScrollBar()
            bar_h = self.scroll_area.horizontalScrollBar()
            return QPoint(
                int(bar_h.value()) if bar_h is not None else 0,
                int(bar_v.value()) if bar_v is not None else 0,
            )
        except Exception:
            return QPoint(0, 0)

    def _content_to_viewport(self, rect: QRect) -> QRect:
        off = self._scroll_offset()
        return QRect(rect.translated(-off.x(), -off.y()))

    def _row_geometries(self) -> list[tuple[int, QRect]]:
        """(item index, geometry) for the materialized rows, in content coords.

        Only visible-window rows exist as widgets; their item indices and
        geometries are exactly what the marquee and drop-target math need.
        """
        rows = []
        start, end = self._controller.window()
        for index in range(start, end):
            widget = self._controller.widget_for_index(index)
            if widget is not None and not widget.isHidden():
                rows.append((index, widget.geometry()))
        return rows

    def _on_marquee_rect_update(self, rect: QRect) -> None:
        if self._marquee_band is not None:
            self._marquee_band.set_band(self._content_to_viewport(rect))
        band = indices_intersecting_rect(rect, self._row_geometries())
        preview = self._selection.preview(band)
        # Preview without committing until finish.
        for widget in self._item_widgets():
            setter = getattr(widget, "set_selected", None)
            if callable(setter):
                setter(widget.index in preview)

    def _on_marquee_rect_finish(self, rect: QRect) -> None:
        if self._marquee_band is not None:
            self._marquee_band.set_active(False)
        if rect.isEmpty():
            self._selection.finish_empty()
            self._sync_selection_visuals()
            return
        band = indices_intersecting_rect(rect, self._row_geometries())
        self._selection.commit(band)
        self._sync_selection_visuals()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if watched in self._focusable_rows():
            if event.type() == QEvent.Type.FocusIn:
                self._focused_row_index = getattr(watched, "index", -1)
        if watched is self.content_widget and isinstance(event, QMouseEvent):
            if event.type() == QEvent.Type.MouseButtonPress:
                if event.button() == Qt.MouseButton.LeftButton:
                    pos = event.position().toPoint()
                    child = self.content_widget.childAt(pos)
                    edge_gap = getattr(child, "marquee_edge_gap_px", 0) or 0
                    if edge_gap > 0:
                        # Rows whose background is visually inset (e.g. 2px)
                        # plus the layout spacing leave a strip that *looks*
                        # like a gap between rows but still belongs to the
                        # row widgets. Treat presses in that edge strip as
                        # empty space so the marquee can start "between" rows.
                        geo = child.geometry()
                        if (
                            pos.y() - geo.top() <= edge_gap
                            or geo.bottom() - pos.y() <= edge_gap
                        ):
                            # PySide6-stubs types childAt() as returning
                            # QWidget (non-Optional), though it returns None
                            # at runtime when the point hits empty space —
                            # the `if child is None:` check below relies on it.
                            child = None  # type: ignore[assignment]
                    if child is None:
                        mods = event.modifiers()
                        self._selection.begin_band(
                            bool(
                                mods
                                & (
                                    Qt.KeyboardModifier.ControlModifier
                                    | Qt.KeyboardModifier.MetaModifier
                                )
                            )
                        )
                        gesture = self._ensure_marquee_state()
                        ok = gesture.start(event.position().toPoint())
                        if ok:
                            if self._marquee_band is not None:
                                self._marquee_band.set_active(True)
                            if not self._selection.additive:
                                self._on_marquee_rect_update(QRect())
                            return True
        return super().eventFilter(watched, event)

    # -------- host-facing row refresh hooks --------

    def update_item(self, index: int):
        """Refresh a materialized row's data in place (no-op when hidden —
        hidden pooled rows get fresh data on the next rebind anyway)."""
        if not (0 <= index < len(self._items)):
            return
        widget = self._controller.widget_for_index(index)
        if widget is None:
            return
        update_label = getattr(widget, "_update_label_from_store", None)
        if callable(update_label):
            update_label()
        else:
            apply_item_data(
                widget, index, self._items[index], self._current_app_index,
                len(self._items),
            )

    def _on_item_clicked(self, index):
        self._on_item_selected_cb(self.list_num, index)

    def _on_context_menu(self, index):
        self._on_item_context_menu_cb(self.list_num, index)


from sli_ui_toolkit.ui.managers.navigation_model import (  # noqa: E402
    ControlCapability as _ControlCapability,
    declare_control_capabilities as _declare_control_capabilities,
)

_declare_control_capabilities(
    ListPanel,
    capabilities={
        _ControlCapability.ACTIVATION,
        _ControlCapability.CARET,
        _ControlCapability.PAGE_SCROLL,
    },
)


ListPanel.inspect_spec = InspectSpec(
    family="ListPanel",
    config=(
        # w is a ListPanel at runtime; SpecField lambdas are untyped by design
        SpecField("scrollbar_reserve", lambda w: w.scrollbar_config().reserve_space),  # type: ignore[attr-defined]
        SpecField("scrollbar_width", lambda w: w.scrollbar_config().reserve_width),  # type: ignore[attr-defined]
        SpecField("scrollbar_gap", lambda w: w.scrollbar_config().gap),  # type: ignore[attr-defined]
        SpecField("scrollbar_auto_hide", lambda w: w.scrollbar_config().auto_hide_seconds),  # type: ignore[attr-defined]
    ),
    state=(
        SpecField("list_num", "list_num"),
        SpecField("item_height", "item_height"),
        SpecField("list_type", "_list_type", private=True),
        SpecField("selected_indices", "selected_indices"),
        SpecField("drop_indicator_y", "drop_indicator_y"),
    ),
    token_family=("surface.background", "separator.color", "accent"),
    docs='docs/user/LIST_ITEMS_API.md',
)

from sli_ui_toolkit.ui.widget_descriptor import InspectSection, WidgetDescriptor

ListPanel.widget_descriptor = WidgetDescriptor(
    family=ListPanel.inspect_spec.family,
    inspect=InspectSection(
        config=getattr(ListPanel.inspect_spec, 'config', ()),
        state=ListPanel.inspect_spec.state,
        token_family=getattr(ListPanel.inspect_spec, 'token_family', ()),
        regions=getattr(ListPanel.inspect_spec, 'regions', False),
        layers=getattr(ListPanel.inspect_spec, 'layers', False),
        docs=getattr(ListPanel.inspect_spec, 'docs', ''),
        preview_seed=getattr(ListPanel.inspect_spec, 'preview_seed', None),
        apply_config_refresh=getattr(ListPanel.inspect_spec, 'apply_config_refresh', None),
    ),
)