"""One elision decision for the painted string and its 'was it cut?' flag.

The combobox field's tooltip (``_overlay.apply_elided_tooltip``) and the
painted field label (``_layers._ComboFieldContentLayer``) used to measure the
same text twice. At a fractional UiScale the two answers could disagree. This
module pins the contract: both call sites — and the two other elide copies in
``Text``/``Label`` — take the string AND the verdict from one
``elide_to_width`` call.
"""

from __future__ import annotations

import ast
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from contextlib import contextmanager
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontMetrics, QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import paint_font
from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.ui.widgets.atomic import text_labels as labels_mod
from sli_ui_toolkit.ui.widgets.atomic.text_labels import Label
from sli_ui_toolkit.ui.widgets.buttons.painter import make_draw_context
from sli_ui_toolkit.ui.widgets.comboboxes import _layers as layers_mod
from sli_ui_toolkit.ui.widgets.comboboxes import _overlay as overlay_mod
from sli_ui_toolkit.ui.widgets.text import elide as elide_mod
from sli_ui_toolkit.ui.widgets.text import text as text_mod
from sli_ui_toolkit.widgets import ComboBox, Text

LONG = "Сбалансированное (0.75x) с очень длинным пояснением для проверки"
MODES = (Qt.TextElideMode.ElideRight, Qt.TextElideMode.ElideMiddle)


@contextmanager
def _scale(factor: float):
    scale = UiScale.get_instance()
    previous = scale.factor()
    scale.set_factor(factor)
    try:
        yield
    finally:
        scale.set_factor(previous)


def _spy(monkeypatch, module):
    """Count calls to a module's helper and remember each ``(args, result)``."""
    real = elide_mod.elide_to_width
    calls: list[tuple[tuple, dict, tuple[str, bool]]] = []

    def spy(*args, **kwargs):
        result = real(*args, **kwargs)
        calls.append((args, kwargs, result))
        return result

    monkeypatch.setattr(module, "elide_to_width", spy, raising=True)
    return calls


def _make_combo(qtbot, width: int) -> tuple[QWidget, ComboBox]:
    # The host must stay referenced by the caller: Qt deletes the combo with
    # its parent as soon as the Python wrapper for the host is collected.
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(1000, 600)
    combo = ComboBox(parent=host)
    combo.addItem(LONG)
    combo.setCurrentIndex(0)
    combo.resize(width, ComboBox.BASE_HEIGHT)
    host.show()
    qtbot.waitExposed(host)
    return host, combo


def _draw_layer(widget, layer, module) -> None:
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    try:
        layer.draw(make_draw_context(widget, painter), ThemeManager.get_instance())
    finally:
        painter.end()


# -------- the helper itself --------


@pytest.mark.parametrize("mode", MODES)
def test_helper_returns_one_string_and_its_matching_flag(qapp, mode):
    font = QFont()
    font.setPointSize(12)
    shown, elided = elide_mod.elide_to_width(LONG, font, 80, mode)
    assert elided is (shown != LONG)
    assert "…" in shown
    assert elide_mod.elide_to_width(LONG, font, 5000, mode) == (LONG, False)
    assert elide_mod.elide_to_width(LONG, font, 0, mode) == (LONG, False)
    assert elide_mod.elide_to_width("", font, 80, mode) == ("", False)


def test_text_that_exactly_fits_is_not_elided(qapp):
    """Pin the fit threshold: Qt's elider cuts some strings at ``advance ==
    width`` (e.g. "Resolution"), which used to regress short control-row
    labels when the two elide copies were merged without this check.
    """
    font = QFont()
    font.setPointSize(12)
    for text in ("Resolution", "Quality", "sudo_scene_detect"):
        width = QFontMetrics(font).horizontalAdvance(text)
        assert elide_mod.elide_to_width(
            text, font, width, Qt.TextElideMode.ElideRight
        ) == (text, False)


def test_helper_forwards_the_elide_mode(qapp):
    font = QFont()
    font.setPointSize(12)
    text = "abcdefghijklmnopqrstuvwxyz"
    right = elide_mod.elide_to_width(text, font, 90, Qt.TextElideMode.ElideRight)[0]
    middle = elide_mod.elide_to_width(text, font, 90, Qt.TextElideMode.ElideMiddle)[0]
    assert right != text and middle != text
    assert right != middle


