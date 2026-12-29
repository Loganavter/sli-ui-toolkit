"""Button visual style API — mixin со всеми setX/getX визуальных атрибутов.

Включает: badge, underline, цвета (foreground/accent/border/background), content
(icon/text/rows), variant/density/corner radius/icon size, size hints,
flyout/footer/popup, а также dispatcher динамических Qt-properties.

Сам по себе класс не наследует QWidget — он подмешивается в Button и опирается
на инстансные атрибуты Button (self._foo) и базовые методы QWidget (update,
setProperty, setFixedSize…).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Callable, ClassVar, cast

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics
from PySide6.QtWidgets import QSizePolicy, QWidget

from sli_ui_toolkit.deprecations import BUTTON_PRIMARY_VARIANT, warn_deprecated
from sli_ui_toolkit.ui.managers.ui_font import paint_font
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.style_bridge import update_widget_style

from .content import RowsContent, resolve_content_insets


def normalize_content_padding(
    padding: float | tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    """CSS-margin-style normalization: single float applies to all four sides;
    a 4-tuple gives independent (left, top, right, bottom) insets — needed to
    e.g. reserve space only below content (icon/text) without moving it,
    which a uniform inset cannot do for already-centered content.
    """
    if isinstance(padding, (tuple, list)):
        if len(padding) != 4:
            raise ValueError(
                f"content_padding tuple must have 4 elements (left, top, right, bottom), got {len(padding)}"
            )
        left, top, right, bottom = padding
        return (max(0.0, float(left)), max(0.0, float(top)), max(0.0, float(right)), max(0.0, float(bottom)))
    value = max(0.0, float(padding))
    return (value, value, value, value)


def _normalize_underline_thickness(thickness: float | None) -> float | None:
    if thickness is None:
        return None
    return max(0.0, float(thickness))


class _ButtonStyleApi:
    """Mixin: визуальные атрибуты + dynamic Qt-property dispatch."""

    #: Map key ``background_color`` / ``set_background_color`` write: the
    #: button's own override slot, read back by ``getBackgroundColor`` and
    #: mirrored into ``_custom_bg_color`` (the field the painter layers read).
    BACKGROUND_TOKEN: ClassVar[str] = "button.background"

    # Declared here only so mypy can resolve them across the mixin split —
    # the real assignments/definitions live in Button.__init__ (button.py),
    # the sibling _ButtonEvents mixin (events.py), or QWidget itself.
    # Plain annotations only (no `= value`) so nothing is created at import
    # time — Button's own MRO still supplies the real objects at runtime.
    _show_underline: bool
    _has_text: bool
    _width_texts: tuple[str, ...]
    _gap_px: int
    _content_align: Qt.AlignmentFlag
    _content_padding: tuple[float, float, float, float]
    _background_color: QColor | None
    _custom_bg_color: QColor | None
    # TokenOverrideMixin members this mixin calls (Button supplies them).
    token_overrides: Callable[[], Mapping[str, QColor]]
    set_token_overrides: Callable[[Mapping[str, QColor | str]], None]
    clear_token_overrides: Callable[..., None]
    _token_override: Callable[[str], QColor | None]
    _controller: Any
    _checked: bool
    _rows: list[Any]
    _rows_compact: bool
    _design_fixed_size: tuple[int, int]
    _design_min_height: int | None
    _end_pointer_interaction: Callable[[], Any]
    update_region: Callable[..., None]
    _region_by_id: Callable[[str | None], Any]
    update: Callable[[], None]
    setProperty: Callable[[str, Any], bool]
    property: Callable[[str], Any]
    setMinimumWidth: Callable[[int], None]
    setMaximumWidth: Callable[[int], None]
    setMinimumHeight: Callable[[int], None]
    setMaximumHeight: Callable[[int], None]
    minimumHeight: Callable[[], int]
    setFixedSize: Callable[..., None]
    setFixedWidth: Callable[[int], None]
    setSizePolicy: Callable[..., None]
    sizePolicy: Callable[[], QSizePolicy]
    updateGeometry: Callable[[], None]
    width: Callable[[], int]
    rect: Callable[[], Any]
    mapFromGlobal: Callable[[Any], Any]

    # -------- badge --------

    def setBadge(self, num: int | str | None):
        self._badge = num
        self.update()

    set_display_number = setBadge

    def setBadgeStyle(
        self,
        *,
        filled: bool | None = None,
        bordered: bool | None = None,
        background_color: QColor | None = None,
        border_color: QColor | None = None,
        text_color: QColor | None = None,
    ):
        if filled is not None:
            self.setProperty("badgeFilled", bool(filled))
        if bordered is not None:
            self.setProperty("badgeBordered", bool(bordered))
        if background_color is not None:
            self.setProperty("badgeBackgroundColor", background_color)
        if border_color is not None:
            self.setProperty("badgeBorderColor", border_color)
        if text_color is not None:
            self.setProperty("badgeTextColor", text_color)
        self.update()

    set_badge_style = setBadgeStyle

    # -------- underline --------

    def setUnderlineColor(self, color: QColor | list | None):
        self._underline_config_color = color
        if isinstance(color, QColor):
            self.setProperty("underlineColor", color)
        elif isinstance(color, list):
            self.setProperty("underlineColor", color)
        elif color is None:
            self.setProperty("underlineColor", None)
        self.update()

    set_underline_color = setUnderlineColor

    def setUnderlineThickness(self, thickness: float | None):
        self._underline_thickness = _normalize_underline_thickness(thickness)
        self.setProperty("underlineThicknessPx", self._underline_thickness)
        self.update()

    set_underline_thickness = setUnderlineThickness

    def setUnderlineTongueReach(self, reach: float | None):
        self._underline_tongue_reach = None if reach is None else max(0.0, float(reach))
        self.setProperty("underlineTongueReachPx", self._underline_tongue_reach)
        self.update()

    set_underline_tongue_reach = setUnderlineTongueReach

    def setUnderlineRing(self, ring: bool):
        self._underline_ring = bool(ring)
        self.setProperty("underlineRing", self._underline_ring)
        self.update()

    set_underline_ring = setUnderlineRing

    def setUnderlineFade(self, fade: bool | None):
        self._underline_fade = None if fade is None else bool(fade)
        self.setProperty("underlineFade", self._underline_fade)
        self.update()

    set_underline_fade = setUnderlineFade

    def setShowUnderline(self, show: bool):
        if self._show_underline != show:
            self._show_underline = show
            self.setProperty("showUnderline", show)
            self.update()

    set_show_underline = setShowUnderline

    # -------- background / border / decoration colors --------

    def set_override_bg_color(self, color: QColor | None):
        """Set an exact base fill color (pixel-accurate normal layer).

        Unlike historically, this no longer freezes hover/pressed — set
        ``bg_locked=True`` when interaction overlays must be suppressed.
        """
        self._override_bg_color = color
        self.update()

    def set_bg_locked(self, locked: bool) -> None:
        """When True, paint base only (no hover/pressed/hover_color overlays)."""
        self._bg_locked = bool(locked)
        self.update()

    def is_bg_locked(self) -> bool:
        return bool(getattr(self, "_bg_locked", False))

    def set_hover_color(self, color: QColor | None) -> None:
        """Widget-level hover overlay color (feeds ``_main`` / context default).

        For multi-region buttons prefer per-region ``hover_color=`` or
        ``update_region(...);`` this setter also writes ``_main`` when present.
        """
        self._hover_color = QColor(color) if color is not None else None
        if self._region_by_id("_main") is not None:
            self.update_region("_main", hover_color=self._hover_color)
        else:
            self.update()

    def hover_color(self) -> QColor | None:
        return getattr(self, "_hover_color", None)

    def set_hover_compose(self, compose: str) -> None:
        """``replace`` (default) or ``stack`` — applied to every current region."""
        normalized = compose if compose in ("replace", "stack") else "replace"
        self._hover_compose = normalized
        for region in list(self._controller.regions):
            self.update_region(region.id, hover_compose=normalized)

    def hover_compose(self) -> str:
        return getattr(self, "_hover_compose", "replace")

    def set_background_color(self, color: QColor | None):
        """The button's own fill. ``None`` drops the override (variant fill returns).

        Writes the instance override map, so this and ``set_token_overrides``
        are one API: a later override call replaces the colour set here.
        """
        if color is None:
            self.clear_token_overrides(self.BACKGROUND_TOKEN)
        else:
            self.set_token_overrides({self.BACKGROUND_TOKEN: color})

    def getBackgroundColor(self) -> QColor | None:
        return self._token_override(self.BACKGROUND_TOKEN)

    def setBorderColor(self, color: QColor | None) -> None:
        self._border_color_override = color
        self.update()

    set_border_color = setBorderColor

    def borderColor(self) -> QColor | None:
        return self._border_color_override

    def set_show_strike_through(self, enabled: bool):
        self._show_strike_through = enabled
        self.update()

    # -------- ripple gradient --------

    def setRippleColors(
        self,
        color_from: QColor | None,
        color_to: QColor | None,
    ) -> None:
        """Включить градиент-режим ripple: волна от `color_from` к `color_to`.

        Если оба None — возврат к дефолтному overlay-ripple.
        """
        if color_from is None or color_to is None:
            self._ripple_color_from = None
            self._ripple_color_to = None
        else:
            self._ripple_color_from = QColor(color_from)
            self._ripple_color_to = QColor(color_to)

    set_ripple_colors = setRippleColors

    def clearRippleColors(self) -> None:
        self._ripple_color_from = None
        self._ripple_color_to = None

    clear_ripple_colors = clearRippleColors

    def _resolve_ripple_colors(self) -> tuple[QColor | None, QColor | None]:
        """Цвет волны на момент трига нажатия.

        Возвращает явно заданные `_ripple_color_from`/`_ripple_color_to`
        (через `setRippleColors`) либо `None, None` — дефолтный overlay-ripple.
        """
        from_color = getattr(self, "_ripple_color_from", None)
        to_color = getattr(self, "_ripple_color_to", None)
        if from_color is not None and to_color is not None:
            return from_color, to_color
        return None, None

    # -------- content (icon/text/rows) --------

    def setIcon(self, icon):
        if isinstance(icon, (tuple, list)) and len(icon) >= 2:
            self._icon_unchecked, self._icon_checked = icon[0], icon[1]
        else:
            self._icon_unchecked = self._icon_checked = icon
        self._sync_main_region(icon=icon)
        # An icon changes the hint (an icon-only button is icon + padding), and a hint measured before the icon arrives
        # stays at the standalone 36x36: a host's icon buttons then render a third smaller than stated (measured: a nav
        # rail at 55x45 became 36x36).
        self.updateGeometry()
        self.update()

    def setText(self, text: str):
        self._text = text
        self._sync_main_region(text=text)
        self._apply_text_geometry(bool(text))

    def setRows(self, rows, compact: bool = False):
        self._rows = rows or []
        self._rows_compact = compact
        self._sync_main_region(rows=self._rows)
        self._apply_text_geometry(bool(rows))
        self._sync_wrap_height_policy()

    def set_width_texts(self, texts: Sequence[str] | None) -> None:
        """Size hints follow the widest of these candidate labels.

        Picker-style anchors (``Button`` + ``SimpleOptionsFlyout``): pass
        every option label (with any persistent affix, e.g. ``" ▾"``) so
        the layout sizes the button to the longest option instead of the
        current text — the flyout card then matches via
        ``show_below(..., match_card_width=True)``. Measured with the
        button's paint font at hint time, so live ``UiScale`` changes
        re-derive the width through ``updateGeometry`` (no fixed width).
        ``None`` (default) disables: hints measure the current content only.
        """
        self._width_texts = tuple(str(t) for t in texts) if texts else ()
        self.updateGeometry()
        self.update()

    def width_texts(self) -> tuple[str, ...]:
        """Candidate labels feeding the width hints (``()`` = disabled)."""
        return tuple(getattr(self, "_width_texts", ()))

    _UNSET = object()

    def _sync_main_region(self, *, text=_UNSET, icon=_UNSET, rows=_UNSET) -> None:
        controller = getattr(self, "_controller", None)
        if controller is None:
            return
        for region in controller.regions:
            if region.id == "_main":
                if text is not self._UNSET:
                    region.text = text
                if icon is not self._UNSET:
                    region.icon = icon
                if rows is not self._UNSET:
                    region.rows = rows
                return

    def _apply_text_geometry(self, has_text: bool):
        had_text = self._has_text
        self._has_text = has_text
        if has_text and not had_text:
            self.setMinimumWidth(0)
            self.setMaximumWidth(16777215)
            self.setMinimumHeight(max(32, self.minimumHeight()))
            self.setMaximumHeight(16777215)
            # Only a button that has no radius of its own gets the default: a caller who passed `corner_radius=`
            # (RVE passes 10 for its design) had it overwritten the moment the label arrived - a 10 px rounded plate
            # rendered square (measured on every text button built with `text=""` and filled in later).
            if not getattr(self, "_corner_radius_explicit", False):
                self._corner_radius_px = 2
                self.setProperty("cornerRadiusPx", 2)
        elif not has_text and had_text:
            # Icon-only 36×36 design floor: recorded as the design fixed size
            # so ``on_scale_changed`` re-derives it at the live factor (a raw
            # ``setFixedSize(36, 36)`` was frozen once and never followed a
            # later UiScale change).
            self._design_fixed_size = (36, 36)
            self.setFixedSize(scaled_px(36), scaled_px(36))
            if not getattr(self, "_corner_radius_explicit", False):
                self._corner_radius_px = 6
                self.setProperty("cornerRadiusPx", 6)
        self.updateGeometry()
        self.update()

    # -------- misc visual state --------

    def setFlyoutOpen(self, is_open: bool):
        self._flyout_open = is_open
        if not is_open:
            # Hover ownership returns to the coordinator/next pointer event.
            # Never synthesize hover from the live cursor here: while the
            # flyout was open coordinator updates were suppressed, so both
            # state and region pointers must reset together.
            self._end_pointer_interaction()
        self.update()

    def setIconSize(self, size: QSize):
        """Qt's name for the painted icon box - and the box lives in the REGION spec, not in this field.

        Diagnosis (2026-11-22): the constructor passes ``icon_size`` into the main region spec, and the painter takes
        ``ctx.region_icon_size_px`` first (painter.py:113). The setter only wrote ``_icon_size_px`` and the property, so
        the region kept the construction value: a stated 35 px icon painted 22 px, while ``Button(icon_size=35)``
        painted 35. Traced by wrapping ``IconContent.draw``: region=22, ctx.icon=35, style=35, prop=35.
        """
        self._icon_size_px = max(1, int(min(size.width(), size.height())))
        self.setProperty("iconSizePx", self._icon_size_px)
        self.updateGeometry()
        controller = getattr(self, "_controller", None)
        for region in getattr(controller, "regions", ()) or ():
            if getattr(region, "id", None) == "_main":
                region.icon_size_px = self._icon_size_px
        self.update()

    def set_footer_mode(self, is_footer: bool):
        self._is_footer = is_footer
        self.update()

    def set_bottom_extension(self, factor: float):
        """Compat: no-op (handled inside paint if needed)."""
        pass

    # -------- size hints --------

    def _content_text_width(self) -> int:
        """Painted text width of the current content: the ``text=`` label or
        the widest ``rows=`` row, widened to the widest ``width_texts``
        candidate when set. Current content keeps its own measurement
        (design size × UiScale); candidates use ``measure_text_width`` with
        the button's paint font so hints stay correct at any scale."""
        widths: list[int] = []
        if self._has_text and self._text:
            widths.append(QFontMetrics(paint_font(cast(QWidget, self))).horizontalAdvance(self._text))
        elif self._rows:
            from sli_ui_toolkit.ui.managers.ui_font import measure_text_width, ui_font

            for row in self._rows:
                fm = QFontMetrics(
                    ui_font(
                        pixel_size=getattr(row, "size", None),
                        bold=(getattr(row, "weight", "normal") == "bold"),
                        family=getattr(row, "family", None),
                    )
                )
                widths.append(measure_text_width(fm, getattr(row, "text", "") or ""))
        for text in getattr(self, "_width_texts", ()):
            from sli_ui_toolkit.ui.managers.ui_font import measure_text_width

            widths.append(
                measure_text_width(QFontMetrics(paint_font(cast(QWidget, self))), text)
            )
        return max(widths) if widths else 0

    def sizeHint(self):
        text_w = self._content_text_width()
        icon_w = scaled_px(self._icon_size_px) + scaled_px(self._gap_px) if self._icon_unchecked else 0
        if self._has_text or self._rows or getattr(self, "_width_texts", ()):
            w = text_w + icon_w + scaled_px(24)
            fm = QFontMetrics(paint_font(self))
            h = max(scaled_px(32), fm.height() + scaled_px(16))
            if self._text_fit:
                w = self._fit_width(w)
            wrapped = self._wrapped_height_for_width(max(w, self.width()))
            if wrapped > h:
                h = wrapped
            return QSize(w, h)
        if self._icon_unchecked and not self._has_text and not self._rows:
            # An ICON-ONLY button sizes like Qt's QToolButton: the icon plus the content padding, with the standalone
            # 36 px floor as a minimum. The old rule returned 36x36 whatever the icon was, so a host that states an icon
            # size (a 35 px nav glyph in 55x45) got a smaller control and every icon row shifted.
            pad = self._content_padding
            # no icon→text gap here: there is no text to separate from
            w = max(scaled_px(36), scaled_px(self._icon_size_px) + scaled_px(int(pad[0]) + int(pad[2])))
            h = max(scaled_px(36), scaled_px(self._icon_size_px) + scaled_px(int(pad[1]) + int(pad[3])))
            return QSize(w, h)
        if self._has_wrapped_rows():
            # Region-only content (no ``text``/``rows``): the historic 36×36
            # floor stays, but wrapped rows lift the height so a host layout
            # can stretch the card past its design height.
            w = scaled_px(36)
            h = max(scaled_px(36), self._wrapped_height_for_width(max(w, self.width())))
            return QSize(w, h)
        return QSize(scaled_px(36), scaled_px(36))

    # -------- wrapped rows (height-for-width) --------

    def _iter_content_rows(self) -> list[Any]:
        """Every row reachable from this button (flat ``rows=`` + regions)."""
        rows = list(getattr(self, "_rows", []) or [])
        controller = getattr(self, "_controller", None)
        if controller is not None:
            for region in controller.regions:
                rows.extend(region.rows or [])
        return rows

    def _has_wrapped_rows(self) -> bool:
        return any(getattr(row, "wrap", False) for row in self._iter_content_rows())

    def _wrapped_height_for_width(self, width: int) -> int:
        """Painted height needed so wrapped rows are never clipped at ``width``.

        ``0`` when nothing wraps (keeps every existing metric untouched). For
        multi-region buttons the whole-button width is used for each region —
        a close upper bound of the region's available width, which avoids
        *under*-reserving height for the wrapping region.
        """
        if not self._has_wrapped_rows():
            return 0
        pad_l, pad_t, pad_r, pad_b = resolve_content_insets(self._content_padding)
        inner = max(1, int(width) - pad_l - pad_r)
        compact = bool(getattr(self, "_rows_compact", False))
        controller = getattr(self, "_controller", None)
        row_groups: list[list[Any]] = []
        if controller is not None:
            for region in controller.regions:
                rows = region.rows or (
                    list(self._rows) if region.id == "_main" else []
                )
                row_groups.append(list(rows))
        else:
            row_groups.append(list(self._rows))
        heights: list[int] = []
        for rows in row_groups:
            if not any(getattr(row, "wrap", False) for row in rows):
                continue
            content = RowsContent(rows=rows, compact=compact)
            heights.append(content.measure_height(inner) + int(pad_t) + int(pad_b))
        return max(heights) if heights else 0

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - QWidget virtual
        return self._has_wrapped_rows()

    def heightForWidth(self, width: int) -> int:  # noqa: N802 - QWidget virtual
        return max(scaled_px(32), self._wrapped_height_for_width(int(width)))

    def _sync_wrap_height_policy(self) -> None:
        """Relax a fixed design height into a floor when rows wrap.

        ``size=(0, 76)`` (and friends) historically call ``setFixedHeight``,
        which forbids the card from ever growing. A wrapping row needs the
        button to exceed that design height, so the fixed height becomes a
        minimum and the vertical policy allows growth (``heightForWidth``
        supplies the wrapped height to the layout).
        """
        if not self._has_wrapped_rows():
            return
        w, h = self._design_fixed_size
        if h > 0:
            self._design_min_height = max(self._design_min_height or 0, int(h))
            self._design_fixed_size = (w, 0)
        elif self._design_min_height is None:
            self._design_min_height = max(32, self.minimumHeight())
        self.setMinimumHeight(scaled_px(self._design_min_height))
        self.setMaximumHeight(16777215)
        w, _h = self._design_fixed_size
        if w > 0:
            self.setFixedWidth(scaled_px(w))
        policy = self.sizePolicy()
        policy.setHeightForWidth(True)
        policy.setVerticalPolicy(QSizePolicy.Policy.Minimum)
        self.setSizePolicy(policy)
        self.updateGeometry()

    def _fit_width(self, natural: int) -> int:
        """``text_fit=True``: grow with the parent row up to the natural
        text width, compress below it. Reads the parent layout's available
        width (margins + the siblings before this button), falling back to
        the natural width when there is no parent/layout. Pair with a
        trailing ``addStretch(1)`` in the row: a stretch/Expanding item
        right-anchors its widget in Qt, while a plain sizeHint keeps it
        left-anchored."""
        parent = cast(QWidget, self).parentWidget()
        layout = parent.layout() if parent is not None else None
        if layout is None:
            return natural
        left, _top, right, _bottom = cast("tuple[int, int, int, int]", layout.getContentsMargins())
        available = parent.width() - left - right
        spacing = layout.spacing()
        for i in range(layout.count()):
            item = layout.itemAt(i)
            if item.widget() is self:
                break
            if item.widget() is not None:
                available -= item.sizeHint().width() + spacing
        return max(scaled_px(36), min(natural, available))

    def minimumSizeHint(self):
        if self._text_fit:
            # The default minimum mirrors sizeHint; for text_fit that would
            # push a scroll content's minimum up to the full text width and
            # wedge the viewport (no compression). Keep the minimum tiny so
            # parent layouts can always shrink the button.
            return QSize(scaled_px(36), scaled_px(36))
        return self.sizeHint()

    # -------- variant / density / corner radius / icon size --------

    def getVariant(self) -> str:
        return self._variant

    def setVariant(self, variant: str):
        self._variant = str(variant or "default")
        if self._variant == "primary":
            warn_deprecated(BUTTON_PRIMARY_VARIANT, stacklevel=2)
            self._variant = "surface"
        self.setProperty("variant", self._variant)
        update_widget_style(self)

    def getDensity(self) -> str:
        return self._density

    def setDensity(self, density: str):
        self._density = str(density or "normal")
        self.setProperty("density", self._density)
        update_widget_style(self, update_geometry=True)

    def getIconSizePx(self) -> int:
        return int(self._icon_size_px)

    def setIconSizePx(self, size_px: int):
        size_px = max(1, int(size_px))
        if self._icon_size_px != size_px:
            self._icon_size_px = size_px
            self.setProperty("iconSizePx", size_px)
            update_widget_style(self, update_geometry=True)

    def getGap(self) -> int:
        return int(self._gap_px)

    def setGap(self, gap: int):
        gap = max(0, int(gap))
        if self._gap_px != gap:
            self._gap_px = gap
            self.update()

    def getContentAlign(self) -> Qt.AlignmentFlag:
        return self._content_align

    def setContentAlign(self, align: Qt.AlignmentFlag):
        if self._content_align != align:
            self._content_align = align
            self.update()

    def getContentPadding(self) -> tuple[float, float, float, float]:
        return self._content_padding

    def setContentPadding(self, padding: float | tuple[float, float, float, float]):
        padding = normalize_content_padding(padding)
        if self._content_padding != padding:
            self._content_padding = padding
            self.update()

    def getCornerRadiusPx(self) -> int:
        return int(self._corner_radius_px)

    def setCornerRadiusPx(self, radius_px: int):
        radius_px = max(0, int(radius_px))
        if self._corner_radius_px != radius_px:
            self._corner_radius_px = radius_px
            self.setProperty("cornerRadiusPx", self._corner_radius_px)
            update_widget_style(self)

    def getForegroundColor(self):
        return self._foreground_color

    def setForegroundColor(self, color):
        self._foreground_color = color
        self.setProperty("foregroundColor", color)
        update_widget_style(self)

    def getAccentColor(self):
        return self._accent_color

    def setAccentColor(self, color):
        self._accent_color = color
        self.setProperty("accentColor", color)
        update_widget_style(self)

    # -------- Qt dynamic property dispatcher --------

    def event(self, event):
        if event.type() == QEvent.Type.DynamicPropertyChange:
            name = event.propertyName().data().decode("utf-8", errors="ignore")
            self._handle_property_change(name)
        from PySide6.QtWidgets import QWidget
        return QWidget.event(self, event)

    def _handle_property_change(self, name: str):
        needs_geometry = False
        if name == "variant":
            self._variant = str(self.property("variant") or self._variant)
        elif name == "density":
            self._density = str(self.property("density") or self._density)
            needs_geometry = True
        elif name == "iconSizePx":
            self._icon_size_px = max(1, int(self.property("iconSizePx") or self._icon_size_px))
            needs_geometry = True
        elif name == "cornerRadiusPx":
            raw_radius = self.property("cornerRadiusPx")
            if raw_radius is not None:
                self._corner_radius_px = max(0, int(raw_radius))
        elif name in {"foregroundColor", "textColor"}:
            self._foreground_color = self.property(name) or self._foreground_color
        elif name == "backgroundColor":
            self._background_color = self.property("backgroundColor") or self._background_color
        elif name == "accentColor":
            self._accent_color = self.property("accentColor") or self._accent_color
        elif name == "underlineColor":
            self._underline_config_color = self.property("underlineColor")
        elif name == "showUnderline":
            self._show_underline = bool(self.property("showUnderline"))
        elif name == "underlineThicknessPx":
            value = self.property("underlineThicknessPx")
            self._underline_thickness = _normalize_underline_thickness(value)
        elif name == "underlineTongueReachPx":
            value = self.property("underlineTongueReachPx")
            self._underline_tongue_reach = None if value is None else max(0.0, float(value))
        elif name == "underlineRing":
            self._underline_ring = bool(self.property("underlineRing"))
        elif name == "underlineFade":
            value = self.property("underlineFade")
            self._underline_fade = None if value is None else bool(value)
        else:
            return
        update_widget_style(self, update_geometry=needs_geometry)

    def _is_strike_through(self) -> bool:
        return self._show_strike_through and self._checked
