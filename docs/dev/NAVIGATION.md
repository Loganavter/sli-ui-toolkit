# Keyboard navigation

Canonical reference for `NavigationManager` (`ui/managers/navigation_manager.py`)
and its consumers. Read this before adding a widget with its own arrow-key
handling, or a new navigable page/toolbar.

## 1. The trial-dispatch contract

`NavigationManager` installs an event filter on `QApplication` and owns
arrow-key consumption on it **exclusively** — no other event filter or
`keyPressEvent` override may consume arrow keys; they must let events
propagate to the manager (`ui/managers/navigation_manager.py:145`, contract at
`:152`).

Concretely, for any widget with its own `keyPressEvent` override:

- **Up/Down are never yours to keep**, even if your widget could plausibly
  do something with them. `NavigationManager` always consumes Up/Down for
  a widget owned by a registered `NavigationSection` (to avoid infinite
  re-delivery), so your widget's `keyPressEvent` never even sees them in
  that case — but a `ToolbarRowsSection` row still gives the focused widget
  *first refusal* via a synthetic trial-dispatch (see
  `ToolbarRowsSection._widget_handles`) before treating Up/Down as
  row-to-row movement. If your widget wants to intercept Up/Down for its
  own purposes in some *transient* state (e.g. a combo box's open
  dropdown), accept the event only in that state; otherwise call
  `event.ignore()` (do **not** call `super().keyPressEvent(event)` if the
  base class would accept it) so the key stays available for routing.
- **Left/Right are left alone by default** — native widget handling
  (`QTabBar`, text-cursor movement in an edit field, ...) gets them unless
  a `NavigationSection` opts in via `extra_keys` (e.g.
  `ToolbarRowsSection` uses Left/Right to move between buttons in a row).
  A widget with its own Left/Right behavior (value-stepping, cursor
  movement) may accept them — but a *value control* must gate that on the
  value-edit contract below instead of eating navigation keys.
- **Synthetic trial-dispatch preserves modifiers.** `ToolbarRowsSection._widget_handles`
  builds a `QKeyEvent` from the active KeyPress and takes its modifiers from
  `NavigationManager.current_key_modifiers()` (the manager records the modifiers of
  the KeyPress currently in `eventFilter`), so a widget whose keymap depends on
  modifiers behaves the same as under native delivery — e.g. timeline
  `Shift+Left`/`Shift+Right` steps 10 frames instead of 1. Trial dispatch also logs
  canonical key names and modifiers under `SLI_NAV_DEBUG`.

### 1.1 The value-edit contract (a value changes only after an explicit Enter)

Owner request 2026-10-19: navigating must never change a value. A control
that steps a value with the arrow keys owns an explicit **edit mode**; until
the user enters it, arrows navigate the ring.

| State | Up / Down | Left / Right | Enter | Esc |
| --- | --- | --- | --- | --- |
| **Navigating** (idle, ring on the control) | move the ring (rows) | move the ring (inside the row) | **enter edit mode**, capture the entry value | — |
| **Editing** | adjust the value | adjust the value | **commit** and leave edit mode | **revert** to the captured value and leave |

- The control reports the state through a duck-typed `is_editing() -> bool`
  (implemented by `Slider`; WASD — `W/A/S/D` mapped to Up/Left/Down/Right —
  also adjusts while editing, for 2-D surfaces).
- A visible **editing affordance** is mandatory: the user must be able to
  tell "the focus ring is on this control" from "this control is being
  edited". Reuse the toolkit's focus-ring/state colours (`Slider` switches
  its groove border + thumb ring to the accent while editing; it does not
  invent a new look).
- The gate lives in the navigation layer, not the control. Migrated popup/
  calendar controls declare `ControlCapability` (`CARET`/`ACTIVATION`/
  `PAGE_SCROLL`); unmigrated value controls still use the legacy
  `navigation_sections.arrow_gate_open(widget)` gate until L2b3, and the
  canonical dispatch trial-dispatches only those legacy-gated controls. A
  control **without** `is_editing()`/`accepts_idle_arrows()` declarations never
  enters that legacy path.
- **Idle-arrow opt-in.** A widget may implement
  `accepts_idle_arrows() -> True` to open `arrow_gate_open()` while idle.
  The hook is consulted before the `is_editing()` gate and keeps that gate
  unchanged for widgets that do not implement it. A focused timeline uses it
  so Left/Right seek the playhead instead of being treated as ring navigation
  while idle; its `keyPressEvent` still ignores Up/Down, so row navigation keeps
  working. `ClickRealignCoordinator.owns_idle_arrows(widget)` answers whether a
  widget opted in, and click realign skips forcing `_keyboard_focus` on that
  widget after a click: the first arrow press is the widget's own command, not a
  keyboard-navigation reveal, so it does not light the keyboard focus ring
  (`tests/test_nav_click_realign_single_press.py`).
- `Enter`/`Esc` are non-arrow keys: legacy sections reach them natively;
  migrated transient layers handle activation/Escape through declared
  capabilities and layer pop/close callbacks. A legacy-gated value control
  inside a flyout still receives Enter/Escape natively when no capability
  claims them.

**Correct examples:**

- `Slider` (`ui/widgets/atomic/slider.py`): the value-edit contract above.
  While navigating it `event.ignore()`s **all four** arrows (Up/Down and
  Left/Right) so they stay available for routing; only inside edit mode does
  it step the value. `Enter`/`Esc` toggle/revert edit mode.
- `ComboBox` (`ui/widgets/comboboxes/combo_box.py`): closed, declares
  `ACTIVATION` (Enter/Space opens the list) and yields arrow navigation; open,
  pushes a canonical `kind="combo"` layer whose `CARET` handler walks the
  visible selection while focus stays on the field.
- `SpinBox` / `DoubleSpinBox` (`ui/widgets/atomic/spinbox.py`): Up/Down
  always `event.ignore()`. Unlike `Slider`, SpinBox is a text field where
  Left/Right must stay cursor movement — value-stepping there uses
  PageUp/PageDown instead, which nothing else claims (so SpinBox does not
  implement `is_editing()` for the arrow gate).
- `Stepper` (`ui/widgets/atomic/stepper.py`) and `TimeLineEdit`
  (`ui/widgets/atomic/time_line_edit.py`): same typed-field shape as
  `SpinBox` — Up/Down `event.ignore()`, PageUp/PageDown step. Both are typed
  fields (digits / `HH:mm`), so Left/Right stay caret movement and no edit
  mode is invented; they repeated the old SpinBox bug until
  `tests/test_value_control_edit_contract.py`'s keyboard-step scan caught
  them. Any value control must declare one of the two shapes (§1.1's edit mode
  or this typed-field one) and register it in
  `tests/value_controls_allowlist.py`.

