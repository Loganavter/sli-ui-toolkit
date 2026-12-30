"""Guard: every widget arrow-key owner must be declared in a contract registry.

``NavigationManager`` owns arrow routing on ``QApplication`` (see
``docs/dev/NAVIGATION.md`` §1, §1.1 and §18). A widget ``keyPressEvent`` (or a
key-event filter / helper it dispatches to) may only consume arrow or
Home/End keys in a documented mode:

* ``value-edit`` — ``is_editing()`` gates the arrows (§1.1);
* ``idle-arrows`` — ``accepts_idle_arrows()`` opts into idle arrows (§1.1);
* ``documented-key-map`` — a composite widget's key map documented in
  ``docs/dev/NAVIGATION.md`` §18 (or an adjacent documented contract).

``ARROW_OWNERS_ALLOWLIST`` is a **shrinking**, per-symbol registry of every
handler that accepts an arrow key. An undeclared accepting handler fails the
scan and names ``module:Class.handler``; an allowlist entry that matches no
handler fails too, so a rename cannot silently widen the gate. The scanner is
pure ``ast`` over source strings (no Qt import, comments and docstrings ignored,
import aliases resolved) and is falsified by synthetic red/green selftests
including ignore-only and non-arrow handlers.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = ROOT / "src" / "sli_ui_toolkit"

ARROW_KEY_NAMES = frozenset(
    {"Key_Left", "Key_Right", "Key_Up", "Key_Down", "Key_Home", "Key_End"}
)

#: Qt entrypoints and the toolkit's sub-target key answerer.
_KEY_ENTRYPOINTS = frozenset(
    {
        "event",
        "eventFilter",
        "keyPressEvent",
        "nav_sub_target_handles_key",
        "shortcutOverride",
    }
)

#: Statements that prove a key is consumed rather than yielded.
_ACCEPT_CALLS = frozenset({"accept", "setAccepted"})


@dataclass(frozen=True)
class ArrowOwnerContract:
    """One declared arrow-owning handler."""

    mode: str
    contract: str
    #: Why this handler owns arrows in that mode.
    reason: str


#: ``"relative.module:Class.handler"`` -> documented arrow-ownership contract.
#: Mode is one of ``value-edit``, ``idle-arrows``, ``documented-key-map``.
#: Every entry is one handler of one widget, not a whole module.
ARROW_OWNERS_ALLOWLIST: dict[str, ArrowOwnerContract] = {
    # --- §1 single owner --------------------------------------------------
    "ui.managers.navigation_manager:NavigationManager._event_filter_body": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §1",
        reason="single arrow owner: application event filter routes Up/Down/L/R and consumes undecided Up/Down (NAVIGATION.md §1)",
    ),
    # --- §1.1 value-edit and typed-field controls -------------------------
    "ui.widgets.atomic.slider:Slider.keyPressEvent": ArrowOwnerContract(
        mode="value-edit",
        contract="docs/dev/NAVIGATION.md §1.1",
        reason="value-edit: gated on is_editing(); idle arrows call event.ignore() (NAVIGATION.md §1.1)",
    ),
    "ui.widgets.atomic.spinbox:SpinBox.keyPressEvent": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §1.1",
        reason="typed-field: Up/Down only call event.ignore(); PageUp/PageDown step (NAVIGATION.md §1.1)",
    ),
    "ui.widgets.atomic.spinbox:DoubleSpinBox.keyPressEvent": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §1.1",
        reason="float typed-field variant of SpinBox: idle Up/Down ignored, PageUp/PageDown step (NAVIGATION.md §1.1)",
    ),
    "ui.widgets.atomic.stepper:Stepper.keyPressEvent": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §1.1",
        reason="typed-field with step gutter: idle Up/Down ignored, PageUp/PageDown step (NAVIGATION.md §1.1)",
    ),
    "ui.widgets.atomic.time_line_edit:TimeLineEdit.keyPressEvent": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §1.1",
        reason="typed HH:mm field: idle Up/Down ignored, PageUp/PageDown step (NAVIGATION.md §1.1)",
    ),
    "ui.widgets.atomic._step_buttons:StepButtonsMixin.nav_sub_target_handles_key": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §1 step gutter",
        reason="documented sub-target: Right enters the gutter, Up/Down step, Left returns (NAVIGATION.md §1)",
    ),
    "ui.widgets.atomic.instances_counter_button:InstancesCounterButton.keyPressEvent": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §18",
        reason="InstancesCounterButton (Button subclass): Up/Plus/Space add, Down/Minus remove, auto-repeat suppressed",
    ),
    # --- §1.1 idle-arrows opt-in ------------------------------------------
    "ui.widgets.composite.timeline_widget.widget:TimelineWidget.keyPressEvent": ArrowOwnerContract(
        mode="idle-arrows",
        contract="docs/dev/NAVIGATION.md §18",
        reason="accepts_idle_arrows() opts into Left/Right/Home/End seek; Up/Down ignored (NAVIGATION.md §18)",
    ),
    # --- §18 documented composite key maps --------------------------------
    "ui.widgets.comboboxes.combo_box:ComboBox.keyPressEvent": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §1, §18",
        reason="transient dropdown mode: Up/Down accepted only while self._expanded (NAVIGATION.md §1/§18)",
    ),
    "ui.widgets.composite.base_flyout.widget:BaseFlyout.keyPressEvent": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §4",
        reason="documented flyout key map: arrows walk focusable children via _navigate_focusable (NAVIGATION.md §4)",
    ),
    "ui.widgets.composite.base_flyout.widget:BaseFlyout._navigate_focusable": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §4",
        reason="flyout arrow walk helper dispatched by BaseFlyout.keyPressEvent (NAVIGATION.md §4)",
    ),
    "ui.widgets.composite.context_menu.menu:ContextMenu.keyPressEvent": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §18",
        reason="modal menu key map: Up/Down wrap, Home/End edges, PageUp/PageDown (NAVIGATION.md §18)",
    ),
    "ui.widgets.composite.top_tab_bar.bar:TopTabBar._handle_tab_key": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §18",
        reason="documented tab cursor: Left/Right/Home/End move without activating (NAVIGATION.md §18)",
    ),
    "ui.widgets.composite.text_list_widget:TextListWidget.keyPressEvent": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §18",
        reason="documented list key map: Up/Down/Home/End/PageUp/PageDown; Up ignored at first row (NAVIGATION.md §18)",
    ),
    "ui.widgets.composite.calendar_widget.widget:CalendarWidget.keyPressEvent": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §18",
        reason="documented day/month/year grid: arrows, Home/End, PageUp/PageDown (NAVIGATION.md §18)",
    ),
    "ui.widgets.composite.calendar_widget.widget:CalendarWidget._handle_day_key": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §18",
        reason="day grid handler called by CalendarWidget.keyPressEvent (NAVIGATION.md §18)",
    ),
    "ui.widgets.composite.calendar_widget.widget:CalendarWidget._handle_index_key": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §18",
        reason="month/year grid handler called by CalendarWidget.keyPressEvent (NAVIGATION.md §18)",
    ),
    "ui.widgets.composite.list_panel.widget:ListPanel._handle_row_key": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §18",
        reason="documented focusable-row walk: Up/Down/Home/End/PageUp/PageDown (NAVIGATION.md §18)",
    ),
    "ui.widgets.composite.menustrip.widget:MenuStrip.keyPressEvent": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §18",
        reason="documented menu-strip key map: Left/Right between triggers, Down opens menu (NAVIGATION.md §18)",
    ),
    "ui.widgets.composite.adaptive_tab_strip.tab_bar:_AdaptiveTabBar.keyPressEvent": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §18 (TopTabBar family)",
        reason="documented tab cursor with add-button and content-area handoff (NAVIGATION.md §18)",
    ),
    "ui.widgets.composite.adaptive_tab_strip.widget:AdaptiveTabStrip.eventFilter": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §18 (TopTabBar family)",
        reason="documented add-button handoff: Left/Up to bar, Right/Down out of strip (NAVIGATION.md §18)",
    ),
    "ui.windows.custom_title_bar.widget:CustomTitleBar.eventFilter": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §18",
        reason="documented title-bar window controls: Left/Right between buttons, yields at cluster edge (NAVIGATION.md §18)",
    ),
    # --- documented text/caret surfaces ----------------------------------
    "ui.widgets.atomic.custom_line_edit:CustomLineEdit.keyPressEvent": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §1 (caret keys)",
        reason="typed text field: Left/Right/Home/End are caret movement",
    ),
    "ui.widgets.atomic.custom_line_edit:CustomLineEdit._claims_shortcut": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §1 (caret keys)",
        reason="ShortcutOverride for the typed field's caret keys (Left/Right/Home/End)",
    ),
    "ui.widgets.text.text:Text.keyPressEvent": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §1 (selectable text)",
        reason="selection caret: Left/Right/Home/End move/extend selection when selectable",
    ),
    "ui.widgets.text.engine.events:_CanvasEventsApi.keyPressEvent": ArrowOwnerContract(
        mode="value-edit",
        contract="docs/dev/NAVIGATION.md §1.1",
        reason="text canvas: arrow/Home/End caret movement only while is_editing() is true",
    ),
    "ui.widgets.text.engine.events:_CanvasEventsApi._claims_shortcut": ArrowOwnerContract(
        mode="value-edit",
        contract="docs/dev/NAVIGATION.md §1.1",
        reason="ShortcutOverride for the text canvas's editing-mode caret keys",
    ),
    "ui.widgets.text.engine.document_canvas:HelpDocumentBodyCore.keyPressEvent": ArrowOwnerContract(
        mode="documented-key-map",
        contract="docs/dev/NAVIGATION.md §1 (A.2 read-only document)",
        reason="read-only document scroll: Up/Down/Home/End scroll the parent pane (NAVIGATION.md §1 A.2)",
    ),
}

_VALID_MODES = frozenset(
    {"value-edit", "idle-arrows", "documented-key-map", "ignore-only"}
)


@dataclass(frozen=True)
class ArrowOwner:
    """One handler that mentions an arrow/Home/End key constant."""

    module: str
    cls: str
    handler: str
    line: int
    keys: frozenset[str]
    ignore_only: bool

    @property
    def key(self) -> str:
        return f"{self.module}:{self.cls}.{self.handler}"


def _module_id(path: Path, root: Path) -> str:
    rel = path.relative_to(root).with_suffix("")
    parts = list(rel.parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _import_bindings(tree: ast.AST) -> dict[str, str]:
    """Resolve ``Qt`` / ``Key_Left`` aliases to their canonical key names."""
    bindings: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.split(".", 1)[0]
                bindings[local] = alias.name
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            for alias in node.names:
                if alias.name == "*":
                    continue
                local = alias.asname or alias.name
                if alias.name in ARROW_KEY_NAMES:
                    bindings[local] = alias.name
                elif alias.name == "Qt" or module.endswith(".Qt"):
                    bindings[local] = "Qt"
    return bindings


def _arrow_name(node: ast.AST, bindings: dict[str, str]) -> str | None:
    """Resolve a key attribute or name to its canonical ``Key_*`` constant.

    Import aliases are resolved; a bare key name with no import is still
    recognised (fail-closed on unresolvable aliases).
    """
    if isinstance(node, ast.Name):
        bound = bindings.get(node.id, node.id)
        return bound if bound in ARROW_KEY_NAMES else None
    if isinstance(node, ast.Attribute) and node.attr in ARROW_KEY_NAMES:
        return node.attr
    return None


def _arrow_keys(func: ast.AST, bindings: dict[str, str]) -> frozenset[str]:
    return frozenset(
        name
        for node in ast.walk(func)
        if (name := _arrow_name(node, bindings)) is not None
    )


def _self_called(func: ast.AST) -> frozenset[str]:
    return frozenset(
        node.func.attr
        for node in ast.walk(func)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "self"
    )


def _is_ignore_only(func: ast.AST) -> bool:
    """True only when every arrow-bearing branch demonstrably yields.

    An arrow-bearing ``if`` whose body does anything other than
    ``event.ignore()`` / bare ``return`` / ``super().keyPressEvent(event)``
    (or contains a nested accept) makes this False — fail-closed.
    """
    bindings = _import_bindings(func)
    arrow_branches = [
        node
        for node in ast.walk(func)
        if isinstance(node, ast.If) and _arrow_keys(node.test, bindings)
    ]
    if not arrow_branches:
        return False

    def yields(body: list[ast.stmt]) -> bool:
        for stmt in body:
            if isinstance(stmt, ast.If):
                if not yields(stmt.body) or not yields(stmt.orelse):
                    return False
                continue
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                call = stmt.value
                if isinstance(call.func, ast.Attribute):
                    if call.func.attr == "ignore":
                        continue
                    if call.func.attr in _ACCEPT_CALLS:
                        return False
                if isinstance(call.func, ast.Attribute) and call.func.attr.startswith("keyPressEvent"):
                    continue
                return False
            if isinstance(stmt, ast.Return):
                if stmt.value is None or (
                    isinstance(stmt.value, ast.Constant)
                    and stmt.value.value in (False, None)
                ):
                    continue
                return False
            return False
        return True

    if not all(yields(node.body) and yields(node.orelse) for node in arrow_branches):
        return False
    # A handler that also accepts some other key (e.g. Slider's edit mode or
    # SpinBox's PageUp) is a key consumer, not a pure yield — fail closed.
    for node in ast.walk(func):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in _ACCEPT_CALLS and not (
                node.func.attr == "setAccepted"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and node.args[0].value is False
            ):
                return False
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Constant):
            if node.value.value is True:
                return False
    return True


def _handler_names(cls: ast.ClassDef) -> list[tuple[str, ast.FunctionDef]]:
    """Key-event entrypoints plus same-class helpers they dispatch to.

    A handler that is called as ``self.<helper>(event)`` from a key-event
    entrypoint owns the keys it inspects; this resolves indirect key maps
    without hardcoding private helper names.
    """
    methods = [
        item
        for item in cls.body
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    by_name = {item.name: item for item in methods}
    entrypoints = [item for item in methods if item.name in _KEY_ENTRYPOINTS]
    extra: list[ast.FunctionDef] = []
    for entry in entrypoints:
        for name in _self_called(entry):
            helper = by_name.get(name)
            if helper is not None and helper not in entrypoints and helper not in extra:
                extra.append(helper)
    return [(item.name, item) for item in entrypoints + extra]


def scan_source(source: str, module: str = "<string>") -> list[ArrowOwner]:
    """Return arrow-bearing handlers in *source* (pure AST; no Qt import).

    A syntax error is a hard failure rather than an empty scan. Comments and
    docstrings are ignored by ``ast.parse``.
    """
    tree = ast.parse(source, filename=module)
    bindings = _import_bindings(tree)
    owners: list[ArrowOwner] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for handler, func in _handler_names(node):
            keys = _arrow_keys(func, bindings)
            if keys:
                owners.append(
                    ArrowOwner(
                        module=module,
                        cls=node.name,
                        handler=handler,
                        line=func.lineno,
                        keys=frozenset(sorted(keys)),
                        ignore_only=_is_ignore_only(func),
                    )
                )
    return sorted(owners, key=lambda owner: (owner.key, owner.line))


def scan_package(root: Path = PACKAGE_ROOT) -> list[ArrowOwner]:
    if not root.is_dir():
        raise FileNotFoundError(f"arrow-owner scan root does not exist: {root}")
    owners: list[ArrowOwner] = []
    for path in sorted(root.rglob("*.py")):
        owners.extend(
            scan_source(
                path.read_text(encoding="utf-8"), _module_id(path, root)
            )
        )
    return owners


def find_unregistered(
    owners: list[ArrowOwner],
    allowlist: dict[str, ArrowOwnerContract] | None = None,
) -> list[str]:
    """Sorted ``module:Class.handler`` keys that consume arrows without a contract."""
    accepted = ARROW_OWNERS_ALLOWLIST if allowlist is None else allowlist
    return sorted(
        owner.key
        for owner in owners
        if owner.key not in accepted and not owner.ignore_only
    )


def dead_allowlist_entries(owners: list[ArrowOwner]) -> list[str]:
    keys = {owner.key for owner in owners}
    return sorted(key for key in ARROW_OWNERS_ALLOWLIST if key not in keys)


# ---------------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------------


def test_every_arrow_accepting_handler_is_declared():
    offenders = find_unregistered(scan_package())
    assert offenders == [], (
        "undeclared arrow-consuming handler(s): "
        f"{', '.join(offenders)} — declare a mode + contract in "
        "ARROW_OWNERS_ALLOWLIST in tests/test_nav_arrow_owner_guard.py, or "
        "call event.ignore() and let NavigationManager route the key"
    )


def test_allowlist_entries_name_real_handlers():
    assert dead_allowlist_entries(scan_package()) == []


def test_allowlist_entries_carry_mode_contract_and_reason():
    for key, entry in ARROW_OWNERS_ALLOWLIST.items():
        assert entry.mode in _VALID_MODES, f"{key}: unknown mode {entry.mode!r}"
        assert entry.contract.strip(), f"{key}: missing contract reference"
        assert entry.reason.strip(), f"{key}: missing reason"
        assert "\n" not in entry.reason, f"{key}: reason is not one line"


# ---------------------------------------------------------------------------
# Synthetic red/green selftests
# ---------------------------------------------------------------------------

_ACCEPT_SOURCE = """
from PySide6.QtCore import Qt

