"""The walk's denominator is what the eye sees: a visible DISABLED control is reported, not dropped.

Measured on a live host window: an upscale card's Quality Preset and both reuse
switches were disabled while the stage's On switch was off (the entry point
called ``qualityPresetContainer.setEnabled(isUpscale)``). The walk used
``accepts_keyboard_focus``, which requires ``isEnabled()``, so those controls
vanished from the denominator and the report said "all controls reached" while
the user saw a zone they could not enter.

The host stopped gating its stage the same day, so no live surface produces that
zone now - the rule is pinned here on a stand-built disabled button, because any
future disabled control must still be counted.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget  # noqa: E402

from sli_ui_toolkit.devtools import nav_probe  # noqa: E402


def test_a_visible_but_disabled_control_is_a_finding_not_a_silent_drop(qapp):
    window = QWidget()
    layout = QVBoxLayout(window)
    first = QPushButton("first")
    disabled = QPushButton("cannot enter")
    disabled.setEnabled(False)
    layout.addWidget(first)
    layout.addWidget(disabled)
    window.show()
    window.activateWindow()
    QApplication.setActiveWindow(window)
    for _ in range(8):
        qapp.processEvents()

    probe = nav_probe.NavProbe(qapp, window, Qt, QTest)
    probe.quiesce()
    entry = probe.entry_of(window)
    assert entry is first, "the entry must be the enabled control"
    report = probe.walk(window, entry, budget=12)

    assert report.disabled == 1, f"the disabled control must be counted: {report.summary()}"
    kinds = [finding[0] for finding in report.findings]
    assert "disabled" in kinds, f"no `disabled` finding for a visible disabled control: {report.summary()}"
    assert report.total == 2, "the denominator is every visible control, enabled or not"
    window.close()