**The step gutter is a sub-target of the typed field, not a stop.** The ▲/▼
gutter on `SpinBox`/`Stepper`/`TimeLineEdit` must be reachable by going
**Right** (owner, 2026-12-04: "на стрелки должно быть возможным попасть только
если направиться направо, а не вниз-вверх"). A control names such a region
with `nav_sub_targets()` returning a `NavSubTarget`; the row sections insert it
next to the control in the control's own row, so Right at the caret edge enters
it, Up/Down there step through the control's own `_step`, and Left returns to
the field (a further Left at the caret edge leaves the control as usual). The
region is **not** a `QWidget` focus stop: the arrows stay `NoFocus`,
`nav_rows()` still answers one row, and Qt focus never leaves the field — the
owner answers the arrows through `nav_sub_target_handles_key(key)`.
`tests/test_step_gutter_right_entry.py` is the worked example; Up/Down from the
field still leave the whole control, and a mouse press does not acquire the
keyboard target.

**Negative example (fixed, kept here as the cautionary case):** `SpinBox`
used to unconditionally `setValue()` + `event.accept()` on Up/Down, with no
comment explaining why — unlike `Slider` two files over, which named the
contract explicitly. That silently made any `SpinBox` inside a
`ToolbarRowsSection` row permanently unreachable by row-to-row Up/Down.
Nothing caught it because no test asserted the *absence* of acceptance —
see §3's contract test for the fix.

## 2. Wiring a new page or toolbar

Three different questions come up, and they don't share one mechanism —
see `docs/legacy/plan_navigation_descriptor_unification.md` §1 for the
full rationale. Two are covered by toolkit APIs; the third is per-app.

### (A) "What are this page/toolbar's navigable rows, in order?"

Use `NavRowBuilder` (`ui/managers/nav_row_builder.py`) to accumulate rows
in construction order instead of hand-assembling a list at the end (the
old pattern, and the actual source of order-drift bugs — nothing enforced
that a hand-built list's order matched visual layout order):

```python
from sli_ui_toolkit.managers import NavRowBuilder, register_navigation

builder = NavRowBuilder(tag="settings-general")
lang_row = builder.row(lang_combo)          # wraps a bare widget/layout into a row
theme_row = builder.row(theme_row_widget)
builder.extend(extra_rows_from_a_contributor)  # absorb rows built elsewhere

section = builder.build(on_exit_left=sidebar_section.focus_first)
page.widget_descriptor = WidgetDescriptor(family="SettingsGeneralPage", navigation=section)
register_navigation(page)
```

`register_navigation(owner)` reads `owner.widget_descriptor.navigation`
(instance-level attribute first, then the class-level descriptor from
`@widget_descriptor`) and registers it with `NavigationManager`, returning
`False` harmlessly if there's nothing to register. Prefer this over calling
`NavigationManager.get_instance().register()` directly — it's the one
place every nav-participating widget in the app answers "do you have
navigation?" the same way.

#### (A.1) What counts as a row, and what happens to an empty one

A row is anything the walk can land in: a container **or the control itself**. Both are legal, and the section treats
them the same:

- a row that IS a control (`inputFileText`, a checkbox plate) is a focusable member of its own row —
  `ToolbarRowsSection._focusable()` includes the row when `accepts_keyboard_focus(row)` is true. Declaring a bare
  `QLineEdit` as a row needs no wrapper;
- a row with **no** focusable member (a label plate, a stage whose controls are all hidden) is never the end of the
  section: Down/Up step over it to the next row that has something, and only then yield at the section's edge.

Why this is written down: a page declared its regions visually, seven of them were the control itself and two were
empty plates. `findChildren()` saw nothing in the first, `_focus_slot` failed on the second, and in both cases the
manager handed the key to the NEXT SECTION — Down skipped seventeen rows and trapped in the footer. A per-hop test
cannot see that; assert the ordered walk (`tests/test_toolbar_rows_section.py` has both red-before cases).

#### (A.2) A read-only document yields Up/Down

A read-only text surface (`QTextEdit`/`QPlainTextEdit` with `setReadOnly(True)`) is **not** a vertical arrow sink: its
`keyPressEvent` accepts Down to move the caret, so a focused log or document would keep every Up/Down and the pane
could only be left with Tab — while its own accessible description promises "Up/Down leave the pane". The section
refuses to hand such a widget Up/Down (`_widget_handles`), so they walk the rows; PageUp/PageDown/Home/End still belong
to the document, and Left/Right keep the caret (they are useful inside a field).
`tests/test_toolbar_rows_section.py::test_a_read_only_document_does_not_swallow_up_and_down` is the red-before case.

### (B) "What is the app shell's fixed section registration order?"

Not a per-page pattern — a single, one-time, ordered manifest for the
whole app shell (main window title bar / tab strip / session picker, or
equivalent). This is app-specific, not a toolkit API: give it its own
small module in the host app with the ordering rationale written **once**,
and have startup call that one function instead of several separate
`register()` calls whose order is enforced only by a repeated comment.

### (C) "When may this control consume an arrow key itself?"

Not a registration problem — see §1. New widgets with in-widget arrow-key
behavior should follow the `Slider`/`ComboBox`/`SpinBox` pattern above; a value
control `keyPressEvent` that steps a value is caught by
`tests/test_value_control_edit_contract.py`'s scan and must declare a shape in
`tests/value_controls_allowlist.py`, which is what
`tests/test_nav_arrow_key_contract.py` derives its cases from.

### (D) Flyout side and focus — declarative, no 40+ lines

For any anchor→flyout, declare side and nearest focus on the flyout class,
and bind in one line — no manual `enterEvent/leaveEvent/focusIn/keyPress`:

```python
from sli_ui_toolkit.managers import bind_flyout, bind_auto_preview

class MagnifierColorOptionsFlyout(IconActionFlyout):
    _nav_side = "above"      # Up enters, Down exits (below→Down, left→Left, right→Right)
    _nearest_focus = True    # Up/Enter lands nearest to anchor, not always leftmost
    _nav_exit = "down"       # Down from any button → anchor (not only at edge)

# 1 line instead of 5× show_aligned + 90 lines handlers:
bind_flyout(btn, flyout, side="above")               # just side routing
bind_auto_preview(btn, flyout, side="above")         # + hover/focus/Enter/Esc auto
```

`NavigationManager.flyout_side` still resolves the legacy `_nav_side` side for
unmigrated graphs; `bind_flyout` sets that side plus `FlyoutManager.link`.
`BaseFlyout` no longer owns a key map: its canonical layer regions map the
bound side to an `opener` edge (above→Up, below→Down, left/right→Left/Right),
and `Surface.grab_focus` still reads `_nearest_focus`. `bind_auto_preview`
installs one hover/click/focus `eventFilter` on the anchor and owns no keys
(Enter/Escape/direction are owned by the canonical surface layer). The legacy
`_nav_exit` / `_nav_exit_any` attributes are no longer read by the toolkit.

### (E) Any container — zero-config rows

For any container with many `StrongFocus` children (calendar, checkbox group, any grid), no manual rows:

```python
from sli_ui_toolkit.managers import auto_navigation, declare_navigation_rows

auto_navigation(calendar_widget)  # finds StrongFocus, clusters by y into rows, sorts by x
# or explicit rows if you already have row widgets:
declare_navigation_rows(owner, [row1, row2, row3], tag="my-panel")
```

Replaces `calendar_manager`/`checkbox_manager` — one generic `AutoNavigationSection` (`ui/managers/navigation_sections.py:1044`, not the old `:548`) instead of 100 managers. For `IconList` use `IconListNavSection` (`navigation_sections.py:940`) directly.

## 3. Contract test: `assert_yields_arrows_when_idle`

`tests/_nav_contract.py` provides `assert_yields_arrows_when_idle(make_widget)`:
constructs a fresh widget and asserts the arrows are left unaccepted
(`event.isAccepted()` is `False`) in its idle state, using the same
trial-dispatch technique `ToolbarRowsSection._widget_handles` uses at
runtime. `tests/test_nav_arrow_key_contract.py` derives its cases from the
registries in `tests/value_controls_allowlist.py`, so a value control is
covered there the moment it declares its shape in that registry — this is what
would have caught `SpinBox`'s bug before it shipped, and what now catches a
subclass that inherits the machinery (or writes its own `keyPressEvent`
stepping). A value control that implements the value-edit contract (§1.1) must
leave **all four** arrows unaccepted while idle (`Slider` has its own
Left/Right case in that module); a typed-field control (§1.1, `SpinBox` shape)
leaves Up/Down unaccepted and steps with PageUp/PageDown.
`tests/test_slider_edit_mode.py` drives the full Enter/arrows/WASD/Enter, Esc
and configurable-affordance contract against real widgets.

## 4. Modal sections — overlays that own the keyboard

A section can claim *all* keyboard input for its window while it is up by
declaring an optional `modal` property (an attribute/property, never a
method):

```python
class VeilSection:
    @property
    def modal(self) -> bool:
        """True while this section must own ALL keyboard input for its window."""
        return True
```

While such a section is registered and its (QWidget) `owner` is visible, the
manager treats it as a **ceiling**:

- every arrow key, the section's `extra_keys`, and `Tab`/`Backtab` are routed
  into the ceiling section. A declined arrow at its edge is **consumed** —
  never handed to the neighbouring section and never bubbled natively to the
  widget behind the veil;
- `Tab`/`Backtab` cycle inside the owner's focus chain (owner + its
  descendants, filtered to `isVisible() and isEnabled() and TabFocus`),
  wrapping at the ends; an owner with no tab-focusable widget falls back to
  the section's `focus_first`. Tab/Backtab are **always** consumed;
- if a foreign widget behind the ceiling steals focus, the manager pulls it
  back with the section's `focus_first` after one event-loop turn (a widget in
  another top-level window is exempt);
- non-arrow `extra_keys` (`Esc`-like) are still offered to native handling
  *inside* the overlay.

Registration order is the veil boundary: sections registered **after** the
modal section sit **above** it and keep their normal behaviour, so a flyout
opened from inside the overlay still works; sections registered **before** it
are behind the veil and cannot be focused or navigated into. A section without
the attribute is non-modal (`getattr(spec, "modal", False)`). Hiding the modal
owner — or unregistering it — turns modality off again.

There is no public API for this: hosts only declare `modal`, while the ceiling
lookup (`_modal_ceiling`), effective-index resolution
(`_effective_section_index`), Tab ring (`_modal_tab_ring`) and deferred reclaim
(`_reclaim_modal_focus`) are private manager internals. Behaviour with no modal
section registered is unchanged.

## 5. Nested sub-sections — a grid in one row slot

