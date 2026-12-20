"""Charts page — SunburstChartWidget with real angular segment data."""

from __future__ import annotations

import math

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGraphicsTextItem, QSizePolicy, QVBoxLayout, QWidget

from sli_ui_toolkit.i18n import get_current_language, tr, translatable_callback
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import ui_font
from sli_ui_toolkit.ui.widgets.composite.sunburst_chart.segment_item import (
    SunburstSegmentItem,
)
from sli_ui_toolkit.widgets import SunburstChartWidget, SunburstSegmentData, Text

from demo.components import GalleryPage
from demo.typography import CAPTION, CHART_CENTER_SCALE, CHART_LABEL

INNER_TOP = [
    ("charts.segment.frontend", 0.40, "#4caf50"),
    ("charts.segment.backend", 0.30, "#2196f3"),
    ("charts.segment.docs", 0.15, "#ff9800"),
    ("charts.segment.tests", 0.15, "#9c27b0"),
]

OUTER_CHILDREN = {
    "charts.segment.frontend": [
        ("charts.segment.buttons", 0.55, "#66bb6a"),
        ("charts.segment.inputs", 0.45, "#81c784"),
    ],
    "charts.segment.backend": [
        ("charts.segment.api", 0.60, "#42a5f5"),
        ("charts.segment.db", 0.40, "#64b5f6"),
    ],
    "charts.segment.docs": [("charts.segment.guides", 1.00, "#ffb74d")],
    "charts.segment.tests": [
        ("charts.segment.unit", 0.65, "#ba68c8"),
        ("charts.segment.e2e", 0.35, "#ce93d8"),
    ],
}


def _contrast_text_color(color: str) -> QColor:
    qcolor = QColor(color)
    luminance = 0.2126 * qcolor.red() + 0.7152 * qcolor.green() + 0.0722 * qcolor.blue()
    return QColor("#111111") if luminance > 170 else QColor("#ffffff")


def _segment_labels(
    chart: SunburstChartWidget,
    segments: list[SunburstSegmentData],
) -> list[QGraphicsTextItem]:
    """Keep readable segment labels alive next to the chart.

    The toolkit creates a QGraphicsTextItem as a local inside its segment
    item; on this PySide6 build the wrapper is collected at function exit and
    the label disappears. Holding the Python references here restores the
    intended labels without changing the toolkit.
    """
    labels: list[QGraphicsTextItem] = []
    for seg in segments:
        if not seg.label or seg.font_size <= 0:
            continue
        item = QGraphicsTextItem(seg.label)
        item.setFont(ui_font(point_size=seg.font_size))
        item.setDefaultTextColor(_contrast_text_color(seg.color))
        item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        item.setAcceptHoverEvents(False)
        bounds = item.boundingRect()
        mid = (seg.start_angle + seg.end_angle) / 2.0
        radius = (seg.inner_radius + seg.outer_radius) / 2.0 * SunburstSegmentItem.SCENE_SCALE
        item.setPos(radius * math.cos(mid) - bounds.width() / 2.0,
                    -radius * math.sin(mid) - bounds.height() / 2.0)
        rotation = math.degrees(mid)
        if 90 < rotation < 270:
            rotation -= 180
        item.setRotation(-rotation)
        chart.scene.addItem(item)
        labels.append(item)
    return labels


def _build_sunburst_segments(lang: str, focus: str | None = None) -> list[SunburstSegmentData]:
    """Build a two-ring sunburst dataset with explicit angles and radii."""
    segments: list[SunburstSegmentData] = []
    inner_r = 0.28
    outer_inner_r = 0.56
    outer_outer_r = 0.84
    cursor = math.radians(-90.0)

    if focus:
        for label_key, sub_share, sub_color in OUTER_CHILDREN.get(focus, []):
            sweep = math.tau * sub_share
            label = tr(label_key, lang)
            segments.append(SunburstSegmentData(
                start_angle=cursor, end_angle=cursor + sweep,
                inner_radius=inner_r, outer_radius=outer_outer_r,
                color=sub_color, label=label,
                node_id=f"outer:{focus}:{label_key}",
                font_size=CHART_LABEL,
                value_text=f"{sub_share:.0%}",
                tooltip=f"{tr(focus, lang)} / {label}: {sub_share:.0%}",
            ))
            cursor += sweep
        return segments

    for label_key, share, color in INNER_TOP:
        sweep = math.tau * share
        label = tr(label_key, lang)
        segments.append(SunburstSegmentData(
            start_angle=cursor, end_angle=cursor + sweep,
            inner_radius=inner_r, outer_radius=outer_inner_r,
            color=color, label=label, node_id=f"inner:{label_key}",
            font_size=CHART_LABEL,
            value_text=f"{share:.0%}",
            tooltip=f"{label}: {share:.0%}",
        ))
        sub_cursor = cursor
        for sub_key, sub_share, sub_color in OUTER_CHILDREN[label_key]:
            sub_sweep = sweep * sub_share
            absolute_share = share * sub_share
            sub_label = tr(sub_key, lang)
            segments.append(SunburstSegmentData(
                start_angle=sub_cursor, end_angle=sub_cursor + sub_sweep,
                inner_radius=outer_inner_r, outer_radius=outer_outer_r,
                color=sub_color, label=sub_label,
                node_id=f"outer:{label_key}:{sub_key}",
                value_text=f"{absolute_share:.0%}",
                tooltip=f"{label} / {sub_label}: {absolute_share:.0%}",
                font_size=CHART_LABEL,
            ))
            sub_cursor += sub_sweep
        cursor += sweep
    return segments


