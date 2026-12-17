"""Public-facade exports for host-consumed internal toolkit APIs.

Hosts used to import these symbols from ``sli_ui_toolkit.ui.*``. The facade
re-exports the same object (no wrapper/copy) and advertises it in ``__all__``;
the extension paths below exercise the actual host workflows.
"""

from __future__ import annotations

import importlib
import subprocess
import sys

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtWidgets import QWidget


WIDGETS_EXPORTS = (
    "ButtonState",
    "VariantSpec",
    "CustomPalette",
    "register_variant",
    "get_variant",
    "resolve_background",
    "resolve_background_layers",
    "derive_custom_palette",
    "RowsContent",
    "outline_width",
    "rounded_rect_path",
    "InlineKind",
    "InlineSpan",
    "HeadingBlock",
    "CodeBlock",
    "ParagraphBlock",
    "ListBlock",
    "ImageBlock",
    "FigureBlock",
    "TableBlock",
    "BlockquoteBlock",
    "HrBlock",
    "HelpBlock",
    "parse_help_blocks",
    "parse_markdown_blocks",
    "parse_html_blocks",
    "collect_heading_anchors",
    "blocks_to_plain_text",
)

MANAGERS_EXPORTS = (
    "UiMetrics",
    "AXIS_THEME",
    "AXIS_SCALE",
    "AXIS_FONT",
    "APPEARANCE_AXES",
    "accepts_keyboard_focus",
    "group_visual_rows",
    "is_scroll_pane",
    "focus_reason",
)

ICONS_EXPORTS = (
    "set_icon_stroke_width",
    "icon_stroke_width",
)

DEVTOOLS_EXPORTS = (
    "InspectorWindow",
    "InspectorController",
    "WidgetInspection",
    "FieldKind",
    "InspectField",
    "InspectLayer",
    "InspectRegion",
    "from_getters",
    "from_qt_props",
    "register_family",
    "inspect_widget",
    "registered_families",
    "InspectSpec",
    "SpecField",
    "docs_for",
)

EXPORT_DOMAINS = (
    ("sli_ui_toolkit.widgets", WIDGETS_EXPORTS),
    ("sli_ui_toolkit.managers", MANAGERS_EXPORTS),
    ("sli_ui_toolkit.icons", ICONS_EXPORTS),
    ("sli_ui_toolkit.devtools", DEVTOOLS_EXPORTS),
)

