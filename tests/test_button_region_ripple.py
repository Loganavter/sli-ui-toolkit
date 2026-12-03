"""`ButtonRegion(ripple=False)`: a region's own press wash is opt-out (app: a queue row).

Why it exists: the ripple is drawn over the region GROUP's united rect, so a press anywhere on a list row
washed the whole row - including a chip inside it - for the wave's duration. The row selects on the press,
so the wash only repainted its contents (owner-reported flicker of the percentage chip on fast row clicks).
The default stays True: every existing control keeps its ripple.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.widgets import Button, ButtonRegion


def _theme() -> None:
    tm = ThemeManager.get_instance()
    tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    tm.set_theme("light")


def _press(qtbot, button: Button, point: QPoint) -> None:
    QTest.mousePress(button, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    qtbot.wait(20)


def _ripple_active(button: Button, region_id: str) -> bool:
    ripple = button.region_ripple(region_id)
    return bool(ripple is not None and ripple.is_active())


def test_a_region_can_refuse_the_press_wash(qtbot):
    """`ripple=False` on the pressed region: the wave never starts."""
    _theme()
    button = Button(regions=[ButtonRegion(id="row", ripple=False)], size=(120, 40))
    qtbot.addWidget(button)
    button.show()
    qtbot.waitExposed(button)

    _press(qtbot, button, QPoint(60, 20))

    assert _ripple_active(button, "row") is False, "a region that refuses the wash animated anyway"


def test_the_default_region_still_ripples(qtbot):
    """The default is the shipped behaviour: a region without the flag washes on the press."""
    _theme()
    button = Button(regions=[ButtonRegion(id="row")], size=(120, 40))
    qtbot.addWidget(button)
    button.show()
    qtbot.waitExposed(button)

    _press(qtbot, button, QPoint(60, 20))

    assert _ripple_active(button, "row") is True, "the default region lost its ripple"