class Stray(QWidget):
    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.step(1)
            event.accept()
            return
        super().keyPressEvent(event)
"""

_IGNORE_ONLY_SOURCE = """
from PySide6.QtCore import Qt as Q

class Yielding(QWidget):
    def keyPressEvent(self, event):
        if event.key() in (Q.Key_Left, Q.Key_Right):
            event.ignore()
            return
        super().keyPressEvent(event)
"""

_NON_ARROW_SOURCE = """
from PySide6.QtCore import Qt

class EnterOnly(QWidget):
    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Return:
            self.activate()
            event.accept()
            return
        super().keyPressEvent(event)
"""

_COMMENT_AND_DOCSTRING_SOURCE = '''
from PySide6.QtCore import Qt

class NotesOnly(QWidget):
    def keyPressEvent(self, event):
        """Arrow keys are mentioned here: Qt.Key.Key_Up, Qt.Key.Key_Down."""
        # Qt.Key.Key_Left and Qt.Key.Key_Home in a comment only
        super().keyPressEvent(event)
'''

_DOCUMENTED_SOURCE = """
from PySide6.QtCore import Qt as Q

class Registered(QWidget):
    def keyPressEvent(self, event):
        if event.key() == Q.Key.Key_Down:
            event.accept()
            return
        super().keyPressEvent(event)