# -------- one call per call site --------


def test_overlay_tooltip_takes_flag_from_one_call(qapp, monkeypatch):
    widget = QWidget()
    widget.resize(200, 30)
    calls = _spy(monkeypatch, overlay_mod)

    overlay_mod.apply_elided_tooltip(widget, LONG, 80)
    assert len(calls) == 1
    assert calls[0][0][0] == LONG
    assert calls[0][0][2] == 80
    assert calls[0][0][3] == Qt.TextElideMode.ElideRight
    assert widget.toolTip() == LONG

    overlay_mod.apply_elided_tooltip(widget, LONG, 5000)
    assert len(calls) == 2
    assert widget.toolTip() == ""


def test_slot_layer_takes_string_from_one_call(qtbot, monkeypatch):
    _host, combo = _make_combo(qtbot, 160)
    combo.showDropdown()
    qtbot.waitUntil(lambda: combo.dropdown_row_widget(0) is not None)
    slot = combo.dropdown_row_widget(0)
    assert slot is not None

    calls = _spy(monkeypatch, overlay_mod)
    _draw_layer(slot, overlay_mod._SlotContentLayer(), overlay_mod)
    assert len(calls) == 1
    assert calls[0][0][0] == LONG
    assert calls[0][0][2] > 0
    assert calls[0][0][3] == Qt.TextElideMode.ElideRight


def test_field_layer_takes_string_from_one_call(qtbot, monkeypatch):
    _host, combo = _make_combo(qtbot, 160)
    calls = _spy(monkeypatch, layers_mod)
    _draw_layer(combo, layers_mod._ComboFieldContentLayer(), layers_mod)

    assert len(calls) == 1
    args = calls[0][0]
    assert args[0] == LONG
    assert args[2] == combo.field_row_rect().width() - scaled_px(
        combo.TEXT_HORIZONTAL_PADDING
    ) - scaled_px(combo.ARROW_AREA)
    assert args[3] == Qt.TextElideMode.ElideRight


def test_text_widget_takes_string_from_one_call(qapp, monkeypatch):
    widget = Text(LONG, elide=True)
    widget.resize(90, 24)
    calls = _spy(monkeypatch, text_mod)

    widget._update_display_text()
    assert len(calls) == 1
    expected, _ = elide_mod.elide_to_width(LONG, widget.font(), 80, Qt.TextElideMode.ElideRight)
    assert widget.text() == expected


def test_label_takes_string_from_one_call(qapp, monkeypatch):
    widget = Label(LONG, elide=True)
    widget.resize(90, 24)
    calls = _spy(monkeypatch, labels_mod)

    widget._update_elided_text()
    assert len(calls) == 1
    expected, _ = elide_mod.elide_to_width(LONG, widget.font(), 80, Qt.TextElideMode.ElideRight)
    assert widget.text() == expected


# -------- the two combobox call sites agree, at both scale factors --------


@pytest.mark.parametrize("factor", (1.0, 1.5))
def test_field_tooltip_and_paint_share_the_same_answer(qtbot, monkeypatch, factor):
    with _scale(factor):
        _host, combo = _make_combo(qtbot, 160)
        text = combo._field_display_text()
        width = (combo.field_row_rect().width() - scaled_px(combo.TEXT_HORIZONTAL_PADDING)
                 - scaled_px(combo.ARROW_AREA))
        shown, elided = elide_mod.elide_to_width(
            text, paint_font(combo), width, Qt.TextElideMode.ElideRight
        )

        tooltip_calls = _spy(monkeypatch, overlay_mod)
        paint_calls = _spy(monkeypatch, layers_mod)

        combo._sync_field_tooltip()
        assert len(tooltip_calls) == 1
        assert combo.toolTip() == (text if elided else "")

        _draw_layer(combo, layers_mod._ComboFieldContentLayer(), layers_mod)
        assert len(paint_calls) == 1

        tooltip_args = tooltip_calls[0][0]
        paint_args = paint_calls[0][0]
        assert tooltip_args[0] == paint_args[0] == text
        assert tooltip_args[2] == paint_args[2] == width
        assert tooltip_args[3] == paint_args[3] == Qt.TextElideMode.ElideRight
        # One verdict, one painted string — the tooltip reveals the original
        # text exactly when the paint layer drew an ellipsis.
        assert tooltip_calls[0][2] == paint_calls[0][2] == (shown, elided)


