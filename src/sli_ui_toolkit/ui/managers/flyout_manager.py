"""FlyoutManager compatibility adapter over :class:`SurfaceManager`.

The canonical surface manager lives in :mod:`sli_ui_toolkit.ui.surfaces`.
This module keeps the historical import path and API working: the singleton
delegates every manager operation (and attribute access, including tests and
legacy hosts that inspect ``_registered_flyouts``/``_active_flyout``) to the
canonical :class:`SurfaceManager` singleton.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QObject



class FlyoutManager(QObject):
    """Compatibility proxy for :class:`SurfaceManager`."""

    _instance: Optional["FlyoutManager"] = None

    def __init__(self):
        super().__init__()
        from sli_ui_toolkit.ui.surfaces.manager import SurfaceManager

        self._target = SurfaceManager.get_instance()

    @classmethod
    def get_instance(cls) -> "FlyoutManager":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __getattr__(self, name: str):
        target = self.__dict__.get("_target")
        if target is None:
            raise AttributeError(name)
        return getattr(target, name)

    def __setattr__(self, name: str, value) -> None:
        if name == "_target":
            super().__setattr__(name, value)
            return
        target = self.__dict__.get("_target")
        if target is not None:
            setattr(target, name, value)
        else:
            super().__setattr__(name, value)

    def set_show_policy(self, policy) -> None:
        return self._target.set_show_policy(policy)

    def show_policy(self):
        return self._target.show_policy()

    def set_layer_stack(self, layer_stack) -> None:
        return self._target.set_layer_stack(layer_stack)

    def layer_stack(self):
        return self._target.layer_stack()

    def link(self, parent, child) -> None:
        return self._target.link(parent, child)

    def unlink(self, parent, child) -> None:
        return self._target.unlink(parent, child)

    def linked_children(self, parent):
        return self._target.linked_children(parent)

    def register_flyout(self, flyout) -> None:
        return self._target.register_flyout(flyout)

    def unregister_flyout(self, flyout) -> None:
        return self._target.unregister_flyout(flyout)

    def request_show(self, flyout) -> bool:
        return self._target.request_show(flyout)

    def request_hide(self, flyout) -> None:
        return self._target.request_hide(flyout)

    def ensure_overlay_stacking(self, raised=None) -> None:
        return self._target.ensure_overlay_stacking(raised=raised)

    def close_all(self, *, window=None, passive: bool = False) -> None:
        return self._target.close_all(window=window, passive=passive)

    def close_if_outside(self, global_pos) -> bool:
        return self._target.close_if_outside(global_pos)

    def is_flyout_active(self, flyout) -> bool:
        return self._target.is_flyout_active(flyout)

    def get_active_flyout(self):
        return self._target.get_active_flyout()

    def eventFilter(self, obj, event):  # noqa: N802 — Qt API
        return self._target.eventFilter(obj, event)

    @staticmethod
    def _flyout_is_closing(flyout) -> bool:
        from sli_ui_toolkit.ui.surfaces.manager import SurfaceManager

        return SurfaceManager._flyout_is_closing(flyout)


__all__ = ["FlyoutManager"]
