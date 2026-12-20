from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QDate

from sli_ui_toolkit.i18n import tr


@dataclass
class CalendarDayInfo:
    date: QDate
    message_count: str = ""
    is_available: bool = False
    is_disabled: bool = False
    is_selected: bool = False
    is_in_current_month: bool = True


@dataclass
class CalendarMonthInfo:
    year: int
    month: int
    name: str
    message_count: str = ""
    is_available: bool = False
    is_disabled: bool = False


@dataclass
class CalendarYearInfo:
    year: int
    name: str
    message_count: str = ""
    is_available: bool = False
    is_disabled: bool = False


@dataclass
class CalendarViewModel:
    current_year: int
    current_month: int
    current_day: int = 1

    view_mode: str = "days"

    days: list[CalendarDayInfo] = field(default_factory=list)
    months: list[CalendarMonthInfo] = field(default_factory=list)
    years: list[CalendarYearInfo] = field(default_factory=list)

    can_go_previous: bool = True
    can_go_next: bool = True
    navigation_title: str = ""

    def get_current_date(self) -> QDate:
        return QDate(self.current_year, self.current_month, self.current_day)


_MONTH_KEYS = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)
_MONTH_DEFAULTS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)


def localized_month_name(month: int) -> str:
    """Month name for *month* (1-12) from ``common.calendar.month.*``.

    The weekday labels already resolve from ``common.calendar.weekday.*``;
    month names use the matching family so a host catalog localizes the whole
    calendar consistently. An out-of-range number returns an empty string.
    """
    if not 1 <= month <= 12:
        return ""
    index = month - 1
    return tr(f"common.calendar.month.{_MONTH_KEYS[index]}", default=_MONTH_DEFAULTS[index])


def build_default_view_model(year: int, month: int, day: int = 1) -> "CalendarViewModel":
    """Zero-config view-model that fills 6×7 days for the given month.

    All days in the current month are available; padding days from neighbouring
    months are present but flagged ``is_in_current_month=False`` so the widget
    hides them. The navigation title uses the localized month name.
    """
    first = QDate(year, month, 1)
    # QDate.dayOfWeek: Monday=1 … Sunday=7 → leading blanks before day 1.
    leading_blanks = first.dayOfWeek() - 1
    grid_start = first.addDays(-leading_blanks)

    days: list[CalendarDayInfo] = []
    for i in range(42):
        d = grid_start.addDays(i)
        in_month = (d.month() == month and d.year() == year)
        days.append(
            CalendarDayInfo(
                date=d,
                message_count="",
                is_available=in_month,
                is_disabled=False,
                is_selected=(in_month and d.day() == day),
                is_in_current_month=in_month,
            )
        )

    title = f"{localized_month_name(month)} {year}"
    return CalendarViewModel(
        current_year=year,
        current_month=month,
        current_day=day,
        view_mode="days",
        days=days,
        navigation_title=title,
    )
