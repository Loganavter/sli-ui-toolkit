"""Shift+click selection contract across every painted text surface.

One browser/editor rule, pinned once per surface:

* an existing selection keeps its anchor and moves focus to the click;
* a collapsed caret anchors at the pre-click caret;
* repeated Shift+clicks preserve the original anchor and can shrink;
* Shift never arms the multi-click word/line chain;
* an unmodified click still collapses and starts a new anchor.

The surfaces are the plain ``Text``, the rich document canvas, the code
canvas, ``ConsoleView`` and ``CustomLineEdit``. Every gesture is a real
``QMouseEvent`` carrying ``Qt.KeyboardModifier.ShiftModifier``.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QTextLayout, QTextOption
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from sli_ui_toolkit.ui.widgets.atomic.custom_line_edit import CustomLineEdit
from sli_ui_toolkit.ui.widgets.composite.console_view import ConsoleLine, ConsoleView
from sli_ui_toolkit.ui.widgets.text.engine import constants
from sli_ui_toolkit.ui.widgets.text.engine.layout.hit_test import (
    hit_test_link,
    hit_test_text_offset,
)
from sli_ui_toolkit.ui.widgets.text.engine.layout.single_line import single_line
from sli_ui_toolkit.widgets import Text

TEXT = "alpha beta gamma delta"
LEFT = Qt.MouseButton.LeftButton
NO_BUTTON = Qt.MouseButton.NoButton
SHIFT = Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier

# Boundary offsets into TEXT used by the shared matrix. A=2 sits inside
# "alpha", B=9 inside "beta", C=15 inside "gamma", D=20 inside "delta".
A, B, C, D = 2, 9, 15, 20


def _settle() -> None:
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _send(
    target,
    kind: QMouseEvent.Type,
    point: QPointF,
    *,
    modifiers: Qt.KeyboardModifier = NONE,
    button: Qt.MouseButton = LEFT,
    buttons: Qt.MouseButton | None = None,
) -> None:
    if buttons is None:
        buttons = NO_BUTTON if kind == QMouseEvent.Type.MouseButtonRelease else button
    p = QPointF(point)
    event = QMouseEvent(kind, p, target.mapToGlobal(p), button, buttons, modifiers)
    QApplication.sendEvent(target, event)
    _settle()


class _SurfaceAdapter:
    """Uniform single-line surface probe over a surface's real Qt events."""

    model_text: str = TEXT

    def __init__(self, target) -> None:
        self.target = target

    def point(self, index: int) -> QPointF:
        raise NotImplementedError

    def selected(self) -> str:
        raise NotImplementedError

    def anchor_focus(self) -> tuple[int | None, int | None]:
        raise NotImplementedError

    def click(self, index: int, *, shift: bool = False) -> None:
        point = self.point(index)
        modifiers = SHIFT if shift else NONE
        _send(self.target, QMouseEvent.Type.MouseButtonPress, point,
              modifiers=modifiers, buttons=LEFT)
        _send(self.target, QMouseEvent.Type.MouseButtonRelease, point,
              modifiers=modifiers, buttons=NO_BUTTON)

    def drag(self, start_index: int, end_index: int) -> None:
        start = self.point(start_index)
        end = self.point(end_index)
        _send(self.target, QMouseEvent.Type.MouseButtonPress, start, buttons=LEFT)
        _send(self.target, QMouseEvent.Type.MouseMove, end,
              button=NO_BUTTON, buttons=LEFT)
        _send(self.target, QMouseEvent.Type.MouseButtonRelease, end,
              buttons=NO_BUTTON)

    def double_click(self, index: int) -> None:
        point = self.point(index)
        _send(self.target, QMouseEvent.Type.MouseButtonPress, point, buttons=LEFT)
        _send(self.target, QMouseEvent.Type.MouseButtonDblClick, point, buttons=LEFT)
        _send(self.target, QMouseEvent.Type.MouseButtonRelease, point,
              buttons=NO_BUTTON)


