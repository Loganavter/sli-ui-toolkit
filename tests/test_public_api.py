from __future__ import annotations

import importlib
import subprocess
import sys

import pytest


def test_top_level_imports():
    mod = importlib.import_module("sli_ui_toolkit")
    for name in mod.__all__:
        assert hasattr(mod, name), f"sli_ui_toolkit.__all__ lists {name!r} but attribute is missing"


def test_widgets_imports():
    mod = importlib.import_module("sli_ui_toolkit.widgets")
    for name in mod.__all__:
        assert hasattr(mod, name), f"sli_ui_toolkit.widgets.__all__ lists {name!r} but attribute is missing"


def test_subpackages_importable():
    for path in (
        "sli_ui_toolkit.theme",
        "sli_ui_toolkit.icons",
        "sli_ui_toolkit.i18n",
        "sli_ui_toolkit.config",
        "sli_ui_toolkit.palettes",
        "sli_ui_toolkit.style",
    ):
        importlib.import_module(path)


def test_style_module_exports():
    import sli_ui_toolkit
    from sli_ui_toolkit import style

    for name in ("WidgetStyleTokens", "read_widget_style", "update_widget_style", "icon_size_qsize"):
        assert hasattr(style, name), f"sli_ui_toolkit.style missing {name!r}"

    # Top-level re-exports must be the same objects as the canonical module.
    assert sli_ui_toolkit.WidgetStyleTokens is style.WidgetStyleTokens
    assert sli_ui_toolkit.read_widget_style is style.read_widget_style
    assert sli_ui_toolkit.update_widget_style is style.update_widget_style


def test_theme_refresh_and_lazy_icon_exports():
    import sli_ui_toolkit
    from sli_ui_toolkit import icons, theme, widgets
    from sli_ui_toolkit.ui import widgets as ui_widgets
    from sli_ui_toolkit.ui.managers import theme_manager
    from sli_ui_toolkit.ui.widgets import themed

    assert hasattr(icons, "lazy_icon")
    assert ui_widgets.ThemedContainer is themed.ThemedContainer
    assert widgets.ThemedContainer is themed.ThemedContainer
    assert sli_ui_toolkit.ThemedContainer is themed.ThemedContainer
    assert ui_widgets.refresh_theme_subtree is theme_manager.refresh_theme_subtree
    assert widgets.refresh_theme_subtree is theme_manager.refresh_theme_subtree
    assert theme.refresh_theme_subtree is theme_manager.refresh_theme_subtree
    assert sli_ui_toolkit.refresh_theme_subtree is theme_manager.refresh_theme_subtree


# `__all__` is the advertised surface: `from ... import *` and the catalogue both trust it,
# so a listed name that no module defines fails only when someone resolves it, and a public
# widget missing from it silently disappears from the advertised surface. Both drifts are
# invisible to a plain `hasattr` check of the module, which is why they are pinned here.
PUBLIC_SURFACE_MODULES = (
    "sli_ui_toolkit",
    "sli_ui_toolkit.widgets",
    "sli_ui_toolkit.style",
    "sli_ui_toolkit.managers",
    "sli_ui_toolkit.theme",
    "sli_ui_toolkit.icons",
    "sli_ui_toolkit.workers",
    "sli_ui_toolkit.services",
    # Not a public entry point, but `widgets` re-exports its members wholesale and hosts
    # import sub-widgets from it, so its `__all__` is held to the same contract.
    "sli_ui_toolkit.ui.widgets.composite",
)


@pytest.mark.parametrize("module_name", PUBLIC_SURFACE_MODULES)
def test_all_names_resolve(module_name):
    module = importlib.import_module(module_name)
    names = getattr(module, "__all__", None)
    assert names, f"{module_name} does not declare __all__"
    missing = [name for name in names if not hasattr(module, name)]
    assert not missing, f"{module_name}.__all__ lists names that do not resolve: {missing}"


