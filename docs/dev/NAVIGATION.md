# Keyboard navigation

Canonical reference for `NavigationManager` (`ui/managers/navigation_manager.py`)
and the canonical navigation model (`ui/managers/navigation_model.py`). Read
this before adding a widget, page, toolbar, popup or flyout.

## 1. One owner, one declaration surface

`NavigationManager` installs an event filter on `QApplication` and owns all
navigation-key routing. No widget `keyPressEvent`, `eventFilter` or
`shortcutOverride` may consume arrow or Home/End keys. The AST guard
`tests/test_nav_arrow_owner_guard.py` has an empty allowlist: any accepting
handler fails the scan, and `tests/test_nav_legacy_seams_guard.py` rejects
reintroduced legacy seams (`NavigationSection`, `extra_keys`, custom
`navigate`, `nav_rows`/`nav_sub_targets`, L1 layer aliases).

Navigation is declared through one model:

- **Layers** (`NavigationNode`, kinds `base`, `popup`, `flyout`, `menu`,
  `combo`, `modal`) own keys for their subtree/geometry. Only the top live
  layer receives navigation keys; transient layers pop on Escape and restore
  their opener.
- **Regions** (`NavigationRegion`, layouts `rows`, `grid`, `side-column`,
  `terminal`) declare layout data only — no key handling. `rows` may be a
  sequence or callable; region `edges` maps directions to `"consume"`,
  `"yield"`, `"wrap"`, `"opener"`/`"pop"` or another region's id.
- **Controls** (`NavigationControl`) are focusable leaves with declared
  `ControlCapability` sets; class capabilities are registered once per widget
  class with `declare_control_capabilities`. Painted sub-targets (e.g. the
  SpinBox/Stepper/TimeLineEdit step gutter) are declared as
  `NavigationControl.sub_targets` on the control/class and share the owner
  widget, so Qt focus stays on one Tab stop.

A widget never captures navigation keys itself; it declares capabilities and
the manager routes keys:

| Capability | Behaviour |
|---|---|
| `ACTIVATION` | Space/Return/Enter activate; auto-repeat suppressed |
| `VALUE_EDIT` | Enter begins/commits edit mode, Escape reverts, arrows adjust only while editing |
| `CARET` | Left/Right/Home/End delegate to the widget's caret/selection handler; returning False yields at the boundary to the region walk |
| `IDLE_ARROWS` | Exact declared non-Up/Down keys (e.g. Timeline Left/Right/Home/End, typed fields PageUp/PageDown) route to `handle_idle_key` |
| `PAGE_SCROLL` | PageUp/PageDown/Home/End page commands for read-only/terminal surfaces |
| `NO_ARROW_CAPTURE` | Default leaf: arrows belong to the region walk |

`tests/_nav_contract.py` provides `assert_yields_arrows_when_idle(make_widget)`
so every widget `keyPressEvent` override that mentions arrows proves it leaves
Up/Down unaccepted while idle. `tests/value_controls_allowlist.py` records the
two value-control shapes (edit mode vs typed field with PageUp/PageDown) and
their behavioural tests in `tests/test_value_control_edit_contract.py`.

## 2. Declaring a page, toolbar or overlay

```python
from sli_ui_toolkit.managers import (
    ControlCapability,
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)

mgr = NavigationManager.get_instance()
page_node = mgr.declare_surface(
    page_owner,
    [
        NavigationRegion(layout="rows", id="rows", rows=lambda: visible_rows()),
        NavigationRegion(
            layout="side-column", id="rail", rows=[[NavigationControl(rail)]],
            edges={"right": "rows"},
        ),
    ],
    kind="base",
)
popup_node = mgr.push_layer(
    popup_owner,
    kind="popup",
    regions=[NavigationRegion(layout="rows", rows=popup_rows)],
    on_close=popup_owner.hide,
)
mgr.pop_layer(popup_node)
```

- `NavigationRegion(layout="rows", container=container)` scans visible
  TabFocus descendants by visual rows (`group_visual_rows`) when explicit
  `rows` are omitted. Explicit `rows` keep the host's order, including
  cross-container layouts.
- `grid` is 2-D row/cell bands, `side-column` is a rail with explicit edges,
  and `terminal` is a read-only pane whose `PAGE_SCROLL` control handles page
  keys while Up/Down stay the layer walk.
