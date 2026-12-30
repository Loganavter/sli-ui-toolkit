"""Explicit navigation layer stack for ``NavigationManager``.

A layer is a transient surface that owns navigation keys while it is the top
live entry of the stack: popup, flyout, menu, combo dropdown or modal overlay.
The page/dialog stays in the base layer (registered sections); inline
expansions add content to that base layer instead of pushing a layer.

The module owns the public descriptor ``NavigationLayer``, the kind policy
constants and the dispatch/focus helpers the manager calls from its event
filter.  It has no dependency on the manager at import time, so the manager can
import it directly and ``navigation_sections`` can keep importing the manager.
"""

from __future__ import annotations

import builtins
import logging
from collections.abc import Callable, Iterable, Sequence
from typing import TYPE_CHECKING, Any

import shiboken6
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import QApplication, QWidget

from .nav_rows import accepts_keyboard_focus, group_visual_rows, is_scroll_pane
from .navigation_debug import _key_name, nav_debug, nav_debug_enabled, widget_label

if TYPE_CHECKING:
    from .navigation_manager import NavigationManager, NavigationSection

logger = logging.getLogger(__name__)

#: Layer kinds with a declared keyboard policy.  ``popup``, ``flyout``,
#: ``menu`` and ``combo`` are transient surfaces: edges consume arrows, Tab
#: cycles inside the owner, Escape pops the layer.  ``modal`` adds the same
#: focus blocking as a modal section.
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


class NavigationLayer:
    """Descriptor of one explicit navigation layer.

    Minimal constructor::

        NavigationLayer(owner, kind="popup")

    ``owner`` is the QWidget subtree the layer guards.  Without ``section`` or
    ``rows`` the layer walks the owner's visible, enabled keyboard-focusable
    descendants using the same visual-row geometry as ``AutoNavigationSection``
    (rows by centre-y, x-sorted inside a row).  Hosts may pass:

    - ``section=``: an explicit ``NavigationSection`` whose ``owns``/``navigate``/
      ``focus_first``/``focus_last`` implement the layer walk;
    - ``rows=``: a list or callable returning row widgets/controls (same row
      scan as ``ToolbarRowsSection`` without dispatching navigation keys to
      the focused widget's ``keyPressEvent``);
    - ``opener=``/``saved_focus=``: explicit focus restored on pop.  When both
      are omitted the manager captures the current focus at push;
    - ``on_close=`` (alias ``close=``): callback run when the layer is popped,
      including Escape auto-pop;
    - ``extra_keys=``: keys the layer itself claims in addition to the standard
      navigation keys;
    - ``alive_check=``: optional predicate (taking the layer or no argument)
      that must also hold for the layer to count as alive;
    - ``name=``/``layer_id=`` (alias ``id=``): diagnostics labels.
    """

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
        self.owner = owner
        self.kind = kind_norm
        self.section = section
        self.rows = rows
        self.opener = opener if opener is not None else saved_focus
        self.saved_focus = saved_focus if saved_focus is not None else opener
        self.on_close = (
            on_close
            if on_close is not None
            else close if close is not None else close_callback
        )
        self.name = name or kind_norm
        self.layer_id = (
            layer_id
            or id
            or f"{kind_norm}:{type(owner).__name__}:{builtins.id(owner):x}"
        )
        self.extra_keys: frozenset[int] = frozenset(extra_keys)
        self.alive_check = alive_check if alive_check is not None else alive
        self.active_focus: QWidget | None = None

    @property
    def id(self) -> str:
        """Diagnostics id (alias of ``layer_id``)."""
        return self.layer_id

    @property
    def alive(self) -> bool:
        """Property alias of :meth:`is_alive` for diagnostics/readers."""
        return self.is_alive()

    def is_alive(self) -> bool:
        """True while the owner is a live, visible QWidget and ``alive_check`` passes."""
        if not _valid_widget(self.owner):
            return False
        try:
            if not self.owner.isVisible():
                return False
        except RuntimeError:
            return False
        if self.alive_check is not None:
            try:
                try:
                    ok = self.alive_check(self)
                except TypeError:
                    ok = self.alive_check()
            except Exception:
                return False
            if not ok:
                return False
        return True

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
    removed: NavigationLayer,
) -> bool:
    reason = manager.current_focus_reason()
    opener = removed.opener if removed.opener is not None else removed.saved_focus
    if _usable_focus_target(opener):
        assert isinstance(opener, QWidget)
        try:
            opener.setFocus(reason)
            _ensure_visible(opener)
            return True
        except RuntimeError:
            logger.debug("navigation layer opener restore skipped", exc_info=True)
    stack = manager._navigation_layers
    if stack:
        previous = stack[-1]
        active = previous.active_focus
        if (
            _usable_focus_target(active)
            and isinstance(active, QWidget)
            and _widget_inside_layer(previous, active)
        ):
            try:
                active.setFocus(reason)
                _ensure_visible(active)
                return True
            except RuntimeError:
                logger.debug("navigation layer previous-focus restore skipped", exc_info=True)
        if focus_layer_first(previous, reason=reason):
            return True
    return False


