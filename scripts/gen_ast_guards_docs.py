#!/usr/bin/env python3
"""Generate the dev documentation inventory from the toolkit's static guards.

A guard is a ``tests/test_*.py`` module that statically scans source or shape
invariants. Discovery is generic: a module qualifies when its name follows the
guard convention (``contract`` / ``guard`` / ``gate`` / ``scan`` / ``no_``),
when it parses code with ``ast`` (``ast.parse`` / ``ast.walk`` /
``NodeVisitor``), or when it reads repository files with ``.rglob`` /
``.read_text`` plus regex/AST scanning. Pure helpers (``tests/_*.py``,
``*allowlist*.py``) are not listed as guards; their literals and referenced
files are resolved when a guard imports or points at them.

Everything is extracted with the standard library ``ast`` module only. The
script never imports PySide6, the toolkit, or test modules, so ``--check``
runs without a Qt install or a configured environment.

Usage:
    python3 scripts/gen_ast_guards_docs.py --write
    python3 scripts/gen_ast_guards_docs.py --check
"""
from __future__ import annotations

import argparse
import ast
import difflib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_REL = Path("docs/dev/AST_GUARDS.md")
GENERATE_COMMAND = "python3 scripts/gen_ast_guards_docs.py --write"

GUARD_NAME_RE = re.compile(
    r"^test_(?:.*(?:contract|guard|gate|scan).*|no_.*)\.py$"
)
TABLE_NAME_RE = re.compile(
    r"(?i)(allow|exempt|baseline|documented_rules|rules)"
)
HELPER_MODULE_RE = re.compile(r"(?i)(allowlist|exempt|baseline)")
REGEX_CALL_RE = re.compile(
    r"\bre\.(?:compile|search|match|finditer|findall|fullmatch|sub)\s*\("
)
AST_MODULES = {"parse", "walk", "dump", "iter_child_nodes", "unparse", "get_source_segment"}


@dataclass
class Table:
    name: str
    value: Any
    source: str | None = None


@dataclass
class Guard:
    path: str
    docstring: str
    summary: str
    tests: list[tuple[str, str]]
    tables: list[Table]
    files: list[tuple[str, str, int | None]]
    exemption_count: int


def _normalize_doc(text: str | None) -> str:
    if not text:
        return ""
    lines = [line.rstrip() for line in text.splitlines()]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines)


def _uses_ast_scanner(tree: ast.AST, source: str) -> bool:
    from_ast_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "ast":
            for alias in node.names:
                from_ast_names.add(alias.asname or alias.name)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute):
                value = func.value
                if (
                    isinstance(value, ast.Name)
                    and value.id == "ast"
                    and func.attr in AST_MODULES
                ):
                    return True
            elif isinstance(func, ast.Name) and func.id in from_ast_names:
                return True
        elif isinstance(node, ast.ClassDef):
            for base in node.bases:
                name = ""
                if isinstance(base, ast.Name):
                    name = base.id
                elif isinstance(base, ast.Attribute):
                    name = base.attr
                if name in {"NodeVisitor", "NodeTransformer"}:
                    return True
    return False


def _is_guard_module(path: Path, tree: ast.Module, source: str) -> bool:
    if GUARD_NAME_RE.match(path.name):
        return True
    if _uses_ast_scanner(tree, source):
        return True
    read_text = ".read_text(" in source
    if not read_text:
        return False
    if ".rglob(" in source:
        return True
    if REGEX_CALL_RE.search(source):
        return True
    return False


def _test_doc(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    doc = _normalize_doc(ast.get_docstring(node, clean=True))
    return re.sub(r"\s+", " ", doc).strip()


def _collect_tests(tree: ast.Module) -> list[tuple[str, str]]:
    tests: list[tuple[str, str]] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
            "test_"
        ):
            tests.append((node.name, _test_doc(node)))
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for item in node.body:
                if isinstance(
                    item, (ast.FunctionDef, ast.AsyncFunctionDef)
                ) and item.name.startswith("test_"):
                    tests.append((f"{node.name}.{item.name}", _test_doc(item)))
    tests.sort(key=lambda entry: entry[0])
    return tests


