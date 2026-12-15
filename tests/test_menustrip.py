"""MenuStrip: title-bar menu triggers painted as one bar.

Covers the contract the widget exists for: the trigger regions render their
titles, a trigger opens the dropdown for its own entries (rows keep shortcut /
disabled / danger / section / submenu semantics from ``ContextMenuEntry``),
one menu is open at a time, ``reveal`` targets the owning menu, and the
keyboard paths (Left/Right between regions, Down/Enter open, Esc close) work
both with a host-registered navigation section and without one.

Since widget-count wave W7 the strip owns no per-menu trigger widget: the
same behaviour is asserted against painted regions, plus structural tests
that fail if a per-menu trigger widget child grows back.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from sli_ui_toolkit.devtools.widget_census import assert_no_child_types, census
from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
from sli_ui_toolkit.ui.managers.navigation_sections import ToolbarRowsSection
from sli_ui_toolkit.ui.managers.ui_scale import UiScale
from sli_ui_toolkit.widgets import (
    Button,
    ContextMenuAction,
    ContextMenuSection,
    ContextMenuSeparator,
    MenuStrip,
    MenuStripMenu,
)


def _make_strip(qtbot, menus=()):
    """A shown host with one strip; returns (host, strip)."""
    host = QWidget()
    host.resize(900, 600)
    layout = QVBoxLayout(host)
    strip = MenuStrip(host)
    layout.addWidget(strip)
    layout.addStretch(1)
    qtbot.addWidget(host)
    if menus and isinstance(menus[0], MenuStripMenu):
        strip.set_menus(menus)
    else:
        for title, entries in menus:
            strip.add_menu(title, entries)
    host.show()
    qtbot.waitExposed(host)
    return host, strip


def _open_via_click(qapp, strip, index=0):
    """Press a painted trigger region; the strip hit-tests to its index."""
    QTest.mouseClick(strip, Qt.MouseButton.LeftButton, pos=strip._triggers[index].rect.center())
    qapp.processEvents()
    return strip.current_menu()


FILE_ENTRIES = (
    ContextMenuAction("file.new", "New", shortcut="Ctrl+N"),
    ContextMenuAction("file.open", "Open…", shortcut="Ctrl+O"),
    ContextMenuAction("file.save", "Save", enabled=False),
    ContextMenuSeparator(),
    ContextMenuAction("file.quit", "Quit", danger=True),
)

HELP_ENTRIES = (ContextMenuAction("help.about", "About"),)


# ---------------------------------------------------------------------------
# public surface / content
# ---------------------------------------------------------------------------


def test_menu_strip_is_public():
    from sli_ui_toolkit import widgets

    assert widgets.MenuStrip is MenuStrip
    assert widgets.MenuStripMenu is MenuStripMenu
    assert "MenuStrip" in widgets.__all__
    assert "MenuStripMenu" in widgets.__all__


def test_triggers_render_at_their_titles(qtbot):
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES), ("Help", HELP_ENTRIES)])

    assert strip.menu_titles() == ["File", "Help"]
    assert [trigger.text for trigger in strip._triggers] == ["File", "Help"]
    assert strip.isVisible()
    assert all(trigger.rect.width() > 0 and trigger.rect.height() > 0 for trigger in strip._triggers)


def test_set_menus_accepts_specs_and_pairs(qtbot):
    _host, strip = _make_strip(
        qtbot,
        [
            MenuStripMenu(title="View", entries=(ContextMenuAction("view.zoom", "Zoom"),)),
            ("Help", HELP_ENTRIES),
        ],
    )

    assert strip.menu_titles() == ["View", "Help"]
    assert strip.menu_count() == 2


def test_invalid_surface_is_rejected(qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    with pytest.raises(ValueError):
        MenuStrip(host, surface="floating")


def test_click_opens_menu_with_its_rows(qapp, qtbot):
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES), ("Help", HELP_ENTRIES)])

    menu = _open_via_click(qapp, strip, 0)

    assert menu is not None and menu.isVisible()
    assert [row._text for row in menu._rows] == ["New", "Open…", "Save", "Quit"]
    assert menu._rows[0]._shortcut_text == "Ctrl+N"
    assert menu._rows[1]._shortcut_text == "Ctrl+O"
    assert menu._rows[2].isEnabled() is False
    assert menu._rows[3]._danger is True
    # One separator between Save and Quit: 4 action rows + 1 separator.
    assert menu.content_layout.count() == 5


def test_section_renders_title_and_rows(qapp, qtbot):
    entries = (
        ContextMenuAction("view.zoom", "Zoom"),
        ContextMenuSection(
            entries=(ContextMenuAction("view.panel", "Panel"),),
            title="Layout",
        ),
    )
    _host, strip = _make_strip(qtbot, [("View", entries)])

    menu = _open_via_click(qapp, strip, 0)

    assert [row._text for row in menu._rows] == ["Zoom", "Panel"]
    titles = [
        item._text
        for item in menu.container.findChildren(QWidget)
        if type(item).__name__ == "SectionTitleRow"
    ]
    assert titles == ["Layout"]


def test_submenu_entry_reuses_context_menu_model(qapp, qtbot):
    entries = (
        ContextMenuAction(
            "view.zoom",
            "Zoom",
            children=(ContextMenuAction("view.zoom.in", "Zoom In"),),
        ),
    )
    _host, strip = _make_strip(qtbot, [("View", entries)])

    menu = _open_via_click(qapp, strip, 0)

    assert menu is not None
    assert menu._rows[0]._has_children is True
    # Opening the branch materialises the reused child model.
    QTest.mouseClick(menu._rows[0], Qt.MouseButton.LeftButton)
    qapp.processEvents()
    branch = menu._open_submenu
    assert branch is not None
    assert [row._text for row in branch._rows] == ["Zoom In"]


# ---------------------------------------------------------------------------
# structural census: N menus, zero trigger children
# ---------------------------------------------------------------------------


def test_a_strip_of_n_menus_owns_no_trigger_widgets(qapp, qtbot):
    """W7's count win: triggers are painted regions, not a child per menu."""
    _host, strip = _make_strip(
        qtbot,
        [
            ("File", FILE_ENTRIES),
            ("Help", HELP_ENTRIES),
            ("View", (ContextMenuAction("view.zoom", "Zoom"),)),
        ],
    )

    assert strip.menu_count() == 3
    assert len(strip._triggers) == 3
    assert_no_child_types(strip, Button)
    assert census(strip)["total_widgets"] == 0
    assert all(not isinstance(trigger, QWidget) for trigger in strip._triggers)


