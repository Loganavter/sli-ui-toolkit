"""Painted context menu for the toolkit :class:`Label`.

Selectable labels show the toolkit :class:`ContextMenu` (Copy / Select all)
so the popup obeys the painter pipeline and the active theme.

Hosts can substitute their own entry builder via
:func:`set_label_menu_builder` (e.g. to add "Copy all", translations, or
application actions); :func:`open_label_context_menu` always resolves the
current builder at call time.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Callable, TypeAlias, cast

from PySide6.QtCore import QPoint
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.config import ContextMenuSurface, get_context_menu_surface

if TYPE_CHECKING:
    from sli_ui_toolkit.ui.widgets.composite.context_menu.models import (
        ContextMenuEntry,
    )

logger = logging.getLogger(__name__)

TriggeredCallback: TypeAlias = Callable[[str, object], None]
LabelMenuBuilder: TypeAlias = Callable[
    [QWidget], "tuple[tuple[ContextMenuEntry, ...], TriggeredCallback]"
]

COPY_ACTION_ID = "label.copy"
SELECT_ALL_ACTION_ID = "label.select_all"


def _surface_copy(surface) -> bool:
    """Copy through the surface's own copy API.

    ``Text`` (and every engine surface) exposes ``copy_selection()``: calling it
    is the ONE copy rule (clipboard write + the selection gesture ends), so this
    module must never set the clipboard itself for such a surface. A bare
    ``QLabel`` has no such method - the label branch below IS its canonical
    implementation.
    """
    copy_selection = getattr(surface, "copy_selection", None)
    if callable(copy_selection):
        return bool(copy_selection())
    selected = surface.selectedText()
    if not selected:
        return False
    QGuiApplication.clipboard().setText(selected)
    # Copy ends the selection gesture (one rule for every selectable text surface).
    surface.setSelection(0, 0)
    return True


def _surface_select_all(surface) -> None:
    """Select everything through the surface's own API (``Text.selectAll``)."""
    select_all = getattr(surface, "selectAll", None)
    if callable(select_all):
        select_all()
        return
    surface.setSelection(0, len(surface.text()))


def build_label_menu(
    label: QWidget,
) -> tuple[tuple[ContextMenuEntry, ...], TriggeredCallback]:
    """Build the default Copy / Select-all entries for ``label``.

    ``label`` is duck-typed: ``Text`` passes itself too (it mirrors the label
    selection API), and the entries route through that surface's own
    ``copy_selection`` / ``selectAll`` instead of re-implementing copy here.

    Returns the entry tuple plus the matching ``on_triggered`` callback.
    Plain English defaults only -- the toolkit ships no app translations.
    """
    # Imported here, not at module scope: the context-menu package pulls in
    # base_flyout -> builder -> text_labels, which imports this module.
    from sli_ui_toolkit.ui.widgets.composite.context_menu.models import (
        ContextMenuAction,
    )

    def on_triggered(action_id: str, _data: object) -> None:
        if action_id == COPY_ACTION_ID:
            _surface_copy(label)
        elif action_id == SELECT_ALL_ACTION_ID:
            _surface_select_all(label)

    surface = cast(Any, label)
    entries: tuple[ContextMenuEntry, ...] = (
        ContextMenuAction(
            COPY_ACTION_ID,
            "Copy",
            enabled=surface.hasSelectedText(),
        ),
        ContextMenuAction(
            SELECT_ALL_ACTION_ID,
            "Select all",
            enabled=bool(surface.text()),
        ),
    )
    return entries, on_triggered


_DEFAULT_BUILDER: LabelMenuBuilder = build_label_menu
_builder: LabelMenuBuilder = _DEFAULT_BUILDER


def set_label_menu_builder(builder: LabelMenuBuilder | None) -> None:
    """Install a host entry builder; ``None`` restores the built-in one."""
    global _builder
    _builder = builder if builder is not None else _DEFAULT_BUILDER


def get_label_menu_builder() -> LabelMenuBuilder:
    """Return the currently active label-menu builder."""
    return _builder


def open_label_context_menu(
    label: QWidget,
    global_pos: QPoint,
    *,
    builder: LabelMenuBuilder | None = None,
    surface: ContextMenuSurface | None = None,
) -> None:
    """Pop the toolkit context menu for ``label`` at ``global_pos``.

    The surface follows the process-wide ``context_menu_surface`` setting
    (in-window by default, with the host overlay/window parent so the menu is
    never clipped to a scroll-area child). Fail-open: any failure to build or
    show the menu is logged and swallowed so a stray right-click can never
    crash the host.
    """
    try:
        # Imported here to avoid the text_labels <-> base_flyout cycle.
        from sli_ui_toolkit.ui.widgets.composite.context_menu.menu import (
            ContextMenu,
        )

        entry_builder = builder or get_label_menu_builder()
        entries, on_triggered = entry_builder(label)
        resolved_surface: ContextMenuSurface = surface or get_context_menu_surface()
        parent = label if resolved_surface == "popup" else (label.window() or label)
        menu = ContextMenu(
            parent,
            entries=entries,
            on_triggered=on_triggered,
            surface=resolved_surface,
        )
        menu.popup_at(global_pos)
    except Exception:  # noqa: BLE001 - fail-open by contract
        logger.debug("label context menu failed to open", exc_info=True)
