# Flyout System

The toolkit ships several flyout primitives plus a singleton manager that
ensures only one flyout is open at a time and that flyouts close when their
anchor moves or the user clicks elsewhere (`FlyoutManager`:
`src/sli_ui_toolkit/ui/managers/flyout_manager.py:23`, `:450`). The
`BaseFlyout` family is in-window: a flyout is attached to a resolved host
overlay layer (or stays a child of its parent when none resolves), not a
native popup toplevel (`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/widget.py:132`,
`:142`; `src/sli_ui_toolkit/ui/in_window_surface.py:11`). This keeps it inside
the dialog/window decoration, prevents focus issues on tiling WMs, and lets it
inherit theming from the host. `ContextMenu` is the one flyout with an opt-in
popup surface (see [ContextMenu: in-window vs popup](#contextmenu-in-window-vs-popup)).

Module map:

- `sli_ui_toolkit.ui.managers.flyout_manager` — `FlyoutManager` singleton
- `sli_ui_toolkit.ui.widgets.composite.base_flyout` — `BaseFlyout`
- `sli_ui_toolkit.ui.widgets.composite.simple_options_flyout` — `SimpleOptionsFlyout`
- `sli_ui_toolkit.ui.widgets.composite.icon_action_flyout` — `IconActionFlyout` + `IconAction`
- `sli_ui_toolkit.ui.widgets.composite.indexed_toggle_flyout` — `IndexedToggleFlyout`
- `sli_ui_toolkit.ui.widgets.composite.list_panel` — `ListPanel` (generic host-built rows)

`UnifiedFlyout` and `ColorOptionsFlyout` are gone from the source tree; the
generic multi-select panel is `ListPanel`
(`src/sli_ui_toolkit/ui/widgets/composite/list_panel/widget.py:59`).
`BaseFlyout.make_color_swatch(...)` was removed with the public `ColorSwatch`;
hosts compose their own swatches.

---

> Canonical implementation: the in-window substrate, policy, placement and
> manager live in `src/sli_ui_toolkit/ui/surfaces/`; see
> [docs/dev/SURFACE_SYSTEM.md](../dev/SURFACE_SYSTEM.md). `BaseFlyout` and
> `FlyoutManager` remain thin compatibility facades over that core.

## Concepts

### Anchor

Every flyout is shown relative to an **anchor widget** — the button or input
that triggered it. The anchor is used for:

- placement (`show_aligned` — `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/placement.py:104`,
  `show_below` — `simple_options_flyout/widget.py:308`,
  `show_above` — `icon_action_flyout.py:236`,
  `show_for_button` — `indexed_toggle_flyout.py:113`)
- the close-when-anchor-moves heuristic in `FlyoutManager`
  (`src/sli_ui_toolkit/ui/managers/flyout_manager.py:613`)
- hit-testing in `anchor_contains_global`
  (`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/contract.py:43`), so a
  second click on the anchor does not immediately reopen what is being closed

### Overlay layer

`BaseFlyout` calls `attach_in_window_widget(self, parent)` in its constructor
(`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/widget.py:142`). That
helper asks the host's overlay resolver for a layer and attaches to it only
when the layer's host lives in the *same* top-level window as the anchor; with
no resolvable layer the flyout simply stays a child of `parent`
(`src/sli_ui_toolkit/ui/in_window_surface.py:11`). The overlay is transparent
for input outside the flyout container and stacks on top of normal widgets.
This is what makes the flyout visually "float" while remaining a child of the
window.

#### Wayland: no `grabMouse` on in-window surfaces

In-window flyouts and overlays are ordinary `Qt.Widget` children of the host
window — **not** `Qt.Popup`. On Wayland, Qt prints

> This plugin supports grabbing the mouse only for popup windows

and the grab is a no-op if you call `QWidget.grabMouse()` / `releaseMouse()` from
that hierarchy (marquee drags, custom rubber-bands, drag previews, etc.).

For pointer tracking that must continue when the cursor leaves the origin
widget (or crosses a pointer-transparent overlay):

1. Prefer `WA_TransparentForMouseEvents` on the painted overlay so events keep
   hitting the content underneath, **or**
2. Install a short-lived `QApplication` event filter for the gesture; map with
   `event.globalPosition()` → target `mapFromGlobal(...)`.
3. Do **not** rely on `grabMouse()` unless the surface is a real `Qt.Popup`
   (see `ContextMenu` `surface="popup"` below).

Any host list needing multi-select rubber-banding should use
`MarqueeState` (the gesture tracker) with the optional `MarqueeBandWidget`
(the band visual). Both are public via `sli_ui_toolkit.widgets`
(`src/sli_ui_toolkit/ui/widgets/overlays/__init__.py:3`,
`src/sli_ui_toolkit/ui/widgets/overlays/marquee_state.py:249`, `:171`).
`MarqueeBandOverlay` / `MarqueeBandGesture` were deleted; `set_clip_widget()`
is a no-op kept only for old call sites (`marquee_state.py:300`). See
[Overlays API](OVERLAYS_API.md) for the full example.

```python
from sli_ui_toolkit.widgets import MarqueeState

state = MarqueeState(
    list_viewport_content,
    min_drag_px=3,
    on_update=lambda rect: preview_hits(rect),
    on_finish=lambda rect: commit_hits(rect),
)
# On empty-area left press (content-local):
state.set_accent(pastel_accent)
state.start(event.position().toPoint())
# Move/release are handled by the state's app filter; the host paints the band.
```

Not the same as text ``MarqueeDriver`` / ``apply_marquee`` (scrolling labels).

### Manager

`FlyoutManager` is a singleton (`FlyoutManager.get_instance()` —
`src/sli_ui_toolkit/ui/managers/flyout_manager.py:46`) that:

- tracks all live flyouts (`register_flyout` / `unregister_flyout` —
  `src/sli_ui_toolkit/ui/managers/flyout_manager.py:148`, `:165`)
- applies a pluggable **show policy** on `request_show(f)` (default:
  exclusive — hide every other registered flyout and claim active). Hosts
  install `GroupShowPolicy` / a custom `FlyoutShowPolicy` via
  `FlyoutManager.set_show_policy(...)` so app groups can coexist without
  editing toolkit widgets (`src/sli_ui_toolkit/ui/managers/flyout_manager.py:52`).
  Widgets may expose an identity tag `flyout_group` (e.g. `ContextMenu` →
  `"context_menu"` — `src/sli_ui_toolkit/ui/widgets/composite/context_menu/menu.py:82`);
  the policy decides what that tag means.
- installs a global event filter that closes the active flyout on outside
  mouse press, window deactivate, and when the anchor widget moves
  (`src/sli_ui_toolkit/ui/managers/flyout_manager.py:450`, `:488`, `:515`)
- snapshots anchor geometry so we can detect anchor movement reliably
  (`src/sli_ui_toolkit/ui/managers/flyout_manager.py:582`, `:613`)

Most callers never touch the manager directly — `BaseFlyout` plugs in
automatically.

#### Show policy (host-owned)

```python
from sli_ui_toolkit.managers import FlyoutManager, GroupShowPolicy

policy = GroupShowPolicy()
# Opening a context menu must not close the dual list.
policy.configure_group(
    "context_menu",
    dismisses=(),
    claim_active=False,
)
# Optional: one-off rule for a specific instance.
# policy.configure_flyout(special_flyout, dismisses=("unified_list",))

FlyoutManager.get_instance().set_show_policy(policy)
```

#### Group inheritance and coexistence

Groups can inherit another group's rules instead of repeating them, and two
groups can be declared as mutually non-dismissing without touching either
group's own `dismisses` set:

```python
policy = GroupShowPolicy()
policy.configure_group("context_menu", dismisses=(), claim_active=False)

# "submenu" has no rules of its own — it inherits context_menu's, recursively.
policy.define_group("submenu", parent="context_menu")

# A grandchild can still override one field and keep inheriting the rest.
policy.configure_group("submenu_item", parent="submenu", claim_active=True)

# Symmetric: opening either group never dismisses the other, regardless of
# what their own configured dismiss sets say.
policy.coexists_with("context_menu", "unified_list")

# coexists_with follows parent inheritance too -- submenu declares no
# coexists_with edges of its own, but inherits context_menu's:
# opening submenu never dismisses unified_list, and vice versa.
```

`configure_group`'s `dismisses` / `claim_active` / `parent` arguments are
each independently optional — passing only `parent=` sets the inheritance
link without writing default rules that would shadow the parent's.
`coexists_with` edges are looked up along the `parent` chain on *both*
sides of the pair, so a child group automatically inherits whatever
coexistence exceptions its ancestors declared — you don't need to repeat
`coexists_with` for every descendant group.

``flyout_group`` tags declared by toolkit classes (identity only — hosts decide
the rules):

| Widget | ``flyout_group`` | Code |
| --- | --- | --- |
| `ContextMenu` | `context_menu` | `src/sli_ui_toolkit/ui/widgets/composite/context_menu/menu.py:82` |
| `SimpleOptionsFlyout` | `options` | `src/sli_ui_toolkit/ui/widgets/composite/simple_options_flyout/widget.py:59` |
| `IndexedToggleFlyout` | `toggle` | `src/sli_ui_toolkit/ui/widgets/composite/indexed_toggle_flyout.py:25` |
| `IconActionFlyout` | `actions` | `src/sli_ui_toolkit/ui/widgets/composite/icon_action_flyout.py:37` |

`ListPanel` has **no** `flyout_group` attribute; `unified_list` is a host
convention used in policy examples only, as is `font_settings`
(`src/sli_ui_toolkit/ui/managers/flyout_policy.py:129`, `:146`). A host assigns
its own tags on its flyout subclasses.

Unconfigured groups keep exclusive defaults. Pass `set_show_policy(None)` to
reset (`src/sli_ui_toolkit/ui/managers/flyout_manager.py:68`). A bare
`(showing, other) -> bool` callable is also accepted (`:74`).

#### Composing multiple policies

`set_show_policy` also accepts a `list`/`tuple` of policies, wrapped
internally in a `ChainShowPolicy`:

```python
from sli_ui_toolkit.managers import ExclusiveShowPolicy, FlyoutManager, GroupShowPolicy

app_specific = GroupShowPolicy()
app_specific.coexists_with("context_menu", "session_picker")

FlyoutManager.get_instance().set_show_policy([app_specific, GroupShowPolicy()])
```

- `should_dismiss` is **AND-combined**: `other` is only dismissed if *every*
  policy in the chain agrees to dismiss it, so any single policy can
  protect a pair (return `False`) and that protection wins regardless of
  what the rest of the chain says. This lets a host layer a small
  one-off `GroupShowPolicy` (or a bare callable) on top of another
  pre-configured policy without re-declaring all of its rules
  (`src/sli_ui_toolkit/ui/managers/flyout_policy.py:76`).
- `should_claim_active` is **priority-order**: the first policy's answer is
  used. Put the policy whose claim-active rules should win first in the
  list (`src/sli_ui_toolkit/ui/managers/flyout_policy.py:79`).
- Requires at least one policy; raises `ValueError` for an empty list
  (`src/sli_ui_toolkit/ui/managers/flyout_policy.py:73`).

#### Layer stack (z-order, host-owned)

`FlyoutManager.ensure_overlay_stacking`
(`src/sli_ui_toolkit/ui/managers/flyout_manager.py:313`) decides which visible
flyouts get raised above others when one of them opens or is re-raised (e.g. a
list refresh calling `raise_()`). Z-order is governed by a `LayerStack`: an
ordered list of layer names, with `flyout_group` tags assigned to a layer
(`src/sli_ui_toolkit/ui/managers/layer_stack.py:19`). Flyouts in a higher layer
are always raised above flyouts in a lower layer, regardless of open order.

```python
from sli_ui_toolkit.managers import FlyoutManager, LayerStack

layers = LayerStack(order=("base", "popover", "context_menu"))
layers.assign_group("unified_list", "popover")
FlyoutManager.get_instance().set_layer_stack(layers)
```

The default `LayerStack` (installed automatically, no call needed) has
exactly two layers — `base` and `context_menu` — with `"context_menu"`
pre-assigned to the top one (`src/sli_ui_toolkit/ui/managers/layer_stack.py:20`,
`:25`; installed at `flyout_manager.py:34`). This matches the toolkit's
historical hardcoded behavior exactly: hosts that never call `set_layer_stack`
see no difference. Unassigned groups default to the lowest (`base`) layer
(`layer_stack.py:40`). Pass `set_layer_stack(None)` to restore the default
stack (`src/sli_ui_toolkit/ui/managers/flyout_manager.py:82`).

Two or more flyouts sharing the *same* non-base layer stack in
registration (open) order — first opened, first raised, so a later one
still ends up on top of an earlier one within that layer. This is tracked
separately from `FlyoutManager`'s internal registered-flyout set (a plain
`set`, whose iteration order is not meaningful on its own).

This is a separate axis from `GroupShowPolicy` above — layers only decide
*stacking order* among flyouts that are simultaneously visible; they don't
decide whether opening one dismisses another.

#### Linking (flyout families)

Groups and layers decide rules between *unrelated* flyouts. `link()` is for
the opposite case — a flyout that is logically part of another one (a
submenu, a color-picker opened from inside a settings flyout):

```python
FlyoutManager.get_instance().link(parent=settings_flyout, child=color_picker)
```

- Hiding `parent` — through any path (outside click, `close_all`, a
  group-policy dismiss, its anchor moving) — also hides `child`,
  recursively down a chain of links
  (`src/sli_ui_toolkit/ui/managers/flyout_manager.py:123`, `:367`).
- Re-showing `parent` (e.g. a `pinned=True` HUD's `reposition()` call, which
  re-enters `request_show`) also calls `child.reposition()` if the child
  defines one and is currently visible — the host does not need to chain
  child repositioning by hand (`src/sli_ui_toolkit/ui/managers/flyout_manager.py:135`,
  `:187`).
- Outside-click hit-testing needs no special handling: `FlyoutManager`
  already checks every visible *registered* flyout, not just the active
  one, so a click landing inside a linked child is "inside" for dismiss
  purposes as long as the child is a normal registered flyout — guaranteed
  for any `BaseFlyout` subclass, since it self-registers in `__init__`.
  This follows from `_contains_global` iterating every visible registered
  flyout (`src/sli_ui_toolkit/ui/managers/flyout_manager.py:712`) and from
  `BaseFlyout` self-registering in `__init__`
  (`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/widget.py:191`); it is
  also regression-tested
  (`tests/test_flyout_links.py::test_click_inside_linked_child_does_not_trigger_outside_dismiss`).
- A child has at most one parent; calling `link()` again with a different
  parent replaces the old link (`src/sli_ui_toolkit/ui/managers/flyout_manager.py:94`).
  `unlink(parent, child)` removes it (`:111`). `unregister_flyout` (called
  automatically when a `BaseFlyout` is destroyed — `widget.py:194`) cleans up
  any links involving it (`flyout_manager.py:165`).

### ContextMenu: in-window vs popup

Most flyouts stay in-window. `ContextMenu` also supports a per-instance
popup surface via ``ContextMenu(..., surface="popup")`` (or
`configure_toolkit(context_menu_surface="popup")` for a process-wide default;
`"in_window"` is the default — `src/sli_ui_toolkit/config.py:31`,
`src/sli_ui_toolkit/ui/widgets/composite/context_menu/menu.py:108`, `:128`):

| Surface | Rendering | Typical use |
| --- | --- | --- |
| `in_window` (default) | Overlay child on the host window | Button-anchored `show_aligned` / `popup_context_menu_for_anchor`; text and right-click menus |
| `popup` (experimental) | Frameless `Qt.Popup` top-level (`src/sli_ui_toolkit/ui/popup_surface.py:23`) | Opt-in cursor-positioned right-click menus only after testing on the target WM |

Popup mode is not verified across window managers/compositors and can corrupt
compositing beyond the menu itself (observed on GNOME/XWayland: full-height
black band, duplicated window content and a stuck I-beam cursor when a rich
text pane opened a translucent `Qt.Popup`; `QRhiWidget` and Windows DWM have
their own recorded failures, and `QGraphicsView`/`QGraphicsEffect` hosts are a
particular risk). Keep the default `in_window` surface, which needs a host
overlay layer (`configure_toolkit(overlay_resolver=...)`) or falls back to a
window-parented child menu; opt into `popup` only deliberately. See
[CONTEXT_MENU_API.md](CONTEXT_MENU_API.md#contextmenu-api) for the full caveat.

Popup menus pass `attach_overlay=False` to `BaseFlyout`
(`src/sli_ui_toolkit/ui/widgets/composite/context_menu/menu.py:140`), so they
skip OverlayLayer attach entirely (attach+detach reorders overlay children and
can shove open flyouts). They keep a QWidget parent / transient parent so
Wayland can place them at the cursor instead of screen-center
(`src/sli_ui_toolkit/ui/popup_surface.py:112`). They are not registered with
`FlyoutManager` (`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/widget.py:192`,
`src/sli_ui_toolkit/ui/widgets/composite/context_menu/menu.py:376`).
Submenus inherit the parent menu's surface
(`src/sli_ui_toolkit/ui/widgets/composite/context_menu/submenu.py:217`).

On **Windows**, `bind_popup_transient_parent` does **not** call `winId()` /
`setTransientParent` when the host is translucent (`WA_TranslucentBackground`,
typical frameless CSD). That native link poisons DWM alpha for in-window
siblings of the host (`src/sli_ui_toolkit/ui/popup_surface.py:134`). Placement
still uses `place_popup_at_global` (`:196`).

Improve-ImgSLI opts into popup in `ContextMenuManager` (canvas / help ПКМ).
Mode-picker and title-bar menus stay in-window.

---

## BaseFlyout

`BaseFlyout(parent)` is the building block. `parent` must be a widget in the
target window — the overlay is derived from it. Subclass to build a custom
flyout, or use one of the prebuilt composites below.

### Useful API

| Method | Purpose | Code |
| --- | --- | --- |
| `add_widget(w)` | Append a raw widget to the content column. | `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/widget.py:550` |
| `add_section(text, *, pixel_size=12)` | Bold heading row. | `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/builder.py:29` |
| `add_row(label, widget, *, label_pixel_size=11, stretch_before_widget=True)` | Label on the left, widget on the right. | `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/builder.py:41` |
| `add_radio_row(label, options, *, default=None)` | Label plus inline `RadioButton` group. Returns `(label, RadioButtonGroup, {value: RadioButton})`. | `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/builder.py:67`, `radio.py:119` |
| `show_aligned(anchor, anchor_point="bottom-center", flyout_point="top-center", *, position=None, offset=5, animation=None, animation_duration_ms=None, animation_distance=None, animation_axis="auto", easing=OutQuad, focus_reason=None, grab_focus=True, register_nav_section=None)` | The general placement primitive — described below. | `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/placement.py:104` |
| `reposition()` | Replay the last `show_aligned` call (no animation). For `pinned=True` flyouts — see below. | `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/placement.py:442` |
| `hide()` / `show()` | Shown with `"fade"`/`"slide-fade"`, `hide()` fades out first; otherwise it hides instantly. | `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/lifecycle.py:162`, `:342` |
| `contains_global(p)` / `anchor_contains_global(p)` | Hit-tests for the manager. | `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/contract.py:36`, `:43` |
| `set_background_brush(brush)` / `background_brush()` | Override the panel fill — see "Custom surface style" below. | `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/style.py:50`, `:75` |
| `set_border_color(color)` / `border_color()` | Override the panel's stroke color. | `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/style.py:78`, `:83` |
| `set_shadow_color(color)` / `shadow_color()` | Tint the drop shadow. | `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/style.py:86`, `:93` |

`make_color_swatch(...)` no longer exists on `BaseFlyout` (removed with the
public `ColorSwatch`); hosts build their own swatch widgets.

### Focus return: the flyout-sibling protocol

Closing a flyout returns the keyboard to its anchor unless navigation has just
moved focus somewhere deliberate. Two cases are recognised without asking the
host: focus is on another flyout
(`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/lifecycle.py:625`), or on a
toolkit `Button` (any subclass — `isinstance`, so a host button that derives
from `Button` counts — `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/lifecycle.py:71`,
`:676`).

For anything else, the focused control declares itself. Nothing needs to be
imported or subclassed — one truthy attribute (or a zero-arg method returning a
truthy value) is the whole contract:

```python
class ValueCapsule(QWidget):
    flyout_focus_sibling = True        # do not steal focus back on hide
```

With the declaration, a neighbouring flyout's `hide()` leaves focus on the
capsule — the case where arrow keys enter a value control that opens its own
flyout, and the trigger's `FocusOut` hides a sibling panel that would otherwise
`setFocus()` the anchor back. Without it the control is treated like any other
widget and focus is restored to the anchor. A declaration that raises is read
as "no" (fail towards restoring, never towards silently dropping focus)
(`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/lifecycle.py:88`, `:636`).

### Custom surface style (background / border / shadow)

Same shape as `Button`'s style API (`set_background_color`, `setBorderColor`,
`set_hover_color` in `style_api.py`): a plain setter storing an instance
override, `None` falls back to the theme token, and the setter repaints.
No QSS/dynamic-property dispatch here — `BaseFlyout` doesn't expose
Designer-style properties, these are plain attributes.

```python
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPixmap

flyout = MyFlyout(parent)

# Solid override (still theme-independent once set):
flyout.set_background_brush(QColor("#1c1c24"))

# Gradient ("glass" tint) — any QBrush/QGradient works. Use panel pixel
# coordinates (QLinearGradient's default coordinate mode) since the brush
# is painted directly on the flyout's own rect, not object-relative.
gradient = QLinearGradient(0, 0, 0, flyout.height())
gradient.setColorAt(0.0, QColor(255, 255, 255, 40))
gradient.setColorAt(1.0, QColor(255, 255, 255, 10))
flyout.set_background_brush(gradient)

# Stretch your own texture:
flyout.set_background_brush(QBrush(QPixmap("assets/noise.png")))

# Border + shadow tint:
flyout.set_border_color(QColor("#8888ff"))
flyout.set_shadow_color(QColor("#4444ff"))

# Back to theme defaults:
flyout.set_background_brush(None)
flyout.set_border_color(None)
flyout.set_shadow_color(None)
```

Notes:

- `set_background_brush` accepts a flat `QColor` (wrapped in a `QBrush`
  automatically), any `QGradient`, an existing `QBrush` (e.g. one built
  from a `QPixmap` for a repeating texture), passed through as-is
  (`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/style.py:50`).
- Texture/gradient brushes are anchored to the panel's own top-left corner
  (via `painter.setBrushOrigin`), not `(0, 0)` of the flyout widget — the
  widget is inset by `SHADOW_RADIUS` for the drop-shadow halo, so without
  this a texture would appear shifted from the visible panel
  (`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/style.py:137`).
- `set_shadow_color` only tints the RGB channels; the alpha falloff across
  the shadow's blur steps is unaffected (`draw_rounded_shadow`'s
  `alpha_max` — not currently exposed as a per-instance override, since
  nothing has needed it yet — `src/sli_ui_toolkit/ui/widgets/helpers/shadow_painter.py:12`,
  `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/style.py:86`).
  All fills (solid, gradient, texture, translucent) use the single QPainter
  paint path owned by `SurfaceHost`; the removed `gpu_fill` QRhi plate is no
  longer part of the surface primitive (see `docs/dev/SURFACE_SYSTEM.md`).
