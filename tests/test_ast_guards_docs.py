"""Guard: docs/dev/AST_GUARDS.md is generated from the static guard modules.

The generator discovers guard modules from the tree by name or static-scan
usage (never a hardcoded list), renders their docstrings, tests, allowlist
tables and referenced baseline files, and keeps the generated reference in
sync. It must also load without Qt or the toolkit so ``--check`` runs anywhere.
"""

from __future__ import annotations

import ast
import importlib.util
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "gen_ast_guards_docs.py"
DOC = REPO_ROOT / "docs" / "dev" / "AST_GUARDS.md"
GENERATE_INSTRUCTION = "run python3 scripts/gen_ast_guards_docs.py --write"


def _load_generator():
    spec = importlib.util.spec_from_file_location("gen_ast_guards_docs", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(spec.name, None)
    return module


def _run(*args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *(str(arg) for arg in args)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )


def test_generated_doc_is_in_sync():
    result = _run("--check")
    assert result.returncode == 0, (
        "docs/dev/AST_GUARDS.md is stale — run "
        "python3 scripts/gen_ast_guards_docs.py --write\n"
        + result.stdout
        + result.stderr
    )


def test_generator_discovers_known_guards_and_renders_tables():
    module = _load_generator()
    generated = module.generate_document(REPO_ROOT)
    assert generated == DOC.read_text(encoding="utf-8")
    for guard in (
        "tests/test_no_font_bypass.py",
        "tests/test_dpr_contract.py",
        "tests/test_px_scaling_contract.py",
        "tests/test_text_layout_gate.py",
        "tests/test_value_control_edit_contract.py",
    ):
        assert f"### `{guard}`" in generated, guard
    assert (
        "**`ALLOWLIST`** — 3 entries (from `tests/dpr_contract_allowlist.py`)"
        in generated
    )
    assert "by design: this rasterizes an icon-like value at 256 px" in generated
    assert "by design: sizeHint() QSize(1, 1) is a degenerate placeholder" in generated
    assert "**`EXEMPTIONS`** — 11 entries (from `tests/px_scaling_allowlist.py`)" in generated
    assert "`tests/test_text_layout_allowlist.txt` (path constant `ALLOWLIST`) — 20 entries" in generated


def test_generator_rejects_stale_doc(tmp_path):
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_synthetic_guard.py").write_text(
        '"""Guard: synthetic source rule.\n\n'
        "Keep widgets on the synthetic path.\n"
        '"""\n\n'
        'ALLOWLIST = {"a.py": "by design: kept for the synthetic selftest"}\n\n\n'
        "def test_synthetic_source_rule(tmp_path):\n"
        '    """Checks a synthetic source."""\n'
        "    assert tmp_path\n",
        encoding="utf-8",
    )

    write = _run("--root", tmp_path, "--write")
    assert write.returncode == 0, write.stdout + write.stderr
    generated_path = tmp_path / "docs" / "dev" / "AST_GUARDS.md"
    assert generated_path.is_file()
    content = generated_path.read_text(encoding="utf-8")
    assert "tests/test_synthetic_guard.py" in content
    assert "by design: kept for the synthetic selftest" in content

    check = _run("--root", tmp_path, "--check")
    assert check.returncode == 0, check.stdout + check.stderr

    generated_path.write_text(content + "\nstale\n", encoding="utf-8")
    stale = _run("--root", tmp_path, "--check")
    assert stale.returncode == 1
    assert GENERATE_INSTRUCTION in stale.stdout

    generated_path.unlink()
    missing = _run("--root", tmp_path, "--check")
    assert missing.returncode == 1
    assert GENERATE_INSTRUCTION in missing.stdout


def test_generator_loads_without_qt():
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            imported.add(node.module.split(".")[0])
    assert "PySide6" not in imported
    assert "sli_ui_toolkit" not in imported
    assert "tests" not in imported
    assert imported <= set(sys.stdlib_module_names) | {"__future__"}
