"""Row-widget helper retained for hosts that wrap a bare widget/layout.

The legacy row builder and section registration path was removed in L2c;
hosts declare canonical ``NavigationRegion(layout="rows", rows=...)`` entries
directly. ``as_nav_row`` stays as a small layout helper for wrapping a widget
or unparented layout in a row container.
"""

from __future__ import annotations

from PySide6.QtWidgets import QLayout, QVBoxLayout, QWidget


def as_nav_row(item: QWidget | QLayout) -> QWidget:
    """Wrap *item* (a widget or an unparented layout) in a thin row widget."""
    if isinstance(item, QWidget):
        row = QWidget()
        row_layout = QVBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.addWidget(item)
        return row
    row = QWidget()
    row.setLayout(item)
    return row


__all__ = ["as_nav_row"]
