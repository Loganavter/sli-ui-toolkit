"""Guard: scoped controls keep hover ownership out of the global cursor.

The scanner is AST-based and resolves import aliases
(``from PySide6.QtGui import QCursor as C``, ``import PySide6.QtGui as G``),
attribute chains and local cursor bindings (``c = widget.cursor(); c.pos()``).
It forbids global-cursor hover reads/moves, paint-time cursor reads and raw
private Button hover/press-region access across the full scoped module set.
Allowlist is deliberately empty; selftest snippets prove each alias/attribute
form is caught.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

SCOPED_MODULES = (
    "src/sli_ui_toolkit/ui/widgets/atomic/slider.py",
    "src/sli_ui_toolkit/ui/widgets/atomic/switch.py",
    "src/sli_ui_toolkit/ui/widgets/atomic/custom_line_edit.py",
    "src/sli_ui_toolkit/ui/widgets/atomic/spinbox.py",
    "src/sli_ui_toolkit/ui/widgets/atomic/time_line_edit.py",
    "src/sli_ui_toolkit/ui/widgets/atomic/_step_buttons.py",
    "src/sli_ui_toolkit/ui/widgets/atomic/stepper.py",
    "src/sli_ui_toolkit/ui/widgets/atomic/drop_zone_label.py",
    "src/sli_ui_toolkit/ui/widgets/composite/timeline_widget/interaction.py",
    "src/sli_ui_toolkit/ui/widgets/composite/timeline_widget/viewport.py",
    "src/sli_ui_toolkit/ui/widgets/composite/timeline_widget/widget.py",
    "src/sli_ui_toolkit/ui/widgets/composite/text_list_widget.py",
    "src/sli_ui_toolkit/ui/widgets/composite/menustrip/widget.py",
)

#: Deliberately empty: no scoped module may read or move the global cursor or
#: poke private Button hover/press-region state.
ALLOWLIST: dict[str, set[str]] = {}

_CURSOR = "CURSOR"
_CURSOR_METHODS = frozenset({"pos", "setPos"})
_PRIVATE_HOVER_ATTRS = frozenset(
    {"_hovered_region", "_pressed_region", "_update_hover_region"}
)


@dataclass(frozen=True)
class Violation:
    filename: str
    line: int
    col: int
    kind: str


def _is_cursor_type(semantic: str | None) -> bool:
    return bool(
        semantic
        and (
            semantic == "QCursor"
            or semantic.endswith(".QCursor")
            or semantic == _CURSOR
        )
    )


def _import_bindings(tree: ast.AST) -> dict[str, str]:
    bindings: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    bindings[alias.asname] = alias.name
                else:
                    root = alias.name.split(".", 1)[0]
                    bindings[root] = root
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                module = "." * node.level + module
            for alias in node.names:
                if alias.name == "*":
                    continue
                full = f"{module}.{alias.name}" if module else alias.name
                bindings[alias.asname or alias.name] = full
    return bindings


def _expr_semantic(node: ast.AST | None, bindings: dict[str, str]) -> str | None:
    if node is None:
        return None
    if isinstance(node, ast.Name):
        return bindings.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        base = _expr_semantic(node.value, bindings)
        return f"{base or '?'}.{node.attr}"
    if isinstance(node, ast.Call):
        func = _expr_semantic(node.func, bindings)
        if func and (
            func == _CURSOR
            or func.endswith(".cursor")
            or _is_cursor_type(func)
        ):
            return _CURSOR
        return None
    return None


def _relevant_alias(semantic: str | None) -> bool:
    if not semantic or len(semantic) > 160:
        return False
    return (
        semantic == _CURSOR
        or semantic == "QCursor"
        or semantic.endswith(".QCursor")
        or semantic.endswith(".QCursor.pos")
        or semantic.endswith(".QCursor.setPos")
        or semantic == "QCursor.pos"
        or semantic == "QCursor.setPos"
        or semantic.endswith(".cursor")
    )


def _collect_bindings(tree: ast.AST) -> dict[str, str]:
    bindings = _import_bindings(tree)
    for _ in range(4):
        changed = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                targets, value = node.targets, node.value
            elif isinstance(node, ast.AnnAssign):
                targets, value = [node.target], node.value
            else:
                continue
            semantic = _expr_semantic(value, bindings)
            if not _relevant_alias(semantic):
                continue
            for target in targets:
                if isinstance(target, ast.Name) and bindings.get(target.id) != semantic:
                    bindings[target.id] = semantic
                    changed = True
        if not changed:
            break
    return bindings


class _HoverCursorScanner(ast.NodeVisitor):
    def __init__(self, source: str, filename: str) -> None:
        self.filename = filename
        self.tree = ast.parse(source, filename=filename)
        self.bindings = _collect_bindings(self.tree)
        self.violations: list[Violation] = []
        self._in_paint_event = False

    def scan(self) -> list[Violation]:
        self.visit(self.tree)
        return self.violations

    def _report(self, node: ast.AST, kind: str) -> None:
        line = getattr(node, "lineno", 1)
        col = getattr(node, "col_offset", 0)
        self.violations.append(Violation(self.filename, line, col, kind))

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        previous = self._in_paint_event
        self._in_paint_event = node.name == "paintEvent"
        self.generic_visit(node)
        self._in_paint_event = previous

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        previous = self._in_paint_event
        self._in_paint_event = node.name == "paintEvent"
        self.generic_visit(node)
        self._in_paint_event = previous

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "cursor":
            if self._in_paint_event:
                self._report(node, "paint-time cursor read")
        if isinstance(func, ast.Name) and func.id == "getattr" and len(node.args) >= 2:
            attr = node.args[1]
            if (
                isinstance(attr, ast.Constant)
                and isinstance(attr.value, str)
                and attr.value in _CURSOR_METHODS
                and _is_cursor_type(_expr_semantic(node.args[0], self.bindings))
            ):
                self._report(node, f"QCursor.{attr.value}")
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr in _PRIVATE_HOVER_ATTRS:
            self._report(node, node.attr)
        if node.attr in _CURSOR_METHODS:
            base = _expr_semantic(node.value, self.bindings)
            if _is_cursor_type(base):
                kind = (
                    f"cursor().{node.attr}"
                    if base == _CURSOR
                    else f"QCursor.{node.attr}"
                )
                self._report(node, kind)
        self.generic_visit(node)


def scan_source(source: str, filename: str = "<string>") -> list[Violation]:
    return _HoverCursorScanner(source, filename).scan()


def _violations() -> list[Violation]:
    found: list[Violation] = []
    for relative in SCOPED_MODULES:
        allowed = ALLOWLIST.get(relative, set())
        for violation in scan_source(
            (ROOT / relative).read_text(encoding="utf-8"), relative
        ):
            if violation.kind not in allowed:
                found.append(violation)
    return found


def test_scoped_hover_modules_have_no_global_cursor_or_private_region_access():
    assert ALLOWLIST == {}
    assert _violations() == []


# -- scanner selftests: aliases/attribute forms are caught -----------------

_SELFTEST_CASES = (
    (
        "from PySide6.QtGui import QCursor as C\nC.pos()\n",
        "QCursor.pos",
    ),
    (
        "from PySide6.QtGui import QCursor as C\nC.setPos(0, 0)\n",
        "QCursor.setPos",
    ),
    (
        "import PySide6.QtGui as G\nG.QCursor.pos()\n",
        "QCursor.pos",
    ),
    (
        "import PySide6\nPySide6.QtGui.QCursor.pos()\n",
        "QCursor.pos",
    ),
    (
        "from PySide6 import QtGui as G\nG.QCursor.setPos(1, 1)\n",
        "QCursor.setPos",
    ),
    (
        "from PySide6.QtGui import QCursor\np = QCursor.pos\np()\n",
        "QCursor.pos",
    ),
    (
        "from PySide6.QtGui import QCursor as C\ncur = C\ncur.pos()\n",
        "QCursor.pos",
    ),
    (
        "def f(widget):\n    return widget.cursor().pos()\n",
        "cursor().pos",
    ),
    (
        "def f(widget):\n    cur = widget.cursor()\n    return cur.pos()\n",
        "cursor().pos",
    ),
    (
        "def f(widget):\n    cursor = widget.cursor\n    return cursor().pos()\n",
        "cursor().pos",
    ),
    (
        "def f(button):\n    button._hovered_region = 'main'\n",
        "_hovered_region",
    ),
    (
        "def f(button):\n    button._update_hover_region((0, 0))\n",
        "_update_hover_region",
    ),
    (
        "def paintEvent(self, event):\n    return self.cursor().shape()\n",
        "paint-time cursor read",
    ),
)


@pytest.mark.parametrize(
    ("snippet", "expected_kind"),
    _SELFTEST_CASES,
    ids=[f"case-{index}" for index in range(len(_SELFTEST_CASES))],
)
def test_scanner_catches_alias_and_attribute_forms(snippet, expected_kind):
    violations = scan_source(snippet, "selftest.py")
    assert expected_kind in {item.kind for item in violations}, (
        f"scanner missed {expected_kind}: {violations}"
    )


def test_scanner_allows_event_global_position_and_cursor_shape():
    clean = (
        "def f(widget, event):\n"
        "    shape = widget.cursor().shape()\n"
        "    return widget.mapFromGlobal(event.globalPosition().toPoint()), shape\n"
    )
    assert scan_source(clean, "clean.py") == []
