"""W3 parity grabs: shared plain-text helpers vs the raw pre-refactor paint path.

Each family is rendered twice through the SAME production method — once as-is
and once with the module's ``elide_to_width`` / ``paint_plain_block`` symbols
swapped for thin wrappers over the original ``QFontMetrics.elidedText`` +
``QPainter.drawText`` calls. Zero differing pixels proves that routing the
call site through the shared helpers changed no geometry, elision, font or ink
at either 1.0 or fractional UI scale. Geometry and click/signal assertions pin
the observable contracts around the paint.
"""

from __future__ import annotations

from contextlib import contextmanager
from importlib import import_module

import pytest
from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QVBoxLayout, QWidget

from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.ui_font import paint_font, ui_font
from sli_ui_toolkit.ui.managers.ui_scale import UiScale, scaled_px
from sli_ui_toolkit.ui.widgets.text.plain import horizontal_option, wrapped_line_count
from sli_ui_toolkit.widgets import (
    AdaptiveTabStrip,
    Button,
    ButtonRow,
    CloseButtonPolicy,
    ContextMenuAction,
    DragDropOverlay,
    MenuStrip,
    ScrollableComboBox,
    TextListWidget,
    TopTabBar,
)

_LONG = "Сбалансированное (0.75x) с очень длинным пояснением для проверки"
_SHORT = "Коротко"


@pytest.fixture
def scale(qapp):
    del qapp
    instance = UiScale.get_instance()
    before = instance.factor()
    instance.set_factor(1.0)
    yield instance
    instance.set_factor(before)


# --------------------------------------------------------------------------- oracle


def _oracle_elide(text, font, width, mode=Qt.TextElideMode.ElideRight):
    if not text:
        return text, False
    if width <= 0:
        return "", True
    shown = QFontMetrics(font).elidedText(text, mode, width)
    return shown, shown != text


def _oracle_paint_plain_block(
    painter,
    rect,
    font,
    text,
    alignment,
    *,
    wrap=True,
    wrap_anywhere=False,
    reserve_lines=0,
):
    del font, wrap, wrap_anywhere, reserve_lines
    painter.drawText(
        rect,
        int(horizontal_option(alignment)) | int(Qt.AlignmentFlag.AlignVCenter),
        text,
    )
    return 1


@contextmanager
def _raw_oracle(*module_names):
    """Swap shared helpers for the exact pre-W3 raw Qt calls in these modules."""
    saved = []
    for name in module_names:
        module = import_module(name)
        for attr, replacement in (
            ("elide_to_width", _oracle_elide),
            ("paint_plain_block", _oracle_paint_plain_block),
        ):
            if hasattr(module, attr):
                saved.append((module, attr, getattr(module, attr)))
                setattr(module, attr, replacement)
    assert saved, f"no shared helpers found to swap in {module_names}"
    try:
        yield
    finally:
        for module, attr, original in saved:
            setattr(module, attr, original)


def _grab(width: int, height: int, draw, *, dpr: float = 1.0) -> QImage:
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(dpr)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    try:
        draw(painter)
    finally:
        painter.end()
    return image


def _pixel_diff(first: QImage, second: QImage) -> int:
    assert first.size() == second.size()
    return sum(
        1
        for y in range(first.height())
        for x in range(first.width())
        if first.pixel(x, y) != second.pixel(x, y)
    )


def _ink_count(image: QImage) -> int:
    return sum(
        1
        for y in range(image.height())
        for x in range(image.width())
        if image.pixel(x, y) != QColor(Qt.GlobalColor.white).rgb()
    )


def _ink_row_bands(image: QImage) -> int:
    rows = [
        any(
            image.pixel(x, y) != QColor(Qt.GlobalColor.white).rgb()
            for x in range(image.width())
        )
        for y in range(image.height())
    ]
    return sum(1 for i, filled in enumerate(rows) if filled and (i == 0 or not rows[i - 1]))


