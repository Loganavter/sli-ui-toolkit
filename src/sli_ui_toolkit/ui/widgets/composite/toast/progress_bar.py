"""Toast family - progress bar, notification, and the stacking manager.

Folder split (the buttons/ folder is the model): one module per widget
class - ``progress_bar.py`` (painted track), ``notification.py``
(message/actions/progress layout + geometry), ``manager.py`` (id
registry, anchoring, stacking).
"""

from __future__ import annotations
from sli_ui_toolkit.ui.managers.ui_metrics import connect_weak_slot

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    TokenOverrideMixin,
    resolve_optional_token,
    resolve_token,
)


class ToastProgressBar(QWidget, TokenOverrideMixin):
    """Painted toast progress track — accent fill, rounded ends, track background.

    Painted by the toolkit because Qt stylesheets cannot reliably round the
    chunk or paint a distinct unfilled track across platforms.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        height: int = 6,
        track_token: str = "toast.progress.background",
        fill_token: str = "toast.progress.fill",
    ) -> None:
        """`track_token`/`fill_token` let a host point the bar at ITS OWN tokens.

        A toast bar and a page's render progress are the same shape but not the same plate: a host migrating off a
        stylesheet had its trough on `progress.track.background`, and inheriting the toast's translucent token would have
        changed the colour of a control that had not changed at all (measured: a #343b47 trough vs a #24000000 wash).
        """
        self._track_token = str(track_token)
        self._fill_token = str(fill_token)
        super().__init__(parent)
        self.setObjectName("ToastProgressBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedHeight(max(2, int(height)))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._minimum = 0
        self._maximum = 100
        self._value = 0
        self._theme = ThemeManager.get_instance()
        connect_weak_slot(self._theme.theme_changed, self, "update")

    def setRange(self, minimum: int, maximum: int) -> None:
        self._minimum = int(minimum)
        self._maximum = max(int(minimum) + 1, int(maximum))
        self.setValue(self._value)

    def setValue(self, value: int) -> None:
        clamped = max(self._minimum, min(self._maximum, int(value)))
        if clamped == self._value:
            return
        self._value = clamped
        self.update()

    def value(self) -> int:
        return self._value

    def minimum(self) -> int:
        return self._minimum

    def maximum(self) -> int:
        return self._maximum

    def _track_color(self) -> QColor:
        color = resolve_optional_token(self, self._track_token)
        if color is not None and color.isValid():
            return QColor(color)
        # Fallback when host palette omits the token.
        base = QColor(resolve_token(self, "toast.text"))
        base.setAlpha(36 if not self._theme.is_dark() else 64)
        return base

    def _fill_color(self) -> QColor:
        color = resolve_optional_token(self, self._fill_token)
        if color is not None and color.isValid():
            return QColor(color)
        accent = resolve_optional_token(self, "accent")
        if accent is not None and accent.isValid():
            return QColor(accent)
        return QColor("#0078D4")

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = rect.height() * 0.5

        painter.setBrush(QBrush(self._track_color()))
        painter.drawRoundedRect(rect, radius, radius)

        span = max(1, self._maximum - self._minimum)
        fraction = (self._value - self._minimum) / float(span)
        if fraction > 0.0:
            fill_width = max(radius * 2.0, rect.width() * min(1.0, fraction))
            fill_width = min(fill_width, rect.width())
            fill_rect = QRectF(rect.x(), rect.y(), fill_width, rect.height())
            painter.setBrush(QBrush(self._fill_color()))
            painter.drawRoundedRect(fill_rect, radius, radius)

        painter.end()
