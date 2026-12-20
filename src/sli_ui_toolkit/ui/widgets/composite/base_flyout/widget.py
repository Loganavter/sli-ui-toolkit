"""BaseFlyout — the in-window flyout shell (thin facade).

The class keeps only construction, Qt-required event names, and the
inspection spec; the concerns live in sibling mixin modules (buttons/
style_api.py + events.py is the same pattern):

- ``style.py``      — ``_FlyoutStyleApi``      panel fill / border / shadow + paint
- ``builder.py``    — ``_FlyoutBuilderApi``    add_section / add_row / add_radio_row
- ``animation.py``  — ``_FlyoutFadeMixin``     snapshot fade pipeline + hide fade
- ``placement.py``  — ``_FlyoutPlacementApi``  show_aligned / reposition
- ``lifecycle.py``  — ``_FlyoutLifecycleApi``  hide / show / raise_ / focus restore
- ``contract.py``   — ``_FlyoutManagerApi``    hit-testing surface for FlyoutManager
- ``geometry.py``   — pure placement math (no widget state)
"""

from __future__ import annotations

import logging

from typing import ClassVar

import shiboken6

from PySide6.QtCore import (
    QEvent,
    QParallelAnimationGroup,
    QPropertyAnimation,
    QRectF,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QBrush, QColor, QPixmap
from PySide6.QtWidgets import QApplication, QRhiWidget, QWidget

logger = logging.getLogger(__name__)

from sli_ui_toolkit.managers import FlyoutManager
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.in_window_surface import (
    attach_in_window_widget,
    create_shadow_surface,
)
from sli_ui_toolkit.ui.inspector.spec import InspectSpec, SpecField
from sli_ui_toolkit.ui.managers.nav_rows import accepts_keyboard_focus, group_visual_rows
from sli_ui_toolkit.ui.widgets.composite.gpu_fill.widget import FlyoutGpuFillWidget
from sli_ui_toolkit.ui.widgets.helpers.paint_contract import crisp_stroke_rect
from sli_ui_toolkit.ui.widgets.helpers.rounded_clip import RoundedClipEffect

from .animation import FlyoutFadeController
from .builder import _FlyoutBuilderApi
from .contract import _FlyoutManagerApi
from .debug import _flyout_debug
from .lifecycle import _FlyoutLifecycleApi
from .placement import _FlyoutPlacementApi
from .style import _FlyoutStyleApi


class BaseFlyout(
    _FlyoutStyleApi,
    _FlyoutBuilderApi,
    _FlyoutPlacementApi,
    _FlyoutLifecycleApi,
    _FlyoutManagerApi,
    QWidget,
):
    """In-window flyout shell. Mixins precede ``QWidget`` so their overrides
    (``show``/``hide``/``raise_``/``paintEvent``) win the MRO; ``super()``
    inside them still resolves to QWidget's own methods."""

    # Inspector metadata assigned at module bottom.
    inspect_spec: ClassVar[InspectSpec]
    widget_descriptor: ClassVar[WidgetDescriptor]

    #: Emitted once the flyout is fully hidden — after a fade-out completes
    #: (or immediately for an instant hide). The FlyoutManager listens to it
    #: to replay a show that was deferred while this flyout was still closing.
    hidden = Signal()

    #: Opt-in sequencing: when True and another flyout is still fading out,
    #: ``FlyoutManager.request_show`` defers this flyout's show (``show_aligned``
    #: bails) and replays it once the closing flyout emits ``hidden`` — one
    #: flyout cycle closes before the next opens. Off by default so transient
    #: popups (context menus) keep replacing each other instantly.
    wait_for_close_before_show: ClassVar[bool] = False

    SHADOW_RADIUS = 8
    CONTENT_RADIUS = 8

    def __init__(
        self,
        parent=None,
        *,
        attach_overlay: bool = True,
        pinned: bool = False,
        gpu_fill: bool = False,
        gpu_fill_api: "QRhiWidget.Api | None" = None,
    ):
        if parent is None:
            raise ValueError("BaseFlyout requires an in-window parent widget")
        super().__init__(parent)

        # Pinned flyouts (persistent HUDs, e.g. a zoom-percent or info chip
        # anchored to a canvas) opt out of FlyoutManager's passive-dismiss
        # paths: outside click, outside wheel, app/window deactivate, and
        # anchor move/resize no longer hide them (see FlyoutManager._dismiss_passive
        # / _close_flyouts_with_moved_anchors). An explicit close_all() still
        # closes them. On anchor move/resize the manager itself calls
        # reposition() (FlyoutManager._close_flyouts_with_moved_anchors), so a
        # host handler is optional: calling it from a host's own resize/move
        # path is a harmless extra no-op call.
        self.pinned = pinned

        # Fade-in/fade-out state. Must exist before attach_in_window_widget()
        # below: the overlay attach can call self.hide() during __init__ (host
        # overlays re-parent and hide the widget), and hide() reads these.
        self._show_animation: (
            QParallelAnimationGroup | QPropertyAnimation | QVariantAnimation | None
        ) = None
        self._hide_animation = None
        # Current fade opacity (1.0 = fully opaque). Fade is implemented
        # without a QGraphicsEffect: a one-shot snapshot of the flyout is
        # captured outside paintEvent (see _capture_fade_cache) and paintEvent
        # composites it with this opacity. A graphics effect on the shell would
        # conflict with the container's RoundedClipEffect (nested effects) and
        # with this widget's own QPainter(self) paintEvent, which shows up as
        # "A paint device can only be painted by one painter at a time" /
        # "Unbalanced save/restore" warnings on real composited windows.
        # In-window flyouts are plain child widgets (not toplevels), so
        # windowOpacity() would not work either.
        # All fade state (snapshot cache, opacity, hide-fade animation,
        # flags) lives in the controller; the widget only references it.
        self._fade = FlyoutFadeController()

        self.setWindowFlags(Qt.WindowType.Widget)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # Non-window child widgets are visible by default in Qt as soon as
        # their ancestor window is shown. Flyouts must stay hidden until an
        # explicit show()/show_aligned() call, otherwise every flyout ever
        # constructed (e.g. via eager tab creation at startup) flashes on
        # screen the moment the main window becomes visible. Use the base
        # QWidget.hide() here (not self.hide()) to avoid the overridden
        # hide()'s activateWindow()/setFocus() side effects during __init__.
        QWidget.hide(self)
        self.overlay_layer = (
            attach_in_window_widget(self, parent) if attach_overlay else None
        )
        self._anchor_widget: QWidget | None = None

        self._main_layout, self.container, self.content_layout = create_shadow_surface(
            self,
            shadow_radius=self.SHADOW_RADIUS,
            container_object_name="FlyoutContainer",
        )
        # Background + border are painted on the flyout shell; children are clipped
        # to the same corner radius so row hovers/ripples do not bleed past corners.
        self.container.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self._container_clip = RoundedClipEffect(self.content_radius_px(), self.container)
        self.container.setGraphicsEffect(self._container_clip)

        # Host-overridable surface style (background/border/shadow) — see
        # set_background_brush / set_border_color / set_shadow_color below.
        # None means "use the theme token", matching Button's
        # override_bg/border_color/hover_color convention in style_api.py.
        self._background_brush: QBrush | None = None
        self._border_color_override: QColor | None = None
        self._shadow_color: QColor | None = None

        # Opt-in second rendering path for the panel fill: a QRhiWidget child
        # sitting behind content_layout's widgets, painting via a GPU shader
        # instead of paintEvent's QBrush fill. Off by default -- the QPainter
        # path above stays the only path unless a caller asks for gpu_fill.
        # Currently solid-color only (see gpu_fill/widget.py); a brush that
        # isn't a flat QColor falls back to the QPainter fill even with
        # gpu_fill=True. The GPU pass is an opaque plate: a QRhiWidget is
        # blitted over the siblings under it, so a translucent solid colour
        # still paints opaque there.
        self._gpu_fill: FlyoutGpuFillWidget | None = None
        if gpu_fill:
            self._gpu_fill = FlyoutGpuFillWidget(self.container, api=gpu_fill_api)
            self._gpu_fill.lower()
            self._gpu_fill.setGeometry(self.container.rect())
            # Starts hidden: only a *solid-color* set_background_brush() call
            # turns it on (see there). Until then the theme-token default /
            # a gradient / texture brush still goes through paintEvent's
            # QPainter fill below, same as gpu_fill=False.
            self._gpu_fill.setVisible(False)
            self.container.installEventFilter(self)

        self.theme_manager = ThemeManager.get_instance()
        self.theme_manager.theme_changed.connect(self._apply_base_style)
        self._apply_base_style()

        self.flyout_manager = FlyoutManager.get_instance()
        if attach_overlay:
            self.flyout_manager.register_flyout(self)
            self.destroyed.connect(lambda: self.flyout_manager.unregister_flyout(self))

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._focus_guard_installed = False
        # Фокус-кольцо — библиотечный токен + масштаб (как у Button FocusLayer)
        from sli_ui_toolkit.ui.managers.ui_metrics import (
            AXIS_SCALE,
            connect_ui_metrics,
        )
        from sli_ui_toolkit.ui.managers.ui_scale import scaled_px as _sp

        self._focus_ring_base_width = 2
        self._focus_ring_width = _sp(2)
        self._focus_ring_color = None  # lazy resolve via ThemeManager
        self._keyboard_focus = False
        self._last_focus_reason: Qt.FocusReason | None = None
        connect_ui_metrics(
            self, self._on_scale_for_focus_ring, axes=frozenset({AXIS_SCALE})
        )

    def content_radius_px(self) -> int:
        """Resolved corner radius in rendered px (design px unless a subclass
        already resolved it through ``scaled_px``, as the combo card does)."""
        from sli_ui_toolkit.ui.widgets.helpers.paint_contract import scaled_radius

        if getattr(self, "_content_radius_resolved", False):
            return max(0, int(self.CONTENT_RADIUS))
        return scaled_radius(self.CONTENT_RADIUS)

    def _on_scale_for_focus_ring(self, *_args: object) -> None:
        from sli_ui_toolkit.ui.managers.ui_scale import scaled_px as _sp

        base = getattr(self, "_focus_ring_base_width", 2)
        self._focus_ring_width = _sp(int(base))
        clip = getattr(self, "_container_clip", None)
        if clip is not None:
            clip.set_radius(self.content_radius_px())
        self.update()

    def set_focus_ring_width(self, width: int) -> None:
        """Задать толщину кольца фокуса (дизайн-px, масштабируется UiScale)."""
        self._focus_ring_base_width = int(width)
        from sli_ui_toolkit.ui.managers.ui_scale import scaled_px as _sp

        self._focus_ring_width = _sp(int(width))
        self.update()

    def set_focus_ring_color(self, color) -> None:
        self._focus_ring_color = color
        self.update()

    def drop_focus_ring(self) -> None:
        """Clear this flyout's own focus ring without moving focus.

        The hide fade hands keyboard focus to the flyout itself so Qt cannot
        fall back to the window's first tab-order widget while the children are
        hidden (see ``animation.sync_container_visibility``). The flyout is a
        bare container, not a control the user focused — the ring belongs on the
        row they were on (or, after the fade, on the restored anchor) — so it
        must not paint the whole panel in a ring while it closes (reported
        2026-10-18: the panel ring appeared in parallel with the selected cell).
        """
        self._keyboard_focus = False
        self._last_focus_reason = Qt.FocusReason.MouseFocusReason
        self.update()

    def focusInEvent(self, event) -> None:  # noqa: N802
        # Ring modality resolved centrally via NavigationManager (4.2.4):
        # input device is the source of truth, reason is only a hint.
        reason = event.reason() if hasattr(event, "reason") else Qt.FocusReason.OtherFocusReason
        try:
            from sli_ui_toolkit.ui.managers.navigation_manager import (
                resolve_keyboard_focus,
            )

            is_kbd = resolve_keyboard_focus(reason)
        except Exception:
            # degraded, no manager
            is_kbd = reason not in (
                Qt.FocusReason.MouseFocusReason,
                Qt.FocusReason.MenuBarFocusReason,
                Qt.FocusReason.PopupFocusReason,
            )
        self._keyboard_focus = bool(is_kbd)
        self._last_focus_reason = reason
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event) -> None:  # noqa: N802
        self._keyboard_focus = False
        super().focusOutEvent(event)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if getattr(self, "_keyboard_focus", False) and self.hasFocus():
            from PySide6.QtGui import QColor, QPen, QPainter

            _override = getattr(self, "_focus_ring_color", None)
            if _override is not None:
                try:
                    c = QColor(_override) if not isinstance(_override, QColor) else QColor(_override)
                    if not c.isValid():
                        raise ValueError("invalid override color")
                except Exception:
                    logger.warning("BaseFlyout: invalid focus ring override color", exc_info=True)
                    tm = ThemeManager.get_instance()
                    accent = tm.try_get_color("accent")
                    c = QColor(accent) if accent is not None and accent.isValid() else QColor(tm.get_color("accent"))
            else:
                # Сверь с Button FocusLayer — accent с alpha 220
                tm = ThemeManager.get_instance()
                accent = tm.try_get_color("accent")
                if accent is not None and accent.isValid():
                    c = QColor(accent)
                else:
                    c = QColor(tm.get_color("accent"))
                try:
                    c.setAlpha(220)
                except Exception:
                    pass
            from sli_ui_toolkit.ui.managers.ui_scale import UiScale as _US

            factor = _US.get_instance().factor()
            thickness = max(1.0, 2.0 * factor)
            # Пользовательский width переопределяет factor-масштаб, если задан
            if getattr(self, "_focus_ring_base_width", 2) != 2:
                w: float = int(getattr(self, "_focus_ring_width", 2))
                thickness = float(w)
            w = thickness
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(c, w))
            p.setBrush(Qt.BrushStyle.NoBrush)
            # Кольцо по капсуле (container), а не по тени — для value-флайоута хоста 46x47 это пилюля
            radius = self.content_radius_px()
            try:
                geom = self.container.geometry()
                p.drawRoundedRect(crisp_stroke_rect(QRectF(geom), w), radius, radius)
            except Exception:
                p.drawRoundedRect(
                    crisp_stroke_rect(QRectF(self.rect()), w), radius, radius
                )
            p.end()

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.hide()
            event.accept()
            return
        if key in (
            Qt.Key.Key_Up, Qt.Key.Key_Down,
            Qt.Key.Key_Left, Qt.Key.Key_Right,
        ):
            if self._navigate_focusable(key):
                event.accept()
                return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            focused = QApplication.focusWidget()
            if focused is not None and focused is not self:
                from PySide6.QtWidgets import QAbstractButton

                from sli_ui_toolkit.ui.widgets.buttons.button import Button
                # Flyout rows (e.g. CsdMenuRow) are the toolkit's own Button,
                # not a Qt button subclass, but it exposes a click()-parity method.
                if isinstance(focused, (QAbstractButton, Button)):
                    focused.click()
                    event.accept()
                    return
        super().keyPressEvent(event)

    def _navigable_rows(self) -> list[list[QWidget]]:
        """StrongFocus children grouped into VISUAL rows, x-sorted inside a row.

        The old traversal sorted every focusable descendant by its centre **x
        only** (``widget.py:356-366``), which is not a reading order: in a flyout
        whose full-width rows have a right-aligned control (a `Switch`, a color
        chip, a toggle pair) the right-hand controls sorted together and the
        sequence jumped backwards/forwards — measured live 2026-10-19 in the
        label-text flyout, Down went 'Opacity → Draw background'(a right-aligned
        switch) ' → Text color'(up the panel) and the two side-by-side radio
        buttons of 'Position' were chained as vertical steps, so Up from the
        right one walked left.

        Grouping is by the global centre **y** (tolerance = half the median
        child height, so a row's taller control does not split it), then x
        inside the row; rows are ordered by y. The banding itself lives in
        :func:`sli_ui_toolkit.ui.managers.nav_rows.group_visual_rows` so the
        flyout and the ``NavigationSection`` path that drives toolbars and
        dialogs group rows the same way.
        """
        # ONE rule for "navigable" (the same predicate the sections, the realign and the flyout leaf filters use):
        # `StrongFocus` and `WheelFocus` both carry `TabFocus`, `ClickFocus`/`NoFocus` do not. The old
        # `== StrongFocus` here made a TabFocus-only control invisible to a flyout's OWN arrow walk even after the
        # shared filters learned about it (recon 2026-12-04).
        children = [c for c in self.findChildren(QWidget) if accepts_keyboard_focus(c) and c.isVisible()]
        return group_visual_rows(children)

    def _navigate_focusable(self, key: int) -> bool:
        """Move focus to the next/previous StrongFocus child.

        Vertical keys step between VISUAL ROWS (see ``_navigable_rows``), picking
        the child nearest the current column; horizontal keys step inside the
        current row and only fall back to the flat order at the row's edge.
        Returns ``True`` if focus was moved, ``False`` to yield.
        """
        rows = self._navigable_rows()
        children = [child for row in rows for child in row]
        if not children:
            return False
        focused = QApplication.focusWidget()
        idx = next((i for i, c in enumerate(children) if c is focused), None)
        row_index = next((i for i, row in enumerate(rows) if focused in row), None)
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            # Up/Down normally wrap within this flyout's own children (see
            # the fallback below) -- fine for a flyout that's just a
            # self-contained popover. But a flyout linked below a specific
            # widget (NavigationManager.link_below, e.g.
            # ToolbarRowsSection entering it via extension_below) reads as
            # a *continuation* of that widget rather than an isolated
            # overlay -- Up at this flyout's first control (or Down at its
            # last) should step back out to the linked owner instead of
            # wrapping around its own content. Only flyouts that opted
            # into a link have an owner here, so unlinked flyouts keep
            # wrapping exactly as before.
            # For PanelVisibility (toggle, single horizontal row) Up from *any*
            # button should return to anchor (otherwise only leftmost can leave,
            # bug seen as "only rightmost index can leave").
            # _nav_exit="down"/"up"/"any"/True — декларативный выход из любого места,
            # а не только с края (напр. MagnifierColorOptions side="above" → Down из любого).
            nav_exit = getattr(self, "_nav_exit", None) or getattr(self, "_nav_exit_any", None)
            if nav_exit:
                want_up = nav_exit in (True, "any", "both", "up", "up_any", "any_up")
                want_down = nav_exit in (True, "any", "both", "down", "down_any", "any_down")
                if (want_up and key == Qt.Key.Key_Up) or (want_down and key == Qt.Key.Key_Down):
                    from sli_ui_toolkit.managers import NavigationManager

                    owner = NavigationManager.get_instance().extension_owner(self)
                    if owner is not None:
                        owner.setFocus(Qt.FocusReason.OtherFocusReason)
                        return True
            is_toggle = getattr(self, "flyout_group", None) == "toggle"
            if is_toggle and key == Qt.Key.Key_Up:
                from sli_ui_toolkit.managers import NavigationManager

                owner = NavigationManager.get_instance().extension_owner(self)
                if owner is not None:
                    owner.setFocus(Qt.FocusReason.OtherFocusReason)
                    return True
            at_top = idx is not None and idx == 0
            at_bottom = idx is not None and idx == len(children) - 1
            if (key == Qt.Key.Key_Up and at_top) or (key == Qt.Key.Key_Down and at_bottom):
                # For toggle, Up already handled above; Down at last still needs owner return
                if is_toggle and key == Qt.Key.Key_Up:
                    return True  # already handled
                from sli_ui_toolkit.managers import NavigationManager

                owner = NavigationManager.get_instance().extension_owner(self)
                if owner is not None:
                    owner.setFocus(Qt.FocusReason.OtherFocusReason)
                    return True
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            row_step = -1 if key == Qt.Key.Key_Up else 1
            if row_index is None:
                target = children[0] if key == Qt.Key.Key_Down else children[-1]
            else:
                nxt = row_index + row_step
                target = self._nearest_in_row(
                    rows[nxt] if 0 <= nxt < len(rows) else rows[-1] if key == Qt.Key.Key_Up else rows[0],
                    focused,
                )
            target.setFocus(Qt.FocusReason.OtherFocusReason)
            return True
        if row_index is not None and focused in rows[row_index]:
            # Horizontal keys move INSIDE the row a focused control belongs to
            # (a side-by-side pair, an indexed toggle); only at the row's edge
            # do they fall back to the flat order below.
            row = rows[row_index]
            pos = row.index(focused)
            nxt = pos + (1 if key == Qt.Key.Key_Right else -1)
            if 0 <= nxt < len(row):
                row[nxt].setFocus(Qt.FocusReason.OtherFocusReason)
                return True
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Right):
            target = children[(idx + 1) % len(children)] if idx is not None else children[0]
        else:
            target = children[(idx - 1) % len(children)] if idx is not None else children[-1]
        target.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    @staticmethod
    def _nearest_in_row(row: list[QWidget], focused: QWidget | None) -> QWidget:
        """The child of *row* closest to *focused*'s column (row[0] without one)."""
        if focused is None or not isinstance(focused, QWidget):
            return row[0]
        axis = focused.mapToGlobal(focused.rect().center()).x()
        return min(row, key=lambda w: abs(w.mapToGlobal(w.rect().center()).x() - axis))

    def eventFilter(self, obj, event):  # noqa: N802 — Qt API
        if (
            self._gpu_fill is not None
            and obj is self.container
            and event.type() == QEvent.Type.Resize
        ):
            self._gpu_fill.setGeometry(self.container.rect())
        # Focus guard: while a flyout child holds focus, prevent Qt's
        # focus chain from redirecting it to a widget outside the flyout
        # (e.g. CsdMenuTrigger getting TabFocusReason after the flyout
        # opens).  Redirect back to the target child.
        # While a hide-fade is in progress the guard must not fight focus
        # moving to a newly opened dialog (File → Settings) — otherwise
        # every FocusIn(MainWindow/SettingsDialog) during the ~fade ms is
        # bounced back to CsdMenuRow, creating a focusChanged flood and
        # transient re-probes (see Improve-ImgSLI transient_ui_manager).
        if (
            getattr(self, "_focus_guard_installed", False)
            and not getattr(getattr(self, "_fade", None), "hide_fade_in_progress", False)
            and event.type() == QEvent.Type.FocusIn
            and obj is not self
            and isinstance(obj, QWidget)
            and not self.isAncestorOf(obj)
            and hasattr(self, "_grab_focus_target")
            and self._grab_focus_target is not None
        ):
            target = self._grab_focus_target
            if shiboken6.isValid(target):
                # NEVER REDIRECT INTO A FLYOUT THAT IS GONE, OR INTO A TARGET THAT CANNOT TAKE FOCUS. `setFocus` on a
                # hidden or disabled widget does nothing, Qt then delivers FocusIn to the next candidate, the guard
                # fires again - a redirect loop that reaches Python's recursion limit and surfaces as
                # `SystemError: <ComboBox._on_app_focus_changed> returned a result with an exception set` inside the
                # next event filter (measured 2026-12-07, while an in-window context menu closed). The guard also must
                # not re-enter itself: the redirect below moves focus, and that FocusIn lands right back here.
                if getattr(self, "_focus_redirecting", False) or not self.isVisible() \
                        or not target.isVisible() or not target.isEnabled():
                    if not self.isVisible():
                        self._grab_focus_target = None
                    return super().eventFilter(obj, event)
                self._focus_redirecting = True
                try:
                    # A diagnostic must never raise, and this one ran on a stack that was already ~1000 frames deep:
                    # `traceback.format_stack()` imports through `linecache` and the RecursionError escaped through it
                    # (measured 2026-12-07).
                    try:
                        import traceback

                        _caller = "".join(traceback.format_stack()[-5:-3])
                    except Exception:
                        _caller = ""
                    _flyout_debug(
                        "[flyout-nav] focus guard: redirecting FocusIn(%s id=%s objName=%s) back to %s id=%s (flyout id=%s hide_fade=%s) caller=%s",
                        type(obj).__name__,
                        id(obj),
                        obj.objectName(),
                        type(target).__name__,
                        id(target),
                        id(self),
                        getattr(getattr(self, "_fade", None), "hide_fade_in_progress", False),
                        _caller.strip(),
                    )
                    target.setFocus(
                        self._grab_focus_reason
                    )
                finally:
                    self._focus_redirecting = False
                return True  # consume the event
        return super().eventFilter(obj, event)

    def add_widget(self, widget):
        self.content_layout.addWidget(widget)

    def _fade_opacity_proxy(self) -> float:
        return self._fade.opacity