- **No real backdrop blur / frosted-glass**: this only changes what's
  painted *behind* the panel's own fill (solid/gradient/texture), not a
  live blur of whatever is rendered underneath it. A true "glass" effect
  needs the content behind the flyout captured and blurred every frame —
  expensive, and especially awkward over Improve-ImgSLI's QRhi canvas.
  Approximate it with a semi-transparent gradient/tint instead (see the
  gradient example above).

### Placement: `show_aligned`

`show_aligned` aligns a point on the **visible flyout panel** to a point on
the **anchor** (`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/placement.py:104`,
geometry at `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/geometry.py:243`).
Both `anchor_point` and `flyout_point` are strings combining a vertical token
(`top` / `center` / `bottom`) and a horizontal token (`left` / `center` /
`right`); order doesn't matter, missing axis defaults to `center`
(`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/geometry.py:25`).

`flyout_point` is measured on the opaque container **inside** the drop-shadow
halo (`SHADOW_RADIUS` on each side —
`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/geometry.py:53`). Aligning
the outer widget's `top-left` would leave the panel shifted right/down by the
shadow margin — that is why
`popup_context_menu_for_anchor(..., anchor_point="bottom-left",
flyout_point="top-left")` (whose defaults are exactly those —
`src/sli_ui_toolkit/ui/widgets/composite/context_menu/builders.py:157`) lines
the menu panel up with the button, not the shadow bitmap.

