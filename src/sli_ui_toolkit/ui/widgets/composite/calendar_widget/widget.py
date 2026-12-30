from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QDate, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QWheelEvent
from PySide6.QtWidgets import QApplication, QWidget

from sli_ui_toolkit.i18n import tr
from sli_ui_toolkit.managers import ui_font
from sli_ui_toolkit.theme import ThemeManager
from sli_ui_toolkit.ui.managers.navigation_manager import resolve_keyboard_focus
from sli_ui_toolkit.ui.managers.ui_metrics import (
    AXIS_FONT,
    AXIS_SCALE,
    connect_ui_metrics,
)
from sli_ui_toolkit.ui.managers.ui_scale import scaled_px
from sli_ui_toolkit.ui.widgets.atomic.focus_ring import paint_focus_ring_rect
from sli_ui_toolkit.ui.widgets.composite.calendar_widget.models import (
    CalendarViewModel,
)
from sli_ui_toolkit.ui.widgets.helpers.accessibility import (
    install_roving_accessible_description,
    update_roving_accessible_description,
)
from sli_ui_toolkit.ui.widgets.helpers.token_overrides import (
    TokenOverrideMixin,
    resolve_optional_token,
)
from sli_ui_toolkit.ui.widgets.text.plain import paint_plain_block


_THEME_KEYS = {
    "accent": "accent",
    # The palette ships no `calendar.*` family for the plate, the ink or the hover step, so those read neutral
    # tokens: the calendar surface (`surface.background`), the ink (`Text`, the Qt role the borrowed `dialog.text`
    # carried), and the cell hover default (`surface.list`, the neutral list plate). `calendar.background.data`
    # stays the family's own key: no neutral carries the mid-grey chip a data day wears.
    "hover": "surface.list",
    "text": "Text",
    "bg": "surface.background",
}


def _theme_color(theme_manager: ThemeManager, key: str, fallback: str, widget=None) -> str:
    try:
        colour = resolve_optional_token(widget, key) if widget is not None else theme_manager.try_get_color(key)
        if colour is not None and colour.isValid():
            return colour.name()
    except Exception:
        pass
    return fallback


def _mix_colors(first: QColor, second: QColor, first_weight: float) -> QColor:
    first_weight = max(0.0, min(1.0, first_weight))
    second_weight = 1.0 - first_weight
    return QColor(
        int(first.red() * first_weight + second.red() * second_weight),
        int(first.green() * first_weight + second.green() * second_weight),
        int(first.blue() * first_weight + second.blue() * second_weight),
    )


def _contrast_color(color: QColor) -> QColor:
    luminance = (
        0.299 * color.red()
        + 0.587 * color.green()
        + 0.114 * color.blue()
    )
    return QColor("#111111") if luminance > 150 else QColor("#F5F5F5")


def _has_positive_messages(value: object) -> bool:
    """A zero message count is not a data chip (old ``int(message_count) > 0`` rule)."""
    if value is None:
        return False
    text = str(value).strip()
    if not text:
        return False
    try:
        return int(text) > 0
    except (TypeError, ValueError):
        return True


@dataclass
class _Cell:
    """One hit-testable region of the painted calendar.

    ``kind`` is ``day``/``month``/``year`` for grid cells and
    ``prev``/``next``/``title`` for the header. A grid cell carries its *own*
    datum (``info``/``date``/``year``/``month``): hit-testing never samples a
    neighbouring index, so a sparse/absent day stays empty instead of
    reporting a neighbour's date.
    """

    kind: str
    index: int
    rect: QRect
    date: QDate | None = None
    info: object | None = None
    year: int | None = None
    month: int | None = None


@dataclass
class _Layout:
    prev: QRect
    title: QRect
    next: QRect
    weekdays: list[QRect]
    cells: list[_Cell]


def _event_pos(event) -> QPoint:
    position = getattr(event, "position", None)
    if position is not None:
        return position().toPoint()
    return event.pos()  # pragma: no cover - older Qt fallback


