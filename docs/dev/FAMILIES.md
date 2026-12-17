# Widget-family inspection catalog

Every widget family inspected by `sli_ui_toolkit.ui.inspector` is listed
here. Families self-describe via a co-located `inspect_spec` class attribute
(`src/sli_ui_toolkit/ui/inspector/spec.py:64`); config auto-derives from the
`__init__` signature (`src/sli_ui_toolkit/ui/inspector/spec.py:132-152`,
`from_init_kwargs` at `src/sli_ui_toolkit/ui/inspector/extract.py:111`), state is
curated, token families are static hints overridden by live capture.

| Family | Widget class(es) | File | Extras |
|---|---|---|---|
| Button | `Button` (+ all subclasses) | `ui/widgets/buttons/button.py:120` | regions, layers |
| Label | `Label` | `ui/widgets/atomic/text_labels.py:79` | |
| DropZoneLabel | `DropZoneLabel` | `ui/widgets/atomic/drop_zone_label.py:55` | |
| Switch | `Switch` | `ui/widgets/atomic/switch.py:24` | |
| Slider | `Slider` (incl. `ValueSlider` subclasses) | `ui/widgets/atomic/slider.py:27` | |
| SpinBox | `SpinBox` | `ui/widgets/atomic/spinbox.py:19` | |
| DoubleSpinBox | `DoubleSpinBox` | `ui/widgets/atomic/spinbox.py:292` | |
| CustomLineEdit | `CustomLineEdit` (incl. `TimeLineEdit`) | `ui/widgets/atomic/custom_line_edit.py:93` | |
| CheckBox | `CheckBox` | `ui/widgets/atomic/checkbox.py:217` | |
| RadioButton | `RadioButton` | `ui/widgets/atomic/radio.py:146` | |
| ComboBox | `ComboBox` | `ui/widgets/comboboxes/combo_box.py:44` | |
| ScrollableComboBox | `ScrollableComboBox` | `ui/widgets/comboboxes/scrollable_combobox.py:75` | |
| IconListWidget | `IconListWidget` (sidebar nav) | `ui/widgets/composite/sidebar_nav_list/widget.py:66` | |
| ListPanel | `ListPanel` | `ui/widgets/composite/list_panel/widget.py:59` | |
| AdaptiveTabStrip | `AdaptiveTabStrip` | `ui/widgets/composite/adaptive_tab_strip/widget.py:31` | |
| BaseFlyout | `BaseFlyout` | `ui/widgets/composite/base_flyout/widget.py:57` | |
| SimpleOptionsFlyout | `SimpleOptionsFlyout` | `ui/widgets/composite/simple_options_flyout/widget.py:50` | |
| IconActionFlyout | `IconActionFlyout` | `ui/widgets/composite/icon_action_flyout.py:27` | |
| IndexedToggleFlyout | `IndexedToggleFlyout` | `ui/widgets/composite/indexed_toggle_flyout.py:19` | |
| TimelineWidget | `TimelineWidget` | `ui/widgets/composite/timeline_widget/widget.py:35` | |
| LoadingSpinner | `LoadingSpinner` | `ui/widgets/atomic/loading_spinner.py:15` | |
| CustomGroupWidget | `CustomGroupWidget` | `ui/widgets/atomic/custom_group_widget.py:65` | |
| ToastNotification | `ToastNotification` | `ui/widgets/composite/toast/notification.py:40` | |

App-side families (registered by the host app the same way): RatingListItem,
ScrollValueButton, UnifiedListPicker, GlassHUD, InfoHUD, ZoomIndicator,
SettingsDialog.

## Adding a widget family

1. Give the class an `inspect_spec` attribute in its own file:
   `from sli_ui_toolkit.devtools import InspectSpec, SpecField`
   then `inspect_spec = InspectSpec(family=..., state=(SpecField(...), ...),
   token_family=(...), regions=..., layers=..., docs=...)`. Config is auto-derived —
   declare `config` only when the constructor leaks internals. Auto-derivation
   walks the MRO for the nearest `__init__` that declares named kwargs, so a
   thin subclass forwarding `*args, **kwargs` still shows its base
   constructor's parameters (`src/sli_ui_toolkit/ui/inspector/extract.py`).
   (Host code can import the same names from `sli_ui_toolkit.devtools`; the
   internal `sli_ui_toolkit.ui.inspector.*` paths stay reachable for toolkit
   internals.)
2. Host-owned families that cannot carry an `inspect_spec` register through
   `register_family(family, match, extract, *, priority=0)` (`priority > 0`
   inserts at the front and overrides toolkit defaults) and can build rows with
   `from_getters(widget, pairs)` / `from_qt_props(widget)`; `registered_families()`
   lists the registry order. All are exported from `sli_ui_toolkit.devtools`.
3. `docs=` points at the family's docs file (repo-relative, e.g.
   `docs/user/BUTTON_API.md`). The inspector renders it in the read-only
   **Docs** section (markdown document view, `src/sli_ui_toolkit/ui/inspector/rendering.py:239`)
   and shows a `docs` row in the Object section (`rendering.py:265`); the Code
   section's top row gets a Docs button that switches to it
   (`src/sli_ui_toolkit/ui/inspector/code/factory.py:174`). Host apps can read
   the reference back via `sli_ui_toolkit.devtools.docs_for(widget)`
   (`spec.py:183`) (or `WidgetInspection.docs`,
   `src/sli_ui_toolkit/ui/inspector/contract.py`) to build their own help
   entries.
4. Add a row to the table above.
5. Subclasses inherit via the MRO; widgets without a spec fall back to the
   duck-typed registry and then the generic QWidget inspection.
