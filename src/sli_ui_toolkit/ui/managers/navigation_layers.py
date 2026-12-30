"""Legacy L1 navigation-layer adapter (deprecated; private bridge to canonical model).

``NavigationLayer`` is now a thin compatibility descriptor subclassing
:class:`NavigationNode`; ``NavigationManager.push_navigation_layer`` /
``pop_navigation_layer`` build and push it through the canonical layer stack.
The legacy ``section=``/``rows=``/``extra_keys=`` fields and their row/trial
dispatch live only in this private adapter and are removed with the legacy
seams in L2c.  New code declares regions/controls via ``navigation_model``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Sequence
from typing import TYPE_CHECKING, Any

import shiboken6
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication, QWidget

from .nav_rows import accepts_keyboard_focus, group_visual_rows, is_scroll_pane
from .navigation_debug import _key_name, nav_debug, nav_debug_enabled, widget_label
from .navigation_model import (
    NavigationNode,
    prune_stale_layers,
    restore_focus_after_node_removed,
    schedule_node_focus_reclaim,
    widget_inside_node,
)

if TYPE_CHECKING:
    from .navigation_manager import NavigationManager, NavigationSection

logger = logging.getLogger(__name__)

#: Legacy L1 layer kinds (``base`` is canonical-only).
LAYER_KINDS: tuple[str, ...] = ("popup", "flyout", "menu", "combo", "modal")
TRANSIENT_LAYER_KINDS: frozenset[str] = frozenset({"popup", "flyout", "menu", "combo"})

_ARROWS = frozenset(
    {
        Qt.Key.Key_Down,
        Qt.Key.Key_Up,
        Qt.Key.Key_Left,
        Qt.Key.Key_Right,
    }
)
_HOME_END = frozenset({Qt.Key.Key_Home, Qt.Key.Key_End})
_TAB_KEYS = frozenset({Qt.Key.Key_Tab, Qt.Key.Key_Backtab})
_ACTIVATION_KEYS = frozenset(
    {Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter}
)
_NAV_KEYS = _ARROWS | _HOME_END | _TAB_KEYS

RowsProvider = Callable[[], Sequence[QWidget | None]] | Sequence[QWidget | None]


class NavigationLayer(NavigationNode):
    """Deprecated L1 descriptor folded into the canonical layer stack.

    Kept as a compatibility subclass for existing callers/tests; new code uses
    ``NavigationNode`` via ``NavigationManager.push_layer`` / ``declare_surface``.
    """

    _legacy_layer = True

    def __init__(
        self,
        owner: QWidget,
        kind: str = "popup",
        *,
        section: NavigationSection | None = None,
        rows: RowsProvider | None = None,
        opener: QWidget | None = None,
        saved_focus: QWidget | None = None,
        on_close: Callable[[], object] | None = None,
        close: Callable[[], object] | None = None,
        close_callback: Callable[[], object] | None = None,
        name: str | None = None,
        layer_id: str | None = None,
        id: str | None = None,
        extra_keys: Iterable[int] = (),
        alive_check: Callable[..., bool] | None = None,
        alive: Callable[..., bool] | None = None,
    ) -> None:
        if not isinstance(owner, QWidget):
            raise TypeError("NavigationLayer owner must be a QWidget")
        kind_norm = str(kind).strip().lower()
        if kind_norm not in LAYER_KINDS:
            raise ValueError(
                f"Unknown navigation layer kind {kind!r}; expected one of {LAYER_KINDS!r}"
            )
        resolved_close = (
            on_close
            if on_close is not None
            else close if close is not None else close_callback
        )
        super().__init__(
            owner,
            kind_norm,
            regions=(),
            opener=opener if opener is not None else saved_focus,
            on_close=resolved_close,
            alive_check=alive_check if alive_check is not None else alive,
            name=name,
            layer_id=layer_id,
            id=id,
        )
        self.section = section
        self.rows = rows
        self.extra_keys: frozenset[int] = frozenset(extra_keys)

    def __repr__(self) -> str:
        return (
            f"NavigationLayer(id={self.layer_id!r}, kind={self.kind!r}, "
            f"owner={type(self.owner).__name__})"
        )


def _valid_widget(widget: object) -> bool:
    if not isinstance(widget, QWidget):
        return False
    try:
        return bool(shiboken6.isValid(widget))  # type: ignore[attr-defined]
    except Exception:
        return False


def _usable_focus_target(widget: object) -> bool:
    if not _valid_widget(widget):
        return False
    w = widget
    assert isinstance(w, QWidget)
    try:
        return bool(w.isVisible() and w.isEnabled() and not w.isHidden())
    except RuntimeError:
        return False


is_usable_focus_target = _usable_focus_target


def _widget_inside_layer(layer: NavigationLayer, widget: QWidget | None) -> bool:
    if widget is None or not _valid_widget(widget):
        return False
    if not _valid_widget(layer.owner):
        return False
    if widget is layer.owner:
        return True
    try:
        return bool(layer.owner.isAncestorOf(widget))
    except RuntimeError:
        return False


def _ensure_visible(widget: QWidget) -> None:
    try:
        from .navigation_sections import _ensure_visible as _ensure

        _ensure(widget)
    except Exception:
        logger.debug("navigation layer ensure_visible skipped", exc_info=True)


def _section_extra_keys(section: NavigationSection | None) -> frozenset[int]:
    if section is None:
        return frozenset()
    try:
        return frozenset(getattr(section, "extra_keys", frozenset()))
    except Exception:
        return frozenset()


def _safe_navigate(section: NavigationSection, key: int, widget: QWidget) -> bool:
    try:
        return bool(section.navigate(key, widget))
    except Exception:
        logger.exception(
            "NavigationSection.navigate() raised for %s", type(section).__name__
        )
        return False


def _safe_focus_first(
    section: NavigationSection,
    ref_x: float | None,
    reason: Qt.FocusReason,
) -> bool:
    try:
        return bool(section.focus_first(ref_x, reason=reason))
    except Exception:
        logger.exception(
            "NavigationSection.focus_first() raised for %s", type(section).__name__
        )
        return False


def _safe_focus_last(
    section: NavigationSection,
    ref_x: float | None,
    reason: Qt.FocusReason,
) -> bool:
    try:
        return bool(section.focus_last(ref_x, reason=reason))
    except Exception:
        logger.exception(
            "NavigationSection.focus_last() raised for %s", type(section).__name__
        )
        return False


def _center_x(widget: QWidget) -> float:
    try:
        return float(widget.mapToGlobal(widget.rect().center()).x())
    except Exception:
        return 0.0


def _usable_row_widget(widget: QWidget) -> bool:
    if not _valid_widget(widget):
        return False
    try:
        return bool(
            widget.isVisible()
            and widget.isEnabled()
            and accepts_keyboard_focus(widget)
            and not is_scroll_pane(widget)
        )
    except RuntimeError:
        return False


def _focusable_in_row(row: QWidget) -> list[QWidget]:
    if not _valid_widget(row):
        return []
    try:
        if not row.isVisible():
            return []
        members = [
            child
            for child in row.findChildren(QWidget)
            if _usable_row_widget(child)
        ]
        if not members and _usable_row_widget(row):
            members = [row]
    except RuntimeError:
        return []
    members.sort(key=_center_x)
    return members


def _row_members(item: Any) -> list[QWidget]:
    if item is None:
        return []
    if isinstance(item, (list, tuple)):
        members = [w for w in item if isinstance(w, QWidget) and _usable_row_widget(w)]
        members.sort(key=_center_x)
        return members
    if isinstance(item, QWidget):
        return _focusable_in_row(item)
    return []


def _raw_rows(layer: NavigationLayer) -> list[Any]:
    if layer.rows is None:
        return []
    try:
        value = layer.rows() if callable(layer.rows) else layer.rows
        return list(value or [])
    except Exception:
        logger.exception("NavigationLayer rows provider raised")
        return []


def _layer_rows(layer: NavigationLayer) -> list[list[QWidget]]:
    if layer.rows is not None:
        rows = []
        for item in _raw_rows(layer):
            members = _row_members(item)
            if members:
                rows.append(members)
        return rows
    owner = layer.owner
    if not _valid_widget(owner):
        return []
    try:
        candidates = [
            w
            for w in owner.findChildren(QWidget)
            if w is not owner and _usable_row_widget(w)
        ]
        if not candidates and _usable_row_widget(owner):
            candidates = [owner]
    except RuntimeError:
        return []
    return [list(row) for row in group_visual_rows(candidates) if row]


def _row_index(rows: list[list[QWidget]], widget: QWidget) -> int | None:
    for idx, row in enumerate(rows):
        if widget in row:
            return idx
    return None


def _set_focus(
    layer: NavigationLayer,
    target: QWidget | None,
    reason: Qt.FocusReason,
) -> bool:
    if target is None or not _usable_focus_target(target):
        return False
    try:
        target.setFocus(reason)
        _ensure_visible(target)
    except RuntimeError:
        return False
    layer.active_focus = target
    return True


def _record_active_focus(layer: NavigationLayer, focused: QWidget | None) -> None:
    if focused is not None and _widget_inside_layer(layer, focused):
        layer.active_focus = focused


def _focus_row_nearest(
    layer: NavigationLayer,
    row: list[QWidget],
    ref_x: float,
    reason: Qt.FocusReason,
) -> bool:
    if not row:
        return False
    target = min(row, key=lambda w: abs(_center_x(w) - ref_x))
    return _set_focus(layer, target, reason)


def focus_layer_first(
    layer: NavigationLayer,
    *,
    reason: Qt.FocusReason,
) -> bool:
    """Move focus to the layer's first visible enabled control."""
    if not layer.is_alive():
        return False
    if layer.section is not None:
        if _safe_focus_first(layer.section, None, reason):
            _record_active_focus(layer, QApplication.focusWidget())
            return True
    rows = _layer_rows(layer)
    for row in rows:
        for widget in row:
            if _set_focus(layer, widget, reason):
                return True
    return False


