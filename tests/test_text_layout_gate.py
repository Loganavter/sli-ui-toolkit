"""AST ratchet against new raw text layout/paint copies outside ``ui/widgets/text``.

The scanner uses only ``ast`` and ``pathlib``, so it needs no Qt to run.
``tests/test_text_layout_allowlist.txt`` freezes the debt measured on
2026-12-23: one ``path<TAB>count<TAB>reason`` row per offending file.

W3-W5 only shrink the allowlist (lower counts, then delete rows). A new
exception requires a reviewed change to the allowlist with a reason, never an
automatic update. Counts may shrink without editing the baseline.
Identity wrappers around ``QFontMetrics`` / ``QFontMetricsF`` are forbidden
outright: hiding the constructor behind a local helper does not share layout.
"""

from __future__ import annotations

import ast
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "src" / "sli_ui_toolkit"
ALLOWLIST = Path(__file__).resolve().parent / "test_text_layout_allowlist.txt"
TEXT_MODULE_PREFIX = "ui/widgets/text/"
ALLOWLIST_PREFIX = "src/sli_ui_toolkit/"
PLAIN = "src/sli_ui_toolkit/ui/widgets/text/plain.py"
METRICS_CLASSES = frozenset({"QFontMetrics", "QFontMetricsF"})

FORBIDDEN_NAMES = frozenset(
    {
        "QTextLayout",
        "QTextOption",
        "TextWordWrap",
        "WrapAtWordBoundaryOrAnywhere",
        "QFontMetrics",
        "QFontMetricsF",
    }
)
FORBIDDEN_METHODS = frozenset({"drawText", "elidedText"})
FORBIDDEN_CALLS = FORBIDDEN_NAMES | FORBIDDEN_METHODS


@dataclass(frozen=True)
class Violation:
    line: int
    col: int
    kind: str
    text: str


class AllowlistError(ValueError):
    """The frozen allowlist is malformed."""


def _import_aliases(tree: ast.AST) -> dict[str, str]:
    """Local name -> forbidden original name for aliased Qt imports."""
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                leaf = alias.name.rsplit(".", 1)[-1]
                if leaf in FORBIDDEN_NAMES:
                    aliases[alias.asname or leaf] = leaf
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name in FORBIDDEN_NAMES:
                    aliases[alias.asname or alias.name] = alias.name
    return aliases