Sometimes one vertical slot of a row section is not a row: BlinkTable's
recent-colours picker has a 2-D chip grid between its toolbar rows
(`src/ui/widgets/color/recents_nav.py`). Registering the grid as a second
section cannot express that. `NavigationManager` only knows section order, so
when the grid declines a vertical key at its edge the key goes to the adjacent
*section* (`_neighbor` → that section's `focus_first`/`focus_last`), i.e. the
picker's outer edge instead of the row above/below.

Declare the grid as a **sub-section of the row section**:

```python
from sli_ui_toolkit.ui.managers.navigation_sections import (
    AutoNavigationSection, ToolbarRowsSection,
)

rows = [search_row, filter_row, chips_row, footer_row]
section = ToolbarRowsSection(lambda: rows)
section.add_sub_section(
    2,  # chips_row's slot: 0-based index into the visible rows
    AutoNavigationSection(chips_row, yield_at_edges=True),
)
NavigationManager.get_instance().register(owner, section)
```

Semantics (the rationale is the `navigation_sections` module docstring's
"Nested sub-sections" design note):

- the sub-section *replaces* its row in the vertical walk, so its top/bottom
  edges land on the rows at `index - 1` / `index + 1`; only at the ends of the
  parent's sequence does the key yield out of the section;
- the parent owns the nested widgets, so **do not register** the nested
  section. One graph node means `_neighbor`, the modal ceiling and the
  flyout-owner path cannot be reached through the grid; re-adding a section on
  the same index replaces the slot's section;
- Left/Right inside the nested section never fall through to the parent's
  x-walk; a declined horizontal key there is consumed (a flat x-sort of a
  grid's cells would make Right at the last column step to the next grid
  *row*);
- the nested section must **decline** Up/Down at the edges where the parent
  resumes. `ToolbarRowsSection` and `IconListNavSection` already do;
  `AutoNavigationSection` consumes its edges by default (a standalone dialog
  must not leak keys to a section behind it), so pass `yield_at_edges=True`
  when nesting it;
- the parent's `extra_keys` is the union of its own and the nested sections',
  so a nested section that wants `Enter`/`Escape` still receives them;
- the row index addresses the live `_rows()` list (visible rows, visual
  order): hide a row above the slot and the index shifts, so register against
  the layout you actually show;
- a section with no sub-sections behaves exactly as before — the row walk,
  edge yields and `focus_first`/`focus_last`/`focus_nearest` are unchanged.

## 6. Checklists

**Adding a new widget with its own arrow-key handling:**

- [ ] Up/Down: `event.ignore()` unless you're in a transient state that
      legitimately owns them (document why, same as `ComboBox`'s
      `self._expanded` check).
- [ ] Left/Right: a **value control** must gate on the value-edit contract
      (§1.1) — `event.ignore()` while navigating, accept only while
      `is_editing()`. Otherwise, Left/Right are fine to accept *unless* your
      widget is a text field (then they're cursor movement — use
      PageUp/PageDown or another key instead, see `SpinBox`).
- [ ] Add a case to `tests/test_nav_arrow_key_contract.py` using
      `assert_yields_arrows_when_idle` (value controls: all four arrows).
      Value controls are covered by derivation instead of a hand-written case:
      declare the shape in `tests/value_controls_allowlist.py`
      (`VALUE_CONTROLS` for edit mode, `KEYBOARD_STEP_CONTROLS` for
      PageUp/PageDown) — the AST scan fails until you do.
- [ ] If your handler accepts an arrow or Home/End key in any mode, add its
      `module:Class.handler` to `ARROW_OWNERS_ALLOWLIST` in
      `tests/test_nav_arrow_owner_guard.py` with the mode (`value-edit`,
      `idle-arrows`, or `documented-key-map`) and a contract reference; the AST
      guard fails on any undeclared accepting handler and on dead entries.
- [ ] Inner affordances are `NoFocus`, never stops of their own: a composite
      control is ONE row. A focusable child (a step gutter's ▲/▼, a row's close
      button) becomes a separate landing target in the row/grid leaf scans, so
      Up/Down walk INTO the control instead of past it. Report the control's own
      answer with `nav_rows()` (`StepButtonsMixin` is the worked example) and
      keep the keyboard path on keys nothing else claims (PageUp/PageDown).
- [ ] A region inside the control that Right **must** reach is a
      `NavSubTarget` named by `nav_sub_targets()`, not a focusable child and not
      a second `nav_rows()` row: the row sections insert it beside the owner,
      Left/Right walk into it, Up/Down keep the control as one row, and
      `nav_sub_target_handles_key(key)` answers its arrows
      (`tests/test_step_gutter_right_entry.py`).

**Adding a new navigable page/toolbar:**

- [ ] Build rows with `NavRowBuilder`, not a hand-assembled list.
- [ ] Set `widget_descriptor.navigation` and call `register_navigation`
      instead of calling `NavigationManager.register()` directly.
- [ ] If your rows include content from an external contributor callback,
      make sure those rows go through `builder.extend(...)` — a
      contributor that adds widgets straight to a layout without going
      through the builder is invisible to keyboard navigation.

**Nesting a grid or list inside a row slot (§5):**

- [ ] Call `section.add_sub_section(row_index, nested)` on the **registered**
      row section; do not register `nested` separately.
- [ ] Make `nested` decline Up/Down at its edges (`AutoNavigationSection`
      needs `yield_at_edges=True`; the row/icon-list sections already yield).
- [ ] Prove the slot's vertical edges land on the neighbouring rows and that
      Left/Right at the nested section's edge cannot reach the parent's
      x-walk — `tests/test_nav_nested_section.py` is the worked example.

**Adding a modal overlay section:**

- [ ] Declare `modal` (property) returning `True` while the overlay is up,
      and give the section a `focus_first` that lands on a real control so the
      focus-reclaim has somewhere to go.
- [ ] Register it so anything that must stay reachable above it (a flyout
      opened from inside) is registered *after* it.

## 18. Widget key maps (2026-12-04)

Every widget below is a leaf of the same graph: arrows are the manager's unless the widget has a documented mode,
activation is Space/Return/Enter only, and arrival is never activation. The ring is the shared `FocusLayer` /
`paint_focus_ring`, painted for keyboard focus only.

| widget | arrows | other keys | notes |
|---|---|---|---|
| `Button` + subclasses (`CheckBox`, `RadioButton`, tab buttons, menu rows) | — (yield) | Space / Return / Enter activate; auto-repeat suppressed | `buttons/events.py` |
| `InstancesCounterButton` (`Button` subclass, documented exception) | Up adds, Down removes (auto-repeat suppressed) | Space / Return / Enter / Plus add, Minus removes | `atomic/instances_counter_button.py` |
| `TextListWidget` | Up/Down (+Shift extends), Home/End, PageUp/PageDown by a visible page; Up ignored at the first row | Ctrl+A, Escape | `composite/text_list_widget.py` |
| `ContextMenu` | migrated: `kind="menu"` layer rows; Up/Down wrap, Home/End, PageUp/PageDown via `IDLE_ARROWS` | `ACTIVATION` Enter activates; Escape pops the menu/submenu layer; first-letter type-ahead (600 ms two-letter prefix) stays on the keyPress text path | `composite/context_menu/menu.py`, §22 |
| `TopTabBar` | Left/Right move the cursor without activating, Home/End | Return/Enter/Space activate, Delete/Backspace request close | `composite/top_tab_bar/` |
| `CalendarWidget` | migrated: base `grid` region cells + `CARET` arrows/Home/End by day/week + `PAGE_SCROLL` PageUp/PageDown month step | `ACTIVATION` Enter/Space selects | `composite/calendar_widget/`, §22 |
| `ListPanel` | Up/Down/Home/End/PageUp/PageDown over focusable host rows; ignored when there are none | Enter/Space activate through the click path | `composite/list_panel/` |
| `DropZoneLabel` | — | Enter/Space emit `activated` | `atomic/drop_zone_label.py` |
| `CustomerTitleBar` window controls | Left/Right via the title bar | Enter/Space activate | `windows/custom_title_bar/` |
| `ComboBox` | migrated: closed yields navigation; open `kind="combo"` layer rows, `CARET` Up/Down walks selection, focus stays on field | `ACTIVATION` Enter/Space opens/commits, Escape pops; typing/Backspace stays on the text path | `comboboxes/combo_box.py`, §22 |
| `MenuStrip` | migrated: base `rows` region, `IDLE_ARROWS` Left/Right trigger cursor, `CARET` Down opens the menu layer | `ACTIVATION` Enter/Space toggles the focused menu; Escape pops the menu layer | `composite/menustrip/widget.py`, §22 |
| `Slider` / `Switch` / `SpinBox` / `Timeline` | see §1.1 and their own docs | Enter enters edit mode where one exists | unchanged (L2b3) |

`TimelineWidget` owns bare Space/Delete/Backspace and claims them in
`ShortcutOverride` via `consumes_global_key_event(event)` so host window-level
QShortcuts cannot steal them while the timeline is focused (modified Space
falls through to the host); it opts into idle Left/Right seeking with
`accepts_idle_arrows() -> True`, and `Shift+Left`/`Shift+Right` step 10 frames
under both native and trial dispatch.

**AST arrow-owner guard.** `tests/test_nav_arrow_owner_guard.py` scans
`src/sli_ui_toolkit/**/*.py` with `ast` (comments/docstrings ignored, Qt key
aliases resolved) for key-event handlers and helpers they dispatch to that
accept `Key_Left`/`Key_Right`/`Key_Up`/`Key_Down`/`Key_Home`/`Key_End`. Each
accepting `module:Class.handler` must be listed in `ARROW_OWNERS_ALLOWLIST`
with a documented mode (`value-edit` via `is_editing()`, `idle-arrows` via
`accepts_idle_arrows()`, or `documented-key-map` with a contract reference to
§18 or the value-edit sections). `event.ignore()`-only handlers and non-arrow
handlers are not flagged; dead allowlist entries fail too. The registry is a
shrinking list of individual handlers, not whole-module exemptions — see
`docs/dev/AST_GUARDS.md` for the generated inventory.

Discovery rule: `nav_rows.accepts_keyboard_focus(widget)` (`ui/managers/nav_rows.py`) — enabled, not explicitly hidden, and
`focusPolicy() & TabFocus` — is the single predicate used by the row/auto/icon sections, click realign, the
flyout's leaf filters and its own internal arrow walk. `ClickFocus` and `NoFocus` stay out of the arrow ring.
These navigation helpers are public through `sli_ui_toolkit.managers` (same objects as
`ui.managers.nav_rows` / `ui.managers.nav_graph`):
`accepts_keyboard_focus(widget)`, `is_scroll_pane(widget)` (a scroll pane is a Tab stop, never an arrow
landing), `group_visual_rows(widgets)` (centre-y row grouping used by flyouts and row sections), and
`focus_reason()` (central `Qt.FocusReason` policy: mouse vs keyboard; delegates to
`NavigationManager.current_focus_reason()` and falls back to `OtherFocusReason`).

**Cancelling a pending click realign.** `ClickRealignCoordinator.cancel()` clears both the pending flag and the
last-click anchor (`realign_pending = False`, `last_click_pos = None`) so the next arrow key navigates from the
current focus instead of re-anchoring on a stale click point. `NavigationManager.cancel_click_realign()` is the
public host-facing wrapper over the manager's coordinator; hosts that change focus context after a click (for
example opening a surface or closing a stage) should call it rather than mutating `NavigationManager._realign`
fields directly.

