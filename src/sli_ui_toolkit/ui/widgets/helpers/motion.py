"""Generic animation-duration policy for toolkit motion.

Maps Qt's style hint for widget animation duration onto a caller's budget,
clamped to a min/max window. A hint of zero or less means the platform or
desktop requests no animation.

Provenance: extracted from the tile deck's motion policy (2026-12-29).
"""

from __future__ import annotations

from PySide6.QtWidgets import QApplication, QStyle

_STYLE_REFERENCE_MS = 200


def _validate_bounds(min_ms: int, max_ms: int) -> None:
    if min_ms < 0 or max_ms < 0:
        raise ValueError("animation duration bounds must be non-negative")
    if min_ms > max_ms:
        raise ValueError(f"min_ms ({min_ms}) must not exceed max_ms ({max_ms})")


def motion_duration_from_hint(
    hint: int,
    reference_ms: int = 360,
    *,
    min_ms: int = 320,
    max_ms: int = 400,
) -> int:
    """Scale a style animation hint to a duration in milliseconds.

    Returns 0 when hint <= 0 (animations disabled). Otherwise the hint's ratio
    to Qt's 200 ms desktop reference is applied to reference_ms, rounded to
    the nearest integer and clamped to [min_ms, max_ms]. Negative or inverted
    bounds raise ValueError, including when hint <= 0.
    """
    _validate_bounds(min_ms, max_ms)
    if hint <= 0:
        return 0
    scaled = int(round(hint * reference_ms / float(_STYLE_REFERENCE_MS)))
    return max(min_ms, min(max_ms, scaled))


def motion_duration_ms(
    reference_ms: int = 360,
    *,
    min_ms: int = 320,
    max_ms: int = 400,
) -> int:
    """Read Qt's animation-duration style hint and map it to a budget in ms.

    Falls back to the 200 ms desktop reference when the style cannot be read.
    """
    try:
        hint = int(
            QApplication.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration)
        )
    except Exception:
        hint = _STYLE_REFERENCE_MS
    return motion_duration_from_hint(hint, reference_ms, min_ms=min_ms, max_ms=max_ms)
