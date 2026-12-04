"""Ripple geometry: the wave is clipped to the shape the background fills.

Owner report 2026-12-02: "почему эффект ripple у нас не всегда равен
фактической площади кнопки — вот например на тех же трёх точках не учитывает
скругление". On the row's "..." region (a rounded plate with its own
``corner_radii``) the ripple filled the region's RECT, so its square corners
painted outside the rounded plate — the background had already rounded them
away, the wave had not.

The contract: ``RippleLayer`` clips to the same path ``BackgroundLayer``
fills — the widget capsule (per-corner ``corner_radii``), then the region's
own rounded rect when it has ``corner_radii``, else its ``path_fn`` path, else
the fill-only path, and only then a plain rect. The wave's geometry (centre,
radius growth, alpha) is not what these tests pin; only what it is painted
into.

Every test paints offscreen through the real layer pipeline, so a body of
``pass`` fails on the assertions, not on a missing window.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath

from sli_ui_toolkit.ui.widgets.buttons.layers.ripple import RippleEffect
from sli_ui_toolkit.widgets import Button, ButtonRegion, HorizontalSplit


#: What the surrounding surface looks like before the button paints on it.
SURROUND = QColor("#f0f0f0")
#: Opaque region fills so "painted" and "not painted" are unambiguous.
BLUE = QColor("#204060")
GREEN = QColor("#206040")


def _button(
    regions: list[ButtonRegion],
    *,
    size: tuple[int, int] = (120, 36),
    **kwargs,
) -> Button:
    button = Button(regions=regions, size=size, **kwargs)
    button.resize(*size)
    return button


def _paint(button: Button) -> QImage:
    image = QImage(button.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(SURROUND)
    painter = QPainter(image)
    try:
        button._painter.paint(button._make_context(painter))
    finally:
        painter.end()
    return image


def _ripple(button: Button, region_id: str) -> RippleEffect:
    ripple = button._controller.ripple(region_id)
    assert ripple is not None, f"no ripple for region {region_id!r}"
    return ripple


def _paint_full_ripple(
    button: Button, region_id: str, point: tuple[float, float]
) -> QImage:
    """Paint with the region's wave at full progress and peak alpha."""
    ripple = _ripple(button, region_id)
    ripple.trigger(QPointF(*point))
    ripple._timer.stop()
    # progress() == 1 and wave_alpha() == 1: the fade-out starts only after
    # the expansion phase ends.
    ripple._elapsed = ripple.expand_ms()
    return _paint(button)


def _corners(image: QImage, inset: int = 1) -> list[QColor]:
    w, h = image.width(), image.height()
    return [
        image.pixelColor(inset, inset),
        image.pixelColor(w - 1 - inset, inset),
        image.pixelColor(inset, h - 1 - inset),
        image.pixelColor(w - 1 - inset, h - 1 - inset),
    ]


# ---------------------------------------------------------------- region shape


def test_rounded_region_ripple_leaves_the_corners_unpainted(qapp):
    """A region with corner_radii must not paint the wave into its corners."""
    button = _button(
        [ButtonRegion(id="dots", corner_radii=(8, 8, 8, 8), override_bg_color=BLUE)],
        corner_radius=0,
    )
    image = _paint_full_ripple(button, "dots", (60, 18))

    for x, y in ((1, 1), (image.width() - 2, 1), (1, image.height() - 2),
                 (image.width() - 2, image.height() - 2)):
        pixel = image.pixelColor(x, y)
        assert pixel.name() == SURROUND.name(), (
            f"corner pixel ({x},{y}) is {pixel.name()}: the wave painted outside "
            "the region's rounded plate"
        )
    # Non-vacuous: the wave is there, just clipped to the plate.
    assert image.pixelColor(60, 18).name() != SURROUND.name()


def test_square_region_ripple_does_paint_the_corners(qapp):
    """The same button with square corners paints them — the test is not vacuous."""
    button = _button(
        [ButtonRegion(id="dots", corner_radii=(0, 0, 0, 0), override_bg_color=BLUE)],
        corner_radius=0,
    )
    image = _paint_full_ripple(button, "dots", (60, 18))

    for x, y in ((1, 1), (image.width() - 2, 1), (1, image.height() - 2),
                 (image.width() - 2, image.height() - 2)):
        pixel = image.pixelColor(x, y)
        assert pixel.name() != SURROUND.name(), (
            f"corner pixel ({x},{y}) stayed the surround colour on a square "
            "region — the wave never painted there"
        )


