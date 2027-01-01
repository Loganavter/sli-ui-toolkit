"""Static-layer cache for marquee ticks: blit + replay instead of re-paint.

Covers the ``Button`` static-layer cache (``button.py``) + the ``RowsContent``
skip path (``content.py``):

- a marquee-only tick performs zero context builds (fast path taken);
- per-tick cost collapses vs the full pipeline (measured ratio, >= 5x);
- EVERY painted-content mutator busts the cache (miss + correct repaint);
- fast-path frames are byte-exact vs full-pipeline frames at the same phase;
- buttons without marquee never allocate a cache;
- resize / DPR changes bust; ripple blocks the fast path; custom layers /
  overlay painters snapshot through the same pipeline (animated paint code
  re-snapshots per frame via the update() version bump).

Harness note: ``QWidget.render(target, offset, region)`` maps the region's
top-left onto ``offset`` — region renders that must land at widget
coordinates pass ``offset=region.topLeft()`` (a zero offset silently shifts
the paint and the parity assertions fail on a correct implementation).
"""

from __future__ import annotations

import statistics
import time
from collections.abc import Callable

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QSize, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPixmap, QRegion
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import UiFont
from sli_ui_toolkit.ui.managers.ui_scale import UiScale
from sli_ui_toolkit.ui.widgets.buttons import (
    Button,
    ButtonRegion,
    ButtonRow,
    VerticalSplit,
)
from sli_ui_toolkit.ui.widgets.buttons.button import Button as ButtonImpl
from sli_ui_toolkit.ui.widgets.buttons.capabilities import LongPressCapability
from sli_ui_toolkit.ui.widgets.buttons.content import RowsContent
from sli_ui_toolkit.ui.widgets.buttons.layers._base import Layer

from tests._raster_parity import glyph_coverage_reason

LONG_TEXT = "Comparison gallery filename number 12345 " * 3


def _cover_pixmap() -> QPixmap:
    pix = QPixmap(120, 40)
    pix.fill(Qt.GlobalColor.darkGray)
    return pix


def make_gallery_card() -> Button:
    """Gallery-like card: cover pixmap + static row + crawling filename row."""
    # NOTE: the cover region is pixmap-only on purpose. A second RowsContent
    # with only static rows would call driver.set_active(False) mid-paint and
    # reset the tick phase before the marquee region paints (pre-existing
    # last-writer-wins wart in the driver wiring, not owned by this lane).
    btn = Button(
        regions=[
            ButtonRegion(id="cover", pixmap=_cover_pixmap()),
            ButtonRegion(
                id="text",
                rows=[
                    ButtonRow(text="2m ago", size=11),
                    ButtonRow(
                        text=LONG_TEXT,
                        size=11,
                        h_align=Qt.AlignmentFlag.AlignLeft,
                        marquee=True,
                    ),
                ],
            ),
        ],
        split=VerticalSplit(),
        size=(120, 64),
        content_padding=(8, 4, 8, 4),
    )
    btn.resize(120, 64)
    return btn


def make_single_card() -> Button:
    """Single-region card exercising the widget-level (_main) mutators."""
    pix = QPixmap(16, 16)
    pix.fill(Qt.GlobalColor.darkBlue)
    btn = Button(
        icon=pix,
        text="Short",
        rows=[
            ButtonRow(text="static", size=11),
            ButtonRow(
                text=LONG_TEXT,
                size=11,
                h_align=Qt.AlignmentFlag.AlignLeft,
                marquee=True,
            ),
        ],
        toggle=True,
        size=(120, 64),
    )
    btn.resize(120, 64)
    return btn


