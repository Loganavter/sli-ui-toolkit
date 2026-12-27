"""SimpleOptionsFlyout construction hides itself through BaseFlyout.__init__.

``BaseFlyout.__init__`` calls ``QWidget.hide(self)`` before the subclass has
assigned its animation state, which delivers ``hideEvent`` to
``SimpleOptionsFlyout`` during construction. Qt swallows Python-override
exceptions into a stderr message, so the failure is observable both in the
error stream and in the missing ``closed`` signal from the init hide.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.config import FlyoutTimingConfig, configure_toolkit
from sli_ui_toolkit.managers import UiScale
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.composite.simple_options_flyout import (
    SimpleOptionsFlyout,
)


def _make_host(qtbot) -> tuple[QWidget, QWidget]:
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(420, 320)
    host.show()
    anchor = QWidget(host)
    anchor.setGeometry(30, 30, 80, 32)
    anchor.show()
    return host, anchor


def test_parented_construction_completes_init_hide(qtbot, capsys):
    # On an unshown host, BaseFlyout.__init__'s QWidget.hide(self) delivers
    # QHideEvent to SimpleOptionsFlyout.hideEvent before __init__ reaches its
    # animation state; Qt swallows Python-override exceptions on this path.
    host = QWidget()
    qtbot.addWidget(host)
    closed_calls: list[int] = []
    hide_events: list[int] = []

    class _InitHideProbe(SimpleOptionsFlyout):
        def hideEvent(self, e):
            super().hideEvent(e)
            hide_events.append(1)

    flyout = _InitHideProbe(parent_widget=host)
    qtbot.addWidget(flyout)
    flyout.closed.connect(lambda: closed_calls.append(1))

    err = capsys.readouterr().err
    assert "hideEvent" not in err, err
    assert "AttributeError" not in err, err
    assert hide_events == [1]
    assert flyout._anim is None
    assert flyout.parentWidget() is host
    assert not flyout.isVisible()
    assert flyout.height() > 0 and flyout.width() > 0

    host.show()
    flyout.show()
    QApplication.processEvents()
    flyout.hide()
    QApplication.processEvents()
    assert len(hide_events) == 2
    assert closed_calls == [1]


def test_unparented_construction_still_rejected():
    with pytest.raises(ValueError):
        SimpleOptionsFlyout(None)


def test_show_hide_fade_teardown_and_repeat(qtbot, capsys):
    configure_toolkit(
        timings=FlyoutTimingConfig(
            flyout_animation_duration_ms=40,
            default_flyout_animation="slide-fade",
            flyout_fade_out_duration_ms=40,
        )
    )
    host, anchor = _make_host(qtbot)
    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)
    flyout.populate(["Alpha", "Beta", "Gamma"], current_index=0)

    for _ in range(3):
        flyout.show_below(anchor)
        QApplication.processEvents()
        assert flyout.isVisible()
        qtbot.wait(140)
        assert flyout._fade.opacity == 1.0
        flyout.hide()
        QApplication.processEvents()
        qtbot.wait(140)
        assert not flyout.isVisible()
        assert flyout._anim is None
        assert flyout._fade.hide_fade_in_progress is False
        assert flyout._fade.cache is None
        assert flyout._fade.opacity == 1.0

    assert "hideEvent" not in capsys.readouterr().err


def test_theme_and_scale_restate_after_parented_init(qtbot):
    host, anchor = _make_host(qtbot)
    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)
    flyout.populate(["Off", "Highlight"], current_index=0)
    assert flyout.rows()
    base_w = flyout.width()

    UiScale.get_instance().set_factor(1.5)
    QApplication.processEvents()
    qtbot.wait(30)
    assert flyout.width() > base_w

    tm = ThemeManager.get_instance()
    tm.set_theme("light")
    QApplication.processEvents()
    assert flyout.isVisible() is False
    tm.set_theme("dark")
    QApplication.processEvents()
    assert not flyout.isVisible()

    flyout.show_below(anchor)
    QApplication.processEvents()
    assert flyout.isVisible()
    flyout.hide()
    QApplication.processEvents()
    assert not flyout.isVisible()