## 19. The navigation probe: what it proves, and what it does not (2026-12-08)

`sli_ui_toolkit.devtools.nav_probe` is the measurement half of the contracts above. A host supplies the declaration
half (which surfaces exist, which containers are scrolling panes or traps, the state sweep that opens each surface)
and calls `NavProbe(app, window, Qt, QTest)`; the probe presses real keys through the same
`NavigationManager` graph the user walks, instead of seeding focus, so it measures the path in from outside.

**What it proves** (what it does, not a promise):

- reachability of every control it met, along a path built from real key presses starting at the surface's natural
  entry, judged after quiescence (geometry and scroll values stable for two passes) rather than at a fixed instant;
- the `no-trap` invariant over the containers it was given (`traps=`): a container the walk entered offers an
  executable way out, and the exit edge is recorded;
- a named outcome when a control is focused but not usable — outside the window, clipped by a pane that cannot
  scroll, not scrolled by a pane that could, hidden, disabled, occluded, or focus stolen after the landing
  (`OUTCOMES` in the module);
- the edges it walked (key, source, landing, path), so a failure names the key and the path instead of a screenshot.

**What it does not prove**:

- that the action behind a reachable control does what a user expects — it judges arrival and placement, not intent;
- that Tab order or shortcut bindings match the designer's intent (separate contracts: the §1-§5 tests here and
  `tests/_nav_contract.py`);
- that another platform, input method or window manager behaves the same — one walk runs in one environment, and
  `environment()` records which;
- that a control disabled by run-time data is disabled for the right reason — it reports the fact, not the cause;
- anything about painting; that is `ui_compare` or a live screen check.

**Coverage** (an estimate, not a measurement): running the probe is expected to cover on the order of 90 % of
keyboard-control defects without a human in the loop (estimate, 2026-12-08), which removes most of the manual poking
and leaves the intent-level cases to a human or a live screen check.

### 19.1 Stateful scenarios and the seeded monkey

`nav_probe` walks edges from a re-focused source. `sli_ui_toolkit.devtools.nav_monkey` adds sequential input over the
same `NavProbe` quiescence and classification rules:

- `NavScenario(probe)` (or `NavScenario(app, window, Qt, QTest, *, probe=None, root=None, state=None, checks=None,
  traps=None)`) records one trace entry per real action after quiescence. Actions:
  `key(name, modifiers=None, *, check=None, expect_focus=..., expect_state=None)`,
  `click(target_or_point, *, button="Left", modifiers=None, pos=None, relative=None, ...)`,
  `move(target_or_point, *, pos=None, relative=None, ...)`,
  `wheel(target_or_point, delta, *, modifiers=None, pos=None, relative=None, ...)`,
  `quiesce(...)` and `wait(ms=0, ...)`. A widget target uses its centre unless `pos` (local pixels) or `relative`
  (normalized corner) is given; a `(x, y)` pair is a window point. Every action accepts optional host `check`
  callables (called with the step context or no arguments, returning bool, a message string, or `(ok, message)`),
  `expect_focus` (widget, label or objectName) and `expect_state` (subset of the sampled state mapping).
- Each trace entry holds the `action`, `before`/`after` focus labels (type + objectName), the `outcome` (existing
  `classify` outcome, or the violation name when the step fails), classification `details`, the widget under the
  point for mouse steps, window `point`, quiescence `passes`, sampled `state` from the host callback, `violations`
  and `checks`.
- Violations: `focus-lost` (focus None after a key/click), `focus-fight` (deferred focus change after the action),
  `click-missing` (target hidden/outside/point miss), `click-disabled`, `click-occluded` (another widget is topmost
  at the point), `dead`, `off-window`, `clipped`, `not-scrolled`, `occluded`, `disabled`, `hidden`, `trap` and
  `check-failed`. `scenario.report()` returns a `ScenarioReport` with `ok`, `findings`, `trace`, `traps`,
  `as_dict()`, deterministic `canonical()` JSON and `summary()`.
- `NavMonkey(probe, *, root=None, state=None, checks=None, traps=None, targets=None, keys=MONKEY_KEYS,
  mouse=MONKEY_MOUSE, actions=None, buttons=("Left",), wheel_deltas=(120, -120))` chooses actions deterministically
  from `random.Random(seed)` over keys (ring, Tab/Backtab, Return/Enter/Space/Escape by default) and mouse actions
  (`click`, `move`, `wheel`). Targets are host-supplied widgets/points (static or callable, re-read each step) or
  discovered visible and enabled keyboard-focusables under `root`. It never seeds focus: it reads the real current
  focus before each step and uses mouse actions when no focus exists. `run(seed=0, steps=50,
  stop_on_violation=True)` returns a `ScenarioReport` whose `canonical()` text is byte-identical for the same seed
  and window state; `run_monkey(...)` is the functional wrapper. Optional `traps` report an entered container
  without a focus exit, and a host `state` callback plus `checks` can assert surface state (for example a deck
  open/closed flag) after any step.

The synthetic fixture selftests live in `tests/devtools/test_nav_monkey.py`: trace landing, deterministic replay,
focus-steal, disabled and occluded clicks, focus loss, clean monkey run, and the preserved `NavProbe` entry/press/walk
surface.

### 19.2 Geometry-aware monkey and the 2D layout map

`sli_ui_toolkit.devtools.nav_layout` adds `LayoutMap`, a live window-coordinate snapshot of the controls under a root
window. `NavScenario` and `NavMonkey` build one automatically (`scenario.layout` / `monkey.layout`) or accept an
existing map with `layout=LayoutMap(...)`.