def _device_image(widget: QWidget) -> QImage:
    """Render target at the widget's DEVICE resolution.

    A logical-size QImage silently paints a DPR>1 widget at 1x, so fast-path
    frames (device-res snapshot) and full frames could never agree byte-wise.
    """
    dpr = max(1.0, float(widget.devicePixelRatioF() or 1.0))
    image = QImage(
        max(1, int(round(widget.width() * dpr))),
        max(1, int(round(widget.height() * dpr))),
        QImage.Format.Format_ARGB32,
    )
    image.setDevicePixelRatio(dpr)
    image.fill(0)
    return image


def render_full(btn: QWidget) -> QImage:
    image = _device_image(btn)
    btn.render(image, QPoint(0, 0))
    return image


def render_row_region(btn: QWidget, rect) -> QImage:
    """Repaint exactly ``rect`` at widget coordinates (marquee-tick shape)."""
    image = _device_image(btn)
    region = QRegion(rect)
    btn.render(image, region.boundingRect().topLeft(), region)
    return image


def warm(btn: Button, qapp) -> None:
    btn.show()
    qapp.processEvents()
    render_full(btn)
    qapp.processEvents()
    assert btn._static_cache is not None, "cache must warm on first full paint"
    assert btn._marquee_row_paints, "marquee paints must record on full paint"
    assert btn._marquee_driver.dirty_rect(), "driver dirty union must register"


def count_context_builds(btn: Button, monkeypatch) -> list:
    calls: list = []
    origin = ButtonImpl._make_context

    def counting(self, painter):
        calls.append(1)
        return origin(self, painter)

    monkeypatch.setattr(ButtonImpl, "_make_context", counting)
    return calls


def test_fast_path_taken_zero_context_builds(qapp, monkeypatch) -> None:
    """A marquee-only tick blits + replays: no make_draw_context at all."""
    btn = make_gallery_card()
    try:
        warm(btn, qapp)
        calls = count_context_builds(btn, monkeypatch)
        hits0 = btn._static_fast_hits
        dirty = btn._marquee_driver.dirty_rect()
        render_row_region(btn, dirty)
        assert btn._static_fast_hits == hits0 + 1
        assert calls == [], "fast path must skip the whole context build"
    finally:
        btn.deleteLater()


def test_per_tick_cost_collapse(qapp) -> None:
    """Median fast tick <= 1/5th of the full-pipeline median (measured)."""
    btn = make_gallery_card()
    try:
        warm(btn, qapp)
        dirty = btn._marquee_driver.dirty_rect()
        region = QRegion(dirty)
        offset = region.boundingRect().topLeft()

        size = btn.size()

        def _images(n: int) -> list[QImage]:
            images = []
            for _ in range(n):
                image = QImage(size, QImage.Format.Format_ARGB32)
                image.fill(0)
                images.append(image)
            return images

        def time_full(images: list[QImage]) -> float:
            samples = []
            for image in images:
                start = time.perf_counter()
                btn.render(image, QPoint(0, 0))
                samples.append(time.perf_counter() - start)
            return statistics.median(samples)

        def time_fast(images: list[QImage]) -> float:
            samples = []
            for image in images:
                start = time.perf_counter()
                btn.render(image, offset, region)
                samples.append(time.perf_counter() - start)
            return statistics.median(samples)

        # Pre-allocate outside the timed region and interleave rounds so a
        # scheduler/allocator pause cannot bias one path's median; each round
        # compares the two paths under the same host conditions.
        n = 80
        full_samples: list[float] = []
        fast_samples: list[float] = []
        for _ in range(3):
            full_samples.append(time_full(_images(n)))
            fast_samples.append(time_fast(_images(n)))
        full_median = statistics.median(full_samples)
        fast_median = statistics.median(fast_samples)
        ratio = full_median / fast_median if fast_median > 0 else float("inf")
        print(f"\npaint-cache tick: full={full_median*1e3:.3f}ms "
              f"fast={fast_median*1e3:.3f}ms ratio={ratio:.1f}x")
        assert fast_median <= full_median / 5.0, (
            f"fast tick {fast_median*1e3:.3f}ms must be <= 1/5th of "
            f"full {full_median*1e3:.3f}ms (ratio {ratio:.1f}x)"
        )
    finally:
        btn.deleteLater()


