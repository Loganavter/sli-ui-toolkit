# Rounded paint and anti-aliasing contract

This is the single place hosts read before painting rounded corners, hairlines,
CSD silhouettes, or GPU fill edges. It consolidates the recurring Qt precedents
so they do not have to be re-derived per hosting application. The HiDPI raster
rules remain in [DPR_CONTRACT.md](DPR_CONTRACT.md); nothing here duplicates or
weakens them.

The canonical helpers live in
`src/sli_ui_toolkit/ui/widgets/helpers/paint_contract.py` and are re-exported
through `sli_ui_toolkit.widgets` (additive API):

| helper | purpose |
| --- | --- |
| `scaled_radius(design_px)` | resolve one corner radius through `UiScale`, keeping `0` at `0` |
| `scaled_corner_radii((tl, tr, br, bl))` | resolve a per-corner tuple, keeping every `0` at `0` |
| `rounded_rect_path(rect, radii)` | canonical per-corner path builder |
| `ensure_antialiasing(painter)` | enable `QPainter.RenderHint.Antialiasing` |
| `set_rounded_clip(painter, path, operation=...)` | enable AA, then apply a rounded clip |
| `crisp_stroke_rect(rect, pen_width=1.0)` | inset a rect by half a pen width for a centred stroke |
| `hairline_rect(extents=..., length=..., dpr=..., vertical=...)` | one device-pixel strip snapped to the device grid |

## A. Antialiasing before rounded clipping or drawing

Set `QPainter.RenderHint.Antialiasing` **before** any rounded `QPainterPath`
clip or rounded draw. A rounded clip without AA leaves stair-step fringe pixels
in the transparent corners. `set_rounded_clip` does both by construction;
direct clips must set the hint themselves.

Precedents in the toolkit:

- `src/sli_ui_toolkit/ui/widgets/helpers/rounded_clip.py:30` (effect sets AA
  before `setClipPath`);
- `src/sli_ui_toolkit/ui/widgets/helpers/paint_contract.py:103` (`set_rounded_clip`);
- `src/sli_ui_toolkit/ui/widgets/buttons/layers/background.py:277` (button
  background sets AA before rounded fills/clips);
- `src/sli_ui_toolkit/ui/widgets/atomic/checkbox.py:40`, `radio.py:29`,
  `switch.py:282`, `slider.py:475` (custom-painted controls);
- `src/sli_ui_toolkit/ui/widgets/atomic/focus_ring.py:66` (focus ring helper);
- `src/sli_ui_toolkit/ui/widgets/atomic/minimalist_scrollbar.py:611`
  (edge-fade overlay clip).

Audit rule: every `setClipPath` / rounded `drawPath` / rounded `drawRoundedRect`
is self-sufficient (sets AA itself, or calls a canonical helper that does).
The machine gate `tests/test_rounded_aa_contract.py` checks this statically and
calibrates on a synthetic pre-fix fragment.

## B. Scale design-px corner radii at the paint boundary

Design-space radii must resolve through `UiScale` at paint/layout time, and an
explicit `0` must remain square. A raw design radius on a scaled widget turns a
circle into a rounded square above 100%; `scaled_px(0)` would clamp to `1`
because widget geometry needs a minimum of 1 px, so radii go through
`scaled_radius` / `scaled_corner_radii` instead.

Precedents:

- `src/sli_ui_toolkit/ui/widgets/helpers/paint_contract.py:40,50`;
- `src/sli_ui_toolkit/ui/widgets/buttons/button.py:790-795` and
  `buttons/painter.py:44-56,116` (buttons resolve uniform, per-corner and
  region radii at the paint boundary);
- `src/sli_ui_toolkit/ui/widgets/comboboxes/_layers.py:57` and
  `_overlay.py:626` (combo field plate and its dropdown card take the field's
  scaled radius);
- `src/sli_ui_toolkit/ui/widgets/atomic/checkbox.py:74` (indicator radius);
- `src/sli_ui_toolkit/ui/widgets/atomic/custom_group_widget.py:211,262`
  (per-corner frame radii, including mixed square corners);
- `src/sli_ui_toolkit/ui/widgets/atomic/surface_panel.py:115`;
- `src/sli_ui_toolkit/ui/widgets/composite/base_flyout/widget.py:217` /
  `style.py:122` (`content_radius_px`, with the combo card opting in to its
  already-resolved field radius);
- `src/sli_ui_toolkit/ui/widgets/composite/top_tab_bar/bar.py:79,1082`;
- `src/sli_ui_toolkit/ui/widgets/composite/context_menu/rows.py:134-145`.