Default `anchor_point="bottom-center"`, `flyout_point="top-center"` → flyout
sits directly under the anchor, horizontally centered
(`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/placement.py:107`).

`offset` is the requested visible gap in pixels between the anchor edge and
the flyout edge. The alignment clearance is `max(offset, SHADOW_RADIUS)` on the
opening axis — **not** `offset + SHADOW_RADIUS`: an `offset` smaller than
`SHADOW_RADIUS` is silently floored to `SHADOW_RADIUS` (so `offset=2` and
`offset=4` render identically at the default radius of 8), and an offset at or
above the radius is used as-is
(`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/geometry.py:214`,
`:232`). The legacy `position=` path subtracts `SHADOW_RADIUS` when placing
the outer widget rect (`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/placement.py:296`).

Slide-in animation uses the same shadow inset: the start position is clamped
so the **opaque panel** does not begin inside the anchor (a raw
``final_y - dropdown_drop_offset_px`` start looks like a drop from the middle
of a short toolbar button —
`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/geometry.py:78`).

If the preferred side does not fit (e.g. a dropdown near the bottom of the
window), placement **flips** to the opposite vertical side — same policy as
`place_surface_rect("bottom")` — instead of sliding the menu up over the
anchor (`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/geometry.py:243`).

Shorter `position=` forms are also accepted: `"top"`, `"bottom"`, `"left"`,
`"right"`, plus the corner variants (deprecated alias of the point API —
`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/placement.py:291`).

