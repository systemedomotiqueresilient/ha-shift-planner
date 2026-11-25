"""Read and write the target calendar.

The integration never stores the planning itself: the target calendar is the
single source of truth. Every event it writes carries a tag in its
description so that it can find (and replace) its own events later, without
touching anything else in the calendar.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from homeassistant.components.calendar import (
    CalendarEntity,
    CalendarEntityFeature,
    CalendarEvent,
)
from homeassistant.components.calendar.const import DATA_COMPONENT
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .const import TAG_RE
from .model import ShiftModel, build_events


@dataclass(frozen=True)
class TaggedEvent:
    """An event of the target calendar created by this integration."""

    day: date
    model_id: str
    event: CalendarEvent


def get_calendar(hass: HomeAssistant, entity_id: str) -> CalendarEntity:
    """Return the calendar entity or raise a translated error."""
    component = hass.data.get(DATA_COMPONENT)
    entity = component.get_entity(entity_id) if component else None
    if entity is None:
        raise HomeAssistantError(
            translation_domain="shift_planner",
            translation_key="calendar_not_found",
            translation_placeholders={"entity_id": entity_id},
        )
    return entity


def calendar_is_writable(hass: HomeAssistant, entity_id: str) -> bool:
    """Return True if the calendar can create and delete events."""
    component = hass.data.get(DATA_COMPONENT)
    entity = component.get_entity(entity_id) if component else None
    if entity is None:
        return False
    features = entity.supported_features or 0
    needed = CalendarEntityFeature.CREATE_EVENT | CalendarEntityFeature.DELETE_EVENT
    return features & needed == needed


def _local_midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=dt_util.get_default_time_zone())


async def async_read_tagged(
    hass: HomeAssistant,
    calendar_id: str,
    entry_id: str,
    first_day: date,
    last_day: date,
) -> list[TaggedEvent]:
    """Return the events of this planning attached to days in the range."""
    entity = get_calendar(hass, calendar_id)
    # Night shifts attached to a day can end the next day, and timezone
    # conversions can shift all-day events: read a slightly wider window.
    start = _local_midnight(first_day - timedelta(days=1))
    end = _local_midnight(last_day + timedelta(days=2))
    events = await entity.async_get_events(hass, start, end)
    found: list[TaggedEvent] = []
    for event in events:
        match = TAG_RE.search(event.description or "")
        if not match or match["entry"] != entry_id:
            continue
        day = date.fromisoformat(match["day"])
        if first_day <= day <= last_day:
            found.append(TaggedEvent(day=day, model_id=match["model"], event=event))
    return found


async def async_read_holidays(
    hass: HomeAssistant, calendar_id: str, first_day: date, last_day: date
) -> dict[date, str]:
    """Return the public holidays (day -> name) from a calendar.

    Works with the core "Holiday" integration (one-day events whose end equals
    their start) as well as with any calendar holding all-day events.
    """
    entity = get_calendar(hass, calendar_id)
    events = await entity.async_get_events(
        hass, _local_midnight(first_day), _local_midnight(last_day + timedelta(days=1))
    )
    found: dict[date, str] = {}
    for event in events:
        if not event.all_day:
            continue
        start, end = event.start, event.end
        days = (end - start).days if end > start else 1
        for i in range(days):
            day = start + timedelta(days=i)
            if first_day <= day <= last_day:
                found.setdefault(day, event.summary)
    return found


async def async_clear_days(
    hass: HomeAssistant, calendar_id: str, entry_id: str, days: Iterable[date]
) -> int:
    """Delete the events of this planning on the given days."""
    days = sorted(set(days))
    if not days:
        return 0
    entity = get_calendar(hass, calendar_id)
    wanted = set(days)
    tagged = await async_read_tagged(hass, calendar_id, entry_id, days[0], days[-1])
    deleted = 0
    seen: set[str] = set()
    for item in tagged:
        uid = item.event.uid
        if item.day not in wanted or not uid or uid in seen:
            continue
        seen.add(uid)
        await entity.async_delete_event(uid)
        deleted += 1
    return deleted


async def async_apply(
    hass: HomeAssistant,
    calendar_id: str,
    entry_id: str,
    assignments: Iterable[tuple[date, ShiftModel | None]],
) -> None:
    """Assign a model (or nothing) to each day, replacing what was there."""
    assignments = list(assignments)
    if not assignments:
        return
    entity = get_calendar(hass, calendar_id)
    await async_clear_days(hass, calendar_id, entry_id, [d for d, _ in assignments])
    tz = dt_util.get_default_time_zone()
    for day, model in assignments:
        if model is None:
            continue
        for payload in build_events(entry_id, model, day, tz):
            await entity.async_create_event(**payload)
