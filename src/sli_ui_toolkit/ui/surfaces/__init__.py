"""Canonical in-window surface primitive — public API.

One ``Surface`` widget substrate, one ``SurfaceManager`` (window-scoped
hosts, single app-wide event filter, z-order/layers, links, dismissal), one
``SurfaceHost`` per top-level window (overlay binding, painting/fade/focus
services). Policies and anchors are frozen data objects.
"""

from sli_ui_toolkit.ui.surfaces.anchor import SurfaceAnchor, SurfacePlacement
from sli_ui_toolkit.ui.surfaces.host import SurfaceHost
from sli_ui_toolkit.ui.surfaces.manager import SurfaceManager
from sli_ui_toolkit.ui.surfaces.policy import (
    DEFAULT_DISMISS_TRIGGERS,
    DismissTrigger,
    SurfaceFocus,
    SurfaceKind,
    SurfacePolicy,
    SurfacePolicyDefaults,
)
from sli_ui_toolkit.ui.surfaces.surface import Surface

__all__ = [
    "DEFAULT_DISMISS_TRIGGERS",
    "DismissTrigger",
    "Surface",
    "SurfaceAnchor",
    "SurfaceFocus",
    "SurfaceHost",
    "SurfaceKind",
    "SurfaceManager",
    "SurfacePlacement",
    "SurfacePolicy",
    "SurfacePolicyDefaults",
]
