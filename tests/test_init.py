"""Integration tests against a real Local calendar."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
import pytest

from custom_components.shift_planner.const import DOMAIN

from .conftest import CAL

NOW = "2026-12-01 09:00:00+01:00"


async def _events(hass: HomeAssistant, start: str, end: str) -> list[dict]:
    resp = await hass.services.async_call(
        "calendar",
        "get_events",
        {"entity_id": CAL, "start_date_time": start, "end_date_time": end},
        blocking=True,
        return_response=True,
    )
    return resp[CAL]["events"]


@pytest.mark.freeze_time(NOW)
async def test_apply_clear_and_sensors(hass: HomeAssistant, planner) -> None:
    await hass.services.async_call(
        DOMAIN,
        "apply_model",
        {
            "config_entry_id": planner.entry_id,
            "model": "J",
            "start_date": "2026-12-01",
            "end_date": "2026-12-02",
        },
        blocking=True,
    )
    events = await _events(hass, "2026-12-01 00:00:00", "2026-12-03 00:00:00")
    assert len(events) == 4  # 2 days x 2 segments (fixed break)
    assert {e["summary"] for e in events} == {"Journée"}

    await planner.runtime_data.async_refresh()
    await hass.async_block_till_done()
    at_work = hass.states.get("binary_sensor.alex_au_travail") or hass.states.get(
        "binary_sensor.alex_at_work"
    )
    assert at_work.state == "on"
    assert at_work.attributes["model"] == "Journée"
    today = [s for s in hass.states.async_all("sensor") if s.entity_id.endswith("shift")]
    assert {s.state for s in today} == {"Journée"}
    nxt = [
        s
        for s in hass.states.async_all("sensor")
        if "next" in s.entity_id or "prochaine" in s.entity_id
    ]
    assert nxt[0].state == "2026-12-01T12:30:00+00:00"  # back from break, 13:30 Paris

    # Same day with another model replaces the shift, other events untouched
    await hass.services.async_call(
        "calendar",
        "create_event",
        {
            "entity_id": CAL,
            "summary": "Dentiste",
            "start_date_time": "2026-12-02 18:00:00",
            "end_date_time": "2026-12-02 19:00:00",
        },
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        "apply_model",
        {"config_entry_id": planner.entry_id, "model": "repos", "dates": ["2026-12-02"]},
        blocking=True,
    )
    events = await _events(hass, "2026-12-02 00:00:00", "2026-12-03 00:00:00")
    assert sorted(e["summary"] for e in events) == ["Dentiste", "Repos"]

    await hass.services.async_call(
        DOMAIN,
        "clear_days",
        {"config_entry_id": planner.entry_id, "dates": ["2026-12-01", "2026-12-02"]},
        blocking=True,
    )
    events = await _events(hass, "2026-12-01 00:00:00", "2026-12-03 00:00:00")
    assert [e["summary"] for e in events] == ["Dentiste"]


@pytest.mark.freeze_time(NOW)
async def test_cycle_and_errors(hass: HomeAssistant, planner) -> None:
    await hass.services.async_call(
        DOMAIN,
        "apply_cycle",
        {
            "config_entry_id": planner.entry_id,
            "pattern": ["Nuit", "-", "X"],
            "start_date": "2026-12-01",
            "end_date": "2026-12-06",
        },
        blocking=True,
    )
    events = await _events(hass, "2026-12-01 00:00:00", "2026-12-08 00:00:00")
    assert [e["summary"] for e in events] == ["Nuit", "Repos", "Nuit", "Repos"]

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "apply_model",
            {"config_entry_id": planner.entry_id, "model": "inconnu", "dates": ["2026-12-01"]},
            blocking=True,
        )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "clear_days", {"config_entry_id": planner.entry_id}, blocking=True
        )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "clear_days",
            {
                "config_entry_id": planner.entry_id,
                "start_date": "2026-12-05",
                "end_date": "2026-12-01",
            },
            blocking=True,
        )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "clear_days",
            {"config_entry_id": "nope", "dates": ["2026-12-01"]},
            blocking=True,
        )


@pytest.mark.freeze_time(NOW)
async def test_websocket(hass: HomeAssistant, planner, hass_ws_client) -> None:
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": f"{DOMAIN}/list"})
    res = await client.receive_json()
    assert res["success"]
    assert res["result"][0]["title"] == "Alex"
    assert len(res["result"][0]["models"]) == 4

    await client.send_json_auto_id(
        {
            "type": f"{DOMAIN}/set_days",
            "entry_id": planner.entry_id,
            "dates": ["2026-12-03", "2026-12-04"],
            "model_id": "jour",
        }
    )
    assert (await client.receive_json())["success"]

    await client.send_json_auto_id(
        {"type": f"{DOMAIN}/month", "entry_id": planner.entry_id, "year": 2026, "month": 12}
    )
    res = await client.receive_json()
    assert res["result"]["days"] == {"2026-12-03": "jour", "2026-12-04": "jour"}
    assert res["result"]["worked"] == "15h"

    await client.send_json_auto_id(
        {
            "type": f"{DOMAIN}/set_days",
            "entry_id": planner.entry_id,
            "dates": ["2026-12-03"],
            "model_id": None,
        }
    )
    assert (await client.receive_json())["success"]
    await client.send_json_auto_id(
        {
            "type": f"{DOMAIN}/set_days",
            "entry_id": planner.entry_id,
            "dates": ["2026-12-03"],
            "model_id": "zz",
        }
    )
    assert not (await client.receive_json())["success"]
    await client.send_json_auto_id(
        {"type": f"{DOMAIN}/month", "entry_id": "nope", "year": 2026, "month": 12}
    )
    assert not (await client.receive_json())["success"]


async def test_unload(hass: HomeAssistant, planner) -> None:
    assert await hass.config_entries.async_unload(planner.entry_id)


@pytest.mark.freeze_time(NOW)
async def test_leave_day_type(hass: HomeAssistant, planner) -> None:
    """An RTT all-day model: not at work, day type 'leave' for automations."""
    await hass.services.async_call(
        DOMAIN,
        "apply_model",
        {"config_entry_id": planner.entry_id, "model": "RTT", "dates": ["2026-12-01"]},
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        "apply_model",
        {"config_entry_id": planner.entry_id, "model": "Nuit", "dates": ["2026-12-02"]},
        blocking=True,
    )
    await planner.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.alex_at_work").state == "off"
    today = hass.states.get("sensor.alex_day_type")
    assert today.state == "leave"
    assert today.attributes["model"] == "RTT"
    assert hass.states.get("sensor.alex_tomorrow_s_day_type").state == "work"
    assert hass.states.get("sensor.alex_today_s_shift").attributes["day_type"] == "leave"
    events = await _events(hass, "2026-12-01 00:00:00", "2026-12-02 00:00:00")
    assert "day_type: leave" in events[0]["description"]

    await hass.services.async_call(
        DOMAIN,
        "clear_days",
        {"config_entry_id": planner.entry_id, "dates": ["2026-12-01"]},
        blocking=True,
    )
    await planner.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.alex_day_type").state == "none"


@pytest.mark.freeze_time(NOW)
async def test_websocket_cycle(hass: HomeAssistant, planner, hass_ws_client) -> None:
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": f"{DOMAIN}/apply_cycle",
            "entry_id": planner.entry_id,
            "pattern": ["nuit", "nuit", None, "rtt"],
            "start": "2026-12-01",
            "end": "2026-12-08",
        }
    )
    res = await client.receive_json()
    assert res["success"] and res["result"]["days"] == 8
    await client.send_json_auto_id(
        {"type": f"{DOMAIN}/month", "entry_id": planner.entry_id, "year": 2026, "month": 12}
    )
    days = (await client.receive_json())["result"]["days"]
    assert days == {
        "2026-12-01": "nuit",
        "2026-12-02": "nuit",
        "2026-12-04": "rtt",
        "2026-12-05": "nuit",
        "2026-12-06": "nuit",
        "2026-12-08": "rtt",
    }
    for bad in (
        {"pattern": ["zz"], "start": "2026-12-01", "end": "2026-12-02"},
        {"pattern": [], "start": "2026-12-01", "end": "2026-12-02"},
        {"pattern": ["nuit"], "start": "2026-12-05", "end": "2026-12-02"},
        {"pattern": ["nuit"], "start": "bad", "end": "2026-12-02"},
    ):
        await client.send_json_auto_id(
            {"type": f"{DOMAIN}/apply_cycle", "entry_id": planner.entry_id, **bad}
        )
        assert not (await client.receive_json())["success"]


@pytest.mark.freeze_time(NOW)
async def test_cycle_aligned_on_monday(hass: HomeAssistant, planner, hass_ws_client) -> None:
    """1 Dec 2026 is a Tuesday: a Mon-Sun pattern must keep its weekdays."""
    week = ["jour"] * 4 + ["nuit", None, None]  # Mon-Thu day, Fri night, weekend empty
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": f"{DOMAIN}/apply_cycle",
            "entry_id": planner.entry_id,
            "pattern": week,
            "start": "2026-12-01",
            "end": "2026-12-14",
            "anchor": "2026-11-30",
        }
    )
    assert (await client.receive_json())["success"]
    await client.send_json_auto_id(
        {"type": f"{DOMAIN}/month", "entry_id": planner.entry_id, "year": 2026, "month": 12}
    )
    days = (await client.receive_json())["result"]["days"]
    assert days["2026-12-01"] == "jour"  # Tuesday
    assert days["2026-12-04"] == "nuit"  # Friday
    assert "2026-12-05" not in days and "2026-12-06" not in days
    assert days["2026-12-07"] == "jour"  # Monday
    assert days["2026-12-11"] == "nuit"
    assert "2026-11-30" not in days  # before the start: not written

    # Same through the service with align_monday
    await hass.services.async_call(
        DOMAIN,
        "apply_cycle",
        {
            "config_entry_id": planner.entry_id,
            "pattern": ["Journée", "Journée", "Journée", "Journée", "Nuit", "-", "-"],
            "start_date": "2026-12-16",
            "end_date": "2026-12-20",
            "align_monday": True,
        },
        blocking=True,
    )
    events = await _events(hass, "2026-12-16 00:00:00", "2026-12-21 00:00:00")
    # Wed 16 + Thu 17 day shifts (2 segments each), Fri 18 night
    assert [e["summary"] for e in events] == ["Journée"] * 4 + ["Nuit"]


async def test_rename_announced(hass: HomeAssistant, planner) -> None:
    """A repair tells the user that Shift Planner continues as Shift Ledger."""
    from homeassistant.helpers import issue_registry as ir

    issue = ir.async_get(hass).async_get_issue(DOMAIN, "renamed_shift_ledger")
    assert issue is not None
    assert issue.learn_more_url.endswith("/ha-shift-ledger")
    assert not issue.is_fixable
