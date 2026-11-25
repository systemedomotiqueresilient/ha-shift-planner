"""Reminders (pure logic) and notification manager."""

from __future__ import annotations

from datetime import date, timedelta

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.shift_planner.const import DOMAIN, EVENT_ALERT, EVENT_REMINDER
from custom_components.shift_planner.model import ShiftModel
from custom_components.shift_planner.reminders import (
    format_day,
    leave_ids,
    leave_reminder,
    parse_offsets,
    tomorrow_reminder,
)

from .conftest import DAY, NIGHT, OFF, RTT

MODELS = {m["id"]: ShiftModel.from_dict(m) for m in (DAY, NIGHT, OFF, RTT)}
MON = date(2026, 11, 30)


def _days(*items):
    return {MON + timedelta(days=i): m for i, m in enumerate(items) if m}


def test_tomorrow_changes():
    # Mon day, Tue day: same hours -> nothing
    assert tomorrow_reminder(MON, _days("jour", "jour"), MODELS, "changes", "fr") is None
    # always -> reminder anyway
    assert tomorrow_reminder(MON, _days("jour", "jour"), MODELS, "always", "fr") is not None
    # Mon day, Tue night -> different hours
    r = tomorrow_reminder(MON, _days("jour", "nuit"), MODELS, "changes", "fr")
    assert r.title == "📅 Demain : Nuit"
    assert r.message == "Nuit 21:30 – 07:00 (aujourd'hui : Journée 08:00 – 17:00)"
    assert r.key == "2026-12-01"
    # Back after rest / after nothing
    r = tomorrow_reminder(MON, _days("repos", "jour"), MODELS, "changes", "fr")
    assert r.message.endswith("(reprise après Repos)")
    r = tomorrow_reminder(MON, _days(None, "jour"), MODELS, "changes", "en")
    assert r.title == "📅 Tomorrow: Journée" and r.message.endswith("(back to work)")
    # Tomorrow off -> nothing ; never -> nothing
    assert tomorrow_reminder(MON, _days("jour", "rtt"), MODELS, "changes", "fr") is None
    assert tomorrow_reminder(MON, _days("jour", "nuit"), MODELS, "never", "fr") is None


def test_leave_countdown():
    offsets = parse_offsets("7,5,3,1")
    days = _days("jour", "jour", "jour", "jour", "jour", None, None, "rtt", "rtt", "rtt")
    # Mon 30/11 -> RTT block starts Mon 7/12 = J-7
    r = leave_reminder(MON, days, MODELS, None, offsets, "fr")
    assert r.title == "🌴 RTT dans 7 jours"
    assert r.message == "lundi 7 décembre, jusqu'au mercredi 9 décembre (3 jours)"
    assert r.key == "2026-12-07:7"
    # J-6: not a step
    assert leave_reminder(MON + timedelta(days=1), days, MODELS, None, offsets, "fr") is None
    # J-1
    r = leave_reminder(MON + timedelta(days=6), days, MODELS, None, offsets, "en")
    assert r.title == "🌴 Tomorrow: RTT"
    # Inside the block: no countdown towards its own second day
    assert leave_reminder(MON + timedelta(days=7), days, MODELS, None, offsets, "fr") is None
    # Chosen models: only "repos" -> no RTT countdown
    assert leave_reminder(MON, days, MODELS, ["repos"], offsets, "fr") is None
    assert leave_ids(MODELS, None) == {"rtt"}
    assert leave_reminder(MON, days, MODELS, None, [], "fr") is None


def test_parse_and_format():
    assert parse_offsets("1; 7,3 ,3") == [7, 3, 1]
    assert parse_offsets("") == []
    assert parse_offsets([2, "4"]) == [4, 2]
    for bad in ("0", "15", "x"):
        with pytest.raises(ValueError):
            parse_offsets(bad)
    assert format_day(date(2026, 12, 7), "en") == "Monday 7 December"


