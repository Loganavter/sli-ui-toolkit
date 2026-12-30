# Surface system — canonical in-window transient surfaces

`src/sli_ui_toolkit/ui/surfaces/` is the single in-app surface primitive.
Every transient in-window surface (flyouts, menus, dropdowns, toasts, tooltips,
generic overlays and modal in-window veils) is a `Surface` on one substrate,
resolved through one `SurfaceManager` and painted/focused by one per-window
`SurfaceHost`.

## Model

- **`Surface`** (`ui/surfaces/surface.py`) — one `Qt.WindowType.Widget` +
  `WA_TranslucentBackground` substrate (boolean chrome-free kinds inherit the
  same substrate with `SURFACE_CHROME = False`), single shadow/rounded-panel/
  focus-ring paint path (`SurfaceHost.paint_surface`), canonical placement
  (`show_at` / `show_aligned` / `reposition`, including cursor placement with
  flip), focus save/restore or self-grab (`SurfaceFocus`), fade, and
  hit-testing contract (`contains_global`, `anchor_contains_global`,
  `trigger_widgets`, `restore_focus_on_hide`). Subclasses declare a data-only
  `surface_policy` class attribute or call `set_surface_policy()`; content is
  added to `content_layout`/`container` (plus `add_widget`) for chrome kinds.
  `request_dismiss()` is the manager-facing dismissal hook; `handle_escape()`
  and the navigation-layer bridge delegate to it.
- **`SurfaceManager`** (`ui/surfaces/manager.py`) — singleton owning
  window-scoped host resolution (`host_for`), registration and z-order
  (`ensure_overlay_stacking` with layer + registration-order tie-break),
  the single app-wide event filter (outside press, wheel, deactivate, anchor
  move, Escape, geometry notifications), show policy, link families, deferred
  show sequencing and `close_all`/`close_if_outside`/`show`/`hide`/`reposition`.
  It also owns canonical surface stacks (`register_surface_stack`,
  `layout_surface_stack`, `schedule_surface_stack` over the host scheduler) for
  toast placement and resize-triggered deferred reposition. Canonical
  `show(surface, anchor=..., policy=...)`, `hide`, `reposition`, `link`,
  `close_all(window=..., passive=...)`, `close_if_outside`.
- **`SurfaceHost`** (`ui/surfaces/host.py`) — one per top-level window
  (`manager.host_for(window)`; shared by every surface in that window). Owns
  the overlay-layer binding (`attach_surface`/`ensure_overlay_parent` reuse
  `ui/in_window_surface.py` and the host `overlay_resolver` hook with the
  same-window guard), the canonical shadow/rounded-clip/fade/focus-ring
  paint path (`paint_surface`, with kind border tokens and a custom content
  hook for painted overlays), overlay delegation (`anchor_rect`,
  `available_rect`, `clamp_rect`, `place_cursor_rect`, `contains_global`), one
  focus-guard event filter (`install_focus_guard` / `focus_guard_filter`), the
  single focus save/restore + navigation-section bridge (`grab_focus`,
  `restore_focus_policies`, `register_nav_section`,
  `unregister_nav_section`), and one deferred-key scheduler
  (`schedule_once`) used for anchor snapshots and stack repositions.
- **`SurfacePolicy`** (`ui/surfaces/policy.py`) — frozen dataclass:
  `kind` (`SurfaceKind`: flyout/menu/dropdown/options/toast/tooltip/overlay/
  modal_veil), `layer` (int, 0 = base), `coexist`, `pinned`, `modal`,
  `passthrough`, `dismiss_on` (frozenset of `DismissTrigger`:
  outside_press/wheel/escape/anchor_move/deactivate/anchor_press/
  background_press/click/timer), `focus` (`SurfaceFocus`: restore_anchor/none/
  grab_first/grab_self), `animation`, `close_on_anchor_move`,
  `wait_for_close_before_show`. `SurfacePolicyDefaults.for_kind(kind)`
  supplies kind defaults: overlay/modal_veil layer 2, modal, self-grab,
  escape/background/deactivate dismissal; toast layer 3, coexist, focus none,
  click/timer dismissal; tooltip layer 4, coexist, passthrough, focus none, no
  dismissal; menu layer 1. Policy carries no widget state and no behaviour
  methods beyond small pure helpers (`allows`, `allows_passive`,
  `allows_anchor_move`, `allows_anchor_press`).
- **`SurfaceAnchor`** / **`SurfacePlacement`** (`ui/surfaces/anchor.py`) —
  frozen anchor data: `widget`, `global_pos`, `rect_override`,
  `size_override` and named-point placement (`anchor_point`, `flyout_point`,
  `position`, `offset`, `margin`, `allow_resize`, plus cursor placement
  `cursor_offset`/`flip`/`plate_inset`). Placement reuses
  `geometry.aligned_flyout_rect` / `geometry.cursor_surface_rect` /
  `in_window_surface.place_surface_rect` — no second clamp/alignment
  implementation.

Key rule: a `Surface` does not install its own app-wide event filter,
z-order stack, clamping formula, fade controller, focus guard or rounded
panel painter. Those live once in `SurfaceManager` / `SurfaceHost`.

