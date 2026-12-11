"""Masked fields must measure what they PAINT.

In password mode the widget draws ``"\\u2022" * len(text)``; a bullet's advance
differs from the real characters', so any geometry computed on the model text
puts the caret and the selection highlight beside the dots. Measured in the
live app on 2026-10-25: the API-key field showed the selection drawn to the
right of the bullets, offset by exactly the width difference.

The test paints the selection into a transparent pixmap and compares the
highlight's right edge with the two candidate metrics.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QPainter, QPixmap

from sli_ui_toolkit.ui.widgets.atomic.custom_line_edit import CustomLineEdit

WIDTH, HEIGHT = 400, 30


def _right_edge_of_paint(line_edit: CustomLineEdit, paint) -> int:
    pixmap = QPixmap(WIDTH, HEIGHT)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    try:
        paint(painter, QRect(0, 0, WIDTH, HEIGHT))
    finally:
        painter.end()
    image = pixmap.toImage()
    right = -1
    for x in range(WIDTH):
        for y in range(HEIGHT):
            if image.pixelColor(x, y).alpha() > 0:
                right = x
                break
    return right


def _masked_field(qapp, *, selection):
    field = CustomLineEdit()
    field.setText("MMMMMMMMMM")
    field.setEchoMode(field.EchoMode.Password)
    field._selection_bounds = lambda: selection  # type: ignore[method-assign]
    field._text_start_x = lambda rect, for_width=None: 0.0  # type: ignore[method-assign]
    field.hasFocus = lambda: True  # type: ignore[method-assign]
    return field


def _distinct_advances(masked_field) -> tuple[int, int]:
    """The (bullet, model-text) advances the fixture needs, or a reasoned skip.

    The whole file compares "measured on the bullets" against "measured on the
    model text"; with one advance for both, the two candidates cannot be told
    apart and the test would prove nothing. Measured Windows 11 / PySide6 6.8
    (2026-12-11): ``'\\u2022' * 10`` and ``'M' * 10`` both advanced 120 px, so
    the fixture's premise - not the widget - was unmet.
    """
    fm = masked_field.fontMetrics()
    bullet_width = fm.horizontalAdvance("\u2022" * len(masked_field.text()))
    text_width = fm.horizontalAdvance(masked_field.text())
    if abs(bullet_width - text_width) <= 3:
        pytest.skip(
            f"this host's font gives the bullet and the model text the same "
            f"advance ({bullet_width} px vs {text_width} px); a font whose bullet "
            f"advance differs restores the check"
        )
    return bullet_width, text_width


@pytest.fixture
def selected_field(qapp):
    return _masked_field(qapp, selection=(0, 10))


@pytest.fixture
def unselected_field(qapp):
    return _masked_field(qapp, selection=None)


def test_password_selection_highlight_matches_the_painted_bullets(selected_field):
    masked_field = selected_field
    bullet_width, text_width = _distinct_advances(masked_field)

    right = _right_edge_of_paint(masked_field, masked_field._paint_selection)

    assert abs(right - bullet_width) <= 2, (
        f"highlight ends at {right}px, the painted bullets end at {bullet_width}px"
    )
    assert abs(right - text_width) > 3, (
        "the highlight is measured on the model text again — it will sit beside the dots"
    )


def test_password_caret_sits_on_the_painted_bullets(unselected_field):
    masked_field = unselected_field
    masked_field._cursor = len(masked_field.text())
    bullet_width, text_width = _distinct_advances(masked_field)

    right = _right_edge_of_paint(masked_field, masked_field._paint_caret)

    assert abs((right + 1) - bullet_width) <= 3, (
        f"caret lands at {right}px, the painted bullets end at {bullet_width}px"
    )
    assert abs((right + 1) - text_width) > 3