- Inline content (expanded cards, added rows, revealed grids) mutates the
  existing layer's regions/rows; it never pushes a layer.
- Focus/visibility: pushing a transient layer saves the opener and lands on
  the first visible enabled control; popping restores the opener or the
  previous layer's active control. Hidden/destroyed owners and failed
  `alive_check` prune stale layers.

### 2.1 Flyout side metadata and retained bindings

For hosts that still import the retained helpers `bind_flyout`,
`bind_group_flyout`, `bind_auto_preview` and `as_nav_row` from
`sli_ui_toolkit.managers`:

```python
from sli_ui_toolkit.managers import bind_flyout, bind_auto_preview

bind_flyout(anchor, flyout, side="above")       # canonical side metadata
bind_auto_preview(anchor, flyout, side="above") # hover/click/focus preview only
```

`NavigationManager.link`/`flyout_side` store the side; canonical surfaces map
the bound side to an `opener` edge (above→Up, below→Down, left/right→Left/Right)
and `_AutoPreviewController` owns no keys. `_nearest_focus` on a flyout is still
read by the surface host for initial focus landing.

## 3. Value controls and the step gutter

- `Slider` declares `VALUE_EDIT` and implements `beginEdit`/`commitEdit`/
  `revertEdit`/`adjust(direction)`. Enter enters edit mode, arrows/WASD adjust
  only while editing, Enter commits, Escape reverts; idle arrows move the ring.
- `SpinBox`/`DoubleSpinBox`/`Stepper`/`TimeLineEdit` inherit `CARET` from
  `CustomLineEdit` and declare `IDLE_ARROWS` for exact PageUp/PageDown keys.
  Left/Right stay caret movement and Up/Down navigate rows.
- The ▲/▼ gutter is one declared painted `NavigationControl` sub-target
  (`name="step-gutter"`, same owner widget) contributed by `StepButtonsMixin`:
  Right at the caret edge enters it, Up/Down step the value, Left returns to
  the field, and Qt focus never leaves the single focus stop. There is no
  child arrow widget and no widget key handler.

## 4. Modal layers

Modality is a layer kind, not registration order: `push_layer(owner,
kind="modal", regions=...)` blocks lower layers and redirects foreign focus in
the same window back into the modal owner; Tab cycles the owner's visible
enabled TabFocus descendants. Escape is not auto-popped for `modal`; the
surface supplies its own action/close policy. `_modal_ceiling`, `modal=True`
sections and section-order coexistence were removed in L2c.

## 5. Nested layouts (grid/side column inside rows)

A 2-D grid or a rail inside a page is a separate **region** in the same layer
with an explicit edge policy, not a nested section:

```python
page = mgr.declare_surface(page, [
    NavigationRegion(layout="side-column", id="rail", rows=rail_rows,
                     edges={"right": "cards"}),
    NavigationRegion(layout="rows", id="cards", rows=card_rows,
                     edges={"left": "rail", "up": "yield", "down": "yield"}),
])
```

Region edge targets resolve to the spatially nearest valid control in the
target region on each keypress (see §21.4), so dynamic rows/rails recompute
fresh.

## 6. Checklists

**Adding/declaring a new page or toolbar:**

- [ ] Declare one base surface with `NavigationManager.declare_surface(owner,
      regions, kind="base")`; use `NavigationRegion(layout="rows",
      container=...)` for auto-row containers or explicit `rows` for curated
      order. Never call a removed `register`/`declare_graph` API.
- [ ] Attach state/action callbacks on `NavigationControl` (`on_activate`,
      `on_adjust`, `on_idle_key`, `on_caret`, `on_page_scroll`, `on_escape`) or
      implement the named widget hooks; never add a key map to `keyPressEvent`.
- [ ] Use `on_escape` for a base-layer Escape action; transient layers pop and
      restore their opener.

**Adding a widget with key behaviour:**

- [ ] Prefer declaring a canonical `ControlCapability` on the widget class
      (`declare_control_capabilities`) plus region/control data on the hosting
      surface. Do not capture arrow keys in `keyPressEvent`/`eventFilter`.
- [ ] Value-edit controls implement `beginEdit`/`commitEdit`/`revertEdit`/
      `adjust(direction)` and declare `VALUE_EDIT`; typed fields keep Left/Right
      caret (`CARET`) and declare exact `IDLE_ARROWS` (never Up/Down).