class ChartsPage(GalleryPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Charts",
            subtitle="Sunburst chart with interactive segment data.",
            source_file=__file__,
            parent=parent,
            title_key="page.charts.title",
            subtitle_key="page.charts.subtitle",
        )

        chart_host = QWidget()
        chart_layout = QVBoxLayout(chart_host)
        chart_layout.setContentsMargins(0, 0, 0, 0)
        chart_layout.setSpacing(8)

        chart = SunburstChartWidget()
        chart.setMinimumSize(360, 360)
        # Bound the chart to the card instead of letting its scene size drive
        # the page width; it grows up to a readable cap and then stays put.
        chart.setMaximumSize(560, 560)
        chart.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        tm = ThemeManager.get_instance()
        bg = tm.try_get_color("dialog.background") or QColor("#ffffff")
        chart.set_background_color(bg)
        chart.set_gap_color(bg)
        # Leave the centre text color unset so it re-resolves through the
        # theme manager on every repaint (both themes stay readable).

        status = Text(text="All components", pixel_size=CAPTION, mode="plain", word_wrap=True)
        status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        state = {"focus": None, "selected": None, "hover": None}

        def status_text(lang: str) -> str:
            hover = state["hover"]
            if hover:
                return str(hover)
            selected = state["selected"]
            focus = state["focus"]
            if selected:
                return str(selected)
            if focus:
                return f"{tr(focus, lang)}: {tr('charts.child_segments', lang)}"
            return tr("charts.all", lang)

        def render(lang: str | None = None) -> None:
            lang = lang or get_current_language()
            focus = state["focus"]
            selected = state["selected"]
            segments = _build_sunburst_segments(lang, focus)
            chart.set_segments(
                segments,
                center_text=tr(focus or "charts.center", lang),
                center_sub_text=tr(selected or "charts.center_sub", lang),
                center_font_scale=CHART_CENTER_SCALE,
            )
            self._segment_label_items = _segment_labels(chart, segments)
            status.setText(status_text(lang))

        def handle_click(segment_id: str, button: int) -> None:
            if button == 3:
                state["focus"] = None
                state["selected"] = None
                render()
                return
            parts = segment_id.split(":")
            if len(parts) >= 2 and parts[0] == "inner":
                state["focus"] = parts[1]
                state["selected"] = None
                render()
            elif len(parts) >= 3 and parts[0] == "outer":
                state["focus"] = parts[1]
                state["selected"] = parts[2]
                render()

        render()
        chart.segment_hover_enter.connect(
            lambda data, _pos: (
                state.__setitem__("hover", data.tooltip or f"{data.label}: {data.value_text}"),
                status.setText(str(state["hover"])),
            )
        )
        chart.segment_hover_leave.connect(
            lambda: (state.__setitem__("hover", None), render())
        )
        chart.segment_clicked.connect(handle_click)
        chart_layout.addWidget(chart)
        chart_layout.setAlignment(chart, Qt.AlignmentFlag.AlignCenter)
        chart_layout.addWidget(status)

        self.add_card(
            "SunburstChartWidget",
            chart_host,
            "Two-ring sunburst with hover/click signals and normalized radii.",
            title_key="charts.card.title",
            description_key="charts.card.desc",
        )

        # A language switch re-renders the existing chart and status in place.
        translatable_callback(self, lambda lang: render(lang))
        self._chart = chart
        self._render_chart = render
        tm.theme_changed.connect(self._apply_theme)
        self.add_stretch()

    def _apply_theme(self, *_args) -> None:
        """The chart viewport and gap color must follow the active theme."""
        tm = ThemeManager.get_instance()
        bg = tm.try_get_color("dialog.background") or QColor("#ffffff")
        self._chart.set_background_color(bg)
        self._chart.set_gap_color(bg)
        self._render_chart()