## Shipped flyout family

`BaseFlyout` (`ui/widgets/composite/base_flyout/widget.py`) is a thin
`Surface` subclass adding only the content-builder mixin (`builder.py`).
Arrow/Escape/Tab navigation is the canonical surface navigation layer declared
by `Surface`/`SurfaceHost` (see `docs/dev/NAVIGATION.md` §22); the old
`keyPressEvent` key map and 2D walk are gone. The rest of `base_flyout/` is
compatibility re-export shims over `ui/surfaces/` (`geometry.py`,
`animation.py`, `placement.py`, `lifecycle.py`, `style.py`, `contract.py`,
`debug.py`).

Policy declarations on shipped subclasses:

- `ContextMenu` — `kind=menu`, `layer=1` (in-window; popup mode remains its
  own `attach_overlay=False` escape hatch for now).
- `SimpleOptionsFlyout` — `kind=dropdown`, `layer=0`.
- `IconActionFlyout`, `IndexedToggleFlyout` — `kind=flyout`, `layer=0`.
- `_DropdownOverlay` (ComboBox) — `kind=dropdown`, `layer=0`.
- `ToastNotification` — `kind=toast`, `layer=3`, no chrome/panel shadow,
  `toast.border` panel token; click dismissal reads the policy `CLICK` trigger.
- `_TooltipBubble` — `kind=tooltip`, `layer=4`, passthrough, `tooltip.border`
  token, canonical shadow/rounded paint and cursor placement/flip.
- `TopLevelInWindowOverlay` — `kind=overlay`, `layer=2`, modal, self-grab,
  policy-built escape/background/deactivate dismissal; `DragDropOverlay`
  overrides to passthrough/non-modal/no-dismiss with painted overlay content.

## Migrated in this wave (S3)

