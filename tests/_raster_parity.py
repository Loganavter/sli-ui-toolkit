"""Why a byte-identity paint contract can or cannot hold on this host.

Some tests compare two paint paths pixel-for-pixel (a ``QTextLayout`` body
against ``QPainter.drawText``, a cached pixmap strip against the direct frame,
two translations of one row). That is a FreeType property, not a toolkit
property: the fontconfig/FreeType stack rounds the same glyph to the same bits
through both calls, while DirectWrite (Windows) positions glyphs on its own
subpixel grid and reports fractional ascent/descent, so the same text lands on
different antialiasing pixels.

Measured on Windows 11 / PySide6 6.8 / Python 3.13 (2026-12-11):
``test_console_engine_paint`` differed in the whole-image digest,
``test_marquee_strip_cache`` differed in a single 1-px glyph column (238 of 255 in one
channel).

The helpers below let a test state the premise it needs and skip WITH the
measurement when the host cannot satisfy it. They never relax a tolerance: the
assertion still runs unchanged wherever the premise holds, and a regression on
such a host is caught exactly as before. What restores the contract where it is
skipped is a per-platform reference captured on that rasteriser (a digest or a
baseline image per platform).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QFont, QImage, QPainter

_PROBE_WIDTH = 260
_PROBE_HEIGHT = 40


def pixel_parity_reason(measured: str) -> str | None:
    """The reason byte-identical pixels cannot be compared here, or ``None`` to assert.

    Only Windows is gated: it is the platform the premise was measured on. macOS
    has not been run, so it keeps the assertion - a red test there is the honest
    outcome and the remedy is the same per-platform reference.
    """
    if sys.platform != "win32":
        return None
    return (
        f"DirectWrite rasterises glyphs on a subpixel grid, so this byte-identity "
        f"contract is a reference of the FreeType stack ({measured}); a "
        f"per-platform digest/baseline image restores it"
    )


def _render(text: str, font: QFont) -> QImage:
    image = QImage(_PROBE_WIDTH, _PROBE_HEIGHT, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#ffffff"))
    painter = QPainter(image)
    painter.setFont(font)
    painter.setPen(QColor("#111111"))
    painter.drawText(QPointF(4.0, 26.0), text)
    painter.end()
    return image


def glyph_coverage_reason(*texts: str, font: QFont | None = None) -> str | None:
    """``None`` when different ASCII strings rasterise to different pixels.

    An "these pixels must differ" contract measures nothing on a host whose
    resolved font paints every string the same (a fallback/box-only face). This
    is a measurement of the HOST's font, not of the widget under test, so it
    cannot hide a product bug where the strings do paint differently.
    """
    probe_font = QFont(font) if font is not None else QFont()
    if probe_font.pixelSize() <= 0 and probe_font.pointSize() <= 0:
        probe_font.setPointSize(10)
    samples = texts or ("de:row.key", "ru:row.key")
    reference = _render(samples[0], probe_font)
    reference_bits = bytes(reference.bits())
    for text in samples[1:]:
        # Bind the rendered image to a local before reading its bits: on
        # PySide6 6.11 / Windows a temporary QImage is destroyed before the
        # memoryview from bits() is copied, so the comparison reads freed
        # memory and reports coverage that does not exist.
        candidate = _render(text, probe_font)
        if bytes(candidate.bits()) == reference_bits:
            return (
                f"this host's resolved font paints {samples[0]!r} and {text!r} "
                f"identically (no per-glyph coverage); a font with coverage for "
                f"these strings restores the contract"
            )
    return None

#: Where a per-rasteriser budget lives. One JSON per contract, named after the
#: test that owns it, so a captured number cannot drift onto another contract.
_BUDGET_ROOT = Path(__file__).resolve().parent / "fixtures" / "raster"


def rasteriser_profile() -> str:
    """The glyph rasteriser this host paints with: the fact a budget belongs to."""
    return "directwrite" if sys.platform == "win32" else "freetype"


def budget_path(name: str, profile: str | None = None) -> Path:
    """``tests/fixtures/raster/<profile>/<name>.json`` for one measured contract."""
    return _BUDGET_ROOT / (profile or rasteriser_profile()) / f"{name}.json"


def diff_budget(name: str, profile: str | None = None) -> dict[str, int] | None:
    """The captured numbers for this rasteriser, or ``None`` when none exist.

    A budget is a RATCHET: the test asserts the measurement stays at or below
    the captured value, so a regression on a platform that cannot be re-measured
    on demand is still caught. ``None`` means "this host has not been measured" -
    the caller keeps its old behaviour (assert where the premise holds, skip
    with the reason where it does not).
    """
    path = budget_path(name, profile)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return {key: int(value) for key, value in data.items() if isinstance(value, (int, float))}


def record_diff(name: str, values: dict[str, int], profile: str | None = None) -> Path:
    """Write this rasteriser's measured numbers; used by ``--capture-raster``."""
    path = budget_path(name, profile)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {key: int(value) for key, value in sorted(values.items())}
    payload["captured_by"] = rasteriser_profile()
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def differing_pixels(a: QImage, b: QImage) -> int:
    """How many pixels differ at all between two same-sized images."""
    assert (a.width(), a.height()) == (b.width(), b.height())
    count = 0
    for y in range(a.height()):
        for x in range(a.width()):
            if a.pixelColor(x, y) != b.pixelColor(x, y):
                count += 1
    return count