# (public_module, name, source_module, source_name)
REEXPORT_IDENTITIES = (
    ("sli_ui_toolkit.widgets", "ButtonState", "sli_ui_toolkit.ui.widgets.buttons.state", "ButtonState"),
    ("sli_ui_toolkit.widgets", "VariantSpec", "sli_ui_toolkit.ui.widgets.buttons.variants", "VariantSpec"),
    ("sli_ui_toolkit.widgets", "CustomPalette", "sli_ui_toolkit.ui.widgets.buttons.variants", "CustomPalette"),
    ("sli_ui_toolkit.widgets", "register_variant", "sli_ui_toolkit.ui.widgets.buttons.variants", "register_variant"),
    ("sli_ui_toolkit.widgets", "get_variant", "sli_ui_toolkit.ui.widgets.buttons.variants", "get_variant"),
    ("sli_ui_toolkit.widgets", "resolve_background", "sli_ui_toolkit.ui.widgets.buttons.variants", "resolve_background"),
    (
        "sli_ui_toolkit.widgets",
        "resolve_background_layers",
        "sli_ui_toolkit.ui.widgets.buttons.variants",
        "resolve_background_layers",
    ),
    (
        "sli_ui_toolkit.widgets",
        "derive_custom_palette",
        "sli_ui_toolkit.ui.widgets.buttons.variants",
        "derive_custom_palette",
    ),
    ("sli_ui_toolkit.widgets", "RowsContent", "sli_ui_toolkit.ui.widgets.buttons.content", "RowsContent"),
    (
        "sli_ui_toolkit.widgets",
        "outline_width",
        "sli_ui_toolkit.ui.widgets.buttons.layers._base",
        "outline_width",
    ),
    (
        "sli_ui_toolkit.widgets",
        "rounded_rect_path",
        "sli_ui_toolkit.ui.widgets.buttons.layers.background",
        "rounded_rect_path",
    ),
    ("sli_ui_toolkit.widgets", "InlineKind", "sli_ui_toolkit.ui.widgets.text.engine.markdown", "InlineKind"),
    ("sli_ui_toolkit.widgets", "InlineSpan", "sli_ui_toolkit.ui.widgets.text.engine.markdown", "InlineSpan"),
    ("sli_ui_toolkit.widgets", "HeadingBlock", "sli_ui_toolkit.ui.widgets.text.engine.markdown", "HeadingBlock"),
    ("sli_ui_toolkit.widgets", "CodeBlock", "sli_ui_toolkit.ui.widgets.text.engine.markdown", "CodeBlock"),
    (
        "sli_ui_toolkit.widgets",
        "ParagraphBlock",
        "sli_ui_toolkit.ui.widgets.text.engine.markdown",
        "ParagraphBlock",
    ),
    ("sli_ui_toolkit.widgets", "ListBlock", "sli_ui_toolkit.ui.widgets.text.engine.markdown", "ListBlock"),
    ("sli_ui_toolkit.widgets", "ImageBlock", "sli_ui_toolkit.ui.widgets.text.engine.markdown", "ImageBlock"),
    ("sli_ui_toolkit.widgets", "FigureBlock", "sli_ui_toolkit.ui.widgets.text.engine.markdown", "FigureBlock"),
    ("sli_ui_toolkit.widgets", "TableBlock", "sli_ui_toolkit.ui.widgets.text.engine.markdown", "TableBlock"),
    (
        "sli_ui_toolkit.widgets",
        "BlockquoteBlock",
        "sli_ui_toolkit.ui.widgets.text.engine.markdown",
        "BlockquoteBlock",
    ),
    ("sli_ui_toolkit.widgets", "HrBlock", "sli_ui_toolkit.ui.widgets.text.engine.markdown", "HrBlock"),
    ("sli_ui_toolkit.widgets", "HelpBlock", "sli_ui_toolkit.ui.widgets.text.engine.markdown", "HelpBlock"),
    (
        "sli_ui_toolkit.widgets",
        "parse_help_blocks",
        "sli_ui_toolkit.ui.widgets.text.engine.markdown",
        "parse_help_blocks",
    ),
    (
        "sli_ui_toolkit.widgets",
        "parse_markdown_blocks",
        "sli_ui_toolkit.ui.widgets.text.engine.mdit_blocks",
        "parse_markdown_blocks",
    ),
    (
        "sli_ui_toolkit.widgets",
        "parse_html_blocks",
        "sli_ui_toolkit.ui.widgets.text.engine.html_blocks",
        "parse_html_blocks",
    ),
    (
        "sli_ui_toolkit.widgets",
        "collect_heading_anchors",
        "sli_ui_toolkit.ui.widgets.text.engine.markdown",
        "collect_heading_anchors",
    ),
    (
        "sli_ui_toolkit.widgets",
        "blocks_to_plain_text",
        "sli_ui_toolkit.ui.widgets.text.engine.markdown",
        "blocks_to_plain_text",
    ),
    ("sli_ui_toolkit.managers", "UiMetrics", "sli_ui_toolkit.ui.managers.ui_metrics", "UiMetrics"),
    ("sli_ui_toolkit.managers", "AXIS_THEME", "sli_ui_toolkit.ui.managers.ui_metrics", "AXIS_THEME"),
    ("sli_ui_toolkit.managers", "AXIS_SCALE", "sli_ui_toolkit.ui.managers.ui_metrics", "AXIS_SCALE"),
    ("sli_ui_toolkit.managers", "AXIS_FONT", "sli_ui_toolkit.ui.managers.ui_metrics", "AXIS_FONT"),
    (
        "sli_ui_toolkit.managers",
        "APPEARANCE_AXES",
        "sli_ui_toolkit.ui.managers.ui_metrics",
        "APPEARANCE_AXES",
    ),
    (
        "sli_ui_toolkit.managers",
        "accepts_keyboard_focus",
        "sli_ui_toolkit.ui.managers.nav_rows",
        "accepts_keyboard_focus",
    ),
    (
        "sli_ui_toolkit.managers",
        "group_visual_rows",
        "sli_ui_toolkit.ui.managers.nav_rows",
        "group_visual_rows",
    ),
    (
        "sli_ui_toolkit.managers",
        "is_scroll_pane",
        "sli_ui_toolkit.ui.managers.nav_rows",
        "is_scroll_pane",
    ),
    (
        "sli_ui_toolkit.managers",
        "focus_reason",
        "sli_ui_toolkit.ui.managers.nav_graph",
        "focus_reason",
    ),
    (
        "sli_ui_toolkit.icons",
        "set_icon_stroke_width",
        "sli_ui_toolkit.ui.services.svg_icon",
        "set_icon_stroke_width",
    ),
    (
        "sli_ui_toolkit.icons",
        "icon_stroke_width",
        "sli_ui_toolkit.ui.services.svg_icon",
        "icon_stroke_width",
    ),
    ("sli_ui_toolkit.devtools", "InspectorWindow", "sli_ui_toolkit.ui.inspector.view", "InspectorWindow"),
    (
        "sli_ui_toolkit.devtools",
        "InspectorController",
        "sli_ui_toolkit.ui.inspector.controller",
        "InspectorController",
    ),
    (
        "sli_ui_toolkit.devtools",
        "WidgetInspection",
        "sli_ui_toolkit.ui.inspector.contract",
        "WidgetInspection",
    ),
    ("sli_ui_toolkit.devtools", "FieldKind", "sli_ui_toolkit.ui.inspector.contract", "FieldKind"),
    ("sli_ui_toolkit.devtools", "InspectField", "sli_ui_toolkit.ui.inspector.contract", "InspectField"),
    ("sli_ui_toolkit.devtools", "InspectLayer", "sli_ui_toolkit.ui.inspector.contract", "InspectLayer"),
    ("sli_ui_toolkit.devtools", "InspectRegion", "sli_ui_toolkit.ui.inspector.contract", "InspectRegion"),
    ("sli_ui_toolkit.devtools", "from_getters", "sli_ui_toolkit.ui.inspector.extract", "from_getters"),
    ("sli_ui_toolkit.devtools", "from_qt_props", "sli_ui_toolkit.ui.inspector.extract", "from_qt_props"),
    ("sli_ui_toolkit.devtools", "register_family", "sli_ui_toolkit.ui.inspector.registry", "register_family"),
    ("sli_ui_toolkit.devtools", "inspect_widget", "sli_ui_toolkit.ui.inspector.registry", "inspect_widget"),
    (
        "sli_ui_toolkit.devtools",
        "registered_families",
        "sli_ui_toolkit.ui.inspector.registry",
        "registered_families",
    ),
    ("sli_ui_toolkit.devtools", "InspectSpec", "sli_ui_toolkit.ui.inspector.spec", "InspectSpec"),
    ("sli_ui_toolkit.devtools", "SpecField", "sli_ui_toolkit.ui.inspector.spec", "SpecField"),
    ("sli_ui_toolkit.devtools", "docs_for", "sli_ui_toolkit.ui.inspector.spec", "docs_for"),
)


