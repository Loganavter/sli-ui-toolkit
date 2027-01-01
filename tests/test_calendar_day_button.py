from __future__ import annotations

import pytest
from PySide6.QtCore import QDate, QPoint, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit.ui.managers.ui_scale import UiScale
from sli_ui_toolkit.ui.widgets.buttons import Button
from sli_ui_toolkit.ui.widgets.composite.calendar_widget.day_button import CalendarDayButton
from sli_ui_toolkit.ui.widgets.composite.calendar_widget.models import (
    CalendarMonthInfo,
    CalendarYearInfo,
    build_default_view_model,
)
from sli_ui_toolkit.ui.widgets.composite.calendar_widget.widget import CalendarWidget
from sli_ui_toolkit.ui.widgets.text.text import Text


def test_calendar_day_button_takes_keyboard_focus(qapp):
    button = CalendarDayButton()

    assert button.focusPolicy() == Qt.FocusPolicy.StrongFocus


def test_calendar_day_button_starts_ripple_on_press(qtbot):
    button = CalendarDayButton()
    button.setFixedSize(48, 48)
    qtbot.addWidget(button)
    button.show()
    qtbot.waitExposed(button)

    qtbot.mousePress(button, Qt.MouseButton.LeftButton, pos=QPoint(24, 24))

    assert button._ripple.is_active()


def test_calendar_day_button_selection_wins_over_data_background(qapp):
    button = CalendarDayButton()
    data_color = QColor("#808080")

    button.set_data(True, data_color)
    assert button.getBackgroundColor() == data_color
    assert button._override_bg_color is None

    button.setChecked(True, emit=False)
    assert button.getBackgroundColor() is None
    assert button._override_bg_color is not None
    assert button.is_bg_locked() is True


# -- the painted CalendarWidget surface -------------------------------------


def _day_cell(widget: CalendarWidget, date: QDate):
    return next(
        cell
        for cell in widget._layout().cells
        if cell.kind == "day" and cell.date == date
    )


def _render(widget: QWidget) -> QImage:
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    widget.render(image)
    return image


def _pixels(image: QImage) -> list[int]:
    """A coarse pixel signature — QImage equality includes header bytes, so
    compare sampled pixels instead of raw ``constBits()``."""
    return [
        image.pixel(x, y)
        for y in range(0, image.height(), 7)
        for x in range(0, image.width(), 7)
    ]


