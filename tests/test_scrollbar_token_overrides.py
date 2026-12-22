"""MinimalistScrollBar per-instance handle token overrides.

The handle paints ``scrollbar.handle`` / ``scrollbar.handle.hover`` through
``resolve_token(self, ...)``, so ``TokenOverrideMixin`` recolours one bar
without a global theme write. Rendered-pixel assertions catch a painter that
bypasses the override map.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QRegion
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.ui.widgets.helpers import resolve_token
from sli_ui_toolkit.widgets import MinimalistScrollBar

OVERRIDE = QColor("#ff8800")
HOVER_OVERRIDE = QColor("#0088ff")


@pytest.fixture(autouse=True)
def _default_palettes(qapp):
    tm = ThemeManager.get_instance()
    tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    yield


def _bar(qtbot) -> MinimalistScrollBar:
    bar = MinimalistScrollBar(Qt.Orientation.Vertical)
    qtbot.addWidget(bar)
    bar.resize(10, 300)
    bar.setRange(0, 100)
    bar.setPageStep(50)
    bar.move(500, 500)
    bar.show()
    qtbot.waitExposed(bar)
    return bar


def _render(widget) -> QImage:
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    try:
        widget.render(painter, QPoint(0, 0), QRegion(), QWidget.RenderFlag.DrawChildren)
    finally:
        painter.end()
    return image


def _handle_pixel(bar: MinimalistScrollBar) -> QColor:
    image = _render(bar)
    return image.pixelColor(bar._get_handle_rect().center())


def _rgb(colour: QColor) -> tuple[int, int, int]:
    return colour.red(), colour.green(), colour.blue()


def test_per_instance_override_recolours_idle_and_hover_without_touching_sibling(qtbot):
    sibling = _bar(qtbot)
    over = _bar(qtbot)
    token = QColor(resolve_token(sibling, "scrollbar.handle"))
    assert _rgb(_handle_pixel(over)) == _rgb(token)
    assert _rgb(_handle_pixel(sibling)) == _rgb(token)

    over.set_token_overrides(
        {
            "scrollbar.handle": OVERRIDE,
            "scrollbar.handle.hover": HOVER_OVERRIDE,
        }
    )
    assert resolve_token(over, "scrollbar.handle") == OVERRIDE
    assert _rgb(_handle_pixel(over)) == _rgb(OVERRIDE)
    assert _rgb(_handle_pixel(sibling)) == _rgb(token)

    over.setHoverActive(True)
    assert _rgb(_handle_pixel(over)) == _rgb(HOVER_OVERRIDE)
    assert _rgb(_handle_pixel(sibling)) == _rgb(token)


def test_clearing_override_restores_family_token(qtbot):
    bar = _bar(qtbot)
    token = QColor(resolve_token(bar, "scrollbar.handle"))
    bar.set_token_overrides({"scrollbar.handle": OVERRIDE})
    assert _rgb(_handle_pixel(bar)) == _rgb(OVERRIDE)
    bar.clear_token_overrides("scrollbar.handle")
    assert dict(bar.token_overrides()) == {}
    assert _rgb(_handle_pixel(bar)) == _rgb(token)


@pytest.mark.parametrize("target", ("light", "dark"))
def test_theme_switch_and_dynamic_set_color_recolour_handle(qtbot, qapp, target):
    tm = ThemeManager.get_instance()
    bar = _bar(qtbot)
    tm.set_theme(target, qapp, await_ripples=False)
    tm._flush_pending_theme()  # type: ignore[attr-defined]
    token = QColor(resolve_token(bar, "scrollbar.handle"))
    assert _rgb(_handle_pixel(bar)) == _rgb(token)

    dynamic = QColor("#123456")
    tm.set_color("scrollbar.handle", dynamic)
    assert _rgb(_handle_pixel(bar)) == _rgb(dynamic)


def test_override_survives_theme_switch_while_sibling_follows_palette(qtbot, qapp):
    tm = ThemeManager.get_instance()
    sibling = _bar(qtbot)
    over = _bar(qtbot)
    over.set_token_overrides({"scrollbar.handle": OVERRIDE})
    for target in ("light", "dark"):
        tm.set_theme(target, qapp, await_ripples=False)
        tm._flush_pending_theme()  # type: ignore[attr-defined]
        assert _rgb(_handle_pixel(over)) == _rgb(OVERRIDE)
        assert _rgb(_handle_pixel(sibling)) == _rgb(
            QColor(resolve_token(sibling, "scrollbar.handle"))
        )


def test_fade_out_still_animates_and_clears_painted_handle_with_override(qtbot):
    bar = _bar(qtbot)
    bar.set_auto_hide(0.05)
    bar.set_token_overrides({"scrollbar.handle": OVERRIDE})
    bar._poke()
    assert bar.isVisible() and bar._anim_alpha == 1.0
    qtbot.waitUntil(lambda: 0.0 < bar._anim_alpha < 1.0, timeout=1500)
    mid = _handle_pixel(bar)
    assert 0 < mid.alpha() < OVERRIDE.alpha()
    assert all(abs(a - b) <= 2 for a, b in zip(_rgb(mid), _rgb(OVERRIDE)))
    qtbot.waitUntil(lambda: bar._anim_alpha == 0.0, timeout=1500)
    assert _handle_pixel(bar).alpha() == 0
    assert bar.isVisible()
