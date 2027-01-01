"""Host gates: each rule fires on the bad shape and stays quiet on the good one.

The package is a plain-AST checker, so these tests need no widget: they build
source strings, run the rules, and assert on `Finding` records. The CLI tests
drive `main()` in-process against a small fixture tree; the last test proves the
package imports in an interpreter where PySide6 is unreachable.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from sli_ui_toolkit.gates import (
    BaselineError,
    Finding,
    NEUTRAL_TOKENS,
    QT_PALETTE_ROLES,
    RULES,
    TABLE_PATHS,
    TOKEN_OWNERS,
    baseline_violations,
    check_paths,
    check_source,
    findings_to_counts,
    iter_python_files,
    load_baseline,
    main,
    token_ownership_family,
    write_baseline,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "src"


def findings_for(source: str, rule: str, path: str = "fixture.py") -> list[Finding]:
    return check_source(source, path, rules=[rule])


# ---------------------------------------------------------------- each rule


FIRES = {
    "toolkit-qss": """
from sli_ui_toolkit.widgets import Button
button = Button()
button.setStyleSheet("color: red;")
""",
    "raw-chrome-px": """
def build(widget):
    widget.setFixedWidth(240)
""",
    "double-scaled-px": """
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
size = scaled_px(scaled_px(8))
""",
    "qcolor-at-import": """
from PySide6.QtGui import QColor
ACCENT = QColor("#0078d4")
""",
    "empty-stylesheet": """
def build(widget):
    widget.setStyleSheet("")
""",
    "silent-swallow": """
try:
    widget.update()
except Exception:
    pass
""",
    "token-ownership": """
def paint(self):
    return self.theme_manager.get_color("button.default.background")
""",
    "token-ownership-dynamic": """
prefix = "button.primary"
def paint(tm):
    return tm.get_color(f"{prefix}.bottom.edge")
""",
    "token-ownership-unresolved": """
def paint(tm, variant):
    return tm.get_color(f"{variant.token_prefix}.border")
""",
    "nav-key-authority": """
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication
class Stray:
    def __init__(self):
        QApplication.instance().installEventFilter(self)
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            return True
        return False
""",
}

CLEAN = {
    "toolkit-qss": """
from PySide6.QtWidgets import QLabel
label = QLabel()
label.setStyleSheet("color: red;")
""",
    "raw-chrome-px": """
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
def build(widget):
    widget.setFixedWidth(scaled_px(240))
    widget.setFixedHeight(0)
    widget.setContentsMargins(0, 0, 0, 0)
""",
    "double-scaled-px": """
from sli_ui_toolkit.widgets import Button
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
button = Button(size=(36, 36))
width = scaled_px(36)
""",
    "qcolor-at-import": """
from PySide6.QtGui import QColor
def accent():
    return QColor("#0078d4")
""",
    "empty-stylesheet": """
def build(widget):
    widget.setStyleSheet("QWidget { background: transparent; }")
""",
    "silent-swallow": """
try:
    widget.update()
except Exception:
    pass  # the C++ object may already be gone; nothing to do
""",
    "token-ownership": """
class Palette:
    ACCENT = "accent"
    SURFACE = "surface.list"
    ROLE = "WindowText"
""",
    "token-ownership-dynamic": """
prefix = "surface"
def paint(tm):
    return tm.get_color(f"{prefix}.background")
""",
    "token-ownership-unresolved": """
def paint(tm):
    return tm.get_color("button.default.background")
""",
    "nav-key-authority": """
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication
class Passive:
    def __init__(self):
        QApplication.instance().installEventFilter(self)
    def eventFilter(self, obj, event):
        return event.type() == QEvent.Type.MouseButtonPress
""",
}


@pytest.mark.parametrize("rule", sorted(FIRES))
def test_rule_fires_on_the_bad_shape(rule: str) -> None:
    findings = findings_for(FIRES[rule], rule)
    assert findings, f"{rule} did not fire"
    assert all(finding.rule == rule for finding in findings)
    assert all(finding.path == "fixture.py" for finding in findings)
    assert all(finding.line > 0 for finding in findings)


@pytest.mark.parametrize("rule", sorted(CLEAN))
def test_rule_stays_quiet_on_the_good_shape(rule: str) -> None:
    assert findings_for(CLEAN[rule], rule) == []


# ------------------------------------------------------ toolkit-qss resolution


def test_toolkit_qss_reports_unresolved_receivers() -> None:
    source = """
