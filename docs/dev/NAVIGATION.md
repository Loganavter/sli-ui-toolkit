# Keyboard navigation

Canonical reference for `NavigationManager` (`ui/managers/navigation_manager.py`)
and the canonical navigation model (`ui/managers/navigation_model.py`). Read
this before adding a widget, page, toolbar, popup or flyout.

## 1. One owner, one declaration surface

`NavigationManager` installs the single app-wide event filter on `QApplication`
and owns all navigation-key and Escape routing plus programmatic focus grants
(`set_navigation_focus`) and pointer focus clearing
(`clear_navigation_focus`). No widget `keyPressEvent`, `eventFilter` or
`shortcutOverride` may consume arrow, Home/End or Escape keys. The AST guard
`tests/test_nav_arrow_owner_guard.py` has an empty allowlist: any accepting
handler fails the scan; `tests/test_nav_key_authority_guard.py` enforces one
key/Escape/focus authority (Escape only in `navigation_model.py`, no app-wide
`KeyPress`/`FocusIn` filter outside `navigation_manager.py`, passive app
filters allowlisted shrink-only), rejects widget self-declared base surfaces
and legacy alias names, and pins explicit Up/Down `DECLARED_KEYS` changes to
the documented allowlist; `tests/test_nav_legacy_seams_guard.py` rejects
reintroduced legacy seams (`NavigationSection`, `extra_keys`, custom
`navigate`, `nav_rows`/`nav_sub_targets`, L1 layer aliases).

Navigation is declared through one model:

- **Layers** (`NavigationNode`, kinds `base`, `popup`, `flyout`, `menu`,
  `combo`, `modal`) own keys for their subtree/geometry. Only the top live
  layer receives navigation keys; transient layers pop on Escape and restore
  their opener. Attached continuations may declare `AttachmentPolicy` to share
  the anchor's band and restore focus without closing on the exit edge. One
  base surface is declared per host window/root; widgets never declare their
  own base surface.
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
| `VALUE_EDIT` | Enter begins/commits edit mode, Escape reverts local mode without popping, arrows adjust only while editing |
| `TEXT_CARET` | Arrow/Home/End delegate to the widget's text caret hook (`navigation_caret_command`); returning False yields to geometry (single-line left/right boundaries yield, multiline editors may move vertically while editing) |
| `SELECTION_CURSOR` | Declared `SelectionPolicy` (`current`/`anchor`/`selected`, `at_edge` yield/consume, `moves_focus=False`) or the selection hook moves a local selection/roving cursor without moving Qt focus; Escape clears an active local selection before any layer pop |
| `DRILL_IN` | Declared directional hook enters an attached/linked target (e.g. menu opening, directional handoff) before spatial walk |
| `DECLARED_KEYS` | Exact explicit key set (`idle_keys`) routed to `handle_idle_key`; Up/Down are allowed only with `allow_up_down=True` and a guard allowlist reason |
| `PAGE_SCROLL` | PageUp/PageDown/Home/End page commands for read-only/terminal surfaces |

Local-mode Escape precedence is: active painted sub-target cancel ->
`VALUE_EDIT` revert -> `SELECTION_CURSOR` selection clear -> widget local
`navigation_escape()` hook -> transient layer pop/`on_close` -> control/region/
surface `on_escape` -> yield. Local modes consume Escape without closing the
enclosing layer. `SelectionPolicy` is used for linear/roving selection
(`navigation_selection_policy()` supplies it for class-only widgets);
grid/disabled-skipping cursors use a `SELECTION_CURSOR` hook.

The legacy overloaded capability aliases and the dead no-capture marker were
deleted in TK2; every widget class declares the split capabilities explicitly.

`tests/_nav_contract.py` provides `assert_yields_arrows_when_idle(make_widget)`
so every widget `keyPressEvent` override that mentions arrows proves it leaves
Up/Down unaccepted while idle. `tests/value_controls_allowlist.py` records the
two value-control shapes (edit mode vs typed field with PageUp/PageDown) and
their behavioural tests in `tests/test_value_control_edit_contract.py`.

## 2. Declaring a page, toolbar or overlay

One window/root declares one base surface. Widget classes declare capabilities
and hooks only and are discovered inside that host base region (auto rows or
explicit `rows`); they never call `declare_surface` from `showEvent`. A
standalone widget in a host page is therefore a normal focusable leaf of the
host's base layer.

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
read by the surface host for initial focus landing. Hover preview is a passive
pointer hint: it shows with `grab_focus=False`, never steals focus and never
installs a key handler; a preview with navigable content may register a
canonical layer (without focus grab) so arrows can enter it, while pointer leave
only schedules auto-hide and no FocusOut handler cancels it.

## 3. Value controls and the step gutter

