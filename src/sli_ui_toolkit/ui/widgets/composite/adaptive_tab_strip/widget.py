"""AdaptiveTabStrip — the thin host facade of the adaptive tab strip.

Owns the row layout (tab bar + add button), the close-button policy and
slots, and the tab-bar-like compatibility surface; everything about the bar
itself (tabs, painting, scrolling, hover) lives in ``_AdaptiveTabBar``
(tab_bar.py) and the close-button machinery in ``close_button.py``.
"""

from __future__ import annotations

import math
from typing import Any, ClassVar

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from sli_ui_toolkit.ui.inspector.spec import InspectSpec, SpecField
from sli_ui_toolkit.ui.layout_settle import settle_layout
from sli_ui_toolkit.ui.managers.ui_metrics import connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.ui.widgets.buttons import Button
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import TokenOverrideMixin

from .close_button import CloseButtonPolicy, _PaintedCloseSlot
from .tab_bar import ButtonPosition, _AdaptiveTabBar


class AdaptiveTabStrip(QWidget, TokenOverrideMixin):
    # Inspector metadata assigned at module bottom.
    inspect_spec: ClassVar[InspectSpec]
    widget_descriptor: ClassVar[WidgetDescriptor]

    currentChanged = Signal(int)
    tabCloseRequested = Signal(int)
    tabContextMenuRequested = Signal(int, QPoint)
    tabMoved = Signal(int, int)
    addRequested = Signal()
    navigateOutRequested = Signal(int)  # +1 = down/forward, -1 = up/back

    def __init__(
        self,
        *,
        add_icon: Any,
        close_icon: Any,
        close_policy: CloseButtonPolicy = CloseButtonPolicy.ALL_WHEN_FIT_ELSE_CURRENT,
        single_tab_closable: bool = True,
        close_button_size: int = 28,
        close_icon_size: int = 16,
        close_button_vertical_offset: int = 1,
        margins: tuple[int, int, int, int] = (0, 4, 8, 4),
        spacing: int = 2,
        parent=None,
    ):
        super().__init__(parent)
        self.close_policy = CloseButtonPolicy(close_policy)
        self.single_tab_closable = bool(single_tab_closable)
        self._add_icon = add_icon
        self._close_icon = close_icon
        self._close_button_size = int(close_button_size)
        self._close_icon_size = int(close_icon_size)
        self._close_button_vertical_offset = int(close_button_vertical_offset)
        self._design_margins = tuple(int(m) for m in margins)
        self._design_spacing = int(spacing)
        self._updating_close_buttons = False

        self.tab_bar = _AdaptiveTabBar(
            close_button_design_width=self._close_button_size,
            close_icon=self._close_icon,
            close_icon_size=self._close_icon_size,
            parent=self,
        )
        self.add_button = Button(add_icon, parent=self)
        self._sync_visual_tab_height()

        layout = QHBoxLayout(self)
        self._apply_layout_metrics()
        layout.addWidget(self.tab_bar)
        layout.addWidget(self.add_button, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addStretch(1)

        # Accept focus so the strip participates in Tab traversal between
        # the content area and the tab bar.  Internal Left/Right/Home/End
        # navigation is handled by _AdaptiveTabBar; this policy only
        # makes the strip a valid Tab/Backtab landing point.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.tab_bar.currentChanged.connect(self._on_current_changed)
        self.tab_bar.tabContextMenuRequested.connect(self.tabContextMenuRequested)
        self.tab_bar.tabCloseRequested.connect(self.tabCloseRequested)
        self.tab_bar.tabMoved.connect(self.tabMoved)
        self.add_button.clicked.connect(self.addRequested)
        UiScale.get_instance().scale_changed.connect(self._on_scale_changed)
        # The font path (see _on_metrics_changed): the bar's minimum height
        # derives from the add button's hint, so it must be re-derived when
        # the UI font lands, not only on a scale change.
        connect_ui_metrics(self, self._on_metrics_changed)

    def _on_token_overrides_changed(self) -> None:
        overrides = dict(self.token_overrides())
        for target in (getattr(self, "tab_bar", None), getattr(self, "add_button", None)):
            if target is None:
                continue
            for key in list(target.token_overrides()):
                if key not in overrides:
                    target.clear_token_overrides(key)
            if overrides:
                target.set_token_overrides(overrides)

    def _apply_layout_metrics(self) -> None:
        layout = self.layout()
        if layout is None:
            return
        layout.setContentsMargins(
            *(scaled_px(m) for m in self._design_margins)
        )
        layout.setSpacing(scaled_px(self._design_spacing))

    def _sync_visual_tab_height(self) -> None:
        plus_height = max(
            self.add_button.sizeHint().height(),
            self.add_button.minimumHeight(),
            self.add_button.height(),
        )
        self.tab_bar.set_visual_tab_height(plus_height)
        self.tab_bar.setMinimumHeight(
            plus_height
            + math.ceil(
                self.tab_bar._SELECTED_SHADOW_OFFSET
                + self.tab_bar._SELECTED_SHADOW_SPREAD
            )
        )
        # Synchronous settle (qt-selfsizing T1): the tab-bar minimum
        # derives from the add button while the strip layout places both.
        # Raising the minimum self-enforces, but lowering it never shrinks
        # the bar — without this the strip layout reclaims the height a
        # turn late and the bar paints a frame too tall. (The deferred
        # parent-layout resync in _on_scale_changed stays: the host above
        # the strip is layout-external.)
        settle_layout(self, self.tab_bar, self.add_button)

    def _on_scale_changed(self, _factor: float) -> None:
        self._apply_layout_metrics()
        self._sync_visual_tab_height()
        self.tab_bar._relayout()
        self.tab_bar.updateGeometry()
        self.tab_bar.update()
        self.refresh_close_buttons()
        self.updateGeometry()
        self.update()
        self._schedule_size_resync()

    def _schedule_size_resync(self) -> None:
        """Re-assert the strip's own size once the settled metrics landed.

        The strip's own updateGeometry() does not reliably re-flow the
        parent layout (observed live: the strip keeps the previous factor's
        height until an explicit activate) — re-assert size and activate the
        parent's layout on the next tick. The font path needs the same
        re-assert: it changes the bar's width hint too, and a strip left one
        font-step narrow squeezes the bar into its compressed regime.
        """
        from PySide6.QtCore import QTimer

        QTimer.singleShot(0, self._finish_scale_resync)

    def _finish_scale_resync(self) -> None:
        try:
            self.adjustSize()
        except RuntimeError:
            return
        parent = self.parentWidget()
        if parent is not None and parent.layout() is not None:
            parent.layout().invalidate()
            parent.layout().activate()

    def _on_metrics_changed(self) -> None:
        """Re-derive cached geometry when the UI font (or scale) changes.

        The scale path keeps its synchronous ``_on_scale_changed`` (plus the
        deferred parent-layout resync). This is the font path that was
        missing: the bar's minimum height is derived from the add button's
        hint, and the UI font lands a beat after the strip is built, so the
        strip must re-run the derivation instead of keeping the fallback-font
        geometry until an unrelated reflow.
        """
        self._apply_layout_metrics()
        self._sync_visual_tab_height()
        self.updateGeometry()
        self.update()
        self._schedule_size_resync()

    # -- canonical navigation surface ----------------------------------------

    def _tab_bar_caret(self, key: int) -> bool:
        return self.tab_bar.navigation_caret_command(key)

    def _add_button_caret(self, key: int) -> bool:
        key_int = int(key)
        if key_int in (int(Qt.Key.Key_Left), int(Qt.Key.Key_Up)):
            bar = self.tab_bar
            if bar.count() > 0:
                target = bar.currentIndex()
                if target < 0:
                    target = bar.count() - 1
                bar.setCurrentIndex(target)
                bar.setFocus(Qt.FocusReason.OtherFocusReason)
                return True
            return False
        if key_int in (int(Qt.Key.Key_Down), int(Qt.Key.Key_Right)):
            self.navigateOutRequested.emit(1)
            return True
        return False

    def _navigation_tab_control(self):
        from sli_ui_toolkit.ui.managers.navigation_model import (
            ControlCapability,
            NavigationControl,
        )

        return NavigationControl(
            self.tab_bar,
            capabilities={
                ControlCapability.ACTIVATION,
                ControlCapability.CARET,
            },
            on_activate=self.tab_bar._activate_focused,
            on_caret=self._tab_bar_caret,
        )

    def _navigation_add_control(self):
        from sli_ui_toolkit.ui.managers.navigation_model import (
            ControlCapability,
            NavigationControl,
        )

        return NavigationControl(
            self.add_button,
            capabilities={ControlCapability.CARET},
            on_caret=self._add_button_caret,
        )

    def _declare_navigation_surface(self) -> None:
        from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
        from sli_ui_toolkit.ui.managers.navigation_model import NavigationRegion

        NavigationManager.get_instance().declare_surface(
            self,
            [
                NavigationRegion(
                    layout="rows",
                    id="tabs",
                    rows=lambda: [[self._navigation_tab_control()]],
                    edges={
                        "left": "add",
                        "right": "add",
                        "up": "yield",
                        "down": "yield",
                    },
                ),
                NavigationRegion(
                    layout="rows",
                    id="add",
                    rows=lambda: [[self._navigation_add_control()]],
                    edges={
                        "left": "tabs",
                        "right": "yield",
                        "up": "yield",
                        "down": "yield",
                    },
                ),
            ],
            kind="base",
        )

    def showEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().showEvent(event)
        self._declare_navigation_surface()

    def _on_current_changed(self, index: int) -> None:
        self.refresh_close_buttons()
        self.currentChanged.emit(index)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.refresh_close_buttons()

    def refresh_close_buttons(self) -> None:
        if self._updating_close_buttons:
            return
        self._updating_close_buttons = True
        try:
            count = self.count()
            show_all = self._should_show_all_close_buttons()
            for index in range(count):
                existing = self.tab_bar.tabButton(index, ButtonPosition.RightSide)
                should_show = self._should_show_close_button(index, count, show_all)
                if should_show and existing is None:
                    self.tab_bar.setTabButton(
                        index,
                        ButtonPosition.RightSide,
                        self._create_close_slot(),
                    )
                elif not should_show and existing is not None:
                    self.tab_bar.setTabButton(index, ButtonPosition.RightSide, None)
            # The tab width reserves the real slot width, so the (re)built
            # slots must be re-placed and the rects re-fitted in the same
            # pass — otherwise a policy that shows the close button leaves
            # it parked at the previous pass's x (or, with a rebuilt slot,
            # at a width the rects were not computed for).
            self.tab_bar.refresh_close_slot_geometry()
        finally:
            self._updating_close_buttons = False

    def _row_layout(self) -> QHBoxLayout:
        # Always set in __init__ (QHBoxLayout(self)) — never None in practice.
        layout = self.layout()
        assert isinstance(layout, QHBoxLayout)
        return layout

    def _should_show_all_close_buttons(self) -> bool:
        if self.close_policy is CloseButtonPolicy.ALL:
            return True
        if self.close_policy is CloseButtonPolicy.CURRENT_ONLY:
            return False
        row_layout = self._row_layout()
        margins = row_layout.contentsMargins()
        available = (
            self.contentsRect().width()
            - margins.left()
            - margins.right()
            - max(self.add_button.width(), self.add_button.sizeHint().width())
            - row_layout.spacing()
        )
        return self.tab_bar.full_tabs_width() <= available

    def _should_show_close_button(self, index: int, count: int, show_all: bool) -> bool:
        if self.close_policy is CloseButtonPolicy.NONE:
            return False
        if count <= 0:
            return False
        if self.close_policy is CloseButtonPolicy.ALL:
            # ALL is authoritative: the policy promises the close affordance
            # on every tab, so the slot is never dropped — not even for the
            # single tab of a strip built with ``single_tab_closable=False``.
            # A slot that appears/disappears with the tab count (or with an
            # unsettled policy pass) is the missing-`×` flicker this class
            # must not produce; the host's workspace strip runs ALL.
            return True
        if count == 1 and not self.single_tab_closable:
            return False
        return show_all or index == self.currentIndex()

    def _create_close_slot(self) -> _PaintedCloseSlot:
        """Describe a close zone the bar paints (no per-tab child widgets).

        The descriptor keeps the ``slot.button.clicked`` contract, so hosts and
        tests that drive the close signal work unchanged. Geometry is derived
        from the design size at the current factor on every metrics pass; there
        is no scaled snapshot to go stale.
        """
        slot = _PaintedCloseSlot(
            vertical_offset=self._close_button_vertical_offset,
            design_size=self._close_button_size,
            bar=self.tab_bar,
        )
        slot.button.clicked.connect(lambda: self._emit_close_for_slot(slot))
        return slot

    def _emit_close_for_slot(self, slot: _PaintedCloseSlot | QWidget) -> None:
        for index in range(self.count()):
            if self.tab_bar.tabButton(index, ButtonPosition.RightSide) is slot:
                self.tabCloseRequested.emit(index)
                return

    # Tab-bar compatibility surface.
    def addTab(self, text: str) -> int:  # noqa: N802
        index = self.tab_bar.addTab(text)
        self._row_layout().activate()
        self.refresh_close_buttons()
        return index

    def insertTab(self, index: int, text: str) -> int:  # noqa: N802
        index = self.tab_bar.insertTab(index, text)
        self._row_layout().activate()
        self.refresh_close_buttons()
        return index

    def removeTab(self, index: int) -> None:  # noqa: N802
        self.tab_bar.removeTab(index)
        self._row_layout().activate()
        self.refresh_close_buttons()

    def replaceTab(self, index: int, text: str) -> int:  # noqa: N802
        """Swap the tab at ``index`` for a new one without a visible
        intermediate frame.

        A naive ``removeTab`` followed by ``addTab``/``insertTab`` briefly
        changes the tab count, which shifts every tab after ``index`` to
        close the gap and then shifts them back once the replacement is
        inserted. Disabling updates for the whole swap guarantees only the
        final layout is ever painted, instead of a transient reflow frame.
        """
        updates_were_enabled = self.updatesEnabled()
        self.setUpdatesEnabled(False)
        try:
            self.tab_bar.removeTab(index)
            new_index = self.tab_bar.insertTab(index, text)
            self._row_layout().activate()
            self.refresh_close_buttons()
        finally:
            self.setUpdatesEnabled(updates_were_enabled)
        if updates_were_enabled:
            self.update()
        return new_index

    def count(self) -> int:
        return self.tab_bar.count()

    def currentIndex(self) -> int:  # noqa: N802
        return self.tab_bar.currentIndex()

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        self.tab_bar.setCurrentIndex(index)

    def setMovable(self, movable: bool) -> None:  # noqa: N802
        """Enable drag-to-reorder of the tabs (default off, ``QTabBar`` name).

        Off by default so a host that never asks for it keeps the previous
        click-only strip. The host persists whatever order results from
        ``tabMoved``.
        """
        self.tab_bar.setMovable(movable)

    def isMovable(self) -> bool:  # noqa: N802
        return self.tab_bar.isMovable()

    def moveTab(self, from_index: int, to_index: int) -> None:  # noqa: N802
        """Move a tab to its final index (the drag gesture routes here too).

        ``tabMoved(from_index, to_index)`` fires once; the active tab keeps
        its identity, so ``currentIndex`` follows it when it moved.
        """
        self.tab_bar.moveTab(from_index, to_index)
        self.refresh_close_buttons()

    def setTabData(self, index: int, data: Any) -> None:  # noqa: N802
        self.tab_bar.setTabData(index, data)

    def tabData(self, index: int) -> Any:  # noqa: N802
        return self.tab_bar.tabData(index)

    def setTabToolTip(self, index: int, text: str) -> None:  # noqa: N802
        self.tab_bar.setTabToolTip(index, text)

    def tabText(self, index: int) -> str:  # noqa: N802
        return self.tab_bar.tabText(index)

    def setTabText(self, index: int, text: str) -> None:  # noqa: N802
        self.tab_bar.setTabText(index, text)

    def tabIcon(self, index: int):  # noqa: N802
        return self.tab_bar.tabIcon(index)

    def setTabIcon(self, index: int, icon) -> None:  # noqa: N802
        self.tab_bar.setTabIcon(index, icon)

    def tabButton(self, index: int, position):  # noqa: N802
        return self.tab_bar.tabButton(index, position)

    def tabRect(self, index: int) -> QRect:  # noqa: N802
        return self.tab_bar.tabRect(index)

    def blockSignals(self, block: bool) -> bool:  # noqa: N802
        previous = super().blockSignals(block)
        self.tab_bar.blockSignals(block)
        return previous

def _seed_preview_tabs(preview, live) -> None:
    """Copy the live strip's tabs onto a fresh preview instance.

    The inspector's config snippet carries construction values only —
    without this, a stateful composite like the tab strip previews as an
    empty bar (nothing but the panel backdrop). Runs after every preview
    rebuild; safe no-op when the live strip has no tabs."""
    try:
        for index in range(live.count()):
            preview.addTab(live.tabText(index))
        preview.setCurrentIndex(live.currentIndex())
    except Exception:
        pass


def _refresh_config_applied(live, applied: tuple[str, ...]) -> None:
    """Re-run the layout/close-button passes ``__init__`` performs, so
    config-snippet values written onto the LIVE instance take effect:
    margins/spacing re-apply, the tab height re-syncs, and the close
    buttons are rebuilt with the current size/icon/offset (the generic
    attribute write + repaint cannot see these)."""
    try:
        live._apply_layout_metrics()
        live._sync_visual_tab_height()
        live.tab_bar._relayout()
        live.tab_bar.updateGeometry()
        live.tab_bar.update()
        for index in range(live.count()):
            live.tab_bar.setTabButton(
                index, ButtonPosition.RightSide, None
            )
        live.refresh_close_buttons()
        live.updateGeometry()
        live.update()
    except Exception:
        pass


AdaptiveTabStrip.inspect_spec = InspectSpec(
    family="AdaptiveTabStrip",
    state=(
        SpecField("count", "count"),
        SpecField("current_index", "currentIndex"),
    ),
    token_family=(
        "surface.list",
        "surface.background",
        "separator.color",
        "button.toggle.background.hover",
        "WindowText",
        "accent",
    ),
    preview_seed=_seed_preview_tabs,
    apply_config_refresh=_refresh_config_applied,
    docs='docs/user/TABS_API.md',
)

from sli_ui_toolkit.ui.widget_descriptor import InspectSection, WidgetDescriptor

AdaptiveTabStrip.widget_descriptor = WidgetDescriptor(
    family="AdaptiveTabStrip",
    inspect=InspectSection(
        state=AdaptiveTabStrip.inspect_spec.state,
        token_family=AdaptiveTabStrip.inspect_spec.token_family,
        preview_seed=AdaptiveTabStrip.inspect_spec.preview_seed,
        apply_config_refresh=AdaptiveTabStrip.inspect_spec.apply_config_refresh,
        docs=AdaptiveTabStrip.inspect_spec.docs,
    ),
)