"""Example color palettes for sli-ui-toolkit applications.

These palettes can be used as templates for your own applications.
All colors are defined as PySide6 QColor objects.

Usage:
    from sli_ui_toolkit.theme import ThemeManager
    from sli_ui_toolkit.palettes import FLUENT_LIGHT, FLUENT_DARK

    theme_manager = ThemeManager.get_instance()
    theme_manager.register_palettes(light_palette=FLUENT_LIGHT, dark_palette=FLUENT_DARK)
    theme_manager.set_theme("light", app)
"""

from PySide6.QtGui import QColor

# Default Fluent-inspired palettes shipped with the toolkit.
FLUENT_LIGHT = {
    "Window": QColor("#ffffff"),
    "WindowText": QColor("#1f1f1f"),
    "Base": QColor("#ffffff"),
    "AlternateBase": QColor("#4a4a4a"),
    "ToolTipBase": QColor("#ffffff"),
    "ToolTipText": QColor("#1f1f1f"),
    "Text": QColor("#1f1f1f"),
    "Button": QColor("#f0f0f0"),
    "ButtonText": QColor("#000000"),
    "BrightText": QColor("#ff0000"),
    "Highlight": QColor("#0078D4"),
    "HighlightedText": QColor("#ffffff"),
    "accent": QColor("#0078D4"),
    #: The keyboard focus ring's own colour. It is NOT `accent`: a host may pin `accent` to whatever its brand needs
    #: (REAL Video Enhancer sets it to pure white in the dark theme), and a white ring on a light card face is
    #: invisible - the ring must stay the blue that reads on both surfaces (owner, 2026-12-04: "нужно использовать
    #: акцентный голубой цвет ибо на белом не видно что выбрано").
    "focus.ring": QColor("#0078D4"),
    #: Anchor colour for rich text (a `QLabel` used `QPalette.Link`): a host that keeps one text colour still needs links
    #: to read as links, so this is a token like any other.
    "link": QColor("#0a66c2"),
    # Checked-state colours, so a host can restyle the box without forking the painter (see CheckBox).
    "checkbox.check": QColor("#ffffff"),
    "checkbox.background.checked": QColor("#0078D4"),
    # Control-family state keys: the box, switch, slider, list row, menu and input line own their own states instead of
    # borrowing another family's plate (a control could not be restyled without repainting its neighbour's family).
    "checkbox.text": QColor("#1f1f1f"),
    "checkbox.text.disabled": QColor("#9e9e9e"),
    "checkbox.border": QColor("#8c8c8c"),
    "checkbox.background.hover": QColor("#f5f5f5"),
    "checkbox.background.pressed": QColor("#ebebeb"),
    "deck.plate": QColor("#161922"),
    "scrollbar.handle": QColor(0, 0, 0, 70),
    "scrollbar.handle.hover": QColor(0, 0, 0, 100),
    "queue.row.selected": QColor("#f7f4ed"),
    "card.chip.background": QColor("#f7f4ed"),
    "surface.background": QColor("#ffffff"),
    "surface.page": QColor("#f5f5f5"),
    "surface.list": QColor("#f0f0f0"),
    #: A plate SUNK into the page: a log console, a picture's own mat, anything that reads as recessed rather than
    #: raised. It is not `surface.page` (that is the ground) and not `surface.background` (a card on top of it).
    "surface.inset": QColor("#ffffff"),
    #: The ground of a control plate laid OVER content that is not the page - a transport bar floating on a picture.
    #: Its own role, because the two halves have to contrast with the CONTENT, not with the host: on a light host the
    #: plate is the page's paper, on a dark one it is a raised card (measured 2026-12-10: a plate on the button fill
    #: dissolved into a light picture, and it cannot borrow `surface.page` on both sides - that value sinks in dark).
    "overlay.plate": QColor("#ebebeb"),
    #: The ground a page COLUMN sits on - the nav rail and the working column beside it, as wide as the column and
    #: behind everything in it. It is its own surface, not a card and not a progress track: a host that wants its
    #: columns to read as one family states it once here, and both plates wear the same token.
    "surface.column": QColor("#f0f0f0"),
    #: The ground a NAVIGATION RAIL sits on: the strip of app-level destinations beside the working columns. Its own
    #: role, one step below `surface.column`, because a rail is not a workspace (measured 2026-12-09 against the
    #: original 2.4.2 look, where the rail is the page and the column is the lighter panel).
    "surface.rail": QColor("#f0f0f0"),
    "list_item.background.selected": QColor("#0078D4"),
    "list_item.icon.selected": QColor("#ffffff"),
    "button.default.background": QColor("#140078D7"),
    "button.default.background.hover": QColor("#2D0078D7"),
    "button.default.background.pressed": QColor("#2D0078D7"),
    "button.default.border": QColor("#1E000000"),
    "button.default.bottom.edge": QColor("#32000000"),
    "button.dialog.default.background": QColor("#ffffff"),
    "button.dialog.default.background.hover": QColor("#f8f8f8"),
    "button.dialog.default.background.pressed": QColor("#e9e9e9"),
    "button.dialog.default.background.disabled": QColor("#e0e0e0"),
    "button.dialog.default.border": QColor("#1E000000"),
    "button.dialog.default.bottom.edge": QColor("#32000000"),
    "button.primary.background": QColor("#100078D4"),
    "button.primary.background.hover": QColor("#220078D4"),
    "button.primary.background.pressed": QColor("#300078D4"),
    "button.primary.border": QColor("#420078D4"),
    "button.primary.bottom.edge": QColor("#320078D4"),
    "button.primary.text": QColor("#000000"),
    "input.border.thin": QColor("#2D000000"),
    #: The input line's own plate and states: idle underline vs the accent one vs a dimmer disabled line, plus the
    #: text-selection wash (an alpha overlay, like `button.default.background` — it composites over the field).
    "input.background": QColor("#ffffff"),
    "input.background.hover": QColor("#f5f5f5"),
    #: A disabled field reads disabled through its OWN plate and line, not through a dimmer text: the field is drawn
    #: with a recessed plate and a washed hairline while the value keeps the family's disabled ink (owner, 2026-12-04:
    #: "Надо было чинить контроллы, а не текст").
    "input.background.disabled": QColor("#f2f2f2"),
    "input.border.thin.disabled": QColor("#1A000000"),
    "input.border": QColor("#8c8c8c"),
    "input.text": QColor("#1f1f1f"),
    "input.text.disabled": QColor("#9e9e9e"),
    "input.placeholder": QColor("#757575"),
    "input.underline": QColor("#8d8d8d"),
    "input.underline.focused": QColor("#0078D4"),
    "input.underline.disabled": QColor("#d0d0d0"),
    "input.selection.background": QColor("#330078D4"),
    "flyout.background": QColor("#ffffff"),
    "flyout.border": QColor("#e0e0e0"),
    #: The flyout card's ink: the body labels a flyout builds read their own family, so a host that restyles
    #: dialogs does not recolor a flyout body (the value is the dialog ink the labels used to borrow).
    "flyout.text": QColor("#1f1f1f"),
    #: The in-window menu card (menu strip / context menu rows): plate, its one-step hover plate (the rows used
    #: to borrow `list_item.background.hover`), ink and separator (the separator follows `separator.color`).
    "menu.background": QColor("#ffffff"),
    "menu.background.hover": QColor("#f5f5f5"),
    "menu.text": QColor("#1f1f1f"),
    "menu.text.disabled": QColor("#9e9e9e"),
    "menu.separator": QColor("#e5e5e5"),
    "list_item.background.normal": QColor("#ffffff"),
    "list_item.background.hover": QColor("#f5f5f5"),
    #: Focus plate for an unselected row: the accent at ~8 % over `list_item.background.normal`.
    "list_item.background.focused": QColor("#ebf4fc"),
    "list_item.text.normal": QColor("#000000"),
    #: Selected row text sits on `list_item.background.selected`, so it has to clear AA on that blue, not on the row.
    "list_item.text.selected": QColor("#ffffff"),
    "list_item.text.disabled": QColor("#9e9e9e"),
    "list_item.text.rating": QColor("#7f7f7f"),
    "separator.color": QColor("#e5e5e5"),
    "shadow.color": QColor("#64000000"),
    #: The chip behind a calendar day that carries data (`CalendarWidget.data_bg`): no neutral token carries a
    #: mid-grey plate, so the calendar family owns this state (it used to borrow `button.toggle.background.checked`).
    "calendar.background.data": QColor("#c0c0c0"),
    "dialog.background": QColor("#ffffff"),
    "dialog.text": QColor("#1f1f1f"),
    "dialog.border": QColor("#c0c0c0"),
    "dialog.input.background": QColor("#ffffff"),
    "dialog.button.background": QColor("#e1e1e1"),
    "dialog.button.hover": QColor("#d8d8d8"),
    "dialog.button.ok.background": QColor("#0078D4"),
    #: Generic label ink and its muted step: `text/` is the label family, so its painters read these instead of
    #: borrowing `dialog.text` for body copy and `list_item.text.rating` for a caption (same values they borrowed).
    "label.text": QColor("#1f1f1f"),
    "label.text.muted": QColor("#7f7f7f"),
    "label.image.background": QColor("#ffffff"),
    "help.separator": QColor("#e5e5e5"),
    "help.code.background": QColor("#0D000000"),
    "help.nav.background": QColor("#f0f0f0"),
    "help.nav.border": QColor("#e0e0e0"),
    "help.nav.hover": QColor("#f8f8f8"),
    "help.nav.selected": QColor("#0078D4"),
    "help.nav.selected.text": QColor("#ffffff"),
    "toast.background": QColor("#ffffff"),
    "toast.text": QColor("#000000"),
    "toast.border": QColor("#19000000"),
    "toast.progress.background": QColor("#24000000"),
    "toast.progress.fill": QColor("#0078D4"),
    "slider.track.background": QColor("#929292"),
    "progress.track.background": QColor("#e6e6e6"),
    #: Determinate fill and the two terminal states (see ProgressBar). `progress.success` existed only as a READ in a
    #: host: a try_get_color miss painted the fallback accent instead of the designed green.
    "progress.fill": QColor("#0078D4"),
    "progress.success": QColor("#0F7B0F"),
    "progress.error": QColor("#C42B1C"),
    #: The bar's own label ink (its percentage text), so a host restyling dialogs does not recolor a progress label.
    "progress.text": QColor("#1f1f1f"),
    "slider.track.unfilled": QColor("#706f6f"),
    #: Filled portion (the accent), its hover step lighter, its disabled step a washed accent; disabled thumb plate.
    "slider.track.filled": QColor("#0078D4"),
    "slider.track.hover": QColor("#1a86d8"),
    "slider.track.disabled": QColor("#99c9e7"),
    "slider.thumb.disabled": QColor("#e0e0e0"),
    "slider.thumb.outer": QColor("#ffffff"),
    "switch.track.off.border": QColor("#6E000000"),
    "switch.knob.off": QColor("#646464"),
    "switch.knob.on": QColor("#ffffff"),
    "switch.knob.border": QColor("#23000000"),
    "switch.text": QColor("#1f1f1f"),
    "switch.text.disabled": QColor("#9e9e9e"),
    "switch.track.hover": QColor("#dcdcdc"),
    "switch.track.disabled": QColor("#e8e8e8"),
    "tooltip.background": QColor("#ffffff"),
    "tooltip.text": QColor("#1f1f1f"),
    "tooltip.border": QColor("#c0c0c0"),
    "titlebar.background": QColor("#f5f5f5"),
    "titlebar.text": QColor("#1f1f1f"),
    "titlebar.menu.hover": QColor("#e8e8e8"),
    #: A menu-strip label reads softer than the window title but still clears AA on `titlebar.background`.
    "titlebar.menu.text": QColor("#434343"),
    "color_dialog.background": QColor("#f0f0f0"),
    "color_dialog.text": QColor("#1f1f1f"),
    "color_dialog.input.background": QColor("#ffffff"),
    "color_dialog.input.border": QColor("#c0c0c0"),
    "button.toggle.background.normal": QColor("#f0f0f0"),
    "button.toggle.background.hover": QColor("#e6e6e6"),
    "button.toggle.background.pressed": QColor("#dcdcdc"),
    "button.toggle.background.checked": QColor("#c0c0c0"),
    "button.toggle.background.checked.hover": QColor("#b0b0b0"),
    "button.toggle.background.disabled": QColor("#e2e2e2"),
}