- [ ] Add a case to `tests/test_nav_arrow_key_contract.py` using
      `assert_yields_arrows_when_idle`; register value controls in
      `tests/value_controls_allowlist.py` (drives the AST/value-contract gate).
- [ ] Keep `ARROW_OWNERS_ALLOWLIST` in `tests/test_nav_arrow_owner_guard.py`
      empty (0 entries): the guard fails any accepting handler.
- [ ] Painted in-control regions (like the step gutter) are declared as
      painted sub-targets on `NavigationControl`, not focusable child widgets
      and not duck-typed `nav_sub_targets()` hooks.

**Adding a transient surface/flyout/overlay:**

- [ ] Push `kind="popup"|"flyout"|"menu"|"combo"|"modal"` with regions, opener
      and `on_close`; Escape pops transient kinds and restores the opener.
- [ ] Sound/geometry stays in the surface; do not add a parallel key handler.

## 18. Widget key maps and canonical capabilities

Every widget below is a leaf of the canonical model; arrows are the manager's
unless the widget declares a capability. Activation is Space/Return/Enter only,
and arrival is never activation. The ring is the shared `FocusLayer` /
`paint_focus_ring`, painted for keyboard focus only.

| Widget | Declaration |
|---|---|
| `Button` + subclasses (`CheckBox`, `RadioButton`, tab buttons, menu rows) | `ACTIVATION`; Space/Return/Enter activate, auto-repeat suppressed |
| `InstancesCounterButton` | `ACTIVATION` + `CARET`: Up adds, Down removes when allowed; Plus/Minus stay non-arrow keys |
| `TextListWidget` | rows control with `ACTIVATION` + `PAGE_SCROLL` + `CARET`: Up/Down/Shift selection, Home/End, PageUp/PageDown; Ctrl+A/Escape stay text paths |
| `ContextMenu` | `kind="menu"` layer rows; Up/Down wrap, Home/End, PageUp/PageDown `IDLE_ARROWS`, `ACTIVATION` Enter, Escape pops; type-ahead text path stays |
| `MenuStrip` | base `rows` surface; `ACTIVATION` + `IDLE_ARROWS` Left/Right cursor + `CARET` Down opens menu layer |
| `ComboBox` | `ACTIVATION` + `CARET`; closed yields arrows, open pushes `kind="combo"` layer over field/items regions |
| `CalendarWidget` | base `grid` region; `ACTIVATION` + `CARET` arrows/Home/End + `PAGE_SCROLL` PageUp/PageDown month step |
| `ListPanel` | panel + rows regions; `ACTIVATION`/`CARET`/`PAGE_SCROLL` |
| `TimelineWidget` | `IDLE_ARROWS` exact Left/Right/Home/End; Shift = 10 frames; Space/Delete/Backspace/Plus/Minus non-arrow keys with `ShortcutOverride` claim |
| `Slider` | `VALUE_EDIT` |
| `SpinBox` / `Stepper` / `TimeLineEdit` | `CARET` + `IDLE_ARROWS` PageUp/PageDown; painted `step-gutter` sub-target |
| `Text` / `CustomLineEdit` / `TextCanvasCore` | `CARET`; read-only `HelpDocumentBodyCore` = `terminal` + `PAGE_SCROLL` |
| `DropZoneLabel` | `ACTIVATION` Enter/Space emits `activated` |

**AST arrow-owner guard.** `tests/test_nav_arrow_owner_guard.py` scans
`src/sli_ui_toolkit/**/*.py` with `ast` for key-event handlers and helpers that
accept `Key_Left`/`Key_Right`/`Key_Up`/`Key_Down`/`Key_Home`/`Key_End`.
`ARROW_OWNERS_ALLOWLIST` is empty since L2c; `event.ignore()`-only and non-arrow
handlers are not flagged, dead entries fail. See `docs/dev/AST_GUARDS.md`.

**Legacy seam guard.** `tests/test_nav_legacy_seams_guard.py` fails if a legacy
module (`navigation_sections.py`, `navigation_layers.py`,
`navigation_descriptor.py`), seam name (`NavigationSection`, `extra_keys`,
`declare_graph`, `nav_rows`, `nav_sub_targets`, `arrow_gate_open`, …), custom
`navigate` method, `modal=True` section declaration or manager `register`/
`unregister` call reappears in toolkit source.

