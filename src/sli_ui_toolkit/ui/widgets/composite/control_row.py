"""One labelled control, the row shape both hosts were assembling by hand.

BlinkTable's ``DialogActionBar``/directory field/``ValueSliderRow`` and
REAL-Video-Enhancer's ``_row_checkbox`` each rebuilt the same three pieces: a
title, the control, and an optional caption underneath. This class is that
composition — surface only, no behaviour: the control keeps all of its own
signals and setters, and the row never reaches into it.

Since 2026-12-15 the three text parts are inked by the row's own
``paintEvent`` with the toolkit's ``ui_font`` / ``resolve_token`` /
``elide_to_width`` helpers. No ``Text`` child is created for the default row —
the parts are visual ink, not widget stops — while the hosted control stays a
real widget. ``row.label`` / ``row.hint`` / ``row.units`` are lightweight
snapshots of the painted parts, and :meth:`ensure_text_widget` materialises a
real ``Text`` for a host that genuinely needs a widget (e.g. a tooltip or a
translator hook).
"""

from __future__ import annotations

# token-family: dialog — the row paints its title/hint/units with the shared
# dialog.text colour; the hosted control keeps its own family.
from PySide6.QtCore import QEvent, QRect, QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPalette, QResizeEvent
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import measure_text_width, ui_font
from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_FONT, AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.helpers import TokenOverrideMixin, resolve_token
from sli_ui_toolkit.ui.widgets.text import Text
from sli_ui_toolkit.ui.widgets.text.elide import elide_to_width
from sli_ui_toolkit.ui.widgets.text.plain import paint_plain_block
from sli_ui_toolkit.ui.widgets.text.variants import get_text_variant

#: The two supported row shapes. ``horizontal`` puts the label in a fixed
#: left column, ``vertical`` stacks the label above the control.
ORIENTATIONS = ("vertical", "horizontal")

_PART_NAMES = ("label", "hint", "units")


def _metrics(font: QFont):
    return QFontMetrics(font)


class _PaintedPart:
    """Non-widget snapshot of one painted text part of a :class:`ControlRow`.

    Keeps the read surface hosts used on the old child ``Text`` (``text()``,
    ``geometry()``, ``isVisible()``, ``width()``) without allocating a widget.
    """

    __slots__ = ("_row", "_name")

    def __init__(self, row: "ControlRow", name: str) -> None:
        self._row = row
        self._name = name

    def text(self) -> str:
        return self._row._texts[self._name]

    def geometry(self) -> QRect:
        return QRect(self._row._rects.get(self._name, QRect()))

    def isVisible(self) -> bool:  # noqa: N802 - Qt spelling kept
        return bool(self._row._texts[self._name]) and self._row.isVisible()

    def width(self) -> int:
        return self.geometry().width()

    def font(self) -> QFont:
        return self._row._font_for(self._row._part_variant(self._name))

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt spelling kept
        return self._row._part_text_size(self._name)


