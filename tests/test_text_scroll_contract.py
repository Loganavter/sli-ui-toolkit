"""``TextScrollArea`` speaks the same anchor/copy protocol as ``Text``.

One contract for the two surfaces (text-refactor shared interface):

* ``scroll_to_anchor(anchor) -> int | None`` - the same content y ``Text``
  reports, ``None`` when the anchor is unknown, and the host performs the
  scroll;
* ``copy() -> bool`` - the surface's canonical copy (clipboard + the selection
  gesture ends);
* ``selected(*, as_source=False) -> str`` - visible plain text, or the source
  markdown slice in document mode.

These fail on the pre-change tree: the host's ``scroll_to_anchor`` returned
``bool`` (``False`` for an unknown anchor, so "missing" and "y == 0" could not
be told apart) and it exposed neither ``copy`` nor ``selected``.
"""

from __future__ import annotations

import pytest
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from sli_ui_toolkit.ui.widgets.composite.text_scroll import TextScrollArea

MD = (
    "## Title\n\n"
    + "\n\n".join(f"Paragraph {i} with enough words to wrap the pane." for i in range(40))
    + "\n\n### First {#first}\n\nfiller under first.\n\n### Second {#second}\n"
)

SHORT_MD = "- **one** — first.\n- **two** — second.\n"


def _area(qtbot, md: str = MD, *, mode: str = "document", size=(320, 180)) -> TextScrollArea:
    area = TextScrollArea("", mode=mode)
    qtbot.addWidget(area)
    area.resize(*size)
    area.show()
    QApplication.processEvents()
    if md:
        area.set_markdown(md)
    QApplication.processEvents()
    return area


# -- scroll_to_anchor --------------------------------------------------------


def test_anchor_returns_the_same_y_text_reports(qtbot):
    area = _area(qtbot)
    expected = area.text_widget.scroll_to_anchor("second")
    assert expected is not None

    returned = area.scroll_to_anchor("second")

    assert returned == expected
    # A bool is an int subclass; ``type is int`` is the falsifier against the
    # pre-change ``-> bool`` signature.
    assert type(returned) is int


def test_anchor_scrolls_the_host_to_that_y(qtbot):
    area = _area(qtbot)
    bar = area.verticalScrollBar()
    bar.setValue(0)
    assert bar.maximum() > 0, "the document must overflow the test viewport"

    y = area.scroll_to_anchor("first")

    assert y is not None
    assert y > 0
    QApplication.processEvents()
    assert bar.value() == min(y, bar.maximum())


def test_missing_anchor_is_none_and_moves_nothing(qtbot):
    area = _area(qtbot)
    bar = area.verticalScrollBar()
    area.scroll_to_anchor("second")
    QApplication.processEvents()
    before = bar.value()

    assert area.scroll_to_anchor("does-not-exist") is None
    assert bar.value() == before


def test_anchor_outside_document_mode_raises_like_text(qtbot):
    """The host forwards; it does not invent a second, softer answer."""
    area = TextScrollArea("line one\nline two", mode="code")
    qtbot.addWidget(area)

    with pytest.raises(RuntimeError):
        area.scroll_to_anchor("first")


# -- copy / selected ---------------------------------------------------------


def test_copy_returns_true_and_ends_the_selection(qtbot):
    area = _area(qtbot, SHORT_MD)
    area.text_widget.selectAll()
    expected = area.selected()
    assert expected
    QGuiApplication.clipboard().setText("<stale clipboard>")

    assert area.copy() is True

    assert QGuiApplication.clipboard().text() == expected
    assert area.selected() == ""


def test_copy_without_a_selection_returns_false(qtbot):
    area = _area(qtbot, SHORT_MD)
    QGuiApplication.clipboard().setText("<stale clipboard>")

    assert area.copy() is False

    assert QGuiApplication.clipboard().text() == "<stale clipboard>"


def test_selected_as_source_returns_the_markdown_slice(qtbot):
    area = _area(qtbot, SHORT_MD)
    area.text_widget.selectAll()

    visible = area.selected()
    source = area.selected(as_source=True)

    assert visible == area.text_widget.selectedText()
    assert source == area.text_widget.selected_markdown(
        area.text_widget.source_markdown()
    )
    assert "**" in source
    assert "**" not in visible


def test_selected_is_the_visible_text_outside_document_mode(qtbot):
    area = TextScrollArea("line one\nline two", mode="code")
    qtbot.addWidget(area)
    area.text_widget.selectAll()

    assert area.selected() == area.text_widget.selectedText()
    # No source document exists in code mode, so ``as_source`` is the visible
    # text too - never a silent empty answer.
    assert area.selected(as_source=True) == area.text_widget.selectedText()
