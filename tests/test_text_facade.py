"""``TextFacade``: one options contract over ``Text``'s three modes (lane A).

Falsification stories, one per behaviour the facade adds:

* **size** — the pre-change tree had no design-space size object at all; a
  facade that built a ``QFont`` by hand (``setPixelSize`` on a copy) would keep
  its size across a ``UiScale`` change while the toolkit face re-resolves.
  ``test_size_is_design_space_and_resolved_once`` fails on that shape.
* **format** — the trap this contract exists for: the document constructor
  parses its text as *markdown*, so an HTML body handed to it renders as
  literal markup. ``test_html_format_renders_as_html_not_markdown`` pins the
  rich path (``canvas().is_rich()``), which the markdown parse cannot fake.
* **copy/selected** — the toolkit rule is "a copy ends the selection gesture".
  A facade that wrote the clipboard itself would leave the wash behind;
  ``test_copy_ends_the_selection_gesture`` fails on that shape.
* **fit** — ``fit="content"`` must pin the engine's own height (a wrapped
  plain body's ``sizeHint`` is a single line); ``test_fit_content_...`` fails
  if the height is taken from the hint instead of the engine.
* **typography** — ``text_key`` must reach the toolkit translator, and a rich
  body's one ``QFont`` must be re-resolved on a scale change.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from sli_ui_toolkit.i18n import bind_translator  # noqa: E402
from sli_ui_toolkit.ui.managers import UiScale  # noqa: E402
from sli_ui_toolkit.ui.managers.ui_font import ui_font  # noqa: E402
from sli_ui_toolkit.ui.widgets.text import text as text_module  # noqa: E402
from sli_ui_toolkit.ui.widgets.text.api import (  # noqa: E402
    TextFacade,
    TextOptions,
    TextSize,
)
from sli_ui_toolkit.ui.widgets.text.engine.markdown import (  # noqa: E402
    parse_help_blocks,
)
from sli_ui_toolkit.ui.widgets.text.text import Text  # noqa: E402

MD = "# Title\n\n- **one** — first.\n- **two** — second.\n"


@pytest.fixture()
def scale(qapp):
    """The singleton factor, restored afterwards (it is process-wide by design)."""
    manager = UiScale.get_instance()
    before = manager.factor()
    yield manager
    manager.set_factor(before)
    _settle()


def _settle(rounds: int = 3) -> None:
    """Run deferred passes: the metrics bus and the content fit are singleShot(0)."""
    for _ in range(rounds):
        QApplication.processEvents()


def _handle(qtbot, options: TextOptions, **kwargs) -> Text:
    handle = TextFacade.create(None, options, **kwargs)
    assert isinstance(handle, Text)
    qtbot.addWidget(handle)
    return handle


# -- the options objects ----------------------------------------------------


def test_size_rejects_a_nonsense_unit_and_value():
    with pytest.raises(ValueError):
        TextSize(12, "em")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        TextSize(0, "px")


def test_options_reject_an_unknown_format_or_fit():
    with pytest.raises(ValueError):
        TextOptions(content="x", format="rtf")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        TextOptions(content="x", fit="fill")  # type: ignore[arg-type]


def test_create_rejects_an_unknown_surface():
    with pytest.raises(ValueError):
        TextFacade.create(None, TextOptions(content="x"), surface="canvas")  # type: ignore[arg-type]


def test_handles_of_another_type_are_rejected():
    with pytest.raises(TypeError):
        TextFacade.copy(QWidget())


# -- size: design space, resolved exactly once ------------------------------


def test_size_is_design_space_and_resolved_once(scale, qtbot):
    """A design pixel size reaches the widget multiplied by the factor once."""
    for factor in (1.0, 1.5, 2.0):
        scale.set_factor(factor)
        handle = _handle(
            qtbot, TextOptions(content="Hello", size=TextSize(12, "px"))
        )
        assert handle.font().pixelSize() == scale.scaled_px(12), (
            f"at factor {factor} a 12 px design size must resolve to "
            f"{scale.scaled_px(12)} px, not {handle.font().pixelSize()}"
        )


def test_point_size_keeps_its_dpi_meaning(scale, qtbot):
    """12 pt is 16 design px at Qt's 96 DPI, whatever the scale factor."""
    for factor in (1.0, 1.5, 2.0):
        scale.set_factor(factor)
        handle = _handle(
            qtbot, TextOptions(content="Hello", size=TextSize(12, "pt"))
        )
        assert handle.font().pixelSize() == scale.scaled_px(16), (
            "a point size converts once and is still scaled by the factor"
        )