@pytest.mark.parametrize("phase", [0.0, 7.0, 12.5])
def test_pixel_parity_fast_vs_full(qapp, phase: float) -> None:
    """Fast-path frame vs full-pipeline frame at the same phase: byte-exact."""
    btn = make_gallery_card()
    try:
        warm(btn, qapp)
        driver = btn._marquee_driver
        driver.phase = phase
        btn._marquee_phase = phase  # noqa: SLF001 — mirror the tick write
        full_image = render_full(btn)
        fast_image = full_image.copy()
        dirty = driver.dirty_rect()
        region = QRegion(dirty)
        btn.render(fast_image, region.boundingRect().topLeft(), region)
        assert (full_image.width(), full_image.height()) == (
            fast_image.width(), fast_image.height())
        mismatches = [
            (x, y)
            for y in range(full_image.height())
            for x in range(full_image.width())
            if full_image.pixel(x, y) != fast_image.pixel(x, y)
        ]
        assert mismatches == [], f"{len(mismatches)} pixels differ, e.g. {mismatches[:5]}"
    finally:
        btn.deleteLater()


def test_pixel_parity_compact_single_region(qapp) -> None:
    """Parity also holds for compact single-region rows (metrics layout)."""
    btn = make_single_card()
    try:
        btn._rows_compact = True
        warm(btn, qapp)
        driver = btn._marquee_driver
        driver.phase = 7.0
        btn._marquee_phase = 7.0  # noqa: SLF001
        full_image = render_full(btn)
        fast_image = full_image.copy()
        region = QRegion(driver.dirty_rect())
        btn.render(fast_image, region.boundingRect().topLeft(), region)
        mismatches = [
            (x, y)
            for y in range(full_image.height())
            for x in range(full_image.width())
            if full_image.pixel(x, y) != fast_image.pixel(x, y)
        ]
        assert mismatches == []
    finally:
        btn.deleteLater()


def _red_icon() -> QPixmap:
    pix = QPixmap(8, 8)
    pix.fill(Qt.GlobalColor.darkRed)
    return pix


