"""Close-button machinery for the adaptive tab strip.

The close affordance is painted by ``_AdaptiveTabBar``: a tab places a
lightweight ``_PaintedCloseSlot`` descriptor (NOT a QWidget child), so a strip
of N closable tabs adds no per-tab slot/button widgets. The descriptor keeps
the old ``tabButton`` / ``slot.button`` contract — geometry, visibility, a
``clicked`` signal — for hosts and tests, while the bar owns hover, hit
testing and the actual glyph painting.

``_CloseButtonSlot`` and ``_CloseButtonTabBackgroundLayer`` stay for the
compatibility path: a host may still install a real QWidget through
``setTabButton`` (that widget is parented to the bar exactly as before), and
a real ``Button`` still resolves its tab background through the layer.
"""

from __future__ import annotations

from enum import Enum

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.buttons import DrawContext, Layer


class _CloseButtonTabBackgroundLayer(Layer):
    def draw(self, ctx: DrawContext, tm: ThemeManager) -> None:
        slot = ctx.widget.parentWidget()
        tab_bar = slot.parentWidget() if slot is not None else None
        color = None
        get_color = getattr(tab_bar, "close_slot_background_color", None)
        if callable(get_color):
            color = get_color(slot)
        if color is None or color.alpha() <= 0:
            return
        ctx.painter.fillRect(ctx.rect, color)


class CloseButtonPolicy(str, Enum):
    NONE = "none"
    CURRENT_ONLY = "current_only"
    ALL = "all"
    ALL_WHEN_FIT_ELSE_CURRENT = "all_when_fit_else_current"


class _PaintedCloseButton(QObject):
    """Lightweight stand-in for the close ``Button`` on the painted path.

    Carries the ``clicked`` signal hosts/tests connect to. Its geometry is the
    glyph rect inside the owning slot — offset down by the slot's vertical
    offset, the same placement the old child ``Button`` had. No QWidget is
    created: the bar paints the glyph and handles the press directly.
    """

    clicked = Signal()

    def __init__(self, slot: "_PaintedCloseSlot") -> None:
        super().__init__()
        self.slot = slot

    def geometry(self) -> QRect:
        return QRect(self.slot.glyph_rect())

    def rect(self) -> QRect:
        width = max(0, self.slot.width())
        return QRect(0, 0, width, width)

    def x(self) -> int:  # noqa: N802 - Qt spelling
        # Child-widget-relative, like the old Button inside the slot.
        return self.geometry().left() - self.slot.x()

    def y(self) -> int:  # noqa: N802 - Qt spelling
        return self.geometry().top() - self.slot.y()

    def width(self) -> int:
        return self.geometry().width()

    def height(self) -> int:
        return self.geometry().height()

    def mapToGlobal(self, pos) -> QPoint:  # noqa: N802 - Qt spelling
        bar = self.slot.bar
        local = QPoint(int(pos.x()), int(pos.y()))
        if bar is None:
            return local
        return bar.mapToGlobal(self.geometry().topLeft() + local)

    def testAttribute(self, attribute) -> bool:  # noqa: N802 - Qt spelling
        return attribute in (
            Qt.WidgetAttribute.WA_TranslucentBackground,
            Qt.WidgetAttribute.WA_NoSystemBackground,
        )

    def autoFillBackground(self) -> bool:  # noqa: N802 - Qt spelling
        return False

    def update(self) -> None:  # noqa: N802 - Qt spelling
        self.slot.update()


