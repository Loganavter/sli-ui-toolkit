"""Pins for ``sli_ui_toolkit.devtools.ui_diff``'s page ratchet.

Measured defect this file keeps fixed: six pages of one host tree were over a
flat 0.05% ``--budget-page``, the worst at 3.137, so the gate's exit code was 1
on a tree nobody had changed. A gate that cannot be green is not a gate. The
fix is the shape the other ratchets use - a per-page recorded number, failing
only on growth - and this file proves both directions on synthetic captures,
without Qt, a display, or a real app build.

The captures are two identical 64x64 images and a one-widget dump: the page
metric is the difference between them, so "green" and "one page grew" are the
same fixture with one rectangle painted in. The table is a JSON file the host
supplies (the library ships no page names), which is also what ``--baseline``
reads.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sli_ui_toolkit.devtools import ui_diff

np = pytest.importorskip("numpy")
Image = pytest.importorskip("PIL.Image")

QUIET = "page0.png"
NOISY = "noisy.png"
PAGES = (QUIET, "page1.png", "page2.png")


# --- fixtures ---------------------------------------------------------------------------------------------

def _dump() -> dict:
    """One page's dump: a window with one visible child, in the shape a host walker writes."""
    return {
        "geometry_space": "parent-local",
        "root": {
            "class": "QMainWindow", "name": "MainWindow", "geometry": [0, 0, 64, 64],
            "visible": True, "enabled": True,
            "children": [
                {"class": "QWidget", "name": "button", "geometry": [4, 4, 20, 20],
                 "visible": True, "enabled": True, "text": "Open"},
            ],
        },
    }


def _png(path: Path, painted: bool = False, box: int = 20) -> None:
    image = Image.new("RGB", (64, 64), (30, 30, 30))
    if painted:
        for x in range(64 - box, 64):
            for y in range(64 - box, 64):
                image.putpixel((x, y), (220, 220, 220))
    image.save(path)


def _captures(root: Path, pages=(QUIET,), painted=(), box: int = 20) -> Path:
    """A capture directory: `<page>.json` dumps and `<page>.png` images, the layout a capture run writes."""
    root.mkdir(parents=True, exist_ok=True)
    for page in pages:
        (root / page.replace(".png", ".json")).write_text(json.dumps(_dump()), encoding="utf-8")
        _png(root / page, painted=page in painted, box=box)
    return root


def _table(**overrides: float) -> dict[str, float]:
    """The host's per-page table: the noisy page carries its measured 6.0, the rest the floor."""
    table = {page: ui_diff.BASELINE_FLOOR for page in PAGES}
    table[NOISY] = 6.0
    table.update(overrides)
    return table


