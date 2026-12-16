"""ToastProgressBar paints accent fill over a rounded track."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.buttons import Button
from sli_ui_toolkit.ui.widgets.composite.toast import (
    ToastAction,
    ToastNotification,
    ToastProgressBar,
)

APP = QApplication.instance() or QApplication([])


def _register_toast_palette() -> None:
    tm = ThemeManager.get_instance()
    light = {
        "accent": QColor("#0078D4"),
        "toast.background": QColor("#ffffff"),
        "toast.text": QColor("#000000"),
        "toast.border": QColor("#19000000"),
        "toast.progress.background": QColor("#24000000"),
        "toast.progress.fill": QColor("#0078D4"),
    }
    tm.register_palettes(light_palette=light, dark_palette=light)
    tm.set_theme("light", APP)


def test_toast_progress_bar_value_and_colors():
    _register_toast_palette()
    bar = ToastProgressBar()
    bar.setRange(0, 100)
    bar.resize(200, 6)
    bar.setValue(40)
    assert bar.value() == 40
    assert bar._fill_color().name() == "#0078d4"
    assert bar._track_color().alpha() > 0
    # Smoke: paint path must not raise.
    bar.grab()


def test_toast_width_does_not_shrink_on_shorter_label():
    _register_toast_palette()
    host = QWidget()
    host.resize(800, 600)
    toast = ToastNotification(host)
    assert toast.message_label._pixel_size_override == 15, (
        "toast text uses the app body scale, not the small 12px body variant"
    )
    toast.show_message(
        "Saving\n.../long/path/to/result.png...",
        max_width=360,
        progress=10,
        duration=0,
    )
    wide = toast.width()
    toast.update_message(
        "Saved result.png",
        max_width=360,
        success=True,
        duration=0,
        actions=[],
        progress=100,
    )
    assert toast.width() == wide
    assert toast.progress_bar.value() == 100


def _plain_wrapper_children(toast):
    return [c for c in toast.findChildren(QWidget) if type(c) is QWidget]


def test_toast_has_no_visual_only_wrapper_widgets():
    """Content/action/progress sections are layouts, not wrapper QWidgets."""
    _register_toast_palette()
    host = QWidget()
    host.resize(800, 600)
    toast = ToastNotification(host)

    for name in ("content_widget", "action_row", "progress_container"):
        assert not hasattr(toast, name)

    # The painted leaves hang off the toast, with no wrapper in between.
    assert toast.message_label.parentWidget() is toast
    assert toast.progress_bar.parentWidget() is toast
    assert _plain_wrapper_children(toast) == []

    toast.show_message("Hello", max_width=320, duration=0)
    assert toast.progress_bar.isHidden()
    assert not toast._actions_visible
    assert not [c for c in toast.findChildren(Button)]

    # Action buttons appear only when actions exist, directly on the toast.
    toast.update_message(
        "Hello",
        max_width=320,
        success=True,
        duration=0,
        actions=[ToastAction("Retry", callback=lambda: None)],
    )
    buttons = [c for c in toast.findChildren(Button) if c.parentWidget() is toast]
    assert len(buttons) == 1
    assert toast._actions_visible
    assert _plain_wrapper_children(toast) == []

    toast.show_message("Done", max_width=320, progress=100, duration=0)
    assert not toast.progress_bar.isHidden()
    assert toast.progress_bar.value() == 100
    assert not toast._actions_visible
    assert _plain_wrapper_children(toast) == []
    toast.hide_and_close()


def test_a_toast_without_progress_reserves_no_progress_margin():
    """The flattened progress layout contributes nothing while its bar is hidden."""
    _register_toast_palette()
    host = QWidget()
    host.resize(800, 600)
    host.show()
    toast = ToastNotification(host)
    toast.show_message("Hello", max_width=320, duration=0)
    QApplication.processEvents()

    assert toast.progress_bar.isHidden()
    assert toast.progress_layout.sizeHint().height() == 0, (
        "a hidden progress bar must not leave its flattened layout's margins in the toast height")
    assert toast.height() == toast.main_layout.sizeHint().height(), (
        f"the no-progress toast is {toast.height()} px tall for a {toast.main_layout.sizeHint().height()} px body")

    toast.update_message("Hello", max_width=320, success=True, progress=10, duration=0)
    QApplication.processEvents()
    assert not toast.progress_bar.isHidden()
    assert toast.progress_layout.sizeHint().height() > 0
    assert toast.progress_layout.contentsMargins().bottom() > 0

    toast.update_message(None, max_width=320, success=True, progress=None, duration=0)
    QApplication.processEvents()
    assert toast.progress_bar.isHidden()
    assert toast.progress_layout.sizeHint().height() == 0
    toast.hide_and_close()


def test_action_row_hit_region_survives_flattening():
    """The flattened row still shields the toast from a click on its free space."""
    _register_toast_palette()
    host = QWidget()
    host.resize(800, 600)
    host.show()
    toast = ToastNotification(host)
    called = []
    toast.show_message(
        "Hello",
        max_width=320,
        duration=0,
        actions=[ToastAction("Retry", callback=lambda: called.append(1), dismiss=False)],
    )
    QApplication.processEvents()

    button = next(c for c in toast.findChildren(Button))
    row = toast.action_row_layout.geometry()
    # The flattened layout reports toast-local geometry, same as the old
    # wrapper's rect mapped from the toast.
    assert row.contains(button.pos()), (
        f"row {row} does not contain button at {button.pos()}"
    )

    # The trailing stretch is empty: a click there reaches the toast's
    # mousePressEvent, which must NOT dismiss while the row is visible.
    QTest.mouseClick(
        toast,
        Qt.MouseButton.LeftButton,
        pos=QPoint(row.right() - 2, row.center().y()),
    )
    assert not toast._closing

    # A click outside the row (top-left margin, no child there) still closes.
    QTest.mouseClick(toast, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
    assert toast._closing
