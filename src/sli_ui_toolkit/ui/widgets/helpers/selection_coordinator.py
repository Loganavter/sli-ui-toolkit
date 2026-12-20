"""One active text selection across toolkit text surfaces.

Selecting text in one widget used to leave the previous widget's highlight
painted, so a code buffer and a rich-text pane could both show a selection at
the same time. Every selectable toolkit surface claims ownership when its
selection becomes non-empty and releases it when the selection clears; claiming
clears the previous owner through its public ``clear_selection()`` API (or the
private fallback for older surfaces).
"""

from __future__ import annotations

import weakref

_active_owner: weakref.ReferenceType | None = None
_clearing = False


def _clear_owner(owner: object) -> None:
    for name in ("clear_selection", "_clear_selection"):
        clear = getattr(owner, name, None)
        if callable(clear):
            try:
                clear()
            except RuntimeError:
                pass
            return


def claim_selection(owner: object) -> None:
    """Make *owner* the single active selection, clearing any previous one."""
    global _active_owner, _clearing
    if _clearing:
        return
    current = _active_owner() if _active_owner is not None else None
    if current is owner:
        return
    _active_owner = weakref.ref(owner)
    if current is None:
        return
    _clearing = True
    try:
        _clear_owner(current)
    finally:
        _clearing = False


def release_selection(owner: object) -> None:
    """Drop ownership if *owner* still holds it."""
    global _active_owner
    if _active_owner is None:
        return
    current = _active_owner()
    if current is None or current is owner:
        _active_owner = None


__all__ = ["claim_selection", "release_selection"]