- `LayoutMap(root, window=None, *, include_hidden=True, include_disabled=True, control_filter=None)` snapshots
  controls and containers separately (`controls`, `containers`, `visible_controls`, `focusable_controls`). Each
  `ControlBox` carries `label`, `class_name`, `object_name`, `text`, `rect`/`center` (window coordinates), `visible`,
  `enabled`, `focusable`/`accepts_focus`, `parent`, `surface` (nearest scroll pane, else the window), `occluder`,
  `visible_rect`, `visible_fraction` and unoccluded `sample_points`; `refresh()` rebuilds after layout changes.
  `as_dict()` is deterministic and JSON-serialisable (no live widget references). `ControlBox` is a plain lazy-geometry
  class with the same constructor arguments and public fields; it is not a dataclass, so dataclass-only helpers
  (`dataclasses.asdict`, `dataclasses.replace`, generated equality) do not apply — use `ControlBox.as_dict()` or
  `LayoutMap.as_dict()` for JSON. Occlusion and sample geometry
  (`occluder`, `visible_rect`, `visible_fraction`, `sample_points`) is computed lazily on first field access and
  cached per box; `refresh()` rebuilds the boxes and row/column bands from live rects/labels/visibility without
  hit-testing, invalidating the old boxes' caches. `rows`/`columns`/`nearest`/`neighbors` and box metadata access
  perform no hit-tests; `sample_point(widget)`, `hit_test`, and geometry field access hit-test only the controls
  whose geometry is queried (or `as_dict()`, which serialises all boxes).
- Geometry queries: `rows`/`rows_for(controls)` and `columns`/`columns_for(controls)` band controls by centre with a
  tolerant half-size band width (`row_tolerance`/`column_tolerance`); `nearest(widget, "Up"|"Down"|"Left"|"Right")`
  picks the closest directional control preferring same-band/overlapping candidates; `neighbors(widget)` returns all
  four; `overlaps(min_fraction=0.1)` reports significant non-parent overlaps between enabled focusable controls;
  `hit_test((x, y))` returns the topmost mapped control (and `hit_label` the raw hit label); `sample_point(widget,
  rng=None)` returns a window point in the widget's unoccluded visible region — the centre when fully visible, a
  deterministic unoccluded sample (or `rng.choice` with an RNG) when partially covered, and `None` when fully covered.
- Geometry-aware mouse steps: a widget target without explicit `pos`/`relative` uses `sample_point(widget)` (center
  fallback only when the map has no sample); explicit `pos`/`relative` and raw window points are honoured unchanged.
  Click/move/wheel trace entries carry `geometry`: actual `point`, `source` (`layout`/`explicit`/`center`), target
  label/rect/center, hit-test `hit`/`hit_control`/`hit_rect`, and before/after focus rects and centers.
- Arrow consistency: `geometry_checks=True` (default on `NavScenario` and `NavMonkey`) compares the before/after focus
  rect centers from the map after every `Left`/`Right`/`Up`/`Down` key that changes focus. A movement opposite or
  orthogonal to the requested direction beyond the band tolerance records a `spatial-jump` violation (added to
  `VIOLATIONS`) with direction, before/after labels, rects and centers, `dx`/`dy` and tolerance in the finding and in
  `geometry["arrow"]`. There is no hidden strip suppression: the same center comparison applies in one-row and
  one-column layouts, so a reverse or orthogonal move there is also a `spatial-jump`. Boundary wraps (for example
  `Right` from the last item to the first) are flagged by default in every layout and pass only when exempted by
  `allowed_jumps`. `geometry_checks=False` disables map sampling and arrow checks (legacy center/point behavior);
  `allowed_jumps` (callable receiving the context dict, an iterable of `(from_label, direction, to_label)` tuples,
  dicts with optional `from`/`to`/`direction`/`kind`, or callables) exempts specific jumps and records
  `arrow["allowed"] = True`. `focus-lost`, `focus-fight`, `dead`, `hidden` and `disabled` landings do not add a
  spatial-jump.
- Host usage for a deck grid and an open card plus rail:

  ```python
  layout = LayoutMap(window)
  rows = layout.rows
  neighbour = layout.nearest(tile_a, "Right")
  assert neighbour is not None and neighbour.widget is tile_b
  point = layout.sample_point(tile_a)
  scenario = NavScenario(probe, layout=layout)
  scenario.click(tile_a)
  scenario.key("Right")
  report = scenario.report()
  ```

The geometry selftests live in `tests/devtools/test_nav_layout.py`: a 3x2 grid with exact window-coordinate rects and
rows/columns/nearest, a partially overlapped button and overlay (`occluder`, `overlaps`, `sample_point` landing on the
visible part), disabled button, scroll pane clipping and refresh after move/hide/show, geometry-aware
click/move/wheel traces, deterministic seeded monkey replay with geometry, clean grid arrows, a red x-y grid
fixture that records `spatial-jump` (plus `geometry_checks=False` and `allowed_jumps` opt-outs), strict one-row and
one-column strip checks (clean moves green, reverse and wrap moves flagged, `allowed_jumps` exempting wraps), and the
lazy/cached `LayoutMap` spy check (zero hit-tests on build/refresh/lookup, per-control on field access and
`sample_point`).

## 20. Layered navigation ownership (2026-12-30)

`NavigationManager` owns an explicit stack of **navigation layers**. The stack is expand-only over the
existing section graph: when no explicit layer is pushed, section registration, `modal` ceilings,
`extra_keys`, nested sub-sections and widget key maps behave exactly as before.

> Superseded by §21: the canonical model/API (`NavigationNode` / `NavigationRegion` /
> `NavigationControl` + `NavigationManager.declare_surface` / `push_layer` / `pop_layer` / `layers` /
> `top_layer`) is the single public navigation surface. The L1 `NavigationLayer` descriptor,
> `push_navigation_layer` / `pop_navigation_layer` and `navigation_layers` / `top_navigation_layer`
> are deprecated compatibility aliases folded into the same canonical layer stack (removed in L2c);
> existing section/widget behaviour stays on a private legacy adapter until L2b2/L2c migrate them.

### 20.1 The layer stack model

- The **base layer** is the page/dialog surface: its registered `NavigationSection`s and rows. Inline
  expansions (opening a card, adding rows, revealing a grid inside a row slot) stay in the base layer;
  they do **not** push a layer and must not confine Tab or invent per-card axis/catch-all rules.
- A transient surface — popup, flyout, menu, combo dropdown, modal overlay, nested popup — pushes a
  `NavigationLayer` for its owner widget. Layers are **LIFO**: only the top live layer owns navigation
  keys. Lower sections and widgets underneath never receive navigation keys, arrows/Home/End/Tab/
  Backtab and layer-declared extra keys are routed only to the top layer, and the top layer's focused
  widget does not receive native `keyPressEvent` delivery for them. Activation keys (`Space`,
  `Return`, `Enter`) stay native unless the layer's section claims them.
- **No single widget captures navigation.** Widget `keyPressEvent` handlers must not consume arrows
  or Tab/Backtab. A value control that needs arrows while editing exposes its edit state through the
  existing value-edit gate; text caret movement and value-edit delegation remain unchanged. The
  migration of existing popups/flyouts/combos/menus/calendars onto layers and the shrink of the widget
  arrow-owner allowlist follow in the next slice; this slice adds the public stack and synthetic
  tests without changing existing widget behaviour.

### 20.2 Layer kinds and policies

`LAYER_KINDS` declares `"popup"`, `"flyout"`, `"menu"`, `"combo"` and `"modal"`.

| Kind | Arrows / Home / End | Tab / Backtab | Escape | Focus guard |
| --- | --- | --- | --- | --- |
| `popup`, `flyout`, `menu`, `combo` | move the layer's rows/section; arrows are consumed at row edges (never leak to the layer/page underneath) | cycle visible enabled TabFocus controls inside the layer owner (wrap), or the section's own handling | pops the layer (runs its close callback when set) and restores the opener | foreign FocusIn outside the top layer owner in the same window is pulled back into the layer |
| `modal` | same top-only dispatch and edge consumption | same owner ring | not auto-popped by the layer policy (the section/owner closes it) | same guard plus all lower layers/click-focus reclaim are blocked |

An explicit layer pushed on top of an existing section with `modal=True` outranks that ceiling because
the layer dispatch runs before the modal-section path. Popping the explicit layer releases the guard;
the existing modal ceiling and sections resume unchanged.

Pushing an existing owner again is idempotent: `push_navigation_layer` returns the already-pushed
layer without duplicating it. Stale layers (owner destroyed or hidden, or the optional alive check
returning false) are pruned before dispatch/pop and by the `navigation_layers`/`top_navigation_layer`
readers. Pop restores the saved opener when it is alive and visible; otherwise it falls back to the
previous layer's active focus or first control. Popping a layer whose owner was destroyed does not
crash and still restores a safe fallback.

### 20.3 Public API and usage (deprecated L1 surface; use §21)

Artifact: `src/sli_ui_toolkit/ui/managers/navigation_layers.py` (legacy adapter; `NavigationLayer`
now subclasses `NavigationNode` and pushes through the canonical stack, see §21).

- `NavigationLayer(owner, kind="popup", *, section=None, rows=None, opener=None, saved_focus=None,
  on_close=None, name=None, layer_id=None, extra_keys=(), alive_check=None)` — descriptor. Minimal
  constructor is `NavigationLayer(owner)` (kind defaults to `"popup"`); with no `section`/`rows` the
  layer walks the owner's visible enabled keyboard-focusable descendants by visual row geometry.
  `rows` is a list or callable returning row widgets/controls; `section` is any `NavigationSection`.
