"""Explicit navigation layer stack: top-layer ownership, focus and stale pruning."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
import shiboken6
from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.managers.navigation_layers import LAYER_KINDS, NavigationLayer
from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
from sli_ui_toolkit.ui.managers.navigation_sections import ToolbarRowsSection


class _SpyCell(QWidget):
    """Focusable leaf that records keyPressEvent deliveries."""

    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.key_presses: list[int] = []
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        self.key_presses.append(int(event.key()))
        event.ignore()


class _ClaimSection:
    def __init__(self, owner: QWidget, cell: _SpyCell, claim_keys) -> None:
        self._owner = owner
        self._cell = cell
        self._claim_keys = frozenset(claim_keys)
        self.navigate_calls: list[int] = []

    def owns(self, widget) -> bool:
        return widget is self._cell or widget is self._owner

    def navigate(self, key, widget) -> bool:
        self.navigate_calls.append(int(key))
        return key in self._claim_keys

    def focus_first(self, ref_x=None, *, reason) -> bool:
        self._cell.setFocus(reason)
        return True

    def focus_last(self, ref_x=None, *, reason) -> bool:
        return self.focus_first(ref_x, reason=reason)

    @property
    def extra_keys(self):
        return self._claim_keys


class _ModalRowsSection:
    def __init__(self, owner: QWidget, cells: list[_SpyCell]) -> None:
        self._owner = owner
        self._cells = list(cells)
        self.navigate_calls: list[int] = []

    @property
    def modal(self) -> bool:
        return True

    def owns(self, widget) -> bool:
        return widget in self._cells or widget is self._owner

    def navigate(self, key, widget) -> bool:
        self.navigate_calls.append(int(key))
        if widget not in self._cells:
            return False
        idx = self._cells.index(widget)
        if key == Qt.Key.Key_Down and idx < len(self._cells) - 1:
            self._cells[idx + 1].setFocus(Qt.FocusReason.OtherFocusReason)
            return True
        return False

    def focus_first(self, ref_x=None, *, reason) -> bool:
        if not self._cells:
            return False
        self._cells[0].setFocus(reason)
        return True

    def focus_last(self, ref_x=None, *, reason) -> bool:
        if not self._cells:
            return False
        self._cells[-1].setFocus(reason)
        return True

    @property
    def extra_keys(self):
        return frozenset()


def _show_host(qapp, qtbot, width: int = 520, height: int = 420) -> QWidget:
    host = QWidget()
    host.resize(width, height)
    qtbot.addWidget(host)
    host.show()
    QApplication.setActiveWindow(host)
    qapp.processEvents()
    return host


def _focus(qapp, widget: QWidget) -> None:
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is widget


def _press(qapp, key) -> None:
    focused = QApplication.focusWidget()
    assert focused is not None, "test setup: nothing has focus"
    QTest.keyClick(focused, key)
    qapp.processEvents()


def _base_stack(qapp, qtbot):
    host = _show_host(qapp, qtbot)
    base = [_SpyCell(f"b{i}", host) for i in range(3)]
    for i, cell in enumerate(base):
        cell.setGeometry(20, 20 + i * 44, 90, 30)
        cell.show()
    section = ToolbarRowsSection(lambda: list(base), tag="base")
    mgr = NavigationManager.get_instance()
    mgr.register(host, section)
    QApplication.processEvents()
    return host, mgr, base


def _popup_grid(qapp, host, prefix: str = "p"):
    popup = QWidget(host)
    popup.setGeometry(180, 80, 240, 130)
    row0 = QWidget(popup)
    row0.setGeometry(0, 0, 240, 60)
    row1 = QWidget(popup)
    row1.setGeometry(0, 62, 240, 60)
    cells = {}
    for row_name, row, y in (("0", row0, 8), ("1", row1, 8)):
        for col_name, x in (("0", 12), ("1", 126)):
            label = f"{prefix}{row_name}{col_name}"
            cell = _SpyCell(label, row)
            cell.setGeometry(x, y, 86, 32)
            cell.show()
            cells[label] = cell
    for widget in (popup, row0, row1):
        widget.show()
    QApplication.processEvents()
    return popup, row0, row1, cells


def _single_row_layer(qapp, host, prefix: str, count: int = 2, *, y: int = 0):
    owner = QWidget(host)
    owner.setGeometry(220, 240 + y, 240, 70)
    row = QWidget(owner)
    row.setGeometry(0, 0, 240, 50)
    cells = []
    for i in range(count):
        cell = _SpyCell(f"{prefix}{i}", row)
        cell.setGeometry(12 + i * 110, 8, 88, 32)
        cell.show()
        cells.append(cell)
    owner.show()
    row.show()
    QApplication.processEvents()
    return owner, row, cells


@pytest.fixture(autouse=True)
def _isolate_layers(qapp, navigation_manager_reset):
    mgr = navigation_manager_reset
    while mgr.pop_navigation_layer():
        pass
    yield mgr
    while mgr.pop_navigation_layer():
        pass
    try:
        mgr._layer_reclaim_pending = False
    except Exception:
        pass
    qapp.processEvents()


def test_popup_layer_owns_arrows_tab_and_escape_restores_opener(qapp, qtbot):
    host, mgr, base = _base_stack(qapp, qtbot)
    _focus(qapp, base[0])
    popup, row0, row1, cells = _popup_grid(qapp, host)
    closed: list[str] = []
    layer = mgr.push_navigation_layer(
        popup,
        kind="popup",
        rows=lambda: [row0, row1],
        name="test-popup",
        on_close=lambda: closed.append("closed"),
    )
    assert mgr.navigation_layers == (layer,)
    assert mgr.top_navigation_layer is layer
    assert layer.name == "test-popup"
    assert layer.opener is base[0]
    assert QApplication.focusWidget() is cells["p00"]

    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is cells["p01"]
    # Row edge consumes: no leak into the base section.
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is cells["p01"]
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is cells["p11"]
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is cells["p11"]
    _press(qapp, Qt.Key.Key_Left)
    assert QApplication.focusWidget() is cells["p10"]
    _press(qapp, Qt.Key.Key_Up)
    assert QApplication.focusWidget() is cells["p00"]
    _press(qapp, Qt.Key.Key_Home)
    assert QApplication.focusWidget() is cells["p00"]
    _press(qapp, Qt.Key.Key_End)
    assert QApplication.focusWidget() in cells.values()

    # Tab/Backtab cycle only inside the layer owner and wrap.
    _focus(qapp, cells["p00"])
    seen = []
    for _ in range(4):
        _press(qapp, Qt.Key.Key_Tab)
        focused = QApplication.focusWidget()
        assert focused in cells.values()
        seen.append(focused)
    assert set(seen) == set(cells.values())
    assert seen[-1] is cells["p00"]
    _press(qapp, Qt.Key.Key_Backtab)
    assert QApplication.focusWidget() is cells["p11"]

    # Lower section and lower/top widget key handlers never saw navigation keys.
    assert base[0].key_presses == []
    assert all(not base[i].key_presses for i in range(3))
    assert all(not cell.key_presses for cell in cells.values())

    _press(qapp, Qt.Key.Key_Escape)
    assert closed == ["closed"]
    assert mgr.navigation_layers == ()
    assert mgr.top_navigation_layer is None
    assert QApplication.focusWidget() is base[0]


def test_pop_twice_lifo_restores_previous_layer_focus(qapp, qtbot):
    host, mgr, base = _base_stack(qapp, qtbot)
    _focus(qapp, base[0])
    flyout, frow, fcells = _single_row_layer(qapp, host, "f", y=0)
    menu, mrow0, mrow1, mcells = _popup_grid(qapp, host, prefix="m")
    flyout_closed: list[str] = []
    menu_closed: list[str] = []

    flyer = mgr.push_navigation_layer(
        flyout,
        kind="flyout",
        rows=lambda: [frow],
        on_close=lambda: flyout_closed.append("flyout"),
    )
    assert QApplication.focusWidget() is fcells[0]
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is fcells[1]

    menu_layer = mgr.push_navigation_layer(
        menu,
        kind="menu",
        rows=lambda: [mrow0, mrow1],
        on_close=lambda: menu_closed.append("menu"),
    )
    assert menu_layer.opener is fcells[1]
    assert QApplication.focusWidget() is mcells["m00"]
    assert mgr.navigation_layers == (flyer, menu_layer)
    assert mgr.top_navigation_layer is menu_layer

    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is mcells["m01"]
    _press(qapp, Qt.Key.Key_Escape)
    assert menu_closed == ["menu"]
    assert QApplication.focusWidget() is fcells[1]
    assert mgr.navigation_layers == (flyer,)
    assert mgr.top_navigation_layer is flyer

    _press(qapp, Qt.Key.Key_Escape)
    assert flyout_closed == ["flyout"]
    assert QApplication.focusWidget() is base[0]
    assert mgr.navigation_layers == ()
    assert mgr.top_navigation_layer is None
    assert mgr.pop_navigation_layer() is False


def test_nested_layers_route_keys_to_top_only(qapp, qtbot):
    host, mgr, base = _base_stack(qapp, qtbot)
    _focus(qapp, base[0])
    flyout, frow, fcells = _single_row_layer(qapp, host, "f", y=0)
    menu, mrow0, mrow1, mcells = _popup_grid(qapp, host, prefix="n")
    mgr.push_navigation_layer(flyout, kind="flyout", rows=lambda: [frow])
    mgr.push_navigation_layer(menu, kind="menu", rows=lambda: [mrow0, mrow1])
    assert mgr.top_navigation_layer is not None
    assert mgr.top_navigation_layer.owner is menu
    assert QApplication.focusWidget() is mcells["n00"]

    for key in (
        Qt.Key.Key_Right,
        Qt.Key.Key_Down,
        Qt.Key.Key_Left,
        Qt.Key.Key_Up,
        Qt.Key.Key_Tab,
        Qt.Key.Key_Backtab,
    ):
        _press(qapp, key)
        assert QApplication.focusWidget() in mcells.values(), (
            f"{key} must stay in the top menu layer"
        )
    assert all(not cell.key_presses for cell in base)
    assert all(not cell.key_presses for cell in fcells)
    assert all(not cell.key_presses for cell in mcells.values())
    assert mgr.navigation_layers[-1].owner is menu
    assert mgr.navigation_layers[0].owner is flyout


def test_modal_layer_blocks_lower_layer_and_foreign_focus(qapp, qtbot):
    host, mgr, base = _base_stack(qapp, qtbot)
    _focus(qapp, base[0])
    owner, row, cells = _single_row_layer(qapp, host, "m", count=2, y=100)
    layer = mgr.push_navigation_layer(owner, kind="modal", rows=lambda: [row])
    assert QApplication.focusWidget() is cells[0]

    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is cells[1]
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is cells[1]
    assert all(not cell.key_presses for cell in base)

    # A foreign focus steal in the same window is pulled back into the layer.
    base[1].setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is cells[1]

    assert mgr.pop_navigation_layer(layer) is True
    assert mgr.navigation_layers == ()
    # Guard released: lower widget can take focus again.
    _focus(qapp, base[0])
    assert QApplication.focusWidget() is base[0]


def test_explicit_layer_outranks_existing_modal_section(qapp, qtbot):
    host, mgr, base = _base_stack(qapp, qtbot)
    modal_owner = QWidget(host)
    modal_owner.setGeometry(10, 260, 180, 90)
    modal_cells = [_SpyCell(f"ms{i}", modal_owner) for i in range(2)]
    for i, cell in enumerate(modal_cells):
        cell.setGeometry(10, 8 + i * 36, 90, 28)
        cell.show()
    modal_owner.show()
    modal_section = _ModalRowsSection(modal_owner, modal_cells)
    mgr.register(modal_owner, modal_section)
    _focus(qapp, modal_cells[0])

    explicit_owner, erow, ecells = _single_row_layer(qapp, host, "e", y=150)
    layer = mgr.push_navigation_layer(explicit_owner, kind="popup", rows=lambda: [erow])
    assert QApplication.focusWidget() is ecells[0]
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is ecells[1]
    assert modal_section.navigate_calls == []

    base[0].setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is ecells[1]

    assert mgr.pop_navigation_layer(layer) is True
    # Existing modal section resumes after the explicit layer is gone.
    _focus(qapp, modal_cells[0])
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is modal_cells[1]
    assert modal_section.navigate_calls == [int(Qt.Key.Key_Down)]


def test_stale_layer_pruned_when_owner_hidden_or_deleted(qapp, qtbot):
    host, mgr, base = _base_stack(qapp, qtbot)
    _focus(qapp, base[0])
    hidden_owner, hrow, hcells = _single_row_layer(qapp, host, "h", y=0)
    hidden_layer = mgr.push_navigation_layer(hidden_owner, kind="popup", rows=lambda: [hrow])
    assert mgr.top_navigation_layer is hidden_layer
    assert QApplication.focusWidget() is hcells[0]

    hidden_owner.hide()
    qapp.processEvents()
    assert mgr.navigation_layers == ()
    assert mgr.top_navigation_layer is None
    assert QApplication.focusWidget() is base[0]
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is base[1]

    deleted_owner, drow, dcells = _single_row_layer(qapp, host, "d", y=50)
    mgr.pop_navigation_layer()
    _focus(qapp, base[0])
    deleted_layer = mgr.push_navigation_layer(
        deleted_owner, kind="combo", rows=lambda: [drow]
    )
    assert mgr.top_navigation_layer is deleted_layer
    deleted_owner.deleteLater()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    assert not shiboken6.isValid(deleted_owner)
    assert mgr.navigation_layers == ()
    assert mgr.top_navigation_layer is None
    assert mgr.pop_navigation_layer() is False


def test_pop_with_dead_owner_falls_back_to_opener_without_crash(qapp, qtbot):
    host, mgr, base = _base_stack(qapp, qtbot)
    _focus(qapp, base[0])
    owner, row, cells = _single_row_layer(qapp, host, "d", y=0)
    layer = mgr.push_navigation_layer(owner, kind="flyout", rows=lambda: [row])
    assert QApplication.focusWidget() is cells[0]

    owner.deleteLater()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    assert not shiboken6.isValid(owner)

    assert mgr.pop_navigation_layer(layer) is True
    assert mgr.navigation_layers == ()
    assert QApplication.focusWidget() is base[0]


def test_default_auto_row_walk_and_section_activation_claim(qapp, qtbot):
    host, mgr, base = _base_stack(qapp, qtbot)
    _focus(qapp, base[0])

    # No section=/rows= -> auto geometry walk over the owner's focusables.
    owner, row, cells = _single_row_layer(qapp, host, "a", count=2, y=110)
    auto_layer = mgr.push_navigation_layer(owner, kind="flyout")
    assert auto_layer.section is None
    assert auto_layer.rows is None
    assert QApplication.focusWidget() is cells[0]
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is cells[1]
    _press(qapp, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is cells[1]
    assert mgr.pop_navigation_layer(auto_layer) is True
    assert QApplication.focusWidget() is base[0]

    # Section extra_keys claims Return (consumed); unclaimed Space stays native.
    claim_owner, _claim_row, claim_cells = _single_row_layer(qapp, host, "c", count=1, y=160)
    section = _ClaimSection(claim_owner, claim_cells[0], {Qt.Key.Key_Return})
    layer = mgr.push_navigation_layer(claim_owner, kind="popup", section=section)
    assert QApplication.focusWidget() is claim_cells[0]
    _press(qapp, Qt.Key.Key_Return)
    assert int(Qt.Key.Key_Return) in section.navigate_calls
    assert claim_cells[0].key_presses == []
    _press(qapp, Qt.Key.Key_Space)
    assert claim_cells[0].key_presses == [int(Qt.Key.Key_Space)]
    assert mgr.pop_navigation_layer(layer) is True


def test_public_layer_api_and_no_explicit_layer_compatibility(qapp, qtbot):
    assert set(LAYER_KINDS) >= {"popup", "flyout", "menu", "combo", "modal"}
    host, mgr, base = _base_stack(qapp, qtbot)
    assert mgr.navigation_layers == ()
    assert mgr.top_navigation_layer is None

    # Existing section behavior is unchanged while no layer is pushed.
    _focus(qapp, base[0])
    _press(qapp, Qt.Key.Key_Down)
    assert QApplication.focusWidget() is base[1]

    with pytest.raises(ValueError):
        NavigationLayer(host, kind="unknown")
    descriptor = NavigationLayer(host, kind="flyout", name="api")
    assert descriptor.id == descriptor.layer_id
    assert descriptor.name == "api"
    assert descriptor.is_alive()
    pushed = mgr.push_navigation_layer(descriptor)
    assert pushed is descriptor
    assert mgr.push_navigation_layer(host, kind="popup") is descriptor
    assert len(mgr.navigation_layers) == 1
    with pytest.raises(AttributeError):
        setattr(mgr, "navigation_layers", ())
    assert mgr.pop_layer() is True
