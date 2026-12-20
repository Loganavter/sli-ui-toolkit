"""CalendarWidget regressions: hover, validation, localization and paint."""

from __future__ import annotations

import json

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QWidget

from sli_ui_toolkit import TranslationManager, emit_language_changed
from sli_ui_toolkit.i18n import configure_i18n
from sli_ui_toolkit.ui.managers.ui_scale import UiScale
from sli_ui_toolkit.ui.widgets.buttons import Button
from sli_ui_toolkit.ui.widgets.composite.calendar_widget.models import (
    CalendarDayInfo,
    CalendarMonthInfo,
    CalendarYearInfo,
    build_default_view_model,
    localized_month_name,
)
from sli_ui_toolkit.widgets import CalendarWidget


def _render(widget: QWidget) -> QImage:
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    widget.render(image)
    return image


def _day_cell(widget: CalendarWidget, date: QDate):
    return next(
        cell for cell in widget._layout().cells
        if cell.kind == "day" and cell.date == date and cell.info is not None
    )


def _near(image: QImage, cell, dpr: float = 1.0) -> QColor:
    x = cell.rect.left() + max(2, cell.rect.width() // 8)
    y = cell.rect.top() + max(2, cell.rect.height() // 8)
    return image.pixelColor(round(x * dpr), round(y * dpr))


def _close(color: QColor, hex_color: str, tolerance: int = 20) -> bool:
    target = QColor(hex_color)
    return all(
        abs(getattr(color, chan)() - getattr(target, chan)()) <= tolerance
        for chan in ("red", "green", "blue")
    )


def _hover(widget: CalendarWidget, cell) -> QImage:
    widget._hover_cell = (cell.kind, cell.index)
    widget.update()
    return _render(widget)


def test_hover_is_visible_on_plain_and_plated_days(qapp):
    cal = CalendarWidget()
    cal.resize(420, 320)
    cal.set_colors(
        bg_color="#101010", hover_color="#ff0000", data_bg="#00ffff",
        accent_color="#0000ff", weekend_bg="#00ff00",
    )
    vm = build_default_view_model(2026, 1, 15)
    plain = next(
        day for day in vm.days
        if day.is_in_current_month and day.date == QDate(2026, 1, 10)
    )
    plated = next(
        day for day in vm.days
        if day.is_in_current_month and day.date == QDate(2026, 1, 20)
    )
    plated.message_count = "3"
    cal.update_view(vm)

    plain_cell = _day_cell(cal, plain.date)
    plated_cell = _day_cell(cal, plated.date)
    base = _render(cal)
    assert not _close(_near(base, plain_cell), "#ff0000")
    assert _close(_near(base, plated_cell), "#00ffff")

    plain_hover = _near(_hover(cal, plain_cell), plain_cell)
    assert not _close(plain_hover, "#101010"), "a plain day must show its hover wash"
    plated_hover = _near(_hover(cal, plated_cell), plated_cell)
    assert not _close(plated_hover, "#00ffff"), "a plated day must still react to hover"
    assert not _close(plated_hover, "#ff0000"), "hover must blend, not replace, the data plate"

    # A disabled day never takes the hover wash.
    vm.days[0].is_disabled = True
    cal.update_view(vm)
    disabled_cell = next(
        c for c in cal._layout().cells
        if c.kind == "day" and c.info is not None and c.info.is_disabled
    )
    cal._hover_cell = None
    before = _near(_render(cal), disabled_cell)
    assert _close(_near(_hover(cal, disabled_cell), disabled_cell), before)


def test_view_modes_and_unknown_mode_degrades_to_days(qapp):
    cal = CalendarWidget()
    cal.resize(420, 320)
    base = build_default_view_model(2026, 5, 1)

    cal.update_view(base)
    assert cal._view_mode == "days"
    assert len(cal._layout().cells) == 42

    months = build_default_view_model(2026, 5, 1)
    months.view_mode = "months"
    months.months = [CalendarMonthInfo(2026, m, f"M{m}") for m in range(1, 13)]
    cal.update_view(months)
    assert cal._view_mode == "months"
    assert len(cal._layout().cells) == 12

    years = build_default_view_model(2026, 5, 1)
    years.view_mode = "years"
    years.years = [CalendarYearInfo(2020 + i, str(2020 + i)) for i in range(12)]
    cal.update_view(years)
    assert cal._view_mode == "years"
    assert len(cal._layout().cells) == 12

    unknown = build_default_view_model(2026, 5, 1)
    unknown.view_mode = "fortnights"
    cal.update_view(unknown)
    assert cal._view_mode == "days"
    assert len(cal._layout().cells) == 42


def test_invalid_view_model_input_does_not_crash(qapp):
    cal = CalendarWidget()
    cal.resize(420, 320)

    # Invalid current day (31st of February) falls back to the 1st.
    feb = build_default_view_model(2026, 2, 1)
    feb.current_day = 31
    cal.update_view(feb)
    assert cal._focused_date == QDate(2026, 2, 1)
    assert cal._layout().cells[0] is not None

    # Sparse/short day lists and invalid dates leave empty cells inert.
    sparse = build_default_view_model(2026, 3, 15)
    sparse.days = [CalendarDayInfo(QDate())] + sparse.days[:5]
    cal.update_view(sparse)
    empty = cal._layout().cells[-1]
    assert empty.date is None and empty.info is None
    assert cal._hit_test(empty.rect.center()).date is None
    invalid_cell = next(
        c for c in cal._layout().cells
        if c.kind == "day" and c.info is sparse.days[0]
    )
    assert invalid_cell.date is None
    assert cal._cell_of_date(QDate()) is None

    # Focus outside the newly bound month moves back onto a live cell.
    cal.update_view(build_default_view_model(2026, 4, 10))
    cal._focused_date = QDate(2025, 12, 31)
    cal.update_view(build_default_view_model(2026, 4, 10))
    assert cal._focused_date == QDate(2026, 4, 10)


def test_month_names_are_localized_like_weekdays(qapp, tmp_path):
    mgr = TranslationManager()
    saved = (
        mgr._custom_translator, mgr._language_provider, mgr._current_lang,
        mgr._i18n_root, mgr._cache, mgr._translations,
    )
    root = tmp_path / "app"
    (root / "en").mkdir(parents=True)
    (root / "en" / "common.json").write_text(
        json.dumps({"common": {"calendar": {"month": {"january": "January"}}}}),
        encoding="utf-8",
    )
    (root / "ru").mkdir(parents=True)
    (root / "ru" / "common.json").write_text(
        json.dumps({"common": {"calendar": {"month": {"january": "Январь"}}}}),
        encoding="utf-8",
    )
    try:
        configure_i18n(i18n_root=root)
        emit_language_changed("ru")
        assert localized_month_name(1) == "Январь"
        assert localized_month_name(13) == ""
        vm = build_default_view_model(2026, 1, 15)
        assert vm.navigation_title == "Январь 2026"

        cal = CalendarWidget()
        cal.update_view(vm)
        image = _render(cal)
        assert image.width() > 0
    finally:
        (
            mgr._custom_translator, mgr._language_provider, mgr._current_lang,
            mgr._i18n_root, mgr._cache, mgr._translations,
        ) = saved
        emit_language_changed(saved[2])


def test_context_menu_and_activation_gate_disabled_cells(qtbot):
    cal = CalendarWidget()
    cal.resize(460, 380)
    qtbot.addWidget(cal)
    cal.show()
    qtbot.waitExposed(cal)

    vm = build_default_view_model(2026, 3, 8)
    target = next(day for day in vm.days if day.date == QDate(2026, 3, 10))
    target.is_available = True
    target.is_disabled = True
    cal.update_view(vm)
    selected: list[QDate] = []
    menus: list[QDate] = []
    cal.date_clicked.connect(selected.append)
    cal.date_context_menu.connect(menus.append)
    cell = _day_cell(cal, QDate(2026, 3, 10))
    qtbot.mouseClick(cal, Qt.MouseButton.LeftButton, pos=cell.rect.center())
    qtbot.mouseClick(cal, Qt.MouseButton.RightButton, pos=cell.rect.center())
    assert selected == [] and menus == []

    months = build_default_view_model(2026, 3, 8)
    months.view_mode = "months"
    months.months = [CalendarMonthInfo(2026, 5, "May", is_available=True, is_disabled=True)]
    cal.update_view(months)
    month_events: list[tuple[int, int]] = []
    cal.month_selected.connect(lambda y, m: month_events.append((y, m)))
    cal.month_context_menu.connect(lambda y, m: month_events.append((y, m)))
    mcell = cal._layout().cells[4]
    qtbot.mouseClick(cal, Qt.MouseButton.LeftButton, pos=mcell.rect.center())
    qtbot.mouseClick(cal, Qt.MouseButton.RightButton, pos=mcell.rect.center())
    assert month_events == []


def test_wheel_and_title_navigation(qapp):
    cal = CalendarWidget()
    cal.resize(420, 320)
    cal.update_view(build_default_view_model(2026, 1, 15))
    events: list[str] = []
    cal.navigate_previous.connect(lambda: events.append("prev"))
    cal.navigate_next.connect(lambda: events.append("next"))
    cal.title_clicked.connect(lambda: events.append("title"))

    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent

    class _Wheel(QWheelEvent):
        def __init__(self, delta: int):
            super().__init__(
                QPointF(10, 10), QPointF(10, 10), QPoint(0, 0),
                QPoint(0, delta), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.NoScrollPhase, False,
            )

    cal.wheelEvent(_Wheel(120))
    cal.wheelEvent(_Wheel(-120))
    layout = cal._layout()
    from PySide6.QtTest import QTest

    QTest.mouseClick(cal, Qt.MouseButton.LeftButton, pos=layout.title.center())
    assert events == ["prev", "next", "title"]


def test_accessibility_and_no_child_widgets(qapp):
    cal = CalendarWidget()
    cal.update_view(build_default_view_model(2026, 1, 15))
    assert cal.findChildren(QWidget) == []
    assert cal.findChildren(Button) == []
    assert cal.accessibleName() == "Calendar"
    desc = cal.accessibleDescription()
    assert "Focused day: January 15, 2026" in desc
    assert "Arrows move by day" in desc
    assert cal.focusPolicy() == Qt.FocusPolicy.StrongFocus

    cal.set_weekday_labels(["A", "B", "C", "D", "E", "F", "G"])
    assert cal._weekday_names == ["A", "B", "C", "D", "E", "F", "G"]


def test_scale_and_dpr_paint(qapp):
    cal = CalendarWidget()
    cal.resize(380, 300)
    cal.set_colors(bg_color="#101010", accent_color="#0000ff")
    cal.update_view(build_default_view_model(2026, 1, 15))
    scale = UiScale.get_instance()
    original = scale.factor()
    try:
        base = bytes(_render(cal).constBits())
        scale.set_factor(1.5)
        qapp.processEvents()
        assert bytes(_render(cal).constBits()) != base

        for dpr in (1.0, 2.0):
            image = QImage(
                round(cal.width() * dpr), round(cal.height() * dpr),
                QImage.Format.Format_ARGB32,
            )
            image.setDevicePixelRatio(dpr)
            image.fill(0)
            cal.render(image)
            assert _close(image.pixelColor(1, image.height() - 2), "#101010")
    finally:
        scale.set_factor(original)
        qapp.processEvents()
