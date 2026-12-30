"""Compatibility shim: canonical lifecycle lives in ui.surfaces.lifecycle."""
from sli_ui_toolkit.ui.surfaces.host import (
    _SurfaceNavigationSection,
    _is_alive_and_enabled,
    _is_declared_flyout_sibling,
    _is_flyout_widget,
    _is_toolkit_button,
    first_focusable,
    nearest_focusable,
    should_restore_host_focus,
)
from sli_ui_toolkit.ui.surfaces.lifecycle import _FlyoutLifecycleApi

_FlyoutNavigationSection = _SurfaceNavigationSection

__all__ = [
    "_FlyoutLifecycleApi",
    "_FlyoutNavigationSection",
    "_is_alive_and_enabled",
    "_is_declared_flyout_sibling",
    "_is_flyout_widget",
    "_is_toolkit_button",
    "first_focusable",
    "nearest_focusable",
    "should_restore_host_focus",
]
