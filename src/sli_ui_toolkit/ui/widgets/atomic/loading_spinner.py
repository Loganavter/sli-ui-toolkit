from sli_ui_toolkit.ui.inspector.spec import InspectSpec, SpecField  # noqa: E402
from typing import TYPE_CHECKING, ClassVar

from PySide6.QtCore import QPointF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QConicalGradient, QPainter, QPainterPath
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    TokenOverrideMixin,
    resolve_token,
)

if TYPE_CHECKING:
    from sli_ui_toolkit.ui.widget_descriptor import WidgetDescriptor

class LoadingSpinner(QWidget, TokenOverrideMixin):
    inspect_spec: ClassVar[InspectSpec]
    widget_descriptor: ClassVar["WidgetDescriptor"]

    #: Design-px diameter at ``UiScale`` factor 1.0 (see DESIGN_LANGUAGE.md).
    SIZE_PX = 40

    def __init__(self, parent=None):
        super().__init__(parent)
        self.theme_manager = ThemeManager.get_instance()
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        #: Hide/self-stop handshake: hiding a spinning widget parks the
        #: resume request here; an explicit ``stop()`` while hidden clears
        #: it so a later ``show()`` does not restart a cancelled spinner.
        self._resume_on_show = False
        self._apply_scale_size()
        try:
            # The fixed square is design px → the scale axis only.
            connect_ui_metrics(
                self, self._on_scale_changed, axes=frozenset({AXIS_SCALE})
            )
        except Exception:
            pass

    def start(self):
        if not self._timer.isActive():
            self._timer.start(15)
        self._resume_on_show = False

    def stop(self):
        if self._timer.isActive():
            self._timer.stop()
        self._resume_on_show = False

    def is_spinning(self) -> bool:
        return self._timer.isActive()

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt API
        # A hidden spinner cannot paint: park the timer instead of burning
        # 60 fps of backing-store updates nobody sees (offscreen hosts,
        # tab switches, collapsed panes). The resume request restores the
        # pre-hide state on show; explicit stop()/start() overrides it.
        if self._timer.isActive():
            self._resume_on_show = True
            self._timer.stop()
        super().hideEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().showEvent(event)
        if self._resume_on_show:
            self._resume_on_show = False
            self.start()

    def sizeHint(self):  # noqa: N802 - Qt API
        side = scaled_px(self.SIZE_PX)
        return QSize(side, side)

    def _apply_scale_size(self) -> None:
        side = scaled_px(self.SIZE_PX)
        self.setFixedSize(side, side)

    def _on_scale_changed(self, *_args: object) -> None:
        self._apply_scale_size()
        self.updateGeometry()
        self.update()

    def _tick(self):
        self._angle = (self._angle + 6) % 360
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        center = QPointF(self.rect().center())
        radius = min(self.width(), self.height()) / 2.0

        gradient = QConicalGradient(center, float(-self._angle))

        accent_color = resolve_token(self, "accent")
        transparent_color = QColor(accent_color)
        transparent_color.setAlpha(0)

        gradient.setColorAt(0.0, accent_color)
        gradient.setColorAt(0.1, accent_color)
        gradient.setColorAt(0.8, transparent_color)
        gradient.setColorAt(1.0, transparent_color)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)

        path = QPainterPath()
        outer_radius = radius - 2
        inner_radius = radius - 8
        path.addEllipse(center, outer_radius, outer_radius)
        path.addEllipse(center, inner_radius, inner_radius)
        path.setFillRule(Qt.FillRule.OddEvenFill)

        painter.drawPath(path)

LoadingSpinner.inspect_spec = InspectSpec(
    family="LoadingSpinner",
    state=(
        SpecField("spinning", "is_spinning"),
        SpecField("angle", "_angle", private=True),
    ),
    token_family=("accent",),
    docs='docs/user/INPUTS_API.md',
)

from sli_ui_toolkit.ui.widget_descriptor import InspectSection, WidgetDescriptor
LoadingSpinner.widget_descriptor = WidgetDescriptor(
    family=LoadingSpinner.inspect_spec.family,
    inspect=InspectSection(
        config=getattr(LoadingSpinner.inspect_spec, 'config', ()),
        state=LoadingSpinner.inspect_spec.state,
        token_family=getattr(LoadingSpinner.inspect_spec, 'token_family', ()),
        regions=getattr(LoadingSpinner.inspect_spec, 'regions', False),
        layers=getattr(LoadingSpinner.inspect_spec, 'layers', False),
        docs=getattr(LoadingSpinner.inspect_spec, 'docs', ''),
    ),
)