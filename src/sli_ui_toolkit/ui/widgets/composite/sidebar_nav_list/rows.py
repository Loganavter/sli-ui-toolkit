"""Row specs, the nav-row button factory, and the selected-icon mode.

Each sidebar row is a toolkit ``Button`` (toggle, no-indicator) so ripple
and the clickable visual come from the button system for free; hosts can
swap the default factory for a custom ``button_factory``. The
"sidebar_nav" button variant (list_item-based background resolution) is
registered here.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Any, Literal, cast

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import UiFont
from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.ui.widgets.buttons import Button
from sli_ui_toolkit.ui.widgets.buttons.controller import ButtonController, RegionRuntimeState
from sli_ui_toolkit.ui.widgets.buttons.feedback import coerce_defer_click_ms, get_default_defer_click
from sli_ui_toolkit.ui.widgets.buttons.layers.focus import FocusLayer
from sli_ui_toolkit.ui.widgets.buttons.layers.ripple import RippleEffect
from sli_ui_toolkit.ui.widgets.buttons.painter import Painter, default_layers
from sli_ui_toolkit.ui.widgets.buttons.regions import ButtonRegion, SingleRegionSplit
from sli_ui_toolkit.ui.widgets.buttons.specs import ButtonSpec
from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState
from sli_ui_toolkit.ui.widgets.buttons.style_api import normalize_content_padding
from sli_ui_toolkit.ui.widgets.buttons.variants import VariantSpec, register_variant
from sli_ui_toolkit.ui.widgets.helpers import register_hover_widget


_TRANSPARENT = QColor(0, 0, 0, 0)


def _sidebar_nav_resolve(states, tm: ThemeManager) -> QColor:
    if ButtonState.DISABLED in states:
        return QColor(tm.try_get_color("list_item.background.normal") or _TRANSPARENT)
    if ButtonState.CHECKED in states:
        selected_bg = tm.try_get_color("list_item.background.selected")
        if selected_bg is not None:
            return QColor(selected_bg)
        accent = tm.try_get_color("accent")
        if accent is not None:
            return QColor(accent)
        return QColor(tm.try_get_color("list_item.background.hover") or _TRANSPARENT)
    if ButtonState.PRESSED in states or ButtonState.HOVERED in states:
        return QColor(tm.try_get_color("list_item.background.hover") or _TRANSPARENT)
    return QColor(tm.try_get_color("list_item.background.normal") or _TRANSPARENT)


register_variant(
    VariantSpec("sidebar_nav", "list_item", resolve_bg=_sidebar_nav_resolve)
)


_LEFT_PADDING = 12
_ICON_TEXT_GAP = 10
SelectedIconMode = Literal["invert", "replace"]
_SELECTED_ICON_MODES = {"invert", "replace"}


def _split_icon_pair(icon: object | None) -> tuple[object | None, object | None]:
    if isinstance(icon, (tuple, list)) and len(icon) >= 2:
        return icon[0], icon[1]
    return icon, None


_NAV_CONTENT_ALIGN = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
_SINGLE_REGION_SPECS: dict[tuple[str, str, bool], ButtonSpec] = {}


class _LazyRippleEffect(RippleEffect):
    """Ripple pipeline whose QTimer and QElapsedTimer are created on first trigger."""

    def __init__(self, widget: QWidget) -> None:
        self._widget = widget
        self._timer = None  # type: ignore[assignment]
        self._clock = None  # type: ignore[assignment]
        self._elapsed = 0
        self._expand_ms = 0
        self._center = None
        self._color_from = None
        self._color_to = None

    def trigger(self, pos, **kwargs) -> None:
        if self._timer is None:
            self._timer = QTimer(self._widget)
            self._timer.setInterval(self.TICK_MS)
            self._timer.timeout.connect(self._on_tick)
            from PySide6.QtCore import QElapsedTimer

            self._clock = QElapsedTimer()
        super().trigger(pos, **kwargs)


class _CompositeRowButton(Button):
    """Button with identical state/painter/event pipeline for composite rows.

    Composite rows are single-region, non-long-press Buttons built in batches
    (40 nav rows / 20 menu rows). The shared init sets up the same fields as
    ``Button.__init__`` while avoiding per-row allocations that these rows do
    not use before they are shown: the auto-repeat and ripple QTimers, the
    marquee driver, Qt dynamic-property change events for constructor style
    values, and the redundant ButtonSpec/region round-trip.
    """

    def event(self, event):
        if (
            getattr(self, "_constructing", False)
            and event.type() == QEvent.Type.DynamicPropertyChange
        ):
            return True
        return Button.event(self, event)

    def _auto_repeat_start(self, region_id: str) -> None:
        if getattr(self, "_auto_repeat", False) and self._auto_repeat_timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._auto_repeat_tick)
            self._auto_repeat_timer = timer
        Button._auto_repeat_start(self, region_id)

    def property(self, name):
        value = QWidget.property(self, name)
        if value is not None:
            return value
        if name == "variant":
            return getattr(self, "_variant", None)
        if name == "density":
            return getattr(self, "_density", None)
        if name == "iconSizePx":
            return getattr(self, "_icon_size_px", None)
        if name == "cornerRadiusPx":
            return getattr(self, "_corner_radius_px", None)
        return None

    def __init__(
        self,
        icon: Any = None,
        *,
        text: str = "",
        toggle: bool = False,
        size: tuple[int, int] = (36, 36),
        icon_size: int = 22,
        gap: int = 6,
        content_align: Qt.AlignmentFlag = (
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
        ),
        content_padding: float | tuple[float, float, float, float] = 0.0,
        corner_radius: int | None = None,
        variant: str = "default",
        density: str = "normal",
        layers: list | None = None,
        parent: QWidget | None = None,
    ) -> None:
        self._constructing = True
        try:
            self._init_composite_row(
                icon,
                text=text,
                toggle=toggle,
                size=size,
                icon_size=icon_size,
                gap=gap,
                content_align=content_align,
                content_padding=content_padding,
                corner_radius=corner_radius,
                variant=variant,
                density=density,
                layers=layers,
                parent=parent,
            )
        finally:
            self._constructing = False

    def _init_composite_row(
        self,
        icon,
        *,
        text,
        toggle,
        size,
        icon_size,
        gap,
        content_align,
        content_padding,
        corner_radius,
        variant,
        density,
        layers,
        parent,
    ) -> None:
        QWidget.__init__(self, parent)
        self._content_version = 0
        self._static_cache = None
        self._static_key = None
        self._marquee_row_paints = []
        self._paint_skip_marquee = False
        self._static_cache_allowed = True
        self._static_fast_hits = 0

        self.init_wheel_scroll_policy(wheel_requires_focus=False)
        self._states: set[ButtonState] = set()
        self._region_states: dict[str, set[ButtonState]] = {"_main": self._states}
        self._regions: list[ButtonRegion] = []
        self._split = SingleRegionSplit()
        self._divider = None
        self._region_rects: dict = {}
        self._region_paths: dict = {}
        self._region_rects_token = None
        self._regions_version = 0
        self._region_ripple: dict[str, RippleEffect] = {}
        self._hovered_region = None
        self._pressed_region = None
        self._icon_unchecked = icon
        self._icon_checked = icon
        self._has_toggle = bool(toggle)
        self._has_text = bool(text)
        self._text = text
        self._rows = []
        self._rows_compact = False
        self._text_fit = False
        self._width_texts = ()
        self._auto_exclusive = False
        self._auto_repeat = False
        self._auto_repeat_delay = 300
        self._auto_repeat_interval = 100
        self._auto_repeat_holding = False
        self._auto_repeat_region = None
        self._auto_repeat_timer = None  # type: ignore[assignment]
        self._variant = variant
        self._density = density
        self._icon_size_px = icon_size
        self._gap_px = max(0, int(gap))
        self._content_align = content_align
        self._content_padding = normalize_content_padding(content_padding)
        if corner_radius is None:
            corner_radius = 2 if self._has_text else 6
        self._corner_radius_px = corner_radius
        self._corner_radius_explicit = corner_radius is not None
        self._design_corner_radii = None
        self._corner_radii_px = None
        self._border_color_override = None
        self._foreground_color = None
        self._background_color = None
        self._custom_bg_color = None
        self._accent_color = None
        self._show_underline = False
        self._underline_thickness = None
        self._underline_tongue_reach = None
        self._underline_ring = False
        self._underline_fade = None
        self._show_strike_through = False
        self._is_footer = False
        self._underline_config_color = None
        self._override_bg_color = None
        self._bg_locked = False
        self._hover_color = None
        self._hover_compose = "replace"
        self._badge = None
        self._text_key = None
        self._badge_key = None
        self._flyout_open = False
        self._defer_click_ms = coerce_defer_click_ms(get_default_defer_click())

        w, h = size
        self._design_fixed_size = (0, 0)
        self._design_min_height = None
        if self._has_text and w == 36 and h == 36:
            self._design_min_height = 32
            self.setMinimumHeight(scaled_px(32))
            self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        elif w > 0 and h > 0:
            self._design_fixed_size = (int(w), int(h))
            self.setFixedSize(scaled_px(w), scaled_px(h))
        elif h > 0:
            self._design_fixed_size = (0, int(h))
            self.setFixedHeight(scaled_px(h))
        elif w > 0:
            self._design_fixed_size = (int(w), 0)
            self.setFixedWidth(scaled_px(w))
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.hover_host = None
        register_hover_widget(self)
        self.theme_manager = ThemeManager.get_instance()
        theme_sig = self.theme_manager.theme_changed
        scale_sig = UiScale.get_instance().scale_changed
        font_sig = UiFont.get_instance().font_changed
        _update = self.update
        _on_scale = self.on_scale_changed
        _on_font = self._on_toolkit_font_changed
        theme_sig.connect(_update)
        scale_sig.connect(_on_scale)
        font_sig.connect(_on_font)
        self.destroyed.connect(
            lambda _obj=None: Button._drop_singleton_slots(
                ((theme_sig, _update), (scale_sig, _on_scale), (font_sig, _on_font))
            )
        )
        final_layers = list(layers) if layers is not None else default_layers()
        if not any(isinstance(layer, FocusLayer) for layer in final_layers):
            final_layers.append(FocusLayer())
        self._painter = Painter(self.theme_manager, layers=final_layers)
        self._ripple = _LazyRippleEffect(self)
        self._region_ripple["_main"] = self._ripple
        self._ripple_color_from = None
        self._ripple_color_to = None
        self._capabilities = []
        self._capability_map = {}
        self._controller = ButtonController(self)
        self._marquee_phase = 0.0
        main = ButtonRegion(
            id="_main",
            icon=icon,
            text=text,
            rows=[],
            toggle=toggle,
            long_press=False,
            long_press_ms=600,
            badge=None,
            badge_key=None,
            text_key=None,
            variant=variant,
            custom_bg_color=None,
            show_underline=False,
            underline_color=None,
            underline_thickness=None,
            icon_size_px=icon_size,
            override_border_color=None,
        )
        spec_key = (variant, density, self._defer_click_ms is not None)
        spec = _SINGLE_REGION_SPECS.get(spec_key)
        if spec is None:
            # Neutral cached descriptor: per-row icon/text/toggle live on the
            # controller's region, never on the shared frozen spec.
            spec = ButtonSpec(
                regions=(ButtonRegion(id="_main"),),
                variant=variant,
                density=density,
                defer_click=self._defer_click_ms is not None,
            )
            _SINGLE_REGION_SPECS[spec_key] = spec
        self._controller.spec = spec
        self._controller.regions = [main]
        self._controller.runtime = {"_main": RegionRuntimeState(ripple=self._ripple)}
        self._controller.rects = {"_main": QRectF(self.rect())}
        self._regions = [main]
        self._region_rects = self._controller.rects
        self._region_rects_token = self._region_rects_cache_key()
        self._split = self._controller.split
        self._divider = None
        self._sync_region_aliases()
        self._sync_wrap_height_policy()


def _make_nav_row_button(
    text: str,
    icon: object | None,
    row_height: int,
    icon_size_px: int,
) -> Button:
    """Кнопка-строка сайдбара, целиком через публичный Button API.

    ``toggle=False`` — selected-состоянием полностью управляет IconListWidget
    (через ``setRegionChecked``), чтобы:
      * клик мгновенно фиксировал выбор без deselect-restore-flicker;
      * ripple оставался в overlay-режиме (немного темнее ховера), а не в
        авто-градиенте между unchecked-/checked-bg (тот включается только
        для ``toggle=True``).
    Focus-обводки нет — у sidebar-навигации нет своей tab-логики.

    ``content_padding`` / ``gap`` — дизайн-px: Button их НЕ масштабирует
    (в отличие от icon_size/corner_radius/sizeHint), поэтому они
    прогоняются через ``scaled_px()`` здесь, на границе композита.
    """
    button = _CompositeRowButton(
        icon=icon,
        text=text,
        toggle=False,
        size=(0, row_height),
        variant="sidebar_nav",
        corner_radius=6,
        icon_size=icon_size_px,
        gap=scaled_px(_ICON_TEXT_GAP),
        content_align=_NAV_CONTENT_ALIGN,
        content_padding=(scaled_px(_LEFT_PADDING), 0.0, scaled_px(_LEFT_PADDING), 0.0),
    )
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return button


@dataclass(slots=True)
class IconListItem:
    text: str
    icon: object | None = None
    data: object | None = None
    row_height: int = 44
    selected_icon: object | None = None
    # Extra pre-normalized search texts (e.g. translations in every UI
    # language). ``set_search_text`` matches against these + the display text;
    # precomputing keeps per-keystroke filtering allocation-free.
    search_texts: tuple[str, ...] = ()


@dataclass
class _RowSpec:
    text: str
    icon: object | None
    selected_icon: object | None
    row_height: int
    button: Button
    custom: bool = False
    data_roles: dict[int, object] = field(default_factory=dict)
    normal_pixmap: QPixmap | None = None
    selected_pixmap: QPixmap | None = None
    # Pre-normalized search texts (display text + ``search_texts``) — computed
    # once at append so per-keystroke filtering never re-normalizes.
    normalized_texts: tuple[str, ...] = ()


class _ListItem:
    """Лёгкая прокси-обёртка над строкой-Button, повторяет нужный кусок
    item-like API (text/setIcon/data/setData/setSizeHint)."""

    def __init__(self, owner: Any, row_index: int) -> None:
        self._owner = owner
        self._row_index = row_index

    @property
    def _spec(self) -> _RowSpec | None:
        if self._row_index < 0:
            # Visible-index -1 is the no-results placeholder row.
            return self._owner._no_results_row
        if 0 <= self._row_index < len(self._owner._rows):
            return self._owner._rows[self._row_index]
        return None

    def text(self) -> str:
        spec = self._spec
        return spec.text if spec is not None else ""

    def setText(self, text: str) -> None:
        spec = self._spec
        if spec is None:
            return
        spec.text = text
        spec.button.setText(text)

    def setIcon(self, icon: object) -> None:
        spec = self._spec
        if spec is None:
            return
        normal_icon, selected_icon = _split_icon_pair(icon)
        spec.icon = normal_icon
        if selected_icon is not None:
            spec.selected_icon = selected_icon
        self._owner._refresh_row_icon(spec)

    def setSelectedIcon(self, icon: object | None) -> None:
        spec = self._spec
        if spec is None:
            return
        spec.selected_icon = icon
        self._owner._refresh_row_icon(spec)

    def setSizeHint(self, size: QSize) -> None:
        spec = self._spec
        if spec is None:
            return
        h = size.height() if isinstance(size, QSize) else int(size)
        if h > 0:
            spec.row_height = h
            spec.button.setFixedHeight(h)

    def data(self, role: int = Qt.ItemDataRole.UserRole) -> object | None:
        spec = self._spec
        if spec is None:
            return None
        return spec.data_roles.get(int(role))

    def setData(self, role: int, value: object) -> None:
        spec = self._spec
        if spec is None:
            return
        spec.data_roles[int(role)] = value
