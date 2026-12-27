"""Document layout dedupe: one layout pass per final state.

Measured on `docs/user/API_CATALOG.md` (62,583 B) at base commit 92814dfe
(2026-12-27): `RichTextView.setMarkdown` ran 2 real identical passes on fresh
load, 1 on steady load, and 2 identical full passes per width step. One full
pass is ~130 ms on that corpus; the second pass is pure duplicated work.
"""

from __future__ import annotations

import pytest

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT
from sli_ui_toolkit.managers import UiFont, UiScale
from sli_ui_toolkit.ui.managers.theme_manager import ThemeManager
from sli_ui_toolkit.ui.widgets.text.engine import canvas as canvas_module
from sli_ui_toolkit.ui.widgets.text.engine.markdown import parse_help_blocks
from sli_ui_toolkit.ui.widgets.text.text import Text
from sli_ui_toolkit.widgets import RichTextView

DOC = "\n\n".join(
    [
        "# Heading one",
        "A paragraph with *emphasis*, `inline code`, and a [link](https://example.invalid).",
        "## Heading two",
        "- first item\n- second item",
        "> A quoted line of body text.",
        "```python\nprint('hello')\n```",
    ]
    + [f"Paragraph {index} with ordinary body text that wraps across the viewport." for index in range(12)]
)


@pytest.fixture
def palette(qapp):
    manager = ThemeManager.get_instance()
    manager.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    yield manager
    manager.register_palettes({}, {})


@pytest.fixture
def layout_spy(monkeypatch):
    """Count real `layout_document` calls from `TextCanvasCore`."""
    real = canvas_module.layout_document
    calls: list[tuple] = []

    def counted(*args, **kwargs):
        calls.append((args, kwargs))
        return real(*args, **kwargs)

    monkeypatch.setattr(canvas_module, "layout_document", counted)
    return calls


def _engine(widget):
    engine = getattr(widget, "label", widget).canvas()
    assert engine is not None
    return engine


def _drain(qapp):
    qapp.processEvents()
    qapp.processEvents()


def test_text_set_markdown_runs_one_real_pass(qapp, palette, layout_spy):
    view = Text(DOC, mode="rich")
    view.resize(600, 400)
    view.show()
    _drain(qapp)
    layout_spy.clear()

    view.set_markdown(DOC + "\n\nExtra paragraph.")
    _drain(qapp)
    assert len(layout_spy) == 1
    assert "Extra paragraph." in view.plain_text()
    view.close()


def test_rich_text_view_fresh_and_steady_set_markdown_run_one_pass(qapp, palette, layout_spy):
    view = RichTextView()
    view.resize(750, 600)
    view.show()
    qapp.processEvents()

    layout_spy.clear()
    view.setMarkdown(DOC)
    _drain(qapp)
    assert len(layout_spy) == 1, "fresh load must not duplicate the document layout"
    assert layout_spy[0][0][0], "fresh load must not spend a pass on empty warm-up blocks"

    layout_spy.clear()
    view.setMarkdown(DOC)
    _drain(qapp)
    assert len(layout_spy) == 1, "steady reload must still lay out once"
    assert layout_spy[0][0][2] == max(1, view._scroll.viewport().width() - 20)
    assert layout_spy[0][0][0]
    view.close()


def test_rich_text_view_width_changes_run_one_pass_per_final_width(qapp, palette, layout_spy):
    view = RichTextView()
    view.resize(750, 600)
    view.show()
    view.setMarkdown(DOC)
    _drain(qapp)

    for width in (920, 750, 920, 750):
        layout_spy.clear()
        view.resize(width, 600)
        _drain(qapp)
        assert len(layout_spy) == 1, f"width {width} ran {len(layout_spy)} passes"
        assert layout_spy[0][0][2] == max(1, view._scroll.viewport().width() - 20)
    view.close()


