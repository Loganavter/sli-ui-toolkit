# Inputs & Atomic Controls API

Text inputs, toggles, sliders, scroll areas, and small standalone atomic
widgets. See [BUTTON_API.md](BUTTON_API.md) for `Button` and
[LABELS_API.md](LABELS_API.md) for `Text` (the display widget).

## Text & Value Inputs

| Widget | Description |
|--------|-------------|
| `CustomLineEdit` | Painted single-line text input (no `QLineEdit`): the text is rendered by the toolkit painter pipeline, with caret, selection, clipboard, undo/redo and IME implemented in-widget. Rounded input paint, text padding, configurable alignment, theme-updated text color, placeholder, echo mode, validator, clear button. |
| `CheckBox` | Custom-painted checkbox. |
| `RadioButton` | Custom-painted radio button. |
| `Slider` | Custom-painted slider with accent track. |
| `SpinBox` | Custom-painted compact spinbox. |
| `Switch` | Custom-painted toggle switch. |
| `ComboBox` | Full custom-painted combo box with dropdown popup, keyboard typeahead, and keyboard navigation (`src/sli_ui_toolkit/ui/widgets/comboboxes/combo_box.py:44`). `showDropdown(focus_index=…)` scrolls a row into view without changing `currentIndex`; `dropdown_row_widget(index)` returns that row for Find Action pulse. `typing_mode="jump"` (default) is file-manager typeahead (`src/sli_ui_toolkit/ui/widgets/comboboxes/combo_box.py:44`); `"filter"` narrows the rows — see [Typing into a combo box](#typing-into-a-combo-box). |
| `ScrollableComboBox` | Combo box with mouse-wheel cycling. |
| `TimeLineEdit` | Compact toolkit-painted `HH:mm` input with validation/normalization, two right-side repeatable step buttons, and no native `QTimeEdit` chrome. |

### Typing into a combo box

`ComboBox(typing_mode=…)` / `setTypingMode(…)` picks what typing does:

- **`"jump"` (default)** — file-manager typeahead. The list keeps every row;
  keys extend a buffer (reset after `TYPEAHEAD_TIMEOUT_MS`, 900 ms — `src/sli_ui_toolkit/ui/widgets/comboboxes/combo_box.py:64`) and the
  highlight walks to the first row matching the buffer in list order, wrapping
  at the end. Pressing the same key again after the timeout advances to the
  next match. Typing only moves the highlight — `currentIndexChanged` is not
  emitted; `Enter` (or a click) commits the highlighted row, `Up`/`Down` walk
  the highlight, `Backspace` shortens the buffer. The buffer is time-boxed,
  not visibility-bound: a transient close mid-typing keeps it (re-opening
  inside the timeout resumes the query), while `Escape`, an `Enter`/click
  commit, `clearSearch()` or the timeout itself end the session.
- **`"filter"`** — legacy: the visible rows narrow to the matches and the first
  match becomes `currentIndex` immediately.

`setSearchEnabled(False)` disables both typed modes. Hosts that route
unmodified keys globally (canvas shortcuts such as W/A/S/D/Q/E and Space) must
ask the focused widget first: `ComboBox.acceptsTextKeys()` returns whether
typing currently belongs to the field. Without that check the global route
eats the overlay-movement letters before the ComboBox sees them.

`ComboBox` selects on mouse release, the way a list does: a press on the field
opens the list, moving the pointer over the rows highlights the row under it,
and the release commits that row and closes. A release that lands on no row
commits nothing; a release back on the field is the opening click. Nothing in
the gesture moves the pointer (`QCursor.setPos` is a no-op on Wayland) or
depends on the popup moving under it.

### ComboBox height and width contract

`ComboBox` owns its design height: `scaled_px(BASE_HEIGHT)` (33 px at scale
1.0). A host sizing pass that requests a smaller height — for example
`setMaximumHeight(...)` / `setMaximumSize(...)` with a smaller row height — is
clamped to the scaled design height, and `ensure_design_height()` re-asserts
it after a host constraint pass or scale change. Hosts must never pin the
combo's maximum height below the scaled design height; a host may still free
the constraints and grow the field taller.

The width hint is content-driven: the longest item plus the left text padding
and the `ARROW_AREA` (24 design px) reserved for the chevron, plus the overlay
scrollbar inset when the list will scroll (the popup takes the field width and
its rows lose that inset on the right), with no fixed pixel floor, so a short
list gets a short field and neither the chevron nor the scrollbar overlaps the
last glyph.

`fit_width=True` / `setFitWidth(True)` (alias `cap_to_row=True` /
`setCapToRow(True)`, plus snake_case accessors) opts the field into following
its row and pane:

- the field is capped to `min(row room, enclosing QAbstractScrollArea viewport
  room)`, never treating its own previous width as a floor, so a live
  scrollbar appearing or a re-shown page re-evaluating a wider row shrinks it
  back instead of ratcheting;
- it re-evaluates on `Resize`, `Show`, `LayoutRequest`, `Move`,
  `ParentChange`, and live `UiScale` changes;
- `minimumSizeHint()` stays horizontally compressible so the row can hand the
  combo smaller room.

With the mode off (the default), geometry and `sizeHint()` are unchanged.

```python
combo = ComboBox(row, fit_width=True)
combo.setCapToRow(False)       # restore the host's min/max width
combo.ensure_design_height()   # re-assert scaled BASE_HEIGHT
```

`CustomLineEdit` is a painted single-line editor (rendered by the toolkit
painter pipeline; no stock text widget — `src/sli_ui_toolkit/ui/widgets/atomic/custom_line_edit.py:93`). Its public surface is the standard
line-edit API: `text`/`setText`, `textChanged`/`textEdited`/
`editingFinished`/`returnPressed`, `setPlaceholderText`,
`setValidator`/`hasAcceptableInput`, `setEchoMode` (+ `EchoMode`),
`setClearButtonEnabled`, `setReadOnly`, `setMaxLength`, `selectAll`/
`selectionStart`/`selectedText`/`setSelection`, `copy`/`cut`/`paste`/
`undo`/`redo`, and `cursorPosition`/`setCursorPosition`. The wheel scrolls
an overflowed line horizontally (ignoring the event when the text fits so
an enclosing scroller can take it). `SpinBox`,
`DoubleSpinBox` and `TimeLineEdit` build on it.

The mouse follows the platform's click model. The double-click window and
distance gate are `QGuiApplication.styleHints().mouseDoubleClickInterval()` /
`mouseDoubleClickDistance()`, read at press time (the built-in 900 ms / 8 px
are only the fallback when no platform hints exist); the chain breaks on a
different button, on a press further than that gate, and on a press after a
drag, and it keeps counting past three — a fourth click selects the whole
value. A drag out of a double click extends the selection by whole words, out
of a third click and above by the whole value; a drag out of a single click
stays by character. Ctrl (Cmd on macOS) plus a double click adds the word to
the existing selection instead of replacing it. Shift+click keeps the existing
anchor (or the pre-click caret when collapsed) and moves the focus to the
clicked position; it never enters word/value click-chain mode. A click's caret
lands at the nearest glyph boundary, past the halfway point of a glyph's
advance.

Opt-in submit preset — the standard single-shot submit-field contract
(`CustomLineEdit(submit_preset=True)` or `setSubmitPreset(True)`, off by
default): `Tab` on an empty field accepts the placeholder as starting text
(cursor at the end, no selection); `Enter` emits `submitted` with
`text().strip()` (or the placeholder when empty) and rewinds the view and
caret to the start. Plain fields keep exact `QLineEdit` behavior
(`returnPressed`/`editingFinished`, no `submitted` emission).

```python
ask = CustomLineEdit(submit_preset=True)
ask.setPlaceholderText("What matters here?")
ask.submitted.connect(host.ask_question)
```

Text inputs accept Qt alignment flags or string alignment values:

```python
name = CustomLineEdit(alignment="left")
time = TimeLineEdit(alignment="center", wheel_requires_focus=False)
count = SpinBox(default_value=42, alignment="right", wheel_requires_focus=False)

name.setTextAlignment("center")
time.setStepButtonsVisible(False)
```

Toolkit-painted inputs expose the same underline configuration names as
`Button`: `underline_color`, `underline_thickness`, `setUnderlineColor(...)`,
and `setUnderlineThickness(...)`. `CustomLineEdit`, `SpinBox`, `TimeLineEdit`,
and `ComboBox` support these options.

```python
name = CustomLineEdit(underline_color=QColor("#0078D4"), underline_thickness=1.5)
combo = ComboBox(underline_thickness=1.0)

name.setUnderlineColor(QColor("#0078D4"))
combo.setUnderlineThickness(1.5)
```

`CustomLineEdit`, `SpinBox`, `TimeLineEdit`, and `ComboBox` also support
separate focused underline styling. The base `underline_*` options apply when
the field is not focused; focused options apply only while the field has focus.

```python
name = CustomLineEdit(
    underline_color=QColor("#808080"),
    underline_thickness=1.0,
    focused_underline_color=QColor("#0078D4"),
    focused_underline_thickness=1.5,
)

name.setFocusedUnderlineColor(QColor("#0078D4"))
name.setFocusedUnderlineThickness(1.5)
```

`CustomLineEdit` takes its underline colour from its own token family rather
than from the button family: `input.underline`, with
`input.underline.focused` / `input.underline.disabled` for the two states. A
token, when the palette defines it, owns the colour including its alpha — a
disabled field no longer fakes "dimmer" by fading a still-bright button colour.
Explicit setters (`underline_color`, `focused_underline_color`, …) still win
over a token. Before a palette defines the tokens the field paints exactly what
it painted before, so the tokens can land later without a visual change now.

### State tokens: the field paints with its own keys

A field's text, plate, placeholder and selection wash are input-family palette
keys, not the dialog's or the surface's (light palette `src/sli_ui_toolkit/palettes.py:75`,
dark palette `src/sli_ui_toolkit/palettes.py:234`):

| Key | Painted as |
|---|---|
| `input.background` | the field plate (idle, pressed and expanded alike) |
| `input.text` | the text, the caret, the clear-button ink, the combobox label and chevron |
| `input.text.disabled` | a disabled field's text (and the no-token underline mix) |
| `input.placeholder` | the placeholder |
| `input.selection.background` | the selection wash; an alpha overlay that composites over the plate |
| `input.border.thin`, `input.underline*` | the hairline border and the underline (see above) |

`CustomLineEdit`, `SpinBox` and `TimeLineEdit` (the latter two inherit the line
edit's paint path) and the `ComboBox` field layers read these. A host that restyles its
inputs therefore no longer repaints dialog bodies: `dialog.text` and
`surface.background` are not what the field paints with. `ScrollableComboBox`
reads `input.text` for its label; its plate still comes from the shared button
variant layer (`variant="surface"` → `button.dialog.default.background`), which
is the next migration for that widget.

### The field's drawn rect owns the dropdown's geometry

`ComboBox.field_rect()` is the one answer to "where is the plate a person sees
and clicks" (`Button.field_rect()`, widget coordinates; the stock field fills
the whole widget rect because the hairline border is stroked centred on the
edge, inside it). `field_row_rect()` is the row-sized box inside it that holds
the painted label, and the dropdown's placement reads only these:

- the popup card is **flush with the drawn field's top** and exactly the drawn
  field's **width** (plus the flyout shadow on both sides), never the widget's
  size — a host whose plate is inset inside a taller or wider trigger gets the
  popup on the plate (override `field_rect()` once);
- the anchored row lands in `field_row_rect()`, so the row's text sits on the
  field's own text line. The card carries that offset as top padding
  (`helpers.field_row_offset`) instead of leaving a strip of the field's
  rounded plate above the popup;
- the card's corner radius is the field's own (`field_corner_radius()`,
  scaled), so the two corner arcs nest at every `UiScale` factor;
- the below/above mode (`calculate_anchored_dropdown_geometry`) measures its
  gap from the drawn field's bottom edge.

Nothing in that chain reads `anchor_widget.rect()`: an inset plate used to
offset the popup by the inset and size it to the widget (owner report
2026-11-26).

The dropdown card and its rows are a list surface, not the field — they keep
`list_item.background.hover` / `list_item.text.*`, and the card's plate stays a
neutral `surface.*`. The `ComboBox` field's hover plate still follows
`list_item.background.hover` because the palette ships no input hover key yet.

A palette that predates one of these keys keeps the previous colour at that
site (the field falls back to the enabled ink / the accent wash), so an older
host palette degrades instead of breaking.

### Per-instance colour overrides

One control can diverge from its family without recolouring every control
painted with that token. `TokenOverrideMixin` keeps a per-instance map of
`palette key -> QColor` (`src/sli_ui_toolkit/ui/widgets/helpers/token_overrides.py:80`);
the painters resolve through `resolve_token(widget, key)`
(`src/sli_ui_toolkit/ui/widgets/helpers/token_overrides.py:152`), which answers, in order:

```text
explicit constructor/setter colour  >  instance override  >  family token  >  neutral fallback
```

```python
from sli_ui_toolkit.widgets import TokenOverrideMixin, resolve_token

combo.set_token_overrides({"input.background": QColor("#fff4e5")})
combo.token_overrides()                  # {"input.background": QColor(...)}
resolve_token(combo, "input.background") # the override
combo.clear_token_overrides("input.background")  # back to the family token
```

- Values are `QColor` or a colour literal (`"#fff4e5"`). A **palette key is not a
  value** — remapping a token for one widget is this map; remapping it for every
  widget is `ThemeManager.set_color`. A non-colour value is logged and dropped.
- The map is repaint-only: `ThemeManager` palettes are untouched, so two
  instances of the same widget can differ and a theme switch keeps the override.
- A key neither the widget nor the active palette defines logs once and paints
  `NEUTRAL_TOKEN_FALLBACK` (`#808080`, `src/sli_ui_toolkit/ui/widgets/helpers/token_overrides.py:49`) — never a silent black.
- Adopted today: `Button` (`background_color` / `set_background_color` write
  `Button.BACKGROUND_TOKEN`; badge, divider, focus ring, underline and text
  content resolve per instance too) — and therefore `ComboBox` /
  `ScrollableComboBox` (their field layers, dropdown rows resolve on the owner
  combo), `RadioButton` and the spinbox step gutter — `CustomLineEdit` (text,
  plate, placeholder, selection wash, all three underline states) — and
  therefore `SpinBox` / `TimeLineEdit`, which inherit its paint path —
  `CheckBox` (outline, label, hover/pressed plate, checked fill, check glyph),
  `Switch` (track, hover wash, knobs, label), `Slider` (groove, value fill,
  thumb), `ProgressBar` (track and fill) and `MinimalistScrollBar`
  (`scrollbar.handle` / `scrollbar.handle.hover`). Other families adopt the mixin
  when they are touched; `resolve_token` also works on a widget without the
  mixin (it simply has no overrides).
- **Writing a widget:** an adopting family's painters MUST resolve colours
  through `resolve_token(widget, key)` — a direct palette read
  (`ThemeManager.get_color`) in those painters is gated
  (`painter-token-resolve`, see [GATES.md](GATES.md)) because it silently
  bypasses the host's per-instance overrides above. `try_get_color` probes
  stay legitimate where the paint genuinely branches on an optional token.

Wheel-scrollable widgets use the shared `wheel_requires_focus` policy. It
defaults to `False`, so wheel interaction works on hover without clicking first.
When a widget handles wheel input, it takes focus so focused visuals activate
consistently. Set it to `True` when a control should only react after focus. The
same policy is available on `Button`, `ComboBox`, `ScrollableComboBox`,
`InstancesCounterButton`, `Slider`, `SpinBox`, and `TimeLineEdit`.

A `ComboBox` open/close cycle is not a focus grant: a list opened while the
field had no focus hands focus back to whatever had it (or to nothing), so the
wheel policy keeps holding after the list closes. That includes the pointer
press that opens the list — Qt focuses the field from the press itself, and the
close still returns focus to the pre-press widget. A list opened from a focused
field (Tab, Enter), or committed with the keyboard after a mouse-opened list,
keeps the field focused when it closes.

```python
spin = SpinBox(wheel_requires_focus=True)
slider = Slider(wheel_requires_focus=True)
button = Button(icon="line_weight", wheel_requires_focus=True)

spin.setWheelRequiresFocus(False)
```

`CheckBox(text=None, parent=None, *, tristate=False, row=False)`
(`src/sli_ui_toolkit/ui/widgets/atomic/checkbox.py:217`) and
`RadioButton(text=None, parent=None)` (`src/sli_ui_toolkit/ui/widgets/atomic/radio.py:146`)
paint themselves through the shared `Button` pipeline (there is no stock
`QCheckBox`/`QRadioButton` underneath).

`CheckBox` answers Qt's check-state surface. Two-state by default
(`setChecked`/`isChecked`); with `tristate=True` — or `setTristate(True)` —
clicks and `Space` cycle Unchecked → PartiallyChecked → Checked,
`checkState()`/`setCheckState()` speak `Qt.CheckState`, and `stateChanged(int)`
fires on every real state change (click, `Space`, `setChecked`,
`setCheckState`, the tri-state cycle) exactly once, in the order a stock
`QCheckBox` uses on that path (`toggled` then `stateChanged` for a gesture and
`setCheckState`; `stateChanged` then `toggled` for a `setChecked` write). The
indeterminate state paints as a dash in a filled indicator; `isChecked()` is
true for it, exactly as in Qt.

`row=True` releases the standalone 36x36 control square: the checkbox keeps its
one-line height but has no minimum width and no maximum size, so a layout can
stretch it across a settings row (horizontal `Minimum`, vertical `Fixed`). The
default geometry and look are unchanged.

```python
check = CheckBox("Enable feature")
tri = CheckBox("Mixed", tristate=True)
tri.setCheckState(Qt.CheckState.PartiallyChecked)
row_check = CheckBox("Enable feature", row=True)
radio = RadioButton("Option A")
```

**State colours are the box's own.** `CheckBox` and `RadioButton` share the
`checkbox.*` family: `checkbox.border` is the outline, `checkbox.text` /
`checkbox.text.disabled` the label, `checkbox.background.hover` /
`checkbox.background.pressed` the indicator's hover and pressed plate, and the
existing `checkbox.check` / `checkbox.background.checked` the checked mark and
fill. `accent` remains the checked radio dot and the focus ring. Overriding
those keys restyles the box without touching dialogs.

`Slider` adds track/thumb geometry and an optional custom track painter on
top of `QSlider` (`src/sli_ui_toolkit/ui/widgets/atomic/slider.py:27`; the 5 px track
and 8 px thumb defaults are `src/sli_ui_toolkit/ui/widgets/atomic/slider.py:43-44`):

```python
from PySide6.QtCore import Qt

slider = Slider(
    Qt.Orientation.Horizontal,
    track_thickness=6,       # default: 5px
    thumb_radius=10,         # default: 8px
    show_value_fill=False,   # hide the accent "progress" overlay
    wheel_requires_focus=True,
)
slider.setTrackPainter(lambda painter, rect: ...)  # paint gradient/checkerboard content
slider.setShowValueFill(False)
slider.setTrackThickness(8)
slider.setThumbRadius(9)
```

**State colours are the slider's own.** The groove is `slider.track.unfilled`,
the filled value `slider.track.filled` (`slider.track.hover` while the thumb is
hovered, `slider.track.disabled` when the widget is disabled), the thumb plate
`slider.thumb.outer` / `slider.thumb.disabled`. `accent` stays the edit-mode
affordance and the keyboard focus ring.

**Keyboard edit mode.** A `Slider` changes its value only after an explicit
`Enter`: arrows move the navigation ring until then. `Enter` enters edit mode
(the groove border and thumb ring turn accent), where the arrows and
`W`/`A`/`S`/`D` adjust the value, `Enter` again commits, and `Esc` reverts to
the value captured on entry. Ask for the state with `slider.is_editing()`
(`bool`); navigation sections use it to decide whether arrows belong to the
control or to the ring — a control without `is_editing()` keeps the older
behaviour. See `docs/dev/NAVIGATION.md` §1.1.

A control that owns its arrow keys while idle — the preview timeline's
Left/Right playhead seek is the reference — opts in with a duck-typed
`accepts_idle_arrows() -> True`. `arrow_gate_open()` consults that hook before
the edit-mode gate, and `ClickRealignCoordinator.owns_idle_arrows()` makes click
realign leave the control's first arrow to it without forcing the keyboard focus
ring. Up/Down stay navigation keys unless the control itself declines them.

`SpinBox(parent=None, default_value=0, *, alignment=Qt.AlignmentFlag.AlignCenter, wheel_requires_focus=False, underline_color=None, underline_thickness=None, focused_underline_color=None, focused_underline_thickness=None, single_step=1, show_step_buttons=False, step_button_width=None, field_height=32)` (`src/sli_ui_toolkit/ui/widgets/atomic/spinbox.py:19`)
shares the alignment/underline/`wheel_requires_focus` knobs documented above
for `CustomLineEdit`, plus range/value control:

```python
spin = SpinBox(default_value=50, alignment=Qt.AlignmentFlag.AlignRight)
spin.setRange(0, 100)
```

`show_step_buttons=True` gives the field Qt's own ▲/▼ gutter — one narrow
column on the right, up above down, `STEP_BUTTON_WIDTH` (20 px by default,
override with `step_button_width`) wide. The arrows step by `singleStep`, go
inert at the range bound on their side, and `setStepButtonsVisible(False)`
returns a plain field; the text area shrinks by exactly the gutter. The gutter
defaults off, so a token-free `SpinBox` keeps its old geometry.
`field_height` (design px, 32 by default) is the field height — the stock
`QSpinBox` row the host mirrors is 29.

```python
count = SpinBox(default_value=4, show_step_buttons=True, field_height=29, step_button_width=20)
```

`DoubleSpinBox` (`src/sli_ui_toolkit/ui/widgets/atomic/spinbox.py:292`) takes the same three arguments plus `single_step` / `decimals`
and steps by its float `singleStep`. The step is never finer than the field can
*show*: `setDecimals(0)` on a field built with `single_step=0.1` raises the step
to `1`, because a press that moves the value by a tenth under a text that stays
`2` is an arrow that does nothing. `setDecimals` re-snaps the stored value onto
that coarser grid. `Stepper` keeps its wide side-by-side gauge (`step=`,
`setStep`) on top of the same shared gutter.

The whole spin family keeps Qt's cursor split: an I-beam over the text (it is
still edited by hand) and an arrow over the ▲/▼ gutter and its edges, decided
by region on hover, so the pointer stops switching within the non-text part of
the field.

