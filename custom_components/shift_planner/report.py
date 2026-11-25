"""Monthly hours report, built from the events really present in the calendar.

The figures are meant to be compared with a payslip: effective worked time,
night, Sunday and public-holiday hours, weekly totals beyond 35 h, absences.
They are indicative: collective agreements may define night work or overtime
differently.
"""

from __future__ import annotations

import calendar as pycal
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from homeassistant.util import dt as dt_util

from .calendar_io import TaggedEvent, async_read_tagged
from .const import DAY_HOLIDAY, DAY_NONE, DAY_WORK, KIND_WORK, PAUSE_DURATION
from .coordinator import ShiftPlannerCoordinator
from .model import ShiftModel

NIGHT_START = time(21, 0)
NIGHT_END = time(6, 0)
WEEKLY_LEGAL_MINUTES = 35 * 60


@dataclass
class DayLine:
    """One day of the report."""

    day: date
    model: str | None = None
    abbr: str | None = None
    day_type: str = DAY_NONE
    holiday: str | None = None
    start: str | None = None
    end: str | None = None
    pause: int = 0
    worked: int = 0
    night: int = 0
    sunday: int = 0
    holiday_worked: int = 0


@dataclass
class WeekLine:
    """Total of an ISO week (complete, even if it overlaps the month)."""

    week: int
    monday: date
    worked: int
    partial: bool

    @property
    def beyond_35h(self) -> int:
        """Minutes beyond 35 h in the week."""
        return max(0, self.worked - WEEKLY_LEGAL_MINUTES)


@dataclass
class MonthReport:
    """Everything shown in the PDF / CSV."""

    title: str
    year: int
    month: int
    days: list[DayLine] = field(default_factory=list)
    weeks: list[WeekLine] = field(default_factory=list)
    absences: dict[str, int] = field(default_factory=dict)

    def total(self, attr: str) -> int:
        """Sum an attribute over the days of the month."""
        return sum(getattr(d, attr) for d in self.days)

    @property
    def days_worked(self) -> int:
        """Number of days with a work shift."""
        return sum(1 for d in self.days if d.day_type == DAY_WORK)

    @property
    def holidays_off(self) -> int:
        """Public holidays not worked."""
        return sum(1 for d in self.days if d.day_type == DAY_HOLIDAY)


def _overlap(a: tuple[datetime, datetime], b: tuple[datetime, datetime]) -> int:
    start, end = max(a[0], b[0]), min(a[1], b[1])
    return max(0, int((end - start).total_seconds() // 60))


def _windows_night(seg: tuple[datetime, datetime]) -> int:
    tz = seg[0].tzinfo
    total = 0
    day = seg[0].date() - timedelta(days=1)
    while day <= seg[1].date():
        window = (
            datetime.combine(day, NIGHT_START, tzinfo=tz),
            datetime.combine(day + timedelta(days=1), NIGHT_END, tzinfo=tz),
        )
        total += _overlap(seg, window)
        day += timedelta(days=1)
    return total


def _windows_days(seg: tuple[datetime, datetime], wanted) -> int:
    tz = seg[0].tzinfo
    total = 0
    day = seg[0].date()
    while day <= seg[1].date():
        if wanted(day):
            window = (
                datetime.combine(day, time.min, tzinfo=tz),
                datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz),
            )
            total += _overlap(seg, window)
        day += timedelta(days=1)
    return total


def _prorate(value: int, factor: float) -> int:
    return round(value * factor)


def compute_day(
    day: date,
    tagged: list[TaggedEvent],
    models: dict[str, ShiftModel],
    holidays: dict[date, str],
) -> DayLine:
    """Compute one day from its tagged events."""
    line = DayLine(day=day, holiday=holidays.get(day))
    if not tagged:
        line.day_type = DAY_HOLIDAY if line.holiday else DAY_NONE
        return line

    model_id = tagged[0].model_id
    model = models.get(model_id)
    line.model = model.name if model else tagged[0].event.summary
    line.abbr = model.abbr if model else "?"
    timed = [t for t in tagged if not t.event.all_day]
    if not timed:
        line.day_type = model.effective_day_type if model else DAY_NONE
        return line

    line.day_type = DAY_WORK
    segments = sorted(
        (
            dt_util.as_local(t.event.start_datetime_local),
            dt_util.as_local(t.event.end_datetime_local),
        )
        for t in timed
    )
    span = sum(int((e - s).total_seconds() // 60) for s, e in segments)
    duration_pause = (
        model.pause_minutes
        if model and model.kind == KIND_WORK and model.pause_mode == PAUSE_DURATION
        else 0
    )
    line.pause = model.pause_duration_minutes() if model else 0
    line.worked = max(0, span - duration_pause)
    factor = line.worked / span if span else 0
    line.start = segments[0][0].strftime("%H:%M")
    line.end = segments[-1][1].strftime("%H:%M")
    line.night = _prorate(sum(_windows_night(s) for s in segments), factor)
    line.sunday = _prorate(
        sum(_windows_days(s, lambda d: d.weekday() == 6) for s in segments), factor
    )
    line.holiday_worked = _prorate(
        sum(_windows_days(s, lambda d: d in holidays) for s in segments), factor
    )
    return line


def build_report(
    title: str,
    year: int,
    month: int,
    tagged: list[TaggedEvent],
    models: dict[str, ShiftModel],
    holidays: dict[date, str],
) -> MonthReport:
    """Build the report (pure function, easy to test)."""
    first = date(year, month, 1)
    last = date(year, month, pycal.monthrange(year, month)[1])
    by_day: dict[date, list[TaggedEvent]] = defaultdict(list)
    for item in tagged:
        by_day[item.day].append(item)

    report = MonthReport(title=title, year=year, month=month)
    week_totals: dict[tuple[int, int], int] = defaultdict(int)
    week_monday: dict[tuple[int, int], date] = {}
    day = first - timedelta(days=first.weekday())
    end = last + timedelta(days=6 - last.weekday())
    while day <= end:
        line = compute_day(day, by_day.get(day, []), models, holidays)
        key = day.isocalendar()[:2]
        week_totals[key] += line.worked
        week_monday.setdefault(key, day)
        if first <= day <= last:
            report.days.append(line)
            if line.day_type not in (DAY_WORK, DAY_NONE, DAY_HOLIDAY) and line.model:
                report.absences[line.model] = report.absences.get(line.model, 0) + 1
        day += timedelta(days=1)

    for key, total in week_totals.items():
        monday = week_monday[key]
        report.weeks.append(
            WeekLine(
                week=key[1],
                monday=monday,
                worked=total,
                partial=monday < first or monday + timedelta(days=6) > last,
            )
        )
    return report


async def async_build_report(
    coordinator: ShiftPlannerCoordinator, year: int, month: int
) -> MonthReport:
    """Read the calendar and build the report of a month."""
    first = date(year, month, 1)
    last = date(year, month, pycal.monthrange(year, month)[1])
    start = first - timedelta(days=first.weekday())
    end = last + timedelta(days=6 - last.weekday())
    tagged = await async_read_tagged(
        coordinator.hass,
        coordinator.calendar_id,
        coordinator.config_entry.entry_id,
        start,
        end,
    )
    holidays = await coordinator.async_holidays(start, end)
    return build_report(
        coordinator.config_entry.title, year, month, tagged, coordinator.models, holidays
    )
