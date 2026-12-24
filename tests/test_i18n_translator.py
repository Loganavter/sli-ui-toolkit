"""Falsification tests for the subtree-scoped translator + declarative keys.

Every assertion here targets behaviour added by ``bind_translator`` /
``install_translator`` and the ``text_key``/``badge_key``/``tooltip_key``
declarative fields. Against the pre-change base these fail with
``ImportError`` (no such symbols) or, for the rows case, because
``translatable_text`` never touches a rows button.
"""

from __future__ import annotations

import warnings

import pytest

from sli_ui_toolkit import (
    TranslationManager,
    emit_language_changed,
)
from sli_ui_toolkit.i18n import (
    ToolkitTranslationEvents,
    bind_translator,
    install_translator,
    translator_for,
)
from sli_ui_toolkit.widgets import (
    Button,
    ButtonRow,
    ContextMenu,
    ContextMenuAction,
    Text,
)

from sli_ui_toolkit.ui.widgets.atomic.text_labels import Label  # internal: documented Label exception (queue task-text-unification-retirement-2026-10-21)

from tests._raster_parity import glyph_coverage_reason


@pytest.fixture(autouse=True)
def _restore_i18n_state(qapp):
    """Restore the global translator provider/backend after every test."""
    mgr = TranslationManager()
    saved = (
        mgr._custom_translator,
        mgr._language_provider,
        mgr._current_lang,
        mgr._events,
    )
    yield
    (
        mgr._custom_translator,
        mgr._language_provider,
        mgr._current_lang,
        mgr._events,
    ) = saved


def _lang_prefix(key: str, lang: str) -> str:
    return f"{lang}:{key}"


# ---------------------------------------------------------------------------
# Button rows (the trap: painter reads rows, not setText)
# ---------------------------------------------------------------------------


def test_button_rows_retranslate_updates_painted_text(qapp, qtbot):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QWidget

    from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager

    tm = ThemeManager.get_instance()
    tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    tm.set_theme("light")

    root = QWidget()
    qtbot.addWidget(root)
    btn = Button(
        rows=[ButtonRow(text="English literal", text_key="row.key")],
        size=(160, 40),
        parent=root,
    )
    install_translator(root, _lang_prefix)

    def _render() -> QImage:
        btn.resize(160, 40)
        btn.show()
        image = QImage(btn.size(), QImage.Format.Format_ARGB32)
        image.fill(0)
        btn.render(image, QPoint(0, 0))
        return image

    emit_language_changed("ru")
    assert btn._rows[0].text == "ru:row.key"
    # The image is bound to a LOCAL before its bits are read: `bytes(_render().constBits())`
    # copies out of a temporary QImage, and on PySide6 6.8 (Windows) the two captures came
    # back byte-identical with heap/stack junk at the head - both reads landed on the same
    # freed buffer (measured 2026-12-11).
    first = _render()
    before = bytes(first.constBits())

    emit_language_changed("de")
    assert btn._rows[0].text == "de:row.key"
    second = _render()
    after = bytes(second.constBits())
    # The rows actually repaint (base: translatable_text no-ops on a rows
    # button, so the pixels would be identical). The comparison needs a host
    # whose font paints the two translations differently - measured Windows 11
    # / PySide6 6.8 (2026-12-11): both renders came back byte-identical, so this
    # contract measured nothing there.
    reason = glyph_coverage_reason("de:row.key", "ru:row.key")
    if reason:
        pytest.skip(reason)
    assert before != after


def test_badge_key_retranslates_badge(qapp, qtbot):
    from PySide6.QtWidgets import QWidget

    root = QWidget()
    qtbot.addWidget(root)
    btn = Button(icon="play", badge_key="badge.count", parent=root)
    install_translator(root, _lang_prefix)

    emit_language_changed("ru")
    assert btn._badge == "ru:badge.count"