def _baseline(root: Path, table: dict[str, float] | None = None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / "baseline.json"
    path.write_text(json.dumps(_table() if table is None else table), encoding="utf-8")
    return path


def _run(tmp_path: Path, old_painted=(), new_painted=(), extra: list[str] | None = None, box: int = 20,
         pages=(QUIET,), table: dict[str, float] | None = None) -> int:
    stock = _captures(tmp_path / "stock", pages=pages, painted=tuple(old_painted))
    new = _captures(tmp_path / "new", pages=pages, painted=tuple(new_painted), box=box)
    return ui_diff.main(["compare", "--stock-dumps", str(stock), "--new-dumps", str(new),
                         "--baseline", str(_baseline(tmp_path / "table", table)),
                         "--views", "pages", *(extra or [])])


# --- the baseline file is data -----------------------------------------------------------------------------

def test_the_baseline_file_names_every_page_the_walk_captured(tmp_path: Path) -> None:
    """The table names the whole walk, not a sample: an unrecorded page falls back and the run says so.

    The table is the host's, not the library's, so this pins the contract the CLI needs: every captured page has an
    entry, and a page that does not is visibly unrecorded rather than silently inside a budget.
    """
    table = _table()
    loaded = ui_diff.load_baseline(_baseline(tmp_path, table))
    assert loaded == table
    assert set(loaded) == set(PAGES) | {NOISY}
    assert ui_diff.recorded_budget("page9.png", loaded) is None


def test_a_recorded_entry_beats_the_fallback_and_an_absent_one_uses_it() -> None:
    """The noisy page carries its measured tolerance; everything else records the floor.

    A page whose own capture moves on every boot cannot share the flat budget with a static page - that is why the
    table is per page.
    """
    table = _table()
    assert ui_diff.page_budget(NOISY, table, 0.05) == 6.0
    assert ui_diff.page_budget(QUIET, table, 0.05) == ui_diff.BASELINE_FLOOR
    assert ui_diff.page_budget("page9.png", table, 0.05) == 0.05


def test_an_unrecorded_page_uses_the_fallback_and_says_so(tmp_path: Path,
                                                          capsys: pytest.CaptureFixture[str]) -> None:
    """A page nobody measured is not silently inside a budget: the fallback runs and the table reports it."""
    table = _table()
    del table[QUIET]
    assert _run(tmp_path, table=table) == 0
    out = capsys.readouterr().out
    assert "no recorded entry (judged at the 0.05% fallback): page0.json" in out


def test_no_baseline_judges_every_page_against_the_flat_budget() -> None:
    rows = [{"page": NOISY, "over8_pct": 4.81}]
    assert ui_diff.over_budget(rows, None, 0.05) == [(NOISY, 4.81, 0.05)]
    assert ui_diff.over_budget(rows, _table(), 0.05) == []      # 4.81 is inside the recorded 6.0


def test_a_missing_image_is_not_inside_any_budget() -> None:
    """`nan` is not a pass: the page was never compared, and the caller fails on `uncompared` for that reason."""
    rows = [{"page": QUIET, "over8_pct": float("nan"), "mean": float("nan"), "shape_mismatch": True}]
    assert ui_diff.over_budget(rows, _table(), 0.05) == []


# --- the CLI: both directions ------------------------------------------------------------------------------

def test_compare_exits_zero_against_the_recorded_baseline(tmp_path: Path,
                                                          capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(tmp_path) == 0
    out = capsys.readouterr().out
    assert "inside their recorded budget" in out
    assert "over:" not in out


def test_compare_fails_when_a_page_grows_past_its_entry(tmp_path: Path,
                                                        capsys: pytest.CaptureFixture[str]) -> None:
    """The failing direction is the whole point: one painted rectangle on one page, the exit code and the name."""
    assert _run(tmp_path, new_painted=(QUIET,)) == 1
    out = capsys.readouterr().out
    assert QUIET in out
    assert f"over: {QUIET}" in out
    assert "the page grew" in out


def test_the_whole_recorded_table_is_green_on_an_unchanged_tree(tmp_path: Path,
                                                                capsys: pytest.CaptureFixture[str]) -> None:
    """Every page of the table, identical captures: the gate is green on a tree nobody changed."""
    pages = tuple(sorted(_table()))
    stock = _captures(tmp_path / "stock", pages=pages)
    new = _captures(tmp_path / "new", pages=pages)
    assert ui_diff.main(["compare", "--stock-dumps", str(stock), "--new-dumps", str(new),
                         "--baseline", str(_baseline(tmp_path / "table")),
                         "--views", "pages"]) == 0
    out = capsys.readouterr().out
    assert f"{len(pages)} of {len(pages)} pages inside their recorded budget" in out


def test_a_quiet_page_fails_where_the_noisy_page_would_pass(tmp_path: Path,
                                                            capsys: pytest.CaptureFixture[str]) -> None:
    """The entries are per page, not one number: the same 3.5 % change passes on the noisy page and fails on page0."""
    pages = (NOISY, QUIET)
    stock = _captures(tmp_path / "stock", pages=pages)
    new = _captures(tmp_path / "new", pages=pages, painted=pages, box=12)   # 144/4096 = 3.5 % of the page
    assert ui_diff.main(["compare", "--stock-dumps", str(stock), "--new-dumps", str(new),
                         "--baseline", str(_baseline(tmp_path / "table")),
                         "--views", "pages"]) == 1
    out = capsys.readouterr().out
    assert f"over: {QUIET}" in out
    assert NOISY not in out.split("over:")[1]


def test_compare_fails_when_the_new_capture_is_missing_a_page(tmp_path: Path,
                                                              capsys: pytest.CaptureFixture[str]) -> None:
    stock = _captures(tmp_path / "stock", pages=(QUIET, "page1.png"))
    new = _captures(tmp_path / "new", pages=(QUIET,))
    assert ui_diff.main(["compare", "--stock-dumps", str(stock), "--new-dumps", str(new),
                         "--baseline", str(_baseline(tmp_path / "table")),
                         "--views", "pages"]) == 1
    assert "missing in the new run: page1.json" in capsys.readouterr().out


def test_compare_fails_when_the_image_is_missing(tmp_path: Path,
                                                 capsys: pytest.CaptureFixture[str]) -> None:
    stock = _captures(tmp_path / "stock", pages=(QUIET,))
    new = _captures(tmp_path / "new", pages=(QUIET,))
    (new / QUIET).unlink()
    assert ui_diff.main(["compare", "--stock-dumps", str(stock), "--new-dumps", str(new),
                         "--baseline", str(_baseline(tmp_path / "table")),
                         "--views", "pages"]) == 1
    out = capsys.readouterr().out
    assert "NOT COMPARED" in out and "page0.json" in out


def test_a_page_inside_its_own_noise_allowance_passes(tmp_path: Path) -> None:
    """A page may move inside its recorded 6.0 without failing - that is what the entry is for.

    The painted block is 5.5 % of the page: above what the other pages tolerate, below the noisy page's 6.0.
    """
    assert _run(tmp_path, pages=(NOISY,), new_painted=(NOISY,), box=15) == 0


# --- recording is guarded ----------------------------------------------------------------------------------

def test_record_baseline_refuses_growth_and_names_the_page() -> None:
    rows = [{"page": QUIET, "over8_pct": 0.4}, {"page": "page1.png", "over8_pct": 0.0}]
    table, grown = ui_diff.record_baseline(rows, {QUIET: 0.05, "page1.png": 0.05}, 0.05)
    assert grown == [(QUIET, 0.4, 0.05)]
    assert table == {QUIET: 0.05, "page1.png": 0.05}, "a refused recording must not rewrite the table"


def test_record_baseline_shrinks_a_page_and_floors_a_zero() -> None:
    rows = [{"page": QUIET, "over8_pct": 0.0}, {"page": NOISY, "over8_pct": 1.5}]
    table, grown = ui_diff.record_baseline(rows, {QUIET: 0.05, NOISY: 6.0}, 0.05)
    assert grown == []
    assert table == {QUIET: ui_diff.BASELINE_FLOOR, NOISY: 1.5}


def test_record_baseline_does_not_record_a_page_that_was_never_compared() -> None:
    rows = [{"page": QUIET, "over8_pct": float("nan")}]
    table, grown = ui_diff.record_baseline(rows, {QUIET: 0.05}, 0.05)
    assert (table, grown) == ({QUIET: 0.05}, [])


def test_the_cli_refuses_a_recording_that_would_grow(tmp_path: Path,
                                                     capsys: pytest.CaptureFixture[str]) -> None:
    """`--record-baseline` on a grown page exits 2 and leaves the table alone (it writes only on success)."""
    table = _table()
    baseline = _baseline(tmp_path / "table", table)
    before = baseline.read_text(encoding="utf-8")
    assert _run(tmp_path, new_painted=(QUIET,), extra=["--record-baseline"]) == 2
    assert f"REFUSED: {QUIET} would grow" in capsys.readouterr().out
    assert baseline.read_text(encoding="utf-8") == before


def test_write_baseline_replaces_only_the_table_it_names(tmp_path: Path) -> None:
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps({QUIET: 0.05, "page1.png": 0.05}), encoding="utf-8")
    ui_diff.write_baseline(path, {QUIET: 0.02, NOISY: 5.5})
    text = path.read_text(encoding="utf-8")
    assert json.loads(text) == {QUIET: 0.02, NOISY: 5.5}
    assert "page1.png" not in text, "a page dropped from the table must leave the file"
    assert list(json.loads(text)) == sorted((QUIET, NOISY))


def test_a_named_baseline_that_does_not_exist_is_an_error(tmp_path: Path) -> None:
    """A typo in the table's name must never quietly become "no baseline" - that is a gate that accepts anything."""
    with pytest.raises(SystemExit):
        ui_diff.load_baseline(tmp_path / "nope.json")


@pytest.mark.parametrize("payload", ["[1, 2]", '{"page0.png": "0.05"}', '{"page0.png": true}'])
def test_a_baseline_that_is_not_a_page_table_is_an_error(tmp_path: Path, payload: str) -> None:
    path = tmp_path / "baseline.json"
    path.write_text(payload, encoding="utf-8")
    with pytest.raises(SystemExit):
        ui_diff.load_baseline(path)


def test_the_cli_refuses_to_record_without_a_table(tmp_path: Path,
                                                   capsys: pytest.CaptureFixture[str]) -> None:
    stock = _captures(tmp_path / "stock")
    new = _captures(tmp_path / "new")
    assert ui_diff.main(["compare", "--stock-dumps", str(stock), "--new-dumps", str(new),
                         "--record-baseline"]) == 2
    assert "there is no table to guard" in capsys.readouterr().out


# --- the CLI runs on a bare interpreter ----------------------------------------------------------------

def test_the_cli_imports_without_the_image_extras() -> None:
    """``--help`` and the structural tables must not need numpy/Pillow.

    ``numpy`` is imported where the pixel arrays are used, not when the module loads; a host that only wants the
    CLI's help, or the dump pairing, should not have to install the image extra. ``None`` in ``sys.modules`` makes
    any ``import numpy`` in the child process fail loudly, so a module-level import would trip this.
    """
    import subprocess
    import sys

    src = Path(__file__).resolve().parents[2] / "src"
    code = ("import sys; sys.modules['numpy'] = None; sys.modules['cv2'] = None; "
            f"sys.path.insert(0, {str(src)!r}); import sli_ui_toolkit.devtools.ui_diff; print('ok')")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout
