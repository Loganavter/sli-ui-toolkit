# SLI UI Toolkit

[![release: 2026.12.20](https://img.shields.io/badge/release-2026.12.20-blue?style=flat-square)](CHANGELOG.md) [![License: MIT](https://img.shields.io/badge/license-MIT-blue?style=flat-square)](LICENSE) [![Python 3.10–3.13](https://img.shields.io/badge/python-3.10--3.13-3776ab?style=flat-square&logo=python&logoColor=white)](pyproject.toml) [![PySide6 6.6–6.12](https://img.shields.io/badge/PySide6-6.6--6.12-41cd52?style=flat-square&logo=qt&logoColor=white)](pyproject.toml)

Reusable PySide6 widgets and UI infrastructure for compact desktop tools.

SLI stands for **Shared Lightweight Interface**. Host-specific icons, translations,
resources and business logic stay outside the library; the toolkit owns the painted
controls, theming, layout vocabulary and desktop interaction rules shared by its hosts.

## What Is Included

The toolkit is deliberately **custom-painted** rather than QSS-skinned stock Qt widgets:

- **Unified `Button` system** — one composable `Button` with icons, text, toggle,
  long-press, auto-repeat, ripple, badges, menus and multi-region layouts
  (`ButtonRegion`, `ButtonFamily`, `ButtonGroup`, `ButtonRow`, `ButtonSpec`, splits,
  dividers, `VariantSpec`/`register_variant`, `OverlayPainterLayer`, custom layers).
- **Inputs and atomic controls** — `CustomLineEdit`, `ComboBox`, `ScrollableComboBox`,
  `CheckBox`, `RadioButton`, `Switch`, `Slider`, `SpinBox`, `DoubleSpinBox`, `Stepper`,
  `TimeLineEdit`, `ProgressBar`, `LoadingSpinner`, `SurfacePanel`, `SurfaceScrollArea`,
  `OverlayScrollArea`, `MinimalistScrollBar`, `ImageLabel`, `DropZoneLabel`.
- **Text and rich documents** — `Text` (`mode="plain"`, `mode="rich"`, `mode="code"`),
  `TextScrollArea`, `RichTextView`, the rich block model and markdown/HTML/help parsers,
  painted `ConsoleView`/`LogConsoleWidget`/`ProcessConsoleWidget`, and
  `MarkdownHelpDialog`.
- **Composite widgets** — `TopTabBar`/`TopTabHost`, `AdaptiveTabStrip`, `ControlRow`,
  flyouts (`BaseFlyout`, `SimpleOptionsFlyout`, `IconActionFlyout`,
  `IndexedToggleFlyout`), `ListPanel`, `SidebarDialogShell`, `ScrollableDialogPage`,
  `Splitter`, `IconListWidget`, `TextListWidget`, `CalendarWidget`,
  `SunburstChartWidget`, `TimelineWidget`, `StripBand`, `ToastManager`,
  `ContextMenu`/`MenuStrip`, `CustomTitleBar`/`WindowChrome`.
- **Overlays and helpers** — `TopLevelInWindowOverlay`, `DragDropOverlay`,
  `MarqueeState`, in-window popup/parent binding, virtual-list row pooling and
  geometry/paint helpers.
- **Devtools** — widget inspector extension API (`sli_ui_toolkit.devtools`) and host
  gates (`python -m sli_ui_toolkit.gates`) for checking a host tree's UI conventions.

The full, authoritative list lives in [docs/user/API_CATALOG.md](docs/user/API_CATALOG.md).

## Design Rules

- **Tokens, not stylesheets.** Colours and state values come from `ThemeManager`
  palettes and widget tokens (`checkbox.*`, `switch.*`, `menu.*`, `input.*`,
  `surface.*`, …). Light and dark themes are both first-class; avoid hard-coded colours
  in custom painters.
- **Scale and DPI are part of the contract.** `UiScale`/`UiFont` and the toolkit's DPR
  helpers resolve design pixels for the current interface factor and paint device; see
  [docs/dev/DPR_CONTRACT.md](docs/dev/DPR_CONTRACT.md).
- **Hosts own their product.** Icons, translations, resources, flyout placement and
  timing are injected through hooks rather than baked into widgets.
- **Painted controls own their state.** Hover, focus, pressed, disabled, checked and
  keyboard modality are painted and hit-tested by the control, not delegated to QSS or
  child widgets. See [docs/user/WHY_NOT_QML.md](docs/user/WHY_NOT_QML.md) and
  [docs/dev/DESIGN_LANGUAGE.md](docs/dev/DESIGN_LANGUAGE.md).

## Install

For use as a dependency (current release `2026.12.20`):

```bash
python -m pip install sli-ui-toolkit==2026.12.20
```

For development from this repository:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
python -m pip install -e ".[dev]"
```

Compatibility for the current release: Python `>=3.10`,
`PySide6-Essentials>=6.6,!=6.12.0,<6.13`, `markdown>=3.4`. The toolkit imports only
`QtCore`/`QtGui`/`QtWidgets`, so the Essentials wheel is sufficient; PySide6 6.12.0 is
excluded because of a core-dump regression (6.12.1 is covered by CI).

### Platform support

- **Linux** — CI-covered (`ubuntu-latest`, Python 3.10–3.13, offscreen Qt) and verified live on Linux desktops.
- **Windows 10/11** — CI-covered (`windows-latest`) and verified live on Windows hosts; Windows-specific raster/DirectWrite baselines were measured on Windows 11 with PySide6 6.8/6.11.
- **macOS** — no CI job and no current test evidence. Pure PySide6 widgets are expected to work, but treat macOS as untested/community-supported and report platform-specific issues.

## Versioning

sli-ui-toolkit uses **CalVer** `YYYY.MM.DD` (PEP 440). The version names the release
date, not a SemVer compatibility promise: releases routinely include API and behaviour
changes. Pin an exact version in host projects (`sli-ui-toolkit==2026.12.20`), read the
GitHub release notes for upgrade steps, and use [CHANGELOG.md](CHANGELOG.md) for the
complete itemised history.

## Run The Demo

From the repository root:

```bash
python -m demo
```

The demo opens a window with pages for buttons, inputs, lists, dialogs, flyouts,
charts, feedback and miscellaneous primitives. On a headless machine:

```bash
QT_QPA_PLATFORM=offscreen python -m demo
```

## Screenshots

| Light | Dark |
| --- | --- |
| ![Gallery home — light](docs/images/demo/home-light.png) | ![Gallery home — dark](docs/images/demo/home-dark.png) |
| ![Charts — light](docs/images/demo/charts-light.png) | ![Console — light](docs/images/demo/console-light.png) |
| ![Labels & Text — light](docs/images/demo/labels-light.png) | ![Home — Russian](docs/images/demo/home-ru.png) |

## Run Tests

```bash
pytest tests/                       # full suite (serial)
tests/run_suite_shards.sh 4         # full suite in parallel file shards
pytest tests/test_button_focus_layer.py -q  # focused slice while editing
```

The suite uses `pytest-qt` and defaults to offscreen Qt through `tests/conftest.py`.
The CI matrix runs Python 3.10–3.13 with `mypy src/sli_ui_toolkit`, the full test
suite, `python -m build` and `twine check`. Run tests with
`PYTHONDONTWRITEBYTECODE=1 -p no:cacheprovider` from agent cells to keep the
tree clean.

## Basic Use

Most application code should import from `sli_ui_toolkit.widgets`.

```python
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.widgets import Button, ComboBox, Text

app = QApplication([])

theme = ThemeManager.get_instance()
theme.set_theme("light", app)

window = QWidget()
layout = QVBoxLayout(window)

heading = Text("Render settings", mode="plain")
save = Button("save", text="Save", variant="surface")
mode = ComboBox()
mode.addItems(["Fast", "Balanced", "Quality"])

layout.addWidget(heading)
layout.addWidget(save)
layout.addWidget(mode)
window.show()

app.exec()
```

## App Configuration Hooks

Hosts can inject app-specific behaviour at startup:

- `configure_icon_resolver(...)` — supplies icon lookup for app icon enums, names or resources.
- `configure_toolkit(...)` — supplies overlay placement, flyout timing and drag/drop defaults.
- `ThemeManager.get_instance().register_palettes(...)` / `.set_theme(...)` — registers colour tokens and picks the active light/dark theme.
- `configure_i18n(...)` — supplies translation roots and language handling.
- `setup_logging(...)` / `setup_simple_logging(...)` — routes toolkit log records into the host logger/handlers.
- `install_application_tooltips(app)` — installs the themed hover-tooltip behaviour app-wide; offset and edge flipping are configurable with `set_tooltip_offset(x, y)` or `SLI_TOOLTIP_OFFSET="x,y"`.
- `apply_frameless(...)` / `decorate_dialog(...)` / `WindowChrome` — optional custom title bar and frameless window chrome.

Minimal apps can use bundled toolkit icons, the built-in palette and English strings,
and skip all of these hooks. Larger hosts should configure them once during startup —
see [docs/user/CONFIGURATION.md](docs/user/CONFIGURATION.md) for the full startup
sequence, every parameter and what happens if a hook is skipped.

## Public Import Layers

- `sli_ui_toolkit` — bootstrap/configuration helpers, common primitives and window chrome.
- `sli_ui_toolkit.widgets` — main public widget catalog; prefer this for application UI.
- `sli_ui_toolkit.theme` — `ThemeManager` and `refresh_theme_subtree`.
- `sli_ui_toolkit.style` — `WidgetStyleTokens`, `read_widget_style`, `update_widget_style`.
- `sli_ui_toolkit.icons` — icon resolver configuration.
- `sli_ui_toolkit.i18n` — translation manager and helpers.
- `sli_ui_toolkit.managers` — navigation, flyout and timer helpers.
- `sli_ui_toolkit.services` — prewarm helpers (`prewarm_widget_window`, `prewarm_widget_window_once`).
- `sli_ui_toolkit.devtools` — inspector/audit helpers (lazily imported).
- `sli_ui_toolkit.gates` — host-tree UI convention gates.

Everything under `sli_ui_toolkit.ui...` is implementation detail first. Use it inside
toolkit internals, or only when no public export exists yet.

## Documentation

- [User docs](docs/user/README.md)
- [Configuration guide](docs/user/CONFIGURATION.md)
- [Full public API](docs/user/API_CATALOG.md)
- [Button API](docs/user/BUTTON_API.md)
- [Inputs & atomic controls](docs/user/INPUTS_API.md)
- [Labels & rich text](docs/user/LABELS_API.md)
- [Tabs](docs/user/TABS_API.md)
- [Dialogs & navigation](docs/user/DIALOGS_API.md)
- [Console, logging & notifications](docs/user/FEEDBACK_API.md)
- [Data visualization](docs/user/CHARTS_API.md)
- [Overlays](docs/user/OVERLAYS_API.md)
- [Window chrome](docs/user/WINDOW_CHROME_API.md)
- [Developer docs](docs/dev/README.md)
- [Architecture](docs/dev/ARCHITECTURE.md)
- [Design language](docs/dev/DESIGN_LANGUAGE.md)
- [DPR contract](docs/dev/DPR_CONTRACT.md)
- [Changelog](CHANGELOG.md)
- [Docs index](docs/README.md)

## Development

sli-ui-toolkit is developed with **AI assistance through the SLI framework**: work is tracked on a task board, implemented in isolated branches, and verified by local gates and CI before merge. The framework owns the knowledge plane, review protocol and evidence records around this repository.

## Development Notes

- Keep host-app behaviour outside the toolkit. Pass behaviour through callbacks,
  signals, configuration hooks or plain data objects.
- Resolve colours and sizes through `ThemeManager`, widget properties or documented
  tokens.
- Update docs when changing public widget behaviour or public API.
- Run `pytest tests/`, `mypy src/sli_ui_toolkit`, `python -m build` and
  `python -m twine check dist/*` before tagging a release.
- Releases use the CalVer tag `vYYYY.MM.DD`; publish through
  `.github/workflows/publish.yml` after the GitHub release is published.

## Caveats

- `ComboBox` is custom-painted; it is not a full `QComboBox` drop-in replacement.
- The toolkit is designed around custom-painted controls, not QSS-skinned stock widgets.
- The rich `Text` engine covers the documented markdown/HTML subset, not full CSS/layout
  or a full `QLabel` rich-text engine; see [docs/user/LABELS_API.md](docs/user/LABELS_API.md).
- Light and dark themes are both first-class. Avoid hard-coded colours in custom
  widgets; use theme tokens.

## License

MIT — see [LICENSE](LICENSE) for details.