class _PlainAdapter(_SurfaceAdapter):
    def __init__(self, qapp) -> None:
        self.widget = Text(TEXT, selectable=True)
        self.widget.resize(640, 40)
        self.widget.show()
        _settle()
        super().__init__(self.widget)

    def point(self, index: int) -> QPointF:
        rect = self.widget.contentsRect()
        y = float(rect.center().y())
        matches = [
            x for x in range(self.widget.width())
            if self.widget._hit(QPointF(x, y)) == index
        ]
        assert matches, f"plain Text has no point for offset {index}"
        return QPointF(matches[len(matches) // 2], y)

    def selected(self) -> str:
        return self.widget.selectedText()

    def anchor_focus(self) -> tuple[int | None, int | None]:
        return self.widget._sel_anchor, self.widget._sel_cursor


class _CodeAdapter(_SurfaceAdapter):
    def __init__(self, qapp) -> None:
        self.widget = Text(TEXT, mode="code", editable=True)
        self.widget.resize(640, 80)
        self.widget.show()
        _settle()
        self.engine = self.widget._engine
        assert self.engine._editing
        super().__init__(self.engine)

    def point(self, index: int) -> QPointF:
        geo = single_line(self.engine._lines[0], self.engine._font)
        assert geo is not None
        x_cursor = geo.cursorToX(index)
        if isinstance(x_cursor, tuple):
            x_cursor = x_cursor[0]
        x = int(round(self.engine._text_x() + float(x_cursor)))
        y = constants.PAD + self.engine._line_height // 2
        for dx in (0, -1, 1, -2, 2):
            if self.engine._pos_from_point(QPoint(x + dx, y)) == (0, index):
                return QPointF(x + dx, y)
        raise AssertionError(f"code canvas has no point for offset {index}")

    def selected(self) -> str:
        return self.engine.selected_plain_text()

    def anchor_focus(self) -> tuple[int | None, int | None]:
        anchor = self.engine._selection.anchor
        focus = self.engine._selection.focus
        return (
            None if anchor is None else anchor[1],
            None if focus is None else focus[1],
        )


class _RichAdapter(_SurfaceAdapter):
    def __init__(self, qapp) -> None:
        self.widget = Text(TEXT, mode="rich")
        self.widget.resize(640, 200)
        self.widget.show()
        _settle()
        self.engine = self.widget._engine
        assert self.engine._document_index.text == TEXT
        super().__init__(self.engine)

    def point(self, index: int) -> QPointF:
        layout = self.engine._document_layout
        inset = self.engine._doc_inset
        for frag in layout.text_fragments:
            if not (frag.global_start <= index <= frag.global_end):
                continue
            local = index - frag.global_start
            for li in range(frag.layout.lineCount()):
                line = frag.layout.lineAt(li)
                start = int(line.textStart())
                length = int(line.textLength())
                if not (start <= local <= start + length):
                    continue
                x_cursor = line.cursorToX(local)
                if isinstance(x_cursor, tuple):
                    x_cursor = x_cursor[0]
                x = int(round(frag.rect.x() + float(x_cursor))) + inset[0]
                y = int(frag.rect.y() + line.y() + line.height() / 2) + inset[1]
                for dx in (0, -1, 1, -2, 2, -3, 3):
                    p = QPoint(x + dx, y)
                    if hit_test_text_offset(
                        layout, self.engine._doc_layout_pos(p)
                    ) == index:
                        return QPointF(p)
        raise AssertionError(f"rich document has no point for offset {index}")

    def selected(self) -> str:
        return self.engine.selected_plain_text()

    def anchor_focus(self) -> tuple[int | None, int | None]:
        sel = self.engine._doc_selection
        return sel.anchor, sel.focus


class _ConsoleAdapter(_SurfaceAdapter):
    def __init__(self, qapp) -> None:
        self.view = ConsoleView()
        self.view.set_lines([ConsoleLine(TEXT)])
        self.view.resize(640, 100)
        self.view.show()
        _settle()
        self.view._ensure_layout()
        super().__init__(self.view)

    def point(self, index: int) -> QPointF:
        top, height, _start, _end, layout = self.view._rows[0]
        line = layout.lineAt(0)
        x_cursor = line.cursorToX(index)
        if isinstance(x_cursor, tuple):
            x_cursor = x_cursor[0]
        x = float(self.view._pad) + float(x_cursor)
        y = float(top) + float(line.y()) + float(line.height()) / 2.0 - float(
            self.view._vbar.value()
        )
        for dx in (0, -1, 1, -2, 2, -3, 3):
            if self.view._point_at(x + dx, y) == (0, index):
                return QPointF(x + dx, y)
        raise AssertionError(f"console has no point for offset {index}")

    def selected(self) -> str:
        return self.view.selected_text()

    def anchor_focus(self) -> tuple[int | None, int | None]:
        anchor = self.view._sel_anchor
        cursor = self.view._sel_cursor
        return (
            None if anchor is None else anchor[1],
            None if cursor is None else cursor[1],
        )


class _LineEditAdapter(_SurfaceAdapter):
    def __init__(self, qapp) -> None:
        self.field = CustomLineEdit()
        self.field.resize(640, 30)
        self.field.setText(TEXT)
        self.field.show()
        _settle()
        super().__init__(self.field)

    def point(self, index: int) -> QPointF:
        layout = QTextLayout(self.field.text(), self.field.font())
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.NoWrap)
        layout.setTextOption(option)
        layout.beginLayout()
        line = layout.createLine()
        line.setLineWidth(10_000_000)
        layout.endLayout()
        x_cursor = line.cursorToX(index)
        if isinstance(x_cursor, tuple):
            x_cursor = x_cursor[0]
        x = self.field._text_start_x(self.field._content_rect()) + float(x_cursor)
        y = self.field.height() / 2.0
        for dx in (0, -1, 1, -2, 2, -3, 3):
            if self.field._index_at(x + dx) == index:
                return QPointF(x + dx, y)
        raise AssertionError(f"CustomLineEdit has no point for offset {index}")

    def selected(self) -> str:
        return self.field.selectedText()

    def anchor_focus(self) -> tuple[int | None, int | None]:
        anchor = self.field._anchor
        cursor = self.field._cursor
        return (cursor if anchor is None else anchor), cursor


@pytest.fixture(params=["plain", "code", "rich", "console", "line_edit"])
def surface(request, qapp) -> _SurfaceAdapter:
    builders = {
        "plain": _PlainAdapter,
        "code": _CodeAdapter,
        "rich": _RichAdapter,
        "console": _ConsoleAdapter,
        "line_edit": _LineEditAdapter,
    }
    adapter = builders[request.param](qapp)
    yield adapter
    try:
        target = getattr(adapter, "widget", None) or getattr(adapter, "view", None)
        if target is not None:
            target.close()
    except Exception:
        pass


# -- the shared Shift+click contract ---------------------------------------


def test_shift_click_from_a_collapsed_caret_extends(surface):
    surface.click(A)
    assert surface.selected() == ""
    assert surface.anchor_focus() == (A, A)

    surface.click(C, shift=True)
    assert surface.anchor_focus() == (A, C)
    assert surface.selected() == TEXT[A:C]


def test_shift_click_backwards_keeps_the_pre_click_caret_as_anchor(surface):
    surface.click(C)
    surface.click(A, shift=True)
    assert surface.anchor_focus() == (C, A)
    assert surface.selected() == TEXT[A:C]


def test_repeated_shift_clicks_preserve_anchor_and_can_shrink(surface):
    surface.click(A)
    surface.click(C, shift=True)
    assert surface.anchor_focus() == (A, C)
    assert surface.selected() == TEXT[A:C]

    surface.click(B, shift=True)
    assert surface.anchor_focus() == (A, B)
    assert surface.selected() == TEXT[A:B]

    surface.click(D, shift=True)
    assert surface.anchor_focus() == (A, D)
    assert surface.selected() == TEXT[A:D]

    surface.click(A, shift=True)
    assert surface.anchor_focus() == (A, A)
    assert surface.selected() == ""


def test_unmodified_click_collapses_and_starts_a_new_anchor(surface):
    surface.click(A)
    surface.click(C, shift=True)
    assert surface.selected() == TEXT[A:C]

    surface.click(B)
    assert surface.selected() == ""
    assert surface.anchor_focus() == (B, B)

    surface.click(D, shift=True)
    assert surface.anchor_focus() == (B, D)
    assert surface.selected() == TEXT[B:D]


def test_shift_click_extends_an_existing_word_selection(surface):
    surface.double_click(A)
    assert surface.selected() == "alpha"
    assert surface.anchor_focus() == (0, 5)

    surface.click(C, shift=True)
    assert surface.anchor_focus() == (0, C)
    assert surface.selected() == TEXT[:C]


def test_shift_click_extends_an_existing_drag_selection(surface):
    surface.drag(A, B)
    assert surface.anchor_focus() == (A, B)
    assert surface.selected() == TEXT[A:B]

    surface.click(C, shift=True)
    assert surface.anchor_focus() == (A, C)
    assert surface.selected() == TEXT[A:C]


def test_shift_click_never_arms_the_multi_click_chain(surface):
    surface.click(A)
    # A rapid Shift+click at the same spot is not the second click of a
    # double-click word selection...
    surface.click(A, shift=True)
    assert surface.anchor_focus() == (A, A)
    assert surface.selected() == ""

    # ...and an ordinary click right after is still a single click, not the
    # third click of a triple-click line/paragraph selection.
    surface.click(A)
    assert surface.anchor_focus() == (A, A)
    assert surface.selected() == ""

    # Even repeated rapid Shift+clicks stay plain extensions.
    surface.click(A, shift=True)
    surface.click(A, shift=True)
    assert surface.anchor_focus() == (A, A)
    assert surface.selected() == ""


# -- surface-specific branches ---------------------------------------------


def test_rich_shift_click_on_link_extends_and_never_activates(qapp):
    markdown = "Some text before [the link](https://example.com/x) and after it."
    href = "https://example.com/x"
    widget = Text(markdown, mode="rich", open_external_links=False)
    widget.resize(640, 200)
    widget.show()
    _settle()
    engine = widget._engine
    layout = engine._document_layout
    inset = engine._doc_inset
    link_point = None
    for frag in layout.text_fragments:
        for link in frag.links:
            if link.href == href:
                link_point = (
                    frag.rect.topLeft()
                    + link.rect.center()
                    + QPointF(inset[0], inset[1])
                )
                break
        if link_point is not None:
            break
    assert link_point is not None
    link_offset = hit_test_text_offset(
        layout, engine._doc_layout_pos(link_point.toPoint())
    )
    assert link_offset is not None and link_offset > 4

    engine_links: list[str] = []
    widget_links: list[str] = []
    engine.linkActivated.connect(engine_links.append)
    widget.linkActivated.connect(widget_links.append)

    rich = _RichAdapter.__new__(_RichAdapter)
    rich.widget = widget
    rich.engine = engine
    rich.target = engine
    rich.click(2)
    assert engine.selected_plain_text() == ""

    point = QPointF(link_point)
    _send(engine, QMouseEvent.Type.MouseButtonPress, point,
          modifiers=SHIFT, buttons=LEFT)
    _send(engine, QMouseEvent.Type.MouseButtonRelease, point,
          modifiers=SHIFT, buttons=NO_BUTTON)

    assert engine_links == [], "Shift+click on a rich link activated it"
    assert widget_links == [], "Shift+click on a rich link reached the widget signal"
    assert engine._doc_selection.anchor == 2
    assert engine._doc_selection.focus == link_offset
    assert engine.selected_plain_text() == engine._document_index.text[2:link_offset]
    assert engine.selected_plain_text() != ""
    widget.close()


def _declare_canvas_base(host, canvas) -> None:
    from sli_ui_toolkit.managers import (
        NavigationControl,
        NavigationManager,
        NavigationRegion,
    )

    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(canvas)]],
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


def test_code_canvas_shift_arrows_anchor_at_the_pre_move_caret(qapp):
    widget = Text(TEXT, mode="code", editable=True)
    widget.resize(640, 80)
    widget.show()
    _settle()
    canvas = widget._engine
    _declare_canvas_base(widget, canvas)
    adapter = _CodeAdapter.__new__(_CodeAdapter)
    adapter.widget = widget
    adapter.engine = canvas
    adapter.target = canvas
    adapter.click(A)
    # A plain keyboard move clears the selection and leaves a bare caret.
    QTest.keyClick(canvas, Qt.Key.Key_Right)
    assert canvas._selection.anchor is None
    assert canvas._cursor == (0, A + 1)

    QTest.keyClick(canvas, Qt.Key.Key_Right, SHIFT)
    assert canvas._cursor == (0, A + 2)
    assert canvas.selected_plain_text() == TEXT[A + 1 : A + 2]

    # Home/End go through the same extend path and anchor at the pre-move caret.
    QTest.keyClick(canvas, Qt.Key.Key_Left)
    assert canvas._selection.anchor is None
    assert canvas._cursor == (0, A + 1)
    QTest.keyClick(canvas, Qt.Key.Key_End, SHIFT)
    assert canvas._cursor == (0, len(TEXT))
    assert canvas.selected_plain_text() == TEXT[A + 1 :]
    widget.close()


