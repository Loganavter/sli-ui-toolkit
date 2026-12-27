from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QSizePolicy

from sli_ui_toolkit.widgets import Button, IconListItem, IconListWidget
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.buttons.content import IconTextContent
from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState


def test_icon_list_widget_button_factory_builds_custom_rows(qapp):
    built = []

    def factory(item):
        btn = Button(text=item.text, badge=3, variant="surface", size=(0, 40))
        built.append(btn)
        return btn

    widget = IconListWidget(button_factory=factory)
    widget.add_item("Alerts")
    row = widget._rows[0]

    assert row.custom is True
    assert row.button is built[0]
    assert row.button.getVariant() == "surface"


def test_icon_list_widget_button_factory_selection_still_works(qapp):
    def factory(item):
        return Button(text=item.text, variant="surface", size=(0, 40))

    widget = IconListWidget(button_factory=factory)
    widget.add_item("First")
    widget.add_item("Second")

    widget.setCurrentRow(1)

    assert widget.currentRow() == 1
    assert widget._rows[1].button.isChecked()
    assert not widget._rows[0].button.isChecked()


def test_icon_list_widget_button_factory_skips_default_icon_management(qapp):
    def factory(item):
        return Button(icon="settings", text=item.text, variant="surface", size=(0, 40))

    widget = IconListWidget(button_factory=factory, selected_icon_mode="invert")
    widget.add_item("Custom", icon="settings")
    row = widget._rows[0]

    # Default icon-swap/pixmap bookkeeping is skipped for factory-built rows —
    # the app's Button owns its own icon.
    assert row.normal_pixmap is None
    assert row.selected_pixmap is None

    widget.setCurrentRow(0)
    assert row.button.isChecked()


def test_icon_list_widget_resolves_string_icons(qapp):
    widget = IconListWidget()
    widget.add_item("Settings", icon="settings")

    row = widget._rows[0]

    assert row.normal_pixmap is not None
    assert not row.normal_pixmap.isNull()
    content = row.button._build_region_content(row.button.regions()[0])
    assert isinstance(content, IconTextContent)


def test_icon_list_widget_set_icon_updates_row_pixmap(qapp):
    widget = IconListWidget()
    item = widget.add_item("Settings")

    item.setIcon("settings")
    row = widget._rows[0]

    assert row.normal_pixmap is not None
    assert not row.normal_pixmap.isNull()


def test_icon_list_widget_set_icon_accepts_icon_pair(qapp):
    widget = IconListWidget(selected_icon_mode="replace")
    item = widget.add_item("Settings")

    item.setIcon(("settings", "help"))
    row = widget._rows[0]

    assert row.icon == "settings"
    assert row.selected_icon == "help"
    assert row.normal_pixmap is not None
    assert row.selected_pixmap is not None
    assert row.selected_pixmap.cacheKey() != row.normal_pixmap.cacheKey()


def test_icon_list_widget_selection_updates_button_region_state(qapp):
    widget = IconListWidget()
    widget.add_item("Settings", icon="settings")

    widget.setCurrentRow(0)

    row = widget._rows[0]
    assert row.button.isChecked()
    assert ButtonState.CHECKED in row.button.region_states("_main")