class CalendarWidget(QWidget, TokenOverrideMixin):
    """Generic three-level calendar (days / months / years), painted in one surface.

    Feed data via ``update_view(CalendarViewModel)``. Every cell is a hit
    region on this widget, not a child button, so a month of 42 days costs one
    QWidget instead of 42+ children. Connect to the signals for navigation and
    selection; the public API is unchanged from the child-widget era.
    """

    date_clicked = Signal(QDate)
    date_context_menu = Signal(QDate)
    month_selected = Signal(int, int)
    month_context_menu = Signal(int, int)
    year_selected = Signal(int)
    year_context_menu = Signal(int)

    navigate_previous = Signal()
    navigate_next = Signal()
    title_clicked = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        weekday_labels: list[str] | None = None,
        accent_color: str | None = None,
        hover_color: str | None = None,
        text_color: str | None = None,
        bg_color: str | None = None,
        data_bg: str | None = None,
        weekend_bg: str | None = None,
        disabled_bg: str | None = None,
    ):
        super().__init__(parent)
        self._current_year = QDate.currentDate().year()

        self._theme_manager = ThemeManager.get_instance()

        self._color_overrides: dict[str, str] = {}
        for name, value in (
            ("accent", accent_color),
            ("hover", hover_color),
            ("text", text_color),
            ("bg", bg_color),
            ("data_bg", data_bg),
            ("weekend_bg", weekend_bg),
            ("disabled_bg", disabled_bg),
        ):
            if value is not None:
                self._color_overrides[name] = value

        self._resolve_palette()

        self._weekday_names = weekday_labels or [
            tr("common.calendar.weekday.mon", default="Mon"),
            tr("common.calendar.weekday.tue", default="Tue"),
            tr("common.calendar.weekday.wed", default="Wed"),
            tr("common.calendar.weekday.thu", default="Thu"),
            tr("common.calendar.weekday.fri", default="Fri"),
            tr("common.calendar.weekday.sat", default="Sat"),
            tr("common.calendar.weekday.sun", default="Sun"),
        ]

        self._last_vm: CalendarViewModel | None = None
        #: Normalized view mode. An unknown ``view_mode`` in a host model
        #: degrades to the day grid instead of falling through to the year
        #: branch of every painter and key handler.
        self._view_mode = "days"
        #: Date the keyboard walked into while the host was still showing the
        #: old month. Consumed by ``update_view`` after the new grid is bound,
        #: so focus follows the view switch instead of being lost with the
        #: hidden cell (Qt's own QCalendarWidget behaviour).
        self._pending_focus_date: QDate | None = None
        self._focused_date: QDate | None = None
        self._focused_month_index: int = 0
        self._focused_year_index: int = 0
        self._hover_cell: tuple[str, int] | None = None
        self._press_cell: tuple[str, int] | None = None
        self._keyboard_focus: bool = False
        self._can_go_previous: bool = True
        self._can_go_next: bool = True

        self.setAccessibleName("Calendar")
        install_roving_accessible_description(
            self,
            "Arrows move by day, Page Up and Page Down by month, Home and End "
            "by week edge. Enter or Space selects the focused day.",
        )
        self._update_accessible_description()
        # The surface itself is the single keyboard target; a painted cell is
        # never a child QWidget focus stop. Mouse clicks still move the roving
        # cell, but only keyboard-granted focus paints the ring.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_MacShowFocusRect, False)
        self.setMouseTracking(True)

        self._theme_manager.theme_changed.connect(self._on_theme_changed)
        connect_ui_metrics(
            self,
            self._on_ui_metrics_changed,
            axes=frozenset({AXIS_FONT, AXIS_SCALE}),
        )

    def _resolve_palette(self) -> None:
        """Pull theme defaults; user overrides win."""
        tm = self._theme_manager
        bg = QColor(_theme_color(tm, _THEME_KEYS["bg"], "#191919", widget=self))
        text = QColor(_theme_color(tm, _THEME_KEYS["text"], "#F2F2F2", widget=self))
        accent = QColor(_theme_color(tm, _THEME_KEYS["accent"], "#3A7AFE", widget=self))
        checked = QColor(
            _theme_color(tm, "calendar.background.data", "#C0C0C0", widget=self)
        )
        is_dark = bool(getattr(tm, "is_dark", lambda: False)())

        defaults = {
            "accent": accent.name(),
            "hover": _theme_color(tm, _THEME_KEYS["hover"], "#3A3A3A", widget=self),
            "text": text.name(),
            "bg": bg.name(),
        }
        defaults["weekend_bg"] = _mix_colors(accent, bg, 0.24 if is_dark else 0.18).name()
        defaults["data_bg"] = checked.name()
        defaults["disabled_bg"] = (
            _mix_colors(QColor("#E06C6C"), bg, 0.62).name()
            if is_dark
            else _mix_colors(QColor("#D94F4F"), bg, 0.28).name()
        )

        palette = {**defaults, **self._color_overrides}
        self._accent = palette["accent"]
        # The hover step is the neutral list plate: day and period cells do
        # read it, but as a wash blended over their own semantic plate rather
        # than as an opaque replacement for it.
        self._hover = palette["hover"]
        self._text = palette["text"]
        self._bg = palette["bg"]
        self._data_bg = palette["data_bg"]
        self._weekend_bg = palette["weekend_bg"]
        self._disabled_bg = palette["disabled_bg"]
        self._muted_text = self._faded_color(0.68)
        self._data_text = _contrast_color(QColor(self._data_bg)).name()
        self._disabled_text = _contrast_color(QColor(self._disabled_bg)).name()

    def set_colors(
        self,
        *,
        accent_color: str | None = None,
        hover_color: str | None = None,
        text_color: str | None = None,
        bg_color: str | None = None,
        data_bg: str | None = None,
        weekend_bg: str | None = None,
        disabled_bg: str | None = None,
    ) -> None:
        """Override one or more colors; passing None clears the override."""
        for name, value in (
            ("accent", accent_color),
            ("hover", hover_color),
            ("text", text_color),
            ("bg", bg_color),
            ("data_bg", data_bg),
            ("weekend_bg", weekend_bg),
            ("disabled_bg", disabled_bg),
        ):
            if value is None:
                self._color_overrides.pop(name, None)
            else:
                self._color_overrides[name] = value
        self._resolve_palette()
        self.update()

    def _on_theme_changed(self, *args, **kwargs) -> None:
        self._resolve_palette()
        self.update()

    def _on_token_overrides_changed(self) -> None:
        self._resolve_palette()
        self.update()

    def _on_ui_metrics_changed(self, *args: object) -> None:
        # Font/scale are design inputs to every cell rect; a change reflows the
        # whole painted grid through one geometry invalidation.
        self.updateGeometry()
        self.update()

    def _font_unit(self) -> int:
        """Базовая единица — высота строки UI-шрифта.

        `ui_font` applies UiScale once, so every derived cell rect reflows on
        a live scale change instead of pinning geometry to the pre-scale
        widget font.
        """
        return max(12, QFontMetrics(ui_font(pixel_size=12)).height())

    def _spacing_unit(self) -> int:
        """Spacing для layout'ов — ~30% от font_unit."""
        return max(2, self._font_unit() // 3)

    def _nav_button_size(self) -> int:
        """Высота nav/title кнопок (квадратные для nav)."""
        return max(28, int(self._font_unit() * 1.8))

    def _faded_color(self, factor: float = 0.6) -> str:
        bg = QColor(self._bg)
        txt = QColor(self._text)
        r = int(txt.red() * factor + bg.red() * (1 - factor))
        g = int(txt.green() * factor + bg.green() * (1 - factor))
        b = int(txt.blue() * factor + bg.blue() * (1 - factor))
        return QColor(r, g, b).name()

    # -- geometry / hit testing --------------------------------------------

    def _layout(self) -> _Layout:
        """Compute every painted region in logical px from the current view model."""
        m = self._spacing_unit()
        nav = self._nav_button_size()
        w, h = self.width(), self.height()
        prev = QRect(m, 0, nav, nav)
        next_rect = QRect(w - m - nav, 0, nav, nav)
        title = QRect(
            prev.right() + m,
            0,
            max(0, next_rect.left() - prev.right() - 2 * m),
            nav,
        )
        body_top = nav + m
        body = QRect(m, body_top, max(0, w - 2 * m), max(0, h - body_top - m))

        vm = self._last_vm
        mode = self._view_mode
        weekdays: list[QRect] = []
        cells: list[_Cell] = []

        if mode == "days":
            wd_h = max(self._font_unit() + m, int(self._font_unit() * 1.6))
            col_w = body.width() // 7
            for i in range(7):
                weekdays.append(
                    QRect(body.left() + i * col_w, body.top(), col_w, wd_h)
                )
            grid = QRect(
                body.left(),
                body.top() + wd_h + m,
                body.width(),
                max(0, body.height() - wd_h - m),
            )
            col_w = grid.width() // 7
            row_h = grid.height() // 6
            for i in range(42):
                row, col = divmod(i, 7)
                rect = QRect(
                    grid.left() + col * col_w,
                    grid.top() + row * row_h,
                    col_w,
                    row_h,
                )
                day_info = vm.days[i] if vm is not None and i < len(vm.days) else None
                day_date = getattr(day_info, "date", None)
                if day_date is not None and not day_date.isValid():
                    day_date = None
                cells.append(_Cell("day", i, rect, date=day_date, info=day_info))
        elif mode == "months":
            month_infos: dict[int, object] = {}
            if vm is not None:
                for month_info in vm.months:
                    month_number = getattr(month_info, "month", None)
                    if month_number is None:
                        continue
                    try:
                        slot = int(month_number) - 1
                    except (TypeError, ValueError):
                        continue
                    if 0 <= slot < 12:
                        month_infos[slot] = month_info
            col_w = body.width() // 3
            row_h = body.height() // 4
            for i in range(12):
                row, col = divmod(i, 3)
                rect = QRect(
                    body.left() + col * col_w,
                    body.top() + row * row_h,
                    col_w,
                    row_h,
                )
                cells.append(
                    _Cell(
                        "month",
                        i,
                        rect,
                        year=getattr(vm, "current_year", None),
                        month=i + 1,
                        info=month_infos.get(i),
                    )
                )
        else:  # years
            years = list(vm.years) if vm is not None else []
            rows = max(1, (len(years) + 2) // 3)
            col_w = body.width() // 3
            row_h = body.height() // rows
            for i, yi in enumerate(years):
                row, col = divmod(i, 3)
                rect = QRect(
                    body.left() + col * col_w,
                    body.top() + row * row_h,
                    col_w,
                    row_h,
                )
                cells.append(
                    _Cell("year", i, rect, year=getattr(yi, "year", None), info=yi)
                )

        return _Layout(prev, title, next_rect, weekdays, cells)

    def _hit_test(self, pos: QPoint) -> _Cell | None:
        """Map a point to its own cell; empty cells carry no datum."""
        layout = self._layout()
        for cell in (
            _Cell("prev", -1, layout.prev),
            _Cell("next", -1, layout.next),
            _Cell("title", -1, layout.title),
        ):
            if cell.rect.contains(pos):
                return cell
        for cell in layout.cells:
            if cell.rect.contains(pos):
                return cell
        return None

    def _cell_of_date(self, date: QDate) -> _Cell | None:
        if date is None or not date.isValid():
            return None
        for cell in self._layout().cells:
            if (
                cell.kind == "day"
                and cell.date is not None
                and cell.date == date
                and cell.info is not None
            ):
                return cell
        return None

    @staticmethod
    def _cell_interactive(cell: _Cell) -> bool:
        """Disabled, unavailable and padding cells cannot hover or activate."""
        info = cell.info
        if info is None or not bool(getattr(info, "is_available", False)):
            return False
        if bool(getattr(info, "is_disabled", False)):
            return False
        if cell.kind == "day":
            return bool(getattr(info, "is_in_current_month", False)) and cell.date is not None
        return cell.kind in ("month", "year")

    def _hover_plate_color(self, plate: str | None) -> str:
        """Blend the hover step over an existing plate (or the bare surface).

        A day that already wears a data/weekend/selection plate must still show
        a hover response; a plain overlay of opaque `_hover` would replace the
        semantic plate, so the two are mixed at the paint boundary.
        """
        return _mix_colors(QColor(plate or self._bg), QColor(self._hover), 0.42).name()

    # -- painting ----------------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802
        """Paint the whole calendar — surface, header, weekday row and cells —
        in one pass. There are no child widgets to show through the fill."""
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.fillRect(self.rect(), QColor(self._bg))
            layout = self._layout()
            self._paint_header(painter, layout)
            vm = self._last_vm
            mode = self._view_mode
            if mode == "days":
                self._paint_weekdays(painter, layout.weekdays)
            for cell in layout.cells:
                if cell.kind == "day":
                    self._paint_day_cell(painter, cell)
                else:
                    self._paint_period_cell(painter, cell)
            self._paint_focus_ring(painter, layout, mode)
        finally:
            painter.end()

    def _draw_text(
        self,
        painter: QPainter,
        rect: QRect,
        text: str,
        *,
        size: int,
        color: str,
        bold: bool = False,
        strike: bool = False,
        italic: bool = False,
        alignment: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignCenter,
    ) -> None:
        font = ui_font(
            pixel_size=size,
            bold=bold,
            italic=italic,
            strike_out=strike,
        )
        painter.setFont(font)
        painter.setPen(QColor(color))
        paint_plain_block(painter, rect, font, text, alignment, wrap=False)

    def _paint_plate(self, painter: QPainter, rect: QRect, color: str, radius: float) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(rect, radius, radius)

    def _paint_header(self, painter: QPainter, layout: _Layout) -> None:
        nav = self._nav_button_size()
        radius = max(3.0, nav * 0.11)
        for rect, available, glyph in (
            (layout.prev, self._can_go_previous, "‹"),
            (layout.next, self._can_go_next, "›"),
        ):
            self._paint_plate(painter, rect, self._hover, radius)
            ink = self._text if available else self._muted_text
            self._draw_text(
                painter, rect, glyph,
                size=max(14, int(self._font_unit() * 1.4)), color=ink, bold=True,
            )
        title = getattr(self._last_vm, "navigation_title", "") or ""
        h = max(120, self.height())
        title_px = max(11, h // 35)
        self._draw_text(
            painter, layout.title, title,
            size=title_px, color=self._text, bold=True,
        )

    def _paint_weekdays(self, painter: QPainter, weekdays: list[QRect]) -> None:
        for i, rect in enumerate(weekdays):
            if i >= len(self._weekday_names):
                break
            self._draw_text(
                painter, rect, self._weekday_names[i],
                size=max(10, self._font_unit() - 1), color=self._text, bold=True,
            )

    @staticmethod
    def _cell_key(cell: _Cell) -> tuple[str, int]:
        return cell.kind, cell.index

    def _plate_for(self, info: object) -> str | None:
        if bool(getattr(info, "is_disabled", False)):
            return self._disabled_bg
        if bool(getattr(info, "is_selected", False)):
            return self._accent
        if getattr(info, "date", None) is not None and int(getattr(info, "date").dayOfWeek()) >= 6:
            return self._weekend_bg
        if _has_positive_messages(getattr(info, "message_count", "")):
            return self._data_bg
        return None

    def _paint_day_cell(self, painter: QPainter, cell: _Cell) -> None:
        h = max(120, self.height())
        num_px = max(11, h // 28)
        sub_px = max(8, h // 42)
        rect = cell.rect
        info = cell.info
        radius = max(3.0, self._spacing_unit())

        # Padding days from neighbouring months are blank cells: the old
        # child buttons were hidden before weekend/data styling, so they must
        # not paint semantic plates or hover washes here.
        if info is None or not bool(getattr(info, "is_in_current_month", False)):
            return

        plate = self._plate_for(info)
        hovered = self._hover_cell == self._cell_key(cell) and self._cell_interactive(cell)
        if hovered:
            plate = self._hover_plate_color(plate)
        if plate is not None:
            self._paint_plate(painter, rect, plate, radius)

        date = cell.date
        num = str(date.day()) if date is not None else ""
        count = str(getattr(info, "message_count", "") or "")
        is_disabled = bool(getattr(info, "is_disabled", False))
        is_selected = bool(getattr(info, "is_selected", False))
        has_data = _has_positive_messages(count)
        strike = is_disabled

        if is_selected and not is_disabled:
            ink = _contrast_color(QColor(self._accent)).name()
        elif is_disabled:
            ink = self._disabled_text
        elif has_data and bool(getattr(info, "is_available", False)):
            ink = self._data_text
        else:
            ink = self._muted_text

        if bool(getattr(info, "is_available", False)):
            third = rect.height() // 3
            bands = (
                QRect(rect.left(), rect.top(), rect.width(), third),
                QRect(rect.left(), rect.top() + third, rect.width(), third),
                QRect(rect.left(), rect.top() + 2 * third, rect.width(), rect.height() - 2 * third),
            )
            # Ballast above the number matches the count row below it, so the
            # glyph stays vertically centred whether or not a count is shown.
            self._draw_text(painter, bands[0], count, size=sub_px, color="#00000000")
            self._draw_text(
                painter, bands[1], num, size=num_px, color=ink,
                strike=strike, italic=strike,
            )
            self._draw_text(painter, bands[2], count, size=sub_px, color=ink, strike=strike)
        else:
            self._draw_text(
                painter, rect, num, size=num_px, color=ink,
                strike=strike, italic=strike,
            )

    def _paint_period_cell(self, painter: QPainter, cell: _Cell) -> None:
        info = cell.info
        rect = cell.rect
        radius = max(3.0, self._spacing_unit())
        if info is not None and bool(getattr(info, "is_disabled", False)):
            self._paint_plate(painter, rect, self._disabled_bg, radius)
        elif self._hover_cell == self._cell_key(cell) and self._cell_interactive(cell):
            self._paint_plate(painter, rect, self._hover_plate_color(None), radius)

        if info is None:
            return
        h = max(120, self.height())
        title_px = max(11, h // 35)
        sub_px = max(9, h // 45)
        is_disabled = bool(getattr(info, "is_disabled", False))
        title_ink = self._disabled_text if is_disabled else self._text
        sub_ink = self._disabled_text if is_disabled else self._muted_text
        third = rect.height() // 3
        self._draw_text(
            painter,
            QRect(rect.left(), rect.top() + third, rect.width(), third),
            str(getattr(info, "name", "")),
            size=title_px, color=title_ink, bold=True,
            strike=is_disabled, italic=is_disabled,
        )
        self._draw_text(
            painter,
            QRect(rect.left(), rect.top() + 2 * third, rect.width(), rect.height() - 2 * third),
            str(getattr(info, "message_count", "") or ""),
            size=sub_px, color=sub_ink, strike=is_disabled,
        )

    def _paint_focus_ring(self, painter: QPainter, layout: _Layout, mode: str) -> None:
        if not (self._keyboard_focus and self.hasFocus()):
            return
        rect: QRect | None = None
        if mode == "days":
            if self._focused_date is not None:
                cell = self._cell_of_date(self._focused_date)
                if cell is not None:
                    rect = cell.rect
        elif mode == "months":
            for cell in layout.cells:
                if cell.kind == "month" and cell.index == self._focused_month_index:
                    rect = cell.rect
                    break
        else:
            for cell in layout.cells:
                if cell.kind == "year" and cell.index == self._focused_year_index:
                    rect = cell.rect
                    break
        if rect is None:
            return

        # `_spacing_unit` already resolves through UiScale via `ui_font`;
        # multiplying by the factor again wraps a larger arc than the plate.
        paint_focus_ring_rect(
            self,
            painter,
            rect,
            corner_radius=max(3.0, self._spacing_unit()),
        )

    # -- focus / activation -------------------------------------------------

    def focusInEvent(self, event) -> None:  # noqa: N802
        self._keyboard_focus = resolve_keyboard_focus(event.reason())
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        self._keyboard_focus = False
        self.update()
        super().focusOutEvent(event)

    def _update_accessible_description(self) -> None:
        """State the roving focus target in the widget's accessible description."""
        focus_label = ""
        name = ""
        vm = self._last_vm
        if vm is not None:
            if self._view_mode == "days" and self._focused_date is not None:
                focus_label = "Focused day"
                name = self._focused_date.toString("MMMM d, yyyy")
            elif self._view_mode == "months":
                for month_info in vm.months:
                    if int(getattr(month_info, "month", 0) or 0) == self._focused_month_index + 1:
                        focus_label = "Focused month"
                        name = getattr(month_info, "name", "") or str(self._focused_month_index + 1)
                        break
            elif self._view_mode == "years" and 0 <= self._focused_year_index < len(vm.years):
                year_info = vm.years[self._focused_year_index]
                focus_label = "Focused year"
                name = getattr(year_info, "name", "") or str(getattr(year_info, "year", ""))
        update_roving_accessible_description(self, focus_label, name)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        cell = self._hit_test(_event_pos(event))
        key = (
            self._cell_key(cell)
            if cell is not None and cell.kind not in ("prev", "next", "title") and self._cell_interactive(cell)
            else None
        )
        if key != self._hover_cell:
            self._hover_cell = key
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover_cell is not None:
            self._hover_cell = None
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        cell = self._hit_test(_event_pos(event))
        if cell is None:
            super().mousePressEvent(event)
            return
        key = self._cell_key(cell)
        self._press_cell = key
        if event.button() == Qt.MouseButton.RightButton:
            self._emit_context(cell)
            event.accept()
            return
        if cell.kind in ("day", "month", "year"):
            if event.button() == Qt.MouseButton.LeftButton:
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                self._keyboard_focus = False
                self._focus_cell(cell)
            self.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        cell = self._hit_test(_event_pos(event))
        press = self._press_cell
        self._press_cell = None
        if (
            event.button() == Qt.MouseButton.LeftButton
            and cell is not None
            and press == self._cell_key(cell)
        ):
            self._activate(cell)
        event.accept()

    def _focus_cell(self, cell: _Cell) -> None:
        if cell.kind == "day":
            if (
                cell.date is not None
                and cell.info is not None
                and bool(getattr(cell.info, "is_in_current_month", False))
            ):
                self._focused_date = cell.date
        elif cell.kind == "month":
            self._focused_month_index = cell.index
        elif cell.kind == "year":
            self._focused_year_index = cell.index
        self._update_accessible_description()

    def _emit_context(self, cell: _Cell) -> None:
        if cell.kind not in ("prev", "next", "title") and not self._cell_interactive(cell):
            return
        if cell.kind == "day":
            if (
                cell.info is not None
                and bool(getattr(cell.info, "is_in_current_month", False))
                and bool(getattr(cell.info, "is_available", False))
                and cell.date is not None
            ):
                self.date_context_menu.emit(cell.date)
        elif cell.kind == "month":
            if cell.info is not None and bool(getattr(cell.info, "is_available", False)):
                self.month_context_menu.emit(int(cell.year or self._current_year), int(cell.month or 1))
        elif cell.kind == "year":
            if (
                cell.info is not None
                and bool(getattr(cell.info, "is_available", False))
                and cell.year is not None
            ):
                self.year_context_menu.emit(int(cell.year))

    def _activate(self, cell: _Cell) -> None:
        if cell.kind not in ("prev", "next", "title") and not self._cell_interactive(cell):
            return
        if cell.kind == "prev":
            if self._can_go_previous:
                self.navigate_previous.emit()
        elif cell.kind == "next":
            if self._can_go_next:
                self.navigate_next.emit()
        elif cell.kind == "title":
            self.title_clicked.emit()
        elif cell.kind == "day":
            if (
                cell.date is not None
                and cell.info is not None
                and bool(getattr(cell.info, "is_available", False))
                and bool(getattr(cell.info, "is_in_current_month", False))
            ):
                self.date_clicked.emit(cell.date)
        elif cell.kind == "month":
            if cell.info is not None and bool(getattr(cell.info, "is_available", False)):
                self.month_selected.emit(int(cell.year or self._current_year), int(cell.month or 1))
        elif cell.kind == "year":
            if cell.info is not None and bool(getattr(cell.info, "is_available", False)) and cell.year is not None:
                self.year_selected.emit(int(cell.year))

    def _activate_focused(self) -> None:
        mode = self._view_mode
        if mode == "days":
            if self._focused_date is not None:
                cell = self._cell_of_date(self._focused_date)
                if cell is not None:
                    self._activate(cell)
        elif mode == "months":
            for cell in self._layout().cells:
                if cell.kind == "month" and cell.index == self._focused_month_index:
                    self._activate(cell)
                    break
        else:
            for cell in self._layout().cells:
                if cell.kind == "year" and cell.index == self._focused_year_index:
                    self._activate(cell)
                    break

    # -- keyboard navigation ------------------------------------------------

    @staticmethod
    def _month_step(date: QDate, step: int) -> QDate:
        year = date.year()
        month = date.month() + step
        if month < 1:
            year -= 1
            month = 12
        elif month > 12:
            year += 1
            month = 1
        day = min(date.day(), QDate(year, month, 1).daysInMonth())
        return QDate(year, month, day)

    def _step_day_cursor(self, key: int) -> bool:
        base = self._focused_date
        if base is None:
            base = (
                self._last_vm.get_current_date()
                if self._last_vm is not None
                else QDate.currentDate()
            )
        if key == int(Qt.Key.Key_Left):
            target = base.addDays(-1)
        elif key == int(Qt.Key.Key_Right):
            target = base.addDays(1)
        elif key == int(Qt.Key.Key_Up):
            target = base.addDays(-7)
        elif key == int(Qt.Key.Key_Down):
            target = base.addDays(7)
        elif key == int(Qt.Key.Key_Home):
            target = base.addDays(1 - base.dayOfWeek())
        elif key == int(Qt.Key.Key_End):
            target = base.addDays(7 - base.dayOfWeek())
        elif key == int(Qt.Key.Key_PageUp):
            target = self._month_step(base, -1)
        elif key == int(Qt.Key.Key_PageDown):
            target = self._month_step(base, 1)
        else:
            return False

        cell = self._cell_of_date(target)
        if cell is not None and bool(getattr(cell.info, "is_in_current_month", False)):
            self._focused_date = target
            self._pending_focus_date = None
            self._keyboard_focus = True
            self._update_accessible_description()
            self.update()
            return True
        if base.daysTo(target) > 0:
            self.navigate_next.emit()
        else:
            self.navigate_previous.emit()
        self._pending_focus_date = target
        self._keyboard_focus = True
        return True

    def _step_index_cursor(self, key: int, count: int, attr: str) -> bool:
        if count <= 0:
            return False
        current = getattr(self, attr)
        current = max(0, min(count - 1, current))
        if key == int(Qt.Key.Key_Left):
            target = current - 1
        elif key == int(Qt.Key.Key_Right):
            target = current + 1
        elif key == int(Qt.Key.Key_Up):
            target = current - 3
        elif key == int(Qt.Key.Key_Down):
            target = current + 3
        elif key == int(Qt.Key.Key_Home):
            target = 0
        elif key == int(Qt.Key.Key_End):
            target = count - 1
        else:
            return False
        target = max(0, min(count - 1, target))
        setattr(self, attr, target)
        self._keyboard_focus = True
        self._update_accessible_description()
        self.update()
        return True

    def navigation_caret_command(self, key: int) -> bool:
        key_int = int(key)
        if key_int not in (
            int(Qt.Key.Key_Left),
            int(Qt.Key.Key_Right),
            int(Qt.Key.Key_Up),
            int(Qt.Key.Key_Down),
            int(Qt.Key.Key_Home),
            int(Qt.Key.Key_End),
        ):
            return False
        mode = self._view_mode
        if mode == "days":
            return self._step_day_cursor(key_int)
        if mode == "months":
            return self._step_index_cursor(key_int, 12, "_focused_month_index")
        years = len(self._last_vm.years) if self._last_vm else 0
        return self._step_index_cursor(key_int, years, "_focused_year_index")

    def navigation_page_scroll(self, command: str) -> None:
        if command == "page-up":
            key = int(Qt.Key.Key_PageUp)
        elif command == "page-down":
            key = int(Qt.Key.Key_PageDown)
        else:
            return
        mode = self._view_mode
        if mode == "days":
            self._step_day_cursor(key)
        elif mode == "months":
            self._step_index_cursor(key, 12, "_focused_month_index")
        else:
            years = len(self._last_vm.years) if self._last_vm else 0
            self._step_index_cursor(key, years, "_focused_year_index")

    def activate(self) -> None:
        self._activate_focused()

    # -- canonical navigation surface ---------------------------------------

    def _navigation_grid_rows(self) -> list[list[object]]:
        from sli_ui_toolkit.ui.managers.navigation_model import NavigationControl

        if self._view_mode == "days":
            row_count, col_count = 6, 7
        elif self._view_mode == "months":
            row_count, col_count = 4, 3
        else:
            years = len(self._last_vm.years) if self._last_vm else 12
            col_count = 3
            row_count = max(1, (max(1, years) + col_count - 1) // col_count)
        control = NavigationControl(self)
        return [
            [control for _ in range(col_count)] for _ in range(row_count)
        ]

    def _declare_navigation_surface(self) -> None:
        from sli_ui_toolkit.ui.managers.navigation_manager import NavigationManager
        from sli_ui_toolkit.ui.managers.navigation_model import NavigationRegion

        manager = NavigationManager.get_instance()
        manager.declare_surface(
            self,
            [
                NavigationRegion(
                    layout="grid",
                    id="calendar-grid",
                    rows=self._navigation_grid_rows,
                )
            ],
            kind="base",
        )

    def showEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().showEvent(event)
        self._declare_navigation_surface()

    # -- public API ---------------------------------------------------------

    def update_view(self, vm: CalendarViewModel) -> None:
        """Bind a view model, normalizing malformed input instead of crashing.

        Unknown ``view_mode`` degrades to the day grid; an invalid current date
        falls back to the first of the month (then today); day cells with an
        invalid date stay empty; and roving focus that no longer exists in the
        bound view is moved back onto a live cell.
        """
        previous_mode = self._view_mode
        self._view_mode = vm.view_mode if vm.view_mode in ("days", "months", "years") else "days"
        self._last_vm = vm
        self._can_go_previous = bool(vm.can_go_previous)
        self._can_go_next = bool(vm.can_go_next)
        self._current_year = vm.current_year

        current = vm.get_current_date()
        if not current.isValid():
            current = QDate(vm.current_year, vm.current_month, 1)
        if not current.isValid():
            current = QDate.currentDate()

        if self._view_mode == "days":
            if self._focused_date is None or self._cell_of_date(self._focused_date) is None:
                self._focused_date = current
            try:
                self._focused_month_index = max(0, min(11, int(vm.current_month) - 1))
            except (TypeError, ValueError):
                self._focused_month_index = 0
        if self._view_mode == "months" and previous_mode != "months":
            try:
                self._focused_month_index = max(0, min(11, int(vm.current_month) - 1))
            except (TypeError, ValueError):
                self._focused_month_index = 0
        if self._view_mode == "years":
            year_count = len(vm.years)
            self._focused_year_index = (
                max(0, min(year_count - 1, self._focused_year_index)) if year_count else 0
            )

        # A cross-month key press changed the view: move roving focus onto the
        # same date in the new grid, but only if the calendar still owns focus
        # (never steal it from the host on a data-only refresh).
        pending = self._pending_focus_date
        if pending is not None and self._view_mode == "days":
            focused = QApplication.focusWidget()
            if focused is self or self.isAncestorOf(focused):
                if self._cell_of_date(pending) is not None:
                    self._focused_date = pending
                    self._pending_focus_date = None
                else:
                    self._pending_focus_date = None
        self._update_accessible_description()
        self.update()

    def set_weekday_labels(self, names: list[str]) -> None:
        self._weekday_names = names
        self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        if delta > 0:
            self.navigate_previous.emit()
        elif delta < 0:
            self.navigate_next.emit()
        event.accept()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        # Geometry is derived from the current rect at paint time; a resize is
        # one invalidation, with no child relayout and no re-entrancy guard.
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt API
        """A legible day grid (7 columns × 6 rows) at the live UiScale."""
        return QSize(scaled_px(336), scaled_px(288))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt API
        """Keep header and weekday row readable at the smallest usable size."""
        return QSize(scaled_px(224), scaled_px(192))


from sli_ui_toolkit.ui.managers.navigation_model import (  # noqa: E402
    ControlCapability as _ControlCapability,
    declare_control_capabilities as _declare_control_capabilities,
)

_declare_control_capabilities(
    CalendarWidget,
    capabilities={
        _ControlCapability.ACTIVATION,
        _ControlCapability.CARET,
        _ControlCapability.PAGE_SCROLL,
    },
)
