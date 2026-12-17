from sli_ui_toolkit.ui.widgets.buttons.button import Button, ButtonConfig, ButtonRow
from sli_ui_toolkit.ui.widgets.buttons.content import PixmapContent, RowsContent
from sli_ui_toolkit.ui.widgets.buttons.family import ButtonFamily
from sli_ui_toolkit.ui.widgets.buttons.button_group import ButtonGroup
from sli_ui_toolkit.ui.widgets.buttons.feedback import (
    DEFER_CLICK_AWAIT_RIPPLE,
    get_default_defer_click,
    get_default_underline_fade,
    get_ripple_duration_ms,
    set_default_defer_click,
    set_default_underline_fade,
    set_ripple_duration_ms,
)
from sli_ui_toolkit.ui.widgets.buttons.context import DrawContext
from sli_ui_toolkit.ui.widgets.buttons.layers import (
    BackgroundLayer,
    BorderLayer,
    BadgeLayer,
    ContentLayer,
    DividerLayer,
    OverlayPainterCallback,
    OverlayPainterLayer,
    RippleEffect,
    RippleLayer,
    StrikethroughLayer,
    UnderlineLayer,
)
from sli_ui_toolkit.ui.widgets.buttons.layers._base import Layer, outline_width
from sli_ui_toolkit.ui.widgets.buttons.layers.background import rounded_rect_path
from sli_ui_toolkit.ui.widgets.buttons.painter import default_layers
from sli_ui_toolkit.ui.widgets.buttons.regions import (
    ButtonRegion,
    CustomSplit,
    Divider,
    GridSplit,
    HorizontalSplit,
    RegionHandle,
    SingleRegionSplit,
    VerticalSplit,
)
from sli_ui_toolkit.ui.widgets.buttons.specs import (
    BehaviorSpec,
    ButtonSpec,
    ClickBehavior,
    LongPressBehavior,
    ShapeSpec,
    ToggleBehavior,
)
from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState
from sli_ui_toolkit.ui.widgets.buttons.variants import (
    CustomPalette,
    VariantSpec,
    derive_custom_palette,
    get_variant,
    register_variant,
    resolve_background,
    resolve_background_layers,
)

from sli_ui_toolkit.deprecations import (
    BUTTON_COMPAT_DEPRECATIONS,
    LEGACY_BUTTON_GROUP_NAMES,
    LEGACY_BUTTON_NAMES,
    LEGACY_BUTTON_SENTINELS,
    raise_missing_attribute,
    resolve_deprecated_attribute,
)

__all__ = [
    "BackgroundLayer",
    "BorderLayer",
    "BadgeLayer",
    "BehaviorSpec",
    "Button",
    "ButtonConfig",
    "ButtonFamily",
    "ButtonGroup",
    "ButtonRegion",
    "ButtonRow",
    "ButtonSpec",
    "ButtonState",
    "ClickBehavior",
    "ContentLayer",
    "CustomPalette",
    "CustomSplit",
    "DEFER_CLICK_AWAIT_RIPPLE",
    "Divider",
    "DividerLayer",
    "DrawContext",
    "GridSplit",
    "HorizontalSplit",
    "Layer",
    "LongPressBehavior",
    "OverlayPainterCallback",
    "OverlayPainterLayer",
    "PixmapContent",
    "RegionHandle",
    "RippleEffect",
    "RippleLayer",
    "RowsContent",
    "ShapeSpec",
    "SingleRegionSplit",
    "StrikethroughLayer",
    "ToggleBehavior",
    "UnderlineLayer",
    "VariantSpec",
    "VerticalSplit",
    "default_layers",
    "derive_custom_palette",
    "get_default_defer_click",
    "get_default_underline_fade",
    "get_ripple_duration_ms",
    "get_variant",
    "outline_width",
    "register_variant",
    "resolve_background",
    "resolve_background_layers",
    "rounded_rect_path",
    "set_default_defer_click",
    "set_default_underline_fade",
    "set_ripple_duration_ms",
]


def __getattr__(name: str):
    values = {
        **{legacy: Button for legacy in LEGACY_BUTTON_NAMES},
        **{legacy: ButtonGroup for legacy in LEGACY_BUTTON_GROUP_NAMES},
        **{legacy: Button for legacy in LEGACY_BUTTON_SENTINELS},
    }
    if name in values:
        return resolve_deprecated_attribute(
            module_name=__name__,
            name=name,
            registry=BUTTON_COMPAT_DEPRECATIONS,
            values=values,
            stacklevel=2,
        )
    raise_missing_attribute(__name__, name)
