"""ComboBox owns its design height and can cap its width to the row and pane.

Two host regressions pinned here:

- HEIGHT: a host maximum-size pass (``setMaximumSize``/``setMaximumHeight``
  below ``BASE_HEIGHT``) must not leave the field shorter than its scaled
  design height, and a live ``UiScale`` change must restore the scaled height.
- WIDTH: ``fit_width`` / ``cap_to_row`` caps the field at
  ``min(row room, enclosing QAbstractScrollArea viewport room)`` and follows
  the row/pane on Resize / Show / LayoutRequest. The measured failure had two
  forms: a scrollbar appearing shrank the viewport (478 -> 470) while the row
  stayed 438 and the field stayed 478 (clipped at the column edge); and a
  page re-show re-laid the row wider, ratcheting the field to 486 and never
  shrinking back. With the mode off, geometry is unchanged.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from sli_ui_toolkit.managers import UiScale, scaled_px
from sli_ui_toolkit.widgets import ComboBox

LONG_VALUES = [
    "Полное очень длинное описание режима масштабирования видео и кадра целиком",
    "Сбалансированное очень длинное описание режима для проверки ширины поля",
    "Производительное очень длинное описание режима для проверки ширины поля",
]


def _settle(app: QApplication, rounds: int = 8) -> None:
    for _ in range(rounds):
        app.processEvents()


@pytest.fixture(autouse=True)
def _reset_scale():
    UiScale.get_instance().set_factor(1.0)
    yield
    UiScale.get_instance().set_factor(1.0)


# -------- HEIGHT: ComboBox owns scaled BASE_HEIGHT --------


@pytest.mark.parametrize("factor", [1.0, 1.5, 2.0])
def test_combo_height_is_scaled_design_height_after_construction(qapp, factor):
    UiScale.get_instance().set_factor(factor)
    _settle(qapp)
    combo = ComboBox()
    assert combo.height() == scaled_px(combo.BASE_HEIGHT)
    assert combo.minimumHeight() >= scaled_px(combo.BASE_HEIGHT)
    combo.deleteLater()


@pytest.mark.parametrize("factor", [1.0, 1.5])
def test_host_maximum_size_pass_cannot_leave_combo_below_design_height(qapp, factor):
    UiScale.get_instance().set_factor(factor)
    _settle(qapp)
    combo = ComboBox()
    expected = scaled_px(combo.BASE_HEIGHT)

    combo.setMaximumHeight(4)
    assert combo.height() == expected
    assert combo.maximumHeight() >= expected

    combo.setMinimumSize(0, 0)
    combo.setMaximumSize(200, 4)
    assert combo.height() == expected
    assert combo.maximumHeight() >= expected

    combo.resize(200, 4)
    assert combo.height() == expected

    combo.setGeometry(10, 10, 200, 4)
    assert combo.height() == expected

    combo.ensure_design_height()
    assert combo.height() == expected
    combo.deleteLater()


def test_live_scale_change_restores_scaled_design_height_after_host_max_pass(qapp):
    combo = ComboBox()
    combo.setMinimumSize(0, 0)
    combo.setMaximumSize(200, 8)
    assert combo.height() == scaled_px(combo.BASE_HEIGHT)

    UiScale.get_instance().set_factor(1.5)
    _settle(qapp)
    expected = scaled_px(combo.BASE_HEIGHT)
    assert combo.height() == expected
    assert combo.maximumHeight() >= expected

    combo.setMaximumSize(200, 10)
    assert combo.height() == expected
    combo.deleteLater()


# -------- WIDTH: fit_width / cap_to_row follows row and pane room --------


def _scroll_host(
    qtbot,
    *,
    row_width: int,
    items: list[str] | None = None,
    fit_width: bool = False,
    initial_fixed_width: int | None = None,
    scroll_width: int = 478,
    tall: bool = False,
):
    app = QApplication.instance()
    _settle(app)
    scroll = QScrollArea()
    qtbot.addWidget(scroll)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    content = QWidget()
    content_layout = QVBoxLayout(content)
    content_layout.setContentsMargins(0, 0, 0, 0)
    content_layout.setSpacing(0)

    row = QWidget()
    row.setFixedWidth(row_width)
    row_layout = QHBoxLayout(row)
    row_layout.setContentsMargins(0, 0, 0, 0)
    row_layout.setSpacing(0)

    combo = ComboBox(row, fit_width=fit_width)
    combo.addItems(items or LONG_VALUES)
    row_layout.addWidget(combo, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    content_layout.addWidget(row, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    if tall:
        filler = QWidget()
        filler.setFixedHeight(2000)
        content_layout.addWidget(filler)
    else:
        content_layout.addStretch(1)

    scroll.setWidget(content)
    if initial_fixed_width is not None:
        combo.setFixedWidth(initial_fixed_width)
    scroll.resize(scroll_width, 400)
    scroll.show()
    qtbot.waitExposed(scroll)
    _settle(app)
    return app, scroll, content, row, combo


def _field_fits_widget_and_row(combo: ComboBox, row: QWidget, viewport: QWidget) -> None:
    field = combo.field_rect()
    assert field.width() == combo.width()
    assert combo.width() <= row.width()
    origin = combo.mapTo(row, QPoint(0, 0))
    assert origin.x() + field.width() <= row.width()
    pane_origin = combo.mapTo(viewport, QPoint(0, 0))
    assert pane_origin.x() + field.width() <= viewport.width()


def test_fit_width_caps_to_row_when_scrollbar_shrinks_viewport(qtbot):
    app, scroll, content, row, combo = _scroll_host(
        qtbot,
        row_width=438,
        fit_width=True,
        initial_fixed_width=478,
    )
    # Model the measured state: row is 438 wide, the old cap left the field
    # at 478. Enabling the mode caps it to the row, not the wider pane.
    assert row.width() == 438
    assert combo.width() == 438
    _field_fits_widget_and_row(combo, row, scroll.viewport())

    initial_viewport = scroll.viewport().width()
    # "Enabling upscale" adds content tall enough to show the vertical
    # scrollbar: the viewport shrinks while the row keeps its width.
    filler = QWidget()
    filler.setFixedHeight(2000)
    layout = content.layout()
    assert layout is not None
    layout.addWidget(filler)
    _settle(app)

    assert scroll.viewport().width() < initial_viewport
    assert row.width() == 438
    expected = min(row.width(), scroll.viewport().width())
    assert combo.width() == expected
    _field_fits_widget_and_row(combo, row, scroll.viewport())


def test_fit_width_follows_viewport_when_row_is_wider_than_pane(qtbot):
    app, scroll, content, row, combo = _scroll_host(
        qtbot,
        row_width=700,
        fit_width=True,
        initial_fixed_width=478,
    )
    initial_viewport = scroll.viewport().width()
    assert combo.width() <= min(row.width(), initial_viewport)
    assert combo.width() == initial_viewport

    # A host resize narrows the pane; the wide row must not keep the old cap.
    scroll.resize(initial_viewport - 30, 400)
    _settle(app)
    narrowed = scroll.viewport().width()
    assert narrowed < initial_viewport
    assert combo.width() == min(row.width(), narrowed)
    _field_fits_widget_and_row(combo, row, scroll.viewport())


def test_fit_width_does_not_ratchet_when_row_relays_wider_after_settings_return(qtbot):
    app, scroll, _content, row, combo = _scroll_host(
        qtbot,
        row_width=438,
        fit_width=True,
        initial_fixed_width=478,
    )
    assert combo.width() == 438
    natural = combo.sizeHint().width()
    assert natural > 438, "fixture must have content wider than the row"

    # Return from Settings: the page hides, the row re-lays +8 px wider, then
    # reappears. The cap must follow the current room, never take the old
    # width as a new floor.
    scroll.hide()
    _settle(app)
    row.setFixedWidth(446)
    row.updateGeometry()
    _settle(app)
    scroll.show()
    qtbot.waitExposed(scroll)
    _settle(app)
    assert combo.width() <= min(row.width(), scroll.viewport().width())
    assert combo.width() <= 446
    assert combo.width() < natural

    # The row settles back to its original width; the field shrinks back.
    row.setFixedWidth(438)
    row.updateGeometry()
    _settle(app)
    assert combo.width() == min(438, scroll.viewport().width())
    assert combo.width() == 438
    assert combo.width() < natural
    _field_fits_widget_and_row(combo, row, scroll.viewport())


def test_fit_width_off_leaves_geometry_unchanged(qtbot):
    app, scroll, _content, row, combo = _scroll_host(
        qtbot,
        row_width=438,
        fit_width=False,
        initial_fixed_width=478,
    )
    assert combo.fitWidth() is False
    hint = combo.sizeHint()
    min_hint = combo.minimumSizeHint()
    assert combo.width() == 478
    assert hint == combo.sizeHint()
    assert min_hint == combo.minimumSizeHint()

    row.setFixedWidth(446)
    row.updateGeometry()
    scroll.resize(400, 400)
    _settle(app)
    # No event-following path was armed: the host width stays as the host set it.
    assert combo.width() == 478
    assert combo.field_rect().width() == 478
    assert combo.sizeHint() == hint
    assert combo.minimumSizeHint() == min_hint


def test_fit_width_aliases_toggle_the_same_mode(qtbot):
    app, scroll, _content, _row, combo = _scroll_host(
        qtbot,
        row_width=438,
        fit_width=False,
        initial_fixed_width=478,
    )
    assert combo.fit_width() is False
    assert combo.capToRow() is False

    combo.setCapToRow(True)
    _settle(app)
    assert combo.capToRow() is True
    assert combo.fitWidth() is True
    assert combo.width() == 438

    combo.set_cap_to_row(False)
    _settle(app)
    assert combo.cap_to_row() is False
    assert combo.fit_width() is False


@pytest.mark.parametrize("factor", [1.0, 1.5])
def test_maximum_contents_length_caps_width_hint_without_touching_items(qapp, factor):
    from PySide6.QtGui import QFontMetrics

    from sli_ui_toolkit.managers import paint_font
    from sli_ui_toolkit.widgets import measure_text_width

    UiScale.get_instance().set_factor(factor)
    _settle(qapp)
    combo = ComboBox()
    long_text = "2x_ModernSpanimationV1.pth"
    short_text = "4x_Nomos2.pth"
    combo.addItems([long_text, short_text])
    full = combo.sizeHint().width()

    combo.setMaximumContentsLength(20)
    capped = combo.sizeHint().width()
    fm = QFontMetrics(paint_font(combo))
    expected = (
        measure_text_width(fm, long_text[:20])
        + scaled_px(combo.TEXT_HORIZONTAL_PADDING)
        + scaled_px(combo.ARROW_AREA)
    )
    assert capped == expected
    assert capped < full
    assert combo.itemText(0) == long_text
    assert combo.itemText(1) == short_text

    combo.setMaximumContentsLength(30)
    assert combo.sizeHint().width() == full
    combo.setMaximumContentsLength(0)
    assert combo.sizeHint().width() == full


def test_maximum_contents_length_leaves_short_lists_at_their_content_width(qapp):
    combo = ComboBox()
    combo.addItems(["mkv", "mp4"])
    full = combo.sizeHint().width()
    combo.setMaximumContentsLength(20)
    assert combo.sizeHint().width() == full