def test_hit_testing_is_per_region(qapp, qtbot):
    """Clicking a sibling switches menus; clicking the open one toggles it."""
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES), ("Help", HELP_ENTRIES)])

    file_menu = _open_via_click(qapp, strip, 0)
    assert file_menu is not None and strip._open_index == 0
    # The anchor is the strip, but the dropdown lies under the active region.
    assert strip.flyoutAnchorRect() == strip._triggers[0].rect
    # FlyoutManager's trigger probe is narrowed to that region: a click on the
    # sibling is NOT "clicked the open trigger", so switching is not suppressed.
    assert file_menu.trigger_contains_global(strip.mapToGlobal(strip._triggers[0].rect.center())) is True
    assert file_menu.trigger_contains_global(strip.mapToGlobal(strip._triggers[1].rect.center())) is False

    help_menu = _open_via_click(qapp, strip, 1)
    assert help_menu is not None and help_menu is not file_menu
    assert strip._open_index == 1

    _open_via_click(qapp, strip, 1)
    assert strip.current_menu() is None


def test_hover_and_press_states_follow_the_pointer(qapp, qtbot):
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES), ("Help", HELP_ENTRIES)])

    QTest.mouseMove(strip, pos=strip._triggers[1].rect.center())
    qapp.processEvents()
    assert strip._hover_index == 1

    QApplication.sendEvent(strip, QEvent(QEvent.Type.Leave))
    qapp.processEvents()
    assert strip._hover_index == -1

    # A press lights the region then clears on release; no child owns the state.
    QTest.mousePress(strip, Qt.MouseButton.LeftButton, pos=strip._triggers[0].rect.center())
    qapp.processEvents()
    assert strip._pressed_index == 0
    QTest.mouseRelease(strip, Qt.MouseButton.LeftButton, pos=strip._triggers[0].rect.center())
    qapp.processEvents()
    assert strip._pressed_index == -1
    strip.close_menu()


# ---------------------------------------------------------------------------
# one menu at a time / closing
# ---------------------------------------------------------------------------