def test_a_size_can_change_after_construction(scale, qtbot):
    scale.set_factor(1.0)
    handle = _handle(qtbot, TextOptions(content="Hello", size=TextSize(12, "px")))
    TextFacade.set_typography(handle, size=TextSize(20, "px"))
    assert handle.font().pixelSize() == 20
    TextFacade.set_typography(handle, variant="group-title")
    assert handle.variant() == "group-title"
    assert handle.font().bold() is True
    TextFacade.set_typography(handle, family="Serif")
    assert handle.font().family() == "Serif"


# -- format: explicit, never coerced ----------------------------------------


def test_plain_format_is_a_plain_text_widget(qtbot):
    handle = _handle(qtbot, TextOptions(content="Ready"))
    assert handle.mode() == "plain"
    assert handle.text() == "Ready"


def test_markdown_format_is_document_mode_with_its_source(qtbot):
    handle = _handle(qtbot, TextOptions(content=MD, format="markdown"))
    assert handle.mode() == "document"
    assert "first" in handle.plain_text()
    assert handle.source_markdown() == MD


def test_html_format_renders_as_html_not_markdown(qtbot):
    """The document constructor parses markdown: an HTML body must not take it."""
    handle = _handle(
        qtbot, TextOptions(content="<b>bold</b> and <i>italic</i>", format="html")
    )
    assert handle.mode() == "document"
    assert handle.canvas()._document_blocks is not None, "HTML must land as engine blocks, not a side surface"
    assert "<b>" not in handle.plain_text()
    assert "bold" in handle.plain_text()


def test_blocks_format_takes_parsed_blocks(qtbot):
    handle = _handle(
        qtbot, TextOptions(content=parse_help_blocks(MD), format="blocks")
    )
    assert handle.mode() == "document"
    assert "first" in handle.plain_text()
    # Parsed blocks carry no page, so there is no source markdown to claim.
    assert handle.source_markdown() == ""


def test_code_format_is_a_buffer_the_host_may_edit(qtbot):
    handle = _handle(qtbot, TextOptions(content="a = 1\nb = 2", format="code"))
    assert handle.mode() == "code"
    assert handle.text() == "a = 1\nb = 2"
    assert handle.is_editing() is False  # read-only until the host says otherwise
    handle.set_editing(True)
    assert handle.is_editing() is True


def test_a_document_surface_exchanges_document_formats(qtbot):
    handle = _handle(qtbot, TextOptions(content=MD, format="markdown"))
    TextFacade.set_content(handle, "<i>html body</i>", fmt="html")
    assert handle.canvas()._document_blocks is not None
    assert "html body" in handle.plain_text()

    TextFacade.set_content(handle, parse_help_blocks(MD), fmt="blocks")
    assert "first" in handle.plain_text()

    TextFacade.set_content(handle, MD, fmt="markdown")
    assert handle.mode() == "document"
    assert "first" in handle.plain_text()


def test_set_content_without_a_format_stays_in_the_last_document_format(qtbot):
    handle = _handle(qtbot, TextOptions(content=MD, format="markdown"))
    TextFacade.set_content(handle, "<i>second</i>", fmt="html")
    TextFacade.set_content(handle, "<i>third</i>")
    assert handle.canvas()._document_blocks is not None
    assert "third" in handle.plain_text()


def test_a_text_surface_rejects_a_document_conversion(qtbot):
    plain = _handle(qtbot, TextOptions(content="verbatim"))
    with pytest.raises(ValueError):
        TextFacade.set_content(plain, MD, fmt="markdown")

    code = _handle(qtbot, TextOptions(content="x", format="code"))
    with pytest.raises(ValueError):
        TextFacade.set_content(code, MD, fmt="markdown")


