"""BaseFlyout — thin compatibility subclass of the canonical :class:`Surface`.

Keeps only the flyout-specific content builder; substrate, placement,
lifecycle, focus, fade, navigation layers and painting live on
``sli_ui_toolkit.ui.surfaces`` (:class:`Surface`, :class:`SurfaceHost`,
:class:`SurfaceManager`).

Folder split stays importable for compatibility: ``style.py``, ``placement.py``,
``lifecycle.py``, ``animation.py``, ``contract.py``, ``geometry.py`` and
``debug.py`` are thin re-export shims over the canonical surface modules.
"""

from __future__ import annotations

from typing import ClassVar

from sli_ui_toolkit.ui.inspector.spec import InspectSpec, SpecField
from sli_ui_toolkit.ui.surfaces.surface import Surface

from .builder import _FlyoutBuilderApi


class BaseFlyout(_FlyoutBuilderApi, Surface):
    """In-window flyout shell (canonical :class:`Surface` + builder)."""

    inspect_spec: ClassVar[InspectSpec]
    widget_descriptor: ClassVar[WidgetDescriptor]

    SHADOW_RADIUS = 8
    CONTENT_RADIUS = 8

    def __init__(
        self,
        parent=None,
        *,
        attach_overlay: bool = True,
        pinned: bool = False,
    ):
        super().__init__(parent, attach_overlay=attach_overlay, pinned=pinned)


BaseFlyout.inspect_spec = InspectSpec(
    family="BaseFlyout",
    state=(
        SpecField("pinned", "pinned"),
        SpecField("flyout_group", "flyout_group"),
        SpecField("anchor", "_anchor_widget", private=True),
        SpecField("fade_opacity", "_fade_opacity_proxy", private=True),
        SpecField("visible", "isVisible"),
    ),
    token_family=("surface.background", "flyout.border", "shadow.color", "separator.color"),
    docs="docs/user/FLYOUT_SYSTEM.md",
)

from sli_ui_toolkit.ui.widget_descriptor import InspectSection, WidgetDescriptor

BaseFlyout.widget_descriptor = WidgetDescriptor(
    family=BaseFlyout.inspect_spec.family,
    inspect=InspectSection(
        config=getattr(BaseFlyout.inspect_spec, "config", ()),
        state=BaseFlyout.inspect_spec.state,
        token_family=getattr(BaseFlyout.inspect_spec, "token_family", ()),
        regions=getattr(BaseFlyout.inspect_spec, "regions", False),
        layers=getattr(BaseFlyout.inspect_spec, "layers", False),
        docs=getattr(BaseFlyout.inspect_spec, "docs", ""),
        preview_seed=getattr(BaseFlyout.inspect_spec, "preview_seed", None),
        apply_config_refresh=getattr(BaseFlyout.inspect_spec, "apply_config_refresh", None),
    ),
)
