# sli-ui-toolkit Architecture

This document explains how the toolkit is laid out, which imports are public, and where new code should go.

If you need something else:

- integration overview: [../../README.md](../../README.md)
- public reference: [../user/API_CATALOG.md](../user/API_CATALOG.md)
- visual conventions: [DESIGN_LANGUAGE.md](DESIGN_LANGUAGE.md)
- logging convention: [LOGGING.md](LOGGING.md)

## What This Package Is

`sli-ui-toolkit` is a reusable PySide6 UI layer with three main responsibilities:

- preserve the SLI name as **Shared Lightweight Interface**;
- provide custom-painted widgets and small reusable composites;
- provide shared UI infrastructure such as theming, icon resolution, i18n, flyout management, and workers;
- keep host-app specifics outside the toolkit and inject them through configuration hooks.

It is not a full application framework. App-specific icons, translations, business logic, and resource-folder conventions should stay in the host app.

## Public Surface

The toolkit intentionally exposes a small number of public entry points.

### Stable imports

- `sli_ui_toolkit`
  Bootstrap/configuration helpers and a few common primitives.
- `sli_ui_toolkit.widgets`
  Main public widget catalog, including the host-facing button extension API
  (`VariantSpec`, `ButtonState`, `register_variant`, `RowsContent`,
  `outline_width`, `rounded_rect_path`) and the rich-document block model and
  parsers.
- `sli_ui_toolkit.theme`
  `ThemeManager`.
- `sli_ui_toolkit.managers`
  `FlyoutManager`, `UiFont` / `ui_font(...)`, flyout show policies, the
  `UiMetrics` appearance bus and axis constants (`AXIS_THEME`, `AXIS_SCALE`,
  `AXIS_FONT`, `APPEARANCE_AXES`), and the navigation helpers
  (`accepts_keyboard_focus`, `group_visual_rows`, `is_scroll_pane`,
  `focus_reason`).
- `sli_ui_toolkit.i18n`
  Translation manager and `tr(...)`.
- `sli_ui_toolkit.icons`
  Icon resolver configuration and the process-wide SVG stroke weight knobs
  (`set_icon_stroke_width`, `icon_stroke_width`; rendering applies the optical
  physical minimum in `ui/services/svg_icon.py`, `stroke_width_for_size` / `weighted_svg`).
- `sli_ui_toolkit.devtools`
  Host-run audit tools and the inspector extension API (`InspectorWindow`,
  `InspectorController`, `InspectSpec`/`SpecField`, `register_family`,
  `inspect_widget`, `from_getters`/`from_qt_props`, `docs_for`). Inspector
  names are loaded lazily so `sli_ui_toolkit.widgets` never imports this
  package.

### Internal imports

Everything under `sli_ui_toolkit.ui...` is implementation detail first.

Direct imports from internal modules are acceptable only when:

- a public re-export does not exist yet;
- the module is intentionally specialized and not meant for the broad public surface;
- you are working on toolkit internals themselves.

As a rule, application code should prefer `sli_ui_toolkit.widgets`.

## Layering

The package is easiest to understand as five layers.

### 1. Bootstrap and shared services

Files:

- `__init__.py`
- `theme.py`
- `i18n.py`
- `icons.py`
- `config.py`
- `core/`
- `workers/`

Responsibilities:

- startup configuration hooks;
- theme registration and theme switching;
- translation lookup;
- icon resolution;
- generic worker helpers;
- low-level shared utilities.

This layer should not depend on app code.

Implementation notes:

- `ui/services/svg_icon.py` (`SvgIconEngine`, `weighted_svg(path, rendered_px=...)`,
  `stroke_width_for_size(rendered_px)`) applies the host's stated process-wide
  SVG stroke weight per rendered physical size, with the optical minimum from
  [DPR_CONTRACT.md](DPR_CONTRACT.md#svg-icon-stroke-on-small-rasters) (`ICON_MIN_PHYSICAL_STROKE_PX = 1.3`).
- `i18n.py::install_translator` watches `ChildAdded` by recording the parent
  object and diffing its bound direct children one loop turn later (it never
  captures `event.child()`), resolving bound Python subclass wrappers with a
  `shiboken6.getAllValidWrappers()` fallback on Windows/PySide6 6.11 and keeping
  late-cover cost proportional to the added subtree. `ThemeManager` subscriptions
  from the internal `Label` disconnect on Qt `destroyed` and ignore late
  callbacks after C++ deletion.

### 2. Public aggregation

Files:

- `widgets.py`
- `managers.py`
- `icons.py`
- `devtools/__init__.py` (lazy inspector re-exports)
- `ui/widgets/atomic/__init__.py`
- `ui/widgets/composite/__init__.py`
- `ui/widgets/buttons/__init__.py`
- `ui/widgets/text/__init__.py`
- `ui/managers/__init__.py`
- `ui/widgets/comboboxes/__init__.py`

Responsibilities:

- re-export public widgets from their implementation folders;
- re-export host-consumed internal APIs (button variants/rows/paint helpers,
  rich-document blocks/parsers, metrics/navigation helpers, icon stroke
  weight, inspector extension API) as the same objects, not wrappers;
- keep import ergonomics stable when internals move.

The `devtools` facade must stay lazy: `sli_ui_toolkit.widgets` and the top-level
package never import `devtools`, and inspector names resolve on first attribute
access.

### 3. Low-level widgets

Folders:

- `ui/widgets/atomic/`
- `ui/widgets/buttons/`
- `ui/widgets/comboboxes/`

Responsibilities:

- standalone input and display widgets;
- custom-painted controls;
- small self-contained UI primitives.

Use these folders when a widget can stand on its own without needing a higher-level shell.

Examples:

- `Button` lives in `ui/widgets/buttons/`
- `ComboBox` lives in `ui/widgets/comboboxes/`
- `CheckBox`, `Slider`, `CustomLineEdit`, `MinimalistScrollBar` live in `ui/widgets/atomic/`

### 4. Composite widgets

Folder:

- `ui/widgets/composite/`

Responsibilities:

- reusable multi-widget assemblies;
- flyouts, dialog shells, console widgets, help dialogs, and similar “assembled” controls;
- package-level reusable UX patterns.

Use this layer when the unit is bigger than one primitive and has meaningful internal structure.

Examples:

- `SidebarDialogShell`
- `MarkdownHelpDialog`
- `ProcessConsoleWidget`
- `MenuStrip`, which owns the title-bar trigger buttons and opens each menu's
  `ContextMenu` below its own trigger, reusing the `ContextMenuEntry` models
- `AdaptiveTabStrip`, which owns tab painting, add/close controls, and
  adaptive close-button layout while the host owns document/session lifecycle

`ui/widgets/composite/adaptive_tab_strip/` is split by widget boundary:
`widget.py` is the thin host facade (row layout, close-button policy, the
QTabBar-like surface), `tab_bar.py` is the painted tab bar itself, and
`close_button.py` is the close-slot machinery (`_CloseButtonSlot` (`close_button.py:42`),
`CloseButtonPolicy` (`close_button.py:35`), the tab-background layer).

Same pattern for the other folder splits: `list_panel/` (facade in
`widget.py`; selection is a state-owning `MarqueeSelectionModel` in
`selection.py:17`, drop-target math is pure in `drag_drop.py`, item/position
transforms are pure in `rows.py`), `sidebar_nav_list/` (facade; row
spec/factory in `rows.py`, pure icon resolution in `icons.py`, geometry
debug dump as module functions in `debug.py`), `toast/` (one module per
class: `progress_bar.py`, `notification.py:40`, `manager.py`),
`ui/inspector/code/editor.py:78` (the Code section is a self-contained
`CodeSectionEditor` widget), and `ui/widgets/text/engine/selection.py:304`
(the document-mode selection state is a plain `DocumentSelection` model —
widget-free, canvas delegates).

`ui/inspector/` follows the same model: `view.py:293` holds
`InspectorWindow` (tabs/toolbar) + the `_InspectionPane` owner (`view.py:49`);
section rendering and the Layout/Constructor trees are the `_PaneRenderingMixin`
(`rendering.py:67`) / `_PaneTreeMixin` (`tree.py:777`) mixins, and the Code
section is built by `build_code_section()` (`ui/inspector/code/factory.py:138`)
as a `CodeSectionEditor` held by the pane (`view.py:82`) — not a mixin — with
value formatting in `fields.py:61`.

### 5. Specialized UI families

Folders:

- `ui/widgets/composite/base_flyout/`
- `ui/widgets/composite/calendar_widget/`
- `ui/widgets/composite/timeline_widget/`
- `ui/widgets/composite/sunburst_chart/`
- `ui/widgets/list_items/`
- `ui/widgets/overlays/`

Responsibilities:

- isolated feature families with multiple internal files;
- widgets that are too large to keep as single-module composites.

If a widget family starts needing private helpers, models, renderers, or interaction controllers, it should become a folder like this. There is no `unified_flyout/` folder in this tree — the toolkit's flyout specializations are `icon_action_flyout.py`, `indexed_toggle_flyout.py`, and `simple_options_flyout/`; `UnifiedFlyout` itself is an app-side class (it appears only in toolkit comments, e.g. `ui/managers/flyout_policy.py:6`).

The canonical surface primitive lives in `ui/surfaces/` — `Surface`,
`SurfaceManager`, `SurfaceHost`, data-only `SurfacePolicy`/`SurfaceAnchor`,
with placement/style/fade/lifecycle/contract mixins. See
[SURFACE_SYSTEM.md](SURFACE_SYSTEM.md) for the API and adapter boundary.
`base_flyout/` is now a thin compatibility layer: `widget.py` adds only the
flyout builder + keyboard map on `Surface`; `geometry.py`, `animation.py`,
`placement.py`, `lifecycle.py`, `style.py`, `contract.py` and `debug.py` are
re-export shims over `ui/surfaces/`. `FlyoutManager` is a proxy adapter over
`SurfaceManager`; its legacy attribute access (including test/tooling fields
such as `_registered_flyouts` and `_active_flyout`) forwards to the canonical
singleton.

The same split applies to `ui/windows/custom_title_bar/` (zones/balance in
`zones.py`, the min/max/close buttons as a real self-contained child
widget `WindowControlsCluster` in `window_controls.py` — it owns its own
buttons, slots and window-state refresh — the drag surface in `drag.py`,
fill/paint/theme hooks in `appearance.py`); the family is re-exported from
`ui/windows/__init__.py:3` (there is no `ui/windows/custom_title_bar.py`
shim in this tree). `ui/windows/window_controls.py:13` still holds the
`WindowControlsConfig` / `WindowControlsHandle` data types, not the cluster
widget.

## Directory Map

This is the practical meaning of the main folders.

### `ui/widgets/atomic/`

Simple widgets.

Put code here when:

- the widget is small;
- the widget has little or no internal decomposition;
- it is a basic primitive.

Do not put large subsystems here just because they are “single controls”.
`ComboBox` belongs in `ui/widgets/comboboxes/`.

`atomic/combobox.py` and `atomic/comboboxes.py` are thin re-export shims.
Canonical imports: `sli_ui_toolkit.widgets` or
`sli_ui_toolkit.ui.widgets.comboboxes`.

### `ui/widgets/buttons/`

The unified button system.

Typical internal split:

- public re-export;
- main widget facade (`Button`);
- declarative specs (`ButtonSpec`, `ButtonRegion`, behavior/shape specs);
- controller/runtime state (`ButtonController`);
- painter/layers;
- menu/dropdown helpers;
- group container.

Use this folder as the model for any control family that grows beyond one file.

`Button` is a thin `QWidget` facade. Extend specs, controller routing, layouts,
or renderer layers rather than growing ad-hoc state on the widget.

### `ui/widgets/comboboxes/`

ComboBox family.

Current split:

- `combo_box.py`
  Main `ComboBox`.
- `_overlay.py`
  Popup rendering and interaction.
- `_search.py`
  Search and ranking helpers.
- `_models.py`
  Small internal item model.
- `scrollable_combobox.py`
  Separate lightweight widget with different behavior.

This is the expected pattern for future medium-sized control families.

### `ui/widgets/composite/`

Reusable multi-widget assemblies.

A composite belongs here when:

- it owns layout and coordination between child widgets;
- it is not just a thin wrapper around a single primitive;
- it can be reused in multiple dialogs or apps.

### `ui/widgets/helpers/`

Pure UI helpers and drawing helpers.

This folder should contain code that:

- has no app-specific meaning;
- is reusable across multiple widgets;
- does not need widget ownership.

Typical examples:

- underline drawing;
- shadow drawing;
- overlay geometry calculations;
- the opt-in mixins widget classes adopt (`WheelScrollPolicyMixin`,
  `TokenOverrideMixin` — per-instance colour overrides plus the
  `resolve_token(widget, key)` lookup (`helpers/token_overrides.py:152`)
  every adopted painter reads through).

### `ui/managers/`

Shared UI stateful managers.

Use this layer for singleton-like or coordination objects such as:

- `ThemeManager`
- flyout manager / auto-hide coordination
- delayed action helpers
- `NavigationManager` — arrow-key navigation coordinator (see
  `docs/dev/NAVIGATION.md` for the full trial-dispatch contract and wiring
  guide)
- `WidgetDescriptor` / `WidgetRegistry` — unified widget self-description

#### `WidgetDescriptor` (unified widget self-description)

Replaces three parallel systems with one declaration:

| Old system | Section in `WidgetDescriptor` | What it provides |
|---|---|---|
| `InspectSpec` | `inspect: InspectSection` | family, config, state, tokens, docs |
| `NavigationSpec` | `navigation: NavigationSection` | navigate, focus_first, focus_last |
| `ActionDescriptor` | `action: ActionSection` | action_id, label, shortcut, run |

Widgets declare a `WidgetDescriptor` as a class or instance attribute:

```python
class MyWidget(QWidget):
    # Instance-level (set in __init__):
    def __init__(self):
        super().__init__()
        self.widget_descriptor = WidgetDescriptor(
            family="MyWidget",
            navigation=my_toolbar_rows_section,  # any NavigationSection impl
        )
```

`navigation` holds a `NavigationSection` *implementation* (a
`ToolbarRowsSection`, `IconListNavSection`, or any other object satisfying
the `owns`/`navigate`/`focus_first`/`focus_last`/`extra_keys` Protocol in
`ui/managers/navigation_manager.py`) — it is a Protocol, not a
constructible dataclass, so build the section itself first and assign it.
Call `register_navigation(owner)` to read it back off and register it with
`NavigationManager` — see `docs/dev/NAVIGATION.md` for the full guide,
including `NavRowBuilder` for accumulating a page's rows in order.

The `WidgetRegistry` singleton collects descriptors. Consumers
(`NavigationManager`, inspector, palette) query the registry.

**Backward compatibility:** `WidgetRegistry.get_for_class()` auto-converts
existing `inspect_spec = InspectSpec(...)` declarations to `WidgetDescriptor`
via `WidgetDescriptor.from_inspect_spec()` (`ui/widget_descriptor.py:103`,
called by `get_for_class()` at `:157`). No code changes needed for
widgets that only use `InspectSpec`.

### `ui/services/`

UI-related services that are not widgets.

Examples:

- icon services;
- window prewarm helpers.

### `workers/`

Generic async helpers built around Qt worker primitives.

Keep this folder generic. If a worker knows app business rules, it belongs in the app, not here.

## Import Rules

Use these rules to keep the package readable.

### Allowed

- widgets depend on `ThemeManager`, helpers, and small shared config;
- composite widgets depend on atomic widgets, buttons, comboboxes, helpers, and managers;
- public aggregators re-export from implementation modules;
- private modules inside one widget family can import each other.

### Avoid

- helpers importing widgets;
- atomic widgets importing composite widgets;
- broad sideways imports between unrelated widget families;
- business logic in toolkit widgets;
- app resource conventions inside toolkit code.

If two widget families start depending on each other heavily, there is usually a missing lower-level helper or service.

## How To Add New Code

Use this decision tree.

### Add to `atomic/`

When the new thing is:

- a small standalone control;
- a label, line edit, spinner, switch, checkbox, or similarly small primitive.

### Add a new folder like `buttons/` or `comboboxes/`

When the control family:

- is still one conceptual widget type;
- already needs private helpers, painter logic, popup logic, models, or internal state modules;
- benefits from keeping a thin public re-export and several private files.

### Add to `composite/`

When the new thing:

- assembles multiple existing widgets;
- owns a layout shell or interaction shell;
- is reusable but not “atomic”.

### Add a specialized subfolder under `composite/`

When the composite itself becomes a subsystem with:

- models;
- scene/view layers;
- rendering helpers;
- multiple interaction modes.

## How To Move Code Without Breaking Apps

Safe pattern when relocating an implementation:

1. Move the real implementation to a better folder.
2. Keep the previous module path as a thin import shim (or update all call
   sites in the same change if the path was never public).
3. Keep `widgets.py` exporting the same public names.
4. Update docs to point to the canonical location.

## Host-App Boundary

Keep these outside the toolkit:

- app icon enums and asset paths;
- app resource directory conventions;
- app translation content;
- app business rules and state transitions;
- app-specific plugins or controllers.

The toolkit should accept those via:

- `configure_icon_resolver(...)`
- `configure_i18n(...)`
- `configure_toolkit(...)`
- constructor parameters and thin app adapters.

Good example:

- `MarkdownHelpDialog` in the toolkit is generic.
- `help_sections.py` provides generic ordered-markdown discovery.
- the app-specific help adapter stays in the app and only chooses resource paths, title, icon, and language.

## Common Mistakes

- Treating `README.md` as the full API manual.
- Adding app-specific behavior directly into toolkit widgets.
- Importing deep internal modules from app code when a public re-export exists.
- Keeping a growing widget in one giant file after it has clearly become a widget family.
- Duplicating shared painting or geometry logic instead of moving it into `helpers/`.

## Current High-Level Shape

If you just need the mental model, it is this:

- bootstrap/configuration at the package root;
- stable public widget exports in `widgets.py`;
- primitives in `atomic/`, `buttons/`, and `comboboxes/`;
- reusable assembled widgets in `composite/`;
- larger specialized subsystems in their own subfolders;
- host-app specifics injected from outside.
