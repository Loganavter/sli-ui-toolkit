"""Document mode: markdown blocks → painted QTextLayout document.

Reuses the help-document layout machinery (blocks parser, text index,
``QTextLayout``-based builder, paint pass) — ``Text``'s document mode is
read-only and non-interactive; editing stays in code mode.
"""

from __future__ import annotations

from sli_ui_toolkit.ui.widgets.text.engine.markdown import (
    HelpBlock,
    InlineKind,
    InlineSpan,
    parse_help_blocks,
    parse_inline,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.builder import (
    layout_document,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.paint import (
    paint_layout,
)
from sli_ui_toolkit.ui.widgets.text.engine.mdit_blocks import parse_markdown_blocks
from sli_ui_toolkit.ui.widgets.text.engine.text_index import (
    build_text_index,
)

__all__ = [
    "HelpBlock",
    "InlineKind",
    "InlineSpan",
    "build_text_index",
    "layout_document",
    "paint_layout",
    "parse_help_blocks",
    "parse_inline",
    "parse_markdown_blocks",
]
