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
| Composites | CustomGroupBuilder, MenuStrip/ContextMenu, window-chrome and StripBand notes |
| Tabs & Layout | TopTabHost, TopTabBar, AdaptiveTabStrip, ControlRow, Splitter, SurfacePanel |
| Flyouts | IconActionFlyout, IndexedToggleFlyout, SimpleOptionsFlyout, BaseFlyout, ListPanel |
| Dialogs | MarkdownHelpDialog, SidebarDialogShell, MessageDialog, TextInputDialog |
| Feedback | LoadingSpinner, ProgressBar, OverlayScrollArea, tooltips, ToastManager |
| Charts | SunburstChartWidget with live segment data, TimelineWidget with synthetic snapshots |
| Console | LogConsoleWidget, ProcessConsoleWidget |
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
- **Self-documenting cards** with source links and short descriptions.
- **No external assets**: icons and the sample pixmap are generated in-process.

## Structure

```text
demo/
├── __main__.py          # python -m demo entry point
├── main.py              # QApplication, icon resolver, theme/palette setup
├── app.py               # MainWindow: header, sidebar, stacked pages, theme toggle
├── config.py            # Example light/dark palette dictionaries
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
           super().__init__(title="My Page", subtitle="...", source_file=__file__, parent=parent)
           self.add_card("A widget", Text("Hello", mode="plain"), "What it shows.")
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