def _draw_text_aliases(tree: ast.AST) -> set[str]:
    """Local names bound to ``<expr>.drawText`` in this module."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign):
            targets, value = [node.target], node.value
        else:
            continue
        if isinstance(value, ast.Attribute) and value.attr == "drawText":
            for target in targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
    return names


def _is_docstring(stmt: ast.stmt) -> bool:
    return isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str)


def _is_simple_arg(node: ast.AST) -> bool:
    if isinstance(node, ast.keyword):
        return _is_simple_arg(node.value)
    return isinstance(node, (ast.Name, ast.Attribute, ast.Constant))


def passthrough_metrics_wrappers(source: str) -> list[str]:
    """Names of functions that only construct or expose a forbidden Qt metrics class.

    Catches both ``return QFontMetrics(font)`` and short proxies that bind one
    metrics object and return its attributes, while leaving real layout
    arithmetic (``max``, ``scaled_px``, ``QSize``, ...) to the allowlist gate.
    """
    tree = ast.parse(source)
    aliases = _import_aliases(tree)
    metrics_names = METRICS_CLASSES | {
        local for local, original in aliases.items() if original in METRICS_CLASSES
    }

    def is_constructor(node: ast.AST) -> bool:
        if not isinstance(node, ast.Call):
            return False
        func = node.func
        name = func.id if isinstance(func, ast.Name) else (func.attr if isinstance(func, ast.Attribute) else "")
        return name in metrics_names and all(
            _is_simple_arg(arg) for arg in (*node.args, *node.keywords)
        )

    found: list[str] = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = [stmt for stmt in fn.body if not _is_docstring(stmt)]
        if not (1 <= len(body) <= 2) or not isinstance(body[-1], ast.Return):
            continue
        bound: set[str] = set()
        uses_metrics = False
        valid = True
        for stmt in body:
            if isinstance(stmt, ast.Assign):
                if (
                    len(stmt.targets) != 1
                    or not isinstance(stmt.targets[0], ast.Name)
                    or not is_constructor(stmt.value)
                ):
                    valid = False
                    break
                bound.add(stmt.targets[0].id)
                uses_metrics = True
                continue
            if not isinstance(stmt, ast.Return) or stmt.value is None:
                valid = False
                break
            for node in ast.walk(stmt.value):
                if isinstance(node, ast.Call):
                    if is_constructor(node):
                        uses_metrics = True
                    elif not (
                        isinstance(node.func, ast.Attribute)
                        and isinstance(node.func.value, ast.Name)
                        and node.func.value.id in bound
                    ):
                        valid = False
                        break
                elif isinstance(node, ast.Name) and node.id in metrics_names:
                    uses_metrics = True
                elif not isinstance(node, (ast.Name, ast.Attribute, ast.Constant, ast.Tuple, ast.Load)):
                    valid = False
                    break
            if not valid:
                break
        if valid and uses_metrics:
            found.append(fn.name)
    return found


def scan_source(source: str, path: str = "<source>") -> list[Violation]:
    """Return one violation per distinct AST site of a forbidden text primitive."""
    del path
    tree = ast.parse(source)
    import_aliases = _import_aliases(tree)
    draw_aliases = _draw_text_aliases(tree)
    hits: dict[tuple[int, int], Violation] = {}

    def add(node: ast.AST, kind: str) -> None:
        key = (getattr(node, "lineno", 0), getattr(node, "col_offset", 0))
        hits.setdefault(key, Violation(key[0], key[1], kind, ast.unparse(node)))

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                if func.id in FORBIDDEN_CALLS or func.id in import_aliases:
                    add(func, import_aliases.get(func.id, func.id))
                elif func.id in draw_aliases:
                    add(func, "drawText-alias")
            elif isinstance(func, ast.Attribute):
                if func.attr in FORBIDDEN_CALLS:
                    add(func, func.attr)
        elif isinstance(node, ast.Attribute):
            if node.attr in FORBIDDEN_NAMES or node.attr in FORBIDDEN_METHODS:
                add(node, node.attr)
        elif isinstance(node, ast.Name):
            if node.id in FORBIDDEN_NAMES or node.id in import_aliases:
                add(node, import_aliases.get(node.id, node.id))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                leaf = alias.name.rsplit(".", 1)[-1]
                if leaf in FORBIDDEN_NAMES:
                    add(alias, leaf)
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name in FORBIDDEN_NAMES:
                    add(alias, alias.name)
    return sorted(hits.values(), key=lambda v: (v.line, v.col, v.kind))


def scan_tree(root: Path = SRC) -> dict[str, list[Violation]]:
    """Scan every toolkit module outside ``ui/widgets/text``, keyed by repo-relative path."""
    found: dict[str, list[Violation]] = {}
    for path in sorted(root.rglob("*.py")):
        rel = path.resolve().relative_to(REPO_ROOT).as_posix()
        tail = rel.removeprefix(ALLOWLIST_PREFIX)
        if tail.startswith(TEXT_MODULE_PREFIX):
            continue
        violations = scan_source(path.read_text(encoding="utf-8"), rel)
        if violations:
            found[rel] = violations
    return found


def load_allowlist(path: Path = ALLOWLIST) -> dict[str, tuple[int, str]]:
    """Parse ``path<TAB>count<TAB>reason`` rows, rejecting malformed or unordered entries."""
    rows: dict[str, tuple[int, str]] = {}
    previous = ""
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 3:
            raise AllowlistError(f"{path}:{lineno}: expected 3 tab-separated fields")
        rel, count_text, reason = parts
        if not rel.startswith(ALLOWLIST_PREFIX) or not rel.endswith(".py") or "\\" in rel:
            raise AllowlistError(f"{path}:{lineno}: bad path {rel!r}")
        if rel <= previous:
            raise AllowlistError(f"{path}:{lineno}: duplicate or unsorted path {rel!r}")
        if not count_text.isdigit() or int(count_text) <= 0:
            raise AllowlistError(f"{path}:{lineno}: bad count {count_text!r}")
        if not reason.strip():
            raise AllowlistError(f"{path}:{lineno}: missing reason")
        rows[rel] = (int(count_text), reason.strip())
        previous = rel
    return rows


def baseline_violations(
    counts: dict[str, int], baseline: dict[str, tuple[int, str]]
) -> list[str]:
    """Report new offending files and allowlisted counts that grew."""
    errors: list[str] = []
    for rel, count in sorted(counts.items()):
        if rel not in baseline:
            errors.append(f"{rel}: {count} finding(s), not in the allowlist")
        elif count > baseline[rel][0]:
            errors.append(f"{rel}: {count} finding(s) exceeds frozen {baseline[rel][0]}")
    return errors


def parse_tree(rel: str) -> ast.Module:
    return ast.parse((SRC / rel).read_text(encoding="utf-8"))


def functions_named(tree: ast.AST, name: str) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
    ]


def keyword_defaults(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> dict[str, str]:
    args = fn.args
    positional = args.posonlyargs + args.args
    defaults = args.defaults
    result = {
        arg.arg: ast.unparse(default)
        for arg, default in zip(positional[len(positional) - len(defaults) :], defaults)
    }
    result.update(
        {arg.arg: ast.unparse(default) for arg, default in zip(args.kwonlyargs, args.kw_defaults)}
    )
    return result


def dataclass_fields(tree: ast.AST, class_name: str) -> dict[str, tuple[str, str, bool]]:
    """name -> (annotation, default, kw_only) for a dataclass's annotated fields."""
    classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == class_name]
    assert len(classes) == 1, f"expected one {class_name} class"
    fields: dict[str, tuple[str, str, bool]] = {}
    for node in classes[0].body:
        if not isinstance(node, ast.AnnAssign) or not isinstance(node.target, ast.Name):
            continue
        default = ast.unparse(node.value) if node.value is not None else ""
        kw_only = False
        if isinstance(node.value, ast.Call):
            kw_only = any(kw.arg == "kw_only" and ast.unparse(kw.value) == "True" for kw in node.value.keywords)
        fields[node.target.id] = (ast.unparse(node.annotation), default, kw_only)
    return fields