def paint(widget):
    widget.setStyleSheet("color: red;")
"""
    findings = findings_for(source, "toolkit-qss")
    assert len(findings) == 1
    assert "unresolved" in findings[0].message


def test_toolkit_qss_resolves_module_attribute_constructor() -> None:
    source = """
import sli_ui_toolkit.widgets as toolkit
toolkit.Button().setStyleSheet("color: red;")
"""
    assert len(findings_for(source, "toolkit-qss")) == 1


def test_toolkit_qss_resolves_a_toolkit_subclass_self() -> None:
    source = """
from sli_ui_toolkit.widgets import Button

class Mine(Button):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("color: red;")
"""
    findings = findings_for(source, "toolkit-qss")
    assert len(findings) == 1
    assert "unresolved" not in findings[0].message


def test_toolkit_qss_ignores_an_empty_stylesheet() -> None:
    """``empty-stylesheet`` owns that shape; one site, one finding."""
    source = """
from sli_ui_toolkit.widgets import Button
button = Button()
button.setStyleSheet("")
"""
    assert findings_for(source, "toolkit-qss") == []
    assert len(findings_for(source, "empty-stylesheet")) == 1


def test_toolkit_qss_allows_application_level_stylesheets() -> None:
    """App-level QSS is the documented path for stock/native widgets."""
    source = """
from PySide6.QtWidgets import QApplication

def apply(app: QApplication | None, qss: str) -> None:
    if app is not None:
        app.setStyleSheet(qss)
    QApplication.instance().setStyleSheet(qss)
"""
    assert findings_for(source, "toolkit-qss") == []


# ------------------------------------------------------------ rule internals


def test_raw_chrome_px_covers_every_gated_call() -> None:
    source = """
def build(w, layout):
    w.setFixedHeight(32)
    w.setMinimumSize(10, 10)
    w.setMaximumWidth(400)
    w.resize(640, 480)
    w.setContentsMargins(12, 8, 12, 8)
    layout.setSpacing(6)
"""
    findings = findings_for(source, "raw-chrome-px")
    assert len(findings) == 6


def test_raw_chrome_px_accepts_structural_sentinels() -> None:
    source = """
def build(w):
    w.setFixedWidth(0)
    w.setFixedHeight(1)
    w.setMaximumWidth(16777215)
"""
    assert findings_for(source, "raw-chrome-px") == []


def test_double_scaled_px_flags_design_size_argument() -> None:
    source = """
from sli_ui_toolkit.widgets import Button, ButtonConfig
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
button = Button(size=(scaled_px(36), scaled_px(36)))
config = ButtonConfig(size=(scaled_px(36), 36))
"""
    findings = findings_for(source, "double-scaled-px")
    assert len(findings) == 2
    assert "Button" in findings[0].message
    assert "ButtonConfig" in findings[1].message


def test_qcolor_at_import_flags_a_class_body() -> None:
    source = """
from PySide6.QtGui import QColor

class Palette:
    ACCENT = QColor("#0078d4")
"""
    assert len(findings_for(source, "qcolor-at-import")) == 1


def test_silent_swallow_accepts_a_logging_handler() -> None:
    source = """
try:
    widget.update()
except Exception:
    logger.debug("update skipped")
"""
    assert findings_for(source, "silent-swallow") == []


def test_rule_registry_is_the_documented_set() -> None:
    assert list(RULES) == [
        "toolkit-qss",
        "raw-chrome-px",
        "double-scaled-px",
        "qcolor-at-import",
        "empty-stylesheet",
        "silent-swallow",
        "token-ownership",
        "token-ownership-dynamic",
        "token-ownership-unresolved",
        "painter-token-resolve",
        "nav-key-authority",
    ]


def test_painter_token_resolve_fires_on_a_direct_palette_read_in_an_adopting_painter() -> None:
    source = """
def draw(ctx, tm):
    return tm.get_color("accent")
"""
    findings = findings_for(
        source, "painter-token-resolve",
        path="src/sli_ui_toolkit/ui/widgets/buttons/layers/focus.py")
    assert findings, "a direct get_color in an adopting painter did not fire"
    assert all(finding.rule == "painter-token-resolve" for finding in findings)


def test_painter_token_resolve_allows_resolve_token_and_try_probes() -> None:
    source = """
