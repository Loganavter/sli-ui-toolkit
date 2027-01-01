"""A value changes only after an explicit Enter — the value-edit contract.

Owner request 2026-10-19 (colour-picker navigation now works): navigating must
never adjust a value. Arrows move the ring (Up/Down rows, Left/Right inside a
row); **Enter on a value control enters edit mode** (a visible affordance is
mandatory); in edit mode arrows (and W/A/S/D) adjust; Enter again commits; Esc
reverts to the value captured when edit mode was entered.

Before this, legacy section trial-dispatch gave a widget arrow first refusal
and the old flyout navigation section gave ``Slider`` unconditional
Left/Right, so a focused slider ate the navigation keys.

The tests drive REAL widgets through real keys: a canonical base surface for
"arrows navigate, value untouched", a standalone slider for the edit-mode
state machine, and a flyout for the capability path.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.managers import (
    ControlCapability,
    NavigationControl,
    NavigationManager,
    NavigationRegion,
    declare_control_capabilities,
)
from sli_ui_toolkit.widgets import BaseFlyout, Slider


class _Focusable(QWidget):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)


class _AcceptingWidget(QWidget):
    """A non-value control: accepts Left without any edit-mode contract."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.hits = 0
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt override)
        self.hits += 1
        event.accept()


def _two_row_host(qtbot):
    """host → row1 (a container holding ``top``), row2 (``neighbor`` + slider).

    The canonical base surface declares the two explicit control rows; the
    row 2 order is ``neighbor`` then ``slider``.
    """
    host = QWidget()
    host.resize(400, 200)
    qtbot.addWidget(host)

    row1 = QWidget(host)
    row1.setGeometry(10, 10, 120, 30)
    top = _Focusable("top", row1)
    top.setGeometry(0, 0, 120, 30)

    row2 = QWidget(host)
    row2.setGeometry(10, 60, 320, 40)
    neighbor = _Focusable("neighbor", row2)
    neighbor.setGeometry(0, 5, 80, 30)
    slider = Slider(Qt.Orientation.Horizontal, row2)
    slider.setGeometry(120, 5, 160, 30)
    slider.setRange(0, 100)
    slider.setValue(50)
    slider.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    host.show()
    qtbot.waitExposed(host)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[
                    [NavigationControl(top)],
                    [NavigationControl(neighbor), NavigationControl(slider)],
                ],
            )
        ],
        kind="base",
    )
    return host, top, row2, neighbor, slider


def _focus(widget: QWidget) -> None:
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()


def _press(widget: QWidget, key) -> None:
    QTest.keyClick(widget, key)
    QApplication.processEvents()


def _declare_single(host: QWidget, widget: QWidget) -> None:
    NavigationManager.get_instance().declare_surface(
        host,
        [NavigationRegion(layout="rows", rows=[[NavigationControl(widget)]])],
        kind="base",
    )


def _render(widget: QWidget) -> QImage:
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    widget.render(image)
    return image


def _diff_in_band(a: QImage, b: QImage) -> int:
    """Differing pixels in the central horizontal band (the track/thumb area)."""
    band_top = a.height() // 3
    band_bottom = (2 * a.height()) // 3
    count = 0
    for y in range(band_top, band_bottom):
        for x in range(a.width()):
            if a.pixel(x, y) != b.pixel(x, y):
                count += 1
    return count


# ---------------------------------------------------------------------------
# (a) navigating never adjusts a focused value control
# ---------------------------------------------------------------------------

