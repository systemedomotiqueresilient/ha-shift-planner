"""Public holidays overlay."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.components.calendar import CalendarEvent
from homeassistant.core import HomeAssistant
import pytest

from custom_components.shift_planner.calendar_io import async_read_holidays
from custom_components.shift_planner.const import DOMAIN

XMAS = "2026-12-25 09:00:00+01:00"


@pytest.mark.freeze_time(XMAS)
async def test_holiday_then_worked(hass: HomeAssistant, holiday_planner, hass_ws_client) -> None:
    await holiday_planner.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.alex_day_type").state == "holiday"
    shift = hass.states.get("sensor.alex_today_s_shift")
    assert shift.state == "Noël"
    assert shift.attributes["day_type"] == "holiday"
    assert hass.states.get("sensor.alex_tomorrow_s_day_type").state == "none"

    # Declare the holiday as worked: an explicit model wins
    await hass.services.async_call(
        DOMAIN,
        "apply_model",
        {"config_entry_id": holiday_planner.entry_id, "model": "J", "dates": ["2026-12-25"]},
        blocking=True,
    )
    await holiday_planner.runtime_data.async_refresh()
    await hass.async_block_till_done()
    day_type = hass.states.get("sensor.alex_day_type")
    assert day_type.state == "work"
    assert day_type.attributes["holiday"] == "Noël"
    assert hass.states.get("binary_sensor.alex_at_work").state == "on"

    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": f"{DOMAIN}/month", "entry_id": holiday_planner.entry_id, "year": 2026, "month": 12}
    )
    res = (await client.receive_json())["result"]
    assert res["holidays"] == {"2026-12-25": "Noël"}
    assert res["days"] == {"2026-12-25": "jour"}


async def test_holiday_calendar_missing(hass: HomeAssistant, planner) -> None:
    coordinator = planner.runtime_data
    coordinator.holiday_calendar_id = "calendar.missing"
    assert await coordinator.async_holidays(date(2026, 12, 1), date(2026, 12, 31)) == {}


async def test_read_holidays_core_format(hass: HomeAssistant) -> None:
    """The Holiday integration returns events whose end equals their start."""
    events = [
        CalendarEvent(start=date(2026, 5, 1), end=date(2026, 5, 1), summary="Fête du Travail"),
        CalendarEvent(start=date(2026, 5, 8), end=date(2026, 5, 10), summary="Pont"),
    ]

    async def get_events(_hass, _start, _end):
        return events

    fake = SimpleNamespace(async_get_events=get_events)
    with patch("custom_components.shift_planner.calendar_io.get_calendar", return_value=fake):
        found = await async_read_holidays(hass, "calendar.x", date(2026, 5, 1), date(2026, 5, 31))
    assert found == {
        date(2026, 5, 1): "Fête du Travail",
        date(2026, 5, 8): "Pont",
        date(2026, 5, 9): "Pont",
    }