def test_relayout_short_circuit_keeps_cached_result(qapp, palette, layout_spy):
    view = Text(DOC, mode="rich")
    view.resize(600, 400)
    view.show()
    _drain(qapp)
    engine = _engine(view)
    first = engine._document_layout
    layout_spy.clear()

    engine._relayout_document()
    _drain(qapp)
    assert layout_spy == []
    assert engine._document_layout is first
    view.close()


@pytest.mark.parametrize(
    "change",
    [
        "width",
        "inset",
        "body_pixel_size",
        "body_family",
        "body_bold",
        "blocks",
        "asset_resolver",
        "token_override",
        "theme",
        "scale",
        "font_family",
    ],
)
def test_layout_invalidation(qapp, palette, layout_spy, change):
    view = Text(DOC, mode="rich")
    view.resize(600, 400)
    view.show()
    _drain(qapp)
    engine = _engine(view)
    layout_spy.clear()

    if change == "width":
        view.resize(680, 400)
    elif change == "inset":
        engine.set_doc_inset((20, 12, 20, 12))
    elif change == "body_pixel_size":
        engine.set_body_style(pixel_size=15, family=None)
    elif change == "body_family":
        engine.set_body_style(pixel_size=None, family="monospace")
    elif change == "body_bold":
        engine._body_bold = not engine._body_bold
        engine._relayout_document()
    elif change == "blocks":
        engine.set_blocks(parse_help_blocks(DOC + "\n\nFresh block."))
    elif change == "asset_resolver":
        engine.set_asset_resolver(lambda path: None)
    elif change == "token_override":
        view.set_token_overrides({"dialog.text": "#ff8800"})
    elif change == "theme":
        palette.set_theme("dark", qapp, await_ripples=False)
    elif change == "scale":
        scale = UiScale.get_instance()
        factor = scale.factor()
        scale.set_factor(1.25 if factor < 1.25 else 1.0)
    elif change == "font_family":
        font = UiFont.get_instance()
        family = font.family()
        font.set_family("monospace" if family != "monospace" else "sans-serif")

    _drain(qapp)
    assert len(layout_spy) >= 1, f"{change} did not invalidate the cached layout"

    if change == "scale":
        UiScale.get_instance().set_factor(1.0)
    if change == "font_family":
        UiFont.get_instance().set_family(None)
    if change == "theme":
        palette.set_theme("light", qapp, await_ripples=False)
    view.close()


def test_changed_content_produces_a_fresh_layout(qapp, palette, layout_spy):
    view = Text(DOC, mode="rich")
    view.resize(600, 400)
    view.show()
    _drain(qapp)
    engine = _engine(view)
    before = engine._document_layout
    before_height = before.height
    layout_spy.clear()

    view.set_markdown("\n\n".join(["# Short"] * 40))
    _drain(qapp)
    assert len(layout_spy) == 1
    assert engine._document_layout is not before
    assert engine._document_layout.height != before_height
    assert len(engine._document_tops) == len(engine._document_layout.text_fragments)
    view.close()


@pytest.mark.parametrize("fit_content", [False, True])
def test_rich_text_view_fixed_height_and_zero_scroll_contract(qapp, palette, fit_content):
    view = RichTextView(fit_content=fit_content)
    view.resize(400, 220)
    view.show()
    qapp.processEvents()

    view.setText("one short line")
    _drain(qapp)
    engine = _engine(view)
    assert view.label.height() == engine.minimumHeight()
    assert view.verticalScrollBar().maximum() == 0

    view.setMarkdown("\n\n".join(f"line {index}" for index in range(120)))
    _drain(qapp)
    assert view.label.height() == engine.minimumHeight()
    assert view.label.height() > view.height()
    assert view.verticalScrollBar().maximum() > 0

    view.resize(500, 220)
    _drain(qapp)
    assert view.label.height() == engine.minimumHeight()

    scale = UiScale.get_instance()
    factor = scale.factor()
    scale.set_factor(1.25)
    _drain(qapp)
    assert view.label.height() == engine.minimumHeight()
    scale.set_factor(factor)
    _drain(qapp)
    view.close()