# ------------------------------------------------------------------- gate


def test_allowlist_is_well_formed() -> None:
    baseline = load_allowlist(ALLOWLIST)
    assert baseline, "the frozen debt baseline must not be empty"


def test_source_tree_matches_frozen_allowlist() -> None:
    counts = {rel: len(items) for rel, items in scan_tree().items()}
    assert baseline_violations(counts, load_allowlist(ALLOWLIST)) == []


# Verbatim wrapper definitions at base commit b7223c69 (red-before evidence).
BASE_COMMIT_METRICS_WRAPPERS = {
    "atomic/checkbox.py": (
        "def _metrics(font):\n"
        "    return QFontMetrics(font)\n"
    ),
    "atomic/radio.py": (
        "def _metrics(font):\n"
        "    return QFontMetrics(font)\n"
    ),
    "atomic/switch.py": (
        "def _metrics(font):\n"
        "    return QFontMetrics(font)\n"
    ),
    "atomic/custom_group_widget.py": (
        "def _metrics(font: QFont):\n"
        "    return QFontMetrics(font)\n"
    ),
    "composite/control_row.py": (
        "def _metrics(font: QFont):\n"
        "    return QFontMetrics(font)\n"
    ),
    "composite/simple_options_flyout/row.py": (
        "def _metrics(font: QFont):\n"
        "    return QFontMetrics(font)\n"
    ),
    "composite/sunburst_chart/chart_widget.py": (
        "def _font_extents(font: QFont) -> tuple[float, float]:\n"
        '    """Fractional ``(height, descent)`` used to centre the scene\'s text items."""\n'
        "    metrics = QFontMetricsF(font)\n"
        "    return metrics.height(), metrics.descent()\n"
    ),
}


def test_no_passthrough_metrics_wrappers_outside_text() -> None:
    violations: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        rel = path.resolve().relative_to(REPO_ROOT).as_posix()
        if rel.removeprefix(ALLOWLIST_PREFIX).startswith(TEXT_MODULE_PREFIX):
            continue
        for name in passthrough_metrics_wrappers(path.read_text(encoding="utf-8")):
            violations.append(f"{rel}::{name}")
    assert violations == []


def test_passthrough_wrapper_gate_catches_base_commit_wrappers() -> None:
    for tail, source in BASE_COMMIT_METRICS_WRAPPERS.items():
        assert scan_source(source), f"{tail}: AST ratchet missed the raw metrics site"
        expected = ["_font_extents"] if tail.endswith("chart_widget.py") else ["_metrics"]
        assert passthrough_metrics_wrappers(source) == expected, tail