Discovery rule: `nav_rows.accepts_keyboard_focus(widget)` (`ui/managers/nav_rows.py`)
— enabled, not explicitly hidden, and `focusPolicy() & TabFocus` — is the
single predicate used by canonical auto rows, click realign, flyout leaf
filters and probes. `ClickFocus`/`NoFocus` stay out of the arrow ring. Public
helpers exported from `sli_ui_toolkit.managers`:
`accepts_keyboard_focus`, `is_scroll_pane`, `group_visual_rows`, `focus_reason`
and `resolve_keyboard_focus`.

**Cancelling a pending click realign.** `ClickRealignCoordinator.cancel()` clears
`realign_pending` and `last_click_pos`; `NavigationManager.cancel_click_realign()`
is the public wrapper. Realign resolves the canonical base node/control nearest
the click before dispatching the next arrow; controls declaring `IDLE_ARROWS`
are left to consume the key without forcing the keyboard ring.

## 19. Navigation probe, scenarios and monkey

`sli_ui_toolkit.devtools.nav_probe` supplies `NavProbe(app, window, Qt, QTest)`:
pressing real keys through the manager's real canonical wiring, measuring
reachability, traps, focus-fight/lost/disabled/hidden/occluded outcomes and
recording the edge path after quiescence. It proves arrival and placement, not
host intent or painting.

`devtools.nav_monkey` adds sequential `NavScenario` actions (`key`, `click`,
`move`, `wheel`, `quiesce`, `wait`), host checks (`check`, `expect_focus`,
`expect_state`), violations (`focus-lost`, `focus-fight`, `click-missing`,
`click-disabled`, `click-occluded`, `dead`, `off-window`, `clipped`,
`not-scrolled`, `occluded`, `disabled`, `hidden`, `trap`, `check-failed`,
`spatial-jump`) and the seeded `NavMonkey`/`run_monkey` driver.
`devtools.nav_layout.LayoutMap` snapshots window geometry (`ControlBox`,
`rows`/`columns`/`nearest`/`neighbors`/`hit_test`/`sample_point`), with lazy
occlusion/sample geometry and geometry-aware arrow consistency checks. The
synthetic selftests live in `tests/devtools/test_nav_monkey.py` (probe/monkey)
and `tests/devtools/test_nav_layout.py` (geometry map).

## 21. Canonical navigation model/API

`NavigationManager` owns ONE stack of `NavigationNode` layers. Each node
declares layout-only `NavigationRegion`s (no key handling), whose
`NavigationControl` leaves declare capabilities from `ControlCapability`. The
toolkit owns key dispatch, edge policy by kind/region, Tab/Backtab, activation
auto-repeat, value-edit delegation, caret delegation, focus restore and
pruning. The canonical API has no `section=`, `extra_keys=`, host `navigate()`,
`modal` registration-order ceiling, `nav_rows`/`nav_sub_targets` duck hooks or
widget arrow-key handler.

### 21.1 Model

- `NavigationNode(owner, kind="base", *, regions=(), opener=None,
  on_close=None, alive_check=None)` — kinds: `base`, `popup`, `flyout`, `menu`,
  `combo`, `modal`. `parent` is the layer below; `opener` restores on pop;
  `on_close` runs on pop; `alive_check` is consulted on pruning; `owner` is a
  weakref. Inline content mutates regions/rows in the existing layer and never
  pushes a layer.
- `NavigationRegion(layout="rows", rows=(), container=None, id=None,
  edges={})` — layouts `rows`, `grid`, `side-column`, `terminal`. `rows` is a
  sequence or callable; entries are `NavigationControl`/`QWidget` (own row) or
  sequences of them. With `rows` omitted the region scans `container` (default
  owner) by visual-row geometry. `edges` maps
  `up`/`down`/`left`/`right`/`tab`/`backtab` to `"consume"`, `"yield"`,
  `"wrap"`, `"opener"`/`"pop"`, or another region's `id` (spatial target).
- `NavigationControl(widget, *, capabilities=frozenset(), idle_keys=frozenset(),
  on_activate=None, on_adjust=None, on_idle_key=None, on_caret=None,
  on_page_scroll=None, on_escape=None, on_enter=None, on_leave=None,
  sub_targets=(), name=None)` — one focusable leaf. `sub_targets` declare
  in-region sub-targets owned by this control: a sub-target with its own widget
  is a normal focusable member appended to the control's row; a painted
  sub-target (same owner widget, e.g. `name="step-gutter"`) is entered by the
  row walk while Qt focus stays on the owner (`on_enter`/`on_leave` fire,
  Up/Down route to `on_adjust`). `ControlCapability` values: `ACTIVATION`,
  `VALUE_EDIT`, `CARET`, `IDLE_ARROWS` (exact non-Up/Down keys), `PAGE_SCROLL`,
  `NO_ARROW_CAPTURE`.