- `Slider` declares `VALUE_EDIT` and implements `beginEdit`/`commitEdit`/
  `revertEdit`/`adjust(direction)`. Enter enters edit mode, arrows/WASD adjust
  only while editing, Enter commits, Escape reverts; idle arrows move the ring.
- `SpinBox`/`DoubleSpinBox`/`Stepper`/`TimeLineEdit` inherit `TEXT_CARET` and
  `ACTIVATION` from `CustomLineEdit` and declare `DECLARED_KEYS` for exact
  PageUp/PageDown keys. Left/Right stay caret movement and Up/Down navigate
  rows. Focus leaving a value edit routes through
  `NavigationManager.cancel_value_edit` (revert, never an implicit commit).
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

- [ ] Declare one base surface per window/root with `NavigationManager.declare_surface(owner,
      regions, kind="base")`; use `NavigationRegion(layout="rows",
      container=...)` for auto-row containers or explicit `rows` for curated
      order. Never call a removed `register`/`declare_graph` API. Widgets must
      not declare their own base surface.
- [ ] Attach state/action callbacks on `NavigationControl` (`on_activate`,
      `on_adjust`, `on_idle_key`, `on_caret`, `on_page_scroll`, `on_escape`,
      `on_drill_in`, `selection`) or implement the named widget hooks; never add
      a key map to `keyPressEvent`.
- [ ] Use `on_escape` (or a widget local `navigation_escape()` hook for a local
      mode) for a base-layer Escape action; transient layers pop and restore
      their opener. Escape is handled only by the navigation model.

**Adding a widget with key behaviour:**

- [ ] Declare a canonical split `ControlCapability` on the widget class
      (`declare_control_capabilities`) plus region/control data on the hosting
      surface. Do not capture arrow, Home/End, Enter/Space activation or Escape
      keys in `keyPressEvent`/`eventFilter`; keep genuine text/typing/IME/
      selection paths only.
- [ ] Value-edit controls implement `beginEdit`/`commitEdit`/`revertEdit`/
      `adjust(direction)` and declare `VALUE_EDIT`; typed fields keep Left/Right
      caret (`TEXT_CARET`) and declare exact `DECLARED_KEYS` PageUp/PageDown
      (never Up/Down without `allow_up_down=True` and the guard allowlist).
- [ ] Roving/selection cursors use `SELECTION_CURSOR` with `SelectionPolicy`
      (linear) or a selection hook (grid/disabled-skipping); explicit Up/Down
      widget commands use `DECLARED_KEYS` + `allow_up_down=True` with a reason
      in `tests/test_nav_key_authority_guard.py`'s allowlist.
- [ ] Add a case to `tests/test_nav_arrow_key_contract.py` using
      `assert_yields_arrows_when_idle`; register value controls in
      `tests/value_controls_allowlist.py` (drives the AST/value-contract gate).
- [ ] Keep `ARROW_OWNERS_ALLOWLIST` in `tests/test_nav_arrow_owner_guard.py`
      empty (0 entries): the guard fails any accepting handler.
- [ ] Painted in-control regions (like the step gutter) are declared as
      painted sub-targets on `NavigationControl`, not focusable child widgets
      and not duck-typed `nav_sub_targets()` hooks.