def _eval_literal(node: ast.AST) -> tuple[bool, Any]:
    try:
        return True, ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        pass
    if isinstance(node, ast.Dict):
        out: dict[Any, Any] = {}
        for key_node, value_node in zip(node.keys, node.values):
            if key_node is None:
                return False, None
            ok_key, key = _eval_literal(key_node)
            ok_val, value = _eval_literal(value_node)
            if not ok_key or not ok_val:
                return False, None
            try:
                out[key] = value
            except TypeError:
                return False, None
        return True, out
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        values: list[Any] = []
        for element in node.elts:
            ok, value = _eval_literal(element)
            if not ok:
                return False, None
            values.append(value)
        if isinstance(node, ast.Tuple):
            return True, tuple(values)
        return True, values
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        ok, value = _eval_literal(node.operand)
        if ok and isinstance(value, (int, float)) and not isinstance(value, bool):
            if isinstance(node.op, ast.USub):
                return True, -value
            return True, value
        return False, None
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id in {
            "frozenset",
            "set",
            "list",
            "tuple",
        }:
            if len(node.args) == 1 and not node.keywords:
                ok, value = _eval_literal(node.args[0])
                if not ok:
                    return False, None
                if node.func.id == "frozenset":
                    return True, list(value) if not isinstance(value, (list, tuple, set)) else list(value)
                if node.func.id == "set":
                    return True, list(value)
                if node.func.id == "tuple":
                    return True, tuple(value)
                return True, list(value)
        for keyword in node.keywords:
            if keyword.arg == "reason":
                ok, value = _eval_literal(keyword.value)
                if ok and isinstance(value, str):
                    return True, value
        return False, None
    return False, None


def _parse_module(path: Path) -> ast.Module | None:
    try:
        return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return None


class _LiteralIndex:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._cache: dict[Path, dict[str, Any]] = {}

    def module_literals(self, path: Path) -> dict[str, Any]:
        resolved = path.resolve()
        if resolved in self._cache:
            return self._cache[resolved]
        result: dict[str, Any] = {}
        tree = _parse_module(resolved)
        if tree is not None:
            for node in tree.body:
                names: list[str] = []
                value_node: ast.AST | None = None
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            names.append(target.id)
                    value_node = node.value
                elif isinstance(node, ast.AnnAssign) and isinstance(
                    node.target, ast.Name
                ):
                    names.append(node.target.id)
                    value_node = node.value
                if value_node is None:
                    continue
                ok, value = _eval_literal(value_node)
                if ok:
                    for name in names:
                        result[name] = value
        self._cache[resolved] = result
        return result

    def lookup(self, module_rel: str, name: str) -> tuple[bool, Any]:
        path = self.root / module_rel
        if not path.is_file():
            return False, None
        literals = self.module_literals(path)
        if name in literals:
            return True, literals[name]
        return False, None


def _module_rel_for_import(root: Path, module_name: str) -> str | None:
    if not module_name.startswith("tests."):
        return None
    parts = module_name.split(".")
    rel = Path(*parts)
    if (root / rel.with_suffix(".py")).is_file():
        return rel.with_suffix(".py").as_posix()
    package_init = rel / "__init__.py"
    if (root / package_init).is_file():
        return package_init.as_posix()
    return None


def _collect_tables(
    tree: ast.Module, module_rel: str, index: _LiteralIndex
) -> list[Table]:
    tables: dict[str, Table] = {}
    for node in tree.body:
        names: list[str] = []
        value_node: ast.AST | None = None
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.append(target.id)
            value_node = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.append(node.target.id)
            value_node = node.value
        if value_node is None:
            continue
        ok, value = _eval_literal(value_node)
        if not ok:
            continue
        if not isinstance(value, (dict, list, tuple, set, frozenset)):
            continue
        for name in names:
            if TABLE_NAME_RE.search(name):
                tables[name] = Table(name=name, value=value)

    for node in tree.body:
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.level != 0 or not node.module or not node.module.startswith("tests."):
            continue
        source_rel = _module_rel_for_import(index.root, node.module)
        if source_rel is None:
            continue
        source_path = index.root / source_rel
        if not source_path.is_file():
            continue
        helper_module = bool(HELPER_MODULE_RE.search(source_path.stem))
        for alias in node.names:
            name = alias.name
            if name == "*":
                continue
            if not (TABLE_NAME_RE.search(name) or helper_module):
                continue
            ok, value = index.lookup(source_rel, name)
            if not ok or not isinstance(value, (dict, list, tuple, set, frozenset)):
                continue
            if not TABLE_NAME_RE.search(name) and isinstance(value, (list, tuple, str)):
                continue
            tables[name] = Table(name=name, value=value, source=source_rel)

    return [tables[key] for key in sorted(tables)]