Do **not** divide an already-scaled radius by the UiScale factor before
drawing a `QPainterPath`: the painter applies DPR, not UiScale. That made focus
rings and overlay rings wrap a smaller arc than the rounded plate they
outlined; the previous pattern was removed from
`buttons/layers/focus.py`, `comboboxes/_overlay.py`,
`adaptive_tab_strip/tab_bar.py`, and `base_flyout/widget.py`.

## C. Crisp one-device-pixel strokes and hairlines

A 1-px stroke or 1-logical-px line centred on an integer edge is rendered
across two rows/columns, and at fractional DPR (125%, 150%) a 1-logical-px line
is not a whole number of device pixels at all.

Use one of the two canonical shapes:

1. **Device-pixel hairline** — `hairline_rect` returns a strip of `1 / dpr`
   logical px snapped to a whole device column/row. Used by
   `ui/widgets/composite/splitter.py:176` and the dialog footer rule in
   `ui/widgets/composite/dialog_shell.py:75`. Tests pin exactly one painted
   device cell at DPR 1.0, 1.25, 1.5, and 2.0.
2. **Centred stroke inset** — `crisp_stroke_rect(rect, pen_width)` insets by
   half the pen width so the stroke lands inside whole pixels. Used by
   `atomic/checkbox.py:78`, `atomic/slider.py:480`, `atomic/switch.py:332`,
   `buttons/layers/background.py:296`, `buttons/layers/border.py:92`,
   `buttons/layers/focus.py:99`, and `helpers/underline_painter.py`'s
   geometry.

`outline_width(widget)` remains the single reader of the `borderWidth` dynamic
property (`buttons/layers/_base.py:29`); width selection is separate from
device-pixel placement. Audit checkbox/radio/switch/button dividers/splitters
against these helpers; do not reintroduce a local half-pen formula.

## D. Rounded CSD silhouette is a clipping contract

A translucent client-side-decorated window is rounded only if **no opaque child
paints into the transparent corner zone**. The top-level shell and title bar
must stay unmasked because a binary mask destroys the antialiased silhouette:

- `ui/windows/rounded_body.py:96` (`paint_rounded_window_background`) sets AA
  and clears with `CompositionMode_Source` before drawing the rounded path;
- `ui/windows/csd_helpers.py:68` (`_mask_edge_hosts`) inspects direct children
  that reach a corner zone and masks only those opaque content hosts, skipping
  the AA-painted background layer and title bar;
- `ui/windows/csd_helpers.py:152` (`sync_csd_chrome`) deliberately does not
  `setMask` the shell and clears any stale shell mask;
- `ui/windows/window_chrome.py:207` repeats that shell contract and makes the
  dialog body a translucent `CsdRoundedBackground` layer.

Host rules that follow from this:

- keep `set_corner_radius(0)` on full-bleed `OverlayScrollArea` /
  `SurfaceScrollArea` plates whose host already owns the rounded edge;
- keep the title bar and CSD background QSS transparent (no opaque rule that
  paints a square corner over the silhouette);
- put opaque page/stack content under `_mask_edge_hosts` rather than masking
  the shell; the mask helper is `mask_widget_to_rounded_path`
  (`ui/windows/rounded_body.py:142`) and is the only sanctioned binary-mask
  path for opaque children.

## E. Do not use binary masks for AA rounded edges

`QWidget.setMask` produces a 1-bit region; it removes antialiasing on a rounded
translucent shelf or painted plate. `WA_ClipChildren` is not exposed by
PySide6, so it is not a substitute. Use the sanctioned AA paths instead:

- paint the rounded plate in the widget's own `paintEvent` with AA
  (`ui/inspector/code/preview.py:58`, `SurfacePanel`); or
- clip a child subtree to a rounded `QPainterPath` with `RoundedClipEffect`
  (`ui/widgets/helpers/rounded_clip.py:10`, attached once in
  `ui/widgets/composite/base_flyout/widget.py:158`); or
- clip a painter inside `paintEvent` with `set_rounded_clip`
  (`console_view.py:962`, `deck.py:2056`, `slider.py:502`,
  `text_list_widget.py:62`, `minimalist_scrollbar.py:611`).

Binary masks remain valid only for **opaque child hosts** behind an
AA-painted shell (rule D): `mask_widget_to_rounded_path` in
`rounded_body.py`, and the deck's host-preview mask path, which explicitly skips
any child declaring `paints_own_corners` (`deck.py:864-879`). The static gate
allowlists those sites with reasons; any new `setMask` fails the gate.

## F. At most one graphics effect per subtree

`RoundedClipEffect` is the sanctioned rounded clip effect. A second graphics
effect on the same widget or on an ancestor renders the subtree offscreen,
conflicts with the clip effect, and can raise recursive-paint/unbalanced-save
warnings. The fade paths deliberately composite a snapshot with `QPainter`
instead of adding another `QGraphicsEffect`:

