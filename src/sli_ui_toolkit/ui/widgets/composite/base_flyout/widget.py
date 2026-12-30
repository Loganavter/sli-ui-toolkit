"""BaseFlyout — thin compatibility subclass of the canonical :class:`Surface`.

Keeps only the flyout-specific content builder and keyboard navigation map;
substrate, placement, lifecycle, focus, fade and painting live on
``sli_ui_toolkit.ui.surfaces`` (:class:`Surface`, :class:`SurfaceHost`,
:class:`SurfaceManager`).

Folder split stays importable for compatibility: ``style.py``, ``placement.py``,
``lifecycle.py``, ``animation.py``, ``contract.py``, ``geometry.py`` and
``debug.py`` are thin re-export shims over the canonical surface modules.
"""

from __future__ import annotations

from typing import ClassVar

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.inspector.spec import InspectSpec, SpecField
from sli_ui_toolkit.ui.managers.nav_rows import accepts_keyboard_focus, group_visual_rows
from sli_ui_toolkit.ui.surfaces.surface import Surface

from .builder import _FlyoutBuilderApi


class BaseFlyout(_FlyoutBuilderApi, Surface):
    """In-window flyout shell (canonical :class:`Surface` + builder/key map)."""

    inspect_spec: ClassVar[InspectSpec]
    widget_descriptor: ClassVar[WidgetDescriptor]

    SHADOW_RADIUS = 8
    CONTENT_RADIUS = 8

    def __init__(
        self,
        parent=None,
        *,
        attach_overlay: bool = True,
        pinned: bool = False,
    ):
        super().__init__(parent, attach_overlay=attach_overlay, pinned=pinned)

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.hide()
            event.accept()
            return
        if key in (
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
        ):
            if self._navigate_focusable(key):
                event.accept()
                return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            focused = QApplication.focusWidget()
            if focused is not None and focused is not self:
                from PySide6.QtWidgets import QAbstractButton

                from sli_ui_toolkit.ui.widgets.buttons.button import Button

                if isinstance(focused, (QAbstractButton, Button)):
                    focused.click()
                    event.accept()
                    return
        super().keyPressEvent(event)

    def _navigable_rows(self) -> list[list[QWidget]]:
        """StrongFocus children grouped into VISUAL rows, x-sorted inside a row."""
        children = [
            c
            for c in self.findChildren(QWidget)
            if accepts_keyboard_focus(c) and c.isVisible()
        ]
        return group_visual_rows(children)

    def _navigate_focusable(self, key: int) -> bool:
        """Move focus to the next/previous keyboard-focusable child."""
        rows = self._navigable_rows()
        children = [child for row in rows for child in row]
        if not children:
            return False
        focused = QApplication.focusWidget()
        idx = next((i for i, c in enumerate(children) if c is focused), None)
        row_index = next((i for i, row in enumerate(rows) if focused in row), None)
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            nav_exit = getattr(self, "_nav_exit", None) or getattr(
                self, "_nav_exit_any", None
            )
            if nav_exit:
                want_up = nav_exit in (True, "any", "both", "up", "up_any", "any_up")
                want_down = nav_exit in (
                    True,
                    "any",
                    "both",
                    "down",
                    "down_any",
                    "any_down",
                )
                if (want_up and key == Qt.Key.Key_Up) or (
                    want_down and key == Qt.Key.Key_Down
                ):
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
            if (key == Qt.Key.Key_Up and at_top) or (
                key == Qt.Key.Key_Down and at_bottom
            ):
                if is_toggle and key == Qt.Key.Key_Up:
                    return True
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
                    rows[nxt]
                    if 0 <= nxt < len(rows)
                    else rows[-1] if key == Qt.Key.Key_Up else rows[0],
                    focused,
                )
            target.setFocus(Qt.FocusReason.OtherFocusReason)
            return True
        if row_index is not None and focused in rows[row_index]:
            row = rows[row_index]
            pos = row.index(focused)
            nxt = pos + (1 if key == Qt.Key.Key_Right else -1)
            if 0 <= nxt < len(row):
                row[nxt].setFocus(Qt.FocusReason.OtherFocusReason)
                return True
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Right):
            target = (
                children[(idx + 1) % len(children)]
                if idx is not None
                else children[0]
            )
        else:
            target = (
                children[(idx - 1) % len(children)]
                if idx is not None
                else children[-1]
            )
        target.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    @staticmethod
    def _nearest_in_row(row: list[QWidget], focused: QWidget | None) -> QWidget:
        if focused is None or not isinstance(focused, QWidget):
            return row[0]
        axis = focused.mapToGlobal(focused.rect().center()).x()
        return min(
            row,
            key=lambda w: abs(w.mapToGlobal(w.rect().center()).x() - axis),
        )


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
    docs="docs/user/FLYOUT_SYSTEM.md",
)

from sli_ui_toolkit.ui.widget_descriptor import InspectSection, WidgetDescriptor

BaseFlyout.widget_descriptor = WidgetDescriptor(
    family=BaseFlyout.inspect_spec.family,
    inspect=InspectSection(
        config=getattr(BaseFlyout.inspect_spec, "config", ()),
        state=BaseFlyout.inspect_spec.state,
        token_family=getattr(BaseFlyout.inspect_spec, "token_family", ()),
        regions=getattr(BaseFlyout.inspect_spec, "regions", False),
        layers=getattr(BaseFlyout.inspect_spec, "layers", False),
        docs=getattr(BaseFlyout.inspect_spec, "docs", ""),
        preview_seed=getattr(BaseFlyout.inspect_spec, "preview_seed", None),
        apply_config_refresh=getattr(BaseFlyout.inspect_spec, "apply_config_refresh", None),
    ),
)