- `NavigationManager.push_navigation_layer(owner_or_layer, kind="popup", *, section=None, rows=None,
  opener=None, on_close=None, name=None, layer_id=None, extra_keys=(), alive_check=None)` — pushes a
  layer (alias `push_layer`), saves the current usable focus as opener unless given, and moves focus
  to the layer's first visible enabled control.
- `NavigationManager.pop_navigation_layer(layer_or_owner=None)` — pops the top layer (alias
  `pop_layer`), runs its close callback and restores opener focus; returns `False` when the stack is
  empty or the named layer/owner is not the top.
- `NavigationManager.navigation_layers` — read-only bottom-to-top tuple of live layers.
- `NavigationManager.top_navigation_layer` — top live layer or `None`.

Minimal host usage:

```python
from sli_ui_toolkit.ui.managers.navigation_layers import NavigationLayer
from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager

mgr = NavigationManager.get_instance()
layer = NavigationLayer(
    popup,
    kind="popup",
    rows=lambda: [popup.row_a, popup.row_b],
    on_close=popup.close,
)
mgr.push_navigation_layer(layer)
# ... navigation keys are routed only to the popup ...
mgr.pop_navigation_layer(layer)
```

Synthetic coverage lives in `tests/test_navigation_layers.py` (top-only arrows/Tab/edges, opener
restore and LIFO pop, nested base → flyout → menu, modal guard and coexistence with an existing modal
section, hidden/destroyed stale pruning, dead-owner pop fallback, and the unchanged no-layer path).

## 21. Canonical navigation model/API (2026-12-30)

`NavigationManager` owns ONE stack of `NavigationNode` layers. Each node declares layout-only
`NavigationRegion`s (no key handling), whose `NavigationControl` leaves declare capabilities from
`ControlCapability`. The toolkit owns key dispatch, edge policy by kind/region, Tab/Backtab,
activation auto-repeat, value-edit delegation, caret delegation, focus restore and pruning. The
canonical API has **no** `section=`, `extra_keys=`, host `navigate()`, `modal` registration-order
ceiling, monkey key capture or widget `keyPressEvent` arrow handler requirement.

### 21.1 Model

- `NavigationNode(owner, kind="base", *, regions=(), opener=None, on_close=None, alive_check=None)`
  — kinds: `base`, `popup`, `flyout`, `menu`, `combo`, `modal`. `parent` is the layer below in the
  stack; `opener` is restored on pop; `on_close` runs on pop; `alive_check` is consulted on pruning.
  Inline content (expanded cards/lists/grids) mutates regions/rows in the existing layer and never
  pushes a layer.
- `NavigationRegion(layout="rows", rows=(), container=None, id=None, edges={})` — layouts: `rows`
  (vertical rows, Left/Right within a row, nearest-x landing, empty rows skipped), `grid` (explicit
  row/cell bands), `side-column` (rail with explicit enter/exit edges) and `terminal` (read-only
  pane; PageUp/PageDown/Home/End delegated to a `PAGE_SCROLL` control; Up/Down stay layer walk).
  `rows` is a sequence or callable; an entry is a `NavigationControl`/`QWidget` (own row) or a
  sequence of them (one row). With `rows` omitted the region scans `container` (default owner) by
  visual-row geometry. `edges` maps `up`/`down`/`left`/`right`/`tab`/`backtab` to `"consume"`,
  `"yield"`, `"wrap"`, `"opener"`/`"pop"`, or another region's `id` (cross-region edge target).
- `NavigationControl(widget, *, capabilities=frozenset(), idle_keys=frozenset(), on_activate=None,
  on_adjust=None, on_idle_key=None, on_caret=None, on_page_scroll=None, on_escape=None,
  sub_targets=(), name=None)` — one focusable leaf (see §21.4 for `on_escape`).
  `ControlCapability` values: `ACTIVATION` (Space/Return/Enter activate; auto-repeat is suppressed),
  `VALUE_EDIT` (Manager-owned edit state: Enter begins/commits,
  Escape reverts before any layer pop, arrows adjust only while editing via widget
  `beginEdit`/`commitEdit`/`revertEdit`/`adjust(direction)` or `on_adjust`), `CARET` (Left/Right/
  Home/End delegated via `on_caret(key)` or widget `navigation_caret_command`; False yields at caret
  boundary to the region walk), `IDLE_ARROWS` (only the exact declared `idle_keys`, never Up/Down;
  `on_idle_key` or widget `handle_idle_key`), `PAGE_SCROLL` (terminal-page commands `page-up`/
  `page-down`/`home`/`end` via `on_page_scroll`, widget hook or vertical scrollbar fallback), and
  `NO_ARROW_CAPTURE` (default). Value-adjust directions are `up`/`down`/`left`/`right`.

### 21.2 Public API (frozen)

Exported from `NavigationManager` AND `sli_ui_toolkit.managers` + `sli_ui_toolkit.widgets`
(`NavigationNode`, `NavigationRegion`, `NavigationControl`, `ControlCapability`,
`declare_control_capabilities`):

```python
mgr.declare_surface(owner, regions, *, kind="base", opener=None, on_close=None,
                    alive_check=None) -> NavigationNode
mgr.push_layer(node_or_owner, *, regions=None, kind="popup", opener=None,
               on_close=None, alive_check=None) -> NavigationNode
mgr.pop_layer(node_or_owner=None) -> bool
mgr.layers -> tuple[NavigationNode, ...]   # bottom-to-top (base + transient)
mgr.top_layer -> NavigationNode | None
declare_control_capabilities(widget_class, *, capabilities=(), idle_keys=()) -> None
```

`declare_surface` declares/replaces a base surface (or other kind); `push_layer` is idempotent by
owner, saves the current usable focus as opener unless given and focuses the first control;
`pop_layer` pops the top layer (LIFO, including a base surface when it is top), runs `on_close` and
restores the opener or the previous layer's active/first control. Layers prune on hide/destroy and
failed `alive_check`. `declare_control_capabilities` registers toolkit-owned leaf capabilities per
widget class; hosts declare only nodes/regions/controls/actions. `idle_keys` containing Up/Down is
rejected with `ValueError`.

Canonical usage:

```python
from sli_ui_toolkit.managers import (
    ControlCapability, NavigationControl, NavigationManager, NavigationRegion,
)

mgr = NavigationManager.get_instance()
page = mgr.declare_surface(
    page_owner,
    [
        NavigationRegion(layout="rows", id="rows", rows=[
            [NavigationControl(ok_button, capabilities={ControlCapability.ACTIVATION},
                              on_activate=ok_button.click)],
            [NavigationControl(slider, capabilities={ControlCapability.VALUE_EDIT})],
        ]),
    ],
)
popup = mgr.push_layer(
    popup_owner,
    kind="popup",
    regions=[NavigationRegion(layout="rows", rows=lambda: visible_rows())],
    on_close=popup_owner.hide,
)
# navigation keys route only to the popup; Escape pops and restores opener focus
mgr.pop_layer(popup)
```

### 21.3 Kind policy and focus

| Kind | Arrows / Home / End | Tab / Backtab | Escape | Focus guard |
| --- | --- | --- | --- | --- |
| `base` | walk regions; edge policy defaults to consume (region `edges` can declare `yield`/`wrap`/region targets) | Qt focus chain (native); region `tab`/`backtab` policy can consume/yield | host/native action (base is never auto-popped) | none |
| `popup`, `flyout`, `menu`, `combo` | walk top layer; edges consume, never leak down; region `edges` may wrap/yield/pop/target a region | cycle visible enabled TabFocus controls inside the owner, wrap | pops layer, runs `on_close`, restores opener | foreign FocusIn outside the top layer in the same window is reclaimed |
| `modal` | walk top layer; edges consume (lower base/layers blocked) | same owner ring | not auto-popped (owner action) | same guard, blocking lower layers and legacy modal sections |

Legacy boundary: `navigation_sections.py` sections, `NavigationSection.register/declare_graph`,
`modal` ceilings and the `_widget_handles` trial-dispatch path used by legacy row sections keep
running as a **private legacy adapter** in `navigation_manager.py` / `navigation_sections.py` until
L2c; `NavigationLayer` (in `navigation_layers.py`) is a deprecated `NavigationNode` subclass whose
`section=`/`rows=`/`extra_keys=` adapter dispatch is private and removed with the legacy seams.
`NavigationManager.push_navigation_layer` / `pop_navigation_layer` and `navigation_layers` /
`top_navigation_layer` are deprecated aliases over the canonical stack (one stack, no parallel layer
API). A live canonical transient layer outranks a legacy `modal=True` section exactly as the L1
layer did; legacy sections resume unchanged after pop. L2b2a migrated popups/flyouts/menus/combos/
calendars/overlays off their widget key maps (§22) and L2b3 migrated the base-layer composites,
value controls and text surfaces (§23); a canonical base region edge declared `yield` falls through
to native delivery (and, during the migration window, to a legacy section that owns the focused
widget), so host pages still registered with legacy sections keep working until L2c. The only
remaining arrow-handling widget hook in the allowlist is the `StepButtonsMixin` step-gutter
sub-target bridge (documented in §1).

