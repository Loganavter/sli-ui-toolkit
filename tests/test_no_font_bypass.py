"""Guard: toolkit code must not call QApplication.font() or bare QFont()."""

from __future__ import annotations

import ast
from pathlib import Path

_PACKAGE_ROOT = Path(__file__).resolve().parents[1] / "src" / "sli_ui_toolkit"
_RESOLVER = "ui/managers/ui_font.py"


def _is_vendored(rel: Path) -> bool:
    return "_vendor" in rel.parts


def _collect_py_files(root: Path = _PACKAGE_ROOT) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*.py")
        if not _is_vendored(path.relative_to(root))
    )


def _import_aliases(tree: ast.AST) -> tuple[set[str], set[str]]:
    """``(QFont names, QApplication names)`` imported by a module."""
    font_names = {"QFont"}
    app_names = {"QApplication"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("PySide6"):
            for alias in node.names:
                if alias.name == "QFont":
                    font_names.add(alias.asname or alias.name)
                elif alias.name == "QApplication":
                    app_names.add(alias.asname or alias.name)
    return font_names, app_names


def _is_named(node: ast.expr, names: set[str]) -> bool:
    if isinstance(node, ast.Name):
        return node.id in names
    if isinstance(node, ast.Attribute):
        return node.attr in names
    return False


def _is_qapplication(node: ast.expr, app_names: set[str]) -> bool:
    if _is_named(node, app_names):
        return True
    if isinstance(node, ast.Call):
        func = node.func
        return (
            isinstance(func, ast.Attribute)
            and func.attr == "instance"
            and _is_named(func.value, app_names)
        )
    return False


def _bypasses_in_source(source: str, rel: str) -> list[str]:
    if rel == _RESOLVER:
        return []
    tree = ast.parse(source, filename=rel)
    font_names, app_names = _import_aliases(tree)
    findings: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if _is_named(func, font_names) and not node.args and not node.keywords:
            findings.append(
                f"{rel}:{node.lineno}: bare {ast.unparse(func)}() bypasses UiFont"
            )
        elif (
            isinstance(func, ast.Attribute)
            and func.attr == "font"
            and not node.args
            and _is_qapplication(func.value, app_names)
        ):
            findings.append(
                f"{rel}:{node.lineno}: {ast.unparse(node)} bypasses UiFont"
            )
    return findings


def _find_bypasses(root: Path = _PACKAGE_ROOT) -> list[str]:
    findings: list[str] = []
    for path in _collect_py_files(root):
        rel = path.relative_to(root).as_posix()
        findings.extend(
            _bypasses_in_source(path.read_text(encoding="utf-8"), rel)
        )
    return sorted(findings)


def test_no_raw_application_font_bypass_in_the_toolkit():
    findings = _find_bypasses()
    assert not findings, "UiFont bypasses still present:\n" + "\n".join(findings)


def test_scanner_covers_the_whole_non_vendored_package():
    files = {
        path.relative_to(_PACKAGE_ROOT).as_posix()
        for path in _collect_py_files()
    }
    assert "ui/widgets/composite/process_console_widget.py" in files
    assert "ui/widgets/composite/simple_options_flyout/widget.py" in files
    assert "ui/inspector/view.py" in files
    assert "ui/dialogs/message_dialog.py" in files
    assert _RESOLVER in files
    assert not any("_vendor" in Path(rel).parts for rel in files)


def test_scanner_flags_a_bare_qfont_in_a_nested_module(tmp_path: Path):
    module = tmp_path / "ui" / "inspector" / "deep" / "panel.py"
    module.parent.mkdir(parents=True)
    module.write_text(
        "from PySide6.QtGui import QFont\n"
        "def build():\n"
        "    return QFont()\n",
        encoding="utf-8",
    )
    findings = _find_bypasses(tmp_path)
    assert findings == [
        "ui/inspector/deep/panel.py:3: bare QFont() bypasses UiFont"
    ]


def test_scanner_flags_import_alias_and_application_font(tmp_path: Path):
    module = tmp_path / "widget.py"
    module.write_text(
        "from PySide6.QtGui import QFont as Face\n"
        "from PySide6.QtWidgets import QApplication\n"
        "def build():\n"
        "    a = Face()\n"
        "    b = QApplication.font()\n"
        "    c = QApplication.instance().font()\n",
        encoding="utf-8",
    )
    findings = _find_bypasses(tmp_path)
    assert len(findings) == 3
    assert findings[0].startswith("widget.py:4: bare Face()")
    assert "QApplication.font()" in findings[1]
    assert "QApplication.instance().font()" in findings[2]


def test_scanner_greens_the_resolver_and_font_copies(tmp_path: Path):
    resolver = tmp_path / "ui" / "managers" / "ui_font.py"
    resolver.parent.mkdir(parents=True)
    resolver.write_text(
        "from PySide6.QtGui import QFont\n"
        "def resolve():\n"
        "    return QFont()\n",
        encoding="utf-8",
    )
    widget = tmp_path / "ui" / "widgets" / "card.py"
    widget.parent.mkdir(parents=True)
    widget.write_text(
        "from PySide6.QtGui import QFont\n"
        "from sli_ui_toolkit.ui.managers.ui_font import ui_font\n"
        "def derive(source: QFont):\n"
        "    face = QFont(source)\n"
        "    ui_face = ui_font()\n"
        "    return face, ui_face\n",
        encoding="utf-8",
    )
    assert _find_bypasses(tmp_path) == []
