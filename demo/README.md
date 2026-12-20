# SLI UI Toolkit Demo Application

A gallery of the toolkit's public widgets, built entirely on `sli_ui_toolkit`
primitives. Light and dark themes are both first-class.

## What's Included

`MainWindow` shows a sidebar (`IconListWidget`) and a stacked set of `GalleryPage`
pages. Every card carries a *View source* footer that opens the page module.

| Page | Highlights |
|------|------------|
| Home | Catalogue tiles linking each section |
| Buttons | Button variants/modes/badges, live playground, custom `Layer`/`ButtonCapability` recipe, `ButtonRow(html=...)`, `ButtonFamily` |
| Basic Inputs | CustomLineEdit, TimeLineEdit, SpinBox, DoubleSpinBox, Stepper, Slider, ComboBox (`fit_width=True`), Switch, CheckBox, RadioButton |
| ComboBoxes | ComboBox, ScrollableComboBox, SimpleOptionsFlyout |
| Labels & Text | `Text` in plain/rich/code modes, TextScrollArea, RichTextView, ImageLabel, DropZoneLabel |
| Lists & Items | IconListWidget, TextListWidget, EditableListItem |
| Composites | CustomGroupBuilder, MenuStrip/ContextMenu and window-chrome notes |
| Tabs & Layout | TopTabHost, TopTabBar, AdaptiveTabStrip, ControlRow, Splitter, SurfacePanel |
| Flyouts | IconActionFlyout, IndexedToggleFlyout, SimpleOptionsFlyout, BaseFlyout, ListPanel |
| Dialogs | MarkdownHelpDialog, SidebarDialogShell, MessageDialog, TextInputDialog |
| Feedback | LoadingSpinner, ProgressBar, OverlayScrollArea, tooltips, ToastManager |
| Charts | SunburstChartWidget with interactive segment data and readable labels |
| Console | LogConsoleWidget, ProcessConsoleWidget running a short bounded Python process |
| Misc | CalendarWidget, PreviewPanel |

## Running

From the repository root, with the package installed in editable mode:

```bash
python -m demo
```

`python -m demo.main` is equivalent. For a checkout without an editable install,
put the in-repo source first on the path:

```bash
PYTHONPATH=src python -m demo
```

## Features

- **Sidebar navigation** built from the page registry in `demo/pages/__init__.py`.
- **Theme toggle** in the header switches light/dark and relabels the button.
- **Language toggle (EN / RU)** in the header switches every existing page in
  place: titles, cards, descriptions, statuses and navigation all follow the
  toolkit's translation events. English lives in `demo/translations/en`, Russian
  in `demo/translations/ru`; no Cyrillic UI strings are hard-coded in Python.
- **Bounded process console**: the demo starts a short Python process, shows its
  stdout/stderr and stops it when the window closes — no interactive shell.
- **Self-documenting cards** with source links and short descriptions.
- **No external assets**: icons and the sample pixmap are generated in-process.

## Internationalization

`demo/main.py` calls `configure_demo_i18n()`, which points the toolkit at
`demo/translations`. `MainWindow` installs a subtree translator on itself:

```python
from sli_ui_toolkit.i18n import install_translator, tr

install_translator(window, lambda key, lang: tr(key, language=lang))
```

Declarative widgets then use keys instead of literals:

```python
from sli_ui_toolkit.widgets import Button, Text

Text(text="Switch to Dark", text_key="app.theme.to_dark")
Button(text="Save", text_key="buttons.menu.save")
```

Dynamic status labels use `translatable_text` / `translatable_callback` so an
existing label is updated on a language switch. The header buttons call
`emit_language_changed("en" | "ru")`; use that API rather than emitting the
signal directly. Add new keys to **both** JSON packs — a missing key paints the
key itself, which the gallery tests flag.

## Structure

```text
demo/
├── __main__.py          # python -m demo entry point
├── main.py              # QApplication, icon resolver, theme/palette setup
├── app.py               # MainWindow: header, sidebar, stacked pages, theme toggle
├── config.py            # Example light/dark palette dictionaries
├── i18n.py              # EN/RU pack bootstrap + language helpers
├── translations/        # strings.json packs: en/ and ru/
├── typography.py        # Explicit demo type scale
├── icon_resolver.py     # Glyph-based QIcon resolver (no bundled assets)
├── components/
│   ├── gallery_page.py  # Scrollable page host: header, sections, cards
│   ├── example_card.py  # Bordered card with title, description, source link
│   ├── playground_card.py  # Live Button control panel
│   └── color_swatch.py  # Round Button opening QColorDialog
└── pages/               # One module per gallery page
    ├── __init__.py      # build_pages() registry (display order)
    ├── home_page.py
    ├── buttons_page.py
    ├── inputs_page.py
    ├── comboboxes_page.py
    ├── labels_page.py
    ├── lists_page.py
    ├── composites_page.py
    ├── tabs_page.py
    ├── flyouts_page.py
    ├── dialogs_page.py
    ├── feedback_page.py
    ├── charts_page.py
    ├── console_page.py
    └── misc_page.py
```

## Adding a page

1. Create `demo/pages/my_page.py`. Subclass `GalleryPage` and add cards:

   ```python
   from PySide6.QtWidgets import QWidget
   from sli_ui_toolkit.widgets import Text
   from demo.components import GalleryPage

   class MyPage(GalleryPage):
       def __init__(self, parent: QWidget | None = None) -> None:
           super().__init__(
               title="My Page", subtitle="...", source_file=__file__, parent=parent,
               title_key="page.my.title", subtitle_key="page.my.subtitle",
           )
           self.add_card(
               "A widget", Text(text="Hello", text_key="page.my.hello", mode="plain"),
               "What it shows.", title_key="page.my.card", description_key="page.my.desc",
           )
           self.add_stretch()
   ```

2. Register it in `build_pages()` in `demo/pages/__init__.py` with
   `_add("My Page", MyPage)`. The sidebar entry and stack index follow from
   that registry; no separate navigation edit is needed.

`GalleryPage.add_section(title)` groups cards, `add_card(title, widget,
description=None, source_file=None)` adds a card, and `add_stretch()` closes the
column. Use public imports from `sli_ui_toolkit` / `sli_ui_toolkit.widgets`.

## Requirements

- Python 3.10+
- PySide6 >= 6.6
- sli-ui-toolkit (editable install or `PYTHONPATH=src`)
