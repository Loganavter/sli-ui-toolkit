# SLI UI Toolkit — Full API Catalog

All public names are importable from `sli_ui_toolkit.widgets` unless noted otherwise.

This document is the public reference.

If you are onboarding instead of looking up a symbol, start with [../../README.md](../../README.md).
If you are changing internals, also read [../dev/ARCHITECTURE.md](../dev/ARCHITECTURE.md).

---

## Import Layers

### `from sli_ui_toolkit import ...`

Small convenience surface for app bootstrap and commonly used primitives.

Exports (authoritative list: `src/sli_ui_toolkit/__init__.py:66-124`):

- `LabelVariantSpec`, `register_label_variant`, `get_label_variant` (the variant entry + registry;
  the `Label` widget itself is no longer exported — use `Text(mode="plain")`) (`src/sli_ui_toolkit/__init__.py:31,37,41`)
- `GenericWorker`, `WorkerSignals` (`src/sli_ui_toolkit/__init__.py:27`)
- `ThemeManager`, `refresh_theme_subtree`, `ThemedContainer`, `ThemedWidget` (`src/sli_ui_toolkit/__init__.py:28,32-33`)
- `TranslationManager`, `ToolkitTranslationEvents`, `Translator` (`src/sli_ui_toolkit/__init__.py:11-24`)
- `WidgetStyleTokens`, `read_widget_style`, `update_widget_style` (`src/sli_ui_toolkit/__init__.py:47-51`)
- `configure_i18n`, `configure_toolkit`, `FlyoutTimingConfig` (`src/sli_ui_toolkit/__init__.py:4,11-24`)
- `tr`, `get_current_language`, `emit_language_changed`, `translation_events` (`src/sli_ui_toolkit/__init__.py:11-24`)
- `install_translator`, `bind_translator`, `translator_for` (`src/sli_ui_toolkit/__init__.py:11-24`)
- `get_log_directory`, `get_unique_filepath`, `resource_path` (`src/sli_ui_toolkit/__init__.py:6,25-26`)
- `setup_logging`, `setup_simple_logging` (`src/sli_ui_toolkit/__init__.py:6-10`)
- `install_application_tooltips`, `set_application_tooltips_enabled`, `application_tooltips_enabled`,
  `set_tooltip_offset`, `tooltip_offset` (`src/sli_ui_toolkit/__init__.py:34,39,42,46-47`)
- `CustomTitleBar`, `TitleBarPresets` (`src/sli_ui_toolkit/__init__.py:52-64`)
- `WindowChrome`, `WindowChromeConfig`, `WindowControlsConfig` (`src/sli_ui_toolkit/__init__.py:52-64`)
- `decorate_dialog`, `apply_frameless`, `set_frameless_runtime`, `remove_frameless`, `resolve_csd_band`, `set_window_bg_color` (`src/sli_ui_toolkit/__init__.py:52-64`)
- `reset_toolkit_config` (`src/sli_ui_toolkit/__init__.py:4`), `DEFER_CLICK_AWAIT_RIPPLE`, `get_default_defer_click` / `set_default_defer_click`, `get_default_underline_fade` / `set_default_underline_fade`, `get_ripple_duration_ms` / `set_ripple_duration_ms` (`src/sli_ui_toolkit/__init__.py:30-45`)
- `I18nStateError` (`src/sli_ui_toolkit/__init__.py:12`), `FLUENT_LIGHT` / `FLUENT_DARK` (`src/sli_ui_toolkit/__init__.py:5`), `__version__` (`src/sli_ui_toolkit/__init__.py:3`)
- Popup menus: `popup_context_menu_for_anchor` (`src/sli_ui_toolkit/__init__.py:40`). `ContextMenu` and `entries_from_labeled_data` are exported from `sli_ui_toolkit.widgets`, **not** from the top level (`src/sli_ui_toolkit/widgets.py:98,105`) — see **ContextMenu** in widgets catalog

See [WINDOW_CHROME_API.md](WINDOW_CHROME_API.md) for title bar zones, menu strips, and flyout anchors.

### `from sli_ui_toolkit.widgets import ...`

Main public widget catalog — everything below. It also re-exports the
host-facing button extension API (`VariantSpec`, `ButtonState`, `register_variant`,
`RowsContent`, `outline_width`, `rounded_rect_path`) and the rich-document block
model/parsers (`InlineKind`, `InlineSpan`, the block dataclasses,
`parse_markdown_blocks`, `parse_help_blocks` (deprecated alias of
`parse_markdown_blocks`), `parse_html_blocks`).

### `from sli_ui_toolkit.devtools import ...`

Host-run audit helpers plus the widget-inspector extension API
(`InspectorWindow`, `InspectorController`, `InspectSpec`, `register_family`,
`inspect_widget`, ...). Inspector names are lazily imported on first access so
`sli_ui_toolkit.widgets` never imports this package.

All public facades re-export the same objects as the internal implementation
modules (no wrappers or copies); internal `sli_ui_toolkit.ui.*` paths stay
reachable for toolkit internals.

### `from sli_ui_toolkit.style import ...`

Canonical home for `WidgetStyleTokens`, `read_widget_style`,
`update_widget_style`, and `icon_size_qsize` (`src/sli_ui_toolkit/style.py:14-17`).
The first three are re-exported from `sli_ui_toolkit`
(`src/sli_ui_toolkit/__init__.py:47-51`) and `sli_ui_toolkit.widgets`
(`src/sli_ui_toolkit/widgets.py:223-227`); `icon_size_qsize` is **style-only**
(import it from `sli_ui_toolkit.style`), not a top-level or widgets re-export.

Implementation-specific imports are also available for toolkit internals, for
example `sli_ui_toolkit.ui.widgets.comboboxes.ComboBox`. Prefer
`sli_ui_toolkit.widgets` for application code. Thin shims under
`sli_ui_toolkit.ui.widgets.atomic.combobox*` re-export the same types.

---

## Atomic Widgets

### Button (unified)

Composable `Button` with icons, text, toggle, long-press, badges, menus, and
multi-region layouts.

```python
from PySide6.QtGui import QColor

from sli_ui_toolkit.widgets import (
    BackgroundLayer,
    Button,
    ButtonGroup,
    ButtonRegion,
    ButtonSpec,
    ClickBehavior,
    Divider,
    DrawContext,
    HorizontalSplit,
    Layer,
    OverlayPainterCallback,
    OverlayPainterLayer,
    RippleLayer,
    ShapeSpec,
    VerticalSplit,
    default_layers,
)

# Icon-only toggle
btn = Button(AppIcon.MAGNIFIER, toggle=True)

# Icon pair (unchecked/checked icons)
btn = Button(icon=(AppIcon.VERTICAL, AppIcon.HORIZONTAL), toggle=True)

# Text button in dialog
btn = Button(text="Browse…", variant="surface")

# Icon + text with dialog/action surface style
btn = Button(AppIcon.SAVE, text="Save", variant="surface")

# Long press support
btn = Button(AppIcon.DELETE, long_press=True, background_color=QColor("#D93025"))

# Popup menu (app-owned ContextMenu)
from sli_ui_toolkit.widgets import entries_from_labeled_data, popup_context_menu_for_anchor

btn = Button(AppIcon.MODE)
btn.clicked.connect(
    lambda: popup_context_menu_for_anchor(
        btn.window(),
        btn,
        entries_from_labeled_data([("Option A", "a"), ("Option B", "b")], current="a"),
    )
)

# Badge overlay
btn = Button(AppIcon.MAGNIFIER, toggle=True, badge="3")

# Split button with two independently clickable regions
btn = Button(
    regions=[
        ButtonRegion(id="add", icon="add"),
        ButtonRegion(id="remove", icon="remove", enabled=can_remove),
    ],
    split=VerticalSplit(),
    divider=Divider(),
)
btn.regionClicked.connect(lambda region_id: ...)

# Linked regions: shared hover/press state across a "card"-style capsule
btn = Button(
    regions=[
        ButtonRegion(id="icon", icon="photo", group="card"),
        ButtonRegion(id="text", rows=[...], group="card"),
    ],
    split=HorizontalSplit(),
)

# Photographic cover (scene thumbnails) — pixmap fills the region; corner_radii
# also clips the image. Prefer this over icon=QIcon(pixmap).
btn = Button(
    regions=[
        ButtonRegion(
            id="cover",
            pixmap=thumb_pixmap,
            image_fill="cover",
            corner_radii=(10, 10, 0, 0),
            group="card",
        ),
        ButtonRegion(id="text", rows=[...], group="card"),
    ],
    split=VerticalSplit(),
)
btn.update_region("cover", pixmap=new_thumb, corner_radii=(12, 12, 0, 0))

# Arbitrary path-shaped regions are supported through path_fn/z_index
btn = Button(
    regions=[
        ButtonRegion(id="base", rect_fn=lambda r: r, z_index=0),
        ButtonRegion(id="center", rect_fn=lambda r: r, path_fn=diamond_path, z_index=10),
    ],
)

# Declarative spec API
btn = Button.from_spec(
    ButtonSpec(
        regions=(
            ButtonRegion(id="add", icon="add", action="counter.add"),
            ButtonRegion(id="remove", icon="remove"),
        ),
        split=VerticalSplit(),
        divider=Divider(),
        shape=ShapeSpec(size=(36, 36), corner_radius=6),
    )
)
```