- [ ] No legacy capability alias names or widget-declared base surfaces may
      reappear; `tests/test_nav_key_authority_guard.py` and the docs gates pin
      the split capability set.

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
| `Button` + subclasses | `ACTIVATION`; native keyPressEvent remains for standalone widgets, canonical activation owns hosted buttons |
| `InstancesCounterButton` | `ACTIVATION` + `DECLARED_KEYS` (explicit Up adds / Down removes, `allow_up_down=True`); Plus/Minus stay non-arrow keys |
| `TextListWidget` | `ACTIVATION` + `PAGE_SCROLL` + `SELECTION_CURSOR` (`SelectionPolicy` rows); Up/Down/Shift selection, Home/End, PageUp/PageDown; Ctrl+A text path; local selection Escape clears without popping |
| `ContextMenu` | `kind="menu"` layer rows; Up/Down wrap, Home/End, PageUp/PageDown `DECLARED_KEYS`, `ACTIVATION` Enter, Escape pops; type-ahead text path stays |
| `MenuStrip` | host base rows region; `ACTIVATION` + `SELECTION_CURSOR` Left/Right cursor + `DRILL_IN` Down opens menu layer |
| `ComboBox` | `ACTIVATION` + `SELECTION_CURSOR`; closed yields arrows, open pushes `kind="combo"` layer over field/items regions |
| `CalendarWidget` | host base `grid` region; `ACTIVATION` + `SELECTION_CURSOR` arrows/Home/End + `PAGE_SCROLL` PageUp/PageDown month step |
| `ListPanel` | host base panel + rows regions; `ACTIVATION` / `SELECTION_CURSOR` / `PAGE_SCROLL` |
| `TimelineWidget` | `DECLARED_KEYS` exact Left/Right/Home/End; Shift = 10 frames; Space/Delete/Backspace/Plus/Minus non-arrow keys with `ShortcutOverride` claim |
| `Slider` | `VALUE_EDIT` (local Escape/Enter only via canonical mode; focus-out cancels through `cancel_value_edit`) |
| `SpinBox` / `Stepper` / `TimeLineEdit` | `TEXT_CARET` + `ACTIVATION` from `CustomLineEdit` + `DECLARED_KEYS` PageUp/PageDown; painted `step-gutter` sub-target |
| `Text` / `CustomLineEdit` / `TextCanvasCore` | `TEXT_CARET`; `CustomLineEdit` also `ACTIVATION`; read-only `HelpDocumentBodyCore` = `terminal` + `PAGE_SCROLL` |
| `DropZoneLabel` | `ACTIVATION` Enter/Space emits `activated` |
| `TopTabBar` / `_AdaptiveTabBar` / `TopTabButton` / `_AddTabButton` | `ACTIVATION` + `SELECTION_CURSOR` (roving tab cursor; hook for wrap/Home/End); adaptive add button `DRILL_IN` for directional handoff |
| `MessageDialog` / `TextInputDialog` | canonical popup layer: Escape pops (`on_close=reject`), Enter activation on default button/field; no widget keyPressEvent/eventFilter key map |

**AST arrow-owner guard.** `tests/test_nav_arrow_owner_guard.py` scans
`src/sli_ui_toolkit/**/*.py` with `ast` for key-event handlers and helpers that
accept `Key_Left`/`Key_Right`/`Key_Up`/`Key_Down`/`Key_Home`/`Key_End`.
`ARROW_OWNERS_ALLOWLIST` is empty since L2c; `event.ignore()`-only and non-arrow
handlers are not flagged, dead entries fail. `tests/test_nav_key_authority_guard.py`
guards Escape/app-filter/base-surface/capability-alias invariants. See
`docs/dev/AST_GUARDS.md`.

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
the click before dispatching the next arrow; controls declaring
`DECLARED_KEYS` are left to consume the key without forcing the keyboard ring.

## 19. Navigation probe, scenarios and monkey

`sli_ui_toolkit.devtools.nav_probe` supplies `NavProbe(app, window, Qt, QTest)`:
pressing real keys through the manager's real canonical wiring, measuring
reachability, traps, focus-fight/lost/disabled/hidden/occluded outcomes and
recording the edge path after quiescence. It proves arrival and placement, not
host intent or painting. Probe outcomes/violations include `unowned-focus`
(focus inside a live canonical layer without an owned control claim; standalone
windows with no live layers are skipped), strict `wrong-neighbor` (an arrow
landing off-map, or a no-move while `expected_neighbor` returned a declared
directional neighbor and no local capability/explicit consume/layer transition
explained it), synchronous `focus-fight` (a single action that visits an
intermediate focus widget, recorded as `{from, path, settled}`), and
`escape-unhandled` (Escape left a transient flyout/popup/menu/combo/modal layer
on top without a canonical local/capability consumer). Valid layer pop/close and
local-mode first Escape (`VALUE_EDIT` revert, `navigation_escape`, explicit
`on_escape`) remain clean.

