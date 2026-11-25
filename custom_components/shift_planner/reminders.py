"""Reminders for the person of a planning (pure logic, no Home Assistant object).

- Tomorrow: "tomorrow your hours differ from today" (or every worked day).
- Leave countdown: "RTT in 5 days", at chosen offsets (7, 5, 3, 1 by default).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .const import (
    DAY_LEAVE,
    KIND_DAY,
    KIND_WORK,
    MAX_LEAVE_DAYS,
    TOMORROW_ALWAYS,
    TOMORROW_CHANGES,
)
from .model import ShiftModel, format_time

TEXTS = {
    "fr": {
        "weekdays": "lundi mardi mercredi jeudi vendredi samedi dimanche",
        "months": "janvier février mars avril mai juin juillet août septembre octobre "
        "novembre décembre",
        "tomorrow_title": "📅 Demain : {name}",
        "today_is": "aujourd'hui : {name}",
        "resume": "reprise après {name}",
        "resume_none": "reprise",
        "leave_title_1": "🌴 Demain : {name}",
        "leave_title_n": "🌴 {name} dans {n} jours",
        "until": "jusqu'au {date}",
        "days": "{n} jours",
    },
    "en": {
        "weekdays": "Monday Tuesday Wednesday Thursday Friday Saturday Sunday",
        "months": "January February March April May June July August September October "
        "November December",
        "tomorrow_title": "📅 Tomorrow: {name}",
        "today_is": "today: {name}",
        "resume": "back after {name}",
        "resume_none": "back to work",
        "leave_title_1": "🌴 Tomorrow: {name}",
        "leave_title_n": "🌴 {name} in {n} days",
        "until": "until {date}",
        "days": "{n} days",
    },
}


def texts(language: str) -> dict[str, str]:
    """Return the texts for a language (French or English)."""
    return TEXTS["fr" if language.lower().startswith("fr") else "en"]


def format_day(day: date, language: str) -> str:
    """Return 'lundi 7 décembre' / 'Monday 7 December'."""
    t = texts(language)
    return f"{t['weekdays'].split()[day.weekday()]} {day.day} {t['months'].split()[day.month - 1]}"


@dataclass(frozen=True)
class Reminder:
    """A reminder to send."""

    kind: str  # "tomorrow" or "leave"
    key: str  # anti-repeat key, e.g. "2026-12-07:5"
    day: date
    title: str
    message: str


def parse_offsets(value: str | list | None) -> list[int]:
    """Parse '7,5,3,1' into sorted unique offsets between 1 and 14."""
    if value is None or value == "":
        return []
    items = value if isinstance(value, list) else str(value).replace(";", ",").split(",")
    offsets = set()
    for item in items:
        number = int(str(item).strip())
        if not 1 <= number <= MAX_LEAVE_DAYS:
            raise ValueError(number)
        offsets.add(number)
    return sorted(offsets, reverse=True)


def _hours(model: ShiftModel) -> str:
    return f"{format_time(model.start)} – {format_time(model.end)}"


def _same_hours(a: ShiftModel, b: ShiftModel) -> bool:
    return (a.start, a.end, a.pause_mode, a.pause_start, a.pause_end, a.pause_minutes) == (
        b.start,
        b.end,
        b.pause_mode,
        b.pause_start,
        b.pause_end,
        b.pause_minutes,
    )


def tomorrow_reminder(
    today: date,
    days: dict[date, str],
    models: dict[str, ShiftModel],
    mode: str,
    language: str,
) -> Reminder | None:
    """Return the 'tomorrow' reminder, if any."""
    if mode not in (TOMORROW_CHANGES, TOMORROW_ALWAYS):
        return None
    tomorrow = today + timedelta(days=1)
    t_model = models.get(days.get(tomorrow, ""))
    if t_model is None or t_model.kind != KIND_WORK:
        return None
    y_model = models.get(days.get(today, ""))
    worked_today = y_model is not None and y_model.kind == KIND_WORK
    if mode == TOMORROW_CHANGES and worked_today and _same_hours(y_model, t_model):
        return None
    t = texts(language)
    if worked_today:
        context = t["today_is"].format(name=f"{y_model.name} {_hours(y_model)}")
    elif y_model is not None:
        context = t["resume"].format(name=y_model.name)
    else:
        context = t["resume_none"]
    message = f"{t_model.name} {_hours(t_model)} ({context})"
    return Reminder(
        kind="tomorrow",
        key=tomorrow.isoformat(),
        day=tomorrow,
        title=t["tomorrow_title"].format(name=t_model.name),
        message=message,
    )


def leave_ids(models: dict[str, ShiftModel], chosen: list[str] | None) -> set[str]:
    """Models that trigger the countdown (default: all-day models of type leave)."""
    if chosen:
        return {m for m in chosen if m in models}
    return {m.id for m in models.values() if m.kind == KIND_DAY and m.day_type == DAY_LEAVE}


def leave_reminder(
    today: date,
    days: dict[date, str],
    models: dict[str, ShiftModel],
    chosen: list[str] | None,
    offsets: list[int],
    language: str,
) -> Reminder | None:
    """Return the countdown reminder before the next block of leave, if today is a step."""
    ids = leave_ids(models, chosen)
    if not ids or not offsets:
        return None
    for offset in sorted(offsets):
        first = today + timedelta(days=offset)
        if days.get(first) not in ids:
            continue
        if days.get(first - timedelta(days=1)) in ids:
            continue  # not the first day of the block
        last = first
        while days.get(last + timedelta(days=1)) in ids:
            last += timedelta(days=1)
        name = models[days[first]].name
        t = texts(language)
        title = (
            t["leave_title_1"].format(name=name)
            if offset == 1
            else t["leave_title_n"].format(name=name, n=offset)
        )
        message = format_day(first, language)
        if last > first:
            length = (last - first).days + 1
            message += (
                f", {t['until'].format(date=format_day(last, language))}"
                f" ({t['days'].format(n=length)})"
            )
        return Reminder(
            kind="leave",
            key=f"{first.isoformat()}:{offset}",
            day=first,
            title=title,
            message=message,
        )
    return None
