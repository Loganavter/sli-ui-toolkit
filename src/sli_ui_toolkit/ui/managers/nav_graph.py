"""Central focus-reason policy for navigation.

The legacy section graph snapshot/validator was removed with the legacy
navigation seams in L2c; canonical layers/regions/controls are the single
model (see ``navigation_model.py``).
"""

from __future__ import annotations

from PySide6.QtCore import Qt


def _try_import_manager():
    try:
        from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager

        return NavigationManager
    except Exception:
        return None


def focus_reason() -> Qt.FocusReason:
    """Central FocusReason policy — mouse vs keyboard.

    Mouse-initiated bootstrap (session picker click) → MouseFocusReason → no ring.
    Keyboard-initiated (Enter/arrow) → OtherFocusReason → ring.
    All setFocus() outside Button.focusInEvent should go through here.
    Delegates to NavigationManager.current_focus_reason() (breaking 4.0).
    """
    mgr_cls = _try_import_manager()
    if mgr_cls is not None:
        try:
            return mgr_cls.get_instance().current_focus_reason()
        except Exception:
            pass
    return Qt.FocusReason.OtherFocusReason


__all__ = ["focus_reason"]
