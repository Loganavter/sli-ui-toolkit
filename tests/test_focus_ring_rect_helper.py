"""Rect-aware focus-ring helper and the six surfaces routed through it.

A host may pin the accent token to its brand ink while the keyboard ring stays
on the focus.ring token. The helper owns one drawing recipe so Button's
FocusLayer, combobox dropdown rows, adaptive tabs, calendar cells, menustrip
triggers and painted top tabs cannot drift on colour or geometry.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QDate, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QVBoxLayout, QWidget

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.ui.widgets.atomic.focus_ring import (
    paint_focus_ring,
    paint_focus_ring_rect,
)
from sli_ui_toolkit.ui.widgets.comboboxes._overlay import _CurrentIndexRingLayer
from sli_ui_toolkit.ui.widgets.composite.calendar_widget.models import (
    build_default_view_model,
)
from sli_ui_toolkit.widgets import (
    AdaptiveTabStrip,
    Button,
    CalendarWidget,
    ComboBox,
    ContextMenuAction,
    MenuStrip,
    TopTabBar,
)

RING_SENTINEL = "#00c8ff"
ACCENT_SENTINEL = "#ff0080"
TOLERANCE = 40


def _register_tokens(qapp, overrides: dict[str, str]) -> None:
    palettes = {}
    for name, source in (("light", FLUENT_LIGHT), ("dark", FLUENT_DARK)):
        palette = dict(source)
        palette.update({key: QColor(value) for key, value in overrides.items()})
        palettes[name] = palette
    manager = ThemeManager.get_instance()
    manager.register_palettes(palettes["light"], palettes["dark"])
    manager.set_theme("dark", qapp, await_ripples=False)
    manager._flush_pending_theme()  # type: ignore[attr-defined]


@pytest.fixture
def sentinel_theme(qapp):
    _register_tokens(qapp, {"accent": ACCENT_SENTINEL, "focus.ring": RING_SENTINEL})
    return ThemeManager.get_instance()


def _render(widget: QWidget) -> QImage:
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    widget.render(image)
    return image


def _count(image: QImage, colour: str, *, region: QRect | None = None, tolerance: int = TOLERANCE) -> int:
    target = QColor(colour)
    left, top, right, bottom = (
        (region.left(), region.top(), region.right(), region.bottom())
        if region is not None
        else (0, 0, image.width() - 1, image.height() - 1)
    )
    found = 0
    for y in range(max(0, top), min(image.height(), bottom + 1)):
        for x in range(max(0, left), min(image.width(), right + 1)):
            pixel = image.pixelColor(x, y)
            if pixel.alpha() == 0:
                continue
            if (
                abs(pixel.red() - target.red()) <= tolerance
                and abs(pixel.green() - target.green()) <= tolerance
                and abs(pixel.blue() - target.blue()) <= tolerance
            ):
                found += 1
    return found


def _edge_bands(region: QRect, width: int = 4) -> tuple[QRect, ...]:
    outer = QRect(region)
    return (
        QRect(outer.left(), outer.top(), outer.width(), width),
        QRect(outer.left(), outer.bottom() - width + 1, outer.width(), width),
        QRect(outer.left(), outer.top(), width, outer.height()),
        QRect(outer.right() - width + 1, outer.top(), width, outer.height()),
    )


def _count_bands(image: QImage, colour: str, bands: tuple[QRect, ...]) -> int:
    return sum(_count(image, colour, region=band) for band in bands)


@dataclass
class _Surface:
    name: str
    widget: QWidget
    region: QRect
    set_keyboard_focus: Callable[[bool], None]
    holders: tuple[QWidget, ...] = ()


def _button_surface(qapp) -> _Surface:
    button = Button(text="Focus me")
    button.resize(120, 48)
    button.show()
    button.setFocus(Qt.FocusReason.TabFocusReason)
    qapp.processEvents()

    def set_keyboard_focus(on: bool) -> None:
        button._keyboard_focus = on
        button.update()

    set_keyboard_focus(True)
    return _Surface("button", button, button.rect(), set_keyboard_focus, (button,))


def _combo_row_surface(qapp) -> _Surface:
    combo = ComboBox()
    combo.addItems(["alpha", "beta", "gamma"])
    combo.setCurrentIndex(0)
    combo.resize(180, 40)
    combo.show()
    combo.setFocus(Qt.FocusReason.TabFocusReason)
    qapp.processEvents()
    combo._keyboard_focus = True
    combo.showDropdown()
    qapp.processEvents()
    row = combo.dropdown_row_widget(combo.currentIndex())
    assert row is not None, "the dropdown must have a visible current row"
    assert _CurrentIndexRingLayer().applies(
        type("Ctx", (), {"widget": row})()
    ), "the overlay ring layer must be active on the current row"

    def set_keyboard_focus(on: bool) -> None:
        combo._keyboard_focus = on
        row.update()

    return _Surface("combobox-row", row, row.rect(), set_keyboard_focus, (combo, row))


def _adaptive_tab_surface(qapp) -> _Surface:
    strip = AdaptiveTabStrip(add_icon="add", close_icon="remove")
    strip.addTab("First")
    strip.addTab("Second")
    strip.resize(600, strip.sizeHint().height())
    strip.show()
    qapp.processEvents()
    bar = strip.tab_bar
    bar.setFocus(Qt.FocusReason.TabFocusReason)
    qapp.processEvents()

    def set_keyboard_focus(on: bool) -> None:
        bar._keyboard_focus = on
        bar._focused_index = 0
        bar.update()

    set_keyboard_focus(True)
    return _Surface("adaptive-tab", bar, bar.tabRect(0), set_keyboard_focus, (strip, bar))


def _calendar_surface(qapp) -> _Surface:
    cal = CalendarWidget()
    cal.update_view(build_default_view_model(2026, 1, 15))
    cal.resize(460, 380)
    cal.show()
    cal.setFocus(Qt.FocusReason.TabFocusReason)
    qapp.processEvents()
    focused_date = QDate(2026, 1, 16)
    cell = next(
        c for c in cal._layout().cells
        if c.kind == "day" and c.date == focused_date and c.info is not None
    )

    def set_keyboard_focus(on: bool) -> None:
        cal._keyboard_focus = on
        cal._focused_date = focused_date
        cal.update()

    set_keyboard_focus(True)
    return _Surface("calendar-cell", cal, cell.rect, set_keyboard_focus, (cal,))


def _menustrip_surface(qapp) -> _Surface:
    host = QWidget()
    host.resize(600, 200)
    layout = QVBoxLayout(host)
    strip = MenuStrip(host)
    layout.addWidget(strip)
    strip.add_menu("File", (ContextMenuAction("file.new", "New"),))
    strip.add_menu("Help", (ContextMenuAction("help.about", "About"),))
    host.show()
    qapp.processEvents()
    strip.setFocus(Qt.FocusReason.TabFocusReason)
    qapp.processEvents()

    def set_keyboard_focus(on: bool) -> None:
        strip._keyboard_focus = on
        strip._set_focused_index(0)
        strip.update()

    set_keyboard_focus(True)
    return _Surface("menustrip-trigger", strip, strip._trigger_region_rect(0), set_keyboard_focus, (host, strip))


def _top_tab_surface(qapp) -> _Surface:
    bar = TopTabBar(painted_tabs=True)
    bar.set_items(["Standard", "Manual", "Output"])
    bar.setCurrentIndex(0)
    bar.resize(400, bar.sizeHint().height())
    bar.show()
    bar.setFocus(Qt.FocusReason.TabFocusReason)
    qapp.processEvents()

    def set_keyboard_focus(on: bool) -> None:
        bar._keyboard_focus = on
        bar._focused_index = 0
        bar.update()

    set_keyboard_focus(True)
    return _Surface("top-tab", bar, bar._painted_rects[0], set_keyboard_focus, (bar,))


_SURFACES = (
    _button_surface,
    _combo_row_surface,
    _adaptive_tab_surface,
    _calendar_surface,
    _menustrip_surface,
    _top_tab_surface,
)

_SURFACE_IDS = (
    "button",
    "combobox-row",
    "adaptive-tab",
    "calendar-cell",
    "menustrip-trigger",
    "top-tab",
)

#: The three surfaces that previously read accent only, and must fall back when focus.ring is absent.
_ACCENT_FALLBACK_SURFACES = ("button", "combobox-row", "adaptive-tab")


class _RectRingHost(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.target = QRect(20, 10, 40, 30)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        try:
            assert paint_focus_ring_rect(self, painter, self.target, corner_radius=6)
        finally:
            painter.end()


class _WholeRingHost(QWidget):
    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        try:
            assert paint_focus_ring(self, painter, corner_radius=6)
        finally:
            painter.end()


def test_helper_paints_the_sub_rect_and_honours_focus_ring(sentinel_theme):
    widget = _RectRingHost()
    widget.resize(80, 60)
    image = _render(widget)
    outer = QRect(0, 0, 80, 60)
    target = widget.target

    assert _count(image, RING_SENTINEL, region=target) > 0
    assert _count(image, ACCENT_SENTINEL, region=outer) == 0, "accent must not paint the ring"
    for band in (
        QRect(0, 0, target.left() - 2, 60),
        QRect(target.right() + 3, 0, 80 - target.right() - 3, 60),
        QRect(0, 0, 80, target.top() - 2),
        QRect(0, target.bottom() + 3, 80, 60 - target.bottom() - 3),
    ):
        assert _count(image, RING_SENTINEL, region=band) == 0, "ring escaped its rect"
    aa_image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    aa_image.fill(0)
    painter = QPainter(aa_image)
    try:
        assert paint_focus_ring_rect(widget, painter, target, corner_radius=6)
    finally:
        painter.end()
    alphas = {
        aa_image.pixelColor(x, y).alpha()
        for y in range(target.top(), target.top() + 8)
        for x in range(target.left(), target.left() + 8)
    }
    assert any(0 < alpha < 255 for alpha in alphas), "ring arc must be antialiased"


def test_helper_falls_back_to_accent_when_token_is_missing(sentinel_theme, monkeypatch):
    real = sentinel_theme.try_get_color
    monkeypatch.setattr(
        sentinel_theme, "try_get_color",
        lambda name: None if name == "focus.ring" else real(name),
    )
    widget = _RectRingHost()
    widget.resize(80, 60)
    image = _render(widget)
    assert _count(image, ACCENT_SENTINEL, region=widget.target) > 0
    assert _count(image, RING_SENTINEL, region=widget.rect()) == 0


def test_helper_matches_whole_widget_entry_point(sentinel_theme):
    rect_host = _RectRingHost()
    whole_host = _WholeRingHost()
    rect_host.resize(80, 60)
    whole_host.resize(80, 60)
    rect_host.target = rect_host.rect()
    assert bytes(_render(rect_host).constBits()) == bytes(_render(whole_host).constBits())


def test_helper_rejects_an_empty_rect(sentinel_theme):
    widget = QWidget()
    widget.resize(40, 30)
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    try:
        assert not paint_focus_ring_rect(widget, painter, QRectF(10, 10, 0, 20), corner_radius=5)
        assert not paint_focus_ring_rect(widget, painter, QRectF(10, 10, 10, 0), corner_radius=5)
    finally:
        painter.end()
    assert image.pixelColor(5, 5).alpha() == 0


@pytest.mark.parametrize("builder", _SURFACES, ids=_SURFACE_IDS)
def test_surface_uses_focus_ring_token_within_its_target_rect(qapp, sentinel_theme, builder):
    surface = builder(qapp)
    try:
        surface.set_keyboard_focus(True)
        image = _render(surface.widget)
        region = surface.region
        bands = _edge_bands(region)
        assert _count_bands(image, RING_SENTINEL, bands) > 0, (
            f"{surface.name}: focus.ring token not painted on the ring"
        )
        assert _count_bands(image, ACCENT_SENTINEL, bands) == 0, (
            f"{surface.name}: an accent-only ring ignored focus.ring"
        )
        width, height = surface.widget.width(), surface.widget.height()
        for band in (
            QRect(0, 0, max(0, region.left() - 2), height),
            QRect(min(width, region.right() + 3), 0, max(0, width - region.right() - 3), height),
            QRect(0, 0, width, max(0, region.top() - 2)),
            QRect(0, min(height, region.bottom() + 3), width, max(0, height - region.bottom() - 3)),
        ):
            assert _count(image, RING_SENTINEL, region=band) == 0, (
                f"{surface.name}: ring painted outside its target rect"
            )
        surface.set_keyboard_focus(False)
        no_focus = _render(surface.widget)
        assert _count_bands(no_focus, RING_SENTINEL, bands) == 0, (
            f"{surface.name}: mouse/unfocused modality left a ring"
        )
    finally:
        for holder in surface.holders:
            holder.deleteLater()


@pytest.mark.parametrize(
    "builder",
    tuple(b for b, name in zip(_SURFACES, _SURFACE_IDS) if name in _ACCENT_FALLBACK_SURFACES),
    ids=_ACCENT_FALLBACK_SURFACES,
)
def test_accent_only_surfaces_fall_back_when_token_is_missing(qapp, sentinel_theme, monkeypatch, builder):
    real = sentinel_theme.try_get_color
    monkeypatch.setattr(
        sentinel_theme, "try_get_color",
        lambda name: None if name == "focus.ring" else real(name),
    )
    surface = builder(qapp)
    try:
        surface.set_keyboard_focus(True)
        image = _render(surface.widget)
        bands = _edge_bands(surface.region)
        assert _count_bands(image, ACCENT_SENTINEL, bands) > 0, (
            f"{surface.name}: no accent fallback when focus.ring is absent"
        )
        assert _count_bands(image, RING_SENTINEL, bands) == 0
    finally:
        for holder in surface.holders:
            holder.deleteLater()