def _focus_layer_last(
    layer: NavigationLayer,
    *,
    reason: Qt.FocusReason,
) -> bool:
    if not layer.is_alive():
        return False
    if layer.section is not None:
        if _safe_focus_last(layer.section, None, reason):
            _record_active_focus(layer, QApplication.focusWidget())
            return True
    rows = _layer_rows(layer)
    for row in reversed(rows):
        for widget in reversed(row):
            if _set_focus(layer, widget, reason):
                return True
    return False


def _cycle_layer_tab(
    layer: NavigationLayer,
    *,
    backward: bool,
    reason: Qt.FocusReason,
) -> bool:
    owner = layer.owner
    ring: list[QWidget] = []
    if _valid_widget(owner):
        seen: set[int] = set()
        current: QWidget | None = owner
        while current is not None and id(current) not in seen:
            seen.add(id(current))
            try:
                if (
                    (current is owner or owner.isAncestorOf(current))
                    and current.isVisible()
                    and current.isEnabled()
                    and bool(current.focusPolicy() & Qt.FocusPolicy.TabFocus)
                ):
                    ring.append(current)
                current = current.nextInFocusChain()
            except Exception:
                break
            if current is owner:
                break
    if not ring:
        return focus_layer_first(layer, reason=reason)
    focused = QApplication.focusWidget()
    if focused in ring:
        step = -1 if backward else 1
        target = ring[(ring.index(focused) + step) % len(ring)]
    else:
        target = ring[-1] if backward else ring[0]
    return _set_focus(layer, target, reason)