def _single_mutators() -> list:
    return [
        ("setText", lambda b: b.setText("mutated")),
        ("setIcon", lambda b: b.setIcon(None)),
        ("setIconPix", lambda b: b.setIcon(_red_icon())),
        ("setRows", lambda b: b.setRows([
            ButtonRow(text=LONG_TEXT + "!", size=11, marquee=True)])),
        ("setBadge", lambda b: b.setBadge(5)),
        ("setBadgeStyle", lambda b: b.set_badge_style(filled=True)),
        ("setUnderlineColor", lambda b: b.setUnderlineColor(QColor("#ff0000"))),
        ("setUnderlineThickness", lambda b: b.setUnderlineThickness(2.0)),
        ("setUnderlineTongueReach", lambda b: b.setUnderlineTongueReach(3.0)),
        ("setUnderlineRing", lambda b: b.setUnderlineRing(True)),
        ("setUnderlineFade", lambda b: b.setUnderlineFade(True)),
        ("setShowUnderline", lambda b: b.setShowUnderline(True)),
        ("set_override_bg_color",
         lambda b: b.set_override_bg_color(QColor("#112233"))),
        ("set_bg_locked", lambda b: b.set_bg_locked(True)),
        ("set_hover_color", lambda b: b.set_hover_color(QColor("#445566"))),
        ("set_hover_compose", lambda b: b.set_hover_compose("stack")),
        ("set_background_color",
         lambda b: b.set_background_color(QColor("#778899"))),
        ("setBorderColor", lambda b: b.setBorderColor(QColor("#aabbcc"))),
        ("set_show_strike_through",
         lambda b: b.set_show_strike_through(True)),
        ("setVariant", lambda b: b.setVariant("surface")),
        ("setDensity", lambda b: b.setDensity("compact")),
        ("setIconSizePx", lambda b: b.setIconSizePx(30)),
        ("setIconSize", lambda b: b.setIconSize(QSize(30, 30))),
        ("setGap", lambda b: b.setGap(10)),
        ("setContentAlign",
         lambda b: b.setContentAlign(
             Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)),
        ("setContentPadding", lambda b: b.setContentPadding((2, 2, 2, 2))),
        ("setCornerRadiusPx", lambda b: b.setCornerRadiusPx(8)),
        ("setForegroundColor",
         lambda b: b.setForegroundColor(QColor("#123456"))),
        ("setAccentColor", lambda b: b.setAccentColor(QColor("#654321"))),
        ("set_width_texts", lambda b: b.set_width_texts(["aaa", "b"])),
        ("setFlyoutOpen", lambda b: b.setFlyoutOpen(True)),
        ("set_footer_mode", lambda b: b.set_footer_mode(True)),
        ("setChecked", lambda b: b.setChecked(True)),
        ("setRegionChecked", lambda b: b.setRegionChecked("_main", True)),
        ("setEnabledOff", lambda b: b.setEnabled(False)),
        ("setPropertyVariant",
         lambda b: b.setProperty("variant", "surface")),
        ("setPropertyDensity",
         lambda b: b.setProperty("density", "compact")),
        ("setPropertyCorner",
         lambda b: b.setProperty("cornerRadiusPx", 9)),
        ("setFont", lambda b: b.setFont(QFont("Sans", 14))),
        ("on_scale_changed", lambda b: b.on_scale_changed(1.0)),
        ("theme_changed",
         lambda b: ThemeManager.get_instance().theme_changed.emit()),
        ("font_changed",
         lambda b: UiFont.get_instance().font_changed.emit()),
        ("attach_capability",
         lambda b: b.attach_capability(LongPressCapability())),
        ("update_region_badge",
         lambda b: b.update_region("_main", badge=9)),
        ("update_region_rows",
         lambda b: b.update_region("_main", rows=[
             ButtonRow(text=LONG_TEXT + "?", size=11, marquee=True)])),
        ("region_text",
         lambda b: setattr(b.region("_main"), "text", "via-handle")),
        ("region_checked",
         lambda b: setattr(b.region("_main"), "checked", True)),
        ("set_spec_roundtrip", lambda b: b.set_spec(b.spec())),
        ("set_regions_roundtrip",
         lambda b: b.set_regions(list(b.regions()))),
    ]


@pytest.mark.parametrize("name,mutate", _single_mutators(),
                         ids=[m[0] for m in _single_mutators()])
def test_invalidation_single_region(qapp, name, mutate) -> None:
    """Every widget-level mutator busts the cache, then repaints correctly."""
    del name
    btn = make_single_card()
    try:
        warm(btn, qapp)
        mutate(btn)
        # Synchronous: update() bumps the version inline; the posted repaint
        # has not run yet, so the snapshot must be gone right here.
        assert btn._static_cache is None, "mutator must retire the snapshot"
        image = render_full(btn)
        assert image.deviceIndependentSize() == QSizeF(btn.size())
        assert btn._marquee_driver.dirty_rect(), "marquee must stay live"
        assert btn._static_cache is not None, "full repaint must re-snapshot"
    finally:
        btn.deleteLater()


def test_invalidation_multi_region(qapp) -> None:
    """Region-level writes (update_region / RegionHandle) bust the cache."""
    btn = make_gallery_card()
    try:
        warm(btn, qapp)
        btn.update_region("cover", custom_bg_color=QColor("#112233"))
        assert btn._static_cache is None
        render_full(btn)
        assert btn._static_cache is not None

        btn.region("text").text = "handle write"
        assert btn._static_cache is None
        render_full(btn)
        assert btn._static_cache is not None
    finally:
        btn.deleteLater()


