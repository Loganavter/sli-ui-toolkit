"""Host-run audit tooling: the UI diff, the keyboard-graph probe, and the
widget inspector extension API.

Nothing under the ``ui_compare``/``nav_probe`` modules is imported by
``sli_ui_toolkit.widgets`` or ``sli_ui_toolkit.ui``: these tools drive a
*running* host window (``nav_probe``) or compare two captured builds of one
(``ui_compare`` and its CLI, ``ui_diff``), so the runtime UI pays nothing for
them.

- ``ui_compare`` / ``ui_diff`` compare two builds of the same interface: a
  page-level pixel summary and a per-widget verdict (geometry, text, state,
  visibility, icon presence, font size, painted colours, ink share).
  Requires ``numpy`` and, when comparing images, either ``cv2`` or ``Pillow``
  (``pip install sli-ui-toolkit[devtools]``).
- ``nav_probe`` presses real keys on a host window and classifies every
  landing against the navigation contract in ``docs/dev/NAVIGATION.md``.
- ``nav_monkey`` composes stateful key/mouse/wheel scenarios and a seeded
  random monkey over a host window, judged after quiescence by the same
  classifier a host can replay from its seed; ``nav_layout`` snapshots the
  window's 2D controls (rects, visible/unoccluded sample points, rows/columns,
  directional neighbours, occluders) for geometry-aware sampling and arrow
  consistency checks.
- The inspector exports below are the documented extension API for host
  apps that register widget families or embed the inspector window; they are
  loaded lazily on first access so importing the audit tools stays cheap and
  ``sli_ui_toolkit.widgets`` never imports this package.

Both audit tools are host-agnostic: page names, per-page tolerances, the
navigation map and the scenarios stay in the host application and arrive as
data.
"""

from __future__ import annotations

import importlib
from typing import Any

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "FieldKind": ("sli_ui_toolkit.ui.inspector.contract", "FieldKind"),
    "InspectField": ("sli_ui_toolkit.ui.inspector.contract", "InspectField"),
    "InspectLayer": ("sli_ui_toolkit.ui.inspector.contract", "InspectLayer"),
    "InspectRegion": ("sli_ui_toolkit.ui.inspector.contract", "InspectRegion"),
    "InspectSpec": ("sli_ui_toolkit.ui.inspector.spec", "InspectSpec"),
    "InspectorController": (
        "sli_ui_toolkit.ui.inspector.controller",
        "InspectorController",
    ),
    "InspectorWindow": ("sli_ui_toolkit.ui.inspector.view", "InspectorWindow"),
    "SpecField": ("sli_ui_toolkit.ui.inspector.spec", "SpecField"),
    "WidgetInspection": ("sli_ui_toolkit.ui.inspector.contract", "WidgetInspection"),
    "docs_for": ("sli_ui_toolkit.ui.inspector.spec", "docs_for"),
    "from_getters": ("sli_ui_toolkit.ui.inspector.extract", "from_getters"),
    "from_qt_props": ("sli_ui_toolkit.ui.inspector.extract", "from_qt_props"),
    "inspect_widget": ("sli_ui_toolkit.ui.inspector.registry", "inspect_widget"),
    "register_family": ("sli_ui_toolkit.ui.inspector.registry", "register_family"),
    "registered_families": (
        "sli_ui_toolkit.ui.inspector.registry",
        "registered_families",
    ),
}

__all__ = [
    "FieldKind",
    "InspectField",
    "InspectLayer",
    "InspectRegion",
    "InspectSpec",
    "InspectorController",
    "InspectorWindow",
    "SpecField",
    "WidgetInspection",
    "docs_for",
    "from_getters",
    "from_qt_props",
    "inspect_widget",
    "register_family",
    "registered_families",
]


def __getattr__(name: str) -> Any:
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = target
    value = getattr(importlib.import_module(module_name), attr_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