@pytest.mark.parametrize(("module_name", "names"), EXPORT_DOMAINS, ids=[m for m, _ in EXPORT_DOMAINS])
def test_facade_advertises_every_name(module_name, names):
    module = importlib.import_module(module_name)
    assert hasattr(module, "__all__")
    missing = [name for name in names if name not in module.__all__]
    assert not missing, f"{module_name}.__all__ missing {missing}"
    unresolved = [name for name in names if not hasattr(module, name)]
    assert not unresolved, f"{module_name} does not resolve {unresolved}"


def _fresh_python(code: str) -> subprocess.CompletedProcess[str]:
    import os
    from pathlib import Path

    src = Path(__file__).resolve().parent.parent / "src"
    env = dict(os.environ)
    env["PYTHONPATH"] = str(src) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)


@pytest.mark.parametrize(
    "module_name",
    [module for module, _ in EXPORT_DOMAINS],
)
def test_star_import_in_fresh_interpreter(module_name):
    result = _fresh_python(
        f"from {module_name} import *\nimport os; os._exit(0)"
    )
    assert result.returncode == 0, f"from {module_name} import * failed:\n{result.stderr}"


@pytest.mark.parametrize(
    ("public_module", "name", "source_module", "source_name"),
    REEXPORT_IDENTITIES,
    ids=[f"{name}@{public_module}" for public_module, name, _sm, _sn in REEXPORT_IDENTITIES],
)
def test_facade_reexports_the_internal_object(public_module, name, source_module, source_name):
    public = importlib.import_module(public_module)
    source = importlib.import_module(source_module)
    assert name in public.__all__
    assert getattr(public, name) is getattr(source, source_name), (
        f"{public_module}.{name} is not {source_module}.{source_name}"
    )


