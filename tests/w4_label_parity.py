"""Shared pixel/ink checks for the W4 label-helper parity tests."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT
from sli_ui_toolkit.ui.managers.theme_manager import ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import UiScale
from sli_ui_toolkit.ui.widgets.text.plain import paint_plain_block


@pytest.fixture(params=[1.0, 1.5], ids=["scale1.0", "scale1.5"])
def ui_scale(request):
    scale = UiScale.get_instance()
    original = scale.factor()
    scale.set_factor(request.param)
    yield request.param
    scale.set_factor(original)


@pytest.fixture
def light_theme(qapp):
    """Register the shipped light palette so painted tokens resolve to real colours."""
    tm = ThemeManager.get_instance()
    tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    tm.set_theme("light")
    return tm


def grab(widget) -> QImage:
    widget.show()
    from PySide6.QtWidgets import QApplication

    QApplication.processEvents()
    return widget.grab().toImage()


def diff_pixels(a: QImage, b: QImage) -> list[tuple[int, int]]:
    """Coordinates where two same-size images differ."""
    assert a.size() == b.size()
    return [
        (x, y)
        for y in range(a.height())
        for x in range(a.width())
        if a.pixelColor(x, y) != b.pixelColor(x, y)
    ]


def ink_bounds(pixels: list[tuple[int, int]]) -> tuple[int, int, int, int] | None:
    if not pixels:
        return None
    xs = [x for x, _ in pixels]
    ys = [y for _, y in pixels]
    return min(xs), min(ys), max(xs), max(ys)


def reference_ink(
    rect: QRect,
    font: QFont,
    text: str,
    color: QColor,
    alignment: Qt.AlignmentFlag,
) -> list[tuple[int, int]]:
    """Pixels produced by the shared plain-block painter on a white canvas."""
    image = QImage(rect.width(), rect.height(), QImage.Format.Format_ARGB32)
    image.fill(QColor(Qt.GlobalColor.white))
    painter = QPainter(image)
    painter.setFont(font)
    painter.setPen(color)
    paint_plain_block(
        painter, QRect(0, 0, rect.width(), rect.height()), font, text,
        alignment, wrap=False,
    )
    painter.end()
    white = QColor(Qt.GlobalColor.white)
    return [
        (x, y)
        for y in range(image.height())
        for x in range(image.width())
        if image.pixelColor(x, y) != white
    ]


def assert_ink_matches_reference(
    widget,
    blank_widget,
    text: str,
    font: QFont,
    color: QColor,
    alignment: Qt.AlignmentFlag,
    *,
    region: QRect | None = None,
    tolerance: int = 2,
) -> list[tuple[int, int]]:
    """Widget's label ink must have the same bounds as the shared painter."""
    grab(widget)
    grab(blank_widget)
    # HoverCoordinator tracks a single hovered widget; normalise both so the
    # pixel diff isolates the label rather than a background state change.
    for target in (widget, blank_widget):
        clear = getattr(target, "setHoverActive", None)
        if callable(clear):
            clear(False)
    from PySide6.QtWidgets import QApplication

    QApplication.processEvents()
    shown = grab(widget)
    blank = grab(blank_widget)
    diff = diff_pixels(shown, blank)
    if region is not None:
        diff = [(x, y) for x, y in diff if region.contains(x, y)]
    assert diff, "label ink must be painted by the owner"
    ref = reference_ink(region or widget.rect(), font, text, color, alignment)
    assert ref, "reference ink must be non-empty"
    bounds, ref_bounds = ink_bounds(diff), ink_bounds(ref)
    assert bounds is not None and ref_bounds is not None
    # The reference is painted at the region's origin; shift its bounds by the
    # region offset before comparing with widget-local coordinates.
    ox = region.x() if region is not None else 0
    oy = region.y() if region is not None else 0
    shifted = (
        ref_bounds[0] + ox, ref_bounds[1] + oy,
        ref_bounds[2] + ox, ref_bounds[3] + oy,
    )
    for got, expected in zip(bounds, shifted):
        assert abs(got - expected) <= tolerance, (bounds, shifted)
    return diff
