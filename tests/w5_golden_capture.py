"""Freeze before/after rendered pixels for the W5 specialized-text conversion.

Run from the repo root with ``QT_QPA_PLATFORM=offscreen``::

    PYTHONPATH=src python3 tests/w5_golden_capture.py

Writes deterministic QImage captures to ``tests/fixtures/w5/*.png``. The
parity suite re-renders the same scenarios and compares them to these goldens.
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QDate, QRect, Qt
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import UiScale
from sli_ui_toolkit.ui.widgets.atomic.custom_line_edit import CustomLineEdit
from sli_ui_toolkit.ui.widgets.atomic.drop_zone_label import DropZoneLabel
from sli_ui_toolkit.ui.widgets.atomic.text_labels import Label
from sli_ui_toolkit.ui.widgets.composite.calendar_widget.models import (
    CalendarDayInfo,
    build_default_view_model,
)
from sli_ui_toolkit.widgets import (
    CalendarWidget,
    SunburstChartWidget,
    SunburstSegmentData,
    TimelineWidget,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "w5"

#: Raster/font signature of the environment the PNG goldens were captured in.
#: The goldens are byte-exact for that renderer/font; on a host whose default
#: UI font resolves differently (CI Ubuntu/Windows runners) the suite skips
#: them instead of failing on metrics that are not part of the contract.
CAPTURE_RASTER_FINGERPRINT = "646c2e7b32aaae5c:17:134|2e7064c32b8a63bd:24:200"


def raster_fingerprint() -> str:
    """Digest of the default UI font's raster + metrics at UiScale 1.0/1.5."""
    from PySide6.QtWidgets import QApplication

    from sli_ui_toolkit.ui.managers.ui_font import ui_font
    from sli_ui_toolkit.ui.managers.ui_scale import UiScale

    QApplication.instance() or QApplication([])
    scale = UiScale.get_instance()
    saved = scale.factor()
    parts: list[str] = []
    try:
        for factor in (1.0, 1.5):
            scale.set_factor(factor)
            font = ui_font()
            image = QImage(320, 60, QImage.Format.Format_ARGB32)
            image.fill(QColor("white"))
            painter = QPainter(image)
            painter.setPen(QColor("black"))
            painter.setFont(font)
            painter.drawText(
                QRect(0, 0, 320, 60),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                "Wg 1234 Enable super resolution…",
            )
            painter.end()
            digest = hashlib.sha256(bytes(image.constBits())).hexdigest()[:16]
            fm = QFontMetrics(font)
            parts.append(
                f"{digest}:{fm.lineSpacing()}:"
                f"{fm.horizontalAdvance('Enable super resolution')}"
            )
    finally:
        scale.set_factor(saved)
    return "|".join(parts)


def _render(widget, background=None) -> QImage:
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(background if background is not None else Qt.GlobalColor.transparent)
    widget.render(image)
    return image