def test_only_one_menu_open_at_a_time(qapp, qtbot):
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES), ("Help", HELP_ENTRIES)])

    file_menu = _open_via_click(qapp, strip, 0)
    assert file_menu is not None
    closed: list[bool] = []
    file_menu.aboutToHide.connect(lambda: closed.append(True))

    help_menu = _open_via_click(qapp, strip, 1)

    assert help_menu is not None and help_menu is not file_menu
    assert strip.current_menu() is help_menu
    assert strip._open_index == 1
    assert closed == [True], "opening the second menu must close the first"


def test_clicking_the_open_trigger_closes_it(qapp, qtbot):
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES)])

    assert _open_via_click(qapp, strip, 0) is not None

    _open_via_click(qapp, strip, 0)

    assert strip.current_menu() is None


def test_outside_click_closes(qapp, qtbot):
    host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES)])
    assert _open_via_click(qapp, strip, 0) is not None

    QTest.mouseClick(host, Qt.MouseButton.LeftButton, pos=QPoint(10, 400))
    qapp.processEvents()

    assert strip.current_menu() is None


def test_gap_or_disabled_trigger_click_dismisses_an_open_menu(qapp, qtbot):
    _host, strip = _make_strip(
        qtbot,
        [
            MenuStripMenu(title="File", entries=FILE_ENTRIES),
            MenuStripMenu(title="Off", entries=HELP_ENTRIES, enabled=False),
            MenuStripMenu(title="Help", entries=HELP_ENTRIES),
        ],
    )
    menu = _open_via_click(qapp, strip, 0)
    assert menu is not None
    # The bare test host has no in-window overlay, so show_aligned clamps the
    # flyout inside the 24 px strip; put it below the bar as the real overlay does.
    menu.move(0, strip.height() + 4)
    qapp.processEvents()
    first, second = strip._triggers[0], strip._triggers[1]
    gap = QPoint((first.rect.right() + second.rect.left()) // 2, first.rect.center().y())
    QTest.mouseClick(strip, Qt.MouseButton.LeftButton, pos=gap)
    qapp.processEvents()
    assert strip.current_menu() is None

    menu = _open_via_click(qapp, strip, 0)
    assert menu is not None
    menu.move(0, strip.height() + 4)
    qapp.processEvents()
    QTest.mouseClick(strip, Qt.MouseButton.LeftButton, pos=second.rect.center())
    qapp.processEvents()
    assert strip.current_menu() is None


def test_stretched_strip_trigger_hit_area_follows_the_painted_plate(qapp, qtbot):
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES)])
    strip.setFixedHeight(60)
    strip.resize(strip.width(), 60)
    qapp.processEvents()
    rect = strip._triggers[0].rect
    QTest.mouseClick(strip, Qt.MouseButton.LeftButton, pos=QPoint(rect.center().x(), 50))
    qapp.processEvents()
    assert strip.current_menu() is not None


def test_action_click_emits_id_and_data(qapp, qtbot):
    calls: list[tuple[str, object]] = []
    per_menu: list[tuple[str, object]] = []
    entries = (ContextMenuAction("file.new", "New", data={"cmd": "new"}),)
    _host, strip = _make_strip(qtbot, [("File", entries)])
    strip.actionTriggered.connect(lambda action_id, data: calls.append((action_id, data)))
    strip._menus[0].on_triggered = lambda action_id, data: per_menu.append((action_id, data))

    menu = _open_via_click(qapp, strip, 0)
    QTest.mouseClick(menu._rows[0], Qt.MouseButton.LeftButton)
    qapp.processEvents()

    assert calls == [("file.new", {"cmd": "new"})]
    assert per_menu == [("file.new", {"cmd": "new"})]
    assert strip.current_menu() is None


# ---------------------------------------------------------------------------
# reveal
# ---------------------------------------------------------------------------


def test_reveal_opens_the_owning_menu(qapp, qtbot):
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES), ("Help", HELP_ENTRIES)])

    row = strip.reveal("help.about")

    assert strip.current_menu() is not None
    assert strip._open_index == 1
    assert row is not None and row.action_id == "help.about"
    assert row._pulse is True


def test_reveal_switches_from_another_menu(qapp, qtbot):
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES), ("Help", HELP_ENTRIES)])
    assert _open_via_click(qapp, strip, 0) is not None

    row = strip.reveal("help.about", pulse=False)

    assert strip._open_index == 1
    assert row is not None and row.action_id == "help.about"
    assert row._pulse is False


