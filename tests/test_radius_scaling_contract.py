"""Radius scaling through the canonical helpers, including explicit zero (F2).

``scaled_px(0)`` clamps to 1 because widget geometry needs a minimum of 1 px,
so an explicit ``0`` corner radius must go through ``scaled_radius`` /
``scaled_corner_radii`` to stay square. Every probe here paints through the
real widget layer pipeline at UiScale 1.0 / 1.25 / 1.5, so a local re-derivation
of the zero-preserving formula or a raw ``scaled_px`` call fails on pixels or
context values.
"""

from __future__ import annotations

import ast
import dataclasses
from pathlib import Path

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.managers import UiScale
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.buttons import Button, ButtonRegion
from sli_ui_toolkit.ui.widgets.buttons.layers.background import BackgroundLayer
from sli_ui_toolkit.ui.widgets.buttons.painter import iter_button_regions, make_draw_context
from sli_ui_toolkit.ui.widgets.comboboxes import ComboBox
from sli_ui_toolkit.ui.widgets.comboboxes._layers import _ComboFieldBgLayer
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import (
    crisp_stroke_rect,
    scaled_corner_radii,
    scaled_radius,
)

_FACTORS = (1.0, 1.25, 1.5)
_FILL = QColor("#204060")
_TRANSPARENT_BORDER = QColor(0, 0, 0, 0)


class _ZeroRadiusComboBox(ComboBox):
    RADIUS = 0


@pytest.fixture
def _theme(qapp):
    manager = ThemeManager.get_instance()
    manager.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    manager.set_theme("light", qapp, await_ripples=False)
    qapp.processEvents()
    return manager


@pytest.fixture(autouse=True)
def _restore_factor(qapp):
    scale = UiScale.get_instance()
    saved = scale.factor()
    yield
    scale.set_factor(saved)


def _make_context(widget):
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    try:
        return make_draw_context(widget, painter)
    finally:
        painter.end()


def _pixels(image: QImage) -> tuple[int, ...]:
    return tuple(image.pixel(x, y) for y in range(image.height()) for x in range(image.width()))


def _square_plate_reference(size) -> QImage:
    """The exact square plate the background/field fill must produce."""
    image = QImage(size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_FILL)
        painter.drawRoundedRect(crisp_stroke_rect(QRectF(0, 0, size.width(), size.height()), 1.0), 0, 0)
    finally:
        painter.end()
    return image