def _should_trial_dispatch_focus(focused: QWidget, key: int) -> bool:
    """Whether *focused* is in an edit/text state that owns this arrow key.

    Plain widgets are navigated directly (no ``keyPressEvent`` trial
    dispatch); value controls in edit mode, idle-arrow controls and text
    inputs keep the existing section trial-dispatch delegation.
    """
    if key not in (_ARROWS | _HOME_END):
        return False
    try:
        from .navigation_sections import value_control_is_editing

        if value_control_is_editing(focused):
            return True
    except Exception:
        logger.debug("navigation layer value-edit gate probe failed", exc_info=True)
    accepts_idle = getattr(focused, "accepts_idle_arrows", None)
    if callable(accepts_idle):
        try:
            if accepts_idle():
                return True
        except Exception:
            logger.debug("navigation layer idle-arrow probe failed", exc_info=True)
    for attr in ("isReadOnly", "hasSelectedText", "cursorPosition", "textCursor"):
        if callable(getattr(focused, attr, None)):
            return True
    return False


def _navigate_layer_rows(
    layer: NavigationLayer,
    key: int,
    focused: QWidget,
    reason: Qt.FocusReason,
) -> bool:
    rows = _layer_rows(layer)
    if not rows:
        return False
    if key in _TAB_KEYS:
        _cycle_layer_tab(layer, backward=key == Qt.Key.Key_Backtab, reason=reason)
        return True
    if key == Qt.Key.Key_Home:
        _focus_row_nearest(layer, rows[0], _center_x(focused), reason)
        return True
    if key == Qt.Key.Key_End:
        _focus_row_nearest(layer, rows[-1], _center_x(focused), reason)
        return True
    row_idx = _row_index(rows, focused)
    if row_idx is None:
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Left):
            _focus_row_nearest(layer, rows[-1], _center_x(focused), reason)
        else:
            _focus_row_nearest(layer, rows[0], _center_x(focused), reason)
        return True
    if key == Qt.Key.Key_Up:
        if row_idx > 0:
            _focus_row_nearest(layer, rows[row_idx - 1], _center_x(focused), reason)
        return True
    if key == Qt.Key.Key_Down:
        if row_idx < len(rows) - 1:
            _focus_row_nearest(layer, rows[row_idx + 1], _center_x(focused), reason)
        return True
    row = rows[row_idx]
    if focused not in row:
        _focus_row_nearest(layer, row, _center_x(focused), reason)
        return True
    member_idx = row.index(focused)
    step = 1 if key == Qt.Key.Key_Right else -1
    target_idx = member_idx + step
    if 0 <= target_idx < len(row):
        _set_focus(layer, row[target_idx], reason)
    return True


