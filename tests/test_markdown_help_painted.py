"""MarkdownHelpDialog on the painted document engine (no QTextBrowser).

The dialog renders each help section through ``Text(mode="rich")``
instead of a ``markdown``-to-HTML ``QTextBrowser``:
headings/anchors resolve in-page, external links open, and the page TOC is
generated (markdown) for pages with ≥2 ``###`` headings.
"""

from __future__ import annotations

from PySide6.QtWidgets import QTextBrowser

from sli_ui_toolkit.ui.widgets.composite.markdown_help_dialog import (
    MarkdownHelpDialog,
    MarkdownHelpPageView,
    MarkdownHelpSection,
    build_toc_markdown,
    inject_heading_anchors,
)
from sli_ui_toolkit.ui.widgets.text import Text


def _page(dialog: MarkdownHelpDialog) -> MarkdownHelpPageView:
    page = dialog.scroll_area.widget()
    assert isinstance(page, MarkdownHelpPageView)
    return page


def _dialog_with(*bodies: str) -> MarkdownHelpDialog:
    sections = [
        MarkdownHelpSection(
            order=index + 1,
            slug=f"section-{index + 1}",
            title=f"Section {index + 1}",
            body_md=body,
        )
        for index, body in enumerate(bodies)
    ]
    return MarkdownHelpDialog(sections=sections)


def test_inject_heading_anchors_slugifies_and_dedupes():
    md = "# Title\n\n### Alpha Beta\n\n### Alpha  Beta\n\n#### Explicit {#kept}\n"
    out = inject_heading_anchors(md, fallback_prefix="page")
    assert "### Alpha Beta {#alpha-beta}" in out
    assert "### Alpha  Beta {#alpha-beta-2}" in out
    assert "#### Explicit {#kept}" in out


def test_build_toc_markdown_threshold():
    two = "### One {#one}\n\n### Two {#two}\n\nBody.\n"
    assert build_toc_markdown(two, title="On this page")
    one = "### One {#one}\n\nBody.\n"
    assert build_toc_markdown(one, title="On this page") == ""


def test_dialog_page_is_painted_text_view(qapp):
    dialog = _dialog_with("## Intro\n\nBody text.\n")
    dialog.resize(900, 600)
    dialog.show()
    qapp.processEvents()

    page = _page(dialog)
    assert isinstance(page, Text)
    assert page.mode() == "rich"
    assert not isinstance(page, QTextBrowser)

    # Heading content renders (plain text carries the heading + body).
    plain = page.plain_text()
    assert "Intro" in plain
    assert "Body text." in plain


def test_internal_anchor_resolves_and_missing_is_none(qapp):
    dialog = _dialog_with(
        "## Intro\n\n### First Heading {#first}\n\n### Second Heading {#second}\n\nBody.\n"
    )
    dialog.resize(900, 600)
    dialog.show()
    qapp.processEvents()

    page = _page(dialog)
    assert page.anchor_y("first") is not None
    assert page.anchor_y("second") is not None
    assert page.anchor_y("does-not-exist") is None
    # ``Text`` never scrolls: the accessor reports the y a HOST scroll area
    # scrolls to (``None`` when the anchor is unknown).
    assert page.scroll_to_anchor("first") is not None
    assert page.scroll_to_anchor("does-not-exist") is None

    # The old accessor is reproduced through the new one.
    assert page.anchor_vertical_offset("first") == page.anchor_y("first")


def test_toc_present_for_two_h3_sections(qapp):
    dialog = _dialog_with(
        "### One {#one}\n\n### Two {#two}\n\nBody under the second heading.\n"
    )
    dialog.resize(900, 600)
    dialog.show()
    qapp.processEvents()

    page = _page(dialog)
    plain = page.plain_text()
    assert "On this page" in plain
    assert "One" in plain and "Two" in plain


