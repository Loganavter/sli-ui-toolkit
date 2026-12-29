"""Behavioral button family — shared policies + combined geometry.

A ``ButtonFamily`` is a non-visual link between separate ``Button`` widgets
("one button, but different buttons"): the members keep their own visuals,
paint and clicks, while the family mirrors runtime state across them
according to its policies and reports their combined area.

This is different from the other two group concepts in this codebase:

- ``ButtonRegion.group`` links regions *inside one* ``Button`` (shared
  capsule paints/states for abutting regions of a single widget);
- ``CustomGroupWidget`` / ``ButtonGroup`` / ``RadioButtonGroup`` are layout
  containers or (radio-only) exclusive checkers with their own visuals —
  ``RadioButtonGroup`` additionally only accepts ``RadioButton``.

``ButtonFamily`` owns no visuals and reparents nothing: it installs an event
filter on each member (Move/Resize/Show/Hide for geometry) and listens to
``toggled`` for the exclusive policy. Shared hover is declared to the
``HoverCoordinator`` as peer hover hosts on every member, so the coordinator
stays the single source of hover state and no family-owned polling or direct
region-state writes exist. Removing a member (or destroying it) detaches
cleanly; disabling ``shared_hover`` clears the mirrored glow.

Policies (independent, combinable):

- ``shared_hover`` — the pointer inside *any* member lights ``HOVERED`` on
  *every* member (whole buttons, all non-disabled regions), cleared when the
  pointer leaves all of them. Mirrors the region-``group=`` hover semantic
  across widgets instead of within one.
- ``exclusive`` — checking one member unchecks the rest (radio-like, works
  for any toggle ``Button``, not just ``RadioButton``).

Combined geometry (global screen coordinates unless stated):

- ``unionRect()`` — bounding rect of all *visible* members (null ``QRect``
  when empty/none visible); ``unionRectMappedTo(widget)`` maps it into
  another widget's coordinates; ``center()`` is the union center.
- ``memberRectsMappedTo(widget)`` / ``memberRectMappedTo(button, widget)`` —
  the same walk per member, so a host can place one overlay per member
  without mapping each button by hand.
- ``geometryChanged`` fires when any member moves, resizes, shows or hides,
  so hosts can re-pin overlays anchored to the family area.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Signal

if TYPE_CHECKING:
    from .button import Button


class ButtonFamily(QObject):
    """Non-visual family link for ``Button`` widgets (see module docstring)."""

    geometryChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._buttons: list[Button] = []
        self._shared_hover = False
        self._exclusive = False
        self._syncing = False
        self._toggled_slots: dict[int, object] = {}

    # -------- membership --------

    def addButton(self, button: Button) -> None:
        """Link *button* into the family (no-op when already a member)."""
        if button is None or button in self._buttons:
            return
        self._buttons.append(button)
        try:
            button.installEventFilter(self)
        except Exception:
            pass
        try:
            slot = lambda checked, b=button: self._on_toggled(b, checked)
            button.toggled.connect(slot)
            self._toggled_slots[id(button)] = slot
        except Exception:
            pass
        try:
            button.destroyed.connect(lambda _obj=None, b=button: self.removeButton(b))
        except Exception:
            pass
        self._update_hover_hosts()
        if self._shared_hover:
            self._reconcile_hover()
        self._emit_geometry_changed()

    def removeButton(self, button: Button) -> None:
        """Detach *button* (no-op when not a member); clears its family glow."""
        if button not in self._buttons:
            return
        self._buttons.remove(button)
        try:
            button.removeEventFilter(self)
        except Exception:
            pass
        try:
            # Dying members (destroyed signal) have no connections left to
            # drop — disconnecting warns, so only manual removals disconnect.
            import shiboken6

            alive = bool(shiboken6.isValid(button))  # type: ignore[attr-defined]
        except Exception:
            alive = True
        if alive:
            try:
                slot = self._toggled_slots.pop(id(button), None)
                if slot is not None:
                    button.toggled.disconnect(slot)
            except Exception:
                pass
            self._clear_button_hover(button)
        else:
            self._toggled_slots.pop(id(button), None)
        self._update_hover_hosts()
        if self._shared_hover:
            self._reconcile_hover()
        self._emit_geometry_changed()

    def _emit_geometry_changed(self) -> None:
        try:
            self.geometryChanged.emit()
        except Exception:
            # Teardown: member-destroyed during interpreter shutdown may
            # reach here with the C++ object already gone.
            pass

    def buttons(self) -> list[Button]:
        """Live members in add order."""
        return list(self._buttons)

    # -------- policies --------

    def setSharedHover(self, on: bool) -> None:
        """Mirror hover across members (any-inside → all glow)."""
        on = bool(on)
        was_on = self._shared_hover
        self._shared_hover = on
        self._update_hover_hosts()
        if was_on and not on:
            for button in list(self._buttons):
                self._clear_button_hover(button)
        elif on:
            self._reconcile_hover()

    def sharedHover(self) -> bool:
        return self._shared_hover

    def setExclusive(self, on: bool) -> None:
        """Radio-like checking: checking one member unchecks the rest."""
        self._exclusive = bool(on)

    def isExclusive(self) -> bool:
        return self._exclusive

    # -------- combined geometry --------

    def unionRect(self) -> QRect:
        """Bounding rect of all visible members, in global coordinates."""
        acc = QRect()
        for button in list(self._buttons):
            try:
                if not button.isVisible():
                    continue
                top_left = button.mapToGlobal(button.rect().topLeft())
                acc = acc.united(QRect(top_left, button.rect().size()))
            except Exception:
                continue
        return acc

    def unionRectMappedTo(self, widget: QObject) -> QRect:
        """``unionRect()`` mapped into *widget*'s local coordinates."""
        union = self.unionRect()
        if union.isNull():
            return QRect()
        try:
            top_left = widget.mapFromGlobal(union.topLeft())  # type: ignore[attr-defined]
            return QRect(top_left, union.size())
        except Exception:
            return QRect()

    def center(self) -> QPoint:
        """Global center of ``unionRect()`` (null ``QPoint`` when empty)."""
        union = self.unionRect()
        if union.isNull():
            return QPoint()
        return union.center()

    def memberRectsMappedTo(self, widget: QObject) -> dict["Button", QRect]:
        """Per-member *visible* rects, in *widget*'s local coordinates.

        ``unionRect()`` answers "where is the family as a whole"; this
        answers "where is each member" — the data ``unionRect`` already
        walks, so hosts that lay an overlay per member (or offset a badge
        past a member's edge) do not map every button by hand. Hidden
        members and failed mappings are omitted.
        """
        out: dict["Button", QRect] = {}
        for button in list(self._buttons):
            rect = self.memberRectMappedTo(button, widget)
            if not rect.isNull():
                out[button] = rect
        return out

    def memberRectMappedTo(self, button: "Button", widget: QObject) -> QRect:
        """One member's rect in *widget*'s local coordinates.

        Null ``QRect`` when *button* is not a visible member or the mapping
        fails.
        """
        try:
            if button not in self._buttons or not button.isVisible():
                return QRect()
            rect = QRect(button.rect())
            top_left = widget.mapFromGlobal(button.mapToGlobal(rect.topLeft()))  # type: ignore[attr-defined]
            return QRect(top_left, rect.size())
        except Exception:
            return QRect()

    # -------- internals --------

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        try:
            event_type = event.type()
        except Exception:
            return False
        if watched in self._buttons and event_type in (
            QEvent.Type.Move,
            QEvent.Type.Resize,
            QEvent.Type.Show,
            QEvent.Type.Hide,
        ):
            self._emit_geometry_changed()
        return False

    def _on_toggled(self, button: Button, checked: bool) -> None:
        if not self._exclusive or not checked or self._syncing:
            return
        self._syncing = True
        try:
            for other in list(self._buttons):
                if other is not button:
                    try:
                        other.setChecked(False)
                    except Exception:
                        pass
        finally:
            self._syncing = False

    def _update_hover_hosts(self) -> None:
        members = list(self._buttons)
        for button in members:
            try:
                if self._shared_hover:
                    button.setHoverHosts(
                        tuple(other for other in members if other is not button)
                    )
                else:
                    button.setHoverHosts(())
            except Exception:
                continue

    def _clear_button_hover(self, button: Button) -> None:
        try:
            button.hover_hosts = ()
            button.setHoverActive(False)
        except Exception:
            pass

    def _reconcile_hover(self) -> None:
        try:
            from ..helpers.hover_coordinator import hover_coordinator

            hover_coordinator().reconcile()
        except Exception:
            pass