def _eval_path_expr(node: ast.AST, env: dict[str, Any]) -> Any:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return env.get(node.id)
    if isinstance(node, ast.Attribute):
        base = _eval_path_expr(node.value, env)
        if base is None:
            return None
        if node.attr == "parent" and isinstance(base, Path):
            return base.parent
        if node.attr in {"name", "stem", "suffix", "parts"}:
            return getattr(base, node.attr)
        return None
    if isinstance(node, ast.Subscript):
        if isinstance(node.value, ast.Attribute) and node.value.attr == "parents":
            parent_base = _eval_path_expr(node.value.value, env)
            index_value = node.slice
            if isinstance(index_value, ast.Constant) and isinstance(
                index_value.value, int
            ):
                if isinstance(parent_base, Path):
                    parents = parent_base.parents
                    try:
                        return parents[index_value.value]
                    except IndexError:
                        return None
        return None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left = _eval_path_expr(node.left, env)
        right = _eval_path_expr(node.right, env)
        if isinstance(left, Path) and isinstance(right, (str, Path)):
            return left / right
        if isinstance(left, str) and isinstance(right, (str, Path)):
            return Path(left) / right
        return None
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Path":
        args = [_eval_path_expr(arg, env) for arg in node.args]
        if any(arg is None for arg in args):
            return None
        if not args:
            return Path()
        first = args[0]
        if not isinstance(first, (str, Path)):
            return None
        result = Path(first)
        for part in args[1:]:
            if not isinstance(part, (str, Path)):
                return None
            result = result / part
        return result
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr in {"resolve", "absolute"}:
            base = _eval_path_expr(node.func.value, env)
            if isinstance(base, Path):
                try:
                    return base.resolve() if node.func.attr == "resolve" else base.absolute()
                except OSError:
                    return base
        return None
    return None


def _count_file_entries(path: Path) -> int | None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    suffix = path.suffix.lower()
    if suffix == ".txt":
        return sum(
            1
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        )
    if suffix == ".json":
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            return None

        def count_entries(value: Any) -> int:
            if isinstance(value, dict):
                if "counts" in value and isinstance(value["counts"], dict):
                    return sum(count_entries(inner) for inner in value["counts"].values())
                return sum(count_entries(inner) for inner in value.values())
            if isinstance(value, list):
                return len(value)
            return 1

        return count_entries(data)
    return None


def _collect_path_files(
    tree: ast.Module, module_abs: Path, root: Path
) -> list[tuple[str, str, int | None]]:
    env: dict[str, Any] = {"__file__": module_abs}
    found: dict[str, tuple[str, str, int | None]] = {}
    for node in tree.body:
        names: list[str] = []
        value_node: ast.AST | None = None
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.append(target.id)
            value_node = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.append(node.target.id)
            value_node = node.value
        if value_node is None:
            continue
        value = _eval_path_expr(value_node, env)
        if value is None:
            continue
        for name in names:
            env[name] = value
        if not isinstance(value, Path):
            continue
        try:
            resolved = value.resolve()
        except OSError:
            continue
        try:
            rel = resolved.relative_to(root.resolve()).as_posix()
        except ValueError:
            continue
        if not resolved.is_file() or resolved.suffix.lower() not in {".txt", ".json"}:
            continue
        count = _count_file_entries(resolved)
        for name in names:
            found[f"{rel}\0{name}"] = (rel, name, count)
    return [found[key] for key in sorted(found)]


def _entry_count(value: Any) -> int:
    if isinstance(value, dict):
        return len(value)
    if isinstance(value, (list, tuple, set, frozenset)):
        return len(value)
    return 0


