"""Compatibility re-export of the canonical debug helper."""
from sli_ui_toolkit.ui.surfaces._debug import (
    FLYOUT_DEBUG_VARS,
    _flyout_debug,
    _flyout_debug_enabled,
    logger,
)

__all__ = ["FLYOUT_DEBUG_VARS", "_flyout_debug", "_flyout_debug_enabled", "logger"]
