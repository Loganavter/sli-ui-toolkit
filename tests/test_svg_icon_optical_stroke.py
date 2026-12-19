"""Optical minimum physical stroke for SVG icons at 100% Windows scaling.

The toolkit was developed/tested on Wayland at 125-200%, where a 1.0-unit stroke in a 16-20 px box rasterizes at
>=1 physical px and stays crisp. At Windows DPR 1 the same glyph is 0.67-0.83 px and Qt's SVG antialiasing turns it
into pale grey. The engine keeps the host's stated weight on high-DPI and raises it optically only when the physical
raster is too small, capped at the shipped Feather 2.0.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QImage

from sli_ui_toolkit.ui.services import svg_icon


@pytest.fixture()
def stated_stroke():
    previous = svg_icon.ICON_STROKE_WIDTH
    svg_icon.set_icon_stroke_width(1.0)
    try:
        yield
    finally:
        svg_icon.set_icon_stroke_width(previous)


def test_optical_stroke_keeps_one_unit_on_high_dpi_and_raises_it_on_small_rasters(stated_stroke):
    assert svg_icon.stroke_width_for_size(20) == pytest.approx(1.3 * 24.0 / 20.0)
    assert svg_icon.stroke_width_for_size(24) == pytest.approx(1.3)
    assert svg_icon.stroke_width_for_size(38) == pytest.approx(1.0), "Wayland 125%+/DPR 2 keeps the stated weight"
    assert svg_icon.stroke_width_for_size(100) == pytest.approx(1.0)
    assert svg_icon.stroke_width_for_size(None) == pytest.approx(1.0)
    svg_icon.set_icon_stroke_width(None)
    assert svg_icon.stroke_width_for_size(20) is None, "unstated weight keeps whatever each SVG file says"


def test_a_small_zoom_glyph_reaches_full_alpha_at_one_x(tmp_path, qapp, stated_stroke):
    zoom = tmp_path / "zoom-in.svg"
    zoom.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" '
        'stroke="white" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
        '<circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line>'
        '<line x1="11" y1="8" x2="11" y2="14"></line><line x1="8" y1="11" x2="14" y2="11"></line></svg>',
        encoding="utf-8",
    )
    icon = svg_icon.weighted_icon(str(zoom))
    pixmap = icon.pixmap(QSize(20, 20), 1.0)
    assert (pixmap.width(), pixmap.height()) == (20, 20)
    image = pixmap.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
    alphas = [image.pixelColor(x, y).alpha() for y in range(20) for x in range(20)]
    assert max(alphas) >= 250, f"20 px zoom glyph fades out at 1x (max alpha {max(alphas)} of 255)"
    assert sum(1 for a in alphas if a >= 160) >= 45, "the 20 px zoom glyph has too few solid stroke pixels"


def test_a_large_glyph_keeps_the_stated_stroke_weight(tmp_path, qapp, stated_stroke):
    """At 40 px physical the base 1.0 stroke is already 1.67 physical px, so the optical rule must not thicken it."""
    svg = tmp_path / "zoom-in.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" '
        'stroke="white" stroke-width="2"><circle cx="11" cy="11" r="8"></circle>'
        '<line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>',
        encoding="utf-8",
    )
    small = svg_icon.weighted_icon(str(svg)).pixmap(QSize(20, 20), 1.0).toImage()
    large = svg_icon.weighted_icon(str(svg)).pixmap(QSize(40, 40), 1.0).toImage()
    small_ink = sum(small.pixelColor(x, y).alpha() for y in range(20) for x in range(20))
    large_ink = sum(large.pixelColor(x, y).alpha() for y in range(40) for x in range(40))
    # 4x area at 2x linear size; a 1.0 stroke on 40 px has less relative ink than the optically thickened 20 px box.
    assert large_ink < 4.0 * small_ink * 0.95
