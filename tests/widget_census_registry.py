"""Public widget-class dispositions for the toolkit widget-count refactor.

Every QWidget-derived class exported by the toolkit's public surface must be
listed here with a family and a disposition. A new public widget class fails
``test_widget_classification_registry.py`` until it is classified and the
owning wave's structural tests cover it.

Dispositions:
- ``keep``      — audit-complete single painted leaf / compound-by-contract; no planned child-widget change
- ``wave:wN``   — owned by an open wave in plan-toolkit-widget-count-2026-12-15
- ``defer``     — audited and knowingly deferred (reason lives in the plan Appendix A)

The W1-W9 waves landed on 2026-12-15, so their entries now carry ``keep``.
"""

from __future__ import annotations

CLASSIFICATIONS: dict[str, dict[str, str]] = {
    # Core single-surface leaves (Button subclasses, painted atomic controls).
    "AdaptiveTabStrip": {"family": "tabs", "disposition": "keep"},
    "BaseDialog": {"family": "dialogs", "disposition": "keep"},
    "BaseFlyout": {"family": "flyouts", "disposition": "keep"},
    "Button": {"family": "core_leaves", "disposition": "keep"},
    "ButtonGroup": {"family": "core_leaves", "disposition": "keep"},
    "CalendarDayButton": {"family": "calendar", "disposition": "keep"},
    "CalendarWidget": {"family": "calendar", "disposition": "keep"},
    "CheckBox": {"family": "core_leaves", "disposition": "keep"},
    "ComboBox": {"family": "core_leaves", "disposition": "keep"},
    "ConsoleView": {"family": "text_canvases", "disposition": "keep"},
    "ContextMenu": {"family": "menus_overlays", "disposition": "defer"},
    "ControlRow": {"family": "rows", "disposition": "keep"},
    "CustomGroupWidget": {"family": "core_leaves", "disposition": "keep"},
    "CustomLineEdit": {"family": "core_leaves", "disposition": "keep"},
    "DeckTile": {"family": "deck", "disposition": "keep"},
    "DialogActionBar": {"family": "dialogs", "disposition": "keep"},
    "DoubleSpinBox": {"family": "step_inputs", "disposition": "keep"},
    "DragDropOverlay": {"family": "menus_overlays", "disposition": "keep"},
    "DropZoneLabel": {"family": "core_leaves", "disposition": "keep"},
    "EditableListItem": {"family": "rows", "disposition": "keep"},
    "IconActionFlyout": {"family": "flyouts", "disposition": "keep"},
    "IconListWidget": {"family": "lists_nav", "disposition": "keep"},
    "ImageLabel": {"family": "core_leaves", "disposition": "keep"},
    "IndexedToggleFlyout": {"family": "flyouts", "disposition": "keep"},
    "InstancesCounterButton": {"family": "core_leaves", "disposition": "keep"},
    "ListPanel": {"family": "lists_nav", "disposition": "keep"},
    "LoadingSpinner": {"family": "core_leaves", "disposition": "keep"},
    "LogConsoleWidget": {"family": "text_canvases", "disposition": "keep"},
    "MarkdownHelpDialog": {"family": "dialogs", "disposition": "keep"},
    "MarqueeBandWidget": {"family": "menus_overlays", "disposition": "keep"},
    "MenuStrip": {"family": "menus_overlays", "disposition": "keep"},
    "MessageDialog": {"family": "dialogs", "disposition": "keep"},
    "MinimalistScrollBar": {"family": "scroll_hosts", "disposition": "keep"},
    "NonPropagatingTextEdit": {"family": "scroll_hosts", "disposition": "keep"},
    "OverlayScrollArea": {"family": "scroll_hosts", "disposition": "keep"},
    "PreviewPanel": {"family": "preview", "disposition": "keep"},
    "ProcessConsoleWidget": {"family": "text_canvases", "disposition": "keep"},
    "ProgressBar": {"family": "core_leaves", "disposition": "keep"},
    "RadioButton": {"family": "core_leaves", "disposition": "keep"},
    "RichTextView": {"family": "text_canvases", "disposition": "keep"},
    "ScrollableComboBox": {"family": "core_leaves", "disposition": "keep"},
    "ScrollableDialogPage": {"family": "scroll_hosts", "disposition": "keep"},
    "SidebarDialogShell": {"family": "dialogs", "disposition": "keep"},
    "SimpleOptionsFlyout": {"family": "flyouts", "disposition": "keep"},
    "Slider": {"family": "core_leaves", "disposition": "keep"},
    "SpinBox": {"family": "step_inputs", "disposition": "keep"},
    "Splitter": {"family": "core_leaves", "disposition": "keep"},
    "SplitterHandle": {"family": "core_leaves", "disposition": "keep"},
    "Stepper": {"family": "step_inputs", "disposition": "keep"},
    "StripBand": {"family": "text_canvases", "disposition": "keep"},
    "SunburstChartWidget": {"family": "core_leaves", "disposition": "keep"},
    "SurfacePanel": {"family": "core_leaves", "disposition": "keep"},
    "SurfaceScrollArea": {"family": "scroll_hosts", "disposition": "keep"},
    "Switch": {"family": "core_leaves", "disposition": "keep"},
    "Text": {"family": "text_canvases", "disposition": "keep"},
    "TextCanvas": {"family": "text_canvases", "disposition": "keep"},
    "TextInputDialog": {"family": "dialogs", "disposition": "keep"},
    "TextListWidget": {"family": "text_canvases", "disposition": "keep"},
    "TextScrollArea": {"family": "scroll_hosts", "disposition": "keep"},
    "TileDeck": {"family": "deck", "disposition": "keep"},
    "TimeLineEdit": {"family": "step_inputs", "disposition": "keep"},
    "TimelineWidget": {"family": "text_canvases", "disposition": "keep"},
    "ToastNotification": {"family": "chrome", "disposition": "keep"},
    "ToastProgressBar": {"family": "chrome", "disposition": "keep"},
    "TopLevelInWindowOverlay": {"family": "menus_overlays", "disposition": "keep"},
    "TopTabBar": {"family": "tabs", "disposition": "keep"},
    "TopTabHost": {"family": "tabs", "disposition": "keep"},
    # Public classes exported from ui.dialogs / ui.windows / ui.inspector that
    # are not in widgets.__all__ (imported explicitly by the census test).
    "CustomTitleBar": {"family": "chrome", "disposition": "keep"},
    "WindowControlsCluster": {"family": "chrome", "disposition": "keep"},
    "InspectorWindow": {"family": "inspector", "disposition": "defer"},
    "InspectorOverlay": {"family": "inspector", "disposition": "defer"},
    "CodeSectionEditor": {"family": "inspector", "disposition": "defer"},
}

#: Module exports that add public widget classes beyond ``sli_ui_toolkit.widgets``.
EXTRA_EXPORTS: tuple[tuple[str, str], ...] = (
    ("CustomTitleBar", "sli_ui_toolkit.ui.windows.custom_title_bar"),
    ("WindowControlsCluster", "sli_ui_toolkit.ui.windows.custom_title_bar.window_controls"),
    ("InspectorWindow", "sli_ui_toolkit.ui.inspector.view"),
    ("InspectorOverlay", "sli_ui_toolkit.ui.inspector.overlay"),
    ("CodeSectionEditor", "sli_ui_toolkit.ui.inspector.code.editor"),
)