def test_reveal_unknown_action_is_a_no_op(qapp, qtbot):
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES)])

    assert strip.reveal("nope.missing") is None
    assert strip.current_menu() is None


def test_reveal_submenu_child_opens_the_owner_menu(qapp, qtbot):
    entries = (
        ContextMenuAction(
            "view.zoom",
            "Zoom",
            children=(ContextMenuAction("view.zoom.in", "Zoom In"),),
        ),
    )
    _host, strip = _make_strip(qtbot, [("View", entries)])

    row = strip.reveal("view.zoom.in")

    # The child row does not exist until the branch opens, but the owning
    # menu must still come up.
    assert row is None
    assert strip.current_menu() is not None
    assert strip._open_index == 0


def test_pulse_decays(qapp, qtbot):
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES)])
    menu = _open_via_click(qapp, strip, 0)
    row = menu._rows[0]

    row.pulse(duration_ms=20)
    assert row._pulse is True

    qtbot.wait(80)
    assert row._pulse is False


# ---------------------------------------------------------------------------
# keyboard
# ---------------------------------------------------------------------------


def test_navigation_section_owns_the_strip(qtbot):
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES), ("Help", HELP_ENTRIES)])

    section = strip.navigation_section()

    assert isinstance(section, ToolbarRowsSection)
    # One painted stop: Left/Right walk the strip's own cursor, not children.
    assert section.owns(strip)
    assert Qt.Key.Key_Left in section.extra_keys
    assert Qt.Key.Key_Right in section.extra_keys


def test_left_right_moves_the_keyboard_cursor(qapp, qtbot):
    host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES), ("Help", HELP_ENTRIES)])
    NavigationManager.get_instance().register(host, strip.navigation_section())

    strip.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is strip
    assert strip._focused_index == 0

    QTest.keyClick(strip, Qt.Key.Key_Right)
    qapp.processEvents()
    assert strip._focused_index == 1
    assert QApplication.focusWidget() is strip

    QTest.keyClick(strip, Qt.Key.Key_Left)
    qapp.processEvents()
    assert strip._focused_index == 0


def test_keyboard_cursor_skips_disabled_triggers(qapp, qtbot):
    _host, strip = _make_strip(qtbot, [])
    strip.add_menu("File", FILE_ENTRIES)
    strip.add_menu("Off", HELP_ENTRIES, enabled=False)
    strip.add_menu("Help", HELP_ENTRIES)

    strip._set_focused_index(0)
    strip._move_focus(1)
    assert strip._focused_index == 2


def test_down_opens_and_escape_closes_with_a_nav_section(qapp, qtbot):
    host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES), ("Help", HELP_ENTRIES)])
    NavigationManager.get_instance().register(host, strip.navigation_section())

    strip.setFocus(Qt.FocusReason.OtherFocusReason)
    strip._set_focused_index(1)
    qapp.processEvents()

    QTest.keyClick(strip, Qt.Key.Key_Down)
    qapp.processEvents()
    menu = strip.current_menu()
    assert menu is not None, "Down on a trigger must open its menu"
    assert strip._open_index == 1
    assert [row._text for row in menu._rows] == ["About"]

    QTest.keyClick(menu, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert strip.current_menu() is None


def test_down_opens_without_a_nav_section(qapp, qtbot):
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES)])
    strip.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()

    QTest.keyClick(strip, Qt.Key.Key_Down)
    qapp.processEvents()

    assert strip.current_menu() is not None
    assert strip._open_index == 0


def test_enter_opens_the_focused_trigger(qapp, qtbot):
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES), ("Help", HELP_ENTRIES)])
    strip.setFocus(Qt.FocusReason.OtherFocusReason)
    strip._set_focused_index(0)
    qapp.processEvents()

    QTest.keyClick(strip, Qt.Key.Key_Return)
    qapp.processEvents()

    assert strip.current_menu() is not None
    assert strip._open_index == 0


