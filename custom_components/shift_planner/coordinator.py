"""Coordinator: reads the planning back from the target calendar."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .calendar_io import async_read_holidays, async_read_tagged
from .const import (
    CONF_CALENDAR,
    CONF_HOLIDAY_CALENDAR,
    CONF_MODELS,
    CONF_PERSON,
    DOMAIN,
    LOOKAHEAD_DAYS,
    UPDATE_INTERVAL_SECONDS,
)
from .model import ShiftModel

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Segment:
    """A period of presence at work."""

    start: datetime
    end: datetime
    model_id: str
    day: date


@dataclass
class PlannerState:
    """What the planning says for the coming days."""

    days: dict[date, str] = field(default_factory=dict)
    holidays: dict[date, str] = field(default_factory=dict)
    segments: list[Segment] = field(default_factory=list)

    def current_segment(self, now: datetime) -> Segment | None:
        """Return the work segment in progress, if any."""
        for seg in self.segments:
            if seg.start <= now < seg.end:
                return seg
        return None

    def next_segment(self, now: datetime) -> Segment | None:
        """Return the next work segment that has not started yet."""
        upcoming = [seg for seg in self.segments if seg.start > now]
        return min(upcoming, key=lambda s: s.start) if upcoming else None


def entry_config(entry: ConfigEntry) -> dict[str, Any]:
    """Return data merged with options (options win)."""
    return {**entry.data, **entry.options}


def entry_models(entry: ConfigEntry) -> dict[str, ShiftModel]:
    """Return the models of an entry, by id."""
    models = entry_config(entry).get(CONF_MODELS, [])
    return {m["id"]: ShiftModel.from_dict(m) for m in models}


class ShiftPlannerCoordinator(DataUpdateCoordinator[PlannerState]):
    """Keep the coming days of the planning in memory."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=UPDATE_INTERVAL_SECONDS),
        )
        config = entry_config(entry)
        self.calendar_id: str = config[CONF_CALENDAR]
        self.person_id: str | None = config.get(CONF_PERSON)
        self.holiday_calendar_id: str | None = config.get(CONF_HOLIDAY_CALENDAR)
        self.models = entry_models(entry)
        self.write_lock = asyncio.Lock()
        self.notifications = None  # NotificationManager, set in async_setup_entry

    async def async_holidays(self, first_day: date, last_day: date) -> dict[date, str]:
        """Return public holidays, or nothing if not configured / unavailable."""
        if not self.holiday_calendar_id:
            return {}
        try:
            return await async_read_holidays(
                self.hass, self.holiday_calendar_id, first_day, last_day
            )
        except HomeAssistantError as err:
            # Expected while the holidays calendar is loading or after it was removed:
            # the planning keeps working without holidays (INFO, Bug Beacon rule).
            _LOGGER.info("Public holidays unavailable (%s): %s", self.holiday_calendar_id, err)
            return {}

    async def _async_update_data(self) -> PlannerState:
        today = dt_util.now().date()
        try:
            tagged = await async_read_tagged(
                self.hass,
                self.calendar_id,
                self.config_entry.entry_id,
                today - timedelta(days=1),
                today + timedelta(days=LOOKAHEAD_DAYS),
            )
        except HomeAssistantError as err:
            raise UpdateFailed(str(err)) from err

        state = PlannerState()
        state.holidays = await self.async_holidays(
            today - timedelta(days=1), today + timedelta(days=LOOKAHEAD_DAYS)
        )
        for item in tagged:
            state.days[item.day] = item.model_id
            model = self.models.get(item.model_id)
            if model is None or item.event.all_day:
                continue
            state.segments.append(
                Segment(
                    start=dt_util.as_local(item.event.start_datetime_local),
                    end=dt_util.as_local(item.event.end_datetime_local),
                    model_id=item.model_id,
                    day=item.day,
                )
            )
        state.segments.sort(key=lambda s: s.start)
        return state