def test_button_text_key_retranslates_main_text(qapp, qtbot):
    from PySide6.QtWidgets import QWidget

    root = QWidget()
    qtbot.addWidget(root)
    btn = Button(text="Literal", text_key="main.key", parent=root)
    install_translator(root, _lang_prefix)

    emit_language_changed("ru")
    assert btn._text == "ru:main.key"


# ---------------------------------------------------------------------------
# Label / Text
# ---------------------------------------------------------------------------


def test_label_text_key_retranslates(qapp, qtbot):
    from PySide6.QtWidgets import QWidget

    root = QWidget()
    qtbot.addWidget(root)
    label = Label("Literal", text_key="label.key", parent=root)
    install_translator(root, _lang_prefix)

    emit_language_changed("ru")
    assert label.text() == "ru:label.key"


def test_text_text_key_retranslates(qapp, qtbot):
    from PySide6.QtWidgets import QWidget

    root = QWidget()
    qtbot.addWidget(root)
    text = Text("Literal", text_key="text.key", parent=root)
    install_translator(root, _lang_prefix)

    emit_language_changed("ru")
    assert text.text() == "ru:text.key"


# ---------------------------------------------------------------------------
# Context menu
# ---------------------------------------------------------------------------


def test_context_menu_action_text_key_retranslates_row(qapp, qtbot):
    from PySide6.QtWidgets import QWidget

    root = QWidget()
    qtbot.addWidget(root)
    menu = ContextMenu(
        root,
        entries=[
            ContextMenuAction(action_id="open", text="Open literal", text_key="menu.open"),
        ],
    )
    qtbot.addWidget(menu)
    bind_translator(menu, _lang_prefix)

    emit_language_changed("ru")
    row = menu.row_for_action("open")
    assert row is not None
    assert row._text == "ru:menu.open"


def test_context_menu_tooltip_key_retranslates_tooltip(qapp, qtbot):
    from PySide6.QtWidgets import QWidget

    root = QWidget()
    qtbot.addWidget(root)
    menu = ContextMenu(
        root,
        entries=[
            ContextMenuAction(
                action_id="open",
                text="Open",
                tooltip="Open the file",
                tooltip_key="menu.open.tip",
            ),
        ],
    )
    qtbot.addWidget(menu)
    bind_translator(menu, _lang_prefix)

    emit_language_changed("ru")
    row = menu.row_for_action("open")
    assert row is not None
    assert row.toolTip() == "ru:menu.open.tip"


# ---------------------------------------------------------------------------
# install_translator coverage of future descendants
# ---------------------------------------------------------------------------


def test_child_added_after_install_is_covered(qapp, qtbot):
    from PySide6.QtWidgets import QWidget

    root = QWidget()
    qtbot.addWidget(root)
    install_translator(root, _lang_prefix)
    emit_language_changed("ru")

    # Created unparented, so the ctor cannot see root's translator yet and the
    # key is shown verbatim.
    btn = Button(text_key="late.key")
    assert btn._text == "late.key"

    btn.setParent(root)
    qtbot.waitUntil(lambda: btn._text == "ru:late.key", timeout=2000)
    assert btn._text == "ru:late.key"


def test_multiple_children_share_one_subscription(qapp, qtbot):
    from PySide6.QtWidgets import QWidget

    root = QWidget()
    qtbot.addWidget(root)
    install_translator(root, _lang_prefix)
    a = Label("x", text_key="a.key", parent=root)
    b = Label("y", text_key="b.key", parent=root)

    emit_language_changed("ru")
    # Children created *with* a parent are registered on the next loop turn
    # (ChildAdded fires mid-construction); the shared fan-out then drives both.
    qtbot.waitUntil(lambda: a.text() == "ru:a.key" and b.text() == "ru:b.key", timeout=2000)
    assert (a.text(), b.text()) == ("ru:a.key", "ru:b.key")


# ---------------------------------------------------------------------------
# Missing translator => key is visible (never silent English)
# ---------------------------------------------------------------------------