Canonical contract coverage lives in `tests/test_navigation_canonical.py` (exports/signatures,
rows/grid/side-column/terminal navigation, activation auto-repeat, value-edit state machine, caret
delegation/boundary, idle-arrows registry, layer kinds/top-only dispatch, Escape pop/focus restore,
edge consume/yield/wrap/opener/region targets, Tab/Backtab, stale/destroyed pruning and legacy modal
coexistence); widget migrations live in `tests/test_navigation_widgets_canonical.py` and
`tests/test_navigation_base_composites.py`; the L1 bridge is pinned in
`tests/test_navigation_canonical.py` and `tests/test_navigation_layers.py`.

### 21.4 Spatial cross-region edges and base Escape actions (2026-12-30)

A region `edges` policy naming another region's `id` resolves **by widget geometry**, not by
declaration order. On every keypress the manager resolves both regions afresh (callable `rows`
providers are invoked each time, so dynamic cards/rail minis never use a cached list), takes the
visible/enabled/focusable controls of the target region with usable global geometry, and picks the
nearest to the focused control's global centre:

- `left`/`right`: among controls whose centre lies on that side of the focused centre (when any
  exist), minimize `|Δy|`, then `|Δx|`; otherwise minimize Euclidean centre distance.
- `up`/`down`: among controls whose centre lies in that direction (when any exist), minimize
  `|Δx|`, then `|Δy|`; otherwise minimize Euclidean centre distance.
- Declaration order breaks ties; destroyed/invalid/hidden controls are skipped, and when no valid
  geometry is available the first valid target control is used.

`NavigationControl.on_escape: Callable[[], object] | None = None` is a generic Escape action hook
for a focused leaf, primarily on base-layer surfaces that are never auto-popped. Escape priority is
(1) `VALUE_EDIT` revert while editing, (2) transient-layer pop, (3) the focused control's
`on_escape` — a truthy return consumes the key, a falsy return yields it to native/legacy delivery,
(4) base layer with no handler yields. No widget `keyPressEvent` capture and no new capability enum
is needed. Spatial routing and `on_escape` are covered by `tests/test_navigation_spatial_regions.py`.

## 22. L2b2a widget migrations to canonical layers (2026-12-30)

Popups, flyouts, menus, combo dropdowns, calendars and overlay/dialog Escape now route through the
canonical layer/region/control model; their arrow-key `keyPressEvent` handlers and allowlist entries
are gone. Legacy section classes and manager seams stay in place for unmigrated widgets until L2c.

| Surface / widget | Canonical declaration | Behaviour preserved / tests |
| --- | --- | --- |
| `Surface` / `BaseFlyout` family (`BaseFlyout`, `SimpleOptionsFlyout`, `IconActionFlyout`, `IndexedToggleFlyout`) | `SurfaceHost` pushes a canonical layer on show (no focus change) with kind mapped from `SurfacePolicy` (`flyout`/`menu`/`combo`/`popup`/`modal`), visible-focusable children grouped into visual `rows`; bound side maps to an `opener` edge, other edges `wrap`; `on_close` = `handle_escape`; `unregister` pops silently without stealing restored focus. `_SurfaceNavigationSection` / `_FlyoutNavigationSection`, `BaseFlyout.keyPressEvent` and its 2D walk are removed; `handle_escape` and surface rendering are unchanged. `_AutoPreviewController` owns hover/click/focus only (no key branch). | Preview (`grab_focus=False`) with content pushes the layer without stealing focus and enters on the first arrow; content-free previews push none; Escape pops/hides and restores opener. `tests/test_navigation_widgets_canonical.py`, `test_flyout_switch_navigation.py` (assertion now checks layers), `test_flyout_row_order.py` (drives real keys), `test_nav_flyout_sides.py`, `test_slider_edit_mode.py`. |
| `ContextMenu` + submenu chain | `kind="menu"` layer; row region lists visible enabled rows with `ACTIVATION` (`_on_row_clicked`) and `IDLE_ARROWS` PageUp/PageDown (`_move_by_page`); edges wrap when rows exist, yield when none; submenu pushes its own nested `menu` layer with opener = owner row; Escape pops the top layer and restores focus through the chain. Type-ahead stays a non-arrow text key path in `keyPressEvent`. | Wrapping, disabled skipping, Home/End, PageUp/Down, Enter activation, first-letter/`aa` type-ahead, empty-menu yield, submenu open/hover/Escape/restore. `test_context_menu_keyboard.py`, `test_context_menu_submenu.py`, new canonical test. |
| `MenuStrip` | Declares a canonical `base` surface on show with a `rows` region over the strip; class capabilities `ACTIVATION` + `IDLE_ARROWS` (Left/Right) + `CARET` (Down opens the focused menu layer). `keyPressEvent` arrow map removed; legacy `navigation_section()` kept for hosts until L2c. | Left/Right cursor skipping disabled triggers, Down/Return/Space open/toggle, Escape closes the menu layer and returns to the base strip. `test_menustrip.py`, new canonical test. |
| `ComboBox` / `_DropdownOverlay` | Class capabilities `ACTIVATION` + `CARET`; closed combo yields arrows and activation clicks/opens. Open dropdown pushes a `kind="combo"` layer owned by the overlay with a field region (on_activate commits keyboard highlight) and an `combo-items` rows region over visible slots; `CARET` Up/Down walks selection while focus stays on the field; Escape/Enter/activation pop the layer via `hideDropdown` and restore the computed opener. `is_editing()` and the `value_controls_allowlist` entry are removed. | Type-ahead/Backspace/Return/Space/Escape direct key path unchanged; focus-across-cycle, wheel policy, scrollbar pass-through and geometry unchanged. `test_combo_typing_keys.py`, `test_combo_popup_wheel_policy.py`, `test_combo_standard_selection.py`, new canonical test. |
| `CalendarWidget` | Base surface declared on show with a `grid` region (`day` 6×7, `months`/`years` 4×3 bands) and class capabilities `ACTIVATION` + `CARET` (arrows/Home/End by day/week/month/year, cross-month signal + pending focus) + `PAGE_SCROLL` (PageUp/PageDown month step). `keyPressEvent` / day/index handlers removed. | Arrows, week edges, PageUp/PageDown cross-month view switch, Enter/Space selection, disabled-cell gate, no child widgets, accessible description/ring parity. `tests/test_keyboard_containers.py`, `test_calendar_day_button.py`, `test_calendar_widget.py`, new canonical test. |
| `TopLevelInWindowOverlay` / `ChoiceOverlay` / `DragDropOverlay`, `TextInputDialog`, `InspectorController` | Overlay pushes `popup` (Escape close callback `dismiss`) or `modal` (when `close_on_escape=False`) on show; dialog pushes a `popup` layer on `showEvent` with `on_close=reject` (the field filter/target only covers unmapped direct calls); inspector Escape yields when the canonical top layer is non-base instead of consulting legacy `should_intercept`. Background/deactivate dismissal is unchanged. | Escape closes overlay/dialog via layer pop; `close_on_escape=False` stays open; inspector still clears selection when no layer owns Escape. `test_in_window_overlay.py`, `test_text_input_dialog.py`, `test_inspector_controller.py`, new canonical tests. |

Canonical dispatch extensions needed by these migrations (all generic, no per-widget branches):
`CARET` delegates any declared arrow/Home/End to a roving/caret handler; `PAGE_SCROLL` may be
declared on any region layout (not only `terminal`); a transient layer with no located control and a
region edge policy `yield` yields the arrow to native delivery; Tab ring cycles owner-descendant
TabFocus controls (not the shell owner itself); when a layer edge pops to an opener that belongs to
a legacy-only section graph, the key hands off to the legacy adapter for that opener; a layer push
may be created before its regions are attached so focus stays with the existing widget. The narrow
legacy trial-dispatch path for value controls was removed in L2b3 (§23); plain controls with no
declaration never entered it.

Allowlist shrink: `ARROW_OWNERS_ALLOWLIST` 29 → 21 entries (removed `ComboBox.keyPressEvent`,
`BaseFlyout.keyPressEvent`, `BaseFlyout._navigate_focusable`, `ContextMenu.keyPressEvent`,
`CalendarWidget.keyPressEvent`, `_handle_day_key`, `_handle_index_key`, `MenuStrip.keyPressEvent`);
`tests/value_controls_allowlist.py` `ALLOWLIST` 4 → 3 (removed `ComboBox`). `docs/dev/AST_GUARDS.md`
regenerated. No legacy manager/section seam classes were deleted (L2c).