def test_invalidation_static_rows_drop_cache(qapp) -> None:
    """Removing the marquee rows leaves no cache allocated at all."""
    btn = make_single_card()
    try:
        warm(btn, qapp)
        btn.setRows([ButtonRow(text="plain", size=11)])
        assert btn._static_cache is None
        render_full(btn)
        assert btn._marquee_row_paints == []
        assert btn._static_cache is None, "no marquee -> no snapshot"
    finally:
        btn.deleteLater()


def test_no_marquee_never_caches(qapp, monkeypatch) -> None:
    """Plain buttons never take the fast path and never allocate a pixmap."""
    btn = Button(text="hello", size=(120, 40))
    try:
        btn.resize(120, 40)
        btn.show()
        qapp.processEvents()
        render_full(btn)
        render_full(btn)
        assert btn._static_cache is None
        assert btn._marquee_row_paints == []
        assert btn._static_fast_hits == 0

        calls = count_context_builds(btn, monkeypatch)
        render_full(btn)
        assert calls, "no-marquee buttons always run the full pipeline"
        assert btn._static_cache is None
    finally:
        btn.deleteLater()


def test_fitting_marquee_row_never_caches(qapp) -> None:
    """marquee=True rows that fit draw as plain text: no cache, no timer."""
    btn = Button(
        rows=[ButtonRow(text="fits", size=11, marquee=True)],
        size=(200, 40),
    )
    try:
        btn.resize(200, 40)
        btn.show()
        qapp.processEvents()
        render_full(btn)
        assert btn._static_cache is None
        assert btn._static_fast_hits == 0
    finally:
        btn.deleteLater()


def test_resize_busts_cache(qapp) -> None:
    """Resize retires the snapshot and re-snapshots at the new geometry."""
    btn = Button(
        rows=[ButtonRow(text=LONG_TEXT, size=11, marquee=True)],
        size=(0, 64),
    )
    try:
        btn.resize(150, 64)
        warm(btn, qapp)
        assert btn._static_cache is not None
        btn.resize(170, 64)
        assert btn._static_cache is None, "resize must retire the snapshot"
        render_full(btn)
        assert btn._static_cache is not None
        # Device rounding: at DPR 1.25 the logical width lands within 1px.
        assert btn._static_cache.deviceIndependentSize().width() == pytest.approx(170, abs=1.0)
    finally:
        btn.deleteLater()


def test_dpr_change_busts_cache(qapp, monkeypatch) -> None:
    """A devicePixelRatio change retires the snapshot (spoofed DPR)."""
    btn = make_gallery_card()
    try:
        warm(btn, qapp)
        key_before = btn._static_key
        # Any ratio the live run does not use: a hardcoded 2.0 is a no-op
        # under QT_SCALE_FACTOR=2, where the widget is already at DPR 2.
        monkeypatch.setattr(
            ButtonImpl, "devicePixelRatioF", lambda self: 3.0)
        assert btn._static_key_now() != key_before
        calls = count_context_builds(btn, monkeypatch)
        dirty = btn._marquee_driver.dirty_rect()
        hits0 = btn._static_fast_hits
        render_row_region(btn, dirty)
        assert btn._static_fast_hits == hits0, "DPR change must miss fast path"
        assert calls, "DPR change must run the full pipeline"
    finally:
        btn.deleteLater()


def test_ripple_blocks_fast_path(qapp, monkeypatch) -> None:
    """An in-flight ripple forces the full pipeline (no frozen wave)."""
    btn = make_gallery_card()
    try:
        warm(btn, qapp)
        # Simulate an in-flight wave without posting update() (which would
        # bump the version anyway): the guard must decide on ripple state.
        btn._ripple._center = QPointF(10.0, 10.0)  # noqa: SLF001
        try:
            assert btn._ripple_active()
            cache_before = btn._static_cache
            calls = count_context_builds(btn, monkeypatch)
            hits0 = btn._static_fast_hits
            render_row_region(btn, btn._marquee_driver.dirty_rect())
            assert btn._static_fast_hits == hits0
            assert calls, "active ripple must run the full pipeline"
            assert btn._static_cache is cache_before, (
                "must not bake a ripple frame into the snapshot")
        finally:
            btn._ripple.cancel()  # noqa: SLF001
        qapp.processEvents()
    finally:
        btn.deleteLater()


