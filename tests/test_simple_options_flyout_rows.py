"""SimpleOptionsFlyout is a generic scrollable list: set_rows accepts any widgets."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.widgets.buttons import Button
from sli_ui_toolkit.ui.widgets.composite.simple_options_flyout import SimpleOptionsFlyout
from sli_ui_toolkit.ui.widgets.composite.simple_options_flyout.row import (
    _RowLabelLayer,
    _SimpleRow,
)
from sli_ui_toolkit.ui.widgets.text import Text


@pytest.fixture
def registered_toolkit_palettes(qapp):
    """Register the bundled palettes so painted rows resolve their tokens."""
    import copy

    tm = ThemeManager.get_instance()
    saved_light = copy.deepcopy(tm._light_palette)
    saved_dark = copy.deepcopy(tm._dark_palette)
    tm.register_palettes({}, {})
    tm.set_theme("light", qapp, await_ripples=False)
    yield tm
    tm._light_palette = saved_light
    tm._dark_palette = saved_dark


def test_set_rows_installs_arbitrary_widgets(qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 300)
    host.show()

    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)
    rows = [Button("One"), Button("Two"), Button("Three")]
    flyout.set_rows(rows)

    assert flyout.rows() == tuple(rows)
    assert flyout.row_widget(0) is rows[0]
    assert flyout.row_widget(2) is rows[2]
    assert flyout.row_widget(3) is None
    # Rows are installed into the flyout's list container.
    assert rows[0].parentWidget() is flyout._rows_container


def test_set_rows_wires_clicked_to_item_chosen(qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 300)
    host.show()

    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)
    chosen: list[int] = []
    flyout.item_chosen.connect(chosen.append)

    rows = [Button("A"), Button("B"), Button("C")]
    flyout.set_rows(rows)
    rows[1].click()
    assert chosen == [1]


def test_set_rows_sizes_panel_to_row_hints(qtbot):
    from PySide6.QtCore import QSize

    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 300)
    host.show()

    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)

    class _Row(QWidget):
        def __init__(self, w: int, h: int):
            super().__init__()
            self._w, self._h = w, h

        def sizeHint(self):
            return QSize(self._w, self._h)

    separator = _Row(60, 9)
    row = _Row(180, 32)
    flyout.set_rows([separator, row])

    margins = flyout.content_layout.contentsMargins()
    spacing = flyout._rows_layout.spacing()
    expected_h = 9 + 32 + spacing + margins.top() + margins.bottom()
    assert flyout.container.height() == expected_h
    # Width follows the widest row (shadow halo adds MARGIN on each side).
    assert flyout.container.width() == 180 + margins.left() + margins.right()


def test_populate_after_set_rows_replaces_content(qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 300)
    host.show()

    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)

    flyout.set_rows([Button("X")])
    flyout.populate(["RGB", "SSIM"], current_index=0)
    assert len(flyout.rows()) == 2
    assert flyout.rows()[0].label.text() == "RGB"
    assert flyout.rows()[1].label.text() == "SSIM"


def test_set_list_padding_controls_inner_inset(qtbot):
    from PySide6.QtCore import QSize

    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 300)
    host.show()

    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)

    class _Row(QWidget):
        def sizeHint(self):
            return QSize(120, 32)

    flyout.set_rows([_Row()])
    margins_before = flyout.content_layout.contentsMargins()
    assert margins_before.top() == 2

    flyout.set_list_padding(6)
    margins = flyout.content_layout.contentsMargins()
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (6, 6, 6, 6)
    # Panel grew by 8px total (4 extra top + 4 extra bottom) vs the 2px inset.
    assert flyout.container.height() == 32 + 12

    flyout.set_list_padding((8, 4, 8, 4))
    m2 = flyout.content_layout.contentsMargins()
    assert (m2.left(), m2.top(), m2.right(), m2.bottom()) == (8, 4, 8, 4)
    assert flyout.container.height() == 32 + 8


def test_the_rows_take_the_anchors_font(qtbot):
    """A flyout opened under a trigger continues THAT trigger's text size.

    Rows resolve `ui_font()` by default (`widget.py`), so a host whose trigger is sized away from the UI font
    got rows in the process font: the field painted 23 px of text over 20 px rows (measured 2026-12-08 in the
    gallery's AI page). `show_below(anchor)` now adopts the anchor's design font.
    """
    from PySide6.QtGui import QFont, QFontMetrics

    from sli_ui_toolkit.ui.managers.ui_font import rebase_font

    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 300)
    host.show()

    trigger = QWidget(host)
    sized = QFont(trigger.font())
    sized.setPixelSize(max(14, sized.pixelSize() + 6) if sized.pixelSize() > 0 else 18)
    trigger.setFont(sized)
    trigger.resize(200, 33)
    trigger.show()

    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)
    flyout.populate(["Original", "512 px", "1024 px"], current_index=0)
    flyout.show_below(trigger)
    qtbot.wait(30)

    row = flyout.row_widget(0)
    assert row is not None
    assert row.label.font() == rebase_font(trigger.font()), "the row carries the trigger's font"
    assert QFontMetrics(row.label.font()).height() == QFontMetrics(rebase_font(trigger.font())).height()
    flyout.hide()


def test_default_rows_own_no_child_text_widgets(qtbot):
    """Row labels are owner-painted ink, never child Text widgets/layouts."""
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(400, 300)
    host.show()

    flyout = SimpleOptionsFlyout(parent_widget=host)
    qtbot.addWidget(flyout)
    flyout.populate(["RGB", "SSIM", "Edge Comparison"], current_index=0)

    rows = list(flyout.rows())
    assert len(rows) == 3
    for row in rows:
        assert isinstance(row, _SimpleRow)
        assert row.findChildren(Text) == []
        # The label is a light snapshot, not a QWidget in a child layout.
        assert not isinstance(row.label, QWidget)
        assert any(isinstance(layer, _RowLabelLayer) for layer in row._painter.layers)


class _RecordingPainter:
    """Capture the string the label layer hands to ``drawText``."""

    def __init__(self):
        self.texts: list[str] = []

    def setFont(self, font):  # noqa: N802 - Qt spelling kept
        self.font = font

    def setPen(self, color):  # noqa: N802 - Qt spelling kept
        self.color = color

    def drawText(self, rect, flags, text):  # noqa: N802 - Qt spelling kept
        self.texts.append(text)


def test_label_layer_elides_a_label_wider_than_the_row(qtbot):
    """The painted label uses the shared elision helper on a narrow row."""
    from types import SimpleNamespace

    host = QWidget()
    qtbot.addWidget(host)
    row = _SimpleRow(0, "A very long interpolation mode label", False, 36, host.font())
    qtbot.addWidget(row)
    row.resize(60, 36)

    painter = _RecordingPainter()
    ctx = SimpleNamespace(widget=row, rect=QRectF(0, 0, 60, 36), painter=painter)
    _RowLabelLayer().draw(ctx, ThemeManager.get_instance())

    assert painter.texts, "the label layer must paint text"
    assert painter.texts[-1] != "A very long interpolation mode label"
    assert "…" in painter.texts[-1]
    # Elision is paint-only: the row still owns the full label.
    assert row.text == "A very long interpolation mode label"


def test_painted_label_survives_a_text_change_and_repaint(qtbot):
    """The non-widget label snapshot re-fits and re-paints in the same call."""
    host = QWidget()
    qtbot.addWidget(host)
    row = _SimpleRow(0, "A", True, 36, host.font())
    qtbot.addWidget(row)

    small = row.sizeHint().width()
    row.label.setText("A much longer option label")
    assert row.text == "A much longer option label"
    assert row.sizeHint().width() > small
    assert row.minimumSizeHint() == row.sizeHint()
    image = row.grab().toImage()
    assert not image.isNull()


def test_painted_row_keeps_an_empty_pad_layout_compat_path(qtbot):
    """The painted row keeps the old layout's live pad margins for hosts.

    Hosts that read ``row.layout().contentsMargins()`` (and the live-scale
    contract in ``test_live_stale_widgets.py``) still see the design-px
    horizontal inset, re-derived at the current UiScale factor. The layout is
    empty — no child widget — so the label stays owner-painted ink.
    """
    from sli_ui_toolkit.managers import UiScale

    scale = UiScale.get_instance()
    original = scale.factor()
    try:
        scale.set_factor(1.0)
        qtbot.wait(20)
        host = QWidget()
        qtbot.addWidget(host)
        row = _SimpleRow(0, "Padded option", False, 36, host.font())
        qtbot.addWidget(row)

        layout = row.layout()
        assert layout is not None
        assert layout.count() == 0  # no child widget — label is owner-painted
        m = layout.contentsMargins()
        assert (m.left(), m.top(), m.right(), m.bottom()) == (8, 0, 8, 0)

        scale.set_factor(1.5)
        qtbot.wait(20)
        m = row.layout().contentsMargins()
        assert (m.left(), m.right()) == (12, 12)
    finally:
        scale.set_factor(original)
        qtbot.wait(20)


def test_row_label_is_inked_by_the_owner_not_a_child(qtbot, registered_toolkit_palettes):
    """Clearing the label changes painted pixels even though no child exists."""
    from sli_ui_toolkit.ui.managers.ui_font import ui_font

    row = _SimpleRow(0, "A painted option", False, 36, ui_font())
    qtbot.addWidget(row)
    row.resize(220, 36)
    row.show()
    qtbot.waitExposed(row)

    with_text = row.grab().toImage()
    row.label.setText("")
    without_text = row.grab().toImage()

    differences = 0
    for y in range(without_text.height()):
        for x in range(without_text.width()):
            if with_text.pixelColor(x, y) != without_text.pixelColor(x, y):
                differences += 1
    assert differences > 0, "the owner must ink the label into the row"
    assert row.findChildren(Text) == []