BaseFlyout.inspect_spec = InspectSpec(
    family="BaseFlyout",
    state=(
        SpecField("pinned", "pinned"),
        SpecField("flyout_group", "flyout_group"),
        SpecField("anchor", "_anchor_widget", private=True),
        SpecField("fade_opacity", "_fade_opacity_proxy", private=True),
        SpecField("visible", "isVisible"),
    ),
    token_family=("surface.background", "flyout.border", "shadow.color", "separator.color"),
    docs='docs/user/FLYOUT_SYSTEM.md',
)

from sli_ui_toolkit.ui.widget_descriptor import InspectSection, WidgetDescriptor

BaseFlyout.widget_descriptor = WidgetDescriptor(
    family=BaseFlyout.inspect_spec.family,
    inspect=InspectSection(
        config=getattr(BaseFlyout.inspect_spec, 'config', ()),
        state=BaseFlyout.inspect_spec.state,
        token_family=getattr(BaseFlyout.inspect_spec, 'token_family', ()),
        regions=getattr(BaseFlyout.inspect_spec, 'regions', False),
        layers=getattr(BaseFlyout.inspect_spec, 'layers', False),
        docs=getattr(BaseFlyout.inspect_spec, 'docs', ''),
        preview_seed=getattr(BaseFlyout.inspect_spec, 'preview_seed', None),
        apply_config_refresh=getattr(BaseFlyout.inspect_spec, 'apply_config_refresh', None),
    ),
)