def test_ripple_colors_do_not_corrupt(qapp) -> None:
    """Gradient ripple config alone keeps the idle fast path valid."""
    btn = make_gallery_card()
    try:
        warm(btn, qapp)
        btn.setRippleColors(QColor("#ff0000"), QColor("#00ff00"))
        # No repaint scheduled by the setter and no wave in flight: the
        # idle snapshot still describes every painted pixel.
        assert btn._static_cache is not None
        hits0 = btn._static_fast_hits
        render_row_region(btn, btn._marquee_driver.dirty_rect())
        assert btn._static_fast_hits == hits0 + 1
        btn.clearRippleColors()
    finally:
        btn.deleteLater()


class _NoopLayer(Layer):
    scope = "widget"

    def applies(self, ctx) -> bool:  # noqa: ANN001, ANN202
        return False

    def draw(self, ctx, tm) -> None:  # noqa: ANN001, ANN202
        pass


def test_custom_layers_use_cache(qapp) -> None:
    """Custom layers paint through the snapshotted pipeline: cache stays on."""
    btn = Button(
        rows=[ButtonRow(text=LONG_TEXT, size=11, marquee=True)],
        size=(120, 40),
        extra_layers=[_NoopLayer()],
    )
    try:
        btn.resize(120, 40)
        btn.show()
        qapp.processEvents()
        assert btn._static_cache_allowed
        render_full(btn)
        assert btn._static_cache is not None
        hits0 = btn._static_fast_hits
        render_row_region(btn, btn._marquee_driver.dirty_rect())
        assert btn._static_fast_hits == hits0 + 1
    finally:
        btn.deleteLater()


def _toy_overlay(state: dict) -> Callable:
    """Overlay painter drawing dots + badge text over the cover half.

    Confined to the top half on purpose: the overlay paints above the
    marquee rows in the layer stack, so shapes overlapping the crawl
    would composite in a different order in the snapshot (overlay over
    empty row area, text replayed on top) vs the full pipeline (overlay
    over the glyphs). Real gallery overlays (dots/badges) sit outside
    the crawling row for the same reason.
    """

    def paint(painter, rect) -> None:
        del rect
        painter.save()
        try:
            painter.setPen(QColor("#ff0000"))
            painter.setBrush(QColor("#00ff00"))
            painter.drawEllipse(4, 4, 10, 10)
            painter.setBrush(QColor("#0000ff"))
            painter.drawEllipse(18, 4, 10, 10)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(34, 13, f"ov:{state['n']}")
        finally:
            painter.restore()

    return paint


def make_overlay_card(state: dict | None = None) -> tuple[Button, dict]:
    """Gallery-like card with a toy overlay painter (dots + badge text)."""
    owned: dict = state if state is not None else {"n": 0}
    btn = Button(
        regions=[
            ButtonRegion(id="cover", pixmap=_cover_pixmap()),
            ButtonRegion(
                id="text",
                rows=[
                    ButtonRow(text="2m ago", size=11),
                    ButtonRow(
                        text=LONG_TEXT,
                        size=11,
                        h_align=Qt.AlignmentFlag.AlignLeft,
                        marquee=True,
                    ),
                ],
            ),
        ],
        split=VerticalSplit(),
        size=(120, 64),
        content_padding=(8, 4, 8, 4),
        overlay_painter=_toy_overlay(owned),
    )
    btn.resize(120, 64)
    return btn, owned


