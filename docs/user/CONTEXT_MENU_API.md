# ContextMenu API

`ContextMenu` is a theme-aware, custom-painted menu built on `BaseFlyout`, not
a `QMenu` subclass (`src/sli_ui_toolkit/ui/widgets/composite/context_menu/menu.py:68`).
It is intended for app/domain context actions such as rename, duplicate,
remove, properties, and submenus. Like other flyouts it shares the manager's
focus/overlay lifecycle, but it implements menu-specific behavior itself:
arrow/Home/End/PageUp/PageDown navigation, first-letter type-ahead, submenus
and a native-like popup lifecycle (`src/sli_ui_toolkit/ui/widgets/composite/context_menu/menu.py:576`,
`:631`, `:678`; `src/sli_ui_toolkit/ui/widgets/composite/context_menu/submenu.py`).
In its opt-in `surface="popup"` mode it becomes a frameless `Qt.Popup`
toplevel (`src/sli_ui_toolkit/ui/popup_surface.py:23`).

```python
from sli_ui_toolkit.widgets import ContextMenuBuilder

menu = (
    ContextMenuBuilder()
    .action("rename", "Rename", shortcut="F2")
    .action("duplicate", "Duplicate")
    .separator()
    .action("remove", "Remove", danger=True)
    .build(parent, on_triggered=lambda action_id, data: ...)
)
menu.popup_at(global_pos)   # src/sli_ui_toolkit/ui/widgets/composite/context_menu/menu.py:744
```

**Cursor placement.** `popup_at` places the visible card (the shadow-excluded
`container`) one pixel right/below the pointer on both surfaces, using the
shared `calculate_cursor_menu_geometry` helper
(`src/sli_ui_toolkit/ui/widgets/helpers/overlay_geometry.py`). The transparent
shadow margin and the card's internal content padding are not placement
offsets; at the right/bottom window or screen edge the card flips left/above
the pointer and clamps inside the available body bounds (shadow may clip).
All cursor entry paths — `ContextMenuMixin`, `open_label_context_menu`,
`show_context_menu` and direct `popup_at`/`exec_at` — share this geometry.
Submenus use the same shadow-excluded contract through
`calculate_submenu_geometry`: the visible card starts 2 px right of the owner
row (or flips left of it, 2 px clear) and top-aligns with the row.

`ContextMenuAction.defer_trigger: bool = False`
(`src/sli_ui_toolkit/ui/widgets/composite/context_menu/models.py:47`) — the
context-menu equivalent of `Button(defer_click=DEFER_CLICK_AWAIT_RIPPLE)`. A
row click normally hides the whole menu and invokes `on_triggered`
synchronously (`src/sli_ui_toolkit/ui/widgets/composite/context_menu/menu.py:265`,
`:267`), which for a row whose action opens a modal (`.exec()`) dialog means
the row (and its own click ripple) is destroyed by the menu closing before the
ripple gets to play at all. `defer_trigger=True` waits one ripple duration
(`get_ripple_duration_ms()` — `src/sli_ui_toolkit/ui/widgets/composite/context_menu/menu.py:258`) with the menu still open before
hiding + firing.

**Public names:**

