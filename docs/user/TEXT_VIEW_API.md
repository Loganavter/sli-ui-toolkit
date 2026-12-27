# `TextView` is removed — this page is a tombstone, not an API

**There is no `TextView` class to import and no `TextView` method to call.** It was deleted in
text-unification wave C (CHANGELOG `## 4.0.0` / `### Removed`). Use **`Text`**
(`mode="rich"` or `mode="code"`, [LABELS_API.md](LABELS_API.md)) for the text surface and
**`TextScrollArea`** (`sli_ui_toolkit.ui.widgets.composite`) for the scroll host. The rest of this
page is only a migration map from the deleted class.

## What replaced it

`TextView` fused two things. Both halves exist, separately:

| Old | Now |
|---|---|
| the painted buffer (`TextCanvas`) | `Text(..., mode="code")` (editable) / `mode="rich"` — [LABELS_API.md](LABELS_API.md) |
| the scroll host (QScrollArea + toolkit scrollbar + rounded border overlay + optional raised well) | `TextScrollArea(source, mode="code")` from `sli_ui_toolkit.ui.widgets.composite` — class at `src/sli_ui_toolkit/ui/widgets/composite/text_scroll.py:49`; it composes one `Text` and forwards `text`/`plain_text`/`set_text`/`set_markdown`/`anchor_y`/`scroll_to_anchor`/`is_editing`/`set_editing`/`enter_edit_mode`/`exit_edit_mode`/`editor`/`canvas`/`set_line_number_start` (`src/sli_ui_toolkit/ui/widgets/composite/text_scroll.py:118-202`), re-emitting `changed`/`linkActivated`/`imageActivated` (`src/sli_ui_toolkit/ui/widgets/composite/text_scroll.py:58-62`) |

`Text.canvas()` returns the hosted engine surface (the same object `TextView.canvas()` returned)
(`src/sli_ui_toolkit/ui/widgets/text/text.py:610`) for
chrome a host owns around a code buffer: the line-number map, collapsed fold rows, y→line hit-testing
and event filters. Typography, selection and edit state stay on `Text`.

## Migration

```python
# before
view = TextView(code, line_number_start=1)
view.enter_edit_mode()

# after
view = TextScrollArea(code, mode="code", editable=True)
view.set_editing(True)          # enter_edit_mode()/exit_edit_mode() are kept as host spellings
```

- `TextView.set_document(md)` → `Text(md, mode="rich")` (or `Text.set_markdown(md)`; both use the one CommonMark+GFM parser with exact source-geometry copy-as-Markdown) — **the mode is fixed at construction**
  (there is no in-place document↔code switch any more: `src/sli_ui_toolkit/ui/widgets/text/text.py:270-276`,
  `src/sli_ui_toolkit/ui/widgets/text/text.py:563`).
- `TextView.is_document()` → `mode() == "rich"` (the host keeps `is_document()` as a forwarder —
  `src/sli_ui_toolkit/ui/widgets/composite/text_scroll.py:131`).
- `scroll_to_anchor()` returns **`int | None`** (the y a host scrolls to), not a marker widget
  (`src/sli_ui_toolkit/ui/widgets/composite/text_scroll.py:143`).
- Help pages: `HelpDocumentView(md)` → `Text(md, mode="rich")` + host-owned TOC list / image
  lightbox / search box (`Text` emits `linkActivated` and `imageActivated`).

## Where the docs live now

- [LABELS_API.md](LABELS_API.md) — `Text`, its modes, typography, selection, edit state.
- [API_CATALOG.md](API_CATALOG.md) — the full public surface, including `TextScrollArea`.
- [../dev/TEXT_UNIFICATION.md](../dev/TEXT_UNIFICATION.md) — the plan and the decided divergences.
- `CHANGELOG.md` (`### Removed`) — the exact deletion record and the per-test ledger.

This stub exists so links from older notes and host documentation land on the migration instead of a
404. Do not re-add a compatibility package: `tests/test_text_engine_motion.py:32-36` has an import gate that
fails if `composite/text_view` or `composite/help_document` ever comes back.