def test_multi_region_clip_follows_the_region_not_the_widget(qapp):
    """One square half and one rounded half: only the rounded half keeps clean corners."""
    button = _button(
        [
            ButtonRegion(
                id="play",
                corner_radii=(0, 0, 0, 0),
                override_bg_color=GREEN,
                weight=1.0,
            ),
            ButtonRegion(
                id="dots",
                corner_radii=(10, 10, 10, 10),
                override_bg_color=BLUE,
                weight=1.0,
            ),
        ],
        split=HorizontalSplit(),
        corner_radius=0,
    )
    # The widget capsule is square, so a clean right corner can only come from
    # the region's own radii.
    assert button._corner_radii_px is None
    rects = button._controller.rects
    # The rounded region owns the widget's right edge (HorizontalSplit's last
    # span ends one past the rect, Qt's inclusive-right convention).
    assert rects["dots"].left() == 60.0
    assert rects["dots"].right() >= button.width() - 1

    _paint_full_ripple(button, "play", (30, 18))
    image = _paint_full_ripple(button, "dots", (90, 18))

    left_top = image.pixelColor(1, 1)
    left_bottom = image.pixelColor(1, image.height() - 2)
    right_top = image.pixelColor(image.width() - 2, 1)
    right_bottom = image.pixelColor(image.width() - 2, image.height() - 2)

    assert left_top.name() != SURROUND.name()
    assert left_bottom.name() != SURROUND.name()
    assert right_top.name() == SURROUND.name(), (
        f"rounded region corner ({image.width() - 2},1) is {right_top.name()}: "
        "the wave ignored the region's corner radii"
    )
    assert right_bottom.name() == SURROUND.name(), (
        f"rounded region corner ({image.width() - 2},{image.height() - 2}) is "
        f"{right_bottom.name()}: the wave ignored the region's corner radii"
    )
    # The rounded half still got its wave.
    assert image.pixelColor(90, 18).name() != SURROUND.name()


def test_widget_corner_radii_clip_the_whole_widget_ripple(qapp):
    """Per-corner widget radii bound the wave, not the uniform corner_radius."""
    button = _button(
        [ButtonRegion(id="_main", override_bg_color=BLUE)],
        corner_radii=(20, 0, 0, 0),
    )
    # The uniform fallback is much smaller than the declared radii, so a clip
    # taken from it would paint outside the rounded top-left corner.
    assert button._corner_radius_px < 20

    image = _paint_full_ripple(button, "_main", (60, 18))

    # (4,1) is inside the widget but outside a radius-20 top-left arc, and
    # inside a radius-5 one: it can only stay clean through the declared radii.
    assert image.pixelColor(4, 1).name() == SURROUND.name()
    assert image.pixelColor(1, 4).name() == SURROUND.name()
    # The square top-right corner is painted.
    assert image.pixelColor(image.width() - 2, 1).name() != SURROUND.name()


# ---------------------------------------------------------------- custom path


def test_path_fn_region_clips_the_ripple_to_its_path(qapp):
    """A path region's wave stays inside the path, not its bounding rect."""
    path = QPainterPath()
    path.addEllipse(20, 6, 80, 24)
    button = _button(
        [ButtonRegion(id="ring", path_fn=lambda _rect: path, override_bg_color=BLUE)],
        corner_radius=0,
    )
    rest = _paint(button)
    image = _paint_full_ripple(button, "ring", (60, 18))

    # Inside the widget, outside the ellipse — the wave must not reach them.
    for x, y in ((2, 2), (60, 2), (2, 33), (117, 33)):
        before = rest.pixelColor(x, y)
        after = image.pixelColor(x, y)
        assert after.name() == before.name(), (
            f"({x},{y}) changed from {before.name()} to {after.name()}: the wave "
            "painted outside the region's path"
        )
    # Non-vacuous: the same wave is visible inside the path.
    assert image.pixelColor(60, 18).name() != rest.pixelColor(60, 18).name()
