"""A flyout must not lose its keyboard focus mid-fade (opening or closing).

Regression (measured live 2026-10-18, toolkit `FlyoutFadeController`):
``sync_container_visibility`` hides every direct child of the flyout while the
opacity is below 1.0, so only the pre-rendered snapshot shows. When the keyboard
focus sat on a row inside that container, hiding it made Qt fall back to the
window's **first tab-order widget** (the CSD menu trigger) for the rest of the
fade — the focus ring visibly hopped to the title bar and only returned when
``_finish_hide`` restored the anchor. The stale comment in ``_finish_hide``
blamed ``_unregister_nav_section``; the live stack (focusChanged) pointed here:

    on_fade_value_changed -> set_opacity -> sync_container_visibility -> child.setHidden(True)

Falsified by: removing the hold-focus handoff from ``sync_container_visibility``
— the focus leaves the flyout and lands on the window's first focusable.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.widgets.composite.base_flyout import BaseFlyout

FADE_MS = 60


def test_fade_out_keeps_focus_inside_the_closing_flyout(qtbot, qapp):
    host = QWidget()
    host.resize(400, 300)
    host.show()
    # The window's first tab-order widget — in the app this is the CSD menu
    # trigger, the widget the ring hopped to.
    early = QWidget(host)
    early.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    early.setGeometry(5, 5, 60, 24)
    early.show()
    anchor = QWidget(host)
    anchor.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    anchor.setGeometry(90, 5, 60, 24)
    anchor.show()

    flyout = BaseFlyout(host)
    row = QWidget(flyout)
    row.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    row.setGeometry(6, 6, 80, 22)
    row.show()
    flyout.show_aligned(
        anchor, "bottom-left", "top-left", offset=4,
        animation="fade", animation_duration_ms=FADE_MS,
    )
    qtbot.wait(FADE_MS * 3)
    row.setFocus(Qt.FocusReason.OtherFocusReason)
    assert QApplication.focusWidget() is row, "precondition: the row holds the keyboard focus"
    # The close is keyboard-driven (Esc): the ring resolver keys off the input
    # device, so without the mute the handed-off flyout WOULD paint the ring.
    from sli_ui_toolkit.managers import NavigationManager

    NavigationManager.get_instance()._last_input_keyboard = True

    # The hide fade's first step: children hidden, snapshot-only composite.
    flyout._fade.hide_fade_in_progress = True
    flyout._fade.opacity = 0.5
    flyout._fade.sync_container_visibility(flyout)

    focused = QApplication.focusWidget()
    assert focused is not None and (focused is flyout or flyout.isAncestorOf(focused)), (
        "focus left the closing flyout during the fade: "
        f"{focused!r} (the window's first element is {early!r})"
    )
    assert focused is not early, "focus hopped to the window's first tab-order widget"
    assert getattr(flyout, "_keyboard_focus", False) is False, (
        "the closing flyout must not paint its own ring (it would wrap the whole "
        "panel beside the selected row's ring — reported 2026-10-18)"
    )

    flyout._fade.hide_fade_in_progress = False
    for widget in (flyout, early, anchor, host):
        try:
            widget.deleteLater()
        except RuntimeError:
            pass


def test_fade_in_keeps_focus_inside_the_opening_flyout(qtbot, qapp):
    """The show fade hides direct children behind its snapshot too.

    Without the focus handoff on the show side, Qt moves focus from the row to
    the next focusable widget on the page for the duration of the fade. A host
    that closes transient UI on focus-left then hides the flyout ~6 ms after it
    opens, so the trigger appears dead after its first open/close cycle.
    """
    host = QWidget()
    host.resize(400, 300)
    host.show()
    qtbot.waitExposed(host)
    early = QWidget(host)
    early.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    early.setGeometry(5, 5, 60, 24)
    early.show()
    anchor = QWidget(host)
    anchor.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    anchor.setGeometry(90, 5, 60, 24)
    anchor.show()

    flyout = BaseFlyout(host)
    row = QWidget(flyout)
    row.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    row.setGeometry(6, 6, 80, 22)
    row.show()
    host.activateWindow()
    early.setFocus(Qt.FocusReason.OtherFocusReason)
    qtbot.waitUntil(lambda: QApplication.focusWidget() is early, timeout=2000)
    assert QApplication.focusWidget() is early, "precondition: page holds focus"

    flyout.show_aligned(
        anchor, "bottom-left", "top-left", offset=4,
        animation="slide-fade", animation_duration_ms=FADE_MS,
    )
    focused = QApplication.focusWidget()
    assert focused is not None and (focused is flyout or flyout.isAncestorOf(focused)), (
        "focus left the opening flyout during the fade: "
        f"{focused!r} (the window's first element is {early!r})"
    )
    assert focused is not early, "focus hopped to the page behind the flyout"

    qtbot.wait(FADE_MS * 3)
    assert QApplication.focusWidget() is row, (
        "the focused row must regain focus once the show fade finishes"
    )

    for widget in (flyout, early, anchor, host):
        try:
            widget.deleteLater()
        except RuntimeError:
            pass
