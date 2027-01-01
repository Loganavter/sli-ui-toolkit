"""`TextListWidget` — the compact flat list a host uses where it had a stock `QListWidget`.

The queue page measured +3.2 % when it was migrated to the navigation list (`IconListWidget`: 44 px rows, a plate per
row). This list is the row type that page actually needs, so its pins are the QListWidget calls plus the look: flat
rows of the stated height, one selection band, no per-row plate, no stylesheet.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

import pytest

from sli_ui_toolkit import FLUENT_DARK, FLUENT_LIGHT, ThemeManager
from sli_ui_toolkit.managers import (
    NavigationControl,
    NavigationManager,
    NavigationRegion,
)
from sli_ui_toolkit.widgets import TextListWidget


@pytest.fixture(autouse=True)
def _palettes(qapp):
    # Tokens only resolve once the palettes are registered; without this the plate paints nothing and every colour
    # assertion compares transparent to transparent.
    manager = ThemeManager.get_instance()
    manager.register_palettes(FLUENT_LIGHT, FLUENT_DARK)
    manager.set_theme(FLUENT_DARK)
    yield
    manager.set_theme(FLUENT_LIGHT)


def _declare_base(host, widget) -> None:
    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(widget)]],
                edges={
                    "up": "yield",
                    "down": "yield",
                    "left": "yield",
                    "right": "yield",
                },
            )
        ],
        kind="base",
    )


def _list(qapp, rows=("one", "two", "three")) -> TextListWidget:
    widget = TextListWidget()
    widget.resize(200, 120)
    for text in rows:
        widget.addItem(text)
    widget.show()
    qapp.processEvents()
    _declare_base(widget, widget)
    return widget


def test_rows_keep_their_order(qapp):
    rows = _list(qapp)
    assert rows.count() == 3
    assert [rows.itemText(i) for i in range(3)] == ["one", "two", "three"]
    rows.insertItem(1, "middle")
    assert [rows.itemText(i) for i in range(4)] == ["one", "middle", "two", "three"]
    assert rows.takeItem(1) == "middle"
    assert [rows.itemText(i) for i in range(3)] == ["one", "two", "three"]
    assert rows.takeItem(9) is None


def test_current_row_is_reported(qapp):
    rows = _list(qapp)
    seen: list[int] = []
    rows.currentRowChanged.connect(seen.append)
    assert rows.currentRow() == -1
    rows.setCurrentRow(2)
    assert rows.currentRow() == 2
    assert seen == [2]
    rows.clear()
    assert rows.count() == 0 and seen[-1] == -1


def test_the_list_is_compact(qapp):
    # Three rows of the stated height: no 44 px navigation rows, no per-row plate.
    rows = _list(qapp)
    assert rows.row_height() <= 24
    assert rows.content_height() == 3 * rows.row_height() + 8


def test_a_click_selects_the_row_under_the_cursor(qapp):
    rows = _list(qapp)
    QTest.mouseClick(rows._rows, Qt.MouseButton.LeftButton, pos=QPoint(10, rows.row_height() * 2 + 5))
    assert rows.currentRow() == 2


def test_keyboard_moves_the_selection(qapp):
    rows = _list(qapp)
    rows.setFocus()
    QTest.keyClick(rows, Qt.Key.Key_Down)
    assert rows.currentRow() == 0
    QTest.keyClick(rows, Qt.Key.Key_Down)
    assert rows.currentRow() == 1


def test_it_paints_its_rows_and_a_selection_band(qapp):
    rows = _list(qapp)
    rows.setCurrentRow(1)
    image = QImage(rows.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    rows.render(image)
    # The plate is painted everywhere and the selected band is lighter than an unselected row.
    blank = rows._padding[1] + rows.row_height() * 3 + rows._padding[3] - 2
    # x=30 clears the plate's rounded corner, which is transparent by design.
    assert image.pixelColor(30, blank).alpha() == 255
    selected = image.pixelColor(30, rows._padding[1] + rows._row_height + rows.row_height() // 2)
    unselected = image.pixelColor(30, rows._padding[1] + rows.row_height() // 2)
    assert selected != unselected


def test_no_stylesheet(qapp):
    rows = _list(qapp)
    assert rows.styleSheet() == ""


def test_a_host_can_paint_its_rows_and_answer_hover_text(qapp):
    """`TextListWidget` stays a TEXT list; a host that needs more (a progress bar, a right-aligned status) plugs a row
    painter and a tooltip provider in, instead of pushing widgets into a text list (owner, 2026-11-22)."""
    from PySide6.QtGui import QColor, QPainter

    widget = _list(qapp, rows=("first", "second"))
    seen = []
    row_rects = {}

    def paint(painter, index, rect, metrics, text, selected, hovered):
        seen.append((index, text, round(rect.width()), selected, hovered))
        row_rects[index] = rect
        painter.setPen(QColor("#ffffff"))
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignVCenter), text.upper())
        painter.fillRect(rect.adjusted(0, rect.height() - 2, 0, 0), QColor("#22cc55"))

    widget.set_row_painter(paint)
    widget.set_row_tooltip_provider(lambda index: f"row {index}: not started")
    qapp.processEvents()
    image = widget.grab().toImage()
    qapp.processEvents()

    assert seen, "the host painter is called for the visible rows"
    # The rows take the VIEWPORT's width, and the viewport keeps the scrollbar's strip clear whether or not the bar
    # is up (2026-12-09: a conditional strip made every width depend on the scroll position - the process page's
    # content moved 16 px between a closed and an open stage card). `12` is the list's own padding pair.
    from sli_ui_toolkit.ui.widgets.atomic.minimalist_scrollbar import OverlayScrollbarConfig

    reserved = OverlayScrollbarConfig().reserve_width
    assert seen[0][1] == "first" and seen[0][2] == int(widget.width()) - 12 - reserved
    assert widget.row_tooltip(1) == "row 1: not started"
    assert sorted(row_rects) == [0, 1]
    for index, rect in row_rects.items():
        origin = widget._rows.mapTo(widget, QPoint(int(rect.x()), int(rect.y())))
        row_area = QRect(origin.x(), origin.y(), int(rect.width()), int(rect.height()))
        green = _pixels_matching(image, row_area, QColor("#22cc55"), tolerance=12)
        assert green >= max(1, row_area.width() // 2), (
            f"row {index}: host painter green bar missing from grab ({green} px)"
        )


# -- the row states are the list family's own ---------------------------------
#
# Before the migration the rows painted their label with `dialog.text`, the hover
# plate with `dialog.button.hover` and the selected band with
# `button.dialog.default.background.pressed`: a host that restyled its queue had
# to retint every dialog and button in the window. `list_item.*` owns all three.

#: Tokens the rows must NOT read any more, and the family's own values — the
#: ink is overridden to unmistakable colours so a pixel proves which one painted.
_INK_LIGHT = {
    "dialog.text": QColor("#0000ff"),
    "list_item.text.normal": QColor("#00ff00"),
    "list_item.text.selected": QColor("#ff0000"),
    "list_item.background.selected": QColor("#404040"),
}
_INK_DARK = {
    "dialog.text": QColor("#0000ff"),
    "list_item.text.normal": QColor("#ffff00"),
    "list_item.text.selected": QColor("#ff00ff"),
    "list_item.background.selected": QColor("#404040"),
}


def _row_band(rows: TextListWidget, index: int) -> QRect:
    """The drawable rect of one row (inside the horizontal padding)."""
    top = rows._padding[1] + index * rows._row_height
    return QRect(8, top, max(1, rows._rows.width() - 16), rows._row_height)


def _render_rows(rows) -> QImage:
    image = QImage(rows.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#123456"))
    rows.render(image)
    return image


def _pixels_matching(image: QImage, band: QRect, colour: QColor, tolerance: int = 60) -> int:
    """Pixels in *band* within *tolerance* of *colour* (antialiased ink lands here)."""
    count = 0
    for y in range(band.top(), band.bottom() + 1):
        for x in range(band.left(), band.right() + 1):
            pixel = image.pixelColor(x, y)
            if (
                abs(pixel.red() - colour.red()) <= tolerance
                and abs(pixel.green() - colour.green()) <= tolerance
                and abs(pixel.blue() - colour.blue()) <= tolerance
            ):
                count += 1
    return count


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_row_plates_paint_with_the_list_family_tokens(qapp, theme):
    """Hover plate and selected band are `list_item.background.hover`/`.selected`."""
    manager = ThemeManager.get_instance()
    manager.set_theme(theme, qapp, await_ripples=False)
    manager._flush_pending_theme()  # type: ignore[attr-defined]
    rows = _list(qapp, rows=("one", "two"))
    rows._hover_row = 1
    rows.setCurrentRow(0)
    image = _render_rows(rows._rows)

    right = rows._rows.width() - 8  # past the elided text, inside the row rect
    selected = image.pixelColor(right, rows._padding[1] + rows._row_height // 2)
    hovered = image.pixelColor(right, rows._padding[1] + rows._row_height + rows._row_height // 2)
    assert selected.name() == QColor(manager.get_color("list_item.background.selected")).name()
    assert hovered.name() == QColor(manager.get_color("list_item.background.hover")).name()


def test_row_ink_follows_the_list_family_tokens_in_both_themes(qapp):
    """Normal rows read `list_item.text.normal`, selected rows `.text.selected`."""
    manager = ThemeManager.get_instance()
    light = dict(FLUENT_LIGHT)
    light.update(_INK_LIGHT)
    dark = dict(FLUENT_DARK)
    dark.update(_INK_DARK)
    manager.register_palettes(light, dark)

    rows = _list(qapp, rows=("MMMM", "MMMM"))
    rows.setCurrentRow(0)
    for theme, normal, selected in (
        ("light", QColor("#00ff00"), QColor("#ff0000")),
        ("dark", QColor("#ffff00"), QColor("#ff00ff")),
    ):
        manager.set_theme(theme, qapp, await_ripples=False)
        manager._flush_pending_theme()  # type: ignore[attr-defined]
        qapp.processEvents()
        image = _render_rows(rows._rows)
        chosen, other = _row_band(rows, 0), _row_band(rows, 1)

        assert _pixels_matching(image, chosen, selected) > 0, f"{theme}: selected ink is the family token"
        assert _pixels_matching(image, chosen, normal) == 0
        assert _pixels_matching(image, other, normal) > 0, f"{theme}: idle ink is the family token"
        assert _pixels_matching(image, other, selected) == 0
        # The borrowed dialog ink must not paint either row.
        assert _pixels_matching(image, chosen.united(other), QColor("#0000ff")) == 0


def test_a_right_press_selects_but_does_not_announce_an_activation(qapp):
    """A right press selects a row in the render queue but does not open the video (owner decision 2026-11-28).

    `currentRowChanged` is the host's ACTIVATION hook (the queue opens the row's file in the pane). A right press means
    "show me the menu": the selection still moves to the row under the cursor so the menu acts on it, but the row must
    not be announced as activated. A left press still announces, and keyboard navigation still reports.
    """
    rows = _list(qapp)
    seen: list[int] = []
    rows.currentRowChanged.connect(seen.append)

    QTest.mouseClick(rows._rows, Qt.MouseButton.RightButton, pos=QPoint(10, rows.row_height() * 1 + 5))
    assert rows.currentRow() == 1, "the right press still points the menu at the row under the cursor"
    assert seen == [], "a right press must not read as an activation"

    QTest.mouseClick(rows._rows, Qt.MouseButton.LeftButton, pos=QPoint(10, rows.row_height() * 2 + 5))
    assert rows.currentRow() == 2
    assert seen == [2], "a left press still announces the row"


# -- Qt's list keys: Home/End, a real visible page, and edge yields -----------


class _KeySink(QWidget):
    """A parent that records keys the list declined (Qt propagates ignored keys to it)."""

    def __init__(self):
        super().__init__()
        self.keys: list[int] = []

    def keyPressEvent(self, event):  # noqa: N802 - Qt API
        self.keys.append(event.key())
        event.accept()


def _paged_list(qapp, *, rows: int = 60, height: int = 120, parent=None) -> TextListWidget:
    widget = TextListWidget(parent, row_height=20)
    widget.resize(200, height)
    for index in range(rows):
        widget.addItem(f"file-{index:02d}.mkv")
    widget.show()
    qapp.processEvents()
    _declare_base(parent if parent is not None else widget, widget)
    return widget


def test_home_end_go_to_the_first_and_last_row(qapp):
    rows = _paged_list(qapp, rows=12)
    rows.setCurrentRow(5)
    QTest.keyClick(rows, Qt.Key.Key_Home)
    assert rows.currentRow() == 0
    assert rows.selectedRows() == [0]
    QTest.keyClick(rows, Qt.Key.Key_End)
    assert rows.currentRow() == 11
    assert rows.selectedRows() == [11]


def test_page_keys_move_by_one_visible_page_at_two_viewport_heights(qapp):
    """A page is the count of rows that actually fit, not a hardcoded ten."""
    rows = _paged_list(qapp, height=120)
    short_page = rows._scroll.viewport().height() // rows.row_height()
    assert short_page >= 2
    rows.setCurrentRow(0)
    QTest.keyClick(rows, Qt.Key.Key_PageDown)
    assert rows.currentRow() == short_page

    rows.resize(200, 240)
    qapp.processEvents()
    tall_page = rows._scroll.viewport().height() // rows.row_height()
    assert tall_page > short_page
    rows.setCurrentRow(0)
    QTest.keyClick(rows, Qt.Key.Key_PageDown)
    assert rows.currentRow() == tall_page
    QTest.keyClick(rows, Qt.Key.Key_PageUp)
    assert rows.currentRow() == 0


def test_shift_home_end_extend_the_selected_range(qapp):
    rows = _paged_list(qapp, rows=30)
    rows.setSelectionMode("extended")
    rows.setCurrentRow(10)
    QTest.keyClick(rows, Qt.Key.Key_Home, modifier=Qt.KeyboardModifier.ShiftModifier)
    assert rows.selectedRows() == list(range(11))
    QTest.keyClick(rows, Qt.Key.Key_End, modifier=Qt.KeyboardModifier.ShiftModifier)
    assert rows.selectedRows() == list(range(10, 30)), "the anchor stays where the Shift range began"
    assert rows.currentRow() == 29


def test_a_programmatic_move_scrolls_the_current_row_into_view(qapp):
    rows = _paged_list(qapp)
    rows.setCurrentRow(40)
    qapp.processEvents()
    bar = rows._scroll.verticalScrollBar()
    top = rows._padding[1] + 40 * rows.row_height()
    assert top >= bar.value()
    assert top + rows.row_height() <= bar.value() + rows._scroll.viewport().height()


def test_up_at_the_first_row_and_down_at_the_last_row_are_yielded(qapp):
    """Edge arrows are not the list's to keep: a caller's section routes them."""
    sink = _KeySink()
    sink.resize(220, 140)
    sink.show()
    rows = _paged_list(qapp, rows=6, parent=sink)
    qapp.processEvents()
    rows.setFocus()

    rows.setCurrentRow(3)
    QTest.keyClick(rows, Qt.Key.Key_Up)
    assert sink.keys == [], "a move that lands on another row is consumed"
    rows.setCurrentRow(0)
    QTest.keyClick(rows, Qt.Key.Key_Up)
    assert sink.keys == [Qt.Key.Key_Up], "Up at the first row must reach the parent"
    rows.setCurrentRow(5)
    QTest.keyClick(rows, Qt.Key.Key_Down)
    assert sink.keys == [Qt.Key.Key_Up, Qt.Key.Key_Down]
    assert rows.currentRow() == 5


# -- visible-slice painting ---------------------------------------------------


def _image_bytes(image: QImage) -> bytes:
    return image.constBits().tobytes()


def _visible_state_list(qapp, *, rows: int = 400, height: int = 120, theme: str = "dark",
                        scale: float = 1.0, selected=(), hover=None):
    from sli_ui_toolkit.ui.managers.ui_scale import UiScale

    UiScale.get_instance().set_factor(scale)
    manager = ThemeManager.get_instance()
    manager.set_theme(theme, qapp, await_ripples=False)
    manager._flush_pending_theme()  # type: ignore[attr-defined]
    widget = TextListWidget()
    widget.resize(200, height)
    for index in range(rows):
        widget.addItem(f"file-{index:04d}.mkv" + ("-suffix" if index % 3 == 0 else ""))
    widget.show()
    qapp.processEvents()
    widget.setSelectedRows(selected)
    widget._hover_row = hover
    qapp.processEvents()
    return widget


def _render_visible(widget: TextListWidget) -> QImage:
    image = QImage(widget.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    widget.render(image)
    return image


def test_paint_calls_scale_with_visible_rows_not_total_rows(qapp, monkeypatch):
    """At 400 rows a frame elides and paints only the visible slice (~7 rows), not all 400."""
    import sli_ui_toolkit.ui.widgets.composite.text_list_widget as module

    calls = {"elide": 0, "plain": 0, "painter": 0}
    original_elide = module.elide_to_width
    original_plain = module.paint_plain_block

    def count_elide(*args, **kwargs):
        calls["elide"] += 1
        return original_elide(*args, **kwargs)

    def count_plain(*args, **kwargs):
        calls["plain"] += 1
        return original_plain(*args, **kwargs)

    monkeypatch.setattr(module, "elide_to_width", count_elide)
    monkeypatch.setattr(module, "paint_plain_block", count_plain)

    widget = _visible_state_list(qapp, rows=400)
    passes = [0]
    original_paint = widget.paint_rows

    def count_pass(target, clip_rect=None):
        passes[0] += 1
        return original_paint(target, clip_rect)

    monkeypatch.setattr(widget, "paint_rows", count_pass)
    calls["elide"] = calls["plain"] = 0
    passes[0] = 0
    _render_visible(widget)
    visible = widget.visible_row_count()
    assert passes[0] > 0
    assert calls["elide"] <= passes[0] * (visible + 3)
    assert calls["plain"] == calls["elide"]

    indices: list[int] = []
    widget.set_row_painter(
        lambda p, index, rect, metrics, text, selected, hovered: indices.append(index)
    )
    _render_visible(widget)
    assert indices and len(indices) <= passes[0] * (visible + 3)
    assert max(indices) - min(indices) < 400

    widget.hide()
    widget.deleteLater()
    qapp.processEvents()
    from sli_ui_toolkit.ui.managers.ui_scale import UiScale
    UiScale.get_instance().set_factor(1.0)


@pytest.mark.parametrize("theme,scale", [("dark", 1.0), ("light", 1.5)])
@pytest.mark.parametrize("scroll_frac", [0.0, 0.5, 1.0])
def test_visible_slice_paint_matches_full_model_pixels(qapp, monkeypatch, theme, scale, scroll_frac):
    """Top, middle and end scroll offsets paint the same pixels as the unsliced full-model path."""
    widget = _visible_state_list(qapp, rows=400, height=120, theme=theme, scale=scale,
                                 selected=(190, 195, 210, 399), hover=203)
    bar = widget._scroll.verticalScrollBar()
    bar.setValue(int((bar.maximum() - bar.minimum()) * scroll_frac))
    qapp.processEvents()

    sliced = _image_bytes(_render_visible(widget))

    original = widget.paint_rows
    monkeypatch.setattr(widget, "paint_rows", lambda target, clip_rect=None: original(target, None))
    full = _image_bytes(_render_visible(widget))

    assert sliced == full
    widget.hide()
    widget.deleteLater()
    qapp.processEvents()
    from sli_ui_toolkit.ui.managers.ui_scale import UiScale
    UiScale.get_instance().set_factor(1.0)


def test_scrolling_repaints_the_newly_visible_rows(qapp, monkeypatch):
    """A scroll step triggers a paint whose slice is the newly exposed rows, not the whole model."""
    import sli_ui_toolkit.ui.widgets.composite.text_list_widget as module

    widget = _visible_state_list(qapp, rows=400)
    painted: list[tuple[int, int]] = []
    original = widget.paint_rows

    def record(target, clip_rect=None):
        if clip_rect is not None:
            first = max(0, (clip_rect.top() - widget._padding[1]) // widget._row_height - 1)
            last = min(widget.count(), (clip_rect.bottom() - widget._padding[1]) // widget._row_height + 2)
            painted.append((first, last))
        return original(target, clip_rect)

    monkeypatch.setattr(widget, "paint_rows", record)
    widget._scroll.verticalScrollBar().setValue(2200)
    qapp.processEvents()
    assert painted, "scrolling must repaint"
    first, last = painted[-1]
    assert 90 <= first <= 110 and last - first <= widget.visible_row_count() + 4
    assert last < 130, "the far end of the 400-row model is never painted"
    widget.hide()
    widget.deleteLater()
    qapp.processEvents()