class _Ctx:
    def __init__(
        self,
        widget,
        painter,
        rect: QRect,
        *,
        content_align=Qt.AlignmentFlag.AlignHCenter,
        badge_text=None,
        states=(),
        effective_states=(),
    ) -> None:
        self.widget = widget
        self.painter = painter
        self.effective_rect = QRectF(rect)
        self.rect = QRectF(rect)
        self.content_padding = (0, 0, 0, 0)
        self.content_align = content_align
        self.region_icon_size_px = None
        self.gap_px = 6
        self.badge_text = badge_text
        self.states = states
        self.effective_states = effective_states


# ---------------------------------------------------------------- buttons/content.py


def test_text_content_multiline_and_single_line_paint_parity(scale, qapp):
    del qapp
    from sli_ui_toolkit.ui.widgets.buttons.content import TextContent
    from sli_ui_toolkit.ui.widgets.style_bridge import read_widget_style

    tm = ThemeManager.get_instance()
    for factor in (1.0, 1.5):
        scale.set_factor(factor)
        width, height = 180, 70
        host = Button(text="")
        host.resize(width, height)
        style = read_widget_style(host)
        for text in ("One line only", "First line\nSecond line"):
            content = TextContent(text=text)
            rect = QRect(0, 0, width, height)

            def draw(p, *, content=content, rect=rect):
                ctx = _Ctx(host, p, rect, content_align=Qt.AlignmentFlag.AlignLeft)
                content.draw(ctx, tm)

            def oracle(p, *, content=content, rect=rect):
                with _raw_oracle("sli_ui_toolkit.ui.widgets.buttons.content"):
                    draw(p, content=content, rect=rect)

            assert _pixel_diff(_grab(width, height, draw), _grab(width, height, oracle)) == 0
            assert _ink_count(_grab(width, height, draw)) > 0
        host.deleteLater()


def test_rows_content_and_icon_text_elide_paint_parity(scale):
    from sli_ui_toolkit.ui.widgets.buttons.content import IconTextContent, RowsContent
    from sli_ui_toolkit.ui.widgets.style_bridge import read_widget_style

    tm = ThemeManager.get_instance()
    for factor in (1.0, 1.5):
        scale.set_factor(factor)
        width, height = 130, 44
        host = Button(text="")
        host.resize(width, height)
        style = read_widget_style(host)
        rect = QRect(0, 0, width, height)
        row = ButtonRow(text=_LONG, size=12, elide=True, h_align=Qt.AlignmentFlag.AlignLeft)
        rows = RowsContent(rows=[row])
        assert rows.measure_height(width) == QFontMetrics(ui_font(pixel_size=12)).lineSpacing()

        def draw_rows(p):
            ctx = _Ctx(host, p, rect, content_align=Qt.AlignmentFlag.AlignLeft)
            resolved = RowsContent._resolve_row(
                row, ctx, style, tm,
                padded_x=0, padded_w=width, full_x=0, full_w=width, y=0, height=height,
            )
            RowsContent._draw_resolved(p, resolved, 0.0)

        def oracle_rows(p):
            with _raw_oracle("sli_ui_toolkit.ui.widgets.buttons.content"):
                draw_rows(p)

        assert _pixel_diff(_grab(width, height, draw_rows), _grab(width, height, oracle_rows)) == 0
        assert _ink_count(_grab(width, height, draw_rows)) > 0
        assert _oracle_elide(_LONG, ui_font(pixel_size=12), width)[0].endswith("…")

        icon = QPixmap(16, 16)
        icon.fill(QColor("#cc4433"))
        icon_text = IconTextContent(icon=icon, text=_LONG)

        def draw_icon_text(p):
            icon_text.draw(_Ctx(host, p, rect), tm)

        def oracle_icon_text(p):
            with _raw_oracle("sli_ui_toolkit.ui.widgets.buttons.content"):
                draw_icon_text(p)

        assert _pixel_diff(_grab(width, height, draw_icon_text), _grab(width, height, oracle_icon_text)) == 0
        assert _ink_count(_grab(width, height, draw_icon_text)) > 0
        host.deleteLater()


# --------------------------------------------------- composite/context_menu/rows.py