def draw(ctx, tm):
    accent = resolve_token(ctx.widget, "accent")
    optional = tm.try_get_color("input.underline")
    return accent, optional
"""
    assert findings_for(
        source, "painter-token-resolve",
        path="src/sli_ui_toolkit/ui/widgets/buttons/layers/focus.py") == []


def test_painter_token_resolve_ignores_paths_outside_the_adopting_families() -> None:
    source = """
def draw(tm):
    return tm.get_color("timeline.text")
"""
    assert findings_for(
        source, "painter-token-resolve",
        path="src/sli_ui_toolkit/ui/widgets/helpers/motion.py") == []


def test_painter_token_resolve_allows_the_documented_fallback_arms() -> None:
    source = """
def draw(ctx, tm):
    return tm.get_color(divider.fallback_token)
"""
    assert findings_for(
        source, "painter-token-resolve",
        path="src/sli_ui_toolkit/ui/widgets/buttons/layers/divider.py") == []


@pytest.mark.parametrize(
    "path",
    [
        "src/sli_ui_toolkit/ui/widgets/atomic/minimalist_scrollbar.py",
        "src/sli_ui_toolkit/ui/widgets/atomic/custom_group_widget.py",
        "src/sli_ui_toolkit/ui/widgets/atomic/image_label.py",
        "src/sli_ui_toolkit/ui/widgets/atomic/loading_spinner.py",
        "src/sli_ui_toolkit/ui/widgets/atomic/surface_panel.py",
        "src/sli_ui_toolkit/ui/widgets/atomic/text_labels.py",
        "src/sli_ui_toolkit/ui/widgets/composite/control_row.py",
        "src/sli_ui_toolkit/ui/widgets/composite/menustrip/widget.py",
        "src/sli_ui_toolkit/ui/widgets/composite/base_flyout/style.py",
        "src/sli_ui_toolkit/ui/widgets/composite/splitter.py",
        "src/sli_ui_toolkit/ui/widgets/composite/list_panel/style.py",
        "src/sli_ui_toolkit/ui/widgets/composite/sidebar_nav_list/widget.py",
        "src/sli_ui_toolkit/ui/widgets/composite/text_list_widget.py",
        "src/sli_ui_toolkit/ui/widgets/composite/console_view.py",
        "src/sli_ui_toolkit/ui/widgets/composite/calendar_widget/widget.py",
        "src/sli_ui_toolkit/ui/widgets/composite/toast/notification.py",
        "src/sli_ui_toolkit/ui/widgets/composite/dialog_shell.py",
        "src/sli_ui_toolkit/ui/widgets/composite/markdown_help_dialog.py",
        "src/sli_ui_toolkit/ui/widgets/composite/top_tab_bar/bar.py",
        "src/sli_ui_toolkit/ui/widgets/composite/adaptive_tab_strip/tab_bar.py",
        "src/sli_ui_toolkit/ui/widgets/composite/sunburst_chart/chart_widget.py",
        "src/sli_ui_toolkit/ui/widgets/composite/timeline_widget/theme.py",
        "src/sli_ui_toolkit/ui/widgets/overlays/drag_drop_overlay.py",
        "src/sli_ui_toolkit/ui/widgets/composite/text_scroll.py",
        "src/sli_ui_toolkit/ui/widgets/text/text.py",
        "src/sli_ui_toolkit/ui/widgets/text/engine/layout/paint.py",
        "src/sli_ui_toolkit/ui/widgets/helpers/edge_fade.py",
        "src/sli_ui_toolkit/ui/widgets/helpers/underline_painter.py",
        "src/sli_ui_toolkit/ui/dialogs/message_dialog.py",
        "src/sli_ui_toolkit/ui/widgets/composite/base_flyout/widget.py",
        "src/sli_ui_toolkit/ui/windows/custom_title_bar/zones.py",
        "src/sli_ui_toolkit/ui/windows/rounded_body.py",
    ],
)
def test_painter_token_resolve_covers_every_adopting_painter_family(path: str) -> None:
    """A direct get_color in any adopting painter family fails the gate."""
    source = 'def draw(self, tm):\n    return tm.get_color("accent")\n'
    findings = findings_for(source, "painter-token-resolve", path=path)
    assert findings, f"{path} is not covered by painter-token-resolve"


def test_the_audit_inventory_covers_every_get_color_site_under_ui() -> None:
    """Every painter file under ui/ with a get_color call is gated or a documented helper."""
    documented_helpers = (
        "ui/inspector/",
        "ui/widgets/buttons/variants.py",  # widget-less variant table; painter passes a token proxy
    )
    from sli_ui_toolkit.gates.rules import PAINTER_TOKEN_PATHS

    uncovered: list[str] = []
    for path in (SRC / "sli_ui_toolkit" / "ui").rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if ".get_color(" not in source:
            continue
        normalised = path.as_posix()
        if any(fragment in normalised for fragment in documented_helpers):
            continue
        if not any(fragment in normalised for fragment in PAINTER_TOKEN_PATHS):
            uncovered.append(normalised)
    assert uncovered == [], f"get_color sites outside the adopting-painter gate: {uncovered}"


def test_finding_format_is_path_line_rule_message() -> None:
    assert Finding("raw-chrome-px", "app/x.py", 7, "msg").format() == (
        "app/x.py:7: raw-chrome-px: msg"
    )


def test_counts_group_by_rule_then_path() -> None:
    findings = [
        Finding("raw-chrome-px", "a.py", 1, "x"),
        Finding("raw-chrome-px", "a.py", 2, "y"),
        Finding("toolkit-qss", "b.py", 3, "z"),
    ]
    assert findings_to_counts(findings) == {
        "raw-chrome-px": {"a.py": 2},
        "toolkit-qss": {"b.py": 1},
    }


# ------------------------------------------------------------------ baseline


def _key(path: Path) -> str:
    """The baseline key the CLI records: the resolved path in POSIX spelling.

    `str(path)` does not survive the border: on Windows it carries backslashes
    and a drive letter, and the scan keys findings through
    `Path.as_posix()` - so a baseline compared against `str(source)` reads as
    "a new file with findings" (measured Windows 11 / PySide6 6.8, 2026-12-11).
    """
    return path.resolve().as_posix()


def _write_bad_file(path: Path, count: int) -> None:
    calls = "\n".join(f"    w.setFixedWidth({10 + index})" for index in range(count))
    path.write_text(f"def build(w):\n{calls}\n", encoding="utf-8")


def test_baseline_accepts_a_shrinking_count(tmp_path: Path) -> None:
    source = tmp_path / "app.py"
    _write_bad_file(source, count=1)
    baseline = tmp_path / "baseline.json"
    baseline.write_text(
        json.dumps(
            {"version": 1, "counts": {"raw-chrome-px": {_key(source): 2}}}
        ),
        encoding="utf-8",
    )
    assert main([str(source), "--baseline", str(baseline)]) == 0


def test_baseline_rejects_a_growing_count(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "app.py"
    _write_bad_file(source, count=2)
    baseline = tmp_path / "baseline.json"
    baseline.write_text(
        json.dumps(
            {"version": 1, "counts": {"raw-chrome-px": {_key(source): 1}}}
        ),
        encoding="utf-8",
    )
    assert main([str(source), "--baseline", str(baseline)]) == 1
    assert "grown" in capsys.readouterr().err


def test_baseline_rejects_a_new_file_with_findings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "app.py"
    _write_bad_file(source, count=1)
    baseline = tmp_path / "baseline.json"
    baseline.write_text(
        json.dumps(
            {"version": 1, "counts": {"raw-chrome-px": {_key(tmp_path / "other.py"): 1}}}
        ),
        encoding="utf-8",
    )
    assert main([str(source), "--baseline", str(baseline)]) == 1
    assert "not in the baseline" in capsys.readouterr().err


def test_write_baseline_round_trips(tmp_path: Path) -> None:
    source = tmp_path / "app.py"
    _write_bad_file(source, count=2)
    baseline = tmp_path / "nested" / "baseline.json"
    assert main([str(source), "--write-baseline", str(baseline)]) == 0
    assert load_baseline(baseline) == {"raw-chrome-px": {_key(source): 2}}
    assert main([str(source), "--baseline", str(baseline)]) == 0


def test_a_baseline_written_with_backslashes_still_matches(tmp_path: Path) -> None:
    """A baseline authored on Windows (`str(Path)`) must ratchet, not read as a new file.

    The scan keys findings with `as_posix()`, so the same file spelled with
    backslashes used to match nothing and every entry reported "new file with
    findings" (measured Windows 11 / PySide6 6.8, 2026-12-11).
    """
    source = tmp_path / "app.py"
    _write_bad_file(source, count=1)
    baseline = tmp_path / "baseline.json"
    # On Windows str(Path) already uses backslashes, so the old `!= str(source)`
    # assertion failed before the test could check anything. The contract is
    # that the baseline uses the native backslash spelling; on POSIX the
    # replace() below produces that spelling instead.
    windows_spelling = str(source).replace("/", "\\")
    assert "\\" in windows_spelling, "the fixture must use the native backslash spelling"
    baseline.write_text(
        json.dumps({"version": 1, "counts": {"raw-chrome-px": {windows_spelling: 2}}}),
        encoding="utf-8",
    )
    assert load_baseline(baseline) == {"raw-chrome-px": {_key(source): 2}}
    assert main([str(source), "--baseline", str(baseline)]) == 0


def test_load_baseline_rejects_a_non_mapping(tmp_path: Path) -> None:
    baseline = tmp_path / "baseline.json"
    baseline.write_text("[]", encoding="utf-8")
    with pytest.raises(BaselineError):
        load_baseline(baseline)


def test_baseline_violation_message_is_per_file() -> None:
    counts = {"raw-chrome-px": {"a.py": 3}}
    assert baseline_violations(counts, {}) == [
        "raw-chrome-px: a.py has 3 finding(s) and is not in the baseline "
        "(new file with findings)"
    ]
    assert baseline_violations(counts, {"raw-chrome-px": {"a.py": 4}}) == []


# ---------------------------------------------------------------------- CLI


@pytest.fixture
def fixture_tree(tmp_path: Path) -> Path:
    tree = tmp_path / "app"
    (tree / ".venv" / "lib").mkdir(parents=True)
    (tree / "widgets").mkdir()
    (tree / "widgets" / "panel.py").write_text(
        "def build(w):\n    w.setFixedWidth(240)\n", encoding="utf-8"
    )
    (tree / "clean.py").write_text(
        "from sli_ui_toolkit.ui.managers.ui_scale import scaled_px\n"
        "def build(w):\n    w.setFixedWidth(scaled_px(240))\n",
        encoding="utf-8",
    )
    (tree / ".venv" / "lib" / "ignored.py").write_text(
        "def build(w):\n    w.setFixedWidth(240)\n", encoding="utf-8"
    )
    return tree


def test_cli_scans_a_tree_and_reports_json(
    fixture_tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(fixture_tree), "--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["findings"] == 1
    assert payload["findings"][0]["rule"] == "raw-chrome-px"
    assert payload["findings"][0]["path"].endswith("widgets/panel.py")
    assert payload["errors"] == []
    reported = {path for files in payload["counts"].values() for path in files}
    assert all(".venv" not in path for path in reported)


def test_cli_skips_vendored_directories(fixture_tree: Path) -> None:
    files = [path.name for path in iter_python_files([fixture_tree])]
    assert files == ["clean.py", "panel.py"]


def test_cli_rule_filter_runs_one_rule(
    fixture_tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(fixture_tree), "--rule", "empty-stylesheet"]) == 0
    assert "no findings" in capsys.readouterr().out
    assert main([str(fixture_tree), "--rule", "raw-chrome-px"]) == 1


def test_cli_clean_tree_exits_zero(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "clean.py").write_text("value = 1\n", encoding="utf-8")
    assert main([str(tmp_path)]) == 0
    assert "no findings" in capsys.readouterr().out


def test_cli_reports_a_missing_path_as_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(tmp_path / "missing")]) == 2
    assert "no such file or directory" in capsys.readouterr().err


# ------------------------------------------------------- no PySide6 required


def test_package_imports_without_pyside6(tmp_path: Path) -> None:
    script = tmp_path / "standalone.py"
    script.write_text(
        """