def test_text_key_without_translator_shows_key(qapp, qtbot):
    # No bundles configured and no custom backend: tr() returns the key.
    label = Label("English literal", text_key="greeting.hello")
    qtbot.addWidget(label)
    assert label.text() == "greeting.hello"

    btn = Button(rows=[ButtonRow(text="English literal", text_key="row.missing")])
    qtbot.addWidget(btn)
    assert btn._rows[0].text == "row.missing"

    text = Text("English literal", text_key="text.missing")
    qtbot.addWidget(text)
    assert text.text() == "text.missing"


def test_translator_for_falls_back_to_global_tr(qapp, qtbot):
    from PySide6.QtWidgets import QWidget

    widget = QWidget()
    qtbot.addWidget(widget)
    assert translator_for(widget)("some.missing.key", "ru") == "some.missing.key"


def test_translator_for_walks_to_bound_ancestor(qapp, qtbot):
    from PySide6.QtWidgets import QWidget

    root = QWidget()
    qtbot.addWidget(root)
    child = QWidget(root)
    install_translator(root, _lang_prefix)

    assert translator_for(child) is _lang_prefix


# ---------------------------------------------------------------------------
# Per-subtree events isolation
# ---------------------------------------------------------------------------


def test_subtree_events_isolation(qapp, qtbot):
    bus_a = ToolkitTranslationEvents()
    bus_b = ToolkitTranslationEvents()
    label = Label("x", text_key="iso.key")
    qtbot.addWidget(label)
    install_translator(label, lambda key, lang: f"A:{lang}:{key}", events=bus_a)

    initial = label.text()
    assert initial.startswith("A:")

    # The global bus must not drive a bus_a-owned subtree.
    emit_language_changed("global")
    assert label.text() == initial

    # A sibling custom bus must not drive it either.
    bus_b._emit_language_changed("b")
    assert label.text() == initial

    bus_a._emit_language_changed("a")
    assert label.text() == "A:a:iso.key"


def test_global_bus_still_drives_default_install(qapp, qtbot):
    from PySide6.QtWidgets import QWidget

    root = QWidget()
    qtbot.addWidget(root)
    label = Label("x", text_key="g.key", parent=root)
    install_translator(root, _lang_prefix)

    emit_language_changed("ru")
    assert label.text() == "ru:g.key"


def test_install_covers_widget_added_to_existing_descendant(qapp, qtbot):
    """A widget added later to an EXISTING descendant (not root) is covered.

    Red-before: the ChildAdded watcher was installed on ``root`` only, so a
    widget parented to a descendant that predates the install (e.g. a card
    menu popup parented to a card) never re-translated on a language change.
    """
    from PySide6.QtWidgets import QWidget

    root = QWidget()
    qtbot.addWidget(root)
    mid = QWidget(root)  # exists BEFORE install
    install_translator(root, _lang_prefix)

    deep = Label("English literal", text_key="deep.key", parent=mid)
    qtbot.addWidget(deep)

    emit_language_changed("zz")
    qapp.processEvents()
    assert deep.text() == "zz:deep.key"


def test_install_covers_descendant_of_later_child(qapp, qtbot):
    """New child (of root) + a grandchild under it are both covered."""
    from PySide6.QtWidgets import QWidget

    root = QWidget()
    qtbot.addWidget(root)
    install_translator(root, _lang_prefix)

    mid = QWidget(root)
    deep = Label("English literal", text_key="d2.key", parent=mid)
    qtbot.addWidget(deep)

    qapp.processEvents()
    emit_language_changed("yy")
    qapp.processEvents()
    assert deep.text() == "yy:d2.key"


# ---------------------------------------------------------------------------
# Silent teardown: exactly one disconnect per binding
# ---------------------------------------------------------------------------


def _destroy(widget, qapp) -> None:
    """Destroy *widget* for real (``deleteLater`` alone is only queued)."""
    from PySide6.QtCore import QCoreApplication, QEvent

    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


