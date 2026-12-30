"""Shared accessible-description composition for roving-focus composite widgets.

A painted bar is one keyboard stop whose description states the roving target
before the static key legend. The two functions here own that composition so
every composite builds the same exact prefix/legend boundary.
"""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

_BASE_DESCRIPTION_ATTR = "_base_accessible_description"


def install_roving_accessible_description(
    widget: QWidget,
    base_description: str,
) -> None:
    """Store the static key legend on ``widget`` and install it as its description."""
    setattr(widget, _BASE_DESCRIPTION_ATTR, base_description)
    widget.setAccessibleDescription(base_description)


def update_roving_accessible_description(
    widget: QWidget,
    focus_label: str,
    name: str,
) -> None:
    """Set the description to ``"<focus_label>: <name>. "`` followed by the legend.

    An empty ``name`` clears the prefix and restores the bare legend.
    """
    base = getattr(widget, _BASE_DESCRIPTION_ATTR, "")
    prefix = f"{focus_label}: {name}. " if name else ""
    widget.setAccessibleDescription(f"{prefix}{base}")


__all__ = [
    "install_roving_accessible_description",
    "update_roving_accessible_description",
]
