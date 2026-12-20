# SLI UI Toolkit — Design Language

This document describes visual and interaction rules for custom-painted widgets.

For other needs:

- integration overview: [../../README.md](../../README.md)
- public widget reference: [../user/API_CATALOG.md](../user/API_CATALOG.md)
- internal layering: [ARCHITECTURE.md](ARCHITECTURE.md)
- rounded corners, AA clips, crisp hairlines, CSD silhouettes and GPU edge
  feathering: [ROUNDED_AA_CONTRACT.md](ROUNDED_AA_CONTRACT.md)
- HiDPI rasters: [DPR_CONTRACT.md](DPR_CONTRACT.md)

## Overview

The toolkit implements a custom theme-aware design language with the following principles:

- **Custom-painted controls** — all interactive widgets (checkbox, radio, slider, switch, combobox, spinbox) are painted entirely via `QPainter`, not styled via QSS.
- **No QSS on toolkit widgets** — toolkit widgets are never styled with `setStyleSheet` (local or app-wide); the painter pipeline owns all visual output. QSS templates (`register_qss_path` with `@token` placeholders) are a host-facing path for native/stock Qt widgets only.
- **Per-instance token resolution** — painters of widgets that adopted `TokenOverrideMixin` resolve every colour through `resolve_token(widget, key)`, never by reading the palette directly (`ThemeManager.get_color`): a direct read bypasses `set_token_overrides`, so a host cannot recolour or pale one instance. New widgets adopt the mixin and resolve the same way; the `painter-token-resolve` gate fails a direct read in an adopting painter (`try_get_color` probes for optional tokens stay legitimate).
- **Surface scroll areas** — hosts host scrollable content in `SurfaceScrollArea` (token fill, `dialog.background` by default, or `surface_token=None` transparent mode when an ancestor paints), never in a stock `QScrollArea`: stock scroll viewports auto-fill the QPalette `Window` role, which hosts keep darker than the surface token — the "black substrate".
- **Smooth animated transitions** — state changes (hover, check, toggle) use `QPropertyAnimation` with `OutCubic` easing and short durations (100–200 ms).
- **Accent-driven color** — a single accent color (from `ThemeManager`) propagates through all active/focus/selected states.
- **Light and dark themes** — two palette sets registered at startup; widgets resolve colors from the active palette at paint time. Light mode is a first-class target, and dark mode stays reliable because the same token system drives both palettes.
- **Compact geometry** — controls are sized for tool-dense UIs (20 px indicators, 22 px track heights, 36 px button defaults, `ui/widgets/buttons/button.py:331`).

## Not Fluent, Not Material

The toolkit is a pragmatic, compact language for image/video and text-processing
tool UIs — not a Fluent or Material clone:

| Aspect | Fluent Design | SLI Toolkit |
|--------|---------------|-------------|
| Elevation | Acrylic/Mica layers, shadows | Flat with minimal shadow on flyouts only |
| Motion | Spring-based, reveal highlight | Simple OutCubic property animations |
| Typography | Segoe UI Variable, type ramp | Host `UiFont` / app font (e.g. Source Sans 3), Label type ramp |
| Color | Semantic tokens, layered tints | Single accent + palette-resolved colors |
| Density | Standard/Compact modes | Single compact-density mode |
| Borders | Rounded 4 px default | 2–8 px radius depending on context |
| Iconography | Segoe Fluent Icons | App-supplied SVG icons via resolver |

## Color System

Colors are resolved through `ThemeManager` at runtime:

```python
theme = ThemeManager.get_instance()

accent = theme.get_color("accent")       # Primary interactive color
window = theme.get_color("Window")       # Background
text = theme.get_color("WindowText")     # Foreground text
base = theme.get_color("Base")           # Input field backgrounds
button = theme.get_color("Button")       # Button surface
# Optional tokens resolve to None instead of raising when a host omits
# them: selected = theme.try_get_color("list_item.background.selected")
```

### Semantic QSS Tokens

QSS files use `@token` placeholders resolved at theme-apply time. These tokens
target **native/stock Qt widgets** via host QSS sheets
(`ThemeManager.register_qss_path`). Toolkit widgets never read QSS — they
resolve tokens directly from the palette at paint time; never style toolkit
widgets with `setStyleSheet`.