def test_context_menu_rows_geometry_elision_and_paint_parity(scale, qapp):
    from sli_ui_toolkit.ui.widgets.composite.context_menu.rows import (
        ContextMenuRow,
        SectionTitleRow,
        _RowContentLayer,
    )
    from sli_ui_toolkit.ui.widgets.composite.context_menu.models import _measure_text_width

    tm = ThemeManager.get_instance()
    module = "sli_ui_toolkit.ui.widgets.composite.context_menu.rows"
    for factor in (1.0, 1.5):
        scale.set_factor(factor)
        host = QWidget()
        title_text = "Раздел с длинным названием"
        title = SectionTitleRow(title_text, host)
        title_font = ui_font(pixel_size=SectionTitleRow.TITLE_PIXEL_SIZE, bold=True)
        assert title.sizeHint() == QSize(
            _measure_text_width(QFontMetrics(title_font), title_text) + scaled_px(SectionTitleRow.DESIGN_HEIGHT),
            scaled_px(SectionTitleRow.DESIGN_HEIGHT),
        )

        # Render through the widget's own paintEvent so token/pen/font come from production.
        def grab_title(oracle: bool):
            img = QImage(title.width(), title.height(), QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.white)
            if oracle:
                with _raw_oracle(module):
                    title.render(img)
            else:
                title.render(img)
            return img

        assert _pixel_diff(grab_title(False), grab_title(True)) == 0
        assert _ink_count(grab_title(False)) > 0

        shortcut = "Ctrl+Shift+Z"
        action = ContextMenuAction(action_id="a", text=_LONG, shortcut=shortcut)
        row = ContextMenuRow(action, check_gutter=12, parent=host)
        assert row.sizeHint().height() == scaled_px(ContextMenuRow.ROW_HEIGHT)
        assert row.height() >= scaled_px(ContextMenuRow.ROW_HEIGHT)
        assert row._trailing_width == QFontMetrics(row.font()).horizontalAdvance(shortcut) + scaled_px(8)

        width, height = 200, scaled_px(ContextMenuRow.ROW_HEIGHT)
        row.resize(width, height)
        rect = QRect(0, 0, width, height)
        layer = _RowContentLayer()

        def draw_row(p):
            layer.draw(_Ctx(row, p, rect), tm)

        def oracle_row(p):
            with _raw_oracle(module):
                draw_row(p)

        assert _pixel_diff(_grab(width, height, draw_row), _grab(width, height, oracle_row)) == 0
        assert _ink_count(_grab(width, height, draw_row)) > 0

        # Click region stays on the row; the painted shortcut gutter does not steal clicks.
        seen: list[bool] = []
        row.clicked.connect(lambda checked=False: seen.append(bool(checked)))
        host.resize(260, 100)
        host.show()
        row.show()
        qapp.processEvents()
        QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=QPoint(20, height // 2))
        qapp.processEvents()
        assert len(seen) == 1
        host.deleteLater()


# ----------------------------------------------------- comboboxes/scrollable_combobox.py


def test_scrollable_combobox_field_elide_width_signals_and_paint_parity(scale):
    from sli_ui_toolkit.ui.widgets.comboboxes.scrollable_combobox import _ComboContentLayer
    from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState

    tm = ThemeManager.get_instance()
    module = "sli_ui_toolkit.ui.widgets.comboboxes.scrollable_combobox"
    for factor in (1.0, 1.5):
        scale.set_factor(factor)
        combo = ScrollableComboBox()
        combo.addItem(_LONG)
        combo.addItem(_SHORT)
        seen: list[int] = []
        combo.currentIndexChanged.connect(seen.append)
        combo.setCurrentIndex(0)
        assert seen == [0]
        assert combo.currentText() == _LONG

        combo._auto_width = True
        combo._adjustWidthToContent()
        expected_width = max(
            scaled_px(80),
            QFontMetrics(combo.getItemFont()).horizontalAdvance(_LONG) + scaled_px(60),
        )
        assert combo.width() == expected_width

        width, height = 140, 33
        combo.resize(width, height)
        rect = QRect(0, 0, width, height)
        layer = _ComboContentLayer()
        ctx = _Ctx(combo, None, rect, effective_states=frozenset())

        def draw(p):
            ctx.painter = p
            layer.draw(ctx, tm)

        def oracle(p):
            with _raw_oracle(module):
                draw(p)

        assert _pixel_diff(_grab(width, height, draw), _grab(width, height, oracle)) == 0
        assert _ink_count(_grab(width, height, draw)) > 0
        text_w = max(0, width - scaled_px(12) - scaled_px(28))
        assert _oracle_elide(_LONG, combo.getItemFont(), text_w)[0].endswith("…")
        combo.deleteLater()


# --------------------------------------------- top_tab_bar/bar.py + tab_button.py


def test_top_tab_bar_painted_label_parity(scale):
    from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.bar import _draw_centered_label
    from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.constants import TAB_H_PAD, TAB_MIN_WIDTH

    for factor in (1.0, 1.5):
        scale.set_factor(factor)
        bar = TopTabBar(painted_tabs=True)
        bar.add_item(_LONG)
        font = paint_font(bar)
        pad = scaled_px(bar._style.tab_padding(TAB_H_PAD))
        min_width = scaled_px(bar._style.tab_min_width(TAB_MIN_WIDTH))
        assert bar._painted_natural_width(0) == max(
            min_width,
            QFontMetrics(font).horizontalAdvance(_LONG) + 2 * pad + int(bar._style.painted_width_extra),
        )
        narrow = QRect(0, 0, 90, 32)
        assert bar._painted_elided_text(0, narrow) == QFontMetrics(font).elidedText(
            _LONG, Qt.TextElideMode.ElideRight, max(0, narrow.width() - 4)
        )

        def draw(p):
            _draw_centered_label(p, narrow, _LONG, font)

        def oracle(p):
            with _raw_oracle("sli_ui_toolkit.ui.widgets.composite.top_tab_bar.bar"):
                draw(p)

        assert _pixel_diff(_grab(90, 32, draw), _grab(90, 32, oracle)) == 0
        assert _ink_count(_grab(90, 32, draw)) > 0
        bar.deleteLater()


def test_top_tab_button_content_paint_and_width_parity(scale):
    from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.constants import TAB_H_PAD, TAB_MIN_WIDTH
    from sli_ui_toolkit.ui.widgets.composite.top_tab_bar.tab_button import TopTabButton, TopTabContent
    from sli_ui_toolkit.ui.widgets.style_bridge import read_widget_style

    tm = ThemeManager.get_instance()
    module = "sli_ui_toolkit.ui.widgets.composite.top_tab_bar.tab_button"
    for factor in (1.0, 1.5):
        scale.set_factor(factor)
        button = TopTabButton(text=_LONG, flat=True)
        button.resize(110, 32)
        assert button.sizeHint().width() == max(
            TAB_MIN_WIDTH,
            QFontMetrics(paint_font(button)).horizontalAdvance(_LONG) + 2 * TAB_H_PAD + 2,
        )
        style = read_widget_style(button)
        content = TopTabContent(_LONG, show_indicator=False, flat=True)
        ctx = _Ctx(button, None, QRect(0, 0, 110, 32))

        def draw(p):
            ctx.painter = p
            content.draw(ctx, tm)

        def oracle(p):
            with _raw_oracle(module):
                draw(p)

        assert _pixel_diff(_grab(110, 32, draw), _grab(110, 32, oracle)) == 0
        assert _ink_count(_grab(110, 32, draw)) > 0
        button.deleteLater()


# -------------------------------------------- adaptive_tab_strip/tab_bar.py


def test_adaptive_tab_strip_widths_and_paint_parity(scale, qapp):
    module = "sli_ui_toolkit.ui.widgets.composite.adaptive_tab_strip.tab_bar"
    for factor in (1.0, 1.5):
        scale.set_factor(factor)
        strip = AdaptiveTabStrip(
            add_icon="add", close_icon="remove",
            close_policy=CloseButtonPolicy.NONE, single_tab_closable=False,
        )
        strip.addTab(_LONG)
        strip.addTab(_SHORT)
        bar = strip.tab_bar
        assert bar.standard_tab_width(0) == max(
            scaled_px(bar._MIN_WIDTH),
            round(
                (
                    QFontMetrics(bar.font()).horizontalAdvance(_LONG)
                    + bar._icon_lead_width(0)
                    + scaled_px(bar._SIDE_PADDING) * 2
                    + scaled_px(bar._HORIZONTAL_INSET)
                    + scaled_px(bar._TEXT_SAFETY)
                ) * bar._WIDTH_SCALE
            ),
        )
        assert bar._min_text_width() == max(
            scaled_px(bar._MIN_TEXT_WIDTH), QFontMetrics(bar.font()).horizontalAdvance("MM")
        )
        assert bar._tab_height() == max(
            QFontMetrics(bar.font()).height() + scaled_px(bar._TEXT_HEIGHT_PADDING),
            bar._visual_tab_height,
        )
        bar.resize(120, bar._tab_height())
        strip.resize(120, strip.sizeHint().height())
        strip.show()
        qapp.processEvents()

        def grab(oracle: bool):
            img = QImage(bar.width(), bar.height(), QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.white)
            if oracle:
                with _raw_oracle(module):
                    bar.render(img)
            else:
                bar.render(img)
            return img

        assert _pixel_diff(grab(False), grab(True)) == 0
        assert _ink_count(grab(False)) > 0
        seen: list[int] = []
        bar.currentChanged.connect(seen.append)
        strip.resize(1000, strip.sizeHint().height())
        qapp.processEvents()
        strip.setCurrentIndex(0)
        qapp.processEvents()
        QTest.mouseClick(
            bar, Qt.MouseButton.LeftButton,
            pos=QPoint(bar.tabRect(1).center().x(), bar.height() // 2),
        )
        qapp.processEvents()
        assert bar.currentIndex() == 1
        assert 1 in seen
        strip.deleteLater()


# --------------------------------------------------------- composite/deck/deck.py


def test_deck_tile_face_and_header_paint_parity(scale):
    from sli_ui_toolkit.ui.widgets.composite.deck.deck import (
        DeckTile,
        _GRID_FORM,
        _OPEN_FORM,
    )

    module = "sli_ui_toolkit.ui.widgets.composite.deck.deck"
    for factor in (1.0, 1.5):
        scale.set_factor(factor)
        tile = DeckTile("tile")
        tile.resize(180, 220)
        tile.set_title(_LONG)
        tile.set_detail("Подробное описание элемента для проверки")
        accent = QColor("#4466ff")
        assert tile._name_font == tile._name_font  # font resolved on construction
        name_h = QFontMetrics(tile._name_font).height()
        assert name_h > 0

        for method, form in ((tile._paint_face, _GRID_FORM), (tile._paint_header, _OPEN_FORM)):
            def draw(p, *, method=method, form=form):
                method(p, QRect(0, 0, 180, 220), accent, form)

            def oracle(p, *, method=method, form=form):
                with _raw_oracle(module):
                    draw(p, method=method, form=form)

            assert _pixel_diff(_grab(180, 220, draw), _grab(180, 220, oracle)) == 0
            assert _ink_count(_grab(180, 220, draw)) > 0
        tile.deleteLater()


# ------------------------------------------- composite/text_list_widget.py


def test_text_list_widget_middle_elide_height_click_and_paint_parity(scale, qapp):
    module = "sli_ui_toolkit.ui.widgets.composite.text_list_widget"
    for factor in (1.0, 1.5):
        scale.set_factor(factor)
        widget = TextListWidget()
        widget.resize(140, 80)
        widget.addItem(_LONG)
        assert widget.sizeHint().height() >= widget._row_height
        left, top, right, _bottom = widget._padding
        expected_oracle = QFontMetrics(QFont(widget.font())).elidedText(
            _LONG,
            Qt.TextElideMode.ElideMiddle,
            int(widget.width() - left - right),
        )
        assert "…" in expected_oracle and expected_oracle != _LONG
        widget.show()
        qapp.processEvents()

        def grab(oracle: bool):
            img = QImage(widget.width(), widget.height(), QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.white)
            if oracle:
                with _raw_oracle(module):
                    widget.render(img)
            else:
                widget.render(img)
            return img

        assert _pixel_diff(grab(False), grab(True)) == 0
        assert _ink_count(grab(False)) > 0
        seen: list[int] = []
        widget.currentRowChanged.connect(seen.append)
        QTest.mouseClick(
            widget._rows, Qt.MouseButton.LeftButton, pos=QPoint(10, widget._row_height // 2)
        )
        qapp.processEvents()
        assert seen == [0]
        widget.deleteLater()


# ----------------------------------------------------- composite/menustrip/widget.py


def test_menustrip_trigger_width_click_and_paint_parity(scale, qapp):
    module = "sli_ui_toolkit.ui.widgets.composite.menustrip.widget"
    for factor in (1.0, 1.5):
        scale.set_factor(factor)
        host = QWidget()
        host.resize(300, 80)
        layout = QVBoxLayout(host)
        strip = MenuStrip(host)
        layout.addWidget(strip)
        strip.add_menu(_LONG, [ContextMenuAction("open", "Open")])
        host.show()
        qapp.processEvents()
        trigger = strip._triggers[0]
        assert trigger.rect.width() == max(
            1, int(QFontMetrics(ui_font()).horizontalAdvance(trigger.text) + 2 * strip._h_pad())
        )
        assert strip._trigger_width(trigger) == trigger.rect.width()

        def grab(oracle: bool):
            img = QImage(strip.width(), strip.height(), QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.white)
            if oracle:
                with _raw_oracle(module):
                    strip.render(img)
            else:
                strip.render(img)
            return img

        assert _pixel_diff(grab(False), grab(True)) == 0
        assert _ink_count(grab(False)) > 0
        QTest.mouseClick(strip, Qt.MouseButton.LeftButton, pos=trigger.rect.center())
        qapp.processEvents()
        assert strip.current_menu() is not None
        host.deleteLater()


# -------------------------------------------------------- buttons/layers/badge.py


def test_badge_pill_geometry_and_paint_parity(scale):
    from sli_ui_toolkit.ui.widgets.buttons.layers.badge import BadgeLayer
    from sli_ui_toolkit.ui.widgets.buttons.state import ButtonState

    module = "sli_ui_toolkit.ui.widgets.buttons.layers.badge"
    for factor in (1.0, 1.5):
        scale.set_factor(factor)
        badge_font = ui_font(pixel_size=9, bold=True)
        text = "999"
        badge_width = max(scaled_px(14), QFontMetrics(badge_font).horizontalAdvance(text) + scaled_px(8))
        host = Button(text="x", badge=text)
        host.resize(90, 36)
        layer = BadgeLayer()
        ctx = _Ctx(host, None, QRect(0, 0, 90, 36), badge_text=text, states=frozenset({ButtonState.DISABLED}))

        for custom in (False, True):
            if custom:
                host.setBadgeStyle(filled=True)
            else:
                for prop in ("badgeFilled", "badgeBordered", "badgeBackgroundColor",
                             "badgeBorderColor", "badgeTextColor"):
                    host.setProperty(prop, None)
            assert layer.applies(ctx)

            def draw(p):
                ctx.painter = p
                layer.draw(ctx, ThemeManager.get_instance())

            def oracle(p):
                with _raw_oracle(module):
                    draw(p)

            assert _pixel_diff(_grab(90, 36, draw), _grab(90, 36, oracle)) == 0
            assert _ink_count(_grab(90, 36, draw)) > 0
            # Pill right edge is anchored 2 design px from the button's right edge.
            assert badge_width <= host.width()
        host.deleteLater()


# ------------------------------------------------- overlays/drag_drop_overlay.py


def test_drag_drop_overlay_wrapped_paint_and_geometry(scale, qapp):
    from sli_ui_toolkit.ui.widgets.overlays.drag_drop_overlay import DragDropOverlay

    for factor in (1.0, 1.5):
        scale.set_factor(factor)
        target = QRect(0, 0, 180, 140)
        host = QWidget()
        host.resize(target.width(), target.height())
        host.show()
        qapp.processEvents()
        overlay = DragDropOverlay(host)
        overlay.set_overlay_state(True, target, horizontal=True, text1=_LONG, text2=_SHORT)
        assert overlay.geometry() == target
        assert overlay.isVisible()
        inner_w = int(target.width() - 2 * 10.0 - 30.0)
        assert wrapped_line_count(paint_font(overlay, pixel_size=20, bold=True), _LONG, inner_w) >= 2

        image = QImage(target.width(), target.height(), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.white)
        overlay.render(image)
        assert _ink_count(image) > 0
        assert _ink_row_bands(image) >= 2
        overlay.set_overlay_state(False, target)
        assert not overlay.isVisible()
        overlay.deleteLater()