The gutter is part of ONE control, not a row of little ones (owner report
2026-12-04, the deck's "Upscale Scale" row):

- the bottom underline stops at the gutter's left edge — the same
  `_step_gutter_width()` the text margins use, clipped rather than re-shaped,
  so both layouts (and a disabled field's dimmer line) end at the same place
  and the widget keeps its rect;
- a step press lights the field with its own focused underline
  (`input.underline.focused`) while the pointer is on the control and clears on
  Leave / disable. The light does not take keyboard focus, so no focus ring is
  raised anywhere; ask with `stepFieldLit()`. A click may still focus the field
  by Qt's own ancestor rule, with `MouseFocusReason`;
- ▲/▼ are `NoFocus`: not in the tab chain, invisible to every row scanner, and
  `nav_rows()` reports the control as one row, so Up/Down from the field leave
  it. The gutter is still reachable by going **Right** at the field's caret
  edge (a `NavSubTarget`, not a focus stop): Up/Down there step the value, Left
  returns to the field, and PageUp/PageDown keep working
  (`docs/dev/NAVIGATION.md` §1.1). Ask with `stepGutterFocused()` whether the
  keyboard is in the gutter, distinct from the pointer light
  (`stepFieldLit()`).

`Switch(parent=None)` (`src/sli_ui_toolkit/ui/widgets/atomic/switch.py:24`) takes no constructor config beyond `parent` — state
text and its visibility are runtime setters:

```python
switch = Switch()
switch.set_state_texts("Enabled", "Disabled")  # default: "On" / "Off" (translated)
switch.set_show_state_text(False)
```

The switch paints `switch.track.off.border` (the off outline),
`switch.track.hover` (the hover wash), `switch.track.disabled` (a disabled
track), `switch.knob.off` / `switch.knob.on` / `switch.knob.border` and
`switch.text` / `switch.text.disabled`; `accent` remains the checked track.

## Scrolling

| Widget | Description |
|--------|-------------|
| `MinimalistScrollBar` | Thin minimalist scrollbar for custom scroll areas. |
| `OverlayScrollArea` | Scroll area with overlay-style thin scrollbars. |
| `SurfaceScrollArea` | `OverlayScrollArea` that paints its surface from a theme token (default `surface.background`), or pins viewport + content transparent — `src/sli_ui_toolkit/ui/widgets/atomic/minimalist_scrollbar.py:1786`, `src/sli_ui_toolkit/ui/widgets/atomic/minimalist_scrollbar.py:1840`. |

`MinimalistScrollBar` is a plain `QScrollBar` subclass — `orientation`/
`parent` only (`src/sli_ui_toolkit/ui/widgets/atomic/minimalist_scrollbar.py:115`; idle/hover/drag thicknesses are fixed internally).
`OverlayScrollArea` (`src/sli_ui_toolkit/ui/widgets/atomic/minimalist_scrollbar.py:1019`) takes a
declarative policy object (`OverlayScrollbarConfig`, `src/sli_ui_toolkit/ui/widgets/atomic/minimalist_scrollbar.py:73`)
plus individual kwargs (kwargs win over the config), and every field stays tunable at
runtime through setters:

```python
from sli_ui_toolkit.widgets import OverlayScrollArea, OverlayScrollbarConfig

area = OverlayScrollArea()
area.setWidget(content)
area.set_corner_radius(12)               # default: 8px, clips the viewport
area.set_reserve_scrollbar_space(False)  # bar floats over content instead of reserving a margin
area.set_scrollbar_width(14)             # reserved gutter width, default: MINIMAL_SCROLLBAR_WIDTH (10)
area.set_scrollbar_gap(2)                # gap between bar and right edge, default: 0
area.set_scrollbar_auto_hide(None)       # keep the bar visible once shown (default: 1.2s idle fade)
inset = area.overlay_scrollbar_inset()   # px content should leave clear when space isn't reserved

# ...or as one preset object (ctor wins over per-field kwargs only when set):
policy = OverlayScrollbarConfig(reserve_space=True, reserve_width=10, gap=0, auto_hide_seconds=None)
area = OverlayScrollArea(config=policy)
area.set_scrollbar_config(policy)        # same policy, applied live
policy = area.scrollbar_config()         # read the live policy back

# Getters for every field:
area.reserve_scrollbar_space()           # -> bool
area.scrollbar_width()                   # -> int
area.scrollbar_gap()                     # -> int
area.scrollbar_auto_hide_seconds()       # -> float | None
```

`ListPanel` forwards the same policy without baking in app defaults
(`None` = toolkit defaults); per-field runtime tweaks stay on
`panel.scroll_area.set_*`:

```python
from sli_ui_toolkit.widgets import OverlayScrollbarConfig

panel = ListPanel(..., scrollbar_config=OverlayScrollbarConfig(auto_hide_seconds=None))
panel.set_scrollbar_config(OverlayScrollbarConfig(reserve_space=False))
```

Wheel scrolling is immediate and standard (no custom glide or animation):
a discrete notch moves the native scrollbar by
`QApplication.wheelScrollLines() × singleStep()` right away, with no 40 px
minimum floor. `wheelScrollLines() == 0` keeps the page-scroll convention
(0.8 × the viewport span on that axis). Touchpad `pixelDelta` moves exactly
1:1. Positive `angleDelta` / negative `pixelDelta` (wheel up / finger up)
decreases the scroll value as in Qt. A horizontal-only strip takes the wheel
through the same per-axis step; an area with no scroll range on either axis
ignores the event. The floating overlay bars route their wheel events through
`OverlayScrollArea.wheelEvent`, so a notch over a bar moves exactly as far as
one over the viewport. Thumb/value sync and the auto-hide activity poke are
unchanged. `MinimalistScrollBar` thumb thickness snaps between idle/hover/drag
states (no interpolation); showing snaps opacity back to full immediately,
while an idle timeout or hover-leave fades a still-mapped bar smoothly out
(~180 ms, ease-out) to alpha 0. Both handle tokens (`scrollbar.handle`,
`scrollbar.handle.hover`) resolve through `resolve_token`, so
`set_token_overrides({...})` recolours one bar without touching its siblings.

### Scrollbar visibility policy

`ScrollbarPolicy` (`src/sli_ui_toolkit/ui/widgets/helpers/scrollbar_policy.py`)
is a frozen, composable visibility policy for every `MinimalistScrollBar`,
`OverlayScrollArea`, `SurfaceScrollArea` and stock `QAbstractScrollArea`
retrofitted by `install_scrollbar_policy()`. It is exported from
`sli_ui_toolkit.widgets`, `sli_ui_toolkit.ui.widgets.atomic` and
`sli_ui_toolkit.ui.widgets.helpers`.

Primitive fields:

- `triggers: frozenset[ScrollbarTrigger]` — `SCROLL`, `HOVER_WIDGET`,
  `HOVER_BAR`, `DRAG`, `ALWAYS`: the events/states that show the bar.
- `holds: frozenset[ScrollbarTrigger]` — active triggers that hold the bar
  without the idle fade. A trigger not in `holds` shows the bar and then
  lets the idle timeout fade it even while that trigger stays active.
- `fade_seconds` — `FADE_DEFAULT` (use the bar's `auto_hide_seconds`),
  `None` (no fade; persistent while overflowing) or a positive float
  (fixed override).
- `hide_on_leave: bool = False` — pointer leaving the scrollable widget
  (or hover trigger) starts the fade-out once the fade is enabled; the bar
  stays mapped at alpha 0 so the hover strip remains reachable.
- `hidden: bool = False` — never show regardless of triggers/predicate.
- `visible_when: Callable[[ScrollbarPolicyContext], bool | None] | None` —
  predicate called on relevant state changes (not in `paintEvent`):
  `True` forces visible and held, `False` forces hidden, `None` defers to
  overflow and triggers/holds/fade.
- `on_visibility_changed: Callable[[bool], None] | None` — guarded callback
  fired when effective visibility flips; callback exceptions never break
  painting or events.

`ScrollbarPolicyContext` carries `bar`, `orientation` (`Qt.Orientation`),
`overflowing`, `hovering_widget`, `hovering_bar`, `dragging`,
`scroll_activity`, `suppressed` and `active_triggers` (the configured
triggers currently active).

The six named presets are classmethods over those same primitive fields;
start from one and `dataclasses.replace()` a field:

```python
from dataclasses import replace

from sli_ui_toolkit.widgets import (
    FADE_DEFAULT,
    MinimalistScrollBar,
    OverlayScrollArea,
    OverlayScrollbarConfig,
    ScrollbarPolicy,
    ScrollbarPolicyContext,
    ScrollbarTrigger,
    scrollbar_policy,
    set_scrollbar_policy,
)

set_scrollbar_policy(ScrollbarPolicy.hover_hold())   # global, live
scrollbar_policy()                                   # -> effective global policy
set_scrollbar_policy(None)                           # reset to browser preset

# Custom policy: start from a preset and replace one field.
custom = replace(
    ScrollbarPolicy.browser(),
    fade_seconds=0.4,
    visible_when=lambda ctx: True if ctx.orientation.name == "Vertical" else None,
    on_visibility_changed=lambda visible: print("bar", visible),
)
set_scrollbar_policy(custom)

# Per-bar override (None clears it and follows the global policy again).
bar = MinimalistScrollBar()
bar.set_policy(ScrollbarPolicy.always_visible())
bar.policy()        # effective
bar.own_policy()    # local override or None
bar.set_policy(None)

# Per-axis override on an area ("vertical" / "horizontal" / None = both).
area = OverlayScrollArea(
    config=OverlayScrollbarConfig(
        policy=ScrollbarPolicy.always_visible(),  # forwarded to both axes
    )
)
area.set_scrollbar_policy(ScrollbarPolicy.scroll_only(), axis="vertical")
area.scrollbar_policy("vertical")    # -> local override
area.scrollbar_policy("horizontal")  # -> global or its own override
area.set_scrollbar_policy(None, axis="vertical")  # back to global
```

`ScrollbarBehavior`, `set_scrollbar_behavior()` and `scrollbar_behavior()` are
retained as deprecated compatibility shims mapping the old enum/string names
onto the matching presets (`browser`, `always_visible`, `always_hidden`,
`scroll_only`, `hover_fade`, `hover_hold`).

| Preset | Construction / behavior |
|---|---|
| `browser()` (default) | triggers `SCROLL`, `HOVER_WIDGET`, `HOVER_BAR`, `DRAG`; holds `HOVER_WIDGET`, `HOVER_BAR`, `DRAG`; default fade. Hidden until activity; hover anywhere over the widget/bar holds; leaving lets the timer fade it. Preserves #212/#232 behavior. |
| `always_visible()` | triggers/holds `ALWAYS`; `fade_seconds=None`. Visible whenever the axis overflows, hidden when it fits; hover/thickness/drag still work. |
| `always_hidden()` | `hidden=True`. Never mapped/painted; scrolling (wheel, keyboard, programmatic) still works. |
| `scroll_only()` | triggers `SCROLL`, `DRAG`; holds `DRAG`. Hover never reveals/holds; dragging holds; fades after idle even while hovered. |
| `hover_fade()` | triggers all four rolling triggers; holds `DRAG`; `hide_on_leave=True`. Hover shows then fades despite the pointer; leaving fades out once fade is enabled, keeping the bar mapped for hover. |
| `hover_hold()` | triggers all four rolling triggers; holds `HOVER_WIDGET`, `HOVER_BAR`, `DRAG`; `hide_on_leave=True`. Hover holds; leaving fades out once fade is enabled, keeping the bar mapped for hover; outside hover scroll activity fades after idle. |

Precedence and existing-behavior guarantees:

- Local overrides win over the global policy; clearing a per-bar or per-axis
  override returns that bar/axis to the current global policy. Per-axis
  overrides survive global changes while set.
- Within a policy: `hidden` / host-suppressed axis > `visible_when`
  (`False` hides, `True` forces visible and holds) > overflow > active
  triggers (held when in `holds`, otherwise idle fade).
- Host-owned axes win in every mode: `MinimalistScrollBar.set_suppressed(True)`
  and `OverlayScrollArea.set_horizontal_scrollbar_enabled(False)` keep the
  axis hidden.
- `fade_seconds=FADE_DEFAULT` uses each bar's `auto_hide_seconds`
  (`OverlayScrollArea` defaults to 1.2 s). An explicit `auto_hide_seconds=None`
  (via `OverlayScrollbarConfig(auto_hide_seconds=None)` or
  `set_scrollbar_auto_hide(None)`, or a bare `MinimalistScrollBar`'s default)
  means no fade and a persistent bar while overflowing; leaving does not hide
  it in the hover presets. A policy `fade_seconds` float overrides the bar's
  setting; `fade_seconds=None` is always persistent.
- Layout margins and `overlay_scrollbar_inset()` / `overlay_horizontal_scrollbar_inset()`
  keep their existing semantics: reserve mode keeps its constant gutter,
  floating mode reports the inset only while its bar is actually visible
  (`0` when hidden or when the axis fits).
- `OverlayScrollArea.setHoverActive` / `MinimalistScrollBar.set_wake_hold`
  cooperate with the policy: the pointer-over-area flag still drives hover
  reveal in `browser`, `hover_fade` and `hover_hold`, is ignored by
  `scroll_only`, and is inert for the fixed modes.

`overlay_scrollbar_inset()` is a single fixed value — the bar's maximum
width plus a small margin — so content never sits flush against the thumb in
any state, and hosts don't have to chase the idle/hover/drag thickness. It
returns `0` when nothing overflows (or when `reserve_scrollbar_space` is on,
since the bar then gets its own viewport margin).

`SurfaceScrollArea(parent=None, *, surface_token="surface.background")`
(`src/sli_ui_toolkit/ui/widgets/atomic/minimalist_scrollbar.py:1786-1792`) is an
`OverlayScrollArea` that also owns its surface. Stock `QScrollArea`
viewports and `setWidget`-flipped content widgets auto-fill the QPalette
`Window` role, which hosts keep darker than the dialog surface token — the
scroll area instead resolves the token to a widget-level
`background-color` stylesheet (cascades to the viewport and the content
widget, survives `QStyle::polish`) and re-tints it on `theme_changed`:

```python
from sli_ui_toolkit.widgets import SurfaceScrollArea

area = SurfaceScrollArea()                 # token fill: surface.background
area.setWidget(content)
area.set_surface_token("flyout.background")  # any token; re-tinted live
area.set_surface_token(None)                 # transparent: ancestor paints
```

With `surface_token=None` the viewport and the content widget are pinned
transparent, so a host ancestor that paints the surface (e.g. a pane fill)
shows through — the same pattern `SimpleOptionsFlyout` uses for its panel.

The scrollbar's public API is deliberately small:

- `overlay_scrollbar_max_inset()` (`src/sli_ui_toolkit/ui/widgets/atomic/minimalist_scrollbar.py:888`) —
  the always-on static estimate (bar width + gap + margin) for callers that must reserve space before the
  bar's visibility is known (column counting that also determines overflow),
  or when no live `OverlayScrollArea` instance is available.
- `MINIMAL_SCROLLBAR_WIDTH` (`src/sli_ui_toolkit/ui/widgets/atomic/minimalist_scrollbar.py:63`) —
  the bar's fixed widget width, for positioning the bar itself. Gap, margin, thumb thicknesses and track padding are
  internal to the bar.

Widgets that lay out around a `MinimalistScrollBar` — combobox dropdown
overlays, flyout list views, the timeline widget — read these instead of
hardcoding widths.

## Other Atomic

| Widget | Description |
|--------|-------------|
| `LoadingSpinner` | Animated conical-gradient loading spinner. |
| `CustomGroupWidget` / `CustomGroupBuilder` | Grouped widget container with builder pattern. |

`LoadingSpinner(parent=None)` (`src/sli_ui_toolkit/ui/widgets/atomic/loading_spinner.py:15`) has no constructor config beyond `parent` —
size (fixed 40x40 px, `src/sli_ui_toolkit/ui/widgets/atomic/loading_spinner.py:20`) and animation speed
(15ms tick, `src/sli_ui_toolkit/ui/widgets/atomic/loading_spinner.py:43`) are fixed; use
`start()`/`stop()`/`is_spinning()` to control the animation.

`CustomGroupWidget(title_text="", parent=None)` (`src/sli_ui_toolkit/ui/widgets/atomic/custom_group_widget.py:65`) draws a titled border frame
around whatever is added via `add_widget(widget)`/`add_layout(layout)`;
`set_title(title)` updates it at runtime. The frame and the legend read the
dialog family's `dialog.border` / `dialog.text` over `surface.background` (the
file declares `# token-family: dialog`): a group box is dialog-body chrome, and
a palette without a frame family must not repaint it. `CustomGroupBuilder` is a
chainable wrapper over the same API:

```python
from sli_ui_toolkit.widgets import CustomGroupBuilder, CustomGroupWidget, LoadingSpinner

spinner = LoadingSpinner()
spinner.start()

group = CustomGroupWidget("Output")
group.add_widget(some_widget)

group2 = (
    CustomGroupBuilder()
    .add(widget_a)
    .add_layout(some_layout)
    .build(title="Advanced")
)
```

See also [API_CATALOG.md](API_CATALOG.md) for the full widget index.
