from __future__ import annotations

from sli_ui_toolkit.ui.inspector.spec import InspectSpec, SpecField  # noqa: E402

import time
from typing import TYPE_CHECKING, Any, ClassVar

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPen, QPolygon

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.buttons import Button
from sli_ui_toolkit.ui.widgets.buttons.layers import RippleLayer
from sli_ui_toolkit.ui.widgets.text.elide import elide_to_width
from sli_ui_toolkit.ui.widgets.text.plain import paint_plain_block

from ._layers import _ComboFieldBgLayer
from sli_ui_toolkit.ui.widgets.buttons.layers._base import Layer
from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    resolve_optional_token,
    resolve_token,
)


class _ComboContentLayer(Layer):
    """Текст слева + chevron справа. Заменяет дефолтный ContentLayer."""

    def draw(self, ctx, tm: ThemeManager) -> None:
        widget = ctx.widget
        p = ctx.painter
        rect = ctx.effective_rect.toRect()

        is_disabled = ButtonState.DISABLED in ctx.effective_states
        if is_disabled:
            # The family's disabled-text token, not a fade of the enabled ink (see _layers.py).
            disabled = resolve_optional_token(widget, "input.text.disabled")
            if disabled is not None:
                text_color = QColor(disabled)
            else:
                text_color = resolve_token(widget, "input.text")
                text_color.setAlpha(140 if tm.is_dark() else 120)
        else:
            text_color = resolve_token(widget, "input.text")

        font = widget.getItemFont()
        p.setFont(font)
        p.setPen(QPen(text_color))
        text_rect = QRect(
            rect.x() + scaled_px(12),
            rect.y(),
            max(0, rect.width() - scaled_px(12) - scaled_px(28)),
            rect.height(),
        )
        elided, _ = elide_to_width(
            widget._text, font, text_rect.width(), Qt.TextElideMode.ElideRight
        )
        paint_plain_block(
            p,
            text_rect,
            font,
            elided,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            wrap=False,
        )

        p.setPen(QPen(text_color, 1.5))
        center_x = rect.x() + rect.width() - 14
        center_y = rect.center().y()
        p.drawPolyline(
            QPolygon(
                [
                    QPoint(center_x - 4, center_y - 1),
                    QPoint(center_x, center_y + 2),
                    QPoint(center_x + 4, center_y - 1),
                ]
            )
        )