def test_overlay_takes_fast_path_over_ticks(qapp) -> None:
    """A button WITH overlay_painter blits + replays on marquee ticks."""
    btn, _ = make_overlay_card()
    try:
        warm(btn, qapp)
        assert btn._static_cache_allowed
        hits0 = btn._static_fast_hits
        dirty = btn._marquee_driver.dirty_rect()
        for _ in range(60):
            render_row_region(btn, dirty)
        assert btn._static_fast_hits == hits0 + 60
    finally:
        btn.deleteLater()


def test_overlay_parity_fast_vs_full(qapp) -> None:
    """Fast-path frame vs full-pipeline frame incl. overlay: byte-exact."""
    btn, _ = make_overlay_card()
    try:
        warm(btn, qapp)
        driver = btn._marquee_driver
        driver.phase = 7.0
        btn._marquee_phase = 7.0  # noqa: SLF001
        full_image = render_full(btn)
        fast_image = full_image.copy()
        region = QRegion(driver.dirty_rect())
        btn.render(fast_image, region.boundingRect().topLeft(), region)
        mismatches = [
            (x, y)
            for y in range(full_image.height())
            for x in range(full_image.width())
            if full_image.pixel(x, y) != fast_image.pixel(x, y)
        ]
        assert mismatches == [], f"{len(mismatches)} pixels differ, e.g. {mismatches[:5]}"
    finally:
        btn.deleteLater()


def test_overlay_state_change_busts(qapp, monkeypatch) -> None:
    """Mutating the overlay input + full update misses, then repaints right."""
    btn, state = make_overlay_card()
    try:
        warm(btn, qapp)
        before = render_full(btn)
        state["n"] = 7
        btn.update()  # full repaint: version bump retires the snapshot
        assert btn._static_cache is None, "overlay change must retire snapshot"
        calls = count_context_builds(btn, monkeypatch)
        hits0 = btn._static_fast_hits
        render_row_region(btn, btn._marquee_driver.dirty_rect())
        assert btn._static_fast_hits == hits0, "busted cache must miss"
        assert calls, "busted cache must run the full pipeline"
        after = render_full(btn)
        assert btn._static_cache is not None, "full repaint must re-snapshot"
        # The overlay's own badge text is the only pixel that may move between
        # the two frames; a host whose font paints "ov:0" and "ov:7" identically
        # (measured Windows 11 / PySide6 6.8, 2026-12-11: byte-identical frames)
        # measures nothing here.
        reason = glyph_coverage_reason("ov:0", "ov:7")
        if reason:
            pytest.skip(reason)
        assert any(
            before.pixel(x, y) != after.pixel(x, y)
            for y in range(before.height())
            for x in range(before.width())
        ), "overlay repaint must reflect the new state"
    finally:
        btn.deleteLater()