def _disconnect_warnings(records) -> list[str]:
    return [str(r.message) for r in records if "Failed to disconnect" in str(r.message)]


def test_teardown_after_failed_retranslate_is_silent(qapp):
    """A binding detached by a failed retranslate must not disconnect twice.

    Red-before (measured on the base tree, PySide6 6.12): the failed
    ``retranslate`` path dropped the subscription and the widget's
    ``destroyed`` cleanup dropped it again, so PySide6 printed
    ``RuntimeWarning: Failed to disconnect (function) from signal
    "_language_changed(QString)"`` — the warning seen once on app start. No
    ``except`` can swallow it: PySide6 reports it through ``warnings``.
    """
    from PySide6.QtWidgets import QWidget

    class Boom(QWidget):
        def __init__(self):
            super().__init__()
            self.calls = 0

        def set_translator(self, tr_func, *, defer_when_hidden=False):
            pass

        def retranslate(self, lang):
            # The initial apply (call 1) succeeds; the later language change
            # fails, which is the self-detach path.
            self.calls += 1
            if self.calls > 1:
                raise RuntimeError("widget rejected the language change")

    widget = Boom()
    bind_translator(widget, _lang_prefix)
    emit_language_changed("ru")

    with warnings.catch_warnings(record=True) as records:
        warnings.simplefilter("always")
        _destroy(widget, qapp)

    assert _disconnect_warnings(records) == []


def test_bind_translator_on_destroyed_widget_is_silent(qapp):
    """Binding a widget whose C++ side is gone raises and warns nothing.

    Red-before: ``destroyed.connect(_cleanup)`` raised
    ``RuntimeError: Signal source has been deleted`` from ``bind_translator``.
    """
    from PySide6.QtWidgets import QWidget

    class Dead(QWidget):
        def retranslate(self, lang):
            pass

    widget = Dead()
    _destroy(widget, qapp)

    with warnings.catch_warnings(record=True) as records:
        warnings.simplefilter("always")
        bind_translator(widget, _lang_prefix)
        emit_language_changed("ru")
        qapp.processEvents()

    assert _disconnect_warnings(records) == []


def test_teardown_after_the_event_bus_is_gone_does_not_disconnect(qapp, monkeypatch):
    """Shutdown order where the bus is destroyed before a binding's widget must stay silent and skip disconnect.

    Red-before on PySide6 6.8 (the RVE runtime venv): at interpreter shutdown the
    ``ToolkitTranslationEvents`` C++ object died before the top-level window's
    ``destroyed`` cleanup ran, so the cleanup called ``disconnect`` on the dead
    signal and printed ``Failed to disconnect (function) from signal
    "_language_changed(QString)"``. The spy pins the contract on every PySide6
    version: a dead event bus is never disconnected.
    """
    from PySide6.QtWidgets import QWidget

    from sli_ui_toolkit.i18n import _GuardedSignal

    class Live(QWidget):
        def set_translator(self, tr_func, *, defer_when_hidden=False):
            pass

        def retranslate(self, lang):
            pass

    events = ToolkitTranslationEvents()
    widget = Live()
    bind_translator(widget, _lang_prefix, events=events)
    _destroy(events, qapp)

    attempts: list[tuple] = []
    real_disconnect = _GuardedSignal.disconnect

    def spy(self, *args, **kwargs):
        attempts.append(args)
        return real_disconnect(self, *args, **kwargs)

    monkeypatch.setattr(_GuardedSignal, "disconnect", spy)
    with warnings.catch_warnings(record=True) as records:
        warnings.simplefilter("always")
        _destroy(widget, qapp)

    assert attempts == [], "a destroyed event bus must not be asked to disconnect"
    assert _disconnect_warnings(records) == []


# ---------------------------------------------------------------------------
# configure_i18n wiring is covered in tests/test_i18n.py
# ---------------------------------------------------------------------------
