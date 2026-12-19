"""A tooltip's plate keeps symmetric padding around its text - no trailing paragraph gap.

The document block layout charges BLOCK_SPACING after the last block as well, so the bubble's
label (engine.minimumHeight()) carried ~10 px of blank plate below the last line while the top
only had the 4 px doc inset. Owner report 2026-12-19: "height is reserved half a line of text
more than it should be". Interior block gaps must stay; only the trailing one is trimmed.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.widgets.atomic.tooltips import PathTooltip

LONG_PLAIN = (
    "Warning: the selected bit depth (8 bit) is below the source video's (10 bit). "
    "This can shift colours in the output. In most cases we recommend using the source "
    "bit depth. If you know what you are doing, you can turn this warning off in the settings."
)


def _show(qapp, text: str):
    app = qapp or QApplication.instance() or QApplication([])
    host = QWidget()
    host.resize(900, 600)
    host.show()
    app.processEvents()
    tip = PathTooltip.get_instance()
    tip.show_tooltip(host.mapToGlobal(QPoint(40, 40)), text, delay_ms=0)
    for _ in range(10):
        app.processEvents()
    bubble = tip._label
    label = bubble.label
    engine = label.canvas()
    layout = engine._document_layout
    content_bottom = max(
        (frag.rect.y() + frag.rect.height() for frag in layout.text_fragments),
        default=0.0,
    )
    snapshot = {
        "bubble_height": bubble.height(),
        "label_height": label.height(),
        "label_width": label.width(),
        "shadow": bubble.SHADOW_RADIUS,
        "inset_top": engine._doc_inset[1],
        "content_bottom": float(content_bottom),
        "fragments": tuple(
            (frag.rect.y(), frag.rect.height(), frag.layout.lineCount())
            for frag in layout.text_fragments
        ),
        "layout_height": float(layout.height),
    }
    tip.hide_tooltip()
    host.hide()
    return snapshot


def _assert_symmetric_bottom(snapshot):
    top_gap = snapshot["inset_top"]
    bottom_gap = snapshot["label_height"] - (top_gap + snapshot["content_bottom"])
    assert abs(bottom_gap - top_gap) <= 1.0, (
        f"tooltip bottom gap {bottom_gap:.1f}px vs top gap {top_gap}px; "
        f"label={snapshot['label_height']}px content_bottom={snapshot['content_bottom']:.1f}px "
        f"(the trailing BLOCK_SPACING is still reserved under the last line)"
    )
    assert snapshot["bubble_height"] == snapshot["label_height"] + 2 * snapshot["shadow"]


def test_a_single_line_tooltip_reserves_no_trailing_blank_line(qapp):
    snap = _show(qapp, "hello")
    assert snap["label_height"] > 0
    _assert_symmetric_bottom(snap)


def test_a_multi_paragraph_tooltip_keeps_inner_gaps_but_not_a_trailing_one(qapp):
    snap = _show(qapp, "<p>Line one</p><p>Line two</p>")
    assert len(snap["fragments"]) == 2, "the HTML paragraphs should stay two laid-out runs"
    first_y, first_h, _ = snap["fragments"][0]
    second_y, _, _ = snap["fragments"][1]
    assert second_y - (first_y + first_h) > 1.0, "the gap between paragraphs was lost"
    _assert_symmetric_bottom(snap)


def test_a_wrapped_tooltip_has_symmetric_bottom_padding(qapp):
    snap = _show(qapp, LONG_PLAIN)
    assert snap["fragments"] and snap["fragments"][0][2] > 1, "the long tooltip did not wrap"
    _assert_symmetric_bottom(snap)