@pytest.fixture
def notify_calls(hass: HomeAssistant) -> list[ServiceCall]:
    calls: list[ServiceCall] = []

    async def handler(call: ServiceCall) -> None:
        calls.append(call)

    hass.services.async_register("notify", "mobile_app_test", handler)
    return calls


@pytest.mark.freeze_time("2026-12-06 10:00:00+01:00")
async def test_manager_daily_pass(hass: HomeAssistant, planner, notify_calls, freezer) -> None:
    hass.config_entries.async_update_entry(
        planner,
        options={
            **planner.options,
            "notify_target": "notify.mobile_app_test",
            "reminder_time": "19:00:00",
            "leave_days": "1",
        },
    )
    await hass.config_entries.async_reload(planner.entry_id)
    await hass.async_block_till_done()
    events = []
    hass.bus.async_listen(EVENT_REMINDER, lambda e: events.append(e.data))
    # Sun 6: rest ; Mon 7: RTT
    await hass.services.async_call(
        DOMAIN,
        "apply_model",
        {"config_entry_id": planner.entry_id, "model": "RTT", "dates": ["2026-12-07"]},
        blocking=True,
    )
    freezer.move_to("2026-12-06 19:00:00+01:00")
    async_fire_time_changed(hass, fire_all=True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert [c.data["title"] for c in notify_calls] == ["🌴 Tomorrow: RTT"]
    assert notify_calls[0].data["data"]["tag"].endswith("_leave")
    assert events[0]["kind"] == "leave"

    # Same day again: anti-repeat
    manager = planner.runtime_data.notifications
    assert await manager.async_send_reminders(force=False) == {}
    # Forced through the action
    resp = await hass.services.async_call(
        DOMAIN,
        "send_reminders",
        {"config_entry_id": planner.entry_id},
        blocking=True,
        return_response=True,
    )
    assert resp == {"sent": {"leave": True}}


@pytest.mark.freeze_time("2026-12-01 10:00:00+01:00")
async def test_admin_alerts(hass: HomeAssistant, planner, notify_calls, tmp_path) -> None:
    hass.config_entries.async_update_entry(
        planner, data={**planner.data, "admin_notify_target": "notify.mobile_app_test"}
    )
    await hass.config_entries.async_reload(planner.entry_id)
    await hass.async_block_till_done()
    alerts = []
    hass.bus.async_listen(EVENT_ALERT, lambda e: alerts.append(e.data))

    async def boom(*args, **kwargs):
        raise HomeAssistantError("disque plein")

    with (
        patch_create(boom),
        pytest.raises(HomeAssistantError),
    ):
        await hass.services.async_call(
            DOMAIN,
            "apply_model",
            {"config_entry_id": planner.entry_id, "model": "J", "dates": ["2026-12-02"]},
            blocking=True,
        )
    await hass.async_block_till_done()
    assert alerts[0]["kind"] == "write_failed"
    assert notify_calls[-1].data["title"].endswith("write failed")
    assert "disque plein" in notify_calls[-1].data["message"]

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN,
            "export_month",
            {"config_entry_id": planner.entry_id, "folder": "/etc"},
            blocking=True,
            return_response=True,
        )
    await hass.async_block_till_done()
    assert alerts[-1]["kind"] == "export_failed"
    assert notify_calls[-1].data["title"].endswith("statement not exported")
    # Cool-down: a second write failure within the hour is not re-sent
    count = len(notify_calls)
    assert await planner.runtime_data.notifications.async_alert("write_failed", "x") is False
    assert len(notify_calls) == count


def patch_create(side_effect):
    from unittest.mock import patch

    return patch(
        "homeassistant.components.local_calendar.calendar.LocalCalendarEntity.async_create_event",
        side_effect=side_effect,
    )


async def test_send_to_entity_and_missing(hass: HomeAssistant, planner) -> None:
    from custom_components.shift_planner.notifications import async_send

    assert await async_send(hass, None, "t", "m") is False
    assert await async_send(hass, "notify.nothing", "t", "m") is False
