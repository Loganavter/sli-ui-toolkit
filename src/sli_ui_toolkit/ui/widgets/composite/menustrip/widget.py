"""A title-bar menu strip painted as one bar over the shared ``ContextMenu`` row model.

Hosts that want File/Help-style title-bar menus had to build the trigger row
themselves and then fill a dropdown with fake rows to get a label, a
right-aligned shortcut and disabled/danger states. This widget is that row:
every trigger is a painted region of the strip and every dropdown is a toolkit
``ContextMenu`` filled with the existing ``ContextMenuEntry`` models, so there
is no second menu model and no host strings.

Since the widget-count wave W7 the strip owns **no** per-menu trigger widget:
one bar with N menus has N painted regions and zero per-menu trigger
children. Hit-testing, hover, the keyboard cursor, activation and menu-open
state all live on the strip itself, so the public ``MenuStripMenu`` model,
signals and methods are unchanged while the structural count drops to zero.

Deliberate non-goals:

- The strip never registers itself with ``NavigationManager`` — a global
  registry entry is the host's decision (``navigation_section()`` hands one
  back, the host registers it).
- No hover-to-open: a menu opens on click, Down or Enter only (native menubar
  parity minus the mode nobody asks for).
- No QSS: trigger plates and labels are painted through ``ThemeManager``
  tokens in the strip's own paint path.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterable, Literal, Sequence

import shiboken6
from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QHelpEvent, QIcon, QPainter
from PySide6.QtWidgets import QToolTip, QWidget

from sli_ui_toolkit.i18n import get_current_language, translator_for
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.navigation_sections import ToolbarRowsSection
from sli_ui_toolkit.ui.managers.ui_font import ui_font
from sli_ui_toolkit.ui.widgets.text.plain import paint_plain_block
from sli_ui_toolkit.ui.managers.ui_metrics import AXIS_FONT, AXIS_SCALE, connect_ui_metrics
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.atomic.focus_ring import paint_focus_ring_rect
from sli_ui_toolkit.ui.widgets.composite.context_menu.menu import ContextMenu
from sli_ui_toolkit.ui.widgets.composite.context_menu.models import (
    ContextMenuAction,
    ContextMenuEntry,
    ContextMenuSection,
)
from sli_ui_toolkit.ui.widgets.helpers import (
    TokenOverrideMixin,
    resolve_token,
)
from sli_ui_toolkit.ui.widgets.helpers.accessibility import (
    install_roving_accessible_description,
    update_roving_accessible_description,
)
from sli_ui_toolkit.ui.widgets.helpers.icon_pixmap import normalized_icon_pixmap
from sli_ui_toolkit.ui.widgets.helpers.paint_device import painter_dpr

__all__ = ["MenuStrip", "MenuStripMenu"]


@dataclass(slots=True)
class MenuStripMenu:
    """One strip trigger plus the entries its dropdown shows.

    ``title`` is a literal label; ``text_key`` (when set) wins over it and is
    re-resolved on every language change, matching the rest of the toolkit's
    declarative-key convention. ``entries`` are the SAME ``ContextMenuEntry``
    models a right-click ``ContextMenu`` takes, so actions, sections,
    separators and submenus work here without translation.
    """

    title: str = ""
    entries: tuple[ContextMenuEntry, ...] = ()
    text_key: str | None = None
    icon: object | None = None
    tooltip: str = ""
    enabled: bool = True
    on_triggered: Callable[[str, object], None] | None = None


@dataclass(slots=True)
class _Trigger:
    """Painted trigger geometry + its spec — deliberately NOT a QWidget.

    A per-menu ``Button`` was the structural cost W7 removes: it made the tab
    strip's row scanner see one focus stop per menu and forced hover/press/ink
    state to be duplicated on each child. Keeping only data here means the
    strip can paint every region in one pass and answer all state itself.
    """

    spec: MenuStripMenu
    text: str = ""
    rect: QRect = field(default_factory=QRect)


def _action_in_entries(entries: Sequence[ContextMenuEntry], action_id: str) -> bool:
    """True when ``action_id`` is reachable in this entry tree.

    Children count: a row inside a submenu is still owned by the menu the
    submenu belongs to, which is what ``reveal`` needs to know.
    """
    for entry in entries:
        if isinstance(entry, ContextMenuAction):
            if entry.action_id == action_id:
                return True
            if entry.children and _action_in_entries(entry.children, action_id):
                return True
        elif isinstance(entry, ContextMenuSection):
            if _action_in_entries(entry.entries, action_id):
                return True
    return False


class MenuStrip(QWidget, TokenOverrideMixin):
    """A painted row of menu triggers, each opening a ``ContextMenu`` below itself.

    Usage::

        strip = MenuStrip(title_bar)
        strip.add_menu("File", file_entries, on_triggered=self._on_file_action)
        strip.add_menu("Help", help_entries)
        strip.actionTriggered.connect(self._dispatch)   # or per-menu callbacks
        title_bar.set_leading(strip)
        navigation_manager.register(window, strip.navigation_section())

    ``MenuStrip`` is host-agnostic: it takes titles and entry models, never an
    application's own strings, and keeps no app-level state. Only one dropdown
    is open at a time; clicking the same trigger again, Esc, or an outside
    click closes it (the last two come from ``ContextMenu``/``FlyoutManager``).
    """

    actionTriggered = Signal(str, object)

    #: Title-bar proportions (design px); a trigger's width follows its text.
    TRIGGER_HEIGHT = 24
    #: Visible gap between the trigger's bottom edge and the dropdown.
    MENU_OFFSET = 2
    #: Horizontal breathing room around a trigger's label (design px).
    TRIGGER_H_PAD = 12
    #: Gap between neighbouring triggers (design px).
    TRIGGER_GAP = 2
    #: Corner radius of a trigger plate and its keyboard ring (design px).
    TRIGGER_RADIUS = 2
    #: Reserved width for a declarative icon, when a menu supplies one.
    TRIGGER_ICON = 22
    #: Gap between a trigger's icon and its label (design px).
    TRIGGER_ICON_GAP = 6

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        surface: Literal["in_window", "popup"] = "in_window",
        trigger_height: int | None = None,
    ) -> None:
        super().__init__(parent)
        if surface not in ("in_window", "popup"):
            raise ValueError(
                f"MenuStrip surface must be 'in_window' or 'popup', got {surface!r}"
            )
        self._surface = surface
        self._trigger_height = (
            int(trigger_height) if trigger_height is not None else self.TRIGGER_HEIGHT
        )
        self._menus: list[MenuStripMenu] = []
        self._triggers: list[_Trigger] = []
        self._open_menu: ContextMenu | None = None
        self._open_index: int | None = None
        self._translator = None

        # The strip is the one keyboard stop and paints its own focus ring;
        # arrow keys move a cursor between trigger regions (never Qt focus).
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAccessibleName("Menu strip")
        install_roving_accessible_description(
            self,
            "Left and Right move between menu triggers, Down or Enter opens the "
            "focused menu, Escape closes it.",
        )
        self._focused_index = -1
        self._hover_index = -1
        self._pressed_index = -1
        self._keyboard_focus = False

        # Trigger labels read the menu family's ink and re-resolve it live: a
        # theme switch repaints this one bar instead of touching N children.
        try:
            ThemeManager.get_instance().theme_changed.connect(self._on_theme_changed)
        except Exception:
            pass  # the manager is a process singleton; a stripped test host may lack it
        try:
            # Label widths and plate metrics are painted from font/scale, so a
            # late font or DPR change must re-flow the regions too.
            connect_ui_metrics(
                self, self._on_scale_changed, axes=frozenset({AXIS_FONT, AXIS_SCALE})
            )
        except Exception:
            pass

    # -------- content --------

    def add_menu(
        self,
        title: str,
        entries: Iterable[ContextMenuEntry],
        *,
        text_key: str | None = None,
        icon: object | None = None,
        tooltip: str = "",
        enabled: bool = True,
        on_triggered: Callable[[str, object], None] | None = None,
    ) -> None:
        """Append one painted trigger + dropdown; titles are host-supplied."""
        spec = MenuStripMenu(
            title=str(title),
            entries=tuple(entries),
            text_key=text_key,
            icon=icon,
            tooltip=str(tooltip),
            enabled=bool(enabled),
            on_triggered=on_triggered,
        )
        self._install_menu(spec)

    def set_menus(
        self,
        menus: Iterable[MenuStripMenu | tuple[str, Iterable[ContextMenuEntry]]],
    ) -> None:
        """Replace every menu. Accepts ``MenuStripMenu`` or ``(title, entries)``."""
        self.clear()
        for item in menus:
            if isinstance(item, MenuStripMenu):
                self._install_menu(item)
                continue
            try:
                title, entries = item
            except (TypeError, ValueError):
                raise TypeError(
                    "MenuStrip.set_menus expects MenuStripMenu or "
                    f"(title, entries) pairs, got {item!r}"
                ) from None
            self.add_menu(title, entries)

    def clear(self) -> None:
        """Drop every trigger region (and tear down the open dropdown)."""
        self._release_menu()
        self._menus.clear()
        self._triggers.clear()
        self._focused_index = -1
        self._hover_index = -1
        self._pressed_index = -1
        self.updateGeometry()
        self.update()

    def menu_titles(self) -> list[str]:
        """Trigger labels in strip order, with translation keys resolved."""
        return [self._title_text(spec) for spec in self._menus]

    def menu_count(self) -> int:
        return len(self._menus)

    # -------- opening / closing --------

    def current_menu(self) -> ContextMenu | None:
        """The visible dropdown, or ``None`` when everything is closed."""
        menu = self._open_menu
        if menu is None:
            return None
        try:
            if not shiboken6.isValid(menu):  # type: ignore[attr-defined]
                self._open_menu = None
                self._open_index = None
                return None
            return menu if menu.isVisible() else None
        except RuntimeError:
            self._open_menu = None
            self._open_index = None
            return None

    def close_menu(self) -> None:
        """Hide the open dropdown (no-op when none is open).

        The hidden ``ContextMenu`` is torn down by its own ``aboutToHide``
        slot, so a closed menu never lingers as an overlay-layer child.
        """
        menu = self._open_menu
        if menu is None:
            return
        try:
            if not shiboken6.isValid(menu):  # type: ignore[attr-defined]
                self._open_menu = None
                self._open_index = None
                return
            menu.hide()
        except RuntimeError:
            self._open_menu = None
            self._open_index = None

    def reveal(self, action_id: str, *, pulse: bool = True) -> QWidget | None:
        """Open the menu owning ``action_id`` and surface its row.

        Returns the row widget when the action sits at the menu's top level
        (a row inside a submenu is materialized only when that submenu opens),
        ``None`` when the id is unknown or only reachable through a branch.
        ``pulse`` briefly flashes the row's hover background so a command
        palette or a host shortcut can point at it.
        """
        if not action_id:
            return None
        index = next(
            (
                i
                for i, spec in enumerate(self._menus)
                if _action_in_entries(spec.entries, action_id)
            ),
            None,
        )
        if index is None:
            return None
        menu = self.current_menu()
        if menu is None or self._open_index != index:
            self._open_menu_at(index)
            menu = self.current_menu()
        if menu is None:
            return None
        row = menu.row_for_action(action_id)
        if row is None:
            return None
        try:
            row.setFocus(Qt.FocusReason.OtherFocusReason)
        except RuntimeError:
            return None
        if pulse:
            pulse_row = getattr(row, "pulse", None)
            if callable(pulse_row):
                pulse_row()
        return row

    # -------- keyboard / navigation --------

    def navigation_section(self, *, tag: str = "menu-strip") -> ToolbarRowsSection:
        """A section over the strip for the host to register.

        The strip is one painted row (Left/Right walk its trigger regions); an
        empty strip is not a row at all, so registration never creates a dead
        stop. With no trigger child widgets there is exactly one focus stop.
        """
        return ToolbarRowsSection(
            lambda: [self] if self._triggers else [],
            tag=tag,
        )

    def _focused_trigger(self) -> int:
        if 0 <= self._focused_index < len(self._triggers):
            return self._focused_index
        # First enabled region, so a disabled leading menu never traps the
        # keyboard cursor at index 0.
        return next(
            (i for i, t in enumerate(self._triggers) if t.spec.enabled),
            -1,
        )

    def _set_focused_index(self, index: int) -> None:
        count = len(self._triggers)
        if count == 0:
            return
        index = max(0, min(count - 1, index))
        if index == self._focused_index:
            return
        self._focused_index = index
        self._update_accessible_description()
        self.update()

    def _update_accessible_description(self) -> None:
        index = self._focused_trigger()
        name = self._triggers[index].text if index >= 0 else ""
        update_roving_accessible_description(self, "Focused menu", name)

    def _move_focus(self, delta: int) -> None:
        """Step the keyboard cursor, skipping disabled trigger regions.

        The old row scanner skipped disabled ``Button`` children for free;
        with painted regions that rule has to be stated here or Down would
        open a menu that cannot be activated.
        """
        count = len(self._triggers)
        if count == 0:
            return
        base = self._focused_trigger()
        if base < 0:
            return
        step = 1 if delta > 0 else -1
        for offset in range(1, count + 1):
            index = base + step * offset
            if not (0 <= index < count):
                break
            if self._triggers[index].spec.enabled:
                self._set_focused_index(index)
                return

    # -------- canonical navigation surface --------

    def activate(self) -> None:
        index = self._focused_trigger()
        if index < 0 or not self._triggers[index].spec.enabled:
            return
        menu = self.current_menu()
        if menu is not None and self._open_index == index:
            self.close_menu()
        else:
            self._open_menu_at(index)

    def handle_idle_key(self, key: int) -> None:
        if not self._triggers:
            return
        if int(key) == int(Qt.Key.Key_Right):
            self._move_focus(1)
        elif int(key) == int(Qt.Key.Key_Left):
            self._move_focus(-1)

    def navigation_caret_command(self, key: int) -> bool:
        if int(key) == int(Qt.Key.Key_Down):
            index = self._focused_trigger()
            if index >= 0 and self._triggers[index].spec.enabled:
                self._open_menu_at(index)
                return True
        return False

    def _navigation_rows(self):
        from sli_ui_toolkit.ui.managers.navigation_model import NavigationControl

        if not self._triggers:
            return []
        return [[NavigationControl(self)]]

    def _declare_navigation_surface(self) -> None:
        from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
        from sli_ui_toolkit.ui.managers.navigation_model import NavigationRegion

        manager = NavigationManager.get_instance()
        manager.declare_surface(
            self,
            [
                NavigationRegion(
                    layout="rows",
                    id="menu-strip",
                    rows=self._navigation_rows,
                )
            ],
            kind="base",
        )

    def showEvent(self, event):  # noqa: N802 - Qt API
        super().showEvent(event)
        self._declare_navigation_surface()

    def focusInEvent(self, event):  # noqa: N802 - Qt API
        reason = getattr(event, "reason", lambda: None)()
        try:
            from sli_ui_toolkit.ui.managers.navigation_manager import (
                resolve_keyboard_focus,
            )

            self._keyboard_focus = resolve_keyboard_focus(reason)
        except Exception:
            self._keyboard_focus = reason not in (
                Qt.FocusReason.MouseFocusReason,
                Qt.FocusReason.MenuBarFocusReason,
                Qt.FocusReason.PopupFocusReason,
            )
        if self._focused_index < 0:
            self._set_focused_index(self._focused_trigger())
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event):  # noqa: N802 - Qt API
        self._keyboard_focus = False
        self.update()
        super().focusOutEvent(event)

    # -------- translation --------

    def set_translator(self, tr_func, *, defer_when_hidden: bool = False) -> None:
        """Duck-typed protocol hook used by ``bind_translator``."""
        del defer_when_hidden
        self._translator = tr_func
        self._sli_translator = tr_func  # translator_for() walks for this name
        menu = self.current_menu()
        if menu is not None:
            menu.set_translator(tr_func)
            menu.retranslate(get_current_language())

    def retranslate(self, lang: str) -> None:
        """Re-resolve every keyed trigger label (and the open dropdown)."""
        for spec, trigger in zip(self._menus, self._triggers):
            trigger.text = self._title_text(spec)
        self._relayout()
        self.updateGeometry()
        menu = self.current_menu()
        if menu is not None:
            try:
                menu.retranslate(lang)
            except (RuntimeError, SystemError):
                pass

    # -------- geometry / painting --------

    def _h_pad(self) -> int:
        return scaled_px(self.TRIGGER_H_PAD)

    def _gap(self) -> int:
        return scaled_px(self.TRIGGER_GAP)

    def _icon_width(self) -> int:
        return scaled_px(self.TRIGGER_ICON)

    def _bar_height(self) -> int:
        return scaled_px(self._trigger_height)

    def _trigger_width(self, trigger: _Trigger) -> int:
        # Measure with the resolved UI face, not the inherited widget font —
        # the same font _paint_label sets on the painter.
        metrics = QFontMetrics(ui_font())
        width = metrics.horizontalAdvance(trigger.text) + 2 * self._h_pad()
        if trigger.spec.icon is not None:
            width += self._icon_width() + scaled_px(self.TRIGGER_ICON_GAP)
        return max(1, int(width))

    def _relayout(self) -> None:
        """Recompute the painted regions' rects — the whole W7 layout pass."""
        x = 0
        height = self._bar_height()
        for trigger in self._triggers:
            width = self._trigger_width(trigger)
            trigger.rect = QRect(x, 0, width, height)
            x += width + self._gap()

    def sizeHint(self):  # noqa: N802 - Qt API
        self._relayout()
        width = self._triggers[-1].rect.right() if self._triggers else 0
        return QSize(max(width, self._gap()), self._bar_height())

    def minimumSizeHint(self):  # noqa: N802 - Qt API
        return self.sizeHint()

    def resizeEvent(self, event):  # noqa: N802 - Qt API
        super().resizeEvent(event)
        # Rects are font-derived, not width-derived, but a host that grows the
        # bar vertically still wants the plates to fill it.
        self._relayout()
        self.update()

    def _on_scale_changed(self, *_args: object) -> None:
        self._relayout()
        self.updateGeometry()
        self.update()

    def _on_theme_changed(self, *_args) -> None:
        # Ink and plate washes are resolved live in paintEvent; a repaint of
        # the single bar is the whole theme switch.
        self.update()

    def paintEvent(self, event):  # noqa: N802 - Qt API
        del event
        if not self._triggers:
            return
        self._relayout()
        theme = ThemeManager.get_instance()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            for index, trigger in enumerate(self._triggers):
                rect = QRect(trigger.rect)
                rect.setHeight(max(1, self.height()))
                self._paint_plate(painter, theme, index, rect)
                self._paint_label(painter, trigger, rect)
            if self._keyboard_focus and self.hasFocus():
                index = self._focused_trigger()
                if index >= 0:
                    paint_focus_ring_rect(
                        self,
                        painter,
                        self._trigger_region_rect(index),
                        corner_radius=float(scaled_px(self.TRIGGER_RADIUS)),
                    )
        finally:
            painter.end()

    def _paint_plate(
        self, painter: QPainter, theme: ThemeManager, index: int, rect: QRect
    ) -> None:
        """Ghost-style wash for hover/press, plus the open trigger's active plate."""
        radius = float(scaled_px(self.TRIGGER_RADIUS))
        if index == self._pressed_index:
            overlay = QColor(255, 255, 255) if theme.is_dark() else QColor(0, 0, 0)
            overlay.setAlpha(41 if theme.is_dark() else 31)
        elif index == self._open_index:
            accent = QColor(resolve_token(self, "accent"))
            accent.setAlpha(36)
            overlay = accent
        elif index == self._hover_index:
            overlay = QColor(255, 255, 255) if theme.is_dark() else QColor(0, 0, 0)
            overlay.setAlpha(28 if theme.is_dark() else 18)
        else:
            return
        painter.save()
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(overlay)
            painter.drawRoundedRect(rect, radius, radius)
        finally:
            painter.restore()

    def _paint_label(self, painter: QPainter, trigger: _Trigger, rect: QRect) -> None:
        token = "menu.text.disabled" if not trigger.spec.enabled else "menu.text"
        painter.save()
        try:
            painter.setFont(ui_font())
            painter.setPen(QColor(resolve_token(self, token)))
            text_rect = rect.adjusted(self._h_pad(), 0, -self._h_pad(), 0)
            icon = trigger.spec.icon
            if icon is not None:
                size = self._icon_width()
                icon_rect = QRect(rect.left() + self._h_pad(), rect.center().y() - size // 2, size, size)
                # Rasterize at the paint device's ratio, not the application's:
                # QIcon.pixmap uses the app ratio, which is wrong on a window
                # with a different ratio under fractional scaling.
                painter.drawPixmap(
                    icon_rect,
                    normalized_icon_pixmap(icon, size, dpr=painter_dpr(painter)),
                )
                text_rect.adjust(size + scaled_px(self.TRIGGER_ICON_GAP), 0, 0, 0)
            paint_plain_block(
                painter,
                text_rect,
                ui_font(),
                trigger.text,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                wrap=False,
            )
        finally:
            painter.restore()

    # -------- hit-testing / pointer --------

    def _trigger_region_rect(self, index: int) -> QRect:
        """Actual painted plate rect of a trigger (fills a vertically stretched bar)."""
        rect = QRect(self._triggers[index].rect)
        rect.setHeight(max(rect.height(), self.height()))
        return rect

    def _trigger_at(self, local_pos: QPoint) -> int:
        for index in range(len(self._triggers)):
            if self._trigger_region_rect(index).contains(local_pos):
                return index
        return -1

    def _trigger_hit_global(self, index: int, global_pos) -> bool:
        """Per-region answer for FlyoutManager's click-on-trigger probe.

        Passing the whole strip as the flyout anchor would make *any* click on
        the bar look like "clicked the open trigger" and suppress the switch to
        a neighbouring menu. Narrowing the probe to the active region keeps
        click-to-toggle on the same trigger and click-to-switch on the others.
        """
        if not (0 <= index < len(self._triggers)):
            return False
        return self._trigger_region_rect(index).contains(self.mapFromGlobal(global_pos))

    def flyoutAnchorRect(self):  # noqa: N802 - flyout placement hook
        """Place a dropdown under its trigger, not the strip's left edge."""
        index = self._open_index
        if index is None or not (0 <= index < len(self._triggers)):
            return None
        return self._trigger_region_rect(index)

    def mousePressEvent(self, event):  # noqa: N802 - Qt API
        local = event.position().toPoint()
        index = self._trigger_at(local) if event.button() == Qt.MouseButton.LeftButton else -1
        # FlyoutManager arms this on the press that dismissed an open menu.
        # The old per-trigger Button consumed it in ``clicked``; the strip
        # consumes it here so a second click closes instead of close-then-open.
        if getattr(self, "_suppress_next_context_menu", False):
            self._suppress_next_context_menu = False  # type: ignore[attr-defined]
            self._pressed_index = -1
            self.update()
            event.accept()
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if index < 0:
            super().mousePressEvent(event)
            return
        trigger = self._triggers[index]
        self._pressed_index = index
        self._set_focused_index(index)
        self.update()
        if not trigger.spec.enabled:
            event.accept()
            return
        menu = self.current_menu()
        if menu is not None and self._open_index == index:
            self.close_menu()
        else:
            self._open_menu_at(index)
        event.accept()

    def mouseMoveEvent(self, event):  # noqa: N802 - Qt API
        super().mouseMoveEvent(event)
        index = self._trigger_at(event.position().toPoint())
        if index != self._hover_index:
            self._hover_index = index
            self.update()

    def mouseReleaseEvent(self, event):  # noqa: N802 - Qt API
        if self._pressed_index >= 0:
            self._pressed_index = -1
            self.update()
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event):  # noqa: N802 - Qt API
        changed = False
        if self._hover_index != -1:
            self._hover_index = -1
            changed = True
        if self._pressed_index != -1:
            self._pressed_index = -1
            changed = True
        if changed:
            self.update()
        super().leaveEvent(event)

    def event(self, event):  # noqa: N802 - Qt API
        if event.type() == QEvent.Type.ToolTip and isinstance(event, QHelpEvent):
            index = self._trigger_at(self.mapFromGlobal(event.globalPos()))
            tooltip = self._triggers[index].spec.tooltip if index >= 0 else ""
            if tooltip:
                QToolTip.showText(event.globalPos(), tooltip, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)

    # -------- internals --------

    def _title_text(self, spec: MenuStripMenu) -> str:
        if not spec.text_key:
            return spec.title
        tr_func = self._translator or translator_for(self)
        return str(tr_func(spec.text_key, get_current_language()))

    def _install_menu(self, spec: MenuStripMenu) -> None:
        self._menus.append(spec)
        self._triggers.append(_Trigger(spec=spec, text=self._title_text(spec)))
        self._relayout()
        self.updateGeometry()
        self.update()

    def _open_menu_at(self, index: int) -> ContextMenu | None:
        if not (0 <= index < len(self._menus)):
            return None
        self._release_menu()
        spec = self._menus[index]
        menu = ContextMenu(self, entries=spec.entries, surface=self._surface)
        # A later-built dropdown is reparented into the window's overlay, so
        # ``translator_for`` cannot walk back to the strip: hand it the
        # translator explicitly and resolve declarative keys before showing
        # (a keyed row would otherwise open with empty text).
        tr_func = self._translator
        if tr_func is not None:
            menu.set_translator(tr_func)
        menu.retranslate(get_current_language())
        menu.actionTriggered.connect(
            lambda action_id, data, i=index: self._dispatch(i, action_id, data)
        )
        menu.aboutToHide.connect(lambda m=menu: self._on_menu_hidden(m))
        # The strip is the geometry anchor (see flyoutAnchorRect); narrow the
        # trigger-click probe to this one painted region so clicking a sibling
        # still switches menus instead of being read as a toggle.
        setattr(  # type: ignore[attr-defined]
            menu,
            "trigger_contains_global",
            lambda pos, i=index: self._trigger_hit_global(i, pos),
        )
        # FlyoutManager's passive-dismiss probe treats the whole anchor rect as
        # "inside"; the anchor is the strip, so narrow it to the active trigger
        # region or a press on a gap/disabled sibling can never dismiss the menu.
        setattr(  # type: ignore[attr-defined]
            menu,
            "anchor_contains_global",
            lambda pos, i=index: self._trigger_hit_global(i, pos),
        )
        self._open_menu = menu
        self._open_index = index
        menu.show_aligned(
            self,
            anchor_point="bottom-left",
            flyout_point="top-left",
            offset=self.MENU_OFFSET,
        )
        self.update()
        return menu

    def _release_menu(self) -> None:
        """Hide + destroy the previous dropdown before a new one is built."""
        menu = self._open_menu
        self._open_menu = None
        self._open_index = None
        if menu is None:
            return
        try:
            alive = shiboken6.isValid(menu)  # type: ignore[attr-defined]
        except RuntimeError:
            return
        if not alive:
            return
        try:
            menu.hide()
        except RuntimeError:
            pass
        try:
            menu.setParent(None)
            menu.deleteLater()
        except RuntimeError:
            pass
        self.update()

    def _on_menu_hidden(self, menu: ContextMenu) -> None:
        if self._open_menu is menu:
            self._open_menu = None
            self._open_index = None
        # The dropdown is reparented into the window's overlay layer, so the
        # strip cannot rely on ownership: deleting it here is what keeps a
        # closed menu from outliving its open (same teardown the popup surface
        # runs right after its own ``aboutToHide``).
        try:
            if shiboken6.isValid(menu):  # type: ignore[attr-defined]
                menu.deleteLater()
        except RuntimeError:
            pass
        self.update()

    def _dispatch(self, index: int, action_id: str, data: object) -> None:
        spec = self._menus[index]
        self.actionTriggered.emit(action_id, data)
        if spec.on_triggered is not None:
            spec.on_triggered(action_id, data)


from sli_ui_toolkit.ui.managers.navigation_model import (  # noqa: E402
    ControlCapability as _ControlCapability,
    declare_control_capabilities as _declare_control_capabilities,
)

_declare_control_capabilities(
    MenuStrip,
    capabilities={
        _ControlCapability.ACTIVATION,
        _ControlCapability.IDLE_ARROWS,
        _ControlCapability.CARET,
    },
    idle_keys={Qt.Key.Key_Left, Qt.Key.Key_Right},
)
