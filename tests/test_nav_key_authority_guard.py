"""Guard: single key/Escape/focus authority and no widget base surfaces or legacy aliases.

``NavigationManager`` owns the one app-wide key/focus filter and
``ui/managers/navigation_model.py`` owns Escape; widgets declare explicit
split capabilities (``TEXT_CARET``, ``SELECTION_CURSOR``, ``DRILL_IN``,
``DECLARED_KEYS``, ``VALUE_EDIT``, ``ACTIVATION``, ``PAGE_SCROLL``) and never
call ``declare_surface(kind="base")`` from a widget. The two legacy overloaded
capability alias names are deleted, and explicit Up/Down ``DECLARED_KEYS``
widgets must opt in with ``allow_up_down=True`` and a documented allowlist
entry. The allowlists below are shrink-only.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from sli_ui_toolkit.gates.rules import (
    RULE_NAV_KEY_AUTHORITY,
    _app_names,
    _is_app_or_window_receiver,
    check_nav_key_authority,
)

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = ROOT / "src" / "sli_ui_toolkit"
WIDGET_ROOTS = (
    PACKAGE_ROOT / "ui" / "widgets",
    PACKAGE_ROOT / "ui" / "dialogs",
    PACKAGE_ROOT / "ui" / "windows" / "custom_title_bar",
)

PASSIVE_APP_FILTER_ALLOWLIST = {
    "ui/widgets/atomic/tooltips.py": "application ToolTip event interceptor (tooltip visibility only)",
    "ui/widgets/overlays/marquee_state.py": "marquee drag pointer state (mouse move/release only)",
    "ui/widgets/comboboxes/combo_box.py": "dropdown geometry/hide bookkeeping (no key consumption)",
    "ui/inspector/controller.py": "inspector pointer/resize/window-activation bookkeeping",
    "ui/managers/ui_font.py": "application font-change propagation",
    "ui/services/dragdrop_service.py": "drag/drop pointer coordination",
    "ui/widgets/helpers/editable_text.py": "shared outside-click pointer coordinator",
    "ui/widgets/helpers/hover_coordinator.py": "hover ownership pointer state",
    "ui/windows/custom_title_bar/widget.py": "title-bar CSD window-state geometry",
    "ui/windows/frameless/lifecycle.py": "frameless-window lifecycle geometry",
    "ui/surfaces/manager.py": "surface dismissal/deactivate/anchor geometry (passive, non-key)",
}

EXPLICIT_UP_DOWN_DECLARATIONS = {
    "InstancesCounterButton": (
        "explicit counter commands: Up adds an instance, Down removes one when allowed"
    ),
}


def _iter_sources(root: Path = PACKAGE_ROOT):
    for path in sorted(root.rglob("*.py")):
        if "_vendor" in path.parts:
            continue
        yield path, path.read_text(encoding="utf-8")


def _module_path(path: Path) -> str:
    return path.relative_to(PACKAGE_ROOT).with_suffix("").as_posix().replace("/", ".")


def _scan_key_authority(root: Path = PACKAGE_ROOT):
    findings = []
    for path, source in _iter_sources(root):
        tree = ast.parse(source, filename=str(path))
        display = path.relative_to(ROOT).as_posix()
        findings.extend(check_nav_key_authority(tree, source, display))
    return findings


def _widget_base_surface_findings(source: str, module: str = "<string>") -> list[str]:
    tree = ast.parse(source, filename=module)
    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name not in {"declare_surface", "declare_nav_surface", "push_layer"}:
            continue
        kind = None
        for keyword in node.keywords:
            if keyword.arg == "kind" and isinstance(keyword.value, ast.Constant):
                kind = keyword.value.value
        if name in {"declare_surface", "declare_nav_surface"} and kind in (None, "base"):
            violations.append(f"{module}:{node.lineno}: widget self-declares a base surface")
        elif name == "push_layer" and kind == "base":
            violations.append(f"{module}:{node.lineno}: widget pushes a base layer")
    return violations


def _legacy_capability_findings(source: str, module: str = "<string>") -> list[str]:
    tree = ast.parse(source, filename=module)
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in {"CARET", "IDLE_ARROWS"}:
            violations.append(f"{module}:{node.lineno}: legacy capability name {node.id}")
        elif isinstance(node, ast.Attribute) and node.attr in {"CARET", "IDLE_ARROWS"}:
            violations.append(f"{module}:{node.lineno}: legacy capability attribute {node.attr}")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value in {"caret", "idle-arrows"}:
                violations.append(f"{module}:{node.lineno}: legacy capability value {node.value!r}")
    return violations


def _keyword_attr_names(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Attribute):
            names.add(sub.attr)
        elif isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            names.add(sub.value)
    return names


def _up_down_declaration_findings(
    source: str,
    module: str = "<string>",
    allowlist: dict[str, str] | None = None,
) -> tuple[list[str], set[str]]:
    allowed = EXPLICIT_UP_DOWN_DECLARATIONS if allowlist is None else allowlist
    tree = ast.parse(source, filename=module)
    violations: list[str] = []
    matched: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if not name.endswith("declare_control_capabilities") or not node.args:
            continue
        first = node.args[0]
        cls_name = first.id if isinstance(first, ast.Name) else None
        if cls_name is None:
            continue
        keywords = {keyword.arg: keyword.value for keyword in node.keywords if keyword.arg}
        caps = _keyword_attr_names(keywords.get("capabilities", ast.Tuple(elts=[])))
        if not ({"DECLARED_KEYS", "declared-keys"} & caps):
            continue
        keys = _keyword_attr_names(keywords.get("idle_keys", ast.Tuple(elts=[])))
        if not ({"Key_Up", "Key_Down"} & keys):
            continue
        allow_node = keywords.get("allow_up_down")
        allow = bool(
            isinstance(allow_node, ast.Constant) and allow_node.value is True
        )
        if not allow:
            violations.append(
                f"{module}:{node.lineno}: {cls_name} declares Up/Down in DECLARED_KEYS "
                "without allow_up_down=True"
            )
        if cls_name not in allowed:
            violations.append(
                f"{module}:{node.lineno}: {cls_name} is not in the explicit "
                "Up/Down DECLARED_KEYS allowlist"
            )
        elif not str(allowed[cls_name]).strip():
            violations.append(
                f"{module}:{node.lineno}: {cls_name} allowlist entry has no reason"
            )
        matched.add(cls_name)
    return violations, matched


def _declared_up_down_scan(root: Path = PACKAGE_ROOT):
    violations: list[str] = []
    matched: set[str] = set()
    for path, source in _iter_sources(root):
        file_violations, file_matched = _up_down_declaration_findings(
            source, _module_path(path)
        )
        violations.extend(file_violations)
        matched.update(file_matched)
    return violations, matched


def _app_filter_modules(root: Path = PACKAGE_ROOT) -> set[str]:
    found: set[str] = set()
    for path, source in _iter_sources(root):
        tree = ast.parse(source, filename=str(path))
        names = _app_names(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr != "installEventFilter":
                continue
            if _is_app_or_window_receiver(node.func.value, names):
                found.add(path.relative_to(PACKAGE_ROOT).as_posix())
    return found


# ---------------------------------------------------------------------------
# The gates
# ---------------------------------------------------------------------------


def test_key_authority_rule_is_clean_on_toolkit_source():
    findings = _scan_key_authority()
    assert findings == [], "\n".join(finding.format() for finding in findings)


def test_no_key_escape_acceptance_outside_navigation_model():
    for path, source in _iter_sources():
        if path.as_posix().endswith("ui/managers/navigation_model.py"):
            continue
        tree = ast.parse(source, filename=str(path))
        assert check_nav_key_authority(tree, source, str(path)) == []


def test_no_widget_declares_base_surface():
    violations: list[str] = []
    for root in WIDGET_ROOTS:
        for path in sorted(root.rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            violations.extend(
                _widget_base_surface_findings(
                    source, path.relative_to(PACKAGE_ROOT).as_posix()
                )
            )
    assert violations == [], "\n".join(violations)


def test_no_legacy_overloaded_capability_names():
    violations: list[str] = []
    for path, source in _iter_sources():
        violations.extend(
            _legacy_capability_findings(source, _module_path(path))
        )
    assert violations == [], "\n".join(violations)


def test_declared_keys_up_down_is_explicit_and_allowlisted():
    violations, matched = _declared_up_down_scan()
    assert violations == [], "\n".join(violations)
    assert matched == set(EXPLICIT_UP_DOWN_DECLARATIONS)
    for cls_name, reason in EXPLICIT_UP_DOWN_DECLARATIONS.items():
        assert reason.strip(), f"{cls_name} allowlist entry has no reason"


def test_passive_app_filter_allowlist_is_shrink_only_and_non_key():
    found = _app_filter_modules()
    allowed = set(PASSIVE_APP_FILTER_ALLOWLIST)
    assert found - {"ui/managers/navigation_manager.py"} <= allowed
    assert allowed - found == set(), (
        "passive app filter allowlist entries matched nothing: "
        + ", ".join(sorted(allowed - found))
    )
    for path, reason in PASSIVE_APP_FILTER_ALLOWLIST.items():
        assert reason.strip(), f"{path} allowlist entry has no reason"
    for path, source in _iter_sources():
        rel = path.relative_to(PACKAGE_ROOT).as_posix()
        if rel not in PASSIVE_APP_FILTER_ALLOWLIST:
            continue
        tree = ast.parse(source, filename=str(path))
        assert check_nav_key_authority(tree, source, rel) == [], (
            f"{rel}: passive app filter gained a key/focus branch"
        )


# ---------------------------------------------------------------------------
# Red/green falsification selftests
# ---------------------------------------------------------------------------


def test_rule_fires_on_stray_escape_and_app_key_filter():
    escape_source = """