def test_keyboard_ring_follows_the_cursor_but_mouse_focus_does_not(qapp, qtbot):
    host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES), ("Help", HELP_ENTRIES)])
    # Registering installs the manager's app-wide filter — the device tracker
    # the focus-ring modality reads. None of this needs a per-trigger widget.
    NavigationManager.get_instance().register(host, strip.navigation_section())
    # A real (non-modifier) key press marks the input device as keyboard before
    # focus lands — bare modifiers are deliberately ignored by the manager.
    QTest.keyClick(strip, Qt.Key.Key_A)
    strip.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()

    assert strip._keyboard_focus is True
    assert strip._focused_index == 0
    QTest.keyClick(strip, Qt.Key.Key_Right)
    qapp.processEvents()
    assert strip._focused_index == 1

    QTest.mouseClick(strip, Qt.MouseButton.LeftButton, pos=strip._triggers[0].rect.center())
    qapp.processEvents()
    assert strip._keyboard_focus is False
    strip.close_menu()


def test_empty_strip_has_no_navigation_row(qtbot):
    _host, strip = _make_strip(qtbot, [])

    section = strip.navigation_section()

    assert strip.menu_titles() == []
    assert section.focus_first(reason=Qt.FocusReason.OtherFocusReason) is False
    assert section.owns(strip) is False


def test_clear_removes_every_trigger(qapp, qtbot):
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES), ("Help", HELP_ENTRIES)])
    assert _open_via_click(qapp, strip, 0) is not None

    strip.clear()

    assert strip.menu_titles() == []
    assert strip._triggers == []
    assert strip.current_menu() is None
    assert strip.navigation_section().focus_first(reason=Qt.FocusReason.OtherFocusReason) is False
    assert_no_child_types(strip, Button)


# ---------------------------------------------------------------------------
# translation keys
# ---------------------------------------------------------------------------


def test_translation_keys_resolve_titles_and_rows(qapp, qtbot):
    translations = {
        "menu.file": "File",
        "action.new": "New",
    }
    host = QWidget()
    layout = QVBoxLayout(host)
    strip = MenuStrip(host)
    layout.addWidget(strip)
    layout.addStretch(1)
    qtbot.addWidget(host)
    strip.set_translator(lambda key, lang: translations[key])
    strip.add_menu(
        "",
        (ContextMenuAction("file.new", "", text_key="action.new"),),
        text_key="menu.file",
    )
    host.show()
    qtbot.waitExposed(host)

    assert strip.menu_titles() == ["File"]
    assert strip._triggers[0].text == "File"

    translations["menu.file"] = "Файл"
    translations["action.new"] = "Новый"
    strip.retranslate("ru")

    assert strip._triggers[0].text == "Файл"

    menu = _open_via_click(qapp, strip, 0)
    assert [row._text for row in menu._rows] == ["Новый"]


# ---------------------------------------------------------------------------
# scale / theme repaint of the one bar
# ---------------------------------------------------------------------------


def test_trigger_regions_follow_ui_scale(qapp, qtbot):
    UiScale.get_instance().set_factor(1.0)
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES)])
    base_height = strip._triggers[0].rect.height()
    base_width = strip._triggers[0].rect.width()
    try:
        UiScale.get_instance().set_factor(2.0)
        qapp.processEvents()
        assert strip._triggers[0].rect.height() == base_height * 2
        assert strip._triggers[0].rect.width() > base_width
        image = strip.grab().toImage()
        assert image.width() > 0 and image.height() > 0
    finally:
        UiScale.get_instance().set_factor(1.0)
        qapp.processEvents()


def _pixels_matching(image, colour, tolerance: int = 60) -> int:
    count = 0
    for y in range(image.height()):
        for x in range(image.width()):
            pixel = image.pixelColor(x, y)
            if (
                abs(pixel.red() - colour.red()) <= tolerance
                and abs(pixel.green() - colour.green()) <= tolerance
                and abs(pixel.blue() - colour.blue()) <= tolerance
            ):
                count += 1
    return count