def test_an_unknown_format_is_rejected_even_with_a_default(qtbot):
    handle = _handle(qtbot, TextOptions(content="x"))
    with pytest.raises(ValueError):
        TextFacade.set_content(handle, "x", fmt="csv")


def test_a_rich_surface_rejects_formats_it_cannot_render():
    for fmt in ("markdown", "blocks", "code"):
        with pytest.raises(ValueError):
            TextFacade.create(
                None, TextOptions(content=MD, format=fmt), surface="rich"  # type: ignore[arg-type]
            )


# -- the rich surface -------------------------------------------------------


def test_rich_plain_content_is_visible_text_not_markup(qtbot):
    handle = _handle(
        qtbot,
        TextOptions(content="one\n<two>", format="plain", size=TextSize(12, "px")),
        surface="rich",
    )
    assert handle.mode() == "document"
    assert handle.canvas()._document_blocks is not None
    assert "one" in handle.text() and "<two>" in handle.text()


def test_rich_body_font_follows_a_scale_change(qtbot, scale):
    """One resolved ``QFont`` per state: a scale change re-resolves it."""
    scale.set_factor(1.0)
    handle = _handle(
        qtbot,
        TextOptions(content="<p>body</p>", format="html", size=TextSize(14, "px")),
        surface="rich",
    )
    canvas = handle.canvas()
    assert canvas._body_pixel_size == 14

    scale.set_factor(1.5)
    _settle()
    assert canvas._body_pixel_size == scale.scaled_px(14), (
        "a rich body's single font must be re-resolved, or it stays put while "
        "the rest of the UI scales"
    )


def test_rich_body_takes_the_variant_weight(qtbot):
    """The rich body follows the same variant channel as the painted surface."""
    handle = _handle(
        qtbot,
        TextOptions(content="<p>heading</p>", format="html", variant="group-title"),
        surface="rich",
    )
    assert handle.canvas()._body_bold is True


def test_set_rich_font_on_text_forwards_to_the_engine(qtbot):
    handle = _handle(qtbot, TextOptions(content="<p>body</p>", format="html"))
    handle.set_rich_font(ui_font(pixel_size=20))
    assert handle.canvas()._body_pixel_size == 20

    plain = _handle(qtbot, TextOptions(content="static"))
    plain.set_rich_font(ui_font(pixel_size=20))  # no rich body: a documented no-op


# -- selection and copy -----------------------------------------------------


def test_copy_writes_the_visible_text_and_ends_the_gesture(qtbot):
    handle = _handle(
        qtbot, TextOptions(content="copy this fragment", selectable=True)
    )
    handle.setSelection(5, 4)
    assert handle.hasSelectedText() is True
    assert TextFacade.selected(handle) == "this"

    clipboard = QGuiApplication.clipboard()
    clipboard.setText("<stale clipboard>")
    assert TextFacade.copy(handle) is True
    assert clipboard.text() == "this"
    assert handle.hasSelectedText() is False


def test_text_copy_is_the_same_rule_under_the_contract_name(qtbot):
    handle = _handle(
        qtbot, TextOptions(content="copy this fragment", selectable=True)
    )
    handle.setSelection(5, 4)
    assert handle.copy() is True
    assert QGuiApplication.clipboard().text() == "this"
    assert handle.hasSelectedText() is False


def test_copy_without_a_selection_copies_nothing(qtbot):
    handle = _handle(qtbot, TextOptions(content="nothing selected", selectable=True))
    clipboard = QGuiApplication.clipboard()
    clipboard.setText("<stale clipboard>")
    assert TextFacade.copy(handle) is False
    assert clipboard.text() == "<stale clipboard>"


