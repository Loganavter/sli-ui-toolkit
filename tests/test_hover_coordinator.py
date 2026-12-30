from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPointF
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.ui.widgets.helpers import hover_coordinator
from sli_ui_toolkit.widgets import CheckBox, RadioButton


def test_one_physical_mouse_move_reconciles_the_registry_once(qapp, monkeypatch):
    """A move ignored by a child is re-delivered to every ancestor.

    Qt walks an ignored mouse move up the parent chain, and the application
    filter sees each hop; reconcile() is a pure function of the pointer
    position, so the tail of that chain is the SAME pass repeated. Measured
    2026-12-09 before the skip: one drag step over a five-deep tree reconciled
    the registry seven times. The assertion on hops first keeps the test from
    passing vacuously when the platform stops propagating.

    The leaf is a plain QWidget on purpose: a widget that ACCEPTS its move (the
    line field does since the same change) never fans out, so it could not show
    this path.
    """
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from sli_ui_toolkit.widgets import Button

    root = QWidget()
    root.resize(600, 500)
    root.show()
    parent = root
    for _ in range(5):
        level = QWidget(parent)
        level.setGeometry(2, 2, 500, 400)
        level.show()
        parent = level
    leaf = QWidget(parent)
    leaf.setGeometry(10, 10, 320, 30)
    leaf.show()
    for index in range(8):
        Button(text=f"b{index}", parent=root).setGeometry(10 + index * 5, 450, 66, 30)
    qapp.processEvents()

    coordinator = hover_coordinator()

    hops: list[QWidget] = []

    class _HopCounter(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.MouseMove:
                hops.append(watched)
            return False

    counter = _HopCounter()
    qapp.installEventFilter(counter)

    passes: list[object] = []
    real_reconcile = coordinator.reconcile
    monkeypatch.setattr(
        coordinator,
        "reconcile",
        lambda *args, **kwargs: (passes.append(args), real_reconcile(*args, **kwargs))[1],
    )

    center = leaf.rect().center()
    QTest.mousePress(leaf, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)
    qapp.processEvents()
    hops.clear()
    passes.clear()

    QTest.mouseMove(leaf, center + QPoint(40, 0))
    qapp.processEvents()

    qapp.removeEventFilter(counter)
    try:
        assert len(hops) > 1, "the platform stopped propagating the move; the test would be blind"
        assert len(passes) == 1
        # The surviving pass must be the physical one: offscreen QCursor.pos()
        # never moves, so only the event's own position can be right here.
        kept_position = passes[0][0]
        assert kept_position == leaf.mapToGlobal(center + QPoint(40, 0))
    finally:
        QTest.mouseRelease(
            leaf, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center
        )
        root.deleteLater()


def test_the_line_field_accepts_the_move_it_drags(qapp):
    """A widget that acted on a move must not hand it to its ancestors.

    Qt re-delivers an ignored MouseMove to every ancestor and an application
    filter sees each hop, so an inline field ending in super() made the whole
    app pay the hover sweep once per ancestor (measured 2026-12-09: seven
    deliveries for a five-deep tree). The label engine accepts its moves and
    never had that cost; the field now does the same, and the drag must still
    select.
    """
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from sli_ui_toolkit.ui.widgets.atomic.custom_line_edit import CustomLineEdit

    root = QWidget()
    root.resize(600, 500)
    root.show()
    parent = root
    for _ in range(5):
        level = QWidget(parent)
        level.setGeometry(2, 2, 500, 400)
        level.show()
        parent = level
    field = CustomLineEdit(parent)
    field.setGeometry(10, 10, 320, 30)
    field.setText("two words here")
    field.show()
    qapp.processEvents()

    hops: list[QWidget] = []

    class _HopCounter(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.MouseMove:
                hops.append(watched)
            return False

    counter = _HopCounter()
    qapp.installEventFilter(counter)

    start = QPoint(4, field.rect().center().y())
    QTest.mousePress(field, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    qapp.processEvents()
    hops.clear()
    QTest.mouseMove(field, start + QPoint(80, 0))
    qapp.processEvents()
    qapp.removeEventFilter(counter)
    try:
        assert len(hops) == 1, "the field handed its own drag on to the ancestors"
        assert field.selectedText(), "the drag stopped selecting"
    finally:
        QTest.mouseRelease(
            field,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            start + QPoint(80, 0),
        )
        root.deleteLater()


def test_hover_coordinator_clears_managed_descendants(qapp):
    parent = QWidget()
    radio_a = RadioButton("A", parent)
    radio_b = RadioButton("B", parent)

    calls: list[tuple[object, bool]] = []
    radio_a.setHoverActive = lambda active: calls.append((radio_a, bool(active)))
    radio_b.setHoverActive = lambda active: calls.append((radio_b, bool(active)))

    hover_coordinator().clear_descendants(parent)

    assert (radio_a, False) in calls
    assert (radio_b, False) in calls

    parent.deleteLater()


def test_hover_coordinator_skips_deleted_widgets(qapp):
    """Deleted hover buttons must not crash clear_descendants / reconcile."""
    import shiboken6

    from sli_ui_toolkit.widgets import Button

    parent = QWidget()
    parent.resize(200, 100)
    parent.show()
    button = Button(text="card", parent=parent)
    button.show()
    qapp.processEvents()

    coordinator = hover_coordinator()
    assert button in coordinator._widgets

    # Immediate C++ teardown (same end-state as deferred delete after events).
    button.setParent(None)
    shiboken6.delete(button)
    assert not shiboken6.isValid(button)

    # Must not raise RuntimeError / shiboken "already deleted".
    coordinator.clear_descendants(parent)
    coordinator.reconcile()
    coordinator.clear_all()

    parent.deleteLater()


def test_radio_hover_hit_test_ignores_empty_widget_area(qapp):
    radio = RadioButton("Option")
    radio.resize(220, radio.sizeHint().height())

    assert radio.hoverHitTest(QPointF(4, radio.height() / 2))
    assert not radio.hoverHitTest(QPointF(radio.width() - 2, radio.height() / 2))

    radio.deleteLater()


def test_checkbox_hover_hit_test_ignores_empty_widget_area(qapp):
    checkbox = CheckBox("Option")
    checkbox.resize(220, checkbox.sizeHint().height())

    assert checkbox.hoverHitTest(QPointF(4, checkbox.height() / 2))
    assert not checkbox.hoverHitTest(QPointF(checkbox.width() - 2, checkbox.height() / 2))

    checkbox.deleteLater()


def test_button_set_hover_active_lights_region_without_position(qapp, monkeypatch):
    """setHoverActive(True) must activate hover (HoverCoordinator contract).

    Regression: only the False branch existed, so coordinator-driven
    activation (widget slid under a stationary cursor, flyout opened under
    it) silently never lit — e.g. +/- buttons in virtualized lists.
    """
    from PySide6.QtCore import QPoint

    from sli_ui_toolkit.ui.widgets.buttons import events as button_events
    from sli_ui_toolkit.widgets import Button

    button = Button(text="card")
    button.resize(120, 36)
    button.show()
    qapp.processEvents()

    center = button.mapToGlobal(button.rect().center())

    class _CursorAtButton:
        @staticmethod
        def pos() -> QPoint:
            return center

    monkeypatch.setattr(button_events, "QCursor", _CursorAtButton)

    button.setHoverActive(False)
    assert button._hovered_region is None
    button.setHoverActive(True)
    assert button._hovered_region is not None
    assert button._hovered_region in {region.id for region in button._regions}

    # Idempotent while lit: repeated True calls keep state, no crash.
    button.setHoverActive(True)
    assert button._hovered_region is not None

    button.setHoverActive(False)
    assert button._hovered_region is None

    button.deleteLater()


def test_leave_reconciles_against_the_live_pointer_not_blind_clear(qapp, monkeypatch):
    """Leave is resolved for the leaving subtree against the live pointer and overlay anchors.

    A widget covered by an in-window overlay gets Leave while the pointer is still
    over its layered surface; a blind clear dropped hover and re-armed hover-triggered
    scrollbars. A Leave with the pointer genuinely elsewhere still clears.
    """
    import importlib

    from PySide6.QtCore import QEvent, QPoint, Qt
    from PySide6.QtWidgets import QApplication, QWidget

    from sli_ui_toolkit.ui.widgets.helpers import register_hover_widget

    hover_module = importlib.import_module(
        "sli_ui_toolkit.ui.widgets.helpers.hover_coordinator"
    )

    class _Probe(QWidget):
        def __init__(self, parent: QWidget) -> None:
            super().__init__(parent)
            self.hovered = False
            register_hover_widget(self)

        def setHoverActive(self, active: bool) -> None:
            self.hovered = bool(active)

    class _Cover(QWidget):
        def __init__(self, parent: QWidget, anchor: QWidget) -> None:
            super().__init__(parent)
            self._anchor = anchor
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)

        def hover_anchor_widget(self) -> QWidget:
            return self._anchor

    host = QWidget()
    host.resize(300, 200)
    probe = _Probe(host)
    probe.setGeometry(40, 40, 120, 40)
    cover = _Cover(host, probe)
    cover.setGeometry(40, 40, 120, 40)
    host.show()
    qapp.processEvents()
    cover.raise_()
    qapp.processEvents()
    try:
        center = probe.mapToGlobal(probe.rect().center())
        assert QApplication.widgetAt(center) is cover, "fixture: the overlay must be on top"

        class _CursorAt:
            at = center

            @classmethod
            def pos(cls) -> QPoint:
                return cls.at

        monkeypatch.setattr(hover_module, "QCursor", _CursorAt)
        coord = hover_coordinator()
        coord.reconcile(center)
        assert probe.hovered is True

        # Leave on the covered probe while the pointer is over its overlay anchor: stay hovered.
        QApplication.sendEvent(probe, QEvent(QEvent.Type.Leave))
        assert probe.hovered is True, "Leave cleared hover while the pointer was on the overlay anchored to it"

        # Leave with the pointer genuinely elsewhere clears.
        _CursorAt.at = QPoint(-2000, -2000)
        QApplication.sendEvent(probe, QEvent(QEvent.Type.Leave))
        assert probe.hovered is False, "Leave left a stale hover when the pointer is outside the widget"
    finally:
        host.deleteLater()