def prune_stale_navigation_layers(
    manager: NavigationManager,
    *,
    restore_focus: bool = True,
) -> list[NavigationLayer]:
    """Drop layers whose owner is gone/hidden (or whose alive check fails)."""
    stack = manager._navigation_layers
    if not stack:
        return []
    removed: list[NavigationLayer] = []
    kept: list[NavigationLayer] = []
    for layer in stack:
        if layer.is_alive():
            kept.append(layer)
        else:
            removed.append(layer)
    if not removed:
        return []
    old_top = stack[-1]
    stack[:] = kept
    if any(layer is old_top for layer in removed):
        manager._layer_reclaim_pending = False
        if restore_focus:
            _restore_focus_after_layer_removed(manager, old_top)
    if not stack and not manager._sections:
        manager._uninstall_event_filter()
    return removed


def restore_focus_after_layer_removed(
    manager: NavigationManager,
    removed: NavigationLayer,
) -> bool:
    return _restore_focus_after_layer_removed(manager, removed)


def schedule_layer_focus_reclaim(
    manager: NavigationManager,
    layer: NavigationLayer,
) -> None:
    """Pull focus back into the top layer after a foreign FocusIn (deferred)."""
    if manager._layer_reclaim_pending:
        return
    manager._layer_reclaim_pending = True

    def _reclaim() -> None:
        manager._layer_reclaim_pending = False
        try:
            if not shiboken6.isValid(manager):  # type: ignore[attr-defined]
                return
        except Exception:
            return
        stack = manager._navigation_layers
        if not stack or stack[-1] is not layer:
            return
        if not layer.is_alive():
            prune_stale_navigation_layers(manager)
            return
        focused = QApplication.focusWidget()
        if isinstance(focused, QWidget):
            try:
                if focused.window() is not layer.owner.window():
                    return
            except RuntimeError:
                return
            if _widget_inside_layer(layer, focused):
                return
        reason = manager.current_focus_reason()
        active = layer.active_focus
        if (
            _usable_focus_target(active)
            and isinstance(active, QWidget)
            and _widget_inside_layer(layer, active)
        ):
            try:
                active.setFocus(reason)
                _ensure_visible(active)
                return
            except RuntimeError:
                logger.debug("navigation layer reclaim focus skipped", exc_info=True)
        if not focus_layer_first(layer, reason=reason):
            _focus_layer_last(layer, reason=reason)

    try:
        QTimer.singleShot(0, _reclaim)
    except Exception:
        manager._layer_reclaim_pending = False


def dispatch_layer_key(
    manager: NavigationManager,
    event: QEvent,
    key: int,
) -> bool | None:
    """Route a KeyPress to the top layer, or return ``None`` when no layer is live."""
    prune_stale_navigation_layers(manager)
    stack = manager._navigation_layers
    if not stack:
        return None
    layer = stack[-1]
    _ = event
    focused = QApplication.focusWidget()
    if isinstance(focused, QWidget):
        _record_active_focus(layer, focused)

    if key == Qt.Key.Key_Escape and layer.kind in TRANSIENT_LAYER_KINDS:
        manager.pop_navigation_layer(layer)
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