def test_passthrough_wrapper_gate_catches_aliased_and_bound_proxies() -> None:
    aliased = (
        "from PySide6.QtGui import QFontMetricsF as FM\n"
        "def _extents(font):\n"
        "    return FM(font)\n"
    )
    bound = (
        "def _box(font):\n"
        "    fm = QFontMetrics(font)\n"
        "    return fm.ascent(), fm.descent(), fm.height()\n"
    )
    assert passthrough_metrics_wrappers(aliased) == ["_extents"]
    assert passthrough_metrics_wrappers(bound) == ["_box"]


BAD_SNIPPETS = {
    "drawText-any-receiver": """
def paint(self, painter, p, q):
    painter.drawText(
        q,
        int(Qt.AlignmentFlag.AlignLeft),
        "hello",
    )
    p.drawText(q, 0, "world")
    self._p.drawText(q, 0, "again")
""",
    "drawText-local-alias": """
def paint(p):
    draw = p.drawText
    draw(rect, 0, "hello")
""",
    "elidedText": """
def width(fm, text, limit):
    return fm.elidedText(text, Qt.TextElideMode.ElideRight, limit)
""",
    "QTextLayout-and-wrap-mode": """
from PySide6.QtGui import QTextLayout, QTextOption

def build(font, flags):
    layout = QTextLayout("word", font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    return layout, flags | Qt.TextFlag.TextWordWrap
""",
    "TextWordWrap-direct-import": """
from PySide6.QtCore.Qt.TextFlag import TextWordWrap
FLAGS = TextWordWrap
""",
    "QFontMetrics-constructions": """
from PySide6.QtGui import QFontMetrics, QFontMetricsF

def size(font, text):
    return QFontMetrics(font).horizontalAdvance(text), QFontMetricsF(font).height()
""",
    "aliased-QTextLayout-import": """
from PySide6.QtGui import QTextLayout as Layout
def build(font):
    return Layout("x", font)
""",
}


@pytest.mark.parametrize("name", sorted(BAD_SNIPPETS))
def test_scanner_flags_each_forbidden_primitive(name: str) -> None:
    assert scan_source(BAD_SNIPPETS[name]), f"{name} was not flagged"


def test_scanner_ignores_comments_docstrings_and_clean_code() -> None:
    clean = '''
"""Painter.drawText and fm.elidedText appear in this docstring."""

from sli_ui_toolkit.ui.widgets.text.plain import build_layout

# painter.drawText(rect, 0, "commented out")
# QFontMetrics(font).elidedText(text, 0, 80)


def paint(painter, layout):
    """Call layout.draw(painter, origin) instead of drawText."""
    return painter.font(), layout.lineCount()
'''
    assert scan_source(clean) == []


def test_scanner_counts_multiline_calls_once_per_site() -> None:
    hits = scan_source(
        "def paint(p, r):\n"
        "    p.drawText(\n"
        "        r,\n"
        "        0,\n"
        "        'x',\n"
        "    )\n"
    )
    assert len(hits) == 1
    assert hits[0].line == 2


def test_allowlist_rejects_growth_and_new_files() -> None:
    baseline = load_allowlist(ALLOWLIST)
    rel, (frozen, _reason) = next(iter(baseline.items()))
    assert baseline_violations({rel: frozen}, baseline) == []
    assert baseline_violations({rel: frozen - 1}, baseline) == []
    assert baseline_violations({rel: frozen + 1}, baseline) == [f"{rel}: {frozen + 1} finding(s) exceeds frozen {frozen}"]
    assert baseline_violations({"src/sli_ui_toolkit/new_module.py": 1}, baseline) == [
        "src/sli_ui_toolkit/new_module.py: 1 finding(s), not in the allowlist"
    ]


def test_adding_a_pattern_to_an_allowlisted_file_above_its_frozen_count_fails() -> None:
    baseline = load_allowlist(ALLOWLIST)
    rel, (frozen, _reason) = next(iter(baseline.items()))
    source = (REPO_ROOT / rel).read_text(encoding="utf-8")
    hits = scan_source(source + '\ndef _new(p, r):\n    p.drawText(r, 0, "new")\n', rel)
    assert len(hits) == frozen + 1
    assert baseline_violations({rel: len(hits)}, baseline) == [
        f"{rel}: {frozen + 1} finding(s) exceeds frozen {frozen}"
    ]


