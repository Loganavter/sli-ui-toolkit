# Surface system — canonical in-window transient surfaces

`src/sli_ui_toolkit/ui/surfaces/` is the single in-app surface primitive.
Every transient in-window surface (flyouts, menus, dropdowns, future toasts
and tooltips) is a `Surface` on one substrate, resolved through one
`SurfaceManager` and painted/focused by one per-window `SurfaceHost`.

## Model

- **`Surface`** (`ui/surfaces/surface.py`) — a `Qt.WindowType.Widget` child
  with `WA_TranslucentBackground`, single shadow/rounded-panel paint path,
  canonical placement (`show_at` / `show_aligned` / `reposition`),
  focus save/restore, fade, and hit-testing contract (`contains_global`,
  `anchor_contains_global`, `trigger_widgets`, `restore_focus_on_hide`).
  Subclasses declare a data-only `surface_policy` class attribute or call
  `set_surface_policy()`; content is added to `content_layout`/`container`
  (plus `add_widget`).
- **`SurfaceManager`** (`ui/surfaces/manager.py`) — singleton owning
  window-scoped host resolution (`host_for`), registration and z-order
  (`ensure_overlay_stacking` with layer + registration-order tie-break),
  the single app-wide event filter (outside press, wheel, deactivate, anchor
  move, Escape), show policy, link families, deferred show sequencing and
  `close_all`/`close_if_outside`/`show`/`hide`/`reposition`. Canonical
  `show(surface, anchor=..., policy=...)`, `hide`, `reposition`, `link`,
  `close_all(window=..., passive=...)`, `close_if_outside`.
- **`SurfaceHost`** (`ui/surfaces/host.py`) — one per top-level window
  (`manager.host_for(window)`; shared by every surface in that window). Owns
  the overlay-layer binding (`attach_surface`/`ensure_overlay_parent` reuse
  `ui/in_window_surface.py` and the host `overlay_resolver` hook with the
  same-window guard), the canonical shadow/rounded-clip/fade/focus-ring
  paint path (`paint_surface`), overlay delegation (`anchor_rect`,
  `available_rect`, `clamp_rect`, `contains_global`), one focus-guard event
  filter (`install_focus_guard` / `focus_guard_filter`), the single focus
  save/restore + navigation-section bridge (`grab_focus`,
  `restore_focus_policies`, `register_nav_section`,
  `unregister_nav_section`), and one deferred-key scheduler
  (`schedule_once`) used for anchor snapshots/repositions.
- **`SurfacePolicy`** (`ui/surfaces/policy.py`) — frozen dataclass:
  `kind` (`SurfaceKind`: flyout/menu/dropdown/options/toast/tooltip/overlay/
  modal_veil), `layer` (int, 0 = base), `coexist`, `pinned`, `modal`,
  `passthrough`, `dismiss_on` (frozenset of `DismissTrigger`:
  outside_press/wheel/escape/anchor_move/deactivate/anchor_press), `focus`
  (`SurfaceFocus`: restore_anchor/none/grab_first), `animation`,
  `close_on_anchor_move`, `wait_for_close_before_show`. `SurfacePolicyDefaults
  .for_kind(kind)` supplies kind defaults. Policy carries no widget state and
  no behaviour methods beyond small pure helpers (`allows`,
  `allows_passive`, `allows_anchor_move`, `allows_anchor_press`).
- **`SurfaceAnchor`** / **`SurfacePlacement`** (`ui/surfaces/anchor.py`) —
  frozen anchor data: `widget`, `global_pos`, `rect_override`,
  `size_override` and named-point placement (`anchor_point`, `flyout_point`,
  `position`, `offset`, `margin`, `allow_resize`). Placement reuses
  `geometry.aligned_flyout_rect` / `in_window_surface.place_surface_rect` —
  no second clamp/alignment implementation.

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

## Compatibility adapter boundary

- **`FlyoutManager`** (`ui/managers/flyout_manager.py`) is a proxy singleton
  over `SurfaceManager.get_instance()`. Public API (`get_instance`,
  `set_show_policy`/`show_policy`, `set_layer_stack`/`layer_stack`,
  `link`/`unlink`/`linked_children`, `register_flyout`/`unregister_flyout`,
  `request_show`/`request_hide`, `ensure_overlay_stacking`, `close_all`,
  `close_if_outside`, `is_flyout_active`, `get_active_flyout`, `eventFilter`)
  and legacy attribute access forward to the canonical manager, so existing
  call sites and tests keep working.