class ScrollableComboBox(Button):
    inspect_spec: ClassVar[InspectSpec]
    widget_descriptor: ClassVar["WidgetDescriptor"]

    #: The field hairline, the same value `ComboBox` states — `_ComboFieldBgLayer` reads it from the widget it
    #: paints, so a field painted by that layer must name it.
    FIELD_BORDER_WIDTH = 1.0

    currentIndexChanged = Signal(int)
    wheelScrolledToIndex = Signal(int)

    def __init__(self, parent=None, *, wheel_requires_focus: bool = False):
        super().__init__(
            text="",
            size=(0, 33),
            corner_radius=6,
            wheel_requires_focus=wheel_requires_focus,
            # An input field is painted as a FIELD: the input family's plate and hairline (`input.background`,
            # `input.border.thin`, and their `.disabled` pair). It used to take the `surface` variant — the dialog
            # CARD plate — which made a field share a colour with every `variant="surface"` button, so a host could
            # not make one visible without painting the other (measured 2026-12-08: a host's attempt to give its
            # buttons a plate turned every field grey). `ComboBox` already paints itself this way.
            layers=[_ComboFieldBgLayer(), RippleLayer(), _ComboContentLayer()],
            parent=parent,
        )
        # This combo opens an overlay instead of expanding in place; the field layer reads the flag on every
        # paint (it paints the pressed plate for an open field), so it must exist.
        self._expanded = False
        self._current_index = -1
        self._count = 0
        self._text = ""
        self._items: list[str] = []
        self._auto_width = False
        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(300)
        self._debounce_timer.timeout.connect(self._apply_debounced_index)
        self._pending_index = -1
        self.setMinimumWidth(0)

    # ---------------- auto-width ----------------

    def setAutoWidthEnabled(self, enabled: bool):
        self._auto_width = bool(enabled)
        if self._auto_width:
            QTimer.singleShot(0, self._adjustWidthToContent)

    def showEvent(self, event):
        super().showEvent(event)
        if self._auto_width:
            QTimer.singleShot(0, self._adjustWidthToContent)

    def _adjustWidthToContent(self):
        if not self._auto_width:
            return
        fm = QFontMetrics(self.getItemFont())
        max_text_w = 0
        for item_text in self._items:
            w = fm.horizontalAdvance(str(item_text))
            if w > max_text_w:
                max_text_w = w
        current_text_w = fm.horizontalAdvance(self._text or "")
        if current_text_w > max_text_w:
            max_text_w = current_text_w
        # Padding/floor are design px combined with the scaled text measure —
        # scale them so the auto width never lands below the text at factor > 1.
        needed = max(scaled_px(80), max_text_w + scaled_px(60))
        if self.width() != int(needed):
            self.setFixedWidth(int(needed))
            self.updateGeometry()

    # ---------------- state ----------------

    def count(self):
        return self._count

    def currentIndex(self):
        return self._current_index

    def currentText(self):
        return self._text

    def setText(self, text: str):
        self._text = text
        self.update()
        if self._auto_width:
            QTimer.singleShot(0, self._adjustWidthToContent)

    def setCurrentIndex(self, index: int):
        if 0 <= index < self._count and index != self._current_index:
            self._current_index = index
            if 0 <= index < len(self._items):
                self._text = self._items[index]
            self.update()
            if self._auto_width:
                QTimer.singleShot(0, self._adjustWidthToContent)
            self.currentIndexChanged.emit(index)

    def updateState(
        self, count: int, current_index: int, text: str | None = None, items: list | None = None
    ):
        self._count = count
        self._current_index = current_index
        if text is not None:
            self._text = text
        if items is not None:
            self._items = items[:]
        self.update()
        if self._auto_width:
            QTimer.singleShot(0, self._adjustWidthToContent)

    def addItem(self, text: str):
        self._items.append(text)
        self._count = len(self._items)
        if self._auto_width:
            QTimer.singleShot(0, self._adjustWidthToContent)

    # ---------------- popup integration hooks ----------------

    def getItemFont(self) -> QFont:
        from sli_ui_toolkit.ui.managers.ui_font import paint_font

        return paint_font(self)

    def getItemHeight(self) -> int:
        return self.height() - 2

    # ---------------- wheel ----------------

    def _apply_debounced_index(self):
        if self._pending_index != -1 and self._pending_index != self.currentIndex():
            self.wheelScrolledToIndex.emit(self._pending_index)
        self._pending_index = -1

    def wheelEvent(self, event):
        if not self.shouldHandleWheelEvent(event):
            return
        if not self.isEnabled() or self.count() <= 1:
            event.ignore()
            return
        start_index = (
            self._pending_index
            if self._debounce_timer.isActive()
            else self.currentIndex()
        )
        delta = event.angleDelta().y()
        if delta > 0:
            new_index = (start_index - 1 + self.count()) % self.count()
        elif delta < 0:
            new_index = (start_index + 1) % self.count()
        else:
            return
        if new_index != start_index:
            self._pending_index = new_index
            if 0 <= new_index < len(self._items):
                self._text = self._items[new_index]
            self._debounce_timer.start()
            self.update()
            event.accept()

    # ---------------- misc ----------------

    def changeEvent(self, event: QEvent):
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.ApplicationFontChange):
            self.updateGeometry()
            if self._auto_width:
                QTimer.singleShot(0, self._adjustWidthToContent)
        super().changeEvent(event)

    # Compat: старая реализация хранила timestamp открытия flyout. Сохраним
    # внешний контракт, но time-tracking упростим — Button сам управляет hover.
    def setFlyoutOpen(self, is_open: bool):
        if is_open:
            self._flyout_open_timestamp = time.time()
        else:
            self._flyout_open_timestamp = 0.0
        super().setFlyoutOpen(is_open)

if TYPE_CHECKING:
    from sli_ui_toolkit.ui.widget_descriptor import WidgetDescriptor


def _spec_items(w: Any) -> Any:
    return [t for t, _d in w.items()]


ScrollableComboBox.inspect_spec = InspectSpec(
    family="ScrollableComboBox",
    state=(
        SpecField("current_index", "currentIndex"),
        SpecField("current_text", "currentText"),
        SpecField("count", "count"),
        SpecField("items", _spec_items),
    ),
    token_family=("input.background", "input.border.thin", "input.text"),
    docs='docs/user/INPUTS_API.md',
)

from sli_ui_toolkit.ui.widget_descriptor import InspectSection, WidgetDescriptor

ScrollableComboBox.widget_descriptor = WidgetDescriptor(
    family=ScrollableComboBox.inspect_spec.family,
    inspect=InspectSection(
        config=getattr(ScrollableComboBox.inspect_spec, 'config', ()),
        state=ScrollableComboBox.inspect_spec.state,
        token_family=getattr(ScrollableComboBox.inspect_spec, 'token_family', ()),
        regions=getattr(ScrollableComboBox.inspect_spec, 'regions', False),
        layers=getattr(ScrollableComboBox.inspect_spec, 'layers', False),
        docs=getattr(ScrollableComboBox.inspect_spec, 'docs', ''),
        preview_seed=getattr(ScrollableComboBox.inspect_spec, 'preview_seed', None),
        apply_config_refresh=getattr(ScrollableComboBox.inspect_spec, 'apply_config_refresh', None),
    ),
)