Animations:

- `"none"` — appears in place.
- `"slide"` — slides in from the opposite direction (e.g. with the default
  placement, slides down from above the final position).
  `animation_distance` controls how far it travels, `animation_duration_ms`
  the duration; both default to `None` and fall back to `get_flyout_timings()`
  (`dropdown_drop_offset_px` = 24, `flyout_animation_duration_ms` = 160 —
  `src/sli_ui_toolkit/config.py:17`, `:19`;
  `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/placement.py:355`).
- `"fade"` — fades in (opacity 0 → 1) at the final position, no movement.
- `"slide-fade"` — slides and fades in simultaneously.

Fade is implemented without a `QGraphicsEffect`: `BaseFlyout` captures a single
fully-opaque snapshot of itself (`grab()`, outside `paintEvent`) at fade start
(`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/animation.py:63`),
then `paintEvent` composites that cached pixmap with the animation's opacity
(`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/style.py:96`).
A graphics effect on the shell would conflict with the container's
`RoundedClipEffect` (nested effects) and the shell's own `QPainter(self)`
paintEvent on composited windows (surfacing as `QPainter::begin: A paint
device can only be painted by one painter at a time` / `Unbalanced save/restore`
warnings), and re-rendering inside `paintEvent` recurses (`Recursive repaint
detected`). Since in-window flyouts are plain child widgets (not toplevels),
`windowOpacity()` would not work either — the cached-pixmap composite is the
only mechanism that fades them. The fade path applies to any in-window flyout
(including all `BaseFlyout` subclasses that delegate `show_aligned` to the
base — `SimpleOptionsFlyout`, `IconActionFlyout`, `IndexedToggleFlyout`,
in-window `ContextMenu`, …); outside an active fade, `paintEvent` takes the
normal no-copy path.

