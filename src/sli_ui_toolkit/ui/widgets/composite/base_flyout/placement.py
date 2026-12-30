"""Compatibility shim: canonical placement lives in ui.surfaces.placement."""
from sli_ui_toolkit.ui.surfaces.host import has_navigable_content


class _FlyoutPlacementApi:
    """Legacy import facade for the shared navigable-content predicate."""

    @staticmethod
    def _has_navigable_content(root):
        return has_navigable_content(root)