| Name | Description |
|------|-------------|
| `ContextMenu` | `BaseFlyout` subclass built from declarative entries (`src/sli_ui_toolkit/ui/widgets/composite/context_menu/menu.py:68`). |
| `ContextMenuAction` | Dataclass: `action_id`, `text`, `icon`, `enabled`, `visible`, `checked`, `checkable`, `danger`, `shortcut`, `tooltip`, `data`, `children`, `defer_trigger`, `text_key`, `tooltip_key` (`src/sli_ui_toolkit/ui/widgets/composite/context_menu/models.py:27`). |
| `ContextMenuSeparator` | Separator model (`src/sli_ui_toolkit/ui/widgets/composite/context_menu/models.py:63`). |
| `ContextMenuSection` | Group of entries with optional title (`src/sli_ui_toolkit/ui/widgets/composite/context_menu/models.py:57`). |
| `ContextMenuBuilder` | Chainable builder for common menus (`src/sli_ui_toolkit/ui/widgets/composite/context_menu/builders.py:21`). |
| `entries_from_labeled_data(items, current=..., checkable=True, id_prefix="item")` | Build picker entries from `[(label, data), ...]`; `checkable=True` by default, so the current row is **checked** (a check glyph), not merely highlighted (`src/sli_ui_toolkit/ui/widgets/composite/context_menu/builders.py:84`). |
| `entries_from_callbacks(items)` | Build command entries from `[(label, callback_or_data), ...]` (`src/sli_ui_toolkit/ui/widgets/composite/context_menu/builders.py:106`). |
| `popup_context_menu_for_anchor(parent, anchor, entries, ...)` | Anchor-aligned dropdown (replaces removed `Button.menu` / `DropdownMenu`) (`src/sli_ui_toolkit/ui/widgets/composite/context_menu/builders.py:150`). |
| `show_context_menu(parent, global_pos, entries, on_triggered=...)` | Convenience function that builds and pops up a menu (`src/sli_ui_toolkit/ui/widgets/composite/context_menu/builders.py:124`). |

`configure_toolkit(context_menu_surface="in_window" | "popup")` sets the
process-wide default rendering surface when a call site doesn't specify one
explicitly (`src/sli_ui_toolkit/config.py:31`, `:68`; consumed at
`src/sli_ui_toolkit/ui/widgets/composite/context_menu/menu.py:128`) — see
[CONFIGURATION.md](CONFIGURATION.md).

**Popup mode and QRhiWidgets.** A `popup` menu is a real `Qt.Popup` top-level
whose QWidget parent is the host's top-level window. In a window that also
hosts a `QRhiWidget` (including the toolkit's own `StripBand` and
`FlyoutGpuFillWidget`), that combination breaks the window's compositing on
Wayland/XWayland with NVIDIA: in-window translucent surfaces (toasts, flyouts)
render opaque and existing QRhiWidgets slow down. The first popup menu opened
in such a window logs one `logging` warning naming the `QRhiWidget` subclasses
and the alternative; the menu still opens in the requested mode. Use
`in_window` for menus in a window that owns QRhi surfaces. The warning is
emitted at open time, once per process, by `warn_popup_mode_with_qrhi_widgets`
(`src/sli_ui_toolkit/ui/popup_surface.py:29`, `:57`; called from
`src/sli_ui_toolkit/ui/widgets/composite/context_menu/menu.py:176`). Recorded
cases: BlinkTable `inv-2026-10-06-ql-rhi-menu-first`, REAL-Video-Enhancer
commit `f471d71f` (its only `Qt.Popup` removed).

**Popup mode is experimental — not verified across window managers.** A
`popup` menu is a translucent `Qt.Popup` top-level with its own native surface
and a `RoundedClipEffect` (`QGraphicsEffect`) child. On some compositors and
window managers it can corrupt the whole window's rendering, not just the
menu: observed on GNOME/XWayland when a rich-text context menu was opened from
a `SurfacePanel`/`RichTextView` inside a scroll area — a full-height black band
and a duplicate of the window content appeared, and the I-beam cursor stayed
over the window titlebar close button until the pointer moved again. The same
class of compositing corruption has been recorded with `QRhiWidget` and
Windows DWM alpha, and is a particular risk around `QGraphicsView`/
`QGraphicsEffect` widgets. Prefer `in_window` (the default) with an
`overlay_resolver`; keep `popup` only when a host deliberately needs a native
cursor-positioned top-level and has verified it on every target platform/WM.
`ContextMenuMixin` and the text context-menu helper follow
`configure_toolkit(context_menu_surface=...)` (default `in_window`) and
parent the in-window menu to the window/overlay so a scroll-area child cannot
clip it.

## MenuStrip — title-bar menu triggers

