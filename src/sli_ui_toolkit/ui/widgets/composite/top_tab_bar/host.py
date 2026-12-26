"""TopTabHost — TopTabBar + bordered page stack (tab-host API)."""

from __future__ import annotations
from sli_ui_toolkit.ui.managers.ui_metrics import connect_weak_slot

from collections.abc import Callable

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

from .style import TabStyle
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip import CloseButtonPolicy
from sli_ui_toolkit.ui.widgets.composite.top_tab_bar import chrome as pane_chrome
from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.bar import TopTabBar
from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.constants import (
    DEFAULT_PANE_RADIUS,
    DEFAULT_TAB_RADIUS,
    content_inset_for_radii,
)
from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.pane import TopTabPane
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import TokenOverrideMixin


def _normalize_pane_radii(
    pane_radius: int | tuple[int, int, int, int],
) -> tuple[int, int, int, int]:
    if isinstance(pane_radius, tuple):
        values = [int(r) for r in pane_radius[:4]]
        if not values:
            values = [DEFAULT_PANE_RADIUS]
        while len(values) < 4:
            values.append(values[-1])
        return (values[0], values[1], values[2], values[3])
    r = int(pane_radius)
    return (r, r, r, r)


class TopTabHost(QWidget, TokenOverrideMixin):
    """Folder-tab host: ``TopTabBar`` + bordered content stack."""

    currentChanged = Signal(int)
    #: emitted when a tab's close (X) region is clicked — hosts decide what
    #: to do (typically ``removeTab``); disabled by default (``NONE``).
    tabCloseRequested = Signal(int)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        tab_height: int = 32,
        pane_radius: int | tuple[int, int, int, int] = DEFAULT_PANE_RADIUS,
        expand_tabs: bool = False,
        close_policy: CloseButtonPolicy = CloseButtonPolicy.NONE,
        pane_inset: int | tuple[int, int, int, int] | None = None,
        chrome_inset: int = 1,
        tab_radius: int = DEFAULT_TAB_RADIUS,
        pane_fill_token: str | None = "surface.background",
        tab_style: "TabStyle | None" = None,
        tab_factory=None,
        painted_tabs: bool = False,
    ) -> None:
        super().__init__(parent)
        # `None` = the host's page paints its own body and the pane must stay transparent (see `paint_pane_chrome`).
        self._pane_fill_token = pane_fill_token
        self._tab_style = tab_style or TabStyle()
        self._bar_gap = max(0, int(self._tab_style.gap))
        self._pane_radii = _normalize_pane_radii(pane_radius)
        self._pane_radius = self._pane_radii[0]
        self._pages: list[QWidget] = []
        self._labels: list[str] = []
        #: Pages not laid out against the CURRENT stack size. Non-current pages keep their previous
        #: size and are fitted synchronously when they become current -- QStackedLayout.StackOne
        #: never lays them out on its own.
        # Stock-geometry answers: a host replacing a QTabWidget needs its pane to start exactly where the stock stack
        # did. PANE_CONTENT_INSET (2) and the 1 px chrome are right for a rounded pane and wrong for a flat one -
        # measured on a migrated page: with the defaults the tab bar pushed the pane 7 px down and 2 px in, and every
        # widget below shifted. `pane_inset=None` keeps the radius-derived inset.
        self._chrome_inset = max(0, int(chrome_inset))
        #: Per-side pane padding. A host replacing a stock `QStackedWidget` that carried `padding:5px 10px` in its
        #: stylesheet needs 10 px horizontally and 5 vertically - a uniform `int` cannot express that, and the gutters
        #: move every page inside the stack when the stylesheet goes (measured: pages shifted 10 px left, 5 up, and
        #: grew 20 px wide).
        if pane_inset is None:
            _inset = content_inset_for_radii(self._pane_radii)
            self._content_margins = (_inset, _inset, _inset, _inset)
        elif isinstance(pane_inset, (tuple, list)):
            _l, _t, _r, _b = (max(0, int(v)) for v in pane_inset)
            self._content_margins = (_l, _t, _r, _b)
        else:
            _v = max(0, int(pane_inset))
            self._content_margins = (_v, _v, _v, _v)
        self._content_inset = self._content_margins[0]

        root = QVBoxLayout(self)
        root.setContentsMargins(
            self._chrome_inset,
            0,
            self._chrome_inset,
            self._chrome_inset,
        )
        root.setSpacing(0)

        self.tab_bar = TopTabBar(
            self,
            tab_height=tab_height,
            expand_tabs=expand_tabs,
            show_indicator=False,
            corner_radius=self._tab_style.tab_radius(tab_radius),
            style=self._tab_style,
            close_policy=close_policy,
            tab_factory=tab_factory,
            painted_tabs=painted_tabs,
        )
        self.tab_bar.setObjectName("TopTabBar")
        # A bar that is wider than its host used to run past the pane and clip its last tabs with no affordance: the bar
        # may now shrink below its content hint (it elides its tabs to fit - see `TopTabBar._fit_tabs`).
        self.tab_bar.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        root.addWidget(self.tab_bar)
        if self._bar_gap:
            root.addSpacing(self._bar_gap)
        self.tab_bar.tabCloseRequested.connect(self.tabCloseRequested.emit)

        # A pane frame exists to PAINT something: the fill, the rounded stroke, the selected-tab cover, the 1 px chrome
        # ring. A host that paints none of it (RVE: `pane_fill_token=None`, `pane_radius=0`, `chrome_inset=0`,
        # `TabStyle(border=False)`) was left with an empty QFrame whose only job was the page gutter - one widget level
        # between the host and the pages, doing nothing but margins (owner decision 2026-11-23).
        # Such a host puts the stack where the pane was and gives the gutter
        # to the stack itself: `QStackedLayout` ignores the LAYOUT's margins (measured: `layout().setContentsMargins
        # (20,10,20,10)` still laid the page out at (0,0,400,300)), but it honours the WIDGET's `contentsRect`, which is
        # what a QSS `padding` has always done (measured: `stack.setContentsMargins(20,10,20,10)` -> page (20,10,360,280),
        # kept across a page switch and a resize). The page lands on the identical rect, one level shallower.
        pane_paints = (
            self._pane_fill_token is not None
            or any(self._pane_radii)
            or self._chrome_inset > 0
            or bool(self._tab_style.border)
        )
        pane = TopTabPane(self) if pane_paints else None
        self._pane = pane
        self.pages_stack = QStackedWidget(pane if pane is not None else self)
        self.pages_stack.setObjectName("TopTabStack")
        self.pages_stack.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        if pane is not None:
            pane_layout = QVBoxLayout(pane)
            pane_layout.setContentsMargins(*self._content_margins)
            pane_layout.setSpacing(0)
            pane_layout.addWidget(self.pages_stack)
            pane_chrome.clear_stack_content_clip(self.pages_stack)
            pane_chrome.apply_stack_fill(self.pages_stack)
            root.addWidget(pane, 1)
        else:
            # Nothing to fill, so the stack must not autofill either: the page behind shows through the gutter, exactly
            # as it did through the unpainted pane. Widget margins, not layout margins - see above.
            self.pages_stack.setContentsMargins(*self._content_margins)
            pane_chrome.clear_stack_content_clip(self.pages_stack)
            root.addWidget(self.pages_stack, 1)

        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )

        # `QStackedLayout` in its default StackOne mode lays out ONLY the current page; the others keep whatever size
        # they had when they were last current. Switch to one of those and it is shown at that stale size: its content
        # clips at the old width and the strip that was never covered keeps the previous page's pixels - the host app
        # measured pages at 434x592 and 480x515 inside a 500x571 host, cut exactly at the stale width, healed only by a
        # window resize (RVE, 2026-11-22; BlinkTable documented the same mechanism and patched it per pane in
        # docs/dev/rendering/investigations/ui-inspector-csd-corner-clip.md:80-97). The guarantee belongs HERE, so no
        # consumer has to repeat the event filter.
        self.pages_stack.installEventFilter(self)
        self.tab_bar.currentChanged.connect(self._on_bar_changed)
        try:
            connect_weak_slot(ThemeManager.get_instance().theme_changed, self, "_refresh_pane")
        except Exception:
            pass

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_pages()
        self._repaint_pane()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().showEvent(event)
        # The stack gains its real contentsRect on show: fit the current page
        # before its first paint (non-current pages stay deferred).
        self._fit_pages()

    def _repaint_pane(self) -> None:
        """Repaint the pane surface, if this host has one (a host that paints nothing has nothing to repaint)."""
        if self._pane is not None:
            self._pane.update()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt API
        if watched is self.pages_stack and event.type() == QEvent.Type.Resize:
            self._fit_pages()
        return super().eventFilter(watched, event)

    def _fit_pages(self) -> None:
        """Fit + settle only the CURRENT page; non-current pages wait for their switch.

        `QStackedLayout` in StackOne mode lays out only the shown page; the others keep whatever size they had when last
        current (Qt's 640x480 at creation, or a previous window width) and paint clipped at that stale rect when switched
        to (RVE, 2026-11-22). The old idiom resized + settled EVERY page on every host resize -- layout activation for
        pages that were not visible. Now the visible page is kept exact live; each deferred page is fitted synchronously
        in `_on_bar_changed`, in the same turn it becomes current and before its first paint.
        """
        size = self.pages_stack.contentsRect().size()
        if size.isEmpty():
            return
        current = self.currentIndex()
        for index, page in enumerate(self._pages):
            if index == current:
                if page.size() != size:
                    page.resize(size)
                self._settle(page)

    @staticmethod
    def _settle(page) -> None:
        """Re-run the page's layout synchronously, refreshing its scroll area's hint if it has one."""
        try:
            from sli_ui_toolkit.ui.layout_settle import settle_layout
        except Exception:                     # the helper is optional for a bare host
            return
        scroll_area = getattr(page, "scroll_area", None) or getattr(page, "_scroll", None)
        try:
            settle_layout(page, scroll_area)
        except Exception:
            pass

    def _apply_content_clip(self) -> None:
        # Masks caused neighbour-framebuffer bleed; square content is kept
        # inside the rounded fill via ``_content_inset`` instead.
        pane_chrome.clear_stack_content_clip(self.pages_stack)

    def _selected_tab_cover_in_pane(self, pane: QWidget):
        return pane_chrome.selected_tab_cover_rect(
            host=self,
            pane=pane,
            tab_bar=self.tab_bar,
            current_index=self.currentIndex(),
            content_inset=self._content_inset,
        )

    def _on_token_overrides_changed(self) -> None:
        overrides = dict(self.token_overrides())
        targets = [getattr(self, "tab_bar", None), *self.findChildren(TopTabPane)]
        for target in targets:
            if target is None:
                continue
            for key in list(target.token_overrides()):
                if key not in overrides:
                    target.clear_token_overrides(key)
            if overrides:
                target.set_token_overrides(overrides)

    def addTab(self, widget: QWidget, label: str) -> int:
        widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        widget.setAutoFillBackground(False)
        widget.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self._labels.append(str(label))
        self._pages.append(widget)
        self.pages_stack.addWidget(widget)
        self.tab_bar.add_item(str(label))
        if self.tab_bar.currentIndex() < 0:
            self.setCurrentIndex(0)
        else:
            self._repaint_pane()
        return self.count() - 1

    def insertTab(self, index: int, widget: QWidget, label: str) -> int:
        index = max(0, min(int(index), self.count()))
        current = self.tab_bar.currentIndex()
        if current >= index:
            current += 1
        widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        widget.setAutoFillBackground(False)
        widget.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self._labels.insert(index, str(label))
        self._pages.insert(index, widget)
        self.pages_stack.insertWidget(index, widget)
        self._rebuild_bar(current if self.count() > 1 else 0)
        self._repaint_pane()
        return index

    def removeTab(self, index: int) -> None:
        if index < 0 or index >= self.count():
            return
        current = self.tab_bar.currentIndex()
        self._labels.pop(index)
        widget = self._pages.pop(index)
        self.pages_stack.removeWidget(widget)
        if not self._pages:
            self.tab_bar.clear()
            self._repaint_pane()
            return
        if current < 0:
            target = 0
        elif current == index:
            target = min(index, self.count() - 1)
        elif current > index:
            target = current - 1
        else:
            target = current
        self._rebuild_bar(target)
        self._repaint_pane()

    def count(self) -> int:
        return len(self._pages)

    def currentIndex(self) -> int:
        return self.tab_bar.currentIndex()

    def setCurrentIndex(self, index: int) -> None:
        self.tab_bar.setCurrentIndex(index)

    def set_tab_change_guard(self, guard: Callable[[int], bool] | None) -> None:
        """Veto user-gesture tab switches (click / keyboard activation) before they happen.

        The guard receives the target index and answers True to allow, False to stay put;
        programmatic `setCurrentIndex` bypasses it. See `TopTabBar.set_tab_change_guard`.
        """
        self.tab_bar.set_tab_change_guard(guard)

    def currentWidget(self) -> QWidget | None:
        idx = self.currentIndex()
        if 0 <= idx < len(self._pages):
            return self._pages[idx]
        return None

    def setCurrentWidget(self, widget: QWidget | None) -> None:
        if widget is None:
            return
        idx = self.indexOf(widget)
        if idx >= 0:
            self.setCurrentIndex(idx)

    def indexOf(self, widget: QWidget | None) -> int:
        if widget is None:
            return -1
        try:
            return self._pages.index(widget)
        except ValueError:
            return -1

    def widget(self, index: int) -> QWidget | None:
        if 0 <= index < len(self._pages):
            return self._pages[index]
        return None

    def tabText(self, index: int) -> str:
        return self.tab_bar.tabText(index)

    def setTabText(self, index: int, text: str) -> None:
        if 0 <= index < len(self._labels):
            self._labels[index] = str(text)
        self.tab_bar.setTabText(index, text)

    def tabBar(self) -> TopTabBar:
        return self.tab_bar

    def _on_bar_changed(self, index: int) -> None:
        if 0 <= index < self.pages_stack.count():
            self.pages_stack.setCurrentIndex(index)
            # Before it paints: this page may never have been current since the stack last changed size. Settled
            # synchronously (a tab-change slot is not a resizeEvent), so the first frame after the switch agrees.
            self._fit_pages()
        self.pages_stack.update()
        self._repaint_pane()
        self.currentChanged.emit(index)

    def _rebuild_bar(self, current: int) -> None:
        self.tab_bar.clear()
        for text in self._labels:
            self.tab_bar.add_item(text)
        if self.count() <= 0:
            return
        target = max(0, min(int(current), self.count() - 1))
        self.tab_bar.setCurrentIndex(target)

    def _refresh_pane(self, *_args) -> None:
        if self._pane is not None:
            pane_chrome.apply_stack_fill(self.pages_stack)
        self._repaint_pane()
