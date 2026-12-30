"""TopTabBar — horizontal content-section tab strip."""

# token-family: button — the bar paints the button variant's tab states; the dialog/list_item borrows are baselined.
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Iterable

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QHelpEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QToolTip, QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.atomic.focus_ring import paint_focus_ring_rect
from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import MinimalistScrollBar
from sli_ui_toolkit.ui.managers.ui_font import paint_font
from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_FONT, AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.ui.widgets.buttons import DrawContext, Layer
from sli_ui_toolkit.ui.widgets.buttons.button import Button
from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState
from sli_ui_toolkit.ui.widgets.helpers.accessibility import (
    install_roving_accessible_description,
    update_roving_accessible_description,
)
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import (
    crisp_stroke_rect,
    rounded_rect_path,
)
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    TokenOverrideMixin,
    resolve_optional_token,
)
from sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip import CloseButtonPolicy
from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.style import TabStyle
from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.constants import (
    DEFAULT_TAB_RADIUS,
    INDICATOR_H,
    TAB_BAR_H_MARGIN,
    TAB_CLOSE_MARGIN,
    TAB_H_PAD,
    TAB_MIN_WIDTH,
    TAB_SPACING,
)
from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.items import TabItem, TabSpec, TopTabItem
from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.tab_button import TopTabButton
from sli_ui_toolkit.ui.widgets.text.elide import elide_to_width
from sli_ui_toolkit.ui.widgets.text.plain import paint_plain_block



class _CloseXLayer(Layer):
    """Painted close (X) glyph with internal padding (no icon asset needed)."""

    def draw(self, ctx: DrawContext, tm: ThemeManager) -> None:
        widget = ctx.widget
        color = resolve_optional_token(widget, "dialog.text")
        if color is None or not color.isValid():
            color = QColor(0, 0, 0, 140)
        p = ctx.painter
        p.setPen(QPen(QColor(color), 1.5))
        inset = widget.width() * 0.3
        x0, y0 = inset, inset
        x1, y1 = widget.width() - inset, widget.height() - inset
        p.drawLine(QPointF(x0, y0), QPointF(x1, y1))
        p.drawLine(QPointF(x0, y1), QPointF(x1, y0))


def _button_is_hovered(widget) -> bool:
    """True when *widget* is a toolkit Button in the explicit HOVERED state."""
    region_states = getattr(widget, "region_states", None)
    if not callable(region_states):
        return False
    try:
        return ButtonState.HOVERED in region_states("_main")
    except Exception:
        return False


class _CloseSlotBackgroundLayer(Layer):
    """Close-slot background following the TAB BAR's state (the adaptive-tab
    ``close_slot_background_color`` contract): selected tabs use the tab
    background, the hovered tab the hover token, otherwise transparent. When
    the close button itself is hovered the slot darkens one step, so the X
    reacts visibly even while its tab is already hovered. Both states are
    explicit ButtonState values owned by Button/HoverCoordinator; paint never
    reads the global cursor."""

    def draw(self, ctx: DrawContext, tm: ThemeManager) -> None:
        bar = ctx.widget.parentWidget()
        while bar is not None and not hasattr(bar, "close_slot_background_color_for"):
            bar = bar.parentWidget()
        if bar is None:
            return
        color = bar.close_slot_background_color_for(ctx.widget.parentWidget())
        if color is None or color.alpha() <= 0:
            return
        if _button_is_hovered(ctx.widget):
            color = QColor(color).darker(115)
        p = ctx.painter
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        radius = scaled_px(5)
        p.drawRoundedRect(ctx.rect, radius, radius)


def _relative_luminance(colour: QColor) -> float:
    """WCAG 2.x relative luminance of an sRGB colour."""
    def channel(value: int) -> float:
        c = max(0.0, min(1.0, float(value) / 255.0))
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return (0.2126 * channel(colour.red()) + 0.7152 * channel(colour.green())
            + 0.0722 * channel(colour.blue()))


def _contrast_ratio(first: QColor, second: QColor) -> float:
    """WCAG 2.x contrast ratio between two colours."""
    a, b = _relative_luminance(first), _relative_luminance(second)
    lighter, darker = max(a, b), min(a, b)
    return (lighter + 0.05) / (darker + 0.05)


def _draw_centered_label(painter: QPainter, rect: QRect, text: str, font: QFont) -> None:
    """Draw a label with an already-resolved font through the shared plain helper."""
    painter.setFont(font)
    paint_plain_block(
        painter, rect, font, text, Qt.AlignmentFlag.AlignCenter, wrap=False
    )


class _PaintedTabHandle:
    """Non-widget stand-in for one tab in painted mode.

    Painted tabs have no child ``Button``/``TopTabButton``: the bar owns their
    geometry and paints them. This handle keeps the small surface the rest of
    the toolkit already relies on -- ``TabItem.setText`` calls ``setText`` /
    ``updateGeometry``, and the pane-chrome mapper (``chrome.py``) calls
    ``window`` / ``mapTo`` / ``rect`` / ``width`` -- without putting a widget in
    the tree. Geometry calls read the bar's painted rect for this index, so the
    folder-tab join cover and close slot stay in sync with what was painted.
    """

    __slots__ = ("_bar", "_index")

    def __init__(self, bar: "TopTabBar", index: int) -> None:
        self._bar = bar
        self._index = index

    @property
    def _hovered(self) -> bool:
        """Painted hover mirror, derived from the bar's widget-local index."""
        return self._bar._hover_index == self._index

    # -- TabItem contract ---------------------------------------------------
    def setText(self, text: str) -> None:  # noqa: N802 - Qt-style spelling
        self._bar._on_painted_tab_text(self._index, str(text))

    def updateGeometry(self) -> None:  # noqa: N802
        self._bar._reflow_painted_tabs()

    def update(self) -> None:  # noqa: N802
        self._bar.update()

    # -- geometry contract (read by chrome.py) -----------------------------
    def rect(self) -> QRect:  # noqa: N802
        return self._bar._painted_tab_rect(self._index)

    def geometry(self) -> QRect:  # noqa: N802
        return self.rect()

    def width(self) -> int:  # noqa: N802
        return self.rect().width()

    def window(self):  # noqa: N802
        return self._bar.window()

    def mapTo(self, target, point):  # noqa: N802
        # Painted rects are in bar-local coordinates; mapping through the bar
        # puts them in the same coordinate system a real tab button occupied.
        return self._bar.mapTo(target, point)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._bar._painted_tab_width(self._index), self._bar._scaled_tab_height())

    def minimumWidth(self) -> int:  # noqa: N802
        return 0  # a fixed-width tab has no extra minimum (mirrors a plain QWidget)

    # -- test/compat conveniences (no-op where selection is bar-owned) -----
    def click(self) -> None:  # noqa: N802
        self._bar._on_tab_clicked(self._index)

    def isChecked(self) -> bool:  # noqa: N802
        return self._bar.currentIndex() == self._index

    def setChecked(self, _checked: bool) -> None:  # noqa: N802
        pass  # selection is owned by the bar, not a per-tab widget

    def set_selected(self, _selected: bool) -> None:
        self._bar.update()

    def set_show_indicator(self, _show: bool) -> None:
        pass

    def focusPolicy(self):  # noqa: N802
        return Qt.FocusPolicy.NoFocus  # the bar itself is the single tab stop

    def setFocusPolicy(self, *_args, **_kwargs) -> None:  # noqa: N802
        pass

    def setAccessibleName(self, *_args, **_kwargs) -> None:  # noqa: N802
        pass

    def setAccessibleDescription(self, *_args, **_kwargs) -> None:  # noqa: N802
        pass

    def setSizePolicy(self, *_args, **_kwargs) -> None:  # noqa: N802
        pass

    def setFixedHeight(self, *_args, **_kwargs) -> None:  # noqa: N802
        pass

    def setFixedWidth(self, *_args, **_kwargs) -> None:  # noqa: N802
        pass

    def setMinimumWidth(self, *_args, **_kwargs) -> None:  # noqa: N802
        pass

    def setBorderColor(self, *_args, **_kwargs) -> None:  # noqa: N802
        pass

    def setForegroundColor(self, *_args, **_kwargs) -> None:  # noqa: N802
        pass

    def installEventFilter(self, *_args, **_kwargs) -> None:  # noqa: N802
        pass

    def hide(self) -> None:  # noqa: N802
        pass

    def setParent(self, *_args, **_kwargs) -> None:  # noqa: N802
        pass

    def deleteLater(self) -> None:  # noqa: N802
        pass