- **Overlays** — `TopLevelInWindowOverlay` (and `ChoiceOverlay`) are now
  `Surface` subclasses (chrome/panel false, full-parent geometry). Attach,
  stacking, Escape/background/deactivate dismissal (still deferred through the
  manager's `singleShot(0)` deactivate path), focus self-grab and navigation
  layers come from the canonical core; `add_widget`/`OverlaySlot`/
  `OverlayItem`/`dismissed`/`show_overlay`/`close_on_*` and
  `findChildren(TopLevelInWindowOverlay)` compatibility are unchanged.
  Slot clamp uses `SurfaceHost.clamp_rect(..., allow_resize=True)`; parent
  resize notifications come from `SurfaceManager`. `DragDropOverlay` is a
  passthrough `Surface` (`WA_TransparentForMouseEvents`, no focus, no
  dismissal) painting its two-zone content through `SurfaceHost`.
- **Toasts** — `ToastNotification` is a chrome-free `Surface` painted by the
  canonical host (`toast.border`); `ToastManager` no longer installs parent/
  anchor event filters, calls `raise_()` or runs its own geometry stack/
  `QTimer.singleShot` reposition. It keeps the public id registry, width
  formula, `spacing`, `set_anchor`, actions/progress/duration timer and
  `WA_DeleteOnClose` cleanup; `SurfaceManager` owns stack placement
  (`layout_surface_stack`), z-order and deferred reposition via
  `SurfaceHost.schedule_once`.
  `SurfaceManager.register_surface_stack(..., alignment_getter=...)` supplies
  canonical stack alignment data resolved on every layout: `"anchor"` (default)
  places surfaces at `anchor_point + spacing` (preserving the historical
  offset-from-anchor behavior) and `"center"` centres each visible surface
  horizontally in the parent window (`max(0, (parent.width() - w) // 2)`) and
  centres the whole vertical stack block
  (`top = (parent.height() - (sum(heights) + spacing * (n - 1))) // 2`),
  preserving registration order and spacing. Unknown values fall back to
  `"anchor"`; both modes run through `layout_surface_stack`,
  `schedule_surface_stack` and geometry notifications, invoke
  `ensure_overlay_stacking` and skip invalid/hidden surfaces.
  `ToastManager(parent_window, image_label=None, *, alignment="anchor")` passes
  its `stack_alignment` property (read/write; setter triggers immediate layout
  plus deferred schedule) through that getter, so `set_anchor`, `show_toast`,
  `update_toast` and host resizes all use the chosen alignment automatically.
  Hosts such as RVE that centre their toast stack can construct with
  `alignment="center"` and drop a manual `_position_toasts` override (host
  adoption lives outside the toolkit).
- **Tooltips** — `_TooltipBubble` is a passthrough `Surface` (`kind=tooltip`,
  no focus, no outside/Escape dismissal) with one canonical host paint and
  cursor placement/flip (`SurfaceHost.place_cursor_rect` /
  `geometry.cursor_surface_rect`). `PathTooltip` preserves text resolution
  (plain/HTML width cap, fractional metrics, provisional height sync), cursor
  offset (`SLI_TOOLTIP_OFFSET`), per-point `tooltip_at`, hover delay,
  move-hide threshold, the host leave/resize hide filter and the approved
  application `QEvent.ToolTip` interceptor (`install_application_tooltips`).
- **Removed dead knobs / duplication** — unexported zero-caller
  `install_custom_tooltip`, tooltip's own paint/placement/substrate code and
  legacy hide timer/session hand-over machinery; toast's manual
  paint/mouse-dismiss and manager filters; overlay's own app/parent/window
  filters, clamp and navigation-layer implementation.

## Compatibility adapter boundary (host-used APIs kept for S4)

Supervisor host grep found real host consumers, so these stay behavior-
identical until the S4 host migration:

| Kept API / knob | Host evidence / reason |
|---|---|
| `GroupShowPolicy` / `ExclusiveShowPolicy` / `ChainShowPolicy` / `CallableShowPolicy`, `set_show_policy` | BlinkTable uses `GroupShowPolicy`/`set_show_policy` |
| `LayerStack`, `set_layer_stack`, `assign_group`, `flyout_group` tags | BlinkTable uses `assign_group`/`set_layer_stack`; default layer mapping preserves context-menu ordering |
| `ContextMenu` popup mode, `context_menu_surface="popup"`, `popup_surface.py` API (`configure_popup_widget`, `bind_popup_transient_parent`, `popup_contains_global`, warning and placement helpers) | BlinkTable uses `context_menu_surface="popup"`; documented host popup use; S4 live migration |
| `BaseFlyout(attach_overlay=False)` | popup `ContextMenu` still needs a non-overlay top-level parent; frozen parity tests pin it |
| `FlyoutManager.link`, `AnchoredFlyoutAutoHide`, `DelayedActionTimer`, `DecisionJournal` | BlinkTable uses `DelayedActionTimer`; `link`/auto-hide/decision journal remain host-facing timer/link API |
| `set_background_brush` / `set_border_color` / `set_shadow_color` | documented host gradient/texture styling and `test_flyout_surface_style.py` |
| `SnapshotAlphaOverlay` / `render_widget_snapshot` | RVE uses it (`tile_deck`) |
| `ToastManager` / `ToastNotification` / `ToastAction` / `ToastProgressBar` | BlinkTable uses `ToastManager`; now canonical-kind adapters |
| `PathTooltip` / `install_application_tooltips` / `set_tooltip_offset` / `tooltip_offset` | BlinkTable + RVE use `install_application_tooltips`; offset API is public |
| `TopLevelInWindowOverlay` / `DragDropOverlay` / `ChoiceOverlay` | BlinkTable uses `TopLevelInWindowOverlay` (layout dump `findChildren`); `ChoiceOverlay` is deprecated but still pinned by tests/deprecation registry |
| `resolve_overlay_layer` / `configure_toolkit(overlay_resolver=...)` | host injection point consumed through `SurfaceManager.attach_surface` |
| `set_application_tooltips_enabled` / `application_tooltips_enabled` / `defer_hide_tooltip`, `SESSION_IDLE_MS` | documented public API / deprecated alias kept because host caller absence could not be proven offline |

`FlyoutManager` (`ui/managers/flyout_manager.py`) remains a proxy singleton
over `SurfaceManager.get_instance()`. Existing call sites and tests keep
working through the legacy attribute/API surface.

## Guards

New AST checkers in `src/sli_ui_toolkit/gates/rules.py` reject a new parallel
substrate outside `ui/surfaces/`: `Qt.WindowType.Popup` /
`configure_popup_widget` outside `ui/popup_surface.py`,
`Qt.WindowType.Widget` + `WA_TranslucentBackground` outside the surface core
(or `popup_surface.py`), and app/window-wide `installEventFilter` in separate
transient-surface modules. `tests/test_surface_substrates_guard.py` proves
synthetic red/green shapes, scans the toolkit source and enforces shrink-only
allowlists for the approved legacy popup-menu caller and the existing
app/window-wide filters outside `ui/surfaces/` (approved application tooltip
interceptor, marquee gesture state, combobox dropdown routing, inspector/nav/
font/drag-drop/hover/editable-text/title-bar/frameless infrastructure).

## Tests

- Canonical core: `tests/test_surface_canonical.py` (host-per-window,
  placement/z-order/layer tie-break, outside-press/Escape dismissal, focus
  save/restore, fade/shadow/clip canonical paint path, policy data,
  coexist/dismiss_on/passthrough, link family, FlyoutManager adapter parity,
  gpu_fill absence + canonical painter regression).
- Remaining canonical kinds: `tests/test_surface_remaining.py` (overlay slot/
  escape/background/deferred-deactivate/parent-resize, DragDrop passthrough
  paint, ToastManager stacking/anchor-resize/click/duration/action/progress,
  tooltip canonical passthrough/paint/hover-delay/move-hide).
- Guards: `tests/test_surface_substrates_guard.py`.
- Frozen parity oracle (unchanged assertions): all `tests/test_flyout_*.py`,
  `test_manager_lifecycle.py`, `test_overlay_hover_anchor.py`,
  `test_custom_title_bar_hide_active_flyouts.py`,
  `test_rounded_aa_contract.py`, `test_token_overrides_families.py`, plus
  context/combo/simple-options/tooltip/toast/in-window-overlay suites.