import importlib.util
import sys

class Blocker:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "PySide6" or fullname.startswith("PySide6."):
            raise ImportError("PySide6 blocked by the gate self-check")
        return None

sys.meta_path.insert(0, Blocker())
root = sys.argv[1]
spec = importlib.util.spec_from_file_location(
    "_gates_standalone", root + "/__init__.py",
    submodule_search_locations=[root],
)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
assert sorted(module.RULES) == [
    "double-scaled-px", "empty-stylesheet", "nav-key-authority",
    "painter-token-resolve", "qcolor-at-import", "raw-chrome-px",
    "silent-swallow", "token-ownership", "token-ownership-dynamic",
    "token-ownership-unresolved", "toolkit-qss",
]
assert not [name for name in sys.modules if name.startswith("PySide6")]
findings = module.check_source("def build(w):\\n    w.setFixedWidth(240)\\n")
assert [finding.rule for finding in findings] == ["raw-chrome-px"]
print("ok")
""",
        encoding="utf-8",
    )
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(SRC)
    environment.pop("QT_QPA_PLATFORM", None)
    completed = subprocess.run(
        [sys.executable, str(script), str(SRC / "sli_ui_toolkit" / "gates")],
        capture_output=True,
        text=True,
        env=environment,
        cwd=REPO_ROOT,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "ok"


# --------------------------------------------------- qcolor palette exemption
_PALETTE_SOURCE = 'from PySide6.QtGui import QColor\n\nWINDOW = QColor("#101010")\n'


def test_qcolor_palette_module_is_exempt_by_default(tmp_path):
    (tmp_path / "palettes.py").write_text(_PALETTE_SOURCE)
    result = __import__("sli_ui_toolkit.gates", fromlist=["check_paths"]).check_paths([tmp_path])
    assert not [f for f in result.findings if f.rule == "qcolor-at-import"]


def test_qcolor_widget_module_still_reports(tmp_path):
    (tmp_path / "widgets.py").write_text(_PALETTE_SOURCE)
    result = __import__("sli_ui_toolkit.gates", fromlist=["check_paths"]).check_paths([tmp_path])
    assert [f for f in result.findings if f.rule == "qcolor-at-import"]


def test_qcolor_allow_glob_exempts_a_custom_palette_name(tmp_path):
    (tmp_path / "my_colors.py").write_text(_PALETTE_SOURCE)
    from sli_ui_toolkit.gates import check_paths

    assert [f for f in check_paths([tmp_path]).findings if f.rule == "qcolor-at-import"]
    allowed = check_paths([tmp_path], qcolor_allow=("my_colors.py",))
    assert not [f for f in allowed.findings if f.rule == "qcolor-at-import"]


# --------------------------------------------------------- token ownership

TOKEN_BASELINE = REPO_ROOT / "tests" / "token_ownership_baseline.json"

TOKEN_RULES = (
    "token-ownership",
    "token-ownership-dynamic",
    "token-ownership-unresolved",
)


def token_findings(source: str, path: str, rule: str = "token-ownership"):
    return check_source(source, path, rules=[rule])


def test_token_ownership_reports_a_cross_family_literal() -> None:
    """`input` reads `dialog.text`: the borrow the investigation counted."""
    source = """