"""

_HELPER_SOURCE = """
from PySide6.QtCore import Qt

class Indirect(QWidget):
    def keyPressEvent(self, event):
        if self._handle_arrow(event):
            event.accept()

    def _handle_arrow(self, event):
        return event.key() == Qt.Key.Key_End
"""


def test_undeclared_accepting_handler_fails_and_declared_one_passes():
    owners = scan_source(_ACCEPT_SOURCE, "synthetic.owner")
    assert [owner.key for owner in owners] == ["synthetic.owner:Stray.keyPressEvent"]
    assert owners[0].keys == frozenset({"Key_Left", "Key_Right"})
    assert find_unregistered(owners) == ["synthetic.owner:Stray.keyPressEvent"]
    assert find_unregistered(
        owners,
        allowlist={
            "synthetic.owner:Stray.keyPressEvent": ArrowOwnerContract(
                mode="value-edit",
                contract="docs/dev/NAVIGATION.md §1.1",
                reason="documented synthetic mode",
            )
        },
    ) == []


def test_ignore_only_and_non_arrow_handlers_are_not_flagged():
    yielders = scan_source(_IGNORE_ONLY_SOURCE, "synthetic.owner")
    assert [owner.ignore_only for owner in yielders] == [True]
    assert find_unregistered(yielders) == []
    for source in (_NON_ARROW_SOURCE, _COMMENT_AND_DOCSTRING_SOURCE):
        assert scan_source(source, "synthetic.owner") == []
        assert find_unregistered(scan_source(source, "synthetic.owner")) == []


def test_alias_resolved_and_indirect_key_helper_is_caught():
    owners = scan_source(_DOCUMENTED_SOURCE, "synthetic.owner")
    assert [owner.key for owner in owners] == ["synthetic.owner:Registered.keyPressEvent"]
    assert owners[0].keys == frozenset({"Key_Down"})
    assert find_unregistered(owners) == ["synthetic.owner:Registered.keyPressEvent"]

    helpers = scan_source(_HELPER_SOURCE, "synthetic.owner")
    assert "synthetic.owner:Indirect._handle_arrow" in {o.key for o in helpers}
    assert "synthetic.owner:Indirect._handle_arrow" in find_unregistered(helpers)


@pytest.mark.parametrize(
    "alias_import",
    (
        "from PySide6.QtCore import Qt as Q",
        "import PySide6.QtCore as C",
        "from PySide6.QtCore.Qt import Key as K",
        "from PySide6.QtCore import Key_Down",
    ),
)
def test_import_alias_forms_resolve(alias_import):
    if alias_import.endswith("Key_Down"):
        key = "Key_Down"
    elif "import PySide6.QtCore as C" in alias_import:
        key = "C.Qt.Key.Key_Down"
    elif "Key as K" in alias_import:
        key = "K.Key_Down"
    else:
        key = "Q.Key.Key_Down"
    source = f"""
{alias_import}