def _timeline() -> TimelineWidget:
    def keyframe(t, v):
        return SimpleNamespace(timestamp=float(t), value=float(v), interpolation="linear")

    def channel(label, times):
        return SimpleNamespace(
            kind="scalar",
            label=label,
            keyframes=[keyframe(t, (t // 5) % 2) for t in times],
            interpolate_values=True,
        )

    def track(tid, label, ch):
        return SimpleNamespace(id=tid, kind="scalar", label=label, channels={ch.label: ch})

    def group(label, tracks):
        return SimpleNamespace(label=label, tracks={t.id: t for t in tracks})

    early = channel("Very Long Channel Label For Elision", list(range(0, 21, 5)))
    full = channel("Other", list(range(0, 101, 5)))
    model = SimpleNamespace(
        groups={
            "g1": group("Long Group Header That Needs Elision", [track("early", "Long Track Title For Elision", early)]),
            "g2": group("G2", [track("full", "Full", full)]),
        },
        sample_timestamps=[0.0, 100.0],
        get_duration=lambda: 100.0,
    )
    widget = TimelineWidget()
    widget._fps = 10
    widget._duration = 100.0
    widget._total_frames = 1001
    widget._timeline_model = model
    widget._rebuild_row_layout()
    widget.resize(640, 320)
    widget.fit_view()
    return widget


def _sunburst() -> SunburstChartWidget:
    widget = SunburstChartWidget()
    widget.resize(420, 420)
    segments = [
        SunburstSegmentData(
            start_angle=0.0,
            end_angle=math.pi * 0.9,
            inner_radius=0.35,
            outer_radius=0.95,
            color="#4caf50",
            label="A Very Long Segment Label For Truncation",
            font_size=10,
            node_id="a",
        ),
        SunburstSegmentData(
            start_angle=math.pi,
            end_angle=math.pi * 1.7,
            inner_radius=0.35,
            outer_radius=0.95,
            color="#2196f3",
            label="Beta",
            font_size=10,
            node_id="b",
        ),
    ]
    widget.set_segments(
        segments,
        center_text="Long Center Text",
        center_sub_text="Longer Center Subtitle Text",
        center_font_scale=1.0,
    )
    return widget


_WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _calendar() -> CalendarWidget:
    widget = CalendarWidget(weekday_labels=list(_WEEKDAYS))
    widget.resize(420, 320)
    widget.set_colors(
        bg_color="#101010",
        hover_color="#303030",
        data_bg="#00a0a0",
        accent_color="#3060d0",
        weekend_bg="#203040",
    )
    vm = build_default_view_model(2026, 1, 15)
    vm.navigation_title = "January 2026"
    for day in vm.days:
        if day.is_in_current_month and day.date == QDate(2026, 1, 20):
            day.message_count = "12"
        if day.is_in_current_month and day.date == QDate(2026, 1, 22):
            day.is_disabled = True
        if day.is_in_current_month and day.date == QDate(2026, 1, 25):
            day.is_selected = True
        if day.is_in_current_month and day.date == QDate(2026, 1, 27):
            day.is_available = False
    widget.update_view(vm)
    widget._hover_cell = ("day", 10)
    return widget


def _calendar_months() -> CalendarWidget:
    widget = CalendarWidget()
    widget.resize(420, 320)
    vm = build_default_view_model(2026, 1, 15)
    vm.navigation_title = "January 2026"
    vm.view_mode = "months"
    widget.update_view(vm)
    return widget


def _line_edit() -> CustomLineEdit:
    widget = CustomLineEdit()
    widget.resize(220, 32)
    widget.setText("A long editable text that overflows the field")
    widget.setSelection(2, 10)
    widget.setFocus()
    widget._caret_on = True
    return widget


def _line_edit_placeholder() -> CustomLineEdit:
    widget = CustomLineEdit()
    widget.resize(220, 32)
    widget.setPlaceholderText("Type something here…")
    return widget


def _label() -> Label:
    widget = Label("A long elided label caption that will not fit", elide=True)
    widget.resize(120, 26)
    return widget


def _drop_zone() -> DropZoneLabel:
    widget = DropZoneLabel("Drop files here to begin")
    widget.resize(260, 110)
    widget._drag_active = True
    return widget


SCENARIOS = {
    "timeline": _timeline,
    "sunburst": _sunburst,
    "calendar_days": _calendar,
    "calendar_months": _calendar_months,
    "line_edit": _line_edit,
    "line_edit_placeholder": _line_edit_placeholder,
    "label": _label,
    "drop_zone": _drop_zone,
}


def render_all() -> dict[str, QImage]:
    from PySide6.QtWidgets import QApplication

    from sli_ui_toolkit.i18n import emit_language_changed, get_current_language

    app = QApplication.instance() or QApplication([])
    tm = ThemeManager.get_instance()
    tm.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    scale = UiScale.get_instance()
    saved_lang = get_current_language()
    emit_language_changed("en")
    out: dict[str, QImage] = {}
    for theme in ("light", "dark"):
        tm.set_theme(theme, app, await_ripples=False)
        for factor in (1.0, 1.5):
            scale.set_factor(factor)
            app.processEvents()
            for name, factory in SCENARIOS.items():
                widget = factory()
                widget.show()
                app.processEvents()
                if isinstance(widget, SunburstChartWidget):
                    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
                    image.fill(Qt.GlobalColor.transparent)
                    painter = QPainter(image)
                    widget.view.render(painter)
                    painter.end()
                else:
                    image = _render(widget)
                out[f"{name}_{theme}_{factor}"] = image.copy()
                widget.close()
                del widget
    scale.set_factor(1.0)
    tm.set_theme("light", app, await_ripples=False)
    emit_language_changed(saved_lang)
    return out


def main() -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    images = render_all()
    for name, image in images.items():
        path = FIXTURES / f"{name}.png"
        assert image.save(str(path)), path
    print(f"captured {len(images)} goldens in {FIXTURES}")


if __name__ == "__main__":
    main()
