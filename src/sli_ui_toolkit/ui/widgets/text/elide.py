"""The one elision decision shared by painted text and its tooltip.

A tooltip that says "this label is cut" and the painter that draws the
ellipsis used to be computed from two separate ``QFontMetrics`` calls. At a
fractional ``UiScale`` the two could disagree: the row looked complete while
its tooltip still claimed the full text, or the reverse. Both answers now
come from :func:`elide_to_width`, so a caller cannot ask only one of them.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontMetrics

#: The single ellipsis glyph the elision rule appends; widgets never carry their own copy.
_ELLIPSIS = "…"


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


def elide_spans_to_width(
    spans: Sequence[Any],
    font: QFont,
    width: int,
) -> tuple[Any, ...]:
    """Return styled inline spans clipped to *width* with a trailing ellipsis.

    The width decision and the visible prefix come from :func:`elide_to_width`;
    this only maps that prefix back onto the span runs and appends the same
    ellipsis to the last kept run. Rich rows therefore share the plain-text
    elision rule instead of measuring and slicing their own copy.
    """
    from sli_ui_toolkit.ui.widgets.text.engine.markdown import InlineKind, InlineSpan

    runs = tuple(spans)
    plain = "".join(span.text for span in runs)
    shown, elided = elide_to_width(plain, font, width, Qt.TextElideMode.ElideRight)
    if not elided:
        return runs
    prefix = shown[: -len(_ELLIPSIS)] if shown.endswith(_ELLIPSIS) else shown
    remaining = len(prefix)
    kept: list[Any] = []
    for span in runs:
        if remaining <= 0:
            break
        chunk = span.text[:remaining]
        if chunk:
            kept.append(replace(span, text=chunk))
            remaining -= len(chunk)
    while kept and not kept[-1].text.rstrip():
        kept.pop()
    if not kept:
        return (InlineSpan(InlineKind.TEXT, _ELLIPSIS),)
    last = kept[-1]
    kept[-1] = replace(last, text=last.text.rstrip() + _ELLIPSIS)
    return tuple(kept)


__all__ = ["elide_spans_to_width", "elide_to_width"]
