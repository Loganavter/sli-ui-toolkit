# Console, Logging & Notifications API

Widgets for showing live process output, app log messages, and transient
toast notifications.

## Console & Logging

| Widget | Description |
|--------|-------------|
| `LogConsoleWidget` / `LogConsoleEntry` | Read-only themed console for app log messages. |
| `ProcessConsoleWidget` | `QProcess`-driven console for live command output with stdin input. |

Both consoles cap their scrollback with a single `max_entries` constructor
kwarg (also settable at runtime via `set_max_entries`); there is no other
layout config (`src/sli_ui_toolkit/ui/widgets/composite/log_console_widget.py`,
`src/sli_ui_toolkit/ui/widgets/composite/process_console_widget.py`).

```python
from sli_ui_toolkit.widgets import LogConsoleWidget, ProcessConsoleWidget

console = LogConsoleWidget(max_entries=500)  # default: 1000; oldest entries drop first
console.append_message("Ready", level="status", color="#9E9E9E", bold=True)
console.set_max_entries(200)

process = ProcessConsoleWidget(max_entries=5000)  # default: 2000
process.start_shell()  # or start_process(program, args, workdir=..., env=...)
process.send_input("ls -la")
```

`LogConsoleWidget.append_message(text, *, level="info", color=None, bold=False, italic=False, metadata=None, markdown=False)`
accepts `level` in `{"info", "error", "status"}` (unknown values fall back to
`"info"`) (`src/sli_ui_toolkit/ui/widgets/composite/log_console_widget.py:81,153`),
`color` as a hex string or `QColor`, and free-form `metadata`.

### Opt-in inline Markdown (`markdown=True`)

Console lines render plain text by default (`markdown=False`), and that default
path is unchanged. A line opts into inline Markdown with `markdown=True` on
`ConsoleView.append` / `ConsoleView.append_lines`, on `ConsoleLine.markdown`,
on `LogConsoleEntry.markdown`, or on `LogConsoleWidget.append_message` (and the
`append_info` / `append_error` / `append_status` helpers).

Supported inline subset (the text engine's `parse_inline`): `**bold**`,
`*italic*`, `` `code` ``, and `[label](href)` plus bare/angle autolinks. The
markup delimiters are not painted; `ConsoleLine.text` / `LogConsoleEntry.text`
keep the source markup while layout, `visual_lines()`, selection and
`ConsoleView.text()` use the rendered plain text. Per-line `bold` / `italic`
and `color` still apply on top of / as the base of the span styles; link colour
and code tint come from the theme through `build_text_layout`.

Block Markdown is not supported on console lines: headings (`# `), lists,
tables, quotes, images and fences stay literal text (only inline spans inside
the line are parsed). Links are styled text only and are not clickable in this
wave; unterminated delimiters stay literal.

## Notifications

| Widget | Description |
|--------|-------------|
| `ToastManager` / `ToastNotification` / `ToastAction` / `ToastProgressBar` | In-window transient toasts. `show_toast(content, actions=...)` accepts strings, custom content widgets, `ToastAction` entries, action specs, or action widgets. Progress uses painted `ToastProgressBar` (accent fill, rounded track). |

`ToastManager(parent_window, image_label=None)` requires an in-window
parent (`src/sli_ui_toolkit/ui/widgets/composite/toast/manager.py:21-28`);
`image_label` (optional) anchors toast position and drives the
auto-computed max width: `max(260px, 42% of image_label's width)`, else
`max(260px, 35% of parent_window's width)`, else a `360px` fallback — there is
no width constructor parameter (`src/sli_ui_toolkit/ui/widgets/composite/toast/manager.py:129-138`).
`spacing` (default `10`) is a plain public attribute, not a constructor kwarg
(`src/sli_ui_toolkit/ui/widgets/composite/toast/manager.py:33`).

```python
from sli_ui_toolkit.widgets import ToastAction, ToastManager

toasts = ToastManager(main_window, image_label=canvas)
toasts.spacing = 12  # px gap between stacked toasts

toast_id = toasts.show_toast(
    "Export complete",
    duration=4000,                                          # ms; 0 disables auto-hide
    actions=[ToastAction("Undo", callback=undo_export, dismiss=True)],
    progress=None,                                           # 0-100 shows a ToastProgressBar instead
    success=True,
)
toasts.update_toast(toast_id, "90%", success=False, progress=90)
```

`actions` also accepts plain `dict`/`tuple` specs or a raw `QWidget`, not
only `ToastAction` instances.

Progress-only updates pass `content=None` (and omit `actions`): the toast
skips the text/geometry pass and only moves the progress bar
(`update_toast(toast_id, None, success=False, progress=75)`)
(`src/sli_ui_toolkit/ui/widgets/composite/toast/notification.py:209-219`). Omitting
`progress=` keeps the current bar; `progress=None` hides it
(`src/sli_ui_toolkit/ui/widgets/composite/toast/manager.py:95,87-96`). Updates never
resurrect a closed toast (`src/sli_ui_toolkit/ui/widgets/composite/toast/manager.py:97-104`),
and closing destroys the widget (`destroyed` pops the manager registry)
(`src/sli_ui_toolkit/ui/widgets/composite/toast/manager.py:73,119-127`). `duration=0`
disables auto-hide (`src/sli_ui_toolkit/ui/widgets/composite/toast/notification.py:420-423`).

See also [API_CATALOG.md](API_CATALOG.md) for the full widget index.