- `declare_control_capabilities(widget_class, *, capabilities=(), idle_keys=())`
  registers toolkit-owned leaf capabilities per class (merged along MRO).
  Painted sub-target declarations are registered internally by the owning
  widget module (e.g. `StepButtonsMixin`).

### 21.2 Public API (frozen)

Canonical host-facing surface API (data-only declarations; toolkit owns
geometry edges, occlusion/active surface, refresh, opener/focus restore,
claims and scroll containers), exported from
`sli_ui_toolkit.ui.managers.nav_surface` / `sli_ui_toolkit.managers`:

```python
NavSurface(root, regions=(), kind="base", opener=None, on_escape=None,
           scroll_containers=())
NavRegion(id, owner, rows=(), layout="rows", scope="visible", edges={},
          capabilities=(), on_activate=None, on_caret=None, on_escape=None)
NavClaim(widget, node, region, region_id, control, exact)
claim_widget(widget, manager=None) -> NavClaim | None
widget_owner_node(widget, manager=None) -> NavigationNode | None
widget_region_id(widget, manager=None) -> str | None
controls_for_container(container, scroll_containers=()) -> list[NavigationControl]
titlebar_role(widget) -> str | None
focus_first_child(target, manager=None) -> bool
```

`NavRegion.scope` is `visible | overlay | overlay_scoop | modal`; non-visible
scopes suppress the surface's visible regions for arrows and click-origin.
`edges` holds only semantic overrides (`opener`, `yield`, `wrap`, `consume`,
or another region id); geometry supplies the default graph. Scroll containers
are excluded from focus/rows and handled as coordinate scopes.

Exported from `NavigationManager` and `sli_ui_toolkit.managers` +
`sli_ui_toolkit.widgets` (`NavigationNode`, `NavigationRegion`,
`NavigationControl`, `ControlCapability`, `declare_control_capabilities`):

```python
mgr.declare_surface(owner, regions, *, kind="base", opener=None, on_close=None,
                    alive_check=None) -> NavigationNode
mgr.declare_nav_surface(surface: NavSurface) -> NavigationNode
mgr.push_layer(node_or_owner, *, regions=None, kind="popup", opener=None,
               on_close=None, alive_check=None) -> NavigationNode
mgr.push_nav_surface(surface: NavSurface) -> NavigationNode
mgr.claim_widget(widget) -> NavClaim | None
mgr.pop_layer(node_or_owner=None) -> bool
mgr.layers -> tuple[NavigationNode, ...]   # bottom-to-top (base + transient)
mgr.top_layer -> NavigationNode | None
declare_control_capabilities(widget_class, *, capabilities=(), idle_keys=()) -> None
```

`declare_surface` declares/replaces a base surface (or other kind);
`push_layer` is idempotent by owner, saves current usable focus as opener unless
given, and focuses the first control; `pop_layer` pops the top layer (LIFO,
including base when top), runs `on_close` and restores opener or previous
layer's active/first control. Layers prune on hide/destroy and failed
`alive_check`.

Retained host helper bindings exported from `sli_ui_toolkit.managers`;
`bind_flyout`/`bind_group_flyout`/`bind_auto_preview` also re-exported from
`sli_ui_toolkit.widgets`: `bind_flyout`, `bind_group_flyout`,
`bind_auto_preview`, `as_nav_row`, plus `NavigationManager.link`,
`NavigationManager.flyout_side`, `NavigationManager.cancel_click_realign`,
`resolve_keyboard_focus`, `focus_reason`, `accepts_keyboard_focus`,
`group_visual_rows`, `is_scroll_pane`.

### 21.3 Kind policy and focus