def test_selected_as_source_answers_the_markdown_slice(qtbot):
    handle = _handle(qtbot, TextOptions(content=MD, format="markdown"))
    canvas = handle.canvas()
    text = handle.plain_text()
    start = text.index("• one")
    end = text.index("• two") + len("• two — second.")
    canvas._doc_selection.set_range(start, end)

    assert "one" in TextFacade.selected(handle)
    assert TextFacade.selected(handle, as_source=True) == (
        "- **one** — first.\n- **two** — second.\n"
    )


def test_selected_as_source_falls_back_when_the_content_has_no_source(qtbot):
    handle = _handle(
        qtbot, TextOptions(content=parse_help_blocks(MD), format="blocks")
    )
    canvas = handle.canvas()
    text = handle.plain_text()
    start = text.index("one")
    canvas._doc_selection.set_range(start, start + len("one"))
    # Parsed blocks never had a page: the visible text is the truthful answer.
    assert TextFacade.selected(handle) == "one"
    assert TextFacade.selected(handle, as_source=True) == "one"


def test_selected_as_source_is_plain_text_outside_documents(qtbot):
    handle = _handle(qtbot, TextOptions(content="plain words", selectable=True))
    handle.setSelection(0, 5)
    assert TextFacade.selected(handle, as_source=True) == "plain"


# -- geometry ---------------------------------------------------------------


def test_fit_content_pins_the_engine_height(qtbot):
    handle = _handle(qtbot, TextOptions(content=MD, format="markdown", fit="content"))
    handle.resize(320, 40)
    handle.show()
    _settle()
    engine_height = handle.canvas().minimumHeight()
    assert engine_height > 40
    assert handle.height() == engine_height, (
        "fit='content' must take the height from the engine, not the widget's "
        "requested geometry"
    )


def test_fit_content_follows_a_content_change(qtbot):
    handle = _handle(qtbot, TextOptions(content=MD, format="markdown", fit="content"))
    handle.resize(320, 40)
    handle.show()
    _settle()
    before = handle.height()

    TextFacade.set_content(handle, MD * 12, fmt="markdown")
    _settle()
    assert handle.height() > before


def test_fit_hint_leaves_the_height_to_qt(qtbot):
    handle = _handle(qtbot, TextOptions(content=MD, format="markdown"))
    handle.resize(320, 40)
    _settle()
    assert handle.maximumHeight() == QWidget().maximumHeight(), "not pinned"
    # The engine still states its own minimum (that is how a host scroll area
    # knows how far to scroll); nothing pins the widget to that value.
    assert handle.minimumHeight() == handle.canvas().minimumHeight()


# -- typography and the menu ------------------------------------------------


def test_text_key_binds_the_toolkit_translator(qtbot):
    handle = _handle(
        qtbot, TextOptions(content="fallback", text_key="greeting")
    )
    bind_translator(handle, lambda key, lang: {"greeting": "Hello"}[key])
    handle.retranslate("en")
    assert handle.text() == "Hello"


def test_context_menu_can_be_turned_off(qtbot, monkeypatch):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QContextMenuEvent

    opened: list[object] = []
    monkeypatch.setattr(
        text_module,
        "open_label_context_menu",
        lambda widget, pos: opened.append(widget),
    )

    def _event() -> QContextMenuEvent:
        return QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse, QPointF(5, 5).toPoint()
        )

    on = _handle(qtbot, TextOptions(content="menu me", selectable=True))
    QApplication.sendEvent(on, _event())
    assert opened == [on]

    off = _handle(
        qtbot, TextOptions(content="menu me", selectable=True, context_menu=False)
    )
    QApplication.sendEvent(off, _event())
    assert opened == [on]


def test_the_facade_is_exported_from_the_public_packages():
    """Hosts import the contract from the public packages, not a private module path."""
    from sli_ui_toolkit.ui.widgets.text import TextFacade as ModuleFacade
    from sli_ui_toolkit.widgets import (
        TextFacade as PublicFacade,
        TextOptions as PublicOptions,
        TextSize as PublicSize,
    )

    assert PublicFacade is ModuleFacade
    assert PublicOptions.__module__ == "sli_ui_toolkit.ui.widgets.text.api"
    assert PublicSize.__module__ == "sli_ui_toolkit.ui.widgets.text.api"