def paint(self):
    return self.theme_manager.get_color("dialog.text")
"""
    findings = token_findings(source, "src/app/atomic/custom_line_edit.py")
    assert [finding.rule for finding in findings] == ["token-ownership"]
    assert "dialog" in findings[0].message
    assert "input" in findings[0].message


def test_token_ownership_allows_the_files_own_family() -> None:
    source = """
def paint(self):
    return self.theme_manager.get_color("button.default.background")
"""
    assert token_findings(source, "src/app/widgets/buttons/layers/background.py") == []


@pytest.mark.parametrize(
    "token",
    [
        "accent",
        "link",
        "separator.color",
        "shadow.color",
        "surface.background",
        "Window",
        "Base",
        "Text",
        "HighlightedText",
        "BrightText",
    ],
)
def test_token_ownership_allows_neutral_tokens(token: str) -> None:
    source = f'def paint(tm):\n    return tm.get_color("{token}")\n'
    assert token_findings(source, "src/app/widgets/atomic/slider.py") == []


def test_token_ownership_ignores_strings_that_are_not_palette_keys() -> None:
    source = """
def paint(self):
    self.setToolTip("dialog.text is not a key in this sentence")
    return "app/dialog.text"
"""
    assert token_findings(source, "src/app/widgets/atomic/slider.py") == []


def test_token_ownership_comment_override_claims_a_family() -> None:
    source = """