def test_arrows_move_the_ring_and_never_change_a_focused_slider(qapp, qtbot):
    host, top, row2, neighbor, slider = _two_row_host(qtbot)
    base = slider.value()

    _focus(slider)
    assert QApplication.focusWidget() is slider

    # Left/Right stay navigation: the ring steps inside the row.
    _press(slider, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is neighbor, "Left must move the ring, not the value"
    assert slider.value() == base, "navigating with Left changed the slider value"

    _press(neighbor, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is slider
    assert slider.value() == base, "navigating with Right changed the slider value"

    # Up/Down stay navigation: the ring steps rows.
    _press(slider, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is top, "Up must move the ring, not the value"
    assert slider.value() == base, "navigating with Up changed the slider value"


# ---------------------------------------------------------------------------
# (b) Enter enters edit mode, arrows/WASD adjust, Enter commits
# ---------------------------------------------------------------------------

def test_enter_edits_arrows_and_wasd_adjust_and_enter_commits(qapp, qtbot):
    slider = Slider(Qt.Orientation.Horizontal)
    slider.setRange(0, 100)
    slider.setValue(50)
    slider.show()
    qtbot.addWidget(slider)
    _declare_single(slider, slider)
    _focus(slider)

    assert slider.is_editing() is False
    base = slider.value()

    _press(slider, Qt.Key.Key_Return)
    assert slider.is_editing() is True, "Enter on a value control must enter edit mode"

    _press(slider, Qt.Key.Key_Right)
    assert slider.value() > base, "Right in edit mode must raise the value"
    after_right = slider.value()

    _press(slider, Qt.Key.Key_D)
    assert slider.value() > after_right, "D in edit mode must raise the value"
    after_d = slider.value()

    _press(slider, Qt.Key.Key_Left)
    assert slider.value() < after_d, "Left in edit mode must lower the value"
    after_left = slider.value()

    _press(slider, Qt.Key.Key_A)
    assert slider.value() < after_left, "A in edit mode must lower the value"

    # Up/Down adjust too once editing (they are navigation keys while idle).
    before_up = slider.value()
    _press(slider, Qt.Key.Key_Up)
    assert slider.value() > before_up, "Up in edit mode must raise the value"
    before_down = slider.value()
    _press(slider, Qt.Key.Key_Down)
    assert slider.value() < before_down, "Down in edit mode must lower the value"
    committed = slider.value()

    _press(slider, Qt.Key.Key_Return)
    assert slider.is_editing() is False, "Enter again must leave edit mode"
    assert slider.value() == committed, "committing must keep the adjusted value"


# ---------------------------------------------------------------------------
# (c) Esc reverts to the value captured on entry
# ---------------------------------------------------------------------------

def test_escape_reverts_to_the_entry_value(qapp, qtbot):
    slider = Slider(Qt.Orientation.Horizontal)
    slider.setRange(0, 100)
    slider.setValue(50)
    slider.show()
    qtbot.addWidget(slider)
    _declare_single(slider, slider)
    _focus(slider)

    entry = slider.value()
    _press(slider, Qt.Key.Key_Return)
    assert slider.is_editing() is True
    for _ in range(3):
        _press(slider, Qt.Key.Key_Right)
    assert slider.value() != entry, "test setup: the value must have moved"

    _press(slider, Qt.Key.Key_Escape)
    assert slider.is_editing() is False, "Esc must leave edit mode"
    assert slider.value() == entry, "Esc must revert to the value captured on entry"


# ---------------------------------------------------------------------------
# (d) the editing affordance changes the render
# ---------------------------------------------------------------------------

def test_editing_paints_a_distinct_affordance(qapp, qtbot):
    slider = Slider(Qt.Orientation.Horizontal)
    slider.setRange(0, 100)
    slider.setValue(50)
    slider.show()
    qtbot.addWidget(slider)
    _declare_single(slider, slider)
    _focus(slider)
    slider._keyboard_focus = False
    QApplication.processEvents()

    idle = _render(slider)
    _press(slider, Qt.Key.Key_Return)
    assert slider.is_editing() is True
    editing = _render(slider)

    assert idle != editing, (
        "an editing slider renders identically to an idle one — the owner cannot "
        "tell 'the ring is on this slider' from 'this slider is being edited'"
    )
    assert _diff_in_band(idle, editing) > 0, (
        "the editing affordance must live on the track/thumb band"
    )


# ---------------------------------------------------------------------------
# (e) a control without declared capabilities never captures arrows
# ---------------------------------------------------------------------------

def test_widget_without_declared_capability_never_captures_arrows(qapp, qtbot):
    host = QWidget()
    host.resize(400, 200)
    qtbot.addWidget(host)
    row = QWidget(host)
    row.setGeometry(10, 10, 320, 40)
    plain = _AcceptingWidget(row)
    plain.setGeometry(0, 5, 120, 30)
    other = _Focusable("other", row)
    other.setGeometry(160, 5, 120, 30)
    host.show()
    qtbot.waitExposed(host)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(plain), NavigationControl(other)]],
            )
        ],
        kind="base",
    )
    _focus(plain)
    _press(plain, Qt.Key.Key_Right)
    assert plain.hits == 0, "a widget keyPressEvent must not receive captured arrows"
    assert QApplication.focusWidget() is other