class Aliased(QWidget):
    def keyPressEvent(self, event):
        if event.key() == {key}:
            self.step()
            event.accept()
"""
    owners = scan_source(source, "synthetic.owner")
    assert [owner.keys for owner in owners] == [frozenset({"Key_Down"})]
    assert find_unregistered(owners) == ["synthetic.owner:Aliased.keyPressEvent"]


def test_unknown_scan_path_and_empty_allowlist_fail_closed():
    with pytest.raises(FileNotFoundError):
        scan_package(ROOT / "does-not-exist")
    owners = scan_source(_ACCEPT_SOURCE, "synthetic.owner")
    assert find_unregistered(owners, allowlist={}) == [
        "synthetic.owner:Stray.keyPressEvent"
    ]
    assert dead_allowlist_entries(scan_source("", "synthetic.owner")) == sorted(
        ARROW_OWNERS_ALLOWLIST
    )


def test_ignore_only_detection_is_fail_closed():
    source = """
from PySide6.QtCore import Qt

class Mixed(QWidget):
    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            event.ignore()
            return
        if key == Qt.Key.Key_Right:
            self.step()
            event.accept()
"""
    owners = scan_source(source, "synthetic.owner")
    assert len(owners) == 1
    assert not owners[0].ignore_only
    assert find_unregistered(owners) == ["synthetic.owner:Mixed.keyPressEvent"]