def test_external_link_opens_via_desktop_services(qapp, monkeypatch):
    from sli_ui_toolkit.ui.widgets.composite import markdown_help_dialog as mod

    opened: list[str] = []
    monkeypatch.setattr(
        mod.QDesktopServices, "openUrl", lambda url: opened.append(url.toString())
    )

    dialog = _dialog_with("See [docs](https://example.com/help).\n")
    dialog.resize(900, 600)
    dialog.show()
    qapp.processEvents()

    dialog._on_link_activated("https://example.com/help")
    assert opened == ["https://example.com/help"]


def test_internal_link_scrolls_current_page(qapp, monkeypatch):
    dialog = _dialog_with(
        "## Intro\n\n"
        + "\n\n".join(f"Paragraph line {i}." for i in range(40))
        + "\n\n### Deep Target {#deep}\n\nAfter.\n"
    )
    dialog.resize(900, 300)
    dialog.show()
    qapp.processEvents()

    page = _page(dialog)
    y = page.anchor_y("deep")
    assert y is not None and y > 0

    dialog._on_link_activated("#deep")
    qapp.processEvents()
    assert dialog.scroll_area.verticalScrollBar().value() > 0


_BODY_A = (
    "# Getting Started {#getting-started}\n\n"
    "A paragraph long enough to wrap over several lines in a narrow column.\n\n"
    "### Basics {#basics}\n\n"
    "The first topic links to [Advanced](#advanced).\n\n"
    "### Advanced {#advanced}\n\n"
    "```python\nvalue = compute(1, 2, 3)\n```\n\n"
    + "\n\n".join(f"Details paragraph {i} with enough text to wrap in the help column." for i in range(18))
    + "\n\nFinal paragraph.\n"
)
_BODY_B = (
    "# Reference {#reference}\n\n"
    "Reference material with a wrapped paragraph for the layout engine.\n\n"
    "### Options {#options}\n\n"
    "Option one, option two.\n\n"
    "### Shortcuts {#shortcuts}\n\n"
    "| Key | Action |\n|---|---|\n| F1 | Help |\n"
)


def _two_section_dialog() -> MarkdownHelpDialog:
    return MarkdownHelpDialog(
        sections=[
            MarkdownHelpSection(order=2, slug="ref", title="Reference", body_md=_BODY_B),
            MarkdownHelpSection(order=1, slug="intro", title="Getting Started", body_md=_BODY_A),
        ],
        toc_title="On this page",
    )


def _destroy_dialog(dialog: MarkdownHelpDialog) -> None:
    import gc

    import shiboken6

    pages = list(dialog._pages)
    dialog.hide()
    dialog.close()
    for page in pages:
        page.hide()
        page.setParent(None)
        shiboken6.delete(page)
    shiboken6.delete(dialog)
    from PySide6.QtWidgets import QApplication

    QApplication.processEvents()
    gc.collect()


def _page_signature(page: MarkdownHelpPageView) -> dict:
    canvas = page.canvas()
    assert canvas is not None
    layout = canvas._document_layout
    assert layout is not None
    return {
        "source_markdown": page.source_markdown(),
        "plain_text": page.plain_text(),
        "size_hint": (page.sizeHint().width(), page.sizeHint().height()),
        "layout_height": layout.height,
        "anchors": dict(layout.anchors),
        "anchor_y": {name: page.anchor_y(name) for name in layout.anchors},
        "fragments": [
            (f.rect.x(), f.rect.y(), f.rect.width(), f.rect.height(),
             f.global_start, f.global_end)
            for f in layout.text_fragments
        ],
    }


def test_render_section_markdown_caches_toc_and_anchor_injection():
    from sli_ui_toolkit.ui.widgets.composite import markdown_help_dialog as mod

    section = MarkdownHelpSection(order=1, slug="intro", title="Intro", body_md=_BODY_A)
    dialog = MarkdownHelpDialog(sections=[section], toc_title="On this page")
    calls = {"parse": 0}
    orig_parse = mod.parse_markdown_blocks

    def counting_parse(*args, **kwargs):
        calls["parse"] += 1
        return orig_parse(*args, **kwargs)

    mod.parse_markdown_blocks = counting_parse
    try:
        first = dialog._render_section_markdown(section)
        dialog.set_toc_title("Contents")
        second = dialog._render_section_markdown(section)
        dialog.set_asset_resolver(None)
        third = dialog._render_section_markdown(section)
    finally:
        mod.parse_markdown_blocks = orig_parse
        _destroy_dialog(dialog)

    assert "On this page" in first
    assert "Contents" in second == third
    assert "#basics" in first and "#advanced" in first
    assert calls["parse"] == 1  # only the new toc_title parses the TOC


