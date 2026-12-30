# Window Chrome API

Composable client-side window decorations: title bar zones, Button and flyout
anchors, and a one-call `WindowChrome.install` helper for dialogs.

The title bar is a **generic shell**: it hosts whatever leading-zone widget the
host app injects (`src/sli_ui_toolkit/ui/windows/custom_title_bar/widget.py:131`).
The toolkit ships `MenuStrip` for File/Help-style menus — the
host supplies the titles and the `ContextMenuEntry` models, the strip owns the
triggers and opens each dropdown in the in-window surface under its trigger
(see
[CONTEXT_MENU_API.md](CONTEXT_MENU_API.md#menustrip--title-bar-menu-triggers)).
Which menus exist and what their actions do stays the host's.

For bootstrap imports:

```python
from sli_ui_toolkit import (
    CustomTitleBar,
    TitleBarPresets,
    WindowChrome,
    WindowChromeConfig,
    WindowControlsConfig,
    decorate_dialog,
)
from sli_ui_toolkit.widgets import MenuStrip
```

---

## Quick start

### Dialog (centered title + close)

```python
from sli_ui_toolkit import decorate_dialog

bar = decorate_dialog(dialog, title="Export", show_close=True)  # src/sli_ui_toolkit/ui/windows/decorations.py:43
bar.set_title("Updated title")  # src/sli_ui_toolkit/ui/windows/custom_title_bar/zones.py:258
```

### Main window (IDE-style shell)

The app builds its own leading content and injects it into the generic title
bar. A menu strip is the common case:

```python
from sli_ui_toolkit import TitleBarPresets
from sli_ui_toolkit.widgets import ContextMenuAction, MenuStrip

def build_menus(parent):
    strip = MenuStrip(parent)
    strip.add_menu("File", (
        ContextMenuAction("file.new", "New", shortcut="Ctrl+N"),
        ContextMenuAction("file.quit", "Quit", danger=True),
    ))
    strip.add_menu("Help", (ContextMenuAction("help.about", "About"),))
    strip.actionTriggered.connect(parent.dispatch_menu_action)
    return strip

bar = TitleBarPresets.app_shell("Improve ImgSLI", leading=build_menus(main_window))
bar.attach_window(main_window)
```

`MenuStrip` declares its own canonical base surface on show (a `rows` region over
the strip), so the host does not register a navigation section for it. A host
page may also include the strip in a larger base surface.

`build_menus` may equally return any other `QWidget` — the title bar only needs
something to host.

---

## Title bar zones

`CustomTitleBar` layout:

| Zone | API | Purpose |
|------|-----|---------|
| `leading` | `set_leading(widget)` / `set_icon(QIcon)` | App icon, app-provided controls |
| `center` | `set_center(widget)` / `set_title(text)` | Window title |
| `trailing` | `set_trailing(widget)` | Extra controls before window buttons |
| window controls | `window_controls()` | Min / max / close |

All zone APIs live in
`src/sli_ui_toolkit/ui/windows/custom_title_bar/zones.py:245`, `:255`, `:250`,
`:147`; `window_controls()` returns a `WindowControlsHandle`
(`src/sli_ui_toolkit/ui/windows/custom_title_bar/widget.py:228`).

Convenience helpers (`src/sli_ui_toolkit/ui/windows/custom_title_bar/zones.py:284`,
`:288`, `:147`, `:276`):

- `add_button(button, zone="leading")`
- `add_buttons(buttons, zone="leading")`
- `set_icon(QIcon)` — leading app icon (transparent for drag)
- `add_widget(widget, zone=...)`

Title alignment: `set_title(text, align="center"|"leading")`
(`src/sli_ui_toolkit/ui/windows/custom_title_bar/zones.py:258`, `:30`).

Centered titles balance leading chrome (app controls/icon) against trailing
chrome (window buttons). After `set_leading` / language rebuilds the bar
schedules a deferred balance pass so measurement waits for the new leading
widget's layout — syncing against a zero `sizeHint` would leave a stale left
pad and shove the title off-center
(`src/sli_ui_toolkit/ui/windows/custom_title_bar/zones.py:245`, `:382`).

Drag policy: window move starts only on non-interactive chrome. Buttons and
widgets registered via `register_drag_exclusion` block drag
(`src/sli_ui_toolkit/ui/windows/custom_title_bar/drag.py:76`).

---

## Embedding Button and flyouts

Any `Button` can be placed in a title bar zone:

```python
btn = Button(icon="settings", variant="ghost", size=(36, CustomTitleBar.HEIGHT))
bar.add_button(btn, zone="trailing")

flyout = SimpleOptionsFlyout(parent_widget=main_window)
btn.clicked.connect(lambda: flyout.show_aligned(btn, anchor_point="bottom-center"))
```

`CustomTitleBar.HEIGHT` is 36 design px
(`src/sli_ui_toolkit/ui/windows/custom_title_bar/widget.py:53`). Flyouts use
the host window overlay (`attach_in_window_widget` —
`src/sli_ui_toolkit/ui/in_window_surface.py:11`). Active flyouts close when the
attached window moves or resizes (via `FlyoutManager`'s anchor snapshot —
`src/sli_ui_toolkit/ui/managers/flyout_manager.py:488`, `:613`); `pinned=True`
flyouts reposition instead (`:619`).

For a row of dropdown menus use `MenuStrip` (see
[CONTEXT_MENU_API.md](CONTEXT_MENU_API.md#menustrip--title-bar-menu-triggers)):
it builds the ghost trigger buttons and anchors each `ContextMenu` under its
own trigger. A host
that needs a single bespoke dropdown still constructs a toolkit `ContextMenu`
with an explicit surface (`surface="in_window"` for an in-window overlay below
the title bar, or `surface="popup"` for a frameless Qt popup) and anchors it to
the trigger with `show_aligned`. The toolkit `ContextMenu` defaults to the
in-window surface.

---

## WindowChrome installer

```python
chrome = WindowChrome.install(
    dialog,
    config=WindowChromeConfig(
        title_bar=bar,
        corner_radius=10,
        bg_token="Window",
        resizable=True,
        resize_margin=8,
    ),
)
chrome.set_background_token("Window")
chrome.title_bar().set_title("New title")
```

`WindowChrome.install(window, *, config=None)` is idempotent and returns the
existing chrome when one is already installed
(`src/sli_ui_toolkit/ui/windows/window_chrome.py:71`); all `WindowChromeConfig`
fields used above are declared at `window_chrome.py:28`. `decorate_dialog(...)`
is a thin wrapper that builds a default title bar and calls
`WindowChrome.install` (`src/sli_ui_toolkit/ui/windows/decorations.py:43`).
Theme changes refresh the rounded body automatically (`window_chrome.py:288`).

---

## Presets

| Preset | Layout | Code |
|--------|--------|------|
| `TitleBarPresets.dialog(title)` | Center title, close only | `src/sli_ui_toolkit/ui/windows/presets.py:14` |
| `TitleBarPresets.app_shell(title, leading=…)` | Leading app widget, center title, full window controls | `src/sli_ui_toolkit/ui/windows/presets.py:33` |

---

## Theme tokens

| Token | Role | Code |
|-------|------|------|
| `titlebar.background` | Title bar fill | `src/sli_ui_toolkit/palettes.py:167`, `:319`; read at `src/sli_ui_toolkit/ui/windows/custom_title_bar/appearance.py:64` |
| `titlebar.text` | Title label | `src/sli_ui_toolkit/palettes.py:168`, `:320`; read at `src/sli_ui_toolkit/ui/windows/custom_title_bar/zones.py:54` |
| `titlebar.menu.hover` | Declared in both palettes (`src/sli_ui_toolkit/palettes.py:169`, `:321`) but **not read by the ghost trigger** — `MenuStrip` triggers use `menu.text`, and ghost Button hover is a fixed white/black overlay, not this token (`src/sli_ui_toolkit/ui/widgets/composite/menustrip/widget.py:400`, `src/sli_ui_toolkit/ui/widgets/buttons/variants.py:66`). |

Fallback: `Window` / `WindowText` when titlebar tokens are absent
(`src/sli_ui_toolkit/ui/windows/custom_title_bar/zones.py:34`, `:43`).

`CustomTitleBar(..., bg_color=None, text_color=None)` overrides the
background fill / title text color per-instance (`None`, the default,
keeps the theme token above — `src/sli_ui_toolkit/ui/windows/custom_title_bar/widget.py:72`).
Runtime setters: `set_background_color(color)`, `set_title_color(color)` —
pass `None` to revert to the theme token
(`src/sli_ui_toolkit/ui/windows/custom_title_bar/appearance.py:49`, `:54`).

```python
bar = CustomTitleBar(title="Export", bg_color="#202020", text_color="#ffffff")
bar.set_background_color(None)  # back to the titlebar.background token
```

---

## Extending a minimal CustomTitleBar

`CustomTitleBar(title=..., icons...)` works as a standalone title bar
(`src/sli_ui_toolkit/ui/windows/custom_title_bar/widget.py:59`). Add
leading controls later with `set_leading`
(`src/sli_ui_toolkit/ui/windows/custom_title_bar/zones.py:245`) or build the
full shell via `TitleBarPresets.app_shell`
(`src/sli_ui_toolkit/ui/windows/presets.py:33`).

Use `WindowChrome.install` when the window needs automatic `theme_changed`
background refresh without app-side dialog theme wiring
(`src/sli_ui_toolkit/ui/windows/window_chrome.py:288`).