- `ui/widgets/composite/base_flyout/widget.py:158` attaches one
  `RoundedClipEffect` to the container; `style.py:102` explains why the shell
  paint has no effect of its own;
- `ui/widgets/composite/base_flyout/animation.py` and `style.py:96` fade via a
  pre-rendered snapshot, not `QGraphicsOpacityEffect`;
- `ui/widgets/composite/deck/deck.py:1007` uses a temporary opacity-0 effect
  only on the live panel while a snapshot covers it, and releases it in
  `_release_panel_paint`; it never nests effects under the tile;
- `ui/widgets/atomic/minimalist_scrollbar.py:520` explains why the edge fade
  is a painted overlay, not an effect on the viewport (an offscreen whole-log
  pixmap per paint froze the GUI).

Do not add a `QGraphicsEffect` on an ancestor of a `RoundedClipEffect` subtree.
The gate rejects new `setGraphicsEffect` sites unless explicitly allowed.

## G. SDF/GPU edge feathering

GPU shaders run single-sample: geometry edges are not antialiased by the
hardware. Any signed-distance or alpha edge must carry a feather of at least
one device pixel, and the feather belongs in the shader. To make an edge read
thinner, shrink the **shape** (border width / radius), never the feather, and
never overlay a CPU `QPainter`-antialiased stroke on top of a GPU shader's soft
alpha edge (the two coverage ramps stack into a halo or a hard seam).

Current toolkit GPU surface:

- `ui/widgets/composite/gpu_fill/widget.py` is an **opaque** fullscreen-triangle
  solid fill (`_configure_opaque_pipeline`, no blend state, alpha forced to
  `_OPAQUE_FILL_ALPHA`); `shaders/flyout_fill.frag` is a flat colour with no
  edge/alpha ramp, so there is no feathered GPU edge to overlay today;
- any future rounded/edge SDF shader must follow the rule above, keep its
  feather in device pixels (>= 1), and not be combined with a CPU-AA stroke on
  the same edge.

## H. Paint extent must not leak into semantic geometry clamps

Semantic objects (cursor rects, hit targets, scroll ranges, list rows, split
extents) are clamped against semantic content bounds. Paint-only expansion —
shadow steps, antialiasing bleed, focus-ring overhang, dirty-rect inflation,
scissor margins — must stay local to the render pass (expand the clip/dirty
rect there) and must not be folded into widget geometry or semantic clamping.
A visible symptom is a viewport or scroll range that grows/shrinks when a
shadow or focus ring appears, or a hit target that changes size with the theme.

Precedents of the correct split:

- `ui/widgets/composite/base_flyout/geometry.py` keeps `SHADOW_RADIUS` as a
  placement offset in its own geometry helper rather than shrinking row width;
- `ui/widgets/composite/splitter.py` keeps handle width and pane sizes
  semantic (`setSizes`/`reset_sizes`) while the 1-device-px divider is derived
  only at paint time;
- `ui/widgets/atomic/minimalist_scrollbar.py` computes handle geometry from
  the scroll range and paints the rounded thumb with AA inside that rect.

When fixing a paint-bleed issue, inflate the dirty rect / clip region at the
paint call site instead of widening the semantic object.

## I. Rounded paths, rounded clips and centred stroke insets

`rounded_rect_path`, `set_rounded_clip` and `crisp_stroke_rect` in
`paint_contract.py` own the three recurring recipes. Widget painters must call
them instead of re-deriving a `QPainterPath.addRoundedRect` path, a direct
`painter.setClipPath(...)` rounded clip, or a half-pen `adjusted(0.5, 0.5,
-0.5, -0.5)` / `QRectF(0.5, 0.5, w - 1, h - 1)` inset.

Uniform radii passed to `rounded_rect_path(rect, (r,) * 4)` are pixel-identical
to `QPainterPath.addRoundedRect(rect, r, r)` while `r <= min(w, h) / 2`;
unlike Qt's elliptical clamp for oversized radii, the helper clamps both axes
to the shorter half-side. Per-corner radii stay in `(tl, tr, br, bl)` order.
`set_rounded_clip` enables AA before applying the clip and defaults to
`ReplaceClip`; pass `operation=Qt.ClipOperation.IntersectClip` where a caller
clip must survive.

Oversized-radius caveat (clamp behaviour is intentionally unchanged):