# token-family: button
def paint(tm):
    return tm.get_color("button.primary.background")
"""
    helper = "src/app/widgets/helpers/underline.py"
    assert token_findings(source, helper) == []
    without = source.replace("# token-family: button\n", "")
    assert len(token_findings(without, helper)) == 1


def test_token_ownership_comment_override_switches_the_owner() -> None:
    """Overriding to another family makes the old family's token the borrow."""
    source = """
# token-family: dialog
def paint(tm):
    return tm.get_color("button.default.background")
"""
    assert len(token_findings(source, "src/app/widgets/buttons/layers/x.py")) == 1


def test_token_ownership_override_must_be_a_real_comment() -> None:
    """The declaration is read from comments, not from a docstring."""
    source = '''
def family():
    """Declare a shared helper with # token-family: button."""
    return "button.default.background"
'''
    findings = token_findings(source, "src/app/widgets/helpers/underline.py")
    assert len(findings) == 1
    assert token_ownership_family("src/app/widgets/helpers/underline.py", source) is None


def test_token_ownership_dynamic_allows_a_literal_own_family_prefix() -> None:
    source = """
prefix = "slider.track"
def paint(tm):
    return tm.get_color(f"{prefix}.background")
"""
    assert token_findings(
        source, "src/app/atomic/slider.py", "token-ownership-dynamic"
    ) == []