def test_widgets_import_stays_free_of_devtools_and_cycles():
    result = _fresh_python(
        "import sli_ui_toolkit.widgets as w\n"
        "assert 'sli_ui_toolkit.devtools' not in __import__('sys').modules\n"
        "assert 'ButtonState' in w.__all__ and 'parse_markdown_blocks' in w.__all__\n"
        "import os; os._exit(0)"
    )
    assert result.returncode == 0, result.stderr


def test_devtools_lazy_import_in_fresh_interpreter():
    result = _fresh_python(
        "from sli_ui_toolkit.devtools import InspectorWindow, InspectorController\n"
        "import sli_ui_toolkit.devtools as d\n"
        "assert all(hasattr(d, n) for n in d.__all__)\n"
        "import os; os._exit(0)"
    )
    assert result.returncode == 0, result.stderr


def test_button_variant_extension_path():
    from PySide6.QtGui import QColor

    import sli_ui_toolkit.ui.widgets.buttons.variants as variants_mod
    import sli_ui_toolkit.widgets as w

    previous = dict(variants_mod.VARIANTS)
    color = QColor("#112233")
    spec = w.VariantSpec(
        name="test_facade_variant",
        token_prefix="button.test",
        resolve_bg=lambda states, tm: color,
    )
    assert w.CustomPalette is variants_mod.CustomPalette
    try:
        w.register_variant(spec)
        assert w.get_variant("test_facade_variant") is spec
        assert w.resolve_background(spec, frozenset(), None) == color
        assert w.resolve_background_layers(spec, frozenset(), None) == [color]
        palette = w.derive_custom_palette(color, "default")
        assert isinstance(palette, w.CustomPalette)
    finally:
        variants_mod.VARIANTS.clear()
        variants_mod.VARIANTS.update(previous)

    assert w.get_variant("test_facade_variant") is not spec
    assert w.ButtonState.DISABLED in {w.ButtonState.DISABLED, w.ButtonState.HOVERED}
    assert w.ButtonState.DISABLED not in {w.ButtonState.HOVERED}


def test_rows_content_and_paint_helpers(qapp):
    from PySide6.QtGui import QPainterPath

    import sli_ui_toolkit.widgets as w

    content = w.RowsContent(rows=[w.ButtonRow(text="row")])
    height = content.measure_height(0)
    assert isinstance(height, int) and height >= 0

    widget = QWidget()
    assert w.outline_width(widget) == 1.0
    widget.setProperty("borderWidth", 2)
    assert w.outline_width(widget) == 2.0
    widget.deleteLater()

    path = w.rounded_rect_path(QRectF(0, 0, 20, 10), (2, 2, 2, 2))
    assert isinstance(path, QPainterPath)
    assert not path.isEmpty()


