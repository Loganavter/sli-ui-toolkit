"""Red/green fixtures for the two comment gates, shared by all four repos.

The test file is copied with the checkers. It finds the repo root by walking up
to the directory that owns ``scripts/check_comment_residue.py``. The residue
checker is required — a missing script fails rather than skipping. The citation
smoke skips only when the repo has not adopted the citation checker at all; if
adoption markers exist (allowlist/baseline) and the script is missing, it fails.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

_RESIDUE_SCRIPT = "check_comment_residue.py"
_CITATION_SCRIPT = "check_comment_citations.py"
_CITATION_MARKERS = (
    "scripts/comment_citations_allow.txt",
    "scripts/comment_citations_baseline.txt",
)


class RequiredCheckerMissing(FileNotFoundError):
    """A checker the repository expects is absent."""


def find_repo_root(start: Path) -> Path:
    """Walk up from *start* to the directory owning the residue checker."""
    for parent in start.parents:
        if (parent / "scripts" / _RESIDUE_SCRIPT).exists():
            return parent
    raise RequiredCheckerMissing(
        f"scripts/{_RESIDUE_SCRIPT} not present in this checkout"
    )


def citation_checker(root: Path) -> Path | None:
    """The citation checker path, ``None`` when genuinely not adopted.

    Adoption is evidenced by the allowlist/baseline files; a repo carrying
    those markers without the script is a broken adoption and raises.
    """
    script = root / "scripts" / _CITATION_SCRIPT
    if script.is_file():
        return script
    markers = [name for name in _CITATION_MARKERS if (root / name).exists()]
    if markers:
        raise RequiredCheckerMissing(
            f"scripts/{_CITATION_SCRIPT} is missing but citation checker files "
            f"are adopted in this checkout: {markers}"
        )
    return None


def repo_root() -> Path:
    try:
        return find_repo_root(Path(__file__).resolve())
    except RequiredCheckerMissing as error:
        pytest.fail(str(error))


def run(script: Path, *args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=cwd,
        text=True,
        capture_output=True,
    )


def test_residue_ratchet_red_then_green(tmp_path: Path) -> None:
    root = repo_root()
    src = tmp_path / "src"
    src.mkdir()
    target = src / "a.py"
    baseline = tmp_path / "baseline.txt"
    target.write_text("def f():\n    # self.old_call()\n    return 1\n")

    made = run(
        root / "scripts" / "check_comment_residue.py",
        "--root", "src", "--baseline", str(baseline), "--update-baseline",
        cwd=tmp_path,
    )
    assert made.returncode == 0, made.stderr
    assert "a.py\t1" in baseline.read_text()

    green = run(
        root / "scripts" / "check_comment_residue.py",
        "--root", "src", "--baseline", str(baseline),
        cwd=tmp_path,
    )
    assert green.returncode == 0, green.stdout

    target.write_text(
        "def f():\n    # self.old_call()\n    # AI: generated this helper\n    return 1\n"
    )
    red = run(
        root / "scripts" / "check_comment_residue.py",
        "--root", "src", "--baseline", str(baseline),
        cwd=tmp_path,
    )
    assert red.returncode == 1
    assert "agent-attribution" in red.stdout


def test_residue_ignores_prose_that_parses(tmp_path: Path) -> None:
    root = repo_root()
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text(
        "def f():\n"
        "    # scaled_px(36)\n"
        "    # paused (item, gen)\n"
        "    # why: the clamp ate the last motion\n"
        "    return 1\n"
    )
    result = run(root / "scripts" / "check_comment_residue.py", "--root", "src", cwd=tmp_path)
    assert result.returncode == 0, result.stdout


def test_citation_checker_red_then_green(tmp_path: Path) -> None:
    root = repo_root()
    try:
        script = citation_checker(root)
    except RequiredCheckerMissing as error:
        pytest.fail(str(error))
    if script is None:
        pytest.skip("check_comment_citations.py not adopted in this checkout")
    src = tmp_path / "src"
    src.mkdir()
    target = src / "a.py"
    target.write_text("# see a.py:999\nx = 1\n")
    red = run(script, "--root", "src", "--repo-root", str(tmp_path), cwd=tmp_path)
    assert red.returncode == 1, red.stdout
    assert "line-out-of-range" in red.stdout

    target.write_text("# see a.py:1\nx = 1\n")
    green = run(script, "--root", "src", "--repo-root", str(tmp_path), cwd=tmp_path)
    assert green.returncode == 0, green.stdout


# prompt-quote-allow: the fixtures below are the matcher's quote shapes, not quotes.
def test_residue_flags_pasted_request_quote_in_comment(tmp_path: Path) -> None:
    root = repo_root()
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text(
        '# owner\'s report: "please add the clamp"\nvalue = 1\n'
    )
    result = run(root / "scripts" / "check_comment_residue.py", "--root", "src", cwd=tmp_path)
    assert result.returncode == 1, result.stdout
    assert "request-quote" in result.stdout


def test_residue_flags_pasted_request_quote_in_docstring(tmp_path: Path) -> None:
    root = repo_root()
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text(
        'def f():\n'
        '    """owner, 2026-12-14: "please add the clamp"."""\n'
        '    return 1\n'
    )
    result = run(root / "scripts" / "check_comment_residue.py", "--root", "src", cwd=tmp_path)
    assert result.returncode == 1, result.stdout
    assert "request-quote" in result.stdout


def test_residue_allows_why_comment(tmp_path: Path) -> None:
    root = repo_root()
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text(
        "# widen before clamping so the bar spans the new range\nvalue = 1\n"
    )
    result = run(root / "scripts" / "check_comment_residue.py", "--root", "src", cwd=tmp_path)
    assert result.returncode == 0, result.stdout


def test_residue_allows_provenance_note_without_quote(tmp_path: Path) -> None:
    root = repo_root()
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text(
        "# owner report 2026-12-14: widen before clamp\nvalue = 1\n"
    )
    result = run(root / "scripts" / "check_comment_residue.py", "--root", "src", cwd=tmp_path)
    assert result.returncode == 0, result.stdout


def test_restatement_is_advisory(tmp_path: Path) -> None:
    root = repo_root()
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text("# value result\nresult = value\n")
    result = run(
        root / "scripts" / "check_comment_residue.py",
        "--root", "src", "--report-restatement", cwd=tmp_path,
    )
    assert result.returncode == 0, result.stdout
    assert "advisory restatement" in result.stdout


def test_missing_required_checker_fails_instead_of_skipping(tmp_path: Path) -> None:
    checkout = tmp_path / "repo" / "tests"
    checkout.mkdir(parents=True)
    with pytest.raises(RequiredCheckerMissing):
        find_repo_root(checkout)

    repo = tmp_path / "repo"
    (repo / "scripts").mkdir()
    (repo / "scripts" / _RESIDUE_SCRIPT).write_text("", encoding="utf-8")
    assert find_repo_root(checkout) == repo


def test_citation_checker_skip_distinguishes_unadopted_from_broken(tmp_path: Path) -> None:
    unadopted = tmp_path / "unadopted"
    (unadopted / "scripts").mkdir(parents=True)
    assert citation_checker(unadopted) is None

    adopted = tmp_path / "adopted"
    (adopted / "scripts").mkdir(parents=True)
    (adopted / "scripts" / "comment_citations_allow.txt").write_text("", encoding="utf-8")
    with pytest.raises(RequiredCheckerMissing):
        citation_checker(adopted)

    present = adopted / "scripts" / _CITATION_SCRIPT
    present.write_text("", encoding="utf-8")
    assert citation_checker(adopted) == present


def test_this_checkout_has_both_required_checker_scripts() -> None:
    root = repo_root()
    assert (root / "scripts" / _RESIDUE_SCRIPT).is_file()
    assert citation_checker(root) == root / "scripts" / _CITATION_SCRIPT
