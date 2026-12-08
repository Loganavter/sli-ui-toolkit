"""ConsoleView — painted console surface contract.

Covers the migration-critical behaviors of the QTextEdit replacement:
per-visual-line content identity (no neighbor bleed), word-wrap mapping,
max-line trimming, follow-the-tail auto-scroll vs position-keeping, and
Ctrl+C clipboard copy.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFontMetrics,
    QGuiApplication,
    QMouseEvent,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.ui.widgets.composite.console_view import (
    CONSOLE_CLEAR_ACTION_ID,
    CONSOLE_COPY_ACTION_ID,
    CONSOLE_SELECT_ALL_ACTION_ID,
    ConsoleLine,
    ConsoleView,
)
from sli_ui_toolkit.ui.widgets.composite.context_menu.models import (
    ContextMenuAction,
)
from sli_ui_toolkit.ui.widgets.helpers.context_menu import ContextMenuMixin


def _make_view(qtbot, width: int = 420, height: int = 200, **kwargs) -> ConsoleView:
    view = ConsoleView(**kwargs)
    qtbot.addWidget(view)
    view.resize(width, height)
    view._ensure_layout()
    return view


def _context_menu_event() -> QContextMenuEvent:
    return QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse,
        QPoint(5, 5),
        QPoint(50, 50),
    )


def _open_context_menu(qtbot, view: QWidget):
    """Deliver a real right-click; return the popup the widget opened.

    ``ContextMenu.popup_at`` is non-blocking (only ``exec_at`` runs a nested
    loop), so the test drives the same handler a live right-click does.
    """
    view.resize(420, 200)
    view.show()
    event = _context_menu_event()
    QApplication.sendEvent(view, event)
    assert event.isAccepted()
    menu = view._owned_context_menu
    assert menu is not None, "right-click did not build a context menu"
    return menu


def _spec(menu, action_id: str):
    for row in menu._rows:
        if row._spec.action_id == action_id:
            return row._spec
    raise AssertionError(f"no row for action {action_id!r}")


def test_visual_lines_map_to_own_source(qtbot):
    view = _make_view(qtbot)
    view.append("alpha", color=QColor("#ff0000"))
    view.append("beta", color=QColor("#00ff00"), bold=True)
    view.append("gamma")

    visual = view.visual_lines()
    assert [v.text for v in visual] == ["alpha", "beta", "gamma"]
    assert [v.source_index for v in visual] == [0, 1, 2]
    for v in visual:
        source = view.lines()[v.source_index]
        assert source.color is not None or v.source_index == 2
        assert v.text == source.text
        assert (v.start, v.end) == (0, len(source.text))


def test_word_wrap_preserves_source_and_width(qtbot):
    view = _make_view(qtbot, width=160, height=120)
    long_text = "the quick brown fox jumps over the lazy dog again and again"
    view.append(long_text, color=QColor("#123456"))

    visual = view.visual_lines()
    assert len(visual) > 1, "long line should wrap"
    assert all(v.source_index == 0 for v in visual)
    # Contiguous spans reconstruct the source exactly (no dropped spaces).
    assert "".join(v.text for v in visual) == long_text
    # Every wrapped row fits the content width.
    fm = QFontMetrics(view._font)
    width = view._content_width()
    for v in visual:
        assert fm.horizontalAdvance(v.text) <= width


def test_line_index_at_resolves_each_row(qtbot):
    view = _make_view(qtbot, width=420, height=240)
    for i in range(5):
        view.append(f"line-{i}")
    for row in range(5):
        y = view._pad + row * view._row_height + view._row_height // 2
        assert view.line_index_at(y) == row


def test_trimming_keeps_newest(qtbot):
    view = _make_view(qtbot, max_lines=3)
    for i in range(6):
        view.append(f"line-{i}")
    assert [line.text for line in view.lines()] == ["line-3", "line-4", "line-5"]
    assert view.text() == "line-3\nline-4\nline-5"


def test_append_at_bottom_follows_tail(qtbot):
    view = _make_view(qtbot, width=300, height=100)
    for i in range(60):
        view.append(f"line-{i}")
    view.scroll_to_bottom()
    assert view.is_at_bottom()
    bottom = view.scroll_value()

    view.append("tail")
    assert view.is_at_bottom()
    assert view.scroll_value() >= bottom
    assert view.lines()[-1].text == "tail"


def test_append_while_scrolled_up_keeps_position(qtbot):
    view = _make_view(qtbot, width=300, height=100)
    for i in range(60):
        view.append(f"line-{i}")
    view.scroll_to_bottom()
    view.set_scroll_value(0)
    assert not view.is_at_bottom()

    view.append("while-scrolled-up")
    assert view.scroll_value() == 0
    assert view.line_index_at(view._pad + view._row_height // 2) == 0


def test_ctrl_c_copies_selection_and_ends_the_gesture(qtbot):
    view = _make_view(qtbot)
    view.append("hello")
    view.append("world")
    view.select_all()
    assert view.selected_text() == "hello\nworld"
    assert view.copy() is True
    assert QGuiApplication.clipboard().text() == "hello\nworld"
    # Copy ends the selection gesture (the ``Text.copy_selection`` rule), so no
    # wash lingers over the log after the clipboard write.
    assert view.selected_text() == ""

    view.select_all()
    QGuiApplication.clipboard().clear()
    view.setFocus()
    QTest.keyClick(view, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert QGuiApplication.clipboard().text() == "hello\nworld"
    assert view.selected_text() == ""


def test_copy_without_a_selection_returns_false_and_leaves_the_clipboard(qtbot):
    view = _make_view(qtbot)
    view.append("hello")
    QGuiApplication.clipboard().setText("<stale clipboard>")

    assert view.copy() is False
    assert QGuiApplication.clipboard().text() == "<stale clipboard>"


def test_selected_speaks_the_shared_surface_protocol(qtbot):
    view = _make_view(qtbot)
    view.append("hello")
    view.append("world")
    assert view.selected() == ""
    assert view.selected(as_source=True) == ""

    view.select_all()
    assert view.selected() == "hello\nworld"
    # A console log has no source form: its lines ARE the plain text, so both
    # spellings agree (never a silent empty answer).
    assert view.selected(as_source=True) == view.selected_text()


def test_ctrl_a_selects_all_and_clear_resets(qtbot):
    view = _make_view(qtbot)
    view.append("a")
    view.append("b")
    QTest.keyClick(view, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert view.selected_text() == "a\nb"
    view.clear()
    assert view.lines() == ()
    assert view.selected_text() == ""
    assert view.text() == ""


def test_set_lines_preserves_scroll_when_not_at_bottom(qtbot):
    view = _make_view(qtbot, width=300, height=100)
    for i in range(60):
        view.append(f"line-{i}")
    view.scroll_to_bottom()
    view.set_scroll_value(0)
    view.set_lines([ConsoleLine(f"new-{i}") for i in range(60)])
    assert [line.text for line in view.lines()][0] == "new-0"
    assert view.scroll_value() == 0


# -- right-click menu -------------------------------------------------------


def test_right_click_opens_themed_menu_with_three_items(qtbot):
    view = _make_view(qtbot)
    view.append("hello")
    menu = _open_context_menu(qtbot, view)
    try:
        assert menu.isVisible()
        assert menu.is_popup_surface()
        assert [row._spec.text for row in menu._rows] == [
            "Copy",
            "Select all",
            "Clear",
        ]
        assert [row._spec.action_id for row in menu._rows] == [
            CONSOLE_COPY_ACTION_ID,
            CONSOLE_SELECT_ALL_ACTION_ID,
            CONSOLE_CLEAR_ACTION_ID,
        ]
    finally:
        menu.hide()


def test_menu_copy_is_disabled_without_a_selection(qtbot):
    view = _make_view(qtbot)
    view.append("hello")
    menu = _open_context_menu(qtbot, view)
    try:
        assert _spec(menu, CONSOLE_COPY_ACTION_ID).enabled is False
    finally:
        menu.hide()

    view.select_all()
    menu = _open_context_menu(qtbot, view)
    try:
        assert _spec(menu, CONSOLE_COPY_ACTION_ID).enabled is True
    finally:
        menu.hide()


def test_menu_copy_action_writes_the_selection_to_the_clipboard(qtbot):
    view = _make_view(qtbot)
    view.append("hello")
    view.append("world")
    view.select_all()
    menu = _open_context_menu(qtbot, view)
    row = menu.row_for_action(CONSOLE_COPY_ACTION_ID)
    assert row is not None
    QGuiApplication.clipboard().setText("<stale clipboard>")

    menu._on_row_clicked(row, row._spec)

    assert QGuiApplication.clipboard().text() == "hello\nworld"
    # Copy ends the selection gesture - the console no longer keeps a stale wash.
    assert view.selected_text() == ""


def test_menu_copy_routes_through_the_console_copy_api(qtbot, monkeypatch):
    """The Copy row is a caller of ``ConsoleView.copy``, not a second clipboard
    writer: a recorder that skips the clipboard must leave the clipboard alone."""
    view = _make_view(qtbot)
    view.append("hello")
    view.select_all()
    calls: list[int] = []
    monkeypatch.setattr(view, "copy", lambda: (calls.append(1), True)[1])
    menu = _open_context_menu(qtbot, view)
    try:
        row = menu.row_for_action(CONSOLE_COPY_ACTION_ID)
        assert row is not None
        QGuiApplication.clipboard().setText("<stale clipboard>")

        menu._on_row_clicked(row, row._spec)
    finally:
        menu.hide()

    assert calls == [1]
    assert QGuiApplication.clipboard().text() == "<stale clipboard>"


def test_menu_select_all_action_selects_every_line(qtbot):
    view = _make_view(qtbot)
    view.append("a")
    view.append("b")
    menu = _open_context_menu(qtbot, view)
    row = menu.row_for_action(CONSOLE_SELECT_ALL_ACTION_ID)
    assert row is not None

    menu._on_row_clicked(row, row._spec)

    assert view.selected_text() == "a\nb"


def test_menu_clear_action_empties_the_lines(qtbot):
    view = _make_view(qtbot)
    view.append("a")
    view.append("b")
    menu = _open_context_menu(qtbot, view)
    row = menu.row_for_action(CONSOLE_CLEAR_ACTION_ID)
    assert row is not None

    menu._on_row_clicked(row, row._spec)

    assert view.lines() == ()
    assert view.text() == ""


def test_right_click_does_not_select_anything(qtbot):
    """A right press points the menu, it never starts a selection gesture."""
    view = _make_view(qtbot)
    view.append("hello")
    view.append("world")
    menu = _open_context_menu(qtbot, view)
    try:
        assert view.selected_text() == ""
        assert _spec(menu, CONSOLE_COPY_ACTION_ID).enabled is False
    finally:
        menu.hide()


def test_right_click_keeps_an_existing_selection(qtbot):
    """The menu reads the LIVE selection: a right press must not collapse it."""
    view = _make_view(qtbot)
    view.append("hello")
    view.append("world")
    view.select_all()
    menu = _open_context_menu(qtbot, view)
    try:
        assert view.selected_text() == "hello\nworld"
        assert _spec(menu, CONSOLE_COPY_ACTION_ID).enabled is True
    finally:
        menu.hide()


def test_right_press_keeps_the_selection_and_starts_nothing(qtbot):
    """A right press points the menu; it must not start or collapse a selection."""
    view = _make_view(qtbot)
    view.append("hello")
    view.append("world")
    assert view.selected_text() == ""

    press = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(10.0, 10.0),
        Qt.MouseButton.RightButton,
        Qt.MouseButton.RightButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(view, press)
    assert view.selected_text() == ""

    view.select_all()
    QApplication.sendEvent(view, press)
    assert view.selected_text() == "hello\nworld"


def test_menu_builder_failure_is_fail_open(qtbot, monkeypatch):
    view = _make_view(qtbot)
    view.append("hello")
    view.show()

    def _boom():
        raise RuntimeError("boom")

    monkeypatch.setattr(view, "build_context_menu", _boom)
    event = _context_menu_event()

    QApplication.sendEvent(view, event)  # must not raise

    assert getattr(view, "_owned_context_menu", None) is None


# -- shared opt-in plumbing (ConsoleView is the first consumer) -------------


class _DemoMenuWidget(ContextMenuMixin, QWidget):
    """Minimal non-console consumer: proves the mixin is genuinely shared."""

    def __init__(self) -> None:
        super().__init__()
        self.triggered: list[str] = []
        self.entries = (
            ContextMenuAction("demo.action", "Demo action", data="payload"),
        )

    def build_context_menu(self):
        return self.entries, lambda action_id, _data: self.triggered.append(
            action_id
        )


def test_mixin_gives_any_widget_the_same_menu_without_new_plumbing(qtbot):
    widget = _DemoMenuWidget()
    qtbot.addWidget(widget)
    menu = _open_context_menu(qtbot, widget)
    try:
        assert menu.isVisible()
        assert [row._spec.text for row in menu._rows] == ["Demo action"]
    finally:
        menu.hide()

    menu = _open_context_menu(qtbot, widget)
    row = menu.row_for_action("demo.action")
    assert row is not None
    menu._on_row_clicked(row, row._spec)
    assert widget.triggered == ["demo.action"]


def test_mixin_falls_through_when_the_widget_offers_no_entries(qtbot):
    class _EmptyMenuWidget(ContextMenuMixin, QWidget):
        def build_context_menu(self):
            return (), lambda _action_id, _data: None

    widget = _EmptyMenuWidget()
    qtbot.addWidget(widget)
    widget.resize(120, 40)
    widget.show()
    event = _context_menu_event()
    QApplication.sendEvent(widget, event)

    assert getattr(widget, "_owned_context_menu", None) is None
    assert not event.isAccepted()

# -- the layout cost of a warm pass, and the granularity of a live drag ------------------------------------------
# Both are properties of the pass and of the gesture, not of a timing: a counter and a selection string, so a red run
# says what broke. Measured 2026-12-08 (projects/sli-ui-toolkit/docs/dev/CONSOLE_APPEND_LAYOUT_CLIFF_2026-12-08.md):
# above the 4096-row cache every append re-shaped the whole log (3.4 s at 50k), and a double-click drag extended by
# characters.


def _row_point(view, line_index: int, char_index: int):
    """A widget point inside `char_index` of a source line. Row table entries are
    `(top, height, start, end, layout)` where start/end are offsets into the JOINED text."""
    from PySide6.QtCore import QPointF

    absolute = view._line_offsets[line_index] + char_index
    for top, height, start, end, layout in view._rows:
        if start <= absolute < max(end, start + 1):
            first = layout.lineAt(0)
            # PySide6 returns `(x, cursorPos)` from `cursorToX`, not a bare float. A cursor x sits on a
            # character BOUNDARY, so aim a pixel inside the glyph - otherwise `_point_at` answers the character
            # before the one asked for (and on a space, the word range is empty).
            # The body starts at the console's padding, and a cursor x sits on a character BOUNDARY: aim one
            # pixel inside the glyph, in WIDGET coordinates (`hit_test_text_offset` takes the fragment's origin
            # off the point).
            x = float(first.cursorToX(absolute - start)[0]) + view._pad + 1.0
            return QPointF(x, float(top) + float(first.ascent()) / 2.0)
    raise AssertionError(f"line {line_index} char {char_index} (absolute {absolute}) is not laid out")


def test_a_warm_pass_above_the_row_cache_cap_shapes_no_line_again(qtbot, monkeypatch):
    """A pass with the SAME lines must not re-shape them, however long the log is.

    Breaks it: the pre-fix `_ensure_layout`, whose only owner of prepared layouts was a dict it cleared WHOLE past
    `_ROW_CACHE_LIMIT`, so every pass above 4 096 rows re-shaped the entire log (277 ms at 4 097 rows, 3.4 s at 50k).
    """
    from sli_ui_toolkit.ui.widgets.composite import console_view as module

    calls = {"n": 0}
    real = module.build_text_layout

    def counting(*args, **kwargs):
        calls["n"] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(module, "build_text_layout", counting)

    view = _make_view(qtbot, width=420, height=400)
    view.set_lines([ConsoleLine(f"line {i}: a log row long enough to be worth shaping") for i in range(5_000)])
    view._ensure_layout()
    view.grab()                       # the paint path lays out what it can see
    calls["n"] = 0

    view._mark_dirty()                # the same lines, the layout asked for again (a show, a same-size resize)
    view._ensure_layout()

    assert calls["n"] == 0, f"a warm pass re-shaped {calls['n']} lines across 5 000 rows"


def test_appending_one_line_shapes_at_most_that_line(qtbot, monkeypatch):
    """`append()` must cost the new line, not a pass over the log (it was 0.65 s at 10 000 rows)."""
    from sli_ui_toolkit.ui.widgets.composite import console_view as module

    calls = {"n": 0}
    real = module.build_text_layout

    def counting(*args, **kwargs):
        calls["n"] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(module, "build_text_layout", counting)

    view = _make_view(qtbot, width=420, height=400)
    view.set_lines([ConsoleLine(f"row {i}: shaped once, then appended to") for i in range(10_000)])
    view._ensure_layout()
    calls["n"] = 0

    view.append("the newest line")

    assert calls["n"] <= 1, f"one append re-shaped {calls['n']} lines of a 10 000-row log"


def test_a_double_click_drag_extends_by_whole_words(qtbot):
    """After a double-click the drag grows WORD by WORD; a plain drag still selects characters.

    Breaks it: the move handler that replaced a word press with a bare character point - measured `beta ga` for a drag
    from `beta` onto `gamma`.
    """
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    view = _make_view(qtbot, width=600, height=120)
    text = "alpha beta gamma delta epsilon"
    view.append(text)
    view._ensure_layout()
    view.show()

    def drag_to(point) -> None:
        event = QMouseEvent(QMouseEvent.Type.MouseMove, QPointF(point),
                            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
                            Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(view, event)

    beta = text.index("beta")
    gamma = text.index("gamma")

    # A real double click is a press and THEN a double-click event; the toolkit's chain counts the pair to a word.
    point = _row_point(view, 0, beta).toPoint()
    qtbot.mousePress(view, Qt.MouseButton.LeftButton, pos=point)
    qtbot.mouseDClick(view, Qt.MouseButton.LeftButton, pos=point)
    assert view.selected_text() == "beta", f"the double click did not select the word: {view.selected_text()!r}"

    drag_to(_row_point(view, 0, gamma + 2))
    assert view.selected_text() == "beta gamma", (
        f"a double-click drag selected by characters: {view.selected_text()!r}")

    # a plain drag still selects characters: same row, a fresh chain
    view._selection.click_count = 0
    view._selection._last_time = 0.0
    view._clear_selection()
    qtbot.mousePress(view, Qt.MouseButton.LeftButton, pos=_row_point(view, 0, beta).toPoint())
    drag_to(_row_point(view, 0, beta + 3))
    selected = view.selected_text()
    assert selected and selected != "beta" and len(selected) < len("beta"), (
        f"a plain drag must select characters, not whole words: {selected!r}")
