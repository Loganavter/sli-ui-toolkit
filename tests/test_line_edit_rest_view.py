"""A field at rest shows the BEGINNING of its value, not the tail of it.

Every page in the app builds its fields, fills them, and only then gets a width and
shows them; `setText` puts the caret at the end (as Qt's own line edit does), and the
offset derived from that caret used to survive the layout. Measured 2026-12-09 with a
668 px path first painted in a 495 px field: the visible slice started at 173 px, i.e.
the file name, never the directory.

The rule these tests pin: the view rests at the start until the CARET MOVES. Focus
alone does not scroll (Qt gives a freshly shown page's first field focus, so "focus
scrolls" would put the tail back), while a click, a key or `setCursorPosition` still
brings the caret into view exactly as before.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget

from sli_ui_toolkit.ui.widgets.atomic.custom_line_edit import CustomLineEdit

#: Long enough to overflow every width these tests use.
PATH = "/home/jorj/projects/REAL-Video-Enhancer/output/native1440_20s_with_a_long_tail_name.mkv"


def _build(qapp, *, width_at_fill: int = 120, width_at_show: int = 400):
    """The app's build order: create, fill, size, show - and let the page take focus."""
    host = QWidget()
    layout = QVBoxLayout(host)
    field = CustomLineEdit(host)
    layout.addWidget(field)
    field.resize(width_at_fill, 30)
    field.setText(PATH)
    field.resize(width_at_show, 30)
    host.show()
    qapp.processEvents()
    return host, field


def test_a_field_shown_after_being_filled_starts_at_its_first_character(qapp):
    host, field = _build(qapp)
    try:
        content = field._content_rect()
        assert field._h_offset == 0
        assert field._text_start_x(content) == content.left()
    finally:
        host.deleteLater()


def test_focus_alone_does_not_scroll_a_resting_field(qapp):
    """Qt focuses the first field of a shown page; that must not undo the rest view."""
    host, field = _build(qapp)
    try:
        field.setFocus()
        qapp.processEvents()
        assert field.hasFocus(), "the test needs the focus it is guarding"
        assert field._h_offset == 0
    finally:
        host.deleteLater()


def test_moving_the_caret_still_brings_it_into_view(qapp):
    host, field = _build(qapp)
    try:
        field.setFocus()
        field.setCursorPosition(len(PATH))
        qapp.processEvents()
        assert field._h_offset > 0, "the caret at the end is not in the view"

        field.setCursorPosition(0)
        qapp.processEvents()
        assert field._h_offset == 0
    finally:
        host.deleteLater()


def test_a_focused_field_kept_its_value_follows_it(qapp):
    """A field that is ALREADY focused when it is filled keeps the old behaviour."""
    host = QWidget()
    layout = QVBoxLayout(host)
    field = CustomLineEdit(host)
    layout.addWidget(field)
    host.show()
    field.setFocus()
    qapp.processEvents()
    try:
        field.setText(PATH)
        qapp.processEvents()
        assert field._h_offset > 0, "a focused field stopped following its caret"
        assert field.cursorPosition() == len(PATH)
    finally:
        host.deleteLater()


def test_narrowing_a_focused_field_keeps_the_caret_visible(qapp):
    host, field = _build(qapp)
    try:
        field.setFocus()
        field.setCursorPosition(len(PATH))
        qapp.processEvents()
        wide = field._h_offset
        field.resize(260, 30)
        qapp.processEvents()
        assert field._h_offset >= wide, "a resize threw the caret out of the view"
    finally:
        host.deleteLater()
