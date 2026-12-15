"""Real-palette gate: a CHECKED top tab must not borrow the unchecked-hover plate.

Owner 2026-12-01: the active folder tab was mid-grey, but pointing at it made it
dark "like an inactive button under the cursor". The dark colour came from the
generic HOVERED-only overlay being stacked on a resolver-owned checked plate.
These tests exercise the shipped light/dark palettes, never hardcoded hex values.
"""

from __future__ import annotations

import pytest
from PySide6.QtGui import QColor

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.ui.widgets.buttons.layers.background import (
    BgResolveParams,
    resolve_button_background,
)
from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState
from sli_ui_toolkit.ui.widgets.buttons.variants import get_variant
from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.variant import (
    register_top_tab_variant,
)

register_top_tab_variant()

_CHECKED = frozenset({ButtonState.CHECKED})
_CHECKED_HOVERED = frozenset({ButtonState.CHECKED, ButtonState.HOVERED})
_HOVERED = frozenset({ButtonState.HOVERED})

_THEMES = ("light", "dark")


def _palette(qapp, theme: str) -> ThemeManager:
    """Register the SHIPPED palettes; the harness has no default registration."""
    tm = ThemeManager.get_instance()
    tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    tm.set_theme(theme, qapp, await_ripples=False)
    return tm


def _plate(states, variant, tm: ThemeManager, **kwargs) -> list[QColor]:
    layers, _border = resolve_button_background(
        BgResolveParams(states=states, variant=variant, **kwargs), tm
    )
    return layers


# stack+group is the compose path where the HOVERED-only overlay used to be
# appended over the checked plate (no override/custom bg, no hover_color).
_STACK = dict(
    hover_compose="stack",
    group="tabs",
    region_id="tab",
    hovered_region_id="tab",
)


@pytest.mark.parametrize("theme", _THEMES)
def test_active_hovered_tab_uses_checked_hover_not_unchecked_hover(qapp, theme):
    tm = _palette(qapp, theme)
    variant = get_variant("top_tab")
    assert variant.resolve_bg is not None, "top_tab must own its state composition"

    hover = QColor(tm.get_color("button.toggle.background.hover")).name()
    checked = QColor(tm.get_color("button.toggle.background.checked")).name()
    checked_hover = QColor(tm.get_color("button.toggle.background.checked.hover")).name()
    assert hover not in (checked, checked_hover), "state colours must differ for this gate"

    layers = _plate(_CHECKED_HOVERED, variant, tm, **_STACK)
    assert layers, "a selected tab must paint a plate"
    assert layers[-1].name() != hover, (
        f"active+hovered tab painted the unchecked-hover plate {layers[-1].name()}"
    )
    assert layers[-1].name() in (checked, checked_hover), (
        f"active+hovered tab {layers[-1].name()} is neither checked {checked} "
        f"nor checked-hover {checked_hover}"
    )


@pytest.mark.parametrize("theme", _THEMES)
def test_active_hovered_tab_plain_compose_uses_checked_hover(qapp, theme):
    tm = _palette(qapp, theme)
    variant = get_variant("top_tab")
    checked = QColor(tm.get_color("button.toggle.background.checked")).name()
    checked_hover = QColor(tm.get_color("button.toggle.background.checked.hover")).name()

    layers = _plate(_CHECKED_HOVERED, variant, tm)
    assert layers and layers[-1].name() in (checked, checked_hover), (
        "the resolver's CHECKED+HOVERED result must be a checked-state colour"
    )


@pytest.mark.parametrize("theme", _THEMES)
def test_active_hovered_tab_ignores_app_hover_color(qapp, theme):
    tm = _palette(qapp, theme)
    variant = get_variant("top_tab")
    hover = QColor(tm.get_color("button.toggle.background.hover"))
    checked = QColor(tm.get_color("button.toggle.background.checked")).name()
    checked_hover = QColor(tm.get_color("button.toggle.background.checked.hover")).name()

    layers = _plate(_CHECKED_HOVERED, variant, tm, hover_color=hover)
    assert layers and layers[-1].name() != hover.name(), (
        "an app-provided hover colour must not repaint a checked plate dark"
    )
    assert layers[-1].name() in (checked, checked_hover)


