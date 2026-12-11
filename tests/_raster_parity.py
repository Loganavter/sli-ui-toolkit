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
``test_marquee_perf`` differed in a single 1-px glyph column (238 of 255 in one
channel).

The helpers below let a test state the premise it needs and skip WITH the
measurement when the host cannot satisfy it. They never relax a tolerance: the
assertion still runs unchanged wherever the premise holds, and a regression on
such a host is caught exactly as before. What restores the contract where it is
skipped is a per-platform reference captured on that rasteriser (a digest or a
baseline image per platform).
"""

from __future__ import annotations

import sys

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
        if bytes(_render(text, probe_font).bits()) == reference_bits:
            return (
                f"this host's resolved font paints {samples[0]!r} and {text!r} "
                f"identically (no per-glyph coverage); a font with coverage for "
                f"these strings restores the contract"
            )
    return None
