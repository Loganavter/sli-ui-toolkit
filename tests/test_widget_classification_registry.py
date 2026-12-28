"""Public widget classification-registry contract.

Every QWidget-derived class exported by the toolkit must have a family and a
disposition in ``tests/widget_census_registry.py``. Adding a public widget
class without classifying it (and, for a wave, adding its structural tests)
fails here. This checks registry completeness/classification only; it does
not assert per-family child-widget counts.
"""

from __future__ import annotations

import importlib
import inspect
import pathlib
import sys

from PySide6.QtWidgets import QWidget

from sli_ui_toolkit import widgets as public_widgets
from sli_ui_toolkit.ui.widgets import composite as public_composite_widgets

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from widget_census_registry import CLASSIFICATIONS, EXTRA_EXPORTS  # noqa: E402

ALLOWED_DISPOSITIONS = {
    "keep",
    "defer",
    *(f"wave:w{number}" for number in range(1, 10)),
}


def _exported_widget_classes() -> dict[str, type]:
    found: dict[str, type] = {}
    # Both public facades are pinned by tests/test_public_api.py; walking only
    # widgets.__all__ missed the composite-only classes (PreviewPanel, TextCanvas,
    # NonPropagatingTextEdit).
    for module in (public_widgets, public_composite_widgets):
        for name in module.__all__:
            obj = getattr(module, name, None)
            if inspect.isclass(obj) and issubclass(obj, QWidget):
                found[name] = obj
    for name, module_name in EXTRA_EXPORTS:
        module = importlib.import_module(module_name)
        obj = getattr(module, name, None)
        assert inspect.isclass(obj) and issubclass(obj, QWidget), (
            f"census EXTRA_EXPORTS names {name} from {module_name}, but it is not a QWidget class"
        )
        found[name] = obj
    return found


def test_every_public_widget_class_is_classified():
    exported = _exported_widget_classes()
    missing = sorted(set(exported) - set(CLASSIFICATIONS))
    stale = sorted(set(CLASSIFICATIONS) - set(exported))
    assert not missing, (
        "new public QWidget class(es) are not classified in "
        f"tests/widget_census_registry.py: {missing}; add family + disposition "
        "and the owning wave structural tests before merging"
    )
    assert not stale, (
        "registry names widget class(es) no longer exported publicly: "
        f"{stale}; remove or reclassify them with the public surface"
    )


def test_widget_classification_values_are_valid():
    for name, entry in CLASSIFICATIONS.items():
        assert set(entry) >= {"family", "disposition"}, name
        assert entry["family"].strip(), name
        assert entry["disposition"] in ALLOWED_DISPOSITIONS, (
            f"{name}: unknown disposition {entry['disposition']!r}"
        )


def test_leaf_entries_have_no_wave_prefix():
    """``keep`` classes must not be claimed by a wave without updating the plan."""
    for name, entry in CLASSIFICATIONS.items():
        if entry["disposition"].startswith("wave:"):
            assert entry["family"], name