def test_metrics_bus_and_axis_constants(qapp):
    import sli_ui_toolkit.managers as m

    metrics = m.UiMetrics.get_instance()
    assert metrics is not None
    assert m.APPEARANCE_AXES == frozenset({m.AXIS_THEME, m.AXIS_SCALE, m.AXIS_FONT})
    assert (m.AXIS_THEME, m.AXIS_SCALE, m.AXIS_FONT) == ("theme", "scale", "font")


def test_navigation_row_helpers_and_focus_reason(qapp):
    import sli_ui_toolkit.managers as m

    widget = QWidget()
    widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    widget.show()
    assert m.accepts_keyboard_focus(widget) is True
    assert isinstance(m.group_visual_rows([widget]), list)
    assert m.is_scroll_pane(widget) is False
    assert isinstance(m.focus_reason(), Qt.FocusReason)
    widget.deleteLater()


def test_icon_stroke_width_roundtrip():
    from sli_ui_toolkit import icons

    previous = icons.icon_stroke_width()
    try:
        icons.set_icon_stroke_width(1.5)
        assert icons.icon_stroke_width() == 1.5
        icons.set_icon_stroke_width(None)
        assert icons.icon_stroke_width() is None
    finally:
        icons.set_icon_stroke_width(previous)


def test_rich_document_model_and_parsers(qapp):
    import sli_ui_toolkit.widgets as w

    blocks = w.parse_markdown_blocks("# Title {#title}\n\nBody paragraph\n")
    assert isinstance(blocks[0], w.HeadingBlock)
    assert isinstance(blocks[1], w.ParagraphBlock)
    assert w.blocks_to_plain_text(blocks).startswith("Title")
    assert ("title", "Title") in w.collect_heading_anchors(blocks)
    help_blocks = w.parse_help_blocks("# Help\n\nText\n")
    assert isinstance(help_blocks[0], w.HeadingBlock)
    html_blocks = w.parse_html_blocks("<h1>Title</h1><p>Body</p>")
    assert len(html_blocks) >= 2
    span = w.InlineSpan(kind=w.InlineKind.TEXT, text="hi")
    assert span.kind is w.InlineKind.TEXT

    view = w.Text("", mode="rich")
    view.set_blocks(blocks)
    assert "Title" in view.plain_text()
    view.deleteLater()


def test_inspector_extension_api(qapp):
    import sli_ui_toolkit.devtools as d
    import sli_ui_toolkit.ui.inspector.registry as registry_mod

    widget = QWidget()
    widget.setProperty("custom_prop", 7)
    fields = d.from_getters(widget, (("size", lambda w: w.size()),))
    assert any(field.name == "size" for field in fields)
    props = d.from_qt_props(widget)
    assert any(field.name == "custom_prop" for field in props)

    class _SpecWidget(QWidget):
        inspect_spec = d.InspectSpec(
            family="api_test",
            state=(d.SpecField(label="size", source="size"),),
            docs="docs/user/API_CATALOG.md",
        )

    spec_widget = _SpecWidget()
    assert d.docs_for(spec_widget) == "docs/user/API_CATALOG.md"
    inspection = d.inspect_widget(spec_widget, None)
    assert isinstance(inspection, d.WidgetInspection)
    assert inspection.family == "api_test"
    assert any(field.name == "size" for field in inspection.state)

    previous = list(registry_mod._REGISTERED)
    try:
        d.register_family("api_test_unused", lambda w: False, lambda w, tm: d.WidgetInspection(family="api_test_unused"))
        assert "api_test_unused" in d.registered_families()
    finally:
        registry_mod._REGISTERED[:] = previous

    assert d.FieldKind is not None
    assert d.InspectField is not None
    assert d.InspectLayer is not None
    assert d.InspectRegion is not None
    widget.deleteLater()
    spec_widget.deleteLater()