class ControlRow(QWidget, TokenOverrideMixin):
    """A control with a title above (or left of) it, plus hint and units.

    ``ControlRow(control, label="Resolution", hint="…", units="px",
    label_variant="group-title")`` embeds any toolkit widget — or a plain
    ``QWidget`` composite — and keeps it reachable through :meth:`control`.
    The default ``orientation="vertical"`` stacks label / control / hint;
    ``orientation="horizontal"`` moves the label into a left column whose
    width is :attr:`LABEL_COLUMN_WIDTH` design px, re-read through
    ``UiScale`` on every scale/font change (never cached scaled at import).

    The row only positions the hosted control and paints its text parts: the
    control's own signals remain the host's API.
    ``label_variant`` names a text variant for the title (``group-title``
    default); the hint and units suffix use ``caption``. Live theme, font and
    scale changes re-resolve through ``ui_font`` / ``resolve_token`` at paint
    time, so there is no static colour or size to go stale.

    Compatibility: ``row.label`` / ``row.hint`` / ``row.units`` read the
    painted part (text, geometry, visibility); :meth:`ensure_text_widget`
    creates a real ``Text`` for a host that needs an actual widget.
    """

    #: Fixed label column width in design px (horizontal orientation only).
    LABEL_COLUMN_WIDTH = 96
    #: Gap between the label column and the control.
    LABEL_SPACING = 8
    #: Gap between the stacked lines of the row.
    ROW_SPACING = 4

    def __init__(
        self,
        control: QWidget,
        *,
        label: str | None = None,
        hint: str | None = None,
        units: str | None = None,
        label_variant: str = "group-title",
        orientation: str = "vertical",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        if orientation not in ORIENTATIONS:
            raise ValueError(
                f"orientation must be one of {ORIENTATIONS!r}, got {orientation!r}"
            )
        self._orientation = orientation
        self._control: QWidget = control
        control.setParent(self)
        self._label_variant = label_variant
        self._texts = {"label": "", "hint": "", "units": ""}
        self._rects: dict[str, QRect] = {}
        self._text_widgets: dict[str, Text] = {}
        self.label = _PaintedPart(self, "label")
        self.hint = _PaintedPart(self, "hint")
        self.units = _PaintedPart(self, "units")

        self.set_label(label)
        self.set_hint(hint)
        self.set_units(units)
        # Font changes matter as well as scale: each part's metrics move the
        # row geometry, so a font swap must re-place the control and text.
        connect_ui_metrics(
            self,
            self._on_metrics_changed,
            axes=frozenset({AXIS_SCALE, AXIS_FONT}),
        )
        try:
            ThemeManager.get_instance().theme_changed.connect(self.update)
        except Exception:
            pass
        self._place()

    # -------- public API --------

    def control(self) -> QWidget:
        """The widget currently hosted by the row."""
        return self._control

    def set_control(self, control: QWidget) -> None:
        """Replace the hosted control; the previous one is released.

        "Released" means removed from this row and reparented to ``None`` —
        never deleted, so a host can re-attach it elsewhere or keep a widget
        pool. A control that is already the row's control is a no-op.
        """
        if control is self._control:
            return
        previous = self._control
        previous.hide()
        previous.setParent(None)
        self._control = control
        control.setParent(self)
        self._place()
        # A swap on a visible row must appear now, not on the next layout
        # pass: a widget reparented into a shown row is not auto-shown until
        # the event loop reaches it.
        if self.isVisible():
            control.show()

    def set_label(self, text: str | None) -> None:
        self._set_part("label", text)

    def set_hint(self, text: str | None) -> None:
        self._set_part("hint", text)

    def set_units(self, text: str | None) -> None:
        self._set_part("units", text)

    def orientation(self) -> str:
        """``"vertical"`` (default) or ``"horizontal"``."""
        return self._orientation

    def ensure_text_widget(self, part: str) -> Text:
        """Materialise a real ``Text`` for one painted part (compatibility).

        The default row has no ``Text`` child. A host that needs an actual
        widget on a part — to attach a tooltip, a translator binding or a
        style override — calls this once; the widget is kept at the same rect
        the painter used, and the owner stops inking that part so nothing is
        drawn twice. ``part`` is one of ``"label"``, ``"hint"``, ``"units"``.
        """
        if part not in _PART_NAMES:
            raise ValueError(f"unknown ControlRow part {part!r}; expected {_PART_NAMES!r}")
        existing = self._text_widgets.get(part)
        if existing is not None:
            return existing
        variant = self._label_variant if part == "label" else "caption"
        widget = Text("", mode="plain", variant=variant, parent=self)
        widget.setObjectName(f"controlRow{part.capitalize()}")
        self._text_widgets[part] = widget
        self._place()
        widget.setText(self._texts[part])
        widget.setVisible(bool(self._texts[part]))
        return widget

    # -------- internals --------

    def _set_part(self, name: str, text: str | None) -> None:
        value = text or ""
        self._texts[name] = value
        widget = self._text_widgets.get(name)
        if widget is not None:
            widget.setText(value)
            widget.setVisible(bool(value))
        self._place()
        self.updateGeometry()
        self.update()

    def _font_for(self, variant: str) -> QFont:
        spec = get_text_variant(variant)
        return ui_font(pixel_size=spec.pixel_size, bold=spec.bold)

    def _part_variant(self, name: str) -> str:
        return self._label_variant if name == "label" else "caption"

    def _part_text_size(self, name: str) -> QSize:
        """Natural text extents of one part (the old child ``Text.sizeHint``)."""
        text = self._texts[name]
        if not text:
            return QSize(0, 0)
        variant = self._part_variant(name)
        spec = get_text_variant(variant)
        font = self._font_for(variant)
        metrics = _metrics(font)
        bounds = metrics.boundingRect(text)
        width = measure_text_width(metrics, text)
        if spec.minimum_width:
            width = max(width, spec.minimum_width)
        return QSize(width, bounds.height() or metrics.height())

    def _part_width(self, name: str, font: QFont) -> int:
        text = self._texts[name]
        return measure_text_width(_metrics(font), text) if text else 0

    def _control_size_hint(self) -> QSize:
        """Effective size hint of the hosted control.

        A plain composite ``QWidget`` reports an invalid ``(-1, -1)`` hint; inside
        the old QHBoxLayout it contributed 0 rather than collapsing the row to
        1 px. Use 0 for invalid axes, honouring minimumHint/minimumSize floors.
        """
        hint = self._control.sizeHint()
        minimum_hint = self._control.minimumSizeHint()
        minimum = self._control.minimumSize()
        width = hint.width() if hint.width() > 0 else max(0, minimum_hint.width())
        height = hint.height() if hint.height() > 0 else max(0, minimum_hint.height())
        return QSize(max(width, minimum.width()), max(height, minimum.height()))

    def _place(self) -> None:
        """Resolve painted-part rects and the hosted control's geometry."""
        width, height = max(0, self.width()), max(0, self.height())
        label_font = self._font_for(self._label_variant)
        caption_font = self._font_for("caption")
        label_h = _metrics(label_font).height() if self._texts["label"] else 0
        hint_h = _metrics(caption_font).height() if self._texts["hint"] else 0
        units_w = self._part_width("units", caption_font)
        gap = self.ROW_SPACING

        rects: dict[str, QRect] = {}
        if self._orientation == "horizontal":
            column = scaled_px(self.LABEL_COLUMN_WIDTH)
            main_h = max(1, height - hint_h - (gap if hint_h else 0))
            rects["label"] = QRect(0, 0, column, main_h) if self._texts["label"] else QRect()
            ctrl_x = column + self.LABEL_SPACING
            ctrl_w = max(1, width - ctrl_x - (units_w + gap if units_w else 0))
            control_rect = QRect(ctrl_x, 0, ctrl_w, main_h)
            rects["units"] = (
                QRect(width - units_w, 0, units_w, main_h) if units_w else QRect()
            )
            rects["hint"] = (
                QRect(0, main_h + gap, width, hint_h) if hint_h else QRect()
            )
        else:
            y = 0
            if self._texts["label"]:
                rects["label"] = QRect(0, y, width, label_h)
                y += label_h + gap
            else:
                rects["label"] = QRect()
            ctrl_h = max(1, height - y - hint_h - (gap if hint_h else 0))
            ctrl_w = max(1, width - units_w - (gap if units_w else 0))
            control_rect = QRect(0, y, ctrl_w, ctrl_h)
            rects["units"] = (
                QRect(width - units_w, y, units_w, ctrl_h) if units_w else QRect()
            )
            y += ctrl_h + gap
            rects["hint"] = QRect(0, y, width, hint_h) if hint_h else QRect()

        self._rects = rects
        self._control.setGeometry(control_rect)
        for name, widget in self._text_widgets.items():
            widget.setGeometry(rects.get(name, QRect()))
            widget.setVisible(bool(self._texts[name]))

    def paintEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        enabled = self.isEnabled()
        disabled_color = self.palette().color(
            QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText
        )
        for name in _PART_NAMES:
            if name in self._text_widgets:
                continue  # a real Text owns this part now
            text = self._texts[name]
            rect = self._rects.get(name)
            if not text or rect is None or rect.isEmpty():
                continue
            variant = self._part_variant(name)
            font = self._font_for(variant)
            spec = get_text_variant(variant)
            if spec.elide:
                shown, _ = elide_to_width(
                    text, font, max(0, rect.width()), Qt.TextElideMode.ElideRight
                )
            else:
                shown = text
            painter.setFont(font)
            painter.setPen(resolve_token(self, spec.color_token) if enabled else disabled_color)
            align = Qt.AlignmentFlag.AlignVCenter | (
                Qt.AlignmentFlag.AlignRight
                if name == "units"
                else Qt.AlignmentFlag.AlignLeft
            )
            paint_plain_block(painter, rect, font, shown, align, wrap=False)
        painter.end()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        self._place()

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt API
        label_font = self._font_for(self._label_variant)
        caption_font = self._font_for("caption")
        label_size = self._part_text_size("label")
        hint_size = self._part_text_size("hint")
        units_size = self._part_text_size("units")
        label_h = _metrics(label_font).height() if self._texts["label"] else 0
        hint_h = _metrics(caption_font).height() if self._texts["hint"] else 0
        caption_h = _metrics(caption_font).height()
        gap = self.ROW_SPACING
        control = self._control_size_hint()
        units_w = units_size.width() if units_size.width() else 0
        line_h = max(control.height(), caption_h if units_w else 0)
        if self._orientation == "horizontal":
            column = scaled_px(self.LABEL_COLUMN_WIDTH)
            main_h = max(label_h, line_h)
            w = column + self.LABEL_SPACING + control.width()
            if units_w:
                w += gap + units_w
            w = max(w, hint_size.width())
            h = main_h if not hint_size.height() else main_h + gap + hint_h
        else:
            line_w = control.width() + (gap + units_w if units_w else 0)
            w = max(label_size.width(), hint_size.width(), line_w)
            items_h = [label_h, line_h]
            if hint_size.height():
                items_h.append(hint_h)
            h = sum(items_h) + gap * (len(items_h) - 1)
        return QSize(max(1, w), max(1, h))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt API
        return self.sizeHint()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt API
        super().changeEvent(event)
        if event.type() in (
            QEvent.Type.FontChange,
            QEvent.Type.PaletteChange,
            QEvent.Type.StyleChange,
        ):
            self._place()
            self.updateGeometry()
            self.update()

    def _on_metrics_changed(self, _axes: frozenset[str]) -> None:
        self._place()
        self.updateGeometry()
        self.update()


__all__ = ["ControlRow", "ORIENTATIONS"]