| Kind | Arrows / Home / End | Tab / Backtab | Escape | Focus guard |
|---|---|---|---|---|
| `base` | walk regions; edge policy defaults consume (region `edges` can declare yield/wrap/region targets) | Qt focus chain (native); region `tab`/`backtab` can consume/yield | host/native action (`on_escape` hook) | none |
| `popup`, `flyout`, `menu`, `combo` | walk top layer; edges consume, never leak down; region edges may wrap/yield/pop/target region | cycle visible enabled TabFocus controls inside owner, wrap | pops layer, runs `on_close`, restores opener | foreign FocusIn outside top layer in same window reclaimed |
| `modal` | walk top layer; edges consume; lower layers blocked | same owner ring | not auto-popped (owner action) | same guard, blocks lower layers |

### 21.4 Directional band selection, cross-region edges and base Escape

One rule serves arrows and click-origin: `select_target(snapshot, source,
direction, *, exclude=None, band_tolerance=0, region_id=None, scope=None) ->
NavTarget | None` over the single published `NavSnapshot` (window-local
rects; `build_nav_snapshot` is the publisher). The source is the focused
control rect, or a zero-size `NavPoint` for click-origin. Eligibility:

- **strictly ahead** along the axis (rect near edge at/beyond the source edge;
  a click point uses the point coordinate);
- **perpendicular band intersection** — the candidate's perpendicular interval
  intersects the source's (for a point: contains the point coordinate within
  `band_tolerance`);
- ranking is `(directional gap, perpendicular distance, rect, key, order)`,
  deterministic;
- strictly contained children of a control source are considered first
  (pre-pass for nested controls).

There is **no center-strict/Euclidean fallback and no off-axis gap winner**;
an empty eligible set returns `None` and the caller does not move focus
(click-origin consumes the key with no focus change and no stale dispatch).
A region `edges` policy naming another region's `id` filters the same
snapshot to that region and calls `select_target` — it is not a second
scoring algorithm. Scroll scopes: `scope_entry(snapshot, scope, direction)`
returns the declared entering-edge row/column; focusing scrolls it into view
(`ensure_visible_widget`). Capabilities (`CARET`, `VALUE_EDIT`, `IDLE_ARROWS`,
`PAGE_SCROLL`, `ACTIVATION`, painted sub-targets) are **pre-actions**; explicit
edge/scope/wrap/opener/yield/consume policies are **post-actions**; one key
produces at most one transition. A free click inside a declared scroll-scope
viewport resolves the innermost containing scope before `select_target`
(`realign._scope_for_point`). Spatial routing is covered by
`tests/test_spatial_map.py`, `tests/test_nav_spatial_parity.py`,
`tests/test_nav_spatial_walk.py`, `tests/test_nav_spatial_click.py`,
`tests/test_nav_canonical_runtime.py`, `tests/test_nav_surface_api.py` and
`tests/test_navigation_spatial_regions.py`.

`NavigationControl.on_escape: Callable[[], object] | None` is a generic Escape
action for a focused leaf (primarily base layers). Escape precedence:
(1) `VALUE_EDIT` revert while editing, (2) transient-layer pop, (3) focused
control's `on_escape` (truthy consumes, falsy yields), (4) base layer yields.

## 22. L2b2a widget migrations to canonical layers

Popups, flyouts, menus, combo dropdowns, calendars and overlay/dialog Escape
route through the canonical layer/region/control model; their arrow-key
`keyPressEvent` handlers and allowlist entries are gone.