class _PaintedCloseSlot(QObject):
    """Descriptor for a close zone painted by the owning tab bar.

    Deliberately a QObject, never a QWidget: ``findChildren(QWidget)`` on the
    bar therefore reports no per-tab close widgets. It still answers the
    geometry/visibility API the tab bar and existing consumers use, so the
    painted path and the real-widget compatibility path share one contract.
    """

    def __init__(
        self,
        *,
        vertical_offset: int = 1,
        design_size: int = 28,
        bar=None,
    ) -> None:
        super().__init__()
        self.button = _PaintedCloseButton(self)
        self._vertical_offset = int(vertical_offset)
        self._design_size = max(1, int(design_size))
        self.bar = bar
        offset = scaled_px(self._vertical_offset)
        size = scaled_px(self._design_size)
        self._rect = QRect(0, 0, size, size + offset * 2)
        self._visible = True

    def scaled_offset(self) -> int:
        return scaled_px(self._vertical_offset)

    def glyph_rect(self) -> QRect:
        """The hit/paint rect of the ``×`` itself (below the slot's top pad)."""
        rect = QRect(self._rect)
        offset = self.scaled_offset()
        return QRect(
            rect.left(),
            rect.top() + offset * 2,
            rect.width(),
            max(0, rect.height() - offset * 2),
        )

    # -- QWidget-shaped compat surface (bar-local coordinates) ------------

    def set_geometry(self, rect: QRect) -> None:
        self._rect = QRect(rect)

    def geometry(self) -> QRect:
        return QRect(self._rect)

    def rect(self) -> QRect:
        return QRect(self._rect)

    def x(self) -> int:
        return self._rect.x()

    def y(self) -> int:
        return self._rect.y()

    def width(self) -> int:
        return self._rect.width()

    def height(self) -> int:
        return self._rect.height()

    def isVisible(self) -> bool:  # noqa: N802 - Qt spelling
        return self._visible and not self._rect.isEmpty()

    def isHidden(self) -> bool:  # noqa: N802 - Qt spelling
        return not self._visible

    def setVisible(self, visible: bool) -> None:  # noqa: N802 - Qt spelling
        self._visible = bool(visible)

    def show(self) -> None:  # noqa: N802 - Qt spelling
        self._visible = True

    def hide(self) -> None:  # noqa: N802 - Qt spelling
        self._visible = False

    def resync(self) -> None:
        """Geometry is derived from design px by the bar on every metrics pass.

        Nothing is cached here — that is the fix for the stale-scaled close
        slot class of bugs (the slot can never disagree with the design size).
        """

    def testAttribute(self, attribute) -> bool:  # noqa: N802 - Qt spelling
        return attribute in (
            Qt.WidgetAttribute.WA_TranslucentBackground,
            Qt.WidgetAttribute.WA_NoSystemBackground,
        )

    def autoFillBackground(self) -> bool:  # noqa: N802 - Qt spelling
        return False

    def update(self) -> None:  # noqa: N802 - Qt spelling
        if self.bar is not None:
            self.bar.update()


class _CloseButtonSlot(QWidget):
    """Real child-widget close slot for the compatibility path.

    Kept for hosts that install their own close widget through
    ``setTabButton`` (or construct one directly). The strip's own close
    affordance uses ``_PaintedCloseSlot`` instead.
    """

    def __init__(
        self,
        button: QWidget,
        *,
        vertical_offset: int = 1,
        design_size: int = 28,
        parent=None,
    ):
        super().__init__(parent)
        self.button = button
        self._vertical_offset = int(vertical_offset)
        self._design_size = max(1, int(design_size))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        button.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        button.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        button.setAutoFillBackground(False)
        self.setMouseTracking(True)
        button.setMouseTracking(True)
        button.setParent(self)
        button.installEventFilter(self)
        self.resync()

    def resync(self) -> None:
        """Re-fit the slot to the close button's scaled size.

        Sizes come from the DESIGN size, not ``button.width()``: the bar's
        metrics handler runs before the buttons', so reading the button would
        see the previous factor's size.
        """
        offset = scaled_px(self._vertical_offset)
        size = scaled_px(self._design_size)
        self.setFixedSize(size, size + offset * 2)
        self.button.move(0, max(0, offset * 2))

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)

    def eventFilter(self, watched, event):  # noqa: N802
        if watched is self.button and event.type() in (
            QEvent.Type.Enter,
            QEvent.Type.MouseMove,
            QEvent.Type.Leave,
        ):
            tab_bar = self.parentWidget()
            if hasattr(tab_bar, "set_hover_from_global"):
                if event.type() == QEvent.Type.Leave:
                    global_pos = QCursor.pos()
                elif hasattr(event, "globalPosition"):
                    global_pos = event.globalPosition().toPoint()
                else:
                    global_pos = self.button.mapToGlobal(event.pos())
                tab_bar.set_hover_from_global(global_pos)
                if event.type() in (QEvent.Type.Enter, QEvent.Type.MouseMove):
                    self._force_button_hover_region(global_pos)
        return super().eventFilter(watched, event)

    def enterEvent(self, event):  # noqa: N802
        self._sync_parent_hover("slot-enter")
        super().enterEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        self._sync_parent_hover("slot-move")
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self._sync_parent_hover("slot-leave")
        super().leaveEvent(event)

    def _sync_parent_hover(self, reason: str) -> None:
        tab_bar = self.parentWidget()
        set_hover = getattr(tab_bar, "set_hover_from_global", None)
        if not callable(set_hover):
            return
        set_hover(QCursor.pos())

    def _force_button_hover_region(self, global_pos) -> None:
        update_hover_region = getattr(self.button, "_update_hover_region", None)
        if update_hover_region is None:
            return
        local_pos = self.button.mapFromGlobal(global_pos)
        if not self.button.rect().contains(local_pos):
            return
        update_hover_region(QPointF(local_pos))