**Constructor parameters** (`src/sli_ui_toolkit/ui/widgets/buttons/button.py:308`):

| Parameter | Type | Description |
|-----------|------|-------------|
| `icon` | icon / (icon, icon) | Single icon or (unchecked, checked) pair |
| `text` | str | Text label (with or without icon) |
| `toggle` | bool | Checkable on/off behavior |
| `long_press` | bool | Emit `longPressed` after hold delay |
| `badge` | str/int | Small overlay badge text |
| `show_underline` | bool | Bottom color underline |
| `underline_color` | QColor/list/None | Explicit underline color or color segments |
| `underline_thickness` | float/None | Explicit underline thickness in pixels (uncapped) |
| `underline_tongue_reach` | float/None | How high (px) the underline's end caps climb the sides; `0` = square ends, `None` = matches corner radius |
| `underline_ring` | bool | Draw the underline as a closed frame around the whole button instead of a bottom band |
| `variant` | str | Visual variant (see below) |
| `wheel_requires_focus` | bool | Require focus before wheel events reach attached capabilities (see BUTTON_API.md's Capability Management section) |
| `regions` | list[ButtonRegion] | Optional multi-region content/behavior model |
| `split` | SplitLayout | Region geometry (`HorizontalSplit`, `VerticalSplit`, `GridSplit`, `CustomSplit`) |
| `divider` | Divider/None | Optional whole-widget divider rendering between split regions |
| `spec` | ButtonSpec | Declarative control description used by `Button.from_spec(...)` |
| `size` | (w, h) | Fixed size |
| `parent` | QWidget | Parent widget |

There is no `menu=` constructor parameter — `Button` has no `menu` attribute
(`src/sli_ui_toolkit/ui/widgets/buttons/button.py:308-330`). Dropdown menus are
app-owned: connect `clicked` to `popup_context_menu_for_anchor(...)` as in the
example above.

**Variants:**

The built-in registered variants are `default`, `surface` and `ghost`
(`src/sli_ui_toolkit/ui/widgets/buttons/variants.py`); hosts can add more
through the public extension API exported from `sli_ui_toolkit.widgets`
(also from `sli_ui_toolkit.ui.widgets.buttons`):

| Name | Description |
|------|-------------|
| `VariantSpec` / `CustomPalette` | Frozen variant description (`name`, `token_prefix`, optional `resolve_bg`) and derived colour palette. |
| `register_variant(spec)` / `get_variant(name)` | Register or look up a variant (fallback to `"default"`). |
| `resolve_background(spec, states, tm)` / `resolve_background_layers(spec, states, tm)` | Resolve the variant background as one colour or ordered paint layers. |
| `derive_custom_palette(base, variant_name=None)` | Derive a state palette for an arbitrary seed colour under a variant. |
| `ButtonState` | State enum (`HOVERED`, `PRESSED`, `CHECKED`, `DISABLED`, `FOCUSED`) used in state sets and `region_states`. |

| Variant | Theme prefix | Border | Use case |
|---------|-------------|--------|----------|
| `"default"` | `button.toggle` | no | Toolbar toggles (default) |
| `"primary"` | `button.dialog.default` (remapped to `"surface"`) | yes | Deprecated alias for `"surface"`; the warning text says removed in `0.3.0` (`src/sli_ui_toolkit/deprecations.py:15,177-182`) |
| `"surface"` | `button.dialog.default` | yes | Dialog buttons |
| `"ghost"` | `button.toggle` with a transparent normal fill | no | Invisible until hovered (`src/sli_ui_toolkit/ui/widgets/buttons/variants.py:81,193-203`) |

**Signals:**

| Signal | Description |
|--------|-------------|
| `clicked` | Click or short-click (when `long_press=True`) |
| `shortClicked` | Alias for click in long-press mode |
| `toggled(bool)` | Toggle state changed |
| `longPressed` | Long press detected |
| `rightClicked` | Right mouse button |
| `middleClicked` | Middle mouse button |
| `regionClicked(str)` | Region click by id |
| `regionPressed(str)` / `regionReleased(str)` | Region press/release by id |
| `regionToggled(str, bool)` | Region toggle state changed |
| `regionLongPressed(str)` | Region long press detected |
| `actionTriggered(str, object)` | Declarative behavior action id and payload |

**Runtime methods:**

| Method | Description |
|--------|-------------|
| `setUnderlineColor(QColor\|list\|None)` | Set underline color |
| `setUnderlineThickness(float\|None)` | Set underline thickness in pixels (uncapped) |
| `setUnderlineTongueReach(float\|None)` | Set how high the underline's end caps climb the sides |
| `setUnderlineRing(bool)` | Draw the underline as a closed frame instead of a bottom band |
| `setBadge(str)` | Update badge text |
| `setBadgeStyle(filled=..., background_color=..., border_color=..., text_color=...)` | Configure badge outline/fill colors. Badges are outline-only by default. |
| `set_footer_mode(bool)` | Flat top, rounded bottom (for footer buttons) |
| `set_show_strike_through(bool)` | Red diagonal strikethrough |
| `set_override_bg_color(QColor)` | Exact base fill (hover/pressed still apply unless locked) |
| `set_bg_locked(bool)` | When True, paint base only (no hover/pressed overlays) |
| `set_hover_color(QColor \| None)` | Widget/`_main` local hover overlay (`None` = standard) |
| `set_hover_compose("replace"\|"stack")` | Apply hover compose mode to every region |
| `setHoverHost(host)` | Composite-card hover: while the pointer is inside `host` (the enclosing card), the button reads hovered (`HoverCoordinator`); `None` clears |
| `setHoverHosts(hosts)` | Peer hover hosts (e.g. `ButtonFamily` shared-hover membership): while the pointer is inside any listed widget every non-disabled region reads hovered; `None`/empty clears |
| `set_background_color(QColor)` | Custom seed → derived palette |
| `set_regions(list[ButtonRegion], split=..., divider=...)` | Replace region geometry/content at runtime. Reconciles by region id — same-id regions keep their hover/ripple/capability state, not a full reset |
| `set_spec(ButtonSpec)` | Replace the full declarative control description at runtime |
| `update_region(region_id, **changes)` | Replace one or more static `ButtonRegion` fields on a single region, leaving other regions and this region's runtime state untouched (see [BUTTON_API.md](BUTTON_API.md#updating-one-region-at-runtime)) |
| `setRegionChecked(region_id, checked, emit=True)` | Set a region's CHECKED state from code — generalizes `setChecked()`, which is hardcoded to `"_main"` |
| `region(region_id)` | Live `RegionHandle` exposing both static config and runtime state as plain attributes, e.g. `button.region("copy").checked = True`; `.rect` reads its live geometry |
| `region_states(region_id)` | Read-only `frozenset[ButtonState]` snapshot for one region |
| `regions()` | Copy of the current `list[ButtonRegion]` (mutating the returned list has no effect — use `update_region`/`set_regions`) |
| `region_rects()` | Read-only `{region_id: QRectF}` of live region geometry in the button's own coordinates (recomputed on demand) |
| `region_rect(region_id)` | Live `QRectF` for one region (`ValueError` on an unknown id) |
| `setFlyoutOpen(bool)` | Visual state for attached flyout |

**Underline scaling:** underline thickness, tongue reach, and arc radius scale proportionally with widget height (baseline: 32 px). This ensures visibility on high-DPI / large UI modes.

**Underline geometry:** the band is built from rounded-rect path boolean ops (never a stroked arc), so it cannot spill past the button's own rounded corners at any thickness. See `underline_tongue_reach`/`underline_ring` above and [BUTTON_API.md](BUTTON_API.md#custom-styling) for the full explanation and an example.

### ButtonGroup

Container that groups buttons with a shared label.

```python
group = ButtonGroup([btn1, btn2, btn3], label="View")
```

### Other Button Widgets

| Widget | Description |
|--------|-------------|
| `InstancesCounterButton` | Segmented add/remove counter button implemented as a thin `Button` regions subclass. |

Deprecated button widget names such as `IconButton`, `ToggleIconButton`,
`ScrollableIconButton`, `AutoRepeatButton`, `ToolButton`, `ToolButtonWithMenu`,
`ButtonGroupContainer`, `ButtonType`, and `ButtonMode` are lookups only. Explicit
imports emit `DeprecationWarning`; these names are not in `__all__` (`src/sli_ui_toolkit/widgets.py:445-459`) and the warning text says they will be
removed in `0.3.0` (`src/sli_ui_toolkit/deprecations.py:15,82-99`).

### ContextMenu

Theme-aware native `QMenu` for right-click commands. Full reference,
constructor/builder API, and `defer_trigger` details:
**[CONTEXT_MENU_API.md](CONTEXT_MENU_API.md)**.

| Name | Description |
|------|-------------|
| `ContextMenu` / `ContextMenuBuilder` / `ContextMenuAction` | Declarative right-click menus with a chainable builder. |
| `popup_context_menu_for_anchor` / `show_context_menu` | Convenience popup helpers. |
| `MenuStrip` / `MenuStripMenu` | Title-bar menu triggers over the same entries: triggers are painted regions of the bar (no per-menu child `Button`) and each opens its own `ContextMenu` below itself, one at a time, with a `ToolbarRowsSection` for host navigation. See [CONTEXT_MENU_API.md](CONTEXT_MENU_API.md#menustrip--title-bar-menu-triggers). |

### Labels

One painted text widget (`Text`), typography options, and built-in presets:
**[LABELS_API.md](LABELS_API.md)**.

Rich-document layout reports its content height without the trailing `BLOCK_SPACING`
after the last block (interior block gaps stay), so a single-line tooltip or rich host
keeps symmetric top and bottom padding; hosts own outer padding (`set_doc_inset`).

| Widget | Description |
|--------|-------------|
| `Text` / `TextConfig` | The display widget: `mode="plain"` (static text), `mode="rich"` (read-only rich document: CommonMark+GFM markdown through the markdown-it token adapter — headings, paragraphs, nested blockquotes with left rule, thematic breaks, fenced/indented code, nested lists with task checkboxes and ordered `start`, links/autolinks, strikethrough, GFM tables with alignment, `:::figure` and `{#anchor}`, plus the inline HTML subset — or an HTML subset via `set_html`: paragraphs and rich headings with inline spans, blockquote, hr, figure/figcaption and sized img via `resolve_asset`, lists with nested ul/ol, tables with caption/thead/tbody/tfoot/align/colspan, pre, inline bold/italic/underline/strike/sub/sup/mark/code/links/colour plus inline CSS and simple `<style>` class/element/id rules; rowspan merging, full CSS/layout, dl/dt/dd semantics, interactive details and inline images are not modelled — not a full HTML/CSS/QLabel engine), `mode="code"` (editable buffer). See [LABELS_API.md](LABELS_API.md#text-plain-mode). `canvas()` returns the hosted painted surface in engine modes (`None` in plain mode) for host-owned chrome: line-number map, fold rows, `line_at`, event filters. |
| Rich block model & parsers | `InlineKind`, `InlineSpan`, `HeadingBlock`, `CodeBlock`, `ParagraphBlock`, `ListBlock`, `ImageBlock`, `FigureBlock`, `TableBlock`, `BlockquoteBlock`, `HrBlock`, `HelpBlock`, `parse_markdown_blocks`, `parse_help_blocks` (deprecated alias of `parse_markdown_blocks`), `parse_html_blocks`, `collect_heading_anchors`, `blocks_to_plain_text` — all exported from `sli_ui_toolkit.widgets` for hosts that build `Text.set_blocks(...)` content or help search/TOC indexes. See [LABELS_API.md](LABELS_API.md#rich-document-block-model). |
| `TextScrollArea` | Scroll host for one painted `Text` (the composition `TextView` used to be): toolkit scrollbar, transparent viewport, rounded border overlay, `set_panel_fill(color|None)`, and `canvas()`/`editor()` for the hosted surface. Import: `sli_ui_toolkit.widgets` (also reachable at `sli_ui_toolkit.ui.widgets.composite`). |
| `LabelVariantSpec` | Preset entry for the variant registry. `register_label_variant` / `get_label_variant` are the names exported from `sli_ui_toolkit` and `sli_ui_toolkit.widgets` (`src/sli_ui_toolkit/__init__.py:31,37,41`); `register_text_variant` / `get_text_variant` live in `sli_ui_toolkit.ui.widgets.text` (`src/sli_ui_toolkit/ui/widgets/text/__init__.py:13,27`). |
| `DropZoneLabel` | Drag-and-drop zone visuals with file accept logic (internally a `Label`, kept for that subclass). |
| `ImageLabel` | Painted static-image label: `setPixmap`/`pixmap`, `setScaledContents` (stretches over the contents rect like `QLabel`), `setAlignment` (defaults to QLabel's left+vcenter, placed with `QStyle::alignedRect` arithmetic), transparent or `background_token` surface, DPR-aware `sizeHint`. No text — `setText` warns and is ignored. Byte-identical to `QLabel` for unscaled pixmaps. |

> **`Label` / `LabelConfig` are no longer part of the public surface** (text-unification wave C).
> The class still exists at `sli_ui_toolkit.ui.widgets.atomic.text_labels.Label` for the three
> capabilities `Text` does not cover yet (native text-interaction flags, plain-mode rich text with
> clickable anchors, inline pixmaps); hosts should import `Text` and use `mode="plain"`.

### Inputs & Other Atomic Controls

Text inputs, toggles, sliders, scroll areas, spinners, and grouped
containers — constructor kwargs, underline/wheel-focus policy, and runtime
setters for every widget below: **[INPUTS_API.md](INPUTS_API.md)**.

| Widget | Description |
|--------|-------------|
| `CustomLineEdit` | Themed line edit with rounded input paint and configurable alignment/underline. |
| `CheckBox` / `RadioButton` | Custom-painted checkbox/radio. |
| `Slider` | Custom-painted slider with accent track and optional custom track painter. |
| `SpinBox` | Custom-painted compact spinbox. |
| `DoubleSpinBox` | Float-valued `SpinBox` variant — `single_step`/`decimals` for display formatting, values snap to the step grid, scale-aware like `SpinBox`. |
| `Switch` | Custom-painted toggle switch. |
| `ComboBox` / `ScrollableComboBox` | Custom-painted combo box family. `setMaximumContentsLength(count)` caps the field's width hint at the first `count` characters of the widest item (longer values elide, tooltip keeps the full text). |
| `TimeLineEdit` | Compact toolkit-painted `HH:mm` input. |
| `MinimalistScrollBar` / `OverlayScrollArea` | Thin/overlay-style scrollbars; `OverlayScrollArea` builds its opt-in `_EdgeFade` child only on the first real overflow. Composable visibility policy: `ScrollbarPolicy` / `ScrollbarTrigger` / `ScrollbarPolicyContext` / `FADE_DEFAULT` with presets (`browser`, `always_visible`, `always_hidden`, `scroll_only`, `hover_fade`, `hover_hold`) plus global `set_scrollbar_policy(policy)` / `scrollbar_policy()`, per-bar `MinimalistScrollBar.set_policy()`, per-axis `OverlayScrollArea.set_scrollbar_policy(policy, axis=...)` and `OverlayScrollbarConfig(policy=...)`. Deprecated shims: `ScrollbarBehavior`, `set_scrollbar_behavior`, `scrollbar_behavior` — see INPUTS_API.md § Scrolling. |
| `SurfaceScrollArea` | Scroll area painting its surface from a theme token (`surface.background` default, `src/sli_ui_toolkit/ui/widgets/atomic/minimalist_scrollbar.py:1786`) — token fill or transparent mode; `content_inset` reproduces a stock `QScrollArea` frame. |
| `SurfacePanel` | Container that paints a token background (`background_token`, optional `radius` and `border_token`) — the toolkit answer to a page's `QWidget{background-color}` rule, with no stylesheet involved. |
| Painted surface hosts | A widget that visibly fills a surface exposes `painted_surface_colour() -> QColor` (or a `background_token()` hook, as `SurfacePanel`/`RichTextView`/`TextListWidget` do) so scroll/console edge fades derive that exact colour (`ConsoleView`, `ListPanel`, `IconListWidget`, `DeckTile`, `TopTabPane`, `SidebarDialogShell.content_area`, `ProcessConsoleWidget`, `MarkdownHelpDialog`). Palette-only ancestors resolve their painted `backgroundRole`; a transparent child's reset palette is skipped. |
| `LoadingSpinner` | Animated conical-gradient loading spinner. |
| `ProgressBar` | Painted progress bar: determinate fill or an indeterminate moving chunk, `normal`/`success`/`error` states from tokens (`progress.track.background`, `progress.fill`/`success`/`error`, `progress.text` for the centred label), optional centred text; no stylesheet and no `QProgressBar` subclass. |
| `CustomGroupWidget` / `CustomGroupBuilder` | Grouped widget container with builder pattern. Its fieldset frame and legend are dialog-family chrome (`dialog.border` / `dialog.text` over `surface.background`) and the file declares `# token-family: dialog`. |
| `WheelScrollPolicyMixin` | Mixin for widgets that must ignore wheel scrolling until they own focus (opt-in `WheelScrollPolicy` handling; see INPUTS_API.md). |

`ProgressBar` replaces a hand-painted bar in one import swap:

```python
from sli_ui_toolkit.widgets import ProgressBar

bar = ProgressBar(maximum=100, height=8)
bar.setValue(42)
bar.setText("42%")           # text=None (default) paints no label
# an export finished successfully:
bar.setState("success")
# bytes are unknown up front:
bar.setIndeterminate(True)
```

---

## Composite Widgets

### Tabs

Two independent tab families — content-section tabs vs. closable workspace
tabs. Full constructor options and behavior: **[TABS_API.md](TABS_API.md)**.

| Widget | Description |
|--------|-------------|
| `TopTabBar` / `TopTabHost` | Horizontal content-section tabs for dialogs (export settings, wizards). Not for closable workspace documents. `set_tab_change_guard(fn)` installs a veto consulted before a user-gesture switch (`fn(index) -> bool`); programmatic `setCurrentIndex` bypasses it. `painted_tabs=True` paints all tabs in the bar (no per-tab child `Button`; bar-owned hit-testing/focus/veto), while the default/`tab_factory` path retains child-button compatibility. `TopTabHost` resizes/settles only the current page and fits a deferred page synchronously when it becomes current. |
| `AdaptiveTabStrip` | Compact workspace-style tabs with a trailing add button, painted close glyphs/hit regions (no per-tab close slot/Button QWidget children), adaptive close buttons and opt-in drag reordering; host-installed real close widgets via `setTabButton` remain supported. |

### Rows

| Widget | Description |
|--------|-------------|
| `ControlRow` | One labelled control: `ControlRow(control, label=..., hint=..., units=..., label_variant="group-title", orientation="vertical")` puts a title above (default `vertical`) or left of (`horizontal`, fixed label column re-read through `UiScale`) any toolkit widget, with an optional `caption` hint below and a units suffix after the control. `set_control` swaps the hosted widget and releases the previous one (reparented to `None`, never deleted); `set_label`/`set_hint`/`set_units` toggle each part. No QSS: title, hint and suffix are owner-painted text (no child `Text` by default); `ensure_text_widget(part)` materialises a real `Text` for hosts that need one. Import: `sli_ui_toolkit.widgets`. |

### Flyouts & Panels

| Widget | Description |
|--------|-------------|
| `BaseFlyout` | Base class for anchored flyout widgets. |
| `SimpleOptionsFlyout` | Flyout displaying a list of clickable text options; default option rows paint their label in the `_SimpleRow` button (no child `Text` widget), while `set_rows` arbitrary widgets remain supported. |
| `IconActionFlyout` / `IconAction` | Customizable horizontal flyout for icon action buttons. |
| `IndexedToggleFlyout` | Flyout with numbered toggle slots (show/hide per instance). |
| `ListPanel` | Generic scrollable multi-select list panel (marquee selection, drag&drop indicators); rows via a host row factory. Import: `sli_ui_toolkit.widgets`. |

`BaseFlyout.show_aligned(anchor_widget, anchor_point="bottom-center", flyout_point="top-center", ...)`
aligns a named point on the anchor to a named point on the flyout. Point strings
use vertical-horizontal tokens such as `"top-left"`, `"center-right"`, or
`"bottom-center"`; the `"center"` half can be omitted for centered edge points,
for example `"top"`. Shorter `position="top"` / `"bottom-left"` forms are also
accepted (deprecated alias of the point API).

`animation` defaults to `None` (resolving to
`FlyoutTimingConfig.default_flyout_animation`, itself `"none"` unless a host
sets it via `configure_toolkit`). Modes: `"none"` (appears in place), `"slide"`
(slides in from the direction opposite its offset), `"fade"` (opacity 0→1 at
the final position), `"slide-fade"` (both). A `"fade"`/`"slide-fade"` show makes
the matching `hide` fade out too. `animation_axis`: `"auto"` (default, along the
anchor→flyout vector), `"vertical"`/`"horizontal"` (Y/X only), `"diagonal"`
(both axes at full `animation_distance` independently, for corner-aligned
flyouts). Focus and preview-mode rules are in the `show_aligned` docstring.

### Dialogs & Navigation

Sidebar-shell dialogs, in-dialog navigation lists, and markdown/native help
viewers — constructor options and a full wiring example:
**[DIALOGS_API.md](DIALOGS_API.md)**.

| Widget | Description |
|--------|-------------|
| `SidebarDialogShell` / `ScrollableDialogPage` | Sidebar + stacked pages dialog container (`sidebar_header=` pins a widget above the nav list), and a ready-made scrollable content page. |
| `Splitter` / `SplitterHandle` | `QSplitter` whose handle paints the toolkit divider: one **device** pixel of `dialog.border` over `surface.background`, crisp at any `devicePixelRatio`, scaled handle width, double-click resets to equal panes. Import: `sli_ui_toolkit.widgets`. |
| `IconListWidget` / `IconListItem` | Icon-based navigation list for sidebar shells — in-place search filtering (`set_search_text`, ComboBox-style visible-index pool, no per-keystroke rebuilds; `search_texts` for cross-language haystacks). |
| `MarkdownHelpDialog` / `MarkdownHelpSection` | Painted markdown help dialog (`Text` in rich mode; no `QTextBrowser`/HTML) with anchors, TOC, and `help://slug#anchor` navigation. |
| `MessageDialog` / `MessageResult` | Painted message/confirm dialog (`QMessageBox` replacement): selectable body, optional "don't show again" box, `information`/`warning`/`critical` conveniences, `question(...) -> bool`. |
| `TextInputDialog` | Single-line prompt on `CustomLineEdit` (`QInputDialog.getText` replacement): `get_text(...) -> (text, ok)`, validator gate, Enter/Escape. |
| `DialogActionBar` | Primary (+optional secondary) button row with `accepted`/`rejected`; used by both dialogs, embeddable on its own. |
| `BaseDialog` / `setup_dialog_scaffold(dialog, main_layout, ok_text, cancel_text="Cancel", show_cancel_button=True)` / `auto_size_dialog(dialog, min_width=0, min_height=0)` | The `QDialog` both toolkit dialogs sit on: the base class (host keeps applying its frameless decorator), the scaffold that appends the ok/cancel row and exposes `dialog.ok_button`/`cancel_button`, and the content-derived resize (posted while hidden, settled synchronously once visible). Import: `sli_ui_toolkit.widgets`. |

> **`HelpDocumentView` and `TextView` are gone** (text-unification wave C). Both bodies
> were already the shared engine under `ui/widgets/text/engine/`; the widgets around them
> are deleted, not deprecated-in-place. Migration:
> `TextView(...)` → `Text(..., mode="code", editable=True)` for the buffer, composed with a
> scrolling host — `Text` is a plain `QWidget` and never scrolls. In the toolkit,
> `TextScrollArea` is that host (toolkit scrollbar + transparent viewport + rounded frame,
> `set_panel_fill(color|None)` for a raised well, `canvas()` for the painted surface):
> `TextScrollArea(source, mode="code")` forwards `text`/`set_text`/`is_editing`/
> `enter_edit_mode`/`exit_edit_mode`/`editor`/`changed`. Replace `is_document()` with
> `mode() == "rich"` and `enter_edit_mode()`'s non-scrolling siblings with
> `Text.set_editing(bool)`.
> `HelpDocumentView(md)` → `Text(md, mode="rich")` plus host-owned chrome: the TOC list,
> the image lightbox and the search box are composed by the HOST (`Text` only emits
> `linkActivated`/`imageActivated` and exposes `anchor_y`/`scroll_to_anchor`/
> `scroll_to_text`/`size_hint_from_content`). The `composite.text_view` and
> `composite.help_document` packages no longer exist; their engine modules live under
> `sli_ui_toolkit.ui.widgets.text.engine.{markdown,canvas,document_canvas,layout,…}`.

### Console, Logging & Notifications

Live process/log consoles and transient toast notifications — constructor
kwargs and `show_toast`/`append_message` signatures:
**[FEEDBACK_API.md](FEEDBACK_API.md)**.

| Widget | Description |
|--------|-------------|
| `LogConsoleWidget` / `LogConsoleEntry` | Read-only themed console for app log messages; rendered by the painted `ConsoleView` (no `QTextEdit`). |
| `ProcessConsoleWidget` | `QProcess`-driven console for live command output with stdin input. |
| `ToastManager` / `ToastNotification` / `ToastAction` / `ToastProgressBar` | In-window transient toasts with actions and progress. |

### Data Visualization

Sunburst/donut charts, a three-level calendar, and a keyframe timeline —
full dataclass fields and runtime setters: **[CHARTS_API.md](CHARTS_API.md)**.

| Widget | Description |
|--------|-------------|
| `SunburstChartWidget` / `SunburstSegmentData` / `SunburstSegmentItem` | Sunburst/donut chart (`QGraphicsView`-based). |
| `CalendarWidget` / `CalendarDayButton` / `CalendarViewModel` | Three-level calendar (days/months/years) painted as one hit-tested surface (no child day/month/year widgets); `CalendarDayButton` remains exported as a compatibility leaf. |
| `TimelineWidget` / `TimelineCallbacks` | Keyframe timeline with thumbnail strip, grouped tracks, zoom/scroll, range selection. Feed via `set_data()` (snapshots or `source: TimelineDataSource`); zoom via `set_zoom`/`set_pps`, frames via `get_visible_thumbnail_frame_indices`; signals `zoomChanged`/`viewportChanged`/`viewportChangedState`/`playPauseRequested` (bare Space; host connects it to its playback toggle) plus `headMoved`/`deletePressed`; callbacks include `lane_value_color`. Claims bare Space/Delete/Backspace in `ShortcutOverride` (`consumes_global_key_event(event)`) so host QShortcuts cannot steal them (modified Space falls through); accepts idle Left/Right seeking via `accepts_idle_arrows()`; Shift+Left/Right steps 10 frames under trial dispatch. Full reference: [CHARTS_API.md](CHARTS_API.md). |
| `TimelineDataSource` | Typed `set_data(source=...)` shape (`snapshots`/`fps`/`duration`/`timeline_model`). Import: `sli_ui_toolkit.ui.widgets.composite.timeline_widget.models`. |
| `StripBand` | Opt-in `QRhiWidget` band over the timeline's strip row — host-rendered tiles (`set_renderer(render, release)`) with toolkit-owned placement (`place`/`band_rect`) and synchronous view (`set_view`/`view`); wired by `TimelineWidget.enable_strip_band()` / `disable_strip_band()` / `sync_strip_band()`. |
| `TIMELINE_TOKENS` | Every `timeline.*` color/alpha token (incl. `timeline.group.wash.*.alpha`, `timeline.ruler.minor.tick.alpha`). Import: `sli_ui_toolkit.ui.widgets.composite.timeline_widget`. |

---

## Overlays (from `sli_ui_toolkit.ui.widgets.overlays`)

In-window modal surfaces, drag/drop zone painters, and rubber-band selection
— constructor options and the `close_on_*` flag matrix:
**[OVERLAYS_API.md](OVERLAYS_API.md)**.

| Widget | Description |
|--------|-------------|
| `TopLevelInWindowOverlay` | Modal full-window in-window overlay hosting arbitrary `QWidget` content. |
| `OverlaySlot` / `OverlayItem` | Slot enum and item metadata. |
| `DragDropOverlay` | Transparent drag/drop zone painter. |
| `MarqueeState` / `paint_marquee_band` / `marquee_dirty_rect` | In-paint selection rubber-band: content-local drag tracker + host-painted band (fill a48 + 1px border a200) with region-limited repaints. No overlay widget, no restack. |

---

## Popup, In-Window & Drag-Drop Surfaces (from `sli_ui_toolkit.widgets`)

Host-facing plumbing for popup windows, in-window overlay attachment and the
toolkit's default drag coordinator. Import them from `sli_ui_toolkit.widgets`;
the implementation modules stay reachable for internals.

| Name | Description |
|------|-------------|
| `configure_popup_widget(widget)` | Apply the standard popup window flags/attributes (frameless `Qt.Popup`, translucent background, no activation, no focus). |
| `bind_popup_transient_parent(widget, anchor)` | Set the native `QWindow.transientParent` for a parentless-flag popup so Wayland compositors place it over the anchor's window (no-op where the platform forbids it). |
| `attach_in_window_widget(widget, anchor)` | Attach a surface to `anchor`'s in-window overlay layer; returns the layer, or `None` when no same-window layer applies. |
| `ToolkitDragDropService` | Default in-window drag coordinator (`get_instance()`, `register_drop_target`/`unregister_drop_target`, `drag_state_changed`); visual ghost rendering stays host-owned via `configure_toolkit(dragdrop_service_getter=...)`. |

---

## List Items

Row widgets meant to be dropped into a host-owned list/flyout, imported from
`sli_ui_toolkit.widgets`: **[LIST_ITEMS_API.md](LIST_ITEMS_API.md)**.

| Widget | Description |
|--------|-------------|
| `EditableListItem` | Row with inline-editable text, an optional checkbox, and a delete button (`src/sli_ui_toolkit/ui/widgets/list_items/editable_list_item.py:20`). |

---

## Helpers

All names below are exported from `sli_ui_toolkit.widgets`
(`src/sli_ui_toolkit/widgets.py:160-175,212`), except where another import path
is named.

| Name | Description |
|------|-------------|
| `apply_editable_text_behavior(widget)` | Normalize QLineEdit focus/enter behavior. |
| `calculate_centered_overlay_geometry(...)` | Place a field-centric overlay card against the anchor's DRAWN field rect (`anchor_widget.field_rect()`): card flush with the field's top, the field's width, the field's radius. |
| `field_row_offset(field_rect, row_height)` | The row box's offset inside a drawn field (`round((field_height - row_height) / 2)`) — the field's label and the dropdown's anchored row both use it, and the popup card carries it as top padding (`src/sli_ui_toolkit/ui/widgets/helpers/overlay_geometry.py:22,25-41`). |
| `calculate_anchored_dropdown_geometry(...)` | Place a dropdown below/above the anchor's DRAWN field rect; the `gap` is measured from the painted edge. Import from `sli_ui_toolkit.ui.widgets.helpers` (`src/sli_ui_toolkit/ui/widgets/helpers/__init__.py:20,56`), **not** `sli_ui_toolkit.widgets`. |
| `draw_bottom_underline(painter, ...)` | Draw a themed bottom underline on a widget. Prefer widget-level underline APIs for `Button`, `CustomLineEdit`, and `ComboBox`. `token_prefix="input"` names the caller's own family (`{token_prefix}.underline`) instead of the button colour. |
| `draw_rounded_shadow(painter, ...)` | Draw a rounded drop shadow behind a rect. |
| `paint_focus_ring(widget, painter, theme_manager=None, *, corner_radius=None)` | Draw the one keyboard-focus ring for hand-painted atomic widgets (same accent/alpha/thickness as the button `FocusLayer`); returns whether it drew. Gate it on `widget._keyboard_focus and widget.hasFocus()`. |
| `TokenOverrideMixin` | Per-instance colour overrides for a widget that paints from tokens: `set_token_overrides(mapping)`, `token_overrides()`, `clear_token_overrides(name=None)`. Values are `QColor` or a colour literal — never a palette key. Repaint-only: it never touches `ThemeManager` palettes. Adopted toolkit-wide by every token-painting widget family — `Button` (its `background_color` writes `Button.BACKGROUND_TOKEN`; badge/divider/focus/underline/text layers resolve per instance) and therefore `ComboBox`/`ScrollableComboBox` field layers, `RadioButton`, `CustomLineEdit` (and `SpinBox`/`TimeLineEdit` through it), `CheckBox`, `Switch`, `Slider`, `ProgressBar`, `MinimalistScrollBar`, `SurfaceScrollArea`, `Splitter`, `ListPanel`, `IconListWidget`, `TextListWidget`, `ConsoleView`/`ProcessConsoleWidget`/`LogConsoleWidget`, `CalendarWidget`, toasts, `TopTabBar`/`AdaptiveTabStrip`, `TileDeck`, `SunburstChartWidget`, `TimelineWidget`, `Text` and its engine, `BaseFlyout`, `ContextMenu`, dialogs (`BaseDialog`/`MessageDialog`/`TextInputDialog`/`MarkdownHelpDialog`), `CustomTitleBar`, `DragDropOverlay` and the atomic `Label`/`ImageLabel`/`LoadingSpinner`/`SurfacePanel`/`CustomGroupWidget`/tooltips. Per-family inventory: `docs/dev/TOKEN_OVERRIDES_AUDIT.md`. Adopting painters MUST resolve through `resolve_token` (or `resolve_optional_token` for optional branches) — the `painter-token-resolve` gate fails a direct palette read there. |
| `ContextMenuMixin` | Opt-in themed right-click menu for any toolkit `QWidget` (`class MyWidget(ContextMenuMixin, QWidget)`): implement `build_context_menu() -> (entries, on_triggered)` and the mixin owns the event, the `ContextMenu` at `globalPos()` (surface follows `configure_toolkit(context_menu_surface=...)`, in-window by default and window/overlay-parented), the fail-open guard and "a second right-click dismisses the first". An empty entry tuple falls through to Qt's default. Consumers: `ConsoleView`, `RichTextView`, and the text context-menu helper used by `Text`/`TextScrollArea`/`Label`. |
| `resolve_token(widget, key)` | The painters' one lookup: instance override → `ThemeManager.try_get_color(key)` → `NEUTRAL_TOKEN_FALLBACK`. A key defined by neither logs once per key instead of painting a silent black (`src/sli_ui_toolkit/ui/widgets/helpers/token_overrides.py:152-178`). |
| `NEUTRAL_TOKEN_FALLBACK` | The mid-grey (`#808080`) `resolve_token` returns for a key neither the widget nor the palette defines (`src/sli_ui_toolkit/ui/widgets/helpers/token_overrides.py:49`). |
| `UnderlineConfig` | Configuration dataclass for underline painting. |

## Style Tokens (from `sli_ui_toolkit.style`)

Also re-exported from `sli_ui_toolkit` and `sli_ui_toolkit.widgets` for
convenience. `sli_ui_toolkit.style` is the canonical public path.

| Name | Description |
|------|-------------|
| `WidgetStyleTokens` | Resolved style token set for custom painters. |
| `read_widget_style(widget)` | Read Qt dynamic properties into `WidgetStyleTokens`. |
| `update_widget_style(widget, *, update_geometry=False)` | Re-polish a widget after dynamic-property changes and repaint. |
| `icon_size_qsize(px, fallback=22)` | Build a `QSize(px, px)` from a token value with a fallback. |

---

## i18n System (`sli_ui_toolkit.i18n`)

| Name | Description |
|------|-------------|
| `I18nStateError` | Raised when code tries to mutate translation state outside the supported API. |
| `TranslationManager` | Singleton: loads `<i18n_root>/<lang>/*.json`, merges with `en/` fallback, caches per language. |
| `configure_i18n(i18n_root=..., translator=..., language_provider=..., events=...)` | Set the i18n directory; register a custom translator backend (replaces the JSON lookup for `tr`/`translator_for`) and/or a custom current-language provider; swap the event bus. |
| `tr(key, language=None, default=None)` | Pure translation lookup for a dotted key (e.g. `"dialog.save.title"`). Passing `language=` reads that language without changing global UI state. Honours a `configure_i18n(translator=...)` backend; a miss returns `key` (or `default`). |
| `get_current_language()` | Return currently loaded language code (honours `configure_i18n(language_provider=...)`). |
| `translation_events()` | Return `ToolkitTranslationEvents` with guarded `language_changed(str)` signal. Connect/disconnect are public; direct `.emit(...)` is blocked because it desynchronizes translation state. |
| `emit_language_changed(lang)` | Official path for global UI language changes; updates current language and emits `language_changed`. |
| `Translator` | Type alias: `Callable[[str, str], str]` — `(key, language) -> text`, the same convention as `translatable_*`. |
| `install_translator(root, tr_func, *, events=None, defer_when_hidden=False)` | Bind `tr_func` to `root` and every current **and future** descendant implementing `set_translator(...)`/`retranslate(lang)`; one `language_changed` subscription fans out `retranslate(lang)`, auto-detaches on `destroyed`. Future subtrees are discovered one loop turn after `ChildAdded` by diffing each watched parent's bound direct children (never capturing the transient bare child wrapper), keeping late-cover work proportional to the added subtree and resolving bound Python subclass wrappers on Windows/PySide6 6.11. `events=` isolates a subtree on a tab-owned bus. |
| `bind_translator(widget, tr_func, *, events=None, defer_when_hidden=False)` | Bind `tr_func` to a single widget (`set_translator` + `retranslate` on each language change); stored on the widget so `translator_for` resolves it for descendants. |
| `translator_for(widget) -> Translator` | Nearest translator bound to `widget` or an ancestor (walking `parent()`), else the global `tr`. |

Declarative keys (key wins over the literal on each retranslate; a miss paints the
key so a gap is visible): `Button(text_key=..., badge_key=...)` (+ `setTextKey` /
`setBadgeKey`), `ButtonRow.text_key`, `ButtonRegion.text_key`/`badge_key`,
`Text(text_key=...)`, and
`ContextMenuAction.text_key`/`tooltip_key`. The lower-level
`translatable_text` / `translatable_tooltip` / `translatable_placeholder` /
`translatable_callback` helpers remain the escape hatch for arbitrary setters.

---

## Managers (`sli_ui_toolkit.managers`)

| Name | Description |
|------|-------------|
| `ThemeManager` | Palette + QSS theme application singleton. `set_theme` batches top-level updates across apply + `theme_changed`; `suspend_widget_updates()` is available for nested wrappers. |
| `refresh_theme_subtree(root)` | Pre-order walk of `root` and its `QWidget` descendants (parents before children): calls `on_theme_changed()` once on each widget that exposes it, else `update()`. Exported from `sli_ui_toolkit.ui.widgets`, `sli_ui_toolkit.widgets`, `sli_ui_toolkit.theme`, and `sli_ui_toolkit.managers`. |
| `ThemedWidget` / `ThemedContainer` | Theme-change mixins (`sli_ui_toolkit.ui.widgets` / `sli_ui_toolkit.widgets`). `ThemedWidget` connects `theme_changed` to `on_theme_changed()` (`update()`); `ThemedContainer(ThemedWidget)` splits refresh into `on_theme_derived()` (chrome first) → `on_theme_children()` → `super().on_theme_changed()`. |
| `MetricsContainer` | UI-metrics (font/scale) analogue of `ThemedContainer`: `on_metrics_derived()` then `on_metrics_children()` on `connect_ui_metrics(...)`; exported from `sli_ui_toolkit.ui.widgets` (`src/sli_ui_toolkit/ui/widgets/themed.py:65`, `src/sli_ui_toolkit/ui/widgets/__init__.py:3-15`). |
| `UiFont` | Process-wide UI typeface resolver. `resolve(pixel_size=..., point_size=...)` takes **design px** — the current `UiScale` factor is applied exactly once inside; `apply(widget, ...)` keeps the widget in sync with both `font_changed` and `scale_changed`. |
| `UiScale` | Process-wide interface scale factor. `factor()` / `set_factor(value)` (clamped to 0.5–2.5), `scaled_px(design)` → rendered px (`max(1, round(design * factor))`), `scale_changed(float)` signal (`src/sli_ui_toolkit/ui/managers/ui_scale.py:26-27,33,50,72-77`). Widgets subscribe to `scale_changed` → `updateGeometry()` + `update()` (same idiom as `ThemedWidget`) for live reflow. Also exported as the module-level `scaled_px(...)` helper (`src/sli_ui_toolkit/ui/managers/ui_scale.py:77`). |
| `FlyoutManager` | Ensures only one registered flyout is active at a time. |
| `DelayedActionTimer` | Single-shot delayed callback wrapper. |
| `SettleGate` | Restartable quiet-period gate with optional per-pulse work (resize: cheap refit + deferred heavy pass). |
| `settle_layout(widget, *children, deep=False)` | Synchronous layout settle after a self-derived size change: refreshes children hints and re-runs the layout in the same call (no `processEvents`, no posted re-run). `deep=True` also activates every descendant's layout, parents before children. |
| `PendingSettle` / `settle_on_paint(widget, pending)` | Coalesced-reflow slot run at the widget's paint boundary: `schedule(widget, fn)` keeps the last of several requests, `settle_on_paint` installs the filter that runs it before the frame paints (0-timer fallback for hidden widgets). |
| `connect_ui_metrics(widget, slot, *, axes=None)` | Subscribe `slot(axes)` to the `UiMetrics` appearance bus once per coalesced change (idempotent per `(widget, slot, axes)`); returns `[(signal, connection), ...]` for teardown and auto-drops on widget destruction. |
| `UiMetrics` | Singleton appearance bus (`get_instance().changed(axes)` / `begin_appearance`/`end_appearance`) that folds theme/scale/font changes into one coalesced payload. |
| `AXIS_THEME` / `AXIS_SCALE` / `AXIS_FONT` / `APPEARANCE_AXES` | Axis names carried by the bus (`"theme"`, `"scale"`, `"font"`) and their full frozenset domain. |
| `resolve_keyboard_focus(reason, *, _last_input=None)` | Widget-facing focus-ring decision: delegates to `NavigationManager.is_keyboard_focus` and falls back to the static reason rule with no manager; every `focusInEvent` should call it instead of inlining its own tuple. |
| `accepts_keyboard_focus(widget)` / `is_scroll_pane(widget)` / `group_visual_rows(widgets)` | Shared keyboard-navigation row rules: whether a widget may take an arrow-ring landing, whether it is a scroll pane (tab stop, never an arrow landing), and centre-y visual row grouping. Exported from `sli_ui_toolkit.managers` and `sli_ui_toolkit.ui.managers.nav_rows`. `arrow_gate_open(widget)` also consults an optional widget hook `accepts_idle_arrows() -> True` so a control that owns its idle arrows (a focused timeline) receives trial dispatch; click-realign (`ClickRealignCoordinator.owns_idle_arrows`) leaves that widget's first arrow to it without forcing the keyboard focus ring. |
| `focus_reason()` | Central mouse-vs-keyboard `Qt.FocusReason` policy (`MouseFocusReason` vs `OtherFocusReason`); exported from `sli_ui_toolkit.managers` and `sli_ui_toolkit.ui.managers.nav_graph`. |
| Navigation key dispatch | `NavigationManager.current_key_modifiers()` reports the modifiers of the KeyPress currently being dispatched so synthetic trial-dispatch events preserve them (e.g. Shift+Left/Right on the timeline steps 10 frames). The optional duck-typed `accepts_idle_arrows() -> bool` widget hook opens `arrow_gate_open()` while a value control is idle, and click realign (`ClickRealignCoordinator.owns_idle_arrows`) skips forcing the keyboard focus ring on a widget that owns its idle arrows. |
| `AnchoredFlyoutAutoHide` | Auto-hide helper for anchored flyouts. |

---

## Services (`sli_ui_toolkit.services`)

| Name | Description |
|------|-------------|
| `prewarm_widget_window(app, widget)` | Show/hide offscreen to warm rendering/layout. |
| `prewarm_widget_window_once(app, widget)` | Idempotent per-widget prewarm. |
| `OffscreenPrewarmAware` | Protocol for widgets needing prewarm hooks. |

---

## Workers (`sli_ui_toolkit.workers` / top-level)

| Name | Description |
|------|-------------|
| `GenericWorker` | `QRunnable`-based worker with result/error/progress signals. |
| `WorkerSignals` | Signal set (result, error, finished, progress). |

---

## Icons (`sli_ui_toolkit.icons`)

| Name | Description |
|------|-------------|
| `configure_icon_resolver(resolver=..., named_icons=...)` | Set icon resolution strategy and named icon map. |
| `lazy_icon(provider)` | Wrap a zero-arg `Callable[[], QIcon]` in an opaque lazy handle resolved at paint time against the active theme (`provider` must return a stable cached `QIcon` per theme so `normalized_icon_pixmap` hits its cache). |
| `resolve_icon(name_or_enum)` | Resolve an icon name/enum, `lazy_icon` handle, or zero-arg callable to `QIcon`. |
| `get_named_icon(name)` | Get QIcon by semantic name. |
| `get_icon_by_name(name)` / `get_icon_by_path(path)` | Direct icon lookup. |
| `get_themed_icon(name)` | Get theme-aware icon variant. |
| `IconService` | Service class for icon loading/caching. |
| `set_icon_stroke_width(width)` / `icon_stroke_width()` | State the SVG glyph stroke weight once for the whole process (in SVG units; `None` keeps each file's own weight) and read it back. Same functions as `sli_ui_toolkit.ui.services.svg_icon`; setting invalidates icon caches. While a weight is stated, `stroke_width_for_size(rendered_px)` (`sli_ui_toolkit.ui.services.svg_icon`) raises the design-unit stroke optically for small physical rasters to `max(stated, min(2.0, 1.3 * 24 / rendered_px))` (minimum 1.3 physical px, capped at 2.0 units), while high-DPI renders keep the stated weight; `SvgIconEngine` and `weighted_svg(path, rendered_px=...)` apply this per paint/pixmap size. |

---

## Inspector Devtools (`sli_ui_toolkit.devtools`)

Host-facing extension API for the widget inspector and audit tooling. The
inspector names resolve lazily on first attribute access, so
`sli_ui_toolkit.widgets` never imports `devtools`.

| Name | Description |
|------|-------------|
| `InspectorWindow` / `InspectorController` | Devtools-style inspector window and its controller (`ui.inspector.view` / `ui.inspector.controller`). |
| `WidgetInspection` / `InspectField` / `InspectLayer` / `InspectRegion` / `FieldKind` | Uniform inspection result model and render-kind enum (`ui.inspector.contract`). |
| `InspectSpec` / `SpecField` | Self-description attached to a widget class as `inspect_spec`; `config` may be auto-derived from `__init__` (`ui.inspector.spec`). |
| `docs_for(widget)` | Effective docs reference for a widget (MRO-inherited, `""` when absent). |
| `register_family(family, match, extract, *, priority=0)` / `registered_families()` | Register a host widget family (first match wins; `priority > 0` overrides toolkit defaults) and list registered family names. |
| `inspect_widget(widget, theme_manager=None)` | Inspect any widget through its spec, the family registry, then the generic fallback. |
| `from_getters(widget, pairs)` / `from_qt_props(widget, *, exclude=())` | Host extractor helpers: state from runtime getters/public attrs and from Qt dynamic properties. |

---

## Configuration Hooks

See [CONFIGURATION.md](CONFIGURATION.md) for the full startup sequence,
every parameter, defaults, and what happens if a hook is skipped. Quick
reference:

| Function | Module | Description |
|----------|--------|-------------|
| `configure_toolkit(timings=..., overlay_resolver=..., rating_gesture_factory=..., dragdrop_service_getter=..., context_menu_surface=..., ripple_duration_ms=..., default_defer_click=..., default_underline_fade=..., ui_scale_factor=...)` | `sli_ui_toolkit.config` | Overlay layer resolution, rating swipe/click factory, drag-drop service getter, context-menu surface (`"in_window"` / `"popup"`), timing constants, button ripple duration + default click deferral + underline tip fade, interface scale factor (`src/sli_ui_toolkit/config.py:33-85`; defaults `src/sli_ui_toolkit/config.py:14-31`). |
| `set_ripple_duration_ms(ms)` / `get_ripple_duration_ms()` | `sli_ui_toolkit` / `widgets` | Process-wide Material ripple length (keeps `RippleEffect.DURATION_MS` in sync) (`src/sli_ui_toolkit/ui/widgets/buttons/feedback.py:14-37`). |
| `set_default_defer_click(value)` / `get_default_defer_click()` | `sli_ui_toolkit` / `widgets` | Process-wide default for `Button(defer_click=None)`. Use `DEFER_CLICK_AWAIT_RIPPLE` (`"ripple"`) to await the system ripple (`src/sli_ui_toolkit/ui/widgets/buttons/feedback.py:12,40-60`). |
| `configure_icon_resolver(resolver=..., named_icons=...)` | `sli_ui_toolkit.icons` | Icon resolution strategy. |
| `configure_i18n(i18n_root=..., translator=..., language_provider=..., events=...)` | `sli_ui_toolkit.i18n` | Path to JSON translation directory; optional custom translator backend / current-language provider; optional event bus. |
| `ThemeManager.get_instance().register_palettes(light_palette=..., dark_palette=...)` / `.set_theme(name, app)` | `sli_ui_toolkit.theme` | Register color tokens and pick the active light/dark theme. |
| `setup_logging(app_name, debug_enabled=False, debug_env_var=None)` | `sli_ui_toolkit` | Route toolkit log records into the host app's logger/handlers. Convention: [../dev/LOGGING.md](../dev/LOGGING.md). |
| `install_application_tooltips(app)` | `sli_ui_toolkit` | Install the toolkit's themed hover-tooltip event filter app-wide. |
| `set_tooltip_offset(x, y)` / `tooltip_offset()` | `sli_ui_toolkit` / `sli_ui_toolkit.widgets` | Configure/read the consistent application-tooltip cursor gap in design px (default `(12, 20)`; env `SLI_TOOLTIP_OFFSET="x,y"`). |

`overlay_resolver` is used by in-window surfaces such as button dropdown menus
and flyouts. A host overlay object should provide `host`, `attach(widget)`,
`anchor_rect(anchor)`, and `clamp_rect(rect, margin=...)`. Button dropdown menus
fall back to the top-level window when no overlay layer is resolved. Their
surface uses `flyout.background` / `flyout.border`; rows use
`menu.background.hover` only for hover/current feedback.

---

## Tooltip System

| Name | Description |
|------|-------------|
| `install_application_tooltips(app)` | Install global custom tooltip rendering. |
| `set_application_tooltips_enabled(bool)` | Enable/disable custom tooltips globally. |
| `application_tooltips_enabled()` | Query current tooltip state. |
| `set_tooltip_offset(x, y)` / `tooltip_offset()` | Configure/read the application tooltip's visible-plate cursor gap in design px (`(x, y)` non-negative, scaled by `UiScale`). Default `PathTooltip.DEFAULT_OFFSET_PX = (12, 20)`; `SLI_TOOLTIP_OFFSET="x,y"` sets the initial value; exported from `sli_ui_toolkit` and `sli_ui_toolkit.widgets`. |
| `PathTooltip` | Singleton tooltip renderer (internal, used by timeline and other widgets). `set_offset(x, y)` / `offset_px()` mirror the global offset; the visible plate flips above/left near the host edge instead of clamping in place. A bubble appears after the hover delay at the resting pointer and never follows the cursor: pointer movement beyond `MOVE_HIDE_THRESHOLD_PX` (3 design px, scaled) hides a shown tooltip or cancels a pending show, and Enter/Leave hide immediately. `session_active()` is true only while a bubble is visible; `defer_hide_tooltip()` is a deprecated alias for `hide_tooltip()`. Bubbles are `WA_TransparentForMouseEvents`. Docs: [CONFIGURATION.md](CONFIGURATION.md#6-tooltips--install_application_tooltips), [../dev/DESIGN_LANGUAGE.md](../dev/DESIGN_LANGUAGE.md). |

---

## Host Gates (`sli_ui_toolkit.gates`)

| Name | Description |
|------|-------------|
| `python -m sli_ui_toolkit.gates <paths...>` | Plain-AST checker for the toolkit's host-facing UI conventions (`toolkit-qss`, `raw-chrome-px`, `double-scaled-px`, `qcolor-at-import`, `empty-stylesheet`, `silent-swallow`, `token-ownership` + `-dynamic` / `-unresolved`, `painter-token-resolve`); importable as `check_source` / `check_paths`, with `--json`, `--rule NAME` and a per-file `--baseline` ratchet — see [GATES.md](GATES.md). |

---

## Remaining Public Exports (index only)

The following names are also in `sli_ui_toolkit.widgets.__all__`
(`src/sli_ui_toolkit/widgets.py:237-442`) but are not detailed in a family
section above — they are layer/spec primitives, family internals, helpers and
manager adapters:

- Button layers/specs: `BorderLayer`, `BadgeLayer`, `BehaviorSpec`, `ButtonConfig`, `ButtonFamily`, `ContentLayer`, `DividerLayer`, `LongPressBehavior`, `SingleRegionSplit`, `StrikethroughLayer`, `ToggleBehavior`, `UnderlineLayer`, `ButtonPainter`
- Button paint/measurement helpers (now also detailed in [BUTTON_API.md](BUTTON_API.md#button-extension-api)): `outline_width`, `rounded_rect_path`, `RowsContent`
- Rich-document block model and parsers (detailed in [LABELS_API.md](LABELS_API.md#rich-document-block-model)): `InlineKind`, `InlineSpan`, `HeadingBlock`, `CodeBlock`, `ParagraphBlock`, `ListBlock`, `ImageBlock`, `FigureBlock`, `TableBlock`, `BlockquoteBlock`, `HrBlock`, `HelpBlock`, `parse_markdown_blocks`, `parse_help_blocks` (deprecated alias), `parse_html_blocks`, `collect_heading_anchors`, `blocks_to_plain_text`
- ContextMenu internals: `ContextMenuEntry`, `ContextMenuSection`, `ContextMenuSeparator`, `entries_from_callbacks`, `measure_text_width`
- Inputs: `RadioButtonGroup`, `Stepper`, `OverlayScrollbarConfig`, `ScrollbarBehavior`, `ScrollbarPolicy`, `ScrollbarPolicyContext`, `ScrollbarTrigger`, `FADE_DEFAULT`, `scrollbar_behavior`, `scrollbar_policy`, `set_scrollbar_behavior`, `set_scrollbar_policy`, `MINIMAL_SCROLLBAR_WIDTH`, `overlay_scrollbar_max_inset`
- Text engine: `TextFacade`, `TextOptions`, `TextSize`, `python_line_spans`, `python_span_colors`
- Virtual list: `MeasuredHeights`, `RowPool`, `VirtualListController`, `max_scroll_px`, `visible_window`
- Paint/helpers: `hairline_rect`, `scaled_radius`, `scaled_corner_radii`, `crisp_stroke_rect`, `ensure_antialiasing`, `set_rounded_clip`, `TriggeredCallback`, `painter_dpr`, `widget_dpr` (rounded/AA/crisp-line contract: `docs/dev/ROUNDED_AA_CONTRACT.md`)
- Marquee/policy: `MarqueeDriver`, `WidgetPolicyProxyStyle`, `apply_marquee`, `draw_marquee_text`, `install_scrollbar_policy`, `register_widget_policy`, `DEFAULT_MARQUEE_ACCENT`, `MarqueeBandWidget`, `resolve_band_rects`
- Console/text lists: `ConsoleLine`, `RichTextView`, `TextListWidget`
- Tabs/composite: `TabStyle`, `TopTabItem`, `CloseButtonPolicy`, `ListRowSpec`
- Calendar data: `CalendarDayInfo`, `CalendarMonthInfo`, `CalendarYearInfo`
- Decks: `DeckTile`, `TileDeck` — `DeckTile` creates close/add/scroll/panel chrome lazily and exposes `set_face_image(pixmap|None)` / `set_header_image(pixmap|None)` for owner-painted static slots (`set_face_picture(QWidget|None)` / `set_header_picture(QWidget|None)` remain for hosted/animated previews). A closed tile's `set_panel` keeps the host widget parentless/hidden until first open (then reparents it into the internal scroll area before measuring); the host owns it and must hide it on handoff, and a window-wide typography/theme walk has to include each panel explicitly, because `window.findChildren` cannot reach a parentless panel
- Managers: `NavigationSection`, `IconListNavSection`, `GroupShowPolicy`, `bind_flyout`; appearance bus/axes (`UiMetrics`, `AXIS_THEME`, `AXIS_SCALE`, `AXIS_FONT`, `APPEARANCE_AXES`) and navigation helpers (`accepts_keyboard_focus`, `group_visual_rows`, `is_scroll_pane`, `focus_reason`) are detailed in the Managers section above.

---

## Reuse Guidance

All widgets are generic and safe for reuse in any PySide6 application. No widget imports application-specific modules.

Safe first choices for new code:

- `Button` with appropriate `variant` — covers icons, toggles, long-press, menus, text
- `ButtonGroup` for grouped toolbar sections
- Labels, `CustomLineEdit`
- `SidebarDialogShell` + `ScrollableDialogPage`
- `LogConsoleWidget` / `ProcessConsoleWidget`
- `ToastManager`
- `SunburstChartWidget` / `CalendarWidget` / `TimelineWidget`
- `ThemeManager` + tooltip helpers
- `GenericWorker`