- `@accent` — primary accent
- `@dialog.text` — text in dialogs
- `@dialog.background` — dialog surfaces
- `@dialog.border` — subtle borders
- `@dialog.input.background` — input field fill
- `@flyout.background` / `@flyout.border` / `@flyout.text` — flyout surfaces and body ink
- `@list_item.background.hover` — hovered/current list rows (flyout rows, combobox cards); menus read their own `@menu.background.hover`; ctrl+LMB-selected rows get a soft accent wash over this base (current row included when selected)
- `@input.border.thin` — hairline input borders

## Typography

Text is painted by the unified `Text` component (`ui/widgets/text/text.py`) — one
class with three fixed modes: `mode="plain"` (static text), `"rich"`
(read-only markdown/HTML document) and `"code"` (editable buffer); see
[TEXT_UNIFICATION.md](TEXT_UNIFICATION.md) and
[../user/LABELS_API.md](../user/LABELS_API.md) — plus the process-wide **`UiFont`** resolver
(`sli_ui_toolkit.managers.ui_font` / `UiFont`). Prefer direct typography
options for local UI needs and register variants only when a preset is shared
across multiple surfaces.

Rich-document layout reports its content height without the trailing
`BLOCK_SPACING` charged after the last block (interior block gaps stay), so
hosts and tooltips reserve symmetric outer padding instead of an asymmetric
blank bottom band; the host owns outer padding (`set_doc_inset`).

### Single source of truth (`UiFont`)

```python
from sli_ui_toolkit.managers import UiFont, ui_font, apply_text_color

# Paint / metrics — never bare QFont() or QFont(widget.font()) alone:
font = ui_font(pixel_size=13, bold=True)

# Host (after loading a builtin TTF and app.setFont):
UiFont.get_instance().set_family("Source Sans 3")
UiFont.get_instance().sync_from_application()

# Text color — palette only (color-only QSS makes Qt ignore setFont):
apply_text_color(label, theme.get_color("dialog.text"))
```

| Trap | Rule |
|------|------|
| `QFont()` | Always start from `ui_font(...)` |
| `setStyleSheet("color:…")` on labels | Use `apply_text_color` / palette |
| App/global QSS `QLabel { color:… }` | Forbidden — same paint bypass as local sheets |
| Copying `widget.font()` before host font apply | Resolve through `UiFont` (pinned family) |
| `unpolish`/`polish` after `setPalette` on dialogs | Polish first, then set palette (`ThemeManager.apply_theme_to_dialog`) |

| Use case | Recommended `Text(..., mode="plain")` options |
|----------|------------------------------------------------|
| Section headers | `pixel_size=13, bold=True` |
| Body text | `pixel_size=12` |
| Captions/status text | `pixel_size=11` |
| Dense labels | `pixel_size=10, elide=True` |
| Constrained labels | `elide=True, expanding=True` |

Common options include `family`, `pixel_size`, `bold`, `italic`, `underline`,
`strike_out`, `color`, `color_token`, `alignment`, `elide`, `marquee`,
`minimum_width`, `expanding`, `word_wrap`, `selectable` and `editable` (the last
in `mode="code"`). The full list is `Text.__init__`
(`ui/widgets/text/text.py:136-167`).

## Control Geometry

All controls share one **compact density mode**. There is no separate
"comfortable" / "touch" mode — the toolkit targets tool-dense desktop UIs.
All px values below are **design px** at `UiScale` factor 1.0; Qt's
`devicePixelRatio` keeps them sharp on hi-DPI screens without per-widget
tuning, and the `UiScale` factor multiplies them for interface scaling
(see [ui_scale](dev-only section below) / the `UiScale` singleton
reference in `docs/user/API_CATALOG.md`).

Widgets read their constants through `UiScale.scaled_px()` (fonts through
`UiFont.resolve()` / `base_font()`, icon/corner tokens through
`read_widget_style()`), so a factor change rescales the whole control —
including `sizeHint`s and fixed sizes — and re-flows live via
`scale_changed` → `updateGeometry()` + `update()`.