# -------- no widget invents its own elision --------

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "src" / "sli_ui_toolkit"
UI_SRC = SRC / "ui"
TEXT_MODULE = UI_SRC / "widgets" / "text"
ELIDE_MODULE = TEXT_MODULE / "elide.py"


def _docstring_nodes(tree: ast.AST) -> set[int]:
    nodes: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(
            node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            continue
        body = node.body
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            nodes.add(id(body[0].value))
    return nodes


def _hand_rolled_ellipsis_sites(source: str) -> list[tuple[int, str]]:
    tree = ast.parse(source)
    docstrings = _docstring_nodes(tree)
    sites: set[tuple[int, str]] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
        ):
            value = node.value
            if "…" in value or value == "..." or value.endswith("..."):
                sites.add((node.lineno, "ellipsis"))
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "elidedText"
        ):
            sites.add((node.lineno, "elidedText"))
    return sorted(sites)


def test_no_ui_module_outside_text_invents_its_own_elision() -> None:
    offenders: list[str] = []
    for path in sorted(UI_SRC.rglob("*.py")):
        if path.is_relative_to(TEXT_MODULE):
            continue
        for lineno, kind in _hand_rolled_ellipsis_sites(path.read_text(encoding="utf-8")):
            offenders.append(f"{path.relative_to(REPO_ROOT).as_posix()}:{lineno}:{kind}")
    assert offenders == [], (
        "widgets must use ui/widgets/text/elide.py instead of measuring or appending "
        "their own ellipsis: " + ", ".join(offenders)
    )


def test_only_the_shared_elide_helper_calls_elidedtext() -> None:
    offenders: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        if path == ELIDE_MODULE:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "elidedText"
            ):
                offenders.append(f"{path.relative_to(REPO_ROOT).as_posix()}:{node.lineno}")
    assert offenders == [], (
        "only ui/widgets/text/elide.py may call QFontMetrics.elidedText: "
        + ", ".join(offenders)
    )


def test_hand_rolled_elision_scanner_catches_widget_copies() -> None:
    bad = {
        "literal-glyph": 'def cut(text, limit):\n    return text[:limit] + "…"\n',
        "ascii-ellipsis-constant": (
            'TAIL = "..."\n'
            "def cut(text, limit):\n"
            "    return text[:limit] + TAIL\n"
        ),
        "direct-elidedText": (
            "def cut(fm, text, width):\n"
            "    return fm.elidedText(text, None, width)\n"
        ),
    }
    for name, source in bad.items():
        assert _hand_rolled_ellipsis_sites(source), name
    clean = (
        '"""A docstring may name the ellipsis: …"""\n'
        'TEXT = "(...)"\n'
        "from sli_ui_toolkit.ui.widgets.text.elide import elide_to_width\n"
        "def cut(text, font, width):\n"
        '    """Returns the shared form; never appends … itself."""\n'
        "    return elide_to_width(text, font, width)[0]\n"
    )
    assert _hand_rolled_ellipsis_sites(clean) == []


def test_rich_span_elision_uses_the_shared_helper(qapp, monkeypatch) -> None:
    from sli_ui_toolkit.ui.widgets.text.engine.html_blocks import parse_inline_html

    spans = parse_inline_html(
        '<span style="color:#f43f5e">●</span> ' + "Upscale 2x " * 20
    )
    font = QFont()
    font.setPointSize(10)
    calls = _spy(monkeypatch, elide_mod)
    clipped = elide_mod.elide_spans_to_width(spans, font, 120)
    assert len(calls) == 1
    assert "".join(span.text for span in clipped).endswith("…")
    assert clipped[0].color == "#f43f5e"
    assert elide_mod.elide_spans_to_width(spans, font, 5000) == spans
