"""Retained ``as_nav_row`` layout helper (legacy NavRowBuilder removed)."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from sli_ui_toolkit.managers import as_nav_row


def test_as_nav_row_wraps_bare_widget(qapp):
    widget = QLabel("row")
    row = as_nav_row(widget)
    assert row.layout().count() == 1
    assert widget.parentWidget() is row
    assert row.layout().itemAt(0).widget() is widget


def test_as_nav_row_adopts_layout(qapp):
    layout = QHBoxLayout()
    label = QLabel("inside")
    layout.addWidget(label)
    row = as_nav_row(layout)
    assert row.layout() is layout
    assert label.parentWidget() is row


def test_nav_row_builder_is_gone():
    import sli_ui_toolkit.managers as managers

    assert not hasattr(managers, "NavRowBuilder")
    assert "NavRowBuilder" not in managers.__all__
