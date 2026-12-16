# Tabs API

Two independent tab families for two different jobs — pick by what the tabs
represent, not by look.

## TopTabBar / TopTabHost

Horizontal content-section tabs for dialogs (export settings, wizards). Twin of
`IconListWidget` on the other axis — not for closable workspace documents.

```python
from sli_ui_toolkit.widgets import TopTabHost

tabs = TopTabHost()
tabs.addTab(standard_page, "Standard")
tabs.addTab(manual_page, "Manual")
tabs.currentChanged.connect(on_tab_changed)
```

`TopTabBar` alone is enough when the host already owns a stack. Tab chrome is
painter-driven (`top_tab` Button variant); do not style tabs with QSS.
`TopTabBar(painted_tabs=True)` / `TopTabHost(painted_tabs=True)` paint every tab
in the bar itself with bar-owned hit-testing, focus and tab-change veto (no
per-tab child `Button`); the default or a supplied `tab_factory` keeps the
child-button compatibility path. `TopTabHost` resizes and settles only the
current page on a host resize; a non-current page is deferred and fitted
synchronously in the turn it becomes current.

Implementation lives under `sli_ui_toolkit.ui.widgets.composite.top_tab_bar/`
(`bar`, `host`, `pane`, `chrome`, `tab_button`, …) — import the public types
from `sli_ui_toolkit.widgets`.

`TopTabBar` / `TopTabItem` / `TopTabHost` — `TopTabBar` is the painted strip;
`TopTabHost` adds a page stack with folder-tab chrome and a `QTabWidget`-like API
(`addTab`, `setCurrentIndex`, `setTabText`, …)
(`src/sli_ui_toolkit/ui/widgets/composite/top_tab_bar/host.py:51`,
`src/sli_ui_toolkit/ui/widgets/composite/top_tab_bar/bar.py`).

The frame between the host and its stack (`TopTabPane`) exists only when there is
something to paint: the pane fill (`pane_fill_token`), a rounded radius
(`pane_radius`), a chrome ring (`chrome_inset`) or a tab-style border. A host that
paints none of them is not wrapped in an empty frame — the stack becomes the
host's own child and takes the page gutter (`pane_inset`) as its
`contentsMargins`, which is exactly what the `QStackedWidget{padding:…}` it
replaces did. The page rect is identical in both shapes; the tree is one level
shallower without a surface:

```python
# RVE's settings tabs: no pane surface, pages inset 10/5 - `host -> TopTabStack -> page`
tabs = TopTabHost(pane_fill_token=None, pane_radius=0, chrome_inset=0,
                  pane_inset=(10, 5, 10, 5), tab_style=TabStyle(border=False))
```

## AdaptiveTabStrip

Compact workspace-style tabs with a trailing add button and adaptive close
buttons.

```python
from sli_ui_toolkit.widgets import AdaptiveTabStrip, CloseButtonPolicy

tabs = AdaptiveTabStrip(
    add_icon=AppIcon.ADD,
    close_icon=AppIcon.CLOSE,
    close_policy=CloseButtonPolicy.ALL_WHEN_FIT_ELSE_CURRENT,
    single_tab_closable=True,
)
tabs.addRequested.connect(create_workspace)
tabs.tabCloseRequested.connect(close_workspace)
tabs.currentChanged.connect(activate_workspace)
```

The strip reserves close-button width for every tab, so switching the selected
tab never changes tab widths. With the default close policy, every close button
is shown while full-size tabs fit; otherwise only the current tab keeps one.
Close glyphs and their hit/hover regions are painted in the strip's own
surface (no per-tab close slot/Button `QWidget` children); a host that installs
a real close widget through `setTabButton` keeps the widget path.

Width follows the same "last resort" rule. Tabs start at their natural width;
when the labels stop fitting they compress proportionally, down to a couple of
glyphs of text beside the close slot. Only when even those minimum widths
overflow does the strip scroll — with a painter-drawn chevron in a gutter on
each side: one whole-tab step per click, hold to repeat, dimmed at the ends of
the row. Scrolled tabs keep their natural width (so scrolling always reveals a
readable label), and a close slot scrolled under a gutter is hidden rather than
floating over the arrow. The wheel over the strip scrolls it and never activates
or switches a tab; `currentChanged` fires only from clicks, keys and
programmatic selection. Do not "fix" a wheel that feels wrong by ignoring the
event when there is nothing to scroll: an ignored wheel propagates to the host,
where it can be mapped to next/previous tab — the strip must own the gesture
wherever the pointer is over it (`src/sli_ui_toolkit/ui/widgets/composite/adaptive_tab_strip/tab_bar.py:737-745`: the wheel event is always accepted).

`AdaptiveTabStrip` exposes common `QTabBar`-style methods such as `addTab`,
`removeTab`, `count`, `setCurrentIndex`, `setTabData`, `setTabIcon`, and their
getters. A tab icon (a themed `QIcon`) is painted left of the label and adds
its size + gap to the tab's natural width. The underlying widgets are
available as `tab_bar` and `add_button`
(`src/sli_ui_toolkit/ui/widgets/composite/adaptive_tab_strip/widget.py:69,73`).

### Reordering

Drag-to-reorder is opt-in — nothing changes for a host that does not ask for
it:

```python
tabs.setMovable(True)          # default: False
tabs.tabMoved.connect(on_order_changed)   # (from_index, to_index)
tabs.moveTab(2, 0)             # same code path the drag uses
```

`tabMoved` fires exactly once per reorder, after the move, with
`QTabBar.tabMoved`'s semantics: `to_index` is the tab's FINAL index
(`src/sli_ui_toolkit/ui/widgets/composite/adaptive_tab_strip/tab_bar.py:104,379-401`;
`tab_bar._movable` starts `False` at :122). The
active tab keeps its identity — if the active tab is the one dragged,
`currentIndex` follows it and `currentChanged` fires because that number
changed; dragging another tab leaves the same tab active (its index follows).
Text, `tabData`, tooltip and the tab's close-button slot travel with the tab.

The gesture is internal (no Qt Drag&Drop MIME, no external drop targets): the
press only becomes a drag after `QApplication.startDragDistance()`, a
painter-drawn line in the accent token marks the insertion gap, and the drop
is a cancel — never a silent reorder — when the pointer leaves the strip,
Escape is pressed, or the release does not land on a tab. A press on a close
slot never arms a drag. Zero- and one-tab strips are no-ops.

See also [API_CATALOG.md](API_CATALOG.md) for the full widget index.