def test_scale_change_defers_inactive_pages_and_bounds_relayout(qapp):
    from sli_ui_toolkit.ui.managers.ui_scale import UiScale
    from sli_ui_toolkit.ui.widgets.text.engine import canvas as canvas_mod

    dialog = _two_section_dialog()
    dialog.resize(900, 650)
    dialog.show()
    qapp.processEvents()

    orig_layout = canvas_mod.layout_document
    calls = []
    canvas_mod.layout_document = lambda *a, **kw: (calls.append(1), orig_layout(*a, **kw))[1]
    try:
        for factor in (1.25, 1.5, 1.0):
            calls.clear()
            UiScale.get_instance().set_factor(factor)
            qapp.processEvents()
            assert len(calls) == 1, (factor, len(calls))
            assert dialog._pages[0].canvas()._document_layout.height > 0
        dialog.change_page(1)
        qapp.processEvents()
    finally:
        canvas_mod.layout_document = orig_layout
        UiScale.get_instance().set_factor(1.0)
        qapp.processEvents()
        _destroy_dialog(dialog)


def test_deferred_page_matches_fresh_dialog_after_scale(qapp):
    from sli_ui_toolkit.ui.managers.ui_scale import UiScale

    UiScale.get_instance().set_factor(1.5)
    qapp.processEvents()
    dialog = _two_section_dialog()
    dialog.resize(900, 650)
    dialog.show()
    qapp.processEvents()
    dialog._navigate_to_help_target("ref")
    qapp.processEvents()

    fresh = _two_section_dialog()
    fresh.resize(900, 650)
    fresh.show()
    qapp.processEvents()
    fresh._navigate_to_help_target("ref")
    qapp.processEvents()
    try:
        for index in (0, 1):
            assert _page_signature(dialog._pages[index]) == _page_signature(fresh._pages[index])
        assert dialog.nav_widget.currentRow() == 1
    finally:
        _destroy_dialog(dialog)
        _destroy_dialog(fresh)
        UiScale.get_instance().set_factor(1.0)
        qapp.processEvents()


def test_theme_and_help_anchor_navigation_after_scale(qapp):
    from sli_ui_toolkit.theme import ThemeManager
    from sli_ui_toolkit.ui.managers.ui_scale import UiScale

    ThemeManager.get_instance().register_palettes({})
    ThemeManager.get_instance().set_theme("dark")
    UiScale.get_instance().set_factor(1.25)
    qapp.processEvents()
    dialog = _two_section_dialog()
    dialog.resize(900, 650)
    dialog.show()
    qapp.processEvents()
    try:
        dialog._on_link_activated("help://ref#shortcuts")
        qapp.processEvents()
        assert dialog.nav_widget.currentRow() == 1
        assert dialog._pages[1].anchor_y("shortcuts") is not None
        dialog._on_link_activated("help://intro#advanced")
        qapp.processEvents()
        assert dialog.nav_widget.currentRow() == 0
        assert dialog._pages[0].anchor_y("advanced") is not None
        assert dialog.scroll_area.verticalScrollBar().value() > 0

        ThemeManager.get_instance().set_theme("light")
        qapp.processEvents()
        assert dialog._pages[0].anchor_y("advanced") is not None
        dialog.change_page(1)
        qapp.processEvents()
        assert dialog._pages[1].anchor_y("shortcuts") is not None
        assert dialog._pages[1].sizeHint().height() > 0
    finally:
        _destroy_dialog(dialog)
        UiScale.get_instance().set_factor(1.0)
        ThemeManager.get_instance().set_theme("light")
        qapp.processEvents()