`hide()` mirrors the show animation: a flyout shown with `"fade"`/`"slide-fade"`
fades out on close instead of vanishing instantly (duration from
`FlyoutTimingConfig.flyout_fade_out_duration_ms`, default 150 ms —
`src/sli_ui_toolkit/config.py:20`;
`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/animation.py:234`); one shown
with `"none"`/`"slide"` hides instantly (`animation.py:161`). `reposition()`
(which forces `animation="none"`) does not reset the close animation — a
fade-shown pinned HUD still fades out on hide after being repositioned
(`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/placement.py:467`, `:478`).

#### Global default (fade the whole app from one config value)

`animation` defaults to `None`, which resolves to the process-wide
`FlyoutTimingConfig.default_flyout_animation` (itself `"none"` unless a host
sets it — `src/sli_ui_toolkit/config.py:25`;
`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/animation.py:28`). A host that wants every default flyout animated — without touching
each `show_aligned` call site — sets it once:

```python
from sli_ui_toolkit.config import FlyoutTimingConfig, configure_toolkit

configure_toolkit(timings=FlyoutTimingConfig(default_flyout_animation="slide-fade"))
```

An explicit per-call `animation=` (including `"none"`) always wins over the
global default. This applies to `BaseFlyout.show_aligned` and every subclass
that forwards to it (`IconActionFlyout`, `SimpleOptionsFlyout`,
`IndexedToggleFlyout`, in-window `ContextMenu`, …), **and** to the composite
flyouts with their own show paths — `SimpleOptionsFlyout.show_below`/`show_above`
resolve the same mode, so e.g. a `"fade"` global default makes those dropdowns
fade in place instead of sliding.