class TopTabBar(QWidget, TokenOverrideMixin):
    """Horizontal content-section tab strip (IconListWidget axis twin)."""

    currentChanged = Signal(int)
    currentItemChanged = Signal(object, object)
    #: emitted when a tab's close (X) region is clicked (disabled by default)
    tabCloseRequested = Signal(int)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        tab_height: int = 32,
        expand_tabs: bool = False,
        show_indicator: bool = False,
        corner_radius: int = DEFAULT_TAB_RADIUS,
        close_policy: CloseButtonPolicy = CloseButtonPolicy.NONE,
        close_zone: int = 20,
        style: "TabStyle | None" = None,
        tab_factory=None,
        painted_tabs: bool = False,
    ) -> None:
        super().__init__(parent)
        #: `factory(text, tab_height, style) -> QWidget` lets the HOST build its own tab button. The bar then only wires
        #: it (checked state, click routing, width policy) and leaves its look and its height to the caller - the
        #: alternative was a knob per visual detail, with the bar guessing what the host wanted.
        self._tab_factory = tab_factory
        #: Opt-in painted mode: the bar paints every tab in its own paintEvent and owns geometry/hit-testing, so it
        #: creates NO per-tab child Button/TopTabButton. A host that passes `tab_factory` keeps the child-button path
        #: regardless (the factory is the compatibility fallback for hosts that need their own tab widgets).
        self._painted_tabs = bool(painted_tabs) and tab_factory is None
        self._painted_widths: list[int] = []
        self._painted_rects: list[QRect] = []
        self._pressed_index: int = -1
        self._pressed_close: bool = False
        self._tab_height = int(tab_height)
        self._expand_tabs = bool(expand_tabs)
        self._show_indicator = bool(show_indicator)
        self._corner_radius = int(corner_radius)
        self._close_policy = CloseButtonPolicy(close_policy)
        self._close_zone = max(0, int(close_zone))
        self._style = style or TabStyle()
        self._close_size = max(12, min(int(close_zone), self._tab_height))
        self._tabs: list[TabSpec] = []
        self._current_index: int = -1
        #: focus follows the same index the adaptive tab strip uses: arrows
        #: move it WITHOUT activating, only the activation keys select.
        self._focused_index: int = -1
        #: Keyboard-only ring modality (matches Button's FocusLayer): a mouse click focuses the bar without a ring.
        self._keyboard_focus: bool = False
        #: Close glyph under the pointer, so the painted path can show the child Button's hover wash.
        self._hover_close_index: int = -1
        #: tab index under the cursor (the bar owns hover, adaptive-style:
        #: the close slots derive their background from it)
        self._hover_index: int = -1
        #: Optional veto consulted BEFORE a user gesture (click, Enter/Space on the focused tab)
        #: switches away from the current tab; returning False keeps the current tab and emits
        #: nothing. Programmatic `setCurrentIndex` never consults it. None = no veto.
        self._tab_change_guard: Callable[[int], bool] | None = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Tabs")
        install_roving_accessible_description(
            self,
            "Left and Right move between tabs, Home and End jump to the ends, "
            "Enter or Space selects the focused tab, Delete closes it.",
        )
        self.setMouseTracking(True)

        # Fixed-width strip inside a stretchable host: QHBoxLayout must never
        # compress Fixed tab buttons into each other when the bar is narrower
        # than its content (that yields negative gaps / overlapping chrome).
        self.setSizePolicy(
            QSizePolicy.Policy.MinimumExpanding,
            QSizePolicy.Policy.Fixed,
        )
        self._strip = QWidget(self)
        self._strip.setObjectName("TopTabStrip")
        self._strip.setSizePolicy(
            QSizePolicy.Policy.Fixed,
            QSizePolicy.Policy.Fixed,
        )
        layout = QHBoxLayout(self._strip)
        layout.setContentsMargins(TAB_BAR_H_MARGIN, 0, TAB_BAR_H_MARGIN, 0)
        layout.setSpacing(self._style.tab_spacing(TAB_SPACING))
        self._layout = layout

        self._h_offset = 0
        self._hovering = False
        self._hovered_widgets: set[QWidget] = set()
        self.setMouseTracking(True)
        self._h_scroll = MinimalistScrollBar(Qt.Orientation.Horizontal, self)
        self._h_scroll.set_animated_visible(False)
        self._h_scroll.valueChanged.connect(self._on_h_scroll)
        # The wheel over the overflow bar must scroll the strip through the
        # bar's own wheelEvent (same delta and step as over the tabs), not
        # QScrollBar's stock singleStep line step.
        self._h_scroll.installEventFilter(self)
        self._sync_strip_geometry()

        try:
            ThemeManager.get_instance().theme_changed.connect(self._on_theme_changed)
        except Exception:
            pass
        try:
            # Tab widths re-fit from ``sizeHint()`` (painted text metrics), so
            # a font landing late must re-flow too, not only a scale change.
            connect_ui_metrics(
                self, self._on_scale_changed, axes=frozenset({AXIS_FONT, AXIS_SCALE})
            )
        except Exception:
            pass

    def set_items(self, items: Iterable[TopTabItem | str | tuple]) -> None:
        self.clear()
        for item in items:
            if isinstance(item, TopTabItem):
                self.add_item(item.text, data=item.data)
            elif isinstance(item, tuple):
                text = str(item[0]) if item else ""
                data = item[1] if len(item) > 1 else None
                self.add_item(text, data=data)
            else:
                self.add_item(str(item))

    def add_item(self, text: str, data: object | None = None) -> TabItem:
        closable = self._close_policy is not CloseButtonPolicy.NONE
        tab_height = self._scaled_tab_height()
        index = len(self._tabs)
        # A painted handle is deliberately not a QWidget; the child path is a
        # host-built QWidget. `Any` keeps the shared wiring readable and lets
        # the non-widget handle flow into TabSpec (whose field is annotated as
        # the built-in button we cannot change from this module).
        button: Any
        if self._painted_tabs:
            # Painted mode creates NO per-tab child widget: the bar paints and
            # hit-tests the tab, the handle carries only the geometry/text
            # surface TabItem and the pane-chrome mapper already rely on.
            button = _PaintedTabHandle(self, index)
        elif self._tab_factory is not None:
            button = self._tab_factory(text, tab_height, self._style)
        else:
            button = TopTabButton(
                text=text,
            toggle=True,
            size=(0, tab_height),
            variant="top_tab",
            corner_radii=(
                self._style.tab_radius(self._corner_radius),
                self._style.tab_radius(self._corner_radius),
                0,
                0,
            ),
            flat=self._style.flat,
            style=self._style,
                close_zone=(
                    self._scaled_close_size() + TAB_CLOSE_MARGIN if closable else 0
                ),
            )
        if hasattr(button, "set_show_indicator"):
            button.set_show_indicator(self._show_indicator)
        # Keyboard reachability: each tab is a real tab stop, so the Button's
        # FocusLayer paints the ring (mouse focus stays ring-free) and its
        # keyPressEvent handles Enter/Space activation. The bar handles the
        # movement keys through its event filter on these buttons.
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        button.setAccessibleName(text)
        button.setAccessibleDescription(
            "Left and Right move between tabs, Home and End jump to the ends, "
            "Enter or Space selects this tab."
            + (" Delete closes it." if closable else "")
        )
        if not self._painted_tabs and self._tab_factory is None:
            # The built-in button is fixed to the strip's height; a host-built one states its own (that is the point).
            button.setFixedHeight(tab_height)
        if self._expand_tabs:
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setMinimumWidth(self._style.tab_min_width(TAB_MIN_WIDTH))
        else:
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            button.setFixedWidth(button.sizeHint().width())

        tab = TabSpec(text=text, button=button)
        if data is not None:
            tab.data_roles[int(Qt.ItemDataRole.UserRole)] = data
        self._tabs.append(tab)

        if not self._painted_tabs:
            button.clicked.connect(lambda _i=index: self._on_tab_clicked(_i))
            button.installEventFilter(self)
            self._layout.addWidget(button)
            self._sync_h_scroll()

        if closable and not self._painted_tabs:
            # Embedded in the tab's right edge (adaptive-tab close-slot
            # mechanics): the close button is a child of the tab button; its
            # background follows the tab's state, not its own hover.
            close_button = Button(
                size=(self._scaled_close_size(), self._scaled_close_size()),
                corner_radius=5,
                variant="default",
                layers=[_CloseSlotBackgroundLayer(), _CloseXLayer()],
            )
            close_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            close_button.setToolTip("Close")
            close_button.clicked.connect(
                lambda _i=index: self.tabCloseRequested.emit(_i)
            )
            button.attach_close_button(close_button)
            tab.close_button = close_button

        if self._painted_tabs:
            self._reflow_painted_tabs()
        else:
            self._sync_strip_geometry()
        self._update_accessible_description()
        return TabItem(self, index)

    def clear(self) -> None:
        if not self._painted_tabs:
            for tab in self._tabs:
                self._hovered_widgets.discard(tab.button)
                if tab.close_button is not None:
                    self._hovered_widgets.discard(tab.close_button)
                tab.button.hide()
                tab.button.setParent(None)
                tab.button.deleteLater()
                close_button = tab.close_button
                if close_button is not None:
                    close_button.hide()
                    close_button.setParent(None)
                    close_button.deleteLater()
            self._hovering = bool(self._hovered_widgets)
        self._tabs.clear()
        prev = self._current_index
        self._current_index = -1
        self._focused_index = -1
        self._hover_index = -1
        self._hover_close_index = -1
        self._pressed_index = -1
        if self._painted_tabs:
            self._reflow_painted_tabs()
        else:
            self._sync_strip_geometry()
        self._update_accessible_description()
        if prev != -1:
            self.currentChanged.emit(-1)
            self.currentItemChanged.emit(None, None)

    def count(self) -> int:
        return len(self._tabs)

    def item(self, idx: int) -> TabItem | None:
        if 0 <= idx < len(self._tabs):
            return TabItem(self, idx)
        return None

    def currentIndex(self) -> int:
        return self._current_index

    def setCurrentIndex(self, idx: int) -> None:
        if idx < 0 or idx >= len(self._tabs):
            idx = -1
        if idx == self._current_index:
            return
        prev = self._current_index
        self._current_index = idx
        if idx >= 0:
            self._focused_index = idx
        self._update_accessible_description()
        if self._painted_tabs:
            # Selection is a paint state; the handles carry no per-tab widget.
            self.update()
        else:
            for i, tab in enumerate(self._tabs):
                selected = i == idx
                # `set_selected` is the built-in button's spelling of "checked" plus its plate; a HOST-built button only has
                # the Qt API, and the bar must not require its own class back (`tab_factory`).
                if hasattr(tab.button, "set_selected"):
                    tab.button.set_selected(selected)
                else:
                    tab.button.setChecked(selected)
                self._sync_tab_chrome(tab, selected)
        prev_item = TabItem(self, prev) if 0 <= prev < len(self._tabs) else None
        curr_item = TabItem(self, idx) if 0 <= idx < len(self._tabs) else None
        self.currentChanged.emit(idx)
        self.currentItemChanged.emit(curr_item, prev_item)

    currentRow = currentIndex
    setCurrentRow = setCurrentIndex

    def set_tab_change_guard(self, guard: Callable[[int], bool] | None) -> None:
        """Install (or clear, with None) the veto consulted before a user-gesture tab switch.

        The guard receives the target index and answers True to allow the switch, False to
        stay. It runs synchronously inside the click/activation handling, before any index
        changes or signal fires - a host with unsaved state asks its Apply/Discard/Stay
        question there instead of switching first and reverting after. Programmatic
        `setCurrentIndex` bypasses the guard by design.
        """
        self._tab_change_guard = guard

    def _change_allowed(self, index: int) -> bool:
        return self._tab_change_guard is None or bool(self._tab_change_guard(index))

    # -- keyboard navigation (adaptive-tab contract) ------------------------

    def _focusedTab(self) -> int:  # noqa: N802 - mirror the adaptive strip's name
        if 0 <= self._focused_index < len(self._tabs):
            return self._focused_index
        return self._current_index

    def _set_focused_index(self, index: int) -> None:
        """Move the keyboard focus marker (never the selection)."""
        count = len(self._tabs)
        if count == 0:
            return
        self._focused_index = max(0, min(count - 1, index))
        button = self._tabs[self._focused_index].button
        if button.focusPolicy() != Qt.FocusPolicy.NoFocus:
            button.setFocus(Qt.FocusReason.OtherFocusReason)
        self._update_accessible_description()
        if self._painted_tabs:
            self.update()  # the focus ring is painted on the focused tab

    def _update_accessible_description(self) -> None:
        index = self._focusedTab() if self._tabs else -1
        name = self._tabs[index].text if 0 <= index < len(self._tabs) else ""
        update_roving_accessible_description(self, "Focused tab", name)

    def _move_focus(self, delta: int) -> None:
        base = self._focusedTab()
        if base < 0:
            base = 0
        self._set_focused_index(base + delta)

    def _activate_focused(self) -> bool:
        index = self._focusedTab()
        if 0 <= index < len(self._tabs) and index != self._current_index:
            if not self._change_allowed(index):
                return False
            self.setCurrentIndex(index)
            return True
        return False

    def _handle_tab_action_key(self, watched, event) -> bool:
        """Consume the non-navigation tab actions (Delete/Backspace close)."""
        key = event.key()
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            index = next(
                (i for i, tab in enumerate(self._tabs) if tab.button is watched),
                self._focusedTab(),
            )
            if 0 <= index < len(self._tabs):
                self.tabCloseRequested.emit(index)
                return True
        return False

    def activate(self) -> None:
        self._activate_focused()

    def navigation_caret_command(self, key: int) -> bool:
        """Canonical CARET hook: Left/Right/Home/End move the tab cursor."""
        if not self._tabs:
            return False
        key_int = int(key)
        if key_int in (int(Qt.Key.Key_Left), int(Qt.Key.Key_Right)):
            self._keyboard_focus = True
            self.update()
            self._move_focus(-1 if key_int == int(Qt.Key.Key_Left) else 1)
            return True
        if key_int == int(Qt.Key.Key_Home):
            self._keyboard_focus = True
            self.update()
            self._set_focused_index(0)
            return True
        if key_int == int(Qt.Key.Key_End):
            self._keyboard_focus = True
            self.update()
            self._set_focused_index(len(self._tabs) - 1)
            return True
        return False

    def _navigation_bar_control(self):
        from sli_ui_toolkit.ui.managers.navigation_model import (
            ControlCapability,
            NavigationControl,
        )

        return NavigationControl(
            self,
            capabilities={
                ControlCapability.ACTIVATION,
                ControlCapability.CARET,
            },
            on_activate=self._activate_focused,
        )

    def _tab_button_caret(self, button, key: int) -> bool:
        index = next(
            (i for i, tab in enumerate(self._tabs) if tab.button is button),
            self._focusedTab(),
        )
        key_int = int(key)
        if key_int == int(Qt.Key.Key_Left):
            self._keyboard_focus = True
            self.update()
            self._move_focus(-1)
            return True
        if key_int == int(Qt.Key.Key_Right):
            self._keyboard_focus = True
            self.update()
            self._move_focus(1)
            return True
        if key_int == int(Qt.Key.Key_Home):
            self._keyboard_focus = True
            self.update()
            self._set_focused_index(0)
            return True
        if key_int == int(Qt.Key.Key_End):
            self._keyboard_focus = True
            self.update()
            self._set_focused_index(len(self._tabs) - 1)
            return True
        return False

    def _navigation_tab_rows(self):
        from sli_ui_toolkit.ui.managers.navigation_model import (
            ControlCapability,
            NavigationControl,
        )

        if self._painted_tabs:
            return []
        row = []
        for tab in self._tabs:
            button = getattr(tab, "button", None)
            if isinstance(button, QWidget):
                row.append(
                    NavigationControl(
                        button,
                        capabilities={ControlCapability.CARET},
                        on_caret=lambda key, b=button: self._tab_button_caret(b, key),
                    )
                )
        return [row] if row else []

    def _declare_navigation_surface(self) -> None:
        from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
        from sli_ui_toolkit.ui.managers.navigation_model import NavigationRegion

        NavigationManager.get_instance().declare_surface(
            self,
            [
                NavigationRegion(
                    layout="rows",
                    id="tab-bar",
                    rows=lambda: [[self._navigation_bar_control()]],
                    edges={
                        "up": "yield",
                        "down": "yield",
                        "left": "yield",
                        "right": "yield",
                    },
                ),
                NavigationRegion(
                    layout="rows",
                    id="tabs",
                    rows=self._navigation_tab_rows,
                    edges={"up": "yield", "down": "yield"},
                ),
            ],
            kind="base",
        )

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._tabs and self._handle_tab_action_key(
            self._tabs[self._focusedTab()].button, event
        ):
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            if self._activate_focused():
                event.accept()
                return
        super().keyPressEvent(event)

    # -- hover (bar-owned, adaptive-tab contract) ---------------------------

    def _tab_at(self, local_pos) -> int:
        if self._painted_tabs:
            for index, rect in enumerate(self._painted_rects):
                if rect.contains(local_pos):
                    return index
            return -1
        for index, tab in enumerate(self._tabs):
            if tab.button.geometry().contains(local_pos):
                return index
        return -1

    def _set_hover_index(self, index: int) -> None:
        # Painted tabs have no child Button, so the bar owns their single
        # widget-local hover index. Real child tabs are hovered by Button +
        # HoverCoordinator and must not be written from here.
        if not self._painted_tabs:
            return
        if index == self._hover_index:
            return
        self._hover_index = index
        self.update()

    def _update_hover_at(self, local_pos: QPoint) -> None:
        if not self._painted_tabs:
            return
        index = (
            self._tab_at(local_pos)
            if self.rect().contains(local_pos)
            else -1
        )
        self._set_hover_index(index)
        close_index = (
            index if index >= 0 and self._close_hit(index, local_pos) else -1
        )
        if close_index != self._hover_close_index:
            self._hover_close_index = close_index
            self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._painted_tabs:
            self._update_hover_at(event.position().toPoint())
        super().mouseMoveEvent(event)

    @staticmethod
    def _tab_button_is_hovered(tab: TabSpec) -> bool:
        button = tab.button
        region_states = getattr(button, "region_states", None)
        if callable(region_states):
            return ButtonState.HOVERED in region_states("_main")
        return bool(getattr(button, "_hovered", False))

    def close_slot_background_color_for(self, tab_button) -> QColor | None:
        """Slot fill derived from the tab's selected/hovered state."""
        for index, tab in enumerate(self._tabs):
            if tab.button is not tab_button:
                continue
            if index == self.currentIndex():
                color = resolve_optional_token(self, "surface.background")
                if color is None:
                    color = resolve_optional_token(self, "Window")
            elif self._tab_button_is_hovered(tab):
                color = resolve_optional_token(self, "button.toggle.background.hover")
                if color is None:
                    color = resolve_optional_token(self, "list_item.background.hover")
            else:
                return None
            return QColor(color) if color is not None else None
        return None

    def tabText(self, idx: int) -> str:
        item = self.item(idx)
        return item.text() if item is not None else ""

    def setTabText(self, idx: int, text: str) -> None:
        item = self.item(idx)
        if item is None:
            return
        if self._painted_tabs:
            # TabItem.setText -> handle.setText -> _on_painted_tab_text reflows.
            item.setText(text)
            self._reflow_painted_tabs()
            self._update_accessible_description()
            return
        item.setText(text)
        if not self._expand_tabs and 0 <= idx < len(self._tabs):
            button = self._tabs[idx].button
            button.setFixedWidth(button.sizeHint().width())
        self._sync_strip_geometry()
        self._update_accessible_description()

    def tabData(self, idx: int) -> object | None:
        item = self.item(idx)
        return item.data() if item is not None else None

    def setTabData(self, idx: int, value: object) -> None:
        item = self.item(idx)
        if item is not None:
            item.setData(Qt.ItemDataRole.UserRole, value)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().showEvent(event)
        self._sync_h_scroll()
        self._declare_navigation_surface()

    def _set_subtree_hovered(self, widget: QWidget, hovered: bool) -> None:
        if hovered:
            self._hovered_widgets.add(widget)
        else:
            self._hovered_widgets.discard(widget)
        was_hovering = self._hovering
        self._hovering = bool(self._hovered_widgets)
        if self._hovering != was_hovering:
            self._sync_h_scroll()

    def enterEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._set_subtree_hovered(self, True)
        if self._painted_tabs:
            position = getattr(event, "position", None)
            if callable(position):
                self._update_hover_at(position().toPoint())
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._set_subtree_hovered(self, False)
        if self._painted_tabs:
            self._set_hover_index(-1)
            if self._hover_close_index != -1:
                self._hover_close_index = -1
                self.update()
        super().leaveEvent(event)

    def event(self, event) -> bool:  # noqa: N802 - Qt API
        if (
            self._painted_tabs
            and event.type() == QEvent.Type.ToolTip
            and isinstance(event, QHelpEvent)
        ):
            local = self.mapFromGlobal(event.globalPos())
            for index in range(len(self._tabs)):
                if self._close_hit(index, local):
                    QToolTip.showText(event.globalPos(), "Close", self)
                    return True
            QToolTip.hideText()
            return True
        return super().event(event)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt API
        if watched is self._h_scroll and event.type() == QEvent.Type.Wheel:
            self.wheelEvent(event)
            return bool(event.isAccepted())
        # A tab is a CHILD: hovering it sends the bar a `Leave`, so the strip
        # tracks each child's own Enter/Leave and only clears the child that
        # actually left (leaving one child never clears another hovered one).
        if watched is not self and event.type() == QEvent.Type.Enter:
            self._set_subtree_hovered(watched, True)
        elif watched is not self and event.type() == QEvent.Type.Leave:
            self._set_subtree_hovered(watched, False)
        elif watched is not self and event.type() == QEvent.Type.FocusIn:
            # A tab can also receive focus directly (Tab key); keep the
            # stripped index in sync so the next arrow starts from there.
            for index, tab in enumerate(self._tabs):
                if tab.button is watched:
                    self._focused_index = index
                    self._update_accessible_description()
                    break
        elif (
            watched is not self
            and event.type() == QEvent.Type.KeyPress
            and self._handle_tab_action_key(watched, event)
        ):
            return True
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API
        """Shrink the tabs to fit instead of hiding the last ones.

        A bar narrower than its content used to clip the overflowing tabs with no affordance at all - the host's last tab
        ("Log") simply disappeared behind the pane. Now the redundant width is taken from each tab proportionally down to
        a floor, and the label elides; every tab stays reachable at any width.
        """
        super().resizeEvent(event)
        if self._painted_tabs:
            # Widths are font/label facts cached by _painted_widths; a bar resize only changes the viewport/scroll
            # range and the rects' offset, never every tab's natural width. Recomputing font metrics here repeated for
            # every splitter pixel (measured in RVE: 60 resizes per gesture).
            self._recompute_painted_rects()
        self._sync_h_scroll()

    # -- painted-tab path (no per-tab child widgets) -----------------------

    def _painted_natural_width(self, index: int) -> int:
        """Natural width of a painted tab from live font metrics, scaled style padding and the style's extra slack."""
        if not (0 <= index < len(self._tabs)):
            return self._style.tab_min_width(TAB_MIN_WIDTH)
        fm = QFontMetrics(paint_font(self))
        text_w = fm.horizontalAdvance(self._tabs[index].text or "")
        pad = scaled_px(self._style.tab_padding(TAB_H_PAD))
        min_width = scaled_px(self._style.tab_min_width(TAB_MIN_WIDTH))
        extra = int(self._style.painted_width_extra)
        width = max(min_width, text_w + 2 * pad + extra)
        if self._close_policy is not CloseButtonPolicy.NONE:
            width += self._scaled_close_size() + TAB_CLOSE_MARGIN
        return width

    def _painted_tab_width(self, index: int) -> int:
        """Natural (unscrolled, unsqueezed) width; used by the handle's sizeHint."""
        return self._painted_natural_width(index)

    def _reflow_painted_tabs(self) -> None:
        """Recompute painted widths/plate rects in place (the tab-bar equivalent of
        re-fitting the child buttons). Never caches across a font/scale/theme
        change: widths are derived from live font metrics every time."""
        if not self._painted_tabs:
            return
        self._painted_widths = [
            self._painted_natural_width(i) for i in range(len(self._tabs))
        ]
        self._recompute_painted_rects()
        self.updateGeometry()
        self.update()

    def _recompute_painted_rects(self) -> None:
        """Lay the painted tabs out in bar-local coordinates at the live scroll offset."""
        if not self._painted_tabs:
            return
        margins = self._layout.contentsMargins()
        spacing = self._style.tab_spacing(TAB_SPACING)
        raw_height = self._scaled_tab_height()
        height = max(1, raw_height - max(0, int(self._style.tab_inset)))
        y = (raw_height - height) // 2
        x = margins.left() - self._h_offset
        rects: list[QRect] = []
        for width in self._painted_widths:
            rects.append(QRect(x, y, width, height))
            x += width + spacing
        self._painted_rects = rects

    def _painted_tab_rect(self, index: int) -> QRect:
        if 0 <= index < len(self._painted_rects):
            return QRect(self._painted_rects[index])
        return QRect()

    @property
    def painted_tabs(self) -> bool:
        """True when this bar paints its tabs itself (no per-tab child widgets)."""
        return self._painted_tabs

    def tabRect(self, index: int) -> QRect:  # noqa: N802 - Qt spelling
        """The current bar-local rect of tab *index* (painted path) or child button."""
        if self._painted_tabs:
            return self._painted_tab_rect(index)
        if 0 <= index < len(self._tabs):
            button = self._tabs[index].button
            if isinstance(button, QWidget):
                rect = button.geometry()
                parent = button.parentWidget()
                if parent is not None and parent is not self:
                    return QRect(parent.mapTo(self, rect.topLeft()), rect.size())
                return QRect(rect)
        return QRect()

    def tabSizeHint(self, index: int) -> QSize:  # noqa: N802 - Qt spelling
        """Natural size of tab *index* (painted path) or the child button's hint."""
        if self._painted_tabs:
            return QSize(self._painted_tab_width(index), self._scaled_tab_height())
        if 0 <= index < len(self._tabs):
            return self._tabs[index].button.sizeHint()
        return QSize(0, self._scaled_tab_height())

    def _on_painted_tab_text(self, index: int, text: str) -> None:
        if 0 <= index < len(self._tabs):
            self._tabs[index].text = str(text)
        self._reflow_painted_tabs()
        self._update_accessible_description()

    def _painted_elided_text(
        self, index: int, rect: QRect, *, close_zone: int = 0, indicator: int = 0,
        show_indicator: bool = False,
    ) -> str:
        """Label actually painted for a tab: elided to its available text rect.

        Factored out so elision is a checkable behaviour, not an untestable side
        effect of ``paintEvent`` (a squeezed/overflowing tab still paints a
        readable, elided label instead of clipping mid-glyph).
        """
        if not (0 <= index < len(self._tabs)):
            return ""
        text_rect = QRect(rect)
        if show_indicator:
            text_rect.adjust(0, 0, 0, -indicator)
        if close_zone:
            text_rect.adjust(0, 0, -close_zone, 0)
        shown, _ = elide_to_width(
            self._tabs[index].text,
            paint_font(self),
            max(0, text_rect.width() - 4),
            Qt.TextElideMode.ElideRight,
        )
        return shown

    def _close_rect(self, index: int) -> QRect:
        rect = self._painted_tab_rect(index)
        if rect.isEmpty():
            return QRect()
        size = self._scaled_close_size()
        return QRect(
            rect.left() + rect.width() - TAB_CLOSE_MARGIN - size,
            rect.top() + (rect.height() - size) // 2,
            size,
            size,
        )

    def _close_hit(self, index: int, pos: QPoint) -> bool:
        if self._close_policy is CloseButtonPolicy.NONE:
            return False
        slot = self._close_rect(index)
        return not slot.isEmpty() and slot.contains(pos)

    @staticmethod
    def _painted_tab_path(
        rect: QRect | QRectF, radius: int, *, closed: bool = True
    ) -> QPainterPath:
        """Folder-tab outline: rounded top corners, square bottom (the join edge).

        Fill paths close the bottom edge so the plate is a solid tab; an outline
        stays open there (the tab joins the pane, so it has no bottom stroke).
        """
        path = QPainterPath()
        r = max(0.0, float(radius))
        box = QRectF(rect)
        path.moveTo(box.left(), box.bottom())
        path.lineTo(box.left(), box.top() + r)
        path.arcTo(QRectF(box.left(), box.top(), 2 * r, 2 * r), 180.0, -90.0)
        path.lineTo(box.right() - r, box.top())
        path.arcTo(QRectF(box.right() - 2 * r, box.top(), 2 * r, 2 * r), 90.0, -90.0)
        path.lineTo(box.right(), box.bottom())
        if closed:
            path.closeSubpath()
        return path

    def _paint_painted_tab(
        self, painter: QPainter, index: int, rect: QRect, tm: ThemeManager
    ) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        selected = index == self._current_index
        hovered = index == self._hover_index
        pressed = index == self._pressed_index
        active = hovered or pressed
        radius = scaled_px(self._style.tab_radius(self._corner_radius))
        path = None if self._style.flat else self._painted_tab_path(rect, radius)

        # Plates come from the same state tokens as the child-button path:
        # a flat host states its selected token; a folder tab keeps the
        # checked plate (checked-hover while the pointer is over it) and an
        # inactive tab only lights its hover token while hovered/pressed.
        if selected and self._style.flat:
            plate = resolve_optional_token(self, self._style.selected_token)
        elif selected:
            token = (
                "button.toggle.background.checked.hover"
                if hovered
                else "surface.background"
            )
            plate = resolve_optional_token(self, token)
            if plate is None:
                plate = resolve_optional_token(self, "surface.background")
        elif not selected and self._style.resting_token is not None:
            token = self._style.resting_token
            if active and self._style.hover_token is not None:
                token = self._style.hover_token
            plate = resolve_optional_token(self, token)
        elif active:
            if hovered:
                plate = self.close_slot_background_color_for(self._tabs[index].button)
            else:
                plate = resolve_optional_token(self, "button.toggle.background.hover")
        else:
            plate = None
        if plate is not None and plate.isValid():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(plate))
            if self._style.flat:
                # A flat tab is a rounded chip, like its Button ancestor: all four corners carry the radius.
                painter.drawRoundedRect(QRectF(rect), float(radius), float(radius))
            else:
                assert path is not None
                painter.drawPath(path)
            painter.setBrush(Qt.BrushStyle.NoBrush)

        outline_drawn = False
        stroke_rect = crisp_stroke_rect(QRectF(rect), 1.0)
        if self._style.outline_token is not None:
            outline_theme = self._style.outline_theme
            if outline_theme is None or tm.get_current_theme() == outline_theme:
                outline = resolve_optional_token(self, self._style.outline_token)
                if outline is not None and outline.isValid():
                    painter.setPen(QPen(QColor(outline), 1.0))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    if self._style.flat:
                        radii = (radius, radius, radius, radius)
                        outline_path = rounded_rect_path(stroke_rect, radii)
                    else:
                        outline_path = self._painted_tab_path(
                            stroke_rect,
                            radius,
                            closed=False,
                        )
                    painter.drawPath(outline_path)
                    outline_drawn = True

        if (
            not outline_drawn
            and not self._style.flat
            and selected
            and not self._show_indicator
        ):
            border = resolve_optional_token(self, "separator.color")
            if border is not None and border.isValid():
                painter.setPen(QPen(QColor(border), 1.0))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(
                    self._painted_tab_path(
                        stroke_rect,
                        radius,
                        closed=False,
                    )
                )

        indicator = scaled_px(INDICATOR_H)
        if selected and self._show_indicator and not self._style.flat:
            accent = resolve_optional_token(self, "accent")
            if accent is not None and accent.isValid():
                painter.fillRect(
                    QRect(rect.left(), rect.bottom() - indicator, rect.width(), max(1, indicator)),
                    QColor(accent),
                )

        font = paint_font(self)
        text_color = None
        if selected:
            preferred = resolve_optional_token(self, self._style.selected_text_token)
            if preferred is not None and preferred.isValid():
                chosen = QColor(preferred)
                min_contrast = float(self._style.selected_text_contrast)
                if (min_contrast > 0 and plate is not None and plate.isValid()
                        and _contrast_ratio(QColor(plate), chosen) < min_contrast):
                    fallback_token = (self._style.selected_text_fallback_token
                                      or self._style.text_token)
                    fallback = resolve_optional_token(self, fallback_token)
                    if fallback is not None and fallback.isValid():
                        chosen = QColor(fallback)
                text_color = chosen
        if text_color is None:
            text_color = resolve_optional_token(self, self._style.text_token)
        if text_color is None or not text_color.isValid():
            text_color = QColor(0, 0, 0)
        painter.setPen(QColor(text_color))

        close_zone = (
            self._scaled_close_size() + TAB_CLOSE_MARGIN
            if self._close_policy is not CloseButtonPolicy.NONE
            else 0
        )
        show_indicator = self._show_indicator and selected and not self._style.flat
        text_rect = QRect(rect)
        if show_indicator:
            text_rect.adjust(0, 0, 0, -indicator)
        if close_zone:
            text_rect.adjust(0, 0, -close_zone, 0)
        text = self._painted_elided_text(
            index,
            rect,
            close_zone=close_zone,
            indicator=indicator,
            show_indicator=show_indicator,
        )
        _draw_centered_label(painter, text_rect, text, font)

        if self._close_policy is not CloseButtonPolicy.NONE:
            slot = self._close_rect(index)
            if not slot.isEmpty():
                if selected or hovered:
                    bg = self.close_slot_background_color_for(self._tabs[index].button)
                    if bg is not None and bg.isValid():
                        fill = QColor(bg)
                        if (
                            self._hover_close_index == index
                            or (pressed and self._pressed_close)
                        ):
                            fill = fill.darker(115)
                        painter.setPen(Qt.PenStyle.NoPen)
                        painter.setBrush(fill)
                        slot_radius = scaled_px(5)
                        painter.drawRoundedRect(slot, slot_radius, slot_radius)
                        painter.setBrush(Qt.BrushStyle.NoBrush)
                close_ink = resolve_optional_token(self, "dialog.text")
                if close_ink is None or not close_ink.isValid():
                    close_ink = text_color
                painter.setPen(QPen(QColor(close_ink), 1.5))
                inset = slot.width() * 0.3
                box = QRectF(slot)
                painter.drawLine(
                    QPointF(box.left() + inset, box.top() + inset),
                    QPointF(box.right() - inset, box.bottom() - inset),
                )
                painter.drawLine(
                    QPointF(box.left() + inset, box.bottom() - inset),
                    QPointF(box.right() - inset, box.top() + inset),
                )

        if self._keyboard_focus and self.hasFocus() and index == self._focused_index:
            inset = max(1.0, 2.0 * UiScale.get_instance().factor()) * 0.5
            paint_focus_ring_rect(
                self,
                painter,
                rect,
                corner_radius=max(0.0, float(radius) - inset),
            )

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        if not self._painted_tabs:
            super().paintEvent(event)
            return
        tm = ThemeManager.get_instance()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setClipRect(event.rect())
        for index in range(len(self._painted_rects)):
            rect = self._painted_rects[index]
            if rect.intersects(event.rect()):
                self._paint_painted_tab(painter, index, rect, tm)
        painter.end()

    def focusInEvent(self, event) -> None:  # noqa: N802 - Qt API
        reason = event.reason()
        try:
            from sli_ui_toolkit.ui.managers.navigation_manager import resolve_keyboard_focus
            self._keyboard_focus = bool(resolve_keyboard_focus(reason))
        except Exception:
            self._keyboard_focus = reason not in (
                Qt.FocusReason.MouseFocusReason,
                Qt.FocusReason.MenuBarFocusReason,
                Qt.FocusReason.PopupFocusReason,
            )
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._keyboard_focus = False
        self.update()
        super().focusOutEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if not self._painted_tabs:
            super().mousePressEvent(event)
            return
        pos = event.position().toPoint()
        index = self._tab_at(pos)
        self._pressed_index = index
        self._pressed_close = index >= 0 and self._close_hit(index, pos)
        if index >= 0:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self._keyboard_focus = False
            self._set_focused_index(index)
            self.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt API
        if not self._painted_tabs:
            super().mouseReleaseEvent(event)
            return
        pos = event.position().toPoint()
        index = self._tab_at(pos)
        pressed = self._pressed_index
        was_close = self._pressed_close
        self._pressed_index = -1
        self._pressed_close = False
        if index >= 0 and index == pressed:
            if was_close and self._close_hit(index, pos):
                self.tabCloseRequested.emit(index)
            else:
                self._on_tab_clicked(index)
            self.update()
        event.accept()

    def _fit_tabs(self) -> None:
        if not self._tabs or self._expand_tabs:
            return
        margins = self._layout.contentsMargins()
        available = max(0, self.width() - margins.left() - margins.right())
        widths = [button.sizeHint().width() for button in (tab.button for tab in self._tabs)]
        spacing = self._layout.spacing() * max(0, len(widths) - 1)
        if sum(widths) + spacing <= available:
            for tab, width in zip(self._tabs, widths):
                tab.button.setFixedWidth(width)
            return
        floor = max(24, self._style.tab_min_width(TAB_MIN_WIDTH) // 2)
        budget = max(floor * len(widths), available - spacing)
        scale = budget / max(1, sum(widths))
        for tab, width in zip(self._tabs, widths):
            tab.button.setFixedWidth(max(floor, int(width * scale)))

    def sizeHint(self) -> QSize:
        return QSize(self._content_width(), self._scaled_tab_height())

    def minimumSizeHint(self) -> QSize:
        # Tabs clip/overflow when the host is narrower than the content (see
        # the squeeze test) — the bar must not force the host wider than it
        # wants, so the minimum is just the chrome floor, not the content.
        return QSize(self._layout.contentsMargins().left()
                     + self._layout.contentsMargins().right() + self._style.tab_min_width(TAB_MIN_WIDTH),
                     self._scaled_tab_height())

    def _content_width(self) -> int:
        margins = self._layout.contentsMargins()
        width = margins.left() + margins.right()
        if not self._tabs:
            return max(width, self._style.tab_min_width(TAB_MIN_WIDTH))
        if self._painted_tabs:
            # `_painted_widths` is refreshed on label/font/scale/theme changes; a resize or scroll query must not
            # remeasure every label's font metrics.
            widths = list(self._painted_widths) or [
                self._painted_natural_width(index) for index in range(len(self._tabs))
            ]
        else:
            # The width a tab ACTUALLY occupies: `tab_min_width` is applied to the button when it is built (a fixed
            # width for the built-in button, a minimum in expand mode), so flooring here again invented an overflow -
            # five tabs whose hints summed to 500 were reported as 516 and the strip showed a scrollbar with nothing to
            # scroll.
            widths = [max(tab.button.minimumWidth(), tab.button.sizeHint().width()) for tab in self._tabs]
        width += sum(widths)
        if len(widths) > 1:
            width += self._layout.spacing() * (len(widths) - 1)
        return width

    def required_width(self) -> int:
        """The width this strip needs to show EVERY tab at its natural size.

        A host that can size its column uses this instead of guessing, and a host that cannot gets a scrollbar rather
        than tabs hidden behind the pane.
        """
        return self._content_width()

    def scroll_offset(self) -> int:
        return self._h_offset

    def set_scroll_offset(self, offset: int) -> None:
        maximum = max(0, self.required_width() - self.width())
        self._h_offset = max(0, min(maximum, int(offset)))
        self._place_strip()
        if self._h_scroll.value() != self._h_offset:
            self._h_scroll.blockSignals(True)
            self._h_scroll.setValue(self._h_offset)
            self._h_scroll.blockSignals(False)

    def _on_h_scroll(self, value: int) -> None:
        self._h_offset = int(value)
        self._place_strip()

    def _place_strip(self) -> None:
        self._strip.move(-self._h_offset, 0)
        if self._painted_tabs:
            self._recompute_painted_rects()
            self.update()

    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt API
        """A wheel over the strip scrolls it while the tabs overflow, and leaves the event alone when they fit."""
        if self.required_width() > self.width():
            delta = event.angleDelta().y() or event.angleDelta().x()
            if delta:
                self.set_scroll_offset(self._h_offset - int(delta / 120) * max(24, self.width() // 4))
                event.accept()
                return
        super().wheelEvent(event)

    def _sync_strip_geometry(self) -> None:
        if self._painted_tabs:
            extra = scaled_px(self.SCROLL_STRIP_H) if self._style.reserve_scroll_row else 0
            self.setFixedHeight(self._scaled_tab_height() + extra)
            self._recompute_painted_rects()
            self._sync_h_scroll()
            self.updateGeometry()
            self.update()
            return
        width = self._content_width()
        tab_height = self._scaled_tab_height()
        self._strip.setFixedSize(width, tab_height)
        # A host that wants a normal-scrollbar reservation states it: the row stays reserved, so showing the bar on hover
        # cannot reflow the strip. The default keeps a stock `QTabWidget`'s geometry.
        extra = scaled_px(self.SCROLL_STRIP_H) if self._style.reserve_scroll_row else 0
        self.setFixedHeight(tab_height + extra)
        self._place_strip()
        self._sync_h_scroll()
        self.updateGeometry()

    #: The overflow bar is a THIN strip of its own under the tabs - never an overlay on top of them.
    SCROLL_STRIP_H = 4

    def _sync_h_scroll(self) -> None:
        """A horizontal bar only while the tabs overflow AND the pointer is on the strip, in its own row under the tabs."""
        policy = self._style.scroll_policy
        if policy == Qt.ScrollBarPolicy.ScrollBarAlwaysOff:
            self._h_scroll.set_animated_visible(False)
            self._h_scroll.hide()
            self._h_offset = 0
            self._place_strip()
            if self.height() != self._scaled_tab_height():
                self.setFixedHeight(self._scaled_tab_height())
            return
        maximum = max(0, self.required_width() - self.width())
        bar_h = scaled_px(self.SCROLL_STRIP_H)
        tab_height = self._scaled_tab_height()
        hovering = bool(self._hovering)
        if policy != Qt.ScrollBarPolicy.ScrollBarAlwaysOn and not hovering:
            # The bar is a HOVER affordance: it appears while the pointer is over the strip and disappears otherwise.
            self._h_scroll.set_animated_visible(False)
            self._h_scroll.hide()
            self._h_offset = 0
            self._place_strip()
            return
        if maximum <= 0:
            # Not "fade it out": a bar that fits must not show a scrollbar at all. `set_animated_visible(False)` leaves the
            # widget created and mapped in some styles, which read as "always visible" on a strip that had nothing to
            # scroll.
            self._h_scroll.set_animated_visible(False)
            self._h_scroll.hide()
            self._h_offset = 0
            self._place_strip()
            if self.height() != tab_height:
                self.setFixedHeight(tab_height)
            return
        if self.height() != tab_height + bar_h:
            # The bar's own row: the widget grows by the thin strip so the tabs are never covered.
            self.setFixedHeight(tab_height + bar_h)
        self._h_scroll.setGeometry(0, tab_height, self.width(), bar_h)
        self._h_scroll.setRange(0, maximum)
        self._h_scroll.setPageStep(max(1, self.width()))
        self._h_scroll.setSingleStep(max(1, self.width() // 8))
        self._h_scroll.blockSignals(True)
        self._h_scroll.setValue(min(self._h_offset, maximum))
        self._h_scroll.blockSignals(False)
        self._h_scroll.show()
        self._h_scroll.set_animated_visible(True)

    def _on_tab_clicked(self, idx: int) -> None:
        if idx == self._current_index:
            return
        if not self._change_allowed(idx):
            return
        self.setCurrentIndex(idx)

    def _sync_tab_chrome(self, tab: TabSpec, selected: bool) -> None:
        tm = ThemeManager.get_instance()
        tab.button.setBorderColor(None)
        if selected:
            accent = resolve_optional_token(self, "accent")
            tab.button.setForegroundColor(
                QColor(accent) if accent is not None else None
            )
        else:
            tab.button.setForegroundColor(None)
        tab.button.update()

    def _on_theme_changed(self, *_args) -> None:
        if self._painted_tabs:
            self._reflow_painted_tabs()  # derive from live tokens, never a cached plate/width
            return
        for i, tab in enumerate(self._tabs):
            self._sync_tab_chrome(tab, i == self._current_index)
        if not self._expand_tabs:
            for tab in self._tabs:
                tab.button.setFixedWidth(tab.button.sizeHint().width())
        self._sync_strip_geometry()

    def _scaled_tab_height(self) -> int:
        """Design ``tab_height`` resolved through the live ``UiScale`` factor."""
        return scaled_px(self._tab_height)

    def _scaled_close_size(self) -> int:
        """Design ``close_size`` resolved through the live ``UiScale`` factor."""
        return scaled_px(self._close_size)

    def _on_scale_changed(self, *_args: object) -> None:
        if self._painted_tabs:
            # Widths/plate rects come from live font metrics and scaled pixels;
            # re-derive them so a scale or font change never leaves a cached
            # width behind (the adaptive-tab close-cache lesson).
            self._reflow_painted_tabs()
            self._sync_h_scroll()
            return
        # Interface-scale resync: tab buttons were fixed at construction in
        # old design px — re-stamp heights, re-fit widths from the (now
        # scale-resolved) size hints, then re-flow the strip like a theme
        # switch does.
        tab_height = self._scaled_tab_height()
        for tab in self._tabs:
            tab.button.setFixedHeight(tab_height)
            if not self._expand_tabs:
                tab.button.setFixedWidth(tab.button.sizeHint().width())
            if tab.close_button is not None:
                try:
                    if isinstance(tab.close_button, QWidget):
                        close = self._scaled_close_size()
                        tab.close_button.setFixedSize(close, close)
                except Exception:
                    pass
        self._sync_strip_geometry()
        self.update()


from sli_ui_toolkit.ui.managers.navigation_model import (  # noqa: E402
    ControlCapability as _ControlCapability,
    declare_control_capabilities as _declare_control_capabilities,
)

_declare_control_capabilities(
    TopTabBar,
    capabilities={
        _ControlCapability.ACTIVATION,
        _ControlCapability.CARET,
    },
)