FLUENT_DARK = {
    "Window": QColor("#252525"),
    "WindowText": QColor("#e8e8e8"),
    "Base": QColor("#252525"),
    "AlternateBase": QColor("#505050"),
    "ToolTipBase": QColor("#3c3c3c"),
    "ToolTipText": QColor("#dfdfdf"),
    "Text": QColor("#dfdfdf"),
    "Button": QColor("#3a3a3a"),
    "ButtonText": QColor("#e8e8e8"),
    "BrightText": QColor("#ff0000"),
    "Highlight": QColor("#0078D4"),
    "HighlightedText": QColor("#ffffff"),
    "accent": QColor("#0096FF"),
    #: See FLUENT_LIGHT - the ring keeps the blue accent even when a host turns `accent` white.
    "focus.ring": QColor("#0096FF"),
    #: See FLUENT_LIGHT["link"] - a lighter blue on a dark surface (the palette is what a host overlays).
    "link": QColor("#4da3ff"),
    "checkbox.check": QColor("#ffffff"),
    "checkbox.background.checked": QColor("#0096FF"),
    #: See FLUENT_LIGHT - dark plates lighten one step on hover, the direction `list_item.*` uses.
    "checkbox.text": QColor("#dfdfdf"),
    "checkbox.text.disabled": QColor("#7a7a7a"),
    "checkbox.border": QColor("#8a8a8a"),
    "checkbox.background.hover": QColor("#333333"),
    "checkbox.background.pressed": QColor("#3a3a3a"),
    #: The well a hosted picture sits in (`DeckTile`). Theme-independent ON PURPOSE: a dark artwork on a white well
    #: shows a sharp white wedge at its rounded corners (owner, 2026-12-05), so both looks state the same value - as a
    #: token, because the constant it replaces was a colour no table owned.
    "deck.plate": QColor("#161922"),
    #: The overlay scroll bar's handle, at rest and under the pointer. The values were literals inside
    #: `MinimalistScrollBar._update_colors` (alpha over whatever surface the bar floats on); a control colour with no
    #: token is the same defect as a plate with no token, just smaller.
    "scrollbar.handle": QColor(255, 255, 255, 60),
    "scrollbar.handle.hover": QColor(255, 255, 255, 90),
    #: A SELECTED row in a host table: its own surface, so a change for the queue cannot repaint an unrelated chip that
    #: happens to borrow the same token (measured 2026-12-09: the fps chip and the queue row shared one).
    "queue.row.selected": QColor("#343b47"),
    #: A chip on a card (the run card's fps): a step above the card, its own name for the same reason.
    "card.chip.background": QColor("#343b47"),
    "surface.background": QColor("#2b2b2b"),
    "surface.page": QColor("#1e1e1e"),
    "surface.list": QColor("#3c3c3c"),
    #: A plate SUNK into the page: a log console, a picture's own mat, anything that reads as recessed rather than
    #: raised. It is not `surface.page` (that is the ground) and not `surface.background` (a card on top of it).
    "surface.inset": QColor("#343b47"),
    #: The ground of a control plate laid OVER content that is not the page (see the light map): here it is the raised
    #: card colour, not the page - the page value would sink into a dark picture.
    "overlay.plate": QColor("#2b2b2b"),
    #: The ground a page COLUMN sits on - the nav rail and the working column beside it, as wide as the column and
    #: behind everything in it. It is its own surface, not a card and not a progress track: a host that wants its
    #: columns to read as one family states it once here, and both plates wear the same token.
    "surface.column": QColor("#2b2b2b"),
    #: The ground a NAVIGATION RAIL sits on: the strip of app-level destinations beside the working columns. Its own
    #: role, one step below `surface.column`, because a rail is not a workspace (measured 2026-12-09 against the
    #: original 2.4.2 look, where the rail is the page and the column is the lighter panel).
    "surface.rail": QColor("#2b2b2b"),
    "list_item.background.selected": QColor("#0078D4"),
    "list_item.icon.selected": QColor("#ffffff"),
    "button.default.background": QColor("#1E0096FF"),
    "button.default.background.hover": QColor("#3C0096FF"),
    "button.default.background.pressed": QColor("#3C0096FF"),
    "button.default.border": QColor("#26FFFFFF"),
    "button.default.bottom.edge": QColor("#1EFFFFFF"),
    "button.dialog.default.background": QColor("#3c3c3c"),
    "button.dialog.default.background.hover": QColor("#4a4a4a"),
    "button.dialog.default.background.pressed": QColor("#555555"),
    "button.dialog.default.background.disabled": QColor("#2e2e2e"),
    "button.dialog.default.border": QColor("#26FFFFFF"),
    "button.dialog.default.bottom.edge": QColor("#1EFFFFFF"),
    "button.primary.background": QColor("#180096FF"),
    "button.primary.background.hover": QColor("#300096FF"),
    "button.primary.background.pressed": QColor("#420096FF"),
    "button.primary.border": QColor("#660096FF"),
    "button.primary.bottom.edge": QColor("#400096FF"),
    "button.primary.text": QColor("#dfdfdf"),
    "input.border.thin": QColor("#3CFFFFFF"),
    #: See FLUENT_LIGHT - the field plate matches `surface.background`; the disabled line is dimmer than the idle one.
    "input.background": QColor("#2b2b2b"),
    "input.background.hover": QColor("#333333"),
    #: See FLUENT_LIGHT - the disabled plate sinks toward the surface instead of standing out of it.
    "input.background.disabled": QColor("#262626"),
    "input.border.thin.disabled": QColor("#24FFFFFF"),
    "input.border": QColor("#8a8a8a"),
    "input.text": QColor("#dfdfdf"),
    "input.text.disabled": QColor("#7a7a7a"),
    "input.placeholder": QColor("#9a9a9a"),
    "input.underline": QColor("#808080"),
    "input.underline.focused": QColor("#0096FF"),
    "input.underline.disabled": QColor("#4a4a4a"),
    "input.selection.background": QColor("#4D0096FF"),
    "flyout.background": QColor("#383838"),
    "flyout.border": QColor("#4a4a4a"),
    #: See FLUENT_LIGHT - the flyout body's own ink.
    "flyout.text": QColor("#dfdfdf"),
    #: See FLUENT_LIGHT - the card uses the dialog plate, the separator the shared separator colour.
    "menu.background": QColor("#2b2b2b"),
    #: See FLUENT_LIGHT - dark plates lighten one step on hover, the direction `list_item.*` takes.
    "menu.background.hover": QColor("#424242"),
    "menu.text": QColor("#dfdfdf"),
    "menu.text.disabled": QColor("#7a7a7a"),
    "menu.separator": QColor("#4f4f4f"),
    "list_item.background.normal": QColor("#383838"),
    "list_item.background.hover": QColor("#424242"),
    #: See FLUENT_LIGHT - the accent at ~12 % over `list_item.background.normal` (dark plates lighten, not dilute).
    "list_item.background.focused": QColor("#263844"),
    "list_item.text.normal": QColor("#f0f0f0"),
    "list_item.text.selected": QColor("#ffffff"),
    "list_item.text.disabled": QColor("#7a7a7a"),
    "list_item.text.rating": QColor("#9a9a9a"),
    "separator.color": QColor("#4f4f4f"),
    "shadow.color": QColor("#50000000"),
    #: See FLUENT_LIGHT - the data chip on the dark calendar plate.
    "calendar.background.data": QColor("#555555"),
    "dialog.background": QColor("#2b2b2b"),
    "dialog.text": QColor("#dfdfdf"),
    "dialog.border": QColor("#555"),
    "dialog.input.background": QColor("#3c3c3c"),
    "dialog.button.background": QColor("#3c3c3c"),
    "dialog.button.hover": QColor("#4f4f4f"),
    "dialog.button.ok.background": QColor("#0096FF"),
    #: See FLUENT_LIGHT - the label ink the text renderer borrowed from the dialog family.
    "label.text": QColor("#dfdfdf"),
    "label.text.muted": QColor("#9a9a9a"),
    "label.image.background": QColor("#2b2b2b"),
    "help.separator": QColor("#4f4f4f"),
    "help.code.background": QColor("#1AFFFFFF"),
    "help.nav.background": QColor("#313131"),
    "help.nav.border": QColor("#444"),
    "help.nav.hover": QColor("#484848"),
    "help.nav.selected": QColor("#0078D4"),
    "help.nav.selected.text": QColor("#ffffff"),
    "toast.background": QColor("#F0323232"),
    "toast.text": QColor("#ffffff"),
    "toast.border": QColor("#19FFFFFF"),
    "toast.progress.background": QColor("#40FFFFFF"),
    "toast.progress.fill": QColor("#0096FF"),
    "slider.track.background": QColor("#5a5a5a"),
    "progress.track.background": QColor("#3c3c3c"),
    #: See FLUENT_LIGHT - lighter variants so each state reads on the #3c3c3c trough.
    "progress.fill": QColor("#0096FF"),
    "progress.success": QColor("#6CCB5F"),
    "progress.error": QColor("#FF99A4"),
    #: See FLUENT_LIGHT - the bar's label ink.
    "progress.text": QColor("#dfdfdf"),
    "slider.track.unfilled": QColor("#9a9a9a"),
    #: See FLUENT_LIGHT - the disabled fill is the accent at ~45 % over the dark plate, the thumb plate a dim tray.
    "slider.track.filled": QColor("#0096FF"),
    "slider.track.hover": QColor("#1aa0ff"),
    "slider.track.disabled": QColor("#185b8a"),
    "slider.thumb.disabled": QColor("#3a3a3a"),
    "slider.thumb.outer": QColor("#454545"),
    "switch.track.off.border": QColor("#78FFFFFF"),
    "switch.knob.off": QColor("#B4B4B4"),
    "switch.knob.on": QColor("#ffffff"),
    "switch.knob.border": QColor("#5A000000"),
    "switch.text": QColor("#dfdfdf"),
    "switch.text.disabled": QColor("#7a7a7a"),
    "switch.track.hover": QColor("#4a4a4a"),
    "switch.track.disabled": QColor("#333333"),
    "tooltip.background": QColor("#3c3c3c"),
    "tooltip.text": QColor("#dfdfdf"),
    "tooltip.border": QColor("#555555"),
    "titlebar.background": QColor("#2b2b2b"),
    "titlebar.text": QColor("#dfdfdf"),
    "titlebar.menu.hover": QColor("#3a3a3a"),
    #: See FLUENT_LIGHT - softer than `titlebar.text`, still AA on the title-bar plate.
    "titlebar.menu.text": QColor("#c8c8c8"),
    "color_dialog.background": QColor("#2b2b2b"),
    "color_dialog.text": QColor("#e0e0e0"),
    "color_dialog.input.background": QColor("#3c3c3c"),
    "color_dialog.input.border": QColor("#555555"),
    "button.toggle.background.normal": QColor("#3c3c3c"),
    "button.toggle.background.hover": QColor("#4a4a4a"),
    "button.toggle.background.pressed": QColor("#353535"),
    "button.toggle.background.checked": QColor("#555555"),
    "button.toggle.background.checked.hover": QColor("#606060"),
    "button.toggle.background.disabled": QColor("#2b2b2b"),
}

__all__ = ["FLUENT_LIGHT", "FLUENT_DARK"]