def _navigate_layer_section(
    layer: NavigationLayer,
    section: NavigationSection,
    key: int,
    focused: QWidget,
    reason: Qt.FocusReason,
) -> bool:
    if _safe_navigate(section, key, focused):
        _record_active_focus(layer, QApplication.focusWidget())
        return True
    if key in _HOME_END:
        if key == Qt.Key.Key_Home:
            focus_layer_first(layer, reason=reason)
        else:
            _focus_layer_last(layer, reason=reason)
        return True
    if key in _TAB_KEYS:
        _cycle_layer_tab(layer, backward=key == Qt.Key.Key_Backtab, reason=reason)
        return True
    # An arrow declined at the section edge is consumed: a transient/modal
    # layer must never leak navigation to the layer/page underneath.
    return True


def _restore_focus_after_layer_removed(
    manager: NavigationManager,
    removed: NavigationNode,
) -> bool:
    return restore_focus_after_node_removed(manager, removed)


def prune_stale_navigation_layers(
    manager: NavigationManager,
    *,
    restore_focus: bool = True,
) -> list[NavigationNode]:
    """Deprecated wrapper over the canonical stale-layer pruning."""
    return prune_stale_layers(manager, restore_focus=restore_focus)


def restore_focus_after_layer_removed(
    manager: NavigationManager,
    removed: NavigationNode,
) -> bool:
    return restore_focus_after_node_removed(manager, removed)


def schedule_layer_focus_reclaim(
    manager: NavigationManager,
    layer: NavigationNode,
) -> None:
    schedule_node_focus_reclaim(manager, layer)


def dispatch_legacy_layer_key(
    manager: NavigationManager,
    event: QEvent,
    key: int,
    layer: NavigationLayer,
) -> bool:
    """Private adapter: L1 ``NavigationLayer`` dispatch (sections/rows/trial)."""
    _ = event
    focused = QApplication.focusWidget()
    if isinstance(focused, QWidget):
        _record_active_focus(layer, focused)

    if key == Qt.Key.Key_Escape and layer.kind in TRANSIENT_LAYER_KINDS:
        manager.pop_layer(layer)
        return True

    section = layer.section
    layer_extra = layer.extra_keys
    section_extra = _section_extra_keys(section)
    inside = focused is not None and _widget_inside_layer(layer, focused)

    if key in _NAV_KEYS:
        if not inside or focused is None:
            focus_layer_first(layer, reason=manager.current_focus_reason())
            return True
        reason = manager.current_focus_reason()
        if section is not None:
            return _navigate_layer_section(layer, section, key, focused, reason)
        if _should_trial_dispatch_focus(focused, key):
            try:
                from .navigation_sections import ToolbarRowsSection

                if ToolbarRowsSection._widget_handles(key, focused):
                    if key in (Qt.Key.Key_Left, Qt.Key.Key_Right) and (
                        ToolbarRowsSection._caret_at_boundary(key, focused)
                    ):
                        logger.debug("navigation layer caret boundary yields row move")
                    else:
                        return True
            except Exception:
                logger.debug("navigation layer trial-dispatch skipped", exc_info=True)
        _navigate_layer_rows(layer, key, focused, reason)
        if nav_debug_enabled():
            nav_debug(
                "[nav-layer] key=%s layer=%s focus=%s",
                _key_name(key),
                layer.layer_id,
                widget_label(QApplication.focusWidget()),
            )
        return True

    if key in layer_extra or key in section_extra:
        if section is not None and inside and focused is not None:
            if _safe_navigate(section, key, focused):
                _record_active_focus(layer, QApplication.focusWidget())
                return True
        if key in _ACTIVATION_KEYS:
            return False
        if key in layer_extra:
            return True
        return False

    return False


def dispatch_layer_key(
    manager: NavigationManager,
    event: QEvent,
    key: int,
) -> bool | None:
    """Deprecated wrapper over the canonical stack dispatch."""
    from .navigation_model import dispatch_canonical_key

    return dispatch_canonical_key(manager, event, key)


__all__ = ["LAYER_KINDS", "NavigationLayer", "TRANSIENT_LAYER_KINDS"]