def test_painted_tab_plates_use_the_same_state_tokens(qapp):
    """The painted (no-child-widget) path reads selected/hover colours from tokens."""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QApplication

    from sli_ui_toolkit.widgets import TopTabBar

    tm = _palette(qapp, "light")
    bar = TopTabBar(painted_tabs=True)
    bar.add_item("One")
    bar.add_item("Two")
    bar.resize(bar.sizeHint())
    bar.show()
    qapp.processEvents()
    bar.setCurrentIndex(0)
    bar._set_hover_index(1)

    image = QImage(bar.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    bar.render(image)

    selected = QColor(tm.get_color("surface.background")).rgb()
    hover = QColor(tm.get_color("button.toggle.background.hover")).rgb()
    r0 = bar._painted_tab_rect(0)
    r1 = bar._painted_tab_rect(1)
    p0 = QPoint(r0.center().x(), r0.top() + 6)
    p1 = QPoint(r1.center().x(), r1.top() + 6)
    assert QColor(image.pixelColor(p0)).rgb() == selected, "selected painted plate lost its token"
    assert QColor(image.pixelColor(p1)).rgb() == hover, "hovered painted plate lost its token"
    bar.deleteLater()


def test_painted_style_resting_hover_inset_and_selected_ink_fallback(qapp):
    """The painted path supports the host's two-tone plate, vertical inset and readable selected ink."""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QImage

    from sli_ui_toolkit.widgets import TabStyle, TopTabBar
    from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.bar import _contrast_ratio

    tm = ThemeManager.get_instance()
    light = dict(FLUENT_LIGHT)
    # Collision fixture: the preferred selected ink is the selected plate itself.
    light["accent"] = light["button.toggle.background.checked"]
    tm.register_palettes(light, FLUENT_DARK)
    tm.set_theme("light", qapp, await_ripples=False)
    try:
        style = TabStyle(
            flat=True, border=False, gap=0, min_width=1, padding=12, spacing=4, radius=8,
            selected_token="button.toggle.background.checked",
            resting_token="dialog.background",
            hover_token="button.toggle.background.hover",
            selected_text_token="accent",
            selected_text_fallback_token="dialog.text",
            selected_text_contrast=4.5,
            tab_inset=4,
        )
        bar = TopTabBar(painted_tabs=True, tab_height=34, style=style)
        bar.add_item("One")
        bar.add_item("Two")
        bar.setCurrentIndex(0)
        bar.resize(bar.sizeHint())
        bar.show()
        qapp.processEvents()

        r0, r1 = bar.tabRect(0), bar.tabRect(1)
        assert r0.y() == 2 and r0.height() == 30, "tab_inset keeps the same 30 px plate in the 34 px row"
        assert r1.y() == 2 and r1.height() == 30

        plate0 = QColor(tm.get_color("button.toggle.background.checked")).name()
        hover1 = QColor(tm.get_color("button.toggle.background.hover")).name()
        rest = QColor(tm.get_color("dialog.background")).name()
        image = QImage(bar.size(), QImage.Format.Format_ARGB32)
        image.fill(0)
        bar._set_hover_index(1)
        bar.render(image)
        p0 = QPoint(r0.center().x(), r0.top() + 3)
        p1 = QPoint(r1.center().x(), r1.top() + 3)
        assert QColor(image.pixelColor(p0)).name() == plate0
        assert QColor(image.pixelColor(p1)).name() == hover1

        # Colliding accent: the selected word must fall back to dialog.text, not vanish into the plate.
        inner = [image.pixelColor(x, y)
                 for y in range(r0.top() + 2, r0.bottom() - 1)
                 for x in range(r0.left() + 4, r0.right() - 3)]
        strongest = max(inner, key=lambda colour: _contrast_ratio(QColor(plate0), colour))
        assert _contrast_ratio(QColor(plate0), strongest) >= 2.0, "selected text fell back to the plate colour"

        # The selected plate is a state, not a hover target; the resting plate returns when not hovered.
        bar._set_hover_index(0)
        image.fill(0)
        bar.render(image)
        assert QColor(image.pixelColor(p0)).name() == plate0
        bar._set_hover_index(-1)
        image.fill(0)
        bar.render(image)
        assert QColor(image.pixelColor(p1)).name() == rest
        bar.deleteLater()
    finally:
        tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
        tm.set_theme("light", qapp, await_ripples=False)


def test_painted_flat_tab_is_a_rounded_chip_with_theme_outline(qapp):
    """A flat painted tab uses the Button's four-corner chip shape and optional theme-gated outline."""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QImage

    from sli_ui_toolkit.widgets import TabStyle, TopTabBar

    tm = ThemeManager.get_instance()
    tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    try:
        tm.set_theme("light", qapp, await_ripples=False)
        style = TabStyle(
            flat=True, border=False, gap=0, min_width=1, padding=12, spacing=4, radius=8,
            selected_token="button.toggle.background.checked",
            resting_token="dialog.background",
            outline_token="dialog.text",
            outline_theme="light",
            tab_inset=4,
            painted_width_extra=0,
        )
        bar = TopTabBar(painted_tabs=True, tab_height=34, style=style)
        bar.add_item("One")
        bar.setCurrentIndex(0)
        bar.resize(bar.sizeHint())
        bar.show()
        qapp.processEvents()
        rect = bar.tabRect(0)
        image = QImage(bar.size(), QImage.Format.Format_ARGB32)
        image.fill(QColor("#000000"))
        bar.render(image)
        plate = QColor(tm.get_color("button.toggle.background.checked")).name()
        outline = QColor(tm.get_color("dialog.text")).name()
        top = image.pixelColor(QPoint(rect.center().x(), rect.top()))
        assert top.name() == outline, "the light-theme outline token did not stroke the chip's top edge"
        assert image.pixelColor(QPoint(rect.center().x(), rect.top() + 4)).name() == plate
        assert image.pixelColor(QPoint(rect.left(), rect.bottom())).name() != plate, (
            "a flat tab must round its bottom corners like a Button chip, not use the folder-tab square base")

        tm.set_theme("dark", qapp, await_ripples=False)
        image.fill(QColor("#000000"))
        bar.render(image)
        top = image.pixelColor(QPoint(rect.center().x(), rect.top()))
        dark_plate = QColor(tm.get_color("button.toggle.background.checked")).name()
        assert top.name() != outline, "outline_theme='light' must not outline the dark tab"
        assert top.name() == dark_plate
        bar.deleteLater()
    finally:
        tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
        tm.set_theme("light", qapp, await_ripples=False)


@pytest.mark.parametrize("theme", _THEMES)
def test_painted_folder_tab_matches_the_child_button_states(qapp, theme):
    """The painted path keeps the folder tab's selected outline and checked-hover plate."""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QImage

    from sli_ui_toolkit.widgets import TopTabBar

    tm = _palette(qapp, theme)
    bar = TopTabBar(painted_tabs=True)
    bar.set_items(["General", "Encoder Options"])
    bar.setCurrentIndex(0)
    bar.resize(bar.sizeHint())
    bar.show()
    for _ in range(4):
        qapp.processEvents()
    bar._hover_index = -1
    bar.update()
    qapp.processEvents()
    image = QImage(bar.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    bar.render(image)
    selected = bar.tabRect(0)
    resting = bar.tabRect(1)
    separator = QColor(tm.get_color("separator.color")).name()
    assert image.pixelColor(QPoint(selected.center().x(), selected.top())).name() == separator, (
        "a selected folder tab must carry the folder outline, like the child-button path"
    )
    assert image.pixelColor(QPoint(resting.center().x(), resting.top())).name() != separator, (
        "an unselected folder tab must stay outline-free"
    )
    plate = image.pixelColor(QPoint(selected.left() + 8, selected.top() + 4)).name()
    assert plate == QColor(tm.get_color("surface.background")).name()
    bar._set_hover_index(0)
    bar.update()
    qapp.processEvents()
    hover = QImage(bar.size(), QImage.Format.Format_ARGB32)
    hover.fill(0)
    bar.render(hover)
    checked_hover = QColor(tm.get_color("button.toggle.background.checked.hover")).name()
    assert hover.pixelColor(QPoint(selected.left() + 8, selected.top() + 4)).name() == checked_hover, (
        "a hovered selected folder tab must use the checked-hover token"
    )
    bar.deleteLater()


@pytest.mark.parametrize("theme", _THEMES)
def test_inactive_hovered_tab_keeps_unchecked_hover(qapp, theme):
    tm = _palette(qapp, theme)
    variant = get_variant("top_tab")
    hover = QColor(tm.get_color("button.toggle.background.hover")).name()

    layers = _plate(_HOVERED, variant, tm, **_STACK)
    assert layers and layers[-1].name() == hover, (
        "the inactive hover affordance must not regress"
    )


@pytest.mark.parametrize("theme", _THEMES)
def test_active_idle_tab_keeps_surface_plate(qapp, theme):
    tm = _palette(qapp, theme)
    variant = get_variant("top_tab")
    surface = QColor(tm.get_color("surface.background")).name()

    layers = _plate(_CHECKED, variant, tm)
    assert layers and layers[-1].name() == surface, (
        "the (correct) idle selected plate must stay unchanged"
    )