- **`GroupShowPolicy` / `ExclusiveShowPolicy` / `ChainShowPolicy` /
  `CallableShowPolicy`** (`ui/managers/flyout_policy.py`) and
  **`LayerStack`** (`ui/managers/layer_stack.py`) remain the legacy adapter
  inputs to the manager: a surface with `coexist=True` in its canonical
  policy is skipped by default exclusive dismissal; legacy `flyout_group`
  assignments still map through the layer stack (registration-order
  tie-break preserved).
- `BaseFlyout(attach_overlay=False)` is kept because `ContextMenu` popup mode
  still needs it and frozen tests pin it; public deletion is deferred to the
  popup-removal wave.

## Removed in this wave

- **`gpu_fill` QRhi paint path** (`FlyoutGpuFillWidget`,
  `ui/widgets/composite/gpu_fill/`, `BaseFlyout(gpu_fill=..., gpu_fill_api=...)`,
  the style paint branch, shader files, px-scaling allowlist/baseline entries,
  `tests/test_gpu_fill_qrhi.py`). It had zero toolkit and zero known host
  callers and was documented as an opaque plate incompatible with translucent
  surfaces/popup compositing. Canonical painter coverage lives in
  `tests/test_surface_canonical.py`.

## Legacy knobs kept for S3/S4 (with reasons)

| Knob / path | Why it stays in this wave |
|---|---|
| `ContextMenu(surface="popup")`, `context_menu_surface` config, `popup_surface.py`, `context_menu/popup.py` | documented real host user (Improve-ImgSLI `ContextMenuManager`), BlinkTable host grep uses `context_menu_surface="popup"`; needs S3/S4 live verification before removal |
| `BaseFlyout(attach_overlay=False)` | popup `ContextMenu` still needs a non-overlay top-level parent; frozen parity tests pass it |
| `LayerStack`, `set_layer_stack`, `assign_group`, `flyout_group` tags | BlinkTable uses `assign_group`/`set_layer_stack`; default layer mapping preserves context_menu ordering |
| `GroupShowPolicy`, `set_show_policy`, `FlyoutManager.link` | BlinkTable uses `GroupShowPolicy`/`set_show_policy`; docs + tests pin coexistence/link cascades |
| `set_background_brush` / `set_border_color` / `set_shadow_color` | documented host gradient/texture styling and `test_flyout_surface_style.py` |
| `AnchoredFlyoutAutoHide`, `DelayedActionTimer`, `DecisionJournal` | timer/auto-hide service still used by `IconActionFlyout`/`IndexedToggleFlyout`; `DelayedActionTimer` cleanup deferred to S3 |
| `SnapshotAlphaOverlay` / `render_widget_snapshot` | RVE uses it (tile_deck) per supervisor host grep; S3 folds/removes only after host migration |
| `ToastManager`, `PathTooltip`/`install_application_tooltips`, `TopLevelInWindowOverlay`/`DragDropOverlay`/`ChoiceOverlay` | BlinkTable/RVE host consumers; S3 migrates them onto canonical kinds and deletes parallel managers/filters |
| `resolve_overlay_layer` / `configure_toolkit(overlay_resolver=...)` | host injection point; `SurfaceManager.host_for` / `attach_surface` consume it through `in_window_surface.attach_in_window_widget` |

## Tests

- Canonical core: `tests/test_surface_canonical.py` (host-per-window,
  placement/z-order/layer tie-break, outside-press/Escape dismissal, focus
  save/restore, fade/shadow/clip canonical paint path, policy data,
  coexist/dismiss_on/passthrough, link family, FlyoutManager adapter parity,
  gpu_fill absence + canonical painter regression).
- Frozen parity oracle (unchanged assertions): all `tests/test_flyout_*.py`,
  `test_manager_lifecycle.py`, `test_overlay_hover_anchor.py`,
  `test_custom_title_bar_hide_active_flyouts.py`,
  `test_rounded_aa_contract.py`, `test_token_overrides_families.py`, plus
  context/combo/simple-options/tooltip/toast/in-window-overlay suites.