from PySide6.QtCore import Qt

class Stray(QWidget):
    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            event.accept()
"""
    findings = check_nav_key_authority(
        ast.parse(escape_source), escape_source, "ui/widgets/stray.py"
    )
    assert [finding.rule for finding in findings] == [RULE_NAV_KEY_AUTHORITY]

    filter_source = """
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication

class Rival:
    def __init__(self):
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress:
            return True
        return False
"""
    findings = check_nav_key_authority(
        ast.parse(filter_source), filter_source, "ui/widgets/rival.py"
    )
    assert findings and all(
        finding.rule == RULE_NAV_KEY_AUTHORITY for finding in findings
    )


def test_rule_allows_canonical_owner_and_widget_scoped_filter():
    model_source = """
from PySide6.QtCore import Qt

def dispatch(key):
    return key == int(Qt.Key.Key_Escape)
"""
    assert check_nav_key_authority(
        ast.parse(model_source),
        model_source,
        "ui/managers/navigation_model.py",
    ) == []

    manager_source = """
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication

class NavigationManager:
    def __init__(self):
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, obj, event):
        return event.type() in (QEvent.Type.KeyPress, QEvent.Type.FocusIn)
"""
    assert check_nav_key_authority(
        ast.parse(manager_source),
        manager_source,
        "ui/managers/navigation_manager.py",
    ) == []

    scoped_source = """
