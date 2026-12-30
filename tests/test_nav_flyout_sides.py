"""Per-side flyout metadata + group ownership (``NavigationManager``).

Regression (Improve-ImgSLI magnifier group, 2026-10-19): the old single-slot
registry kept ONE extension per anchor, so a value pill linked *above* a
button and a settings panel linked *below* the same button silently
overwrote each other. The registry is now per ``(anchor, side)`` with a
group-level variant (``link_group`` / ``bind_group_flyout``) so one
registration serves every focusable member of a group; canonical surfaces
read :meth:`NavigationManager.flyout_side` to map the bound side to an
``opener`` edge.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout, QWidget

from sli_ui_toolkit.managers import NavigationManager, bind_flyout


def _group_button(qtbot):
    """A shown window with a group container holding one focusable button."""
    win = QWidget()
    group = QWidget(win)
    layout = QHBoxLayout(group)
    button = QWidget(group)
    layout.addWidget(button)
    qtbot.addWidget(win)
    win.show()
    qtbot.waitExposed(win)
    return win, group, button


def test_links_keep_both_sides(qapp, qtbot):
    mgr = NavigationManager.get_instance()
    win, _group, button = _group_button(qtbot)
    above, below = QWidget(win), QWidget(win)
    above.show()
    below.show()

    mgr.link(button, above, "above")
    mgr.link(button, below, "below")

    assert mgr.extension_for(button, "above") is above
    assert mgr.extension_for(button, "below") is below

    mgr.unlink(button, "above")
    assert mgr.extension_for(button, "above") is None
    assert mgr.extension_for(button, "below") is below


def test_group_flyout_serves_every_member(qapp, qtbot):
    mgr = NavigationManager.get_instance()
    win, group, button = _group_button(qtbot)
    panel = QWidget(win)
    panel.show()

    mgr.link_group(group, panel, "below")

    assert mgr.extension_for(button, "below") is panel
    assert mgr.extension_owner(panel) is button


def test_group_link_does_not_shadow_owner_side(qapp, qtbot):
    """A member's own per-side link wins over the group link on the same side."""
    mgr = NavigationManager.get_instance()
    win, group, button = _group_button(qtbot)
    panel = QWidget(win)
    pill = QWidget(win)
    panel.show()
    pill.show()

    mgr.link_group(group, panel, "below")
    mgr.link(button, pill, "below")

    assert mgr.extension_for(button, "below") is pill

    mgr.unlink(button, "below")
    assert mgr.extension_for(button, "below") is panel


def test_flyout_side_metadata_maps_to_opener_edge(qapp, qtbot):
    """Up from an above-bound flyout pops the canonical layer to its opener."""
    from sli_ui_toolkit.widgets import BaseFlyout

    host = QWidget()
    layout = QVBoxLayout(host)
    anchor = QWidget()
    anchor.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    layout.addWidget(anchor)
    qtbot.addWidget(host)
    host.show()
    qtbot.waitExposed(host)

    flyout = BaseFlyout(host)
    row = QWidget(flyout)
    row_layout = QVBoxLayout(row)
    cell = QWidget(row)
    cell.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    row_layout.addWidget(cell)
    flyout.content_layout.addWidget(row)
    flyout.resize(200, 100)

    mgr = NavigationManager.get_instance()
    bind_flyout(anchor, flyout, side="above")
    assert mgr.flyout_side(flyout) == "above"
    assert mgr._extensions[anchor]["above"] is flyout

    anchor.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is anchor
    flyout.show_aligned(
        anchor, "top-center", "bottom-center", offset=4,
        grab_focus=True, register_nav_section=True,
    )
    qapp.processEvents()
    assert mgr.extension_for(anchor, "above") is flyout
    node = mgr.top_layer
    assert node is not None and node.owner is flyout and node.kind == "flyout"
    assert QApplication.focusWidget() is cell

    QTest.keyClick(cell, Qt.Key.Key_Up)
    qapp.processEvents()
    assert mgr.top_layer is None or mgr.top_layer.owner is not flyout
    assert QApplication.focusWidget() is anchor


def test_hidden_flyout_is_not_returned(qapp, qtbot):
    mgr = NavigationManager.get_instance()
    win, group, button = _group_button(qtbot)
    panel = QWidget(win)  # registered but never shown

    mgr.link_group(group, panel, "below")

    assert mgr.extension_for(button, "below") is None


def test_destroyed_flyout_is_forgotten(qapp, qtbot):
    import shiboken6

    mgr = NavigationManager.get_instance()
    win, _group, button = _group_button(qtbot)
    flyout = QWidget(win)
    flyout.show()
    mgr.link(button, flyout, "above")

    shiboken6.delete(flyout)

    assert mgr.extension_for(button, "above") is None
