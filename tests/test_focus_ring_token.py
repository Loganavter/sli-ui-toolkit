"""The keyboard focus ring has its OWN colour token.

Owner, 2026-12-04 (screenshot of the deck's cards, the focused one ringed in white on a light face): "при навигации по
этим кнопкам при помощи клавиатуры (то есть фокус кольцо) нужно использовать акцентный голубой цвет ибо на белом не
видно что выбрано".

The ring used to read `accent`, and a host is free to pin `accent` to its brand ink - REAL Video Enhancer sets it to
pure white in the dark theme, which is exactly how a keyboard user got a white outline on a pale card. `focus.ring` is
now the ring's own token, with `accent` only as the fallback for a palette that predates it.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.ui.widgets.atomic.focus_ring import paint_focus_ring

#: The ring's shipped blue, per theme. The test registers sentinels around it, so these are the values a host sees.
RING_LIGHT = "#0078D4"
RING_DARK = "#0096FF"


class _Ringed(QWidget):
    """A widget answering the two gates the helper's callers use: keyboard modality and focus."""

    _keyboard_focus = True

    def hasFocus(self) -> bool:  # noqa: N802 - Qt API
        return True

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        try:
            assert paint_focus_ring(self, painter, corner_radius=6)
        finally:
            painter.end()


def _render(widget: QWidget) -> QImage:
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    widget.render(image)
    return image


def _count(image: QImage, colour: str, tolerance: int = 40) -> int:
    target = QColor(colour)
    found = 0
    for y in range(image.height()):
        for x in range(image.width()):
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


#: The ring is drawn at alpha 220 over the widget's own plate, so its composited RGB sits a few levels away from the
#: token. 40 levels still separates the blue from a host's white by a wide margin (the measured gap is >180).
def _register(app, overrides: dict[str, str]) -> None:
    palettes = {}
    for name, source in (("light", FLUENT_LIGHT), ("dark", FLUENT_DARK)):
        palette = dict(source)
        palette.update({key: QColor(value) for key, value in overrides.items()})
        palettes[name] = palette
    manager = ThemeManager.get_instance()
    manager.register_palettes(palettes["light"], palettes["dark"])
    manager.set_theme("dark", app, await_ripples=False)
    manager._flush_pending_theme()  # type: ignore[attr-defined]


@pytest.mark.parametrize(("shipped", "other"), [(RING_DARK, RING_LIGHT)])
def test_the_ring_ignores_a_host_that_pins_accent_to_white(qapp, shipped, other):
    """The RVE case: `accent` is white in the dark theme, and the ring must still be the blue."""
    _register(qapp, {"accent": "#ffffff"})
    widget = _Ringed()
    widget.resize(QSize(80, 60))
    image = _render(widget)
    assert _count(image, shipped) > 0, "the ring paints the focus.ring token"
    assert _count(image, "#ffffff") == 0, "a host's white accent must not whiten the ring"


def test_a_palette_without_the_token_falls_back_to_accent(qapp, monkeypatch):
    """An existing host whose palette predates `focus.ring` keeps the ring it had (the accent)."""
    _register(qapp, {"accent": "#12ab34"})
    manager = ThemeManager.get_instance()
    real = manager.try_get_color
    monkeypatch.setattr(
        manager, "try_get_color",
        lambda name: None if name == "focus.ring" else real(name),
    )

    widget = _Ringed()
    widget.resize(QSize(80, 60))
    assert _count(_render(widget), "#12ab34") > 0, "without the token the ring is the accent"
    assert _count(_render(widget), RING_DARK) == 0, "and not the shipped ring colour"