def test_token_ownership_dynamic_reports_another_family_prefix() -> None:
    source = """
token_prefix = "button.primary"
def paint(tm):
    return tm.get_color(f"{token_prefix}.bottom.edge")
"""
    findings = token_findings(
        source, "src/app/atomic/slider.py", "token-ownership-dynamic"
    )
    assert len(findings) == 1
    assert "token_prefix" in findings[0].message
    assert "button" in findings[0].message


def test_token_ownership_unresolved_names_the_variable() -> None:
    source = """
def paint(tm, variant):
    return tm.get_color(f"{variant.token_prefix}.border")
"""
    findings = token_findings(
        source, "src/app/widgets/buttons/layers/background.py",
        "token-ownership-unresolved",
    )
    assert len(findings) == 1
    assert "variant.token_prefix" in findings[0].message


def test_token_ownership_ignores_prose_f_strings() -> None:
    source = """
def describe(self):
    return f"{self._name}.emit(...) is blocked for this receiver"
"""
    for rule in TOKEN_RULES:
        assert token_findings(source, "src/app/atomic/slider.py", rule) == []


def test_token_ownership_palette_module_is_exempt(tmp_path: Path) -> None:
    (tmp_path / "palettes.py").write_text(
        'KEYS = {"button.default.background": "#fff", "dialog.text": "#000"}\n',
        encoding="utf-8",
    )
    (tmp_path / "panel.py").write_text(
        'KEY = "dialog.text"\n', encoding="utf-8"
    )
    result = check_paths([tmp_path], TOKEN_RULES)
    reported = {finding.path for finding in result.findings}
    assert not any(path.endswith("palettes.py") for path in reported)
    assert any(path.endswith("panel.py") for path in reported)


def test_token_ownership_family_map_and_neutrals() -> None:
    assert token_ownership_family("src/app/widgets/buttons/x.py") == "button"
    assert token_ownership_family("src/app/widgets/comboboxes/x.py") == "input"
    assert token_ownership_family("src/app/widgets/comboboxes/_overlay.py") == "list_item"
    assert token_ownership_family("src/app/atomic/spinbox.py") == "input"
    assert token_ownership_family("src/app/atomic/text_labels.py") == "label"
    assert token_ownership_family("src/app/dialogs/x.py") == "dialog"
    assert token_ownership_family("src/app/widgets/text/engine/x.py") == "label"
    assert token_ownership_family("src/app/ui/managers/theme_manager.py") is None
    assert {"accent", "link", "separator", "shadow", "surface"} <= NEUTRAL_TOKENS
    assert TOKEN_OWNERS["color_dialog"] == "dialog"
    assert "WindowText" in QT_PALETTE_ROLES


def test_token_ownership_baseline_is_not_exceeded(monkeypatch) -> None:
    """The library's accepted borrows may shrink, never grow."""
    monkeypatch.chdir(REPO_ROOT)
    result = check_paths([SRC], TOKEN_RULES)
    assert result.errors == []
    counts = findings_to_counts(result.findings)
    assert baseline_violations(counts, load_baseline(TOKEN_BASELINE)) == []


def test_token_ownership_baseline_records_only_token_rules() -> None:
    assert set(load_baseline(TOKEN_BASELINE)) <= set(TOKEN_RULES)


# ------------------------------------------- token tables are not painters

_TABLE_SOURCE = '''
LOOKUP = {"dialog.text": "text", "button.default.background": "fill"}

def lookup(tm, variant):
    return tm.get_color(f"{variant.token_prefix}.border")
'''

_TABLE_FILES = (
    "src/sli_ui_toolkit/ui/inspector/families/inputs.py",
    "src/sli_ui_toolkit/ui/inspector/code/editor.py",
    "src/sli_ui_toolkit/ui/widgets/buttons/variants.py",
    "src/sli_ui_toolkit/ui/widgets/text/variants.py",
)

_PAINTER_LAYER = "src/sli_ui_toolkit/ui/widgets/buttons/layers/background.py"


@pytest.mark.parametrize("rule", TOKEN_RULES)
@pytest.mark.parametrize("path", _TABLE_FILES)
def test_token_tables_are_exempt(rule: str, path: str) -> None:
    """A table displays or maps other families' keys; it paints nothing."""
    assert token_findings(_TABLE_SOURCE, path, rule) == []


def test_token_painter_layer_is_still_flagged() -> None:
    """Exempting ``buttons/variants.py`` must not excuse the painter beside it."""
    source = 'def paint(tm, variant):\n    return tm.get_color(f"{variant.token_prefix}.border")\n'
    findings = token_findings(source, _PAINTER_LAYER, "token-ownership-unresolved")
    assert len(findings) == 1
    assert "variant.token_prefix" in findings[0].message


def test_token_prefix_declaration_binds_a_runtime_prefix() -> None:
    source = (
        "# token-prefix: variant.token_prefix -> button\n"
        'def paint(tm, variant):\n'
        '    return tm.get_color(f"{variant.token_prefix}.border")\n'
    )
    assert token_findings(source, _PAINTER_LAYER, "token-ownership-unresolved") == []
    assert token_findings(source, _PAINTER_LAYER, "token-ownership-dynamic") == []


def test_token_prefix_declaration_follows_a_local_alias() -> None:
    source = (
        "# token-prefix: variant.token_prefix -> button\n"
        "def paint(tm, variant):\n"
        "    prefix = variant.token_prefix\n"
        '    return tm.get_color(f"{prefix}.background.hover")\n'
    )
    assert token_findings(source, _PAINTER_LAYER, "token-ownership-unresolved") == []


def test_token_prefix_declaration_naming_another_family_is_a_borrow() -> None:
    source = (
        "# token-prefix: variant.token_prefix -> slider\n"
        'def paint(tm, variant):\n'
        '    return tm.get_color(f"{variant.token_prefix}.border")\n'
    )
    dynamic = token_findings(source, _PAINTER_LAYER, "token-ownership-dynamic")
    assert len(dynamic) == 1
    assert "slider" in dynamic[0].message
    assert token_findings(source, _PAINTER_LAYER, "token-ownership-unresolved") == []


def test_token_prefix_declaration_must_be_a_real_comment() -> None:
    source = '''
def paint(tm, variant):
    """Declare the prefix with # token-prefix: variant.token_prefix -> button."""
    return tm.get_color(f"{variant.token_prefix}.border")
'''
    findings = token_findings(source, _PAINTER_LAYER, "token-ownership-unresolved")
    assert len(findings) == 1


def test_token_ownership_baseline_dropped_the_tables() -> None:
    recorded = [path for files in load_baseline(TOKEN_BASELINE).values() for path in files]
    leaked = [
        path
        for path in recorded
        if any(fragment in path.replace("\\", "/") for fragment in TABLE_PATHS)
    ]
    assert leaked == []
    assert _PAINTER_LAYER not in recorded


def test_token_ownership_baseline_shrank_with_the_table_exemption() -> None:
    """149 entries before the exemption; the ratchet may only go down from 44."""
    baseline = load_baseline(TOKEN_BASELINE)
    total = sum(count for files in baseline.values() for count in files.values())
    assert total <= 44
