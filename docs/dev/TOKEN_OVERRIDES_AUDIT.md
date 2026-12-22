# Token Overrides Audit — Widget Painter Inventory

Audit date: 2026-12-22. Scope: `src/sli_ui_toolkit/ui/` painters under the branch
`agent/toolkit-token-override-audit-2026-12-22/work`.

The rule under audit: a widget that paints theme tokens adopts
`TokenOverrideMixin` and resolves every painted colour through `resolve_token`
(or `resolve_optional_token` where the paint branches on an absent optional
token). Results: `adopted-correct` (already compliant),
`adopted-but-direct-read` (had the mixin but a painter read the palette
directly), `painter-missing-mixin` (painted from theme tokens without the
override map), or `helper-no-widget` (a helper with no widget context, or a
non-painting composition helper).

| File / class | Status | Evidence |
|---|---|---|
| `widgets/atomic/switch.py` — `Switch` | adopted-correct | `resolve_token` throughout; `_on_token_overrides_changed` not needed (live paint). |
| `widgets/atomic/slider.py` — `Slider` | adopted-correct | `resolve_token` throughout. |
| `widgets/atomic/custom_line_edit.py` — `CustomLineEdit` | adopted-correct | override checked before optional probes; paint reads `resolve_token` / `_token_override`. |
| `widgets/atomic/progress_bar.py` — `ProgressBar` | adopted-but-direct-read | fixed: `_colour` optional/fallback via `resolve_optional_token` / `resolve_token` (was direct `get_color` fallback). |
| `widgets/atomic/checkbox.py` — `CheckBox`, `_CheckIndicatorLayer` | adopted-correct | `CheckBox(Button)` carries the mixin; indicator layers use `resolve_token` and instance override probes. |
| `widgets/atomic/radio.py` — `RadioButton`, `_RadioIndicatorLayer` | adopted-correct | `RadioButton(Button)` carries the mixin; layer uses `resolve_token`. |
| `widgets/atomic/_step_buttons.py` — `StepButton`, `StepButtonsMixin` | adopted-correct | inherits/combines with mixin-bearing controls; paints via `resolve_token`. |
| `widgets/atomic/spinbox.py`, `time_line_edit.py`, `stepper.py` | adopted-correct | inherit `CustomLineEdit` mixin. |
| `widgets/atomic/custom_group_widget.py` — `CustomGroupWidget`, `ButtonGroup` | painter-missing-mixin | fixed: adopted mixin and routed border, surface and text reads through `resolve_token`. |
| `widgets/atomic/image_label.py` — `ImageLabel` | painter-missing-mixin | fixed: adopted mixin; background token via `resolve_token`. |
| `widgets/atomic/loading_spinner.py` — `LoadingSpinner` | painter-missing-mixin | fixed: adopted mixin; `accent` via `resolve_token`. |
| `widgets/atomic/surface_panel.py` — `SurfacePanel` | painter-missing-mixin | fixed: adopted mixin; optional token via `resolve_optional_token`. |
| `widgets/atomic/text_labels.py` — `Label` | painter-missing-mixin | fixed: adopted mixin; token then `WindowText` fallback through optional resolver; `_on_token_overrides_changed` re-applies style. |
| `widgets/atomic/drop_zone_label.py` — `DropZoneLabel` | painter-missing-mixin | fixed: inherits `Label` mixin; border/background via `resolve_token` / optional resolver, focus ring inherited. |
| `widgets/atomic/tooltips.py` — `_TooltipBubble` | painter-missing-mixin | fixed: adopted mixin; `surface.background` and `tooltip.border` via `resolve_token`. `PathTooltip` is a QObject manager. |
| `widgets/atomic/focus_ring.py` — `paint_focus_ring` | adopted-but-direct-read | fixed: widget-aware optional `focus.ring`, fallback `resolve_token(widget, "accent")`. |
| `widgets/atomic/minimalist_scrollbar.py` — `MinimalistScrollBar`, `SurfaceScrollArea` | painter-missing-mixin | fixed: `MinimalistScrollBar` adopted the mixin in #234 (`resolve_token` for idle/hover handle and drag accent); `SurfaceScrollArea` adopted it in the audit follow-up (`surface_token` resolved through `resolve_token`, hook re-applies the stylesheet and edge fade). Both are now inside `painter-token-resolve`. |
| `widgets/buttons/button.py` — `Button` family | adopted-correct | `Button(QWidget, ..., TokenOverrideMixin, ...)`; layers/content use `resolve_token`. |
| `widgets/buttons/layers/*.py` | adopted-but-direct-read | fixed: background/divider fallback and proxy path; button painters now pass a `WidgetTokenTheme` proxy so variant resolvers (`top_tab`, `sidebar_nav`) also see per-instance overrides. |
| `widgets/buttons/variants.py` — `default_resolve_bg`, `_ghost_resolve` | helper-no-widget | variant table/resolvers take `(states, ThemeManager)` with no widget; the painter hands them a `WidgetTokenTheme(widget)` proxy in `BackgroundLayer._resolve`. Gate/test exempt as table helper. |
| `widgets/buttons/content.py` — content painters | adopted-correct | receive `ctx.widget`; use `resolve_token`. |
| `widgets/comboboxes/*` — `ComboBox`, `ScrollableComboBox`, `_layers`, `_overlay` | adopted-but-direct-read | inherited `Button` mixin; fixed disabled text options in `_layers.py`/`scrollable_combobox.py` via `resolve_optional_token`. |
| `widgets/composite/control_row.py` — `ControlRow` | adopted-but-direct-read | had `resolve_token` paint read but no mixin; fixed: adopted mixin. |
| `widgets/composite/menustrip/widget.py` — `MenuStrip` | adopted-but-direct-read | had `resolve_token` paint read but no mixin; fixed: adopted mixin and widget-aware focus ring. |
| `widgets/composite/base_flyout/style.py`, `widget.py` — `_FlyoutStyleApi`, `BaseFlyout` | painter-missing-mixin | fixed: adopted mixin on `BaseFlyout`; panel fill/border and focus ring via `resolve_token`. `builder.py` labels are child `Text` widgets carrying their own mixin. |
| `widgets/composite/context_menu/rows.py` — `SeparatorRow`, `SectionTitleRow`, `_RowBgLayer`, `_CurrentIndicatorLayer`, `_RowContentLayer` | painter-missing-mixin / adopted-but-direct-read | fixed: rows adopted mixin; layers route through `resolve_token(ctx.widget, ...)`. |
| `widgets/composite/simple_options_flyout/row.py` — `_RowBackgroundLayer`, `_CurrentIndicatorLayer`, `_SimpleRow` | adopted-but-direct-read | `_SimpleRow(Button)` already has mixin; fixed layer background/accent reads through `resolve_token(widget, ...)`. |
| `widgets/composite/splitter.py` — `Splitter`, `SplitterHandle` | painter-missing-mixin | fixed: both adopted mixin; handle resolves own/owner override and refreshes cached colours on override change. |
| `widgets/composite/list_panel/widget.py`, `style.py`, `drag_drop.py` — `ListPanel`, `_PanelSurfaceFilter`, `_DropIndicator` | painter-missing-mixin | fixed: panel + indicator adopted mixin; surface filter, marquee accent and drop indicator resolve through panel/indicator overrides; hook refreshes caches. |
| `widgets/composite/sidebar_nav_list/widget.py`, `icons.py` | painter-missing-mixin / adopted-but-direct-read | fixed: `IconListWidget` adopted mixin, surface cache refreshed, overrides propagated to row buttons; icon tint resolves against the row button. |
| `widgets/composite/sidebar_nav_list/rows.py` — `_sidebar_nav_resolve` | helper-no-widget | registered variant resolver has no widget parameter; the painter passes `WidgetTokenTheme` proxy, so row button overrides reach it. |
| `widgets/composite/text_list_widget.py` — `TextListWidget` | adopted-but-direct-read | inherits `SurfacePanel` mixin; fixed fill/row tokens via `resolve_token`/optional resolver and repaint hook for `_Rows`. |
| `widgets/composite/console_view.py` — `ConsoleView` | painter-missing-mixin | fixed: adopted mixin; surface, border, text and selection wash resolve through self; hook rebuilds layout cache. |
| `widgets/composite/process_console_widget.py` — `ProcessConsoleWidget` | painter-missing-mixin | fixed: adopted mixin; cached styles resolve through self; hook refreshes. |
| `widgets/composite/log_console_widget.py` — `LogConsoleWidget` | painter-missing-mixin | fixed: adopted mixin; cached entry ink resolves through self; hook refreshes/rebuilds. |
| `widgets/composite/calendar_widget/widget.py` — `CalendarWidget` | painter-missing-mixin | fixed: adopted mixin; palette resolve uses optional override-aware resolver; hook refreshes palette; focus ring widget-aware. |
| `widgets/composite/calendar_widget/day_button.py` — `CalendarDayButton` | adopted-but-direct-read | fixed accent read through `resolve_token`; inherits Button hook. |
| `widgets/composite/toast/progress_bar.py` — `ToastProgressBar` | painter-missing-mixin | fixed: adopted mixin; track/fill via optional resolver, accent/text fallbacks via `resolve_token`. |
| `widgets/composite/toast/notification.py` — `ToastNotification` | painter-missing-mixin | fixed: adopted mixin; surface/border via `resolve_token`. |
| `widgets/composite/dialog_shell.py` — `_DialogHairline`, `ScrollableDialogPage`, `_SurfaceWidget`, `SidebarDialogShell` | painter-missing-mixin | fixed: adopted mixin on paintable surfaces and shell; shell propagates overrides to content/sidebar/footer/splitter; hairline/surface hooks refresh caches. |
| `widgets/composite/markdown_help_dialog.py` — `MarkdownHelpDialog` | painter-missing-mixin | fixed: adopted mixin; dialog surface via `resolve_token`; shell content/sidebar follow `surface.background` override. |
| `widgets/composite/top_tab_bar/bar.py`, `chrome.py`, `tab_button.py`, `pane.py`, `host.py` | painter-missing-mixin / adopted-but-direct-read | fixed: `TopTabBar`, `TopTabPane`, `TopTabHost` adopted mixin; painter and content/layer reads routed through `resolve_token`/optional resolver; host propagates overrides to bar/panes. `variant.py` is the widget-less registered resolver and sees overrides through the button background proxy. |
| `widgets/composite/adaptive_tab_strip/tab_bar.py`, `widget.py` | painter-missing-mixin | fixed: `_AdaptiveTabBar` and facade `AdaptiveTabStrip` adopted mixin; palette/ring reads via optional/required resolver; facade propagates to bar/add button. |
| `widgets/composite/deck/deck.py` — `DeckTile` | painter-missing-mixin | fixed: adopted mixin; surface/ink/plates via optional resolver. `TileDeck` is geometry/composition and delegates to tiles. |
| `widgets/composite/sunburst_chart/chart_widget.py` — `SunburstChartWidget` | painter-missing-mixin | fixed: adopted mixin; background/theme/gap/center text resolve through self; hook syncs scene colours. `segment_item.py` receives colours. |
| `widgets/composite/timeline_widget/theme.py`, `widget.py`, `primitives.py`, `render.py` | painter-missing-mixin / adopted-but-direct-read | fixed: `TimelineWidget` adopted mixin; timeline helpers accept widget context and resolve optional/required tokens through it; alpha helpers widget-aware. |
| `widgets/composite/text_scroll.py` — `TextScrollArea`, `_FrameOverlay` | painter-missing-mixin | fixed: adopted mixin on scroll host; frame border resolves optional `separator.color`; hook repaints overlay. |
| `widgets/text/text.py` — `Text` | painter-missing-mixin | fixed: adopted mixin; plain colour/token/panel resolve through self; engine receives widget token proxy; hook relayouts rich engine. |
| `widgets/text/engine/canvas.py`, `canvas_paint.py`, `document_canvas.py` | painter-missing-mixin | fixed: `HelpDocumentBodyCore` adopted mixin; `TextCanvasCore` takes a token widget and resolves document/code paint through `WidgetTokenTheme` (avoids shared override cross-talk). |
| `widgets/text/engine/layout/paint.py`, `text_layout.py`, `highlight.py` | helper-no-widget | pure engine helpers take a `ThemeManager`-shaped object; they now receive `WidgetTokenTheme(widget)` from the owning canvas, preserving widget-less callers/tests. |
| `widgets/helpers/edge_fade.py` | adopted-but-direct-read | fixed: token colour helper takes widget context; surface ancestry resolves each candidate widget's overrides. |
| `widgets/helpers/underline_painter.py` | adopted-but-direct-read | fixed: derives widget from the painter device and resolves the underline/fallback through it. |
| `widgets/helpers/token_overrides.py` | resolver implementation | added `resolve_optional_token` and `WidgetTokenTheme`; resolver itself has no widget to override. |
| `widgets/overlays/drag_drop_overlay.py` — `DragDropOverlay` | painter-missing-mixin | fixed: adopted mixin; accent and `HighlightedText` via resolver. `ChoiceOverlay` composes `Button` children and paints no token itself. |
| `dialogs/dialog_helpers.py` — `BaseDialog` | painter-missing-mixin | fixed: adopted mixin; cached surface via `resolve_token`; warning hook refreshes and repaints. |
| `dialogs/message_dialog.py` — `MessageDialog` | painter-missing-mixin | fixed: inherits `BaseDialog` mixin; `dialog.background` resolved through self. |
| `dialogs/text_input_dialog.py` — `TextInputDialog` | painter-missing-mixin | fixed: inherits `BaseDialog` mixin; `dialog.background` resolved through self. |
| `dialogs/action_bar.py` — `DialogActionBar` | helper-no-widget (composition) | no paintEvent and no painted token; seeds the primary `Button` background from optional `progress.error` at construction. Button owns its own override map. |
| `windows/custom_title_bar/widget.py`, `appearance.py`, `zones.py` | painter-missing-mixin / adopted-but-direct-read | fixed: `CustomTitleBar` adopted mixin; `resolve_titlebar_color` accepts widget and resolves optional token/fallback through it; paint passes self. |
| `windows/rounded_body.py` — `resolve_window_bg_color`, `make_rounded_paint_event` | adopted-but-direct-read | fixed: `resolve_window_bg_color` uses `resolve_optional_token(window, bg_token)`; the paint-event color is an explicit host color from decoration setup. |
| `windows/window_controls.py`, `windows/custom_title_bar/window_controls.py` | helper-no-widget (composition) | compose `Button` children; no direct token paint. |
| `inspector/rendering.py`, `inspector/colors.py`, `inspector/tree.py`, `inspector/code/preview.py` | helper-no-widget / out of scope | developer inspector tooling, outside the widget/dialog/window painter scope edited by this task; left unchanged and reported. |

Known non-widget/helper reads kept: `ui/managers/theme_manager.py` (theme
store), `ui/inspector/*` (developer tooling), and the widget-less
`widgets/buttons/variants.py` table (painters pass a `WidgetTokenTheme` proxy).
Every painter family under `ui/` is covered by `painter-token-resolve`;
`test_the_audit_inventory_covers_every_get_color_site_under_ui` fails a new
`get_color` site that is neither gated nor listed as a documented helper.