def test_widget_declaring_idle_arrows_receives_them_through_capability(qapp, qtbot):
    """A focused timeline owns Left/Right while idle (RVE scrubber).

    ``DECLARED_KEYS`` is declared on the widget class with the exact keys;
    Up/Down stay normal row navigation.
    """
    class _IdleLeaf(QWidget):
        def __init__(self):
            super().__init__()
            self.hits: list[int] = []
            self.key_presses: list[int] = []
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        def handle_idle_key(self, key: int) -> bool:
            self.hits.append(int(key))
            return True

        def keyPressEvent(self, event):
            self.key_presses.append(int(event.key()))
            event.ignore()

    declare_control_capabilities(
        _IdleLeaf,
        capabilities={ControlCapability.DECLARED_KEYS},
        idle_keys={Qt.Key.Key_Left, Qt.Key.Key_Right},
    )
    host = QWidget()
    host.resize(300, 160)
    qtbot.addWidget(host)
    leaf = _IdleLeaf()
    leaf.setParent(host)
    leaf.setGeometry(10, 10, 120, 30)
    below = _Focusable("below", host)
    below.setGeometry(10, 70, 120, 30)
    host.show()
    qtbot.waitExposed(host)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(leaf)], [NavigationControl(below)]],
            )
        ],
        kind="base",
    )
    _focus(leaf)
    _press(leaf, Qt.Key.Key_Left)
    _press(leaf, Qt.Key.Key_Right)
    assert leaf.hits == [int(Qt.Key.Key_Left), int(Qt.Key.Key_Right)]
    assert leaf.key_presses == []
    _press(leaf, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is below


# ---------------------------------------------------------------------------
# flyout path: the unconditional first-refusal is gated on edit mode
# ---------------------------------------------------------------------------

def _flyout_with_slider(qtbot):
    host = QWidget()
    host.resize(400, 300)
    qtbot.addWidget(host)
    host.show()
    qtbot.waitExposed(host)

    anchor = _Focusable("anchor", host)
    anchor.setGeometry(10, 10, 80, 24)
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows", rows=[[NavigationControl(anchor)]]
            )
        ],
        kind="base",
    )

    flyout = BaseFlyout(host)
    slider = Slider(Qt.Orientation.Horizontal)
    slider.setRange(0, 100)
    slider.setValue(50)
    flyout.add_row("Opacity", slider)
    flyout.show_aligned(anchor, "top-left", "top-left", grab_focus=False)
    QApplication.processEvents()
    return host, flyout, slider


def test_focus_out_cancels_value_edit_through_canonical_state(qapp, qtbot):
    slider = Slider(Qt.Orientation.Horizontal)
    slider.setRange(0, 100)
    slider.setValue(50)
    host = QWidget()
    host.resize(300, 120)
    qtbot.addWidget(host)
    slider.setParent(host)
    slider.setGeometry(10, 10, 160, 30)
    other = _Focusable("other", host)
    other.setGeometry(10, 70, 120, 30)
    host.show()
    qtbot.waitExposed(host)
    _declare_single(
        host, slider
    )
    _focus(slider)

    entry = slider.value()
    _press(slider, Qt.Key.Key_Return)
    _press(slider, Qt.Key.Key_Right)
    assert slider.is_editing() is True
    assert slider.value() != entry

    _focus(other)
    assert slider.is_editing() is False
    assert slider.value() == entry, "focus loss must not commit or discard the entry value"
    mgr = NavigationManager.get_instance()
    assert mgr._control_edit_states.get(id(slider), False) is False


def test_flyout_gates_value_arrows_on_edit_mode(qapp, qtbot):
    host, flyout, slider = _flyout_with_slider(qtbot)
    _focus(slider)
    assert QApplication.focusWidget() is slider
    base = slider.value()

    # Not editing: Left/Right must NOT be eaten by the slider.
    _press(slider, Qt.Key.Key_Right)
    assert slider.value() == base, "the flyout handed Right to a non-editing slider"

    # Enter enters edit mode through the flyout's first-refusal path, then the
    # arrows adjust the value (including Up/Down, which navigate otherwise).
    _press(slider, Qt.Key.Key_Return)
    assert slider.is_editing() is True, "Enter through the flyout must enter edit mode"
    _press(slider, Qt.Key.Key_Right)
    assert slider.value() > base, "Right in flyout edit mode must raise the value"
    raised = slider.value()
    _press(slider, Qt.Key.Key_Up)
    assert slider.value() > raised, "Up in flyout edit mode must raise the value"
    committed = slider.value()

    _press(slider, Qt.Key.Key_Return)
    assert slider.is_editing() is False
    assert slider.value() == committed
    assert QApplication.focusWidget() is slider, "editing must not move the ring away"