## 23. L2b3 base-layer composites, value controls and text migrations (2026-12-30)

Base-layer lists, tab strips, title bar, value controls and text surfaces now declare canonical
regions/controls and class capabilities; their widget arrow handlers are gone. Legacy section classes
stay until L2c; a legacy section still owns the page around migrated widgets because a base region
edge declared `yield` falls through to native delivery/legacy dispatch.

| Surface / widget | Canonical declaration | Behaviour preserved / tests |
| --- | --- | --- |
| `TextListWidget` | Base `rows` region over one control with `ACTIVATION` + `PAGE_SCROLL` + `CARET`: Up/Down and Shift-extend move the current row, PageUp/Down move a visible page, Home/End move to the ends (reading Shift from the active key modifiers), Return/Space activate the current row; Up at first/Down at last yield to the parent. Ctrl+A/Escape stay a non-arrow key path. `keyPressEvent` arrow map removed. | Selection/marquee/Ctrl+Shift behavior, parent edge yield, Home/End/Page page sizing, currentRowChanged activation. `test_text_list_widget.py`, `test_text_list_widget_selection.py`, new canonical test. |
| `ListPanel` | Base surface with a `panel` region (panel control `ACTIVATION` + `CARET` + `PAGE_SCROLL`) and a `rows` region of materialised focusable row controls (`ACTIVATION` + `PAGE_SCROLL`, page-scroll callbacks). Row walking/focus, Home/End/PageUp/Down and activation go through the canonical controls; `_handle_row_key`/`keyPressEvent` and the row keypress event filter branch are removed; focus tracking + marquee filter stay. | Panel-focused walk from current row, row activation via click path, no-focusable-row ignore, drag/marquee, virtualization. `test_keyboard_containers.py`, `test_list_panel*.py`, new canonical test. |
| `TopTabBar` | Base surface with a `tab-bar` region (bar control `ACTIVATION` + `CARET` cursor hook) and a `tabs` region over the tab buttons with `CARET`; Left/Right/Home/End move the focus cursor without activating, Return/Space activate, Delete/Backspace close stays the non-arrow `_handle_tab_action_key`; painted tabs keep the single bar control. | Cursor movement without selection, activation keys, Delete/Backspace close, painted ring modality, accessible description. `test_keyboard_containers.py`, `test_top_tab*.py`, new canonical test. |
| `AdaptiveTabStrip` / `_AdaptiveTabBar` | Strip base surface with `tabs` (bar control `ACTIVATION` + `CARET`; Left/Right wrap inside, `edges={"left": "add", "right": "add"}`) and `add` (add button `CARET`; Left/Up returns to the bar and selects the current tab, Right/Down emits `navigateOutRequested(1)`) regions; the add-button key branch in `AdaptiveTabStrip.eventFilter` and `_AdaptiveTabBar.keyPressEvent` arrows are removed. | Tabs move-focus cursor, add-button handoff as an explicit region edge, close keys/Escape drag cancel stay. `test_adaptive_tab*.py`, new canonical test. |
| `CustomTitleBar` | Base `rows` region over visible enabled StrongFocus title-bar buttons (`ACTIVATION` via `click()`), horizontal edges yield at the cluster end; the app/window `eventFilter` Left/Right branch is removed while drag/resize/window-state branches stay. | Focus between window controls, cluster-edge yield, drag/window handling. `test_custom_title_bar*.py`, `test_title_bar*.py`, new canonical test. |
| `Slider` | Class capability `VALUE_EDIT`; base surface `rows` region with all edges `yield`; manager-owned Enter/Escape/arrow edit state calls `beginEdit`/`commitEdit`/`revertEdit`/`adjust(direction)`; `keyPressEvent` keeps only non-arrow Enter/Escape/WASD and idle arrows never adjust. `is_editing()` remains the public state accessor. | Value-edit contract (Enter edit, arrows/WASD adjust, Enter commit, Esc revert), idle arrows navigate, flyout edit path, render affordance. `test_slider_edit_mode.py`, `test_value_control_edit_contract.py`, new canonical test. |
| `SpinBox` / `DoubleSpinBox` / `Stepper` / `TimeLineEdit` | `CustomLineEdit` declares `CARET`; SpinBox (and subclasses via MRO merge) and TimeLineEdit declare `IDLE_ARROWS` with exact keys PageUp/PageDown and `handle_idle_key` stepping; base surface `rows` region edges yield; PageUp/PageDown keep the typed-field key path for direct calls. Step gutter keyboard target keeps the legacy `nav_sub_targets()`/`nav_sub_target_handles_key()` bridge until L2c. | Caret boundary yield, PageUp/PageDown stepping, step-gutter entry/stepping, direct keyPress parity. `test_value_control_edit_contract.py`, `test_step_gutter*.py`, `test_stepper.py`, `test_time_line_edit.py`, new canonical test. |
| `InstancesCounterButton` | Class capabilities `ACTIVATION` + `CARET`: Space/Return activate (`activate` → `addClicked`, auto-repeat suppressed), Up `CARET` adds, Down `CARET` removes when allowed; Plus/Minus stay non-arrow keyPress keys. | Add/remove keys, auto-repeat suppression, disabled remove gate. `test_keyboard.py`, new canonical test. |
| `CustomLineEdit` / `Text` / `TextCanvasCore` | `CARET` capability for editable leaves: `navigation_caret_command` moves the painted caret/selection (LineEdit yields at the Left/Right boundary and when the gutter is active), `Text` moves plain selectable selection, `TextCanvasCore` moves the cursor only while editing (read-only/document returns False → yields); `keyPressEvent` keeps Copy/Paste/Cut/Undo/SelectAll and typing/non-arrow keys. ShortcutOverride claims the caret keys through a class-level key set. | Cursor/selection/Shift behavior, caret boundary yield, copy/undo shortcuts, read-only typing gate, weakref lifetime. `test_custom_line_edit.py`, `test_text*.py`, new canonical test. |
| `HelpDocumentBodyCore` | Base `terminal` region with a `PAGE_SCROLL` control; `navigation_page_scroll` scrolls the parent scroll area page-up/page-down/home/end; Up/Down stay layer walk; Ctrl+A/Copy stay non-arrow keyPress. | Direct document select/copy/scroll happy path, scroll-pane debug trace, cursor policy. `test_help_document_view.py`, `test_text_cursor_policy.py`, new canonical test. |
| `TimelineWidget` | Class capability `IDLE_ARROWS` with exact keys Left/Right/Home/End and `handle_idle_key` seeking (Shift = ten frames), base surface `rows` region edges yield; Space/Delete/Backspace/Plus/Minus stay non-arrow keyPress actions with the ShortcutOverride claim. | Arrows/Home/End/shift seek, PageUp/Down (non-arrow keyPress), Space/Delete/Backspace/Plus/Minus, click-realign, ShortcutOverride. `test_keyboard.py`, `test_timeline*.py`, new canonical test. |

Canonical dispatch extensions added in L2b3 (generic): class capability declarations merge along the
widget MRO (so `SpinBox` inherits `CustomLineEdit`'s `CARET` and adds `IDLE_ARROWS`); an explicit
control may be a programmatically focused `ClickFocus` leaf; base surfaces compose by choosing the
base node that actually locates the focused control; a `NavigationNode.owner` is held by weakref so
base surfaces do not pin widget wrappers across GC; a base region edge policy `yield` returns the key
to native/legacy delivery. The narrow legacy canonical trial-dispatch for unmigrated value controls
was removed; legacy section trial-dispatch remains only for the legacy section adapter until L2c.

Allowlist shrink: `ARROW_OWNERS_ALLOWLIST` 21 → 2 entries (only the single manager owner and the
legacy step-gutter `StepButtonsMixin.nav_sub_target_handles_key` bridge remain);
`tests/value_controls_allowlist.py` keeps its existing entries (the classes still expose the public
`is_editing()` API and the typed-field registries still drive the value-edit contract tests; no
entry was added). `docs/dev/AST_GUARDS.md` regenerated. No legacy manager/section seam classes were
deleted (L2c).

## 24. L2b4 spatial edge routing and declared Escape actions (2026-12-30)

Enabler for declaration-only host surfaces: a region `edges` target `id` now lands on the
spatially nearest valid control in the target region rather than its first control, and
`NavigationControl.on_escape` gives a base-layer leaf a generic declared Escape action. Both are
host-agnostic (no widget key map, no capability enum change, no per-host names). The spatial
selection, callable-row recomputation, fallback and Escape precedence contracts are specified in
§21.4 and covered by `tests/test_navigation_spatial_regions.py`; all existing canonical tests stay
unchanged.
