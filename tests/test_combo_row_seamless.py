"""The dropdown row must CONTINUE the combo's trigger button, not sit on top of it.

Owner, 2026-12-01 (with screenshots): "у кнопки высота ячейки 31px, а в самом
комбобоксе если мерять по зоне ховера — 26px — 3px снизу и 2px сверху не
хватает. Это выглядит не как продолжение кнопки, а как интерфейс поверх...
зашили определенную высоту любой ячейки, а не руководствуемся бесшовностью
интерфейса". The number (31 / 33) is an observation from a build, not a constant
to copy: the row pitch must come from the trigger's LIVE drawn field height and
the hover wash must fill that whole cell.

Pinned here, at scale 1.0 / 1.5 / 2.0 and in both themes:

- ``_item_height()`` (the one value used by the field's row box and by
  ``RowPool.rebind(row_height=...)``) equals the trigger's drawn field height,
  and follows a host that resizes the trigger away from the design height;
- the painted hover band's top and bottom edge are the slot's own top and
  bottom — no fixed 1 px inset shrinking only the highlight (the asymmetry the
  owner measured as 2 px above / 3 px below);
- the current-index ring and the row label still fit inside the taller cell.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from contextlib import contextmanager

import pytest
from PySide6.QtCore import QRect, QRectF
from PySide6.QtGui import QFontMetrics, QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.managers import UiScale, scaled_px
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import paint_font
from sli_ui_toolkit.ui.widgets.buttons.painter import make_draw_context
from sli_ui_toolkit.ui.widgets.comboboxes._overlay import _SlotBgLayer
from sli_ui_toolkit.widgets import ComboBox

FACTORS = (1.0, 1.5, 2.0)
THEMES = ("light", "dark")


def _settle(app: QApplication, rounds: int = 8) -> None:
    for _ in range(rounds):
        app.processEvents()


@contextmanager
def _scale(factor: float):
    scale = UiScale.get_instance()
    previous = scale.factor()
    scale.set_factor(factor)
    try:
        yield
    finally:
        scale.set_factor(previous)


@contextmanager
def _theme(name: str):
    tm = ThemeManager.get_instance()
    app = QApplication.instance()
    previous = tm.get_current_theme()
    tm.set_theme(name, app, await_ripples=False)
    try:
        yield tm
    finally:
        tm.set_theme(previous, app, await_ripples=False)


def _open(qtbot, factor: float, *, extra_height: int = 0) -> tuple[QWidget, ComboBox]:
    """Host + combo with its popup open, at a live UiScale factor."""
    app = QApplication.instance()
    UiScale.get_instance().set_factor(factor)
    _settle(app)
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(700, 800)
    combo = ComboBox(parent=host)
    if extra_height:
        # A host that sizes the trigger itself: free its Button-imposed fixed
        # height so ``field_rect().height()`` really follows the resize.
        combo.setMinimumSize(0, 0)
        combo.setMaximumSize(16777215, 16777215)
    combo.resize(260, scaled_px(combo.BASE_HEIGHT) + extra_height)
    combo.move(20, 120)
    combo.addItems([f"item-{i}" for i in range(8)])
    combo.setMaxVisibleItems(4)
    combo.setCurrentIndex(0)
    host.show()
    qtbot.waitExposed(host)
    combo.showDropdown()
    _settle(app)
    assert combo._expanded and combo._overlay is not None and combo._overlay.isVisible()
    return host, combo


# -------- one height: the trigger's drawn field --------


@pytest.mark.parametrize("factor", FACTORS)
def test_row_pitch_is_the_trigger_fields_live_height(qtbot, factor):
    with _scale(factor):
        host, combo = _open(qtbot, factor)
        try:
            field_h = combo.field_rect().height()
            slot = combo.dropdown_row_widget(combo.currentIndex())
            assert slot is not None

            # One source: the field's row box, the shared _item_height() and
            # the pooled row's actual geometry are the SAME number.
            assert combo.field_row_rect().height() == field_h
            assert combo._item_height() == field_h
            assert slot.height() == field_h
            assert combo._overlay._item_height() == field_h
            assert combo._overlay._list_height() == combo.maxVisibleItems() * field_h
        finally:
            host.close()


def test_row_pitch_follows_a_host_that_resizes_the_trigger(qtbot):
    """The base is LIVE geometry; a design-height literal cannot pass this."""
    with _scale(1.0):
        extra = 17
        host, combo = _open(qtbot, 1.0, extra_height=extra)
        try:
            slot = combo.dropdown_row_widget(combo.currentIndex())
            assert slot is not None
            assert combo.field_rect().height() == scaled_px(combo.BASE_HEIGHT) + extra
            assert combo._item_height() == combo.field_rect().height()
            assert slot.height() == combo.field_rect().height()
        finally:
            host.close()


# -------- the highlight fills the cell --------


def _painted_hover_band(slot, tm) -> list[int]:
    """Render ONLY _SlotBgLayer and report its painted rows at the mid column.

    A real QPainter lays the layer down on a transparent QImage, so the result
    is the band a person actually sees, not a re-derivation of the formula.
    The mid column is far from the rounded corners, so its coverage is all or
    nothing — no antialiasing ambiguity at the top/bottom edges.
    """
    image = QImage(slot.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    try:
        ctx = make_draw_context(slot, painter)
        _SlotBgLayer().draw(ctx, tm)
    finally:
        painter.end()
    mid_x = image.width() // 2
    full = max(image.pixelColor(mid_x, y).alpha() for y in range(image.height()))
    assert full > 0, "the hover layer must actually paint something"
    return [
        y
        for y in range(image.height())
        if image.pixelColor(mid_x, y).alpha() == full
    ]


@pytest.mark.parametrize("factor", FACTORS)
@pytest.mark.parametrize("theme", THEMES)
def test_hover_band_fills_the_whole_row(qtbot, factor, theme):
    with _scale(factor), _theme(theme):
        host, combo = _open(qtbot, factor)
        try:
            slot = combo.dropdown_row_widget(combo.currentIndex())
            assert slot is not None
            painted = _painted_hover_band(slot, combo._theme)
            assert painted, "the wash must be painted"
            assert painted[0] == 0, f"{painted[0]} px missing above the wash"
            assert painted[-1] == slot.height() - 1, (
                f"{slot.height() - 1 - painted[-1]} px missing below the wash"
            )
            assert len(painted) == slot.height(), (
                "the hover band must cover the whole row, not a shorter fixed-height strip"
            )
        finally:
            host.close()


# -------- rows continue the trigger's TEXT, not only its height --------


@pytest.mark.parametrize("factor", FACTORS)
def test_the_row_paints_in_the_triggers_font(qtbot, factor):
    """A host that sizes its combo's text gets rows in the same size.

    The row is painted by `_SlotContentLayer` with `paint_font(slot)`, which scales the SLOT's font. The slot
    used to inherit the application font, so a combo whose field was sized by its host painted 23 px of text
    over 20 px rows (measured 2026-12-08 in the gallery's AI page). The slot now carries the field's design
    font, which keeps the two equal at any UiScale — the heights below are the painted contract.
    """
    from PySide6.QtGui import QFont

    with _scale(factor):
        app = QApplication.instance()
        host = QWidget()
        qtbot.addWidget(host)
        host.resize(700, 800)
        combo = ComboBox(parent=host)
        sized = QFont(combo.font())
        sized.setPixelSize(scaled_px(18))
        combo.setFont(sized)
        combo.resize(260, scaled_px(combo.BASE_HEIGHT))
        combo.move(20, 120)
        combo.addItems(["Original", "512 px", "1024 px"])
        combo.setCurrentIndex(2)
        host.show()
        qtbot.waitExposed(host)
        combo.showDropdown()
        _settle(app)
        try:
            slot = combo.dropdown_row_widget(combo.currentIndex())
            assert slot is not None
            assert slot.font() == combo.font(), "the row carries the trigger's font"
            assert QFontMetrics(paint_font(slot)).height() == QFontMetrics(paint_font(combo)).height(), (
                "field and row must resolve the same text size"
            )
        finally:
            host.close()


# -------- the ring still nests in the taller cell --------


@pytest.mark.parametrize("factor", FACTORS)
def test_current_index_ring_does_not_clip_the_label(qtbot, factor):
    with _scale(factor):
        host, combo = _open(qtbot, factor)
        try:
            slot = combo.dropdown_row_widget(combo.currentIndex())
            assert slot is not None
            thickness = max(1.0, 2.0 * factor)
            inset = thickness * 0.5
            ring = QRectF(QRect(0, 0, slot.width(), slot.height())).adjusted(
                inset, inset, -inset, -inset
            )
            bounds = QRectF(slot.rect())
            assert bounds.contains(ring), "the ring must stay inside its row"
            assert ring.height() >= QFontMetrics(paint_font(slot)).height(), (
                "the ring must clear the row's text, not squeeze it"
            )
        finally:
            host.close()
