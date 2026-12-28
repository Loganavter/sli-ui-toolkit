"""A field's width must follow the HOST, not the widget's own guess.

Two measured defects (2026-11-22, a host migrating its pages off a compatibility layer):
- `ComboBox` sized itself once, while the items were empty, and never re-measured after `setItemText` - the host's
  retranslate() fills empty items, so the field stayed at the 100 px floor and elided "sudo_scene_detect".
- `DoubleSpinBox` re-pinned its own content width on every `setRange`, replacing the host's `setMinimumSize(75, 30)`,
  so a 75 px field rendered at 57 px.
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFontMetrics

from sli_ui_toolkit.managers import scaled_px
from sli_ui_toolkit.ui.managers.ui_font import paint_font
from sli_ui_toolkit.widgets import ComboBox, DoubleSpinBox

#: The host's own item, measured live: `horizontalAdvance` 106 px, a 130 px
#: field, and the layer still painted "sudo_scene_dete…".
HOST_ITEM = "sudo_scene_detect"


def test_combo_width_follows_item_text_set_later(qapp):
    combo = ComboBox()
    for _ in range(4):
        combo.addItem("")
    empty_width = combo.sizeHint().width()
    for index, text in enumerate(["mean", "mean_segmented", HOST_ITEM, "pyscenedetect"]):
        combo.setItemText(index, text)
    assert combo.sizeHint().width() > empty_width


def test_a_combo_never_sizes_below_the_text_it_paints(qapp):
    """``sizeHint`` must cover the layer's own text rect, or the item elides.

    ``_ComboFieldContentLayer`` paints into ``width - 2·TEXT_HORIZONTAL_PADDING``
    with ``paint_font`` and ``QFontMetrics.elidedText``. A hint that only equals
    ``advance + 2·padding`` lands exactly ON that limit — and Qt elides at a
    limit equal to the advance (measured: limit 106 → "sudo_scene_dete…",
    107 → the whole string). So the hint has to carry the measured text width
    plus the same padding, with room for the elider.
    """
    combo = ComboBox()
    combo.addItem(HOST_ITEM)

    fm = QFontMetrics(paint_font(combo))
    pad = scaled_px(combo.TEXT_HORIZONTAL_PADDING)
    arrow = scaled_px(combo.ARROW_AREA)
    painted_text_width = fm.horizontalAdvance(HOST_ITEM)
    hint = combo.sizeHint().width()

    assert hint >= painted_text_width + pad + arrow, (
        f"sizeHint {hint} < painted {painted_text_width} + padding {pad} + arrow area {arrow}"
    )
    text_rect_width = hint - pad - arrow
    assert fm.elidedText(HOST_ITEM, Qt.TextElideMode.ElideRight, text_rect_width) == HOST_ITEM, (
        f"the field would still elide {HOST_ITEM!r} at its own hint width {hint}"
    )
    assert combo.minimumSizeHint().width() >= painted_text_width + pad + arrow


def test_an_explicit_minimum_survives_set_range(qapp):
    field = DoubleSpinBox()
    field.setMinimumSize(QSize(75, 30))
    field.setRange(1.0, 10.0)
    assert field.minimumWidth() >= 75
    field.setValue(3.5)
    assert field.minimumWidth() >= 75


def test_without_an_explicit_minimum_the_control_still_sizes_itself(qapp):
    field = DoubleSpinBox()
    field.setRange(1.0, 100000.0)
    assert field.minimumWidth() >= 44


def test_qt_range_halves_answer_on_both_variants(qapp):
    """The host's glue calls `setMaximum`/`setMinimum` (Qt's own names) on its spin fields."""
    from sli_ui_toolkit.widgets import Stepper

    for field in (DoubleSpinBox(), Stepper()):
        field.setRange(0, 4) if not isinstance(field, DoubleSpinBox) else field.setRange(0.0, 4.0)
        field.setMaximum(7)
        assert field.maximum() == 7
        field.setMinimum(2)
        assert field.minimum() == 2
        assert field.value() >= 2


def test_a_host_can_point_the_progress_track_at_its_own_token(qapp):
    """A page's render bar is not a toast: the trough token must be the host's."""
    from sli_ui_toolkit.ui.widgets.composite.toast.progress_bar import ToastProgressBar

    bar = ToastProgressBar(track_token="progress.track.background")
    assert bar._track_token == "progress.track.background"
    default = ToastProgressBar()
    assert default._track_token == "toast.progress.background"


def test_combo_width_is_the_longest_item_with_no_fixed_pixel_floor(qapp):
    """Short items get a short field; a longer item widens it by exactly its own text."""
    short = ComboBox()
    short.addItems(["mkv", "mp4"])
    long = ComboBox()
    long.addItems(["mkv", "a_very_long_encoder_name"])
    assert short.sizeHint().width() < 100, "a fixed 100 px floor still dictates the short field"
    assert long.sizeHint().width() > short.sizeHint().width()
    pad = scaled_px(short.TEXT_HORIZONTAL_PADDING)
    arrow = scaled_px(short.ARROW_AREA)
    from sli_ui_toolkit.ui.managers.ui_font import measure_text_width
    fm = QFontMetrics(paint_font(short))
    expected = max(measure_text_width(fm, "mkv"), measure_text_width(fm, "mp4")) + pad + arrow
    assert short.sizeHint().width() == expected, (short.sizeHint().width(), expected)


def test_the_arrow_area_is_reserved_before_the_text_ends(qapp, monkeypatch):
    """The painted label is elided at the arrow area's left edge, never under the chevron."""
    from PySide6.QtGui import QImage

    import sli_ui_toolkit.ui.widgets.comboboxes._layers as layers

    label = "a_long_label_that_fills_the_field"
    combo = ComboBox()
    combo.addItem(label)
    combo.resize(160, combo.sizeHint().height())
    qapp.processEvents()

    calls: list[tuple[str, int, str, bool]] = []
    original = layers.elide_to_width

    def spy(text, font, width, mode=Qt.TextElideMode.ElideRight):
        shown, elided = original(text, font, width, mode)
        calls.append((text, width, shown, elided))
        return shown, elided

    monkeypatch.setattr(layers, "elide_to_width", spy)
    image = QImage(combo.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    combo.render(image)

    assert calls, "the field content layer did not paint through elide_to_width"
    text, painted_width, shown, elided = calls[-1]
    row = combo.field_row_rect()
    pad = scaled_px(combo.TEXT_HORIZONTAL_PADDING)
    arrow = scaled_px(combo.ARROW_AREA)
    assert row.width() - pad - arrow >= 0
    assert painted_width == row.width() - pad - arrow, (
        "the painted label box must end at the arrow area's left edge"
    )
    assert painted_width < row.width() - pad
    assert elided and shown != label, "a narrow field elides instead of painting under the chevron"
    fm = QFontMetrics(paint_font(combo))
    assert fm.horizontalAdvance(shown) <= painted_width
    assert text == label
    assert combo.ARROW_AREA == 24, "the arrow area is a named design constant, not a hardcoded number in the painter"


def test_a_scrolling_list_reserves_the_overlay_scrollbar_in_the_field_width(qapp):
    """The popup takes the field's width and its rows lose the scrollbar inset: the hint must reserve it."""
    from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import overlay_scrollbar_max_inset

    items = [f"encoder_{index}" for index in range(13)]
    short = ComboBox()
    short.addItems(items[:12])
    tall = ComboBox()
    tall.addItems(items)
    assert short.sizeHint().width() < tall.sizeHint().width()
    assert tall.sizeHint().width() - short.sizeHint().width() == overlay_scrollbar_max_inset()