def test_icon_list_widget_paints_icon_pixels(qtbot):
    widget = IconListWidget()
    widget.add_item("Settings", icon="settings")
    row = widget._rows[0]
    row.button.setFixedSize(180, 44)
    qtbot.addWidget(widget)
    row.button.show()
    qtbot.waitExposed(row.button)

    image = QImage(row.button.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    # PySide6 requires targetOffset when rendering into a QPainter.
    row.button.render(painter, QPoint())
    painter.end()

    icon_pixels = 0
    for x in range(8, 44):
        for y in range(8, 36):
            if image.pixelColor(x, y).alpha() > 0:
                icon_pixels += 1

    assert icon_pixels > 0


def test_icon_list_widget_default_selected_icon_mode_inverts(qapp):
    widget = IconListWidget()
    widget.add_item("Settings", icon="settings")
    row = widget._rows[0]

    assert widget.selectedIconMode() == "invert"
    assert row.selected_pixmap is not None
    assert not row.selected_pixmap.isNull()
    assert row.selected_pixmap.cacheKey() != row.normal_pixmap.cacheKey()


def test_icon_list_widget_replace_mode_uses_selected_icon(qapp):
    widget = IconListWidget(selected_icon_mode="replace")
    widget.add_item("Settings", icon="settings", selected_icon="help")
    row = widget._rows[0]

    assert row.selected_icon == "help"
    assert row.selected_pixmap is not None
    assert not row.selected_pixmap.isNull()
    assert row.selected_pixmap.cacheKey() != row.normal_pixmap.cacheKey()


def test_icon_list_widget_replace_mode_accepts_icon_pair(qapp):
    widget = IconListWidget(selected_icon_mode="replace")
    widget.set_items([IconListItem(text="Settings", icon=("settings", "help"))])
    row = widget._rows[0]

    assert row.icon == "settings"
    assert row.selected_icon == "help"
    assert row.selected_pixmap is not None
    assert not row.selected_pixmap.isNull()


def test_icon_list_widget_set_selected_icon_mode_refreshes_icons(qapp):
    widget = IconListWidget(selected_icon_mode="replace")
    item = widget.add_item("Settings", icon="settings", selected_icon="help")
    row = widget._rows[0]
    replace_key = row.selected_pixmap.cacheKey()

    widget.setSelectedIconMode("invert")

    assert widget.selectedIconMode() == "invert"
    assert row.selected_pixmap is not None
    assert row.selected_pixmap.cacheKey() != replace_key

    item.setSelectedIcon("calendar")
    widget.setSelectedIconMode("replace")

    assert row.selected_icon == "calendar"
    assert row.selected_pixmap is not None
    assert row.selected_pixmap.cacheKey() != row.normal_pixmap.cacheKey()


def test_icon_list_widget_rows_shrink_below_text_minimum(qapp):
    long_text = "Very long navigation entry that should not stretch the sidebar"
    widget = IconListWidget()
    item = widget.add_item(long_text, icon="settings")
    row = widget._rows[0]

    assert row.button.minimumWidth() == 0
    assert row.button.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Ignored
    assert row.button.toolTip() == ""

    updated_text = "Updated long navigation entry without a duplicate tooltip"
    item.setText(updated_text)

    assert row.button.toolTip() == ""

    # Layout-level regression: in a narrowed host the row must shrink
    # below its text width (so ContentLayer elides) instead of wedging
    # the host at the widest entry and clipping at the viewport.
    from PySide6.QtWidgets import QWidget, QVBoxLayout

    host = QWidget()
    layout = QVBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(widget)
    host.resize(120, 100)
    host.show()
    qapp.processEvents()
    assert row.button.width() < row.button.sizeHint().width()
    assert row.button.width() <= 120


def test_nav_row_content_elides_text_to_available_width(qapp):
    long_text = "Navigation entry with text that cannot fit"
    widget = IconListWidget()
    widget.add_item(long_text, icon="settings")
    button = widget._rows[0].button
    button.setFixedSize(96, 44)

    class FakePainter:
        def __init__(self, source):
            self.source = source
            self.drawn_text = None

        def fontMetrics(self):
            return self.source.fontMetrics()

        def setFont(self, _font):
            pass

        def setPen(self, _pen):
            pass

        def drawPixmap(self, *_args):
            pass

        def drawText(self, _rect, _flags, text):
            self.drawn_text = text

    painter = FakePainter(button)
    ctx = button._make_context(painter)
    content = ctx.content
    assert isinstance(content, IconTextContent)

    content.draw(ctx, ThemeManager.get_instance())

    assert painter.drawn_text is not None
    assert painter.drawn_text != long_text
    assert "…" in painter.drawn_text


def test_scrollbar_appearance_does_not_shift_content(qapp):
    """The nav content keeps its width when the scrollbar appears (the
    floating overlay scrollbar reserves no layout space)."""
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QWidget, QVBoxLayout

    host = QWidget()
    layout = QVBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    host.resize(200, 120)
    widget = IconListWidget()
    layout.addWidget(widget)
    host.show()
    qapp.processEvents()

    for i in range(10):
        widget.add_item(f"Item {i}")
    _spin_event_loop(qapp)
    # Available on overflow, visible only after activity: the overlay bar must not flash on creation.
    assert widget._scroll.custom_v_scrollbar._available
    widget._scroll.custom_v_scrollbar._poke()
    assert widget._scroll.custom_v_scrollbar.isVisible()
    width_with_scrollbar = widget._host.width()
    assert width_with_scrollbar > 0

    widget.clear()
    for i in range(1):
        widget.add_item(f"Item {i}")
    _spin_event_loop(qapp)
    # The overlay bar fades out instead of disappearing instantly.
    for _ in range(40):
        if not widget._scroll.custom_v_scrollbar.isVisible():
            break
        _spin_event_loop(qapp)
    assert not widget._scroll.custom_v_scrollbar.isVisible()
    assert widget._host.width() == width_with_scrollbar


def test_icon_list_widget_composite_rows_defer_transient_timers(qapp):
    """40 nav rows construct without per-row ripple/repeat/marquee timers.

    The shared composite Button primitive allocates those timers on first use
    (ripple trigger / marquee paint), so batch construction pays no QTimer cost.
    """
    from sli_ui_toolkit.ui.widgets.composite.sidebar_nav_list.rows import (
        _CompositeRowButton,
    )

    widget = IconListWidget()
    widget.set_items([IconListItem(text=f"Row {i}", icon="settings") for i in range(40)])

    assert len(widget._rows) == 40
    buttons = [row.button for row in widget._rows]
    assert all(isinstance(button, _CompositeRowButton) for button in buttons)
    assert all(button._auto_repeat_timer is None for button in buttons)
    assert all(button._ripple._timer is None for button in buttons)
    assert all(not hasattr(button, "_marquee_driver") for button in buttons)
    # Style properties remain readable through read_widget_style().
    assert all(button.property("variant") == "sidebar_nav" for button in buttons)
    assert all(button.property("iconSizePx") == 24 for button in buttons)
    assert all(button.focusPolicy() == Qt.FocusPolicy.StrongFocus for button in buttons)

    buttons[0]._ripple.trigger(QPointF(10, 10))
    assert buttons[0]._ripple._timer is not None
    assert buttons[1]._ripple._timer is None


def test_icon_list_widget_composite_row_matches_button_paint_and_states(qapp):
    """The lighter row primitive paints and reacts identically to plain Button."""
    from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState
    from sli_ui_toolkit.ui.widgets.composite.sidebar_nav_list.rows import (
        _CompositeRowButton,
        _make_nav_row_button,
    )

    fast = _make_nav_row_button("Settings", "settings", 44, 24)
    plain = Button(
        icon="settings",
        text="Settings",
        toggle=False,
        size=(0, 44),
        variant="sidebar_nav",
        corner_radius=6,
        icon_size=24,
        gap=fast._gap_px,
        content_align=fast._content_align,
        content_padding=(fast._content_padding[0], 0.0, fast._content_padding[2], 0.0),
    )
    assert isinstance(fast, _CompositeRowButton)
    assert fast.sizeHint() == plain.sizeHint()
    assert fast.minimumSizeHint() == plain.minimumSizeHint()
    assert fast.field_rect() == plain.field_rect()
    assert fast.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert fast.getVariant() == plain.getVariant()

    fast.setFixedSize(180, 44)
    plain.setFixedSize(180, 44)
    fast.show()
    plain.show()
    qapp.processEvents()

    def pixels(button):
        image = button.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
        return bytes(image.constBits())

    def same_paint(states):
        for button in (fast, plain):
            button._states.clear()
            button._states.update(states)
            button.update()
        qapp.processEvents()
        assert pixels(fast) == pixels(plain)

    same_paint(())
    for state in (ButtonState.HOVERED, ButtonState.PRESSED, ButtonState.CHECKED):
        same_paint((state,))

    fast.setEnabled(False)
    plain.setEnabled(False)
    fast.update()
    plain.update()
    qapp.processEvents()
    assert pixels(fast) == pixels(plain)


def test_icon_list_widget_composite_row_auto_repeat_lifecycle(qtbot):
    """setAutoRepeat(True) on a nav row materializes its deferred QTimer on press.

    The shared composite primitive defers the auto-repeat QTimer until a press
    actually needs it; stop/disable/destroy paths must remain None-safe.
    """
    from PySide6.QtGui import QCursor

    widget = IconListWidget()
    widget.add_item("Repeating row", icon="settings")
    widget.resize(220, 120)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.waitExposed(widget)
    button = widget.row_button(0)
    button.setAutoRepeat(True)
    button.setAutoRepeatDelay(20)
    button.setAutoRepeatInterval(20)
    assert button.autoRepeat() is True
    assert button._auto_repeat_timer is None

    counts = {"clicked": 0, "pressed": 0}
    button.clicked.connect(lambda: counts.__setitem__("clicked", counts["clicked"] + 1))
    button.pressed.connect(lambda: counts.__setitem__("pressed", counts["pressed"] + 1))

    original = QCursor.pos()
    QCursor.setPos(button.mapToGlobal(button.rect().center()))
    qtbot.mousePress(button, Qt.MouseButton.LeftButton, pos=button.rect().center())
    try:
        assert button._auto_repeat_timer is not None
        assert button._auto_repeat_timer.isActive()
        qtbot.wait(120)
        assert counts["clicked"] >= 2
        assert counts["pressed"] >= 2
        assert button._auto_repeat_holding is True
        button.setAutoRepeat(False)
        assert button._auto_repeat_timer is not None
        assert not button._auto_repeat_timer.isActive()
    finally:
        qtbot.mouseRelease(button, Qt.MouseButton.LeftButton, pos=button.rect().center())
        qtbot.wait(10)
        QCursor.setPos(original)

    assert button._auto_repeat_holding is False
    assert not button._auto_repeat_timer.isActive()


def _spin_event_loop(qapp):
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    QTimer.singleShot(50, loop.quit)
    loop.exec()
    qapp.processEvents()