| Control | Key dimensions | Source constant |
|---------|---------------|-----------------|
| `CheckBox` | 20×20 px indicator, 4 px radius | `CheckBox.INDICATOR_SIZE` / `INDICATOR_RADIUS` (`checkbox.py:259-260`) |
| `RadioButton` | 20×20 px indicator, fully round | inherited from `CheckBox` (`radio.py`) |
| `Switch` | 44×22 px track, 12 px knob, 2 px knob margin | `Switch.TRACK_WIDTH` / `TRACK_HEIGHT` / `KNOB_DIAMETER` / `KNOB_MARGIN` (`switch.py:31-35`) |
| `Slider` | 5 px track height, 8 px thumb radius | `Slider.TRACK_HEIGHT` / `RADIUS` (`slider.py:43-44`) |
| `SpinBox` | Fixed 32 px height (`field_height` overrides; the host's stock row is 29), width based on numeric range + gutter | `setFixedHeight(scaled_px(field_height))` (`spinbox.py:82`); opt-in ▲/▼ gutter: one `STEP_BUTTON_WIDTH` (20 px) right-hand column, stacked, `STEP_ARROW_SIZE = 10` (`spinbox.py:41-42`) |
| `TimeLineEdit` | Fixed 32 px `HH:mm` input + two right-side 22 px step buttons | `sizeHint()` 32 px (`time_line_edit.py:51`), `StepButtonsMixin.STEP_BUTTON_WIDTH = 22` / `STEP_LAYOUT = "horizontal"` (`_step_buttons.py:100,106`) |
| `CustomLineEdit` | Fixed 32 px height | `HEIGHT = 32` (`custom_line_edit.py:115`), `setFixedHeight(scaled_px(self.HEIGHT))` (`:201`) |
| `ComboBox` | 33 px fixed height, `ComboBox.RADIUS` corner radius (6 design px, scaled by `UiScale`; the dropdown card takes the same radius via `field_corner_radius()`), width hint = longest item + left padding + 24 px arrow area + overlay scrollbar inset when the list scrolls (no fixed pixel floor; the label stops before the arrow area) | `ComboBox.BASE_HEIGHT` / `ComboBox.RADIUS` / `ComboBox.ARROW_AREA` (`combo_box.py:51-52,80-84`) |
| `ScrollableComboBox` | 33 px fixed height | `size=(0, 33)` (`scrollable_combobox.py:86`) |
| `Button` (icon) | 36×36 px default, 22×22 px icon | `Button` ctor `size=(36, 36)` / `icon_size=22` (`button.py:331-332`, `specs.py:49-50`) |
| `Button` (icon, dropdown menu trigger) | Same 36×36 default — there is no separate "flyout anchor" size | `button.py:331` (old `button.py:435`/`:454` cites were stale) |
| `InstancesCounterButton` | 36×36 px capsule, 6 px corner radius | Thin `Button` regions subclass with `_OUTER_SIZE` / `_CORNER_RADIUS` |
| `LoadingSpinner` | 40×40 px design | `LoadingSpinner.SIZE_PX` (`loading_spinner.py:20`) via `scaled_px()` |
| `Context menu row` | 32 px row height inside the flyout container | `context_menu/rows.py:262` (`ROW_HEIGHT = 32`) |
| `TimelineWidget` | 25 px ruler, 72 px thumbnail strip, 180 px left gutter (140–320 px clamp), 18 px playhead handle | `widget.py:159-170` (`RULER_HEIGHT`/`STRIP_HEIGHT`/`LEFT_GUTTER`/`MIN_LEFT_GUTTER`/`MAX_LEFT_GUTTER`/`HANDLE_SIZE`) |

### Density Assumptions

- **Single density.** No `density="comfortable"` / `density="touch"` switch
  exists. Hosts that need looser spacing should wrap controls in their own
  layouts (extra `QSpacerItem`, larger margins on parent containers).
- **Interface scaling** (`UiScale`). Independent of the OS/Qt display
  factor, `UiScale` multiplies all design px — fonts, icons, tokens, and
  widget geometry — by one factor (safety clamp 0.5–2.5,
  `ui/managers/ui_scale.py:26-27`, the same range the
  Improve-ImgSLI settings UI exposes via "Interface Scale"). `devicePixelRatio`
  stays at the render/pixmap boundary only; chrome never reads DPR. Widgets
  that need relayout on factor change subscribe to `UiScale.scale_changed`
  (same idiom as `ThemedWidget` / `theme_changed`).
- **Minimum hit target.** 22 px is the smallest interactive size used in the
  toolkit (slider thumb radius doubled, switch track height, step buttons).
  Buttons default to 36×36 px (`button.py:331`), above the 22 px floor but
  below the 44 px touch-target guideline.
- **Vertical rhythm.** Form rows that mix inputs assume a shared 32–36 px row
  height: `CustomLineEdit` and `SpinBox` are 32 px, `ComboBox` is 33 px,
  flat `Button` and `InstancesCounterButton` are 36 px. Mixing these inside a
  single row keeps baselines visually aligned within ±2 px.
- **Icon sizing.** Default icon-only `Button` uses a 22×22 px icon inside a
  36×36 px container (`button.py:331-332`; the icon is ≈61 % of the container
  width). When changing button size with
  `size=(w, h)`, also pass `icon_size=` to keep the ratio consistent.
- **Icon stroke weight.** A host may state one process-wide SVG stroke weight
  with `set_icon_stroke_width(...)` (SVG design units; `None` keeps each
  file's own). Rendering applies an optical minimum of
  `ICON_MIN_PHYSICAL_STROKE_PX = 1.3` physical px through
  `stroke_width_for_size(rendered_px)`: the stroke is raised to
  `max(stated, min(2.0, 1.3 * 24 / rendered_px))` only when the rasterized
  glyph is small (100 % Windows/DPR 1 or zoomed-down glyphs), never past the
  shipped 2.0 Feather weight, while high-DPI renders keep the stated weight.
  `tests/test_svg_icon_optical_stroke.py` pins both regimes.

### Extension Points

When defaults do not fit, the toolkit offers these escape hatches before you
should reach for a fork:

- **`Button` constructor.** `size=(w, h)`, `icon_size=`, `corner_radius=`,
  `show_underline=` and `variant=` cover most resizing/restyling needs
  without subclassing. See [BUTTON_API.md](../user/BUTTON_API.md).
- **`Label` options.** `pixel_size`, `family`, `expanding`, `elide`, and
  `minimum_width` let hosts tune typography per call site; register a
  `LabelVariantSpec` if the same combo recurs across surfaces.
- **`WidgetStyleTokens`.** For custom-painted host widgets, set tokens via
  `update_widget_style()` (Qt dynamic properties) and read them in
  `paintEvent` via `read_widget_style()`. The toolkit re-polishes the widget
  for you. See `sli_ui_toolkit.style`.
- **Palette overrides.** Pass a custom dict to
  `ThemeManager.register_palettes(...)` with the keys you want to style; the
  dict is layered over `FLUENT_LIGHT` / `FLUENT_DARK` (`register_palettes`
  merges), so a key you omit keeps its shipped value instead of resolving to
  `None`. A host may therefore pass only its deviations; app-specific tokens
  use a host-namespaced prefix (see the *Token Tiers* section).
- **Class-level geometry constants.** Slider `TRACK_HEIGHT`, Switch
  `TRACK_WIDTH`, ComboBox `BASE_HEIGHT`, etc. are class attributes — a
  short-lived subclass can override them without touching the painter.
  Treat this as a soft API: the names may change in a major release; pin a
  version if you rely on them.

Anything not on this list is internal. Reaching into `sli_ui_toolkit.ui...`
to monkey-patch private painters or layout helpers is allowed but not
supported across versions.

## Animation Timing

Transitions use an ease-out curve — `QEasingCurve.Type.OutCubic` for state
changes, `OutQuad` for flyout placement:

| Transition | Duration |
|-----------|----------|
| Hover in/out | 100–120 ms |
| Check/toggle | 150–160 ms |
| Flyout open/close | 150 ms fade-out (`config.py:20`); slide 160/180 ms (`:17-18`) |
| Slider thumb press | 140 ms (`slider.py:98`, `innerScale` animation) |
| Button ripple | 240 ms expand + 75 ms in + 90 ms out (rim blurs to one frame of travel) |

The button ripple is the one animation with its own model: it follows the
Material 3 reference (Compose `RippleAnimation` / Flutter `InkRipple`) — start
radius 0.3 × the longest side, end at half the diagonal from the rect centre,
centre sliding from the press point to the centre, phases 75 / 225 / 150 ms
(`wave_alpha` / `wave_geometry` in `ui/widgets/buttons/layers/ripple.py:88,98`;
start radius `ripple.py:52`, phases `ripple.py:44-45,175`). The
expand stays at its base length on every width (stretching it read as slow and
viscous); instead the rim widens to one 60 Hz frame of the edge's travel
(10–35 % of the radius), so a fast edge becomes a moving band rather than two
positions. Its clock is wall time, not a tick count.

## Contrast Targets

Default palette token pairs aim for WCAG 2.1 AA:

- **4.5:1** for body/label text on its surface (`WindowText`/`Window`,
  `Text`/`Base`, `dialog.text`/`dialog.background`,
  `HighlightedText`/`Highlight`, etc.).
- **3.0:1** for large text, UI components, and focus indicators
  (`accent` versus `Window`/`Base`).

`accent` and `Highlight` intentionally diverge in dark mode: `accent` stays at
`#0096FF` for crisp focus rings against the dark surface, while `Highlight`
drops to `#0078D4` so that white selection text retains AA-grade contrast on
the larger filled selection background. Override one without the other only if
you've re-verified both targets.

Hosts that swap palettes should keep these targets — the
`tests/test_contrast.py` parametrized suite enforces them for the shipped
defaults and is a copy-paste-ready harness for app palettes.

## Interaction Patterns

- **Hover** — subtle brightness shift or outline emphasis.
- **Active/pressed** — accent fill or accent outline.
- **Focus** — accent border (1 px) on inputs.
- **Disabled** — reduced opacity (0.3–0.5), no hover response.

### Tooltips

Application tooltips are custom-painted bubbles (`PathTooltip`) with a
transparent shadow margin (`SHADOW_RADIUS = 8`) and
`WA_TransparentForMouseEvents`, so the bubble floats over controls without
taking hover or clicks. The visible plate — not the shadow rect — sits at one
consistent cursor gap, `DEFAULT_OFFSET_PX = (12, 20)` design px scaled by
`UiScale`, configurable with `set_tooltip_offset(x, y)` / `tooltip_offset()`,
`PathTooltip.set_offset(x, y)`, or the `SLI_TOOLTIP_OFFSET="x,y"` environment
variable. Near the host edge the plate flips above/left (keeping the configured
gap) instead of clamping to an arbitrary offset.

A bubble appears after the show delay at the resting pointer and never follows
the cursor: pointer movement beyond `MOVE_HIDE_THRESHOLD_PX = 3` design px
(scaled) hides a shown bubble or cancels a pending show, Enter/Leave hide
immediately, and the next stationary hover pays the full show delay again.
There is no instant hand-over between neighbouring widgets; `session_active()`
is true only while a bubble is visible and `defer_hide_tooltip()` is a
deprecated alias for `hide_tooltip()`.

## Flyout & Overlay Pattern

Flyouts are in-window widgets (not native popups):

- Anchored to a trigger widget.
- Painted with rounded shadow (`draw_rounded_shadow`).
- Auto-hide on mouse leave with configurable delay.
- Only one flyout active at a time (`FlyoutManager`).

Context menus are the exception: use `ContextMenu` for right-click command
menus. It is a styled native `QMenu`, not an in-window flyout, so Qt owns focus,
keyboard navigation, submenus, and popup dismissal while the toolkit owns the
declarative item model and theme stylesheet.

## Token Tiers

Palette tokens fall into three tiers. The split lets host applications know which
tokens they must set, which they can override, and which they can invent.

### Required

These tokens drive Qt's `QPalette` plus the toolkit accent. Every widget reads
at least one of them at paint time, so a host must provide all of them — either
by registering `FLUENT_LIGHT` / `FLUENT_DARK` from `palettes.py`, or by passing
its own dict with the same keys to `ThemeManager.register_palettes(...)`.

Defaults verified against `FLUENT_LIGHT` / `FLUENT_DARK` in
`src/sli_ui_toolkit/palettes.py:20-160` / `:170-310`.

| Token | Light default | Dark default | Read by |
|-------|---------------|--------------|---------|
| `Window` | `#ffffff` | `#252525` | dialogs, surfaces, default backgrounds |
| `WindowText` | `#1f1f1f` | `#e8e8e8` | default text on `Window` |
| `Base` | `#ffffff` | `#252525` | input field backgrounds |
| `Text` | `#1f1f1f` | `#dfdfdf` | input text, label fallback |
| `Button` | `#f0f0f0` | `#3a3a3a` | `Button(variant="surface")`, fallbacks |
| `ButtonText` | `#000000` | `#e8e8e8` | button label fallback |
| `Highlight` | `#0078D4` | `#0078D4` | selection backgrounds (must keep AA 4.5:1 with `HighlightedText`) |
| `HighlightedText` | `#ffffff` | `#ffffff` | selected text |
| `accent` | `#0078D4` | `#0096FF` | every active/focus/checked state |
| `surface.background` | `#ffffff` | `#2b2b2b` | panel/toast/input surfaces, unknown-token fallback |

### Optional

These tokens have meaningful defaults in `FLUENT_LIGHT` / `FLUENT_DARK`. Hosts
can override any of them, individually or by passing a fully custom palette.
If a host omits one, the toolkit falls back to the default from `palettes.py`.

Grouped by widget family (full keys in `src/sli_ui_toolkit/palettes.py`):

- **Buttons** — `button.default.*`, `button.primary.*`, `button.dialog.default.*`,
  `button.toggle.background.*` (normal/hover/pressed/checked/checked.hover).
- **Inputs** — `input.border.thin` (the hairline divider), plus the input line's
  own state set: `input.background`, `input.border`, `input.text`,
  `input.text.disabled`, `input.placeholder`, `input.underline` (idle),
  `input.underline.focused` (the accent), `input.underline.disabled` (dimmer
  than idle), `input.selection.background` (an alpha wash over the field).
- **Check boxes** — `checkbox.check`, `checkbox.background.checked`,
  `checkbox.text`, `checkbox.text.disabled`, `checkbox.border`,
  `checkbox.background.hover`, `checkbox.background.pressed`.
- **Flyouts & overlays** — `flyout.background`, `flyout.border`, `flyout.text`,
  `shadow.color`, `separator.color`.
- **Menus** — `menu.background` (the in-window card plate),
  `menu.background.hover` (the row hover/current plate), `menu.text`,
  `menu.text.disabled`, `menu.separator` (follows `separator.color`).
- **List items** — `list_item.background.normal`, `list_item.background.hover`,
  `list_item.background.focused` (accent-tinted focus plate),
  `list_item.background.selected` (`#0078D4` both themes, keeps AA 4.5:1
  with white selected text), `list_item.text.normal`, `list_item.text.selected`
  (reads on the selection blue, not on the row), `list_item.text.disabled`,
  `list_item.text.rating`, `list_item.icon.selected` (`#ffffff` both themes).
- **Surfaces** — `surface.background` (Required tier, see above),
  `surface.list` (button idle fill, `#f0f0f0` / `#3c3c3c`).
- **Dialogs** — `dialog.background`, `dialog.text`, `dialog.border`,
  `dialog.input.background`, `dialog.button.background`, `dialog.button.hover`,
  `dialog.button.ok.background`.
- **Labels** — `label.text` (the `Text` renderer's body ink), `label.text.muted`
  (captions and the secondary step), `label.image.background`.
- **Progress bar** — `progress.track.background` (falls back to the neutral
  `separator.color`), `progress.fill`, `progress.success`, `progress.error`,
  `progress.text` (the centred label).
- **Calendar** — `calendar.background.data` (the chip on a day that carries data).
  The plate, the ink and the cell hover default are neutral: a calendar paints
  `surface.background`, the `Text` role and `surface.list`.
- **Help dialog** — `help.separator`, `help.code.background`, `help.nav.background`,
  `help.nav.border`, `help.nav.hover`, `help.nav.selected`, `help.nav.selected.text`.
- **Toasts** — `toast.background`, `toast.text`, `toast.border`,
  `toast.progress.background`, `toast.progress.fill` (fill falls back to `accent`).
- **Slider** — `slider.track.background`, `slider.track.unfilled`,
  `slider.track.filled` (the accent), `slider.track.hover` (one accent step
  brighter), `slider.track.disabled` (a washed accent), `slider.thumb.outer`,
  `slider.thumb.disabled`.
- **Switch** — `switch.track.off.border`, `switch.track.hover`,
  `switch.track.disabled`, `switch.knob.off`, `switch.knob.on`,
  `switch.knob.border`, `switch.text`, `switch.text.disabled`.
- **Title bar** — `titlebar.background`, `titlebar.text`, `titlebar.menu.hover`,
  `titlebar.menu.text` (softer than the window title, still AA on the bar).
- **Tooltip** — `tooltip.background`, `tooltip.text`, `tooltip.border`.
- **Color dialog** — `color_dialog.background`, `color_dialog.text`,
  `color_dialog.input.background`, `color_dialog.input.border`.
- **Misc Qt roles** — `AlternateBase`, `ToolTipBase`, `ToolTipText`, `BrightText`.

#### Control state ownership

Every control family owns the state keys its own widget paints, so a host can
restyle one control without repainting its neighbour's family. The rules a new
key (or a new palette) has to keep:

- **A label reads on the plate its family owns.** `input.text`,
  `input.text.disabled` and `input.placeholder` resolve against
  `input.background`; `menu.text` against `menu.background` (and on
  `menu.background.hover`); `flyout.text` against `flyout.background`;
  `progress.text` against `progress.track.background`; `label.text` against
  `surface.background` and `flyout.background`;
  `list_item.text.selected` against `list_item.background.selected`;
  `checkbox.text` and `switch.text` against `surface.background`;
  `titlebar.menu.text` against `titlebar.background`. The enabled pairs clear
  AA 4.5:1 (`tests/test_contrast.py`); disabled pairs may fall below it but must
  stay visibly dimmer than the enabled token on the same plate (the suite
  asserts the ordering and a 2.0:1 perceivability floor).
- **Hover and pressed are one step from the base plate**, in the direction the
  shipped `button.*` / `list_item.*` pairs take: light plates darken, dark
  plates lighten.
- **The underline has three ordered states** — idle `input.underline`, accent
  `input.underline.focused`, and `input.underline.disabled`, which is dimmer
  than idle.
- **Owned means not borrowed.** A control that needs a state its family does not
  have gets the key added to both palettes, rather than reaching for
  `dialog.button.hover` or `accent` directly.

### App-specific extensions

The toolkit does not know about these tokens — they are defined by the host
application for its own composite widgets and read through `WidgetStyleTokens`
(`sli_ui_toolkit.style.WidgetStyleTokens`, `update_widget_style`,
`read_widget_style`; also re-exported from `sli_ui_toolkit` for convenience).

Typical use:

```python
from sli_ui_toolkit.style import WidgetStyleTokens, update_widget_style

update_widget_style(my_widget, WidgetStyleTokens(
    background_color=palette["my_app.canvas.fill"],
    border_color=palette["my_app.canvas.outline"],
))
```

Rules for extension tokens:

- Pick a host-specific prefix (e.g. `my_app.*`) so they cannot collide with
  toolkit tokens.
- Resolve them in host code, not inside the toolkit.
- If a token becomes useful across multiple hosts, promote it into the toolkit
  palette and move it to the Optional tier with a documented default.

## Extension Guidance

When adding a new custom-painted control:

1. Inherit from the appropriate Qt base (`QWidget`, `QAbstractButton`, etc.).
2. Resolve colors from `ThemeManager.get_instance()` inside `paintEvent`.
3. Use `QPropertyAnimation` for state transitions — never `QTimer`-based manual interpolation.
4. Respect `WidgetStyleTokens` via `read_widget_style()` if the widget needs app-supplied colors.
5. Use compact geometry: keep default footprints small (`Button` defaults to 36×36, `button.py:331`); some families intentionally exceed that (e.g. `LoadingSpinner.SIZE_PX = 40`).
6. Connect to `theme.theme_changed` signal to trigger repaint on theme switch.