def test_draw_marquee_rows_entry(qapp) -> None:
    """RowsContent.draw_marquee_rows paints only the crawling rows."""
    # Square corners: rounded-corner AA fringe composites over different
    # bases in a pixmap snapshot vs a window-background render, which is
    # static-layer territory (covered by the fast-vs-full parity tests).
    btn = Button(
        regions=[
            ButtonRegion(id="cover", pixmap=_cover_pixmap()),
            ButtonRegion(
                id="text",
                rows=[
                    ButtonRow(text="2m ago", size=11),
                    ButtonRow(
                        text=LONG_TEXT,
                        size=11,
                        h_align=Qt.AlignmentFlag.AlignLeft,
                        marquee=True,
                    ),
                ],
            ),
        ],
        split=VerticalSplit(),
        size=(120, 64),
        content_padding=(8, 4, 8, 4),
        corner_radius=0,
        corner_radii=(0, 0, 0, 0),
    )
    btn.resize(120, 64)
    try:
        warm(btn, qapp)
        region = next(r for r in btn.regions() if r.id == "text")
        content = btn._build_region_content(region)  # noqa: SLF001
        assert isinstance(content, RowsContent)
        driver = btn._marquee_driver
        driver.phase = 7.0
        btn._marquee_phase = 7.0  # noqa: SLF001

        full_image = render_full(btn)
        # Reset the row area to the static snapshot, then replay only the
        # crawl through the entry: the base is identical by construction, so
        # any glyph misplacement shows up as a mismatch. (A bare transparent
        # base would mismatch on rounded-corner fringe by compositing alone,
        # which belongs to the static layer, not this entry.)
        assert btn._static_cache is not None
        static = btn._static_cache.toImage()
        # Both sides are DEVICE-resolution (the hook under test: the snapshot
        # must cover the whole widget, not a quarter of it), so compare the
        # logical footprint and replay in device pixels.
        assert static.deviceIndependentSize() == full_image.deviceIndependentSize()
        scale = max(1.0, float(btn.devicePixelRatioF() or 1.0))
        dirty = driver.dirty_rect()
        replay = full_image.copy()
        painter = QPainter(replay)
        painter.drawImage(0, 0, static)
        ctx = btn._make_context(painter)  # noqa: SLF001
        scoped = next(
            s for s in btn.iter_regions(ctx) if s.region_id == "text")
        content.draw_marquee_rows(painter, scoped, driver.phase)
        painter.end()

        dev_dirty = QRect(
            int(dirty.left() * scale),
            int(dirty.top() * scale),
            int(dirty.width() * scale),
            int(dirty.height() * scale),
        )
        mismatches = [
            (x, y)
            for y in range(dev_dirty.top(), dev_dirty.bottom() + 1)
            for x in range(dev_dirty.left(), dev_dirty.right() + 1)
            if full_image.pixel(x, y) != replay.pixel(x, y)
        ]
        assert mismatches == [], f"{len(mismatches)} row pixels differ"
    finally:
        btn.deleteLater()


def test_skip_render_keeps_dirty_union(qapp) -> None:
    """skip_marquee_rows renders backgrounds only, union untouched."""
    btn = make_gallery_card()
    try:
        warm(btn, qapp)
        driver = btn._marquee_driver
        union_before = driver.dirty_rect()
        renders_before = driver.strip_cache_renders

        image = QImage(btn.size(), QImage.Format.Format_ARGB32)
        image.fill(0)
        painter = QPainter(image)
        ctx = btn._make_context(painter)  # noqa: SLF001
        scoped = next(
            s for s in btn.iter_regions(ctx) if s.region_id == "text")
        assert isinstance(scoped.region_content, RowsContent)
        scoped.region_content.draw(
            scoped, ThemeManager.get_instance(), skip_marquee_rows=True)
        painter.end()

        assert driver.dirty_rect() == union_before
        assert driver.strip_cache_renders == renders_before, (
            "skip path must not re-render strips")
    finally:
        btn.deleteLater()


def test_hover_state_busts_key(qapp) -> None:
    """HOVERED flips take the full pipeline even with a warm snapshot."""
    btn = make_gallery_card()
    try:
        warm(btn, qapp)
        from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState
        btn._set_region_state("text", ButtonState.HOVERED, True)  # noqa: SLF001
        assert btn._static_cache is None
        render_full(btn)
        assert btn._static_cache is not None
        btn._set_region_state("text", ButtonState.HOVERED, False)  # noqa: SLF001
    finally:
        btn.deleteLater()


def test_ui_scale_busts_cache(qapp) -> None:
    """UiScale changes retire the snapshot (fonts/layout rescale)."""
    btn = make_gallery_card()
    try:
        warm(btn, qapp)
        scale = UiScale.get_instance()
        factor_before = scale.factor()
        try:
            scale.set_factor(2.0)
            assert btn._static_cache is None
        finally:
            scale.set_factor(factor_before)
            qapp.processEvents()
    finally:
        btn.deleteLater()
