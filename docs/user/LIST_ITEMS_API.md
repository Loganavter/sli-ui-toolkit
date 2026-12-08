# List Items API

`sli_ui_toolkit.ui.widgets.list_items` — row widgets meant to be dropped into
a host-owned list/flyout, not a generic list container itself.

| Widget | Description |
|--------|-------------|
| `EditableListItem` | Row with inline-editable text, an optional checkbox, and a delete button (`src/sli_ui_toolkit/ui/widgets/list_items/editable_list_item.py:20`). |

It imports from `sli_ui_toolkit.widgets` (`src/sli_ui_toolkit/widgets.py:176`).

`EditableListItem` is a plain `QWidget`, not a `Button` subclass: its layout
holds a `CustomLineEdit`, a `CheckBox` and a trailing delete `Button`
(`src/sli_ui_toolkit/ui/widgets/list_items/editable_list_item.py:20,34-63`).
It has no rating hooks or rating-persistence API — `get_rating`,
`increment_rating`, `decrement_rating` and `create_rating_gesture` do not exist
on this class. The drag-indicator callbacks
`on_update_drop_indicator` / `on_clear_drop_indicator` belong to `ListPanel`'s
row factory (`src/sli_ui_toolkit/ui/widgets/composite/list_panel/rows.py:40-41`),
not to `EditableListItem`:

```python
from sli_ui_toolkit.widgets import EditableListItem

row = EditableListItem("Preset A", placeholder="Unnamed preset")
```

`EditableListItem(text="", *, enabled=True, placeholder="", checkbox_tooltip="", delete_icon="delete", delete_tooltip="", parent=None)`
(`src/sli_ui_toolkit/ui/widgets/list_items/editable_list_item.py:22-32`) pairs a
leading checkbox, an inline-editable `CustomLineEdit`, and a
trailing delete `Button` (28×28, `variant="surface"`)
(`src/sli_ui_toolkit/ui/widgets/list_items/editable_list_item.py:39-63`). It has
one signal — `delete_clicked` (`src/sli_ui_toolkit/ui/widgets/list_items/editable_list_item.py:21`) — plus plain getters for the other two rows' state:

```python
from sli_ui_toolkit.widgets import EditableListItem

item = EditableListItem("Preset A", placeholder="Unnamed preset", delete_tooltip="Remove")
item.delete_clicked.connect(lambda: remove_preset(item))

item.get_text()             # stripped text from the line edit
item.is_enabled_checked()   # checkbox state
item.get_value_data()       # {"value": ..., "enabled": ...} convenience dict
```

The line edit (`item.input_field`) and checkbox (`item.checkbox`) are plain
public attributes — connect to their own signals directly (e.g.
`item.input_field.textChanged`) if you need live updates instead of reading
`get_text()` on demand.

See also [API_CATALOG.md](API_CATALOG.md) for the full widget index.