Per-instance overrides mirror the global one: every composite flyout accepts an
`animation=` constructor argument that takes precedence over the process-wide
default for that instance (an explicit per-call `animation=` still beats both —
`src/sli_ui_toolkit/ui/widgets/composite/simple_options_flyout/widget.py:66`,
`:304`; `src/sli_ui_toolkit/ui/widgets/composite/icon_action_flyout.py:39`, `:272`;
`src/sli_ui_toolkit/ui/widgets/composite/indexed_toggle_flyout.py:27`):

```python
flyout = SimpleOptionsFlyout(parent_widget=window, animation="none")   # this one is instant
other = IconActionFlyout(window, animation="fade")                     # this one fades
```

`SimpleOptionsFlyout`/`IconActionFlyout`/`IndexedToggleFlyout` all support this
constructor argument; `None` (the default) defers to the global setting.

Context-menu helpers (`popup_context_menu_for_anchor`) follow the same
resolution: an explicit
per-call `animation=`, else the global `default_flyout_animation`, else their
historical `"slide"` (so hosts that never set a global default keep the
previous slide-in menus —
`src/sli_ui_toolkit/ui/widgets/composite/context_menu/builders.py:136`, `:208`).
Cursor-positioned right-click menus (`popup_at`,
`ContextMenu(...).popup_at(global_pos)`) resolve the same mode — with a
fade-bearing default they fade in at the cursor and fade out on close, and
`aboutToHide`/`deleteLater` fire only after the fade-out actually hides the
menu (`src/sli_ui_toolkit/ui/widgets/composite/context_menu/popup.py:167`, `:311`;
`src/sli_ui_toolkit/ui/widgets/composite/context_menu/menu.py:744`).
`popup_at` also accepts an explicit `animation=` argument.

When a flyout shown via the global default is **already visible** and
`show_aligned` is called again (repositioning — e.g. a hover flyout that
re-centers on store changes), the show animation is skipped so the flyout stays
put instead of re-sliding/fading from its start point; the close animation is
kept (`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/placement.py:345`).
Explicit per-call animations still re-run on every call.

### Pinned flyouts (persistent HUDs)

`BaseFlyout(parent, pinned=True)` (stored on the instance at
`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/widget.py:109`) opts a
flyout out of every *passive* auto-dismiss path in `FlyoutManager`:

- outside click / outside wheel no longer close it
  (`src/sli_ui_toolkit/ui/managers/flyout_manager.py:537`, `:499`)
- app/window deactivate no longer closes it (`flyout_manager.py:400`)
- its anchor moving or resizing no longer closes it; the manager calls
  `reposition()` instead (regular flyouts just hide — see
  `_close_flyouts_with_moved_anchors` at `flyout_manager.py:613`)
- showing it does **not** dismiss other open flyouts and does **not** steal
  `FlyoutManager`'s "active" flyout slot (`flyout_manager.py:194`), even
  though it still calls `show_aligned` internally (see below) — so
  repositioning it on every window resize can't interrupt an unrelated
  dropdown the user has open

It stays registered otherwise: `close_all()` still closes it
(`src/sli_ui_toolkit/ui/managers/flyout_manager.py:372`), group/show policy
(`should_dismiss` when *another* flyout opens) still applies to it
(`flyout_manager.py:194`), and it participates in overlay z-stacking
(`ensure_overlay_stacking`, `flyout_manager.py:313`).

#### Diagnosing unexpected pinned-flyout closes

Since a pinned flyout *should* rarely close, use the env-gated `[flyout-nav]`
trace on every `BaseFlyout.hide()` to see who asked. Set `SLI_FLYOUT_DEBUG=1`
(legacy `IMGSLI_FLYOUT_DEBUG`, short alias `FLYOUT_DEBUG`) — no logger-level
touching needed (`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/debug.py:18`,
`:22`; the caller stack is captured in
`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/lifecycle.py:170`).
`FlyoutManager.request_hide` itself does **not** log a stack trace
(`src/sli_ui_toolkit/ui/managers/flyout_manager.py:361`). See
[../dev/LOGGING.md](../dev/LOGGING.md) for the full convention (level model,
all `SLI_*` streams).

When a pinned flyout's own anchor moves or resizes, the manager
**automatically calls `reposition()`** instead of closing it
(`src/sli_ui_toolkit/ui/managers/flyout_manager.py:619`, `:640`); it refreshes
the anchor snapshot afterwards so an unmoving anchor does not retrigger the
move (`src/sli_ui_toolkit/ui/managers/flyout_manager.py:649`). Hosts that
already track anchored chrome may still call `reposition()` (replays the last
`show_aligned(...)` call, forcing `animation="none"`) explicitly; that is a
harmless extra no-op in that case:

```python
from sli_ui_toolkit.ui.widgets.composite.base_flyout import BaseFlyout

class InfoHUD(BaseFlyout):
    def __init__(self, parent, *, target_widget):
        super().__init__(parent, pinned=True)
        self._target = target_widget

    def show_on(self, target_widget):
        self.show_aligned(
            target_widget, "bottom-left", "bottom-left", offset=8
        )

# optional, in a host resize/move handler:
hud.reposition()
```

`reposition()` is a no-op until the flyout has been shown once, if it is
currently hidden, or if the anchor widget was deleted
(`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/placement.py:451`).

This is meant for chrome that must always be visible while relevant (a zoom
percent chip, a resolution/filename readout) — not for anything the user
opens and expects to dismiss by clicking away, which should stay unpinned.

### Diagnosing who closed a flyout

Every flyout close funnels through `BaseFlyout.hide()`
(`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/lifecycle.py:162`). To
find out *who* asked for a close, set `SLI_FLYOUT_DEBUG=1` (legacy
`IMGSLI_FLYOUT_DEBUG`, short alias `FLYOUT_DEBUG`) and reproduce the scenario
— the `[flyout-nav]` traces log each `hide()` with its caller stack
(`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/debug.py:22`,
`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/lifecycle.py:170`).
(Equivalent: enable `DEBUG` on the
`sli_ui_toolkit.ui.widgets.composite.base_flyout` logger — `debug.py:18` —
or the toolkit-wide `"sli_ui_toolkit"` logger via `setup_logging`.) See
[../dev/LOGGING.md](../dev/LOGGING.md) for the full convention.