| Surface / widget | Canonical declaration | Behaviour preserved / tests |
|---|---|---|
| `Surface` / `BaseFlyout` family (`BaseFlyout`, `SimpleOptionsFlyout`, `IconActionFlyout`, `IndexedToggleFlyout`) | `SurfaceHost` pushes a canonical layer on show (no focus change) with kind mapped from `SurfacePolicy` (`flyout`/`menu`/`combo`/`popup`/`modal`); visible-focusable children grouped into visual `rows`; bound side maps to an `opener` edge, other edges `wrap`; `on_close` = `handle_escape`; unregister pops silently without stealing focus. `_FlyoutNavigationSection`/`BaseFlyout.keyPressEvent`/2D walk removed; `_AutoPreviewController` owns hover/click/focus only. | Preview (`grab_focus=False`) with content pushes layer without stealing focus and enters on first arrow; content-free previews push none; Escape pops/hides and restores opener. `tests/test_navigation_widgets_canonical.py`, `test_flyout_switch_navigation.py`, `test_flyout_row_order.py`, `test_nav_flyout_sides.py`, `test_slider_edit_mode.py`. |
| `ContextMenu` + submenu chain | `kind="menu"` layer; row region lists visible enabled rows with `ACTIVATION` (`_on_row_clicked`) and `IDLE_ARROWS` PageUp/PageDown; edges wrap when rows exist, yield when none; submenu pushes nested `menu` layer with opener = owner row; Escape pops and restores focus. Type-ahead stays non-arrow text path. | Wrapping, disabled skipping, Home/End, PageUp/Down, Enter activation, type-ahead, empty-menu yield, submenu open/hover/Escape/restore. `test_context_menu_keyboard.py`, `test_context_menu_submenu.py`, canonical test. |
| `MenuStrip` | Declares canonical `base` surface on show with `rows` region over strip; class capabilities `ACTIVATION` + `IDLE_ARROWS` Left/Right + `CARET` Down opens menu layer; `keyPressEvent` arrow map and `navigation_section()` removed. | Left/Right cursor skipping disabled triggers, Down/Return/Space open/toggle, Escape closes menu layer and returns to strip. `test_menustrip.py`, canonical test. |
| `ComboBox` / `_DropdownOverlay` | Class capabilities `ACTIVATION` + `CARET`; closed yields arrows and activation opens. Open dropdown pushes `kind="combo"` layer owned by overlay with field region (`on_activate` commits) and `combo-items` rows region over visible slots; `CARET` Up/Down walks selection while focus stays field; Escape pops, restores the index shown when the dropdown opened and restores opener; Enter/activation commits and pops via `hideDropdown`. `is_editing()` removed. | Type-ahead/Backspace/Return/Space/Escape, focus-across-cycle, wheel policy, scrollbar pass-through, geometry. `test_combo_typing_keys.py`, `test_combo_popup_wheel_policy.py`, `test_combo_standard_selection.py`, canonical test. |
| `CalendarWidget` | Base surface declared on show with `grid` regions (`day` 6×7, `months`/`years` 4×3) and class capabilities `ACTIVATION` + `CARET` + `PAGE_SCROLL`; `keyPressEvent`/day/index handlers removed. | Arrows, week edges, PageUp/PageDown view switch, Enter/Space selection, disabled gate, no child widgets, accessible parity. `test_keyboard_containers.py`, `test_calendar_day_button.py`, `test_calendar_widget.py`, canonical test. |
| `TopLevelInWindowOverlay` / `ChoiceOverlay` / `DragDropOverlay`, `TextInputDialog`, `InspectorController` | Overlay pushes `popup` (Escape close) or `modal` on show; dialog pushes `popup` layer with `on_close=reject`; inspector Escape yields when canonical top layer is non-base. | Escape closes overlay/dialog via layer pop; `close_on_escape=False` stays open; inspector clears selection when no layer owns Escape. `test_in_window_overlay.py`, `test_text_input_dialog.py`, `test_inspector_controller.py`, canonical tests. |

## 23. L2b3 base-layer composites, value controls and text

