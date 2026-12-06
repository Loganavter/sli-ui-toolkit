"""One painter of the card's form, enforced by EXISTENCE - not by a runtime self-report.

The deck fades a card's form by compositing a picture of it (`_PanelSnapshot`) at an opacity. Everything the deck
records about itself (`paint_violations`, `alpha_trace`, the mask it applies) is bookkeeping: it agrees with itself
while the screen shows something else, and that is exactly how the fade was green in the harness for a day while the
live form painted at full opacity underneath (Qt 6.12: `setMask(QRegion())` does not stop a widget's CHILDREN from
painting).

So the mechanism is pinned the other way round - by the SOURCE: there may be exactly one place that keeps a picture of
the form, exactly one place that shows it, and no offscreen-opacity pass that could paint the form a second time. A
new painter therefore fails this test the moment the file exists, before any run can look plausible.

Precedent: `harness/docs/CODE_PATTERNS.md` - "one producer per pane, enforced by existence; the strip tests fail on
the module existing".
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "sli_ui_toolkit" / "ui" / "widgets" / "composite" / "deck"


def _modules() -> dict[Path, ast.Module]:
    assert PACKAGE.is_dir(), f"the deck package is missing at {PACKAGE}"
    return {path: ast.parse(path.read_text(encoding="utf-8")) for path in sorted(PACKAGE.glob("*.py"))}


def _classes(module: ast.Module) -> dict[str, ast.ClassDef]:
    return {node.name: node for node in module.body if isinstance(node, ast.ClassDef)}


def _owner_class(module: ast.Module, node: ast.AST) -> str | None:
    """The name of the class a node lives in (the deck's painting is per class; a module-level helper has none)."""
    for cls in (candidate for candidate in module.body if isinstance(candidate, ast.ClassDef)):
        for child in ast.walk(cls):
            if child is node:
                return cls.name
    return None


def _dotted(node: ast.AST) -> str:
    try:
        return ast.unparse(node)
    except Exception:                                    # pragma: no cover - defensive for exotic nodes
        return ""


def test_the_form_has_exactly_one_painter_by_existence():
    modules = _modules()

    # 1. exactly one picture type, and exactly one place that constructs it
    snapshot_classes = [(path, cls) for path, module in modules.items()
                        for cls in (node for node in module.body if isinstance(node, ast.ClassDef))
                        if cls.name == "_PanelSnapshot"]
    assert len(snapshot_classes) == 1, (
        f"expected exactly one _PanelSnapshot class, found {[str(p) for p, _ in snapshot_classes]}")

    constructions = [(path, node) for path, module in modules.items()
                     for node in ast.walk(module)
                     if isinstance(node, ast.Call) and _dotted(node.func) == "_PanelSnapshot"]
    assert len(constructions) == 1, (
        "the form's picture must be constructed in exactly one place; found "
        f"{[(str(p), node.lineno) for p, node in constructions]}")

    # 2. exactly one place that SHOWS it (a second show() is a second painter)
    shows = [(path, node) for path, module in modules.items()
             for node in ast.walk(module)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
             and node.func.attr == "show" and _dotted(node.func.value) == "self._snapshot"]
    assert len(shows) == 1, (
        "the picture is shown in exactly one place; found "
        f"{[(str(p), node.lineno) for p, node in shows]}")

    # 3. nobody else keeps a picture of the form
    picture_stores = [(path, module, node) for path, module in modules.items()
                      for node in ast.walk(module)
                      if isinstance(node, ast.Attribute) and node.attr == "_pixmap"
                      and isinstance(node.ctx, ast.Store)]
    strangers = [(str(path), node.lineno, _owner_class(module, node))
                 for path, module, node in picture_stores if _owner_class(module, node) != "_PanelSnapshot"]
    assert not strangers, f"a second place keeps a picture of the form: {strangers}"

    # 4. nobody else DRAWS a picture of the form
    draws = [(path, module, node) for path, module in modules.items()
             for node in ast.walk(module)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
             and node.func.attr == "drawPixmap"
             and any(_dotted(argument) == "self._pixmap" for argument in node.args)]
    strangers = [(str(path), node.lineno, _owner_class(module, node))
                 for path, module, node in draws if _owner_class(module, node) != "_PanelSnapshot"]
    assert not strangers, (
        f"a second painter draws the form's picture: {strangers} - the card's form has one painter, by existence")

    # 5. no offscreen-opacity pass: it would render the form a second time, on every frame, and the deck's own
    #    bookkeeping would never see it
    forbidden_calls = [(str(path), node.lineno) for path, module in modules.items()
                       for node in ast.walk(module)
                       if isinstance(node, ast.Call) and _dotted(node.func) == "setGraphicsEffect"]
    assert not forbidden_calls, (
        f"a graphics effect on the deck's widgets is a second painter of the form: {forbidden_calls}")
    forbidden_imports = [(str(path), node.lineno) for path, module in modules.items()
                         for node in ast.walk(module)
                         if isinstance(node, ast.Name) and node.id == "QGraphicsOpacityEffect"]
    assert not forbidden_imports, (
        "QGraphicsOpacityEffect must not be reachable from the deck package: it is an offscreen pass per frame and "
        f"a second painter by construction ({forbidden_imports})")


def test_the_one_painter_is_the_picture_and_not_the_live_form():
    """The single painter is the picture type; the live form is a plain QWidget the deck never draws itself."""
    module = _modules()[PACKAGE / "deck.py"]
    classes = _classes(module)
    assert "_PanelSnapshot" in classes
    snapshot = classes["_PanelSnapshot"]
    paint_events = [node for node in snapshot.body if isinstance(node, ast.FunctionDef) and node.name == "paintEvent"]
    assert len(paint_events) == 1, "the picture type paints in exactly one place"
    body = ast.dump(paint_events[0])
    assert "drawPixmap" in body
    assert "setOpacity" in body, "the picture is what carries the fade's alpha"


@pytest.mark.xfail(reason="the picture is still `self._scroll.grab()`: Qt fills a transparent widget's unpainted "
                          "parts with the WINDOW background, so the page is inside the card (measured by the harness: "
                          "thousands of page pixels per frame). The render-into-a-transparent-pixmap path is "
                          "measured standalone (100% of the form painted) but produced nothing inside the live "
                          "flight; un-mark when that is resolved", strict=True)
@pytest.mark.parametrize("module_name", ["deck"])
def test_the_deck_does_not_grab_the_window_background_for_the_picture(module_name):
    """`grab()` fills a widget's unpainted parts with the WINDOW background - the page, inside the card.

    The picture must come from a render into a transparent pixmap (so the card's own plate shows through), never from
    `QWidget.grab()` of the transparent scroller/form. This is a source-level rule because the mistake is invisible:
    the picture looks plausible and is wrong (owner, 2026-12-06: "что-то дырявит нашу подложку").
    """
    module = _modules()[PACKAGE / f"{module_name}.py"]
    grabs = [(node.lineno, _dotted(node.func)) for node in ast.walk(module)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "grab"]
    offenders = [(line, name) for line, name in grabs if name not in {"self.grab"}]
    assert not offenders, (
        f"the form's picture must not be grabbed from a transparent widget: {offenders}")
