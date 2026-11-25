"""Shift models (templates) and the events they produce.

Pure functions only: no Home Assistant object is needed here, which keeps
this module easy to test.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any
import uuid

from .const import (
    ABSENCE_TYPES,
    DAY_REST,
    DAY_WORK,
    DEFAULT_COLOR,
    KIND_DAY,
    KIND_WORK,
    KINDS,
    M_ABBR,
    M_COLOR,
    M_DAY_TYPE,
    M_END,
    M_ID,
    M_KIND,
    M_NAME,
    M_PAUSE_END,
    M_PAUSE_MINUTES,
    M_PAUSE_MODE,
    M_PAUSE_START,
    M_START,
    PAUSE_DURATION,
    PAUSE_FIXED,
    PAUSE_MODES,
    PAUSE_NONE,
)


def parse_time(value: Any) -> time | None:
    """Parse 'HH:MM' or 'HH:MM:SS' (or a time) into a time."""
    if value in (None, ""):
        return None
    if isinstance(value, time):
        return value
    parts = [int(p) for p in str(value).split(":")]
    while len(parts) < 3:
        parts.append(0)
    return time(parts[0], parts[1], parts[2])


def format_time(value: time | None) -> str | None:
    """Format a time as HH:MM."""
    return None if value is None else value.strftime("%H:%M")


def format_minutes(minutes: int) -> str:
    """Format a duration in minutes as 7h30."""
    hours, mins = divmod(int(minutes), 60)
    return f"{hours}h{mins:02d}" if mins else f"{hours}h"


def new_model_id() -> str:
    """Return a short unique id for a model."""
    return uuid.uuid4().hex[:8]


@dataclass(frozen=True)
class ShiftModel:
    """A shift template, e.g. 'Day 08:00-17:00, break 12:00-13:30'."""

    id: str
    name: str
    abbr: str
    color: str = DEFAULT_COLOR
    kind: str = KIND_WORK
    start: time | None = None
    end: time | None = None
    pause_mode: str = PAUSE_NONE
    pause_minutes: int = 0
    pause_start: time | None = None
    pause_end: time | None = None
    day_type: str = DAY_REST

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ShiftModel:
        """Build a model from its stored form."""
        return cls(
            id=str(data[M_ID]),
            name=str(data[M_NAME]),
            abbr=str(data.get(M_ABBR) or data[M_NAME][:3]),
            color=str(data.get(M_COLOR) or DEFAULT_COLOR),
            kind=data.get(M_KIND, KIND_WORK),
            start=parse_time(data.get(M_START)),
            end=parse_time(data.get(M_END)),
            pause_mode=data.get(M_PAUSE_MODE, PAUSE_NONE),
            pause_minutes=int(data.get(M_PAUSE_MINUTES) or 0),
            pause_start=parse_time(data.get(M_PAUSE_START)),
            pause_end=parse_time(data.get(M_PAUSE_END)),
            day_type=data.get(M_DAY_TYPE) or DAY_REST,
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the stored form of the model."""
        return {
            M_ID: self.id,
            M_NAME: self.name,
            M_ABBR: self.abbr,
            M_COLOR: self.color,
            M_KIND: self.kind,
            M_START: format_time(self.start),
            M_END: format_time(self.end),
            M_PAUSE_MODE: self.pause_mode,
            M_PAUSE_MINUTES: self.pause_minutes,
            M_PAUSE_START: format_time(self.pause_start),
            M_PAUSE_END: format_time(self.pause_end),
            M_DAY_TYPE: self.day_type,
        }

    @property
    def effective_day_type(self) -> str:
        """Return 'work' for a work shift, else the absence type."""
        return DAY_WORK if self.kind == KIND_WORK else self.day_type

    # ------------------------------------------------------------------ time
    def span(self, day: date, tz: tzinfo) -> tuple[datetime, datetime] | None:
        """Return the full span of the shift on a day (night shifts end D+1)."""
        if self.kind != KIND_WORK or self.start is None or self.end is None:
            return None
        start = datetime.combine(day, self.start, tzinfo=tz)
        end = datetime.combine(day, self.end, tzinfo=tz)
        if end <= start:
            end += timedelta(days=1)
        return start, end

    def pause_span(self, day: date, tz: tzinfo) -> tuple[datetime, datetime] | None:
        """Return the fixed break of the shift on a day, if any."""
        span = self.span(day, tz)
        if span is None or self.pause_mode != PAUSE_FIXED:
            return None
        if self.pause_start is None or self.pause_end is None:
            return None
        start, _ = span
        p_start = datetime.combine(day, self.pause_start, tzinfo=tz)
        if p_start < start:
            p_start += timedelta(days=1)
        p_end = datetime.combine(p_start.date(), self.pause_end, tzinfo=tz)
        if p_end <= p_start:
            p_end += timedelta(days=1)
        return p_start, p_end

    def segments(self, day: date, tz: tzinfo) -> list[tuple[datetime, datetime]]:
        """Return the presence-at-work segments of the shift on a day.

        A fixed break splits the shift in two segments so that Home Assistant
        knows the person is away during the break.
        """
        span = self.span(day, tz)
        if span is None:
            return []
        pause = self.pause_span(day, tz)
        if pause is None:
            return [span]
        return [(span[0], pause[0]), (pause[1], span[1])]

    def pause_duration_minutes(self) -> int:
        """Return the break length in minutes."""
        if self.pause_mode == PAUSE_DURATION:
            return self.pause_minutes
        if self.pause_mode == PAUSE_FIXED and self.pause_start and self.pause_end:
            ref = date(2000, 1, 3)
            p_start = datetime.combine(ref, self.pause_start)
            p_end = datetime.combine(ref, self.pause_end)
            if p_end <= p_start:
                p_end += timedelta(days=1)
            return int((p_end - p_start).total_seconds() // 60)
        return 0

    def worked_minutes(self) -> int:
        """Return the effective worked time of the shift, break excluded."""
        if self.kind != KIND_WORK or self.start is None or self.end is None:
            return 0
        ref = date(2000, 1, 3)
        start = datetime.combine(ref, self.start)
        end = datetime.combine(ref, self.end)
        if end <= start:
            end += timedelta(days=1)
        total = int((end - start).total_seconds() // 60)
        return max(0, total - self.pause_duration_minutes())

    def label(self) -> str:
        """Return a short human readable description of the model."""
        if self.kind == KIND_DAY:
            return f"{self.name} ({self.abbr})"
        text = f"{self.name} ({self.abbr}) {format_time(self.start)}-{format_time(self.end)}"
        if self.pause_mode == PAUSE_FIXED:
            text += f", pause {format_time(self.pause_start)}-{format_time(self.pause_end)}"
        elif self.pause_mode == PAUSE_DURATION and self.pause_minutes:
            text += f", pause {format_minutes(self.pause_minutes)}"
        return text


def validate_model(data: dict[str, Any]) -> dict[str, str]:
    """Validate a model coming from the options flow.

    Returns a dict of form errors (field -> translation key).
    """
    errors: dict[str, str] = {}
    if not str(data.get(M_NAME, "")).strip():
        errors[M_NAME] = "name_required"
    if data.get(M_KIND) not in KINDS:
        errors[M_KIND] = "invalid_kind"
        return errors
    if data.get(M_PAUSE_MODE, PAUSE_NONE) not in PAUSE_MODES:
        errors[M_PAUSE_MODE] = "invalid_pause_mode"
        return errors
    if data[M_KIND] == KIND_DAY:
        if data.get(M_DAY_TYPE, DAY_REST) not in ABSENCE_TYPES:
            errors[M_DAY_TYPE] = "invalid_day_type"
        return errors

    try:
        start = parse_time(data.get(M_START))
        end = parse_time(data.get(M_END))
        p_start = parse_time(data.get(M_PAUSE_START))
        p_end = parse_time(data.get(M_PAUSE_END))
    except (TypeError, ValueError):
        errors["base"] = "invalid_time"
        return errors
    if start is None:
        errors[M_START] = "time_required"
    if end is None:
        errors[M_END] = "time_required"
    if errors:
        return errors

    model = ShiftModel.from_dict({M_ID: "x", **data})
    shift_minutes = model.worked_minutes() + model.pause_duration_minutes()
    mode = data.get(M_PAUSE_MODE, PAUSE_NONE)

    if mode == PAUSE_DURATION:
        minutes = int(data.get(M_PAUSE_MINUTES) or 0)
        if minutes <= 0 or minutes >= shift_minutes:
            errors[M_PAUSE_MINUTES] = "pause_too_long"
    elif mode == PAUSE_FIXED:
        if p_start is None:
            errors[M_PAUSE_START] = "time_required"
        if p_end is None:
            errors[M_PAUSE_END] = "time_required"
        if errors:
            return errors
        ref = date(2000, 1, 3)
        span = model.span(ref, _UTC)
        pause = model.pause_span(ref, _UTC)
        if span is None or pause is None or not (span[0] < pause[0] < pause[1] < span[1]):
            errors["base"] = "pause_outside_shift"
    return errors


def build_events(entry_id: str, model: ShiftModel, day: date, tz: tzinfo) -> list[dict[str, Any]]:
    """Return the calendar event payloads for a model applied on a day.

    The payload keys are those expected by CalendarEntity.async_create_event.
    """
    tag = make_tag(entry_id, model.id, day)
    lines = [model.label()]
    lines.append(f"day_type: {model.effective_day_type}")
    if model.kind == KIND_WORK:
        lines.append(f"Travail effectif / Worked: {format_minutes(model.worked_minutes())}")
    lines.append(tag)
    description = "\n".join(lines)

    if model.kind == KIND_DAY:
        return [
            {
                "summary": model.name,
                "dtstart": day,
                "dtend": day + timedelta(days=1),
                "description": description,
            }
        ]
    return [
        {
            "summary": model.name,
            "dtstart": start,
            "dtend": end,
            "description": description,
        }
        for start, end in model.segments(day, tz)
    ]


def make_tag(entry_id: str, model_id: str, day: date) -> str:
    """Return the tag identifying an event created by the integration."""
    return f"[shift_planner:{entry_id}:{model_id}:{day.isoformat()}]"


class _Utc(tzinfo):
    """Minimal UTC tzinfo used for validation only."""

    def utcoffset(self, dt: datetime | None) -> timedelta:
        return timedelta(0)

    def dst(self, dt: datetime | None) -> timedelta:
        return timedelta(0)

    def tzname(self, dt: datetime | None) -> str:
        return "UTC"


_UTC = _Utc()


def default_models(language: str) -> list[dict[str, Any]]:
    """Return starter models, in French or English."""
    french = language.lower().startswith("fr")
    day = ShiftModel(
        id=new_model_id(),
        name="Journée" if french else "Day",
        abbr="J" if french else "D",
        color="#1e88e5",
        kind=KIND_WORK,
        start=time(8, 0),
        end=time(17, 0),
        pause_mode=PAUSE_FIXED,
        pause_start=time(12, 0),
        pause_end=time(13, 30),
    )
    rest = ShiftModel(
        id=new_model_id(),
        name="Repos" if french else "Off",
        abbr="X",
        color="#9e9e9e",
        kind=KIND_DAY,
        day_type=DAY_REST,
    )
    return [day.to_dict(), rest.to_dict()]
