"""Fixtures for Shift Planner tests."""

from __future__ import annotations

from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.shift_planner.const import CONF_CALENDAR, CONF_MODELS, CONF_PERSON, DOMAIN

CAL = "calendar.planning_test"

DAY = {
    "id": "jour",
    "name": "Journée",
    "abbr": "J",
    "color": "#1e88e5",
    "kind": "work",
    "start": "08:00",
    "end": "17:00",
    "pause_mode": "fixed",
    "pause_start": "12:00",
    "pause_end": "13:30",
    "pause_minutes": 0,
}
NIGHT = {
    "id": "nuit",
    "name": "Nuit",
    "abbr": "N",
    "color": "#e040fb",
    "kind": "work",
    "start": "21:30",
    "end": "07:00",
    "pause_mode": "duration",
    "pause_minutes": 30,
}
RTT = {
    "id": "rtt",
    "name": "RTT",
    "abbr": "R",
    "color": "#43a047",
    "kind": "day",
    "day_type": "leave",
}
OFF = {"id": "repos", "name": "Repos", "abbr": "X", "color": "#9e9e9e", "kind": "day"}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations."""
    return


@pytest.fixture
async def local_calendar(hass: HomeAssistant) -> str:
    """Set up a Local calendar used as target."""
    await hass.config.async_set_time_zone("Europe/Paris")
    storage = Path(hass.config.path(".storage"))
    storage.mkdir(exist_ok=True)
    (storage / "local_calendar.planning_test.ics").unlink(missing_ok=True)
    entry = MockConfigEntry(
        domain="local_calendar",
        data={"calendar_name": "Planning test", "storage_key": "planning_test"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(CAL) is not None
    return CAL


@pytest.fixture
async def planner(hass: HomeAssistant, local_calendar: str) -> MockConfigEntry:
    """Set up a planning on the local calendar."""
    assert await async_setup_component(hass, "persistent_notification", {})
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Alex",
        data={CONF_CALENDAR: local_calendar, CONF_PERSON: None},
        options={CONF_MODELS: [DAY, NIGHT, OFF, RTT]},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


HOLIDAYS = "calendar.feries_test"


@pytest.fixture
async def holiday_planner(hass: HomeAssistant, local_calendar: str) -> MockConfigEntry:
    """A planning with a public holidays calendar (Christmas)."""
    storage = Path(hass.config.path(".storage"))
    (storage / "local_calendar.feries_test.ics").unlink(missing_ok=True)
    cal = MockConfigEntry(
        domain="local_calendar",
        data={"calendar_name": "Feries test", "storage_key": "feries_test"},
    )
    cal.add_to_hass(hass)
    assert await hass.config_entries.async_setup(cal.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(
        "calendar",
        "create_event",
        {
            "entity_id": HOLIDAYS,
            "summary": "Noël",
            "start_date": "2026-12-25",
            "end_date": "2026-12-26",
        },
        blocking=True,
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Alex",
        data={CONF_CALENDAR: local_calendar, CONF_PERSON: None, "holiday_calendar": HOLIDAYS},
        options={CONF_MODELS: [DAY, NIGHT, OFF, RTT]},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