```
DEBUG:sli_ui_toolkit...base_flyout:BaseFlyout.hide() called by:
  File ".../host.py", line 42, in on_drop
  File ".../base_flyout/lifecycle.py", line 170, in hide
```

The logged stack trace points at the actual caller. Typical findings:

- the picker/shell itself (`start_closing_animation` from a row-click or an
  empty-list refresh) — intentional UI behavior;
- `FlyoutManager._dismiss_passive` / `close_all` / `close_if_outside` — a
  passive-dismiss path fired (e.g. the press that ended a drag&drop outside
  the panel was also read as an outside click);
- host code calling `flyout.hide()` directly.

The log is emitted at `DEBUG` level only, so there is zero overhead in
normal runs.

Shells that do **not** extend `BaseFlyout` (plain `QWidget` popups that
only *use* the flyout services — e.g. a host-assembled list picker) do not
route their close through `BaseFlyout.hide()`; trace their `hideEvent`
override the same way (caller stack at `DEBUG`) to catch closes that bypass
the library choke point.

### Subclassing checklist

When you subclass `BaseFlyout`:

1. Use `add_section` / `add_row` / `add_widget` to populate `content_layout` —
   do not reach into `self.layout()` directly.
2. Don't repaint the surface — `BaseFlyout.paintEvent` already paints the
   shadowed rounded container. Need a different background/border/shadow?
   Use `set_background_brush` / `set_border_color` / `set_shadow_color`
   (see "Custom surface style" above) instead of overriding `paintEvent`.
