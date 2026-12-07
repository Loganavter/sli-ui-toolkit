# Button region architecture

`Button` uses one region schema at runtime and in declarative specs.

## Single schema

| Layer | Role |
|-------|------|
| `ButtonRegion` (`regions.py:24`) | Sole config shape (37 fields, `regions.py:24-79`). Used by `Button(regions=[...])`, `update_region()` (`button.py:975`), `RegionHandle` (`button.py:939`), and `ButtonController.regions` (`controller.py:31`). |
| `ButtonSpec.regions` (`specs.py:104`) | `tuple[ButtonRegion, ...]`. `from_regions()` / `to_regions()` (`specs.py:114,137`) are passthroughs. |
| `DrawContext.region_*` (`context.py:58-75`) | Paint-time projection filled in `Button.iter_regions()` (`button.py:1184` → `painter.py:80`, `ctx.scoped_to(...)` at `painter.py:94`) from each `ButtonRegion`. |

Behaviors (`ClickBehavior`, `ToggleBehavior`, `LongPressBehavior`) are computed on
demand by `region_behaviors(region)` (`specs.py:84`) / `ButtonController.behaviors(...)`
(`controller.py:201`) from the region's own fields (`toggle`, `long_press`,
`long_press_ms`, `action` / `action_data` / `action_callback`, `regions.py:35-42`).
There is no separately stored behavior spec that can drift from the region,
and no `menu` field on `ButtonRegion`.

`action` / `action_data` / `action_callback` on `ButtonRegion` (`regions.py:40-42`) drive
`Button.actionTriggered` (`button.py:301`, emitted at `button.py:1354`) for both
`regions=` and `spec=` / `from_spec(...)` (`button.py:802`) construction.

## Invariants

- Adding a region field is a one-place dataclass change plus paint/controller
  use sites — not a multi-schema copy list.
- Underline (`show_underline`, `underline_color`, `underline_thickness`,
  `regions.py:60-62`) is stored on every region for imperative convenience, but
  only the `"_main"` region's values are read into the widget context
  (`button.py:429-431`, via `Button._make_context()` at `button.py:1181`); the
  underline layer (`layers/underline.py:17`) reads only `ctx.show_underline` /
  `ctx.underline_color` / `ctx.underline_thickness`. Setting them on other
  regions is ignored.
- Prefer describing behavior with `ButtonSpec` / region fields; attach
  capabilities manually only for specialized internals.

## Out of scope (optional follow-ups)

- Moving underline fields off `ButtonRegion` onto a whole-button property.
- Changing how `DrawContext.region_*` is projected (still field-by-field from
  the single `ButtonRegion` source).

See also: [BUTTON_API.md](../user/BUTTON_API.md).
