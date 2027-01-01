## Unreleased

- **Changed (navigation widget authority cleanup, TK2):** finished the canonical interaction-model migration by deleting the legacy overloaded capability aliases from `ControlCapability`, dispatch, devtools and tests; widgets now declare only the explicit split capabilities (`TEXT_CARET`, `SELECTION_CURSOR`, `DRILL_IN`, `DECLARED_KEYS`, `VALUE_EDIT`, `ACTIVATION`, `PAGE_SCROLL`). `DECLARED_KEYS` Up/Down commands require an explicit `allow_up_down=True` declaration and a reason-pinned guard allowlist (`InstancesCounterButton` only). Removed every widget `showEvent` self-declared base surface; hosts declare one base surface per window/root and widgets are discovered inside it. Removed widget-level key/focus duplicates: `Slider` keeps only local value-edit hooks and focus loss cancels through `NavigationManager.cancel_value_edit`; `CustomLineEdit` Return routes through canonical `ACTIVATION` (`activate()`) and its deferred focus clear is gone; `ComboBox` activation/Escape route through its combo layer; `TextListWidget` uses `SelectionPolicy` with local Escape clearing; `SpinBox`/`Stepper`/`TimeLineEdit` lose widget PageUp/PageDown key maps and declare explicit declared keys; tab bars lose widget activation maps and route local drag cancel through a canonical `navigation_escape()` hook; `ContextMenu` type-ahead stays text-only and the duplicate row-walk helpers are deleted; `MessageDialog`/`TextInputDialog` drop raw key handlers for canonical popup layers; the inspector's non-navigation shortcut keys move onto the single manager filter through `add_key_observer`; outside-click focus clearing routes through `NavigationManager.clear_navigation_focus`; programmatic widget focus transitions use `NavigationManager.set_navigation_focus`. Added `tests/test_nav_key_authority_guard.py` (Escape/app-filter/base-surface/legacy-alias/Up-Down-allowlist guards with red/green selftests), extended `tests/test_nav_arrow_owner_guard.py` and `tests/test_surface_substrates_guard.py`, and added the `nav-key-authority` gate rule in `gates/rules.py` (passive app-filter allowlists shrink-only). Updated devtools classification, `docs/dev/NAVIGATION.md`, `docs/dev/AST_GUARDS.md` and mechanism-shaped widget tests to declare host/base test regions; strict-band geometry and interaction-authority oracles unchanged.

- **Changed (navigation interaction authority, TK1):** `NavigationManager` is now the sole app-wide key/Escape/focus authority; `SelectionPolicy` and `AttachmentPolicy` are exported from `sli_ui_toolkit.ui.managers` and `sli_ui_toolkit.managers` (`__all__`). Deleted `SurfaceManager`'s app-wide `KeyPress` Escape branch and `_handle_escape_event`, `SurfaceHost.install_focus_guard`/`focus_guard_filter` and its duplicate `setFocus` grants in `restore_focus_policies`/`unregister_nav_section`, `NavigationManager._restore_surface_opener_on_hide`, and `auto_preview`'s FocusIn/MouseButtonPress/FocusOut lifecycle wiring (it remains a passive pointer hover hint with no focus/key ownership, without the invalid `toggle=` kwarg). `SurfaceHost.restore_focus_policies` restores weakened ancestor policies only; `NavigationManager.set_navigation_focus` is the single programmatic focus-grant entry point and canonical layer pop/`restore_focus_after_node_removed` is the single focus-return path. `InspectorController` clears selection through a declared canonical base `NavSurface.on_escape` instead of an app-wide Escape branch. Escape precedence is local-mode first (`VALUE_EDIT` revert, `SelectionPolicy` clear, painted sub-target cancel consume Escape without popping the layer), then transient layer pop, then control/region/surface `on_escape`, then yield. Added first-class capabilities `TEXT_CARET`, `SELECTION_CURSOR`, `DRILL_IN`, `DECLARED_KEYS` (split from the old overloaded caret/arrow semantics; the dead no-capture marker removed), `SelectionPolicy` (current/anchor/selected, at-edge `yield`/`consume`, `moves_focus=False`), `AttachmentPolicy` (anchor/side/enter_from/exit_to_anchor/key_authority shared|own/enter_policy optional|auto|none/on_enter) on `NavigationNode`/`NavSurface`, and distinct semantic region edges `enter`, `restore_opener`, `pop`/`opener`. TK2 migrated every widget declaration and deleted the legacy aliases. New `tests/test_nav_interaction_authority.py` covers real `BaseFlyout` + editing `Slider` Escape (revert edit, keep flyout open, second Escape closes/restores opener), SurfaceManager non-consumption, local selection Escape/policy cursor, attached continuation shared-band enter/exit/optional gate, semantic edges and declared-key/DRILL_IN dispatch; mechanism-shaped contract updates in `test_navigation_canonical.py`, `test_navigation_widgets_canonical.py`, `test_inspector_controller.py`, `test_flyout_focus_restore.py`, `test_flyout_focus_restore_guard.py`, `test_flyout_host_neutrality.py`, `test_surface_canonical.py` and `gates_self_baseline.json`. Strict-band `NavSnapshot`/`select_target`/`scope_entry` and click-origin geometry unchanged.

- **Fixed:** a free click inside a declared scroll-scope viewport now realigns within that scope on the first arrow. `ClickRealignCoordinator.realign_to_last_click` resolves the innermost `NavScope` whose visible viewport rect contains the click point (smallest viewport area, ties by declaration order then scope id) when no declared control contains the point, and passes that scope to `select_target` and `scope_entry`. Strict perpendicular-band eligibility/ranking is unchanged; a point outside every scope or with no in-band scoped target still consumes the key with no focus move (`free_consume`). Test: `tests/test_nav_canonical_runtime.py` (free clicks on gap/blank points inside a scrolled scope with Down/Right, no-in-band free consume, declared-control scope and boundary entry).

- **Added (canonical surface API, TK3):** public host-facing `NavSurface(root, regions, kind="base", opener=None, on_escape=None, scroll_containers=())` and `NavRegion(id, owner, rows, layout="rows", scope="visible", edges=..., capabilities=..., on_activate=..., on_caret=..., on_escape=...)` declarations in `ui/managers/nav_surface.py`, exported through `sli_ui_toolkit.ui.managers` and `sli_ui_toolkit.managers` (additive re-exports only in `ui/managers/__init__.py` and `managers.py`, approved by supervisor). `NavigationManager.declare_surface`/`push_layer` accept a `NavSurface` (plus documented `declare_nav_surface`/`push_nav_surface` entry points) while the existing `declare_surface(host, [NavigationRegion...], kind=...)` path is unchanged; `NavigationRegion` gained optional canonical fields (`owner`, `scope`, capabilities/callbacks, `list` layout) with defaults preserving old behavior. The toolkit infers geometry-derived up/down/left/right edges across active regions through the single strict `select_target` snapshot (explicit region `edges` remain semantic overrides only), suppresses underlying visible regions while a non-empty `overlay_scoop`/`overlay`/`modal` region is live (arrows and click-origin use the same occluded snapshot), excludes declared scroll containers from focus/group rows and publishes them as scroll scopes entered via `scope_entry` + ensure-visible, promotes CSD title-bar `min`/`max`/`close` role controls (`titlebarRole`) to keyboard-capable by default, resolves wrapper-container focusable leaves through `controls_for_container`, exposes `claim_widget`/`widget_owner_node`/`widget_region_id`/`NavClaim` ownership queries (with `NavigationManager` methods) plus `focus_first_child`, and owns canonical surface Escape (`on_escape`, region/control precedence) and opener focus return on layer pop/hide/destroy. New `tests/test_nav_surface_api.py` (16 tests: geometry edges and strict band, region overrides consume/yield/region-id, overlay scoop for arrows and click-origin, scroll exclusion/scope_entry, title-bar roles and wrapper leaves, surface Escape/opener restore, claim precedence across base/child/transient layers, region callbacks/capabilities, layer push/pop and owner cleanup, direct `NavRegion` list declarations). No existing test assertions changed (`CONTRACT CHANGES: none`); guard tests (`test_nav_arrow_owner_guard`, `test_nav_legacy_seams_guard`, `test_ast_guards_docs`), public API tests, mypy 0, and full toolkit suite green.


- **Changed (navigation canonical runtime):** one published `NavSnapshot` and one strict directional-band `select_target(snapshot, source, direction, *, exclude=..., band_tolerance=0, region_id=None, scope=None)` now drive both arrow keys and click-origin. `NavTarget`/`NavScope`/`NavSnapshot` publish window-local clipped/layout rectangles, keys, region/row metadata, scroll scope, capabilities, sub-targets and scroll viewport boundaries in one snapshot per dispatch; `select_target` admits only candidates strictly ahead on the axis AND intersecting the source perpendicular band within tolerance (point coordinate inside the candidate span), with contained-child pre-pass and deterministic `(gap, perpendicular distance, rect, key, order)` ranking. Deleted the old second targeters/fallbacks: `SpatialNavMap._pick_neighbor` point soft-overlap/center fallback and `anchor_control` mode duality, `_WindowSpatialIndex` with `build_external_map` synthetic scroll placeholders, `resolve_pane_target`, `_project_origin_point`, `_row_edge_target`, `_aligned_in_row`, `_wrap_target`, `_declared_neighbor`, `_spatial_target`/`_entries_for_controls`/`_navigation_control_for_entry`/`_row_directional_target` wrappers, `_widget_center` geometry probe, `DEFAULT_EDGE_POLICIES`, unused `_scroll_scope`, and `realign.build_spatial_map_for_node`/`_global_visible_rect`/`_node_claims_click`/`_candidate_node`/`_nearest_control_widget`. Click-origin now resolves only through `select_target`: a transition consumes the key (one step), a containing control keeps focus/ring for capability pre-actions or consumes without a target, and a free click with no in-band target is consumed with no focus move, no stale canonical dispatch and no ring on stale focus. Scroll scopes enter through explicit `scope_entry(snapshot, scope, direction)` (declared entering-edge row/column + ensure-visible) and never project offscreen layout rects over outer controls; declared region rows/columns remain explicit layout navigation and region-id edges filter the same snapshot. Tests: new `tests/test_nav_canonical_runtime.py` (New Tab create-card click + Left/Right stays in picker band; Image Compare empty-canvas center/right-of-center off-band Left/Right/Up no winner; free click no-target consume; contained-child pre-pass; gap-0 off-axis rejection; scroll-scope entering-edge row + same-scope walk); updated `tests/test_spatial_map.py`, `tests/test_nav_spatial_parity.py`, `tests/test_nav_spatial_walk.py`, `tests/test_nav_spatial_click.py`, `tests/test_navigation_spatial_regions.py`, `tests/test_nav_click_origin.py` plus minimal strict-band fixture/assertion adaptations in `tests/test_nav_click_spatial.py` and `tests/test_nav_base_refresh_click_origin.py` (contract changes listed in the PR/task record). Arrow dispatch resolves every axis move through `select_target` on the region view with the strict band gate, Home/End endpoints route through `select_target`, painted sub-target entry/exit is a capability pre-action, and explicit `wrap`/region-id policies route through `select_target`/`scope_entry` (declared column order, no second scorer); deleted `_align_row_control`, `_wrap_row_target`, `_horizontal_edge_cell`, `_region_declared_entry`, `_is_region_boundary`/`_handle_edge` and unconditional declared `col±1` adjacency. Off-band declared rows/columns, same-y rows and cross-container rows no longer move; contract changes extended accordingly in `test_navigation_canonical.py`, `test_nav_auto_section_rows.py`, `test_toolbar_rows_cross_container_order.py` and the nested parity sequence.

- **Fixed:** external vertical navigation into a scrolled pane now lands the pane's declared entering-edge row instead of an unclipped offscreen layout rect, and offscreen pane rows no longer leak into outer or cross-scope neighbor queries. `_WindowSpatialIndex` keeps layout-rect maps for same-scope walks and adds `build_external_map`, which clips non-scroll controls to their visible window-local rects and represents each scroll scope by a single synthetic viewport entry; `resolve_pane_target` resolves entering such an entry to the pane's edge row (Up from below lands the last declared row, Down from above lands the first) aligned by the source perpendicular span, then focusing scrolls it into view. `_walk_neighbor` and `_handle_edge` use the external map with the source scope excluded so contained-like overlaps inside an unrelated outer control cannot hijack the walk, while same-scope Up/Down still traverse all declared rows through the layout map. New `tests/test_nav_spatial_parity.py` cases reproduce a scrolled settings pane whose offscreen row rectangles overlap outer export/toolbar/timeline rows, covering external edge entry in both directions, same-scope scrolled traversal with reverse retrace, and the outer Up/Down sequence.

- **Fixed:** follow-up host parity for horizontal region-edge handoff and scroll-scoped walks. Horizontal region-edge jumps into a declared multi-cell row now resolve to the row's entering-edge cell (Left enters the rightmost cell by center x, Right enters the leftmost) after geometry selects the row, so crossing from the right into a picker row lands on its rightmost child button rather than the row backdrop. `_WindowSpatialIndex` now tags controls with their nearest enclosing `QAbstractScrollArea` viewport scope; keyboard walk and edge-target queries prefer same-scope controls (unclipped layout frame, scrollbar-invariant ordering) and fall back to the full window map only when no same-scope directional candidate exists, preventing outside sidebar/footer controls from hijacking in-page rows. New parity tests cover both directions of a declared-row panel crossing with band-end consume, and a QScrollArea content walk past the viewport with outside sidebar/footer overlap, scroll movement, reverse Up retrace and edge fallback at the last row.

- **Fixed:** spatial navigation host-integration parity across nested controls, control-row ordering, point fallback and scroll-offscreen walk entries. `SpatialNavMap.neighbor_from_control` now prefers strictly contained child controls whose center lies ahead in the requested direction (nearest along the direction first), so a full-row control with child buttons enters its children before external panels. External control candidates are ranked by directional gap, then perpendicular interval distance, then perpendicular center distance and deterministic ties, so near rows beat far wide overlapping bars; point-source queries keep their perpendicular-alignment preference and, when the strict rect-edge candidate set is empty, fall back to candidates whose center lies strictly in the requested direction with the same gap/perpendicular score. `_WindowSpatialIndex` now builds the keyboard walk map from all resolved usable controls with unclipped window-local layout rects and window-union map bounds, keeping scroll-offscreen declared controls reachable (focus still scrolls via `_ensure_visible`) while hidden/disabled/zero-size controls are excluded and the click-origin map stays visible-clipped. New `tests/test_nav_spatial_parity.py` covers nested rows, gap-primary ordering, label-below point fallback, QScrollArea offscreen Down/Up walk, the runtime-map hidden/disabled exclusions, reciprocal vertical walk and preserved Session Picker / canvas Save Result / wide click-x sequences; `tests/test_spatial_map.py` and `tests/test_nav_spatial_walk.py` update the new spatial expectations to `CONTRACT CHANGES` (control-source gap-primary scoring; geometry of two new tests previously encoding overlap-first ordering).

- **Fixed:** devtools spatial neighbor pools now exclude focusable containers that have another included control descendant (`widget.isAncestorOf`), matching runtime canonical maps that declare leaf controls only. A StrongFocus `Surface` wrapping a `ValueSlider` previously outranked its child as the directional neighbor from an anchor above (nearer rect edge), causing a false `wrong-neighbor` in host W3 audits. The shared `_leaf_control_widgets` helper in `devtools/nav_probe.py` is applied in `nav_probe.spatial_map_for` and `LayoutMap.spatial_map` (also covering `LayoutMap.nearest`/`neighbors` and `nav_monkey`'s map via `spatial_map_for`), while `LayoutMap.controls`/`rows`/`columns`/diagnostics keep listing the container. Focusable containers without included control descendants and non-focusable layout wrappers remain unaffected. Tests: `tests/test_nav_spatial_container_devtools.py`.

- **Fixed:** click-origin arrow realign now queries the runtime `SpatialNavMap` in window-local logical pixels instead of the flat center-half-plane heuristic. `ClickRealignCoordinator` builds a window-local map from the selected layer's clipped visible control hits (`mapTo(window)` + `visibleRegion`/ancestor clipping), converts the recorded global click via `window.mapFromGlobal`, anchors a click inside a control or a free cell, and resolves one directional rect-edge neighbor (`neighbor_from_point(..., anchor_control=False)` with the containing control excluded); capability-owned arrows (caret/value-edit/idle/painted sub-targets) still anchor the control and delegate to canonical dispatch, and a missing map candidate falls back to existing canonical edge/consume handling instead of nearest-center selection. `NavigationManager` skips duplicate `dispatch_canonical_key` when realign performed the map transition, so one arrow press is exactly one focus transition, while ring/modality sync, Enter/Escape, transient cancel, cached-layer/base-refresh retarget and scroll-clipped exclusions stay intact. Tests: `tests/test_nav_spatial_click.py`; approved contract updates in `tests/test_nav_click_origin.py`, `tests/test_nav_active_window_click_origin.py`, `tests/test_nav_base_refresh_click_origin.py` (old double-step/center assertions updated to one-step map results).

- **Added:** pure window-local `SpatialNavMap` module (`ui/managers/spatial_map.py`) with `ControlEntry`/`SpatialCell` dataclasses and `from_hits`, `hit_at`, `cell_of`, `neighbor_from_point`, `neighbor_from_control` queries (optional `anchor_control`), coordinate-compressed cell partition with later-entry topmost ownership, window/rect clipping, half-open rect edges, exact-touch plus tolerance handling, and deterministic rect-edge candidate scoring (perpendicular overlap, directional gap, perpendicular center distance, rect/key/label tie-break, no nearest-center fallback). No runtime wiring yet. Tests: `tests/test_spatial_map.py`.

- **Fixed:** a same-owner `base` surface refresh via `NavigationManager.declare_surface` no longer discards a pending click-origin realign. `ClickRealignCoordinator.replace_base_layer(old, new, owner)` retargets `last_click_layer`/`last_click_layer_id` onto the replacement node when the pending layer is the replaced base node, both nodes are `base` under the same owner, and the clicked widget is still usable; click position, `_click_state_pos`, window and transient flag stay intact so the first arrow realigns from the click point instead of navigating from the shell. Explicit `pop_layer`, transient-layer removal and dead clicked widgets still cancel. Tests: `tests/test_nav_base_refresh_click_origin.py`.

- **Fixed:** `NavigationManager` FocusIn no longer clears a pending click-origin realign on non-gesture focus grants. `ActiveWindowFocusReason` and `PopupFocusReason` fall into the keyboard-ish focus branch, so window activation after clicking a non-selectable label (e.g. a SessionPicker title) previously discarded `realign_pending` and swallowed the first arrow press; guarding `realign_pending = False` with `reason not in _NON_GESTURE_FOCUS_REASONS` keeps the captured click point for the first arrow while leaving ring/`_last_keyboard_focus`, Mouse/MenuBar handling and `resolve_gesture_focus` unchanged. Keyboard/Tab/Other FocusIn still supersedes the pending click. Tests: `tests/test_nav_active_window_click_origin.py`.

- **Fixed:** nav devtools now use the shared `nav_rows.accepts_navigation_focus` / `is_scroll_pane` predicates for target/entry/control discovery (`NavProbe.entry_of`, `NavProbe.restoration`, `NavMonkey.discover_targets`, `nav_layout._is_control`) and detect two previously silent navigation defects: `pane-focus` (a key step leaves focus on a scroll pane; `NavProbe(allowed_panes=...)` opts in explicitly) and `ring-missing` (a keyboard landing on a `_keyboard_focus` control without the focus ring, excluding bare modifiers and IDLE_ARROWS/VALUE_EDIT-owned keys). `NavProbe.walk` excludes scroll panes from the control denominator and reports `no-pane-focus`/`focus-ring` invariants; `NavScenario.key` records `pane-focus` (keyboard actions only — pointer hover/click on a pane stays legitimate) and `ring-missing` violations. Tests: `tests/test_nav_probe_invariants.py`.

- **Fixed:** one systemic scroll-pane focus contract and spatial click-origin realign. `nav_rows.accepts_navigation_focus(widget)` is the single auto-discovery/arrow-landing predicate (`accepts_keyboard_focus` and not `is_scroll_pane`), used by `Surface._navigation_layer_regions`, `navigation_model._auto_rows_for_container` (children and container fallback), `_cycle_node_tab`, `ClickRealignCoordinator.nearest_focusable`/candidate filters, `SurfaceHost.first_focusable`/`nearest_focusable`/`has_navigable_content`, `_FlyoutPlacementApi._has_navigable_content` and `TopLevelInWindowOverlay` rows; explicit `NavigationControl(scroll_pane)` opt-ins stay usable through the raw policy helper. `NavigationManager` FocusIn redirects focus off any undeclared scroll pane to the nearest navigation control (keyboard/Tab/Other and pointer FocusIn; re-entrancy guarded, explicit declared panes allowed) and exposes `note_keyboard_input(key=None)` so host filters installed before the manager can declare keyboard modality before consuming a KeyPress. `ClickRealignCoordinator._select_layer` skips zero-hit layers (no more empty `base:Text` hijack), `_choose_hit` selects spatially over all hit rows (Up/Down vertical half-plane ranked `|dy|` then `|dx|`, Left/Right same-band first then directional rank, nearest fallback) instead of clamping to the anchor row band, and non-selectable `NoFocus` `Text` no longer publishes a base navigation surface/rows while selectable caret behavior is kept. Tests: `tests/test_nav_scroll_contract.py`, `tests/test_nav_click_spatial.py`.

- **Fixed:** focus-ring modality transitions and scroll-pane navigation rows. Scroll panes (`is_scroll_pane`) are excluded from auto-row/children collection in `Surface._navigation_layer_regions`, `navigation_model._auto_rows_for_container` (including the container fallback) and `ClickRealignCoordinator.nearest_focusable`; `SimpleOptionsFlyout._scroll_area` is `NoFocus` so option rows reach every label (including the middle/Bicubic row) without a pane stealing the band. `NavigationManager` now syncs the focused ring-capable control's `_keyboard_focus` (and registry/update) when a non-modifier `KeyPress` or `Shortcut` changes device modality without a FocusIn, keeping raw `_last_focus_reason` for gesture decisions, skipping bare modifiers, widget-owned `IDLE_ARROWS` keys and armed pointer selection; its application event filter is installed for the `QApplication` lifetime instead of only while layers are declared. Mouse-opened ComboBoxes driven by keys light the field ring and the current-index/typeahead row ring, and pointer press/release arming still suppresses the row ring. `MouseButtonPress` no longer stamps a stale `MouseFocusReason` on an already-focused widget, ComboBox `_deliberately_focused` lets active keyboard modality win over the focus-grant reason, and `_last_keyboard_focus` records only ring-capable widgets (never a scroll pane or non-ringable target). Tests: `tests/test_focus_ring_modality_transitions.py`.

- **Fixed:** click-to-keyboard realign now uses click-time state and visible-control geometry instead of re-querying `QApplication.widgetAt` at arrow time and walking the clicked widget's ancestors. `MouseButtonPress` records the clicked widget, host window and layer identity; `ClickRealignCoordinator` validates that the captured layer/widget is still live (cancelling realign when a transient layer was popped, hidden or removed instead of re-anchoring on the base surface underneath), resolves the topmost live layer through `NavigationManager.visible_control_hits(node)` (`VisibleControlHit` global clipped rects, keyboard-focusable `TabFocus` controls only), prefers the exact declared clicked control and otherwise chooses the nearest visible control in the same region/row band using the pressed arrow direction, so host surfaces whose node owner is a 1x1 `NoFocus` anchor resolve clicks on labels/frames/background and `ClickFocus`-only widgets are never realign targets. `NavigationManager.click_origin()` exposes the captured `(position, widget, layer_id)` diagnostics; `pop_layer`/`declare_surface` cancel a pending realign when its layer/owner is removed or replaced. The first arrow after a click passes the click point as the optional spatial origin for `_spatial_target`/`_navigate_controls` (Up/Down column alignment and Left/Right directional candidates use click.x/click point, later arrows return to control centres), preserving `IDLE_ARROWS`/`VALUE_EDIT`/`CARET` priority, ring restore, `yield_to_native` and `realign_to_last_click(manager, direction=None)` compatibility. Tests: `tests/test_nav_click_origin.py`.

- **Changed:** L2c removed the legacy navigation seam layer so the canonical model is the single public surface. Deleted the `NavigationSection` protocol/section registry (`register`/`unregister`/`declare_graph`/`should_intercept`/`focus_section_for_owner`), `extra_keys`, modal registration-order ceiling, custom section `navigate`, nested sub-sections, boundary handoff, `navigation_sections.py` (`ToolbarRowsSection`/`AutoNavigationSection`/`IconListNavSection`/`NavSubTarget`), `navigation_descriptor.py`/`register_navigation`, `NavRowBuilder`, `navigation_layers.py` and the deprecated L1 aliases, plus `WidgetDescriptor.navigation`; `nav_graph.py` now only owns `focus_reason` and `nav_rows.py` also owns `_ensure_visible`. The step gutter migrated to a canonical painted `NavigationControl` sub-target contributed by `StepButtonsMixin` (Right enters, Up/Down step, Left returns, Qt focus stays on the field); duck hooks `nav_rows`/`nav_sub_targets`/`nav_sub_target_handles_key` and `is_editing`/`accepts_idle_arrows`/`arrow_gate_open` gates are removed (`Slider.is_editing()` remains its public state accessor). Public exports from `sli_ui_toolkit.managers`, `sli_ui_toolkit.widgets` and `sli_ui_toolkit.ui.managers` are canonical-only; retained host helper bindings are `NavigationManager.link`/`flyout_side`, `bind_flyout`, `bind_group_flyout`, `bind_auto_preview` and `as_nav_row`, with surface side metadata/focus integration preserved. `ClickRealignCoordinator` resolves canonical controls/surfaces and runs before canonical dispatch when an arrow press follows a click. `ARROW_OWNERS_ALLOWLIST` is empty (0 entries; `ValueControlsAllowlist` entries unchanged) and the new AST guard `tests/test_nav_legacy_seams_guard.py` rejects reintroduced legacy seams; `docs/dev/AST_GUARDS.md` regenerated and `docs/dev/NAVIGATION.md` rewritten for the canonical sole contract. Tests: legacy seam-specific suites deleted/rewritten to canonical equivalents (`test_navigation_layers.py`, `test_nav_auto_section_rows.py`, `test_nav_click_realign_single_press.py`, `test_nav_tabfocus_policy.py`, `test_toolbar_rows*.py`, `test_step_gutter*.py`, `test_slider_edit_mode.py`, `test_value_control_edit_contract.py`, `test_menustrip.py`, `test_flyout_switch_navigation.py`, `test_nav_flyout_sides.py`, `test_public_api.py`).

- **Fixed:** canonical surface stacks now carry alignment data so deferred layout no longer bypasses host centering. `SurfaceManager.register_surface_stack(..., alignment_getter=None)` resolves `"anchor"` (default, exact previous `anchor_point + spacing` behavior) or `"center"` (per-surface horizontal centering in `parent.width()`, whole stack block vertical centering with `sum(heights) + spacing*(n-1)`) on every `layout_surface_stack`, `schedule_surface_stack` and geometry notification, preserving registration order/spacing, `ensure_overlay_stacking` and invalid-surface cleanup; unknown values fall back to `"anchor"`. `ToastManager(parent_window, image_label=None, *, alignment="anchor")` exposes the read/write `stack_alignment` property (setter triggers immediate layout plus deferred schedule) and passes it through the getter so `set_anchor`, `show_toast`, `update_toast` and host resize all honour it; hosts that centred toasts via a `_position_toasts` override can pass `alignment="center"` instead. Docs: `docs/dev/SURFACE_SYSTEM.md`. Tests: `tests/test_toast_stack_alignment.py`; existing toast/surface parity tests unchanged.

- **Added:** generic spatial cross-region edge routing and `NavigationControl.on_escape` in the canonical navigation model (`ui/managers/navigation_model.py`). A region `edges` policy naming another region `id` now selects the nearest valid target control by global widget centre and arrow direction (left/right prefer controls on that side minimizing `|Δy|` then `|Δx|`; up/down prefer controls in that direction minimizing `|Δx|` then `|Δy|`; Euclidean fallback otherwise; declaration-order tie-break), resolving regions fresh on every keypress so callable `rows` providers (dynamic cards/rail minis) never use a stale list, skipping destroyed/hidden controls and falling back to the first valid control when no usable geometry exists. `NavigationControl(widget, ..., on_escape=None)` lets a focused leaf declare a base-layer Escape action (truthy consumes, falsy yields to native/legacy delivery) after `VALUE_EDIT` revert and transient-layer pop. Docs: `docs/dev/NAVIGATION.md` §21.1/§21.4/§24. Tests: `tests/test_navigation_spatial_regions.py`; all existing canonical tests unchanged.

- **Changed:** L2b3 base-layer composites, value controls and text surfaces now use the canonical navigation layers→regions→controls model instead of widget arrow-key maps. `TextListWidget` declares a `rows` control with `ACTIVATION`/`PAGE_SCROLL`/`CARET` (selection, Shift extend, Home/End, page step, parent edge yield); `ListPanel` declares `panel` + `rows` regions with the same capabilities and removes `_handle_row_key`/keyPress walking; `TopTabBar`, `AdaptiveTabStrip`/`_AdaptiveTabBar` and `CustomTitleBar` declare horizontal `rows` regions + `ACTIVATION`/`CARET` (add-button handoff is the AdaptiveTabStrip `edges` region target; app/window event-filter arrow branches removed); `Slider` declares class `VALUE_EDIT` with `beginEdit`/`commitEdit`/`revertEdit`/`adjust`; `SpinBox`/`DoubleSpinBox`/`Stepper`/`TimeLineEdit` declare `IDLE_ARROWS` PageUp/PageDown and inherit `CustomLineEdit` `CARET`; `InstancesCounterButton` declares `ACTIVATION`/`CARET`; `Text`, `CustomLineEdit` and `TextCanvasCore` declare `CARET` editor caret/selection hooks, and `HelpDocumentBodyCore` declares a `terminal` region + `PAGE_SCROLL` moving the hosted scroll area; `TimelineWidget` declares `IDLE_ARROWS` with exact Left/Right/Home/End keys plus shift seek and keeps its non-arrow activation keys and ShortcutOverride modality. Canonical dispatch merges capability declarations along the MRO, composes nested base surfaces by locating the focused control, holds node owners by weakref, accepts explicit `ClickFocus` controls, and lets base `yield` edges fall through to native/legacy delivery; the narrow legacy trial-dispatch for unmigrated value controls is removed. `ARROW_OWNERS_ALLOWLIST` shrinks 21→2 (manager owner + `StepButtonsMixin` step-gutter legacy bridge); `docs/dev/AST_GUARDS.md` regenerated; `docs/dev/NAVIGATION.md` §21.3/§22/§23 updated. Tests: `tests/test_navigation_base_composites.py` plus existing text/list/tab/value/timeline suites; full toolkit parity recorded in the PR.
- **Changed:** S3 surface migration — `TopLevelInWindowOverlay`/`ChoiceOverlay`/`DragDropOverlay`, `ToastManager`/`ToastNotification` and `PathTooltip`/`_TooltipBubble` now run on the canonical `Surface`/`SurfaceManager`/`SurfaceHost` substrate. Overlays use `SurfacePolicy(kind=overlay, modal, focus=grab_self)` with manager-owned deferred deactivate/escape/background dismissal, host slot clamp and parent-resize notifications; DragDrop is passthrough with painted overlay content. Toasts are chrome-free `Surface(kind=toast)` painted by the host; `ToastManager` keeps its registry/width/anchor API while `SurfaceManager` owns stacking, placement and deferred reposition (no parent/anchor filters or raise/QTimer loops). Tooltips are passthrough `Surface(kind=tooltip)` with host-owned shadow/rounded paint and cursor placement/flip (`SurfaceHost.place_cursor_rect`), preserving text resolution, `SLI_TOOLTIP_OFFSET`, provisional height sync, hover delay/move-hide, per-point `tooltip_at` and `install_application_tooltips`; removed the unexported zero-caller `install_custom_tooltip` and legacy tooltip hide timer. Added canonical surface kind defaults/triggers (`background_press`/`click`/`timer`, `focus=grab_self`), stack/layout APIs in `SurfaceManager` and tests `tests/test_surface_remaining.py`; added AST surface-substrate guards in `gates/rules.py` with synthetic red/green selftests and shrink-only allowlists in `tests/test_surface_substrates_guard.py` (`docs/dev/AST_GUARDS.md` regenerated); updated `docs/dev/SURFACE_SYSTEM.md` with migrated kinds, kept host-used adapters and guard rules. All existing flyout/context-menu/overlay/toast/tooltip parity tests unchanged; full suite recorded in the PR.
- **Changed:** L2b2a popups/flyouts/menus/combos/calendars/overlays now use the canonical navigation layers→regions→controls model instead of widget arrow-key maps. `BaseFlyout`/`Surface` push a canonical layer on show (kind from `SurfacePolicy`, visual-row regions, side-bound `opener` edge, `on_close=handle_escape`), and `_FlyoutNavigationSection`/`_SurfaceNavigationSection`, `BaseFlyout.keyPressEvent` and `_navigate_focusable` are removed; `_AutoPreviewController` owns no keys. `ContextMenu`/submenu push `kind="menu"` layers with `ACTIVATION` + `IDLE_ARROWS` page keys (type-ahead unchanged); `MenuStrip` declares a base `rows` surface with `ACTIVATION`/`IDLE_ARROWS`/`CARET` Down; `ComboBox` declares `ACTIVATION`/`CARET` (removed `is_editing()` and its value-allowlist entry) and its open dropdown pushes a `kind="combo"` layer with field + item rows; `CalendarWidget` declares a `grid` base surface with `ACTIVATION`/`CARET`/`PAGE_SCROLL` (removed `keyPressEvent`/day/index handlers); `TopLevelInWindowOverlay`, `TextInputDialog` and `InspectorController` route Escape through canonical top-layer close/yield instead of legacy seams. Canonical dispatch gained generic roving-caret/page-scroll-on-grid/empty-yield/legacy-opener-handoff support (the narrow legacy trial-dispatch path for value controls it left behind was removed in L2b3). `ARROW_OWNERS_ALLOWLIST` shrank 29→21 entries in this wave (21→2 after L2b3) and the value-control `ALLOWLIST` 4→3; `docs/dev/AST_GUARDS.md` regenerated; docs `docs/dev/NAVIGATION.md` §21/§22 and `docs/dev/SURFACE_SYSTEM.md` updated. Tests: `tests/test_navigation_widgets_canonical.py` plus existing flyout/menu/combo/calendar/overlay/inspector parity suites; full toolkit parity recorded in the PR.
- **Added:** canonical in-window surface core in `src/sli_ui_toolkit/ui/surfaces/` — `Surface` (single `Qt.Widget` + translucent substrate), `SurfaceManager` (window-scoped `SurfaceHost` resolution, layer/registration-order z-order, single app-wide event filter for outside-press/wheel/deactivate/anchor-move/Escape, links, close/show/reposition, deferred anchor snapshots), `SurfaceHost` (one per window: overlay binding, shadow/rounded-clip/fade/focus-ring paint path, single focus save/restore + navigation-section bridge, single focus-guard filter, deferred scheduler), and frozen data-only `SurfacePolicy` (`kind`/`layer`/`coexist`/`pinned`/`modal`/`passthrough`/`dismiss_on`/`focus`/`animation`) + `SurfaceAnchor`/`SurfacePlacement`. `BaseFlyout` is now a thin `Surface` subclass (builder + keyboard map); `base_flyout/*` modules are re-export shims and `FlyoutManager` is a proxy adapter over `SurfaceManager` preserving its public API and legacy attribute access. Shipped subclasses declare policy kinds (`ContextMenu` menu/layer 1, `SimpleOptionsFlyout`/`_DropdownOverlay` dropdown, `IconActionFlyout`/`IndexedToggleFlyout` flyout); context-menu popup, `LayerStack`/`GroupShowPolicy`/`link`/style overrides and other host-used legacy knobs stay for S3/S4. Deleted the zero-use `gpu_fill` path (`FlyoutGpuFillWidget`, `ui/widgets/composite/gpu_fill/`, `BaseFlyout(gpu_fill=..., gpu_fill_api=...)`, style/shader branch, `tests/test_gpu_fill_qrhi.py`, px-scaling allowlist/contract and gates baseline entries) and added canonical painter regression coverage. Docs: `docs/dev/SURFACE_SYSTEM.md`, links from `docs/user/FLYOUT_SYSTEM.md` and `docs/dev/ARCHITECTURE.md`. Tests: `tests/test_surface_canonical.py` (14), full suite parity.
- **Changed:** roving-focus accessible descriptions are unified behind `ui/widgets/helpers/accessibility.py` (`install_roving_accessible_description`, `update_roving_accessible_description`), replacing the three identical `_base_accessible_description` / prefix-composition blocks in `TopTabBar`, `MenuStrip` and `CalendarWidget`. Exact `accessibleName`/`accessibleDescription` strings in rest and focused states are unchanged; parity tests pin all three widgets plus the helper. Tests: `tests/test_roving_accessible_description.py`.

- **Added:** canonical navigation model/API (`src/sli_ui_toolkit/ui/managers/navigation_model.py`): one `NavigationManager` stack of `NavigationNode` layers (kinds `base`/`popup`/`flyout`/`menu`/`combo`/`modal`) -> layout-only `NavigationRegion`s (`rows`/`grid`/`side-column`/`terminal`, region `edges` policies) -> `NavigationControl` leaves declaring `ControlCapability` (`ACTIVATION` with auto-repeat suppression, `VALUE_EDIT` manager-owned state machine, `CARET` delegation with boundary yield, `IDLE_ARROWS` with explicit key set never Up/Down, `PAGE_SCROLL` for terminal panes, `NO_ARROW_CAPTURE` default). Public frozen API: `NavigationManager.declare_surface` / `push_layer` / `pop_layer` / `layers` / `top_layer` plus `NavigationNode`, `NavigationRegion`, `NavigationControl`, `ControlCapability`, `declare_control_capabilities`, exported from `NavigationManager`, `sli_ui_toolkit.managers` and `sli_ui_toolkit.widgets`. Toolkit owns dispatch, kind/region edge policy, Tab/Backtab, activation auto-repeat, value-edit/caret/idle/page-scroll delegation, opener focus restore and stale pruning; no `section=`/`extra_keys=`/host `navigate`/`modal` order/monkey capture in the canonical API. The L1 `NavigationLayer`/`push_navigation_layer`/`navigation_layers`/`top_navigation_layer` API is folded into the same canonical stack as deprecated compatibility aliases; legacy sections/rows/extra_keys run through a private adapter until widget migration/L2c, and all existing navigation tests stay green. Docs: `docs/dev/NAVIGATION.md` §21 (and §20 cross-link). Tests: `tests/test_navigation_canonical.py`.
- **Changed:** removed the two unused private pass-through subclasses `_CsdRoundedBackground` and `_TitleBarGeometryFilter` and their imports from `src/sli_ui_toolkit/ui/windows/decorations.py`; `WindowChrome`/`CsdRoundedBackground`/`TitleBarGeometryFilter` in `window_chrome.py` and `csd_helpers.py` were already the live implementations, and the public `set_dialog_bg_color` alias of `set_window_bg_color` is unchanged.
- **Added:** explicit public navigation layer stack for `NavigationManager` (`src/sli_ui_toolkit/ui/managers/navigation_layers.py`): `LAYER_KINDS` (`popup`/`flyout`/`menu`/`combo`/`modal`), `NavigationLayer` descriptor (owner, kind, `section=`/`rows=` auto row-walk, opener/saved focus, close callback, diagnostics id/name, alive check), and `push_navigation_layer`/`pop_navigation_layer`/`push_layer`/`pop_layer`, read-only `navigation_layers` tuple and `top_navigation_layer`. Top-layer-only dispatch owns arrows/Home/End/Tab/Backtab and layer extra keys, consumes row edges for transient/modal kinds, cycles Tab inside the layer owner, pops transient layers on Escape (running the close callback) restoring opener focus, and guards focus against foreign steals; explicit layers outrank existing modal sections while no-layer behaviour stays unchanged. Docs: `docs/dev/NAVIGATION.md` §20. Tests: `tests/test_navigation_layers.py`.
- **Fixed:** title-bar drag now calls the public `NavigationManager.cancel_click_realign()` instead of mutating `mgr._realign` fields directly; the click-anchor cancellation semantics are unchanged. Docs: `docs/dev/NAVIGATION.md` §19.2 (`ControlBox` is a plain lazy-geometry class, not a dataclass; use `LayoutMap.as_dict()` / `ControlBox.as_dict()` for JSON).
- **Added:** public click-realign cancellation — `ClickRealignCoordinator.cancel()` clears `realign_pending` and `last_click_pos`, and `NavigationManager.cancel_click_realign()` delegates to it so hosts that change focus context after a click can drop a stale anchor without mutating `_realign` fields directly. Tests: `tests/test_nav_click_realign_single_press.py`.
- **Changed:** geometry-aware monkey arrow checks are strict in one-row and one-column strips: the hidden row/column-count and `nearest() is None` suppressions are gone, so reverse or orthogonal arrow moves there are `spatial-jump` findings and boundary wraps are flagged by default (pass only via `allowed_jumps` or `geometry_checks=False`). Legacy monkey mechanics fixtures in `tests/devtools/test_nav_monkey.py` opt out with `geometry_checks=False`. Docs: `docs/dev/NAVIGATION.md` §19.2. Tests: `tests/devtools/test_nav_layout.py` (single-row/column clean, reverse, wrap and allowed-wrap cases).
- **Changed:** `LayoutMap` geometry (`occluder`, `visible_rect`, `visible_fraction`, `sample_points`) is computed lazily on first access and cached per `ControlBox`; `refresh()` rebuilds boxes/bands with zero hit-tests, and `rows`/`columns`/`nearest`/`neighbors` do zero hit-tests while `sample_point(widget)` hit-tests only that control. Measured 2026-12-30 offscreen (system Python 3.14.10, PySide6 6.12.1, 80-button 8x10 grid, n=5): refresh 55.38 ms before -> 2.59 ms median lazy (0 hit-tests vs 3680 eager), refresh + all geometry 50.16 ms median, single `sample_point` 47 hit-tests for its control only. Tests: `tests/devtools/test_nav_layout.py` spy/cache coverage.

- **Added:** geometry-aware navigation tooling: `sli_ui_toolkit.devtools.nav_layout.LayoutMap` snapshots live controls and containers in window coordinates (rects/centers, visible/visible_fraction, occluder/overlap diagnostics, unoccluded sample points, tolerant rows/columns, directional `nearest`/`neighbors`, `hit_test`/`sample_point`, JSON-serialisable `as_dict`, `refresh`). `NavScenario`/`NavMonkey` accept `layout`, `geometry_checks` (default True) and `allowed_jumps`; widget-target click/move/wheel sample an unoccluded visible map point when no explicit `pos`/`relative` is given and trace geometry (point source, target rect/center, hit-test, focus before/after centers); arrow keys compare before/after focus centers and record `spatial-jump` on opposite or orthogonal movement beyond band tolerance, with opt-out and permitted-jump matching. Scroll details in wheel traces use deterministic area labels instead of widget ids. Docs: `docs/dev/NAVIGATION.md` §19.2. Tests: `tests/devtools/test_nav_layout.py` (3x2 grid geometry/nearest, overlay occluder/overlap/sample point, disabled button, scroll clipping, refresh, geometry-aware traces, seeded replay, clean grid arrows, red spatial-jump fixture with opt-outs, focus-loss no false positive).

- **Added:** stateful navigation scenarios and a seeded input monkey in `sli_ui_toolkit.devtools.nav_monkey` (`NavScenario`, `NavMonkey`, `ScenarioReport`, `run_monkey`, `MONKEY_KEYS`, `MONKEY_MOUSE`, `MONKEY_ACTIONS`, `VIOLATIONS`). Scenarios drive real Qt key/click/move/wheel input sequentially from the current focus, trace before/after focus, classifier outcome, hit widget, point, quiescence passes and host-sampled state after every step, support host checks/expected focus/state and report `focus-lost`, `focus-fight`, `click-missing`, `click-disabled`, `click-occluded`, `dead`, classification outcomes, `trap` and `check-failed` findings in a report with deterministic `canonical()` replay text. The monkey runs a seeded deterministic action alphabet over host-supplied targets or discovered visible enabled focusables and never seeds focus itself; the existing `NavProbe` API is unchanged. Docs: `docs/dev/NAVIGATION.md` §19.1. Tests: `tests/devtools/test_nav_monkey.py` (traces, deterministic/split-seed replay, focus-steal/disabled/occluded/focus-loss defect fixtures, clean monkey run, preserved entry/press/walk).

- **Added:** toolkit AST arrow-owner guard `tests/test_nav_arrow_owner_guard.py` with synthetic red/green selftests (import aliases, indirect key helpers, ignore-only and non-arrow handlers, unknown scan path). `ARROW_OWNERS_ALLOWLIST` registers the 29 existing accepting handlers individually with mode + contract reference (`value-edit`, `idle-arrows`, `documented-key-map`); undeclared accepting handlers and dead entries fail the gate. Docs: `docs/dev/NAVIGATION.md` §18 and checklist, `docs/dev/AST_GUARDS.md` regenerated.

- **Fixed:** cursor-positioned `ContextMenu` (`popup_at` / `show_context_menu`) and every `BaseFlyout` opened without an explicit placement anchor now capture the widget under the pointer as their hover anchor automatically (`BaseFlyout._capture_pointer_hover_anchor`, `hover_anchor_widget` fallback; submenus inherit the owner's anchor). `HoverCoordinator` Leave reconciliation scopes to the pointer's current window, so a pointer back over the host window after a surface hides keeps content hover. Tests: `tests/test_overlay_hover_anchor.py::test_context_menu_popup_at_keeps_content_hover`.
- **Fixed:** `HoverCoordinator` now resolves Qt `Leave` events against the live pointer and the in-window overlay anchor chain instead of blindly clearing descendants: a `Leave` caused by a combo dropdown/flyout covering its host no longer drops the scroll area's content hover, and moving off the overlay onto still-content area does not re-arm hover-triggered scrollbars. Hide/window-deactivate/disable still clear. Tests: `tests/test_overlay_hover_anchor.py` (Leave-during-open, off-overlay-to-content across browser/hover-hold policies), `tests/test_hover_coordinator.py` (Leave with pointer inside/outside).
- **Changed:** removed the `TileDeck`/`DeckTile` tile deck from the toolkit now that it lives in REAL-Video-Enhancer: deleted `ui/widgets/composite/deck/` (`deck.py`, `__init__.py`), dropped the `DeckTile`/`TileDeck` exports from `sli_ui_toolkit.widgets`, removed the `deck.plate` palette token from both palettes, and deleted the four deck test suites (`tests/test_tile_deck.py`, `tests/test_tile_deck_shell.py`, `tests/test_deck_card_fit.py`, `tests/test_deck_one_painter.py`). Gate, allowlist, baseline and census entries and docs naming the removed paths were cleared (`src/sli_ui_toolkit/gates/rules.py`, `tests/fixtures/gates_self_baseline.json`, `tests/test_gates.py`, `tests/test_rounded_aa_contract.py`, `tests/test_rounded_path_crisp_helpers.py`, `tests/test_text_layout_allowlist.txt`, `tests/test_w3_plain_text_parity.py`, `tests/test_token_overrides_families.py`, `tests/test_nav_row_excludes_island.py`, `tests/widget_census_registry.py`, `docs/dev/AST_GUARDS.md` regenerated, `docs/dev/NAVIGATION.md`, `docs/dev/ROUNDED_AA_CONTRACT.md`, `docs/dev/TOKEN_OVERRIDES_AUDIT.md`, `docs/user/API_CATALOG.md`); the generic `helpers/motion.py` and `helpers/snapshot_alpha.py` stay (2026-12-29).
- **Fixed:** removed manual `QCursor.pos()` / global-hover forwarding from `TopTabBar`, `TopTabButton`, `_CloseButtonSlot` and `_AdaptiveTabBar`: real tab/close hover now belongs to `Button` + `HoverCoordinator`, painted hover uses widget-local mouse events, and close-slot darkening follows explicit hover state instead of the global cursor (PR #281). Tests: `tests/test_tab_hover_clean.py` (with AST/self-test guard), `tests/test_top_tab_bar.py`, `tests/test_adaptive_tab_strip.py`; docs regenerated: `docs/dev/AST_GUARDS.md`.
- **Changed:** atomic and small-composite hover/cursor ownership cleanup: `Slider` thumb hover is owned by pointer events + `HoverCoordinator` (no `valueChanged` cursor read or duplicate hover event path), `Switch` re-arms hover from tracked pointer state instead of `QCursor.pos()`, `CustomLineEdit` enables mouse tracking and drives clear-button wash/cursor through the shared value-edit cursor helper (also used by `SpinBox`/`Stepper`/`TimeLineEdit`), field leave resets the mode cursor and hiding the step gutter no longer `unsetCursor()`s the field, step hover resyncs on move/resize, `DropZoneLabel` wires real enter/leave hover state + signal, timeline inner-scrollbar hover uses an explicit `_sb_hover` flag instead of paint-time cursor reads (resynced from the last pointer position on scroll/wheel/resize/geometry changes), `TextListWidget` clears stale hover/tooltip on scroll/model rebuild/leave, and `MenuStrip` clears `_pressed_index` on leave. Tests: `tests/test_atomic_hover_cleanup.py`, plus AST-based alias-resolving guard/selftests `tests/test_hover_no_global_cursor_guard.py` over the full scoped module set (empty allowlist).
- **Fixed:** `DeckTile` hover is driven by local enter/leave/mouse-move state instead of `QCursor.pos()` global hit-testing (`_pointer_on_card` removed), and the state-driven `setCursor` swap in `_set_state` is gone (one static card cursor); rail add-control sandwich behavior and the single-hover-owner guarantee are preserved, with `hovered_changed` emitting only real edges. Regression guards: `tests/test_tile_deck_shell.py::test_deck_hover_uses_local_events_and_a_static_cursor`, `test_tile_cursor_shape_never_follows_state_or_hover`, `test_only_one_tile_can_hold_the_hover`; local-event hover tests in `tests/test_tile_deck.py`.
- **Fixed:** inspector Layout/Constructor tree hover is driven by one tree-level `_TreeHoverFilter` per tree (`WA_Hover`/`childAt`), removing dead `_TreeNodeRow.hovered`/`unhovered` signals and false comments; adjacent-row traversal emits one stable hover change without an intermediate clear, and the controller's Shift-held pointer pick no longer clobbers row hover. Tests: `tests/test_inspector_hover_contract.py`; gate baseline ratcheted down in `tests/fixtures/gates_self_baseline.json`.
- **Changed:** painted text surfaces now share one cursor policy in `ui/widgets/text/engine/cursor.py` (`CursorTarget`, `cursor_shape`, `document_cursor_target`, `HoverCursor`): `TextCanvasCore`, editing events and `HelpDocumentBodyCore` use one cached pointer shape, reset explicitly to Arrow on leave and refresh on editing/mode/layout changes without waiting for a move. The PR #272 behavior is preserved (I-beam only over glyphs, pointing hand over links/pixmaps, drag tracking, no widget-wide I-beam). Tests: `tests/test_text_cursor_policy.py`, `tests/test_text_cursor_guard.py`.
- **Added:** `scripts/gen_ast_guards_docs.py` generates `docs/dev/AST_GUARDS.md` from the static contract guards under `tests/` (discovered by guard naming or AST/source-scan usage), rendering module docstrings, test lists, allowlist/rule tables, referenced baseline files and run commands; `--check` fails when the page is stale. Tests: `tests/test_ast_guards_docs.py`.
- **Fixed:** in-window overlay surfaces (`BaseFlyout` / ComboBox dropdown) no longer tear off an underlying `OverlayScrollArea`'s content-hover scrollbar while the pointer stays on its content: `HoverCoordinator` now treats the overlay's anchor/owner as a second hover target for ancestor and hover-host checks, while overlay rows/scrollbar keep their own hover and widgets outside the anchor chain stay unhovered. Tests: `tests/test_overlay_hover_anchor.py`.
- **Fixed:** an empty task item inside a blockquote (`> - [ ] `) now keeps its quote prefix in full copy-as-Markdown (`> - [ ] `) instead of returning `- [ ] `; partial spans still copy their marker and checkbox slices (`mdit_blocks.py`). Regression tests: `tests/test_markdown_parser_edges.py::test_quoted_empty_task_item_copy_keeps_quote_prefix`, `tests/test_markdown_parser_edges.py::test_quoted_empty_task_items_full_copy_keeps_quote_prefixes`.
- **Changed:** markdown test corpora are consolidated in `tests/markdown_corpus.py`: shared short/empty/CRLF/escaped-pipe table cases, parser block-shape snippets, segment geometry invariants and pixel render/diff parity helpers. Existing coverage is preserved across `tests/test_table_short_rows.py`, `tests/test_text_parse_index_goldens.py`, `tests/test_markdown_sources.py`, `tests/test_markdown_adapter.py`, `tests/test_help_document_blocks.py`, `tests/test_text_markdown_entrypoints.py`, `tests/test_markdown_parser_edges.py`, `tests/test_text_document_surface.py`, `tests/test_rich_text_view.py`, `tests/test_help_document_view.py` and `tests/test_text.py`.
- **Fixed:** malformed markdown parser edges (PR #269, 2026-12-28): empty figure/image/code blocks no longer emit stray blocks or index separators, figure captions keep display/plain parity when source geometry is rejected, and task-list/item source maps cover missing and trailing-space checkbox markers (`mdit_blocks.py`, `mdit_sources.py`). Tests: `tests/test_markdown_parser_edges.py`.
- **Added:** text engine contract edges and RichTextView markdown parity/scale/append tests (PR #268, 2026-12-28). Tests: `tests/test_text_engine_contract_edges.py`, `tests/test_rich_text_view.py`.
- **Added:** editing and paint edge coverage, per-pass layout hotpath structural bounds, and editing fixes (newline insertion through the shared replace path and the mouse cursor placement flag) (PR #270, 2026-12-28). Tests: `tests/test_text_engine_editing_edges.py`, `tests/test_engine_paint_edges.py`, `tests/test_text_layout_hotpath.py`, `tests/test_console_engine_paint.py`.
- **Changed:** test-suite audit quick wins: removed cannot-fail `or True`/`hasattr` assertions, replaced the hardcoded font-bypass path list with an AST walker over all non-vendored `src/sli_ui_toolkit` (with synthetic red/green fixtures) and fixed the bare `QFont()` in `ProcessConsoleWidget`; added a positive metrics-bus subscription check for all 25 migrated consumers; tightened the token-baseline ceiling to 44 entries; expanded `test_px_scaling_contract.py` to `ui/dialogs/` and `ui/inspector/` with layout margin/spacing detection and migrated dialog padding/spacing to a live `UiScale` policy; added `tests/test_gates_self.py` with a shrink-only per-file baseline for non-token gate rules; made missing required comment-checker scripts fail while keeping explicit non-adopted citation skips; renamed misleading test files/functions to match their assertions. Known QSS/silent-swallow/raw-px/import-colour debt is recorded in `tests/fixtures/gates_self_baseline.json` and documented in `docs/user/GATES.md`. Tests: `tests/test_no_font_bypass.py`, `tests/test_ui_metrics_contract.py`, `tests/test_px_scaling_contract.py`, `tests/test_gates_self.py`, `tests/test_comment_checkers.py`, `tests/test_message_dialog.py`, `tests/test_text_input_dialog.py`, `tests/test_inspector_honesty.py`, `tests/test_tile_deck.py`, `tests/test_rounded_window_mask.py`, `tests/test_field_width_contract.py`, `tests/test_marquee_strip_cache.py`, `tests/test_console_engine_paint.py`, `tests/test_widget_classification_registry.py`, `tests/test_top_tab_bar_metrics_refit.py`.
- **Fixed:** `DeckTile` in rail mode keeps the top-right add control visible when the pointer moves from the add control back onto the hovered card; the card and its control share one hit region for hover, and `hovered_changed` emits only on real pointer on/off transitions (PR #265, 2026-12-27). Regression test: `tests/test_tile_deck.py::test_rail_add_control_stays_visible_returning_from_control_to_card`.
- **Changed:** text test-audit follow-up (2026-12-28): `test_text_list_widget` now asserts the host row painter's green bar actually reaches the widget grab, `test_text_view` tests the read-mode canvas insert/key guard on a real public entry instead of a tautological clause, and `test_text_parse_index_perf.py` is renamed to `test_text_parse_index_goldens.py` (digests and assertions unchanged; historical CHANGELOG reference updated). Tests: `tests/test_text_list_widget.py`, `tests/test_text_view.py`, `tests/test_text_parse_index_goldens.py`.
- **Changed:** markdown display parsing is source-free and copy-as-Markdown builds the exact source map lazily on first copy (2026-12-28). `parse_markdown_blocks(markdown, *, with_sources=True)` keeps eager geometry for direct callers (`with_sources=False` skips every `mdit_sources` geometry builder), while `Text(md, mode="rich")`, `Text.set_markdown`, `TextScrollArea.set_markdown`, `RichTextView.setMarkdown` and `MarkdownHelpDialog` pages display source-free and cache one source-mapped index per content generation + normalized source on the engine; layout/theme/scale/font/selection changes neither build nor drop it. `RichTextView.setMarkdown` now routes through `Text.set_markdown`, so `source_markdown()`, `selected(as_source=True)` and `copy_selection_markdown` work there and `append()` invalidates; a differing arbitrary source argument falls back to plain selected text. Duplicate `_inline_spans` calls per inline container are eliminated with identical output. Removed the unimported duplicate `engine/document_mode.py`. Tests: `tests/test_markdown_source_laziness.py`, `tests/test_text_cost_contract.py`, `tests/test_document_copy_markdown.py`, `tests/test_rich_text_view.py`, `tests/test_text_markdown_entrypoints.py`.
- **Fixed:** text index filter for table cells now uses `not spans_to_plain(spans).strip()`, matching `blocks_to_plain_text`'s `if part.strip()` for hand-built whitespace-only table cells (PR #262, 2026-12-27). Parsed markdown is unchanged (whitespace-only cells are already trimmed to empty); 16 whitespace variants exact, 8 parsed table shapes index/copy/layout/pixels identical. Tests: `tests/test_table_short_rows.py`.
- **Changed:** `ConsoleView` coalesces duplicate appearance signals (font/metrics/theme/token overrides) into one relayout pass and defers relayout while hidden until `showEvent`, flushing once before first paint (PR #263, 2026-12-27). Visible 120-line scale pair measured 38.39 -> 18.56 ms CPU / 480 -> 240 `build_text_layout` calls (-52%/-50%); hidden/never-shown consoles across scale+theme changes perform 0 calls while hidden and flush 120 calls once on show with exact pixel/row/scroll parity to a fresh view; 3 visible consoles scale cycle 366 -> 74.8 ms. One full shaping pass per visible scale change remains (visible <8 ms target not reached; no virtual-window model rewrite). Tests: `tests/test_console_stale_layout.py`, `tests/test_console_view.py`.
- **Fixed:** text index no longer emits dangling separators/segments for padded/empty GFM table cells (PR #255, 2026-12-27). `_TextIndexBuilder.add_table_cell` returns early when the cell's spans produce no text, so short/empty/ragged rows match `blocks_to_plain_text` and layout cell keys; layout/paint geometry and copy-as-Markdown source slices for present cells are unchanged. Tests: `tests/test_table_short_rows.py`; three shifted synthetic golden assertions listed in the PR.
- **Fixed:** `SimpleOptionsFlyout(parent)` constructed on an unshown host raised `AttributeError` in `hideEvent` because `_anim`/`_anchor_widget` were initialized after `BaseFlyout.__init__` triggered hide (PR #256, 2026-12-27). Initialization now precedes the base constructor with a defensive `getattr` in `hideEvent`; geometry/animation/timing unchanged. Tests: `tests/test_simple_options_flyout_parent.py`.
- **Changed:** `TextListWidget.paint_rows` paints only rows intersecting the exposed content-space clip (`event.rect()`) plus a one-row margin; full-model default remains when called without `clip_rect` (PR #257, 2026-12-27). 400-row paint measured 8.31 -> 0.47 ms CPU with `elide_to_width`/`paint_plain_block` calls 400 -> 7; 228-case base/head pixel sweep, 16-state repaint and DPR/scale/theme parity matched exactly. Tests: `tests/test_text_list_widget.py`.
- **Changed:** `IconListWidget` nav rows and `ContextMenuRow` share `_CompositeRowButton`/`_LazyRippleEffect`, deferring unused ripple/auto-repeat/marquee timers and constructor dynamic-property style churn, with the auto-repeat timer materialized on first held press (PR #258, 2026-12-27). Auto-repeat lifecycle matches plain `Button` (16 fields; base crash fixed), pixel/geometry/focus/tooltip/accessibility/signal parity verified; same-env construction improved (worker harness IconList(40) 24.0 -> 13.7 ms, ContextMenu(20) 11.5 -> 6.8 ms; verifier harness 13.9 vs 14.1 ms and 7.43 vs 7.96 ms). Tests: `tests/test_icon_list_widget.py`, `tests/test_context_menu.py`.
- **Added:** opt-in `prewarm_markdown()` in `sli_ui_toolkit.ui.widgets.text.engine.mdit_blocks` imports the vendored markdown-it parser up front (idempotent, `RLock`-guarded) so hosts can move the ~63 ms one-time import out of the first rich-document stall; default lazy path and parser output are unchanged (PR #259, 2026-12-27). Docs: `docs/user/CONFIGURATION.md` section 7. Tests: `tests/test_text_markdown_entrypoints.py`.
- **Changed:** `MarkdownHelpDialog` caches rendered heading-anchor injection and TOC markdown per section/title, and defers appearance-bus relayout on inactive help pages until activation/navigation while suppressing the duplicate active-page canvas scale slot (PR #260, 2026-12-27). Same-env 2-section scale pair measured 15.9 -> 9.4 ms CPU (layout_document calls 8 -> 2); construct 23.2 -> 22.6 ms; 10-state base/head pixel/geometry/anchor/TOC/navigation/copy parity exact. Tests: `tests/test_markdown_help_painted.py`.
- **Fixed:** hidden nested scroll areas no longer shift their lazy `_EdgeFade` rect on the next event-loop turn after a page/tab switch (PR #252, 2026-12-27). `OverlayScrollArea._sync_edge_fade` still restates colour/radius/ramp-height/overflow, but only applies `setGeometry` while visible; a new `showEvent` settles the ramp synchronously when the area is shown. Visible live resize/splitter tracking and lazy ramp creation are unchanged. Tests: `tests/test_scroll_edge_fade.py` (two offscreen regressions red on base, green on fix).
- **Changed:** markdown rendering is unified on one CommonMark+GFM parser with exact source geometry (PR #251 and #253, 2026-12-27). `parse_markdown_blocks` (markdown-it adapter plus `mdit_sources.py`) is the single implementation behind `Text(md, mode="rich")`, `Text.set_markdown`, `TextCanvasCore.set_document`, `RichTextView.setMarkdown` and `MarkdownHelpDialog`; the hand-written help-subset parser (728 lines) is retired and `parse_help_blocks` remains a thin deprecated compatibility alias returning identical blocks. Markdown-it blocks/spans carry exact `SegmentSource`/`SourceRange` geometry (including loose/nested lists, numeric-start headings, multi-line/padded/escaped-pipe code spans, single/double tilde strike, formatted image alt, setext anchors, `:::figure`, GFM short/empty table cells) for copy-as-Markdown without half-delimiters. Old help-parser-only quirks change to CommonMark+GFM behavior: literal `---` becomes `HrBlock`, backtick headings get code spans, multi-line bullets stay one list item, blockquotes lose the literal `>` text, pipe tables require a delimiter row and unescape `\|`; all changed tests are listed in the PR. Docs (`LABELS_API`, `TEXT_VIEW_API`, `API_CATALOG`, `DIALOGS_API`) state the single behavior and alias. Tests: `tests/test_markdown_sources.py`, `tests/test_text_markdown_entrypoints.py`, updated markdown/copy/view tests.
- **Changed:** rich document layout skips redundant work on unchanged state (PR #247, 2026-12-27). `TextCanvasCore._relayout_document` caches the layout result against a key covering width, document inset, body font/style, block identity and text hash, asset resolver, theme, UI scale/family, token overrides and content/theme generation counters, still calling `update()` on a hit; `RichTextView._sync_height` skips `engine.resize`/`setFixedHeight`/geometry updates when both viewport width and content height are unchanged. Same-environment offscreen measurements on `API_CATALOG.md`: fresh `RichTextView` load 316->230 ms (2->1 real layout pass), width toggle 169->86 ms (2->1 per step); canvas/label pixel hashes and heights are identical to base. Tests: `tests/test_text_layout_dedupe.py`.
- **Changed:** per-layout-pass caches in the text layout hotpath (PR #249, 2026-12-27). `build_text_layout`/`_LayoutBuilder` reuse theme colour resolutions, distinct `QTextCharFormat` templates (still copied per range so `_format_keepalive` survives returned layouts), font/line-height lookups across a pass; run bounds use an identity fast path with equality fallback; link hit boxes are built only for non-empty link ranges; `QTextLayout` shaping/wrapping is unchanged. Same-environment offscreen measurements on `API_CATALOG.md`: `layout_document` 70.99->54.22 ms (-23.6%), `Text.set_markdown` 142.82->117.88 ms, `RichTextView.setMarkdown` 130.00->106.68 ms; counters `QTextCharFormat` 3488->2773, `ThemeManager.try_get_color` 1953->3, `QFontMetricsF` 650->6; geometry/format/link/pixel SHA-256 is identical to base. Tests: `tests/test_text_layout_hotpath.py`.
- **Changed:** batched text-index and parser scanning (PR #248, 2026-12-27). `_TextIndexBuilder._append_plain` extends parallel text/style/role arrays span-wise instead of per character; `_scan_spans`, pipe-cell splitting and pipe-table parsing batch plain runs while preserving `\|` escapes, offsets and exact outputs. Same-environment offscreen measurements: `parse_help_blocks` 35.68->18.52 ms on `API_CATALOG.md` (-48%) and 138.65->88.46 ms on a 270 KB corpus (-36%); `build_text_index` improvement was reported by the worker but was flat (+/-1%) in the independent verifier environment. Verified exact base==head across 33 docs, 17 edge fixtures and 12,000 fuzz cases plus pixel/height parity. Tests: `tests/test_text_parse_index_goldens.py`.
- **Fixed:** nine remaining Windows 3.12 host-font portability failures without changing production behavior: plain wrap height now derives its 1-line expectation from the widget's own single-line `heightForWidth`; the metrics non-degeneracy check probes an installed proportional font; checkbox/radio hover-hit rows get spare width from their own size hints; the progress-bar full-label check derives width from measured text advance; and the five W4 ink-bounds raster-equality checks use the existing `pixel_parity_reason` Windows gate (measured 2 px DirectWrite offset) while keeping all geometry assertions live. Tests: `tests/test_text.py`, `tests/test_text_metrics_helpers.py`, `tests/test_w4_*_text_parity.py`.

- **Fixed:** six font-metric-fragile plain-text tests now derive their wrap width from measured `QFontMetricsF` advances and the production `wrapped_line_count` / `build_layout` instead of a fixed 80 px, so DirectWrite's glyph widths no longer break the 1-ordinary / 2-wrap-anywhere and 2-line `reserve_lines` premises on Windows; all contract assertions (line counts, ink bands, top alignment, hit-test selection) stay exact. Tests: `tests/test_button_row_wrap.py`, `tests/test_text.py`.

- **Fixed:** `Text` and `TextCanvasCore` no longer pin their Python wrappers to the `ThemeManager` / `UiMetrics` singletons through bound-method signal slots, and the canvas holds its token parent by weakref. Previously every constructed rich `Text` accumulated live Qt wrappers across GC cycles (+580 wrappers / +3900 GC objects per 20 constructions, measured 2026-12-26), which aborted the Windows 3.12 CI run during a later collection inside `_scan_spans`. Also made the three font-dependent Windows assertions portable: row-height mismatch no longer assumes a sign, the log-console markdown test sizes its host to a real content width, and the flyout card-match test derives its anchor width from the rendered row hint. Tests: `tests/test_text_weak_signal_lifetime.py`, `tests/test_console_line_position.py`, `tests/test_console_markdown.py`, `tests/test_simple_options_flyout_width.py`.

- **Fixed:** language-binding teardown now skips `language_changed.disconnect(...)` when the `ToolkitTranslationEvents` bus has already been destroyed (PySide6 6.8 interpreter-shutdown order). Previously each live binding (the shell installer plus `translatable_callback` widgets) could print `RuntimeWarning: Failed to disconnect ... "_language_changed(QString)"` at exit; the guard keeps shutdown silent in every Qt version. Tests: `tests/test_i18n_translator.py`.
- **Fixed:** a short tooltip no longer wraps inside a bubble sized for its whole line when the font's fractional advance is larger than the integer `QFontMetrics.horizontalAdvance()` (12 px Fira Mono's "Меню очереди" advances 86.25 px while the integer API reports 86). `_TooltipBubble.set_text()` now measures with `QFontMetricsF` and ceilings the max of advance and bounding rect plus the doc inset, so the pinned content width fits the laid-out line. Tests: `tests/test_tooltip_width.py`.
- **Fixed:** rich document bodies no longer scale twice under a non-unit `UiScale`. `_LayoutBuilder._body_font()` treats the stored `_body_pixel_size` as already resolved pixels (matching `set_rich_font` and the resolution contract), and `TextCanvasCore.set_body_style()` resolves its design pixel size once instead of storing it raw; a 16 px design body at factor 1.5 is stored and laid out at 24 px, not 36. Tests: `tests/test_rich_text_view.py`, `tests/test_tooltip_width.py`.
- **Added:** `ComboBox.setMaximumContentsLength(count)` caps the field's width hint at the first `count` characters of the widest item (`0` disables the cap); items keep their full text and longer selections elide with the field tooltip intact. Tests: `tests/test_combo_size_contract.py`.
- **Added:** `Text.elided_width_for(shown)` returns the smallest widget width at which an eliding `Text` paints `shown` in full; the 10 px elision padding and Qt `elidedText` rounding stay inside the widget. `elide_spans_to_width(spans, font, width)` in `ui/widgets/text/elide.py` applies the same decision to styled inline spans (`ButtonRow(html=..., elide=True)`), and an AST gate plus regression tests forbid UI modules outside `ui/widgets/text` from appending their own ellipsis or calling `elidedText` directly. Docs: `docs/user/LABELS_API.md`; tests: `tests/test_text.py`, `tests/test_elide_contract.py`.
- **Changed:** follow-ups to the F3/F4 rounded-path cleanup. `ui/inspector/code/preview.py::_PanelWell.paintEvent` now builds its path through `paint_contract.rounded_rect_path` with byte-identical AA/fill/pen output, shrinking the `ROUNDED_CLEANUP_ALLOWLIST` from 6 to 5 entries; the unused `QPainter` import in `buttons/layers/ripple.py` is removed. Corrected the `rounded_rect_path` docstring and `docs/dev/ROUNDED_AA_CONTRACT.md` §I to state that pixel identity with Qt holds only while each radius is `<= min(width, height) / 2`, documenting the oversized-radius clamp difference at `composite/deck/deck.py::paintEvent` and `helpers/underline_painter.py::_build_band_path` (with production bounds: deck geometry stays inside `min/2`; no in-tree caller uses nonzero `inset_x`) and pinning the clamp/bounds/preview parity in `tests/test_rounded_path_crisp_helpers.py`. The `manual-crisp-inset` AST detector now resolves single-assignment named numeric constants in `adjusted(...)`, `QRectF(...)` and `inset = thickness * HALF` forms, with red-on-synthetic-fixture and boundary coverage.
- **Changed:** F3/F4 rounded-path, rounded-clip and centred-stroke cleanup. Local `_rounded_rect_path` and direct `setClipPath` in `helpers/underline_painter.py` / `helpers/rounded_clip.py`, plus uniform rounded `addRoundedRect` paths, rounded `setClipPath` clips and half-pen `adjusted(0.5, ...)` / `QRectF(0.5, ...)` insets across atomics, button layers, console/deck/text-list/text-scroll, top tab bar, drag-drop overlay and CSD body now call `paint_contract.rounded_rect_path`, `set_rounded_clip` and `crisp_stroke_rect`. Pixel/geometry parity holds at UiScale 1.0 / 1.25 / 1.5; special shapes (open-bottom tab contours) and fill-only half-pixel insets are documented exceptions. The new shrink-only AST ratchet `tests/test_rounded_path_crisp_helpers.py` pins the canonical helpers and forbids new raw rounded paths, direct rounded clips and manual stroke insets. Docs: `docs/dev/ROUNDED_AA_CONTRACT.md`.
- **Fixed:** radius scaling now goes through the canonical `scaled_radius` / `scaled_corner_radii` helpers in Button (`button.py`, `painter.py`) and ComboBox (`comboboxes/_layers.py`, `comboboxes/_overlay.py`), so an explicit `0` radius stays square. `Button(corner_radius=0)` previously produced a 1 px rounded plate (`ctx.corner_radius == 1`, `ctx.corner_radii == (1, 1, 1, 1)`) because `scaled_px(0)` clamps to 1; a zero-radius ComboBox subclass likewise painted a 1 px field and dropdown clip. Nonzero radii, per-corner order and layout/hit-testing/focus rings are unchanged. Tests: `tests/test_radius_scaling_contract.py`; docs: `docs/dev/ROUNDED_AA_CONTRACT.md`.
- **Changed:** added rect-aware `paint_focus_ring_rect(widget, painter, rect, *, corner_radius=None, theme_manager=None)` in `ui/widgets/atomic/focus_ring.py` and routed all six remaining ring recipes through it: Button `FocusLayer`, combobox dropdown rows, adaptive tab strip, calendar cells, menustrip triggers and painted top tabs. The helper owns the scaled thickness, `crisp_stroke_rect` inset, AA rounded path and alpha-220 pen, so per-surface copies cannot drift on geometry or token precedence. Tests: `tests/test_focus_ring_rect_helper.py`.
- **Fixed:** Button `FocusLayer`, combobox dropdown rows and adaptive tab strips now resolve the `focus.ring` token (with `accent` fallback) instead of reading `accent` only; a host that pins `accent` to its brand ink no longer gets a brand-coloured keyboard ring on those surfaces. Mouse-focus gating, target rects, radii and debug logging are unchanged. Tests: `tests/test_focus_ring_token.py`, `tests/test_focus_ring_rect_helper.py`.

- **Changed:** metric sizing in W4/W5 widgets now calls shared helpers from `ui/widgets/text/plain.py` instead of local identity wrappers around `QFontMetrics` / `QFontMetricsF`. `plain.py` owns `line_height`, `line_box`, `text_advance`, `measured_text_width`, `measured_text_extents` and `fractional_line_extents` as behavior-preserving equivalents of the raw Qt calls; `checkbox.py`, `radio.py`, `switch.py`, `custom_group_widget.py`, `control_row.py`, `simple_options_flyout/{row,widget}.py` and `sunburst_chart/chart_widget.py` call them directly, with no layout, geometry or paint change. The seven wrappers (`_metrics` × 6, `_font_extents` × 1) are removed, taking the AST allowlist from 28 files / 88 sites to 21 files / 72 sites; `tests/test_text_layout_gate.py` now pins the six helpers as `plain.py`-owned and forbids pass-through metrics wrappers outside `ui/widgets/text/` (with red-before proof against the base-commit wrappers). Corrected the `plain.py` docstring to describe the actual `QPainter.drawText` and `QTextLayout` paint paths. Tests: `tests/test_text_metrics_helpers.py`, `tests/test_text_layout_gate.py`; docs: `docs/dev/TEXT_UNIFICATION.md`.
- **Changed:** W5 routes specialized plain-text paths onto the shared helpers: `timeline_widget/{primitives,render}.py` (elision + label/ruler paint), `sunburst_chart/{chart_widget,segment_item}.py` (center/segment elision and fit), `calendar_widget/widget.py` (cell/header/weekday paint), `atomic/text_labels.py` (`QLabel.fontMetrics()` metrics) and `atomic/custom_line_edit.py` (`QWidget.fontMetrics()` delegation). `DropZoneLabel` keeps `Label` solely as its documented base; there are no remaining internal `Label(...)` callers. AST findings in these 7 files drop from 29 to 6 (whole baseline after W3+W4+W5: 32 files/111 -> 28 files/88); the remaining sites are the input's point-baseline caret/selection `drawText`, the calendar `ui_font(pixel_size=12)` font-unit height, and the sunburst's fractional `QFontMetricsF` height/descent for `QGraphicsTextItem` centering. Painted pixels are byte-identical at 1.0/1.5 scale in both themes against frozen before/after goldens (`tests/fixtures/w5`). Tests: `tests/test_w5_specialized_text_parity.py`, `tests/w5_golden_capture.py`. Docs: `docs/dev/TEXT_UNIFICATION.md`, `docs/user/LABELS_API.md`.
- **Changed:** W4 routes control-row, flyout and atomic-control label paint/elision (`control_row.py`, `simple_options_flyout/{row,widget}.py`, `checkbox.py`, `radio.py`, `switch.py`, `custom_group_widget.py`, `progress_bar.py`, `_step_buttons.py`) through the shared `paint_plain_block` / `elide_to_width` / `measure_text_width` helpers instead of local `drawText`/`elidedText` copies. AST findings in these 9 files drop from 40 to 14 (whole baseline after W3+W4: 39 files/181 -> 32 files/111); remaining sites are sizing QFontMetrics and custom-alignment text. Geometry, hit rects, labels and painted ink are byte-identical at 1.0/1.5 scale (72-case probe + 52 parity tests); stale `drawText` catalogue entries in `tests/test_text_paint_scan.py` removed. Tests: `tests/test_w4_*_text_parity.py`, `tests/w4_label_parity.py`.
- **Changed:** W3 routes row/menu/tab/list/deck/overlay plain-text paint and elision through the shared `ui/widgets/text/plain.py` and `ui/widgets/text/elide.py` helpers instead of local `QFontMetrics` + `elidedText` + `drawText` copies. Covers `buttons/content.py` (`TextContent`, `IconTextContent`, `RowsContent` static/elided rows), `composite/context_menu/rows.py`, `comboboxes/scrollable_combobox.py`, `top_tab_bar/{bar,tab_button}.py`, `adaptive_tab_strip/tab_bar.py`, `composite/deck/deck.py`, `composite/text_list_widget.py`, `composite/menustrip/widget.py`, `buttons/layers/badge.py` and `overlays/drag_drop_overlay.py`. The AST ratchet debt in these 11 files drops from 69 to 25 occurrences: the remaining sites are rich-HTML span layout (`QTextOption`), point-baseline `drawText` with custom vertical alignment, and font-height/advance metrics with no shared equivalent. Geometry, elision, click regions and painted pixels are unchanged (verified at 1.0 and 1.5 UI scale against the raw pre-refactor paint path). Stale `drawText` exceptions in `tests/test_text_paint_scan.py` for the now-converted functions were removed by that gate's own freshness rule. Tests: `tests/test_w3_plain_text_parity.py`.

- **Added:** AST text-layout ratchet `tests/test_text_layout_gate.py` with a checked-in `tests/test_text_layout_allowlist.txt` baseline (39 files / 181 occurrences measured 2026-12-23). The pure-`ast` scanner fails new `QTextLayout` / `QTextOption` / `TextWordWrap` / `WrapAtWordBoundaryOrAnywhere` / `QFontMetrics(F)` uses, `.drawText(...)` / `.elidedText(...)` calls and bound `drawText` aliases anywhere under `src/sli_ui_toolkit` outside `ui/widgets/text/`, and fails any growth above the frozen per-file counts or malformed/duplicate allowlist rows. Contract pins assert `ui/widgets/text/plain.py` is the only owner of `wrapped_line_count` / `paint_plain_block`, that `buttons/content.py` has no local copy, and that `Text` / `TextConfig` / `ButtonRow` expose `wrap_anywhere` / `reserve_lines`. W3-W5 only shrink the allowlist. Docs: `docs/dev/TEXT_UNIFICATION.md`.
- **Added:** shared plain-text layout options `wrap_anywhere` and `reserve_lines` across plain `Text` and `ButtonRow`. `ui/widgets/text/plain.py` now owns `build_layout(..., *, wrap_anywhere=False)`, `wrapped_line_count(font, text, max_width, *, wrap_anywhere=False, reserve_lines=0)` and `paint_plain_block(...)`; `RowsContent` uses those helpers instead of its local `wrapped_line_count`/`TextWordWrap` paint branch. `wrap_anywhere=True` selects `WrapAtWordBoundaryOrAnywhere` and breaks long unspaced words; `reserve_lines=N` reserves `max(lines, N) × lineSpacing` and paints the first line at the top of the reserved block. `Text`/`TextConfig` gained append-only `wrap_anywhere`/`reserve_lines` (`setWrapAnywhere`/`setReserveLines`), `ButtonRow` gained keyword-only pass-through fields; defaults keep existing geometry and paint unchanged. Tests: `tests/test_text.py`, `tests/test_button_row_wrap.py`. Docs: `docs/user/LABELS_API.md`, `docs/user/BUTTON_API.md`.
- **Fixed:** a parentless `MinimalistScrollBar` no longer maps itself as a stillborn top-level window during construction or range / auto_hide / policy setup. Policy-driven mapping is deferred until an explicit `show()` / `setVisible(True)`, while parented bars and already-shown bars keep their live range and policy visibility; this removes the Wayland compositor busy-cursor flash when a lazily built bar is reparented into a scroll area (e.g. cold `SimpleOptionsFlyout` open). Tests: `tests/test_scrollbar_behavior.py`.
- **Fixed:** painted row text now measures through the toolkit's `measure_text_width()` normalizer instead of raw `QFontMetrics.boundingRect()`. `SimpleOptionsFlyout`'s `_PaintedLabel.sizeHint()` and no-rows `content_width_hint()` fallback, plus `ControlRow`'s owner-painted parts (`_part_text_size`, `_part_width`), now size from the same advance-plus-fudge width that `elide_to_width()` checks, so labels such as "Edge Comparison" render untruncated at the row's own size hint. Tests: `tests/test_simple_options_flyout_width.py`, `tests/test_control_row.py`.
- **Fixed:** showing a flyout with a fade no longer lets keyboard focus fall out of the opening flyout while its children are hidden behind the snapshot. `FlyoutFadeController.sync_container_visibility` now hands focus to the flyout itself on any fade opacity step (show as well as hide), so hosts that dismiss transient UI on focus-left no longer close a flyout milliseconds after it opens; the original target row regains focus when the show fade finishes. Tests: `tests/test_flyout_fade_focus_hop.py`.
- **Fixed:** scrollbar visibility state no longer gets re-triggered by unrelated layout/range/availability syncs or in-app repaints. A non-hold trigger (`HOVER_WIDGET` in the RVE policy, `HOVER_BAR` in fade presets) is consumed after opening the bar, so a `QEvent.LayoutRequest` / range / availability sync while the pointer stays over content neither restores a faded bar nor restarts its idle fade timer; a new scroll value change, pointer enter/re-enter, drag start or policy swap still reveals it. Tests: `tests/test_scrollbar_behavior.py`.
- **Fixed:** token-override audit across the toolkit's painter families (`docs/dev/TOKEN_OVERRIDES_AUDIT.md`). Every token-painting widget/dialog/window now adopts `TokenOverrideMixin` and resolves painted colours through `resolve_token` / `resolve_optional_token` (new helper) so per-instance `set_token_overrides` reaches the painted output without touching siblings; cached resolved colours refresh via `_on_token_overrides_changed()`. Widget-less variant/layout/engine helpers receive a `WidgetTokenTheme` proxy instead of reading `ThemeManager` directly. `SurfaceScrollArea` adopted the mixin in the follow-up (its surface stylesheet resolves `surface_token` per instance). `painter-token-resolve` gate coverage now spans every audited painter family (including `atomic/minimalist_scrollbar.py`) and a regression test fails new ungated `get_color` sites under `ui/`. Tests: `tests/test_token_overrides_families.py`, `tests/test_gates.py`. Docs: `docs/dev/TOKEN_OVERRIDES_AUDIT.md`.
- **Added:** `MinimalistScrollBar` adopts `TokenOverrideMixin`; its idle/hover handle colours resolve `scrollbar.handle` / `scrollbar.handle.hover` through `resolve_token(self, ...)` (drag still uses `accent`), so `set_token_overrides({...})` recolours one bar without touching sibling bars and `clear_token_overrides()` restores the palette token; theme switches and `ThemeManager.set_color` still repaint live. Tests: `tests/test_scrollbar_token_overrides.py`. Docs: `docs/user/INPUTS_API.md`.
- **Changed:** `MinimalistScrollBar` now fades opacity out (~180 ms `OutCubic`) on the mapped hide paths — idle timeout and `hide_on_leave` / `hover_fade` / `hover_hold` leave — instead of snapping `_anim_alpha` to 0. The bar stays mapped at alpha 0 so hover-after-fade still works; any show, scroll activity, hover re-entry or policy/mode switch cancels the fade and restores alpha 1.0 immediately. No-overflow, `hidden`/`always_hidden` and host-suppressed `_force_hidden` paths stay instant and unmapped, and thumb thickness still snaps. Tests: `tests/test_minimalist_scrollbar_anim.py`, `tests/test_scrollbar_behavior.py`. Docs: `docs/user/INPUTS_API.md`.
- **Added:** composable `ScrollbarPolicy` API replacing the enum-first scrollbar mode as the primary surface. `ScrollbarTrigger` (`SCROLL`, `HOVER_WIDGET`, `HOVER_BAR`, `DRAG`, `ALWAYS`), frozen `ScrollbarPolicy` (`triggers`, `holds`, `fade_seconds` with `FADE_DEFAULT`/`None`/float override, `hide_on_leave`, `hidden`, `visible_when`, guarded `on_visibility_changed`) and frozen `ScrollbarPolicyContext` (`bar`, `orientation`, `overflowing`, `hovering_widget`, `hovering_bar`, `dragging`, `scroll_activity`, `suppressed`, `active_triggers`) with presets `ScrollbarPolicy.browser/always_visible/always_hidden/scroll_only/hover_fade/hover_hold` built from the same primitive fields. Global `set_scrollbar_policy(policy|None)` / `scrollbar_policy()` apply live to existing and new bars; per-bar `MinimalistScrollBar.set_policy(policy|None)` / `policy()` / `own_policy()`; per-axis `OverlayScrollArea.set_scrollbar_policy(policy, axis=None)` / `scrollbar_policy(axis)` and `OverlayScrollbarConfig(policy=...)`. Precedence: local override > global policy; within a policy `hidden`/suppressed > predicate > overflow > triggers/holds/fade. `ScrollbarBehavior` / `set_scrollbar_behavior` / `scrollbar_behavior` remain deprecated compatibility shims mapping onto the presets. Wheel response is unchanged from #232 (immediate standard step). Tests: `tests/test_scrollbar_behavior.py`. Docs: `docs/user/INPUTS_API.md`, `docs/user/API_CATALOG.md`.
- **Added:** immediate browser/native-style wheel scrolling and a global `ScrollbarBehavior` policy. `OverlayScrollArea.wheelEvent` now applies `wheelScrollLines() * singleStep()` immediately (no glide target/easing timer, no 40 px minimum floor), moves touchpad `pixelDelta` 1:1, and routes wheel over floating overlay bars through the same path; horizontal-only strips share the helper. `ScrollbarBehavior` (`browser` default, `always_visible`, `always_hidden`, `scroll_only`, `hover_fade`, `hover_hold`) with `set_scrollbar_behavior()` / `scrollbar_behavior()` is exported from `sli_ui_toolkit.widgets` and applies live to existing and new `MinimalistScrollBar` / `OverlayScrollArea` / `SurfaceScrollArea` hosts, respecting suppressed/host-owned axes and per-bar `auto_hide_seconds`. Tests: `tests/test_scrollbar_behavior.py`, `tests/test_overlay_scroll_smooth.py`, `tests/test_overlay_scroll_wheel_stream.py`, `tests/test_scroll_wheel_parity.py`. Docs: `docs/user/INPUTS_API.md`.
- **Fixed:** Shift+click selection across every painted text surface. `SelectionState.extend_click()`/`break_chain()` now keep the existing anchor (or anchor at the pre-click caret when collapsed), move focus to the clicked position, and keep Shift out of the multi-click word/line chain. Plain `Text`, rich document (`Text(mode="rich")`, including link/image non-activation), code (`Text(mode="code")`, plus Shift+arrow/Home/End from a bare caret), `ConsoleView` and `CustomLineEdit` all share the contract. Tests: `tests/test_text_shift_click.py`.
- **Fixed:** cursor-opened context menus now place their visible card one pixel right/below the pointer with the transparent shadow margin and card padding excluded, via one shared shadow-aware cursor-placement helper. Applies to both `in_window` and `popup` surfaces across `ContextMenu.popup_at`/`show_context_menu`/`ContextMenuMixin`/`open_label_context_menu`; cards flip left/above and clamp at window/screen edges, and submenu cards anchor 2 px clear of the owner row with the same shadow-excluded contract. Tests: `tests/test_context_menu_cursor_placement.py`.
- **Fixed:** edge fades over a painted gray backdrop no longer fall back to the darker palette `Window` role (or black). `resolve_edge_fade_colour()` now resolves the palette `backgroundRole` of the nearest ancestor that actually paints its background (auto-fill, styled background, or top-level window) instead of a transparent child's reset palette; the theme's `surface.background` is the last resort before black. Toolkit painted surface hosts (`SidebarDialogShell.content_area`, `ListPanel`, `IconListWidget`, `DeckTile`, `TopTabPane`, `ProcessConsoleWidget`, `MarkdownHelpDialog`) expose `painted_surface_colour()` so an ancestor fade sees the colour they visibly fill, re-resolved on live token/theme changes. Tests: `tests/test_edge_fade_helper.py` (painted fade pixel RGB over gray dialog/palette; Base-role auto-fill; live token switch on a painted shell; `ConsoleView` fade pixels).

## 2026.12.21

- **Added:** shared clipped-edge fade helper `helpers/edge_fade.py` (PR #225, 2026-12-21). Resolves the ramp colour from the actual painted surface/plate (override, token, `painted_surface_colour()`, surface token, ancestor plate/panel, palette) and sizes the ramp dynamically from the content line height (capped at scaled 24 px, clamped to hidden overflow); `OverlayScrollArea`, `SurfaceScrollArea` and painted `ConsoleView` share one implementation. Tests: `tests/test_edge_fade_helper.py`.
- **Fixed:** text selection offsets over styled markdown captions and console row geometry (PR #226, 2026-12-21). Figure captions now index plain caption text with styled spans instead of raw `*markup*` (selection, caret and copy share the painted stream); `ConsoleView` advances rows by each visual line's actual `QTextLine` height instead of `QFontMetrics.lineSpacing`, so placement and hit-testing no longer drift after long wrapped lines. Tests: `tests/test_text_selection_geometry.py`, `tests/test_console_line_position.py`.

## 2026.12.20

### Added

- rounded-corner, anti-aliasing and crisp-hairline contract (PR #219, 2026-12-20).
  Canonical helpers in `ui/widgets/helpers/paint_contract.py` (scaled radii, AA rounded clip, crisp device-pixel
  hairlines, mask helper), fixes across widgets/windows, `docs/dev/ROUNDED_AA_CONTRACT.md`, and
  `tests/test_rounded_aa_contract.py`.

- configurable application-tooltip placement offset and edge flipping (2026-12-19).
  The visible tooltip plate sits at `PathTooltip.DEFAULT_OFFSET_PX = (12, 20)` design px
  right/below the cursor (scaled by `UiScale`) and flips above/left when it would leave the
  host bounds. Configure it with `set_tooltip_offset(x, y)` / `tooltip_offset()` (re-exported
  from `sli_ui_toolkit` and `sli_ui_toolkit.widgets`), `PathTooltip.set_offset()` /
  `offset_px()`, or `SLI_TOOLTIP_OFFSET="x,y"` (non-negative integers); tooltip bubbles are
  transparent for mouse events (`WA_TransparentForMouseEvents`). Docs:
  `docs/user/CONFIGURATION.md`, `docs/user/API_CATALOG.md`, `docs/dev/DESIGN_LANGUAGE.md`;
  tests: `tests/test_tooltip_placement.py`.

- optical minimum physical stroke for SVG icons (2026-12-19). With
  `set_icon_stroke_width(...)` set, `stroke_width_for_size(rendered_px)` raises the design-unit
  stroke to `max(stated, min(2.0, 1.3 * 24 / rendered_px))` so the stroke keeps at least
  `ICON_MIN_PHYSICAL_STROKE_PX = 1.3` physical px on small rasters (100% Windows/DPR 1, zoomed
  glyphs) while high-DPI renders keep the stated weight; `weighted_svg(..., rendered_px=...)`
  and `SvgIconEngine.paint` / `pixmap` apply it per rendered size. Docs:
  `docs/user/API_CATALOG.md`, `docs/dev/DESIGN_LANGUAGE.md`, `docs/dev/DPR_CONTRACT.md`;
  tests: `tests/test_svg_icon_optical_stroke.py`.

- `accepts_idle_arrows()` hook for keyboard navigation (2026-12-19). A widget
  returning `True` opens `arrow_gate_open()` while idle so trial dispatch reaches its
  `keyPressEvent` (a focused timeline keeps Left/Right for seeking; Up/Down stay navigation),
  and `ClickRealignCoordinator.owns_idle_arrows()` hands the first arrow after a click to it
  without forcing the keyboard focus ring. Docs: `docs/dev/NAVIGATION.md`,
  `docs/user/CHARTS_API.md`, `docs/user/INPUTS_API.md`; tests:
  `tests/test_slider_edit_mode.py`, `tests/test_nav_click_realign_single_press.py`.

- `ComboBox` owns its scaled design height and gains an opt-in
  `fit_width` / `cap_to_row` width mode (2026-12-19). Host sizing passes that
  request a height below `scaled_px(BASE_HEIGHT)` are clamped, and
  `ensure_design_height()` re-asserts the scaled design height; hosts must not
  pin the maximum height below it. `fit_width=True` (or `setFitWidth(True)`,
  `cap_to_row=True` / `setCapToRow(True)`) caps the field to
  `min(row room, enclosing QAbstractScrollArea viewport room)` on
  Resize/Show/LayoutRequest/Move/ParentChange and live scale changes; off by
  default with native geometry unchanged. Docs:
  `docs/user/INPUTS_API.md`; tests: `tests/test_combo_size_contract.py`.

- public facade exports for host-consumed internal toolkit APIs
  (2026-12-17). `sli_ui_toolkit.widgets` now exports the button extension API
  (`ButtonState`, `VariantSpec`, `CustomPalette`, `register_variant`,
  `get_variant`, `resolve_background`, `resolve_background_layers`,
  `derive_custom_palette`, `RowsContent`, `outline_width`,
  `rounded_rect_path`) and the rich-document block model/parsers
  (`InlineKind`, `InlineSpan`, `HeadingBlock`, `CodeBlock`, `ParagraphBlock`,
  `ListBlock`, `ImageBlock`, `FigureBlock`, `TableBlock`, `BlockquoteBlock`,
  `HrBlock`, `HelpBlock`, `parse_help_blocks`, `parse_markdown_blocks`,
  `parse_html_blocks`, `collect_heading_anchors`, `blocks_to_plain_text`);
  `sli_ui_toolkit.managers` exports `UiMetrics`, `AXIS_THEME`, `AXIS_SCALE`,
  `AXIS_FONT`, `APPEARANCE_AXES`, `accepts_keyboard_focus`,
  `group_visual_rows`, `is_scroll_pane`, `focus_reason`;
  `sli_ui_toolkit.icons` exports `set_icon_stroke_width` /
  `icon_stroke_width`; `sli_ui_toolkit.devtools` exposes the inspector
  extension API lazily (`InspectorWindow`, `InspectorController`,
  `WidgetInspection`, `FieldKind`, `InspectField`, `InspectLayer`,
  `InspectRegion`, `from_getters`, `from_qt_props`, `register_family`,
  `inspect_widget`, `registered_families`, `InspectSpec`, `SpecField`,
  `docs_for`). All facades re-export the same objects as the internal
  implementation modules, internal paths keep working, and importing
  `sli_ui_toolkit.widgets` does not pull `devtools`. Tests:
  `tests/test_public_api_exports.py`, `tests/test_public_api.py`,
  `tests/test_widget_count_census.py`.

- `AdaptiveTabStrip.setTabIcon(index, icon)` / `tabIcon(index)` paint a themed tab icon left of
  the label and reserve its width (2026-12-16). `tests/test_adaptive_tab_strip.py`.

- `ButtonRow.html` (keyword-only) renders an inline HTML fragment through the toolkit's existing
  HTML/CSS subset with per-span colour/style while `text` stays the plain fallback and what sizing/elision
  reads; plain rows are unchanged (2026-12-15). Tests: `tests/test_button_row_html.py`.

- `TopTabBar.set_tab_change_guard` (and the `TopTabHost`
  passthrough of the same name): a veto consulted before a user
  gesture (click, Enter/Space activation) switches tabs, so a host
  with unsaved state asks Apply/Discard/Stay before the switch
  instead of switching first and reverting after. Programmatic
  `setCurrentIndex` bypasses the guard (2026-12-14).

- the field underline's drawing gap is configurable. `CustomLineEdit` (and
  `SpinBox`/`DoubleSpinBox` through it) accept `underline_vertical_offset` (design px
  the band floats above the bottom edge) and `underline_inset_x` (design px shaved
  off each horizontal end), forwarded to `UnderlineConfig.vertical_offset` / the new
  `UnderlineConfig.inset_x` in the underline painter. Both default to the flush,
  full-width band, so existing fields paint byte-identically (2026-12-13).

- `RichTextView` markdown is full CommonMark+GFM now (via
  `markdown-it-py` tokens adapted into engine blocks, with the toolkit's own
  `:::figure` blocks and `{#anchor}` headings layered on top). Blockquotes,
  thematic breaks, task lists, strikethrough, autolinks and reference links
  render instead of degrading to plain text; the help corpus keeps its own
  controlled parser (and its copy-as-Markdown geometry) untouched.

- `ComboBox.set_chevron_muted(bool)`. The field's chevron is its affordance, and a host that lets the user
  overwrite a value the combo built needs to say so on the FIELD rather than by greying the control: the arrow is drawn
  at a lower alpha, the combo stays usable, and a value picked from it takes the line back. RVE's encoder rows use it
  while the command line is the user's own (2026-12-10).

- `ConsoleView(surface_token=..., corner_radius=..., border=...)`. The console filled and outlined its
  own plate with values fixed at construction, so a host that composes it beside a surface built on another token
  and without an outline (a table, a card) got a second plate painted inside the first, outlined, with no
  supported way to say otherwise. The host now names the token, the radius and whether the plate is outlined;
  all three default to the previous values, so a console that names none of them is unchanged.

- **`sli_ui_toolkit.devtools`: the two host-run UI audit tools, shared instead of copied.** `ui_diff` /
  `ui_compare` compare two captured builds of one interface — a page-level pixel summary, and the verdict: a
  per-widget table of geometry, text, state, visibility, icon presence, font size, painted colours and the share of
  the widget's own pixels that differ — behind a per-page ratchet (`--baseline <json>`, host-supplied; a page with no
  entry is judged at `--budget-page` and the run says which pages those were, and `--record-baseline` may only lower
  an entry and refuses a page that would grow). `nav_probe` presses real keys from a surface's natural entry through
  the `NavigationManager` graph and classifies every landing after quiescence (reachable / scrolled / off-window /
  clipped / not-scrolled / hidden / disabled / occluded / focus-fight), so a keyboard defect names the key and the
  path instead of a screenshot. They live here because both are written against the toolkit's own contracts — the
  `nav_rows.accepts_keyboard_focus` predicate, the navigation manager's arrow routing, the painter's palette roles —
  and every host that adopts the toolkit otherwise re-ports them; host data stays in the host: page tolerances
  arrive as the `--baseline` JSON, page names and the navigation map as the host's own map/scenario modules. New
  optional extra `devtools` (numpy + Pillow; `cv2` is used when the host already has it). Docstring sections
  "what it proves / what it does not" are mirrored in `docs/dev/NAVIGATION.md` §19. Tests: `tests/devtools/`
  (ratchet both directions, the fallback is announced, a refused recording leaves the table alone, a visible disabled
  control is a finding, and the package carries no host strings).

- **Text lists and context menus answer the keys a Qt user expects.** `TextListWidget` gains Home/End and
  PageUp/PageDown (a page is the rows that actually fit the viewport, measured at two heights) with the current row
  scrolled into view; `ContextMenu` gains Home/End, PageUp/PageDown and first-letter type-ahead (two identical
  letters within 600 ms search a two-letter prefix, Qt's own rule), skipping disabled rows and separators. A move
  that has nowhere to go is `ignore()`d so a host section can route it. Tests: `tests/test_text_list_widget.py`,
  `tests/test_context_menu_keyboard.py`.

- **Container widgets are keyboard reachable with focus rings and accessible names.** The top tab bar focuses its
  tabs (Left/Right move a cursor without activating, Home/End, Return/Enter/Space activate, Delete/Backspace request
  close); calendar day cells take arrows by day, PageUp/Down by month and Home/End to the week's edge, and a month
  crossing is handed to the host view while focus follows the walked date; `ListPanel` walks its host rows and
  activates through the same signal a click emits; the title bar's min/max/close buttons enter its focus order; and
  `DropZoneLabel` gains an `activated` signal on Enter/Space. Every one of them paints the toolkit focus ring on
  keyboard focus only and sets an accessible name. Tests: `tests/test_keyboard_containers.py`.

- **`TileDeck` tiles are keyboard-navigable.** Left/Right walk a visual row, Up/Down land on the x-nearest tile of
  the row above/below (`group_visual_rows`), Home/End reach the first/last tile, and a move with no target inside
  the deck is explicitly `ignore()`d so `NavigationManager` can route it to a neighbouring section. With a stage
  open, Up/Down walk the mini rail, Left enters the stage and Right returns to the rail's focused mini; Escape
  still closes it and restores focus to the opener. Arrows move focus only — never activation — and each tile
  exposes the key map as its accessible description. Focus uses the shared reason policy and the shared focus-ring
  helper; tests: `tests/test_tile_deck.py`.

- **Font roles on `UiFont`, and `ButtonRow.family`.** `UiFont.register_role(name, family)` names a face once per
  process and validates it at registration (`QFontInfo.exactMatch`, optional `fixedPitch`), so a missing face is
  loud in the one place it is named instead of resolving silently to the proportional UI face; `ui_font(family=)`
  resolves a registered role first and a literal family second, so nothing existing changes. `ButtonRow` gains
  `family` (last field, positional callers unaffected) and all four row-font resolve sites - `_row_layout`,
  `measure_height`, `_resolve_row`, `style_api._content_text_width` - go through it, so a mono column inside a
  button measures and paints in the same face.

- **`TextFacade` / `TextOptions`: one options contract for text surfaces.** `TextSize(value, unit)` states a size in
  design space (`pt` keeps its DPI meaning at every scale, `px` is already design pixels) and is resolved exactly once
  by `ui_font`; `TextOptions` declares content format (`plain|markdown|html|blocks|code`), variant, family,
  `selectable`, `context_menu`, `fit` and a translation `text_key`. `TextFacade.create/set_content/set_typography/
  selected/copy` is a thin adapter over the existing `Text` engines — no second painter and no rendering path. A
  conversion the chosen surface cannot perform raises `ValueError` instead of silently reinterpreting content;
  `surface="rich"` renders a `QTextDocument` body and rejects markdown/blocks/code. `Text` gains `copy()`,
  `selected(as_source=...)` and `set_rich_font()` so every surface speaks one selection/size protocol.
  Exported from `sli_ui_toolkit.widgets` and `sli_ui_toolkit.ui.widgets.text`. Tests: `tests/test_text_facade.py`
  (32 tests across size, format, selection/copy, fit, typography and menu). Investigation:
  `inv-toolkit-text-contract-2026-12-01`.

- **`ConsoleView` answers a right-click, and toolkit widgets now have one shared place to get a menu.**
  `ConsoleView` shows the themed `ContextMenu` composite (Copy — enabled only with a selection, Select all, Clear;
  action ids `console.copy` / `console.select_all` / `console.clear`) at the event's `globalPos()`, calling the
  existing selection/`copy()`/`clear()` API. The audit that preceded it found the plumbing copied per widget: `Label`
  and the plain `Text` path each override `contextMenuEvent` and open `label_context_menu` (a label-shaped builder,
  duck-typed by `Text`), `Button` / `ComboBox` / `CustomLineEdit` / list surfaces have no menu at all, and the
  document canvas / calendar / tab strip only emit a request signal for the host to wire. The new
  `ContextMenuMixin` (`sli_ui_toolkit.widgets`) owns the event, the popup surface, the fail-open guard and
  "second right-click dismisses the first"; a widget opts in with one `build_context_menu()` returning
  `(entries, on_triggered)`, and an empty tuple falls through to Qt's default. `ConsoleView` is the first consumer;
  every existing widget keeps its current path and public surface. Tests: `tests/test_console_view.py` (the menu on a
  real `QContextMenuEvent`, the three labels, Copy disabled/enabled, clipboard, Clear, plus a non-console mixin
  consumer and the empty-entries fall-through).

- **`TileDeck`'s frame motion, adopted from Qt's own practice** (`plan-tile-deck-motion-2026-12-04`, P1). The
  geometry animation now uses the mockup's exact `QEasingCurve.fromCubicBezier(QPointF(.22, 1), QPointF(.36, 1))`
  (`OutQuint` where PySide6 predates 6.12), and its duration is derived from `SH_Widget_Animation_Duration`
  (the 200 ms desktop default maps to 360 ms, clamped to 320-400; a hint of 0 places in one pass). `DeckTile` gains a
  `morph` Qt property: icon scale and label/header alpha are PAINTED from it, so content fades in with the frame
  instead of popping, with no `QGraphicsOpacityEffect` offscreen pass. The stage panel is laid out once at its
  FINAL box and clipped by the growing tile instead of being re-laid out at every intermediate width; the rail is a
  sibling column beside the stage. Retargeting keeps `stop() -> setStartValue(current) -> start()` (a second click
  mid-flight never jumps from the creation start). The face icon is now rasterized through
  `normalized_icon_pixmap(..., dpr=painter_dpr(p))`, so a fractional-scaling window gets the device's ratio rather
  than the application's. Tests: `tests/test_tile_deck.py` gains the curve/duration, morph, retarget, final-panel-box
  and rail-column rows.

- **`TokenOverrideMixin` + `resolve_token(widget, key)` — one widget's colour, without the whole theme.** A colour
  override was either a one-off widget attribute (`Text(color_token=)`, `Button(background_color=)`,
  `CustomLineEdit(underline_color=)`) or global (`ThemeManager.set_color`, which repaints every widget painted with
  that token), so "this ONE combo's hover is different" had no expression. A widget that paints from tokens can now
  carry its own map — `set_token_overrides(mapping)`, `token_overrides()`,
  `clear_token_overrides(name=None)` — and the painters read through `resolve_token`, whose order is explicit
  constructor/setter colour > instance override > family token > `NEUTRAL_TOKEN_FALLBACK` (`#808080`; a key neither
  the widget nor the palette defines logs once per key instead of painting a silent black). Values are `QColor` or a
  colour literal; a palette key is rejected with a warning, because remapping a token for one widget is this map
  while remapping it for every widget is a theme write. The map is repaint-only (`update()`, no palette mutation), so
  two instances of one widget differ, a sibling keeps the family token, and a theme switch keeps the override.
  Adopted: `Button` (its `background_color` / `set_background_color` now write `Button.BACKGROUND_TOKEN`, so
  `getBackgroundColor` and `set_token_overrides` are one API), `CustomLineEdit` (text, plate, border, placeholder,
  selection wash and all three underline states; an explicit underline colour still wins — and `SpinBox` /
  `TimeLineEdit` inherit it through that paint path), `CheckBox` (outline, label, hover/pressed plate, checked fill
  and glyph), `Switch` (track, hover wash, knobs, label) and `Slider` (groove, value fill, thumb); the remaining
  families adopt the mixin as they are touched. The
  state reads that were a one-line `ThemeManager.get_color` swap now go through the resolver; the ones that keep a
  pre-token palette fallback consult the instance map first and keep their fallback. Docs: `docs/user/INPUTS_API.md`
  (priority order + adoption list), `docs/user/API_CATALOG.md`. Tests: `tests/test_token_overrides.py` (14 test
  functions, 26 cases — the
  lookup order, two instances per adopted widget sampled as pixels in both themes, the override surviving a theme
  switch, `clear_token_overrides` restoring the family token, a typo'd key logged once and ignored, a palette key
  refused as a value, the read-only map, the mixin's merge/repaint/clear contract, and `ThemeManager` palettes
  byte-equal after overrides in both themes; all red on the base tree, where the module does not exist).

- **Seventh gate rule: `token-ownership` — a widget family may not paint with another family's palette keys.**
  The colour-token investigation found a family borrowing its states from a neighbour (`input` reading `dialog.text`,
  `checkbox` reading `dialog.button.hover`, `progress` and `slider` reading `dialog.*`), which leaves neither family
  able to restyle its own widget, and `draw_bottom_underline` hard-coding `button.default`/`button.primary`. The rule
  resolves a file's family from its path (`TOKEN_FAMILIES`, 25 fragments — `buttons/`/`comboboxes/` → button,
  `atomic/spinbox` → input, `dialogs/` → dialog, …), lets `accent`/`link`/`separator.*`/`shadow.*`/`surface.*` and
  the Qt palette roles through as neutral, and reports a literal key from any other family. An f-string key
  (`f"{prefix}.border"`) is judged through the literal `prefix` / `token_prefix` assignment it is built from
  (`token-ownership-dynamic`), and reported as `token-ownership-unresolved` when the prefix is a parameter or an
  attribute with no literal in the file. A file maps to no family unless it declares one with
  `# token-family: <name>`, so a helper or a new widget tree states its ownership instead of borrowing silently. The
  palette module is exempt by basename, like `qcolor-at-import`. The library's current 181 borrows (158 literal, 1
  dynamic, 22 unresolved across 61 files) are accepted debt in `tests/token_ownership_baseline.json`, regenerated by
  `--write-baseline` and ratcheted per file by `tests/test_gates.py::test_token_ownership_baseline_is_not_exceeded`
  — it may only shrink. `docs/user/GATES.md` documents the ownership rule, the neutral set, the comment override and
  the baseline policy. Tests: `tests/test_gates.py` (+30 — cross-family and same-family, neutrals, the comment
  override in both directions, a dynamic prefix that stays home and one that borrows, the unresolved report, prose
  f-strings and prose-shaped declarations, the palette exemption, the family map, the baseline ratchet).

- **Every control family now owns its own state tokens** (`FLUENT_LIGHT` / `FLUENT_DARK`, 29 new keys each; the two
  palettes stay key-for-key identical). Until now `input` owned exactly one palette key (`input.border.thin`) while
  `button` owned 23, so each control borrowed another family's state token to paint its own states — a checkbox
  hovered with `dialog.button.hover`, a slider drew its filled portion with `accent`, a switch's track hover was the
  dialog button plate, and the menu strip had no `menu.*` family at all. A host therefore could not restyle one
  control without repainting its neighbour. The new keys, per family:
  `input.background`, `input.border`, `input.text`, `input.text.disabled`, `input.placeholder`, `input.underline`,
  `input.underline.focused`, `input.underline.disabled`, `input.selection.background`;
  `checkbox.text`, `checkbox.text.disabled`, `checkbox.border`, `checkbox.background.hover`,
  `checkbox.background.pressed`;
  `switch.track.hover`, `switch.track.disabled`, `switch.text.disabled`;
  `slider.track.filled`, `slider.track.hover`, `slider.track.disabled`, `slider.thumb.disabled`;
  `list_item.text.selected`, `list_item.text.disabled`, `list_item.background.focused`;
  `menu.background`, `menu.text`, `menu.text.disabled`, `menu.separator`;
  `titlebar.menu.text`. No widget was migrated in this change — the keys are additive, and the existing painters keep
  reading what they read today until their own migration lands. Value rules (also in `docs/dev/DESIGN_LANGUAGE.md`,
  §"Control state ownership"):
  - text pairs read on the plate their own family owns — `input.text`/`input.text.disabled`/`input.placeholder` on
    `input.background`, `menu.text`/`menu.text.disabled` on `menu.background`, `checkbox.text`/`switch.text` on
    `surface.background`, `list_item.text.selected` on `list_item.background.selected`, `titlebar.menu.text` on
    `titlebar.background`. Enabled pairs clear AA 4.5:1; disabled pairs may sit below it but stay visibly dimmer than
    the enabled token (disabled checks are 2.0:1-floor + ordering assertions in `tests/test_contrast.py`);
  - `input.underline` is the idle line, `input.underline.focused` the accent, `input.underline.disabled` dimmer than
    idle; `input.selection.background` is an alpha selection wash (`#330078D4` / `#4D0096FF`) that composites over the
    field, like `button.default.background`;
  - hover/pressed step one plate away from the base in the direction the shipped `button.*`/`list_item.*` pairs take
    (light darkens, dark lightens); `menu.separator` follows `separator.color`;
  - no new colour families: the focus/disabled fills are the existing `accent` washed over the family's own plate.

  Measured ratios (light | dark): `input.text` 16.48|10.62, `input.placeholder` 4.61|5.03, `input.text.disabled`
  2.68|3.30, `checkbox.text` 16.48|10.62 (disabled 2.68|3.30), `switch.text` 16.48|10.62 (disabled 2.68|3.30),
  `list_item.text.selected` 4.53|4.53, `list_item.text.disabled` 2.68|2.73, `menu.text` 16.48|10.62 (disabled
  2.68|3.30), `titlebar.menu.text` 9.07|8.46, `input.underline` 3.32|3.59 → `input.underline.focused` 4.53|4.59 →
  `input.underline.disabled` 1.54|1.60. Tests: `tests/test_theme_token_parity.py` (+2 families — every declared key
  present and valid in both palettes, both palettes exposing the same key set, plus per-key resolution through
  `ThemeManager` in both themes) and `tests/test_contrast.py` (+14 parametrized cases — 7 new AA text pairs, the
  disabled ordering/floor, the underline state ordering with `input.underline.focused == accent`, and the
  hover-steps-away + `menu.separator == separator.color` rules).

- **`MenuStrip` — the title-bar menu row every host was writing by hand.** The toolkit documented that it "does not
  know about menus", so BlinkTable grew `csd_menu_strip.py` (~640 LOC) plus its presenter (~1179 LOC) to get File/Help
  triggers whose dropdowns carry a label, a right-aligned shortcut and disabled/danger rows. All of that already exists
  in the toolkit: `ContextMenu` with sections, separators, checkable/danger rows, shortcuts and submenus. The new
  `sli_ui_toolkit.widgets.MenuStrip` is the missing row: `MenuStrip(parent, *, surface="in_window")` builds one ghost
  `Button` per host-supplied menu and opens that menu's `ContextMenu` anchored bottom-left-to-top-left under its own
  trigger through the in-window overlay. Entries are the EXISTING `ContextMenuEntry` models — no second menu model —
  so `ContextMenuAction(text_key/shortcut/checked/enabled/danger/children)`, `ContextMenuSeparator` and
  `ContextMenuSection` work unchanged. API: `add_menu(title, entries, *, text_key, icon, tooltip, enabled,
  on_triggered)`, `set_menus(MenuStripMenu | (title, entries))`, `menu_titles()`, `menu_count()`,
  `reveal(action_id, *, pulse=True)`, `close_menu()`, `current_menu()`, `clear()`, `navigation_section(tag=...)`, plus
  the `actionTriggered(str, object)` signal. Only one dropdown is open at a time; clicking the same trigger again, Esc
  or an outside click closes it (the last two via `ContextMenu`/`FlyoutManager`; the trigger honours the manager's
  `_suppress_next_context_menu` handshake so a second click toggles instead of close-then-reopen).
  `navigation_section()` returns a `ToolbarRowsSection` over the triggers for the host to register — the strip never
  registers globally. Left/Right walk triggers, Down/Enter open, Esc closes; Down is handled on the trigger itself, so
  it works with and without a host-registered section (the section's synthetic-key trial dispatch reaches the same
  handler). `reveal` opens the owning menu for a command-palette/shortcut pointer and returns the row; the row now has
  `ContextMenuRow.pulse()` (a transient hover-background flash with a row-parented timer) for that cue. Titles accept a
  `text_key`, and `retranslate` re-resolves titles plus the open menu's keyed rows (the dropdown is reparented into the
  window overlay, so the strip hands its translator over explicitly instead of relying on the parent walk). No QSS, no
  host strings: the trigger look is the ghost title-bar convention, painted by the button pipeline.
  `docs/user/CONTEXT_MENU_API.md` (new MenuStrip section), `docs/user/WINDOW_CHROME_API.md` (the "toolkit does not know
  about menus" claim and the hand-written leading-widget example) and `docs/user/API_CATALOG.md` updated. Tests:
  `tests/test_menustrip.py` (24 — titles, `set_menus` forms, rows with shortcut/disabled/danger, separators and section
  titles, submenu branch, one-open-at-a-time, trigger toggle, outside click, action signal + per-menu callback, reveal
  incl. unknown/submenu child/switching menus, pulse decay, Left/Right via `NavigationManager`, Down/Esc with and
  without a section, Enter, empty strip, clear, translation keys for titles and rows, invalid surface), red-before: the
  module and the `widgets` exports do not exist on the base tree, so the file fails at import.

- **`ControlRow` — the labelled control row both hosts were building by hand.** BlinkTable's `DialogActionBar`,
  its labeled directory/filename field row and its 665-LOC `ValueSliderRow`, plus REAL-Video-Enhancer's
  `_row_checkbox`, all re-implemented the same three pieces: a title, a control and an optional caption below.
  `sli_ui_toolkit.widgets.ControlRow(control, *, label=None, hint=None, units=None, label_variant="group-title",
  orientation="vertical", parent=None)` composes any toolkit widget (or a plain `QWidget` composite) under a title,
  with an optional `caption`-variant hint underneath and an optional units suffix after the control. The default
  `vertical` stacks label / control / hint; `horizontal` puts the label in a left column whose width is
  `LABEL_COLUMN_WIDTH` design px re-read through `scaled_px()` on every scale/font change (`connect_ui_metrics`,
  no import-time scaled value and no double scaling). `set_control(control)` swaps the hosted widget and releases the
  previous one (removed from the row and reparented to `None`, never deleted, so a widget pool survives);
  `control()`, `set_label()`, `set_hint()` and `set_units()` are the rest of the surface — an empty part is hidden
  rather than left as dead space. The title/hint/suffix are `Text` widgets (`Text` variants drive typography), so the
  module contains no `setStyleSheet`, no palette literal and no host string. Tests: `tests/test_control_row.py`
  (13 — both orientations, label/hint/units present and hidden-then-shown, `set_control` swap + release, real
  `CheckBox(row=True)`/`ComboBox`/`Slider` and a plain composite inside, label column at factors 1.0/2.0/1.5/1.0
  proving one scale per change, the public exports, and an AST check for stylesheets), red-before: import of
  `ControlRow` absent on the base.

- **`sli_ui_toolkit.gates` — the toolkit's host-facing UI conventions as a runnable, PySide6-free AST checker.** Both
  hosts independently re-derived the same rules (BlinkTable's `tests/contracts/`, REAL-Video-Enhancer's
  `harness/scripts/ui_gates.py`) because the library's contract tests are hard-wired to `src/sli_ui_toolkit` and cannot
  judge a host tree. `python -m sli_ui_toolkit.gates <paths...>` (default: the current tree) parses source text without
  importing it and reports `Finding(rule, path, line, message)` for six rules: `toolkit-qss` (`setStyleSheet` on a
  resolved toolkit widget, with an *unresolved* receiver reported rather than passed), `raw-chrome-px` (bare design
  numbers in `setFixed*` / `setMinimum*` / `setMaximum*` / `resize` / `QSize` / `setContentsMargins` / `setSpacing`;
  `0`, `1` and `QWIDGETSIZE_MAX` are structural), `double-scaled-px` (`scaled_px(scaled_px(x))` and
  `Button(size=scaled_px(...))`), `qcolor-at-import`, `empty-stylesheet` and `silent-swallow`. The CLI takes `--json`,
  `--rule NAME` and `--baseline PATH` (a per-rule, per-file count ratchet: shrinking passes, a grown count or a file not
  in the baseline fails), with `--write-baseline` to install one; exit codes are 0 clean, 1 findings, 2 scan error. The
  rules are importable (`check_source` / `check_paths` / `findings_to_counts` / `baseline_violations`) for a host's own
  pytest run. Docs: `docs/user/GATES.md` + one `API_CATALOG.md` row. Tests: `tests/test_gates.py` (35 — per-rule
  fire/clean fixtures, receiver resolution, baseline shrink/grow/new-file cases, a fixture-tree CLI run, and a
  subprocess that imports the package with `PySide6` blocked). Smoke run on this tree reports the library's current
  debt for the baseline to absorb (palette `QColor`s and defensive `except: pass` dominate); none of it was fixed
  here.

- **`ToolbarRowsSection` can hand one row slot to a nested section — a grid between rows stays inside one navigation graph.** A host that needs a 2-D grid *between* toolbar rows (BlinkTable's recent-colours picker) had no library shape for it: registering the grid as a second `NavigationSection` made its vertical edge hand off to `NavigationManager._neighbor`, i.e. to the other section's `focus_first`/`focus_last` (the whole picker's outer edge), so the host swapped the dialog's section for a subclass. `ToolbarRowsSection.add_sub_section(row_index, section)` walks that slot as `section` instead of as one row: the parent still owns the nested widgets (one graph node — `_neighbor`, the modal ceiling and the flyout-owner path are untouched, and the nested section must **not** be registered), the slot's Up/Down edges land on the rows at `index - 1` / `index + 1`, Left/Right declined inside the nested section are consumed instead of falling through to the parent's flat x-walk, and `extra_keys` unions the nested sections'. `AutoNavigationSection` gains `yield_at_edges=False`: a standalone dialog section still consumes its edges, while a nested one yields so the parent resumes its row walk. Sections without sub-sections are unchanged (`_walk()` is then just the rows). Docs: `docs/dev/NAVIGATION.md` §5 plus the `navigation_sections` module docstring design note (why nested registration over a delegation protocol, and why no third registry). Tests: `tests/test_nav_nested_section.py` — grid slot entry/edges, horizontal containment, the no-sub-section base walk, and a negative index.

- **The public modules now carry the names hosts already reach through `sli_ui_toolkit.ui.*`.** One host had 274
  import lines through internal paths (16.6% of its toolkit usage), and several toolkit capabilities had no public
  path at all: `sli_ui_toolkit.managers` carried neither `connect_ui_metrics` nor `resolve_keyboard_focus`, and nothing
  public exported `settle_layout`, `PendingSettle`, `settle_on_paint`, `paint_focus_ring`, `TextScrollArea`,
  `BaseDialog` / `setup_dialog_scaffold` / `auto_size_dialog`, `WheelScrollPolicyMixin`, `attach_in_window_widget`,
  `configure_popup_widget`, `bind_popup_transient_parent` or `ToolkitDragDropService`. `sli_ui_toolkit.managers` gains
  `connect_ui_metrics`, `resolve_keyboard_focus`, and the reflow pair `settle_layout` / `PendingSettle` /
  `settle_on_paint` — managers is their coherent home rather than `widgets`: `SettleGate` already lives there, and
  `pending_settle`'s own module docstring frames it as the companion of `settle_layout` (mechanism B/C of the same
  one-frame-transient class), not as a widget. `sli_ui_toolkit.widgets` gains `paint_focus_ring`, `TextScrollArea`,
  `WheelScrollPolicyMixin`, `BaseDialog`, `setup_dialog_scaffold`, `auto_size_dialog`, `ToolkitDragDropService`,
  `attach_in_window_widget`, `configure_popup_widget` and `bind_popup_transient_parent`. Every public name is the very
  same object as its internal source (no wrapper class, no copy), so `isinstance` checks, singleton lookups and
  `_keyboard_focus` plumbing stay unified between the two paths. Nothing was removed or renamed: the internal imports
  keep working, and no deprecation warning is emitted because the public path *is* the internal object rather than a
  shim. `docs/user/API_CATALOG.md` gets one row per name (a new "Popup, In-Window & Drag-Drop Surfaces" section holds
  the popup/attach/dragdrop group; `TextScrollArea`'s existing row now names the public import). Tests:
  `tests/test_public_api.py` — 15 identity assertions (`is` against the source module) plus a fresh-interpreter
  star-import per name; red-before on the base tree: `from sli_ui_toolkit.widgets import paint_focus_ring` and
  `from sli_ui_toolkit.managers import PendingSettle` both raise `ImportError`.

- **`MessageDialog`, `TextInputDialog` and `DialogActionBar` — the toolkit's own message/confirm and text-input dialogs.**
  Each host had written its own on top of `BaseDialog` (BlinkTable's `AppMessageDialog` in 15 files plus its
  `AppTextInputDialog`, REAL-Video-Enhancer's `ConfirmPopup`/`RegularQTPopup` family), so the same 400-800 LOC were
  duplicated outside the toolkit. `MessageDialog.show_message(parent, title, text, *, kind, checkbox_text, ok_text,
  cancel_text, default, destructive) -> MessageResult(ok, checked)` returns the "don't show again" state, with
  `information`/`warning`/`critical` (one-button acknowledgements) and `question(...) -> bool` conveniences.
  `TextInputDialog.get_text(parent, title, prompt, text="", *, ok_text, cancel_text, placeholder, validator)` keeps
  `QInputDialog.getText`'s `(text, ok)` shape; an invalid `QValidator` value keeps the dialog open. Both sit on
  `BaseDialog` (host keeps applying its frameless decorator), paint the `dialog.background` token, use `Text` for the
  body/prompt and `CustomLineEdit` for the field, and share `DialogActionBar` (`.primary`/`.secondary`, `accepted`/
  `rejected`, optional `destructive` tint from `progress.error`). Escape cancels, Enter activates the dialog's
  `default` button; no QSS, no `QMessageBox`/`QInputDialog`/`QLineEdit`. Tests: `tests/test_message_dialog.py` +
  `tests/test_text_input_dialog.py` (25 — accept/cancel/Escape/Enter, checkbox and `question` returns,
  `get_text` `(text, ok)`/`("", False)`, validator gate, action-bar signals, a sampled pixel proving the
  `dialog.background` token with `surface.background` set to a different colour, AST check that the stock widgets are
  not imported).

- **The splitter's one-device-pixel divider is published, not private to the sidebar dialog.** `QSplitter` inside
  `src/sli_ui_toolkit` existed only as `dialog_shell._SidebarDialogSplitter` and was reachable only through
  `SidebarDialogShell(resizable_sidebar=True).splitter`, so hosts that need a resizable two-pane layout painted their
  own separator (BlinkTable's help and video-editor dialogs, a hand-painted band in the gallery) and could not
  reproduce the part that matters: a divider exactly one **device** pixel wide at any `devicePixelRatio`
  (`dialog.border` over `surface.background`), centred in the handle. `sli_ui_toolkit.widgets` now exports
  `Splitter` / `SplitterHandle` (`ui/widgets/composite/splitter.py`): the handle paints that strip through the public
  `hairline_rect()` geometry helper and re-reads both tokens on `theme_changed`; the handle width is design px
  re-resolved through `UiScale` on every factor change (`set_handle_width`, default 6); both orientations, inherited
  `setSizes`/`sizes`, `setChildrenCollapsible` and `splitterMoved` work unchanged, and a left double-click on the
  handle resets the panes to equal shares (`reset_sizes()`). `SidebarDialogShell` now uses this class — the private
  copy is deleted, its geometry (6 design px handle, non-collapsible, 200-px sidebar) is unchanged. Tests:
  `tests/test_splitter.py` (18 — one device cell at DPR 1.0/1.5/2.0 in both orientations, scale-following handle
  width, theme re-read, `setSizes` round-trip, collapse to 0 and the non-collapsible minimum, double-click reset,
  right-button double-click ignored, and the shell exposing the public class).

- **`ProgressBar` — the standalone painted progress bar both hosts were hand-painting.** BlinkTable subclassed
  `QProgressBar` and repainted it in an export dialog; REAL-Video-Enhancer draws a thin bar inside a list-row painter.
  The toolkit only had `ToastProgressBar` (toast-only, token names as constructor arguments). The new
  `sli_ui_toolkit.widgets.ProgressBar` is a `ThemedWidget` with `setValue`/`setRange`, an indeterminate mode driven by
  one timer that stops while hidden and on `setIndeterminate(False)`, `normal`/`success`/`error` states, opt-in
  centred text (`text=None` paints nothing), a design-px `height` (default 6) resolved through `UiScale` in
  `sizeHint`/paint, and no stylesheet or `QProgressBar` base. Palette: added `progress.fill` (absent entirely),
  `progress.success` (a host already read it — the missing token made its success chunk resolve through
  `try_get_color` to a fallback instead of the designed green) and `progress.error`, in both light and dark palettes,
  each readable on `progress.track.background`. Tests: `tests/test_progress_bar.py` (31 — determinate ratio sampled
  from the tokens in both themes, the three states, range clamping and inverted ranges, timer stop/start on
  hide/show/`setIndeterminate(False)`, a tick moving the chunk and not the value, text opt-in, scale-aware size hint).

- **`CheckBox` emits `stateChanged` on every state change, and can take a row shape.** The signal existed but was
  wired only into `setCheckState`, so a click, `Space` or `setChecked` announced `toggled` alone — a host listening for
  `stateChanged` (Qt's own seam, and the only one that can express `PartiallyChecked`) saw nothing from the paths users
  actually take. Every path now funnels through one `_apply_check_state` seam and fires exactly once per real change,
  never for a no-op, in the order a stock `QCheckBox` uses on that path (measured on QCheckBox 6.12, which the test
  doubles as the oracle for): a gesture and `setCheckState` announce `stateChanged` after `toggled`, a `setChecked`
  write before it (Qt emits it from `checkStateSet`). The tri-state cycle is unchanged in payload
  (`Unchecked/Partially/Checked` = 0/1/2) and still collapses on a bool write.
  `CheckBox(..., row=True)` releases Button's standalone 36x36 square — no minimum width, `QWIDGETSIZE_MAX` maximums,
  horizontal `Minimum` / vertical `Fixed` policy — so a settings row can stretch the control at its one-line height
  instead of the host rewriting the minimums, maximums and size policy itself (REAL-Video-Enhancer's
  `advanced_settings` shim, duplicated in five places, is the caller this deletes). Default geometry and look are
  untouched. Tests: `tests/test_checkbox_statechange_row.py` (9 — click, `Space`, `setChecked`, repeat write,
  `setCheckState`, the tri-state click cycle, partial collapse and the no-op, plus the row shape and the unchanged
  default), red-before on the pre-change tree (5 failed / 4 passed: the signal cases saw no `stateChanged`, `row=` was
  a `TypeError`).

- **Popup-surface `ContextMenu` now warns when the host window owns a QRhiWidget.** The library ships `context_menu_surface="popup"` (a real `Qt.Popup`
  top-level whose QWidget parent is the host window) and says nothing about the documented compositing killer next to it: on Wayland/XWayland with NVIDIA
  that combination breaks the window's compositing (in-window translucent surfaces such as toasts and flyouts render opaque, existing QRhiWidgets slow
  down) — the reason BlinkTable recorded `inv-2026-10-06-ql-rhi-menu-first` and REAL-Video-Enhancer removed its only `Qt.Popup` (`f471d71f`). The first popup
  menu opened in such a window now logs ONE `logging` warning (`ui/popup_surface.warn_popup_mode_with_qrhi_widgets`) naming the QRhiWidget subclasses
  present and the `in_window` alternative; in-window menus and windows without QRhiWidgets never warn, and the menu still opens in the requested mode.
  `docs/user/CONTEXT_MENU_API.md` carries the same constraint in prose. Tests: `tests/test_popup_surface_qrhi.py` (4 — popup warns once across two opens,
  the global `context_menu_surface="popup"` path warns too, in-window never warns, no-QRhiWidget window never warns), red-before: 2 failed / 2 passed.

### Changed

- one active text selection and consistent context menus across toolkit text surfaces (PR #220, 2026-12-20).
  Selecting in a plain/rich/code `Text`, `TextScrollArea`, `RichTextView` or `ConsoleView` now clears the previous
  surface's highlight through a shared selection coordinator; every non-empty selectable surface opens the shared
  toolkit context menu (`Text.set_context_menu_builder` supports host entries, `RichTextView` keeps its Copy / Select
  all / Copy all menu). `ContextMenuMixin` and the label/text menu helper now follow
  `configure_toolkit(context_menu_surface=...)` (in-window by default, parented to the window/overlay so a scroll-area
  child cannot clip it); hover cursors are reset on leave/hide. Popup mode is documented as experimental — it is not
  verified across window managers and can corrupt compositing, especially with QGraphics widgets/effects. Docs:
  `docs/user/CONTEXT_MENU_API.md`, `docs/user/FLYOUT_SYSTEM.md`, `docs/user/CONFIGURATION.md`,
  `docs/user/API_CATALOG.md`; tests: `tests/test_text_selection_context_menu.py`, `tests/test_console_view.py`.

- `SunburstChartWidget` and `CalendarWidget` completed and refactored (PR #221, 2026-12-20).
  Sunburst retains segment/center label wrappers across repaints and theme changes, honours
  `is_clickable`/`is_disabled`/`tooltip`/`value_text`, emits scene-coordinate hover signals, follows live theme changes
  and validates degenerate segments/empty scenes. Calendar localizes month titles, normalizes malformed view models,
  sparse days and out-of-view focus, paints hover over plated days with disabled/unavailable gating, adds size hints
  and fixes the focus-ring radius. The demo no longer adds its own segment labels. Docs:
  `docs/user/CHARTS_API.md`; tests: `tests/test_sunburst_chart.py`, `tests/test_calendar_widget.py`,
  `tests/test_demo_gallery.py`.

- the gallery demo was revived and expanded on the current public API (PR #218, 2026-12-20).
  `python -m demo` now builds all 14 pages with EN/RU translations, a real bounded Python process in
  `ProcessConsoleWidget`, responsive cards/typography, a host overlay layer for in-window menus, working ListPanel
  rows and TimelineWidget/StripBand removed from the demo; pinned by `tests/test_demo_gallery.py`.

- overlay scrollbars now show and hold while the pointer is anywhere over the scrollable area (PR #212, 2026-12-20).
  `OverlayScrollArea` and `MinimalistScrollBar` register with the application-wide `HoverCoordinator`, whose
  `setHoverActive` callback maps the global cursor against the widget tree instead of relying on which child owns the
  hover event, so auto-hide bars stay visible over nested child widgets as well as the empty viewport on Linux, Windows
  and macOS. Tests: `tests/test_minimalist_scrollbar_anim.py`, `tests/test_hover_coordinator.py`.

- tooltip hover lifecycle hides instead of following the cursor (2026-12-19).
  Instant hand-over between neighbouring widgets is removed: pointer movement beyond
  `PathTooltip.MOVE_HIDE_THRESHOLD_PX` (3 design px, scaled) hides a shown bubble or cancels
  a pending show, and Enter/Leave hide immediately; the next stationary hover pays the full
  show delay. `session_active()` is true only while a bubble is visible, and
  `defer_hide_tooltip()` is a deprecated alias for `hide_tooltip()`. Docs:
  `docs/dev/DESIGN_LANGUAGE.md`; tests: `tests/test_tooltip_session.py`.

- Windows/DirectWrite raster baselines and host-portable raster tests (2026-12-19).
  Added `tests/fixtures/raster/directwrite/` ratchet budgets for console engine paint (DPR 1/2)
  and marquee strip phases; raster-parity probing keeps rendered images alive across
  `bits()` on PySide6 6.11, and console wrap/point-map, gesture, slider-edit, caret and
  baseline tests assert against shown layout/font metrics and native path spellings. Docs:
  `docs/dev/DPR_CONTRACT.md`.

- `Text` mode `"document"` is renamed to `"rich"` (2026-12-15). The mode is the read-only rich-document
  surface — markdown, the HTML subset, or pre-parsed blocks — not markdown-only; the old `"document"` value is now
  rejected by mode validation. Toolkit call sites, tests, docs and host usages in BlinkTable and RVE are updated.

- read-only rich panes (`Text(mode="rich")`, `RichTextView`) no longer paint a blinking insertion
  caret or run the caret blink timer after a click (2026-12-15). A click still focuses the pane for selection, copy
  and links, matching read-only browsers/PDF/text viewers where caret browsing is opt-in; editable code mode keeps
  its caret. `tests/test_document_caret.py` pins the no-caret pixel contract.

- `TileDeck.resizeEvent` skips the tile placement pass when a grid resize leaves every target box
  unchanged, and the painted `TopTabBar` path gains `TabStyle` resting/hover plate tokens, readable selected-ink
  fallback, vertical inset and width slack plus `tabRect`/`tabSizeHint` geometry accessors for hosts (2026-12-15).

- toolkit widget-count reduction across the painted control surface
  (2026-12-15): `StepButtonsMixin` paints its gutter arrows in the host (no
  child `StepButton` widgets); `TopTabBar(painted_tabs=True)` paints tabs in
  the bar and `TopTabHost` resizes/settles only the current page (hidden pages
  are fitted synchronously on switch); `DeckTile` creates close/add/scroll/panel
  chrome lazily and paints optional static face/header images via
  `set_face_image`/`set_header_image`; `AdaptiveTabStrip` paints close glyphs
  and hit regions without per-tab slot/Button children (real `setTabButton`
  widgets remain supported); `CalendarWidget` paints one hit-tested day/month/
  year surface with zero child day/month/year widgets (`CalendarDayButton` is a
  compatibility export only); `MenuStrip` paints trigger regions with no
  per-menu Button children; `CustomTitleBar`/`ToastNotification`/
  `ProcessConsoleWidget` drop visual-only wrapper widgets;
  `SimpleOptionsFlyout` rows and `ControlRow` paint their labels in the owner
  (`ControlRow.ensure_text_widget(part)` still materialises a real `Text`);
  `OverlayScrollArea` builds `_EdgeFade` only on first real overflow. Public
  APIs and fallbacks are preserved; a new widget-census registry classifies
  every public widget class.

- painter token reads across the adopting families now
  resolve through `resolve_token`, so per-instance overrides reach
  the parts that used to read the palette directly: button
  background hover/pressed/border, badge, divider, focus ring,
  underline and text content, radio indicator, combo dropdown slot
  layers (resolved on the owner combo), and the spinbox step gutter.
  `ProgressBar` adopts `TokenOverrideMixin` (2026-12-13).

- the combo field layers resolve their `input.*` tokens
  through `resolve_token`, so the generic per-instance token
  overrides (`set_token_overrides`) pale or recolour one field
  without disabling it - no combo-specific muting API is needed
  (2026-12-13).

- the toolkit's own stock-`QLabel` instances are gone: the
  tooltip bubble, calendar weekday labels, the toast message, the
  simple-options row label and the inspector cursor HUD are `Text`
  now, and the title-bar app icon is an `ImageLabel`. The legacy
  `Label(QLabel)` widget stays - it carries rich-text semantics
  (HTML links, interaction flags) that plain `Text` does not
  reproduce, and its retirement is tracked separately (2026-12-13).

- a step-gutter field's underline trim is derived from the
  gutter buttons' own rects (`_button_area_rect().left()`) instead of
  restating the width constant, so the line ends flush at the divider it
  stops at (2026-12-13). The painter's per-segment clip now
  INTERSECTS the caller's clip instead of replacing it, so the field's
  gutter trim actually engages (before, a segment clip replaced it and the
  band ran the full width under the arrows; the gutter's own wash merely
  masked the last pixels).

- the text engine no longer carries a `QTextDocument` surface. HTML
  is adapted into the engine's own blocks by a new stdlib-`html.parser`
  adapter (`engine/html_blocks.py`, PSF licence - no new dependency), so
  `RichTextView.setHtml`/`setMarkdown`, the `Text` rich body and
  `ConsoleView.setHtml` all paint through the one engine - and
  `RichDocumentSurface` is deleted. Inline colours have no home in the block
  model (`InlineSpan` carries kind/text/href/bold) and paint as ordinary
  runs from now on; links paint with the theme accent like every document.
  Measured 2026-12-13 offscreen: a 2 520-line markdown body repainted in
  ~19 ms a frame before (a full-document draw per scroll frame) and ~5 ms
  after (the viewport slice below); a 5 000-line console was already ~1 ms.

- the PySide6 ceiling moves to `<6.13`, with **6.12.0 excluded**. The suite is green on 6.12.1 -
  `3173 passed / 4 skipped` in 110 s, run twice, exit 0 and no `SIGABRT`, on CPython 3.14 offscreen (measured
  2026-12-11) - and the two files the old cap blamed for the core dump (`test_combo_focus_reveal.py`,
  `test_button_regions.py`) pass in place, in the full run and alone. 6.12.0 itself stays out: the abort was measured
  on that release (3.10/3.11) and only the patch has been re-verified.

- the painted line field takes its multi-click model from the platform, the way Firefox does. Its chain
  window was a hardcoded 900 ms, so a second press 400-500 ms after the first moved the caret where every other editor
  selected a word (the platform reports 400 ms on this host, measured 2026-12-10). Both numbers now come from
  `QGuiApplication.styleHints()` at press time — `mouseDoubleClickInterval` for the window and
  `mouseDoubleClickDistance` for the gate (5 px here) — with the old constants left as the no-platform fallbacks, so a
  second press 6 px away is now a new click where the field used to count it as the same gesture at 8 px. The chain
  also breaks on a different button and on a press after a drag, and a fourth press keeps counting instead of
  restarting, so 4 and above select the whole value. A drag out of a double click extends by whole words (out of a
  third press, the whole value; out of a single press, by character, unchanged), and Ctrl/Cmd plus a double click adds
  the word to the existing selection as the union of the two ranges. The caret's past-the-halfway rule already came
  from `QTextLine.xToCursor` and is now pinned by a test rather than reimplemented. Tests:
  `tests/test_line_edit_click_model.py` (platform window and gate vs the constants, the three resets and the fourth
  press, drag granularity after 1/2/3 clicks, Ctrl accumulation, 49 %/51 % of a glyph's advance).

- **The deck's transition is one painted scalar per tile, and it rides the one geometry animation** (rules
  R1/R7/R8/R11/R12/R16/R20/R21/R22 of `qt-widget-motion-rules-2026-12-05`; supersedes both reverted models). `DeckTile`
  now paints from a single blend: `morph` interpolates the grid plate's 24 px corner to the 16 px rail plate,
  dissolves the name/detail block, hands the face content over to the stage band and grows the face slot onto the mini
  plate. A neighbour that is already `mini` for hit tests and navigation therefore still paints a full card on frame
  0, and nothing discrete (radius, names, band) changes while the box is still moving. `morph` is DERIVED from the
  tile's one `geometry` animation in its `valueChanged` - the separate `morph` `QPropertyAnimation` is gone, so a tile
  cannot run two clocks - and the curve is direction-dependent (`InCubic` closing, the mockup's bezier opening) and chosen ONCE for the whole gesture: a per-tile choice mixed curves inside one transition, so the rail hung
  for ~100 ms with `InCubic` while the stage grew with the bezier. The
  deck's height for the destination is set ONCE, BEFORE the clock starts (it used to be the last statement of
  `_relayout`, i.e. inside the flight, and the page reflowed twice per transition). Hosted previews and the panel are
  placed once per transition at the box they will occupy, and the moving card clips them: `resizeEvent` no longer
  re-places anything, and the settle placement runs on the first idle turn after the wave, never inside it. A left
  press/release on the deck during a transition is swallowed at the surface while keys stay live (the app focuses and
  measures the panel inside `opened`, and its fast-tier rows press Right/Left the moment a card opens - the deck is
  never disabled). `DeckTile.RADIUS`/`MINI_RADIUS` (the class aliases the state-based radius read used) are gone with that
  branch; the exported design numbers are `TILE_RADIUS`/`MINI_RADIUS`. Measured with `.agent/refs/probe_deck_race.py`
  (5 tiles, one open + one close): `_place_pictures` **4 per tile** (was 39-47), child `setGeometry` **6-10 per tile**
  (was 42-54) and `setMask` **3 per tile** (was 35-56), hosted child writes while `isAnimating()` **0**, deck height
  changes **2** - one per transition, both with `isAnimating() == False` (was 2, both inside the clock). Tests:
  `tests/test_tile_deck.py` (painted radius and name alpha at `morph` 0.25/0.5/0.75 strictly between the end states,
  the painted corner following the blend, one running animation per tile, one height step per transition before the
  clock, a click mid-flight changing nothing while Right still navigates, direction easing) and
  `tests/test_deck_card_fit.py` (the hosted child placed once at its destination slot, zero child writes during the
  flight).

- **A deck card is one design box; only the interface scale resizes it.** `TileDeck` derived every card's width (and
  from it the height) from its own width, so the cards grew and shrank with the settings column (owner, 2026-12-04:
  "нужно убрать скейлинг по ширине и высоте у этих карточек за исключением изменения размера всего интерфейса UI").
  The card is now the mockup's fixed 190x200 slot (`TILE_WIDTH`/`TILE_HEIGHT`) resolved through `scaled_px` at the
  live `UiScale` factor: the deck's width only picks how many cards fit a row (`_grid_columns`) and leaves the excess
  as margin, `_tile_size` reads that one box for every tile, and `minimumSizeHint` declares the card width (or, with
  a stage open, the rail plus the stage's own `STAGE_MIN_WIDTH`) so a layout cannot squeeze a card into a clip.
  `TILE_ASPECT` and `TILE_MIN_HEIGHT` are gone with the width-derived height. Tests: `tests/test_deck_card_fit.py`
  (new), `tests/test_tile_deck.py` and `tests/test_tile_deck_shell.py` (the width-scaled-height row is replaced).

- **The keyboard focus ring has its own colour token, so a host's `accent` cannot whiten it.** `focus.ring` joins both
  palettes (`#0078D4` light, `#0096FF` dark - each theme's blue) and `paint_focus_ring` reads it before `accent`. REAL
  Video Enhancer pins `accent` to pure white in its dark theme, which turned every keyboard ring into a white outline
  that vanished on a pale card face (owner, 2026-12-04: "нужно использовать акцентный голубой цвет ибо на белом не
  видно что выбрано"). `accent` stays the fallback for a palette that has no `focus.ring`. Test:
  `tests/test_focus_ring_token.py` (the white-accent case and the fallback).

- **The deck's close control is a circular icon button with no tooltip.** `DeckTile`'s close control now draws the
  bundled `close` SVG (added to `resources/assets/icons/{light,dark}/close.svg`) at 18 px inside a 36 px plate whose
  radius is half its size, and it carries no tooltip - a cross in a bordered circle is its own label, while the "Close"
  bubble hung over the card header it belonged to (owner, 2026-12-04: "убери тултип у кнопки, сделай её скругленной и
  вместо текста, используй иконку svg крестика"). The word survives as the accessible name. Test:
  `tests/test_tile_deck.py::test_the_close_control_is_a_circular_icon_no_tooltip`; `tests/test_icons.py` pins `close`
  as a resolvable bundled icon.

- **A disabled ComboBox field reads disabled through its own plate and hairline.** `input.background.disabled` and
  `input.border.thin.disabled` join both palettes (light `#f2f2f2` / `#1A000000`, dark `#262626` / `#24FFFFFF`) and
  `_ComboFieldBgLayer` answers them under `ButtonState.DISABLED`; the chevron now paints the same ink as the value
  instead of `input.text` at full strength. Dimming the value's ink was the wrong lever: the label belongs to the host
  design, so a disabled control is expressed on the control's chrome (owner, 2026-12-04: "Надо было чинить контроллы, а
  не текст"). Test: `tests/test_painter_family_tokens.py::test_a_disabled_control_paints_disabled_chrome`.

- **Scroll edge fades start at the first clipped pixel, and the ramp cannot overstate what is hidden.**
  `OverlayScrollArea.edge_fade_sides()` used to require `HEIGHT - 1` = 23 px of hidden content, so 10-20 px of clipped
  text showed no cue at all (owner, 2026-12-04). The gate is now `_EDGE_FADE_MIN_OVERFLOW` = 4 px: 1-2 px is panel
  layout rounding (the 190 px panel needing 192 px from 2026-11-24), and a low gate is safe because `_EdgeFade` paints
  `min(HEIGHT, hidden)` px per side instead of a fixed 24 px strip. The two ramps are independent - at the bottom only
  the top one draws - and a 4-6 px overflow paints a 4-6 px ramp that is invisible clutter rather than a false promise.
  New API: `OverlayScrollArea.edge_fade_hidden_amounts()` and `_EdgeFade.set_overflow()` / `ramp_heights()`;
  `set_edges()` remains as a full-ramp bool shim. Tests: `tests/test_scroll_edge_fade.py` gains the 6 px, zero,
  per-side and capped-ramp rows (the 2 px rounding row stays green).

- **A combo dropdown row now continues its trigger button.** `ComboBox._item_height()` derives the row pitch from the
  trigger's live drawn field height instead of a separate `scaled_px(28)` floor; font metrics remain only a floor for
  unusually large text. `_SlotBgLayer` paints the hover/pressed/focus-row wash over the full cell, removing the
  asymmetric 1 px inset that made the highlight read as a surface floating above the button. All consumers (anchored
  popup row, card height, scrollbar, `RowPool`) read the one height. Tests: `tests/test_combo_row_seamless.py` (new,
  geometry at 1.0/1.5/2.0 and a host-resized trigger, painted hover band in both themes, current-index ring) and the
  updated `tests/test_combo_popup_geometry.py` (the old `scaled_px(28)` assertion retired). Owner report 2026-12-01:
  the button is 31 px while the hover zone was 26 px, so the list looked like an interface laid over the button.

- **One selection contract on the composite surfaces.** `ConsoleView.copy()` now returns `bool` and ends the selection
  gesture (it used to return nothing and leave the wash painted after Copy / Ctrl+C); `ConsoleView.selected()`,
  `TextScrollArea.copy()` and `TextScrollArea.selected()` expose the same surface read used everywhere else,
  including `as_source=True` for a source-markdown slice in document mode. `TextScrollArea.scroll_to_anchor()` now
  returns `int | None` exactly like `Text.scroll_to_anchor` (the anchor's content y, `None` when absent) while still
  performing the clamped scroll. `build_label_menu` routes Copy / Select all through the surface's own
  `copy_selection()` / `selectAll()` rather than writing the clipboard itself; the bare `QLabel` branch remains that
  surface's canonical implementation. Tests: `tests/test_text_scroll_contract.py` (new, anchor parity + scroll,
  copy/selected), plus new assertions in the console, label-menu and copy-gesture suites. Investigation:
  `inv-toolkit-text-contract-2026-12-01`.

- **`ConsoleView` paints through the shared text engine — the fourth text painter is gone.** The console kept its
  own word wrapper (per-character `QFontMetrics.horizontalAdvance`), its own visual-row table, its own selection
  rects and `painter.drawText` per row, with a fresh `QFont` per bold line: a second text painter beside
  `ui/widgets/text/engine/`, which is exactly what `docs/dev/TEXT_UNIFICATION.md` was meant to leave behind. It now
  holds one prepared `QTextLayout` per source `ConsoleLine` — built by the engine's `build_text_layout` with the
  line's colour/bold/italic as `QTextCharFormat` spans, wrapped at the content width — and paints the body with the
  engine's `paint_layout`; hit-testing and selection ride the layout's own `xToCursor`/`cursorToX` mapping through
  `hit_test_text_offset` and `line_for_y`. What stays in the widget is the console: the line model, max-lines
  trimming, follow-the-tail, the scrollbar facade, the edge fade, the selection state and clipboard copy — the
  public API is unchanged. Deleted: `_wrap_line`, `_visual`, `_visual_index_at`, `_char_offset_at`,
  `_paint_visual_line`, `_paint_selection`, `_line_font` and every per-row `drawText`. Two small engine extensions
  made it expressible without a second painter: `build_text_layout(..., color=None, color_token="")` (a caller
  painting a list of rows supplies each row's ink instead of a theme token; the document/code paths are unchanged)
  and `paint_layout(..., selection_color=None)` (a caller keeps its own selection wash; the document default is
  still accent at 80, the console keeps its 90). Measured offscreen at the Logs tab's 462x701, mixed plain/bold log
  lines over 200/500 source lines, `render()` median of 40 against the pre-re-home painter in the same process:
  paint 0.83/0.84 → 0.80/0.86 ms (parity — the difference is inside run-to-run noise); one full layout pass
  (`append` + `_ensure_layout`) at 2000/5000 lines 2.5/5.3 → 2.7/5.2 ms; 2000 lines appended in batches of 20 with a
  paint per tick 194 → 163 ms total. Pixels: content that does not
  wrap at the console width renders byte-identically (same `QImage` SHA-256 at DPR 1 and 2, bold/italic/coloured
  rows included); a row that DOES wrap can break at a different word, because the break rule is `QTextLayout`'s now
  and not the old per-character advance loop (86 of 309 rows on the measured log; same total row count, glyphs,
  colours and baselines unchanged — pinned by rendering the same rows through both rules). The selection wash is
  painted by the engine over the glyphs (document-mode layering) instead of under them, at the same alpha and from
  the layout's cursor geometry. Tests: `tests/test_console_engine_paint.py` (12 — engine-vs-`drawText` pixel
  equality at DPR 1/2, repeat-paint stability, layout cache keying/bounding, font/width invalidation, point→char
  mapping, drag selection, select-all/copy) plus the existing console contracts
  (`tests/test_console_view.py`, `tests/test_console_follow_and_fade.py`).

- **The remaining painters read their own family's tokens, not a neighbour's.** P3b closes the borrows the gate
  still recorded in the calendar, the flyout body, the progress bar, the painted text renderer and the group
  frame. Each site now reads a key its own file's family owns; a site whose family had no key got one in both
  palettes, at the exact value the painter borrowed, so no shipped pixel moves (measured pair by pair in both
  themes):
  - **Calendar** (`calendar_widget/widget.py`, 3 → 0). The palette ships no `calendar.*` plate or ink, so the plate,
    the ink and the cell-hover default are neutral: `surface.background` (unchanged), the Qt `Text` role (the value
    `dialog.text` carried) and `surface.list` (the hover default was a `dialog.button.hover` read whose attribute no
    painter consumes). The chip on a day that carries data stays the family's own key,
    `calendar.background.data` (new; the value `button.toggle.background.checked` carried) because no neutral token
    carries a mid-grey plate and `separator.color` would leave the marker nearly invisible on the light plate.
  - **Menus** (`context_menu/rows.py`, 1 → 0). `menu.background.hover` (new, the value the rows borrowed from
    `list_item.background.hover`) owns the row hover/current plate, so a host restyling menus no longer repaints
    list rows; the palette keeps AA on the hover plate (`tests/test_contrast.py`) and parity with the list step.
  - **Flyouts** (`base_flyout/builder.py`, 3 → 0). A flyout body's section/row/radio labels read `flyout.text`
    (new) instead of `dialog.text`.
  - **Progress bar** (`atomic/progress_bar.py`, 3 → 0). The centred label reads `progress.text` (new); the trough's
    no-token fallback is the neutral `separator.color` instead of `dialog.border`, so a host palette that predates
    the key gets a neutral hairline rather than a dialog's edge.
  - **Painted text** (`text/engine/layout/builder.py`, 4 → 0). The label family owns its own ink now: the body
    default is `label.text` and a figure caption `label.text.muted` (both new, the values `dialog.text` and
    `list_item.text.rating` carried). A palette without them still falls back to `WindowText` in `build_text_layout`.
  - **Group box** (`atomic/custom_group_widget.py`, 5 → 0) declares `# token-family: dialog` instead of moving its
    values: its fieldset frame and legend are dialog-body chrome, no palette family owns a frame, and
    `separator.color` is 37/255 lighter than `dialog.border` in the light theme — a host
    (`magnifier_settings_flyout`) mirrors this exact paint routine to dock flush underneath a group, so the frame
    must not move.
  - **Underline painter** (`helpers/underline_painter.py`, 3 literal + 1 dynamic → 0) declares
    `# token-family: button`: its default rule is the button family's `class` → `button.primary`/`button.default`
    prefix, and a caller may still name its own family (`token_prefix="input"`). That caller-supplied prefix stays
    the file's one `token-ownership-unresolved` finding — it is a genuinely runtime family, so a `# token-prefix:`
    declaration would lie about it.
  Library total (`token-ownership` + `-dynamic` + `-unresolved`): 67 → 44 (65 → 43, 1 → 0, 1 → 1). Each
  `inspect_spec.token_family` names what its painter now reads. Docs: `docs/dev/DESIGN_LANGUAGE.md`,
  `docs/user/API_CATALOG.md`, `docs/user/INPUTS_API.md`, `docs/user/CHARTS_API.md`, `docs/user/LABELS_API.md`.
  Tests: `tests/test_painter_family_tokens.py` (18 — each site's owned vs borrowed token as sentinels in both
  themes; 16 of 18 fail on the pre-migration tree, the two that pass pin the group frame's unchanged dialog ink),
  `tests/test_menu_row_tokens.py` (the hover plate test now proves the menu key owns it),
  `tests/test_contrast.py` (5 new pairs: `menu.text` on the hover plate, `flyout.text`, `progress.text`,
  `label.text` on the surface and on a flyout card, plus the hover-step assertion for `menu.background.hover`),
  `tests/test_theme_token_parity.py` (the six new keys are parity-checked in both palettes).

- **The token-ownership gate exempts tables and lets a runtime prefix be declared.** A table names other families'
  keys by design — the inspector panels display a family's tokens, and the variant registries map a variant to its
  token prefix — but the gate counted every one of them as a borrow, training readers to ignore the baseline. The
  three `token-*` rules now skip a new `TABLE_PATHS` exemption class beside the palette basenames
  (`ui/inspector/`, `buttons/variants.py`, `text/variants.py`; a table carries no painting code, so the ownership
  question does not apply, and the painter layers beside them stay judged). The one painter that genuinely reads a
  table-bound prefix, `ui/widgets/buttons/layers/background.py`, declares it with a real comment —
  `# token-prefix: variant.token_prefix -> button` — so the dynamic and unresolved rules judge the key instead of
  reporting it forever; a local alias (`prefix = variant.token_prefix`) is followed, a declaration naming another
  family is still `token-ownership-dynamic`, and without the comment both rules still fire. Rule ids and `Finding`
  are unchanged. Baseline regenerated with all three rules: `token-ownership` 125 → 65, `token-ownership-dynamic`
  1 → 1, `token-ownership-unresolved` 23 → 1 (149 → 67 recorded findings; the working tree measured 142 before,
  the old baseline was already stale by 7). `docs/user/GATES.md` documents the exemption, the declaration syntax
  and why a table is not a painter. Tests: `tests/test_gates.py` (new table-exemption, painter-still-flagged,
  declaration, alias, wrong-family-declaration, docstring-not-a-comment, baseline-has-no-table-entries and
  baseline-shrink cases; 89 in the file).

- **The input family paints its own state tokens.** The palette had shipped the input family's state keys, but the
  field painters still read a neighbour's: `dialog.text` for text / caret / placeholder / disabled ink,
  `surface.background` for the plate, and the raw `accent` for the selection wash. A host that restyled its inputs
  repainted dialog bodies and surfaces instead. `CustomLineEdit` now reads `input.background` (plate), `input.text`
  (text, caret, clear-button ink), `input.text.disabled` (a disabled field, instead of fading `dialog.text` with
  alpha 130), `input.placeholder` and `input.selection.background` (the wash, whose own alpha owns it; a palette
  without the key keeps the accent at the pre-token alpha 90). `ComboBox`'s field layers
  (`comboboxes/_layers.py`: plate, current-text label, chevron), `ScrollableComboBox`'s content layer and the
  `SpinBox`/`DoubleSpinBox`/… inspect specs follow the same map. The owner's `_disabled_underline_colour()`
  derivation is **kept** as the no-token fallback for a palette that predates `input.underline.disabled`, but it now
  mixes `input.text.disabled` into `input.background` — its own family's two ends — instead of `dialog.text` over
  `surface.background`; the shipped palettes paint the token directly. The dropdown card keeps its `list_item` /
  `surface` reads (a card is a surface, not the field), and the field's hover plate still reads
  `list_item.background.hover` because the palette ships no input hover key — accepted baseline debt, pinned by a
  test — and `ScrollableComboBox`'s own plate still comes from the shared button variant layer
  (`variant="surface"` → `button.dialog.default.background`), so only its label moved; that plate is the next
  migration for that widget. Three combobox field files declare `# token-family: input` (the path map files
  `comboboxes/` under `button` because `ComboBox` is a painted button); `docs/user/INPUTS_API.md` and
  `docs/user/GATES.md` document the states and the declaration. Token-ownership findings (`sli_ui_toolkit.gates --rule token-ownership`, the baseline shrinks at
  the supervisor's merge): `custom_line_edit.py` 7 → 0, `comboboxes/_layers.py` 4 → 1,
  `comboboxes/scrollable_combobox.py` 3 → 0, `comboboxes/combo_box.py` 2 → 1, `atomic/spinbox.py` 2 → 0,
  `comboboxes/_overlay.py` unchanged at 2 (the card's rows, not the field); library total 159 → 143. Tests:
  `tests/test_input_field_tokens.py` (20 — plate, text, placeholder, disabled text and selection wash as pixels in
  both themes with the new key and the borrowed key set to different colours, the combobox field's plate/text/
  disabled/expanded states, the hover-plate debt, and the disabled-underline fallback's new sources; 18 of them fail
  on the pre-migration tree).

- **The box, switch and slider paint their own state tokens, not a neighbour's.** The palette phase added
  `checkbox.*`, `switch.*` and `slider.*` state keys, but their painters still read the dialog family:
  `CheckBox`/`RadioButton` drew the outline with `dialog.border`, the label with `dialog.text` and the hover plate
  with `dialog.button.hover`; `Switch`'s hover wash was `dialog.button.hover`; `Slider`'s groove was `dialog.border`
  and its filled value the shared `accent`. A host restyling dialogs therefore repainted every box, switch and
  slider. Now:
  - checkbox and radio (one family) read `checkbox.border`, `checkbox.text` / `checkbox.text.disabled` and
    `checkbox.background.hover` / `checkbox.background.pressed` — the indicator gains a real pressed plate (pressed
    wins while the pointer holds it), and the disabled label takes `checkbox.text.disabled` instead of a 110-alpha
    fade over the enabled colour;
  - the switch reads `switch.track.hover` for the hover wash, `switch.track.disabled` for a disabled track and
    `switch.text.disabled` for a disabled label (previously an un-dimmed accent track and the enabled text);
  - the slider reads `slider.track.unfilled` for the groove and its outline, `slider.track.filled` for the value fill
    (`slider.track.hover` while the thumb is hovered, `slider.track.disabled` when disabled), and `slider.thumb.outer`
    / `slider.thumb.disabled` for the thumb.
  `accent` stays where it is a state accent (the checked box fill, the checked radio dot, the switch's on-track, the
  slider's edit-mode ring and the focus rings). Each widget's `inspect_spec.token_family` now lists what its painter
  reads. `token-ownership` findings in the four files: checkbox 6→0, radio 6→0, slider 2→0, switch 1→0 (15 total;
  `tests/token_ownership_baseline.json` shrinks at merge). Docs: `docs/user/INPUTS_API.md`. Tests:
  `tests/test_control_state_tokens.py` (14 test functions parametrized over both themes — hover/pressed/disabled pixels
  per control, each asserting the pixel follows the family token and ignores the borrowed one, plus a whole-image
  check that no dialog token moves a single pixel of these painters).

- **The flyout no longer knows a host application's class name, and a host control can declare itself a sibling.** Focus
  restore special-cased the literal string `"ScrollValueButton"` next to the toolkit's own `Button` /
  `InstancesCounterButton` — a host class named inside the shared library (AGENTS.md forbids host-specific logic,
  ARCHITECTURE.md forbids app dependencies on the toolkit). The heuristic is now `isinstance` against the toolkit
  `Button` (any subclass, host names irrelevant) plus an opt-in, duck-typed protocol for everything else: a control sets
  `flyout_focus_sibling = True` (or a zero-arg method returning true) and `_restore_focus_policies` leaves focus where
  navigation put it (module docstring of `ui/widgets/composite/base_flyout/lifecycle.py`,
  `docs/user/FLYOUT_SYSTEM.md` § "Focus return: the flyout-sibling protocol"). The undocumented `ImageCompareWidget` /
  `_ScrollValueFlyout` mentions in comments are generic wording now, and `tests/test_flyout_host_neutrality.py` gates the
  whole `src/sli_ui_toolkit` tree against a deny-list of host class names (`ScrollValueButton`, `_ScrollValueFlyout`,
  `AppMessageDialog`, `ImageCompare`) with a reason-required allowlist; red-before: the guard and both protocol tests
  failed on the pre-change tree. Behaviour for every existing path is unchanged (the existing focus-restore and
  switch-navigation suites stay green).

- **The ComboBox list selects on mouse RELEASE, with the pointer's own motion — the "gear-shifter" drag is gone.** The
  old gesture was built around controlling the pointer: holding the field translated the POPUP under a stationary real
  cursor (blanked icon, `QCursor.setPos` on release), a fixed `_GearFrame` outline pinned to the field marked the row a
  release would commit, and `_hover_suppressed` plus `HoverCoordinator.suppress_all` existed because Qt delivers no
  native enter/leave to the rows during the implicit grab. Wayland makes `QCursor.setPos` a no-op, so that gesture cannot
  exist there (owner request 2026-11-24: "the list opens as usual, and MOUSE RELEASE selects the cell"). Now the list
  behaves like a list: the press on the field opens it, the pointer's own travel highlights the row under it (hit-tested
  against real row geometry from the field's own move events — the field holds the grab for the whole gesture), and the
  release commits that row and closes. A release that lands on no row commits nothing and leaves the list open; a release
  back on the field is the opening click, not a pick (the popup parks the anchored row exactly over the field); a press
  on an open list still closes it. Deleted with the gesture: `GearDragCapability` (and the now-empty
  `ui/widgets/comboboxes/capabilities/` package), `_GearFrame`, `_hover_suppressed`,
  `_DropdownOverlay.hover_row_at_global_pos`, `HoverCoordinator.suppress_all`, `ComboBox.GEAR_HOLD_MS` /
  `GEAR_DRAG_THRESHOLD_PX`, and the field's long-press capability. Wheel policy, keyboard commit, filter/shrink, the
  card height gate and the look are unchanged. Red-before, on the pre-change tree: 4 of the 7 new tests fail at the
  first post-press assertion (`_expanded is False`, `_overlay is None` — a press on the field opened nothing). Tests:
  `tests/test_combo_standard_selection.py` (7 — press opens, press on a row does not commit, a move highlights the row
  under the pointer, the release commits exactly that index and closes, a release outside commits nothing, the keyboard
  path and both wheel-policy behaviours, and the card staying parked while the pointer travels).

- **`RichTextView` hosts the painted `Text(mode="document")` engine, so a rich pane has a real caret.** Its body
  used to be a `QLabel` subclass: selected text sat in a static wash, nothing blinked, and the caret — once the
  `QTextEdit` mock was gone there was none at all — never reacted to focus. The pane now composes the same
  `OverlayScrollArea` with `Text(mode="document")`, whose canvas owns the caret (the engine's 500 ms blink timer,
  started on `focusInEvent`, stopped on `focusOutEvent`), drag selection, double-click word selection and Ctrl+C.
  Content keeps its exact look because the rich path is Qt's own `QTextDocument` — the layout `QLabel` renders rich
  text with — so HTML (colours, tables, `<br>`) still renders as HTML, plain text still turns newlines into line
  breaks, and `setMarkdown` still goes through `QTextDocument.setMarkdown` → HTML. New engine API:
  `Text.set_html(html)` (document mode), `TextCanvasCore.set_rich_html/set_rich_font/set_rich_inset/relayout_rich/
  is_rich` (`ui/widgets/text/engine/rich_surface.py` holds the surface). Geometry is still the engine's: the content
  height is `canvas().minimumHeight()` after the body is laid out at the viewport width, applied to the inner widget
  as a FIXED height and re-measured on resize plus one event-loop turn later — a short body now yields a ZERO scroll
  range (`verticalScrollBar().maximum() == 0`, the "you can scroll it into emptiness" report). `padding`/`set_padding`
  move from the label's margins to the engine's content inset; `label` is still the attribute name but it is the
  painted `Text` surface now. Tests: `tests/test_rich_text_view.py` (15 — content, HTML colour reaching the pixels,
  caret blink + gone after focus out, mouse drag + Ctrl+C, double-click word, zero scroll range, engine/ink height
  parity, a size set before the content, the whole host call surface).

- **The ripple follows the Material 3 reference geometry: it is a centred circle, not a wave raced from the press point to the far corner — and its rim widens with its own speed.** The shape was the reason the wave looked "doubled" on wide controls. Measured on the pre-change tree (60 Hz, a 1200x44 button, press near the left end): the radius was the distance from the press point to the farthest corner, the expansion a fixed 200 ms, and the edge moved **88 px per frame** as a hard 1 px line — at that speed the eye sees the previous position next to the current one. Now (`ui/widgets/buttons/layers/ripple.py`, Compose `RippleAnimation` / Flutter `InkRipple`): the wave starts at **0.3 x the longest side**, ends at **half the diagonal + 10 dp measured from the rect's centre**, and its **centre slides** from the press point to the rect centre while it grows — so a long button finishes as one centred circle instead of two fronts travelling to its ends. Phases: fade in **75 ms** linear, expand **240 ms** cubic-bezier(0.4, 0, 0.2, 1), fade out **90 ms** linear. The expand does **not** stretch with the control (a 450 ms stretch, shipped earlier in this cycle, read as slow and viscous — owner, 2026-11-20); instead the **rim is one 60 Hz frame of the edge's own travel wide, clamped to 10–35 % of the radius**: a 160 px button keeps a crisp edge, a 1200 px one gets motion blur proportional to its speed — the band guarantees consecutive frames overlap. Edge step per frame (160 / 400 / 800 / 1200 px): **14 / 30 / 59 / 85** inside a rim of 12 / 28 / 55 / 82 px; total wave 330 ms on every width (was 289 ms with a hard edge, and 600 ms with the stretch). `DURATION_MS` / `get_ripple_duration_ms()` default **240 ms** (the expansion phase); `defer_click="ripple"` waits it. `theme_manager`'s `DURATION_MS` fallbacks follow. Tests: `tests/test_ripple_motion.py` (11 — alpha phases, the M3 bezier, centre-based radius, the per-width edge step and the rim covering it, wall-clock ticks, a hidden widget, a painted mid-wave contrast, and the acceptance: no 60 Hz edge step above 90 px on a 1200 px button). Full suite 1953 passed / 4 skipped, mypy 0 errors.

- **The timeline's geometry has one owner: `viewport.content_geometry(widget)`.** The rectangles were copied across consumers in mixed frames (P0 fixed the band's frame, not the ownership), and `get_viewport_width` walked the parent chain — a container laid out around the fixed-width widget reported the CONTENT width back as the visible width, so a timeline **without a `QScrollArea`** computed `min_zoom` from its own content width and refused to zoom out (the reported ~0.5). `ContentGeometry` (`scroll`, `width`, `visible_width`, `gutter`, `footer_top`, `content_rect`, `band_rect`, `gutter_rect`) is now built once, in CONTENT coordinates: the host scrolls the content widget, so `to_viewport_x` / `to_viewport_rect` are the only place `scroll` is subtracted. `strip_band_rect`, `gutter_band_rect`, `sb_strip_rect`, `strip_band_view`, `is_on_gutter_handle`, `vertical_scrollbar_state`, `update_fixed_width`, `_strip_visible_span`, `_snapshot_with_zoom`, `commit_zoom` and the paint pass (footer top, inner scrollbar strip, sticky gutter, playhead inputs) all read it; `render.py` no longer reads the host scrollbar, and `horizontalScrollBar().value()` appears once in `viewport.py` (the geometry module). `get_viewport_width` is the **visible content width** — the host viewport when hosted, otherwise the widget's own (host-given) width; with no host, `update_fixed_width` no longer pins the width to the content, which is what kept `min_zoom` following the zoom. Red-before, probed on the pre-change arithmetic: a 700-px container around a 900-px content widget reported **700** as the visible width (the parent chain) vs **900** now, and a bare fitted view (host 700, fit `0.001138`) read `min_zoom == zoom` — **0.8 at zoom 0.8** — because the pinned width was the content width; after, the width stays 700 and `min_zoom` stays `0.001138`, so zooming out works. Tests: `tests/test_timeline_geometry_owner.py` (7 — every consumer's rect, footer top and playhead inputs follow a patched geometry; the P0 screen invariant at three scroll values through `to_viewport_rect`; the no-host visible width and zoom-out; the source gate), plus `tests/test_timeline_state.py::test_min_zoom_equals_fitted_frame_span` now takes the widget's own width instead of the old 800-px fallback. Full suite 1925 passed / 4 skipped.

### Fixed

- `SunburstSegmentItem` hover handlers guard a deleted C++ object when the chart rebuilds its scene during
  a hover/click (previously `hoverLeaveEvent` raised `libshiboken: Internal C++ object already deleted` after a
  segment click or `set_segments`; PR #223, 2026-12-20). A deleted item's teardown no longer re-emits `hover_leave`
  (which could recurse when a host re-renders on leave), and the demo's hover-leave handler now only refreshes its
  status line. The deferred `fit_to_view()` timer is now a child timer so destroying the chart cancels it, and
  interaction/paint/theme/rebuild edge cases are covered by an expanded `tests/test_sunburst_chart.py` (27 tests).
  `set_background_color()` now honours alpha by keeping the viewport translucent (compositing over the parent).

- rich-document layout height excludes the trailing block spacing (2026-12-19).
  `LayoutResult.height` no longer carries the `BLOCK_SPACING` charged after the last block,
  removing the asymmetric blank bottom band in tooltips and rich `Text` hosts; interior block
  gaps stay. Docs: `docs/user/LABELS_API.md`; tests: `tests/test_tooltip_height.py`,
  `tests/test_rich_text_view.py`.

- navigation trial dispatch and timeline key ownership (2026-12-19).
  `ToolbarRowsSection._widget_handles` preserves the active KeyPress modifiers via
  `NavigationManager.current_key_modifiers()` (timeline Shift+Left/Right steps 10 frames);
  navigation debug resolves canonical key names and logs modifiers; `TimelineWidget` claims
  bare Space/Delete/Backspace in `ShortcutOverride` (`consumes_global_key_event(event)`) so
  host QShortcuts cannot steal them, while modified Space falls through. Docs:
  `docs/dev/NAVIGATION.md`, `docs/user/CHARTS_API.md`; tests: `tests/test_keyboard.py`.

- `Label` and `install_translator` lifetime handling on Windows/PySide6 6.11
  (2026-12-19). Internal `Label` disconnects its `ThemeManager.theme_changed` subscription on
  Qt destruction and ignores late theme flips after C++ deletion; `install_translator` no
  longer captures `event.child()` in `ChildAdded` (it records the parent and diffs bound direct
  children one loop turn later, with a `shiboken6.getAllValidWrappers()` fallback for bound
  wrapper resolution), avoiding bare-wrapper pinning and keeping late-cover work proportional
  to added subtrees. Docs: `docs/user/CONFIGURATION.md`, `docs/user/LABELS_API.md`,
  `docs/dev/ARCHITECTURE.md`; tests: `tests/test_i18n_translator.py`.

- the first click on a painted inert-tab close glyph now closes it without activating that tab
  first; the bar owns the pressed state on the glyph (2026-12-16).

- toast message text uses the app body scale (`pixel_size=15` design px) instead of the toolkit
  body variant's 12 px (2026-12-16). `tests/test_toast_progress_bar.py`.

- repeated equal markdown blocks keep distinct selection offsets (2026-12-15). Layout resolved a block's
  text segment through `blocks.index(block)`, which compares frozen block dataclasses by value, so later copies of
  the same `### Fixed`-style heading in the RVE Home changelog were laid out with the first copy's offsets: dragging
  across list items skipped those headings and also painted matching headings far outside the selection. Blocks now
  resolve by object identity (`_block_indices[id(block)]`), pinned by
  `test_repeated_equal_blocks_keep_distinct_selection_offsets`.

- the markdown-it adapter now handles the remaining CommonMark/GFM conversion gaps (2026-12-15):
  `:::figure` directives inside fenced code stay code; inline HTML in markdown reuses the `html_blocks` inline-style
  subset and `<br>` produces a line break; GFM table `:--`/`:-:`/`--:` alignment reaches `TableBlock.aligns` and
  layout; ordered-list `start` numbers survive in both markdown parsers, the text index, layout and HTML `<ol start>`;
  inline code and images inside links keep their href; blockquotes paint a left separator rule (outer and nested).
  Inline images in a text run still degrade to alt text and interactive `details`/`summary` stays ordinary paragraphs.

- document drag selection clamps off-glyph pointers to the nearest block boundary, so selecting
  across separate markdown blocks (for example adjacent `#`/`##` headings in `RichTextView`) no longer freezes
  or collapses at block gaps or past short lines; the markdown-it adapter also preserves inline heading spans,
  nested list order/nesting and task-list checkbox state (2026-12-15).

- regression audit of the widget-count reduction restored lost behaviour without changing the
  public surface (2026-12-15): `DeckTile.set_panel` hides an already-shown closed panel and attaches it
  before the opening stage is measured; `ControlRow` and plain-composite `SimpleOptionsFlyout` rows keep
  their natural size, natural-size/row-aware snapshots, variant colour/min-width and disabled ink; the
  flattened `ToastNotification` progress layout no longer keeps its bottom margin while hidden; painted
  `MenuStrip` triggers restore gap/disabled-trigger dismissal, the full stretched hit/anchor rect, icon
  raster/padding/radius parity, scaled focus ring and the focused trigger's accessible description;
  painted `AdaptiveTabStrip` close glyphs honour `close_icon`/`close_icon_size`, paint pressed ink and
  emit `slot.button.clicked` on real clicks; painted `CalendarWidget` restores focus modality, blank
  padding cells, positive-only data chips, `month-1` sparse month placement, month focus across refreshes,
  disabled-cell context-menu gating and focused date in its accessible description; `TimeLineEdit` step
  buttons restore the gutter arrow cursor, bound-disabled hover suppression and release ripple fade;
  painted `TopTabBar` restores the close tooltip and focused-tab accessible description while `TopTabHost`
  drops the write-only `_dirty_pages` bookkeeping; the widget census now classifies composite-facade
  `TextCanvas`, `PreviewPanel` and `NonPropagatingTextEdit` too.

- painted `TopTabBar` shows its focus ring only from keyboard modality (the retained
  child `Button` path's mouse-focus no-ring rule), uses the folder tab's selected outline and
  checked-hover plate, and keeps the child close slot's control ink, hover wash and geometry
  (2026-12-15).

- painted `TopTabBar` keeps flat tabs as rounded four-corner Button chips and supports an optional
  theme-gated 1 px outline (`TabStyle.outline_token` / `outline_theme`), restoring RVE's light-theme control
  hairline on the painted tab strips (2026-12-15).

- the combo dropdown's current-index focus ring resolves its owner
  combo before reading the accent token, the vendored third-party parser
  sources are excluded from the comment gates and mypy's vendor scan, and the
  remaining stub-only type suppressions keep `mypy src/sli_ui_toolkit` green
  under the current PySide6 stubs; the `dev` extra carries numpy for the
  tile-deck pixel tests (2026-12-15).

- the deck now states each hosted picture's slot corner radius
  (`set_corner_radius`, duck-typed) when parenting it - face 16 design px,
  header 12. A preview painting its own corners at a larger radius than
  its slot left a crescent of the dark well showing inside its arc at the
  corners (2026-12-14).

- tooltips wrap at a width cap instead of painting one line
  across the window. The bubble body is now a `Text(mode="document")`
  (HTML by that one setting, plain lines escaped), its column capped at
  560 design px and never wider than the host; the engine height is
  synced after the provisional show, when the layout at the pinned
  width is real (2026-12-13).

- marquee text and pixmap content no longer replace a caller's
  clip with their own rect clip (same class as the underline trim bug
  above): both intersect now, so a clipped region's rounded path survives
  into marquee copies and pixmap blits (2026-12-13).

- closing a combobox no longer shoves the page scroll. The
  navigation manager's visible-focus rule scrolled on EVERY focus change;
  a popup close restores focus with `OtherFocusReason` and the
  ensure-visible margin pushed the page. The scroll now follows only
  keyboard-reason focus changes (Tab/Backtab/Shortcut) - pointer focus
  needs no scroll help, and direct `_ensure_visible` nav calls are
  unaffected (2026-12-13).

- a document body no longer pays a full-document walk per scroll
  frame. `paint_layout` gained a `clip` (content coordinates) and the
  document paint cuts its fragment slice by bisect over the layout's tops -
  the same shape the console always had - so scrolling a long markdown body
  paints only what the viewport shows.

- `Button.region_rect()`/`region_rects()` and region hit-testing no
  longer serve a stale snapshot after the button was resized while hidden.
  Qt delivers no `resizeEvent` to a hidden widget resized through
  `setGeometry`, so the memo refresh that ran only on an empty snapshot kept
  answering the pre-resize layout for every region (measured 2026-12-13 on
  pooled queue rows: the token stayed at the creation width after the window
  resized). Reads now refresh through the memo - an unchanged key costs one
  comparison. Regression test: `test_a_hidden_resize_is_reflected_without_a_resize_event`.

- the console maps a point to its SOURCE line through the middle of the visual row. `_frag_tops` is a float
  accumulator while `_pad + row * _row_height` is not, so with a fractional row height (DirectWrite, measured
  Windows 11 / PySide6 6.8 on 2026-12-11) a click one pixel into a row answered the line above it.

- a gate baseline authored with backslashes matches. Findings are keyed in `as_posix()` spelling, so a
  baseline written on Windows (or by hand with `str(path)`) matched no file and every entry reported "a new file with
  findings".

- a painted line field at rest shows the **beginning** of its value, not the tail. Pages fill their fields
  before the layout gives them a width, and `setText` puts the caret at the end (as Qt's own line edit does), so the
  offset derived from that caret survived the layout: measured 2026-12-09, a 668 px path first painted in a 495 px
  field showed the slice that starts at 173 px - the file name, never the directory. The view now rests at the start
  until the CARET MOVES: show and resize no longer keep a stale offset, and the offset is never computed against a
  zero-width viewport. Focus alone does not scroll (Qt focuses a freshly shown page's first field, so "focus scrolls"
  would put the tail back); a click, a key or `setCursorPosition` still bring the caret into view exactly as before.

- the painted line field **accepts** the mouse move it drags. It ended in `super()` while a drag was in
  progress, so `QWidget.mouseMoveEvent` ignored the event and Qt re-delivered the same physical move to every ancestor
  (measured 2026-12-09: seven deliveries for a five-deep tree). The label engine accepts its moves and never had the
  cost; the field now does the same and the drag still selects.

- one physical mouse move reconciles the hover registry **once**, however deep the widget tree is. Qt
  walks a move that a widget ignored up the parent chain, and an application filter sees every hop; `reconcile()` is
  a pure function of the pointer position, so each hop re-ran the same sweep over every registered widget. Measured
  2026-12-09: a drag step over a text field in a five-deep tree reconciled seven times, and in the app's real shell
  (152 registered widgets) 21 hops x 152 widgets = 3344 hover checks per step, ~10.5 ms of work that did not depend
  on the length of the text being selected — the selection in a two-word field stalled like the selection in a huge
  label. Deliveries of one physical event share a timestamp, global position and window, and only the first of them
  now reconciles.

- a strip that only overflows sideways takes the mouse wheel. `OverlayScrollArea.wheelEvent` scrolled
  the vertical bar and **ignored** the event when that axis had nothing to give, so a one-line horizontal scroller
  (a long command in a facts row, a path in a list) could only be moved by dragging a bar that hides itself.
  The wheel now falls to the horizontal axis when the vertical one is empty, and the horizontal bar shows while it
  moves. Measured 2026-12-09 on the app's encoder fact row (value 0 -> 60 on one notch, range 1884 px).

- the pointer over a scroll area's **content** brings its overlay bars back. The bars fade to alpha 0 and
  stay mapped so their own `enterEvent` can restore them, but the content sits on top of that strip, so a person
  hovering the content saw nothing and had to guess where the bar was (measured 2026-12-09: the owner's "it does
  not appear on hover"). The area forwards its own enter and move into the bar's show path, for the axis that
  actually overflows only - poking an empty axis would reveal a bar over a strip that cannot move.

- the painted line field takes its horizontal geometry from the toolkit's text engine, so click, caret,
  line width and scroll bound share the shape the painter draws. `CustomLineEdit` measured with `horizontalAdvance`
  prefixes (and kept its own copy of the canvas's unwrapped-line cache); a prefix advance is not the shaped line —
  measured 2026-12-09 on an encoder command, a click 2 px left of the first painted boundary answered column 0 where
  the laid-out line says 1 (3 of 117 boundaries disagreed at 14 px, 1 at 12 px). The one unwrapped `QTextLayout` per
  (text, font key) now lives in `text/engine/layout/single_line.py`: the canvas hit test and the field both ask it for
  point→column, caret→x and the line width. Echo modes, placeholder, selection wash and the clear button keep their
  painted behaviour. Tests: `tests/test_custom_line_edit.py` (boundaries at 12/14/18 px against an independent layout,
  caret at the painted end, overflow scroll, a monkeypatched engine helper reached by click and caret, RTL round trip).

- an open stage keeps ONE height for panel, tile and deck. A stage form that changed its own size hint
  after the open settled (a deferred row, a custom-model combo) left the panel shorter than its own hint while the
  tile and the deck kept the old box - the deck then reserved the difference as an empty band under the card and
  nothing re-synced any of the three (measured 2026-12-09: panel 86 against a 109 hint, tile 8 px under its
  `target_rects`). The panel's own `LayoutRequest` now re-places it and lays the deck out again, once, when the card
  is settled; a request during a flight is left to the flight's settle. Tests: `test_tile_deck.py`
  (`test_the_stage_keeps_one_height_for_panel_tile_and_deck`).

- interpreter shutdown no longer crashes through the translation events. `_detach()` now also catches `SystemError` (what PySide6 raises when a slot ran during teardown and left the exception set), and `PathTooltip.hide_tooltip()` stops its timers only while they are alive. Measured on a leased display: a host script that had succeeded still exited 1 with a traceback from `_hide_timer.stop()` on a deleted `QTimer`.

- the code canvas places its caret and selection with the same per-segment advances it paints with. Bold `defclass` segments advanced with the bold font while the caret took one regular-font `horizontalAdvance(line[:col])`, so the caret stood 1-4 px inside the previous glyph (measured 2026-12-09: 105 px caret against 106 px painted end of `class Renderer(Base):`). `painter.py` now shares one segment walk between `draw_text_line` and the new `offset_to_x`; painting stays per-segment (no QTextLayout), so the 100 Hz drag keeps its cached advances. Test: `tests/test_text_engine_canvas_caret.py`.

- **An in-window context menu over a text surface shows the arrow, not the text I-beam.** With no host overlay
  layer the menu is parented to the widget that was right-clicked, so its panel, rows and submenus inherited that
  widget's cursor — a `Text` surface correctly sets the I-beam for its own content and the open menu showed it too.
  `ContextMenu` now states `Qt.CursorShape.ArrowCursor` on its own shell for the in-window surface (submenus run the
  same constructor), children inherit it, the host cursor is left untouched, and a popup-surface menu is unchanged
  (the platform owns its window cursor). Tests: `tests/test_context_menu.py::test_in_window_menu_states_arrow_cursor_over_a_text_host`,
  `tests/test_context_menu.py::test_popup_menu_leaves_its_cursor_to_the_platform`.

- **An open deck card's composite row is one keyboard row.** `TileDeck.nav_rows()` returned the open card's
  focusable leaves as a FLAT list sorted by global (y, x), bypassing `group_visual_rows`: a side-by-side pair built
  in one `QHBoxLayout` became two vertical keyboard rows (measured 2026-12-05: a bare deck with one pair answered
  two rows while `group_visual_rows([a, b])` answered one). The open branch now returns `group_visual_rows(leaves)` -
  the exact grouped shape - so a pair is one row and a vertical stack is one row per control; the host's
  forward-compatible shim (`GeneralSettingsPage._deck_nav_rows`) passes the grouped answer through unchanged. Test:
  `tests/test_tile_deck.py::test_an_open_cards_composite_row_is_one_keyboard_row`.

- **The deck's face slot is square, so a 1:1 preview fits whole.** Owner report (2026-12-05, screenshot of the
  Decompress card: "по высоте немного квадратные гифки не влазят, где-то на пикселей 8 обрезается"). The face
  picture slot was 174x156 - the name strip was bottom-anchored, so the slot took whatever height was left - and a
  square loop COVERED into it lost ~10 px top and bottom. `DeckTile._face_parts` now places a SQUARE slot whose side
  is the face's inner width (`FACE_SLOT = TILE_WIDTH - 2 * FACE_PAD_X = 174`) and anchors the name block BELOW it;
  `TILE_HEIGHT` is derived from that side plus the pads and the reserved name strip (`8 + 174 + 8 + 38 + 10 = 238`),
  so the slot cannot drift back out of square. `FACE_NAME_BLOCK` (38 px) reserves the 20 px name line, the 2 px gap
  and the 15 px detail line at the default metrics plus one spare pixel. The 190 px width is untouched, so five
  cards still stand in one row. A hosted preview's rounded mask also follows the WIDGET's own size now
  (`DeckTile.eventFilter`): a preview that corrects its size after placement kept the old, larger `QRegion`, and its
  bottom/right corners painted square over the card (owner circled the bottom two corners of the face picture).
  Tests: `tests/test_deck_card_fit.py` (square slot and derived height, five cards in one row, and the four-corner
  mask probe for a face and a header preview that resize themselves).

- **A hosted preview is placed once, at the slot it will settle in.** Owner report (2026-12-05, screenshot of the
  open Deblur card: "справа кропнуто, а слева нет... когда эти же карточки слева расположены в столбец, такой
  проблемы нет"). The first fix made the slot follow the LIVE frame, which re-placed and re-masked the child on
  every animation frame; the final model places it ONCE per transition, at the slot of the box the card is heading
  for (`DeckTile.face_picture_rect()`/`header_picture_rect()` resolve against `_box()`), and the moving card CLIPS
  it - the KDE pattern (`kcollapsiblegroupbox.cpp:284-291` pins the layout to the target height and lets the
  container clip). `_place_pictures()` runs on a real box change only: `set_final_geometry` (before the clock), the
  first idle turn after the wave, a metrics change and a new preview - never from an intermediate frame's
  `resizeEvent`, because a child widget never overhangs its growing card and no child is written to mid-flight. A
  host that takes its preview back (reparents it elsewhere) is still not fought over: the tile places only widgets
  that are still its children. The panel keeps its laid-out-once final box - a form revealed by a growing frame is
  not a crop. Tests: `tests/test_deck_card_fit.py`
  (`test_a_hosted_picture_is_placed_once_at_the_slot_it_will_settle_in` - a click opens the card, every child is
  already at its destination slot mid-flight with zero writes while the clock runs, the closing card grows over the
  slot it is about to occupy, and the settled child rect is the slot exactly, pad included, for face and header).

- **A hosted preview is clipped to its rounded picture slot from the first paint.** The face and stage-header slots
  are 16/12 px rounded plates, but the host's preview is a CHILD widget that paints itself after the tile's
  `paintEvent` returns, and nothing clipped it - so the first frame showed square top-left corners over the plate and
  only the playing artwork looked correctly rounded (owner, 2026-12-04: "первый кадр как-то криво обрезан - слева и
  сверху там углы прямоугольные получаются"). `DeckTile` now masks `_face_picture`/`_header_picture` to a `QRegion`
  built from the slot's rounded rect (`_clip_picture`), with the radius read from `face_picture_radius()`/
  `header_picture_radius()` - the same numbers `_paint_face`/`_paint_header` fill, and the same hook that re-places
  the slots on a `UiScale` change rebuilds the mask. Tests: `tests/test_deck_card_fit.py` (mask shape, slot bounds,
  a real `grab()` where the child does not paint the corner, and the mask following a factor change).

- **The ▲/▼ step gutter is one control, not three stops.** Owner report (2026-12-04, the deck's "Upscale Scale"
  row, REAL Video Enhancer): the field's bottom underline ran under the gutter, a step press changed the number
  but left the field looking unfocused, and Up/Down from the field walked INTO the two arrows because row scans
  saw ▲ above ▼ as a vertical stack of two stops. `CustomLineEdit` gains `_underline_trim_right()` (how much of
  the right edge the bottom line must stay out of) and `_underline_active()` (whether it paints the FOCUSED
  underline), both defaulting to today's behaviour; `StepButtonsMixin` answers them with
  `_step_gutter_width()` and "focus OR a step press lit it". The line is CLIPPED at the gutter's left edge rather
  than re-shaped, so the widget keeps its rect, its rounded left cap and its border, and the disabled branch trims
  identically. A press on ▲/▼ calls `_set_step_lit(True)` (the field's own active look, cleared on Leave and on
  disable; ask with `stepFieldLit()`) — it paints the field's own focused underline and does NOT take keyboard
  focus, so no ring is raised and mouse focus keeps `MouseFocusReason`. The two `StepButton`s are `NoFocus` — not
  in the tab chain, invisible to `accepts_keyboard_focus` — and the mixin reports `nav_rows() == [[self]]`: one
  row/stop, so Up/Down leave the control and keyboard stepping stays PageUp/PageDown (§1.1). `Stepper` keeps its
  wide gauge, step size, PageUp/PageDown and wheel; hold-to-repeat and the pressed overlay are untouched. Tests:
  `tests/test_step_gutter.py` (new — painted pixel proofs for both layouts and both enabled states, the lit state
  and its clearing, and real `AutoNavigationSection` walks over the deck-style leaf scan);
  `tests/test_time_line_edit.py` states the sibling focus its wheel-policy test relied on, now that activation
  focus lands on the field instead of a step arrow.

- **The ▲/▼ gutter is reachable by going RIGHT, as one target inside the field's stop.** Owner request
  (2026-12-04, the deck's "Upscale Scale" row, REAL Video Enhancer: "на стрелки должно быть возможным попасть
  только если направиться направо, а не вниз-вверх") after the one-stop fix made the arrows unreachable
  entirely. A control can now name a region inside itself that is not a focus stop: `nav_sub_targets()` returns
  a `NavSubTarget` (`ui/managers/navigation_sections.py`), and `AutoNavigationSection`/`ToolbarRowsSection`
  insert it next to the owner in the owner's row. `StepButtonsMixin` names the gutter once, so Right at the
  field's caret edge lands on the gutter, Up/Down there step through the same `_step` the buttons call (the
  host's own step size; a held key repeats), Left returns to the field, and a further Left at the caret edge
  leaves the control. Qt focus never moves — the arrows stay `NoFocus`, `nav_rows()` still answers one row,
  Up/Down from the field still leave it, and a mouse press keeps the pointer light (`stepFieldLit`) instead of
  acquiring the keyboard target (`stepGutterFocused`). PageUp/PageDown, Home/End keep their existing answers.
  `Stepper` and `SpinBox(show_step_buttons=True)` share it through the mixin. Tests:
  `tests/test_step_gutter_right_entry.py` (new — real key events through a registered section for both layouts,
  the row's named target, stepping, Left return/exit, cross-row leaves, the mouse case, and the ToolbarRowsSection
  row shape).

- **Keyboard navigation accepts every focus policy that carries `TabFocus`, not just `StrongFocus`.** Recon
  2026-12-04: the row sections, click-realign and the flyout leaf filters all compared `focusPolicy() ==
  StrongFocus`, so a control that legitimately opted into `TabFocus` alone was invisible to arrow navigation
  and to realign; realign's generic fallback also accepted `ClickFocus`. One shared predicate
  (`nav_rows.accepts_keyboard_focus`) now owns the rule — enabled, not hidden, `TabFocus` bit set — and is used
  by every candidate filter on those paths, including the leaf check that keeps container widgets out.
  `WheelFocus` joins `StrongFocus` as navigable; `ClickFocus`/`NoFocus` stay pointer-only. Arrow routing, the
  value-edit gate and TrialDispatch are untouched, and the title-bar helper keeps its own policy. Tests:
  `tests/test_nav_tabfocus_policy.py` (new, real Left/Right/nearest walks through a row section, an auto
  section, realign and the flyout filters; red-before 4 failed on base).

- **The ripple is clipped to the shape the background fills, not to the region's rect.** Owner report (2026-12-02):
  on the row's "..." region — a rounded plate with its own `corner_radii` — the wave painted the region's square
  corners, so the ripple was not "equal to the button's actual area". `RippleLayer` clipped to the widget's uniform
  `corner_radius` plus the region's plain fill rect, which ignores both per-corner widget radii larger than
  `corner_radius` and a region's own `corner_radii`. It now builds one path with the same decision order as
  `BackgroundLayer.draw`: the widget capsule (per-corner `corner_radii`, footer-aware, inset past the border stroke),
  then the region's rounded rect when it has `corner_radii`, else its `path_fn` path, else the fill-only path, and a
  plain rect only when the region has no shape of its own. Group ripples keep the united group rect (layout gaps
  included) but now respect the widget capsule's rounding. Wave geometry (centre, radius growth, alpha) is unchanged.
  Tests: `tests/test_button_ripple_geometry.py` (new, 5 painted-pixel tests; red-before 3 failed / 2 passed on base).

- **Hovering the ACTIVE top tab no longer turns it into a dark, disabled-looking button.** Owner screenshots
  (2026-12-01): the selected tab's mid-grey plate went dark under the pointer. The plate was correct —
  `top_tab`'s resolver returns `surface.background` for CHECKED — but `compose_background` then stacked a
  HOVERED-only layer (`button.toggle.background.hover`, dark #4a4a4a) over it. A custom resolver that already
  composes CHECKED/HOVERED now keeps its own full-state plate; `top_tab` uses the shipped
  `button.toggle.background.checked.hover` token when checked and hovered, with fail-open preserved. Token-prefix
  variants, custom backgrounds, PRESSED layers, ghost close buttons and multi-region buttons keep their paths.
  Tests: `tests/test_top_tab_hover_checked.py` (new, real light/dark palettes; red-before 6 failed / 4 passed on base).

- **A log pane that was laid out while hidden no longer keeps that layout until the next line arrives.** Owner report
  (2026-11-28, the Logs tab): on the first show the restored console came up with a wrap and a scroll range built for a
  viewport it did not have — the scrollbar thumb implied far more text than existed, the wrapped rows were chopped
  mid-token, and the bar itself sat at its default rect over the first rows — and ONE appended line fixed all of it at
  once. Both holes were state that only an append re-validated:
  - `_ensure_layout` returns early unless the layout is dirty, and it was the only reader of the width: a console that
    laid itself out while hidden (at its construction width, or a page width it no longer has) kept that wrap. The guard
    is now the width comparison itself — a changed `_content_width()` re-wraps, a same-width pass still costs nothing
    (measured on the base tree: a console resized 100 → 360 px while hidden reported 248 visual rows and
    `maximum()=4198` against the 56 rows / `764` the real width asks for; after the fix the same read is 56 / `764`).
  - A bar asked for while the ancestor chain is unmapped was never positioned (`_position_scrollbar` bailed on
    `isVisible()`, which is false until the page is mapped, and nothing retried), and a show re-validated nothing. The
    check is now `isHidden()` (an explicitly hidden bar is still left alone), and `showEvent` marks the layout dirty and
    re-runs `_update_scroll_range()`. Measured on the base tree for a console on a non-current tab: after the switch the
    bar's rect was `(0, 0, 14, 54)` — the construction default — instead of `(306, 6, 10, 167)`; after the fix the show
    itself places it.
  - Wrap break points are natural now: a break is allowed after any of `- _ / \ . : , ;` when no space fits earlier on
    the row (last space, else last soft point, else the hard cut), so a TensorRT engine name splits at `-`/`_`/`.`
    instead of `..._opt-:` / `tiling-...` / `...dev16.e` / `gine.`. Spans stay contiguous, non-overlapping, non-empty
    and cover the whole string; a line that fits stays one span; the wrap cache key is still `(text, width)`.
  Tests: new `tests/test_console_stale_layout.py` (2 — the tab-switch shape and a plain show of a hidden console, each
  asserted against a fresh view built at the real size) and new `tests/test_console_wrap_breaks.py` (5 — engine-name
  soft breaks, space-over-soft preference, hard cut, a plain sentence, and a coverage property over paths, URLs, long
  numbers and Cyrillic).

- **The ComboBox dropdown is placed from the field's DRAWN rect, not the widget's.** Owner report (2026-11-26): the
  popup ignored the trigger field's height and rounding, so it constantly missed on geometry. One hook now owns "where
  the plate is painted" — `Button.field_rect()` (widget coordinates, overridable by a host whose plate is inset inside
  a taller/wider trigger) and `Button.field_corner_radius()` (design px) — and every consumer reads it:
  - `_ComboFieldBgLayer` fills the same rect with the same radius, so the painted plate and the placed popup cannot
    drift; `ComboBox.FIELD_BORDER_WIDTH` is the one hairline constant feeding both the pen and the crispness inset (the
    stroke is centred on the edge, so it lives inside the field and does not shrink it), and
    `setCornerRadiusPx()` now actually reaches the plate (it used to paint the class `RADIUS` regardless).
  - `calculate_centered_overlay_geometry` / `calculate_anchored_dropdown_geometry` take an explicit `field_rect` and
    measure everything from it: the card is flush with the drawn field's top and exactly the drawn field's width (plus
    the flyout shadow), and the anchored gap is measured from the drawn bottom edge. A plate inset inside its widget
    no longer offsets the popup by that inset or sizes it to the widget (measured at scale 1.0/1.5).
  - The card's top edge is no longer parked on the anchored row, which used to leave `(field_height - row_height) / 2`
    px of the field's own rounded plate visible above the popup (2 px at scale 1.0, 4 px at 1.5 — the seam). The card
    instead carries that offset as its top padding (`field_row_offset`), so the anchored row still lands on the field's
    text line — the 2026-10-22 fix — while the two surfaces meet flush.
  - The card takes the FIELD's scaled corner radius instead of `BaseFlyout.CONTENT_RADIUS` (a design-px constant), so
    the card's top corners nest in the plate's; the clip effect and the shadow follow the same value. `UiScale`-driven
    radius drift (6/8 at 1.0, 9/8 at 1.5 → 8/12 before) is gone.
  Note for hosts: both placement helpers now REQUIRE `field_rect` (pass `anchor_widget.field_rect()`); the old
  private `ComboBox._field_rect()` survives as an alias of the public `field_rect()`.
  Tests: `tests/test_combo_field_geometry.py` (13 cases, scale 1.0 + 1.5).

- **List rows, menu rows and menu-strip triggers paint with their own families' keys.** The queue list
  (`TextListWidget`) still painted `dialog.text`, `dialog.button.hover` and
  `button.dialog.default.background.pressed`; context-menu rows and section titles painted `dialog.text`; the menu
  strip's triggers inherited `dialog.text` from the button content layer. Those families now have their own keys
  (`list_item.*`, `menu.*`), so the migration leaves a host able to restyle one control without repainting its
  neighbour. Row states, per widget:
  - `TextListWidget` — rows read `list_item.text.normal`, the selected row's ink `list_item.text.selected`, the hover
    plate `list_item.background.hover` and the selection band `list_item.background.selected` (the old band was a
    pressed BUTTON plate).
  - `ContextMenuRow` / `SectionTitleRow` — label and title read `menu.text`; a disabled row reads
    `menu.text.disabled` instead of fading the borrowed colour through layer opacity (its icon and chevron keep the
    fade, so the row still dims as one plate). Hover/current keeps `list_item.background.hover`: the `menu.*` family
    defines no hover key, the rows are list-shaped, and `docs/user/API_CATALOG.md` documents that one borrow — it is
    the only `token-ownership` finding left in the file.
  - `MenuStrip` — a trigger is a `Button`, so its label would fall back to `dialog.text`; the strip hands it
    `menu.text` through `setForegroundColor` and re-resolves it on `theme_changed` (the ghost variant's own plate is
    untouched).
  - `ListPanel` — the plate's 1 px frame borrowed `flyout.border`; a list panel is not a flyout and the list family
    owns no border key, so the frame reads the shared neutral `separator.color` hairline (values within 5/255 of the
    old edge) and `inspect_spec.token_family` names that token instead.
  `token-ownership` findings for the family: `text_list_widget.py` 3 → 0, `list_panel/{style,widget}.py` 1 + 1 → 0,
  `context_menu/rows.py` 3 → 1 (the documented hover borrow), `menustrip/` 0 → 0. Tests:
  `tests/test_text_list_widget.py` (+3 — the two plates in both themes, the row ink both themes), new
  `tests/test_menu_row_tokens.py` (4 — enabled/disabled ink both themes and the kept hover plate),
  `tests/test_menustrip.py` (+1 — the trigger ink, and a theme switch re-resolving it), new
  `tests/test_list_panel_surface.py` (2 — the frame is the separator hairline, not `flyout.border`, both themes).
  Each of these fails on the pre-migration tree (verified against `HEAD`).

- **A field's underline is its own colour, not a button's.** A disabled output-path field kept a bright underline:
  `draw_bottom_underline` resolved the widget's `class` property to `button.primary`/`button.default` and read
  `.bottom.edge`, so any non-button widget painted a BUTTON colour (a `CustomLineEdit` carries `class="primary"`,
  i.e. `#320078D4`), and "disabled" only faded that colour with alpha. The painter takes an optional
  `token_prefix` (`draw_bottom_underline(..., token_prefix="input")` → `input.underline`; an explicit
  `UnderlineConfig.color` still wins, and a missing family token falls back to the same button colour, so the button
  layer — which always passes an explicit colour — is unchanged). `CustomLineEdit` passes `token_prefix="input"` and
  resolves `input.underline` / `input.underline.focused` / `input.underline.disabled` with `try_get_color`, falling
  back to the exact pre-token colour: a token, when present, owns the colour including its alpha, so the disabled
  state stops faking dimness with transparency. Tokens are optional until the palette ships them — no visual change
  before then, and the explicit `underline_color` setters still override. `docs/user/INPUTS_API.md` and
  `docs/user/API_CATALOG.md` updated. Tests: `tests/test_underline_painter.py` (19 — painter family token, explicit
  colour precedence, absent-token fallback byte-identical to the legacy band, the three line-edit states in both
  themes, explicit override, and "no palette warning" for the family lookup).

- **The host gate no longer reports a palette module's own colours.** `qcolor-at-import` flagged every module-scope
  `QColor` constant, which is exactly what a palette module is made of: the smoke run over the toolkit itself
  returned 234 of them from `palettes.py`. `palette.py`, `palettes.py`, `colors.py` and `colours.py` are exempt by
  basename, and a host whose palette has another name passes `--allow-qcolor GLOB` (repeatable); a widget that reads
  a colour at import is still a finding. Tests: `tests/test_gates.py` (+3 — the palette default, a widget file still
  reported, the custom-glob exemption).

- **`BaseFlyout(gpu_fill=True)` paints an opaque plate, and now says so.** `FlyoutGpuFillWidget` promised the opposite of what
  a `QRhiWidget` can do: its docstring claimed a straight-alpha blended pass that "composites translucently over whatever sibling
  raster widgets are already drawn under it". A `QRhiWidget`'s content is blitted at flush time and *overwrites* the siblings
  under it — `WA_AlwaysStackOnTop` only moves it above everything, a mask is not a blend, and REAL-Video-Enhancer already paid
  for that rule (`00efff55`). The pipeline no longer requests a blend state (QRhi blends only when a `TargetBlend` asks for it),
  the pass clears to alpha 1.0 and the fill uniform forces alpha 1.0, so a colour with alpha < 255 paints opaque instead of
  handing the blit an undefined look; the widget is also explicitly mouse-transparent (a plate, not a hit target). The
  docstring, `BaseFlyout`'s `gpu_fill` comment, `set_background_brush`'s docstring and `docs/user/FLYOUT_SYSTEM.md` now state
  that the GPU path is opaque and that translucency stays on the default QPainter path. The flag stays opt-in, no host call
  site passes it today, and the default `gpu_fill=False` path is untouched. Tests: `tests/test_gpu_fill_qrhi.py` (12 — a
  recording pipeline stand-in proves `_configure_opaque_pipeline` never calls `setTargetBlends`, a fake command buffer proves
  `render()` clears to alpha 1.0 and writes fill alpha 1.0 for a 40-alpha colour, the module source carries no blend factor,
  the docstrings keep no sibling-blending claim, the plate is mouse-transparent and hidden until a *solid* brush, the default
  path has no plate), red-before: all 9 new contract assertions fail on the pre-change tree.

- **`Stepper` and `TimeLineEdit` no longer take Up/Down while idle — the SpinBox arrow bug, resurfaced in two
  subclasses.** Both accepted Up/Down unconditionally and `event.accept()`ed them (stepping by `step` / one minute),
  so a focused field in a `ToolbarRowsSection` row was unreachable by row-to-row navigation — the regression
  `docs/dev/NAVIGATION.md` §1.1 records as fixed for `SpinBox`. They take the **SpinBox shape** of the value-edit
  contract (not `Slider`'s Enter edit mode): both are typed fields (`HH:mm`, typed digits) where Left/Right must stay
  caret movement and neither has an editing affordance to show, so Up/Down now `event.ignore()` and the value steps
  with PageUp/PageDown. Coverage is derived, not hand-listed: `tests/value_controls_allowlist.py` gains
  `KEYBOARD_STEP_CONTROLS` (the typed-field shape) next to `VALUE_CONTROLS` (edit mode), the scan in
  `tests/test_value_control_edit_contract.py` now also flags any class whose `keyPressEvent` steps its own value
  (`setValue`, or a `_step*` helper that writes one), and `tests/test_nav_arrow_key_contract.py` parametrizes over
  both registries — a new value control fails the gate until it declares one of the two shapes. Red-before, on the
  pre-change tree: 4 of the new/parametrized cases fail (`Stepper`/`TimeLineEdit` accept Up while idle and step on
  it). Tests: `tests/test_value_control_edit_contract.py` (19), `tests/test_nav_arrow_key_contract.py` (7),
  `tests/test_stepper.py` (7), `tests/test_time_line_edit.py` (24).

- **The ComboBox card's height is read when it changes, not once at open.** A filter, an item mutation or a
  font/scale change left the card at the height it had when the list opened while the rows, the viewport and the
  scrollbar already used the new one (a filtered 3-row list kept a 190 px card around an 87 px viewport).
  `_refresh_open_overlay()` -> `refresh_geometry()` (scroll offset clamped first) now runs on filter/typing-mode
  changes, add/insert/remove and scale/font changes, and the scroll range has one formula
  (`_max_scroll_offset()`) instead of the overlay's and `removeItem`'s two. The popup card is named
  `ComboBoxOverlay` so a probe can measure it. Audit matrix: `rve-combo-popup-geometry-2026-11-24`.

- **An open ComboBox popup keeps its height in step with its rows.** The card's size was a snapshot taken when the
  list opened (`visible rows × row height`), so a later change to either number left it behind: a `typing_mode=
  "filter"` query that narrowed the rows showed a 6-row card around a 3-row viewport, and items appended while the
  list was open were counted but never materialised. One gate (`ComboBox._refresh_open_overlay` →
  `_DropdownOverlay.refresh_geometry`) now re-derives the card, viewport, row pitch and scrollbar whenever an open
  list's rows or row height change (filter, item mutation, font/scale), clamping the scroll offset to the new list
  first. The list's scroll range also had two formulas — `removeItem` clamped by the total item count while the
  overlay used the visible rows, which disagree under a filter; `ComboBox._max_scroll_offset()` is now the one
  source for the bar, its value handler, the wheel, the overflow test and the mutators. A dead
  `_DropdownOverlay.GAP` (no reader) is gone, and a `removeItem` that empties the list closes the popup instead of
  leaving a shadow-only card (owner question 2026-11-24: "parameters hardcoded by height can desync").

- **The scroll edge fade only promises content that is really past the edge.** A scroll range smaller than the 24 px
  ramp (a panel whose content overflowed its box by two pixels) painted "there is more below" over text that
  already fit; `OverlayScrollArea.edge_fade_sides()` now requires at least a ramp's worth of remaining scroll on
  each side (floor 2 px, so a tiny scroller still shows its edges). RVE hit it on the video-info panel: a 190 px
  box whose content needed 192 px (owner report 2026-11-24).

- **A ComboBox popup open/close cycle no longer defeats `wheel_requires_focus`.** The dropdown never grabs focus while
  it is open, but the flyout close restored focus to its anchor (the field) even when no gesture had focused it —
  this toolkit's `Button` takes no Qt focus from a mouse press. `hasFocus()` then read as "the user deliberately focused
  the control", so the next wheel over a policy-protected combo stepped its value (owner report 2026-11-24). The overlay
  now returns focus to the widget that had it before the list opened (or leaves nothing focused) when the field had
  none, and keeps the field focused for a keyboard-opened list, exactly as before.

- **Selecting a row with the pointer is not a focus grant either.** Round one's "did the field have focus at open" was
  true for a pointer-opened list too: Qt's own click-focus policy focuses the field from a real window-level press
  before the widget's handler runs (the toolkit `Button` adds no focus of its own, but Qt does), so the commit-then-close
  restored the anchor and the next wheel stepped the value the user had just picked (owner report 2026-11-24, second
  round). An open/close cycle now keeps the field focused only for a focus the user's gesture granted (Tab, Enter,
  programmatic) or for a keyboard commit into a mouse-opened list; otherwise it restores the widget that held focus
  before the opening press, or nothing. The reason question goes through `resolve_gesture_focus`, so no widget carries
  its own focus-reason formula.

- **`TopTabHost` gives every page the stack's geometry.** `QStackedLayout` in its default `StackOne` mode lays out only
  the page it shows, so the others keep their size from the last time they were current (Qt's 640x480 at creation, or
  the window's old width). Switching to one of those showed it clipped at that stale width, and the strip it did not
  cover kept the previous page's pixels - measured in the host app as pages at 434x592 and 480x515 inside a 500x571
  host, controls cut mid-word, healed only by a window resize. The host now resizes EVERY page on a stack resize and
  settles each page's layout (`settle_layout`), and fits the page on a tab switch before it paints - the idiom the
  inspector pane already used (`ui/inspector/view.py:108-128`); the guarantee belongs in the host so no consumer repeats
  the event filter.

- **An auto-hiding scrollbar no longer flashes when its widget is first created.** The overlay bar had one state -
  "the axis overflows" - and the auto-hide timer removed it seconds later, so every new scrollable widget showed its
  bar once and faded. AVAILABLE (the axis overflows, the host reserves the space) and VISIBLE (the user scrolled,
  hovered or dragged) are separate now; hidden bars are still positioned, so one that appears later does not show at
  its construction size.

- **An icon-only button sizes to its icon plus padding** (Qt's `QToolButton` rule), floored at the standalone 36 px.
  The hint used to be 36x36 whatever the icon was, so a host stating 35 px glyphs in a 55x45 slot got 36x36 and
  every icon row shifted - measured on a nav rail that shrank from 55x45 to 36x36. `setIcon`/`setIconSize` also ask
  for a new geometry now; before, a hint measured before the icon arrived was never recomputed.

- **The host decides how a tab button is built** (`TopTabHost(tab_factory=…)`). Before, the strip always constructed
  its own `TopTabButton`, so any visual detail the host wanted (padding, radius, a plate that stands away from the
  content, a different height) needed a new knob inside the widget - a guess about which detail would come next, and
  a plate drawn on the button's full rect had its bottom corners cut by the pane. The factory receives
  `(text, tab_height, style)`, returns any widget with Qt's button API (`isChecked`/`setChecked`, `clicked`,
  `setText`, `sizeHint`) and keeps its own geometry; the bar wires the state and the width policy.

- **`SpinBox`/`DoubleSpinBox` can carry Qt's own ▲/▼ step gutter, so a host's
  `QSpinBox` mock can go.** `SpinBox(show_step_buttons=True, field_height=29,
  step_button_width=20)` adds the shape stock `QSpinBox` has — one narrow
  column on the right, ▲ above ▼ — reusing `StepButtonsMixin`'s hold-to-repeat,
  pressed overlay and accent wash (no new tokens: `accent`,
  `input.border.thin`, and the ghost `Button` content colour). Measured off the
  host's migrated Designer rows: field 29 px, gutter 20 px, halves 15 + 14 px;
  clicking the lower arrow moves `2.00 → 1.50` at `single_step=0.5`. The arrows
  step by `singleStep` (int on `SpinBox`, float on `DoubleSpinBox`, snapped like
  `setValue`), each goes disabled at its own bound (`0 - singleStep` is inert at
  the minimum), `setStepButtonsVisible(False)` returns a plain field, and the
  text area — margins and `sizeHint` — shrinks by exactly the gutter width
  (right margin 8 → 28 px, hint 71 → 91 px on a 0…10 field). `StepButtonsMixin`
  gained `STEP_LAYOUT` (`"horizontal"` default, `"vertical"`) and an optional
  `_step_button_enabled(delta)` hook, so `Stepper` (44 px side-by-side gauge,
  22 px arrows) and `TimeLineEdit` paint and lay out exactly as before. Every
  new argument defaults to today's behaviour (`show_step_buttons=False`), so an
  unconfigured `SpinBox` is the old control. Tests:
  `tests/test_spinbox_step_gutter.py` (11 — the host's 29/20 numbers through the
  constructor, the stacked rects, the exact gutter-sized text shrink, the
  hidden-gutter fallback, a rendered grab with a glyph in each half, a
  `QTest.mouseClick` on the lower and the upper arrow, bound disabling, the int
  variant, the untouched plain `SpinBox`, and `Stepper` still side-by-side).

- **`CheckBox` has Qt's tri-state, so a host's `QCheckBox` mock can go.**
  `CheckBox(text, tristate=True)` (or `setTristate(True)`) cycles
  Unchecked → PartiallyChecked → Checked on clicks and `Space` — the exact order
  measured on stock `QCheckBox` 6.11.2 — and answers `checkState()` /
  `setCheckState()` with `Qt.CheckState`, plus Qt's `stateChanged(int)` signal.
  The measured signal order is Qt's: `toggled(bool)` only when the checked bool
  changes (so partial → checked emits `stateChanged` alone), then
  `stateChanged(int)`; `isChecked()` is true for the partial state and a bool
  `setChecked` collapses it (Qt's `checkStateSet`). The indeterminate mark
  paints as a dash in the accent-filled indicator from the existing
  `checkbox.check` / `checkbox.background.checked` tokens — no new tokens, and
  a two-state `CheckBox` paints pixel-identically to before (pinned by
  comparison against itself). Tests: `tests/test_checkbox_tristate.py` (10 —
  the default two-state control, the click/Space cycle, the signal order and
  its idempotence, `setChecked` collapsing partial, `setTristate(False)`
  restoring two-state clicks, and three paint probes: dash vs tick, filled vs
  empty, and tri-state-checked == two-state-checked pixel for pixel).

- **`Button` carries Qt's `autoExclusive` and `autoRepeat`, with Qt's
  measured semantics.** `auto_exclusive=True` / `setAutoExclusive()` unchecks
  the siblings in the same parent that are also exclusive and checkable, and a
  checked exclusive button stays checked when clicked (no `toggled`) — probed
  on stock `QPushButton` 6.11.2, where a non-exclusive sibling is left checked
  beside the exclusive pair, and that is the behaviour implemented.
  `auto_repeat=True` re-emits `pressed`/`clicked` (and the region-scoped pair)
  after `auto_repeat_delay`, then every `auto_repeat_interval` until release,
  leaving the widget, disabling it, or clearing the flag; the defaults are
  Qt's **measured** 300 / 100 ms (`QPushButton().autoRepeatDelay()` is 300, not
  the 500 in the Qt docs summary this was briefed from). Both flags default
  off, so an unconfigured `Button` behaves exactly as before (a sibling test
  pins that unexclusive toggles still stack). `isCheckable()` is public now
  (Qt parity; the host's Find Action code branches on it). A repeat tick does
  not flip a toggle: Qt's stock checkable button toggles on every tick, which
  would thrash the value under the held pointer, and the contract here is
  `pressed`/`clicked`. Tests:
  `tests/test_button_auto_exclusive_repeat.py` (16 — defaults, old behaviour
  without the flag, the three-button exclusive group with the third unchecking
  the others, re-click keeping checked, mixed exclusive/plain siblings,
  non-checkable siblings, programmatic `setChecked`, `isCheckable`, repeat
  counts over a measured hold, interval vs delay rates, silence by default,
  stop on release / on flag clear, region signals, and no per-tick state
  flip). Full suite 2072 passed / 4 skipped, mypy 0 new errors (7 pre-existing
  in untouched modules).

- **Tabs can be styled any way a host wants, and a strip that does not fit reports the width it needs or scrolls.**
  `TopTabHost(tab_style=TabStyle(...))` states gap under the strip, flat buttons (a plate on the selected tab, no
  folder outline, no join cover, no accent underline), radius, padding, spacing, a minimum width and the selection
  token - with today's folder look as the default. `TopTabBar.required_width()` answers how wide the strip must be
  to show every tab at its natural size, and a narrower bar **scrolls horizontally** (overlay bar, wheel included)
  instead of clipping its last tabs with no affordance - measured on a host whose fifth tab was simply hidden.
  The overflow bar is a THIN strip in its own row **under** the tabs (4 px, `SCROLL_STRIP_H`), never an overlay on top of them,
  and it is hidden outright when nothing overflows (a faded-out bar still read as "always visible").
  `TopTabHost(pane_fill_token=None)` additionally drops the pane fill, and `TabStyle(border=False)` its stroke.

- **`progress.track.background` is a palette token** (light `#e6e6e6`, dark `#3c3c3c`). A host whose page overrides a
  single progress bar's track had no way to carry that colour once its stylesheet was gone: `slider.track.background`
  is the global bar colour, and a host-only token cannot be registered (the palette builder refuses names FLUENT
  does not carry). Measured on the migrating host: the bar's track is `417x25` of the page.

- **A host can tell the tab host NOT to paint its pane: `TopTabHost(pane_fill_token=None)`.** The pane always
  cleared its rectangle and filled a surface, so a page that paints its own body showed the pane's colour in every
  gap inside the tabs - measured on a migrated page where the stock build was uniform `#16191d` (its QSS painted
  every widget) and the pane showed `#1f232a` underneath. `None` skips both the clear and the fill; the rounded
  stroke stays.

- **`TextListWidget` reports `QListWidget`'s own minimum (70x70, scaled) instead of zero.** A zero minimum lets a
  box layout hand the list its row's whole leftover; the stock list keeps 70 px and the row keeps its split.

- **`TextListWidget` — a compact flat text list, so a host's queue stops being a stock `QListWidget`.** `IconListWidget` is a navigation list (one `Button` per row, 44 px rows, a plate behind each); migrating a queue of names to it measured **+3.2 % on the page**, because the row chrome is a different control, not a different style of the same one. `TextListWidget` paints text rows of a stated height (22 px default) with one selection band, hover feedback, keyboard Up/Down and the calls a `QListWidget` host makes (`addItem`/`insertItem`/`takeItem`/`clear`/`count`/`itemText`/`currentRow`/`setCurrentRow`), on a token plate with no stylesheet. Tests: `tests/test_text_list_widget.py` (7).

- **`RichTextView.setTextPixelSize` sizes the text in pixels, not points.** `setFontPointSize(12)` converts through the screen DPI (12 pt = 16 px on a 96 dpi desktop), so a host whose design is stated in pixels - RVE's controls are 12 px - saw every line of a migrated pane grow. The pixel setter states the size directly and re-syncs the wrapped height. Tests: `tests/test_rich_text_view.py` (8 in the file).

- **`RichTextView` — a scrolling rich-text pane, so a host stops keeping a read-only `QTextEdit` for one.** Three panes in the migrating host were the same control from different call sites: release notes (`setMarkdown`), a system-info panel (`setText`), a video-info panel (`setFontPointSize` + `setText` with HTML). None could move, because the toolkit had no word-wrapped rich text **with a scroll host** (`Text`/`Label` do not scroll, `ConsoleView` has no rich text). `RichTextView` composes an `OverlayScrollArea` with a variant `Label` and exposes those calls; the one non-obvious part is `_sync_height` — with `widgetResizable` the scroll area fixes the width, and a QLabel-derived widget does not report the wrapped height it needs at that width, so without it the text is clipped instead of scrolled. Tests: `tests/test_rich_text_view.py` (6).

- **The stock-widget call surface a migrating host actually uses: `ConsoleView.setPlainText/setHtml/verticalScrollBar` and `IconListWidget.addItem/insertItem/takeItem`.** A lane migrating a log pane found `ConsoleView` had no `setPlainText` (the glue sets the whole log), no `setHtml` (the Designer's retranslate) and no `verticalScrollBar().setValue(maximum())` (the pin-to-bottom), and the queue list had no `addItem`/`insertItem`/`takeItem`, so both stayed stock. `setHtml` shows the document's PLAIN text (a painted console has no rich-text engine), the scrollbar is a `QScrollBar`-shaped facade over the console's own scroll (`_content_height` is now the single owner of the range), and `insertItem` rebuilds the rows because each nav button is wired to the row index it had at build time. `ConsoleView`/`ConsoleLine` are exported from `sli_ui_toolkit.widgets` (they were not public). Tests: `tests/test_host_compat_surfaces.py` (5).

- **`surface.page` is a palette token.** A page body is not a dialog surface: hosts keep the navigation/page colour apart from `surface.background` (which the toolkit's controls paint), so `SurfacePanel` had no honest token to read. Light `#f5f5f5`, dark `#1e1e1e`; a host overrides it with its own value.

- **`SurfacePanel` paints a container background from a token, so a host can stop styling pages with QSS.** Nothing in the toolkit painted a plain surface: `SurfaceScrollArea` did it for scroll bodies, but a navigation page is a layout of panels, and a host that deletes its page stylesheets lost the page colour. `SurfacePanel(background_token=, radius=, border_token=)` fills (optionally rounds and strokes) one comment-free widget through `ThemeManager`, re-reading on `theme_changed`; an unknown token paints nothing and logs instead of silently painting the `surface.background` fallback `get_color` returns. Square fills are not antialiased (a rounded-edge pass left a translucent 1 px rim, corner alpha 63 of 255). Tests: `tests/test_surface_panel.py` (7).

- **`TopTabHost(pane_inset=, chrome_inset=, tab_height=)` reproduces a stock `QTabWidget`'s pane geometry.** The rounded pane's 2 px content inset (`PANE_CONTENT_INSET`) and the 1 px chrome are right for a styled host and wrong for a page replacing a stock tab widget: measured on a migrated settings page, the tab bar pushed the pane 7 px down and 2 px in, the page's stack went 1008 -> 1002 px wide, and every control inside moved 1-4 px (widget ink up to 46 %). `pane_inset=None` keeps the radius-derived default, `chrome_inset` defaults to 1, so nothing changes for existing hosts; a flat pane is `tab_height=22, pane_radius=0, pane_inset=0, chrome_inset=0`. Tests: `tests/test_top_tab_host_geometry.py` (3).

- **`OverlayScrollArea(content_inset=N)` reproduces a stock `QScrollArea`'s frame inset.** The overlay area sets `NoFrame` and owns `setViewportMargins` for its bar, so a host that replaces a stock scroll area loses the stock `StyledPanel` frame's one pixel on every side: measured on a migrated page, content went **1008 → 1010 px** wide and every child shifted, a 2.5 % whole-page pixel deviation with no style difference at all. `content_inset` insets the viewport on all four sides and adds to (never replaces) the bar's reserved margin; `SurfaceScrollArea` now forwards every `OverlayScrollArea` option, so the surface answer and the stock geometry compose. Tests: `tests/test_scroll_area_content_inset.py` (4).

- **`ImageLabel` paints a static pixmap, so image hosts no longer need a stock `QLabel`.** The toolkit had no painter-based widget for `setPixmap` / `setScaledContents`, which kept every image and preview label outside the "no stock Q* widget" rule. `ui/widgets/atomic/image_label.py` mirrors the Designer-facing surface (`setPixmap`/`pixmap`, `setScaledContents`/`hasScaledContents`, `setAlignment`/`alignment`, `clear`, `text()` = `""`; `setText` warns and changes nothing) and paints from a transparent surface — optional `background_token` fills it through `ThemeManager`, never QSS. Unscaled, the pixmap is drawn at `deviceIndependentSize()` (so a DPR-tagged 2× screenshot is not blurry) at the position `QStyle::alignedRect` gives — integer division, right-to-left aware — with QLabel's default alignment (`AlignLeft | AlignVCenter`); `setScaledContents(True)` stretches over the contents rect like `QLabel`, because a host that replaced the widget measured a 1-2 % page deviation while this widget preserved the aspect ratio. `sizeHint()` is the pixmap's logical size, `minimumSizeHint()` drops to zero only for scaled contents, and the widget sets `WA_TranslucentBackground` so uncovered corners show the parent surface rather than a palette box. Tests: `tests/test_image_label.py` (10 — set/clear, scaled vs unscaled hint, DPR-tagged hint, centred and aligned draws, stretched coverage, transparent default and token background, the `setText` no-op) and `tests/test_image_label_qlabel_parity.py` (39 — the oracle is `QLabel` itself: byte-identical unscaled placement over six sizes × five alignments plus the default, and scaled coverage with a bounded filter delta).

- **The playhead and the selection wash now render ON TOP of the GPU filmstrip band.** A child widget composites above every `QPainter` pass of its parent, so the band (`StripBand`) hid the playhead line and the selection wash wherever it covered the strip row — the old answer was a docstring obligation ("the renderer draws those itself") that no test could enforce and the host renderer may not have honoured. `TimelineOverlay` (`ui/widgets/composite/timeline_widget/overlay.py`) is one more child of the timeline: `WA_TranslucentBackground`, `WA_TransparentForMouseEvents`, no focus, painting ONLY those two things. `TimelineWidget.enable_strip_band` creates it, `sync_strip_band` places it from `band.band_rect()` — the same single-owner rect the band got — and raises it **after** `band.place`, `disable_strip_band` destroys it, and it stays hidden while no band is active; hit-testing, wheel zoom and scrub stay on the timeline. Its paint translates the painter onto the parent's CONTENT frame by exactly the band offset (no second `scroll` arithmetic) and calls the two paint bodies extracted out of `render.paint_timeline`: `render.paint_selection_wash(widget, painter, geo, *, start_x, end_x)` and `render.paint_playhead(widget, painter, geo, *, start_x, end_x)` — the parent pass and the overlay draw the SAME code with the SAME culling, and the parent keeps drawing both, so a timeline without a band is unchanged. The renderer's job is now tiles only. Tests: `tests/test_timeline_playhead_overlay.py` (8 — the overlay is a visible child after the band in `children()` order and stays topmost after a re-sync; transparent to mouse events, no focus, a click at the band's y still reaches the timeline's press path through `QApplication.widgetAt`; geometry equals the band rect at three scroll values and after a zoom; a `render()` into a `QImage` calls both shared functions once with the band's content span and `dx == -band_rect.left()`, the playhead content x satisfies `x_head == local_x + gutter + scroll`, and the pixel column carries ink; with the band disabled the overlay is gone and the parent pass still draws wash + playhead; source gates that `strip_band.py` no longer assigns the chrome to the renderer and that the overlay reads only `content_geometry`). Full suite 1943 passed / 4 skipped, mypy 0 errors. The composited result (overlay pixels over the band's GPU texture) is a live-capture gate, not an offscreen assertion.

- **A host can own the horizontal axis: the overlay h-thumb is now opt-out.** `OverlayScrollArea` (and therefore `SurfaceScrollArea`) gains `set_horizontal_scrollbar_enabled(bool)` / `horizontal_scrollbar_enabled()`. With the flag off the custom horizontal thumb is never made visible — including on scroll activity or a persistent auto-hide policy that would normally re-show it — and no bottom viewport margin is reserved for it, while the native `QAbstractScrollArea` horizontal scrollbar keeps its range and `setValue` control (it is the scrolling mechanism). Default is `True`, so every existing host keeps today's two-bar behaviour, and the vertical overlay thumb is untouched. This is for hosts that draw their own horizontal control for the same axis (a timeline footer bar), where two thumbs appeared for one axis. Tests: `tests/test_scroll_area_h_scrollbar_toggle.py` (5 — default thumb shown with its margin; flag off hides it and reserves no margin with the native range/value intact; scroll activity and `set_scrollbar_auto_hide(None)` cannot resurrect it; vertical unaffected; re-enabling restores thumb + margin).

- **`StripBand` — the timeline's filmstrip row can be drawn by the host as one GPU pass.** A new `QRhiWidget` child (`ui/widgets/composite/timeline_widget/strip_band.py`, exported from `sli_ui_toolkit.widgets`) holds the GPU lifecycle and the view state, and calls an injected renderer: `set_renderer(render, release)` where `render(command_buffer, band)` draws the tiles for `band.view()` and `release()` drops the host's GPU resources. `initialize()` creates nothing app-specific, `render()` forwards the command buffer, `releaseResources()` forwards the release — no readback, no `QImage`, no timers. `set_view(scroll_x, zoom)` is synchronous and idempotent (one `update()` per call, no settle gate or debounce), `place(rect)`/`band_rect()` keep the band over the strip row only, and `device_pixel_ratio()`/`device_pixel_size()` pass the live ratio through unrounded (the host renders at device pixels). The widget is paint-only (transparent to mouse events, no focus), so scrub/wheel on the timeline keep working; it stays app-agnostic — frames, scenes and tile geometry never enter the toolkit. `TimelineWidget` wires it opt-in: `enable_strip_band(render=None, release=None)` creates/places/syncs the child and returns it, `disable_strip_band()` drops it, `sync_strip_band()` re-places and re-pushes the view (called by the widget on resize and every viewport commit), `strip_band_rect()` is the band area in widget coordinates. While a visible band covers the strip row, `render.draw_thumbnail_strip(..., draw_tiles=False)` keeps the background fill and stops drawing per-tile pixmaps underneath it, so the two paths never both pay for the strip. Tests: `tests/test_timeline_strip_band.py` (13 — view store/one update per call, renderer/release injection and silent no-ops, placement in a fake parent, ratio passthrough unrounded at a fractional ratio, a source-level assertion that the module owns no timer/readback symbol, and the timeline hook end to end). The QRhi path itself needs a mapped window with an RHI backend and is not asserted offscreen.

- **The advertised export surface no longer drifts from the code it names.** `sli_ui_toolkit.widgets.__all__` omitted
  `SurfacePanel` even though the module imported it, `docs/user/API_CATALOG.md` sold it as a `widgets` export and a
  host already imported it through that path — it was public only by accident, and a star-import consumer lost the
  name. Conversely `ui/widgets/composite.__all__` still listed `FlyoutMode`, an `Enum` that existed only in the removed
  `unified_flyout` package: `from ... import *` raised `AttributeError` on it. `SurfacePanel` is listed now,
  `FlyoutMode` is gone (the current `BaseFlyout` family has no mode concept), and `tests/test_public_api.py` pins
  every public module's `__all__` to resolve via `getattr` and to star-import in a fresh interpreter, plus
  `SurfacePanel`'s catalogue-backed entry (3 of the added tests fail on the pre-change tree).

- **Every item mutation re-measures a combo's width.** `setItemText` was fixed earlier; `addItem`, `addItems`,
  `insertItem`, `removeItem` and `clear` still only repainted, so a field laid out before its items arrived kept the
  empty 100 px floor (measured: 100 px wide against a 139 px hint, eliding the selected text).

- **A `ComboBox` never elides an item that its own `sizeHint` says fits.**
  The hint measured `paint_font` (right) but added only `2 × 12` px of padding
  to a raw `horizontalAdvance`, so on the host's retranslate()-filled item
  `sudo_scene_detect` it landed at 130 px: the painted text rect is
  `width - 2·padding = 106`, and `QFontMetrics.elidedText` elides at a limit
  equal to the advance (measured: 106 → `sudo_scene_dete…`, 107 → the whole
  string), so a field sized by its own hint still elided. `_content_width_hint`
  now measures through `measure_text_width` — the toolkit's advance/boundingRect
  normalizer — and adds the same `TEXT_HORIZONTAL_PADDING` on both sides the
  content layer paints with: 139 px for that item, and the layer's own
  `elidedText` call at that width returns the full string. Also checked: a
  name-with-the-same-font-at-scale case and the existing `setItemText`
  re-measure stay green. Tests: `tests/test_field_width_contract.py` (4 —
  including `test_a_combo_never_sizes_below_the_text_it_paints`, which asserts
  `sizeHint().width() >= painted advance + 2·padding` **and** re-runs Qt's
  elider at the resulting text-rect width).

- **`TextListWidget`'s inner scroll area is `Preferred`, which is what makes the list take `QListWidget`'s share of
  its row.** A layout item inherits the expansion of the widget's own layout, and an Expanding child made the
  list claim its row's leftover: measured on a migrated queue page, the list took 330 px against the stock 256 and
  the button column beside it lost 79 px. With the inner area Preferred the row splits 256/200 exactly like the
  stock list, and the page measures 1.46 % instead of 2.72 %.

- **A checkbox outline is a crisp 1 px line, not a blurred 2 px one.** The indicator's `drawRoundedRect` centred a 1 px pen on an integer edge, so half of it fell outside the box and antialiased into two grey rows - measured against the stock QSS box (crisp white border) on a migrated settings row. The stroke is drawn on a rect inset by half a pen width; the box keeps its size, the border lands on whole pixels.

- **`ImageLabel` keeps the slot a host gives it: `minimumSizeHint` is the pixmap's size clamped by the widget's maximum, not zero.** With scaled contents the label reported no minimum, so a row whose other members add up to the whole width starved an info icon to 0 px while the stock `QLabel` kept its 25 - measured on a migrated settings row where the icon disappeared entirely. Unscaled behaviour is unchanged.

- **A double spin box prints and parses its value through the LOCALE, like Qt's `QDoubleSpinBox`.** The formatter was `f"{value:.{decimals}f}"`, so a Russian desktop showed `3.5` where the stock widget shows `3,5` - a host replacing the widget measured a text change on every setting row. `_format` now uses `QLocale().toString`, and the editor accepts the locale separator as well as a plain `.` (it parsed with `float(text)`, which rejects the glyph the user sees). Tests: `tests/test_spinbox_locale.py` (5).

- **The button ripple measures wall time and keeps its edge readable: the wave no longer stretches on a busy frame or dies before it reaches the border.** Two defects in one layer (`ui/widgets/buttons/layers/ripple.py`). (1) `_elapsed` advanced by a fixed `TICK_MS` per timeout, so every GUI-thread hitch was ADDED to the wave: measured on the pre-change tree with a busy paint override, 20 ms/frame stretched the 280 ms wave to **413 ms** and 26 ms/frame to **527 ms** — 18 frames over 43 fps — while a 60 ms stall at press made it **334 ms**. (2) The overlay opacity was `peak * (1 - progress)` — brightest at t=0 and only fading — while the radius eased out. Sampled per frame on a real window (xcb, 180x48 button): the wave covered 31 % of the button in the first 32 ms, was 90 % of its radius at 192 ms, and its edge contrast fell to **9/255 at 192 ms and 2/255 at 256 ms** of a 280 ms wave, i.e. the last ~100 ms carried no visible motion. Now the elapsed time comes from a `QElapsedTimer` (the same measurement `MarqueeDriver` uses for its phase), so a slow frame shortens the remaining frames — 20 ms/frame runs **218 ms**, 26 ms/frame **223 ms**, with a stall absorbed instead of appended. The envelope is `wave_opacity` (ramp in over the first 10 %, hold the peak until 62 %, smoothstep fade over the last third) over `wave_radius` (ease-out quad), sampled at `TICK_MS = 8`: 25 frames over 200 ms with peak contrast held from 24 ms to 128 ms and the fade gone by 184 ms. `DURATION_MS` / `get_ripple_duration_ms()` default drops 280 → **200 ms**, inside the toolkit's documented 100–200 ms band (the app's own flyouts run 80 ms). `theme_manager`'s `DURATION_MS` fallbacks follow. Tests: `tests/test_ripple_motion.py` (7 — the envelope's ramp/hold/fade and monotonicity, radius monotonicity and fast start, the 200 ms default and the `set_ripple_duration_ms` class-attribute sync, a 50 ms hitch advancing `_elapsed` by measured time instead of one tick, a hidden widget ending the wave, and a painted mid-wave contrast ≥ 25/255 with a tail ≤ 4/255; the contrast probe reads 14/255 and the tick probe 16 ms on the pre-change clone). Full suite 1950 passed / 4 skipped, mypy 0 errors.

- **A gesture now costs one geometry recomputation and one commit: the duplicate commits and the stale band place are gone.** Measured on the pre-change tree (2026-11-04): one zoom tick placed the filmstrip band **twice**, and the first place ran from `resizeEvent` *inside* the width pin — i.e. with the pre-commit zoom and the pre-commit scroll (`set_view(0, 0.001321…)` before the commit that moved the view to `(80, 0.001652…)`); a live resize turn of a FITTED view committed **three** times (`fitView`, `liveResize`, then a no-change `settle`); and a programmatic **range** change committed **twice** (`hostScroll` ×2) because `rangeChanged` was treated as a user scroll. Four single-site fixes: `TimelineWidget.resizeEvent` no longer places the band while `_suppress_resize_recalc` marks our own width pin (the operation that owns the pin places it after its commit; `_on_scale_changed` gained the explicit place it used to get from that resize), `interaction.schedule_live_resize` re-frames a fitted view in the SAME pass as its geometry commit (`viewport_geometry_changed(..., fit=True)` with the new `interaction.fitted_state` building the payload `fit_view` used to compute) instead of `fit_view` + a second commit, `interaction.viewport_geometry_changed` skips a pass whose state equals the committed one (the settle flush's no-change `settle` commit; the fixed width is still synced), and `interaction.host_scroll` returns on a two-argument range change (a range shrink that clamps the value still arrives as a real `valueChanged` step). After: one zoom tick = **1** `setFixedWidth` write, **1** band place/`set_view` carrying the committed view, **1** `_commitState` (API centre and wheel cursor anchors); one fitted live-resize turn including the settle flush = **1** `liveResize` commit, and the view is still fitted; a range change = **0** commits with the deferred ingest fit intact. The settle gate (120 ms) and the protected ingest fit are untouched — `test_armed_gate_still_runs_the_deferred_fit` and `test_a_range_change_does_not_retire_the_deferred_fit` stay green. Tests: `tests/test_timeline_one_gesture.py` (5 — counters only, red on the pre-change tree: 5 failed at the numbers above), the six timeline guard modules unchanged, full suite 1935 passed / 4 skipped, mypy 0 errors.

- **A zoom-in straight from a fitted view no longer loses the centre block.** `viewport.commit_zoom` clamped the anchor target against the host scrollbar range as it was *before* `update_fixed_width` widened the content, and a fitted view has `maximum() == minimum() == 0` — so every anchor target clamped to 0 and the view snapped back to the start of the recording while the zoom itself applied. Measured on the pre-fix tree (`set_zoom(0.2)` from a fitted view of 120 snapshots): scroll stayed at **0** and the block under the viewport centre moved from frame index 1253.05 to 8.28 — **31866 px** of drift, exactly the anchor target that was discarded; the old centring tests could not see it because both of their measurements sat in the same clamped state (the second zoom started from the already-collapsed scroll 0). Same defect on the Ctrl+wheel path from a fitted view (209.7 px under the cursor; it anchors the cursor, not the centre) and on fit-then-zoom (55924.5 px). The order is now widen-then-clamp: `commit_zoom` calls `update_fixed_width(widget, new_zoom)` (a new optional `zoom` argument on `viewport.update_fixed_width`, so the width can follow the commit's target zoom without writing `_zoom_level` outside `commit_state`) before reading the range it clamps against; the QScrollArea widget-resize filter updates the range synchronously, and the bar's signals stay blocked across widen + `setValue` so the range change cannot re-enter `interaction.host_scroll` and re-commit at the still-old zoom. `viewport.logical_width_for_zoom` is the one width formula behind `get_logical_width`, `_snapshot_with_zoom` and `update_fixed_width`. After: scroll **31866**, centre index 1253.05 (**0.0 px**); wheel 0.3 px; fit-then-zoom 0.4 px; a resize after the zoom keeps the anchored scroll value and moves the centre by exactly half the viewport-width change (100.0 px of +200 px), which is host scroll semantics, not an anchor loss. One existing number changed and is the finding: `tests/test_timeline_tokens.py::test_scroll_round_trip_no_thrash` read `home = 0` after `set_zoom(1.0)` from the fitted view (the pre-fix collapse); it is now 52689, so the round-trip target is that home instead of `bar.minimum()`. Tests: `tests/test_timeline_window_contract.py` — `test_zoom_in_from_fitted_view_holds_center`, `test_zoom_in_from_fitted_view_holds_time_under_cursor`, `test_fit_then_zoom_holds_center`, `test_resize_after_zoom_keeps_the_anchored_scroll` (all four red on the pre-fix tree at the numbers above, green after), with the existing centering, emit-count and settle-gate tests unchanged and green.

- **A view the caller has already framed is no longer re-framed 120 ms later by the deferred ingest fit — this is what made `test_set_zoom_anchor_variants_hold_center` fail alone and pass on the same seed.** `set_data` does not fit synchronously: `ingest_data` sets `_needs_fit_view` and arms `_layout_settle` 120 ms out, and nothing retired that fit when the caller (or the user) changed the view inside the window. Measured on the pre-fix tree: `set_data` then `set_zoom(0.5)` snapped back to `min_zoom`, a Ctrl+wheel step from 1.0 to 0.8 snapped back to `min_zoom`, and a scroll jumped to 0 — all ~120 ms after the gesture. The centering tests were the test-side face of it: a runner slow enough to spend 120 ms inside the test's own geometry work got the flush delivered between the two centre measurements (41.5 s of centre drift and a second `zoomChanged`, green on the warm rerun of the same seed, red alone — no seed or order involved). Three retirement sites, each the single funnel for its gesture: `viewport.fit_view` (a completed fit satisfies the deferred one), `viewport.commit_zoom` (an explicit zoom — API and wheel both funnel through it), and `interaction.host_scroll` (an explicit scroll position). With no gesture the deferred fit still runs exactly as before. Tests: `tests/test_timeline_window_contract.py::test_explicit_view_change_retires_the_pending_ingest_fit` (3 — an explicit fit leaves nothing pending, and a zoom / a user scroll committed inside the ingest window survive the flush; red before: `min_zoom` and scroll 0). Red-before on the unmodified test module: the anchor test fails at 41.5 s drift with 2 emits when its pumps are slowed to 150 ms; after: green at drift 0 with 1 emit, both anchors. Full tier 1905 passed / 4 skipped.

### Docs

- the `gates` and `RichTextView` examples read files with `encoding="utf-8"`, so a host that copies them does
  not decode a UTF-8 source with the platform's ANSI code page (cp1251 on the measured Windows box).

- **20 documentation files were checked against executable code, and the claims that were false were replaced with `src/…:<line>` citations.** Four lanes read `__init__.py`/`__all__`, signatures, dataclass fields, palettes and the implementing statements before touching a line. Corrected, among others: `Button` defaults to **36×36** px, not 44 (`buttons/button.py:331`); a context-menu row is **32** px (`context_menu/rows.py:262`); the slider's press animation is **140** ms (`atomic/slider.py:98`); `ButtonRegion` has **37** annotated fields and no `menu` (`buttons/regions.py:24`); there is no `Button(menu=…)`, no `Button.getText()`, no `Button._lp_timer`, the implicit region id is `_main`, and `Button(label, …)` passes an icon, not text; `EditableListItem` is a `QWidget`, not a `Button`, with no rating hooks; the toast width has an undocumented 260 px floor (`toast/manager.py:133`); `ContextMenu` is a `BaseFlyout`, not a `QMenu`; a pinned flyout's offset floors at `SHADOW_RADIUS` and the manager repositions it itself (`managers/flyout_manager.py:619`); `titlebar.menu.hover` is declared but never read by `MenuStrip`; `BaseDialog` paints `surface.background` while both dialogs override it; the DPR allowlist holds **three** entries and the tree reports three findings; and the 4.0.0 deletions (`help_document/`, `text_view/`, `inspector/code.py`, `unified_flyout/`, the `custom_title_bar.py` shim) are no longer cited as live paths. `docs/user/API_CATALOG.md` regained the 14 missing top-level exports and an index for the 62 unmentioned `widgets.__all__` names. Two stale source comments in `base_flyout/{widget,placement}.py` were corrected in the same wave (AST-identical, comments only). Documentation and comments only — no behaviour change; suite 3060 passed / 4 skipped.

- **Seven documentation drifts corrected against the code they name (docs-only, no `src/` change).** A doc that names a retired symbol or a non-existent option is a correctness defect — an agent executes it — so each claim was re-opened at its line and fixed to the code, never the reverse: `docs/user/LABELS_API.md` now opens on `Text` (three modes, `Text.__init__` options, `register_text_variant`) and states that `Label`/`LabelConfig` are internal (`DropZoneLabel`'s base plus the three named capability gaps), instead of presenting them as the public widget; `docs/user/API_CATALOG.md`'s `configure_toolkit` row lists the real signature (`rating_gesture_factory`, `dragdrop_service_getter` — it was documented as the non-existent `dragdrop_service` —, `context_menu_surface`, `default_underline_fade`); `docs/dev/FAMILIES.md` names the packages' defining modules (`sidebar_nav_list/widget.py`, `list_panel/widget.py`, `toast/notification.py`, `simple_options_flyout/widget.py`) instead of flat files that no longer exist; `docs/dev/NAVIGATION.md` cites `AutoNavigationSection` at `navigation_sections.py:548` (was 413) and attributes `_nav_side`/`_nearest_focus`/`_nav_exit` to the code that actually reads them, with current line numbers; `docs/dev/DESIGN_LANGUAGE.md`'s typography section says `Text` (`plain`/`document`/`code`) and lists the real kwargs; `docs/dev/TEXT_UNIFICATION.md` marks the proposed `formatting` / `line_numbers` / `show_toc` constructor options as **not implemented** and names what exists (`set_line_number_start`, `canvas().set_line_number_map`, host-composed TOC), with a corrected constructor sketch and a `shipped in 4.0.0` status; `docs/user/TEXT_VIEW_API.md` says on its first line that `TextView` is gone and points at `Text`, `TextScrollArea` and `LABELS_API.md`. Remaining `Label(...)` examples that would raise `ImportError` (`BUTTON_API.md`, `INPUTS_API.md`, `CONFIGURATION.md`) now use `Text`. Suite unchanged at 2224 passed / 4 skipped.

## 4.0.1

### Fixed
- **The package can actually be uploaded to PyPI.** `pyproject.toml` declared `Framework :: Qt :: 6`, which is not in the trove list — PyPI answered `400 Bad Request: 'Framework :: Qt :: 6' is not a valid classifier` and the 4.0.0 distributions never reached the index (the tag and the GitHub release exist; the version was skipped, deliberately, rather than moving a published tag). Replaced with the valid `Environment :: X11 Applications :: Qt`. `twine check` does not validate classifiers, so the publish workflow is the gate that caught it.

## 4.0.0

First public 4.x release: the line was developed under internal `4.0`–`4.2`
version stamps that were never published (PyPI/GitHub tags stop at `3.1.11`),
so this section carries the whole accumulated range as one release. It is
**breaking** — `TextView`, `HelpDocumentView` and the exported `Label`/
`LabelConfig` are gone; see `Removed` below for the per-class migration.

### Breaking

- **`NavigationSection.focus_first/last` now require `reason: Qt.FocusReason`** — `focus_first(self, ref_x=None, *, reason: Qt.FocusReason)` / `focus_last(..., *, reason)`. All sections (`ToolbarRowsSection`, `IconListNavSection`, `SessionPickerSection`, `TabStripSection`) and every `NavigationManager` call site (`register` bootstrap, `focus_section_for_owner`, `_neighbor` handoff, `eventFilter` bootstrap) now pass `NavigationManager.current_focus_reason()` / `nav_graph.focus_reason()`. Old `spec.focus_first()` without `reason` raises `TypeError`.

- **`NavigationManager.declare_graph(specs)` added** — explicit top→bottom graph declaration replaces implicit ordering by `register()` call order. `register()` remains for dynamic tab/flyout sections but is deprecated for static shell.

- The unified flyout (dual-list picker) and the rating row moved out of the
  toolkit into the host application (Improve-ImgSLI `src/ui/widgets/`).
  Removed from the toolkit: `UnifiedFlyout` / `UnifiedFlyoutItem` /
  `SimpleUnifiedFlyoutStore` / `SimpleUnifiedFlyoutController` /
  `RatingListItem` and the whole `unified_flyout` package. The generic,
  reusable part stays as a new public widget: **`ListPanel`** +
  **`ListRowSpec`** (scrollable multi-select list panel with marquee
  selection, drag&drop drop indicators and a host-supplied row factory;
  exported from `sli_ui_toolkit.widgets`). Pure multi-move list helpers
  moved to `sli_ui_toolkit.ui.widgets.helpers.multi_move`. The demo app's
  `flyouts_page.py` now shows a `ListPanel`-based assembly example.

- Title-bar menus moved out of the toolkit. `TitleBarMenu` / `TitleBarMenuStrip`
  and `CustomTitleBar.set_menu_strip` are **removed**; `TitleBarPresets.app_shell`
  now takes `leading: QWidget | None` instead of `menus=`. `CustomTitleBar` is a
  generic shell — hosts inject their own leading-zone widget (e.g. File/Help
  trigger buttons) via `set_leading`/`app_shell(leading=…)` and open their own
  dropdowns (toolkit `ContextMenu` with an explicit `surface=`) as the app
  decides (popup vs in-window). The toolkit no longer knows about
  `context_menu_surface` for the title bar.

### Removed

- **`HelpDocumentView`, `TextView` and the two old text packages are DELETED — the engine under `ui/widgets/text/engine/` is the only implementation (text-unification wave C, step 2b-2).** Every module under `ui/widgets/composite/text_view/` was already a one-line delegate (`markdown`, `canvas`, `canvas_paint`, `constants`, `document`, `document_mode`, `editing`, `events`, `highlight`, `painter`, `selection`, `structure`, `text_index`, `layout/*`); `widget.py` (the real `TextView`) and the whole `ui/widgets/composite/help_document/` package (`view`, `canvas`, `image_lightbox`) are gone with them. Public surface: `HelpDocumentView` and `TextView` are removed from `sli_ui_toolkit.widgets` and `sli_ui_toolkit.ui.widgets.composite` (imports and `__all__`); `TextCanvas` stays exported but IS the engine class (`TextCanvasCore`, one class — the wrapper subclass is gone), and `TextSelection` / `python_line_spans` / `python_span_colors` are re-sourced from `text.engine.{selection,highlight}`. Callers migrated in the same change: the inspector **Docs** page (`Text(mode="document")` inside `TextScrollArea`, links/anchors unchanged), the inspector **Code** editor (`Text(mode="code")` + host scroller; gutter map, fold rows, gap-marker clicks, edit/revert/save all unchanged), `PreviewPanel`/`NonPropagatingTextEdit` (now a `TextScrollArea` subclass with the same consume-the-wheel-at-the-edges policy), and `MarkdownHelpDialog` (each page is `Text(mode="document")`; the dialog itself is KEPT — demo-only per `docs/dev/TODO.md`, its deletion is a separate decision). Migration for hosts: `TextView(code)` → `Text(code, mode="code", editable=True)` in a host scroller (`TextScrollArea(code, mode="code")` in the toolkit) — `Text` is a plain `QWidget` and never scrolls; `enter_edit_mode()`/`exit_edit_mode()` → `set_editing(True/False)` on `Text` (the host keeps its convenience spellings); `is_document()` → `mode() == "document"`; `scroll_to_anchor()` returns the host y (`bool` → `int | None`). `HelpDocumentView(md)` → `Text(md, mode="document")` + host-owned chrome: TOC list, image lightbox and search box compose OUTSIDE the widget (`Text` emits `linkActivated`/`imageActivated` and exposes `anchor_y`/`scroll_to_anchor`/`scroll_to_text`/`size_hint_from_content`). `HelpDocumentView`'s `set_show_toc`-style options are not re-created — TOC chrome was always the host's. Tests: 1667 → 1657 passed (0 failures/errors), every removed test named: `test_help_document_view.py` -3 (TOC link pitch, TOC restyle after nav — TOC chrome deleted with the host; lightbox CSD offset — the lightbox widget is gone, the host owns the viewer), `test_live_stale_widgets.py` -3 (`HelpDocumentView` root/TOC padding + its scale-only granularity case; document re-layout on a live scale is pinned by `test_help_document_scale.py`), `test_text_engine_motion.py` -3 (four shim-identity tests deleted, one engine-path guard added), `test_text_view.py` -1 (document image lightbox — covered by `test_help_document_view.py::test_help_document_figure_click_emits_image_activated`); the remaining 33 + 31 + 4 + 3 tests were re-pointed at `Text`/`TextScrollArea`/the engine and stay green. `docs/user/TEXT_VIEW_API.md` still describes the deleted widget — docs are out of this wave's scope.

- **`Label` / `LabelConfig` are gone from the public surface (text-unification wave C).** The surviving widget is `Text` (`mode="plain"` for static text, `document`/`code` for the painted engine), and every app-side caller now uses it. `sli_ui_toolkit.widgets` and `sli_ui_toolkit` no longer export `Label`/`LabelConfig`; the class itself remains at `sli_ui_toolkit.ui.widgets.atomic.text_labels.Label` as an **internal, documented exception** for the three capabilities `Text` does not cover yet — native text-interaction flags (`setTextInteractionFlags`), plain-mode rich text with clickable anchors, and inline pixmaps — each tracked as its own ticket. `LabelVariantSpec`, `register_label_variant`/`get_label_variant` and `DropZoneLabel` stay exported. Migration for hosts: `Label(text, variant=..., pixel_size=..., word_wrap=...)` → `Text(text, mode="plain", variant=..., pixel_size=..., word_wrap=...)`; parity is measured (pixel-identical on 5 of 6 shapes; the one named divergence is the wrapped `sizeHint` width, with `heightForWidth` identical). Tests: 1667 passed after the export drop + moving 16 in-repo import sites to the internal module (no behaviour change).

- **PyPI and AUR publishing workflows** — `.github/workflows/publish.yml` and
  `.github/workflows/aur-publish.yml` removed; the toolkit is consumed from
  source by host apps, not published as a distribution.

- **Release-metadata CI gate** — the `Validate release metadata` step and
  `build/ci/validate_release_metadata.py` are gone, along with the stale
  `build/AUR-template/PKGBUILD` they checked. CI no longer requires the AUR
  `pkgver` to match `pyproject.toml` / `_version.py`; version bumps still keep
  those two plus `CHANGELOG.md` in sync (see `AGENTS.md`).

### Added

- **The test tier's seed-dependent theme failures had one polluter: `tests/test_ui_font.py`.** Its two QSS-ordering tests register a `QWidget { background-color: @Window }` probe template and leave it applied, so the next module under a random order paints through someone else's application stylesheet — `test_icon_list_surface`'s explicitly painted `dialog.background` token then loses to it. `tests/conftest.py` grew an autouse `_restore_applied_theme_state` fixture that snapshots and restores the *applied* state, not the theme name: registered palettes, the QSS path/template, the application palette and stylesheet, the app font, the `UiFont` pin and the `UiScale` factor. Also `test_copy_clears_selection` planted a sentinel instead of asserting "the clipboard happens to differ" (process-wide state an earlier copy test can leave set). Three random seeds and the collection order are now all green (1859 passed / 4 skipped each).

- **A machine gate for every way we have broken a HiDPI raster — seven AST detectors, each calibrated on real pre-fix code.** PR #124 fixed four rasters at once (button snapshot, marquee strip, icon tint, pixmap fit) and each was found by eye, one widget at a time; the arithmetic behind them is one sentence (`QPainter` scales every command by the device's `devicePixelRatio`, so allocate `round(logical * dpr)`, tag the ratio, paint in logical px) and every departure from it has a shape a parser can see. `tests/test_dpr_contract.py` scans `src/sli_ui_toolkit/**` (plus the ratio-literal shape in `tests/**`) for: `raster-logical-tagged` (a logical-size allocation that is then tagged — the canvas becomes `size/dpr`), `ratio-dropped-on-copy` (a copy sized from another raster with the tag lost), `ratio-rounded` (`int(dpr)` — 125%/150% collapse to 1), `manual-dpr-scale` (`painter.scale(dpr, dpr)` on an already-tagged device), `ratio-hardcoded` (`setDevicePixelRatio(2)`, or a test substituting a literal ratio), `pixmap-size-as-logical` (device px read as logical geometry, the cover/contain fit), and `dpr-assumed-1` (a `dpr=1.0` default with no device read behind it). `tests/dpr_contract_allowlist.py` is a shrink-only ratchet keyed `(path, function, rule)` with a mandatory reason — it holds exactly one entry, the ratio-spoofing test that #124 deliberately kept — and `tests/test_dpr_contract_selftest.py` proves each detector red on a fragment cut from `3ccfe91^` with its provenance in the header (the three modes that never shipped here are marked `provenance: NONE` and cannot be faked with an invented snippet) and green on the file that fixed it. Public helper for future tests: `assert_device_sized(pixmap, logical_rect, *, ratio=None)` asserts both halves of the invariant and names the shape you probably just wrote. Red-before on the pre-#124 tree (`.probe/prefix`, 6 files): 13 findings in 4 of them, 0 on the two working siblings; current tree: 1 finding, allowlisted. Tests: 32 in the two new modules, plus `docs/dev/DPR_CONTRACT.md` (mode → shape → on screen → sanctioned answer, and how to add a mode).

- **`AdaptiveTabStrip` can reorder its tabs by dragging — opt-in, off by default.** The strip is a custom-painted `QWidget`, not a `QTabBar`, so `setMovable(True)` could not be inherited: the bar now carries its own gesture and exposes the `QTabBar` shape (`setMovable`/`isMovable`/`moveTab(from, to)`/`tabMoved(from, to)`, forwarded by the strip). Default is **off**, so every existing host is unchanged. A press only becomes a drag after `QApplication.startDragDistance()`, so a click still just activates; a press on a close slot never arms a drag (the slot's ignored press propagates into the bar and is filtered there); the insertion gap is marked by a painter-drawn line in the `accent` token (no QSS, no external Drag&Drop MIME — this is an internal reorder); the row auto-scrolls when the pointer reaches a viewport edge. Escape, leaving the strip, and a release that does not land on a tab are cancels — never a silent reorder. `moveTab` is the single reorder path the drag calls: the tab's entry (text, data, tooltip, close slot) travels as one unit, so the ACTIVE tab keeps its identity (`currentIndex` follows it; `currentChanged` fires only because the index number changed). Tests: `tests/test_adaptive_tab_strip_reorder.py` (16 — all red on the pre-change tree: `AttributeError: 'AdaptiveTabStrip' object has no attribute 'setMovable'`).

- **A coalesced reflow can no longer paint the previous state: `PendingSettle` moves it to the paint boundary.** The "first presented frame is not the settled frame" class had owners for a value derived from unsettled metrics (`UiMetrics` / `connect_ui_metrics`) and for a self-derived size versus a POSTED layout re-run (`settle_layout`), but a DEFERRED reflow — a 0-timer that coalesces several change notifications into one pass — had none, and a reflow armed for "the next event-loop turn" runs after the frame being composed is already decided. That mechanism shipped a CSD menu-strip guard that was dead (a misspelled hook) and a session-picker grid that painted the previous column count for one frame after a resize. `sli_ui_toolkit.ui.pending_settle` now owns it: `PendingSettle.schedule(widget, fn)` coalesces repeats (last `fn` wins, one timer, `widget.update()` requested), `settle_now()` runs at most one reflow per call (the pending entry is cleared *before* `fn()`, so a reflow that re-schedules leaves the new entry pending instead of recursing; a nested or second call is a no-op), `is_pending()` reports the queue, and `settle_on_paint(widget, pending)` installs a widget-owned event filter whose `Paint` branch settles **before** the widget paints and returns `False` (painting continues). Qt delivers `Paint` after the layout pass, so the first frame presented is the settled one. A 0-timer remains as the fallback for a widget that never paints — whichever path runs first clears the pending entry, so the reflow still runs exactly once per schedule. The pending widget is held weakly and checked for a live C++ object, so a widget destroyed with a reflow still queued drops it. Companion, not replacement: `settle_layout` keeps the POSTED-layout mechanism. Tests: `tests/test_pending_settle.py` (5 — the first paint already sees the new value with the filter installed; the same harness without it paints the old value first, which is the falsification; N schedules in one turn run once with the last fn; `settle_now` is immediate and a second call is a no-op; a destroyed widget never runs the reflow).

- **An elided `ComboBox` item (or field) shows its full text as a tooltip.** Long items are painted with an ellipsis and there was no tooltip at all (owner report 2026-10-22: hovering a truncated model id must reveal the whole name). `_overlay.apply_elided_tooltip(widget, text, available_width)` sets the tooltip exactly when the painted label would elide and clears it when the text fits; it tracks the value it wrote itself, so a host-set tooltip is never overwritten. Dropdown rows use the item's full text (re-evaluated after binding, so a fresh or rebound pooled slot decides from its final width) and the closed field carries the full current value, re-synced on text/selection/scale change. Short items behave exactly as before. Tests: `tests/test_combobox_elided_tooltips.py` (10).

- **`Text.canvas()` + `TextScrollArea`: the two halves the retired `TextView` actually was (text-unification wave C, step 2b-2).** `TextView` fused a painted buffer (`TextCanvas`) with a scroll host (QScrollArea + toolkit scrollbar + rounded border overlay + optional shelf-well fill). The buffer is `Text`; the host is now `TextScrollArea` (`ui/widgets/composite/text_scroll.py`, exported from `sli_ui_toolkit.ui.widgets.composite`), which composes one `Text` and forwards `text`/`plain_text`/`set_text`/`set_markdown`/`anchor_y`/`scroll_to_anchor`/`is_editing`/`set_editing`/`enter_edit_mode`/`exit_edit_mode`/`editor`/`canvas`/`set_line_number_start`, re-emitting `changed`/`linkActivated`/`imageActivated`. `set_panel_fill(color|None)` keeps `TextView`'s raised-well behaviour (viewport palette fill + rounded mask) and `set_frame_visible(bool)` the 1 px rounded border. `Text.canvas()` returns the hosted engine surface (`None` in plain mode) — the same object `TextView.canvas()` returned, for chrome a HOST owns around a code buffer: the line-number map (`set_line_number_map`), collapsed fold rows (`set_fold_lines`), y→line hit-testing (`line_at`) and event filters (the inspector's gap markers). Typography, selection and edit state stay on `Text`. No behaviour was added beyond that accessor: the inspector Code editor, the inspector Docs page and `PreviewPanel` were migrated onto the pair in the same change. Tests: `tests/test_surface_widgets.py` (repurposed from `TextView` to `TextScrollArea` — transparent viewport, raised well, masked corner), `tests/test_preview_panel.py`, `tests/test_text_view.py` (31 tests re-pointed), `tests/test_inspector_code.py`/`test_inspector_view.py` (gutter map, folds, gap-marker clicks, docs page).

- **`Text(mode="document")` carries the whole `HelpDocumentView` surface now — the document page can move off the old host (text-unification P3 tail, document-surface slice).** Nine gaps from the audit's "Document gaps for P2" are closed on `Text`, with the old host's names: `scroll_to_anchor(anchor) -> int | None` (y-based — the value a host scroll area scrolls to — consistent with `anchor_y`, `None` when unknown), `source_markdown()` (markdown the content was last set from; cleared by `set_blocks`, which carries no source), `plain_text()` (flattened block text in every mode), `set_asset_resolver()` as an **alias** of `set_resolve_asset` (one resolver field, both spellings, ctor `resolve_asset=` unchanged), `imageActivated` / `textContextMenuRequested` kept host-owned (the lightbox and the menu live in the caller — `Text` opens neither), `set_panel_fill(enabled)` + read-only `panel_fill` (paints the `surface.background` theme token behind document/code content, palette-window fallback, default off, plain mode untouched), `size_hint_from_content() -> QSize` (painted content size at the current width, padding included), and `set_wheel_edge_forwarding(enabled=True)` (document mode: at the host scroll edge the wheel is left unswallowed so the next scroller chains; disabled, the document keeps it — interior scrolling always reaches the host). `set_line_number_start` stays code-mode only. Deliberately **not** on `Text`: `set_show_toc` / `set_toc_title` / `set_tab_stop_px` — TOC chrome and the host-measured tab column compose outside (§4 of `docs/dev/TEXT_UNIFICATION.md`), guarded by a test so the decision is not re-opened. Parity measured before editing (offscreen probe, width 640, default theme, three documents — headings/paragraphs/list/link/image): `sizeHint` 0x312 / 0x583 / 0x727 and `size_hint_from_content` 640x312 / 640x583 / 640x727, anchors 144/239 and 510, plain text identical to `HelpDocumentView.plain_text()` (231 / 67 / 1062 chars), `scroll_to_text("needle")` 689, and 0 rendered-pixel difference against the painted `TextCanvas` document path. Tests: new `tests/test_text_document_surface.py` (22; red on the pre-change tree — 13 fail on the missing accessors, and each behaviour was re-falsified by disabling its path: size hints 3, anchor alias 2, source markdown 1, resolver alias 2, wheel policy 1, panel fill 1). Full suite 1663 passed (baseline 1641 + 22); `mypy src/sli_ui_toolkit` unchanged (3 pre-existing `navigation_sections.py` errors, none in the touched file).

- **CI gate for the value-edit contract: a new value control can no longer silently eat navigation arrows.** `tests/test_value_control_edit_contract.py` + `tests/value_controls_allowlist.py` mirror the app-side Enter-to-edit guard inside the toolkit. `VALUE_CONTROLS` registers every real value control (`ui.widgets.atomic.slider:Slider` — reason + factory + WASD flag) and `ALLOWLIST` records the `is_editing()` declarations that are *not* value controls (the text editors `Text`, `TextCanvasCore`, `TextView` — text-entry edit state, one-line reason each). An AST scan of `src/sli_ui_toolkit` fails, naming `module:Class`, for any class that subclasses `Slider` (transitively) or defines `is_editing` and is in neither table; dead entries (a class that no longer exists) fail too, so a rename cannot silently widen the gate. `SpinBox` needs no entry by design — it is a `CustomLineEdit` typed control with no `is_editing` edit mode, and the scan only gates `is_editing`/`Slider` subclasses. Each registered control is exercised with real keys through a real `ToolbarRowsSection` (`QTest.keyClick`, the section gate — not a direct `keyPressEvent` call): idle arrows leave the value untouched and move the ring, Enter enters edit mode, arrows (and WASD) adjust, Enter commits, Esc reverts to the entry value. Falsification is part of the module: synthetic sources declaring an unregistered `is_editing` class (`Mystery`) and an unregistered `Slider` subclass (`Fancy`/`Fancier`) must turn the scan red and name the offender; the same source passes once covered. No `src/` change.

- **`NavigationManager.bind_group_flyout(group, flyout, side=…)`** — register one flyout for a whole button group; any focusable member resolves it by walking its parent chain (`link_group` / `extension_for`), so a host no longer binds the same panel to every child and keeps that list in sync.

- **CI gate against the UI-scale class: import-baked `scaled_px` constants and raw-literal chrome geometry.** `tests/test_px_scaling_contract.py` + `tests/px_scaling_allowlist.py` (AST). Shape (a): `scaled_px(...)` evaluated into an import-time constant (module level, class body, function default) — 0 in the toolkit today, so a first new one fails immediately; a module-level `PAD = scaled_px(8)` is the synthetic red case. Shape (b): geometry calls whose arguments are ALL raw int literals (`setFixed*`/`setMinimum*`/`setMaximum*`/`resize(`/`QSize(`) inside `ui/widgets`/`ui/windows` — 15 sites in 10 files today, each seeded in `EXEMPTIONS` with a reason and a per-file count in `EXEMPTED_SITES` so a NEW offender fails even inside an already-exempt file and a fix is a one-line deletion. Real offenders recorded: `buttons/style_api.py` (36x36 icon-only branch while the sibling `sizeHint` branch resolves the same design size via `scaled_px(36)`), `calendar_widget/day_button.py`, `drop_zone_label.py:57` (80 px floor), `markdown_help_dialog.py` (`resize(800,600)`, `QSize(0,35)`), `list_items/editable_list_item.py:37` (28x28 floor). By-design entries documented: 1 px hairlines, degenerate 1x1 placeholders, `QSize(24,24)` design-px carriers resolved via `scaled_px()` one call later. `0` and `QWIDGETSIZE_MAX` are treated as structural sentinels, and a mixed call (`setFixedSize(size, size + offset*2)`) is deliberately not flagged. Origin: the owner's live-scale reports (chips/flyouts keeping design px); rationale + wave plan: see the project's internal engineering notes.

- **Unified UI-metrics change channel (`UiMetrics` / `connect_ui_metrics`) + `MetricsContainer`** — `UiFont.font_changed` and `UiScale.scale_changed` were two independent global signals, so every widget deriving geometry from either had to remember to subscribe to **both** (the asymmetry behind the tab strip's stale bar height). `sli_ui_toolkit.ui.managers.UiMetrics` folds them into one `changed` signal and `connect_ui_metrics(widget, slot)` wires a slot to it once (idempotent per `(widget, slot)`, returns the `(signal, connection)` pairs for teardown, auto-disconnects on `widget.destroyed`); a same-turn font+scale pair is coalesced through a zero-timer into **one** call, after both sources have settled. `UiFont._emit_changed()` and `UiScale.set_factor()` notify the channel on a real change (existing single-signal connections keep working — addition, not replacement). `MetricsContainer` (`sli_ui_toolkit.ui.widgets`, next to `ThemedContainer`) is the metrics analogue of the theme template method: `on_ui_metrics_changed()` = `on_metrics_derived()` → `on_metrics_children()` → `updateGeometry()` + `update()`. First adopter: `AdaptiveTabStrip` re-runs `_apply_layout_metrics()` + `_sync_visual_tab_height()` on a metrics change (the missing font path — the strip subscribed only to `scale_changed`), and `_AdaptiveTabBar` migrates its `scale_changed`/`font_changed` wiring to the unified channel. Tests: `tests/test_ui_metrics.py`, `tests/test_metrics_container.py`, `tests/test_adaptive_tab_strip_metrics_change.py`.

- **Modal navigation sections — keys and focus never leave an overlay** — a `NavigationSection` may declare an optional `modal` property (`getattr(spec, "modal", False)`, the same read pattern as `extra_keys`; missing attribute = non-modal). While such a section is registered and its (QWidget) owner is visible, `NavigationManager` makes it the **ceiling**: arrow keys, the section's `extra_keys` and Tab/Backtab are routed into it; a declined arrow at its edge is **consumed** (no neighbour handoff, no native bubble to the tab behind the veil); Tab/Backtab cycle the owner's focus chain (`isVisible()`/`isEnabled()`/`TabFocus`, wrap at the ends, `focus_first` when the ring is empty) and are always consumed; a foreign widget stealing focus is pulled back on the next event-loop turn (`_reclaim_modal_focus`, reset on owner unregister). Sections registered *after* the modal section sit above it and keep normal behaviour (flyouts opened from inside the overlay), sections registered before it are behind the veil; hiding or unregistering the owner turns modality off. No public API added; behaviour with no modal section is byte-identical. Docs: `docs/dev/NAVIGATION.md` §4. Tests: `tests/test_nav_modal_section.py` (11, falsified against the pre-change base — 9 fail; the other 2 are non-modal regression guards).

- **Theme-refresh primitives: `lazy_icon`, `ThemedContainer`, `refresh_theme_subtree`** — (1) `sli_ui_toolkit.icons.lazy_icon(provider: Callable[[], QIcon])` returns an opaque lazy handle, and `resolve_icon(icon)` now resolves lazy handles and zero-arg callables at paint time so icons track the active theme without re-assigning handles; `normalized_icon_pixmap` resolves through `resolve_icon` before keying on `icon.cacheKey()`, preserving pixmap cache hits across paints when `provider` returns a cached `QIcon` per theme. (2) `ThemedContainer(ThemedWidget)` (`sli_ui_toolkit.ui.widgets` / `sli_ui_toolkit.widgets`) formalizes chrome-first theme refresh as `on_theme_derived()` → `on_theme_children()` → `super().on_theme_changed()` without altering existing `ThemedWidget` subclasses. (3) `refresh_theme_subtree(root)` (`sli_ui_toolkit.ui.managers.theme_manager`, re-exported from `sli_ui_toolkit.ui.widgets`, `sli_ui_toolkit.widgets`, `sli_ui_toolkit.theme`, and `sli_ui_toolkit.managers`) walks `root` and its `QWidget` descendants in pre-order (parents before children), calling `on_theme_changed()` once when present else `update()`. Docs: `API_CATALOG.md`. Tests: `tests/test_icons.py` (+3), `tests/test_theme.py` (+2), `tests/test_public_api.py` (+1).

- **i18n: subtree-scoped translators + declarative keys (`install_translator` / `bind_translator` / `translator_for`)** — a widget subtree can be bound once to a `Translator = Callable[[str, str], str]` (`(key, language) -> text`, the same convention as `translatable_*`). `install_translator(root, tr_func, *, events=None, defer_when_hidden=False)` binds `root` and every current **and future** descendant that implements the duck-typed protocol `set_translator(tr_func, *, defer_when_hidden=False)` / `retranslate(lang)`; future children are picked up through a dedicated `QEvent.Type.ChildAdded` event-filter object (never `installEventFilter(self)`), a **single** `language_changed` subscription fans `retranslate(lang)` to the whole subtree (immediate apply on install, mirroring `_bind_widget`), the subscription auto-detaches on `root.destroyed`, and dead C++ children are dropped defensively. `events=` selects a tab-owned bus for per-subtree isolation (default: the global singleton); `bind_translator` binds a single widget; `translator_for(widget)` returns the nearest bound ``parent()`` ancestor, else the global `tr`. Declarative keys (key wins over the literal on every retranslate; a miss paints the **key**, never silent English): `Button(text_key=..., badge_key=...)` + `setTextKey`/`setBadgeKey`, `ButtonRow.text_key`, `ButtonRegion.text_key`/`badge_key`, `Label`/`Text` `text_key`, and `ContextMenuAction.text_key`/`tooltip_key`. `Button.retranslate` updates the **actual rows** the painter reads (so it fixes the silent no-op where `translatable_text` called `setText` on a rows button); the context menu retains its entries and re-runs `refresh_metrics` + `_relayout_widths`. `translatable_*` is unchanged as the escape hatch. `configure_i18n(translator=..., language_provider=...)` is now **wired** (custom backend + current-language source) instead of silently ignored. Docs: `API_CATALOG.md` §i18n, `BUTTON_API.md`, `CONFIGURATION.md` §4. Tests: new `tests/test_i18n_translator.py` + `tests/test_i18n.py` extensions (the rows/badge/menu/child-added/isolation cases fail against the pre-change base — no such symbols — and the `configure_i18n` wiring tests assert against the previously-ignored params).

- **`Button.setHoverHost(host)` — composite-card hover for an embedded action button** — `HoverCoordinator` lit a widget only from its own area (`top_widget is widget or widget.isAncestorOf(top_widget)`), so an action button nested in a card (e.g. the clean-review filmstrip cell's Restore) did not light when the pointer hovered the card. A button can now declare a `hover_host`: the coordinator treats the host's area as the button's area (skipping the strict region hit-test, since the pointer is outside the button's own regions), and `setHoverActive(True)` lights the primary region when the live cursor is inside the host. `None` (default) keeps the historic per-widget hover. Tests: `tests/test_hover_host.py` (2, falsified against the pre-change base).

- **`ButtonRow` word wrap (`wrap=True`) for long card text** — an opt-in `ButtonRow.wrap` field breaks an overflowing row across multiple lines at word boundaries within the region's available width instead of clipping/overflowing on one line. The row reserves the extra line height (`RowsContent.measure_height`) and `Button` exposes it through `hasHeightForWidth()`/`heightForWidth()` plus `sizeHint`/`minimumSizeHint`; a fixed design height (`size=(0, 76)`) is relaxed into a floor so a host layout can stretch the card past it. Wrapping rows lay out at their natural stacked heights (so `ratio` is ignored while wrapping); `marquee` still wins over `wrap` on an overflowing row. `wrap=False` (default) keeps the historic single-line rendering and metrics exactly. Reuses the toolkit plain-text layout engine (`build_layout`, the `Text` widget's word-break path) rather than re-implementing word breaking. Docs: `BUTTON_API.md` § ButtonRow API. Tests: `tests/test_button_row_wrap.py` (7; the wrap/height/paint assertions fail against the pre-change base).

- **`Text` engine-mode API (P2b): context menu, external links, `scroll_to_text`, `set_blocks`, `resolve_asset` setter, `selectionChanged`, typography** — (1) `textContextMenuRequested(QPoint)` fires on right-click in every mode (global position). (2) `open_external_links` (default `True`; ctor kwarg, `TextConfig` field, `set_open_external_links`) opens `http(s)` links from the engine via `QDesktopServices`; `linkActivated` is emitted either way. (3) `scroll_to_text(query) -> int | None` (document mode) selects the first normalized match and returns its content y, not a widget. (4) `set_blocks(blocks)` (document mode) takes parsed help blocks; `TextCanvas.set_document` now delegates to the new `TextCanvas.set_blocks`. (5) `resolve_asset` is set through a new `set_resolve_asset(fn)` setter that re-lays out the document; the ctor kwarg is unchanged. (6) `selectionChanged` is forwarded from the engine in both code and document modes and fires only when the effective selection value changes. (7) Typography in engine modes: code mode honors `pixel_size`/`bold`/`italic`/`underline`/`strike_out`/`family` and the variant's `pixel_size`/`bold`; document mode honors `pixel_size`/`family` for body text (layout builder takes optional body overrides, defaults unchanged); `color`/`color_token` set the code-mode base color. (8) Content-height changes in engine modes re-layout the host: `TextCanvas.contentHeightChanged` drives `Text.setMinimumHeight` + `updateGeometry`, so a `QScrollArea` range follows the content. Tests: new `tests/test_text_engine_api.py` (25; 23 fail against the pre-change base commit, the other 2 are parity/regression guards). Docs: `LABELS_API.md` (Text section). Full suite green (1454), mypy clean on touched files.

- **`Text` P2 checkpoint: hover glyph rule in plain mode, engine modes hosted, inspector descriptors** — (1) plain-mode `selectable` text now follows the strict glyph-hit rule the document/code engines use: I-beam only over characters, Arrow over the empty widget space (closes the P1-known gap; `plain.hit_glyph`). (2) `Text(mode="document")` and `Text(mode="code", editable=...)` are live: the existing painted `TextCanvas` engine is hosted as the single child filling the widget, with `set_markdown`/`anchor_y`/`selected_markdown` (document), `set_editing`/`is_editing`/`set_line_number_start` (code), `selectedText`/`hasSelectedText`/`selectAll`/`select_all_text`/`clear_selection`/`selected_plain_text` (both), and `textChanged`/`linkActivated`/`imageActivated` forwarded from the engine. `resolve_asset` and `editable` are new constructor kwargs (also on `TextConfig`). The engine is **hosted, not yet re-homed**: its code still lives under `composite/text_view/` and `TextView`/`HelpDocumentView` are unchanged (see the PR description for the gap list). (3) `Text.inspect_spec` / `Text.widget_descriptor` (family `Text`). Tests: `tests/test_text.py` (+12: hover glyph rule, descriptor, document pixel parity vs bare `TextCanvas`, document selection/`set_markdown`/signal forwarding, code edit switch + selection, child fills widget, mode guards; the P2-stub test became an engine-mode construction test). `TextView`, `HelpDocumentView`, and the old suites are unmodified and green.

- **`Text` painted display widget (P1: plain mode at `Label` parity)** — new `sli_ui_toolkit.widgets.Text(QWidget)` + frozen `TextConfig` (with `to_kwargs()`, mirroring `ButtonConfig`), the first step of the text unification plan (`docs/text-unification-plan`). `mode="plain"` paints through `QStyle.drawItemText` (the call `QLabel` makes), so unselected text is pixel-identical to `Label`, and sizes/`heightForWidth`/`minimumSizeHint` match `Label` (the wrapped `sizeHint` differs by design: single-line width instead of `QLabel`'s area-balanced hint). Same typography surface and variant registry as `Label` (`variant`/`family`/`pixel_size`/`bold`/`italic`/`underline`/`strike_out`/`color`/`color_token`/`alignment`/`elide`/`marquee`/`minimum_width`/`expanding`/`word_wrap`), plus `selectable` with mouse drag, double-click word, `Ctrl+A`/`Ctrl+C`, Shift+arrow/Home/End, the Copy / Select-all context menu, and `selectionChanged`. `mode="document"` and `mode="code"` raise `NotImplementedError` (P2). No caller migration; `Label`, `TextView` and `help_document` are unchanged. Docs: `LABELS_API.md` (Text section), `API_CATALOG.md`. Tests: new `tests/test_text.py` (39: pixel parity vs `Label` across 8 cases, metric parity, config/kwargs equivalence, variant registry sharing, P2 stubs, elide/marquee, selection/copy/context-menu, with falsified mutations checked by hand).

- **`CustomLineEdit` submit preset + wheel scrolling** — one standard single-shot submit-field contract for hosts (opt-in `CustomLineEdit(submit_preset=True)` / `setSubmitPreset(True)`, off by default so plain fields keep exact `QLineEdit` behavior): `Tab` on an empty field accepts the placeholder as starting text (cursor at the end, no selection); `Enter` emits the new `submitted(str)` signal with `text().strip()` (or the placeholder when empty) and rewinds the view and caret to the start (previously the view stayed pinned to the end after submit). The wheel now scrolls an overflowed line horizontally (`QLineEdit` parity); when the text fits the event is ignored so an enclosing scroller can take it. Docs: `INPUTS_API.md`. Tests: `tests/test_custom_line_edit.py` (+8: wheel pan + bubble, Tab-accept on empty/non-empty, submit typed/placeholder-fallback, rewind-to-start, preset-off parity); full suite green, mypy clean.

- **Per-member / per-region geometry accessors** — `ButtonFamily.memberRectsMappedTo(widget)` returns `{button: QRect}` for every *visible* member in another widget's local coordinates, and `memberRectMappedTo(button, widget)` is the single-member form (null when not a visible member) — the same walk `unionRect()` already does, so a host that lays one overlay per member (e.g. a badge pinned past a member's edge) stops mapping buttons by hand. `Button.region_rects()` / `region_rect(region_id)` expose live per-region geometry in the button's own coordinates (recomputed on demand) instead of the private `_region_rects`; `RegionHandle.rect` is the read-only single-region form (`button.region("thumb").rect`). Docs: `BUTTON_API.md` § "Linking separate buttons", `API_CATALOG.md`. Tests: `tests/test_button_family.py` (+1), `tests/test_button_regions.py` (+1); mypy clean.

- **Project-wide widget substitution: `WidgetPolicyProxyStyle` + `install_scrollbar_policy()` + `register_widget_policy()` (`ui.widgets.helpers.scrollbar_policy`, exported from `sli_ui_toolkit.widgets`)** — enforcement half for opt-in construction: a `QProxyStyle` that sees every widget at polish time and runs the registered substitution handlers (once per widget, all calls guarded). Built-in rule swaps every `QAbstractScrollArea`'s native bars for `MinimalistScrollBar` except `OverlayScrollArea` (its hidden mirrored native bars keep the mirror wiring) and areas already carrying minimalist bars. `install_scrollbar_policy()` is idempotent, uses a null-base proxy (dynamic delegation — steals no ownership; Qt deletes the previous style inside `setStyle`, so there is deliberately no uninstall), and sweeps pre-existing widgets; host apps call it once at startup. `register_widget_policy(cls, handler)` extends the same mechanism to future widget kinds (late registrations sweep live widgets). Proven during development: `QProxyStyle(base)` takes ownership of `base` (wrapping `app.style()` in a short-lived proxy segfaults on GC) and `setStyle` deletes the replaced style. Tests: new `tests/test_scrollbar_policy.py` (6: public surface, stock swap, overlay skip, idempotence, registry extension, install end-to-end); mypy clean.

- **Behavioral button family: `ButtonFamily` (`ui.widgets.buttons.family`, exported from `sli_ui_toolkit.widgets` and `...buttons`)** — a non-visual `QObject` linking separate `Button` widgets into one behavioral family ("one button, but different buttons", e.g. rank pills over gallery thumbnails): members keep their own visuals/paint/clicks, the family only mirrors state per its policies and reports combined area. Policies (independent, combinable): `shared_hover` (pointer inside any member lights `HOVERED` on all non-disabled regions; 50 ms poll backstop while hovered; transparent while off) and `exclusive` (checking one member unchecks the rest, any toggle `Button`). Combined geometry: `unionRect()` / `unionRectMappedTo()` / `center()` plus `geometryChanged` on member move/resize/show/hide. See `BUTTON_API.md` § "Linking separate buttons". Tests: new `tests/test_button_family.py`.

- **Synchronous layout settle: `ui.layout_settle.settle_layout(widget, *children)`** — one shared helper for the self-sizing-widget transient class (own size derived from a child while a `QLayout` places the children): refreshes each child's hint via `updateGeometry()` (skips `None`), then `layout().invalidate()` + `activate()` in the same call, so the widget and its contents agree in the first painted frame. No-op on layout-less widgets. App-side reference call site (`RecentProjectsPanel.settle_shelf_layout_now`) delegates to it; lane fixes must call it, never re-implement it. Tests: new `tests/ui/test_layout_settle.py` (5: grow/shrink same-call agreement, misattribution without hint refresh, None-skip, layout-less no-op).

- **Picker-anchor sizing: `Button.set_width_texts()` + `SimpleOptionsFlyout.content_width_hint()`** — a `Button` anchoring an options flyout can now size to the longest option instead of the current text: pass every option label (with any persistent affix, e.g. `" ▾"`) via the new `width_texts` constructor kwarg or `set_width_texts()` (`width_texts()` reads back, `None`/empty disables). `sizeHint`/`minimumSizeHint` take the max of the current content and the candidates measured with the paint font via `measure_text_width` (no clipping, no fixed width — live `UiScale` changes re-derive through the existing `updateGeometry` path). Recipe: `Button(text=..., width_texts=[...], size=(0, h))` + `show_below(button, match_card_width=True)` — the layout fits the button, the flyout card lands exactly on it (see `BUTTON_API.md` + `FLYOUT_SYSTEM.md`). `content_width_hint()` exposes the flyout's natural opaque-card width for the current rows (post-`populate`/`set_rows`); `geometry.update_size` now derives from it (no behavior change). Tests: new `tests/test_button_width_texts.py`.

- **`SimpleOptionsFlyout.show_below(..., width_mode="content")`** — width source switch per call site: `"anchor"` (default, unchanged: at least the anchor, `match_card_width` moves the match to the card) vs `"content"` (widest row only, anchor ignored for sizing; placement math unchanged). For anchors carrying affixes rows don't have (e.g. `" ▾"` on a `width_texts` button) where anchor-matching leaves trailing slack. Invalid values raise `ValueError`. Tests: `tests/test_simple_options_flyout_width.py` (+3).

- **Outer outline for region-composed buttons (`BorderLayer` + `borderWidth`)** — `BackgroundLayer` skips the border stroke for any region whose rect differs from the button rect, so `setBorderColor()` on a fully region-composed button (cover + text rows, segmented capsules) was a silent no-op: the override property was set but nothing ever stroked it. New widget-scope `BorderLayer` (runs right after `BackgroundLayer` in `default_layers`) strokes one outer rounded rect for region-composed buttons with an explicit `setBorderColor()` override; plain buttons, variant theme borders, and `setBorderColor(None)` behavior are unchanged, and the override keeps winning over disabled/`bg_locked` exactly like `BackgroundLayer`. Both layers now honor the `borderWidth` dynamic property (`float >= 1`, default `1.0`), so `setProperty("borderWidth", 2)` gives a 2px leader edge (previously hardcoded 1px). Exported from `sli_ui_toolkit.widgets` and `...buttons`. Tests: new `tests/test_button_outer_border.py` (6: override paints on region buttons, silence without override, 2px band, disabled parity, helper defaults, layer order); button/paint/flyout/tab-strip suites green (305 passed).

- **Marquee goes in-paint: `MarqueeState` + `paint_marquee_band` + `marquee_dirty_rect`** — the window-level `MarqueeBandOverlay` + `MarqueeBandGesture` pair (per-mousemove `setGeometry` + `raise_()` + `show()` on a translucent top-level child, content→window round-trip per move, viewport-clip intersection with hide/show flicker) is replaced by Dolphin-style state: `MarqueeState` tracks the drag as a content-local rect (moves consumed, LeftButton release finishes then passes through — hover-loss contract kept; degenerate start==end nudged, never invalid; `on_trace` injection instead of logger calls so `SLI_MARQUEE_DEBUG=1` needs no logger-level second gate), the host paints the band (fill a48 + 1px border a200, default `#0078D4`) in its own paint pass with region-limited `old∪new±1px` repaints. `ListPanel` migrated (own `_MarqueeContentWidget` host); `MarqueeBandGesture`/`MarqueeBandOverlay`/`map_content_rect_to_window` deleted with no shims. Tests: `tests/test_marquee_band.py` replaced by `tests/test_marquee_state.py` (8: identity, tiny, cancel, release pass-through, non-left witness, trace gate, pixels, dirty union); full suite green, mypy clean.

- **Marquee band paints over content (`MarqueeBandWidget`)** — the host-painted
variant hid under opaque cards (Dolphin paints its band after items, in
`KItemListView::paint`). New transparent mouse-transparent viewport child:
per move only `set_band` (`setGeometry` + `update`, no `raise_`/`show`
storm), visibility toggles twice per drag via `set_active`. Consumers
convert content→viewport synchronously per update. `ListPanel` and both app
shelves use it; `paint_marquee_band`/`marquee_dirty_rect` unchanged underneath.

- **`declare_toolbar_navigation(owner, rows, tag="toolbar")`** — declarative one-liner for toolbar/panel navigation (`ToolbarRowsSection` via `NavigationManager.register`). Alias to `declare_navigation_rows` with toolbar-specific naming (Phase 3 `plan_navigation_simplification.md`). Migrated `tabs/image_compare` and `tabs/multi_compare` from 15-line `_toolbar_rows` + `_register_nav_section` to one call.

- **`HelpDialog` focus restore simplified** — `_restore_focus_after_window_change` (116 → ~30 lines) now delegates to `NavigationManager.focus_section_for_owner` / `AutoNavigationSection.focus_first` instead of manual `findChildren(StrongFocus)` + `global Y` sort duplicate. Behavior: keep focus if still inside dialog, else restore to same column via declarative sections. Matches `Settings` dialog pattern.

- **`OverlayScrollbarConfig` scrollbar policy API** — declarative preset (`reserve_space`, `reserve_width`, `gap`, `auto_hide_seconds`) mirroring `ButtonConfig`: `OverlayScrollArea(config=...)` plus per-field ctor kwargs (`reserve_scrollbar_space`, `scrollbar_width`, `scrollbar_gap`, `scrollbar_auto_hide`, `corner_radius` — kwargs win, `scrollbar_auto_hide` uses a sentinel so explicit `None` still means "persistent bar"). New live setters/getters: `set_scrollbar_width` / `scrollbar_width`, `set_scrollbar_gap` / `scrollbar_gap`, `reserve_scrollbar_space()`, `scrollbar_auto_hide_seconds()`, `set_scrollbar_config` / `scrollbar_config`. Exported from `sli_ui_toolkit.widgets`; documented in `docs/user/INPUTS_API.md`.

- **`ListPanel` scrollbar policy passthrough** — `ListPanel(..., scrollbar_config=...)` forwards an `OverlayScrollbarConfig` without baking in any host's policy (defaults = toolkit defaults), plus `panel.set_scrollbar_config` / `panel.scrollbar_config()` delegators and `config=` spec fields so the policy shows in the UI inspector. Hosts wanting a persistent bar (e.g. Improve-ImgSLI unified picker) pass `OverlayScrollbarConfig(auto_hide_seconds=None)`.

- **`OverlayScrollArea` smooth wheel scrolling** — wheel deltas now
  accumulate into a target scroll position and the viewport eases toward it
  Chrome/Firefox-style (timer-driven ease-out at ~60fps, zero idle cost).
  Direction follows the Qt convention (wheel up moves the viewport toward
  the top); touchpad `pixelDelta` and `ScrollBegin` phases are handled;
  external `setValue` (thumb drag, keyboard, programmatic scroll) cancels
  the glide instantly. The mirrored `MinimalistScrollBar` thumb glides with
  the content.

- **`VirtualListController` / `RowPool` incremental rebinding** —
  `RowPool.rebind(reuse=True)` keeps slots whose item index stays inside
  the window: they are repositioned without re-running `bind()`, so a
  scroll step binds only the rows entering the window (the previous code
  re-bound every visible row on every scroll step — visible jank at the
  start of scrolling on heavy rows). `VirtualListController.rebind(force=True)`
  (used by `ListPanel` rebuild/sync paths and `set_count`) restores a full
  rebind when item data may have changed. The ComboBox dropdown keeps full
  rebinding (`reuse=False` default) because its bind index is positional.
  `RowPool` also gained `height_fn`/`offset_fn` for variable-height lists
  and `indexed_widgets()` for the live index→widget map.

- **`MinimalistScrollBar` animated visuals** — thumb thickness now eases
  between idle/hover/drag (4→6→10px) and opacity fades instead of snapping
  (timer-driven, stops when settled). `set_animated_visible(bool)` shows/
  hides with a fade; `set_auto_hide(seconds)` (default `1.2` on
  `OverlayScrollArea`, off elsewhere) fades the bar out after inactivity —
  scroll activity, hovering, and dragging re-show it. Fade-ins are never
  interrupted by the idle timer. `OverlayScrollArea.set_scrollbar_auto_hide(
  seconds | None)` toggles it per area.

- **`CustomTitleBar` keyboard navigation** — `StrongFocus` policy, Left/Right
  arrow-key navigation between focusable title bar buttons via QApplication
  event filter. `_focusable_buttons()` collects visible, enabled, StrongFocus
  descendants. `focus_first_button()` / `focus_last_button()` for programmatic
  focus. `_set_child_focus()` helper temporarily weakens parent StrongFocus
  to work around Qt's parent-chain focus redirection.

- **`NavigationManager` flyout section registration** — `BaseFlyout.show()`
  now registers the flyout as a `NavigationSection` via
  `_FlyoutNavigationSection`, and `hide()` unregisters it. This ensures
  arrow keys are routed to the flyout when it has focus, instead of being
  claimed by the underlying section via parent-chain `isAncestorOf`.

- **`BaseFlyout._grab_focus()`** — weakens StrongFocus ancestors, focuses
  the first leaf StrongFocus child (skipping containers like QScrollArea),
  uses `MouseFocusReason` so no focus ring appears on mouse-initiated
  show. Saves `_previous_focus_widget` before `_register_nav_section()`
  so the original trigger widget is correctly restored on hide.

- **`BaseFlyout` generic keyboard navigation** — `keyPressEvent` handles
  Up/Down/Left/Right (move focus between StrongFocus children with
  wrap-around) and Enter/Return (click on `QAbstractButton` children).
  All flyout subclasses (SimpleOptionsFlyout, IconActionFlyout,
  IndexedToggleFlyout, FontSettingsFlyout) get keyboard navigation for
  free without custom `keyPressEvent` overrides.

- **`ContextMenu` keyboard navigation** — `StrongFocus` policy, `keyPressEvent`
  handles Enter (activate focused row), Escape (close menu or submenu),
  Up/Down (navigate rows via `_navigate_rows()`).

- **`ContextMenu._spec` on rows** — rows store their `ContextMenuAction`
  spec for Enter key activation in `keyPressEvent`.

- **`NavigationSection.extra_keys`** — protocol property (default
  `frozenset()`). Flyout sections declare additional keys (Enter, Escape)
  they want intercepted. `NavigationManager.eventFilter()` checks
  `extra_keys` for non-arrow keys and routes them through `navigate()`.

- **`NavigationManager.should_intercept(key, focused)`** — public API for
  app-level event handlers to check if a registered section wants to
  intercept a key. Used by `app_event_handler.py` to yield Escape to
  flyout sections instead of consuming it locally.

- **`BaseFlyout.focus restoration`** — `_restore_focus_policies()` restores
  focus to `_previous_focus_widget` with `MouseFocusReason` (no ring).
  Focus is restored in `hide()` before fade animation starts to avoid
  intermediate CsdMenuTrigger flash.

- **`BaseFlyout.on_hide_fade_finished()`** — hides flyout BEFORE clearing
  snapshot / restoring children to prevent 1-frame flash at full opacity.

- **`Button` auto-appends `FocusLayer`** — even with custom `layers=`
  parameter, `FocusLayer()` is appended if not already present. Subclasses
  with custom layer pipelines (ContextMenuRow, _SimpleRow) get focus ring
  without explicit `FocusLayer()` in their layer list.

- **`AdaptiveTabStrip` keyboard navigation** — `Left`/`Right` between tabs,
  `Home`/`End` for first/last tab, `Delete`/`Backspace` to close the current
  tab (emits `tabCloseRequested`). `Down`/`Up` via `focusNextChild()`/`
  `focusPreviousChild()` for cross-widget traversal. `StrongFocus` policy
  on the strip for Tab/Backtab traversal. Focus ring (accent-colored
  `QPainterPath` outline) visible only for keyboard-granted focus (matches
  `Button`'s `FocusLayer` style). `navigateOutRequested(+1)` signal emitted
  when `Down` is pressed on the add button — the host app connects to this
  to focus the content area.

- **`RecentHeaderBar` keyboard navigation** — `Left`/`Right` between header
  control buttons. `Down` on the last button hands off to the panel's
  `focus_recent_item()`. `Up` on the first button propagates to the parent
  (session picker create-cards). `Enter`/`Return` activates the focused
  button via `clicked.emit()`.

- **`ContextMenu._visible_menus` registry** — class-level `set` tracking
  currently visible in-window context menus. `close_visible()` classmethod
  closes the most-recently-shown menu and returns `True`. The host app
  queries this in its global `EventHandler` to dismiss context menus on
  `Escape` before the keyboard handler consumes the event. Follows the same
  pattern as `FlyoutManager` for outside-click dismissal.

- **`ContextMenu` ESC dismissal for in-window menus** — since in-window
  menus have `NoFocus` policy (required for Wayland/QRhi activation
  stability), `keyPressEvent` never fires. The `_visible_menus` registry
  provides a clean app-integration point instead of per-widget event filters.

- Minimal scrollbar public API trimmed to two names exported from
  `sli_ui_toolkit.widgets`: `MINIMAL_SCROLLBAR_WIDTH` (the bar's fixed
  width, for positioning) and `overlay_scrollbar_max_inset()` (the single
  always-on footprint value = width + gap + margin). Gap, overlay margin,
  thumb thicknesses and track padding are internal to the bar. The combobox
  dropdown overlay, flyout list views and the timeline widget now read the
  public API instead of hardcoding widths; the app-side recent-shelf grid
  reserve (`ITEMS_MARGIN_RIGHT`) is derived from it too. The timeline's own
  drawn footer scrollbar keeps its metrics as local named constants.

- `OverlayScrollArea.overlay_scrollbar_inset()` now returns a single fixed
  value — the bar's maximum width plus a small margin (was the bare bar
  width) — so overlay-mode content never sits flush against the thumb in
  any state (idle/hover/drag) and hosts don't chase the live thickness.

- `measure_text_width(fm, text)` — the toolkit's text-width normalizer, now
  public from `sli_ui_toolkit.ui.managers.ui_font` /
  `sli_ui_toolkit.widgets` (was `_measure_text_width` in
  `context_menu.models`, kept as a back-compat alias there):
  `max(horizontalAdvance, boundingRect) + 8px` so panels sized from it never
  clip painted glyphs.

- `ButtonRow(size=None)` — render the row with the current default UI font
  (`ui_font()`) instead of an explicit pixel size, matching the host's normal
  text (SimpleOptionsFlyout default rows / HUD labels). Explicit pixel sizes
  unchanged.

- `SimpleOptionsFlyout.set_rows(rows)` — generic list fill: the composite owns
  flyout display, long-list scrolling and sizing; hosts supply arbitrary row
  widgets (any `QWidget`; `clicked`-bearing rows are wired to `item_selected`
  with the row index). `populate(labels, current_index)` remains the
  convenience path for plain single-line rows. New `rows()` accessor;
  `row_widget(index)` now indexes installed rows. Panel sizing follows each
  row's `sizeHint()` (variable heights supported).

- `SimpleOptionsFlyout.set_list_padding(padding)` — host-controlled inset
  between the panel border and the row list (`int` or `(l, t, r, b)`).

- `BaseFlyout.show_aligned(..., animation_axis="diagonal")` — new slide
  mode alongside `"auto"`/`"vertical"`/`"horizontal"`: both X and Y travel
  the full `distance`/`animation_distance` independently (each clamped
  against the anchor edge the same way `"vertical"`/`"horizontal"` already
  do on their own axis), instead of `"auto"`'s single fixed distance split
  across the real anchor→flyout unit vector. For a corner-aligned flyout
  (e.g. `anchor_point="top-left"` / `flyout_point="bottom-right"`) where
  the anchor and flyout sizes differ a lot on one axis — a narrow icon
  button anchoring a much wider panel — `"auto"`'s vector ends up dominated
  by whichever axis has the bigger center-to-center offset, shrinking the
  other axis's slide to a few barely-visible pixels; `"diagonal"` keeps
  both axes clearly visible regardless. Found via ImgSLI's
  `FontSettingsFlyout.show_top_left_of`, which wanted a visible slide in
  both directions and got a slide that looked purely vertical under
  `"auto"`.

- `BaseFlyout.set_background_brush(brush)` / `.set_border_color(color)` /
  `.set_shadow_color(color)` (+ matching getters) — per-instance overrides
  for the flyout panel's fill, stroke, and drop-shadow tint, `None` falls
  back to the theme token. Same shape as `Button`'s style API
  (`set_background_color`/`setBorderColor` in `style_api.py`). Accepts a
  flat `QColor`, any `QGradient`, or an existing `QBrush` (e.g. built from
  a `QPixmap` for a repeating texture) for `set_background_brush`. Texture/
  gradient brushes are anchored to the panel's own corner via
  `painter.setBrushOrigin`, not `(0, 0)` of the (shadow-inset) flyout
  widget. `draw_rounded_shadow`/`paint_shadowed_surface` gained an optional
  `color`/`shadow_color` keyword (default `None` = the historical opaque
  black) to support the shadow tint; both are backward compatible for
  every other existing caller (tooltips, combobox overlay, unified
  flyout), which don't pass it. See "Custom surface style" in
  `docs/user/FLYOUT_SYSTEM.md` — deliberately does not attempt live
  backdrop blur/frosted-glass (expensive, awkward over a QRhi canvas);
  approximate that with a semi-transparent gradient instead.

- `FlyoutManager.request_hide` now logs a `DEBUG`-level message with a
  stack trace whenever a `pinned=True` flyout is hidden. The manager can't
  distinguish an intentional app-level hide from a bug bypassing the
  pinned exemptions (both are just a `.hide()` call), so this is a
  diagnostic aid, not an enforced invariant — see "Diagnosing unexpected
  pinned-flyout closes" in `docs/user/FLYOUT_SYSTEM.md`.

- `sli_ui_toolkit.managers.LayerStack` — named z-order layers for
  `FlyoutManager.ensure_overlay_stacking`. Replaces the previous hardcoded
  "`context_menu` group always raised above everything else" special case
  with a host-configurable ordered layer list (`FlyoutManager.set_layer_stack`
  / `.layer_stack()`). The default stack is unchanged from prior behavior
  (`base` < `context_menu`) — hosts that never call `set_layer_stack` see no
  difference. First phase of the flyout layer/rule system plan, see
  `docs/dev/FLYOUT_LAYER_SYSTEM_PLAN.md`.

- `GroupShowPolicy.define_group(group, parent=...)` / `configure_group(...,
  parent=...)` — groups can now inherit another group's `dismisses` /
  `claim_active` rules recursively instead of repeating them, overriding
  only the fields they need. `GroupShowPolicy.coexists_with(a, b)` is
  symmetric sugar for "opening either group never dismisses the other",
  independent of each group's own dismiss set. Second phase of the flyout
  layer/rule system plan, see `docs/dev/FLYOUT_LAYER_SYSTEM_PLAN.md`.

- `FlyoutManager.link(parent, child)` / `.unlink(...)` / `.linked_children(...)`
  — declare a flyout as part of another one's family (submenu, color-picker
  opened from inside a settings flyout, etc). Hiding the parent (through
  any dismiss path) cascades to hide every linked child recursively;
  re-showing the parent (e.g. a pinned HUD's `reposition()`) calls
  `child.reposition()` for visible children automatically. Third phase of
  the flyout layer/rule system plan, see
  `docs/dev/FLYOUT_LAYER_SYSTEM_PLAN.md`.

- `ChainShowPolicy` — `FlyoutManager.set_show_policy` now also accepts a
  `list`/`tuple` of policies, combined as: `should_dismiss` AND-combined
  (any policy can protect a pair from dismissal), `should_claim_active`
  priority-order (first policy wins). Fourth phase of the flyout
  layer/rule system plan, see `docs/dev/FLYOUT_LAYER_SYSTEM_PLAN.md`.

- `ButtonGroup(..., border_radius=8, corner_radii=None)` — per-corner border
  radii, same `(top-left, top-right, bottom-right, bottom-left)` convention
  and `CornerRadii`/`normalize_corner_radii` helper as `Button`'s
  `ShapeSpec`. `border_radius` stays the uniform shorthand;
  `corner_radii` overrides individual corners. Also runtime-adjustable via
  the new `set_corner_radii(corner_radii=None, *, border_radius=None)` /
  `corner_radii()` methods — e.g. squaring off a group's bottom corners
  while a flyout is docked flush underneath it, then restoring them when
  the flyout closes.

- `ButtonGroup.label() -> str` — public getter for the group's caption
  (`set_label`/`set_label_text` already existed; reading it back required
  poking the private `_label` attribute). Lets a companion widget (e.g. a
  flyout docked under the group) mirror the same caption instead of
  duplicating the string.

- `BaseFlyout.trigger_widgets()` / `.trigger_contains_global(global_pos)` —
  split out from `anchor_widgets()`/`anchor_contains_global()`. Defaults to
  `anchor_widgets()`, so every existing flyout (dropdown, context menu,
  ...) keeps its current behavior unchanged. `FlyoutManager.eventFilter`'s
  `MouseButtonPress` handling now uses `trigger_contains_global` (not
  `anchor_contains_global`) to decide "clicked the trigger while open,
  dismiss" — override `trigger_widgets()` to return `()` (or a narrower
  subset) for a flyout whose anchor is used purely for positioning against
  a widget that isn't itself a click-to-toggle trigger, e.g. a hover-driven
  flyout anchored to a whole button group for width/placement rather than
  a single button. Without the split, clicking *any other* button in that
  group while the flyout was open read as "clicked the trigger, dismiss"
  and closed it — found via ImgSLI's magnifier-settings hover flyout, whose
  anchor is the whole magnifier button group; toggling the magnifier
  button itself (a sibling in that group) was closing the flyout.
  `anchor_contains_global`/`anchor_widgets()` are unchanged and still drive
  positioning, anchor-move auto-dismiss, and the generic outside-click
  "am I inside any open flyout" check.

- `IconListWidget(button_factory=...)`: lets a caller replace the default
  nav-row `Button` per item, for custom row layouts (badges, a different
  `variant`, `regions=`, multi-line text) without subclassing
  `IconListWidget` or reaching into its internals. Rows built through a
  custom factory still get layout stretch, `FocusPolicy.NoFocus`, click→
  selection wiring, and CHECKED-state syncing
  (`setRegionChecked("_main", ...)`) from `IconListWidget`, but the widget
  leaves their icon/foreground styling alone — that's the custom factory's
  responsibility, same as any other `Button` variant.

- `ComboBox` "gear-shifter" drag-select: press-and-hold the field for
  `GEAR_HOLD_MS` (450ms), or drag it sideways/vertically past
  `GEAR_DRAG_THRESHOLD_PX` (8px) right after pressing, to open the dropdown
  and scrub through rows by dragging — like sliding a gearbox knob into its
  slot. A stationary outline frame (`_GearFrame`, drawn at the field's own
  screen rect) marks the fixed reference point; whichever row is behind it
  gets the hover highlight and is what gets committed on release. A plain
  click/release still just toggles the list as before, and dropdowns with
  more rows than fit on screen fall back to plain scroll-to-select (the
  window can't be dragged to track an unbound row count). Implementation:
  - New `GearDragCapability` (`ui/widgets/comboboxes/capabilities/`),
    attached via `ComboBox.attach_capability()` the same way `Button` attaches
    `LongPressCapability` — `ComboBox` now opts into `long_press=True` on its
    own `Button.__init__` call to get the hold gesture.
  - Below the overflow threshold, the whole popup window (card + shadow +
    rows, one widget) physically translates with the drag instead of the
    list scrolling internally, so it reads as sliding the actual rows past a
    fixed field rather than a normal scrolling list.
  - On release, the popup snaps the rest of the way to the exact
    item-boundary offset (`QPropertyAnimation` over `GEAR_SNAP_DURATION_MS`,
    40ms) so the focused row lands perfectly centered under the field, then
    holds there for `GEAR_SNAP_HOLD_MS` (250ms) before the dropdown closes,
    instead of collapsing the instant the row lines up.
  - The real cursor is hidden (`Qt.BlankCursor`) for the gesture's duration
    since the popup moves under a stationary pointer; app-wide hover
    (`HoverCoordinator`) is explicitly suppressed on dropdown rows during the
    drag so it can't light up whatever row the moving popup happens to pass
    under, layering a second highlight on top of the gear frame's own.
  - Only arms on genuine OS-delivered input (`event.spontaneous()`) — mouse
    events synthesized in-process can't trigger the gesture.

- `Button(underline_fade=...)` / `setUnderlineFade(bool | None)`: turns the
  tip fade on/off per button. `None` (default) follows the process-wide
  default (`get_default_underline_fade()`, itself `True` unless changed).

- `set_default_underline_fade(bool)` / `get_default_underline_fade()` and
  `configure_toolkit(default_underline_fade=...)`: process-wide default for
  the tip fade, same pattern as `set_default_defer_click`. A host that finds
  the fade doesn't suit its visual style can turn it off globally in one call
  instead of passing `underline_fade=False` at every `show_underline=True`
  call site.

- `Button(underline_tongue_reach=...)` / `setUnderlineTongueReach(float | None)`:
  controls how high (px) the underline's end caps ("tongues") are allowed to
  climb the sides, independent of `underline_thickness`. `0` gives hard square
  ends (no corner rounding followed at all); `None` (default) matches the
  button's own corner radius, i.e. the old look; larger values climb further
  up the sides. If `thickness` needs more room than the corner radius alone
  provides, the excess fills *upward* toward `tongue_reach` rather than
  overflowing sideways past the rounding.

- `Button(underline_ring=...)` / `setUnderlineRing(bool)`: draws the underline
  as a closed frame around the whole button instead of just a bottom band —
  still split into `underline_color`'s zones the same way.

- `DrawContext.underline_tongue_reach` / `DrawContext.underline_ring`,
  `UnderlineConfig.tongue_reach` / `UnderlineConfig.ring` (low-level painter
  API, `sli_ui_toolkit.ui.widgets.helpers.underline_painter`).

- `OverlayScrollArea.overlay_scrollbar_inset() -> int`: how many px of content
  clearance the overlay bar currently needs — `0` when
  `reserve_scrollbar_space` is on (the bar already gets its own viewport
  margin) or when the bar isn't visible (nothing overflows), else the bar's
  width + gap. Lets callers that manually lay out content inside the scroll
  area (rather than via `setWidget` + a Qt layout) reserve exactly the live
  clearance instead of hardcoding a guess at the bar's width that wastes
  space whenever there's nothing to scroll.

- `TextView.set_line_number_start(n)` — VS Code-style line-number gutter:
  right-aligned muted numbers (starting at `n`, e.g. the class's line in
  its source file so the gutter matches the actual file) plus a thin
  separator; text, selection, caret and hit-testing shift by the gutter
  width. `None` (default) disables it. Code mode only — document mode never
  shows the gutter. Exposed on both `TextView` and its painted `TextCanvas`.

- UI inspector Code section — ONE unified editable `TextView` (styled like
  the app's recent-projects shelf: a rounded panel well behind the text,
  `variant="default"` toggle button) containing the generated
  **Configuration (live values)** snippet (a synthetic constructor call
  built from `WidgetInspection.config` — enums render as `Type.MEMBER`,
  colors as hex, `REF` child widgets as `Type(...)` placeholders, nested
  field blocks as dicts) followed by the widget class source. Any other
  code in the source file is collapsed into a plain gap row (`·····`);
  clicking the row expands that region inline, clicking again collapses
  it. VS Code-style folding display: the gap row's gutter shows the last
  line number before the hidden block and the next row its real number
  right after (e.g. `12` then immediately `17`), a disclosure arrow (`▸`)
  sits in the gutter left of the gap row's number, and the synthetic
  config snippet is marked with a dot (`·`) instead of a line number so
  the file counter never restarts below it. The gutter width (numbers + a
  constant arrow slot) is identical across compact/expanded/full so the
  content's left offset never moves. The **Full/Compact** button
  (top-left) expands/collapses everything at once and flips its own
  label. **Preview** compiles the edited class and constructs a live
  instance (the current config values become the constructor kwargs;
  non-reconstructable values like `REF` placeholders are skipped, and
  REQUIRED args the widget does not store as attributes — e.g.
  AdaptiveTabStrip's `add_icon`/`close_icon` — are filled with `None` so
  the preview still builds; the required-arg resolution walks the MRO, so
  forwarding subclasses (`__init__(self, *args, **kwargs)`) cannot hide
  the real parameters) in a panel below the editor; while open, it
  re-builds on every edit (debounced 300ms), so the effect of a change is
  visible before saving — compile/construct errors are shown in the panel
  (with the exact attempted constructor call) instead of crashing.
  **Apply** hot-patches the LIVE widget class in place (the edited class
  region's methods/attributes are copied onto the real class — the actual
  widget changes where it sits, same instance, host wiring intact, all
  instances of that class affected — and repaints); **Revert** restores
  the snapshot of the original class taken when the inspection opened.
  Every Apply/Preview result is reported in the preview panel (auto-opened
  on failure so nothing is silent) with a debug line: the compiled class,
  the resolved constructor signature, the kwargs used and the skipped
  values. Config-snippet kwarg extraction now resolves module-level names
  through the widget's module namespace (e.g.
  `CloseButtonPolicy.ALL_WHEN_FIT_ELSE_CURRENT`), so enum-valued config
  no longer silently drops out of the preview construction.

- Fixed: `FlyoutFadeController.start_hide_fade` now clears the flyout's
  `_show_animation` reference after stopping the show animation — a
  lingering reference pointed at the `deleteLater`-ed C++ animation and
  crashed the next hide (RuntimeError: Internal C++ object already
  deleted) in rapid show/hide/reposition cycles (slider-hint style). The
  gutter numbers the actual file lines (starting at the class statement;
  the snippet is 1-based). `Save` reconstructs the whole file with the
  edited class region — the snippet and gap rows are never written to
  disk.

- `TextView.set_line_number_map(mapping)` — explicit per-display-line
  gutter text (for collapsed-gap views; lines missing from the map fall
  back to `start + index`), `TextCanvas.set_fold_lines(lines)` (gutter
  disclosure arrows for collapsed rows, left of the line number; an empty
  set keeps a constant arrow slot reserved, `None` disables it — the
  content never shifts between states), `TextCanvas.line_at(y)` (display
  line for a widget-space y — click targeting) and `TextView.canvas()`
  (the painted surface, for event filters). `TextView.set_panel_fill(color)` paints a
  rounded panel well behind the text (viewport fill clipped to the frame
  radius — the recent-projects shelf look); `None` restores the page
  background.

- `Button(text_fit=True)` — grow-to-content sizing for text/rows buttons:
  `sizeHint` tracks the parent row's available width (margins + preceding
  siblings) capped at the full text width, `minimumSizeHint` stays tiny so
  a scroll content can always shrink the button. Pair with a trailing
  `addStretch(1)` in the row (a stretch/Expanding item right-anchors its
  widget in Qt) and a row `marquee=True` for overflowing text.

- `Button` size hints are now rows-aware: a `rows=[ButtonRow(...)]` button
  reports the widest row's text width (measured with each row's own paint
  font) instead of the fixed (36, 36) — `text=` and `rows=` size alike.

- Markdown document mode (help/`TextView`): headings now render on a
  strictly decreasing font scale (`#` 26px → `######` 13px, design px) —
  previously `#`/`##` shared one size and `###`…`######` another. Fenced
  code blocks now render as a shaded rounded box (the long-unused
  `help.code.background` token) with the text inset and the fence language
  label in the box header, instead of bare monospace paragraphs.

- Markdown document mode: fenced code blocks lost their line breaks —
  `QTextLayout` treats `\n` as a soft break, so without forced wrapping the
  whole block collapsed into one line. Segment layout now splits on `\n`
  (one fragment per line; blank lines reserve the font's line height), and
  inline `` `code` `` spans get the monospace font **and** the
  `help.code.background` tint instead of a bare font-family change.

- Markdown document mode: code text could disappear or render with
  mismatched backgrounds — two stacked PySide6 `QTextLayout` traps:
  `FormatRange.format` holds a *reference* to the `QTextCharFormat`'s C++
  object (the layout draws dangling formats once the Python wrapper is
  collected — formats are now kept alive for the layout's lifetime), and a
  second `setFormats` on an already-laid-out layout silently breaks its
  drawing. Fence blocks no longer set a per-character tint at all (the box
  is their background) instead of stripping it after layout.

- **`SurfaceScrollArea`** (`sli_ui_toolkit.widgets`) — scroll area that
  paints its surface from a theme token (default `dialog.background`),
  extending `OverlayScrollArea` (overlay scrollbar kept). The token is
  resolved to a widget-level `background-color` stylesheet on the scroll
  area — it cascades to the viewport and the content widget, survives
  `QStyle::polish` at `show()` (a per-widget palette does not), and is
  re-tinted on `theme_changed`. `set_surface_token(token)` switches at
  runtime; `set_surface_token(None)` pins the viewport and the content
  widget transparent instead, so a host ancestor that paints the surface
  shows through (the `SimpleOptionsFlyout` pattern). Closes the stock
  scroll-container black-substrate mechanism for toolkit widgets: stock
  `QScrollArea` viewports and `setWidget`-flipped content widgets auto-fill
  the `Window` role, darker than the dialog surface token (dark `Window`
  `#1e1e1e` vs `dialog.background` `#2b2b2b`).

- `Button(overlay_painter=...)` — high-level parameter accepting a custom overlay painter callback `(painter, rect)` or `(painter, ctx, tm)` without requiring `Layer` subclassing or pipeline manipulation.

- `Button(extra_layers=...)` — parameter to append custom `Layer` instances to the default painter pipeline.

- Exported `Layer`, `DrawContext`, `default_layers`, `OverlayPainterLayer`, `OverlayPainterCallback`, `BackgroundLayer`, `RippleLayer`, `ContentLayer`, and other layer primitives in `sli_ui_toolkit.widgets` and `sli_ui_toolkit.ui.widgets.buttons`.

- `emerald_button_demo.py` — demo of a multi-region `Button` where each octagonal
  gem facet is an independent `ButtonRegion` with its own `path_fn`, `override_bg_color`,
  and per-facet hover/ripple via the toolkit pipeline.

- `TimelineWidget` colors are now `timeline.*` theme tokens — every
  previously hardcoded `QColor` in the timeline paint path resolves through
  `ThemeManager.try_get_color` with a per-theme fallback, and the
  per-`is_dark` hardcoded branches are gone from `theme.py` /
  `primitives.py` / `segments.py`: gutter/group/lane/footer/track
  backgrounds (`timeline.gutter.background`, `timeline.group.background`,
  `timeline.lane.background`, `timeline.footer.background`,
  `timeline.track.background` → `AlternateBase`), grid/separator colors
  (`timeline.grid.color` → `separator.color`,
  `timeline.separator.strong` → `dialog.border`,
  `timeline.separator.soft`), scrollbar fills
  (`timeline.scrollbar.idle/hover`), track kind colors
  (`timeline.track.bool/enum/state/vec2`), the keyframe dot outline
  (`timeline.keyframe.outline`) and the playhead halo
  (`timeline.playhead.outline`). The accent-wash translucencies are
  alpha tokens too (`timeline.gutter.wash.top/bottom.alpha`,
  `timeline.gutter.edge.alpha`, `timeline.group.header.start/end.alpha`,
  `timeline.scrollbar.track.alpha`) — a host overrides one by registering
  a `QColor` whose alpha carries the value. Hosts can restyle any of these
  via `register_palettes` without touching the widget; defaults render byte-
  identical to the old hardcodes in both light and dark. New helpers
  `keyframe_outline_color()` / `playhead_outline_color()` /
  `timeline_alpha()` (plus the `TIMELINE_TOKENS` tuple) are the handoff API
  for the `render.py` / `viewport.py` call sites owned by the parallel paint-
  contract work, which still hold their own hardcoded fallbacks. Public API
  unchanged (`track_line_color`, `group_content_bg` signatures intact).
  Guarded by `tests/test_timeline_tokens.py` (light+dark resolution, token
  override wins, no-`is_dark`-branch source scan, real-widget light/dark
  render smoke test).

- Timeline token handoff closed on integration: `render.py` row rules /
  center lines (`timeline.separator.row`, `timeline.center.line`, defaults
  byte-identical to the old hardcodes) and   `viewport.py` scrollbar fallbacks
  (`timeline.scrollbar.idle/hover`) now resolve through the new helpers
  (`row_separator_color()`, `row_center_line_color()`,
  `scrollbar_idle_color()`, `scrollbar_hover_color()`). No hardcoded
  `QColor` remains in the timeline paint path; `inspect_spec`
  `token_family` extension deferred to the timer/state phase (owns
  `widget.py`).

- Timeline timer/state cleanup: the playhead lerp `QTimer` is a
  `QPropertyAnimation` (150 ms OutCubic — same smoothing, `headMoved`
  still fires synchronously), the two `singleShot(0, fit_view)` calls are
  coalesced through the layout settle gate, `TimelineViewportState` is the
  single mutation source (zoom commits go through `_commitState` with
  identical emit semantics; silent write-through keeps readers fresh), and
  localization hooks are per-widget (`bind_widget`, process-global
  callbacks kept as fallback for handle-less paint paths).
  `inspect_spec.token_family` now references `theme.TIMELINE_TOKENS`.
  Guarded by `tests/test_timeline_state.py`. Host note: the private
  `timeline._lerp_timer` poked by old host cleanup code is gone — guarded
  `hasattr` call sites simply skip.

### Changed

- **`TimeLineEdit` now shares `Stepper`'s step gauge instead of carrying a copy of it.** The ▲/▼ gutter was written inside `TimeLineEdit` first, then extracted into `StepButtonsMixin` for `Stepper` — but the original duplicate stayed in place, so the two hosts could drift. `TimeLineEdit` is now `StepButtonsMixin, WheelScrollPolicyMixin, CustomLineEdit`: the private `_StepButtonOverlayLayer` / `_TimeLineStepButton` copies and the duplicated step privates (`_create_step_button`, the repeat timers and their slots, the button rects and `_sync_step_buttons`, plus `resizeEvent`/`eventFilter`/`setEnabled`) are deleted, and the widget implements only the mixin hooks (`_step` → `_step_minutes`, `_step_gutter_width`, `_sync_text_margins`) plus a 3-line `_start_step_hold` override that keeps the field's focus-on-arrow-press. No public API or behaviour change: constructor signature, `HH:mm` normalisation, the 22/0/1/22/350/70 geometry/repeat numbers, the paint colours and the snake_case aliases are unchanged. One mixin-owned improvement comes along: hiding the gutter mid-hold now stops the repeat timers (the duplicate leaked them). Tests: `tests/test_time_line_edit.py` (23) pins the gauge, keys, wheel policy, normalisation and geometry; they were committed green on the unmodified widget first and pass unchanged after the fold.

- **`ComboBox` typing is file-manager typeahead by default (`typing_mode="jump"`), with the old filtering one call away.** Typing used to filter the rows and apply the first match immediately, so a 500-model list lost every non-match and the value changed mid-word. In the new default, the list keeps every row, the keys extend a buffer (reset after `TYPEAHEAD_TIMEOUT_MS`, 900 ms) and the highlight walks to the first row matching the buffer in list order (wrapping; a repeated key after the timeout advances to the next match). Typing is highlight-only: `currentIndex`/`currentIndexChanged` stay untouched until `Enter` or a click commits the walked row; `Up`/`Down` walk the highlight, `Backspace` shortens the buffer; the buffer is time-boxed (a transient close keeps it, `Escape`/commit/timeout end the session — see Fixed below). `ComboBox(typing_mode="filter")` / `setTypingMode("filter")` restores the previous filter-and-apply behaviour. The walked row is drawn with the same hover background as the gear-drag row plus the keyboard ring (`_focus_row_index`), even when the list was opened by mouse. `acceptsTextKeys()` is the new host-facing protocol: it reports whether unmodified letter/space keys currently belong to the field, so a host keyboard router can keep canvas shortcuts from swallowing typing (Improve-ImgSLI's overlay route ate W/A/S/D/Q/E and Space before the field saw them — measured live, `deepseek` arrived as `pk`). The field paints the typed query in both modes (`"<query> -> <value>"`) and `searchText()` returns it, so a jump query is visible without changing the value; the elided-value tooltip follows that same painted line (merged with `[combo-tooltip]`, #103). Tests: `tests/test_combo_typing_keys.py` (10: default mode and constructor validation, highlight-without-value plus row binding, Enter commit/close/signal, timeout cycling, backspace, no-match, filter compatibility, mode switch clearing the query, search-disabled/disabled behaviour).

- **Gear drag-select commits immediately on release — the settle animation and its hold are gone.** `GearDragCapability` used to animate the popup to the exact item boundary (`OutCubic`, 40 ms) and then hold the settled frame for 250 ms before applying the row and closing, so a released drag felt like it lagged behind the hand. The row under the field frame is now applied and the dropdown closed synchronously in `_finish_drag`; `GEAR_SNAP_DURATION_MS`/`GEAR_SNAP_HOLD_MS`, `snap_in_progress`, the snap animation and its guard comments are removed. Tests: `tests/test_combo_gear_drag.py::test_release_after_drag_commits_and_closes_immediately` (asserts commit/close in the same call, no snap state), plus the unchanged begin/update/overflow/frame cases.

- **The variant spec now lives in `text/variants.py` — the investment that unblocks deleting `Label` (text-unification wave C, step 1).** `TextVariantSpec` is defined once in `ui/widgets/text/variants.py` (same frozen dataclass, same field names/order/types/defaults: `name`, `pixel_size=None`, `bold=False`, `color_token="dialog.text"`, `minimum_width=0`, `expanding=False`, `elide=False`) together with the preset table (`TEXT_VARIANTS`, the one `_VARIANTS` dict) and the registry (`register_text_variant` / `get_text_variant`). `ui/widgets/atomic/text_labels.py` now imports it back and re-exports the old surface for compatibility — `LabelVariantSpec` is an **alias of the same class object** (`LabelVariantSpec is TextVariantSpec`), `LABEL_VARIANTS` is the **same table object**, and `register_label_variant` / `get_label_variant` are thin delegations to the new functions. The dependency arrow flipped: the surviving widget no longer owns the spec being retired. Nothing else changed — `Label`, `LabelConfig`, `Label`'s variant path, and every public export (`sli_ui_toolkit`, `widgets.py`, `atomic/__init__.py`, `zones.py`'s positional `LabelVariantSpec(...)`) are untouched, so this is import-level only and renders identically. `grep -rn "class TextVariantSpec\|class LabelVariantSpec" src/` has one hit (the unrelated `buttons/variants.py:VariantSpec` is a different spec and predates this change). Tests: new `tests/test_text_variants_home.py` (4 — class identity, one shared table both directions, positional construction, `Label(..., variant=)` still resolving); full suite 1663 passed, `tests/test_text.py` unchanged and green.

- **The toolkit's own display labels build the unified `Text` widget now — 24 direct `Label(...)` sites over 9 files moved to `Text(..., mode="plain")` (text-unification P3, toolkit slice).** Inspector (`rendering`, `view`, `tree`, `code/editor`, `code/factory`), `base_flyout/builder` (helper return annotations now `Text`), `help_document/view` (TOC caption only — `_LinkLabel` stays a `Label` subclass), the custom title bar title, and the `marquee_text` docstrings (they now point at `Text(..., mode="plain", marquee=True)`). Every positional and keyword value is unchanged. Parity measured offscreen over the 20 migrated parameter sets: identical `sizeHint`/`minimumSizeHint`/`heightForWidth` and zero rendered-pixel difference for the single-line shapes; `tests/test_text.py` + `tests/test_button_row_marquee.py` and the full suite stay green (1641). Two measured, benign divergences: a wrapped label's `sizeHint` is the unwrapped line width in `Text` (QLabel reports a wrapped hint; `minimumSizeHint` and `heightForWidth` match, so layout minimums are unchanged), and a `selectable` label paints 1 px lower at some (row height, font size) parities — the native QLabel selectable-text paint path, which differs from `Text` by exactly the same amount on stock `QLabel` and is not `Label` behaviour. `tests/inspector_helpers.py` and `tests/test_inspector_colors.py::_page_labels` now collect `Text` rows as well as `Label` (they pinned the row class via `findChildren(Label)`). `Label` itself, its public export, and `text/variants.py`'s dependency on `LabelVariantSpec` are untouched — retirement is a later wave.

- **`NavigationManager`: flyout links are per `(anchor, side)`, plus group-level ownership (`link` / `link_group` / `bind_group_flyout` / `extension_for`).** The old `_extensions_below` held **one** extension per anchor widget, so `bind_flyout(anchor, pill, side="above")` followed by `bind_flyout(anchor, panel, side="below")` silently overwrote the first link even though `bind_flyout` advertises four sides — a button could not carry a value pill *above* and a settings panel *below* (a host comment had explicitly assumed the above-link survived). The registry is now `{anchor: {side: flyout}}` (groups the same), and `extension_for(owner, side)` resolves the owner's own side first, then a group link found by walking the parent chain; the lookup stamps `extension_owner` with the member the user entered from, so the flyout's own Up/Down exit hands focus back to that exact button. `link_below` / `extension_below` / `unlink_below` remain as back-compat shims (side "below", then any side), and both registries drop their entries on owner/flyout destruction. `ToolbarRowsSection` / `AutoNavigationSection` / `IconListNavSection` now query `extension_for(widget, <side>)` directly instead of one ambiguous `extension_below` lookup plus a `flyout_side` re-check. `bind_group_flyout(group, flyout, side=…)` lets a host register one panel for a whole button group instead of a per-child bind loop. A flyout that declines a boundary arrow now hands the key back to the widget it was entered from (its `extension_owner`) and continues from *that* widget's section — registration order is meaningless for a flyout (its section is appended when shown), so the old neighbour hop landed on the toolbar section's `focus_last`: Up out of a value pill jumped the ring to the window's bottom row instead of the row above the anchor (one-shot `_skip_extension` keeps the handoff from re-entering the flyout it just left). Tests: `tests/test_nav_flyout_sides.py` (7: both sides survive a second link, legacy `link_below` contract, a group link serves every member, a member's own link wins over the group link on the same side, Up out of an above-linked flyout lands in the row above the anchor, a hidden flyout is not returned, a destroyed flyout is forgotten).

- **The UI-metrics channel is now the appearance bus — one driver for theme + scale + font, with granularity** (`plan-ui-metrics-systemic` P3). `UiMetrics.changed` carries the axes that changed as a `frozenset[str]` ⊆ `{"theme","scale","font"}` (was a bare `Signal()`), so a consumer subscribed to one axis is no longer woken by an unrelated change — over-invalidation is the anti-pattern the bus exists to avoid. `connect_ui_metrics(widget, slot, *, axes=None)` filters per subscription (`axes=None` = every axis; `{"scale"}` wakes the slot only on scale changes), and a zero-arg slot (the T1 call style) is adapted — called with no args — so every existing call site keeps working unchanged. `ThemeManager` emits `{"theme"}` into the bus (its `theme_changed` stays a thin alias: existing subscribers keep working, synchronously, with no payload); `UiFont` / `UiScale` emit `{"font"}` / `{"scale"}` through the new coalesced producer entry `UiMetrics.emit_appearance(axes)`. `UiMetrics.begin_appearance()` / `end_appearance()` batch a group of producer notifications into **one** emission carrying the union of the axes seen in between — the app-side ordering trap (theme re-push → font re-apply) becomes one batched emit instead of a comment-enforced order. New `tests/test_appearance_bus_theme.py` (4: `set_theme(...)` reaches a bus subscriber with `{"theme"}`, the `theme_changed` alias still fires, theme+font in one turn coalesce to one union emit, a `{"scale"}` subscriber is not woken by a theme change) and `tests/test_ui_metrics_contract.py` (AST contract — a module connecting a raw `font_changed` / `scale_changed` must use `connect_ui_metrics` / `MetricsContainer` or carry a recorded exemption; lands at 0 findings with the 30 not-yet-migrated offender files from the plan's 2026-10-18 audit recorded as exemptions, ratcheting down as T2b migrates them). `tests/test_ui_metrics.py` +7 (axes payload per source, granularity both ways, batch union, batch merged with a same-turn direct emit, idempotency per `(widget, slot, axes)`, zero-arg adaptation). The mass migration of the 27 scale-only offenders is wave T2b, not this change.

- **T2b: the 25 migratable metrics offenders ride the bus, each with the axes it derives from** (`plan-ui-metrics-systemic` T2b). The contract's offender list (`EXEMPTIONS`) drops from 30 to 5: 25 files now subscribe through `connect_ui_metrics` — 12 with `frozenset({AXIS_FONT, AXIS_SCALE})` where the cached state is painted-text/font-metric derived (tab-bar widths, label/row/card/notice chrome sized from their text, group-title margins, the CSD title bar's zone balance after the centered title's metrics move, `Switch`'s `apply_ui_font` state text, the `text/**` engine canvases and `ComboBox`'s field/gear metrics), 13 with `frozenset({AXIS_SCALE})` where it is pure design-px (`scaled_px`) geometry (spinner square, slider/switch/line-edit/spinbox chrome, flyout focus-ring insets, icon-action/list-panel/sidebar/indexed-flyout/dialog-shell/console/CSD sizes, the console's system-`FixedFont` × factor). Handlers that took the raw `_factor` are payload-agnostic now (`*_args`), so the bus's axes `frozenset` is accepted and the existing direct callers keep working; `ComboBox.on_scale_changed` forwards a no-op factor to `Button.on_scale_changed` (the base derives from the live `UiScale` and reads no payload), and `CustomTitleBar._on_metrics_changed` adapts the bus payload to the mixin's raw-signal `on_scale_changed` (that handler lives in the not-owned `zones.py`). `windows/window_chrome.py` drops its bespoke `QMetaObject`/`_csd_scale_connection` teardown for the bus's auto-drop on a dead widget. `axes=` is passed as a real `frozenset` (the declared `frozenset[str] | None`), and `ui/widgets/text/engine/{canvas,document_canvas}.py` keep a noqa'd `UiScale` import because their `text_view`/`help_document` compatibility shims re-export it. The 5 remaining exemptions are recorded with reasons: `managers/theme_manager.py` (re-scales host QSS px literals; a `QObject` singleton, never a `QWidget`), `managers/ui_font.py` (its raw connects ARE the producer-side live-resync hook), `widgets/buttons/button.py` (connects theme+font+scale with bespoke destroyed-hook teardown for the stale-slot crash class), and the timeline `widget.py`/`interaction.py` pair (their raw connect/disconnect is a close→reshow transient unbind/rebind that the bus's per-`(widget, slot)` idempotency cache cannot express). Tests: `tests/test_ui_metrics_contract.py` (the 25-entry `MIGRATED_OFFENDERS` ratchet — a migrated file must never re-enter `EXEMPTIONS` — plus the 5-entry exemption list assertion) and new `tests/test_ui_metrics_sweep.py` (`TopTabBar` re-stamps its cached tab width from the larger font's size hint; falsified — with the bus wiring removed the width stays at its construction-time value). Two existing tests that asserted straight after `set_factor` / `set_family` now flush the coalesced bus (`tests/test_paint_periphery.py`, `tests/test_ui_font.py`).

- **Inline markdown is a hand-written scanner; the `kbd` wordlist is gone** — `parse_inline` no longer lexes with the single alternation regex `_INLINE_TOKEN_RE` (which could not nest, so `` **`Shift`+wheel** `` rendered with literal backticks and `[^*]+` broke on interior `*`) nor guesses keyboard keys via `_looks_like_shortcut` / `InlineKind.KBD` (unbounded — `F13`, `Page Up`, non-Latin keys — and wrong on `a+b`; markdown has no `kbd` concept). It now scans characters: `**…**` and `*…*` parse their bodies recursively so nested spans work (`` **a `b` c** `` → bold text + bold code + bold text), ``` `…` ``` scans to the next backtick and never nests, `[label](href)` links, and an unterminated delimiter stays literal — never raises, always advances. New `InlineSpan.bold` carries the inherited weight through `CharStyle` (selection index + layout) so nested code/link keep their own look and pick up bold; the layout bolds on `style.bold or kind == BOLD` and styles links by `href`. Inline code is always `InlineKind.CODE`; `spans_to_plain` / `blocks_to_plain_text` still strip markers. Tests: new `tests/test_markdown_inline.py` (9, all falsified against the pre-change base); the KBD cases in `tests/test_help_document_blocks.py` / `tests/test_help_document_view.py` are retargeted to code. Docs: `API_CATALOG.md` (`HelpDocumentView` no longer advertises kbd).

- **`Text` engine motion (P2c): document/code engines moved under `ui/widgets/text/engine/`; old paths are thin delegates** — the painted engine modules (`composite/text_view/*` incl. `layout/*`, and `composite/help_document/canvas.py`) moved via `git mv` to `text/engine/` (`document_canvas.py` for the help-document body). The engine classes are now `TextCanvasCore` and `HelpDocumentBodyCore`; `Text` hosts `TextCanvasCore` directly. The old modules are delegate shims re-exporting every top-level name, and the old `TextCanvas` / `HelpDocumentBodyCanvas` names are thin subclasses of the cores (same `__name__`, same behavior). `TextView`, `HelpDocumentView`, and all callers are unchanged (zero caller churn, nothing deleted). No behavior change; old suites green unmodified. Tests: new `tests/test_text_engine_motion.py` (7: delegate identity, shared function objects, old-vs-core pixel parity, `Text` code/document hosting the core, falsification of the wrapper). Known gaps (lightbox relocation, TOC decision, public selection names) remain as recorded in the PR description.

- **`AdaptiveTabStrip` owns its `ButtonPosition` enum (no `QTabBar` dependency)** — the tab-button slot no longer references `QTabBar.ButtonPosition`: a toolkit `ButtonPosition(IntEnum)` (same values, exported from `adaptive_tab_strip`) is used internally, and `tabButton`/`setTabButton` normalize any host enum or int via its `.value`, so existing callers (including hosts passing `QTabBar.ButtonPosition.RightSide`) keep working unchanged. The toolkit source no longer imports `QTabBar`. Also documented the `TextView` canvas transparency-pin stylesheet as plumbing (not visual styling). No behavior change; full suite + mypy clean.

- **Comment hygiene: drop migration meta-mentions of replaced Qt widgets (no behavior change)** — docstrings/comments that narrated the removal/rebase of stock Qt widgets were rewritten to describe current behaviour only. Text widgets: `custom_line_edit`, `console_view`, `log_console_widget`, `process_console_widget`, `time_line_edit`, `marquee_state`, `text_view/{events,canvas}`, `editable_text`, `INPUTS_API.md`. Controls: `checkbox`/`radio` (`QCheckBox`/`QRadioButton` rebase narration), `progress_bar` (`QProgressBar`), `custom_group_widget` (`ButtonGroup`), `label_context_menu` (`QLabel` menu). API-parity descriptors: `radio`/`top_tab_bar`/`adaptive_tab_strip`/`sidebar_nav_list`/`context_menu`/`buttons`/`base_flyout`/`navigation_*` — `QButtonGroup`/`QRadioButton`/`QTabBar`/`QTabWidget`/`QListWidgetItem`/`QMenu`/`QAbstractButton` "-parity/-ish/-compatible" phrasing made widget-agnostic. No code/API change; full suite + mypy unchanged.

- **`MarkdownHelpDialog` renders on the painted `TextView` (dropped `QTextBrowser` + the `markdown`-to-HTML pipeline)** — each section is now set via `TextView.set_markdown(...)` (document mode: painted blocks, headings, inline spans, links, images) instead of `markdown` → HTML into a `QTextBrowser`; the HTML post-processing that only fed the browser (`ensure_heading_ids`, `build_page_toc`, `strip_html_tags`, the `.help-toc`/code/kbd CSS wrapper) is gone. Markdown headings are auto-anchored (`inject_heading_anchors`, same slug/dedupe rules as before) and the page TOC is emitted as markdown for pages with ≥2 `###` headings. New additive `TextView.scroll_to_anchor(anchor) -> bool` + `TextView.anchor_y(anchor) -> int | None` (backed by `TextCanvas.anchor_y`, reusing the layout's collected heading anchors) reproduce the old `anchor_vertical_offset`; internal `#anchor` links scroll the current page, external `http(s)` links open via `QDesktopServices`, and `help://slug#anchor` cross-section navigation is kept. Optional `resolve_asset` resolver (auto-set to the directory root by `set_sections_from_directory`) feeds inline images. Public `MarkdownHelpDialog` / `MarkdownHelpSection` API unchanged. Tests: new `tests/test_markdown_help_painted.py` (7); full suite green, mypy clean.

- **Painted `PreviewPanel` text surface (`TextView` instead of `QTextEdit`)** — `PreviewPanel`'s read/edit text area is now the painted `TextView`/`TextCanvas` (same painter pipeline as the rest of the toolkit), not `NonPropagatingTextEdit(QTextEdit)`; the panel keeps its public surface (`__init__(title, *, show_actions, edit_text, save_text, revert_text, parent)`, `set_title`, `set_action_texts`, `set_actions_visible`, `set_edit_mode`, and the edit/save/revert `Button`s) and gains `set_text(str)` / `text() -> str`. `set_edit_mode(True/False)` now drives `TextView.enter_edit_mode()`/`exit_edit_mode()` (`.is_editing()`), the widget name changed from `previewTextEdit` to `previewTextView`, and the old per-widget QSS text-surface block is gone (the panel group/surface theming is unchanged; the painted view needs no QSS). The legacy `NonPropagatingTextEdit` name is kept for import compatibility but now subclasses the painted `TextView`, consuming the wheel at the scroll edges so it never bubbles to the host. Tests: new `tests/test_preview_panel.py` (3: text round-trip + painted-type/object-name, edit-mode toggle + canvas mutation + button states, wheel consumed at top/bottom and vertical scroll away from the edges with no host propagation); full suite green, mypy clean.

- **Painted `ConsoleView`; `LogConsoleWidget` + `ProcessConsoleWidget` migrated off `QTextEdit`** — new `composite.console_view.ConsoleView(QWidget)` renders a read-only console through the toolkit painter pipeline (no stock text widget, no QSS): a `ConsoleLine(text, color, bold, italic)` model with `set_max_lines` trimming (oldest first), word-wrap to the viewport width, per-line color/emphasis, a vertical `MinimalistScrollBar`, follow-the-tail auto-scroll (only when already at bottom, else the scroll position is kept), mouse selection, `Ctrl+C`/`Ctrl+A` (and `Ctrl+Ins` copy), plus `lines()`/`text()`/`append()`/`clear()`/`set_font()`/`scroll_to_bottom()`/`is_at_bottom()`/`line_index_at(y)`/`visual_lines()` (wrapped rows bound to their source line). Both consoles keep their public API (`LogConsoleEntry`, `append_*`/`set_entries`/`entries`/`history`/`full_text`/`set_output_font`; `ProcessConsoleWidget` signals + input row); their `output` attribute is now a `ConsoleView` (not a `QTextEdit`). Level colors resolve through the theme tokens and recolor on `theme_changed`. Tests: new `tests/test_console_view.py` (9: per-visual-line content identity, wrap fidelity + width, `line_index_at`, trimming, tail-follow, scrolled-up position keep, `Ctrl+C`/`Ctrl+A`, `set_lines` scroll preservation); `tests/test_process_console_scale.py` still green; full suite green, mypy clean.

- **Painted `Label` context menu replaces Qt's stock popup** — `Label` inherited `QLabel::contextMenuEvent`, which popped Qt's native Copy/Select-all menu (platform style, off-theme, bypassing the painter pipeline) on right-click for selectable labels. `Label` now overrides `contextMenuEvent` and opens the toolkit `ContextMenu` (`surface="popup"`) built by the new `ui.widgets.atomic.label_context_menu` module: default entries are Copy (enabled when text is selected) and Select all, and `set_label_menu_builder()`/`get_label_menu_builder()` let hosts replace the entry builder (fail-open: a broken builder logs and never crashes the host). Non-selectable or empty labels still fall through to Qt (no menu), and the public `Label` API is unchanged. Tests: new `tests/test_label_context_menu.py` (8); mypy clean.

- **`CustomLineEdit` is now a painted single-line editor (no `QLineEdit`)** — the widget renders its own text through the toolkit painter pipeline (`ui_font` + `QPainter.drawText` + `QFontMetrics`, the same mechanism as the painted text surfaces / button rows) and implements caret, selection (drag + double/triple-click), clipboard, undo/redo and IME itself, instead of subclassing `QLineEdit`. This removes the native traps the old class worked around: palette/QSS freezing `setFont`, `minimumSizeHint` reserving a full character, and `acceptDrops` stealing drags. The `QLineEdit`-compatible surface the app relies on is preserved (`text`/`setText`/`textChanged`/`textEdited`/`editingFinished`/`returnPressed`, `setPlaceholderText`, `setValidator`/`hasAcceptableInput`, `setEchoMode` + `EchoMode`, `setClearButtonEnabled`, `setReadOnly`, `setMaxLength`, `selectAll`/`selectionStart`/`selectedText`/`setSelection`, `copy`/`cut`/`paste`/`undo`/`redo`, `cursorPosition`/`setCursorPosition`, `fontMetrics`, `textMargins`), so call sites keep working. `SpinBox`/`DoubleSpinBox`/`TimeLineEdit` are unchanged subclasses and inherit the painted rendering. Tests: `tests/test_custom_line_edit.py` +10 (typed signals, validator reject, max-length, echo/clear, selection/clipboard, return); full suite green, mypy clean.

- **Test hardening: index-identity sweeps (process only, no library change)** — the timeline-class "blind test" bug (green while content is swapped) was found in other index-fed widgets: suites asserted counts/geometry/`_item_index` but never that row/`i` renders its own content. Added content-identity sweeps: `AdaptiveTabStrip` tab titles stay bound to their index across select/close; `ComboBox` dropdown row `_text` equals its item; `ListPanel` and `VirtualListController` live windows assert `text() == f"...{index}"` at several scroll offsets; `IconListWidget` row button `_text` equals its item before and after a filter remap; the `MinimalistScrollBar` painted handle position tracks the scroll value (min hugs the groove start, max the end, monotonic between); `TextView` code-mode `line_at(y)` resolves each line's centre to its own index/text. Tests: `test_adaptive_tab_strip.py` +1, `test_combo_focus_reveal.py` +1, `test_list_panel_virtual.py` +1, `test_virtual_list.py` +1, `test_icon_list_widget_search.py` +1, `test_overlay_scrollbars_horizontal.py` +1, `test_text_view.py` +1.

- **`AGENTS.md`: diagnosis ladder pointer (process only, no library change)** — agents debugging toolkit bugs are pointed at the mandatory ladder (blast radius → working-sibling diff → grep known-bad → one-line discriminator → only then mechanism) in the private sibling docs, with the `Qt.Popup`-parented-to-top-level trap recorded as the first worked example.

- **`ButtonRow(elide=True)` truncates overflowing static text with an ellipsis** — `RowsContent` rows with `elide` (and `marquee=False`) paint `QFontMetrics.elidedText(ElideRight)` at the row width instead of hard-clipping (mirrors the existing `IconTextContent` behavior). Static paint, no timers — for hosts retiring marquee crawls. Tests: new `tests/test_button_row_elide.py` (3: default off, ellipsis unit, pixel difference elided-vs-clipped); mypy clean.

- **Hide-before-unparent sweep: 10 more sites (inspector/toast/tabs/list/pool)** — `widget.hide()` before `setParent(None)` in teardown paths flagged by the host contract `test_no_visible_orphan_setparent` (stillborn-toplevel dogma: hide first or justify). No behavior change besides suppressing stillborn visible orphans. Unblocks the host contracts gate.

- **Marquee ticks skip the painter pipeline (static-layer cache + marquee replay)** — dirty-rect ticks still ran the FULL pipeline per card per tick (context build incl. fonts/styles, region walk, background resolve, pixmap scaling, per-row `QFontMetrics`) even though only the crawling text moved (gallery: 25 cards x 60fps x ~0.7–2ms ≈ 1 saturated core idle). Now: after a full paint with live marquee rows, `Button` snapshots everything except the marquee glyphs into a DPR-aware `QPixmap` keyed by (size, per-region states, hover regions, content version, DPR); a tick whose event rect is covered by the driver dirty union blits the snapshot and replays the pre-resolved marquee rows through the existing strip path — zero context builds, zero region walks, zero background resolves, zero pixmap scaling, zero font metrics (measured ~8x per-tick win on a pixmap+rows card). Invalidation is exhaustive: every full-widget `update()` bumps the version (covers all style/content mutators without touching their call sites), hover/press/check/disable ride in the key, resize/font/theme/scale/DPR bust explicitly, an in-flight ripple forces the full pipeline, row-clipped paints never bake a snapshot, and overlay painters / custom layers snapshot through the same pipeline (their output is phase-independent; any animated paint code calls `update()`, which bumps the version and re-snapshots per frame — fail-safe, never frozen). Same 60fps crawl, fast frames byte-exact vs full frames at the same phase. Tests: new `tests/test_paint_cache.py` (71: fast-path taken with zero context builds, measured ≥5x tick collapse, every-mutator invalidation, byte-exact parity incl. compact rows and overlay painters, no-marquee never caches, resize/DPR bust, ripple guard, overlay fast-path over 60 ticks + overlay state-change bust); marquee/perf suites stay green, mypy clean.

- **Text marquee without the repaint storm (pre-rendered strip + dirty-rect ticks + clip skip)** — every overflowing `ButtonRow(marquee=True)` / `Label(marquee=True)` ran a 16ms `MarqueeDriver` timer calling full-host `update()` plus per-paint `drawText` + `QFontMetrics` measure (gallery: 25 cards x 60fps full painter-pipeline repaints idle). Now: the scrolling text renders ONCE into a `QPixmap` strip cached on the driver, keyed by (text, font key, pen color, rect size, gap, DPR) — cache hits blit two copies at the float offset with no `drawText` and no measurement (text-fits fast path stays plain `drawText`); `_tick` repaints only the union of row rects registered during paint (auto-captured from the paint device, explicit `set_dirty_rect()` override; falls back to full `update()` when unset); `_tick` is a no-op while `host.visibleRegion()` is empty, so off-viewport cards cost zero (phase-freeze is safe: the crawl resumes on the next visible tick, `set_active(False)` still resets). Same 60fps phase; integer offsets are pixel-identical, fractional offsets match within 1px AA-edge resampling (motion-identical). Public API backward compatible (`driver` is a new optional kwarg; `strip_cache_hits`/`strip_cache_renders` counters added for observability). Tests: new `tests/test_marquee_perf.py` (8: strip hit/invalidation, clipped-tick skip, dirty-rect-only tick incl. RowsContent plumbing, pixel parity); full suite green, mypy clean.

- **Inspector Colors rows show their label + source again** — the `ButtonRegion` migration rendered swatch/hex/detail but dropped the label column (`palette Window`, `QSS`, `= token`) and never showed the source path the row links to. `_add_color_button_row` renders the label region again and appends `(path:line)` to the detail when a source is set; `= token` rows render even when the source is unresolvable (no click tooltip then). Fixes the 2 `test_inspector_colors` failures. Tests: `test_inspector_colors.py` 8 passed, full suite 1216 passed, mypy clean.

- **mypy 2.x strictness: typed text_view cluster, no behavior change** — the `_CanvasEditingApi`/`_CanvasEventsApi`/`_CanvasPaintApi` mixins now declare the owner state they read (plain annotations, same pattern as the `_Flyout*Api` family); `super().<event>` calls in `events.py` are explicit `QWidget.<event>(self, ...)` (identical MRO target) with narrow `type: ignore[arg-type]`; `TextView.inspect_spec`/`widget_descriptor` declared `ClassVar`; unreachable-`None` asserts narrow the keyword tokenizer and theme selection color. Area suites green (80 passed).

- **mypy 2.x strictness: typed flyout/composite set, no behavior change (lane L2)** — the flyout shell (`base_flyout/` lifecycle/placement/widget), toast, timeline, simple-options flyout, sidebar nav list, list panel, adaptive tab strip, help document, calendar, top tab bar, dialog shell, context menu, indexed-toggle and icon-action flyouts now pass `mypy` with 0 errors (was ~122): `ClassVar` declarations for the module-bottom `inspect_spec`/`widget_descriptor` metadata, `cast()` at mixin→`QWidget`/`QObject` boundaries, `NavigationSection` (`QObject`) conformance for the flyout nav section, `TabSpec.close_button: Button | None`, the missing `focus_reason` on `IconActionFlyout.show_aligned` (forwarded to super), and narrowly-scoped `type: ignore[<code>]` only for genuine PySide6-stubs gaps (`shiboken6.isValid`, `setFocusProxy(None)`). Runtime behavior unchanged. Tests: flyout/composite area suites green (530 passed), full suite 1214 passed + 2 pre-existing `inspector_colors` fails.

- **`SimpleOptionsFlyout.show_below(..., match_card_width=True)`** — width matching measured the halo: `exact_width_match` equals the *outer* widget (card + shadow margins) to the anchor, so the white card always read narrower. The opt-in flag passes the margins back in, matching the opaque card to the anchor instead. Default behavior unchanged. Tests: `tests/test_simple_options_flyout_width.py` (+2: card-match, outer default).

- **`OverlayScrollArea` horizontal overlay bar + working thumb drags** — the area now owns a floating horizontal `MinimalistScrollBar` mirroring the vertical one (own visibility, bottom-anchored positioning, shared auto-hide policy, viewport-margin reserve per axis), plus a `widget_resizable=False` opt-out for fixed-size content. Also fixed: dragging either floating thumb previously set only the thumb's own value and never moved content (measured live: custom 152 vs native 0) — `custom→native` propagation is now wired both axes with a `_syncing_scroll` guard, so no feedback loop. Tests: new `tests/test_overlay_scrollbars_horizontal.py` (6: h hidden-when-fits, h bottom-anchored on overflow, h/v thumb drags drive native — all fail pre-fix — resizable opt-out, h auto-hide cycle); full suite green, mypy clean.

- **mypy 2.x strictness: typed atomic/combobox set, no behavior change** — declared the post-hoc `inspect_spec`/`widget_descriptor` class attributes (`ClassVar`) on all 13 atomic/combobox widgets, annotated `SpinBox` int state (float widening in `DoubleSpinBox` kept behind narrow `ignore[assignment]`), gave the inspector `items` lambdas named `Any`-typed helpers, and tightened `_overlay` slot/pool boundaries (`cast`, `QWidget | None` parent, `QWidget`-typed bind callback). No runtime behavior change; `mypy` over `ui/widgets/atomic/` + the three combobox modules reports 0 errors.

- **mypy 2.x strictness: typed managers/inspector/windows/buttons set, no behavior change** — `NavigationSection` protocol narrowed `QObject`→`QWidget` (every implementation and call site already uses widgets), missing annotations added (`_auto_rows`, `states`, `set_regions`, `WindowChrome` post-install attrs, `Button` spec `ClassVar`s, `CodeSectionEditor` legacy originals), `None`-narrowing via direct attribute checks and `isinstance` guards, `cast` for known-4-tuples, and narrow `type: ignore[<code>]` for genuine PySide6-stubs gaps (`shiboken6.isValid`, `Qt.Edge.value`, `setFocusProxy(None)`). One intended-behavior restoration: the Label inspector `text` getter was a 0-arg lambda that always raised `TypeError` (silently swallowed — the field never appeared); it now takes the widget like every sibling getter. Tests: area suites for managers/inspector/windows/buttons green, full suite green, `mypy` over the owned paths reports 0 errors.

- **Timeline Ctrl+wheel zoom is cursor-anchored and coalesced (Z1+Z2+Z3)** — `pps = zoom * base_pps` is now the documented single zoom scalar (`viewport.get_base_pixels_per_second` / `pixels_per_second_for_zoom`); the wheel step keeps the time under the cursor fixed (`scroll = cursor_time * new_pps + LEFT_GUTTER - cursor_viewport_x` via `viewport.cursor_time_at_x` / `anchor_scroll_for_zoom`, replacing the playhead-centered jump); per-tick factor `1.15` → `1.25` (`viewport.WHEEL_ZOOM_FACTOR`, single site). Ticks accumulate inside one frame window and flush once (`_flush_wheel_zoom` → single `_commitState`, source `"wheelZoom"` for a lone tick / `"wheelZoomCoalesced"` for a coalesced window) with the scrollbar set synchronously — no `singleShot(0)` roundtrip. No-change ticks at min/max stay silent. `zoomChanged` / `viewportChanged` / `viewportChangedState` contract, `fit_view` semantics, and public signatures are unchanged (wheel path never sets `_needs_fit_view`).

- **`ColorSettingsButton` uses `bind_auto_preview`** — `bind_flyout(..., side="above")` → `bind_auto_preview(..., side="above")` (with fallback). Hover/focus preview + Enter interactive + Esc/focusOut wiring now via `_AutoPreviewController` event filter, not per-anchor `enterEvent/leaveEvent/focusIn/keyPress/focusOut` duplication. Business signals (`elementHovered`, underline colors) kept.

- **Debug streams unified on env-gated helpers** (host `LOGGING.md` unique-prefix convention) — every subsystem stream is now a call-time `_xxx_debug_enabled()` / `_xxx_debug()` pair over `core.debug_flags` (permissive: any non-empty except `0/false/no/off`), off by default even under host `--debug`, existing `[prefix]` tags unchanged. New canonical `SLI_*` vars with legacy aliases: `SLI_NAV_DEBUG` (`UI_NAV_DEBUG`, shared with host router), `SLI_FLYOUT_DEBUG` (`IMGSLI_FLYOUT_DEBUG`, `FLYOUT_DEBUG`), `SLI_TIMELINE_DEBUG` (`IMGSLI_TIMELINE_DEBUG`, `IMGSLI_VIDEO_EDITOR_DEBUG`), `SLI_SCROLLBAR_DEBUG` (`IMGSLI_SCROLLBAR_DEBUG`), `SLI_DND_DEBUG` (`IMGSLI_DND_DEBUG`, `IMGSLI_IMAGE_COMPARE_DEBUG`, `IMGSLI_IC_DEBUG`); unchanged singles `SLI_UI_NAVLIST_DEBUG`, `SLI_UI_COLORS_DEBUG`, `SLI_RESIZE_DEBUG`. New shared helpers: `core/debug_flags.py`, `base_flyout/debug.py`, `timeline_widget/debug.py`.

- **No more host-app leaks in the toolkit** — `logging.getLogger("ImproveImgSLI...")` and import/call-time `logger.setLevel` mutations removed from all unified streams (timeline, flyout, DnD overlay, scrollbar, resize); `SLI_TOOLKIT_DEBUG` / `debug_env_var` handling in `core/logging.py` is now permissive like the rest (was strict `=="1"`).

- **Debug-stream follow-up: inspector / textview / marquee / tab-strip / context-menu gated** — the remaining ungated clusters converted to the same call-time `_xxx_debug_enabled()` / `_xxx_debug()` recipe (off by default even under host `--debug`): new `SLI_INSPECTOR_DEBUG` (`[inspector]`, `ui/inspector/tree.py` hover/cursor/gap traces), `SLI_MARQUEE_DEBUG` (`[marquee]`, marquee-band gesture — also deletes the `ImproveImgSLI.flyout` host-tree logger leak), `SLI_TABSTRIP_DEBUG` (`[TAB-BAR]` key trace kept, now gated), `SLI_CTX_MENU_DEBUG` (`[ctx-menu]` key traces, were fully ungated `logger.debug`); `SLI_TEXTVIEW_DEBUG` migrated from strict `== "1"` to permissive `any_flag` with `IMGSLI_TRACE` kept as legacy alias, new `[textview]` prefix, repaint/`_sync_height` warnings now stream-gated (none kept ungated); `ui/managers/realign.py` `[nav]` lines moved from raw `isEnabledFor(DEBUG)` gates onto the existing `SLI_NAV_DEBUG` stream. Stream table in `docs/dev/LOGGING.md` updated.

- **Progress-only toast updates are cheap** — `update_toast(..., content=None)` with `actions=None` skips the text/layout/repolish pass and only moves the progress bar (`+update()`); `_set_progress` skips the surface repolish when progress visibility is unchanged; the update path no longer forces `show()`/`raise_()` when already visible and keeps only the scheduled reposition (no synchronous `_position_toasts` per tick).

- **`RadioButton` / `CheckBox` rebased onto `Button`** — were standalone
  `QRadioButton` / `QCheckBox` subclasses with hand-rolled hover animation
  and no keyboard-focus ring; now `Button` subclasses painting the same
  indicator/checkmark geometry through a custom `Layer`, so they pick up
  `FocusLayer`'s ring like every other toolkit control. Two-state only
  (`CheckBox` drops the unused `Qt.CheckState.PartiallyChecked`
  indeterminate state — nothing used it). `isChecked()` / `setChecked()` /
  `toggled` stay API-compatible.

- **`RadioButtonGroup` added** (`sli_ui_toolkit.widgets`) — `Button` has no
  native exclusive-group concept (unlike `QAbstractButton` + `QButtonGroup`,
  which `QRadioButton` got for free, including *implicit* exclusivity for
  radios sharing one parent widget with no `QButtonGroup` at all). Host apps
  using `QButtonGroup` with `RadioButton` must switch to
  `RadioButtonGroup()` — plain Python object, `addButton()` only, no `QObject`
   parent needed.

- **`NavigationManager._WidgetNavigationSection.owns()`** — removed parent-chain
  fallback that incorrectly claimed overlay widgets (flyouts, popups) parented
  inside a section's widget tree. Flyouts now register their own sections.

- **`_FlyoutNavigationSection.navigate()`** — creates synthetic `QKeyEvent`
  and delivers it directly to the flyout's `keyPressEvent()`, bypassing
  `WA_ShowWithoutActivating` which prevents normal Qt keyboard routing.
  All handled keys (arrows, Enter, Escape) are consumed.

- **`NavigationManager.eventFilter()`** — expanded to intercept non-arrow
  keys (Enter, Escape) via `extra_keys` on registered sections. Only
  consumed if a section's `navigate()` returns `True`.

- **`BaseFlyout._grab_focus()`** — no more `QTimer.singleShot`. Weakens
  ancestors, stores them on `self._weakened_focus_ancestors`, restores
  in `_restore_focus_policies()` called from `_finish_hide()`. Focuses
  first leaf StrongFocus child using `MouseFocusReason`.

- **`BaseFlyout.show()`** — saves `_previous_focus_widget` BEFORE
  `_register_nav_section()` to correctly capture the trigger widget.

- **`BaseFlyout.hide()`** — restores focus BEFORE fade animation starts
  to avoid intermediate focus jump to CsdMenuTrigger.

- **`ContextMenu` focus policy** — changed from `NoFocus` to `StrongFocus`
  so the focus ring renders and keyboard events reach `keyPressEvent`.

- **`_AdaptiveTabBar` focus policy** — changed from `NoFocus` (QWidget
  default) to `StrongFocus` so the tab bar participates in Tab/Backtab
  traversal and can receive keyboard focus for arrow-key navigation.

- **Pipe tables in document/markdown mode** — `parse_help_blocks` now
  parses GFM-style pipe tables (``| a | b |`` rows, optional bold header
  when the next line is a `---` separator, `\|` escapes, short rows padded)
  into `TableBlock`; the table layout was generalized from two columns to
  N columns with an optional header row (header cells bold, divider under
  the header). Tables render as bordered grids with per-column dividers —
  the same surface the app's Image Properties dialog uses. `TableBlock` is
  now exported from `sli_ui_toolkit.ui.widgets.composite.help_document`.

- **`IconListWidget` in-place search filtering** — `set_search_text(query)` /
  `set_no_results_text(label)` / `IconListItem.search_texts`: rows stay built,
  filtering toggles visibility via a ComboBox-style visible-index pool (no
  per-keystroke widget rebuilds); matching reuses the ComboBox
  `match_score` fuzzy scorer over pre-normalized texts. `count()`/`item()`/
  `row_button()`/`setCurrentRow()` operate on visible rows while filtered.

- **`SidebarDialogShell(resizable_sidebar=True)`** — draggable sidebar |
  content splitter (`.splitter`); the configured `sidebar_width` becomes the
  sidebar minimum.

- **`SidebarDialogShell(sidebar_header=…)`** — optional widget (e.g. a search
  field) pinned above the nav list; the sidebar column tracks the configured
  width and stays visible when the nav list is collapsed. Used by the app's
  Settings and Help in-dialog search.

- **`TextView`** (`ui/widgets/composite/text_view/`) — unified painted text
  rendering + editing composite (no stock Qt text widgets). Two modes on the
  same painted surface:
  - **Code mode** — monospace lines with Python syntax spans
    (`python_line_spans` / `python_span_colors`: keywords use the `accent`
    token, comments/strings/numbers/decorators/`def`-names themed) and a
    full painted editor: caret, anchor/focus selection (double-click word /
    triple-click line, drag extension with 4px threshold), undo stack,
    clipboard, Tab → 4 spaces. API: `set_text`/`text`,
    `enter_edit_mode`/`exit_edit_mode`/`editor`/`is_editing`,
    `changed` signal.
  - **Document mode** — controlled markdown subset (headings, bold/italic,
    inline code, links, lists, images, figure fences) laid out with the
    help-document engine (`QTextLayout` wrapping, tables): `set_markdown`,
    `plain_text`, `is_document`; offset-based selection (drag, Ctrl+A/C);
    `linkActivated(href)` / `imageActivated(path)` signals, the help image
    lightbox opens on image click.
  Exported from `sli_ui_toolkit.widgets` (plus `TextCanvas`,
  `TextSelection`, `python_line_spans`, `python_span_colors` and the
  markdown block API). See `docs/user/TEXT_VIEW_API.md` and
  `docs/dev/TEXT_VIEW_PLAN.md`.

- **UI inspector** (`ui/inspector/`) — DevTools-style widget inspection:
  widgets self-describe via co-located `inspect_spec` class attributes
  (config auto-derived from `__init__`, curated state with labels, token
  families, Button regions/layers); `inspect_widget()` (spec → duck-typed
  registry → generic fallback); live theme-token capture through the
  `get_color`/`try_get_color` funnel; QSS candidate matching + dead-selector
  analysis; `InspectorWindow` — tabbed panes (TopTabHost, closable via
  `CloseButtonPolicy.ALL`), sidebar sections that auto-hide when empty
  (Object/Config/State/Regions/Layers/Theme/QSS/Layout/Constructor/Code),
  collapsible Layout/Constructor trees with hover highlighting, QSS
  candidates with source + `[matched]`/`[dead]` markers, the `Code` section
  on `TextView` (edit/revert/save of the widget's source file), per-region
  overlay, selection controller. See `docs/dev/FAMILIES.md`.

- `DoubleSpinBox` — float-valued `SpinBox` variant (`single_step`, `decimals`,
  step-grid snapping, `scaled_px`-aware geometry), exported from
  `sli_ui_toolkit.widgets`.

- `UiScale` — process-wide interface scale factor (independent of the OS/Qt
  display factor). `factor()` / `set_factor(value)` (clamped to 0.5–2.5),
  `scaled_px(design)`, `scale_changed(float)`; exported from
  `sli_ui_toolkit.managers` plus the module-level `scaled_px(...)` helper.
  `configure_toolkit(ui_scale_factor=...)` sets it process-wide.

- Fonts now scale: `UiFont.base_font()` / `resolve()` multiply the inherited
  application-font size and design `pixel_size`/`point_size` by the factor;
  `UiFont.apply()` keeps subscribed widgets in sync with `scale_changed` too.

- Icon/corner tokens scale: `read_widget_style()` and `icon_size_qsize()`
  return rendered px (design px × factor); `normalized_icon_pixmap()` cache
  key includes the factor.

- Widget geometry scales live: `CheckBox`, `Switch`, `Slider`, `SpinBox`,
  `CustomLineEdit`, `ComboBox`, `Button` (fixed sizes + `sizeHint`), and
  `CustomTitleBar` read constants through `scaled_px()` and re-flow on
  `scale_changed` (`updateGeometry()` + `update()`, `ThemedWidget` idiom).

- UI scaling is now wired into roughly 80% of the toolkit (widget geometry,
  fonts, icons, margins/spacing through `scaled_px()`, flyout/panel sizes).
  The remaining widgets and painter paths are still being migrated — some
  surfaces may not fully re-flow on a live `UiScale` change yet.

- `TimelineWidget` lane labels scale: the left-gutter track titles and
  channel labels now resolve their painter font through `ui_font()` (like
  the group headers and the ruler already did), so the lane names grow with
  the UI scale instead of staying at the design size. The ruler pass also
  restores the painter font afterwards, so the already scale-resolved ruler
  font no longer leaks into the sticky-gutter label pass (which would have
  multiplied the factor a second time).

- `ProcessConsoleWidget` text scales: the console's monospace font (system
  `FixedFont`) is re-derived with the UiScale factor applied — family kept,
  size multiplied — and re-applied on `scale_changed`, so the log output
  and the command input grow with the interface like every other label.

- Context menus scale: row/separator/section-title heights, icon size,
  paddings, the check gutter and the trailing shortcut/arrow widths are
  now derived through `scaled_px()` (previously only the row text went
  through `ui_font()`, so at UI scale > 1.0 the menu width lagged the
  text and the fixed 32px row height clipped the scaled labels; the
  section-title `sizeHint` also re-pinned its font to unscaled 11px,
  under-sizing the whole menu). The row content layer also paints with
  `rebase_family()` instead of `paint_font()` — the row font is already
  scale-resolved (set by the menu's `_relayout_widths`), and `paint_font()`
  would multiply the UiScale factor a second time, painting labels
  ~factor² large and pushing them out of the row (the same
  size-preserving pattern `SimpleOptionsFlyout` rows use).

- Help-document fallback alt text (missing/malformed image) is now painted
  with `setFont(ui_font(...))` — plain `drawText` used the raw painter
  (design-sized) font, so placeholder labels stayed small at UI scale > 1.0.

- New static scan test (`tests/test_text_paint_scan.py`): every function in
  the toolkit that calls `drawText` must either call `setFont()` itself,
  reference a scale-resolving helper (`ui_font`/`paint_font`/`rebase_family`/
  `rebase_font`/`apply_ui_font`), or carry a documented allowance for
  painting an already scale-resolved inherited font. It also rejects
  `paint_font()`/`rebase_font()` inside text paint functions without an
  explicit allowance (those multiply the factor, so they are only safe on
  design-sized widget fonts). Allowlists are cross-checked against the live
  source so they cannot rot. Catches both the unscaled-text and the
  double-scaled-text failure classes in any widget, present or future.

- Fade show/hide on `BaseFlyout` now hides the live container for the
  duration of the fade. `paintEvent` composites the pre-rendered `grab()`
  snapshot at the animated opacity, but Qt kept painting the container (all
  content widgets) on top at *full* opacity — the panel and shadow faded
  while the content popped in binarily. The container's own hidden-mark
  (not `isVisible()`, which is parent-dependent and would skip the sync on
  the very first show) is driven by `_fade_opacity`, and `_capture_fade_cache`
  un-hides it before `grab()` so a re-show after a fade-out snapshots the
  content too.

- `toggle_submenu` re-runs `_relayout_widths()` on the freshly created
  submenu just before showing it (same as `popup_at`/`show_aligned` do for
  the top menu). In some hosts the constructor's `set_entries` ->
  `_relayout_widths` pass left the new rows on the inherited design-sized
  window font — live in Improve-ImgSLI: the tab-strip context menu's "New
  Tab" submenu rendered at the unscaled 12pt while the parent menu rows
  were at 24pt. The second pass reliably pins the scale-resolved UI font
  on every row before the first paint.

- Context-menu submenu indicator is now a painted chevron polygon instead
  of the "›" text glyph: the single-arrow character is extremely narrow
  (≈4px wide at 12pt — half the width of ">"), so it read as a tiny dot at
  any UI scale and looked like it never scaled. The polygon is derived from
  `scaled_px()` and stays visually comparable to the row text.

- The help-document layout engine moved into `text_view/` as the single
  home: `blocks.py` → `text_view/markdown.py`, plus `text_index.py`,
  `structure.py` and `layout/` (builder, text_layout, paint, hit_test,
  coords, segment_map, types, constants) relocated; `help_document/` keeps
  its chrome (`canvas.py`, `view.py`, `image_lightbox.py`) and re-exports
  the same public API unchanged.

- The UI inspector's Code section now uses the public `TextView` (the
  private `_CodeView`/`_CodeCanvas` and `inspector/python_highlight.py`
  are gone).

- `TopTabBar`/`TopTabHost` gained close buttons (`close_policy` /
  `CloseButtonPolicy`, default `NONE`): an embedded close button per tab
  (painted X, tab-state slot background, hover forwarded to the bar,
  `tabCloseRequested` signal). The bar's minimum no longer forces the host
  wider than the content (`minimumSizeHint` no longer equals `sizeHint`).

- `HelpImageLightbox.eventFilter` is defensive against teardown events (a
  partially-constructed lightbox no longer raises inside the event loop).

- Grouped button fills: a `group=` whose members are all plain rects now paints
  ONE united fill (first member paints the group rect, siblings paint nothing)
  instead of per-region abutting fills with a hairline overlap. The old
  approach left an antialiased seam at the split boundary (and overlap nudges
  double-tinted it). Ripple is unaffected (it already clipped to the united
  group rect). Groups with any `corner_radii`/`path_fn` member keep the
  per-region fill behavior.

- `BaseFlyout.show_aligned(..., animation="fade")` and
  `"slide-fade"` — fade-in (opacity 0 → 1, with the existing slide for
  `"slide-fade"`). Fade is implemented without a `QGraphicsEffect`: a one-shot
  `grab()` snapshot taken outside `paintEvent` is composited with the
  animation's opacity in `paintEvent` (a graphics effect on the shell would
  conflict with the container's `RoundedClipEffect` and the shell's
  `QPainter(self)` paintEvent on composited windows; `windowOpacity()` does not
  apply to in-window child widgets).
  `hide()` mirrors the show: a flyout shown with `"fade"`/`"slide-fade"`
  fades out on close (new `FlyoutTimingConfig.flyout_fade_out_duration_ms`,
  default 150 ms) instead of vanishing instantly; `"none"`/`"slide"` shows
  still hide instantly, and `reposition()` does not reset the close
  animation. Docs updated in `FLYOUT_SYSTEM.md` / `CONFIGURATION.md`; tests
  in `tests/test_flyout_fade.py`.

- `FlyoutTimingConfig.default_flyout_animation` — process-wide default for
  `show_aligned(..., animation=...)` when the caller omits it (`"none"` unless
  configured). A host sets `configure_toolkit(timings=FlyoutTimingConfig(
  default_flyout_animation="slide-fade"))` to fade every default flyout app-wide
  from one config value; explicit per-call `animation=` always wins.

- `SimpleOptionsFlyout(parent_widget, animation=...)`, `IconActionFlyout(...,
  animation=...)`, `IndexedToggleFlyout(..., animation=...)` — per-instance
  show-animation override for the composite flyouts (takes precedence over the
  process-wide `default_flyout_animation`, which they now also respect).
  `SimpleOptionsFlyout.show_below`/`show_above` resolve the same mode as
  `show_aligned` (fade / slide / slide-fade / none) instead of always sliding,
  so a global `"fade"` default makes those dropdowns fade in place.

- `popup_context_menu_for_anchor(..., animation=None)` and
  `TitleBarMenuStrip`'s File/Help menus now resolve their show animation the
  same way (explicit value → global `default_flyout_animation` → historical
  `"slide"`), so an app-wide `"fade"` also fades title-bar / anchor context
  menus instead of always sliding.

- `ContextMenu.popup_at(global_pos, *, animation=None)` — cursor-positioned
  context menus (canvas right-click, popup surface) now also resolve the
  global animation default: with a fade-bearing mode they fade in at the
  cursor and fade out on hide, and `aboutToHide`/`deleteLater` fire only
  after the fade-out actually hides the menu.

- Consolidated `CustomLineEdit`'s click-outside-clears-focus behavior onto
  one shared `QApplication` event filter instead of one filter per
  `CustomLineEdit` instance (`ui/widgets/helpers/editable_text.py`) —
  same one-filter-many-widgets shape `HoverCoordinator` already uses for
  hover. Pilot fix for item #9 in `docs/dev/API_CONSISTENCY_AUDIT.md`
  (app-level `installEventFilter` calls scattered one-per-concern across
  9 subsystems); the transient ones (`MarqueeBandGesture`, `ComboBox`
  outside-click) were deliberately left alone this pass — higher risk to
  merge, lower payoff, see the doc for why.

- `tests/test_editable_text_outside_click.py` — regression guard for the
  fix above: asserts every `CustomLineEdit` registers into the same
  `_OUTSIDE_CLICK` coordinator singleton, that creating 5 instances calls
  `QApplication.installEventFilter` for the coordinator exactly once (not
  once per widget — the literal bug being fixed), and an end-to-end
  `qtbot` check that click-outside-clears-focus / click-inside-keeps-it
  still behaves correctly through the shared filter.

- `TimelineWidget(..., accent_color=, canvas_bg=, track_bg=, grid_color=,
  text_color=)` + matching `set_*` runtime setters, and
  `CustomTitleBar(..., bg_color=, text_color=)` + `set_background_color`/
  `set_title_color` — both composites previously had zero per-instance
  color-override path (100% `ThemeManager`-token-driven), unlike
  `CalendarWidget`/`BaseFlyout`/`Label`/`Button`, which all follow the same
  constructor-kwarg-plus-setter shape. See item #8 in
  `docs/dev/API_CONSISTENCY_AUDIT.md` for the full before/after and why
  `LogConsoleWidget`/`MinimalistScrollBar`/`ToastManager.spacing`/
  `DragDropOverlay`'s hardcoded `close_on_*` were left alone this pass.

- `docs/dev/API_CONSISTENCY_AUDIT.md` — review of 7 public-API consistency
  issues found while writing the per-widget docs, with a done/proposed/
  no-action status per item. Linked from `docs/dev/README.md` and
  `docs/dev/ROADMAP.md`. Includes a follow-up finding: a stock `mypy` run
  against the newly-`py.typed`-marked package (see below) found 562 errors
  across 66/202 files — mostly internal `ui/` Optional-attribute noise, but
  23 in the public `i18n.py` (`TranslationManager` attribute typing). Those
  562 errors are now fixed (0 remaining across all 201 source files), and
  `mypy` runs in CI on every push/PR (`.github/workflows/ci.yml`) so the
  count can't silently regress. `mypy`, `PySide6-stubs`, and `types-Markdown`
  are new `dev` extras; run `mypy src/sli_ui_toolkit` locally to reproduce
  the CI check. Remaining PySide6-stubs gaps (`shiboken6.isValid`, `QRhi*`
  fields/overloads — the stub package lags current PySide6 releases) are
  suppressed with narrowly-scoped `# type: ignore[<code>]` comments rather
  than broad ignores.

- `sli_ui_toolkit.config.reset_toolkit_config()` — resets every
  `configure_toolkit`-settable value (timings, overlay resolver, rating
  gesture factory, drag-drop service getter, context menu surface, ripple
  duration, click deferral, underline fade) back to library defaults in one
  call. Exported from the top-level `sli_ui_toolkit` package. Intended for
  test isolation, since `configure_toolkit` state is process-wide;
  `tests/conftest.py` now calls it in an autouse fixture around every test
  instead of the previous ad hoc, partial per-file save/restore.

- `tests/test_config_callback_errors.py` — asserts the new `config.py`
  logging (below) actually fires with `exc_info` on each of the three
  failure paths, and stays silent when the host callback succeeds.

- `sli_ui_toolkit.widgets.RatingListItem` / `.EditableListItem` — both
  existed and were used internally but were never added to the public
  `sli_ui_toolkit.widgets` surface or documented (the catalog even had
  `RatingListItem` under the wrong name, `RatingItem`). Old import paths
  (`sli_ui_toolkit.ui.widgets.list_items.*`) still work.

- `docs/user/CONFIGURATION.md` — single reference for every process-wide
  setup hook (icons, theme, i18n, logging, tooltips, `configure_toolkit`
  timings/feedback), with a full startup sequence mirroring `demo/main.py`,
  per-hook defaults, and what happens if a hook is skipped. Linked from
  `README.md`, `docs/README.md`, `docs/user/README.md`, and
  `API_CATALOG.md`'s Configuration Hooks table. Previously this was spread
  thin across a few bullet points with no parameter-level detail.

- `src/sli_ui_toolkit/py.typed` (PEP 561 marker) so type checkers in host
  apps trust the toolkit's inline annotations instead of treating it as
  untyped.

- README badges (PyPI version, CI status, license).

- Nine new per-widget-family doc pages under `docs/user/`, each with real
  constructor signatures (verified against source via
  `inspect.signature`), defaults, and runtime setters — previously most of
  this content was either a bare one-line table row in `API_CATALOG.md` or
  missing entirely: `LABELS_API.md`, `CONTEXT_MENU_API.md` (incl. the
  `ContextMenuAction.defer_trigger` entry below), `INPUTS_API.md`
  (`CheckBox`, `RadioButton`, `Slider`, `SpinBox`, `Switch`,
  `MinimalistScrollBar`, `OverlayScrollArea`, `LoadingSpinner`,
  `CustomGroupWidget`/`Builder`, plus the existing text-input docs moved
  here), `TABS_API.md`, `DIALOGS_API.md` (`SidebarDialogShell`,
  `ScrollableDialogPage`, `IconListWidget`, `MarkdownHelpDialog`,
  `HelpDocumentView`), `FEEDBACK_API.md` (`LogConsoleWidget`,
  `ProcessConsoleWidget`, `ToastManager`), `CHARTS_API.md`
  (`SunburstChartWidget`, `CalendarWidget`, `TimelineWidget`),
  `OVERLAYS_API.md`, and `LIST_ITEMS_API.md` (`RatingListItem`). Also
  documented previously-undocumented `Button` underline params
  (`underline_tongue_reach`, `underline_ring`) in `API_CATALOG.md`.
  `API_CATALOG.md` itself (1016 → ~540 lines) is now an index: one table +
  a link per group, matching the existing `BUTTON_API.md`/
  `FLYOUT_SYSTEM.md` pattern instead of duplicating everything inline.
  Linked from `README.md`, `docs/README.md`, and `docs/user/README.md`.

- `ContextMenuAction.defer_trigger: bool = False` — the context-menu
  equivalent of `Button(defer_click=DEFER_CLICK_AWAIT_RIPPLE)`. A row click
  normally hides the whole menu and invokes `on_triggered` synchronously,
  which for a row whose action opens a modal (`.exec()`) dialog means the
  row (and its own click ripple) is destroyed by the menu closing before
  the ripple gets to play at all -- worse than the plain-Button case, since
  there the button itself at least stays on screen. `defer_trigger=True`
  waits one ripple duration (`get_ripple_duration_ms()`) with the menu
  still open before hiding + firing. Found via ImgSLI's Help menu "Find
  Action…" row, which opens a modal command-palette dialog.

- `show_aligned(..., offset=N)`: any `N < SHADOW_RADIUS` (default 8) was
  already silently floored to `SHADOW_RADIUS` (needed so the drop-shadow
  halo never visually overlaps the anchor) -- but with zero signal that it
  happened, so e.g. `offset=2` and `offset=4` render pixel-identical (both
  floored to 8) and tuning within that range looks like the parameter does
  nothing. `_compute_aligned_top_left` now logs at DEBUG
  (`sli_ui_toolkit.ui.widgets.composite.base_flyout`) whenever the floor
  actually changes the requested value, naming the flooring
  `shadow_radius` and the `anchor_point`/`flyout_point` involved. No
  behavior change -- pass `offset >= SHADOW_RADIUS` for the exact pixel gap
  requested, same as before, just diagnosable now instead of a silent
  no-op. Found via ImgSLI's `ModePicker`/color-options flyouts, where
  offset went 2 -> 4 -> 10 with no visible difference between the first two.

- `FlyoutManager._close_flyouts_with_moved_anchors` now calls
  `flyout.reposition()` itself for `pinned=True` flyouts whose anchor moved
  or resized, instead of only skipping the auto-close (leaving repositioning
  entirely up to the host's own resize/move handler, per `reposition()`'s
  docstring). Hosts that already call `reposition()` themselves
  (`InfoHUD`/`ZoomIndicator`) just get a harmless extra no-op call. Found
  via ImgSLI's `MagnifierSettingsFlyout` (app-side code, not this library)
  — freshly switched to `pinned=True` to opt out of `_dismiss_passive()`
  closing it on any outside click, but with no resize-handler wiring of its
  own, so without this it would sit at a stale position instead of tracking
  its anchor during a window resize while open. Gated on the same
  snapshot-rect comparison the existing non-pinned auto-close branch already
  uses (and refreshes the snapshot after repositioning) -- the triggering
  event filter is installed app-wide, so an ungated call would re-run a
  pinned flyout's full positioning logic on *every* Move/Resize/etc.
  anywhere in the app, not just when its own anchor actually moved. Hosts
  with positioning beyond a plain `show_aligned()` call (e.g. an extra
  `move()` afterwards) should override `reposition()` to redo that too --
  see `MagnifierSettingsFlyout.reposition()` for the pattern.

- `IconListWidget` rows are now built entirely on the public `Button` API
  (`variant="sidebar_nav"`) instead of the bespoke `_NavRowButton`/
  `_NavRowContent` painter pair. Icon/text layout, ripple, and checked-state
  painting come from `Button`'s own content/variant pipeline instead of
  being hand-drawn; no behavior change for existing `set_items`/`add_item`
  callers. This also unlocked `button_factory` (see "Added") since rows are
  now ordinary `Button` instances the widget composes rather than a private
  subclass it paints itself.

- `IconListWidget` checked-row background now reads
  `list_item.background.selected` from the theme palette first, falling
  back to `accent` and then `list_item.background.hover` (the previous
  behavior, unchanged for palettes that don't define the new key). Lets a
  host palette give the checked row a background other than a solid accent
  fill — e.g. so an accent-tinted icon (see below) stays legible against it —
  without any widget-level change.

- `IconListWidget` checked-row icon color now reads `list_item.icon.selected`
  from the theme palette first, falling back to `HighlightedText` (white) as
  before. The checked icon's pixmap is now actually tinted to that resolved
  color via `QPainter` (`CompositionMode_SourceIn`) rather than being
  RGB-inverted — the previous default `selected_icon_mode="invert"` flipped
  each icon's own channel values, which is only coincidentally close to
  "white" for near-black monochrome glyphs and produces arbitrary,
  unthemed hues for anything else. The per-pixel Python loop this replaced
  is also gone; tinting is now one composited fill.

- `Button` underline (`show_underline`/`setUnderlineColor`/`setUnderlineThickness`):
  rewrote the paint geometry to build the band from rounded-rect `QPainterPath`
  boolean ops (`intersected`/`subtracted`) instead of stroking a fixed-size arc
  with a `QPainterPathStroker`. The old approach centered a `thickness`-wide pen
  on a tiny, fixed-radius arc at each corner, so once `thickness` exceeded that
  radius the stroke visibly overflowed past the button's own rounded corners as
  square blobs. The new geometry is bounded by the widget's own rounded rect by
  construction, so it cannot overflow at any thickness.

- `setUnderlineThickness`/`Button(underline_thickness=...)`: removed the
  previous hard cap of 3.0px (and the `RuntimeWarning` it raised past that).
  Uncapped now that the geometry rewrite makes arbitrarily large values safe.

- Underline tip alpha-fade: back to only the strip's true left/right ends
  (a small fixed-px patch, skipped once `thickness >= tongue_reach`). An
  intermediate experiment fading every zone across its own full length
  (interior color seams included) read worse in practice — messy rather than
  like a taper — and was reverted.

- Large widget families were decomposed into folders, one concern per
  module (the `buttons/` folder is the model; all old module paths stay as
  thin re-export shims, the public API is unchanged):
  - `base_flyout.py` → `ui/widgets/composite/base_flyout/`: `widget.py`
    (thin facade), pure placement math in `geometry.py`, fade machinery in
    `animation.py`, style/builder/placement/lifecycle/manager-contract
    modules.
  - `ui/windows/custom_title_bar.py` → `ui/windows/custom_title_bar/`:
    zones/balance in `zones.py`, `window_controls.py`, `drag.py`,
    `appearance.py`, thin `widget.py`.
  - `ui/inspector/view.py` → section rendering in `rendering.py`, the Code
    section in `code.py`, Layout/Constructor trees in `tree.py`, value
    formatting in `fields.py`, plus a thin `view.py` (`InspectorWindow` +
    `_InspectionPane`).
  - `ui/widgets/composite/adaptive_tab_strip/widget.py` → `widget.py`
    (thin host), `tab_bar.py` (the painted bar), `close_button.py` (close
    slot + policy + tab-background layer).
  - `ui/widgets/composite/list_panel.py` → `ui/widgets/composite/list_panel/`:
    `widget.py` (facade), `rows.py`, `drag_drop.py`, `selection.py`.
  - `ui/widgets/composite/sidebar_nav_list.py` →
    `ui/widgets/composite/sidebar_nav_list/`: `widget.py` (facade),
    `rows.py`, `icons.py`, `debug.py`.
  - `ui/widgets/composite/toast.py` → `ui/widgets/composite/toast/`:
    `progress_bar.py`, `notification.py`, `manager.py`.
  - `ui/widgets/composite/text_view/canvas.py` → the document-mode
    interaction moved to `document_mode.py`.

- The mixin splits were further decoupled into state-owning objects and
  pure functions with explicit inputs (no shared instance namespace):
  - `list_panel`: `MarqueeSelectionModel` owns the selection set and
    band-preview semantics; `drop_target_index()` / `should_hide_indicator()`
    are pure geometry/decision functions; item/position transforms are pure
    in `rows.py`. All testable without a widget.
  - `sidebar_nav_list`: icon resolution (pixmap pairs, invert/replace
    tinting, selected color) is pure in `icons.py`; the layout debug dump is
    module functions taking the widget explicitly.
  - `text_view`: `DocumentSelection` owns the document-mode selection/press/
    drag state (widget-free); the canvas only delegates and repaints.
  - `base_flyout`: `FlyoutFadeController` owns ALL fade state (snapshot
    cache, opacity, hide-fade animation, flags); the widget only references
    it and passes itself explicitly where the controller must touch it
    (grab/update/hide children). Subclasses' show paths
    (ContextMenu/SimpleOptionsFlyout) use the same controller API.
  - `custom_title_bar`: the min/max/close buttons are now a real
    self-contained child widget `WindowControlsCluster` — it owns its
    buttons, deterministic-slot geometry, scaling and window-state icon
    refresh; the bar wires signals and keeps the corner mask + flyout sweep.
  - `inspector`: the Code section is a self-contained `CodeSectionEditor`
    widget (source view, config view, Edit/Revert/Save, dirty tracking);
    the pane keeps thin compatibility properties for the old private
    attribute names.

- **`TimelineWidget` paint contract + row virtualization (Phase A)** —
  `render.paint_timeline` no longer mutates geometry: the
  `update_vertical_scrollbar` call (which did `setVisible`/`setGeometry`/
  `widget.update`) moved out of the paint path — scrollbar sync lives only
  in the resize/settle/scroll paths (`resizeEvent`,
  `_onViewportGeometryChanged`, `_on_layout_settle`, `_on_scale_changed`,
  `_on_host_scroll`); the pure desired state is queryable via the new
  `viewport.vertical_scrollbar_state()`. Damage handling is formalized:
  `event.rect()` → `start_x`/`end_x` drives the strip frame range, ruler
  ticks, lane fills (now clipped to the damage instead of full-width),
  selection fill/handles, playhead, and the sticky-gutter vertical damage
  band. Rows paint through the new cached `layout.visible_row_window()`
  slice (offsets cached per `_row_layout` identity, O(visible) paint —
  both paint passes previously iterated the whole layout) with per-row
  horizontal culling via the new `layout.row_time_x_range()` (segment
  computation skipped when a row's keyframe content sits fully outside
  the damage). `widget._hover_points` is still rebuilt per paint but is
  hit-test scratch, not geometry, and is now damage-scoped. Signals,
  slots, and all public methods are unchanged. Covered by the new
  `tests/test_timeline_paint_contract.py` (no-geometry-mutation spies,
  narrow-damage subset, window-vs-brute-force, public-surface checks).

### Fixed

- **PySide6 6.12.0 is excluded (`PySide6-Essentials>=6.6,<6.12`)**: on 6.12.0 the test tier dies with a core dump (`SIGABRT`, exit 134) after ~130 widget tests on Python 3.10 and 3.11, and the aborting test moves between runs (`test_combo_focus_reveal.py`, then `test_button_regions.py`) — memory corruption, not a single bad assertion. The same tree on 6.11.1 is green on 3.10 (`1890 passed / 4 skipped`, 78 s). The public CI matrix caught this the first time it ever ran; raise the ceiling only after the suite is green on the new minor across 3.10–3.13.

- **The timeline no longer swallows its window's `Resize` — the frozen CSD chrome on every window that hosts one.** `TimelineWidget` installs itself as an event filter on its **top-level window** (`interaction.show_event` → `install_filter_once`) only to notice fullscreen/OS resizes where its own width stays fixed; the `_layout_settle.ping()` there is a side effect of *listening*. `interaction.event_filter` returned `True` for `Resize`/`WindowStateChange`, which stops Qt's filter chain (newest-installed filter first), so any sibling filter on the same window ran never: `TitleBarGeometryFilter` (`ui/windows/csd_helpers.py`) is installed on the dialog, so `sync_csd_chrome` did not re-run and the chrome froze at the pre-resize size. Measured live on the video editor: window 1216×933 → 1620×1040 with the content relaid out (QSplitter 1604×988) while `CsdRoundedBackground` stayed [1200×917] and `CustomTitleBar` [1200×36]; Settings/Help (no timeline) resized correctly — the working-sibling diff that named this filter. The filter now pings and returns `False` for **both** targets (window and host viewport; no consumer relied on "handled" — the ping is what schedules the fit, and `SettleGate.ping` starts its timer regardless of the verdict). No public API, signal or scroll/fit behaviour change. Tests: new `tests/test_timeline_window_filter_passthrough.py` (3 — a filter installed on the window *before* the timeline's now sees its `Resize`; second order covered too; verdict `False` + gate armed for window and viewport) and `tests/test_timeline_settle_ping_passthrough.py` (2 — a real window resize still arms the gate through the filter, and the armed gate still runs the deferred `fit_view`); `tests/test_timeline_tokens.py::test_event_filter_passes_through_without_commit`. Red-before on the pre-fix tree: 4 failed / 82 passed across those three files; after: 86 passed.

- **The Settings divider no longer lands on the control groups' left border, and the content column takes part in the dialog's minimum (owner report 2026-10-28, 125 % screen).** Three separate defects in `dialog_shell.py` behind one symptom. *Scale:* the splitter handle width and the content margins were stamped once in `__init__`, so after `UiScale.set_factor(1.25)` the sidebar minimum followed (200 → 250) while the handle stayed 6 px (should be 8) and the margins (8, 8, 8, 8) (should be 10) — measured on the live Settings dialog; both now re-resolve through `scaled_px` on the `AXIS_SCALE` bus (a deliberate 0 margin/spacing stays 0 — `scaled_px` clamps to ≥1). *Line:* the divider was drawn by QStyle as a 1 **logical** px line, which at a fractional device ratio straddles two device columns and rasterizes as a blurred band against the neighbouring border. `_SidebarDialogSplitter.createHandle` now installs `_DialogSplitterHandle`, which paints the handle surface plus exactly **one device column** (`_hairline_rect`: `1/dpr` logical px, leading edge floored onto the device grid) in `dialog.border` with `surface.background` beneath, re-tinted on `theme_changed` — so the line is always crisp and keeps a visible gap on both sides of the handle (verified at DPR 1.0 / 1.25 / 1.5 / 2.0: one column, never at the handle edge, the border token's exact colour, no blend). Above 1.0 the line colour now comes from the theme token instead of the host's stock splitter styling. *Minimum:* `QScrollArea.minimumSizeHint()` is a fixed ~68×68 whatever its widget, so the right column could be squeezed under its own content (and up against the divider). `ScrollableDialogPage.minimumSizeHint()` now reports the content widget's minimum width (layout minimum or an explicitly pinned `minimumWidth`) plus the vertical scrollbar's extent, keeping the base height so vertical scrolling stays the page's job — a Settings-size column (419 px content) now reaches the shell's minimum (314 → 709 px on the probe). At factor 1.0 the metrics, the line width and the picture are unchanged for every host (Help, Export). Tests: `tests/test_dialog_shell_scale_divider.py` (10; red on the pre-change tree: `handleWidth()` stays 6 after the factor change, the handle is a stock `QSplitterHandle` with no divider painter, the page minimum is 68 against a 419-px column).

- **A title bar no longer dead-locks a window it claims to move: `startSystemMove()` returning True is a request, not proof.** Native Wayland (no press serial) and Windows accept the request and then move nothing, while `mouseMoveEvent` deliberately ignored its own motion events because "the compositor owns this drag" — so neither side moved the window: child dialogs (export, video editor, diagnostics) could not be dragged by their title bar, while X11/XWayland moved only because the manual path ran there. A claimed move is now probed on the first motion events: if the window is still at its press position after ≥2 motion events *and* ≥2 px of pointer travel, the claim is dropped, the anchor is re-pointed at the pointer (no teleport) and the existing manual `w.move(w.pos() + delta)` path takes over; a system move that really moves the window keeps ownership, so no app-level delta is added on top (no double movement). Tests: `tests/test_title_bar_drag_system_move_fallback.py` (3; red before = `inert system move is dropped` with the flag stuck set), plus the full tier 1871 passed / 4 skipped.

- **`install_scrollbar_policy()` no longer frees a widget that Qt is still iterating — this is the SIGSEGV that killed the tier under the app venv.** `QApplication.setStyle()` fans a `StyleChange` out over a **snapshot** of `QApplication.allWidgets()`, and the built-in scrollbar policy substitutes bars from inside `QStyle::polish` — `QAbstractScrollArea.setVerticalScrollBar`/`setHorizontalScrollBar` delete the previous native bar **immediately**, so a bar replaced during that fan-out stayed in Qt's snapshot as a freed `QWidget` and the loop's next `testAttribute`/`style()` was a use-after-free (`gdb`: fault in `QWidget::testAttribute_helper` with `widget->d_ptr` reading `0xa`; a probe over `allWidgets()` showed all nine widgets alive and valid *before* install, so the widget dies during the fan-out). Reproduced without pytest: one `QScrollArea` with stock bars + `app.setStyle(WidgetPolicyProxyStyle())` → exit 139, while the same tree with both bars pre-replaced → exit 0. The reported pair was a never-shown `TextScrollArea` (only its vertical bar is replaced at construction, so the stock horizontal bar was still there) left behind by `test_text_view_read_and_edit_modes`, then `install_scrollbar_policy()` in `test_install_end_to_end_and_restore` — `tests/test_scrollbar_policy.py` alone was green only because its earlier tests had already polished their areas, leaving nothing to delete. `WidgetPolicyProxyStyle.polish` now applies handlers only outside the fan-out (`_STYLE_FANOUT` brackets `install_scrollbar_policy`'s own `setStyle`); the existing post-install sweep substitutes every bar a moment later, so nothing is left native. Installing the proxy with a bare `app.setStyle(WidgetPolicyProxyStyle())` is documented as unsupported for exactly this reason. Tests: `tests/test_scrollbar_policy.py::test_install_does_not_free_bars_during_style_fanout` (red before the fix: 3/3 exit 139; green after: 3/3), the reported pair 3/3 exit 0, full tier `tests` 1859 passed / 4 skipped in 71.7 s on the app venv (PySide6 6.11.1) and the same on the system interpreter (6.11.2), and no crash under three `--randomly-seed`s.

- **The test tier prints its result line again (`N passed in Xs`) at the verbosity the gate uses.** `pyproject.toml` sets `addopts = "-q"`; a gate command that also passes `-q` (the documented form, `pytest tests -q -p no:cacheprovider -p no:randomly`) lands on verbosity −2, where pytest suppresses its final stats line — a fully green tier whose log ended at the `Docs:` line, so the run could not be cited. Not a crash and not a test defect: `-q` only from `addopts` printed `11 passed, 11 warnings in 0.12s`, adding the second `-q` printed nothing. `tests/conftest.py` now emits the same counted line (`pytest_terminal_summary`) wherever pytest stays silent, counting the reporter's own stats; runs that already print it are unchanged (no duplicate line). Verified on the full tier: `1859 passed, 4 skipped in 71.72s`.

- **Icons are rasterized at the paint device's ratio, not the application's — the ragged button icons on a 125 % screen.** `normalized_icon_pixmap` called `QIcon.pixmap(QSize)`, which uses `QGuiApplication.devicePixelRatio()`. Measured on KDE/Wayland at 125 % (2026-10-28): application **2.0**, window **1.25** — a 22 px icon came back as **44×44 @2.0** and the painter squeezed it into 27.5 device px, a **0.625 resample** that left every thin stroke ragged; the same icons were crisp at 100 % (and an A/B with the explicit ratio produced a visibly clean glyph). `normalized_icon_pixmap(..., dpr=...)` now rasterizes through `QIcon.pixmap(size, ratio)` at the caller's device ratio (the cache is keyed on it), and every paint path supplies one: `IconContent`/`IconTextContent` take the painter's ratio via the new `helpers/paint_device.py` (`painter_dpr`/`widget_dpr`), context-menu rows rasterize inside their paint pass (a row is built before it is shown on any screen, so a construction-time pixmap would carry the application ratio again), sidebar rows and the custom-title-bar app icon take the widget's ratio. New gate mode `icon-app-ratio` — detector, `docs/dev/DPR_CONTRACT.md` row, and a fixture cut from the pre-fix helper — fails `normalized_icon_pixmap(...)` without `dpr=` and a one-argument `QIcon.pixmap(size)`; the themed-icon recolour is allowlisted with its reason (it rasterizes at the icon's own native size to recolour it, and the consumer rasterizes again). Tests: `tests/test_icon_pixmap_dpr.py` (4) plus the gate and its selftest; full suite 1863 passed (the 2 timeline/flyout failures are order-dependent and also red on `main`), mypy unchanged at the 49 pre-existing stub errors.

- **Every HiDPI raster in the toolkit is now allocated in DEVICE pixels and tagged with its ratio (verified at DPR 1 / 1.25 / 2).** `QPainter` scales commands by the paint device's `devicePixelRatio` (`combinedTransform` = dpr, `worldTransform` = identity), so a raster allocated in LOGICAL px and then tagged gets a logical canvas of `size / dpr` — at DPR 2 it covers a quarter of its widget. Four sites had that shape: the `Button` marquee static snapshot (`buttons/button.py`, a 120x64 card snapshotted into a 60x32 quadrant — 1440 ink px per fast frame vs 7680 for the full frame), the marquee text strip (`helpers/marquee_text.py`, devIndep 170x10 for an intended 340x20), the icon recolour (`managers/icon_manager.py`, which *dropped* the ratio entirely so a 64x64@2x glyph painted twice as large with the art pinned to the top-left corner — now matches the `tinted_pixmap` sibling in `sidebar_nav_list/icons.py`), and `_scaled_pixmap_rect` (`buttons/content.py`, where geometry was right but the cover was a 1/dpr raster the painter upscaled — it now takes the painter's ratio and caches per ratio). Each fix is the same arithmetic: allocate `round(logical * dpr)`, `setDevicePixelRatio(dpr)`, keep painting in logical px. The rounded CSD mask (`windows/rounded_body.py`) was **measured correct** — it already allocates at `round(logical * dpr)`, tags the ratio and lets Qt scale the path, so its corners step per physical pixel (radius 12 at DPR 2 spans 24 device rows); its docstring now states that, plus the fact that the `QRegion` fallback can only step per logical pixel. Tests: `tests/test_dpr_rasters.py` (18 — a red-on-base guard per site: `deviceIndependentSize()` must equal the intended logical rect, the snapshot ink must match the full frame, the strip glyphs must match a direct `drawText` at the same phase, the mask arc must span `radius * dpr` device rows), and `tests/test_paint_cache.py` now renders into a device-resolution target instead of a logical one (the old harness compared a device-res snapshot against a 1x render, so parity could only fail at DPR > 1; 71 passed at 1 / 1.25 / 2, previously 7 failed at DPR 2).

- **A button no longer recomputes its region rects when its geometry did not change.** `Button.resizeEvent` retired the static paint snapshot and rebuilt every region rect/path unconditionally, so a host that re-applies its layout at the same size paid the full pass per re-apply — measured in the app as ~251 ms of GUI block per session-mode sync (`ui/main_window/workspace.py::sync_session_mode` toggles a button). The pass is now memoized on the inputs `ButtonController.recompute_rects` actually reads (`_region_rects_cache_key()`: widget size, density, variant, corner radius/radii, icon size, split/divider, plus a version bumped whenever the region list is rebuilt — per-region weights and `rect_fn`/`path_fn` closures cannot be compared by value); `_recompute_region_rects()` reports whether it ran, and `resizeEvent` retires the snapshot only then. A density/variant/corner-radius/icon-size change still reaches the next pass (each term is in the key) and `set_regions`/`set_spec` always invalidate. Measured: 2000 same-size resize events on a 3-region button 43.9 ms → 12.8 ms; the rects after a real resize stay identical to a from-scratch controller pass. Tests: `tests/test_button_region_recompute.py` (8 — a same-size resize and 100 no-op resizes recompute zero times, red on the previous tree at 100/100; a real resize recomputes exactly once and round-trips to identical rects; a rebuilt region list and a density/variant/corner-radius/icon-size change still recompute).

- **A compressed tab's label fade lands in the tab's own fill, not the window background (owner report 2026-10-23: a white block on the light-theme strip).** The fade that softens a clipped label always ended in `surface.background`, which is correct only for the selected tab; on an unselected tab (sitting on the `surface.list` strip) it painted an opaque white patch — read as a highlight instead of a fade, and compression made it appear on every tab. The fade target now comes from one mapping (`_tab_fill_color`: selected → background, hovered → hover, otherwise → strip), shared with the close-slot background so the two can never diverge, and the gradient starts from that same colour at alpha 0 instead of transparent black (which left a grey smear mid-fade). Tests: `tests/test_adaptive_tab_strip.py::test_label_fade_lands_in_the_tab_fill_not_the_window_background` renders the painter path with a controlled palette and samples the fade end (red on the previous tree: `#e5e5e5` on a `#303030` strip).

- **The tab strip compresses before it scrolls, gains side arrows, and the wheel never switches tabs (owner report 2026-10-23).** `AdaptiveTabStrip` jumped from full-width tabs straight to a clipped scrolling row: `_AdaptiveTabBar` laid every tab out at its natural width, so any overflow hid labels behind the edge while the tabs stayed full size; there was no non-pointer way to scroll; and an ignored wheel propagated to the host. `_relayout` now runs three regimes — natural widths, then proportional compression down to `_min_tab_width` (a couple of glyphs of text beside the close slot), and only then scrolling — with the row filling the bar exactly in the compressed regime. Scroll mode reserves side gutters for painter-drawn chevron arrows (theme tokens, hover/pressed states, disabled at the row ends, press-and-hold auto-repeat, one whole-tab step per click); tabs keep their natural width there so scrolling reveals readable labels; close slots of tabs under a gutter are hidden instead of floating over an arrow; `tabAt`, `_ensure_visible` and `_max_scroll_offset` measure the viewport rather than the bare bar. `wheelEvent` always consumes the gesture and only scrolls — it never calls `setCurrentIndex`, and it never reaches a host that maps the wheel to next/previous tab. The strip also re-asserts its own size after a metrics pass (`_schedule_size_resync`): a strip left one font-step narrow squeezed the bar into the compressed regime right after a scale change. Tests: `tests/test_adaptive_tab_strip.py` (4 new — compression before scrolling with an exact fill, arrows only once the minimum widths overflow with inert-at-start/step/disabled-at-end, wheel scrolls without activating with and without overflow, close slots never over a gutter).

- **The opened list now aligns the selected ROW exactly under the field, not the list's centre.** The scrollable branch centred the popup's outer box on the field, so with an even visible window (the default 12 rows) the field's centre landed on a row **boundary** — the selected row read as half a row off and needed a half-row nudge (owner report 2026-10-22). Both the fitted and the scrollable cases now use the row-alignment formula (`field inner top − visible_index * row_height`), exact for every parity and scale factor, and it matches the gear-drag frame's `centered_inner_offset`. Tests: `tests/test_combo_focus_reveal.py` — the alignment probes now assert exact equality (row top == field inner top) and a 12-row parity case was added; the even-window case is red on the previous tree, the odd-window case was already exact.

- **An opened dropdown centres the selected row under the field again (owner report 2026-10-22: the selected model sat at the bottom / just outside the list).** A scrollable popup is centred on the field, so the row under the field is the *middle* window row — but opening scrolled with `_ensure_index_visible`, which only keeps the row inside the window (putting it on the **bottom** edge). With a reveal focus targeting a row other than `currentIndex`, the selected row ended up one row *outside* the visible window. Opening now uses `_center_index_visible()` (offset = position − `maxVisibleItems // 2`, clamped); navigation (arrows, wheel, selection changes) keeps the edge-keeping primitive so it does not re-centre on every step. `_reposition()` also anchors the row the scroll targeted (`_focus_or_current_index()`), so a Find Action reveal parks the popup on the revealed row instead of on `currentIndex`. Tests: `tests/test_combo_focus_reveal.py` (3 new overflow cases: a plain open centres the current row, a reveal centres the revealed row while `currentIndex` stays put, a reveal above the current row centres too — all three fail on the pre-fix tree).

- **A typeahead query survives a transient close of the dropdown (owner report 2026-10-22: "one letter works, then it stops searching").** `showDropdown()` wiped the query buffer on every open, so any close between keystrokes restarted the search from a single character, and no amount of waiting helped — each key began a new one-character query. Measured live: settings navigation leaves a reveal dropdown open (`reveal_combo_option`); opening the field's own dropdown dismisses it, its focus restoration moves focus, and the field's dropdown closes — with the old code the buffer died there. The query is now time-boxed rather than visibility-bound, like a file manager: `hideDropdown()` clears only the highlight (`_clear_typing_highlight`), a re-open inside `TYPEAHEAD_TIMEOUT_MS` resumes the query and re-highlights its match, and the session ends only on `Escape`, an `Enter`/click commit, `clearSearch()`, a typing-mode change, or the timeout. Tests: `tests/test_combo_typing_keys.py` (4 new — transient close keeps the query and re-highlights on reopen, pause-then-another-query starts fresh, `Escape` and `Enter` end the session).

- **A high-resolution wheel no longer crawls: `ScrollBegin` re-bases the glide only for a real new gesture.** `OverlayScrollArea.wheelEvent` reset the accumulated wheel target on every `ScrollBegin`; wheels/compositors that mark *every* event `ScrollBegin` re-based it to the still-unmoved value faster than the 16 ms ticker advanced it, so progress was discarded per event (owner report 2026-10-22: a notch "stretched into 3 s" in the gallery grid). Re-basing now happens only when no glide is in flight or more than `_SCROLL_GESTURE_GAP_S` (0.12 s) passed since the last accepted wheel event. Measured offscreen: 10 × `ScrollBegin` notches went 132 px → 600 px (60/notch); 40 events at 2 ms went 100 px (2.5 px/event) → 2400 px. Plain no-phase notches (`singleStep * wheelScrollLines`), `pixelDelta` 1:1, `lines == 0` → viewport·0.8 and the tick/ease feel are unchanged. Tests: `tests/test_overlay_scroll_wheel_stream.py` (7; red on the pre-change tree).

- **A copy action now ends the selection gesture on every selectable surface.** After "Copy" / "Copy as Markdown" the selection highlight stayed on the text, so the viewer looked as if the selection were still live (owner report 2026-10-21). The rule is a toolkit behaviour, not a host patch: `Text.copy_selection()` (plain / document / code — copies, then clears; returns whether anything was copied) and `Text.copy_selection_markdown(source_markdown)` (document mode; same rule) are the public entries for host menus; the built-in Ctrl+C paths route through them (`Text` plain mode, the engine's document and code copy); the label context menu's Copy clears too, and `Label`'s own Ctrl+C does the same, so the default label behaves like the documents. `TextCanvasCore.copy_selection()` is the engine half; `_copy_selection` (cut's private step) is unchanged, since cut replaces the selection right after. Tests: `tests/test_copy_clears_selection.py` (9: plain `Text` via API, Ctrl+C and its label menu, document via API and Ctrl+C, Copy-as-Markdown, code mode, `Label` menu row and Ctrl+C — all red on the pre-change tree, where the clipboard is set and `hasSelectedText()` stays True).

- **"Copy as Markdown" copies the SELECTED fragment, not the whole page.** Document-mode copy mapped the flattened selection text back into the source by substring search (`needle in markdown`, then a whitespace-tolerant regex) and returned the **entire page** whenever the search failed — which it always does beyond one plain block, because the text index strips the markup (`-`, `**`, `##`, table pipes) and joins blocks with blank lines. Reported live: selecting two help list labels and choosing "Copy as Markdown" put the whole page on the clipboard. `parse_help_blocks` now records each selectable part's source geometry (`SegmentSource`: the part's structural range, the range to emit when it is selected whole, a per-character plain→source offset map, and per-inline-span text/delimiter ranges); it rides on the blocks (harmless for host-built ones — `sources` defaults to empty) into `TextSegment.source`. `Text.selected_markdown(source)` maps the live selection through it (`text/engine/markdown_copy.py::markdown_for_range`): whole parts emit their source slice (a heading loses only its invisible `{#anchor}`), partially selected parts are sliced per character, a fully selected inline span keeps its delimiters (`**жирный**`, `` `код` ``, `[label](url)`) while a partial one copies plain text (never half a delimiter), parts are joined with the real source text between them (`\n` between list items, `\n\n` between blocks, ` | ` between table cells), and the document's trailing newline survives Select-all. Blocks without geometry (a host's hand-built `set_blocks`) fall back to the plain selection — never to the page. Tests: `tests/test_document_copy_markdown.py` (13: two-list-label selection, heading+paragraph, whole/partial inline spans, table cells, code fence, select-all, host-built blocks, empty source, CRLF, widget wiring); the pre-change tree returns the page for every multi-block case. Full suite 1673 passed, 0 failures/errors; `mypy` has no new errors.

- **A right-button press no longer collapses a document's text selection.** In document mode the canvas treated EVERY mouse press as the start of a selection gesture, so the right-press that opens the host's context menu re-anchored the selection to a caret at the click point and the selection was gone before the menu was built — every copy row came up disabled and the highlight vanished. The document path now ignores non-left buttons (press, double-click and release), the same rule the plain-mode `Text` and the retired document core already had. A right-release also stops activating the link under the cursor. Tests: `tests/test_text_document_surface.py` (2 new — the selection survives a right-press/release, and a right-click on a link does not activate it; both red on the pre-change tree). Full suite 1661 passed (baseline 1659 + 2).

- **The UI inspector re-derives its own chrome on a live UI-scale / font change (no metrics subscription existed at all).** `InspectorWindow` now carries **one** `connect_ui_metrics(..., axes=frozenset({AXIS_SCALE, AXIS_FONT}))` subscription and fans a coalesced change out to the whole subtree: page content margins/spacing, the toolbar margins/spacing, Layout/Constructor tree rows, the Code editor, an already-built preview and the color swatches. Every design-px constant is a named module constant resolved through `scaled_px()` at USE time (never at import): `tree.py` row height 26 / indent 14 / chevron 12 / text gap 4 / twist offset 2, `view.py` page `(8,8,8,8)` + spacing 4 and toolbar `(8,6,8,2)` + spacing 6, `rendering.py` indent + row spacing 6 + the 220 px REF button cap, `code/editor.py` spacings 4/6/3 and preview-well `(8,8,8,8)` / 160 / 48, `code/preview.py` preview 144/48 and the well radius 8, `code/factory.py` editor floor 160 + parent-row spacing 6, and `fields.py`'s swatch 14. The raw `self.setFixedHeight(self._ROW_HEIGHT)` in `_TreeNodeRow.__init__` is **deleted** — it landed after `Button` had already applied its scaled fixed size, so every row stayed 26 px across a live scale change. Behaviour at factor 1.0 is byte-identical (zero insets stay zero: `scaled_px` clamps to 1). Tests: new `tests/test_inspector_metrics.py` (2; red on the pre-change tree — row height stayed `26`, indent 14, page margins `(8,8,8,8)`, preview `144/48`, swatch 14 after `set_factor(1.25)`, and a font-axis emit reached no subscriber). `tests/test_px_scaling_contract.py` and `tests/test_ui_metrics_contract.py` stay green.

- **A value changes only after an explicit Enter — the value-edit contract (owner request 2026-10-19).** Navigating must never adjust a value: `Slider` used to accept Left/Right unconditionally for value-stepping, and the flyout's `_FlyoutNavigationSection` gave it (and `ScrollValueButton`) Left/Right first refusal unconditionally, so a focused slider ate the navigation keys. `Slider` now has an explicit **edit mode**: `Enter` enters (capturing the entry value) and paints a visible affordance (groove border + thumb ring turn accent — the existing focus-ring tokens, not a new look), arrows and WASD (`W/A/S/D` → Up/Left/Down/Right) then adjust the value, `Enter` again commits, `Esc` reverts to the captured value and leaves; focus leaving ends edit mode with the value as-is. While idle it `event.ignore()`s **all four** arrows (previously Up/Down only), so ring navigation keeps them. The gate lives in the sections; a control without the attribute keeps today's behaviour: `navigation_sections.arrow_gate_open(widget)` / `value_control_is_editing(widget)` duck-type `is_editing() -> bool` (`Slider.is_editing()`), `ToolbarRowsSection._widget_handles` (and therefore `AutoNavigationSection`) declines trial-dispatch while a value control reports not-editing, and the flyout sends Left/Right **and** (while editing) Up/Down to the focused control only when the gate is open. `SpinBox`/`DoubleSpinBox`/`ComboBox` are unaffected (they never stepped Left/Right). Contract table + checklist: `docs/dev/NAVIGATION.md` §1.1. Tests: new `tests/test_slider_edit_mode.py` (6: arrows navigate without touching the value; Enter/arrows/WASD/Enter commit; Esc reverts; the editing affordance repaints the track band; a control without `is_editing()` still receives arrows; the flyout gates value arrows on edit mode) plus a `Slider` Left/Right case in `tests/test_nav_arrow_key_contract.py` — all red against the pre-change source (7 failed / 4 passed). Full suite 1627 passed.

- **Navigation sections follow VISUAL ROWS too, and an auto section's owner chain boots the walk (owner report 2026-10-19: the colour-picker dialog's arrow walk did nothing at all).** `AutoNavigationSection` claimed only its own descendants, so a dialog that registered the section on an inner container dropped every arrow key while focus sat on the dialog window — `NavigationManager` found no owning section and yielded (12× Down, focus unmoved) — and its inherited `focus_nearest()` read row *containers* the section never had and always returned `False`, while the one row that could be reached walked by x only. The row banding is now the shared `ui/managers/nav_rows.py::group_visual_rows`, used by `BaseFlyout._navigable_rows` as well, so "a row is a centre-y band, x inside a row" holds on both paths (one implementation, no third traversal). `AutoNavigationSection` rescans the owner's `StrongFocus` leaves into those rows, claims the containers the owner lives in (the dialog, a page — not siblings), and bootstraps the first arrow into the rows when focus is on the owner or one of those containers; `focus_nearest()` lands on the row nearest the click's y and returns `True` when it moved. `ToolbarRowsSection._rows()` now orders rows by on-screen centre y (stable, so same-band rows keep the host's order) instead of trusting the provider's construction/index order. Empty/one-row sections, scroll behaviour, `side="above/below/left/right"` flyout entry and toggle handling are unchanged. Tests: `tests/test_nav_auto_section_rows.py` (5; red against the pre-change source — Down on the dialog left focus on it and `focus_nearest` returned `False`, 2 failed / 3 passed); `tests/test_flyout_row_order.py` stays green.

- **A flyout's arrow navigation follows VISUAL ROWS, not x order (owner report 2026-10-19).** `BaseFlyout._navigate_focusable` collected every `StrongFocus` descendant and sorted it **by centre x only** — not a reading order. Measured live in the label-text flyout: Down went `Opacity → Draw background`(a right-aligned `Switch`)` → Text color`(back up the panel) → Background → Edges → Split line, i.e. the switch sat out of place, and the two side-by-side radio buttons of `Position` were chained as consecutive vertical steps, so Up from the right one walked left ("they think they are stacked"). Rows are now built by centre-y bands (tolerance = half the median child height) with x inside a row: Up/Down step rows and keep the column (nearest-x in the target row), Left/Right step inside the current row and only fall back to the flat order at the row's edge. The existing exit/wrap semantics (`_nav_exit`, toggle `Up`-to-anchor, linked-owner return at the first/last row) are untouched — they run before the row step. Tests: `tests/test_flyout_row_order.py` (2, red against the x-sorted traversal: Down from the switch's row landed on the right radio of a *later* row and Down from the left radio stepped sideways).

- **`Switch` now shows a keyboard focus ring, with the room to draw it (owner report 2026-10-19: "на свиче непонятно, есть кольцо фокуса или нет — отличить невозможно").** The switch paints itself and never attached `Button`'s `FocusLayer`; its `focusInEvent` only called `update()`, so a focused switch looked exactly like an unfocused one. It now resolves modality centrally (`resolve_keyboard_focus`, as `Slider` does — a mouse click never paints a ring) and draws the ring from the new shared helper `ui/widgets/atomic/focus_ring.py::paint_focus_ring` (the one the `Slider` also uses now, instead of its private copy: one ring look, not two). The track also reserved no space for a ring (widget height == track height, track at x=0), so the ring overlapped the switch geometry — the owner's second report; a `RING_GUTTER` (2 design px, `scaled_px`-resolved) now insets the track and is added to `sizeHint` so the ring lands on the widget boundary outside the track. Tests: `tests/test_switch_focus_ring.py` (2: a keyboard-focused switch changes its render in the ring band and not in its centre; a mouse-focused one does not; plus a Tab reason follows the central resolver).

- **Four more toolkit surfaces re-derive their cached design-px geometry on a live appearance change — the residual live-stale widgets of `plan-live-appearance-fixes-2026-10-19`.** Each cached derived geometry from its construction-time `UiScale` factor (or never re-derived it), so a live Settings → OK change left it at design px until a rebuild. (1) `HelpDocumentView` — the root padding (`20/16/20/24` + `10` spacing) and the cached TOC frame's inner padding (`12/10/12/10` + `4` spacing) were build-time literals and the view subscribed to `theme_changed` only: it now rides the bus (`connect_ui_metrics(..., axes=frozenset({AXIS_SCALE}))` — scale-only, the padding is font-independent and the body canvas owns its own font axis) and re-derives both through `scaled_px` at use time. (2) `_SimpleRow` (`simple_options_flyout/row.py`) — the label font was already re-resolved live, but the row's own horizontal pad (`scaled_px(8)`) was stamped once at construction and `sizeHint()` reads it, so the label/accent inset stayed at the old factor; `_apply_scale` now re-derives it. (3) `ToastNotification` — `_MARGINS_WITH_ACTION`/`_MARGINS_NO_ACTION` and the progress/action-row spacings were applied in raw design px (never `scaled_px`) and `_on_scale_changed` never re-applied them, so the toast's width fit used old insets around a grown label; a new `_apply_layout_metrics` re-derives them at the live factor. (4) `CustomGroupWidget`'s top-caption branch (`caption="top"`) — its content margins (`12`, title-derived top, `12`, `12`) and `8` spacing were raw literals while the bottom branch already scaled; it now resolves through `scaled_px` (as do the top-caption `sizeHint`/paint title paddings), so it follows the factor like the bottom branch. `CalendarDayButton` was audited and needs no change — its floor/hints already re-derive (`day_button.py:48-60`, `:115-119`) and are pinned by `tests/test_px_ratchet_drain.py`. Tests: new `tests/test_live_stale_widgets.py` (6; all fail against the pre-change source — margins stay `(20,16,20,24)`/`(8,0,8,0)`/`(12,10,12,6)`/`(12,…,12)`, plus a granularity case proving a font-only emit does not wake the scale-only help view). Full suite 1611 passed.

- **The px-scaling ratchet's offender list is drained: every raw-literal chrome geometry named as an "offender" in `tests/px_scaling_allowlist.py` now resolves through `scaled_px()` at USE time (kit-px-sweep).** All 5 offender files (8 sites) fixed; `EXEMPTIONS` drops 10 → 5 and `EXEMPTED_SITES` follows (7 by-design sites in 5 files remain — the `QSize(1,1)` placeholders, the `QSize(24,24)` design-px carriers and the 1 px hairlines). Fixed: `ui/widgets/buttons/style_api.py` (icon-only `setFixedSize(36, 36)` → a design fixed size the Button re-derives in `on_scale_changed`), `atomic/drop_zone_label.py` (80 px floor), `composite/calendar_widget/day_button.py` (28×36 floor + 50×70 / 28×36 hints), `composite/markdown_help_dialog.py` (`resize(800, 600)`; the nav row's `QSize(0, 35)` is now handed to the row `Button` as a design row height — the old raw `setSizeHint` left the row bound to the nav's 44-design default, so a live change took it to 66 px instead of 52), `list_items/editable_list_item.py` (28×28 checkbox floor). `DropZoneLabel`, `CalendarDayButton`, `EditableListItem` and `MarkdownHelpDialog` now also ride the appearance bus (`connect_ui_metrics(..., axes=frozenset({AXIS_FONT, AXIS_SCALE}))`) so the floors/rows/nav width re-derive on a live scale/font change. Tests: new `tests/test_px_ratchet_drain.py` (5; red on the pre-change source: 36==54, 80==120, 50×70==75×105, 66==52 nav row, 54==42 checkbox); `tests/test_px_scaling_contract.py` stays at 0 un-exempted findings.

- **A toolkit flyout's rows are keyboard-reachable even in preview mode — the draw-background `Switch` class.** `BaseFlyout.show_aligned` derived its nav-section default from `grab_focus` alone: `grab_focus=False` (a panel that must not steal focus, e.g. the host's `FontSettingsFlyout` shown through `show_top_left_of` → `show_aligned`) meant the flyout was never registered as a `NavigationSection`, so arrow keys skipped over it entirely and its rows (a `Switch`) could not be reached or toggled from the keyboard. Registration is now content-aware: with no explicit `register_nav_section`, a preview flyout that actually holds an enabled `StrongFocus` descendant stays registered (`_has_navigable_content`, `base_flyout/placement.py`), while a content-free informational flyout (a value-preview pill) still stays out of arrow routing; an explicit `register_nav_section=True/False` forces the decision, and the hover-preview path (`auto_preview`, which passes `False`) is unaffected. No API added, `owns()` unchanged. Tests: `tests/test_flyout_switch_navigation.py` (1; red against the pre-change default — the `Switch` is owned by no section and Down from the anchor never reaches it — green after).

- **A live UI-scale change now re-derives the context-menu row pitch and the Button's content sections (owner report 2026-10-19: rows cramped / chips misaligned after Settings → OK).** Two "value derived once, then cached" bugs, one per surface. (1) `ContextMenuRow`'s own fixed height did follow the scale (`Button` re-applies it on `scale_changed`), but the section-title / separator heights (`setFixedHeight(scaled_px(24|9))` at construction), the check gutter (`check_gutter=scaled_px(12)` passed once by `content.set_entries`), the trailing shortcut/arrow width and the rasterized row icon were construction-time snapshots, and the cached menu (it survives a scale change — the app's flyouts are long-lived) never re-fit itself: at 150% the section title stayed 24 px and the separator 9 px inside 48 px rows, the gutter stayed 12 px so the width only grew by the text delta, and the icon stayed 16 px. `ContextMenu` now subscribes to the appearance bus (`connect_ui_metrics(..., axes=frozenset({AXIS_FONT, AXIS_SCALE}))`, `plan-ui-metrics-systemic`) and re-runs `_relayout_widths`, which re-derives every cached chrome metric at the live factor: `SeparatorRow` / `SectionTitleRow` expose `refresh_metrics()` (design-px `DESIGN_HEIGHT` re-scaled), `ContextMenuRow._check_gutter` is a property resolving the design gutter at use time, and `refresh_metrics` re-rasterizes the icon pixmap and re-measures the trailing width. (2) The Button API's per-section internal padding was applied in raw design px inside the paint / sizeHint paths: `content_padding` in `content._rect` (and `_wrapped_height_for_width`) and the icon↔label `gap` in `IconTextContent.draw` never went through `scaled_px`, so every chip built on the API (icon + text + badge — e.g. the gallery card's "Анализ" pill) kept 8/4 px insets and a 6 px gap while its font grew. Both now resolve through the new `resolve_content_insets` / `resolve_gap_px` at USE time (a zero inset stays zero — `scaled_px` clamps to 1), and `BadgeLayer` resolves its design-px badge box (14 px high, 12×10 plain, +2 offsets) at paint time instead of hardcoding it. Tests: new `tests/test_live_scale_section_pitch.py` (5 — build at 1.0, `set_factor(1.5)` + a real event-loop turn so the bus coalesces through its zero-timer, then assert exact numbers: section title 24→36, separator 9→14, row hint 32→48, gutter 12→18, trailing 20→30, re-derived icon request 16→24; chip insets (8,4)→(12,6) and rendered icon↔label gap 6→9; badge box 14→21. All 5 fail against the pre-change source: `24 == 36`, `16 == 24`, `(8,4) == (12,6)`, `7 == 9`, `14 == 21`).

- **A widget's font can no longer silently take its *size* from the ancestor chain (the "first tab wrong for a couple of frames, then resizes" report).** `QFont` copies carry a size *value* without necessarily a resolved size bit, and `QWidget.setFont` fills every unresolved attribute from the widget's **inherited** font. Improve-ImgSLI applies its face as `QApplication.setFont(QFont(family))` — family only, size left to the platform default — *after* the window's widget chain is built, so a widget that pinned that face kept the chain's pre-apply size: measured live 2026-10-19, the workspace tab bar resolved `Source Sans 3` 12 pt, Qt applied 11 pt from the window chain (`parent='Adwaita Sans'/11.00`), the first tab was measured and painted 178x37 instead of 186x38, and the pill jumped a beat later when the shown window re-resolved the chain. `UiFont.base_font()` now pins the size into the resolve mask via the new `pin_font_size(font)` (also used by `rebase_family`), so every resolved face is fully specified. Two live instances of the same class are fixed with it: `ConsoleView` cached a raw `QFont(self.font())` copy for its whole lifetime (and never re-derived it — a console built before the face landed stayed at the wrong size *permanently*, not for one frame), now `apply_ui_font(self)` + the bus's `AXIS_FONT` axis (a host font set through `set_font` stays host-owned and is pinned too), and `time_line_edit`'s step-button copy already pinned its own pixel size. Tests: new `tests/test_ui_font_resolved_size.py` (2; red against the pre-fix `base_font()`: the tab widths disagree 390 vs 191 across the host's startup face change) and new `tests/test_font_resolution_contract.py` (AST contract — an unpinned `QFont(<x>.font())` copy, or `QFontMetrics(self.font())` in a file that never resolves the face, fails CI; the resolver itself is the one recorded exemption, and the detector is falsified against the pre-fix shapes).

- **A flyout's close no longer steals focus from another flyout navigation just entered.** `_finish_hide → _restore_focus_policies` re-asserted the keyboard on the hide's anchor/target unless the current focus was a *sibling in the same navigation section* — a flyout it did not know about wins, so a `ScrollValueButton`'s value pill entered with Up was immediately cancelled: the anchor's FocusOut hid a panel that had been shown on focus (magnifier settings), and that panel's restore `setFocus`-ed the toolbar back (focus landed on the `ButtonGroup`, `pill.focusIn` never fired). Verified live through the app's focus trace: `_handle_button_focus_event → _hide_immediately → BaseFlyout.hide → _finish_hide → _restore_focus_policies → target.setFocus`. The restore now skips whenever the current focus widget **is a flyout** (`_is_flyout_widget`, `lifecycle.py`): that hide is a consequence of the focus move, not a reason to undo it. The narrow guard is kept for every other case (focus that left to a non-flyout, e.g. the CSD title bar, still restores to the anchor). Tests: `tests/test_flyout_focus_restore.py` (2; the first fails against the pre-change guard — focus is yanked back off the entering flyout).

- **`AdaptiveTabStrip`: the tab width no longer shrinks after a live UI-scale change, and `CloseButtonPolicy.ALL` always keeps the `×`** — the width reserved for the close slot in every tab (`_AdaptiveTabBar._tab_width`) was a **scaled snapshot** taken in the bar's constructor (`scaled_px(close_button_size)`) and never refreshed, while the slots themselves rescale through `_CloseButtonSlot.resync` on every factor change: after any post-construction `UiScale.set_factor` the tabs came out `new − old` px too narrow for the chrome they had to hold (measured offscreen at factor 1.5: `tabRect(0).width()` 236 against the 250 the real 42 px slot implies; the owner's live report was the single workspace tab changing width between states). The reservation is now **derived**: `_close_reserve_width(index)` returns the placed slot's own width, else the design size resolved through `scaled_px` at use time — both branches agree for the toolkit's slots, so selecting a tab still never changes any tab's width, but the number can no longer be stale. `_AdaptiveTabBar.__init__` takes `close_button_design_width` (design px) and the bar re-asserts `apply_ui_font(self)` at the top of `_on_metrics_changed`, so the width recomputed there is measured from the settled UI face (a scale-only metrics pass over a lagging bar font produced a 258-vs-265 px tab). `AdaptiveTabStrip.refresh_close_buttons` now ends with `_AdaptiveTabBar.refresh_close_slot_geometry()` — the (re)built slots are explicitly shown, re-placed and the rects re-fitted in the same pass — and `_should_show_close_button` treats `ALL` as authoritative, so a single tab built with `single_tab_closable=False` keeps its `×` (that combination previously dropped the slot outright: the owner's no-`×` state). Tests: new `tests/test_adaptive_tab_strip_state_stability.py` (5; run against the pre-fix source — `git archive 1ca5a59` — 3 of them are red: 236 vs 250 at factor 1.5, the dropped single-tab slot, 258 vs 265 for the lagging-font pass).

- **A closing flyout no longer drops keyboard focus onto the window's first tab-order widget.** While the hide fade ran, `FlyoutFadeController.sync_container_visibility` hid every direct child of the flyout so only the pre-rendered snapshot showed; when the keyboard focus sat on a row inside that child, Qt fell back to the window's first focusable (the CSD menu trigger) for the rest of the fade — the focus ring visibly hopped to the title bar and only returned when `_finish_hide` restored the anchor. Measured live 2026-10-18 through the app's focus trace: the focusChanged stack pointed at `on_fade_value_changed → set_opacity → sync_container_visibility → child.setHidden(True)` (the stale `_finish_hide` comment blamed `_unregister_nav_section`; corrected). The hide-fade step now hands focus to the flyout itself first (visible, `StrongFocus`), and `_finish_hide` still restores the anchor; fade-in is untouched (gated on `hide_fade_in_progress`). Tests: `tests/test_flyout_fade_focus_hop.py` (falsified against the pre-change `sync_container_visibility`). The flyout also *mutes its own ring* while it hides (`drop_focus_ring()`, `widget.py`) — the handed-off container must not wrap the whole panel in a ring beside the selected row's (reported 2026-10-18 as a follow-up).

- **Tooltips: the hand-over is instant, but a closed tooltip repays the full delay.** Hovering a target showed the bubble after Qt's hover wake-up plus `PathTooltip`'s 500 ms; moving a couple of pixels onto the neighbouring button hid the bubble (`Leave`) and the next `ToolTip` event re-paid the whole delay, so switching targets took the full cycle again. `PathTooltip` keeps a short "session" once a tooltip is **shown** (`_session_until_ms`, `SESSION_IDLE_MS = 1500`, `session_active()`), and `show_tooltip(...)` shows the next bubble **instantly** (delay 0) while the session is live. Qt's `dispatchEnterLeave` sends `Leave(old)` and then `Enter(new)` synchronously in one mouse-move dispatch, so a `Leave` now only *schedules* the close (`defer_hide_tooltip()`, one event-loop tick) and both filters use it: a same-dispatch `Enter` still finds the tooltip up and hands over instantly, while a `Leave` with no following `Enter` completes the close on the next tick. A **completed close ends the session** — `hide_tooltip()` clears `_session_until_ms` instead of extending it. Previously the session lingered 1500 ms after a close, so after the first tooltip every later tooltip in that window opened instantly even once the bubble had gone; the next hover now pays the configured show delay (500 ms) again. Tests: `tests/test_tooltip_session.py` (8; the close-repays / deferred-close cases fail against the pre-change base).

- **The first arrow press after a mouse click now moves focus (reveal-only consumption removed).** A click kills the visible focus ring (`MouseButtonPress` handling), so the next arrow press re-anchors the ring onto the widget nearest the click point. That press was then consumed as "reveal-only": it revealed the ring and did nothing else, so moving one step after *any* click took two presses — and when the realign target was a section's own container (the gallery's empty-zone click anchors on its scroll area, which `GalleryGridNavSection.owns()` claims) the revealed ring was not on a navigable item at all, so the first press looked completely dead. `ClickRealignCoordinator`'s docstring has always described the intended behaviour — the press "re-anchors the ring ... then lets that same key press navigate from there" — and the manager now does exactly that: after realigning, execution falls through to the section dispatch and steps from the freshly-anchored widget. Sections that decline still fall through to the neighbour handoff and the `yield_to_native` trial-dispatch (which keeps forwarding the event to the newly-focused widget when a realign happened). Tests: new `tests/test_nav_click_realign_single_press.py` (2; both fail against the pre-change manager with `one arrow press after a click did not move focus (reveal-only regression)`).

- **`ToolbarRowsSection` no longer traps focus in a text field.** Left/Right on a `QLineEdit`/`CustomLineEdit` were accepted by the field (caret movement) and the section returned "consumed" without moving — so focus could never leave the field at the row edge ("[nav] consumed (no movement)", e.g. the gallery filter edit). The section now yields Left/Right when the caret is at that key's edge and there is no selection (new `_caret_at_boundary` duck-typed on `cursorPosition()/text()/hasSelectedText()`), so the row is exited; mid-text it still lets the field move the caret.

- **Context-menu submenu filter tolerates non-widget objects (`QWindow`)** — the menu installs an app-wide event filter while open (`base_flyout/lifecycle.py` `_grab_focus`), so `eventFilter` also receives the `QWindow` backing a popup/native surface and its forwarded MouseMove/HoverMove. `_is_forwarded_obj` called `submenu.isAncestorOf(obj)`, whose only overload takes a `QWidget`, raising an uncaught `TypeError` (`'PySide6.QtWidgets.QWidget.isAncestorOf' called with wrong argument types: (QWindow)`) — only `RuntimeError` was caught. `_is_forwarded_obj` (and `_branch_contains`) now gate on `isinstance(obj, QWidget)` first, mirroring `flyout_manager._is_inside_active_flyout`; behavior for widget objects is unchanged. Tests: new `tests/test_context_menu_forward_guard.py` (3 of 4 fail against the pre-change base with the exact `TypeError`).

- **Help TOC teardown hides before unparenting** — `_dispose_toc` detached the old TOC frame with `setParent(None)` while still visible, which spawns a transient toplevel and flashes the global busy cursor (the app's `test_no_visible_orphan_setparent` contract). It now calls `hide()` first, same as the hub's hover-widget teardown.

- **Help TOC keeps its frame after navigation** — `HelpDocumentView.set_blocks` tore the previous TOC frame down with `deleteLater` (deferred) and `_repolish` styled `findChild("HelpDocumentToc")`, which still returned the stale frame — so the freshly built TOC rendered border-less as soon as you followed a `help://` link to another page. The live frame is now tracked explicitly (`self._toc`), detached from the layout before `deleteLater`, and `_repolish` styles that frame. Tests: `tests/test_help_document_view.py` (`test_toc_stays_styled_after_page_navigation`, falsified against the pre-change base).

- **Document hit-test is glyph-strict (one fix, both viewers)** — `hit_test_text_offset` resolved clicks anywhere in a fragment's full block width and clamped to the nearest offset, so empty space past the glyphs showed the I-beam and selected/caret-jumped to line end. It now misses past the last glyph (whitespace counts by advance), on empty lines, and below content — shared by `HelpDocumentBodyCanvas` and TextView document mode, hence identical everywhere. Tests: wrapped-lines anchor moved to the glyph end + new empty-space test (falsified pre-fix).

- **Submit-preset Tab-adopt runs in the event filter (before focus travel)** — `QWidget.event()` diverts Tab to focus navigation before `keyPressEvent` ever runs, so in-flyout fields lost Tab to the next button and the placeholder was never adopted live. `_EditableTextKeyFilter` (already installed on every `CustomLineEdit`) now adopts Tab itself when the submit preset is on and the field is empty (Ctrl/Alt/Meta held keeps native travel); the `keyPressEvent` branch stays as the direct-invocation path. No behavior change for plain fields. Tests: `tests/test_custom_line_edit.py` (+1 filter-level, falsified pre-fix).

- **TextView caret blinks; empty click clears instead of jumping to nearest** — the code-mode caret was a solid non-blinking band (now a 500 ms blink while focused + editing, `CustomLineEdit` parity). Clicking past the glyphs (or below the last line) clears the selection and drops the caret instead of clamping it to the nearest position; any text click / edit / arrow move re-places it. Hover cursor follows the same glyph hit-test (I-beam only where characters stand — whitespace counts by width — Arrow elsewhere), so empty space no longer promises selectable text. Tests: `tests/test_text_view.py` (+3, falsified pre-fix; one legacy triple-click expectation moved from past-end to line-end).

- **`FlyoutManager` sequences show cycles: a flyout waits for a closing one** — the popup's real `QWidget.hide()` lands only when its fade-out animation finishes, so a flyout opened while another was still closing used to start its show animation on top of the outgoing fade (the "two flyouts conflict/overlap" report). New opt-in `BaseFlyout.wait_for_close_before_show` (default `False`; transient popups like context menus keep replacing instantly): when set and another flyout is still mid hide-fade, `FlyoutManager.request_show` returns `False`, `show_aligned` bails, and the manager replays the show (via the stored full `_last_show_kwargs`) once the closing flyout emits the new additive `BaseFlyout.hidden` signal (or a popup menu's `aboutToHide`) — one cycle closes before the next opens. Detection covers both fade pipelines: in-window `_fade.hide_fade_in_progress` and a popup-surface context menu's `_popup_fade_in_progress` (so an Ask-AI flyout waits for a context menu dismissed on action-click, before its handler ran). The deferral is evaluated after the manager's dismiss pass, so a sibling it just started closing is awaited too. Tests: `tests/test_flyout_fade.py` (+3: waits-for-close then opens; no-opt-in replaces immediately; popup-menu close detection).

- **`CustomLineEdit`: single-letter window shortcuts ate typing; caret/selection spanned the whole field** — the painted field now claims `ShortcutOverride` for plain printable keys, so a window-level shortcut bound to e.g. `e` no longer consumes the key while the field is focused (`_is_typing_key` also masked `GroupSwitchModifier` for layout-switch keys). The caret and selection highlight are drawn as a text-height band (`_text_line_rect`, font `ascent+descent`, vertically centred) instead of the full 32px content rect. Tests: `tests/test_custom_line_edit.py` +2 (`test_shortcut_override_claims_plain_letters` — falsified pre-fix; `test_caret_and_selection_use_text_line_height`); full suite green, mypy clean.

- **Scrollbar policy: `OverlayScrollArea` native bars re-hidden at polish (`overlay-native-hidden` rule)** — call-site migrations to `OverlayScrollArea` kept stock-era `AsNeeded` overrides, showing a native scrollbar next to the custom one (gallery Quick Look sidebar). The proxy now re-asserts `AlwaysOff` on both native bars of every overlay area; the mirrored bars themselves are untouched. Tests: +1 in `tests/test_scrollbar_policy.py`.

- **`OverlayScrollArea` sync re-entrancy guard + spin breaker** — layout feedback (margins → viewport → ranges) can re-emit `rangeChanged` mid-sync, and each nested pass costs dozens of frames, so ~25 nested passes exhaust the stack (production `RecursionError`, tripped inside an env-flag lookup). Sync passes are now cut at depth ≥ 1 with one deferred re-sync queued (the sync is idempotent); a 256-consecutive-cut budget stops re-arming so a never-settling driver degrades to external-event re-syncs instead of pinning the 0ms timer. Cuts are logged through the existing `sdbg` stream. Tests: +3 in `tests/test_scrollbar_policy.py` (cut + defer, Qt-delivered nesting cut exactly once, breaker stops re-arm); mypy clean.

- **`suspend_widget_updates` never freezes translucent CSD shells (punch-through guard, qt-selfsizing Phase 3)** — the freeze covered every top-level, so a geometry mutation mid-suspension (theme apply, UI-scale fan-out) left never-repainted see-through areas on `WA_TranslucentBackground` windows. Translucent top-levels (and ripple-active trees, as before) are now skipped; opaque windows still freeze atomically. Covers both call sites centrally (theme apply + app scale apply need no change). Tests: new `tests/test_theme_manager_suspend.py` (3: opaque frozen/translucent kept, prior-disabled restore, nesting; key test fails pre-fix).

- **`AdaptiveTabStrip` settles the tab-bar height synchronously (qt-selfsizing T1)** — `_sync_visual_tab_height` derives the tab-bar minimum from the add button while the strip layout places both, with only a deferred (`singleShot(0)`) parent resync: raising the minimum self-enforces, but lowering it never shrinks the bar, so the strip layout reclaimed the height a turn late and the bar painted one frame too tall. It now ends with `settle_layout(self, tab_bar, add_button)` (the deferred host re-flow stays — the parent above the strip is layout-external). Tests: new `tests/test_adaptive_tab_strip_settle.py` (2: grow/shrink same-call bar/minimum agreement; shrink fails pre-fix, grow locks in the self-enforcing raise).

- **`SimpleOptionsFlyout` settles derived sizes synchronously (qt-selfsizing T1)** — `geometry.update_size` fixes the flyout + container from live row hints while `QLayout`s place the children, with no synchronous settle: rows kept stale geometry for one painted frame. It now calls `settle_layout` (never a second implementation): rows refresh *before* the `setFixedSize` pair — the sizes propagate synchronously through the scroll area and that cascade pins the contents to the current minimum, so stale hints stuck a shrink wide for a frame — then container, flyout, and rows again after the ancestors resized the rows host (an outer activate alone misattributes growth through a nested fixed-size host). `_set_rows_raw` re-fits after `setUpdatesEnabled(True)` is restored (a layout on an updates-disabled widget ignores `activate()`). `show_below` settles after its post-show width re-assert. Tests: new `tests/test_simple_options_flyout_settle.py` (2: widen/narrow same-call row/container agreement; narrow fails pre-fix, widen locks in the cascade behavior).

- **Marquee survives native-window crossings mid-drag (per-event button desync)** — crossing into a sibling native window mid-drag (toolbar/stats-strip `QWindow`s, context-menu popups) empties the per-event button mask — sticky, even back on the press window — while the OS-level mask stays truthful (live-proven: gallery band froze ~3 s with `event.buttons() == 0` and global `LeftButton` held). `MarqueeState` now falls back to the global mask for moves while a drag is in flight (a real release always arrives as `MouseButtonRelease` and finishes, so in-flight origin + global Left means desync, not hover). Release pass-through is unchanged. Tests: `tests/test_marquee_state.py` (+1: desynced-event move still tracks — fails pre-fix).

- **Popup submenus join the live grab chain + open on hover** — a submenu opened from a popup-surface parent was transient for the logical anchor's window instead of the parent popup's window, so on live Wayland the compositor never transferred the xdg_popup grab and leaf clicks never dispatched (offscreen QTest stayed green — no compositor grab there). `toggle_submenu` now binds the child popup's transient parent to the parent menu's window (pre- and post-show, mirroring Qt's nested-QMenu nesting) while keeping `WA_ShowWithoutActivating` and the fade/positioning behavior; parent outside-close already recursed into the open submenu and parent hide already closes it (both verified). Parent rows also open their submenu on hover now (FM/Dolphin parity: `SUBMENU_HOVER_DELAY_MS = 300`, cancellable when the pointer leaves; click still toggles), and hovering a sibling leaf row closes the open submenu (QMenu parity). Once open, the submenu holds the mouse grab, so hover positions are forwarded to the owner menu: sibling-parent hover switches branches, sibling-leaf hover closes at once, motion inside the branch cancels pending state, and aiming across the gap never closes it (an outside-grace timer did — the submenu vanished mid-aim; QMenu parity closes on sibling hover, outside click, Escape, or parent hide instead). Tests: new `tests/test_context_menu_submenu.py` (10: hover open/cancel, transient parent, switch, leaf close, gap-aim keeps open, no double schedule).

- **Submenu hover dwell removed (`SUBMENU_HOVER_DELAY_MS = 0`)** — branches now open on the next event-loop pass after the pointer enters a parent row instead of after a 300ms FM-parity dwell (live-measured open latency was ~1s: aim + dwell + 160ms fade; our visual language wants immediate branches). The single-shot timer machinery stays, so a Leave within the same turn still cancels the pending open; click still toggles. Tests: hover budget assertion is now `== 0`, cancel/switch/close coverage unchanged.

- **Submenus never fade (branches show/hide instantly)** — a branch is its own popup; fading the outgoing branch in/out left it mapped for ~150ms while the incoming branch opened, so on a switch the two popups overlapped and the new branch read as "died" (the reported "second submenu dies"). `toggle_submenu` no longer arms the branch fade controller or calls `_start_popup_fade_in`, `should_popup_fade_out` is False for `_is_submenu`, and `close_submenu` deletes the branch immediately (its hide is synchronous — no fade finish handler). Only the root menu keeps the fade; owner close still snapshots before detaching so the owner row's open-highlight survives (no one-frame unhover flash), and a native child-first close (outside press hides the topmost popup) still hides the still-claiming owner. Tests: `tests/test_context_menu_submenu.py` (+5: submenu never fades under a fade mode, root still fades, switch hides the old branch before the new one, child-first close hides the branch instantly, owner hide closes the branch instantly).

- **Closing a submenu no longer reopens it (post-hide hover re-enter)** — when a popup branch hides, Qt re-delivers a hover `Enter` to the owner-menu row still under the pointer; that re-scheduled the hover-open, so the branch blinked (closed then reopened) and the owner row's highlight flashed off/on. `close_submenu` now arms a `_submenu_closed_row` guard and `_schedule_submenu_hover` ignores a hover-open for that row until the pointer actually leaves it (cleared on the row's `Leave`/`HoverLeave` or when another row is entered). Click-to-close keeps working (a click still toggles); only the spurious post-hide hover re-enter is swallowed. Tests: `tests/test_context_menu_submenu.py` (+2: toggle-close stays closed across the re-enter, re-enter after a real leave reopens).

- **Owner-row highlight no longer blinks on menu close (fade snapshot from frame one)** — `start_popup_fade_out` captured the snapshot but left `opacity == 1.0`; `paintEvent` composites the snapshot only while `opacity < 1.0`, so the same-turn repaint that clears the owner row's `_submenu_open` highlight (and any other live repaint) painted the live plain row for a frame before the fade took over — the selected button flashed off/on. The fade-out now drops below 1.0 and hides the live children immediately, so the snapshot path is active from the first frame. Tests: `tests/test_context_menu_submenu.py` (+1: snapshot active before first frame).

- **Outside click dismisses the whole menu chain, not just the submenu** — a Qt popup grab natively hides only the topmost popup, so an outside press with an open branch left the parent visible with a stale `_open_submenu`. QMenu dismisses everything: the branch's `aboutToHide` now hides a still-claiming owner (cascades through nested owners; owner-driven closes clear the branch first, so no ping-pong). Tests: `tests/test_context_menu_submenu.py` (+2: branch hide hides the owner, owner-driven close stays single).

- **Submenu no longer closes on the first step into it** — the owner installs itself as an event filter on the submenu's rows (mouse-grab forwarding), but `Enter`/`Leave` on branch rows fell into the "sibling leaf hovered" path: opening e.g. `recent-empty` Sort by and moving onto its first child closed the branch as a sibling leaf (`close reason=sibling-leaf-hover`, caught live via the new `[ctx-menu]` firehose). The owner now ignores `Enter`/`HoverEnter`/`Leave`/`HoverLeave` from rows inside its open submenu branch (sibling logic runs on own rows only; nested branches covered). Tests: `tests/test_context_menu_submenu.py` (+3: branch-row Enter keeps the branch, branch Leave keeps a pending switch, owner-leaf Enter still closes).

- **Submenu hover firehose (`[ctx-menu]` traces)** — `SLI_CTX_MENU_DEBUG=1` previously logged only keyboard (Escape/Enter/Up/Down), leaving the hover path invisible when a submenu "vanishes on leave". The same env-gated stream now logs every hover-path transition with a `reason=`: open-keep/toggle-open/toggle-switch/toggle-close, close (`toggle-same-row | toggle-switch | forward-sibling-leaf | sibling-leaf-hover | row-click | entries-reset | popup-reopen | parent-hide`), forwarding install, forwarded-move dispatch, forward hit-test decisions (switch-schedule / sibling-leaf close / keep with inside-branch vs owner-chrome/outside-gap cause), hover schedule/cancel/timeout, row enter/leave, menu hide, and submenu geometry at position time. Row-level transitions are covered too (`rows.py`): every `submenu-open` toggle and `hover-enter`/`hover-leave`; plus the just-closed-owner guard (`armed row=… reason=…`, `cleared (pointer left row|entered other row)`, `suppressed (just-closed owner)`) so a "parent button blinks on submenu close" report pins the exact row and transition. App side logs the outside-close verdict (`pos / inside / submenu_open`, same-key toggle vs replace) under `[ctx-menu]` on the host logger. Off by default; no behavior change. Tests: `tests/test_context_menu_submenu.py` (+3: trace-off silence, trace-on open/forward/close lines, trace-on close-guard + row transitions).

- **Marquee band no longer restacks/repaints on identical geometry** — `MarqueeBandOverlay.set_band()` is driven per mousemove (100+/s) and used to `setGeometry` + `raise_()` + `update()` on every event even when the rect did not change, making the band edge judder against compositor paint frames. Same-geometry calls (while visible) skip geometry/repaint; stacking is established on show and re-asserted (without repaint) only when a sibling flyout covered the band — context menus restack themselves on open, which previously left the band painting underneath until the next geometry change. Tests: `tests/test_marquee_band.py::test_marquee_band_set_band_skips_identical_geometry` + `::test_marquee_band_set_band_reraises_when_covered`.

- **Pixmap region corners clip with antialiasing** — `PixmapContent` clipped the rounded path without the AA hint, leaving stair-step fringe pixels in rounded corners (visible as dirt on gallery list thumbs). The clip now paints antialiased.

- **Marquee release no longer desyncs Qt press-tracking (hover death)** — `MarqueeBandGesture.eventFilter` finishes the gesture on LeftButton release but lets the release pass through (`return False`) instead of consuming it. Rationale: the matching press went through the window before the child filter consumed it, so a consumed release left press-tracking stuck on "held" — later moves grab-routed to the press receiver with no hit-testing and no `Enter` (gallery hover capsule + delete badge stayed dead until some other balanced click; see the project's internal engineering notes on gallery hover loss). `_finish_at` already removes the app filter, so this only resumes normal delivery. Tests: `tests/test_marquee_band.py::test_marquee_release_reaches_widgets` (finish runs, filter removed, overlay hidden, release passes).

- **Hover-frequency flyouts no longer storm window activation on show** — `BaseFlyout.show()` honors a new `_no_window_activate` opt-out (skips the `activateWindow()` kick when the window reports inactive). Rationale: hover pills shown per pointer Enter (e.g. the gallery card capsule, including cards sweeping under a stationary cursor during scroll) minted one xdg-activation request per show under Wayland's mid-scroll inactive report, and the compositor answers the storm with busy-cursor feedback (same class as the MC wheel-zoom storm and the hide-time focus-restore banner). Default behavior unchanged (opt-out is off unless the host sets it). Tests: new `tests/test_flyout_show_activate_optout.py` (4).

- **Sidebar rows shrink below text width** — `IconListWidget` row buttons now use horizontal `Ignored` (not `Expanding`, which honors `minimumSizeHint`): narrowed hosts shrink rows so `ContentLayer` elides instead of wedging the host at the widest entry. Tests: `tests/test_icon_list_widget.py` layout regression.

- **Wrapped labels keep heightForWidth** — `Label._apply_style` rebuild wiped the `heightForWidth` flag `setWordWrap()` maintains while forcing vertical `Fixed`; `setWordWrap()` now resyncs the vertical policy (`Preferred` when wrapped) and the flag survives style re-application. Tests: new `tests/test_label_word_wrap_policy.py` (4).

- **Eager-annotation imports (`QSize`, `ContextMenu`)** — `CustomLineEdit.minimumSizeHint` annotated `-> QSize` with only a body-level import, and `toggle_submenu` annotated `menu: ContextMenu` with a circular-dodge body import: both raise `NameError` at import time on Python ≤ 3.13 (only masked locally by PEP 649 lazy annotations on 3.14+, which is why CI on 3.13 went red while Termux stayed green). `QSize` moved to the module `QtCore` import; the submenu annotation is now quoted.

- **Flyout focus-restore no longer pages the compositor** — hiding flyouts (`BaseFlyout._finish_hide`, `SimpleOptionsFlyout.hide`) dropped `activateWindow()` entirely and re-assert widget focus only when the host is the app's active window (new `should_restore_host_focus()` choke point, exported from `base_flyout`). Rationale: xdg-activation tokens go stale across event-loop turns by construction (the fade delay proved it) — a denied restore marks the host demanding attention ("«App» is ready" banner), observed on minimize/deactivate where `activeWindow()` is None. Behavior on the active host is unchanged (focus stays where the user put it). Tests: new `tests/test_flyout_focus_restore_guard.py` (8: helper matrix incl. the minimize case + hide() integration asserting zero compositor calls).

- **Timeline order-invariant keyframe evaluation [task-fix-toolkit-unsorted-keyframes-2026-09-21]** — `layout._evaluate_channel_at_timestamp`, `layout._channel_value_at_timestamp` (prefer-exact), `layout.visible_keyframe_segments`, and `segments._enum_state_spans` assumed time-sorted `channel.keyframes`; shuffled host input dropped or misplaced spans. All four sites now route through the new `layout._ordered_keyframes` helper (stable sort, no host-data mutation), so sorted and shuffled input evaluate identically; behavior on sorted input is unchanged. Tests: new `tests/test_timeline_keyframe_order.py` (5: sorted-vs-shuffled parity for scalar step evaluation, prefer-exact lookup, enum spans, scalar segments, and color track values, plus a no-mutation check); full suite only the 2 pre-existing `inspector_colors` fails, mypy 0 new.

- **Timeline scalar stagger stability [task-timeline-track-render-remainder-2026-09-19]** — `layout.visible_keyframe_segments` advanced its stagger parity counter only for appended (in-damage) segments, so partial repaints assigned different lane y values than full repaints and scalar lanes jumped between partial paints (playhead/hover/selection) and full paints. The counter now advances per eligible segment before the damage cull (enum/color lanes already index parity over pre-cull spans). Tests: new `tests/test_timeline_stagger_stability.py` (2: mid-window and left-edge partial-vs-full y + curve_points agreement; verified red on pre-fix code). — `DecisionJournal.note()` emitted via `logging.getLogger("ImproveImgSLI")`, a host-tree logger with no handlers unless the host app configured it (wrong tree, invisible in the host log file). It now logs on the module (`sli_ui_toolkit.*`) tree, which `setup_logging()` wires handlers to; hosts that skip `setup_logging()` still see the records via root propagation. Gating unchanged (`SLI_FLYOUT_DEBUG` et al). Tests: new `tests/test_flyout_timer_logging.py` (3: toolkit-tree emission, host-tree silence, flag-off silence, no-setup visibility).

- **Chrome services [task-fix-toolkit-chrome-services-2026-09-20]** — `prewarm_widget_window` records pre-show visibility and only re-hides widgets it revealed (prewarming a visible window no longer hides it); `prewarm_widget_window_once` gains `reset_prewarm_once` for reconfigure paths. `IconService` gains a TTL negative cache (`NEGATIVE_CACHE_TTL_S`, 30s) bounding repeat-miss stat storms, a first-root revisit (fresh misses still re-check the primary theme dir, so newly-dropped icons resolve immediately), `invalidate()`, and `get_icon_service` rebuilds on an explicit differing root instead of pinning the first root forever. `ToolkitDragDropService` resolves overlapping targets by real stacking order (`QApplication.widgetAt` ancestor match, last-registered fallback), emits `drag_state_changed(bool)` on start/finish/cancel, and hardens registration (`_purge_dead_targets`, identity-based unregister, snapshot iteration so mid-sweep unregisters skip nothing). `CustomTitleBar` Left/Right at cluster ends now falls through (`eventFilter` returns False) instead of swallowing the key, so NavigationManager owns cross-section handoffs. Tests: new `tests/test_chrome_services.py` (13); wave-2 chrome/dragdrop/icon/title-bar suites green, mypy 0 new.

- **Chrome resize/move [task-fix-toolkit-chrome-resize-2026-09-20]** — min/max are honored in the content frame: the outer-band patch translates widget min/max into frame space (+2*band) at install and `remove_frameless` restores them, so Qt/compositor enforcement, the manual per-move clamp, and the new native release clamp (same `_content_frame_limits` helper — parity by construction) all agree; content max is reachable again and the content floor can't be breached. Title-bar drag attempts `startSystemMove` on PRESS (Wayland binds the press serial; a later move-event attempt always failed) and ignores app-level moves while the compositor owns the drag; the manual path re-anchors instead of teleporting when the press un-maximizes. Corner-mask rebuilds coalesce across resize streams (`request_csd_mask_sync`: one deferred rebuild per burst; layout/bg/title-bar sync stays synchronous), and `WindowChrome.install` targets the pre-install content size + band with an explicit `sync_csd_chrome` (hidden windows get no Resize events — the body layer no longer freezes at a pre-expansion size). Tests: new `tests/test_chrome_resize_move.py` (11: content-frame min/max, native parity, press system-move, exact-delta move, un-maximize re-anchor, mask coalescing, DPR mask safety, move stability); full suite only the 2 pre-existing `inspector_colors` fails, mypy 0 new.

- **Chrome lifecycle [task-fix-toolkit-chrome-lifecycle-2026-09-20]** — `WindowChrome.install` is idempotent (returns the existing chrome instead of double-patching `resize`/`setGeometry`, stacking geometry filters, and orphaning title bars); the outer-band geometry patch applies once and `remove_frameless` restores the original `resize`/`setGeometry`. The resize margin is per-window (`_csd_resize_margin` property, snapshotted by the resize filter) — installing with `resize_margin=` no longer mutates process-global `frameless.RESIZE_MARGIN`. `CustomTitleBar.attach_window` dedups same-window re-attach (refresh only), detaches the previous window on re-attach (exact-slot disconnect), and unpins the target on destroy (`_target_window` → None). Tests: new `tests/test_chrome_lifecycle.py` (7); full suite only the 2 pre-existing `inspector_colors` fails, mypy 0 new.

- **Inspector honesty [task-fix-inspector-staleness-2026-09-20]** — `_layout_tree_key` is now the window id plus the full ordered `(label, widget, indent)` fingerprint: middle reorder/removal/rename changes the key, so the window-level Layout cache can never serve a stale tree (worst case is a rebuild; also fixes the inverted "costs a rebuild at worst" comment). `capture_tokens` discloses empty repaints instead of returning `()`: hidden widgets get a `capture_limitation=hidden` row (grab cannot repaint them), visible-but-keyless repaints a `capture_limitation=cached` row (paints from cached state, not live lookups). `inspect_widget` marks failed spec/extractor runs with an `extractor:<family>` state row (`meta extractor_failed`) on the generic fallback instead of silently posing as complete; the Theme page titles disclosure-only captures "Live capture (no tokens recorded)". Tests: new `tests/test_inspector_honesty.py` (13); inspector suites green, mypy 0 new.

- `_AdaptiveTabBar` relayouts on `FontChange` (no more detached add button / dead zone after font switches).

- Shared logging re-entry keeps `min(app, toolkit)` handler level so a second `setup_logging()` call can't silence the host's debug stream.

- `Window` -> `surface.background` token migration for missed painter reads, `token_family` lists, and CSD window-body defaults (`Window` kept as `get_color` fallback).

- **Timeline gutter debug traces (`[timeline-gutter]`)** — `SLI_TIMELINE_DEBUG=1` now logs the gutter/zoom ordering: zoom-commit entry, post-`setValue` clamp, `update_fixed_width` width step, synchronous band repaint with live-scrollbar drift flag, per-paint damage-vs-band hit, sticky-overlay arg-vs-live skew, host-scroll band, gutter-drag width. Each line carries `tick=N` so a ~1-frame gutter lag reads off the log order. Tests: `tests/test_timeline_gutter_debug.py` (gate-open fires + formats clean, gate-closed silent).

- **Timeline Phase 3 polish (no behavior change)** — single quantize contract documented on `viewport.pos_to_frame` (`frame_to_pos` now nearest-pixel `int(round())`); all paint/cull passes derive from the single `layout.DAMAGE_PAD` (ruler `±20/±50` literals removed, label overhang derived); per-row/per-tick `QColor`/`QPen` hoisted to per-paint locals and shared read-only `primitives._alpha_color`/`_pen_for` caches (double-paint deterministic); strip-chrome tokens verified split per theme with AA contrast. Tests: +44 (round-trip, damage singularity, determinism, contrast); full only 2 pre-existing `inspector_colors`, mypy 0 new.

- **Timeline lifecycle coherence (Phase 2 T-life)** — `_destroyed`/`isValid` gates on every commit/playhead/ingest/thumbnail entry (shared `interaction.is_alive`); symmetric show/teardown restores tooltip, playhead-easing, inner-scrollbar, and UiScale connections with registry-paired event filters that forget dead viewports on host change; `eventFilter` returns True when handled and only pings the settle gate (no re-entrant commit cascade); gutter drag commits exactly once on release with one synchronous band repaint (live assert removed); ingest explicitly freezes the tile aspect (`interaction.freeze_thumb_aspect`, in-place swaps re-freeze); prune keep-window from block units with batched linear inserts (same policy + 512 cap); hover hit-sets rebuild damage-independent post-paint (identical full/partial, consistent color/enum/scalar); track-kind/outline/row-rule tokens split per light/dark; tuning centralized into interaction constants. Tests: 11 tokens + 2 keyboard new; 144 targeted green, full only 2 pre-existing `inspector_colors`, mypy 0 new.

- **Timeline preview identity (Phase 1: T-paint + T-state)** — strip lookup is now exact-match only: new canonical `viewport.thumbnail_for_rep(rep)` (`None` on miss, no `bisect`, no `idx[0]`), consumed by `render.draw_thumbnail_strip` through one thin alias (temporary IDENTITY-SHIM removed at merge); missing reps paint a theme-token placeholder (`timeline.track.background`), never a neighbor pixmap; degenerate blocks `continue` instead of aborting the strip; `+1px` seam overdraw applies only while collapsed (never at 1:1). Strip geometry frozen at ingest: tile aspect derives once from snapshot size metadata (`16/9` fallback) and no longer tracks arrivals/evictions/pixmap dimensions; `calculate_min_zoom` uses `frame_span` like the logical width; zoom diff epsilons unified behind `state.ZOOM_DIFF_EPS` (`1e-4`); new block-unit `viewport.visible_strip_block_range` shared by prune/fetch derivations. Debug audit reports per-block `hit_exact`/`missing` and strip `exact`/`missing` counts. Tests: new `tests/test_thumbnail_identity.py` (8 identity contracts: distinct payloads, sparse/evicted → placeholder, zoom remap without cross-binding) + 11 state/window tests; timeline suites green, full suite only the 2 pre-existing `inspector_colors` fails, mypy 0 new.

- **Timeline single geometry + gutter unification (structural refactor waves A+B)** — lane centers now go through one `layout.row_center_y()` contract and paint through a single `primitives.draw_center_line()` QRectF primitive (no `int()` truncation of `.5` centers); cull uses one `layout.DAMAGE_PAD`; `group_toggle_hit` rebuilt on `visible_row_window` (signature frozen); gutter exposes `viewport.visible_row_gutter_window()` + `hover_points_for_rows()` + `clamp_gutter_width()` with drag traveling the frozen `TimelineViewportState` shape (commit cutover marked CUTOVER-C for the lifecycle wave); `viewport.tooltip_for_keyframe` is fail-open on missing color comps (no-alpha tracks no longer crash live paint). Tests: new `test_timeline_center_line.py`, `test_timeline_gutter.py`; timeline suites 85 passed, full suite only the 2 pre-existing `inspector_colors` fails.

- **Timeline lifecycle (structural refactor wave C-T)** — terminal `close()` teardown (UiScale/host-scrollbar/child disconnects, event-filter removal, destroyed-gate on deferred flush/settle), per-instance i18n only (construction no longer overwrites process-global hooks), thumbnail store bounded to visible window + margin (512 hard cap), deleted deprecated `resized`/`layoutSettled` signals (use `viewportChanged`/`viewportChangedState`), `_commitState` accepts `source="gutterDrag"` (viewport family only). Tests: `test_timeline_state.py` +11; timeline suites green, full suite only the 2 pre-existing `inspector_colors` fails, mypy 0 new.

- **TimelineWidget keyboard/a11y** — Up/Down yield to navigation (`event.ignore()`); PageUp/PageDown step 10 frames; bare Space emits new `playPauseRequested` signal (host wires it to `toggle_playback`; Space with modifiers untouched); Plus/Minus zoom ×1.25 about the viewport center; `AccessibleName`/`AccessibleDescription` set. Tests: `test_keyboard.py` +9.

- **Timeline thin-owner phase 2 (widget.py 1264 → 612 lines)** — zero behavior change. Zoom/state orchestration lives as plain widget-taking functions in `viewport.py` (`commit_zoom`, `current_state`/`commit_state`/`refresh_viewport_state`/`recompute_fitted_state`; single `_zoom_level` writer besides `__init__`; `get_pixels_per_second` delegates to the single pps formula; `set_zoom`/`set_pps` `anchor` validated and forwarded; `fit_view` commits via `_commitState(source="fitView")`; viewport leg of the layout↔viewport import cycle broken). Row geometry is single-sourced via `layout.iter_row_rects` (kills the ×3 y-accumulation loops); group geometry lives in `layout` (`group_key`, `is_group_collapsed`, `toggle_group_collapsed`, `group_header_rect`, `group_chevron_rect`, `group_accent_color`) with same-named one-line widget delegators; widget gutter copy deleted (canonical `viewport.gutter_band_rect`); `set_data`/thumbnail-prune/playhead/geometry/settle/scroll/flush/lifecycle bodies moved to `interaction.*` (16 dead wrappers deleted after zero-caller proof; `keyPressEvent` untouched for the keys-a11y follow-up). Group/ruler wash alphas promoted to theme tokens (`timeline.group.wash.track/first/channel.alpha`, `timeline.ruler.minor.tick.alpha`) with identical per-theme defaults, resolved through `timeline_alpha` (render helper collapsed onto it). Tests: unified-commit, anchor-variant, pps-edge, wash-override, color-setter suites; timeline 163 passed, full suite only the 2 pre-existing `inspector_colors` fails, mypy 0 new. Docs: `CHARTS_API`/`API_CATALOG` TimelineWidget sections refreshed to the real API.

- **Timeline Phase 4D API** — new `TimelineDataSource` Protocol + `set_data(source=...)` overload (explicit args win, fail-open legacy), public `set_zoom()`/`set_pps()` (clamp/commit/anchor-center, silent no-change), per-lane `lane_value_color` delegate hook on `TimelineCallbacks` honored by `theme.track_value_color` (explicit accent > delegate > kind token > widget accent, fail-open), `timeline.center.line` split per theme (light #696B77 / dark #BEBEC4, both >= 3.0:1 vs lane_bg), widget-side thumbnail window contract tests. Keyboard/a11y surface specified (Up/Down yield, PageUp/PageDown ±10, Space playPauseRequested, +/- zoom) — key handling + AccessibleName land as follow-up (needs NavigationSection design + host play behavior).

- **Dialog auto-size settles synchronously (qt-selfsizing T2)** — `auto_size_dialog` derived the dialog size from its content hint (`resize` from `sizeHint`) with no synchronous settle (bare `singleShot(0)`): the widget and its contents disagreed for the first frame. New synchronous core `apply_auto_size(dialog, min_w, min_h)` (also exported from `sli_ui_toolkit.ui.dialogs`): refreshes child hints first so `adjustSize()`/`sizeHint()` see current state, resizes from the fresh hint, re-syncs group frames (each `StyledGroupFrame` parent now ends with `settle_layout`), then settles the dialog layout in the same call. `auto_size_dialog` applies it synchronously when the dialog is already visible/polished and only defers while hidden (hints invalid); the deferred leg carries a torn-down guard. Tests: new `tests/ui/test_layout_settle_t2_dialogs.py` (5: grow/shrink same-call agreement incl. minimums, hidden-deferred preservation, core direct — 4 fail pre-fix).

- **Inspector pages settle on stack resize / tab switch (qt-selfsizing T2)** — `QStackedWidget` only lays out its current page, so hidden section pages kept creation-time internals (a 640x480 scroll area inside a resized page — reproduced live) and flashed one stale frame on switch. Both sync legs (`_InspectionPane.eventFilter` on stack resizes, `_on_sidebar_row` on switches) now end with `settle_layout(page, scroll_area)` — settling the page, a different widget than the watched stack, never inside anyone's own `resizeEvent`. Tests: new `tests/ui/test_layout_settle_t2_inspector_view.py` (3: hidden-page grow/shrink same-call agreement, desynced-switch agreement — all 3 fail pre-fix).

- **Timeline playhead without `updateState` spam** — smoothing is a `QVariantAnimation` value interpolator; the target-less `QPropertyAnimation` spammed `Changing state of an animation without target` on every start/stop.

- **Timeline curve center line stays visible** — drawn after the keyframe segments instead of under them (the 1.5px curve + dots buried it); lane substrate (light) is now grayish instead of near-white.

- **Timeline strip blocks overlap by 1px** — adjacent thumbnail draws now share one pixel so DPR rounding / smoothing fringes can no longer leave static background slivers at block seams (they do not scale with zoom, unlike content). Layout (`strip_block_layout`) stays exactly tiled; the neighbor simply wins the shared pixel.

- **Timeline strip debug audits its own coverage** — the `draw_strip` paint-debug block now logs per-block drawn rects (`block x/w drawn=`, full precision) plus a `strip_coverage` line (visible span vs union of drawn rects with explicit gap list), so background-showing gaps are distinguishable from dark scene content by geometry. Same change fixes the `draw_strip` format/args mismatch (`blocks=%s` without the arg crashed every paint's logging handler) and adds a regression test that formats every captured timeline record.

- **Timeline thumbnail strip uses fixed-width blocks (NLE-style)** — `draw_w` no longer oscillates `~base..base+slot` as the collapse quantum (`ceil(base/slot)`) crosses steps on zoom; while collapsed every block is exactly `base_tile` wide (zoom changes frames-per-block only), zoomed past 1:1 each block is exactly one slot wide. Paint (`render.draw_thumbnail_strip`) and generation priority (`viewport.get_visible_thumbnail_frame_indices`) now share one `viewport.strip_block_layout` helper, so both always agree; the `draw_strip` debug line reports `fpb` (frames per block) instead of the removed `step`.

- **`SimpleOptionsFlyout.hide` no longer kicks an already-active window** — focus restore now skips `activateWindow()` when `win.isActiveWindow()` (keeps `setFocus()`), so closing a flyout over the active host no longer costs a Wayland busy-cursor frame. Satisfies the host `test_no_unconditional_activation` contract.

- **`NavigationManager` focus-ring on new tab** — `ToolbarRowsSection`/`IconListNavSection` `focus_first` and bootstrap now respect mouse vs keyboard modality via `current_focus_reason()` (`MouseFocusReason` vs `OtherFocusReason`). Opening a tab with a mouse click (session picker) no longer lights up the ring; keyboard opens still do. Previously `OtherFocusReason` was unconditional.

- **`AdaptiveTabStrip`/`_AdaptiveTabBar` tab switching requires Enter** — `Left`/`Right`/`Home`/`End` now move a separate keyboard-focused index (`_focused_index`) with modality preserved, `Enter`/`Space` activates (`setCurrentIndex`). `Delete`/`Backspace` closes the focused tab. Focus ring follows `_focusedTab()` when `hasFocus() && _keyboard_focus`. Mouse clicks still switch immediately.

- **`HelpDialog` focus consistency** — `IconListWidget` `OverlayScrollArea` was `StrongFocus` and was picked as navigable candidate by `AutoNavigationSection`, causing `Right` from left list to land on the scroll area instead of content hub cards; now `NoFocus` (incl. viewport). `HelpDialog._restore_focus_after_window_change` now preserves exact left sub-target (`search` vs `current_row_button`) via `NavigationManager.focus_section_for_owner` + direct `current_row_button` fallback, instead of always jumping to `QLineEdit`. `HelpDialog` Left from content now lands on selected row, not search.

- **`HelpDocumentView` TOC keyboard navigation** — `_LinkLabel` (TOC entries) were `NoFocus` (`Label` default) so `help-content` `AutoNavigationSection` had zero `StrongFocus` candidates on document pages, `Right` from sidebar was consumed but moved nowhere (later seen as `OverlayScrollArea` focus). Now `StrongFocus` + `focusIn/Out` ring + `Enter/Space` activation + `paintEvent` focus rectangle, so document TOC is navigable via `Up/Down`/`Left`/`Right`.

- **`HelpDialog` focus loss on close** — `hideEvent`/`closeEvent` left `QApplication.focusWidget() → None` after `HelpDialogWindow` lost focus (`23:42:16:980`), because external focus (`CsdMenuRow`/`MainWindow`) was cleared by `SimpleOptionsFlyout` hide before Help opened and never saved. Now `showEvent` saves `_external_prev_focus`/`_external_prev_window` (incl. `NavigationManager.last_keyboard_focus` fallback) and `hideEvent` restores it with `OtherFocusReason` + `activateWindow`, so closing Help never leaves `None`.

- **`AutoNavigationSection` crash on stale Help sidebar** — `HelpDialog._sync_sidebar` `clear()` deletes old `Button`s but `Auto._cached_rows_widgets` kept deleted `C++` pointers; `Key_Down` from `HelpSearchField` on next row did `min(target_row, key=lambda w: w.mapToGlobal(...))` on deleted `Button` → `RuntimeError: Internal C++ object (Button) already deleted` (`navigation_sections.py:589`, лог `23:49:46:925`). Now `_auto_rows` filters `shiboken6.isValid`/`isVisible`/`isEnabled`, `navigate`/`focus_first`/`focus_last` re-scan and filter target rows, `mapToGlobal` wrapped in `try/except`, so stale cache self-heals without crash.

- **`IconActionFlyout` crash on deleted layout** — `update_state()` called
  `h_layout.invalidate()` on a freed `QHBoxLayout` when a host
  `store.state_changed` observer (e.g.
  `magnifier_color_controls.py:251` `_on_store_state_changed`) was still
  connected at app shutdown (Python wrapper kept alive by the bound-method
  signal connection). Now `update_state` guards `self`, `h_layout` and
  `container` with `sip.isValid` + `try/except RuntimeError` before any
  layout touch; `set_actions` and `_on_scale_changed` also guard layout
  validity (same class as the 4.1.0 `AutoNavigationSection` / 4.2.1
  stale-button fixes, but for the layout object).

- **`IconActionFlyout` crash on stale action buttons** — a host signal
  connection (e.g. a store `state_changed` observer) can keep the flyout's
  Python wrapper alive past its buttons' C++ deletion (parent teardown or
  `set_actions` `deleteLater` processed by the event loop). `set_action_state`
  then hit `button.setVisible(...)` on a freed `Button` →
  `RuntimeError: Internal C++ object (Button) already deleted`
  (`magnifier_color_controls.py` `_on_store_state_changed` → `update_state`).
  Now `set_action_state`, `_on_scale_changed` and the `set_actions` cleanup
  loop guard every cached button with `sip.isValid` and self-heal the
  action dicts via `_purge_action` (same pattern as the 4.1.0
  `AutoNavigationSection` stale-row fix).

- **`DragDropOverlay` dark text in all themes** — `HighlightedText` alias resolves to `surface.background` (white in light, dark gray in dark) so text/border were dark on semi-transparent blue in both themes and did not react to theme toggle. Now text/border are forced to white (`#ffffff`) with luminance check fallback, `ThemeManager.theme_changed` triggers `update()`, so overlay is readable and theme-reactive in light and dark.

- **`DragDropOverlay` not disappearing after drop until image loads** — `WindowEventHandler.handle_drop` hid the overlay via deferred `singleShot(0)` which raced with the also-deferred `load_images_from_paths`; overlay stayed visible until decode finished. Now hides synchronously via direct `_safe_update_drag_overlays(False)`.

- **`OverlayScrollArea` no longer holds a dead gutter when content fits** — `reserve_scrollbar_space=True` now adds the viewport right margin only while the native scrollbar range is non-empty (`maximum > minimum`). Lists with fewer rows than the visible limit (e.g. `ListPanel` capsules below `MAX_VISIBLE_ITEMS`) get the full viewport width; the gutter appears only once content actually overflows. Safe against oscillation: the vertical range depends on height only, so a width change cannot flip it back.

- **`VirtualListController` symmetric content height** — `_content_height` / `_max_scroll` now mirror the top `y_margin` below the last widget (which contributes its widget height, not a full pitch), so the last row no longer hugs the content's bottom edge. Identical numbers for the default (`y_margin=0`, no separate widget height). `ListPanel` sizing matches: panel heights are content + own chrome, the scroll area gets the chrome subtracted, so the viewport lands exactly on the content with no stretch band.

- **`ListPanel` rowsyncs widget height on rebuild** — new `VirtualListController.set_widget_height` (plus `ListPanel._sync_row_metrics` calling it alongside pitch/margins on rebuild, sync, and scale change). Previously only the pitch was updated, so rows repopulated at a new anchor height kept the construction height: the content overflowed by the delta and a scrollbar appeared over a one-row list.

- **`VirtualListController` no longer double-applies the scroll offset** — rows are positioned at absolute content coordinates; Qt already moves the content widget by the native scrollbar value, so subtracting the offset again scrolled every list at 2x and parked ~2 pitches of dead space under the last row at max scroll (9-row dump: last visible bottom 167 of 237). `index_at` hit-testing adjusted to the same absolute coordinates; `ensure_visible` now measures the true widget bottom (+ bottom inset on the last row). `RowPool.scroll_offset` stays for non-Qt-scrolled hosts (ComboBox overlay).

- **`Button.setHoverActive(True)` actually activates hover** — the method only implemented the `False` branch, so `HoverCoordinator`-driven activation (widget slid under a stationary cursor, flyout opened under it, drags) silently never lit: e.g. `+`/`-` buttons in virtualized lists showed no hover overlay. The `True` branch derives the position from the live cursor and lights the exact region (idempotent, no repaint storm); direct `Enter` behavior unchanged.

- **`ToastNotification.hide_and_close` now destroys** — previously `hide()` + `close()` on a parented widget only hid it, so the manager's `destroyed→pop` registry exit never fired and closed toasts (plus their `theme_changed` connections) leaked. The toast now sets `WA_DeleteOnClose` and `hide_and_close` does `hide()` + `deleteLater()` (idempotent via `_closing`); `close_toast` no longer pops directly so `destroyed→pop` is the single registry exit, and `update_toast` after close is a no-op instead of resurrecting the toast via `show()`.

- **Toast anchor guards narrowed** — `set_anchor`, `_toast_max_width`, `_position_toasts`, `eventFilter` and the `ToastManager` constructor now use null/`shiboken6.isValid` guards instead of broad `except pass`, so a dead anchor can no longer silently misposition the stack.

- **Focus-ring modality unified on input device, not `FocusReason`** — `NavigationManager.resolve()` / `is_keyboard_focus()` / `resolve_keyboard_focus()` is now the single resolver: the source of truth is the input device (`MouseButtonPress` → `False`, `KeyPress` → `True`), `Qt.FocusReason` is only a documented hint. All `focusInEvent` (`Button`, `Slider`, `_AdaptiveTabBar`, `BaseFlyout`, `HelpDocumentView`), `AutoPreview` `FocusIn` and anchor readers migrated; the `ActiveWindow` special case and `ring-preserve` safeguard in `Button` are subsumed by the flag semantics. Qt-generated `Tab`/`ActiveWindow`/`Other` (focus-proxy steals, fade re-shows, window activation) on a mouse history no longer lights the ring; programmatic `Mouse`-steal during keyboard navigation still preserves it. Covered by `tests/test_focus_ring_resolver.py` (reason×input matrix + AST guard against reason-tuple drift).

- `API_CATALOG.md`: removed the `OutputPathSection` row — the class was
  deliberately removed (see the "Removed" entry below in this same file)
  but the catalog row and Reuse Guidance mention were never cleaned up,
  so the doc pointed at a non-importable name.

- `API_CATALOG.md`: `RatingItem` renamed to `RatingListItem` (the actual
  class name in source) and `SunburstSegmentData`'s documented fields
  corrected from `span_angle`/`segment_id` to the real `end_angle`/
  `node_id` — both were stale from earlier renames.

- `AGENTS.md`: dropped the rule about keeping `src/sli_ui_toolkit.egg-info/`
  in sync — it's a `.gitignore`d local build artifact, never committed, so
  the instruction referred to files that don't exist in the repo.

- `config.py`'s `resolve_overlay_layer` / `create_rating_gesture` /
  `get_dragdrop_service` now log a `WARNING` with the original traceback
  before falling back on a host-callback exception, instead of swallowing
  it with a bare `except Exception: return None`. A broken
  `overlay_resolver`/`rating_gesture_factory`/`dragdrop_service_getter`
  used to degrade silently to "no overlay"/etc. with nothing in the logs
  explaining why.

- `attach_in_window_widget` no longer re-parents a flyout into an overlay
  host that lives in a *different top-level window* than its anchor.
  Host overlay resolvers typically walk up the QObject chain, so a flyout
  anchored inside a dialog whose QObject parent is the main window used to
  be re-parented to the main window's overlay layer — and Qt paints that
  child *under* the dialog, making the flyout invisible (only the part
  sticking out past the dialog edge showed up, looking like a stray popup
  in the host window's corner). In-window flyouts now keep the same
  invariant the combo dropdown always had: a plain child of the anchor's
  own window. Found via ImgSLI's slider value hint in the Settings dialog.

- Fenced code blocks in document mode (`TextView.set_markdown` / help
  pages / UI-inspector text views) now paint their rounded background box
  exactly once per block instead of once per line fragment. Every line of a
  block shares the same `code_box`, and the `help.code.background` token is
  semi-transparent — the repeated strokes accumulated alpha, so a block's
  shade depended on how many lines it had (1-line blocks nearly
  indistinguishable from the page background, long blocks dark).

- Text selection is now ONE shared system (`text_view/selection.py`:
  `SelectionState` core + `TextSelection`/`DocumentSelection` bindings)
  used by code mode, document mode AND the help-document canvas — the
  multi-click chain, drag threshold and extend logic were triplicated
  with divergent behavior. Document mode gained the same multi-click
  selection as code mode (double-click word, triple-click paragraph/
  segment, drag extends word-/segment-wise), so the UI inspector's Docs
  and Code sections select text identically; the help canvas's 4th-rapid-
  click now starts a fresh chain like everywhere else. Triple-click inside
  a fenced code block now selects the current line (like the code editor)
  instead of the whole fence — a code block is one text-index segment, and
  `segment_bounds_at_offset` resolves multi-line segments to the line at
  the offset.

- Code-mode multi-click chain: the same-spot test now runs in widget
  PIXELS (Qt's double-click distance), not in `(line, col)` space — a
  click on line 2 followed by a click on line 1 used to count as a
  double-click and select a word instead of moving the caret.

- The text caret is hidden while a selection is active (it used to ride
  inside the selected range during a drag and blink on top of the
  highlight); it reappears when the selection is cleared.

- Line-mode selection dragged UP no longer drops the top line: the
  normalized interval put the focus line at its END, so the top boundary
  painted empty and the selection was one line short of the drag
  position. Both boundary lines are now kept whole (keyboard Shift+
  arrow column edges are untouched).

- `TextView` no longer expands to a fixed content-derived size: the canvas
  pins its content height as a MINIMUM and `widgetResizable(True)` makes
  the scroll area stretch it to the viewport (the view flexes with the
  window; long content scrolls internally). The document layout now always
  recomputes at the real canvas width — a pane rendered while the window
  is hidden (e.g. the inspector's first Docs section) could previously
  stay laid out at a stale 1px width, producing an absurdly tall column
  instead of wrapped text. The inspector's Code section keeps filling the
  page (the editor now stretches in its page layout instead of relying on
  the canvas's old fixed-height sizeHint; the height clamp is unchanged),
  so both the Code and Docs areas follow the window and scroll internally.

- `ui/inspector/code/__init__.py` is now a thin package init: the
  `CodeSectionEditor` implementation moved to `code/editor.py` (the
  package previously carried ~830 lines of implementation in its
  `__init__.py`; the public imports `CodeSectionEditor` /
  `build_code_section` are unchanged).

- `_compute_aligned_top_left` (`BaseFlyout.show_aligned`'s placement math)
  used an `if`/`elif` chain across the vertical and horizontal clearance
  push, so a true corner-to-corner anchor (`anchor_point` and
  `flyout_point` differing on *both* axes, e.g. `"top-left"` /
  `"bottom-right"`) only ever got the offset gap on whichever axis the
  chain reached first (vertical, always, since that check came first) —
  the other axis stayed flush against the anchor with zero gap. Now two
  independent `if` blocks, so both axes get `offset` clearance on a
  diagonal anchor. Non-corner callers (anchor/flyout sharing an axis, e.g.
  `"bottom-center"` / `"top-center"`) are unaffected — the block for the
  shared axis never had a differing condition to fire. Found via ImgSLI's
  `FontSettingsFlyout.show_top_left_of` (`"top-left"`/`"bottom-right"`)
  sitting flush against its anchor button horizontally; also fixes the
  same flush edge on multi-compare's `"bottom-right"`/`"top-left"` variant
  of the same flyout.

- `BaseFlyout.hide()` unconditionally called `window.activateWindow()` /
  `.setFocus()` whenever the host window wasn't the active window at close
  time (see `restore_focus_on_hide()`). For a purely hover-driven flyout
  (opens/closes just from the cursor passing over its trigger, no click),
  this fired even while the host app was in the background with OS focus
  elsewhere, and `activateWindow()` on an inactive window reads to the WM
  as an activation request — surfacing as an unsolicited taskbar flash /
  "app wants attention" hint, not an actual focus steal. `show()` now
  records whether the window was already active at open time
  (`_window_active_on_show`); `hide()` only restores focus if it was —
  i.e. only when the window genuinely lost activation during the flyout's
  own lifetime (e.g. to a nested dialog), never when it was inactive to
  begin with. Found via ImgSLI's slider-hint and magnifier-settings hover
  flyouts triggering attention requests while the app sat in the
  background.

- `AnchoredFlyoutAutoHide._on_timeout` only ever treated two spots as "still
  interacting, don't hide" — the flyout's own body and its anchor widget's
  rect. A flyout hosting a combo box whose own dropdown opens well outside
  both (e.g. a wide list popping up below a combo that lives inside the
  flyout's content) would auto-hide the parent right out from under an
  in-progress pick the moment the cursor reached that dropdown, or shortly
  after closing it (cursor left in empty space, nowhere near either safe
  zone). Now also checks `FlyoutManager.linked_children(flyout)` — any
  flyout `.link()`-ed as this one's child counts as inside too while it's
  visible. Found via ImgSLI's magnifier-settings hover flyout hosting an
  interpolation-method dropdown.

- `UiFont.apply(widget, **overrides)` (what `apply_ui_font()` calls) now
  keeps `widget` in sync with any *future* real application font change
  (`font_changed`) using the same `overrides`, instead of only resolving
  the font once at the call site. `resolve()` reads
  `QApplication.font()` at the exact moment it runs, and
  `QWidget.setFont()` marks `WA_SetFont`, so Qt never retroactively
  re-cascades a later `ApplicationFontChange` onto that widget on its
  own — a plain widget (e.g. a bare `QLabel`) constructed before a host
  finishes its own startup font correction could bake in whatever
  transient fallback font was active at that moment and never recover.
  `Label` already covered itself the same way internally (its own
  `font_changed`-connected `_apply_style`); this generalizes the same
  protection to every other `apply()` caller, so callers don't each need
  their own `font_changed` plumbing. Disconnects itself via
  `widget.destroyed` rather than leaving a dangling connection to a
  freed C++ object. Found via a real host bug: a `QLabel` baked in a
  10pt fallback face at construction while the app's real UI font (12pt)
  was already/about to be set moments later in the same startup
  sequence, and nothing ever re-synced it afterward except an unrelated
  full-widget-tree unpolish+polish pass happening to run for a different
  reason.

- Flyout layer/rule system self-review turned up four gaps between what
  the four phases above claimed and what they actually guaranteed; all
  four are now closed (see "Gaps found and fixed" in
  `docs/dev/FLYOUT_LAYER_SYSTEM_PLAN.md` for detail):
  - `ensure_overlay_stacking` stacked same-layer flyouts in whatever order
    the internal `set` happened to iterate, not open order as documented —
    now uses a `_registration_order` counter as a deterministic tie-break.
  - `GroupShowPolicy.coexists_with` ignored `parent` inheritance — a group
    declared via `define_group(child, parent=X)` didn't inherit `X`'s
    coexistence exceptions even though it inherited `X`'s other rules; now
    resolved through the same parent chain.
  - The "click inside a linked child doesn't dismiss the parent" guarantee
    from phase 3 had no regression test; added one.
  - `ChainShowPolicy`'s AND-combine/priority-order contract had only been
    exercised with two synthetic policies; added a 3-policy composition
    test shaped like a realistic host stack.

- `CustomTitleBar._hide_active_flyouts` (the Resize/Move sweep that keeps
  CSD File/Help menus from looking like a no-op when opening them resizes
  the host) special-cased `flyout_group == "context_menu"` but hid every
  *other* visible flyout unconditionally, ignoring `pinned=True` entirely —
  unlike every other auto-dismiss path in `FlyoutManager`
  (`_close_flyouts_with_moved_anchors`, `_dismiss_passive`), which already
  exempt pinned flyouts. A host whose window resizes when an unrelated
  panel opens (or when a context menu attaches/detaches from the overlay
  layer) would see its pinned HUDs vanish. Now skips `pinned` flyouts too.

- `IconListWidget.refresh_icons()` rebuilt row icon pixmaps on theme change
  but never reapplied the checked row's foreground tint (`_update_row_fg`) —
  so after a theme switch, a checked row's icon/text color only picked up
  the new theme once you re-selected some row, not immediately. Now called
  alongside the pixmap refresh.

- `CustomLineEdit` underline sat ~0.75px above the widget's bottom edge,
  leaving a visible gap that `Button`'s underline doesn't have. Both share
  the same `draw_bottom_underline` painter, but the underline geometry
  rewrite (see "Changed" below) switched from a stroke *centered* on
  `rect.bottom() - vertical_offset` to a band drawn entirely *above* that
  line — so the old default `vertical_offset=0.75` went from "half the
  stroke still reaches the edge" to "the whole band stops short of it".
  `Button`'s underline layer already always passed `vertical_offset=0.0`;
  `CustomLineEdit` never set it and inherited the now-visible default.
  Fixed by passing `vertical_offset=0.0` in `CustomLineEdit`'s two
  `UnderlineConfig` calls (focused/unfocused), matching `Button`.

- `BaseFlyout.show_aligned(offset=...)`: the visible gap between anchor and
  flyout was always `offset + SHADOW_RADIUS` px, not `offset` px as
  documented — `_compute_aligned_top_left` added the shadow-halo clearance
  *on top of* the caller's offset instead of only enforcing it as a floor.
  With `SHADOW_RADIUS=8` and typical call sites passing `offset=5..10`, the
  real gap ended up roughly double what was requested. Now
  `clearance = max(offset, shadow_radius)`, so `offset` is honored exactly
  once it's already enough to clear the halo on its own, and only falls back
  to `shadow_radius` when `offset` is smaller than that.

- `Button` underline tip fade: no longer uses
  `CompositionMode_DestinationIn` to fade the tip to transparent. That mode
  reduces the *destination surface's own alpha*, not just the blended color —
  on an opaque top-level window this can genuinely punch translucent holes
  into the window's backing store rather than just visually blending the
  underline color into its (already-opaque) background. Normally masked by
  whatever repaints over it next, but visible as the desktop/window-behind
  bleeding through at the underline's tip once a repaint happens outside the
  usual path (most reliably reproduced by defocusing the window). Replaced
  with two plain `SourceOver` fills (solid region + a same-color
  transparent-to-opaque gradient over just the tip), which never touches the
  destination's existing alpha.

- `IconListWidget` content shifted sideways when the vertical scrollbar
  appeared/disappeared (the `ScrollBarAsNeeded` platform bar shrank the
  viewport, reflowing the rows). The nav list now uses `OverlayScrollArea`
  with `reserve_scrollbar_space=False`: a floating minimal scrollbar that
  takes no layout space, so the content width never changes. The bar paints
  nothing when there is nothing to scroll.
  `enable_minimal_scrollbar()` is now a no-op (kept for API compatibility —
  the floating bar is always in use).

- CSD windows could show a rectangular corner inside the rounded
  silhouette: the window's transparent corner zone stayed transparent only
  while no opaque child painted its square corners over it, and that
  contract was implicit (the UI inspector's `TopTabPane` left square
  bottom corners in the rounded window). `sync_csd_chrome` now enforces it
  systematically — `_mask_edge_hosts` masks every direct child that reaches
  a rounded corner zone (bottom → `apply_bottom_rounded_mask`, top →
  `apply_top_rounded_mask`, both → `apply_rounded_window_mask`; the title
  bar and the background layer are skipped because they paint the AA
  silhouette themselves). Hosts no longer need per-window masking code.

- UI inspector: section pages (and their scroll areas/content) could stay
  at their creation size (640×480) while the window grew or shrank —
  `_InspectionPane` now forces the current page to the stack's size on
  every stack resize, so the content always follows the window.

- UI inspector: REF rows could wedge the section content wider than the
  scroll viewport — the button text was the raw `str(widget)`
  (`"<PySide6.QtWidgets.X object at 0x...>"`, ~560 px). REF buttons now
  show `ClassName#objectName`, are bounded with elide (full repr in the
  tooltip), and value/title labels elide.

- UI inspector: the source/docs path buttons did not resize with the
  window; they now use the `text_fit` Button mode (below) and show the
  full path with a marquee when it overflows.

- **Inspector Code section showed the whole ancestor class for bare
  `QWidget` containers** — selecting an anonymous `QWidget` (e.g.
  `ScrollableDialogPage.content_widget`) loaded the entire app ancestor
  class (the whole `SettingsDialog`) into the Code editor. The fallback now
  locates the widget's own creation site — the enclosing function whose
  line references the widget by objectName or by an instance attribute on
  its parent chain (searched in the ancestor's file and the files its
  module imports) — and shows only that region, with the rest of the file
  collapsed into the usual gap rows. Apply stays disabled for such
  function-only regions (there is no class to hot-patch); Save still
  rewrites the file.

- **`ScrollableDialogPage` scroll surface painted the raw QPalette Window
  role instead of the dialog surface token** — the viewport and content
  widget are stock `QWidget`s; with a host QSS active they auto-fill the
  `Window` role, which hosts keep darker than `dialog.background` (the
  app's dark palette: `Window` `#1e1e1e` vs `dialog.background` `#2b2b2b`),
  so the empty page area rendered near-black against the gray panels. The
  page now sets the surface as a widget-level `background-color` stylesheet
  on the scroll area, resolved from the `dialog.background` token and
  re-tinted on `theme_changed`. (A per-widget palette is not enough:
  `QStyle::polish` at `show()` — and on any host stylesheet re-apply —
  resets widget palettes to the app palette; a widget stylesheet survives.)

- **Inspector Colors section added** — the pane's new **Colors** page shows
  the selected widget's background / text / border colors and WHERE each
  comes from: matched QSS rules (selector + value, with a button opening
  the QSS file at the rule's line), the effective palette role +
  `autoFillBackground` (with the first painting ancestor for transparent
  containers), the ThemeManager tokens behind the values (reverse lookup,
  app-defined tokens first, each with a button opening `themes.json` at the
  token's line), custom `paintEvent` detection, and paint-relevant widget
  flags.

- **`HelpDocumentView` painted on the near-black QPalette Window role** —
  the view is a transparent custom widget inside host scroll areas; stock
  `QScrollArea`/viewport auto-fill the `Window` role, which hosts keep
  darker than the dialog surface token (dark `Window` `#1e1e1e` vs
  `dialog.background` `#2b2b2b`), so the document rendered on a black
  substrate. The view now paints its own surface from the
  `dialog.background` token in `paintEvent` (same explicit-paint pattern as
  `_SurfaceWidget`), re-read on `theme_changed`.

- **`MarkdownHelpDialog` help body rendered on the `Window` role** — the
  content scroll area is now a `SurfaceScrollArea`, so the body surface
  reads `dialog.background` like the shell panels instead of the darker
  `Window` fill (same black-substrate mechanism as `ScrollableDialogPage` /
  `HelpDocumentView`, which already painted their surfaces).

- **`TextView` viewport rendered on the `Window` role** — the viewport and
  the text canvas are now pinned transparent by default, so the host
  surface shows behind the frame overlay (`_paint_frame` draws border only,
  no fill); `set_panel_fill(color)` still paints the raised rounded-panel
  well (it clears the transparency pin), and `set_panel_fill(None)`
  restores the transparent default.

- **`CalendarWidget` surface fell back to the `Window` role** — the widget
  now paints its own surface from the resolved `dialog.background`
  (`self._bg`) in `paintEvent` (the view stack, the views and the day
  buttons are transparent, so the fill shows through them), re-painted on
  `theme_changed` and on `set_colors`.

- **`BaseDialog` surface fell back to the `Window` role** — `paintEvent`
  now fills the dialog surface from the `dialog.background` token (mirrors
  `MarkdownHelpDialog.paintEvent`), re-read on `theme_changed`.

- **`ProcessConsoleWidget` surface fell back to the `Window` role** — the
  widget paints its own surface from the `dialog.background` token in
  `paintEvent` (same pattern as `_SurfaceWidget`), re-read in
  `_apply_styles`; the gaps around the output/input rows no longer read
  darker than the dialog surface. The `QTextEdit` QSS styling is unchanged.

- **Theme alias table removed** — `ThemeManager` no longer remaps token
  names (`ALIAS`, `theme_aliases.json`, `register_aliases` are gone):
  every `get_color`/`try_get_color` resolves the requested key directly
  from the registered palette. Previously text/foreground tokens
  (`list_item.text.normal`, `HighlightedText`, `help.nav.selected.text`)
  and chrome tokens (`slider.thumb.outer`, `switch.knob.on`, `Window`,
  `label.image.background`, …) were silently redirected to `surface.*`
  backgrounds, so explicit palette values were ignored
  (dark-on-dark list names, dark knobs/thumbs, dark selected text).
  Hosts must use canonical token names; `tests/test_no_theme_aliases.py`
  fails the suite on any reintroduced remapping.

- `BackgroundLayer`: fixed a regression where `is_subregion` evaluated to `True` for standard single-region buttons due to default hit-testing paths, causing outer button borders to be skipped. `is_subregion` now correctly evaluates `False` for standard single-region buttons so that specified outer borders (e.g. `variant="surface"` or `override_border_color`) are stroked without adding unintended borders to standard/ghost buttons.

- `region_at`: documented that `z_index` is sorted `reverse=True`, so assigning a
  high `z_index` to any region makes it win the hit-test over all other regions whose
  `rect_fn` returns the same (or overlapping) rect — even when their `path_fn` areas
  are non-overlapping. Use `z_index=0` for mutually-exclusive `path_fn` regions;
  priority is only needed when paths genuinely overlap.

- **Timeline sticky gutter no longer slides a frame behind on scroll sets** — the gutter is painted in content coords at `gx=scroll_offset` while every horizontal `setValue` moves the content widget window synchronously (Qt `scrollContentsBy`) and all correction paints were async `update()`. `_flush_wheel_zoom` now issues one synchronous band-only `repaint()` (`[scroll, scroll+LEFT_GUTTER+2] x [0, footer_top]` via the new `gutter_band_rect_for_scroll(widget, scroll)` helper in `timeline_widget/widget.py`) right after the programmatic scrollbar set, and `_on_host_scroll`'s scroll-changed path unions the same band into the damage for signals-live paths. Budget unchanged (one commit + one sync band repaint per coalesced window), emit contract / `fit_view` / strip layout untouched.

### Docs

- **QSS hard rule documented** — `AGENTS.md` and
  `docs/dev/DESIGN_LANGUAGE.md` now state explicitly that toolkit widgets
  are never styled via QSS (`setStyleSheet`); the painter pipeline owns all
  visual output. QSS templates (`register_qss_path`, `@token` sheets)
  remain a host-facing path for native/stock Qt widgets only.

## 3.1.11

### Fixed
- Headless-CI double-click test coordinates were flaky; the probe now hits the widget's real centre instead of a display-dependent offset.

## 3.1.10

### Fixed
- `Button.sizeHint()` forwarding after the MRO change (the custom button lost its content-derived size hint).
- PySide6 multiple-inheritance memory corruption that could crash a dangling-widget test.

## 3.1.9

### Fixed
- Qt 6 `setFontFamily` deprecation warning.
- Windows QPainter access violations in the underline painter: `QPen` is out of the paint path (`fillPath`/`fillRect` instead).
- Crashing tapered arc: the manual segment loop was replaced with a `QLinearGradient` arc so the pen/brush cannot be GC'd mid-paint.
- `paintEvent` save/restore is now wrapped defensively in `Button` and `CustomLineEdit`.

## 3.1.8

### Fixed
- `QPen` GC access violation in `draw_bottom_underline`: the painter state is saved/restored around the call.

## 3.1.7

### Fixed
- Windows QPainter access violation in `Button.paintEvent`.

## 3.1.6-1.1.11

### Fixed
- Resolved cascading issues with tests, painters, and widget creation/deletion in environments other than the development environment (Linux Mutter/Wayland).
- The toolkit is now guaranteed not to crash on GitHub Windows CI servers and Flatpak build servers.

## 3.1.5

### Added
- Process-wide button feedback API (parallel setters):
  `set_ripple_duration_ms` / `get_ripple_duration_ms` and
  `set_default_defer_click` / `get_default_defer_click`, plus
  `DEFER_CLICK_AWAIT_RIPPLE` (`"ripple"`). Also accepted by
  `configure_toolkit(ripple_duration_ms=..., default_defer_click=...)`.
- `Button(defer_click=None)` inherits the process default (library default
  remains synchronous `False`).
- `defer_click` now delays `regionClicked` as well as `clicked` (needed for
  multi-region create-cards that wire `regionClicked`).
- `translatable_text` / `tooltip` / `placeholder` / `callback` accept
  `defer_when_hidden=True`: language updates for off-screen widgets (e.g.
  stacked workspace pages) wait until the next `Show` event.

### Changed
- `ThemeManager.set_theme(..., await_ripples=True)` (default) defers the
  blocking QSS/polish apply until any active button ripple finishes, so the
  wave is not frozen mid-frame. Top-levels hosting an active ripple are also
  skipped by `suspend_widget_updates`.
- `Button.defer_click` accepts `bool | int`: `True` = next tick, `int` = delay
  in ms (use `RippleEffect.DURATION_MS`). `Button.set_defer_click()` setter.
- `RippleEffect.remaining_ms()` and public `RippleEffect` export on
  `sli_ui_toolkit.widgets`.
- `Label`: `theme_changed` only recolors (palette); full font/geometry rebuild
  stays on font changes and property setters — major theme-switch speedup.
- `ThemeManager` theme switches batch top-level `setUpdatesEnabled(False)`
  across QSS apply **and** `theme_changed` emit, then one `update()` pass —
  avoids the “theme fills in gradually” cascade and shortens the freeze.
- `apply_theme_to_app` no longer calls `QApplication.processEvents()` between
  clearing and setting the stylesheet (that mid-flush painted a half-themed
  tree). Nested `suspend_widget_updates()` is public for app wrappers.

## 3.1.4

### Added
- `SimpleOptionsFlyout.row_widget(index)` for Find Action / pulse targeting.

### Fixed
- `bind_popup_transient_parent`: on Windows, skip `winId()` /
  `QWindow.setTransientParent` when the host uses `WA_TranslucentBackground`
  (frameless CSD). Forcing that native link permanently broke DWM alpha for
  in-window siblings (soft shadows painted as solid black until restart).
  Wayland still gets an explicit transient parent for xdg_popup placement;
  Windows relies on `place_popup_at_global` alone.

## 3.1.3

### Added
- Timeline selection edge handles (resize) and middle drag (move) for Shift+drag ranges.
- `HelpDocumentView` image lightbox for figure clicks.
- Button pixmap / marquee text content helpers for dense toolbar rows.
- Flyout slide-start and `SimpleOptionsFlyout` width sizing improvements.

### Fixed
- App-level tooltip interceptors: ignore non-`QObject` watched targets (e.g. `QRhi`) instead of calling `QObject.eventFilter` — prevents `TypeError` / `QWidget returned NULL` when opening dialogs over an RHI canvas.
- `CustomTitleBar._clear_zone`: hide + detach widgets before `deleteLater` so a replaced `TitleBarMenuStrip` cannot paint on the first show frame (ghost menu labels).
- `TitleBarMenuStrip.remasure()`: no deferred balance `singleShot` (that second layout after the first paint left a translucent ghost of «Справка» between File and Help); full title-bar `repaint()` after width changes.
- `CustomTitleBar._schedule_balance_resync`: while hidden, sync immediately instead of deferring past first show.
- `TitleBarMenuStrip.remasure()` + host call sites: recompute File/Help widths after the UI font is applied so Cyrillic labels are not sized with a fallback face.
- `IconTextContent`: set the paint font before measuring text width (Cyrillic advances no longer collapse on the first paint).

## 3.1.2

### Changed
- `IconListWidget`: navigation rows no longer set label text as a tooltip (labels still elide; hover no longer repeats the visible caption).

### Fixed
- `CustomTitleBar`: window-control cluster uses a fixed width so min/max/close no longer overlap when the bar is squeezed.
- `TitleBarMenuStrip` / `CustomTitleBar`: remasure on `FontChange` as well as `ApplicationFontChange` (Qt delivers the former after `QApplication.setFont`); menu trigger width gets a small slack so labels like «Файл» do not clip.
- `SimpleOptionsFlyout`: size from live row `sizeHint` (label + tight pad), not font-advance + 180px floor / extra clearance — ModePicker panels stay close to the longest label.
- `CustomTitleBar`: host Resize/Move no longer calls `FlyoutManager.close_all()` — keep `flyout_group=context_menu` open so tall File/Help menus are not dismissed on first open.
- `FlyoutManager`: anchor-dismiss sets only one suppress flag (`_suppress_next_context_menu` for context menus, `_suppress_next_click` otherwise). Setting both poisoned the next open (second click required).
- `Button._emit_click_signals`: clearing `_suppress_next_click` also clears a paired `_suppress_next_context_menu` left from older dual-flag dismiss paths.
- `tr(..., language=...)`: always resolve an explicit language from that pack instead of assuming the live translation buffer matches `_current_lang`.

## 3.1.1

### Fixed
- `TopLevelInWindowOverlay`: defer dismiss on window/app deactivate and drop event filters first so PySide6 + offscreen no longer segfaults in `hideChildren` during focus delivery / test teardown.
- Tests: `Button.triggered` removal assertions for 3.1.0; `IconListWidget` render uses `QPainter` + `QPoint()` for current PySide6 signatures.

## 3.1.0

### Removed (breaking)
- `Button(menu=...)`, `ButtonConfig.menu`, `ButtonRegion.menu`, and all built-in dropdown menu APIs: `MenuCapability`, `DropdownMenu`, `set_menu_items` / `set_actions`, `show_menu`, `set_menu_animation`, `set_current_by_data`, `menuTriggered`, `regionMenuTriggered`, and deprecated `Button.triggered`.
- `MenuBehavior` from the declarative button spec surface.
- `AdaptiveTabStrip(add_button_menu=...)` — use `add_button.clicked` + `ContextMenu` in app code when a plus-button menu is needed.
- `TitleBarMenuMode.dropdown` — tuple menu entries now open via `ContextMenu` like other command menus.

### Added
- `ToastProgressBar`: painted progress track for toasts (accent fill, rounded ends, `toast.progress.background` / `toast.progress.fill`). `ToastNotification` no longer shrinks width when the label shortens; omitting `progress=` in `update_toast(...)` keeps the current bar.
- Composable `CustomTitleBar` zones (`leading` / `center` / `trailing`), drag exclusions, and `titlebar.*` theme tokens.
- `TitleBarMenu`, `TitleBarMenuStrip`, and `popup_context_menu_for_anchor` — IDE-style menu strip with Button dropdown, `ContextMenu`, and flyout anchor support.
- `TitleBarPresets.dialog` / `TitleBarPresets.app_shell` presets.
- `WindowChrome.install`, `WindowChromeConfig`, `WindowControlsConfig`, shared `RoundedWindowBody` painting, and `set_window_bg_color(...)`.
- `docs/user/WINDOW_CHROME_API.md` and API catalog section for window chrome.
- `HelpDocumentView` — native widget-tree help renderer (controlled markdown subset, figures with `side=left|center|right|block`, kbd, links).
- `TopTabBar` / `TopTabItem` / `TopTabHost` — horizontal content-section tabs.
- `ThemedWidget` mixin for theme-repaint subscription.
- `UiFont` / `ui_font(...)` / `apply_ui_font` / `paint_font` / `rebase_font` / `apply_text_color` — pinned UI typeface (no `QFont()` / color-only QSS for toolkit text).
- `SettleGate` — restartable quiet-period gate for resize/pulse work.
- Pluggable flyout show policies on the managers surface: `ExclusiveShowPolicy`, `GroupShowPolicy`, `CallableShowPolicy`, `flyout_group_of`, `DISMISS_ALL`.
- `entries_from_labeled_data(...)` and `entries_from_callbacks(...)` helpers for building `ContextMenu` entries from `[(label, data), ...]` tuples.
- `popup_context_menu_for_anchor(..., animation_distance=..., animation_duration_ms=...)` animation tuning.
- Button background controls: `set_bg_locked(...)`, `set_hover_color(...)`, `set_hover_compose("replace"|"stack")`.

### Changed
- `decorate_dialog` delegates to `WindowChrome.install` and accepts an optional pre-built `title_bar`.
- `CustomTitleBar` title label uses toolkit `Label` with theme-driven background paint.
- `ContextMenu` lives under `ui/widgets/composite/context_menu/` (folder package).
- Docs describe current APIs without migration-diary framing (`ARCHITECTURE`, `ROADMAP`, `BUTTON_REGION_ARCHITECTURE`, catalog/BUTTON/FLYOUT/WINDOW docs).

### Fixed
- Grouped multi-region ripple (`group=`) again covers the full capsule: sibling `BackgroundLayer` fills no longer overpaint the shared wave (session-picker cards and similar). Painter clusters `group=` siblings and paints layer-major within the cluster.
- `Button.click()` restored (QAbstractButton parity) so programmatic / shortcut activation emits the normal press→click sequence.
- Frameless resize hit-testing and rounded window body mask edge cases.
- Combo overlay focus/reveal when the popup must stay above in-window chrome.
- Rating-item `+` control no longer selects the list row as a side effect.

### Migration
- `popup_context_menu_for_anchor(...)` lives in `widgets` (`context_menu/`), not in `buttons/` or `windows/`.
- Replace `Button(..., menu=items)` with `button.clicked` → `popup_context_menu_for_anchor(...)` or `ContextMenu.show_aligned(...)`.
- Replace `button.menuTriggered` / `button.triggered` handlers with `ContextMenu.on_triggered` or `actionTriggered`.
- Replace `set_actions` / `set_current_by_data` with app-owned picker state + `entries_from_labeled_data(..., current=...)`.
- Host apps that customize flyout exclusivity should install a `GroupShowPolicy` (or `CallableShowPolicy`) instead of patching widget classes.

## 0.3.0

### Added
- `AdaptiveTabStrip` composite (workspace-style tabs with trailing add button and adaptive close-button policy).
- `ContextMenu`, `ContextMenuAction`, `ContextMenuSection`, `ContextMenuSeparator`, `ContextMenuBuilder`, and `show_context_menu(...)` — a theme-aware native `QMenu` API for app/domain context actions with shortcuts, icons, checked items, disabled/danger entries, sections, separators, and submenus.
- Top-level window decoration helpers: `CustomTitleBar`, `apply_frameless(...)`, `remove_frameless(...)`, `set_frameless_runtime(...)`, and `decorate_dialog(...)` for frameless windows/dialogs with client-side title bars and resize handling.
- Tests covering the new tab strip, context menu, window decoration helpers, per-corner button radii, PySide6 import surface, underline gating, layered/custom backgrounds, and worker/i18n/tooltip regressions.
- `ButtonRegion.group` (and matching `RegionSpec.group`) — regions that share the same group propagate hover/press state to each other and treat a press-then-release within any sibling region of the group as a click of the press region. Lets a multi-region button render as one visual capsule (e.g. icon + multi-row text).
- Content drawing inside a grouped region skips the region-path clip so glyph antialiasing/overflow near the inner boundary spills onto the sibling region (matching bg) instead of being trimmed.
- Per-corner button radii via `Button(corner_radii=(tl, tr, br, bl))`, `ButtonConfig.corner_radii`, `ShapeSpec.corner_radii`, and region-level `ButtonRegion.corner_radii` for seamless split/grouped capsules and custom title-bar controls.
- `ButtonCapability.handle_wheel_event(event)` — an optional hook (default no-op) that any attached capability can override to receive wheel events routed to its region. `Button.wheelEvent` dispatches to it duck-typed, with no hardcoded capability type.
- `Button.update_region(region_id, **changes)` and `Button.setRegionChecked(region_id, checked, emit=True)` — programmatic per-region updates that reconcile through `set_regions()` by id, leaving other regions' and the target region's own runtime state (hover/ripple/capabilities) untouched. Previously the only way to change one region's static fields or checked state was to rebuild and pass the whole region list, and `setChecked()` only ever addressed the implicit `"_main"` region.
- `Button.region(region_id)` returns a `RegionHandle` — a live view exposing both static `ButtonRegion` fields and runtime state (`checked`, read-only `hovered`/`pressed`) as plain attributes, e.g. `button.region("copy").checked = True`, so callers don't need to know which of the two internal stores a given field lives in.
- `Button.set_menu_animation(drop_offset_px=..., move_duration_ms=...)` for tuning dropdown menu opening distance and duration without reaching into private `MenuCapability` / `DropdownMenu` internals.
- `ButtonRegion.action` / `.action_data` / `.action_callback` — `Button.actionTriggered` dispatch is now reachable from the imperative `Button(regions=[...])`/`update_region()` API, not only from `Button.from_spec(ButtonSpec(...))`. Previously a region built through `regions=` could never trigger `actionTriggered`, because the underlying `ClickBehavior(action=..., callback=...)` was only ever populated from the (now-removed) `RegionSpec`.

### Changed
- Migrated runtime from PyQt6 to PySide6.
- Updated package metadata, README/docs examples, demo imports, tests, and AUR template dependency declarations from PyQt6 to PySide6.
- Moved `ColorSwatch` out of the public toolkit API; the demo now owns its local color swatch example.
- Removed `BaseFlyout.make_color_swatch(...)` with the public `ColorSwatch` removal; demos now compose color swatches locally instead of exporting that helper from the toolkit.
- Reworked i18n lookup flow: `tr(key, language=...)` loads alternate language packs without changing global language or emitting `language_changed`; explicit global switching goes through `emit_language_changed(...)` / `set_current_language(...)`.
- Replaced `TranslationsBinder` with widget-lifetime-bound helpers: `translatable_text(...)`, `translatable_tooltip(...)`, `translatable_placeholder(...)`, and `translatable_callback(...)`.
- Button backgrounds now resolve as paint layers, preserving a base layer below hover/pressed/checked overlays. The `"ghost"` variant uses translucent theme-aware overlays instead of borrowing toggle background tokens.
- Runtime `Button.setIcon(...)`, `setText(...)`, `setRows(...)`, and `set_actions(...)` now keep the main controller region in sync with facade state.
- Right-click presses on buttons now start the same region-aware ripple feedback path as left-click presses before emitting `rightClicked` on release.
- `UnifiedFlyout` sizing now keeps the panel width aligned to the anchor button and allows the decorative shadow halo to extend outside the clamped content area.
- Timeline scrubbing now keeps the visual scrub index from the precise pointer position and rounds frame selection from pointer position, reducing off-by-one feel while dragging.
- Deprecated imports and runtime compatibility aliases now use a centralized `sli_ui_toolkit.deprecations` registry with consistent replacement, removal-version, and changelog context instead of hand-written warnings scattered across modules.
- i18n state changes now have fail-fast guards: direct `translation_events().language_changed.emit(...)` and legacy `TranslationManager.load_language(...)` raise `I18nStateError` with documentation guidance. Use `emit_language_changed(lang)` for global UI language changes and `tr(key, language=...)` / `ensure_loaded(lang)` for passive lookups.
- `Button.set_regions()`/`set_spec()` now detach capabilities left over from regions that disappear across a reshape (previously a region's capability, and any `QTimer` it owned, leaked forever once that region id stopped appearing in a subsequent call).
- **Breaking:** collapsed the Button region schema from three hand-synced representations down to one. `ButtonRegion` (`regions.py`) is now the sole schema; `ButtonSpec.regions` is `tuple[ButtonRegion, ...]` instead of `tuple[RegionSpec, ...]`, and `ButtonSpec.from_regions()`/`.to_regions()` are lossless passthroughs instead of a field-by-field conversion. See `docs/dev/BUTTON_REGION_ARCHITECTURE.md` for the rationale — the old three-schema setup (`ButtonRegion` / `RegionStyle`+`RegionSpec` / `DrawContext.region_*`) had no mechanism to catch a field added to one and not the others; that's how per-region `corner_radii` shipped broken for months.

### Removed
- **Breaking:** `ContextMenu` no longer subclasses `QMenu` — it is now a regular in-window overlay widget (like the rest of this toolkit's flyouts/tooltips/dropdowns), rendered inside the host window instead of as a separate frameless OS popup window. Public API (`ContextMenuBuilder`, `ContextMenuAction`/`ContextMenuSection`/`ContextMenuSeparator`, `show_context_menu`, `popup_at`/`exec_at`, `actionTriggered`) is unchanged, but code that reached into `QMenu`/`QAction` internals (`.actions()`, `.menu()`, `.trigger()`) needs to use the new row-based structure instead.
- **Breaking:** the built-in scroll-wheel value counter is gone entirely — `Button(scrollable=...)`/`ButtonConfig.scrollable`, `ScrollCapability`, `ValuePopupContent`, `ScrollBehavior`, `Button.valueChanged`/`regionValueChanged`, `setValue`/`getValue`/`setRange`, `configure_value_popup`/`set_popup_controller`, and the value-under-icon rendering in `IconContent` are all removed. Button no longer owns this concern; it only provides the generic primitives (`attach_capability()`, `ButtonCapability.handle_wheel_event`, and custom `Layer`s via `Button(layers=...)`) needed to build an equivalent app-level counter — see the "Wheel counter (app-level recipe)" card in `demo/pages/buttons_page.py` (`WheelCounterCapability` + `ValueBelowIconLayer`).
- Toggle+scroll composition (`_do_toggle_scroll_click`/`_handle_toggle_scroll_wheel`) is removed along with the scroll system it composed with.
- `Button._is_scrolling` and `ButtonState.SCROLLING` — leftovers of the removed scroll capability. No layer in the paint pipeline branched on `SCROLLING` any more, but `_is_scrolling` remained a live property backed by `_region_states`, which made it look like a supported hook for app-level capabilities to flip. It wasn't; it did nothing visually. Custom capabilities that want visual feedback should drive a custom `Layer` (see `attach_capability()`/`Button(layers=...)`) instead.
- **Breaking:** `ContentSpec` and `RegionStyle` are gone; `RegionSpec` is gone (use `ButtonRegion` directly as `ButtonSpec.regions` elements — `RegionSpec(id="x", content=ContentSpec(icon="add"), style=RegionStyle(icon_size_px=20))` becomes `ButtonRegion(id="x", icon="add", icon_size_px=20)`). Custom per-region click behavior (previously `RegionSpec(behaviors=(ClickBehavior(action=..., callback=...),))`) is now `ButtonRegion(action=..., action_callback=...)`.

### Fixed
- Application tooltips now support `QTabBar` per-tab tooltips and ignore empty tooltip events instead of showing blank bubbles.
- `GenericWorker` keeps itself alive until `finished` is delivered under PySide6, preventing queued `result` / `error` / `finished` signals from being dropped after `QThreadPool` auto-deletes the runnable wrapper.
- Direct icon pixmap rendering is restored: `normalized_icon_pixmap(...)` no longer crops and rescales glyphs based on alpha bounds, avoiding distorted source-designed icon padding.
- `setShowUnderline`/`setUnderlineColor` now always draw a single line under the whole button, matching `badge`/`divider`/`show_strike_through`. Previously `UnderlineLayer` painted once per region on multi-region (`regions=`/`group=`) buttons, so the line rendered at each region's own bottom edge instead of the bottom of the whole capsule (visible as the underline sitting at the shared inner seam instead of the true bottom on a `VerticalSplit` button).
- `IconActionFlyout.show_aligned(...)` gained a `toggle: bool = True` parameter. The method doubled as both "open/reposition" and "click-to-close-if-already-open": calling it a second time with the same anchor while the flyout was already visible always hid it, even when the caller's intent was just to reposition or re-affirm an already-open flyout (e.g. re-running it from a hover handler, or from a store-change callback that repositions the flyout after its content changes). Callers doing that must now pass `toggle=False`. Surfaced by ImgSLI's magnifier color-settings flyout, which repositioned itself on every `viewport` store change (i.e. continuously while the mouse moved over the magnifier) and would vanish as soon as it opened; `IndexedToggleFlyout` (a `BaseFlyout` subclass, not `IconActionFlyout`) was never affected since it doesn't have this toggle branch at all.

## 0.2.14

### Fixed
- Fixed dialog/navigation geometry so `SidebarDialogShell`, `MarkdownHelpDialog`, generic dialog scaffolds, and `IconListWidget` no longer impose unnecessary fixed or maximum widths; long navigation row labels elide inside the available row width and keep full labels in tooltips.

## 0.2.13

### Fixed
- Synchronized `sli_ui_toolkit.__version__` with the package version (0.2.12 was published with a stale `_version.py` reporting `"0.2.11"` at runtime).

## 0.2.12

### Changed
- `Button` no longer auto-resolves a state-transition ripple gradient for toggle widgets. Gradient ripples are now strictly opt-in via `setRippleColors(color_from, color_to)`; without an explicit call, all buttons (including toggles) fall back to the default overlay ripple.

### Removed
- Redundant `CalendarDayButton._resolve_ripple_colors` override (now identical to the base default).

## 0.2.11

### Added
- Material Design 3 style press animation (`RippleEffect` and `RippleLayer`) for `Button` with configurable durations, quadratic ease-out curves, and theme-adaptive peak opacity levels (12% on light themes, 16% on dark themes).
- Support for state-transition color gradients in button ripples (used automatically for toggle buttons to smoothly morph old state backgrounds into new state backgrounds, or manually configured via `setRippleColors`).
- `defer_click` parameter in `Button` to queue click signal emissions (`clicked`/`shortClicked`) on the next event-loop tick, mitigating animation freezes when triggering heavy synchronous GUI-thread tasks (such as theme switching).
- Multi-region `Button` support via `ButtonRegion`, `HorizontalSplit`, `VerticalSplit`, `GridSplit`, `CustomSplit`, `Divider`, `regions=`/`split=`/`divider=`, `set_regions(...)`, and region-scoped signals/capabilities/ripples.
- New `"sidebar_nav"` button variant registered in `sidebar_nav_list.py` — resolves backgrounds from `list_item.background.normal/.hover` and `accent` tokens for the checked state.
- `IconListWidget.add_item(text, icon=None, data=None)` helper, returning a proxy with `QListWidgetItem`-style API (`text`/`setText`/`setIcon`/`setSizeHint`/`data`/`setData`).
- `IconListWidget` selected-icon modes: `"invert"` for selected color inversion and `"replace"` for alternate selected icons via `selected_icon=` or `(normal_icon, selected_icon)` pairs.
- Declarative `ButtonSpec` / `RegionSpec` control model with content, style, shape, and behavior specs plus `Button.from_spec(...)` / `set_spec(...)` for complex button controls.
- `Button.actionTriggered(action_id, data)` and behavior-level `action` / `data` / `callback` dispatch for declarative button controls.
- Arbitrary path-shaped button regions via `path_fn` and `z_index`; hit-testing, background, content, and ripple clipping now respect region `QPainterPath`s.
- `TopLevelInWindowOverlay`, `OverlaySlot`, and `OverlayItem` as reusable full-window in-window overlay infrastructure for arbitrary child widgets.
- Virtualization support for dropdown items in `ComboBox` using a pool of `_DropdownItemSlot` widgets (extends `Button`).

### Changed
- Legacy button widget names (`IconButton`, `ToggleIconButton`, `AutoRepeatButton`, `ToolButton`, `ToolButtonWithMenu`, `ButtonGroupContainer`, `ButtonType`, `ButtonMode`, etc.) now remain available only as lazy compatibility lookups that emit `DeprecationWarning`; they stay out of `__all__` and are scheduled for removal in `0.3.0`.
- Older `sli_ui_toolkit.ui.widgets.atomic.combobox*` compatibility modules now emit `DeprecationWarning`; canonical `sli_ui_toolkit.widgets` and `sli_ui_toolkit.ui.widgets.comboboxes` imports remain warning-free.
- `InstancesCounterButton` is now a thin `Button` regions subclass, so its add/remove halves share the standard button painter, hover states, dividers, theme resolution, and ripple feedback.
- `DragDropOverlay` now inherits from `TopLevelInWindowOverlay`, reusing the shared in-window overlay base while preserving its pointer-transparent drag/drop painting API.
- Refactored the core `Button` implementation (`button.py`) by isolating visual style properties/methods into a dedicated mixin `_ButtonStyleApi` (`style_api.py`) and input event handlers into `_ButtonEvents` (`events.py`), shrinking the facade code and unifying geometry calculations for text formats.
- `IconListWidget` is no longer a `QListWidget`. It is now a `QWidget` wrapping a vertical stack of toolkit `Button`s inside a `QScrollArea`, so sidebar navigation reuses the unified Button visuals (ripple, theming, hover/press). Public surface preserved: `set_items`, `clear`, `count`, `item`, `currentRow`, `setCurrentRow`, `setIconSize`/`iconSize`, `refresh_icons`, `enable_minimal_scrollbar`, signals `currentRowChanged(int)` and `currentItemChanged(item, prev)`. Rows are rendered by a custom `_NavRowContent` (left-aligned icon + text) on a `_NavRowButton` (`toggle=False`, `NoFocus`) — selection is driven entirely by `IconListWidget`, ripple stays in overlay mode (a shade darker than hover) instead of auto-gradient between unchecked/checked backgrounds.
- `MarkdownHelpDialog` populates its sidebar via `add_item(section.title)` instead of constructing `QListWidgetItem(text, parent)` directly.
- `TimeLineEdit` step buttons (`▲`/`▼`) now include `RippleLayer` in their custom layer pipeline, so they share the standard ripple feedback with the rest of the toolkit buttons.
- Accelerated `ComboBox` dropdown presentation by shifting show/hide actions from mouse release to mouse press, removing the activation delay.
- Refined `ComboBox` text layout: switched from asymmetric right-padded rects to symmetric horizontal padding, and decoupled list item hover styling from text positioning bounds to align baselines between the field and the dropdown overlay.
- Unified font rendering in `ComboBox` list overlays by resolving metrics directly from the parent ComboBox font.
- Split documentation into `docs/user/` for library consumers and `docs/dev/` for toolkit maintainers, with root-level compatibility redirects for old doc paths.
- Button region runtime state and geometry now flow through `ButtonController`, keeping compatibility aliases on `Button` while moving toward a spec/controller/renderer architecture.
- `InstancesCounterButton` now builds its add/remove layout as a `ButtonSpec` factory rather than assembling raw regions directly.
- `SingleRegionSplit` now gives each region the full widget rect, enabling overlay-style custom path regions without a separate split layout.
- Refactored `ScrollableComboBox`, `ComboBox`, `_SimpleRow`, `_MenuItem`, and `RatingListItem` to inherit from the `Button` base class, enabling standardized ripple effects, focus, and state pipelines.
- Improved `ComboBox` dropdown opening trigger to fire on click (release) rather than press, allowing the click wave to complete.
- Enabled temporary mouse transparency (`WA_TransparentForMouseEvents`) on flyouts during open animation to prevent accidental hover triggers.
- Optimized flyout initialization speed in `UnifiedFlyoutPanel` and `SimpleOptionsFlyout` by freezing layout/paint updates during bulk row insertions, preventing performance degradation on large lists.
- Scaled down icons on `RatingListItem` adjustment buttons from default sizing to a compact 14px.
- Adjusted `OverlayScrollArea` viewport margin behavior to properly reserve space for the minimalist scrollbar without clipping.

### Fixed
- Resolved a bug in `HoverCoordinator` where widgets in non-active child windows incorrectly evaluated hover events under Wayland due to global coordinate translation limits; events are now reconciled selectively against the source window.
- Synchronized programmatic `Button.setChecked(...)` with the main region `CHECKED` state, so widgets that update selection from models use the same painter state as click-driven toggles.
- Fixed `CalendarDayButton` interaction layering: day cells no longer keep a focus outline after clicks, hover uses the standard `Button` event path, selection wins over hover/data/weekend backgrounds, and ripple feedback is visible on press.
- Completed the remaining keyboard audit item for `InstancesCounterButton`: it is now Tab-reachable and supports keyboard add/remove activation.
- Restored `IconListWidget` row icons after the Button-backed rewrite by drawing resolved row pixmaps instead of raw icon identifiers.

### Removed
- Removed default bottom focus underline painting and associated configuration methods from `ComboBox` to simplify visual styling.
- Removed custom focus outline drawing from `Switch` to avoid clipping artifacts along track boundaries.
- `PasteDirectionOverlay` (superseded by the reusable `TopLevelInWindowOverlay` infrastructure).
- `ChoiceOverlay` and `ChoiceSlot` from the public widget exports; legacy explicit imports now emit `DeprecationWarning` and should migrate to `TopLevelInWindowOverlay` / `OverlaySlot`.

## 0.2.10

### Changed
- Tightened the default sizing for button scroll-value popups.

## 0.2.9

### Added
- Button scroll-value popups can be customized with formatter, pixmap/text, size, font, style, and padding options.
- Python 3.10 test compatibility via `tomli` fallback for TOML parsing.

### Changed
- AUR release publishing workflow and PKGBUILD handling were aligned with the existing package flow.

## 0.2.8

### Added
- PyPI publish workflow.

### Fixed
- Hover reconciliation respects window occlusion when evaluating registered hover widgets.

## 0.2.7

### Added
- `tests/` suite (pytest + pytest-qt, offscreen Qt): public API import surface, version sync with `pyproject.toml`, theme switching, i18n, icon resolver, widget smoke tests, and keyboard regression tests.
- GitHub Actions CI (`.github/workflows/ci.yml`) — Python 3.10/3.11/3.12 matrix, runs `pytest`, `python -m build`, and `python -m twine check`.
- `docs/KEYBOARD.md` — keyboard navigation and focus audit covering 22 widgets, with per-widget status table and a verification walkthrough.
- `docs/DESIGN_LANGUAGE.md` now has a **Token Tiers** section classifying palette tokens as Required / Optional / App-specific extensions, with light/dark defaults and consumer notes.
- `[project.optional-dependencies] dev = ["pytest", "pytest-qt"]` and `[tool.pytest.ini_options]` in `pyproject.toml`.

### Changed
- `Button` is now keyboard-activatable: `StrongFocus` policy, Space/Enter/Return triggers the full `pressed → released → clicked → shortClicked` sequence (including menu/toggle/scrollable behavior), and a focus ring is painted around the button when focused.
- `Button` variant `"primary"` is deprecated and normalized to `"surface"` with a warning.
- Button underline thickness is capped at 3 px with a warning when callers request a larger value; the demo playground now uses the same 3 px limit.
- The demo button playground now clamps corner-radius controls to half of the current button width/height instead of using a fixed radius ceiling.
- Custom-painted hover controls now share a hover coordinator that reconciles registered widgets from global pointer/container events and clears stale hover states on leave, hide, disable, and app deactivation. `RadioButton`, `CheckBox`, `Button`, `Switch`, `Slider`, `ComboBox`, `ScrollableComboBox`, `InstancesCounterButton`, `MinimalistScrollBar`, dropdown rows, simple option rows, and rating list items use the shared lifecycle.
- `Switch` is now keyboard-activatable: `StrongFocus` policy, Space/Enter/Return toggles, focus outline painted around the track.
- `BaseFlyout` (and its `SimpleOptionsFlyout` / `IconActionFlyout` / `IndexedToggleFlyout` subclasses) closes on `Escape` and accepts focus (`StrongFocus`).
- `UnifiedFlyout` accepts focus (`StrongFocus`) and closes on `Escape`.
- `ScrollableComboBox` is now Tab-reachable (`ClickFocus` → `StrongFocus`).
- `CalendarDayButton` becomes keyboard-activatable automatically via the `Button` fix.

### Removed
- `Button(circular=...)`, `ButtonConfig.circular`, `setCircular(...)`, `set_circular(...)`, and `isCircular()` were removed. Use `corner_radius=` or `setCornerRadiusPx(...)` for round button geometry.
- Visual references to "improve-imgsli v9" from source comments and public docs (`palettes.py`, `unified_flyout/{panel,layout,simple_adapter}.py`, `docs/API_CATALOG.md`, `demo/config.py`). Provenance retained only in `docs/ROADMAP.md` and `docs/ARCHITECTURE.md`.

## 0.2.6

### Fixed
- Avoid over-normalizing already well-sized filled SVG glyphs, which made icons such as pause/play appear too heavy.
- Cache resolved icons and normalized icon pixmaps to avoid repeated SVG rasterization and alpha scanning during frequent repaints such as drag ghost movement.

## 0.2.5

### Fixed
- Guard `DropdownMenu` outside-click filter cleanup so early Qt hide events cannot fail before the filter state is initialized.

## 0.2.4

### Removed
- Legacy `Fluent*` aliases (`FluentCheckBox`, `FluentComboBox`, `FluentRadioButton`, `FluentSlider`, `FluentSpinBox`, `FluentSwitch`). Use the neutral class names (`CheckBox`, `ComboBox`, `RadioButton`, `Slider`, `SpinBox`, `Switch`).
- Button variant `subtle` — it was visually indistinguishable from `ghost`; use `ghost` instead.
- `DialogActionBar`, `DirectoryPickerRow`, and `FavoritePathActions` were removed from the public API. Compose these simple rows directly with PyQt layouts plus toolkit `Button` / `CustomLineEdit`.
- `Button.set_color(...)` was removed; use `Button.setUnderlineColor(...)` for underline configuration.
- `ColorOptionsFlyout` was removed from the public API; use the customizable `IconActionFlyout` for icon action flyouts.
- **Legacy icon-button family removed**: `IconButton`, `SimpleIconButton`, `ToggleIconButton`, `ScrollableIconButton`, `ToggleScrollableIconButton`, `LongPressIconButton`, `NumberedToggleIconButton`, `UnifiedIconButton`, `AutoRepeatButton`, `CustomButton`, `ToolButton`, `ToolButtonWithMenu`, `MagnifierInstancesButton`, `ButtonGroupContainer`, `ButtonType`, `ButtonMode`. They were all backwards-compatibility aliases for the composable `Button`. Replace any usage with `Button(...)` plus the appropriate keyword arguments (`toggle=True`, `scrollable=(min,max)`, `long_press=True`, `menu=[...]`, `icon=...`, etc.).
- `FlyoutIconButton` removed — compose `Button` + `IconActionFlyout` directly (or wire your own hover-trigger button as the flyout demos do).
- `OutputPathSection` removed — assemble a directory picker row from `CustomLineEdit` + `Button(text="Browse", variant="surface")` directly. The original class was a thin convenience wrapper with too many constructor knobs.
- `SidebarNavList` removed — use `IconListWidget` directly; its `set_items()` accepts the same `(label, icon)` tuples that `set_nav_items()` did.
- `ToastManager.show_toast(..., action_text=..., on_action=...)` was removed. Pass `actions=[ToastAction(...)]`, action widgets, or action specs instead.

### Added
- Bundle a default icon pack (`add`, `add_circle`, `delete`, `edit`, `save`, `check`, `chevron-down`, `photo`, `settings`, `calendar`, `chart`, `download`, `folder_open`, `help`, `incognito`, `quick_save`, `remove`, `sync`, `text-manipulator`) under `sli_ui_toolkit/resources/assets/icons/` so `Button(icon="add")` works out of the box.
- `CustomGroupBuilder` now supports the `builder.add(widget).build(title=…)` API in addition to the static `create_styled_group(title)`.
- `CalendarViewModel.build_default_view_model(year, month, day)` helper — populates a 6×7 grid for the given month so the widget renders with no host glue.
- Export `UnifiedFlyout` and `FlyoutMode` from `sli_ui_toolkit.widgets`.
- `DropZoneLabel` paints its own rounded dashed border with idle / drag-active states; no QSS or host code required.

### Changed
- `CustomLineEdit`, `SpinBox`, and `TimeLineEdit` now accept configurable text alignment; `SpinBox` and `TimeLineEdit` use compact content-based sizing, and `TimeLineEdit` embeds two right-side repeatable minute step buttons.
- Wheel-scrollable controls (`Button(scrollable=...)`, `ComboBox`, `ScrollableComboBox`, `InstancesCounterButton`, `Slider`, `SpinBox`, `TimeLineEdit`) now share a `wheel_requires_focus` policy; by default they react on hover without requiring a prior click.
- `Button.set_footer_mode(...)` no longer overwrites a button's configured corner radius, so live radius changes and explicit `corner_radius` values are preserved.
- `Button` now preserves an explicit `corner_radius=0` instead of falling back to the default rounded radius.
- Button underline drawing now uses a single underline layer with configurable color/thickness, no separate bottom-edge decoration, and no darkened square corners when `corner_radius=0`; `CustomLineEdit` and `ComboBox` now expose matching underline color/thickness APIs for their own painted underlines; the demo button playground now uses an icon so icon size changes are visible.
- `UnifiedFlyout` panel rendering ported from improve-imgsli v9.0.0: the panel paints its own `flyout.background`/`flyout.border`/8px-radius surface (so it renders correctly without a host QSS sheet), uses 4-px content padding on all sides, caps scrolling at ~7.5 visible rows, and `_calc_panel_total_size` widens the panel to fit the longer of the content hint, the anchor button, or a 200px floor.
- `DropZoneLabel` no longer changes appearance on normal mouse hover; it only highlights during an accepted drag operation.
- Icon+text `Button` content now uses the configured icon size instead of capping icons at 16px.
- Toolkit-painted icons are normalized from their non-transparent bounds before drawing so padded SVG/glyph sources render at the requested visual size.
- `IconListWidget` / `SidebarNavList` now build normal and selected icon states from normalized pixmaps instead of handing raw padded icons to `QListWidget`.
- Default `Button` badges now match Improve-ImgSLI v9 text-only rendering; pill/outline badge styling is used only when `setBadgeStyle(...)` is explicitly configured.
- `SunburstChartWidget` center text now resolves from theme text color by default and can be overridden with `set_center_text_color(...)`; segment labels choose black/white contrast from the segment fill.
- Demo pages now show interactive states for sunburst hover/click, MarkdownHelpDialog anchors, SidebarDialogShell stacked pages, composite actions, list selection, and EditableListItem delete/checkbox behavior.
- `CalendarDayButton` now paints selected/data/weekend backgrounds before text instead of tinting over the finished button, so selected text color stays visible.
- `LogConsoleWidget`, `ProcessConsoleWidget`, and `PreviewPanel` now use rounded theme-aware text surfaces with borders; `ProcessConsoleWidget` uses toolkit `CustomLineEdit` for command input.
- The demo calendar title now switches days/months/years, and month/year selections update the visible calendar state.
- `IconActionFlyout` now closes when its anchor button is clicked again and after an action is selected.
- Button action menus no longer mark the last clicked item as current; checkmarks are shown only when callers explicitly use `set_current_by_data(...)`.
- `FontSettingsFlyout` now paints its own rounded flyout background/border, uses fallback UI labels when i18n is not configured, and draws color swatches without the square native `QPushButton` background.
- `FontSettingsFlyout` open animation now starts from the final panel corner instead of offsetting away from the trigger; the demo trigger width is fixed independently from status/debug text.
- `ToastManager` now builds in-window toast content from arbitrary strings or caller-provided widgets, and toast actions are composed from toolkit `Button` widgets via `ToastAction` / widget / spec lists.
- `BaseFlyout.show_aligned(...)` now supports point-to-point alignment via `anchor_point` and `flyout_point` strings such as `"bottom-center"` / `"top-center"`, while still accepting legacy `position=` values.
- `CustomLineEdit`, `SpinBox`, `TimeLineEdit`, and `ComboBox` now support focused underline styling through `focused_underline_color`, `focused_underline_thickness`, `setFocusedUnderlineColor(...)`, and `setFocusedUnderlineThickness(...)`; base underline options apply to the unfocused state.
- Wheel-scrollable widgets now take focus when handling wheel input, so focused visuals such as input underlines activate consistently during scroll interactions.

### Fixed
- `IconActionFlyout` / `IndexedToggleFlyout` now show their icon glyphs because icons resolve against the bundled toolkit resources.
- Bundled light/dark SVG icons use explicit theme-appropriate strokes instead of `currentColor`, which Qt SVG does not resolve consistently.
- Bundled `add`, `remove`, and `add_circle` icons now match the Improve-ImgSLI v9 resources.
- `BaseFlyout` now paints its own `flyout.background` / `flyout.border` surface, so simple flyouts do not depend on host QSS for their bubble background.
- `BaseFlyout` and `SimpleOptionsFlyout` now work with overlay layers that expose the documented `anchor_rect` / `clamp_rect` API, while preserving the Improve-ImgSLI `place_rect_relative_to_anchor` path.
- `FlyoutManager` now actively closes other registered flyouts on show, closes all flyouts on outside click / app deactivation, and keeps anchor clicks available for button-level toggle behavior.
- `EditableListItem` ships with a default delete glyph and the checkbox + delete button align at 28×28 instead of mismatching.
- `CustomLineEdit` is pinned to 32px height so it lines up flush with sibling `Button(variant="surface")` rows.
- Button dropdown menu width now matches the trigger button width instead of forcing a 180px floor; the menu also dismisses on outside click thanks to a global event filter installed while visible.
- Button dropdown menus now use the trigger width as a minimum and expand for longer item text instead of clipping long menu rows.
- The demo sunburst dataset now uses the documented radians + normalized radii contract, avoiding oversized scene geometry and blurred/downscaled chart rendering.

## 0.2.3

- Add a unified `Label` component with direct typography/behavior options and variant/config support.
- Remove the old public convenience label classes in favor of `Label`.
- Export `Label`, `LabelConfig`, `LabelVariantSpec`, `register_label_variant`, and `get_label_variant` through the public widget surface.
- Align built-in label typography with the documented design language.
- Remove `accent` and `delete` button variants; arbitrary colored buttons use explicit `background_color`.
- Make custom button background colors use subdued tint alpha levels so custom colors match the button visual system.
- Replace the static demo button showcase with a live editable button preview.
- Make `primary` button palette tokens visually distinct from neutral `surface` buttons.
- Give scrollable button value indicators an opaque neutral surface instead of drawing bare text over the button.
- Fix button dropdown menus so they remain visible when the host app does not provide an overlay layer.
- Paint button dropdown menu surfaces directly from flyout tokens and reserve list-item background fills for hover/current rows.
- Fix `CustomLineEdit` rendering so Qt does not draw an extra square styled background behind the rounded input.
- Clear editable text focus when clicking outside the active field, not only when pressing Enter.
- Make button badges outline-only by default and add `setBadgeStyle(...)` for filled/custom badge styling.
- Add text padding and theme-updated text color styling to `CustomLineEdit`.

## 0.2.2

- Clean up architecture documentation: remove legacy viewport migration notes that are irrelevant to the UI toolkit library.

## 0.2.1

- Document SLI as **Shared Lightweight Interface**.
- Add agent guidance for release/version discipline and host-app boundaries.
- Clarify that the toolkit was extracted from Improve-ImgSLI and Tkonverter but is maintained as reusable PyQt infrastructure.
- Replace theme-bias design wording with first-class light and dark theme support.
- Add a roadmap for making the library more mature as a standalone UI toolkit.

## 0.2.0

- Move shared UI toolkit code out of application repositories.
- Add ordered Markdown help section discovery helpers.
- Keep `sli_ui_toolkit.widgets` focused on public widget exports.
- Remove the redundant `comboboxes/combobox.py` compatibility layer.
- Keep legacy atomic combobox imports as compatibility re-exports.