- `composite/deck/deck.py::paintEvent` builds `inner_path` via
  `rounded_rect_path`, while the border and inner fill use Qt
  `drawRoundedRect(outer, radius, radius)` and
  `drawRoundedRect(inner, inner_radius, inner_radius)`. If `radius` exceeded
  `min(outer.width(), outer.height()) / 2` (or `inner_radius` exceeded
  `min(inner.width(), inner.height()) / 2`), the clip path would clamp both axes
  to the shorter half-side while the draws clamped elliptically. Production
  deck geometry stays inside both bounds: the largest design radius
  (`TILE_RADIUS = 24`) is under half of the smallest scaled tile box
  (`MINI_SIZE = 96` / `MINI_HEIGHT = 96`, `STAGE_MIN_WIDTH = 180`,
  `STAGE_MIN_HEIGHT = 176`) at every UiScale.
- `helpers/underline_painter.py::_build_band_path` relies on the same equality
  for its outer and inner rounded-rect paths. `_resolve_metrics` clamps
  `arc_radius` against the *uninset* rect, so a large `inset_x` can shrink the
  band below `2 * arc_radius` and enter the oversized-radius regime. No in-tree
  caller passes a nonzero `inset_x` (default `0.0`), so production geometry
  stays inside `min(w, h) / 2` for both paths.

Uniform-radius paths and rounded clips are routed through these helpers across
`ui/inspector/code/preview.py`, `helpers/underline_painter.py`,
`helpers/rounded_clip.py`, `atomic/minimalist_scrollbar.py`, `atomic/slider.py`,
`buttons/content.py`, `buttons/layers/{background,ripple}.py`,
`composite/console_view.py`, `composite/deck/deck.py`,
`composite/text_list_widget.py`, `composite/text_scroll.py`,
`composite/top_tab_bar/tab_button.py`, `overlays/drag_drop_overlay.py` and
`windows/rounded_body.py`. Centred stroke insets are routed through
`crisp_stroke_rect` in `atomic/custom_line_edit.py`, `atomic/surface_panel.py`,
`composite/console_view.py`, `composite/top_tab_bar/{bar,chrome,tab_button}.py`.

Documented exceptions (do not force-fit):

- `composite/top_tab_bar/tab_button.py::_draw_folder_outline` builds a custom
  **open-bottom tab contour** from straight lines and `arcTo`, not a rounded
  rectangle; its 1 px stroke inset does use `crisp_stroke_rect`.
- `composite/top_tab_bar/bar.py::_painted_tab_path` is likewise an open-bottom
  contour built from `arcTo`; the outline stroke rect uses `crisp_stroke_rect`.
- `atomic/progress_bar.py::_track_rect`,
  `atomic/switch.py::paintEvent` and
  `composite/toast/progress_bar.py::paintEvent` inset a **rounded fill** by
  half a pixel with `NoPen` so the fill is not clipped at the widget edge;
  that is a fill-clip inset, not a centred stroke.
- `composite/top_tab_bar/bar.py::_paint_painted_tab` derives a scalar
  focus-ring corner-radius inset from the ring thickness (the rect itself uses
  `crisp_stroke_rect`); `paint_focus_ring_rect` owns the stroke geometry.

The machine gate `tests/test_rounded_path_crisp_helpers.py` pins pixel/geometry
parity at UiScale 1.0 / 1.25 / 1.5 (including the preview well and the
oversized-radius clamp caveat with its production-safe deck/underline bounds)
and enforces three AST ratchets (raw `addRoundedRect`, direct `setClipPath`,
manual half-pen inset) with a shrink-only `(path, function, reason)` allowlist;
the manual-inset detector resolves names bound once to a plain numeric literal
at module, class or local scope. `paint_contract.set_rounded_clip` is the sole
`setClipPath` owner in the package.

## Checking the contract

```bash
PYTHONPATH="$PWD/src" QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 \
  python3 -m pytest tests/test_rounded_path_crisp_helpers.py \
  tests/test_rounded_aa_contract.py \
  tests/test_dpr_contract.py tests/test_dpr_rasters.py \
  -q -o addopts='' -p no:cacheprovider
```

The gates contain:

- pixel probes that verify AA before rounded clipping, and one-device-pixel
  hairlines at DPR 1.0 / 1.25 / 1.5 / 2.0;
- UiScale probes for `scaled_radius` / `scaled_corner_radii`, including `0`
  preservation and representative widget paint paths;
- parity probes for `rounded_rect_path`, `set_rounded_clip`, `crisp_stroke_rect`,
  underline boolean geometry, CSD silhouette paths and production paint paths;
- AST detectors for rounded clips/draws without AA, raw design-radius literals
  in rounded draws, unallowlisted `setMask` calls, unallowlisted graphics
  effects, raw `addRoundedRect`, direct `setClipPath`, and manual half-pen
  insets. Each detector is calibrated red on a synthetic fixture (and on the
  pre-cleanup patterns) and green on the current tree outside the shrink-only
  exception registry.