@pytest.mark.parametrize("module_name", PUBLIC_SURFACE_MODULES)
def test_star_import_resolves_in_a_fresh_interpreter(module_name):
    # A fresh interpreter proves the module's own import graph is complete, not just the
    # classes this test process happened to touch first.
    result = subprocess.run(
        [sys.executable, "-c", f"from {module_name} import *"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"from {module_name} import * failed:\n{result.stderr}"


def test_navigation_public_surface_is_canonical_only():
    import sli_ui_toolkit.managers as managers
    import sli_ui_toolkit.ui.managers as ui_managers
    import sli_ui_toolkit.widgets as widgets

    canonical = (
        "NavigationManager",
        "NavigationNode",
        "NavigationRegion",
        "NavigationControl",
        "ControlCapability",
        "declare_control_capabilities",
        "focus_reason",
        "accepts_keyboard_focus",
        "group_visual_rows",
        "resolve_keyboard_focus",
    )
    retained_bindings = (
        "bind_flyout",
        "bind_group_flyout",
        "bind_auto_preview",
        "as_nav_row",
    )
    legacy = (
        "NavigationSection",
        "NavigationLayer",
        "ToolbarRowsSection",
        "AutoNavigationSection",
        "IconListNavSection",
        "NavRowBuilder",
        "register_navigation",
        "declare_navigation_rows",
        "declare_toolbar_navigation",
        "auto_navigation",
    )
    for name in canonical:
        assert hasattr(managers, name), f"managers missing canonical {name}"
        assert name in managers.__all__ or name == "resolve_keyboard_focus"
    for name in retained_bindings:
        assert hasattr(managers, name), f"managers missing retained helper {name}"
        assert name in managers.__all__
    for name in ("NavigationManager", "NavigationNode", "NavigationRegion", "NavigationControl", "ControlCapability", "declare_control_capabilities", "bind_flyout", "bind_group_flyout", "bind_auto_preview", "as_nav_row"):
        assert name in widgets.__all__
        assert hasattr(widgets, name)
    for name in legacy:
        assert not hasattr(managers, name), f"managers still exports legacy {name}"
        assert not hasattr(ui_managers, name), f"ui.managers still exports legacy {name}"
        assert name not in managers.__all__
        assert name not in ui_managers.__all__
        assert name not in widgets.__all__


def test_surface_panel_is_an_advertised_widgets_export():
    # docs/user/API_CATALOG.md sells `SurfacePanel` as a `sli_ui_toolkit.widgets` entry and
    # hosts already import it through that path; the `__all__` entry is what makes the claim
    # true for star-import and doc-driven consumers, so the two must not drift apart again.
    widgets = importlib.import_module("sli_ui_toolkit.widgets")
    assert "SurfacePanel" in widgets.__all__
    assert widgets.SurfacePanel.__name__ == "SurfacePanel"


# Hosts used to reach these through internal `sli_ui_toolkit.ui.*` paths (one host had 274
# such import lines); the public entry points re-export the SAME object — a wrapper class or
# a copy would silently split isinstance checks and singleton lookups between the two paths.
PUBLIC_REEXPORT_IDENTITIES = (
    ("sli_ui_toolkit.managers", "connect_ui_metrics", "sli_ui_toolkit.ui.managers.ui_metrics"),
    (
        "sli_ui_toolkit.managers",
        "resolve_keyboard_focus",
        "sli_ui_toolkit.ui.managers.navigation_manager",
    ),
    ("sli_ui_toolkit.managers", "settle_layout", "sli_ui_toolkit.ui.layout_settle"),
    ("sli_ui_toolkit.managers", "PendingSettle", "sli_ui_toolkit.ui.pending_settle"),
    ("sli_ui_toolkit.managers", "settle_on_paint", "sli_ui_toolkit.ui.pending_settle"),
    ("sli_ui_toolkit.widgets", "paint_focus_ring", "sli_ui_toolkit.ui.widgets.atomic.focus_ring"),
    ("sli_ui_toolkit.widgets", "TextScrollArea", "sli_ui_toolkit.ui.widgets.composite"),
    ("sli_ui_toolkit.widgets", "WheelScrollPolicyMixin", "sli_ui_toolkit.ui.widgets.helpers"),
    ("sli_ui_toolkit.widgets", "BaseDialog", "sli_ui_toolkit.ui.dialogs"),
    ("sli_ui_toolkit.widgets", "setup_dialog_scaffold", "sli_ui_toolkit.ui.dialogs"),
    ("sli_ui_toolkit.widgets", "auto_size_dialog", "sli_ui_toolkit.ui.dialogs"),
    (
        "sli_ui_toolkit.widgets",
        "ToolkitDragDropService",
        "sli_ui_toolkit.ui.services.dragdrop_service",
    ),
    ("sli_ui_toolkit.widgets", "attach_in_window_widget", "sli_ui_toolkit.ui.in_window_surface"),
    ("sli_ui_toolkit.widgets", "configure_popup_widget", "sli_ui_toolkit.ui.popup_surface"),
    (
        "sli_ui_toolkit.widgets",
        "bind_popup_transient_parent",
        "sli_ui_toolkit.ui.popup_surface",
    ),
    (
        "sli_ui_toolkit.ui.widgets.composite",
        "TextScrollArea",
        "sli_ui_toolkit.ui.widgets.composite",
    ),
)


@pytest.mark.parametrize(
    ("public_module", "name", "source_module"),
    PUBLIC_REEXPORT_IDENTITIES,
    ids=[f"{name}@{module}" for module, name, _source in PUBLIC_REEXPORT_IDENTITIES],
)
def test_public_reexports_the_internal_object(public_module, name, source_module):
    public = importlib.import_module(public_module)
    source = importlib.import_module(source_module)
    assert name in public.__all__, f"{public_module}.__all__ does not advertise {name!r}"
    assert getattr(public, name) is getattr(source, name), (
        f"{public_module}.{name} is not the same object as {source_module}.{name}"
    )


@pytest.mark.parametrize(
    ("public_module", "name", "_source"),
    PUBLIC_REEXPORT_IDENTITIES,
    ids=[f"{name}@{module}" for module, name, _source in PUBLIC_REEXPORT_IDENTITIES],
)
def test_public_reexport_star_import_resolves(public_module, name, _source):
    # A star import in a fresh interpreter is the shape the host migration uses. The child leaves with `os._exit`:
    # CPython + PySide6 can crash in interpreter FINALISATION (SIGSEGV inside `Py_FinalizeEx`, measured 2026-12-09 as
    # one `-11` in ~300 spawns under a loaded machine - the app answers the same class with `os._exit`). The claim this
    # test makes is the import, not the child's shutdown, so the child does not run one.
    result = subprocess.run(
        [sys.executable, "-c",
         f"from {public_module} import *\nassert {name!r} in dir()\nimport os; os._exit(0)"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, (
        f"from {public_module} import * did not provide {name!r}:\n{result.stderr}"
    )