`devtools.nav_monkey` adds sequential `NavScenario` actions (`key`, `click`,
`move`, `wheel`, `quiesce`, `wait`), host checks (`check`, `expect_focus`,
`expect_state`), violations (`focus-lost`, `focus-fight`, `click-missing`,
`click-disabled`, `click-occluded`, `dead`, `off-window`, `clipped`,
`not-scrolled`, `occluded`, `disabled`, `hidden`, `pane-focus`,
`ring-missing`, `wrong-neighbor`, `unowned-focus`, `escape-unhandled`, `trap`,
`check-failed`, `spatial-jump`) and the seeded `NavMonkey`/`run_monkey` driver.
Focus-fight compares both the post-quiesce settle and the ordered focus path
observed during the action (`QApplication.focusChanged`); a synchronous
`A -> B -> C` bounce inside one click/key is reported with
`detail = {"from", "path", "settled"}`, while a single stable change is clean.
`unowned-focus` is checked on key and click landings via the canonical
`NavigationManager` claim (`owned=False` or an undeclared widget inside a live
layer but resolving to no claim); `wrong-neighbor` detail carries `expected`,
`expected_rect`, `actual`, `reason` (`undeclared landing`, `no-move despite
expected neighbor`), and `declared`; `escape-unhandled` detail carries the
layer `layer_id`, `kind`, `focus`, and trace outcome. Host checks consume these
through `ScenarioReport.findings` / `trace[i].violations` kinds (and
`WalkReport.invariants` for probe walks).
`devtools.nav_layout.LayoutMap` snapshots window geometry (`ControlBox`,
`rows`/`columns`/`nearest`/`neighbors`/`hit_test`/`sample_point`), with lazy
occlusion/sample geometry and geometry-aware arrow consistency checks. The
synthetic selftests live in `tests/devtools/test_nav_monkey.py` (probe/monkey),
`tests/test_nav_monkey_canonical.py` (canonical catches) and
`tests/devtools/test_nav_layout.py` (geometry map).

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
  selection=None, on_drill_in=None, sub_targets=(), name=None,
  allow_up_down=False)` — one focusable leaf. `sub_targets` declare
  in-region sub-targets owned by this control: a sub-target with its own widget
  is a normal focusable member appended to the control's row; a painted
  sub-target (same owner widget, e.g. `name="step-gutter"`) is entered by the
  row walk while Qt focus stays on the owner (`on_enter`/`on_leave` fire,
  Up/Down route to `on_adjust`). `ControlCapability` values: `ACTIVATION`,
  `VALUE_EDIT`, `TEXT_CARET`, `SELECTION_CURSOR`, `DRILL_IN`, `DECLARED_KEYS`,
  `PAGE_SCROLL`. `selection` accepts a `SelectionPolicy`; a widget class may
  also expose `navigation_selection_policy()` and `navigation_escape()` hooks
  for auto-discovered controls. `DECLARED_KEYS` Up/Down requires
  `allow_up_down=True` at declaration time.
- `declare_control_capabilities(widget_class, *, capabilities=(), idle_keys=(),
  allow_up_down=False)` registers toolkit-owned leaf capabilities per class
  (merged along MRO). Painted sub-target declarations are registered internally
  by the owning widget module (e.g. `StepButtonsMixin`).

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
(`ensure_visible_widget`). Capabilities (`TEXT_CARET`, `SELECTION_CURSOR`,
`DRILL_IN`, `DECLARED_KEYS`, `VALUE_EDIT`, `PAGE_SCROLL`, `ACTIVATION`,
`SelectionPolicy`, painted sub-targets) are **pre-actions**; explicit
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
(1) active painted sub-target cancel, (2) `VALUE_EDIT` revert while editing,
(3) `SELECTION_CURSOR` local selection clear, (4) widget local
`navigation_escape()` hook, (5) transient-layer pop, (6) focused control's
`on_escape` (truthy consumes, falsy yields), (7) region/surface `on_escape`,
(8) base layer yields. Local modes (1–4) consume Escape without popping the
enclosing layer.

## 22. L2b2a widget migrations to canonical layers

Popups, flyouts, menus, combo dropdowns, calendars and overlay/dialog Escape
route through the canonical layer/region/control model; their arrow-key
`keyPressEvent` handlers and allowlist entries are gone.

| Surface / widget | Canonical declaration | Behaviour preserved / tests |
|---|---|---|
| `Surface` / `BaseFlyout` family (`BaseFlyout`, `SimpleOptionsFlyout`, `IconActionFlyout`, `IndexedToggleFlyout`) | `SurfaceHost` pushes a canonical layer on show (no focus change) with kind mapped from `SurfacePolicy` (`flyout`/`menu`/`combo`/`popup`/`modal`); visible-focusable children grouped into visual `rows`; bound side maps to an `opener` edge, other edges `wrap`; `on_close` = `handle_escape`; unregister pops silently without stealing focus. `_FlyoutNavigationSection`/`BaseFlyout.keyPressEvent`/2D walk removed; `_AutoPreviewController` is a passive pointer hover hint only (no key/focus authority). | Preview (`grab_focus=False`) with content pushes layer without stealing focus and enters on first arrow; content-free previews push none; Escape pops/hides and restores opener. `tests/test_navigation_widgets_canonical.py`, `test_flyout_switch_navigation.py`, `test_flyout_row_order.py`, `test_nav_flyout_sides.py`, `test_slider_edit_mode.py`. |
| `ContextMenu` + submenu chain | `kind="menu"` layer; row region lists visible enabled rows with `ACTIVATION` (`_on_row_clicked`) and `DECLARED_KEYS` PageUp/PageDown; edges wrap when rows exist, yield when none; submenu pushes nested `menu` layer with opener = owner row; Escape pops and restores focus. Type-ahead stays non-arrow text path. | Wrapping, disabled skipping, Home/End, PageUp/Down, Enter activation, type-ahead, empty-menu yield, submenu open/hover/Escape/restore. `test_context_menu_keyboard.py`, `test_context_menu_submenu.py`, canonical test. |
| `MenuStrip` | Host base rows region over the strip; class capabilities `ACTIVATION` + `SELECTION_CURSOR` Left/Right + `DRILL_IN` Down opens menu layer; no self-declared base surface, no widget keyPressEvent map. | Left/Right cursor skipping disabled triggers, Down/Return/Space open/toggle, Escape closes menu layer and returns to strip. `test_menustrip.py`, canonical test. |
| `ComboBox` / `_DropdownOverlay` | Class capabilities `ACTIVATION` + `SELECTION_CURSOR`; closed yields arrows and activation opens. Open dropdown pushes `kind="combo"` layer owned by overlay with field region (`on_activate` commits) and `combo-items` rows region over visible slots; `SELECTION_CURSOR` hook Up/Down walks selection while focus stays field; Escape pops, restores the index shown when the dropdown opened and restores opener; Enter/activation commits and pops via `hideDropdown`. `is_editing()` removed. | Type-ahead/Backspace/Return/Space/Escape, focus-across-cycle, wheel policy, scrollbar pass-through, geometry. `test_combo_typing_keys.py`, `test_combo_popup_wheel_policy.py`, `test_combo_standard_selection.py`, canonical test. |
| `CalendarWidget` | Host base `grid` region (`day` 6×7, `months`/`years` 4×3) with class capabilities `ACTIVATION` + `SELECTION_CURSOR` + `PAGE_SCROLL`; no self-declared base surface, no widget arrow handlers. | Arrows, week edges, PageUp/PageDown view switch, Enter/Space selection, disabled gate, no child widgets, accessible parity. `test_keyboard_containers.py`, `test_calendar_day_button.py`, `test_calendar_widget.py`, canonical test. |
| `TopLevelInWindowOverlay` / `ChoiceOverlay` / `DragDropOverlay`, `TextInputDialog`, `InspectorController` | Overlay pushes `popup` (Escape close) or `modal` on show; dialog pushes `popup` layer with `on_close=reject`; inspector Escape yields when canonical top layer is non-base. | Escape closes overlay/dialog via layer pop; `close_on_escape=False` stays open; inspector clears selection when no layer owns Escape. `test_in_window_overlay.py`, `test_text_input_dialog.py`, `test_inspector_controller.py`, canonical tests. |

## 23. L2b3 base-layer composites, value controls and text

| Surface / widget | Canonical declaration | Behaviour preserved / tests |
|---|---|---|
| `TextListWidget` | Host base rows region over one control with `ACTIVATION` + `PAGE_SCROLL` + `SELECTION_CURSOR` (`SelectionPolicy` rows); Up/Down/Shift selection, Home/End, PageUp/Down, Return/Space activate; Up/Down yield at ends; local Escape clears selection; Ctrl+A stays text path. | `test_text_list_widget.py`, `test_text_list_widget_selection.py`, canonical test. |
| `ListPanel` | Host base surface `panel` + `rows` regions with `ACTIVATION`/`SELECTION_CURSOR`/`PAGE_SCROLL`; `_handle_row_key`/keyPress walking removed; focus tracking/marquee stay. | `test_keyboard_containers.py`, `test_list_panel*.py`, canonical test. |
| `TopTabBar` | Host base `tab-bar` + `tabs` regions with `ACTIVATION` + `SELECTION_CURSOR`; Left/Right/Home/End move cursor, Return/Space activate, Delete/Backspace close stay non-arrow. | `test_keyboard_containers.py`, `test_top_tab*.py`, canonical test. |
| `AdaptiveTabStrip` / `_AdaptiveTabBar` | Host base `tabs` + `add` regions with `ACTIVATION` + `SELECTION_CURSOR`; tabs wrap, `edges={"left": "add", "right": "add"}`, add-button directional handoff explicit `DRILL_IN`; local drag-cancel Escape via `navigation_escape()`. | `test_adaptive_tab*.py`, canonical test. |
| `CustomTitleBar` | Host base `rows` region over visible enabled focusable title-bar buttons (`ACTIVATION`); horizontal edges yield; app/window `eventFilter` arrow branch removed while drag/resize/window-state branches stay; programmatic child focus uses `set_navigation_focus`. | `test_custom_title_bar*.py`, `test_title_bar*.py`, canonical test. |
| `Slider` | `VALUE_EDIT`; host base region edges yield; manager-owned Enter/Escape/arrow state calls `beginEdit`/`commitEdit`/`revertEdit`/`adjust(direction)`; widget `keyPressEvent` keeps only WASD while editing; focus-out cancels through `NavigationManager.cancel_value_edit`. | Value-edit contract, flyout edit path, render affordance. `test_slider_edit_mode.py`, `test_value_control_edit_contract.py`, canonical test. |
| `SpinBox` / `DoubleSpinBox` / `Stepper` / `TimeLineEdit` | `TEXT_CARET` + `ACTIVATION` from `CustomLineEdit` + `DECLARED_KEYS` PageUp/PageDown; painted `step-gutter` canonical sub-target declared by `StepButtonsMixin`; no self-declared base surface. | Caret boundary yield, PageUp/Down, step-gutter enter/step/return, direct keyPress parity. `test_value_control_edit_contract.py`, `test_step_gutter*.py`, `test_stepper.py`, `test_time_line_edit.py`, canonical test. |
| `InstancesCounterButton` | `ACTIVATION` + `DECLARED_KEYS` (Up adds, Down removes when allowed, `allow_up_down=True`); Plus/Minus non-arrow. | `test_keyboard.py`, canonical test. |
| `CustomLineEdit` / `Text` / `TextCanvasCore` | `TEXT_CARET` (plus `ACTIVATION` on `CustomLineEdit`), `navigation_caret_command`; ShortCutOverride claims caret/typing keys via class key set. | `test_custom_line_edit.py`, `test_text*.py`, canonical test. |
| `HelpDocumentBodyCore` | Host base `terminal` region + `PAGE_SCROLL` control; Up/Down stay layer walk; Ctrl+A/Copy non-arrow. | `test_help_document_view.py`, `test_text_cursor_policy.py`, canonical test. |
| `TimelineWidget` | `DECLARED_KEYS` exact Left/Right/Home/End (Shift = 10 frames); host base region edges yield; Space/Delete/Backspace/Plus/Minus non-arrow with ShortcutOverride. | `test_keyboard.py`, `test_timeline*.py`, canonical test. |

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

## 26. TK2 widget authority cleanup (2027-01-01)

Every widget class now declares explicit split capabilities (`TEXT_CARET`,
`SELECTION_CURSOR`, `DRILL_IN`, `DECLARED_KEYS`, `VALUE_EDIT`, `ACTIVATION`,
`PAGE_SCROLL`); the legacy overloaded aliases are deleted from the enum,
dispatch, devtools and tests.

- **No widget-owned base surfaces.** Widget `showEvent` base-surface
  declarations and `_declare_navigation_surface` helpers are removed. A host
  declares one base surface per window/root; widget classes are discovered as
  normal controls in its regions. Composite widgets whose rows/regions need
  explicit structure keep host-facing row/control builders, never a surface
  declaration. Inspector base surface stays a host-root declaration.
- **No widget key/focus duplicates.** `Slider` keeps local `VALUE_EDIT` hooks
  only (Enter/Escape/arrows are canonical; focus-out cancels the edit through
  `NavigationManager.cancel_value_edit`); `CustomLineEdit` moves Return through
  the canonical `ACTIVATION` hook (`activate()` emits `returnPressed` etc.) and
  drops deferred focus-clearing; `ComboBox` activation/cancel route through its
  combo layer; `TextListWidget` uses `SelectionPolicy`; `SpinBox`/`Stepper`/
  `TimeLineEdit` declare exact PageUp/PageDown keys and drop widget key press
  maps; tab bars activate through canonical controls and route local drag cancel
  through `navigation_escape()`; context menu type-ahead stays text-only while
  row page commands use canonical declared keys; `MessageDialog`/
  `TextInputDialog` use canonical popup layers with `on_close=reject`.
- **Pointer-driven focus and dismissal.** Outside-click editable dismissal uses
  `NavigationManager.clear_navigation_focus`; the inspector's non-navigation
  tooling keys are delivered by the single app-wide filter through
  `NavigationManager.add_key_observer` (no second app-wide `KeyPress` filter).
- **Guards.** `tests/test_nav_key_authority_guard.py` rejects Escape outside
  `navigation_model.py`, app-wide `KeyPress`/`FocusIn` filter branches outside
  `navigation_manager.py`, widget base-surface declarations, legacy capability
  names and unallowlisted Up/Down `DECLARED_KEYS`; the new
  `nav-key-authority` gate rule enforces the same in host trees; passive app
  filter allowlists are shrink-only. Devtools classification reads
  `DECLARED_KEYS` (no legacy alias branches). Docs and AST_GUARDS.md are
  regenerated with the change.

## 27. Navigation diagnostics (2027-01-01)

The canonical model records structured, JSON-serializable decision traces for
keys, clicks and focus changes. Traces observe the executed decision (geometry
explanations come from the same `select_target` / `scope_entry` call), never a
second scorer.

### 27.1 Env flags and log stream

- `SLI_NAV_DEBUG=1` (legacy alias `UI_NAV_DEBUG=1`) enables the structured
  `[nav-trace]` stream, checked at call time through `nav_debug_enabled()`.
  Permissive truthy values apply (`1`, `yes`, …; `0`/`false`/`no`/`off` are
  off). It is off by default even under host `--debug`; no module mutates
  logger levels at import time.
- Each completed trace emits exactly one compact single-line
  `[nav-trace] key|click|focus ...` record via `navigation_debug.nav_trace`
  (`navigation_debug.py`), formatted by `navigation_trace.format_trace`.
- Toolkit standalone needs both gates: `SLI_NAV_DEBUG=1` for the call-site
  check and `SLI_TOOLKIT_DEBUG=1` for the toolkit logger level. A host logger
  sink can register `add_navigation_trace_listener` and emit the same
  formatted line at its own level, bypassing the toolkit logger level.
- The legacy per-event `[nav] FocusIn ...` and per-press
  `[nav] MouseButtonPress ...` lines are gone; `[nav-trace]` is the replacement.
  Low-volume `[nav] declare_surface` / `push` / `pop` / `realign` lines remain
  unchanged.

### 27.2 Trace helpers (`ui/managers/navigation_trace.py`)

```python
TRACE_PREFIX = "[nav-trace]"
MAX_CANDIDATES = 12
widget_ref(widget) -> dict | None
claim_snapshot(widget, manager=None) -> dict | None
focus_snapshot(widget, manager=None) -> dict | None
new_trace(kind, seq, **fields) -> dict
add_step(trace, stage, outcome, **detail) -> None
format_trace(trace) -> str
```

- `widget_ref` yields `{"type", "object_name", "label", "window_rect":
  [x, y, w, h] | None}`; `window_rect` is the widget rectangle in its window's
  local coordinates. Plain JSON values only (no Qt objects).
- `claim_snapshot` yields `{"layer_id", "layer_kind", "region_id",
  "control_name", "owned"}` using `nav_surface.claim_widget`. `None` means no
  canonical layer claims the widget at all; a layer that only contains the
  widget by ancestor/region returns `owned=False` with `control_name=None`.
- `focus_snapshot` yields `{"widget", "claim", "keyboard_ring",
  "focus_policy"}` (`None` when there is no live widget).

### 27.3 `NavigationManager` trace API

```python
mgr.last_navigation_trace() -> dict | None          # copy of newest
mgr.navigation_traces(limit=20, *, since_seq=None) -> list[dict]
mgr.last_trace_seq() -> int
mgr.clear_navigation_traces() -> None               # seq keeps counting
mgr.add_navigation_trace_listener(callback) -> None
mgr.remove_navigation_trace_listener(callback) -> None
```

- Traces live in a bounded 100-entry ring, ordered oldest→newest by `seq`
  (assigned monotonically across key/click/focus traces). Returned dicts and
  listener arguments are deep copies. `since_seq` keeps only `seq > since_seq`;
  `limit` keeps the newest entries.
- Listener exceptions are logged (`logger.exception`) and never break
  dispatch. `clear_navigation_traces` empties the ring but does not reset the
  sequence counter.
- All trace dicts survive `json.dumps`.

Trace shapes (top-level keys are frozen):

- **Key** (`kind="key"`): `v`, `seq`, `kind`, `timestamp`, `key={"name",
  "code", "modifiers", "auto_repeat"}`, `focus_before`, `focus_after`, `layer`
  (`{"layer_id", "kind", "index", "owner"}` or `None`), `steps`, `result`
  (`consumed` | `yielded` | `unhandled`), `miss_reason`, `selection`.
  Steps record `layer_select` (`top` / `base` / `none`), `locate` (`control` /
  `painted_sub` / `not_owned` / `none` with `region_id` + `control_name`),
  `capability` (capability/hook and `consumed`/`ignored`/`yield`), `policy`
  when an edge policy resolved, `route` (e.g. `explicit-edge`, `region-spatial`,
  `layer-spatial`, `scope`, `containment`, `wrap`, `opener`, `attached`,
  `policy`, `focus-node`, with direction, explicit edge, target widget_ref and
  the `selection` explain when geometry ran), and `focus` (outcome `moved` /
  `redirected` / `rejected` / `unchanged` plus expected/actual widget_ref).
  `miss_reason` explains consumed/yielded keys that moved nothing (for example
  `capability consumed`, `edge=consume`, `yield`, `no target: 3 off_band ...`,
  or `focused widget is not declared in the owning layer`).
- **Click** (`kind="click"`): `v`, `seq`, `kind`, `timestamp`, `position=
  {"global": [x, y], "window": [x, y] | None}`, `hit` (widget_ref or `None`),
  `hit_claim` (claim_snapshot or `None`), `focus_before`, `focus_after`,
  `focus_policy`, `focusable` (visible + enabled + click-focusable policy),
  `why` (e.g. `unowned widget`, `hidden`, `disabled`, `NoFocus
  (not click-focusable)`, `would focus via claim <region>/<control>`), and
  `miss_reason`. A physical press produces one trace (propagated copies are
  ignored); position is recorded even without any navigation layer. When the
  click focus event precedes the press, the click trace carries the old
  `focus_before` and the focus trace carries `click:<click seq>`.
- **Focus** (`kind="focus"`): `v`, `seq`, `kind`, `timestamp`, `from`
  (widget_ref | None), `to` (widget_ref | None), `reason` (Qt FocusReason
  name), `cause`, `claim_from`, `claim_to`. One trace per real widget change:
  style/non-widget FocusIn objects and duplicate FocusIn for the same widget
  are ignored. `cause` is `navigation:<key seq>`, `click:<click seq>`,
  `window-activation` (mouse/menu/window activation reasons),
  `guard-redirect` (canonical layer focus reclaim), `scroll-pane-redirect`, or
  `programmatic` (host `setFocus` and other direct grants).

### 27.4 Reading a trace

`format_trace` renders one compact single line (capped at 1000 characters), for
example:

```text
[nav-trace] key seq=4 Key_Down consumed focus=Cell(top)[10,10,80,28]->Cell(mid)[10,100,80,28] layer=base:QWidget:... (base) locate=upper/top route=explicit-edge:down edge=lower target=Cell(mid)[10,100,80,28] policy=lower src=[10,10,80,28] cands=winner:1,off_band:1,out_of_scope:1 cand=mid@[10,100,80,28]=winner gap=10.00 perp=0.00 cand=far@[300,160,80,28]=off_band perp=60.00
[nav-trace] click seq=1 g=(51,75) win=(49,73) hit=Cell(b)[10,60,80,28] claim=base:.../rows/b focus=Cell(a)[10,10,80,28]->Cell(b)[10,60,80,28] focusable=True policy=StrongFocus why=would focus via claim rows/b
[nav-trace] focus seq=2 Cell(a)[10,10,80,28]->Cell(b)[10,60,80,28] reason=MouseFocusReason cause=click:1 claim_from=.../rows/a claim_to=.../rows/b
```

- Key lines show the key, result, focus before→after, selected layer, located
  region/control, route (+ explicit edge/target/policy), `miss=` reason, `src=`
  selection source rect, `cands=` verdict summary (`winner`, `behind`,
  `off_band`, `excluded`, `out_of_scope`), `sel=` reason when geometry rejected
  everything, and up to six `cand=<label>@[x,y,w,h]=<verdict>` details with
  `gap=`/`perp=` where present for `winner`/`off_band`/`behind` entries.
  `excluded` and `out_of_scope` appear in `cands=` counts only. Widget refs
  (`focus`, `target`, `hit`, `from`, `to`) append `[x,y,w,h]` when their
  `window_rect` is available; integral floats render as integers and other
  values are trimmed, while missing/invalid rects are omitted. Candidate details
  are appended after `cands=` and `sel=` and the line is truncated at 1000
  characters if necessary.
- Click lines show global/window position, hit widget, claim (or unowned),
  focus before→after, focusability and the human `why`.
- Focus lines show from→to, Qt reason and cause; use the cause seq to join a
  focus movement to its key or click trace.

Coordinates are formatting only: the structured trace (§27.5) and selection
behaviour are unchanged.

### 27.5 Spatial explain (`spatial_map.py`)

`select_target(..., explain: dict | None = None)` and
`scope_entry(..., explain: dict | None = None)` fill the passed dict in place
from the same executed selection. With `explain=None` selection behavior and
signature results are identical. Keys: `direction`, `source_rect`,
`point_source`, `region_filter`, `scope`, `tolerance`, `total_candidates`,
`eligible_count`, `reason` (None or why nothing was selected), `candidates`
(list capped at `MAX_CANDIDATES` of `{"widget", "region_id", "key", "rect",
"verdict", "gap", "perp", "why"}`; `total_candidates` counts all).

Verdicts are limited to `winner`, `behind`, `off_band`, `excluded`,
`out_of_scope`. Filtered candidates report `excluded` (source/self or explicit
exclude) or `out_of_scope` (scope/region filter); ahead-axis negative beyond
tolerance is `behind`; perpendicular band failure is `off_band`; eligible
candidates that ran the same ranking and lost are `behind` with
`why="lost rank: gap=..., perp=..."`; the chosen target is `winner`.
`reason` is `no eligible targets (region_filter=..., scope=...)` when none
passed the filters, or the counted rejection summary (e.g. `2 off_band, 1
behind (tolerance=0)`) when every eligible candidate was rejected.