@pytest.mark.parametrize(
    "body",
    [
        "src/sli_ui_toolkit/a.py\t1\n",
        "src/sli_ui_toolkit/a.py\tabc\treason\n",
        "src/sli_ui_toolkit/a.py\t0\treason\n",
        "src/sli_ui_toolkit/a.py\t1\t\n",
        "tests/a.py\t1\treason\n",
        "src/sli_ui_toolkit/b.py\t1\treason\nsrc/sli_ui_toolkit/a.py\t1\treason\n",
        "src/sli_ui_toolkit/a.py\t1\treason\nsrc/sli_ui_toolkit/a.py\t2\treason\n",
    ],
)
def test_allowlist_rejects_malformed_or_duplicate_rows(tmp_path: Path, body: str) -> None:
    path = tmp_path / "allowlist.txt"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(AllowlistError):
        load_allowlist(path)


def test_scanner_runs_without_pyside6() -> None:
    script = (
        "import importlib.util, sys\n"
        "class Blocker:\n"
        "    def find_spec(self, fullname, path=None, target=None):\n"
        "        if fullname == 'PySide6' or fullname.startswith('PySide6.'):\n"
        "            raise ImportError('PySide6 blocked by the gate self-check')\n"
        "        return None\n"
        "sys.meta_path.insert(0, Blocker())\n"
        f"spec = importlib.util.spec_from_file_location('_text_gate', {str(Path(__file__))!r})\n"
        "mod = importlib.util.module_from_spec(spec)\n"
        "sys.modules[spec.name] = mod\n"
        "spec.loader.exec_module(mod)\n"
        "assert mod.scan_source('p.drawText(r, 0, \"x\")')\n"
        "assert not mod.scan_source('x = 1')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr


# --------------------------------------------------------- contract pins


def test_plain_module_owns_the_shared_helpers_with_defaults() -> None:
    tree = parse_tree("ui/widgets/text/plain.py")
    for name in (
        "build_layout",
        "wrapped_line_count",
        "paint_plain_block",
        "block_top",
        "line_height",
        "line_box",
        "text_advance",
        "measured_text_width",
        "measured_text_extents",
        "fractional_line_extents",
    ):
        found = functions_named(tree, name)
        assert len(found) == 1, f"expected one {name} in plain.py"
    signatures = {fn.name: keyword_defaults(fn) for fn in tree.body if isinstance(fn, ast.FunctionDef)}
    assert signatures["build_layout"]["wrap_anywhere"] == "False"
    assert signatures["wrapped_line_count"]["wrap_anywhere"] == "False"
    assert signatures["wrapped_line_count"]["reserve_lines"] == "0"
    assert signatures["paint_plain_block"]["wrap_anywhere"] == "False"
    assert signatures["paint_plain_block"]["reserve_lines"] == "0"
    assert signatures["block_top"]["reserve_lines"] == "0"


def test_only_plain_defines_the_shared_helpers() -> None:
    names = (
        "wrapped_line_count",
        "paint_plain_block",
        "line_height",
        "line_box",
        "text_advance",
        "measured_text_width",
        "measured_text_extents",
        "fractional_line_extents",
    )
    owners = {name: set() for name in names}
    for path in sorted(SRC.rglob("*.py")):
        rel = path.resolve().relative_to(REPO_ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for name in owners:
            if functions_named(tree, name):
                owners[name].add(rel)
    assert owners == {name: {PLAIN} for name in names}


def test_button_content_has_no_local_copy_or_text_word_wrap() -> None:
    tree = parse_tree("ui/widgets/buttons/content.py")
    assert not functions_named(tree, "wrapped_line_count")
    assert not [
        node
        for node in ast.walk(tree)
        if (isinstance(node, ast.Name) and node.id == "TextWordWrap")
        or (isinstance(node, ast.Attribute) and node.attr == "TextWordWrap")
    ]


def test_text_and_button_row_expose_the_wrap_options() -> None:
    text_tree = parse_tree("ui/widgets/text/text.py")
    config_fields = dataclass_fields(text_tree, "TextConfig")
    assert config_fields["wrap_anywhere"][:2] == ("bool", "False")
    assert config_fields["reserve_lines"][:2] == ("int", "0")

    init = [n for n in ast.walk(text_tree) if isinstance(n, ast.FunctionDef) and n.name == "__init__"]
    assert len(init) == 1
    defaults = keyword_defaults(init[0])
    assert defaults["wrap_anywhere"] == "False"
    assert defaults["reserve_lines"] == "0"

    row_fields = dataclass_fields(parse_tree("ui/widgets/buttons/content.py"), "ButtonRow")
    assert row_fields["wrap_anywhere"] == ("bool", "field(default=False, kw_only=True)", True)
    assert row_fields["reserve_lines"] == ("int", "field(default=0, kw_only=True)", True)
