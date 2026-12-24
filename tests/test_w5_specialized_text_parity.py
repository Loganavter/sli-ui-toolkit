"""Frozen before/after pixel parity for the W5 specialized-text conversions.

Goldens in ``tests/fixtures/w5`` were captured from the pre-W5 tree with
``tests/w5_golden_capture.py``; this suite re-renders the same scenarios at
``UiScale`` 1.0 and 1.5 in both themes and requires identical raster output.
"""

from __future__ import annotations

import pytest
from PySide6.QtGui import QColor, QImage

from tests.w5_golden_capture import (
    CAPTURE_RASTER_FINGERPRINT,
    FIXTURES,
    raster_fingerprint,
    render_all,
)


def _diff_pixels(a: QImage, b: QImage, tolerance: int = 1) -> int:
    assert a.size() == b.size(), (a.size(), b.size())
    count = 0
    for y in range(a.height()):
        for x in range(a.width()):
            ca, cb = a.pixelColor(x, y), b.pixelColor(x, y)
            if any(
                abs(getattr(ca, ch)() - getattr(cb, ch)()) > tolerance
                for ch in ("red", "green", "blue", "alpha")
            ):
                count += 1
    return count


@pytest.fixture(scope="module")
def frozen_goldens() -> dict[str, QImage]:
    images: dict[str, QImage] = {}
    for path in sorted(FIXTURES.glob("*.png")):
        image = QImage(str(path))
        assert not image.isNull(), path
        images[path.stem] = image
    assert len(images) == 32
    return images


@pytest.fixture(scope="module")
def rendered() -> dict[str, QImage]:
    current = raster_fingerprint()
    if current != CAPTURE_RASTER_FINGERPRINT:
        pytest.skip(
            "frozen goldens were captured with the host reference font raster "
            f"({CAPTURE_RASTER_FINGERPRINT}); this host resolves {current}"
        )
    return render_all()


@pytest.mark.parametrize("key", sorted(FIXTURES.glob("*.png")))
def test_w5_paint_matches_frozen_golden(key, frozen_goldens, rendered) -> None:
    name = key.stem
    got = rendered[name]
    expected = frozen_goldens[name]
    diff = _diff_pixels(got, expected)
    assert diff == 0, f"{name}: {diff} pixel(s) differ from frozen golden"