3. Use `self.theme_manager` (it's a `ThemeManager`) for colors. The container
   restyles itself on theme change automatically.
4. Call `show_aligned` (or your own thin wrapper around it) when opening.
5. If you store an extra anchor-related state, clean it up in `hide()` or
   `hideEvent`.

---

## Prebuilt flyouts

### SimpleOptionsFlyout

A scrollable in-window list flyout (`src/sli_ui_toolkit/ui/widgets/composite/simple_options_flyout/widget.py:50`). Two fill modes:

- `populate(labels, current_index=-1)` — convenience: plain single-line option
  rows (`widget.py:220`). Click a row → emits `item_chosen(int)` (`widget.py:55`)
  and hides.
- `set_rows(rows)` — **generic fill**: the composite owns flyout display,
  long-list scrolling and sizing; the host supplies arbitrary `QWidget` rows
  (separators, shortcut-bearing buttons, anything). A row exposing a `clicked`
  signal is wired to `item_chosen` with the row's index (`widget.py:174`, `:193`).

```python
from sli_ui_toolkit.widgets import SimpleOptionsFlyout

flyout = SimpleOptionsFlyout(parent_widget=window)
flyout.populate(["Nearest", "Bilinear", "Bicubic"], current_index=1)
flyout.item_chosen.connect(lambda i: ...)
flyout.show_below(combo_anchor, exact_width_match=True)

# Arbitrary rows — the host builds the look, the composite the list.
flyout.set_rows([SeparatorRow(), MyMenuRow("Open…", "Ctrl+O")])
```

| Method | Purpose | Code |
| --- | --- | --- |
| `populate(labels, current_index=-1)` | Convenience: default single-line rows. | `src/sli_ui_toolkit/ui/widgets/composite/simple_options_flyout/widget.py:220` |
| `set_rows(rows)` | Replace content with arbitrary row widgets (rows report their own `sizeHint()`; widths → widest row, heights sum capped by `set_max_visible_items`/available height → scroll). | `widget.py:174` |
| `set_list_padding(padding)` | Inset between the panel border and the row list (`int` = all sides, or `(left, top, right, bottom)`). Give rounded row capsules enough room so the first/last row does not sit on the border or get clipped by the rounded corners. | `widget.py:130` |
| `rows()` | Installed row widgets, in list order. | `widget.py:170` |
| `row_widget(index)` | Live row at `index` for Find Action / pulse (or `None`). | `widget.py:164` |
| `set_max_visible_items(n)` | Cap visible rows before scrolling kicks in. | `widget.py:127` |
| `set_row_height(h)` | Fixed row height in px, floored at 28 (default simple rows). | `widget.py:150` |
| `set_row_font(f)` | Override row font (use this to fix tiny text on dense parents). | `widget.py:153` |
| `content_width_hint()` | Natural width of the current rows, panel margins included, shadow halo excluded (opaque-card width). Valid after `populate`/`set_rows`. Hosts fitting an anchor to the same options can compare with it. | `widget.py:274` |
| `show_below(anchor, exact_width_match=True, match_card_width=False, width_mode="anchor")` | Width at least the anchor (grows for long labels); centers under the combo. Prefer `show_aligned(..., bottom-left/top-left)` for narrow toolbar buttons. Content-only opens (`populate`/`set_rows` + `show_aligned`) size to the widest row — no 180px floor. | `widget.py:308` |
| `show_below(anchor, width_mode="content")` | Same placement as `show_below`, but the width ignores the anchor: uniform rows sized to the widest label (`content_width_hint`), tight card. Use when the anchor carries affixes the rows don't (e.g. a `" ▾"` on a `width_texts` button) and anchor-matching would leave trailing slack. | `widget.py:316` |

Picker-anchor recipe (button sized by the longest option, not the reverse):
`Button(text=..., width_texts=[f"{t} ▾" for t in options], size=(0, h))` +
`show_below(button, match_card_width=True)` — the layout fits the button to the
widest option via the width hints, and the flyout card lands exactly on it.
When the affix makes the button wider than any row needs, prefer
`show_below(button, width_mode="content")` — uniform rows, tight card
(choice is per call site, not global).

### IconActionFlyout

Horizontal strip of icon buttons. Use it as a contextual "more actions" panel
floating next to a target widget.

```python
from sli_ui_toolkit.widgets import IconAction, IconActionFlyout
from sli_ui_toolkit.icons import AppIcon

flyout = IconActionFlyout(parent_widget=window)
flyout.set_actions([
    IconAction(action_id="copy", icon=AppIcon.COPY, tooltip="Copy"),
    IconAction(action_id="delete", icon=AppIcon.TRASH, tooltip="Delete"),
])
flyout.actionTriggered.connect(lambda action_id: ...)
flyout.show_above(target_widget)
```

`IconAction` is a dataclass with `action_id`, `icon`, `tooltip`, `visible`,
`enabled` (`src/sli_ui_toolkit/ui/widgets/composite/icon_action_flyout.py:19`).
There is no `checked` or `destructive` field, and the signal is
`actionTriggered(str)` (`:32`), not `action_triggered`.

| Method | Purpose | Code |
| --- | --- | --- |
| `set_actions(actions)` | Replace the row of buttons. | `src/sli_ui_toolkit/ui/widgets/composite/icon_action_flyout.py:115` |
| `action_button(action_id)` | Return the underlying `Button` for further tweaking. | `icon_action_flyout.py:160` |
| `set_action_state(action_id, *, icon=None, tooltip=None, visible=None, enabled=None)` | Mutate one action without rebuilding. | `icon_action_flyout.py:163` |
| `schedule_auto_hide(ms)` / `cancel_auto_hide()` | Optional timeout-based dismissal — useful for transient feedback. | `icon_action_flyout.py:290`, `:293` |

### IndexedToggleFlyout

A row of buttons indexed `1..N`, each representing a "slot". Used for picking
images, presets, or any small fixed set
(`src/sli_ui_toolkit/ui/widgets/composite/indexed_toggle_flyout.py:19`).

| Method | Purpose | Code |
| --- | --- | --- |
| `set_slot_count(n)` | Resize the row (badges are `1..n`). | `src/sli_ui_toolkit/ui/widgets/composite/indexed_toggle_flyout.py:65` |
| `set_slots(active_states, *, display_numbers=None)` | Pass a list of booleans (one per slot), with optional badge numbers — **not** `(label, payload)` pairs. | `indexed_toggle_flyout.py:90` |
| `buttons` | Property returning a tuple of underlying `Button`s (not a callable method). | `indexed_toggle_flyout.py:61` |
| `show_for_button(anchor, ...)` | Convenience placement. | `indexed_toggle_flyout.py:113` |

`ColorOptionsFlyout` was removed from the public API (see `CHANGELOG.md`);
`IconActionFlyout` is the toolkit's icon-action alternative.

### ListPanel (generic list panel)

A scrollable multi-select list panel with marquee selection and drag&drop
drop indicators — the generic building block of a list picker. Rows are
host-built through a row factory, so the panel itself is app-agnostic
(`src/sli_ui_toolkit/ui/widgets/composite/list_panel/widget.py:59`, `:196`):

```python
from sli_ui_toolkit.widgets import ListPanel, ListRowSpec

def build_row(spec: ListRowSpec):
    return MyRow(spec)  # host row widget (Button subclass recommended)

panel = ListPanel(
    list_num=1,
    item_height=36,
    item_font=None,
    get_current_index=lambda list_num: 0,
    on_item_selected=lambda list_num, index: ...,
    on_item_context_menu=lambda list_num, index: ...,
    on_reorder=lambda *a, **k: None,
    on_move_between_lists=lambda *a, **k: None,
    on_update_drop_indicator=lambda pos: None,
    on_clear_drop_indicator=lambda: None,
)
panel.set_row_factory(build_row)
panel.clear_and_rebuild(items, item_height=36, item_font=None, current_index=0)
```

Row protocol (duck-typed): `itemSelected` / `itemSelectionToggled` /
`itemRightClicked` signals, `index`/`full_path`/`is_current`/`position`
attributes, a `name_label` for in-place refresh, and `set_selected(bool)` /
`set_dragging_state(bool)` for selection/drag visuals. The host composes
the popup shell (e.g. a `BaseFlyout`) around one or two panels; see the
demo app's `flyouts_page.py` for a complete assembly example.

---

## Practical recipes

### "Open one, close everything else"
Don't track open state yourself. Just call your flyout's `show_*` method;
`FlyoutManager` hides whichever flyout was previously active
(`src/sli_ui_toolkit/ui/managers/flyout_manager.py:194`, `:202`).

### Closing on anchor movement
Resize a column, drag the window, scroll the toolbar → the anchor's screen
position changes. `FlyoutManager` snapshots the anchor rect on show and
rechecks on Move/Resize/Show/Hide/ParentChange/LayoutRequest events
(`src/sli_ui_toolkit/ui/managers/flyout_manager.py:488`); if the anchor's global
rect differs from the snapshot it closes the flyout — the comparison is exact,
with **no** movement threshold (`src/sli_ui_toolkit/ui/managers/flyout_manager.py:661`).
You get this for free as long as your subclass returns its anchor widget(s) from
`anchor_widgets()` (BaseFlyout already does this for the widget passed to
`show_aligned` — `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/contract.py:53`).

Hosts that re-anchor themselves (a list picker recomputing its geometry on
every refresh) can opt out per-instance with `flyout.close_on_anchor_move =
False` — the manager then skips the anchor-move close (and refreshes the
snapshot) while everything else, including passive outside-click dismissal,
keeps working (`src/sli_ui_toolkit/ui/managers/flyout_manager.py:651`). This is
duck-typed, so plain-`QWidget` shells can set it too.

### Custom dismissal
Override `hide()` or `hideEvent()` to commit pending state, but **always** call
`super().hide()` (or the `BaseFlyout` hide animation will be skipped and the
manager will not get the visibility change —
`src/sli_ui_toolkit/ui/widgets/composite/base_flyout/lifecycle.py:162`).

### Reusing one instance
Construct once, populate per show. All prebuilt flyouts are reusable; rebuild
content via their `populate` / `set_*` methods rather than tearing the widget
down.