def test_code_canvas_shift_click_from_a_keyboard_caret_anchors_at_the_caret(qapp):
    widget = Text(TEXT, mode="code", editable=True)
    widget.resize(640, 80)
    widget.show()
    _settle()
    canvas = widget._engine
    _declare_canvas_base(widget, canvas)
    adapter = _CodeAdapter.__new__(_CodeAdapter)
    adapter.widget = widget
    adapter.engine = canvas
    adapter.target = canvas
    adapter.click(A)
    QTest.keyClick(canvas, Qt.Key.Key_Right)
    assert canvas._selection.anchor is None
    assert canvas._cursor == (0, A + 1)

    adapter.click(C, shift=True)
    assert canvas._selection.anchor == (0, A + 1)
    assert canvas._selection.focus == (0, C)
    assert canvas.selected_plain_text() == TEXT[A + 1 : C]
    widget.close()


def test_line_edit_keyboard_shift_keeps_the_same_anchor_rule(qapp):
    field = CustomLineEdit()
    field.resize(640, 30)
    field.setText(TEXT)
    field.show()
    _settle()
    from sli_ui_toolkit.managers import (
        NavigationControl,
        NavigationManager,
        NavigationRegion,
    )

    NavigationManager.get_instance().declare_surface(
        field,
        [
            NavigationRegion(
                layout="rows",
                rows=[[NavigationControl(field)]],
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
    adapter = _LineEditAdapter.__new__(_LineEditAdapter)
    adapter.field = field
    adapter.target = field
    adapter.click(A)
    assert field._anchor is None
    assert field._cursor == A

    QTest.keyClick(field, Qt.Key.Key_Right, SHIFT)
    assert field._anchor == A
    assert field._cursor == A + 1
    assert field.selectedText() == TEXT[A : A + 1]

    QTest.keyClick(field, Qt.Key.Key_End, SHIFT)
    assert field._anchor == A
    assert field.selectedText() == TEXT[A:]
    field.close()
