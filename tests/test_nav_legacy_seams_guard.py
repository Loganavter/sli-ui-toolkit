"""Guard: legacy navigation seams stay deleted; one canonical surface only.

L2c removed the legacy section protocol/registry, graph declaration, extra-key
opt-in, modal registration ceiling, custom section navigate hooks, duck-typed
row/sub-target hooks and L1 layer aliases. Navigation is declared ONLY through
the canonical model in ``ui/managers/navigation_model.py``
(``NavigationNode`` -> ``NavigationRegion`` -> ``NavigationControl`` +
``ControlCapability``).

This AST guard fails if any removed seam name, legacy module, custom navigate
method, extra_keys keyword/attribute, or modal section call reappears in
``src/sli_ui_toolkit``. Arrow-accepting keyPressEvent/eventFilter handlers are
separately rejected by ``tests/test_nav_arrow_owner_guard.py`` (empty
allowlist).
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = ROOT / "src" / "sli_ui_toolkit"

#: Name -> why it is forbidden in toolkit source.
FORBIDDEN_SEAMS = {
    "NavigationSection": "legacy section protocol/registry",
    "NavigationLayer": "deprecated L1 layer subclass/params",
    "ToolbarRowsSection": "legacy toolbar rows section adapter",
    "AutoNavigationSection": "legacy auto-rows section adapter",
    "IconListNavSection": "legacy sidebar list section adapter",
    "NavSubTarget": "legacy duck-typed sub-target",
    "NavRowBuilder": "legacy row builder adapter",
    "declare_graph": "legacy registration-order graph",
    "should_intercept": "legacy extra_keys dispatch probe",
    "focus_section_for_owner": "legacy by-identity section focus",
    "register_navigation": "legacy WidgetDescriptor.navigation bridge",
    "declare_navigation_rows": "legacy rows facade",
    "declare_toolbar_navigation": "legacy toolbar facade",
    "auto_navigation": "legacy auto navigation facade",
    "push_navigation_layer": "deprecated L1 layer alias",
    "pop_navigation_layer": "deprecated L1 layer alias",
    "top_navigation_layer": "deprecated L1 layer alias",
    "extra_keys": "legacy extra-key opt-in",
    "nav_rows": "legacy duck-typed row provider",
    "nav_sub_targets": "legacy duck-typed sub-target provider",
    "nav_sub_target_handles_key": "legacy sub-target key handler",
    "arrow_gate_open": "legacy duck-typed arrow gate",
    "value_control_is_editing": "legacy duck-typed edit gate",
    "link_below": "legacy single-side flyout link",
    "unlink_below": "legacy single-side flyout unlink",
    "extension_below": "legacy single-side lookup",
    "bind_preview": "legacy bind_flyout alias",
}

FORBIDDEN_MANAGER_METHODS = frozenset(
    {
        "register",
        "unregister",
        "declare_graph",
        "should_intercept",
        "focus_section_for_owner",
        "navigation_layers",
        "top_navigation_layer",
        "push_navigation_layer",
        "pop_navigation_layer",
        "link_below",
        "unlink_below",
        "extension_below",
        "bind_preview",
    }
)

FORBIDDEN_MODULES = (
    "ui/managers/navigation_sections.py",
    "ui/managers/navigation_layers.py",
    "ui/managers/navigation_descriptor.py",
)


def _module_id(path: Path, root: Path) -> str:
    rel = path.relative_to(root).with_suffix("")
    parts = list(rel.parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _call_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def _call_target_source(node: ast.Call) -> str:
    try:
        return ast.unparse(node.func)
    except Exception:
        return ""


def scan_source(source: str, module: str = "<string>") -> list[str]:
    """Return violations of the canonical-only navigation seam rule."""
    tree = ast.parse(source, filename=module)
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in FORBIDDEN_SEAMS:
                violations.append(
                    f"{module}:{node.lineno}: forbidden legacy seam name {node.name!r}"
                )
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if item.name == "navigate":
                            violations.append(
                                f"{module}:{item.lineno}: custom navigate() hook on {node.name}"
                            )
                        if item.name == "modal":
                            violations.append(
                                f"{module}:{item.lineno}: modal section property on {node.name}"
                            )
                        if node.name == "NavigationManager" and item.name in FORBIDDEN_MANAGER_METHODS:
                            violations.append(
                                f"{module}:{item.lineno}: legacy NavigationManager method {item.name}"
                            )
                        if item.name in FORBIDDEN_SEAMS:
                            violations.append(
                                f"{module}:{item.lineno}: forbidden legacy method {item.name}"
                            )
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_SEAMS:
            violations.append(
                f"{module}:{node.lineno}: forbidden legacy seam name {node.id!r}"
            )
        elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_SEAMS:
            violations.append(
                f"{module}:{node.lineno}: forbidden legacy attribute {node.attr!r}"
            )
        elif isinstance(node, ast.keyword) and node.arg in {"extra_keys"}:
            violations.append(
                f"{module}:{node.lineno}: forbidden legacy keyword {node.arg!r}"
            )
        elif isinstance(node, ast.Call):
            name = _call_name(node)
            target = _call_target_source(node)
            if name in FORBIDDEN_SEAMS and name != "extra_keys":
                violations.append(
                    f"{module}:{node.lineno}: forbidden legacy call {name}()"
                )
            if name in {"register", "unregister"}:
                lowered = target.lower()
                if any(token in lowered for token in ("navigation", "mgr", "manager")):
                    violations.append(
                        f"{module}:{node.lineno}: forbidden legacy registry call {target}.{name}()"
                    )
            for keyword in node.keywords:
                if (
                    keyword.arg == "modal"
                    and isinstance(keyword.value, ast.Constant)
                    and keyword.value.value is True
                    and (
                        "section" in target.lower()
                        or name in {"register", "declare_graph"}
                    )
                ):
                    violations.append(
                        f"{module}:{node.lineno}: modal=True section/registry declaration"
                    )
    return violations


def scan_package(root: Path = PACKAGE_ROOT) -> list[str]:
    violations: list[str] = []
    for path in sorted(root.rglob("*.py")):
        violations.extend(
            scan_source(
                path.read_text(encoding="utf-8"),
                _module_id(path, root),
            )
        )
    return violations


def test_legacy_navigation_modules_are_gone():
    for rel in FORBIDDEN_MODULES:
        assert not (PACKAGE_ROOT / rel).exists(), f"legacy module resurrected: {rel}"


def test_no_legacy_navigation_seams_in_source():
    assert scan_package() == []


def test_scanner_rejects_synthetic_legacy_seams():
    red_sources = {
        "section protocol": "class NavigationSection:\n    pass\n",
        "extra_keys attr": "class S:\n    extra_keys = frozenset()\n",
        "extra_keys keyword": "def f():\n    NavigationNode(o, extra_keys={1})\n",
        "declare_graph": "def f(mgr):\n    mgr.declare_graph([])\n",
        "custom navigate": "class S:\n    def navigate(self, key, widget):\n        return True\n",
        "modal section": (
            "def f():\n"
            "    NavigationManager.get_instance().register(owner, MySection(modal=True))\n"
        ),
        "nav_rows hook": "class W:\n    def nav_rows(self):\n        return []\n",
        "nav_sub_targets hook": "class W:\n    def nav_sub_targets(self):\n        return []\n",
        "manager register": "def f(mgr, owner, section):\n    mgr.register(owner, section)\n",
    }
    for label, source in red_sources.items():
        violations = scan_source(source, "synthetic.seam")
        assert violations, f"scanner did not reject synthetic {label}"
    green = (
        "from sli_ui_toolkit.managers import (NavigationControl, "
        "NavigationManager, NavigationRegion)\n"
        "def f(owner, cell):\n"
        "    NavigationManager.get_instance().declare_surface(\n"
        "        owner, [NavigationRegion(layout='rows', rows=[[NavigationControl(cell)]])],\n"
        "        kind='base')\n"
    )
    assert scan_source(green, "synthetic.clean") == []