`MenuStrip` is the row of File/Help-style triggers a title bar hosts. Triggers
are painted regions of the strip (no per-menu child `Button`); each dropdown is a
`ContextMenu` filled with the SAME `ContextMenuEntry` models documented above —
actions, shortcuts, disabled/danger rows, separators, sections and submenus all
work without a second menu model.

```python
from sli_ui_toolkit.widgets import ContextMenuAction, ContextMenuSeparator, MenuStrip

strip = MenuStrip(parent, surface="in_window")   # the default surface
strip.add_menu("File", (
    ContextMenuAction("file.new", "New", shortcut="Ctrl+N"),
    ContextMenuAction("file.open", "Open…", shortcut="Ctrl+O"),
    ContextMenuSeparator(),
    ContextMenuAction("file.quit", "Quit", danger=True),
))
strip.add_menu("Help", (ContextMenuAction("help.about", "About"),))
strip.actionTriggered.connect(dispatch)          # (action_id, data)
title_bar.set_leading(strip)
navigation_manager.register(window, strip.navigation_section())
```

| Method | Behaviour | Code |
|--------|-----------|------|
| `MenuStrip(parent=None, *, surface="in_window", trigger_height=None)` | `surface` is passed to every dropdown (`"in_window"` or `"popup"`). | `src/sli_ui_toolkit/ui/widgets/composite/menustrip/widget.py:139` |
| `add_menu(title, entries, *, text_key=None, icon=None, tooltip="", enabled=True, on_triggered=None)` | One trigger + its entries. `text_key` wins over `title` and re-resolves on language change. | `src/sli_ui_toolkit/ui/widgets/composite/menustrip/widget.py:177` |
| `set_menus(menus)` | Replace all: `MenuStripMenu` items or `(title, entries)` pairs. | `src/sli_ui_toolkit/ui/widgets/composite/menustrip/widget.py:200` |
| `menu_titles()` / `menu_count()` | Trigger labels in strip order / trigger count. | `src/sli_ui_toolkit/ui/widgets/composite/menustrip/widget.py:234`, `:238` |
| `reveal(action_id, *, pulse=True)` | Open the menu owning `action_id`, focus its row (pulsing it); returns that row, or `None` when the id is unknown or only inside a submenu. | `src/sli_ui_toolkit/ui/widgets/composite/menustrip/widget.py:278` |
| `close_menu()` / `current_menu()` | Close the dropdown / the visible `ContextMenu`, if any. | `src/sli_ui_toolkit/ui/widgets/composite/menustrip/widget.py:243`, `:259` |
| `navigation_section(tag="menu-strip")` | A `ToolbarRowsSection` over the triggers for the host to register. Left/Right walk triggers, Down/Enter open, Esc closes. | `src/sli_ui_toolkit/ui/widgets/composite/menustrip/widget.py:320` |
| `clear()` | Drop every trigger. | `src/sli_ui_toolkit/ui/widgets/composite/menustrip/widget.py:219` |

The strip never registers itself globally and never opens on hover
(`src/sli_ui_toolkit/ui/widgets/composite/menustrip/widget.py:12`, `:15`). Only
one dropdown is open at a time; clicking the same trigger again, Esc, or an
outside click closes it (the last two via `ContextMenu`/`FlyoutManager` —
`src/sli_ui_toolkit/ui/widgets/composite/menustrip/widget.py:412`,
`src/sli_ui_toolkit/ui/widgets/composite/context_menu/menu.py:578`).
Translatable hosts bind a translator as usual (`bind_translator` /
`install_translator`) and menu titles plus keyed rows follow `language_changed`
(`src/sli_ui_toolkit/ui/widgets/composite/menustrip/widget.py:342`,
`src/sli_ui_toolkit/ui/widgets/composite/context_menu/menu.py:198`).

See also [WINDOW_CHROME_API.md](WINDOW_CHROME_API.md) for the title-bar zones a
strip is normally placed in.

---

See also [API_CATALOG.md](API_CATALOG.md) for the full widget index.
