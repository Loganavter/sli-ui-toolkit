"""Canonical surface core (Surface/SurfaceManager/SurfaceHost) contract."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.config import configure_toolkit, reset_toolkit_config
from sli_ui_toolkit.managers import FlyoutManager
from sli_ui_toolkit.ui.surfaces import (
    DismissTrigger,
    Surface,
    SurfaceAnchor,
    SurfaceFocus,
    SurfaceHost,
    SurfaceKind,
    SurfaceManager,
    SurfacePlacement,
    SurfacePolicy,
)
from sli_ui_toolkit.ui.surfaces.fade import FlyoutFadeController
from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
from sli_ui_toolkit.ui.widgets.composite.base_flyout import BaseFlyout
from sli_ui_toolkit.ui.widgets.helpers import RoundedClipEffect
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import scaled_radius


@pytest.fixture()
def surfaces(qapp):
    manager = SurfaceManager.get_instance()
    previous_policy = manager.show_policy()
    previous_stack = manager.layer_stack()
    manager.set_show_policy(None)
    manager.set_layer_stack(None)
    yield manager
    manager.set_show_policy(previous_policy)
    manager.set_layer_stack(previous_stack)
    manager.close_all()
    for flyout in list(manager._registered_flyouts):
        try:
            manager.unregister_flyout(flyout)
        except Exception:
            pass
    manager._active_flyout = None
    reset_toolkit_config()


def _host(width: int = 420, height: int = 320) -> QWidget:
    host = QWidget()
    host.resize(width, height)
    host.show()
    QApplication.processEvents()
    return host


def _anchor(host: QWidget, x: int = 30, y: int = 30, w: int = 90, h: int = 28) -> QWidget:
    anchor = QWidget(host)
    anchor.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    anchor.setGeometry(x, y, w, h)
    anchor.show()
    return anchor


class _ProbeSurface(Surface):
    """Synthetic canonical surface with a real focusable child."""

    surface_policy = SurfacePolicy(kind=SurfaceKind.FLYOUT, layer=0)

    def __init__(self, parent: QWidget, *, policy: SurfacePolicy | None = None):
        super().__init__(parent)
        if policy is not None:
            self.set_surface_policy(policy)
        self.row = QWidget(self.container)
        self.row.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.row.setGeometry(8, 8, 60, 20)
        self.row.show()
        self.setFixedSize(120, 72)


class _LayerSurface(Surface):
    def __init__(self, parent: QWidget, layer: int):
        super().__init__(parent)
        self.set_surface_policy(
            SurfacePolicy(
                kind=SurfaceKind.FLYOUT,
                layer=layer,
                coexist=True,
                close_on_anchor_move=False,
            )
        )
        self.setFixedSize(90, 60)


# -- host / attach / placement / z-order -----------------------------------


def test_one_host_per_window_and_shared_by_surfaces(surfaces):
    w1 = _host()
    w2 = _host()
    try:
        a = BaseFlyout(w1)
        b = BaseFlyout(w1)
        c = BaseFlyout(w2)
        assert isinstance(a.surface_host, SurfaceHost)
        assert a.surface_host is b.surface_host
        assert a.surface_host is surfaces.host_for(w1)
        assert c.surface_host is surfaces.host_for(w2)
        assert c.surface_host is not a.surface_host
        child = QWidget(w1)
        assert surfaces.host_for(w1) is surfaces.host_for(child)
    finally:
        for w in (w1, w2):
            w.deleteLater()
    QApplication.processEvents()


def test_canonical_attach_placement_and_layer_tie_break(surfaces):
    host = _host()
    anchor = _anchor(host, 60, 50, 80, 24)
    try:
        placement = SurfacePlacement(
            anchor_point="bottom-left",
            flyout_point="top-left",
            offset=10,
        )
        first = _LayerSurface(host, 0)
        first.show_at(SurfaceAnchor(widget=anchor, placement=placement))
        assert first.isVisible()
        assert first.parentWidget() is host
        assert first.overlay_layer is None

        # Placement matches the shared named-point geometry (shadow clearance
        # included): panel top-left sits offset below the anchor bottom-left.
        anchor_tl = anchor.mapTo(host, QPoint(0, 0))
        panel_tl = first.container.mapTo(host, QPoint(0, 0))
        assert panel_tl.x() == anchor_tl.x()
        assert panel_tl.y() == anchor_tl.y() + anchor.height() + placement.offset

        second = _LayerSurface(host, 0)
        second.setGeometry(20, 120, 90, 60)
        second.show()
        top = _LayerSurface(host, 1)
        top.setGeometry(20, 180, 90, 60)
        top.show()

        surfaces.ensure_overlay_stacking()
        children = host.children()
        assert children.index(top) > children.index(first)
        assert children.index(second) > children.index(first)
        # Same-layer tie-break follows registration order, not set iteration.
        assert surfaces.host_for(host).z_order == (first, second, top)

        first.reposition()
        anchor.setGeometry(140, 50, 80, 24)
        first.reposition()
        new_tl = first.container.mapTo(host, QPoint(0, 0))
        assert new_tl.x() == anchor.x()
        assert new_tl.y() == anchor.y() + anchor.height() + placement.offset
    finally:
        host.deleteLater()
    QApplication.processEvents()


# -- dismissal -------------------------------------------------------------


def _press_at(host: QWidget, global_pos: QPoint) -> QMouseEvent:
    return QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(host.mapFromGlobal(global_pos)),
        QPointF(global_pos),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )


def _escape_event() -> QKeyEvent:
    return QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)


def test_outside_press_and_escape_dismiss(surfaces):
    host = _host()
    anchor = _anchor(host)
    try:
        surface = _ProbeSurface(host)
        surface.show_at(SurfaceAnchor.for_widget(anchor, offset=6))
        assert surface.isVisible()

        far = host.mapToGlobal(QPoint(host.width() - 2, host.height() - 2))
        assert surfaces.eventFilter(host, _press_at(host, far)) is False
        assert not surface.isVisible()

        surface.show_at(SurfaceAnchor.for_widget(anchor, offset=6))
        assert surface.isVisible()
        assert surfaces.eventFilter(surface, _escape_event()) is False
        assert NavigationManager.get_instance().eventFilter(
            surface, _escape_event()
        ) is True
        assert not surface.isVisible()
    finally:
        host.deleteLater()
    QApplication.processEvents()


def test_policy_dismiss_on_and_passthrough_are_honored(surfaces):
    host = _host()
    anchor = _anchor(host)
    try:
        policy = SurfacePolicy(
            kind=SurfaceKind.FLYOUT,
            layer=0,
            passthrough=True,
            focus=SurfaceFocus.NONE,
            dismiss_on=frozenset({DismissTrigger.ESCAPE}),
        )
        surface = _ProbeSurface(host, policy=policy)
        assert surface.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        surface.show_at(SurfaceAnchor.for_widget(anchor, offset=6))
        assert surface.isVisible()

        far = host.mapToGlobal(QPoint(host.width() - 2, host.height() - 2))
        surfaces.eventFilter(host, _press_at(host, far))
        assert surface.isVisible(), "OUTSIDE_PRESS is not in dismiss_on"

        assert surfaces.eventFilter(surface, _escape_event()) is False
        assert NavigationManager.get_instance().eventFilter(
            surface, _escape_event()
        ) is True
        assert not surface.isVisible()
    finally:
        host.deleteLater()
    QApplication.processEvents()


def test_policy_coexist_keeps_existing_surface_open(surfaces):
    host = _host()
    anchor = _anchor(host)
    try:
        keeper = _ProbeSurface(
            host, policy=SurfacePolicy(kind=SurfaceKind.FLYOUT, coexist=True)
        )
        keeper.show_at(SurfaceAnchor.for_widget(anchor, offset=6))
        assert keeper.isVisible()
        opener = BaseFlyout(host)
        opener.setGeometry(10, 180, 80, 40)
        opener.show_at(SurfaceAnchor.for_widget(anchor, offset=6))
        assert keeper.isVisible()
        assert opener.isVisible()
    finally:
        host.deleteLater()
    QApplication.processEvents()


# -- focus -----------------------------------------------------------------


def test_focus_save_and_restore(surfaces):
    host = _host()
    anchor = _anchor(host)
    try:
        host.activateWindow()
        anchor.setFocus(Qt.FocusReason.OtherFocusReason)
        QApplication.processEvents()
        assert QApplication.focusWidget() is anchor

        surface = _ProbeSurface(host)
        surface.show_at(SurfaceAnchor.for_widget(anchor, offset=6))
        QApplication.processEvents()
        assert QApplication.focusWidget() is surface.row

        surface.hide()
        QApplication.processEvents()
        assert QApplication.focusWidget() is anchor
    finally:
        host.deleteLater()
    QApplication.processEvents()


# -- painting / fade -------------------------------------------------------


def test_fade_shadow_clip_canonical_paint_path(surfaces, monkeypatch):
    host = _host()
    try:
        flyout = BaseFlyout(host)
        assert isinstance(flyout.container.graphicsEffect(), RoundedClipEffect)
        assert flyout.graphicsEffect() is None
        assert flyout.container.graphicsEffect().radius() == scaled_radius(
            BaseFlyout.CONTENT_RADIUS
        )
        assert isinstance(flyout._fade, FlyoutFadeController)

        calls: list[int] = []
        original = flyout.surface_host.paint_surface

        def _spy(surface, event):
            if surface is flyout:
                calls.append(1)
            return original(surface, event)

        monkeypatch.setattr(flyout.surface_host, "paint_surface", _spy)
        flyout.set_background_brush(QColor("#202030"))
        flyout.set_border_color(QColor("#8888ff"))
        flyout.set_shadow_color(QColor("#4444ff"))
        flyout.setGeometry(10, 10, 140, 90)
        flyout.show()
        image = QImage(140, 90, QImage.Format.Format_ARGB32)
        image.fill(QColor(0, 0, 0, 0))
        flyout.render(image)
        assert calls, "paintEvent must go through SurfaceHost.paint_surface"
        assert any(
            image.pixelColor(x, y).alpha() > 0
            for x in range(0, 140, 4)
            for y in range(0, 90, 4)
        )
    finally:
        host.deleteLater()
    QApplication.processEvents()


def test_fade_pipeline_is_host_owned(surfaces, qtbot):
    host = _host()
    anchor = _anchor(host)
    try:
        configure_toolkit()
        flyout = BaseFlyout(host)
        flyout.show_aligned(
            anchor, "bottom-left", "top-left", offset=4,
            animation="fade", animation_duration_ms=40,
        )
        assert flyout._fade.opacity == 0.0
        assert flyout._fade.cache is not None
        qtbot.wait(160)
        assert flyout._fade.opacity == 1.0
        assert flyout._fade.cache is None
    finally:
        host.deleteLater()
    QApplication.processEvents()


# -- policy data -----------------------------------------------------------


def test_policy_and_anchor_are_frozen_data_objects():
    policy = SurfacePolicy(kind=SurfaceKind.MENU, layer=1)
    assert policy.layer == 1
    assert DismissTrigger.OUTSIDE_PRESS in policy.dismiss_on
    assert DismissTrigger.ESCAPE in policy.dismiss_on
    assert policy.allows(DismissTrigger.OUTSIDE_PRESS)
    pinned = policy.with_pinned(True)
    assert pinned.pinned and not pinned.allows(DismissTrigger.OUTSIDE_PRESS)
    assert pinned.allows(DismissTrigger.ESCAPE)
    with pytest.raises(FrozenInstanceError):
        policy.layer = 2  # type: ignore[misc]
    anchor = SurfaceAnchor(widget=None, global_pos=QPoint(1, 2))
    with pytest.raises(FrozenInstanceError):
        anchor.global_pos = QPoint(3, 4)  # type: ignore[misc]


def test_shipped_flyout_families_declare_policy_kinds(surfaces):
    from sli_ui_toolkit.ui.widgets.comboboxes._overlay import _DropdownOverlay
    from sli_ui_toolkit.ui.widgets.composite.context_menu import ContextMenu
    from sli_ui_toolkit.ui.widgets.composite.icon_action_flyout import IconActionFlyout
    from sli_ui_toolkit.ui.widgets.composite.indexed_toggle_flyout import (
        IndexedToggleFlyout,
    )
    from sli_ui_toolkit.ui.widgets.composite.simple_options_flyout import (
        SimpleOptionsFlyout,
    )

    host = _host()
    try:
        menu = ContextMenu(host, entries=())
        assert menu.policy.kind is SurfaceKind.MENU
        assert menu.policy.layer == 1
        options = SimpleOptionsFlyout(parent_widget=host)
        assert options.policy.kind is SurfaceKind.DROPDOWN
        actions = IconActionFlyout(host)
        assert actions.policy.kind is SurfaceKind.FLYOUT
        toggle = IndexedToggleFlyout(host)
        assert toggle.policy.kind is SurfaceKind.FLYOUT
        dropdown = _DropdownOverlay.__new__(_DropdownOverlay)
        assert _DropdownOverlay.surface_policy.kind is SurfaceKind.DROPDOWN
        del dropdown
        pinned = BaseFlyout(host, pinned=True)
        assert pinned.policy.pinned is True
    finally:
        host.deleteLater()
    QApplication.processEvents()


# -- link family / adapter parity -----------------------------------------


def test_link_family_cascade_through_canonical_manager(surfaces):
    host = _host()
    anchor = _anchor(host)
    try:
        parent = BaseFlyout(host)
        child = BaseFlyout(host)
        surfaces.set_show_policy(lambda showing, other: False)
        surfaces.link(parent, child)
        assert surfaces.linked_children(parent) == (child,)
        parent.show_at(SurfaceAnchor.for_widget(anchor, offset=6))
        child.setGeometry(20, 120, 80, 40)
        child.show()
        assert parent.isVisible() and child.isVisible()

        parent.hide()
        assert not parent.isVisible()
        assert not child.isVisible()
        surfaces.unlink(parent, child)
        assert surfaces.linked_children(parent) == ()
    finally:
        host.deleteLater()
    QApplication.processEvents()


def test_flyout_manager_adapter_parity_with_surface_manager(surfaces):
    adapter = FlyoutManager.get_instance()
    assert adapter._target is SurfaceManager.get_instance()
    assert adapter.show_policy() is surfaces.show_policy()
    assert adapter.layer_stack() is surfaces.layer_stack()

    host = _host()
    anchor = _anchor(host)
    try:
        flyout = BaseFlyout(host)
        adapter.register_flyout(flyout)
        assert flyout in surfaces._registered_flyouts
        assert adapter.request_show(flyout) is True
        flyout.setGeometry(20, 120, 80, 40)
        flyout.show()
        assert surfaces.get_active_flyout() is flyout
        assert adapter.get_active_flyout() is flyout
        assert flyout.overlay_layer is None
        adapter.close_all()
        assert not flyout.isVisible()
        assert surfaces._active_flyout is None
        assert FlyoutManager._flyout_is_closing(
            type("F", (), {"_fade": type("D", (), {"hide_fade_in_progress": True})()})()
        )
    finally:
        host.deleteLater()
    QApplication.processEvents()


# -- gpu_fill removal / canonical painter regression ----------------------


def test_gpu_fill_path_is_absent():
    import importlib.util
    from pathlib import Path
    from sli_ui_toolkit.ui.widgets.composite import base_flyout

    assert importlib.util.find_spec(
        "sli_ui_toolkit.ui.widgets.composite.gpu_fill"
    ) is None
    package_root = Path(base_flyout.__file__).resolve().parent
    for path in package_root.rglob("*.py"):
        assert "gpu_fill" not in path.read_text(encoding="utf-8"), path
    surface_root = package_root.parents[2] / "surfaces"
    for path in surface_root.rglob("*.py"):
        assert "gpu_fill" not in path.read_text(encoding="utf-8"), path

    host = _host()
    try:
        with pytest.raises(TypeError):
            BaseFlyout(host, gpu_fill=True)  # type: ignore[call-arg]
    finally:
        host.deleteLater()
    QApplication.processEvents()


def test_canonical_painter_renders_shadow_panel_without_gpu_plate(surfaces):
    host = _host()
    try:
        flyout = BaseFlyout(host)
        flyout.set_background_brush(QColor("#223344"))
        flyout.set_border_color(QColor("#8899aa"))
        flyout.set_shadow_color(QColor("#334455"))
        flyout.setGeometry(4, 4, 130, 84)
        flyout.show()
        image = QImage(138, 92, QImage.Format.Format_ARGB32)
        image.fill(QColor(0, 0, 0, 0))
        flyout.render(image)
        assert not hasattr(flyout, "_gpu_fill")
        center = flyout.container.geometry().center()
        pixel = image.pixelColor(center.x(), center.y())
        assert pixel.alpha() == 255
        assert pixel.red() < 80 and pixel.blue() > 40
    finally:
        host.deleteLater()
    QApplication.processEvents()
