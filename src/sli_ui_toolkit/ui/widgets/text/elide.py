"""The one elision decision shared by painted text and its tooltip.

A tooltip that says "this label is cut" and the painter that draws the
ellipsis used to be computed from two separate ``QFontMetrics`` calls. At a
fractional ``UiScale`` the two could disagree: the row looked complete while
its tooltip still claimed the full text, or the reverse. Both answers now
come from :func:`elide_to_width`, so a caller cannot ask only one of them.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontMetrics


def elide_to_width(
    text: str,
    font: QFont,
    width: int,
    mode: Qt.TextElideMode = Qt.TextElideMode.ElideRight,
) -> tuple[str, bool]:
    """Return ``(shown, elided)`` for ``text`` measured with ``font``.

    ``shown`` is exactly the string a painter must draw; ``elided`` says
    whether it was cut (the string a tooltip reveals is the caller's original
    ``text``, never ``shown``). Both come from the SAME decision — deriving
    "was it cut?" from a second measurement is what let the two drift apart.

    The fit test is ``horizontalAdvance <= width``: Qt's ``elidedText`` still
    cuts some strings whose advance exactly equals the limit (a glyph-fudge
    case the width hints deliberately allow for), and a fully fitting label
    must keep its whole text — that is the threshold ``Text``/``Label`` have
    always used and ``measure_text_width`` sizes against. ``width <= 0``
    keeps ``text`` and reports no elision: a not-yet-laid-out widget must not
    grow a tooltip. The mode is passed through unchanged so ``ElideMiddle``
    and ``ElideRight`` stay the callers' choice.
    """
    if not text or width <= 0:
        return text, False
    metrics = QFontMetrics(font)
    shown = text
    if metrics.horizontalAdvance(text) > width:
        shown = metrics.elidedText(text, mode, width)
    return shown, shown != text


__all__ = ["elide_to_width"]
