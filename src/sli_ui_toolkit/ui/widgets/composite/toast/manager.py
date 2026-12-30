"""Toast manager - id registry and anchor configuration over canonical surfaces.

Stacking, placement, z-order and deferred re-layout belong to
:class:`SurfaceManager` / :class:`SurfaceHost`; this manager only owns the
public id registry, width formula and anchor metadata.
"""

from __future__ import annotations

import shiboken6
from typing import Any, Iterable

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.ui.surfaces import SurfaceKind, SurfaceManager

from .notification import ToastAction, ToastNotification, _PROGRESS_UNSET


class ToastManager(QObject):
    def __init__(self, parent_window, image_label=None, *, alignment: str = "anchor"):
        """Manage toasts for *parent_window*, optionally anchored to *image_label*.

        ``alignment`` selects canonical stack placement: ``"anchor"`` (default)
        offsets from the anchor by ``spacing``, ``"center"`` centres each toast
        horizontally in the parent window and centres the stack block vertically.
        """
        host_parent = parent_window
        if host_parent is None and image_label is not None:
            if shiboken6.isValid(image_label):  # type: ignore[attr-defined]
                host_parent = image_label.window()
        if host_parent is None:
            raise ValueError("ToastManager requires an in-window parent widget")
        super().__init__(host_parent)
        self.parent_window = host_parent
        self.image_label = image_label
        self._next_id = 1
        self._toasts: dict[int, ToastNotification] = {}
        self.spacing = 10
        self._stack_alignment = str(alignment)
        self._surface_manager = SurfaceManager.get_instance()
        self._stack_token = self._surface_manager.register_surface_stack(
            SurfaceKind.TOAST,
            parent_window=self.parent_window,
            anchor_getter=lambda: self.image_label,
            spacing_getter=lambda: self.spacing,
            alignment_getter=lambda: self._stack_alignment,
        )
        self.destroyed.connect(self._on_destroyed)

    @property
    def stack_alignment(self) -> str:
        return self._stack_alignment

    @stack_alignment.setter
    def stack_alignment(self, value: str) -> None:
        self._stack_alignment = str(value)
        self._position_toasts()
        self._schedule_reposition()

    def _on_destroyed(self, *_args: object) -> None:
        manager = getattr(self, "_surface_manager", None)
        token = getattr(self, "_stack_token", None)
        if manager is not None and token is not None:
            manager.unregister_surface_stack(token)

    def set_anchor(self, image_label) -> None:
        """Repoint the anchor widget used for toast placement/sizing.

        Lets one shared ToastManager track whichever tab/widget is
        currently active instead of being permanently anchored to the
        widget it was constructed with.
        """
        if image_label is self.image_label:
            return
        self.image_label = image_label
        self._position_toasts()
        self._schedule_reposition()

    def show_toast(
        self,
        content,
        *,
        duration: int = 3000,
        actions: Iterable[ToastAction | QWidget | dict | tuple] | None = None,
        progress: int | None = None,
        success: bool = False,
    ) -> int:
        toast_id = self._next_id
        self._next_id += 1

        toast = ToastNotification(self.parent_window)
        toast._surface_stack_token = self._stack_token
        toast.setProperty("toastSuccess", bool(success))
        self._toasts[toast_id] = toast
        toast.destroyed.connect(lambda: self._toasts.pop(toast_id, None))
        toast.show_message(
            content,
            max_width=self._toast_max_width(),
            duration=duration,
            actions=actions,
            progress=progress,
        )
        self._position_toasts()
        self._schedule_reposition()
        return toast_id

    def update_toast(
        self,
        toast_id: int,
        content=None,
        *,
        success: bool,
        duration: int = 3000,
        actions: Iterable[ToastAction | QWidget | dict | tuple] | None = None,
        progress: Any = _PROGRESS_UNSET,
    ) -> None:
        toast = self._toasts.get(toast_id)
        if toast is None:
            return
        if not shiboken6.isValid(toast):  # type: ignore[attr-defined]
            self._toasts.pop(toast_id, None)
            return
        if toast._closing:
            return
        toast.setProperty("toastSuccess", bool(success))
        toast.update_message(
            content,
            max_width=self._toast_max_width(),
            success=success,
            duration=duration,
            actions=actions,
            progress=progress,
        )
        if not toast.isVisible():
            toast.show()
        self._position_toasts()
        self._schedule_reposition()

    def close_toast(self, toast_id: int) -> None:
        toast = self._toasts.get(toast_id)
        if toast is None:
            return
        if not shiboken6.isValid(toast):  # type: ignore[attr-defined]
            self._toasts.pop(toast_id, None)
            return
        # No pop here: destroyed->pop is the single registry exit.
        toast.hide_and_close()

    def _toast_max_width(self) -> int:
        if self.image_label is not None and shiboken6.isValid(self.image_label):  # type: ignore[attr-defined]
            anchor_width = self.image_label.width()
            if anchor_width > 0:
                return max(260, int(anchor_width * 0.42))
        if self.parent_window is not None and shiboken6.isValid(self.parent_window):  # type: ignore[attr-defined]
            parent_width = self.parent_window.width()
            if parent_width > 0:
                return max(260, int(parent_width * 0.35))
        return 360

    def _position_toasts(self) -> None:
        self._surface_manager.layout_surface_stack(self._stack_token)

    def _schedule_reposition(self) -> None:
        self._surface_manager.schedule_surface_stack(self._stack_token)

    def _position_toast(self, toast: ToastNotification) -> None:
        del toast
        self._position_toasts()