def test_trigger_ink_follows_the_menu_token_on_theme_change(qapp, qtbot):
    from PySide6.QtGui import QColor

    from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager

    manager = ThemeManager.get_instance()
    light = dict(FLUENT_LIGHT)
    light.update({"menu.text": QColor("#00ff00"), "dialog.text": QColor("#0000ff")})
    dark = dict(FLUENT_DARK)
    dark.update({"menu.text": QColor("#ffff00"), "dialog.text": QColor("#0000ff")})
    manager.register_palettes(light, dark)
    manager.set_theme("light", qapp, await_ripples=False)
    manager._flush_pending_theme()

    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES)])

    # The label reads the menu family's ink; no per-trigger widget holds it.
    light_ink = strip.grab().toImage()
    assert _pixels_matching(light_ink, QColor("#00ff00")) > 0, "the trigger label reads `menu.text`"
    assert _pixels_matching(light_ink, QColor("#0000ff")) == 0, "`dialog.text` no longer paints the trigger"
    assert_no_child_types(strip, Button)

    manager.set_theme("dark", qapp, await_ripples=False)
    manager._flush_pending_theme()
    qapp.processEvents()
    dark_ink = strip.grab().toImage()
    assert _pixels_matching(dark_ink, QColor("#ffff00")) > 0, "a theme switch re-resolves the trigger ink"
    assert _pixels_matching(dark_ink, QColor("#00ff00")) == 0


def test_keyboard_focus_description_names_the_focused_trigger(qapp, qtbot):
    _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES), ("Help", HELP_ENTRIES)])
    strip.setFocus(Qt.FocusReason.TabFocusReason)
    qapp.processEvents()
    strip._set_focused_index(1)
    qapp.processEvents()
    assert "Help" in strip.accessibleDescription()


# ---------------------------------------------------------------------------
# font measurement / DPR-safe icon raster (W7 follow-up)
# ---------------------------------------------------------------------------


def test_trigger_width_measures_with_the_resolved_ui_font(qapp, qtbot):
    """Plate width follows the same UI font the painter sets, not the widget font."""
    from PySide6.QtGui import QFontMetrics

    from sli_ui_toolkit.ui.managers.ui_font import ui_font

    UiScale.get_instance().set_factor(1.0)
    try:
        _host, strip = _make_strip(qtbot, [("File", FILE_ENTRIES)])
        expected = max(1, int(QFontMetrics(ui_font()).horizontalAdvance("File") + 2 * strip._h_pad()))
        assert strip._triggers[0].rect.width() == expected
    finally:
        UiScale.get_instance().set_factor(1.0)
        qapp.processEvents()


def test_trigger_icon_is_rasterized_at_the_painter_dpr(qapp, qtbot, monkeypatch):
    """Icons go through the DPR-safe helper with the paint device's ratio."""
    from PySide6.QtGui import QFontMetrics, QIcon, QPixmap

    import sli_ui_toolkit.ui.widgets.composite.menustrip.widget as mw

    pix = QPixmap(16, 16)
    pix.fill(Qt.GlobalColor.red)
    icon = QIcon(pix)

    seen: dict[str, object] = {}

    def fake_icon_pixmap(icon_value, size, *, dpr=None):
        seen["dpr"] = dpr
        seen["size"] = size
        return pix

    monkeypatch.setattr(mw, "normalized_icon_pixmap", fake_icon_pixmap)

    _host, strip = _make_strip(
        qtbot, [MenuStripMenu(title="File", entries=FILE_ENTRIES, icon=icon)]
    )
    from sli_ui_toolkit.ui.managers.ui_font import ui_font

    plain_width = max(1, int(QFontMetrics(ui_font()).horizontalAdvance("File") + 2 * strip._h_pad()))
    assert strip._triggers[0].rect.width() > plain_width, "an icon reserves plate width"
    strip.grab()  # force the paint path that rasterizes the icon
    assert "dpr" in seen, "the icon must be painted through normalized_icon_pixmap"
    assert seen["dpr"] is not None, "the painter's device ratio must be passed through"
    assert seen["size"] == strip._icon_width(), "the icon must keep the old 22 design-px size"


def test_a_lazy_icon_provider_is_painted(qapp, qtbot):
    """Non-QIcon handles resolve at paint time instead of being skipped."""
    from PySide6.QtGui import QIcon, QPixmap

    from sli_ui_toolkit.icons import lazy_icon

    pix = QPixmap(16, 16)
    pix.fill(Qt.GlobalColor.blue)
    stable = QIcon(pix)
    calls: list[int] = [0]

    def provider():
        calls[0] += 1
        return stable

    _host, strip = _make_strip(
        qtbot,
        [MenuStripMenu(title="File", entries=FILE_ENTRIES, icon=lazy_icon(provider))],
    )
    strip.grab()
    assert calls[0] > 0, "a lazy icon handle must be resolved during paint"