def _paint_button_background(button: Button, tm: ThemeManager) -> QImage:
    image = QImage(button.size(), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    try:
        ctx = dataclasses.replace(_make_context(button), painter=painter)
        BackgroundLayer().draw(ctx, tm)
    finally:
        painter.end()
    return image


def _paint_combo_field(combo: ComboBox, tm: ThemeManager) -> QImage:
    image = QImage(combo.size(), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    try:
        ctx = dataclasses.replace(_make_context(combo), painter=painter)
        _ComboFieldBgLayer().draw(ctx, tm)
    finally:
        painter.end()
    return image


def test_button_zero_radius_stays_square(_theme, qapp):
    scale = UiScale.get_instance()
    for factor in _FACTORS:
        scale.set_factor(factor)
        button = Button(corner_radius=0, size=(48, 36))
        button.set_token_overrides(
            {"surface.list": _FILL, "button.toggle.border": _TRANSPARENT_BORDER}
        )
        ctx = _make_context(button)
        assert ctx.corner_radius == 0, f"factor {factor}: uniform radius not square"
        assert ctx.corner_radii == (0, 0, 0, 0), f"factor {factor}: per-corner radii not square"

        painted = _paint_button_background(button, _theme)
        square = _square_plate_reference(button.size())
        assert _pixels(painted) == _pixels(square), (
            f"factor {factor}: Button(corner_radius=0) did not paint a square plate"
        )
        assert painted.pixelColor(0, 0).alpha() > 0, "square reference must reach the corner"

    # Non-vacuity: an actual 1px rounding paints less coverage in the corner.
    scale.set_factor(1.5)
    rounded = Button(corner_radius=1, size=(48, 36))
    rounded.set_token_overrides(
        {"surface.list": _FILL, "button.toggle.border": _TRANSPARENT_BORDER}
    )
    assert _paint_button_background(rounded, _theme).pixelColor(0, 0).alpha() < 63


def test_button_uniform_and_per_corner_scaled_radii(_theme, qapp):
    scale = UiScale.get_instance()
    for factor in _FACTORS:
        scale.set_factor(factor)

        uniform = Button(corner_radius=4, size=(48, 36))
        expected_uniform = scaled_radius(4)
        assert expected_uniform == scaled_px(4)
        assert uniform._scaled_corner_radii() is None
        ctx = _make_context(uniform)
        assert ctx.corner_radius == expected_uniform
        assert ctx.corner_radii == (expected_uniform,) * 4

        per_corner = Button(corner_radii=(0, 10, 0, 0), size=(48, 36))
        expected = scaled_corner_radii((0, 10, 0, 0))
        assert expected == (0, scaled_px(10), 0, 0)
        assert per_corner._scaled_corner_radii() == expected
        assert _make_context(per_corner).corner_radii == expected

        region_button = Button(
            regions=[ButtonRegion(id="dots", corner_radii=(0, 8, 0, 0))],
            corner_radius=0,
            size=(48, 36),
        )
        region_ctx = next(iter_button_regions(region_button, _make_context(region_button)))
        assert region_ctx.region_corner_radii == scaled_corner_radii((0, 8, 0, 0))
        assert region_ctx.region_corner_radii[0] == 0


def test_combo_zero_radius_field_and_card(_theme, qtbot):
    scale = UiScale.get_instance()
    for factor in _FACTORS:
        scale.set_factor(factor)
        host = QWidget()
        qtbot.addWidget(host)
        host.resize(360, 280)
        combo = _ZeroRadiusComboBox(host)
        combo.addItems(["alpha", "beta"])
        combo.set_token_overrides(
            {"input.background": _FILL, "input.border.thin": _TRANSPARENT_BORDER}
        )
        host.show()
        qtbot.waitExposed(host)
        try:
            assert combo.field_corner_radius() == 0
            assert _pixels(_paint_combo_field(combo, _theme)) == _pixels(
                _square_plate_reference(combo.size())
            ), f"factor {factor}: zero-radius combo field did not paint square"

            combo.showDropdown()
            overlay = combo._overlay
            assert overlay is not None
            assert overlay.CONTENT_RADIUS == 0, f"factor {factor}: content radius not 0"
            assert overlay.content_radius_px() == 0
            assert overlay._container_clip.radius() == 0.0
            combo.hideDropdown()
        finally:
            host.close()

        standard = ComboBox(host)
        assert standard.field_corner_radius() == ComboBox.RADIUS
        assert scaled_radius(standard.field_corner_radius()) == scaled_px(ComboBox.RADIUS)


def test_radius_conversions_use_canonical_helpers():
    root = Path(__file__).resolve().parent.parent / "src" / "sli_ui_toolkit" / "ui" / "widgets"
    targets = {
        "buttons/button.py": ["_scaled_corner_radii"],
        "buttons/painter.py": ["make_draw_context", "iter_button_regions"],
        "comboboxes/_layers.py": ["_ComboFieldBgLayer.draw"],
        "comboboxes/_overlay.py": ["_sync_card_radius"],
    }
    for rel, names in targets.items():
        tree = ast.parse((root / rel).read_text(encoding="utf-8"))
        functions: dict[str, ast.FunctionDef] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                for child in node.body:
                    if isinstance(child, ast.FunctionDef):
                        functions[f"{node.name}.{child.name}"] = child
            elif isinstance(node, ast.FunctionDef):
                functions[node.name] = node
        for name in names:
            calls = {
                node.func.attr if isinstance(node.func, ast.Attribute)
                else getattr(node.func, "id", "")
                for node in ast.walk(functions[name])
                if isinstance(node, ast.Call)
            }
            assert calls & {"scaled_radius", "scaled_corner_radii"}, f"{rel}:{name}"
            assert "scaled_px" not in calls, f"{rel}:{name} bypasses the canonical helper"