def _near_pixel(image: QImage, cell, dpr: float) -> QColor:
    # A few design px inside the cell's top-left plate, clear of the centred
    # number glyph; the painter scales commands by the image's DPR for us.
    x = cell.rect.left() + max(2, cell.rect.width() // 8)
    y = cell.rect.top() + max(2, cell.rect.height() // 8)
    return image.pixelColor(round(x * dpr), round(y * dpr))


def _close(color: QColor, hex_color: str, tolerance: int = 24) -> bool:
    target = QColor(hex_color)
    return (
        abs(color.red() - target.red()) <= tolerance
        and abs(color.green() - target.green()) <= tolerance
        and abs(color.blue() - target.blue()) <= tolerance
    )


def test_calendar_builds_no_per_cell_child_widgets(qapp):
    """A freshly built calendar owns one surface, not ~70 child controls."""
    cal = CalendarWidget()
    vm = build_default_view_model(2026, 1, 15)
    cal.update_view(vm)

    assert cal.findChildren(QWidget) == []
    assert cal.findChildren(Button) == []
    assert cal.findChildren(CalendarDayButton) == []
    assert cal.findChildren(Text) == []
    assert len(cal._layout().cells) == 42
    assert len(cal._layout().weekdays) == 7

    vm.view_mode = "months"
    vm.months = [CalendarMonthInfo(2026, m, f"M{m}") for m in range(1, 13)]
    cal.update_view(vm)
    assert cal.findChildren(QWidget) == []

    vm.view_mode = "years"
    vm.years = [CalendarYearInfo(2026 + i, str(2026 + i)) for i in range(12)]
    cal.update_view(vm)
    assert cal.findChildren(QWidget) == []


def test_hit_test_uses_each_cells_own_date(qapp):
    """Two distinct months, and a sparse month, never reuse a neighbour."""
    cal = CalendarWidget()
    cal.resize(460, 380)
    for year, month in ((2026, 1), (2026, 2)):
        cal.update_view(build_default_view_model(year, month, 15))
        cells = [
            c for c in cal._layout().cells
            if c.info is not None and c.info.is_in_current_month
        ]
        first, second = cells[0], cells[1]
        assert first.date != second.date
        assert cal._hit_test(first.rect.center()).date == first.date
        assert cal._hit_test(second.rect.center()).date == second.date

        sparse = build_default_view_model(year, month, 15)
        sparse.days = sparse.days[:5]  # only five cells bound
        cal.update_view(sparse)
        empty = cal._layout().cells[-1]
        assert empty.date is None and empty.info is None
        hit = cal._hit_test(empty.rect.center())
        assert hit is not None and hit.date is None and hit.info is None


def test_signals_come_from_the_hit_cell(qtbot):
    cal = CalendarWidget()
    cal.resize(460, 380)
    qtbot.addWidget(cal)
    cal.show()
    qtbot.waitExposed(cal)

    selected: list[QDate] = []
    date_menus: list[QDate] = []
    cal.date_clicked.connect(selected.append)
    cal.date_context_menu.connect(date_menus.append)
    cal.update_view(build_default_view_model(2026, 3, 8))
    target = QDate(2026, 3, 8)
    cell = _day_cell(cal, target)
    qtbot.mouseClick(cal, Qt.MouseButton.LeftButton, pos=cell.rect.center())
    assert selected == [target]
    qtbot.mouseClick(cal, Qt.MouseButton.RightButton, pos=cell.rect.center())
    assert date_menus == [target]

    vm = build_default_view_model(2026, 3, 8)
    vm.view_mode = "months"
    vm.months = [
        CalendarMonthInfo(2026, m, f"M{m}", is_available=True)
        for m in range(1, 13)
    ]
    cal.update_view(vm)
    months: list[tuple[int, int]] = []
    month_menus: list[tuple[int, int]] = []
    cal.month_selected.connect(lambda y, m: months.append((y, m)))
    cal.month_context_menu.connect(lambda y, m: month_menus.append((y, m)))
    m_cell = next(c for c in cal._layout().cells if c.kind == "month" and c.month == 5)
    qtbot.mouseClick(cal, Qt.MouseButton.LeftButton, pos=m_cell.rect.center())
    assert months == [(2026, 5)]
    qtbot.mouseClick(cal, Qt.MouseButton.RightButton, pos=m_cell.rect.center())
    assert month_menus == [(2026, 5)]

    vm.view_mode = "years"
    vm.years = [
        CalendarYearInfo(y, str(y), is_available=True) for y in range(2020, 2032)
    ]
    cal.update_view(vm)
    years: list[int] = []
    year_menus: list[int] = []
    cal.year_selected.connect(years.append)
    cal.year_context_menu.connect(year_menus.append)
    y_cell = next(c for c in cal._layout().cells if c.kind == "year" and c.year == 2026)
    qtbot.mouseClick(cal, Qt.MouseButton.LeftButton, pos=y_cell.rect.center())
    assert years == [2026]
    qtbot.mouseClick(cal, Qt.MouseButton.RightButton, pos=y_cell.rect.center())
    assert year_menus == [2026]

    cal.update_view(build_default_view_model(2026, 3, 8))
    nav: list[str] = []
    titles: list[int] = []
    cal.navigate_previous.connect(lambda: nav.append("prev"))
    cal.navigate_next.connect(lambda: nav.append("next"))
    cal.title_clicked.connect(lambda: titles.append(1))
    layout = cal._layout()
    qtbot.mouseClick(cal, Qt.MouseButton.LeftButton, pos=layout.prev.center())
    qtbot.mouseClick(cal, Qt.MouseButton.LeftButton, pos=layout.next.center())
    qtbot.mouseClick(cal, Qt.MouseButton.LeftButton, pos=layout.title.center())
    assert nav == ["prev", "next"]
    assert titles == [1]


def _declare_calendar_host(cal):
    host = QWidget()
    host.resize(460, 380)
    cal.setParent(host)
    cal.resize(460, 380)
    host.show()
    from sli_ui_toolkit.managers import (
        NavigationManager,
        NavigationRegion,
    )

    NavigationManager.get_instance().declare_surface(
        host,
        [
            NavigationRegion(
                layout="grid",
                id="calendar-grid",
                rows=cal._navigation_grid_rows,
            )
        ],
        kind="base",
    )
    return host


def test_keyboard_roving_focus_on_the_painted_surface(qtbot):
    cal = CalendarWidget()
    host = _declare_calendar_host(cal)
    qtbot.addWidget(host)
    qtbot.waitExposed(host)
    cal.update_view(build_default_view_model(2026, 1, 15))
    cal.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.wait(20)

    qtbot.keyClick(cal, Qt.Key.Key_Right)
    assert cal._focused_date == QDate(2026, 1, 16)
    qtbot.keyClick(cal, Qt.Key.Key_Down)
    assert cal._focused_date == QDate(2026, 1, 23)

    selected: list[QDate] = []
    cal.date_clicked.connect(selected.append)
    qtbot.keyClick(cal, Qt.Key.Key_Return)
    assert selected == [QDate(2026, 1, 23)]


def test_paint_follows_theme_and_scale(qapp):
    cal = CalendarWidget()
    cal.resize(400, 300)
    cal.update_view(build_default_view_model(2026, 1, 15))

    before = _pixels(_render(cal))
    cal.set_colors(bg_color="#123456")
    qapp.processEvents()
    after = _pixels(_render(cal))
    assert before != after
    assert _render(cal).pixelColor(1, cal.height() - 2).name() == "#123456"

    scale = UiScale.get_instance()
    original = scale.factor()
    try:
        scale.set_factor(1.5)
        qapp.processEvents()
        assert _pixels(_render(cal)) != after
    finally:
        scale.set_factor(original)
        qapp.processEvents()


def test_padding_days_stay_blank_and_zero_count_is_not_a_data_chip(qapp):
    """Padding cells paint no semantic plate; a '0' message count is not a data chip."""
    cal = CalendarWidget()
    cal.resize(420, 320)
    cal.set_colors(bg_color="#101010", weekend_bg="#ff0000", data_bg="#00ff00")
    vm = build_default_view_model(2026, 1, 15)
    padding = [day for day in vm.days if not day.is_in_current_month]
    assert padding
    for day in padding:
        day.message_count = "5"
    marked = next(day for day in vm.days if day.is_in_current_month and day.date == QDate(2026, 1, 20))
    marked.message_count = "0"
    cal.update_view(vm)
    image = _render(cal)

    for day in padding:
        cell = _day_cell(cal, day.date)
        color = _near_pixel(image, cell, 1.0)
        assert not _close(color, "#ff0000"), "a padding weekend cell painted a weekend plate"
        assert not _close(color, "#00ff00"), "a padding data cell painted a data plate"
    zero_cell = _day_cell(cal, marked.date)
    assert not _close(_near_pixel(image, zero_cell, 1.0), "#00ff00"), (
        "message_count='0' must not paint a data plate")


def test_sparse_month_view_places_each_month_in_its_own_slot(qapp):
    cal = CalendarWidget()
    cal.resize(420, 320)
    vm = build_default_view_model(2026, 5, 1)
    vm.view_mode = "months"
    may = CalendarMonthInfo(2026, 5, "May", is_available=True)
    vm.months = [may]
    cal.update_view(vm)

    cells = cal._layout().cells
    assert cells[4].info is may, "May must paint in the May grid slot, not the first list slot"
    assert cells[0].info is None


def test_month_keyboard_focus_survives_a_data_refresh(qapp, qtbot):
    cal = CalendarWidget()
    host = _declare_calendar_host(cal)
    cal.resize(420, 320)
    vm = build_default_view_model(2026, 1, 15)
    vm.view_mode = "months"
    vm.months = [CalendarMonthInfo(2026, m, f"M{m}", is_available=True) for m in range(1, 13)]
    qtbot.addWidget(host)
    qtbot.waitExposed(host)
    cal.update_view(vm)
    cal.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.keyClick(cal, Qt.Key.Key_End)
    assert cal._focused_month_index == 11
    cal.update_view(vm)
    assert cal._focused_month_index == 11, "a data-only view refresh must not reset month keyboard focus"

    cal.update_view(build_default_view_model(2026, 3, 1))
    vm.current_month = 3
    cal.update_view(vm)
    assert cal._focused_month_index == 2, "re-entering months view focuses its current month"


def test_disabled_cells_do_not_emit_context_menus(qtbot):
    cal = CalendarWidget()
    cal.resize(460, 380)
    qtbot.addWidget(cal)
    cal.show()
    qtbot.waitExposed(cal)
    vm = build_default_view_model(2026, 3, 8)
    target = next(day for day in vm.days if day.date == QDate(2026, 3, 10))
    target.is_available = False
    cal.update_view(vm)
    seen: list[QDate] = []
    cal.date_context_menu.connect(seen.append)
    cell = _day_cell(cal, QDate(2026, 3, 10))
    qtbot.mouseClick(cal, Qt.MouseButton.RightButton, pos=cell.rect.center())
    assert seen == []


@pytest.mark.parametrize("dpr", [1.0, 1.5, 2.0])
@pytest.mark.parametrize("month", [1, 2])
def test_data_cell_identity_across_months_and_dpr(qapp, dpr, month):
    """The data chip is painted on its own date's cell at every DPR, and a
    neighbouring date stays empty (no index sampling / neighbour reuse)."""
    cal = CalendarWidget()
    cal.resize(320, 300)
    cal.set_colors(bg_color="#101010", data_bg="#00ff00")
    vm = build_default_view_model(2026, month, 15)
    # Day 15 is the model's selected day (accent plate); use an unselected
    # day so the data chip, not the selection, owns the sampled pixel.
    marked_date = QDate(2026, month, 20)
    neighbour_date = QDate(2026, month, 21)
    idx = next(
        i for i, day in enumerate(vm.days)
        if day.is_in_current_month and day.date == marked_date
    )
    vm.days[idx].message_count = "3"
    cal.update_view(vm)

    image = QImage(
        round(cal.width() * dpr),
        round(cal.height() * dpr),
        QImage.Format.Format_ARGB32,
    )
    image.setDevicePixelRatio(dpr)
    image.fill(0)
    cal.render(image)

    marked = _day_cell(cal, marked_date)
    neighbour = _day_cell(cal, neighbour_date)
    assert _close(_near_pixel(image, marked, dpr), "#00ff00")
    assert not _close(_near_pixel(image, neighbour, dpr), "#00ff00")