| Surface / widget | Canonical declaration | Behaviour preserved / tests |
|---|---|---|
| `TextListWidget` | Base `rows` region over one control with `ACTIVATION` + `PAGE_SCROLL` + `CARET`; Up/Down/Shift selection, Home/End, PageUp/Down, Return/Space activate; Up/Down yield at ends; Ctrl+A/Escape stay text paths. | `test_text_list_widget.py`, `test_text_list_widget_selection.py`, canonical test. |
| `ListPanel` | Base surface `panel` + `rows` regions with `ACTIVATION`/`CARET`/`PAGE_SCROLL`; `_handle_row_key`/keyPress walking removed; focus tracking/marquee stay. | `test_keyboard_containers.py`, `test_list_panel*.py`, canonical test. |
| `TopTabBar` | Base surface `tab-bar` + `tabs` regions with `ACTIVATION` + `CARET`; Left/Right/Home/End move cursor, Return/Space activate, Delete/Backspace close stay non-arrow. | `test_keyboard_containers.py`, `test_top_tab*.py`, canonical test. |
| `AdaptiveTabStrip` / `_AdaptiveTabBar` | Strip base surface `tabs` + `add` regions with `ACTIVATION` + `CARET`; tabs wrap, `edges={"left": "add", "right": "add"}`, add-button handoff is explicit region edge. | `test_adaptive_tab*.py`, canonical test. |
| `CustomTitleBar` | Base `rows` region over visible enabled focusable title-bar buttons (`ACTIVATION`); horizontal edges yield; app/window `eventFilter` arrow branch removed while drag/resize/window-state branches stay. | `test_custom_title_bar*.py`, `test_title_bar*.py`, canonical test. |
| `Slider` | `VALUE_EDIT`; base `rows` region with all edges yield; manager-owned Enter/Escape/arrow state calls `beginEdit`/`commitEdit`/`revertEdit`/`adjust(direction)`; `keyPressEvent` keeps non-arrow Enter/Escape/WASD. | Value-edit contract, flyout edit path, render affordance. `test_slider_edit_mode.py`, `test_value_control_edit_contract.py`, canonical test. |
| `SpinBox` / `DoubleSpinBox` / `Stepper` / `TimeLineEdit` | `CARET` from `CustomLineEdit` + `IDLE_ARROWS` PageUp/PageDown; painted `step-gutter` canonical sub-target declared by `StepButtonsMixin`; base surface declared on show. | Caret boundary yield, PageUp/Down, step-gutter enter/step/return, direct keyPress parity. `test_value_control_edit_contract.py`, `test_step_gutter*.py`, `test_stepper.py`, `test_time_line_edit.py`, canonical test. |
| `InstancesCounterButton` | `ACTIVATION` + `CARET`; Space/Return activate, Up adds, Down removes when allowed; Plus/Minus non-arrow. | `test_keyboard.py`, canonical test. |
| `CustomLineEdit` / `Text` / `TextCanvasCore` | `CARET` capability, `navigation_caret_command`; ShortCutOverride claims caret keys via class key set. | `test_custom_line_edit.py`, `test_text*.py`, canonical test. |
| `HelpDocumentBodyCore` | Base `terminal` region + `PAGE_SCROLL` control; Up/Down stay layer walk; Ctrl+A/Copy non-arrow. | `test_help_document_view.py`, `test_text_cursor_policy.py`, canonical test. |
| `TimelineWidget` | `IDLE_ARROWS` exact Left/Right/Home/End (Shift = 10 frames); base `rows` region edges yield; Space/Delete/Backspace/Plus/Minus non-arrow with ShortcutOverride. | `test_keyboard.py`, `test_timeline*.py`, canonical test. |

## 24. L2b4 spatial edge routing and declared Escape actions

`NavigationRegion.edges` target ids land on nearest-by-geometry controls in the
target region; `NavigationControl.on_escape` gives a base-layer leaf a generic
declared Escape action. Covered by `tests/test_navigation_spatial_regions.py`.

## 25. L2c legacy removal (2026-12-30)

Deleted the legacy navigation seam layer:

- `NavigationSection` protocol, section registry `register`/`unregister`/
  `declare_graph`, `extra_keys`, `modal` ceiling, `focus_section_for_owner`,
  `should_intercept`, custom `navigate`, nested sub-sections, section boundary
  handoff; `navigation_sections.py` (`ToolbarRowsSection`,
  `AutoNavigationSection`, `IconListNavSection`, `NavSubTarget`),
  `navigation_descriptor.py`/`register_navigation`, `NavRowBuilder`,
  `nav_graph` snapshot/validator, and `navigation_layers.py` L1 aliases.
- Public exports now canonical only; removed legacy names from
  `sli_ui_toolkit.managers`, `sli_ui_toolkit.widgets`,
  `sli_ui_toolkit.ui.managers` and `WidgetDescriptor.navigation`.
- `StepButtonsMixin` step gutter migrated to a canonical painted sub-target;
  `nav_rows()`/`nav_sub_targets()`/`nav_sub_target_handles_key()` and
  `is_editing`/`accepts_idle_arrows`/`arrow_gate_open` duck gates removed
  (`is_editing()` remains `Slider`'s public state accessor).
- `ARROW_OWNERS_ALLOWLIST` is empty (0); `tests/test_nav_legacy_seams_guard.py`
  rejects reintroduced legacy seams; `value_controls_allowlist.py` entries
  unchanged (they still drive the value-edit contract tests).
- `NavigationManager.link`/`flyout_side` side metadata, `bind_flyout`/
  `bind_group_flyout`/`bind_auto_preview`, and `as_nav_row` remain as retained
  host helper bindings.
- `ClickRealignCoordinator` resolves canonical controls/surfaces; `_ensure_visible`
  moved into `nav_rows`; `focus_reason` stays in `nav_graph`.
