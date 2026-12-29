"""Guard: one shared cursor policy for the painted text engine.

The engine's document canvas, editing events and legacy document body used
private cursor policy methods with drifted caches and reset shapes. They must
go through ``ui/widgets/text/engine/cursor.py``: no engine module outside that
helper may define the forbidden private cursor policy methods or call
``setCursor`` / ``unsetCursor`` directly.
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ENGINE = (
    REPO_ROOT
    / "src"
    / "sli_ui_toolkit"
    / "ui"
    / "widgets"
    / "text"
    / "engine"
)
SHARED = ENGINE / "cursor.py"
FORBIDDEN_POLICY_METHODS = frozenset(
    {
        "_update_hover_cursor",
        "_update_editing_hover_cursor",
        "_document_hover_cursor",
    }
)
FORBIDDEN_DIRECT_CURSOR_CALLS = frozenset({"setCursor", "unsetCursor"})

BASE_COMMIT_POLICY_SNIPPETS = {
    "canvas.py": (
        "def _document_hover_cursor(self, event) -> None:\n"
        "    self.setCursor(shape)\n"
    ),
    "events.py": (
        "def _update_editing_hover_cursor(self, point) -> None:\n"
        "    self.setCursor(shape)\n"
    ),
    "document_canvas.py": (
        "def _update_hover_cursor(self, pos) -> None:\n"
        "    self.unsetCursor()\n"
    ),
}


def _engine_modules() -> list[Path]:
    shared = SHARED.resolve()
    return sorted(
        path for path in ENGINE.rglob("*.py") if path.resolve() != shared
    )


def policy_method_names(source: str) -> set[str]:
    tree = ast.parse(source)
    return {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in FORBIDDEN_POLICY_METHODS
    }


def direct_cursor_calls(source: str) -> list[str]:
    tree = ast.parse(source)
    found: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute):
            name = func.attr
        elif isinstance(func, ast.Name):
            name = func.id
        else:
            continue
        if name in FORBIDDEN_DIRECT_CURSOR_CALLS:
            found.append(f"{node.lineno}:{name}")
    return found


def test_shared_cursor_helper_exists() -> None:
    assert SHARED.is_file()
    source = SHARED.read_text(encoding="utf-8")
    assert policy_method_names(source) == set()
    assert "class HoverCursor" in source
    assert "def document_cursor_target" in source
    assert "def cursor_shape" in source


def test_no_duplicate_cursor_policy_methods_outside_shared_helper() -> None:
    offenders: list[tuple[str, list[str]]] = []
    for path in _engine_modules():
        names = policy_method_names(path.read_text(encoding="utf-8"))
        if names:
            offenders.append(
                (path.relative_to(REPO_ROOT).as_posix(), sorted(names))
            )
    assert offenders == []


def test_engine_sets_cursor_only_through_shared_helper() -> None:
    offenders: list[str] = []
    for path in _engine_modules():
        rel = path.relative_to(REPO_ROOT).as_posix()
        for site in direct_cursor_calls(path.read_text(encoding="utf-8")):
            offenders.append(f"{rel}:{site}")
    assert offenders == []


def test_guard_catches_base_commit_cursor_policy_snippets() -> None:
    for name, source in BASE_COMMIT_POLICY_SNIPPETS.items():
        assert policy_method_names(source), f"{name} policy method was not flagged"
        assert direct_cursor_calls(source), f"{name} cursor write was not flagged"