def _discover_guards(root: Path) -> list[Guard]:
    tests_dir = root / "tests"
    index = _LiteralIndex(root)
    guards: list[Guard] = []
    if not tests_dir.is_dir():
        return guards
    for path in sorted(tests_dir.glob("test_*.py")):
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        tree = _parse_module(path)
        if tree is None:
            continue
        if not _is_guard_module(path, tree, source):
            continue
        module_rel = path.relative_to(root).as_posix()
        docstring = _normalize_doc(ast.get_docstring(tree, clean=True))
        summary = next(
            (line.strip() for line in docstring.splitlines() if line.strip()),
            "(no module docstring)",
        )
        tests = _collect_tests(tree)
        tables = _collect_tables(tree, module_rel, index)
        files = _collect_path_files(tree, path.resolve(), root)
        exemption_count = sum(_entry_count(table.value) for table in tables)
        exemption_count += sum(count or 0 for _, _, count in files)
        guards.append(
            Guard(
                path=module_rel,
                docstring=docstring,
                summary=summary,
                tests=tests,
                tables=tables,
                files=files,
                exemption_count=exemption_count,
            )
        )
    guards.sort(key=lambda guard: guard.path)
    return guards


def _anchor(path: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", path.lower()).strip("-")


def _code(text: Any) -> str:
    value = str(text)
    if "`" in value:
        return f"`` {value} ``"
    return f"`{value}`"


def _cell(text: Any) -> str:
    value = str(text)
    value = re.sub(r"\s+", " ", value).strip()
    return value.replace("|", "\\|")


def _format_key(key: Any) -> str:
    if isinstance(key, tuple):
        return " · ".join(str(part) for part in key)
    if isinstance(key, list):
        return " · ".join(str(part) for part in key)
    return str(key)


def _format_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _link_doc_refs(text: str, root: Path) -> str:
    pattern = re.compile(r"(?:`{1,2})?(docs/dev/[A-Za-z0-9_./-]+\.md)(?:`{1,2})?")
    out: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
            out.append(line)
            continue
        if not in_fence:

            def replace(match: re.Match[str]) -> str:
                ref = match.group(1)
                target = root / ref
                if not target.is_file():
                    return match.group(0)
                relative = Path(ref).relative_to("docs/dev").as_posix()
                return f"[{ref}]({relative})"

            line = pattern.sub(replace, line)
        out.append(line)
    return "\n".join(out)


def _render_table(table: Table) -> list[str]:
    lines: list[str] = []
    source = f" (from `{table.source}`)" if table.source else ""
    count = _entry_count(table.value)
    lines.append(f"**`{table.name}`** — {count} entr{'y' if count == 1 else 'ies'}{source}")
    lines.append("")
    if isinstance(table.value, dict):
        if not table.value:
            lines.append("_No entries (empty)._")
            lines.append("")
            return lines
        all_strings = all(isinstance(value, str) for value in table.value.values())
        second_header = "Reason" if all_strings else "Value"
        lines.append(f"| Key | {second_header} |")
        lines.append("| --- | --- |")
        for key in sorted(table.value, key=_format_key):
            value = table.value[key]
            key_text = _code(_format_key(key))
            value_text = _cell(_format_value(value))
            lines.append(f"| {key_text} | {value_text} |")
    else:
        entries = list(table.value)
        if not entries:
            lines.append("_No entries (empty)._")
            lines.append("")
            return lines
        lines.append("| Entry |")
        lines.append("| --- |")
        for entry in sorted(entries, key=str):
            lines.append(f"| {_code(_format_value(entry))} |")
    lines.append("")
    return lines


def generate_document(root: Path) -> str:
    root = root.resolve()
    guards = _discover_guards(root)
    lines: list[str] = [
        "<!-- AUTO-GENERATED by scripts/gen_ast_guards_docs.py — do not edit by hand. "
        "Run `python3 scripts/gen_ast_guards_docs.py --write` to regenerate. -->",
        "",
        "# AST guards and static contracts",
        "",
        "This page is generated from the repository's own guard modules under `tests/`. "
        "It is the reference for every static contract guard: the rule each module "
        "enforces, the exemptions or rule registries it carries, the tests it defines, "
        "and the command to run it. The generator reads the guard modules' docstrings, "
        "test functions, tables, and referenced baseline files with the standard library "
        "`ast` module only; nothing here is maintained by hand.",
        "",
        "## Fixing a failing guard",
        "",
        "- Fix the code so it satisfies the contract stated in the guard's module docstring.",
        "- Never weaken, delete, or rewrite a guard test to make it pass.",
        "- An allowlist, exemption, or baseline entry is shrink-only and must carry a written reason; "
        "adding an entry is a review decision, not a way to quiet the gate.",
        "- New guard files are discovered automatically on the next regeneration; a guard that "
        "replaces or tightens a rule needs no edit to this page.",
        "",
        "## Adding a new guard",
        "",
        "- Start the module with a docstring that states the rule and how to comply with it.",
        "- Give every relaxed entry (allowlist, exemption, baseline) a concise reason.",
        "- Add selftest fixtures for scanners so each detector is proven red on a bad shape "
        "and green on a fixed one.",
        "- Name the module `test_<area>_contract.py` or `test_<area>_guard.py`, or place the "
        "static AST/source scan in any `test_*.py`; the generator discovers it by name or by "
        "its use of `ast` / file scanning.",
        "- Regenerate with `" + GENERATE_COMMAND + "` and keep `--check` green in CI/tests.",
        "",
        f"_Discovered guard modules: {len(guards)}._",
        "",
        "## Quick reference",
        "",
        "| Guard | What it enforces | Tests | Exemptions |",
        "| --- | --- | --- | --- |",
    ]
    for guard in guards:
        link = f"[{guard.path}](#{_anchor(guard.path)})"
        summary = _cell(_link_doc_refs(guard.summary, root))
        lines.append(
            f"| {link} | {summary} | {len(guard.tests)} | {guard.exemption_count} |"
        )
    lines.extend(["", "## Guard reference", ""])

    for guard in guards:
        lines.append(f'<a id="{_anchor(guard.path)}"></a>')
        lines.append(f"### `{guard.path}`")
        lines.append("")
        lines.append(f"> {_link_doc_refs(guard.summary, root)}")
        lines.append("")
        lines.append("#### Contract")
        lines.append("")
        if guard.docstring:
            linked = _link_doc_refs(guard.docstring, root)
            lines.extend(linked.splitlines())
        else:
            lines.append(
                "_No module docstring. Add one that states the rule and how to comply._"
            )
        lines.append("")

        lines.append(f"#### Tests ({len(guard.tests)})")
        lines.append("")
        if guard.tests:
            for name, doc in guard.tests:
                if doc:
                    lines.append(f"- `{name}` — {_link_doc_refs(doc, root)}")
                else:
                    lines.append(f"- `{name}`")
        else:
            lines.append("_No test functions discovered in this module._")
        lines.append("")

        lines.append("#### Allowlists and exemptions")
        lines.append("")
        if guard.tables:
            for table in guard.tables:
                lines.extend(_render_table(table))
        if guard.files:
            if guard.tables:
                lines.append("**Referenced baseline / allowlist files**")
                lines.append("")
            for rel, name, count in guard.files:
                count_text = (
                    f"{count} entr{'y' if count == 1 else 'ies'}"
                    if count is not None
                    else "entry count unavailable"
                )
                lines.append(
                    f"- `{rel}` (path constant `{name}`) — {count_text}"
                )
            lines.append("")
        if not guard.tables and not guard.files:
            lines.append("_None._")
            lines.append("")

        lines.append("#### Run")
        lines.append("")
        lines.append("```bash")
        lines.append(
            f'QT_QPA_PLATFORM=offscreen PYTHONPATH="$PWD/src" python3 -m pytest '
            f'{guard.path} -q -o addopts="" -p no:cacheprovider'
        )
        lines.append("```")
        lines.append("")

    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate docs/dev/AST_GUARDS.md from the repository's static guard modules."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--write",
        action="store_true",
        help="write the generated documentation to docs/dev/AST_GUARDS.md",
    )
    mode.add_argument(
        "--check",
        action="store_true",
        help="check that docs/dev/AST_GUARDS.md is current (default)",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO_ROOT,
        help="repository root to scan (default: this script's repository)",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    output_path = root / OUTPUT_REL
    generated = generate_document(root)

    if args.write:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(generated, encoding="utf-8")
        print(f"wrote {output_path.relative_to(root).as_posix()}")
        return 0

    if not output_path.is_file():
        print(f"{OUTPUT_REL.as_posix()} is missing; run {GENERATE_COMMAND}")
        return 1
    current = output_path.read_text(encoding="utf-8")
    if current == generated:
        print(f"{OUTPUT_REL.as_posix()} is up to date")
        return 0
    diff = difflib.unified_diff(
        current.splitlines(keepends=True),
        generated.splitlines(keepends=True),
        fromfile=f"{OUTPUT_REL.as_posix()} (current)",
        tofile=f"{OUTPUT_REL.as_posix()} (generated)",
    )
    print("".join(diff), end="")
    print()
    print(f"{OUTPUT_REL.as_posix()} is stale; run {GENERATE_COMMAND}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
