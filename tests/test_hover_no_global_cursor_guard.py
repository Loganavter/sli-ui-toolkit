"""Guard: scoped controls keep hover ownership out of the global cursor.

These controls used to consult ``QCursor.pos()`` or poke private Button
hover-region state. Hover belongs to pointer events / HoverCoordinator, so a
programmatic value change, resize or repaint must never depend on where the
global cursor happens to be.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SCOPED_MODULES = (
    "src/sli_ui_toolkit/ui/widgets/atomic/slider.py",
    "src/sli_ui_toolkit/ui/widgets/atomic/switch.py",
    "src/sli_ui_toolkit/ui/widgets/atomic/custom_line_edit.py",
    "src/sli_ui_toolkit/ui/widgets/atomic/spinbox.py",
    "src/sli_ui_toolkit/ui/widgets/atomic/time_line_edit.py",
    "src/sli_ui_toolkit/ui/widgets/atomic/_step_buttons.py",
    "src/sli_ui_toolkit/ui/widgets/atomic/drop_zone_label.py",
    "src/sli_ui_toolkit/ui/widgets/composite/timeline_widget/viewport.py",
    "src/sli_ui_toolkit/ui/widgets/composite/timeline_widget/interaction.py",
    "src/sli_ui_toolkit/ui/widgets/composite/text_list_widget.py",
    "src/sli_ui_toolkit/ui/widgets/composite/menustrip/widget.py",
)

#: Deliberately empty: no scoped module may read or move the global cursor or
#: poke private Button hover/press-region state.
ALLOWLIST: dict[str, set[str]] = {}

FORBIDDEN = (
    ("QCursor.pos()", re.compile(r"\bQCursor\s*\.\s*pos\s*\(")),
    ("QCursor.setPos()", re.compile(r"\bQCursor\s*\.\s*setPos\s*\(")),
    ("cursor().pos()", re.compile(r"\.\s*cursor\s*\(\s*\)\s*\.\s*pos\s*\(")),
    ("_hovered_region", re.compile(r"\.\s*_hovered_region\b")),
    ("_pressed_region", re.compile(r"\.\s*_pressed_region\b")),
)


def _violations() -> list[str]:
    found: list[str] = []
    for relative in SCOPED_MODULES:
        path = ROOT / relative
        allowed = ALLOWLIST.get(relative, set())
        for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = raw.split("#", 1)[0]
            for label, pattern in FORBIDDEN:
                if label in allowed:
                    continue
                if pattern.search(code):
                    found.append(f"{relative}:{lineno}: {label}")
    return found


def test_scoped_hover_modules_have_no_global_cursor_or_private_region_access():
    assert ALLOWLIST == {}
    assert _violations() == []
