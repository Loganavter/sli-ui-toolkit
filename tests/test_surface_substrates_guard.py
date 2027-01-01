"""Guard: no new parallel transient-surface substrates outside ui/surfaces/.

The canonical in-window surface primitive lives in ``ui/surfaces/``. New
surfaces subclass :class:`Surface`; only the approved legacy popup surface
(``ui/popup_surface.py``) may build a ``Qt.Popup`` top-level, only the
canonical core may set ``Qt.WindowType.Widget`` + ``WA_TranslucentBackground``,
and app/window-wide event filters for transient surfaces belong to
``SurfaceManager`` / ``SurfaceHost``. The allowlists below are shrink-only:
each entry names an existing legacy path and why it is tolerated.
"""

from __future__ import annotations

import ast
from pathlib import Path

from sli_ui_toolkit.gates import iter_python_files
from sli_ui_toolkit.gates.rules import (
    RULE_SURFACE_APP_FILTER,
    RULE_SURFACE_POPUP_SUBSTRATE,
    RULE_SURFACE_TRANSLUCENT_SUBSTRATE,
    check_surface_app_filter,
    check_surface_popup_substrate,
    check_surface_translucent_substrate,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "src" / "sli_ui_toolkit"

#: Paths allowed to call configure_popup_widget while popup mode awaits host
#: migration in S4; popup_surface.py itself is always allowed.
POPUP_SUBSTRATE_ALLOWLIST = {
    "ui/widgets/composite/context_menu/menu.py": (
        "existing ContextMenu popup mode consumer kept until S4 host migration"
    ),
}

#: Approved existing app/window-wide event filters outside ui/surfaces/:
#: shrink-only, each is a legacy path that predates the canonical core.
SURFACE_APP_FILTER_ALLOWLIST = {
    "ui/widgets/atomic/tooltips.py": (
        "approved application ToolTip event interceptor (install_application_tooltips)"
    ),
    "ui/widgets/overlays/marquee_state.py": (
        "marquee drag gesture state, not a transient surface substrate"
    ),
    "ui/widgets/comboboxes/combo_box.py": (
        "dropdown geometry/hide bookkeeping; no key consumption in this filter"
    ),
    "ui/inspector/controller.py": (
        "inspector pointer/resize/window-activation bookkeeping; no key branch"
    ),
    "ui/managers/navigation_manager.py": (
        "existing canonical navigation input/lifecycle app filter"
    ),
    "ui/managers/ui_font.py": (
        "existing application font-change propagation filter"
    ),
    "ui/services/dragdrop_service.py": (
        "existing toolkit drag/drop coordination app filter"
    ),
    "ui/widgets/helpers/editable_text.py": (
        "shared outside-click pointer coordinator (per-widget key filter stays widget-scoped)"
    ),
    "ui/widgets/helpers/hover_coordinator.py": (
        "existing hover ownership app filter, not a transient surface"
    ),
    "ui/windows/custom_title_bar/widget.py": (
        "title-bar CSD window-state geometry bookkeeping (no key branch)"
    ),
    "ui/windows/frameless/lifecycle.py": (
        "existing frameless-window lifecycle app/window filter"
    ),
}


def _fired(source: str, path: str, checker):
    tree = ast.parse(source)
    return checker(tree, source, path)


def test_popup_substrate_fires_outside_popup_module():
    findings = _fired(
        "from PySide6.QtCore import Qt\n"
        "def make(widget):\n"
        "    widget.setWindowFlags(Qt.WindowType.Popup)\n",
        "fixture.py",
        check_surface_popup_substrate,
    )
    assert [finding.rule for finding in findings] == [RULE_SURFACE_POPUP_SUBSTRATE]

    call = _fired(
        "def make(widget):\n"
        "    configure_popup_widget(widget)\n",
        "fixture.py",
        check_surface_popup_substrate,
    )
    assert [finding.rule for finding in call] == [RULE_SURFACE_POPUP_SUBSTRATE]


def test_popup_substrate_is_quiet_inside_popup_surface_module():
    source = (
        "from PySide6.QtCore import Qt\n"
        "def make(widget):\n"
        "    widget.setWindowFlags(Qt.WindowType.Popup)\n"
        "    configure_popup_widget(widget)\n"
    )
    assert _fired(
        source,
        "src/sli_ui_toolkit/ui/popup_surface.py",
        check_surface_popup_substrate,
    ) == []


def test_translucent_widget_substrate_fires_outside_canonical_core():
    source = (
        "from PySide6.QtCore import Qt\n"
        "class FakeSurface:\n"
        "    def __init__(self, parent):\n"
        "        self.setWindowFlags(Qt.WindowType.Widget)\n"
        "        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)\n"
    )
    findings = _fired(
        source,
        "src/app/ui/widgets/composite/toast/fake.py",
        check_surface_translucent_substrate,
    )
    assert [finding.rule for finding in findings] == [
        RULE_SURFACE_TRANSLUCENT_SUBSTRATE
    ]
    assert _fired(
        source,
        "src/sli_ui_toolkit/ui/surfaces/fake.py",
        check_surface_translucent_substrate,
    ) == []
    assert _fired(
        "from PySide6.QtCore import Qt\n"
        "class Plain:\n"
        "    def __init__(self):\n"
        "        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)\n",
        "src/app/ui/widgets/composite/toast/fake.py",
        check_surface_translucent_substrate,
    ) == []


def test_app_filter_fires_in_separate_transient_surface_module():
    source = (
        "from PySide6.QtWidgets import QApplication\n"
        "class Manager:\n"
        "    def __init__(self, parent):\n"
        "        app = QApplication.instance()\n"
        "        if app is not None:\n"
        "            app.installEventFilter(self)\n"
        "        window = parent.window()\n"
        "        window.installEventFilter(self)\n"
    )
    findings = _fired(
        source,
        "src/app/ui/widgets/composite/toast/manager.py",
        check_surface_app_filter,
    )
    assert [finding.rule for finding in findings] == [
        RULE_SURFACE_APP_FILTER,
        RULE_SURFACE_APP_FILTER,
    ]
    assert _fired(
        source,
        "src/app/ui/surfaces/manager.py",
        check_surface_app_filter,
    ) == []
    assert _fired(
        "class Widget:\n"
        "    def watch(self, child):\n"
        "        child.installEventFilter(self)\n",
        "src/app/ui/widgets/composite/toast/manager.py",
        check_surface_app_filter,
    ) == []


def _allowlisted(path: str, allowlist: dict[str, str]) -> bool:
    return any(fragment in path for fragment in allowlist)


def test_toolkit_source_has_no_new_surface_substrates():
    findings = []
    hit_allowlist: set[str] = set()
    for path in iter_python_files([SRC]):
        if "_vendor" in path.parts:
            continue
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        display = path.relative_to(REPO_ROOT).as_posix()
        for checker, allowlist in (
            (check_surface_popup_substrate, POPUP_SUBSTRATE_ALLOWLIST),
            (check_surface_translucent_substrate, {}),
            (check_surface_app_filter, SURFACE_APP_FILTER_ALLOWLIST),
        ):
            for finding in checker(tree, source, display):
                matched = [
                    fragment
                    for fragment in allowlist
                    if fragment in display
                ]
                if matched:
                    hit_allowlist.update(matched)
                    continue
                findings.append(finding)
    assert findings == [], "\n".join(f.format() for f in findings)
    stale = (
        (set(POPUP_SUBSTRATE_ALLOWLIST) | set(SURFACE_APP_FILTER_ALLOWLIST))
        - hit_allowlist
    )
    assert not stale, (
        "allowlist entries matched no finding; the baseline is shrink-only: "
        + ", ".join(sorted(stale))
    )


def test_app_filter_allowlist_reasons_are_passive_and_non_empty():
    for path, reason in SURFACE_APP_FILTER_ALLOWLIST.items():
        assert reason.strip(), f"{path} allowlist entry has no reason"
        lowered = reason.lower()
        assert any(
            word in lowered
            for word in ("pointer", "geometry", "bookkeeping", "hover", "font", "tooltip", "drag", "lifecycle", "outside-click")
        ), f"{path} allowlist reason is not a passive-filter reason: {reason}"