from PySide6.QtCore import QEvent

class Scoped:
    def install(self, widget):
        widget.installEventFilter(self)

    def eventFilter(self, obj, event):
        return event.type() == QEvent.Type.KeyPress
"""
    assert check_nav_key_authority(
        ast.parse(scoped_source), scoped_source, "ui/widgets/scoped.py"
    ) == []


def test_widget_base_surface_selftest_red_green():
    red = """
from sli_ui_toolkit.managers import NavigationManager

def declare(widget):
    NavigationManager.get_instance().declare_surface(widget, [], kind="base")
"""
    assert _widget_base_surface_findings(red, "widget.py")
    green = """
from sli_ui_toolkit.managers import NavigationManager

def open_menu(owner):
    NavigationManager.get_instance().push_layer(owner, kind="menu")
"""
    assert _widget_base_surface_findings(green, "widget.py") == []


def test_legacy_capability_selftest_red_green():
    red = "from sli_ui_toolkit.managers import ControlCapability\nx = ControlCapability.CARET\n"
    assert _legacy_capability_findings(red, "widget.py")
    green = "from sli_ui_toolkit.managers import ControlCapability\nx = ControlCapability.TEXT_CARET\n"
    assert _legacy_capability_findings(green, "widget.py") == []


def test_up_down_allowlist_selftest_red_green():
    red = """
def f():
    declare_control_capabilities(
        Counter,
        capabilities={ControlCapability.DECLARED_KEYS},
        idle_keys={Qt.Key.Key_Up, Qt.Key.Key_Down},
    )
"""
    violations, _ = _up_down_declaration_findings(red, "widget.py")
    assert violations

    green = """
def f():
    declare_control_capabilities(
        Counter,
        capabilities={ControlCapability.DECLARED_KEYS},
        idle_keys={Qt.Key.Key_Up, Qt.Key.Key_Down},
        allow_up_down=True,
    )
"""
    violations, matched = _up_down_declaration_findings(
        green,
        "widget.py",
        allowlist={"Counter": "explicit counter commands"},
    )
    assert violations == []
    assert matched == {"Counter"}


def test_auto_preview_hover_is_passive_and_never_steals_focus(qapp, qtbot):
    """Hover preview stays a passive pointer hint: no focus steal, no keys owned."""
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtWidgets import QApplication, QWidget

    from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
    from sli_ui_toolkit.widgets import BaseFlyout, bind_auto_preview

    host = QWidget()
    host.resize(400, 300)
    qtbot.addWidget(host)
    anchor = QWidget(host)
    anchor.setGeometry(10, 100, 80, 28)
    anchor.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    anchor.show()
    host.show()
    qtbot.waitExposed(host)
    anchor.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()

    flyout = BaseFlyout(host)
    target = QWidget(flyout)
    target.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    flyout.content_layout.addWidget(target)
    flyout.resize(200, 80)
    bind_auto_preview(anchor, flyout, side="above")

    QApplication.sendEvent(anchor, QEvent(QEvent.Type.Enter))
    qapp.processEvents()
    assert flyout.isVisible()
    assert QApplication.focusWidget() is anchor
    top = NavigationManager.get_instance().top_layer
    assert top is not None and top.owner is flyout and top.kind == "flyout"
    assert getattr(flyout, "_skip_focus_grab", False) is True
    host.close()
