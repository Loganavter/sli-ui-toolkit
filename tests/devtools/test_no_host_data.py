"""The premise of the move: ``sli_ui_toolkit.devtools`` is generic, not a copy of one host.

The tools were written inside a host application and carry its vocabulary in
comments and defaults. Moving the code is only worth a library if the host's
names, paths and per-page numbers stayed behind (they arrive as the
``--baseline`` JSON and as the host's own navigation map). This test is the
gate on that: a host-specific string in the package fails the build.
"""

from __future__ import annotations

from pathlib import Path

#: Strings that would mean a host leak: a host module path, a host env var
#: prefix, a host page capture name and a host page object name.
HOST_STRINGS = ("src.", "RVE_", "nav0.png", "settings_page")


def _devtools_root() -> Path:
    # Repo-relative on purpose: the installed editable package may point at a
    # sibling checkout, and a scan of the wrong tree would pass on nothing.
    return Path(__file__).resolve().parents[2] / "src" / "sli_ui_toolkit" / "devtools"


def _sources() -> list[Path]:
    return sorted(_devtools_root().rglob("*.py"))


def test_the_devtools_package_is_where_the_tree_says_it_is() -> None:
    assert (_devtools_root() / "__init__.py").is_file()
    assert (_devtools_root() / "ui_diff.py").is_file()
    assert (_devtools_root() / "nav_probe.py").is_file()
    assert (_devtools_root() / "ui_compare" / "__init__.py").is_file()


def test_devtools_carry_no_host_specific_strings() -> None:
    hits: list[str] = []
    for path in _sources():
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for needle in HOST_STRINGS:
                if needle in line:
                    hits.append(f"{path.relative_to(_devtools_root())}:{number}: {needle!r} in {line.strip()!r}")
    assert not hits, (
        "host-specific strings in the toolkit's devtools package -- the host's data belongs in the --baseline "
        "JSON or the host's own nav_map/scenarios, not in the library:\n" + "\n".join(hits)
    )
