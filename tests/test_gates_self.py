"""The host gates enforced on the toolkit's own source against a shrink-only baseline.

The token-ownership rules already have their own baseline in
``tests/token_ownership_baseline.json`` (``tests/test_gates.py``). The
remaining gate rules run here over ``src/sli_ui_toolkit`` with an explicit
per-rule/per-file baseline: a file may not gain findings and a fixed file must
lower its recorded count. Known debt (QSS sites, silent swallows, import-time
QColor constants, ...) is recorded in the baseline fixture rather than hidden
by a path exclusion.
"""

from __future__ import annotations

from pathlib import Path

from sli_ui_toolkit.gates import (
    RULES,
    baseline_violations,
    check_paths,
    findings_to_counts,
    load_baseline,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "src"
SELF_BASELINE = Path(__file__).resolve().parent / "fixtures" / "gates_self_baseline.json"

_TOKEN_RULES = (
    "token-ownership",
    "token-ownership-dynamic",
    "token-ownership-unresolved",
)
SELF_RULES = tuple(rule for rule in RULES if rule not in _TOKEN_RULES)


def _shrink_drift(counts, baseline) -> list[str]:
    """Baseline entries that overstate the current findings (a fixed file)."""
    stale: list[str] = []
    for rule, files in baseline.items():
        for path, allowed in files.items():
            actual = counts.get(rule, {}).get(path, 0)
            if actual < allowed:
                stale.append(
                    f"{rule}: {path} has {actual} finding(s), baseline records "
                    f"{allowed} — lower the baseline to {actual}"
                )
    return stale


def test_toolkit_source_stays_within_the_gates_baseline(monkeypatch) -> None:
    monkeypatch.chdir(REPO_ROOT)
    result = check_paths([SRC], SELF_RULES)
    assert result.errors == []
    counts = findings_to_counts(result.findings)
    baseline = load_baseline(SELF_BASELINE)
    assert set(baseline) <= set(SELF_RULES)

    violations = baseline_violations(counts, baseline)
    assert violations == [], (
        "non-token gate findings grew or appeared in a new file:\n"
        + "\n".join(violations)
    )
    stale = _shrink_drift(counts, baseline)
    assert stale == [], (
        "gate findings shrank — update tests/fixtures/gates_self_baseline.json "
        "so the ratchet keeps shrinking:\n" + "\n".join(stale)
    )


def test_known_debt_is_explicit_not_hidden() -> None:
    baseline = load_baseline(SELF_BASELINE)
    qss = baseline.get("toolkit-qss", {})
    assert qss, "known QSS debt must be recorded in the baseline, not excluded"
    assert any(path.endswith("minimalist_scrollbar.py") for path in qss)
    assert any(path.endswith("text_scroll.py") for path in qss)
    swallows = baseline.get("silent-swallow", {})
    assert swallows, "known silent-swallow debt must be recorded in the baseline"
    assert sum(swallows.values()) > 0


def test_baseline_ratchet_rejects_growth_and_stale_counts(tmp_path, monkeypatch) -> None:
    (tmp_path / "pkg").mkdir()
    source = tmp_path / "pkg" / "widget.py"
    source.write_text("def build(w):\n    w.setFixedWidth(240)\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    counts = findings_to_counts(
        check_paths(["pkg"], ["raw-chrome-px"]).findings
    )
    assert counts == {"raw-chrome-px": {"pkg/widget.py": 1}}
    assert baseline_violations(counts, counts) == []
    assert _shrink_drift(counts, counts) == []

    grown = {"raw-chrome-px": {"pkg/widget.py": 2}}
    assert baseline_violations(grown, counts)
    assert _shrink_drift(counts, grown)
