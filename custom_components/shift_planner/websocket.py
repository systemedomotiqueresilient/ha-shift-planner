"""Websocket API used by the Lovelace card."""

from __future__ import annotations

import calendar as pycal
from datetime import date
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
import voluptuous as vol

from .calendar_io import async_read_tagged
from .const import DOMAIN
from .model import format_minutes
from .services import async_write, cycle_assignments, get_coordinator


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    """Register the websocket commands."""
    websocket_api.async_register_command(hass, ws_list)
    websocket_api.async_register_command(hass, ws_month)
    websocket_api.async_register_command(hass, ws_set_days)
    websocket_api.async_register_command(hass, ws_apply_cycle)


def _models_payload(coordinator) -> list[dict[str, Any]]:
    return [
        {
            **model.to_dict(),
            "label": model.label(),
            "worked_minutes": model.worked_minutes(),
        }
        for model in coordinator.models.values()
    ]


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/list"})
@callback
def ws_list(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """List the loaded plannings and their models."""
    result = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is not ConfigEntryState.LOADED:
            continue
        coordinator = entry.runtime_data
        result.append(
            {
                "entry_id": entry.entry_id,
                "title": entry.title,
                "calendar": coordinator.calendar_id,
                "person": coordinator.person_id,
                "models": _models_payload(coordinator),
            }
        )
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/month",
        vol.Required("entry_id"): str,
        vol.Required("year"): vol.All(int, vol.Range(min=2000, max=2100)),
        vol.Required("month"): vol.All(int, vol.Range(min=1, max=12)),
    }
)
@websocket_api.async_response
async def ws_month(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Return the model assigned to each day of a month."""
    try:
        coordinator = get_coordinator(hass, msg["entry_id"])
        first = date(msg["year"], msg["month"], 1)
        last = date(msg["year"], msg["month"], pycal.monthrange(msg["year"], msg["month"])[1])
        tagged = await async_read_tagged(
            hass, coordinator.calendar_id, msg["entry_id"], first, last
        )
        holidays = await coordinator.async_holidays(first, last)
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "failed", str(err))
        return
    days = {item.day.isoformat(): item.model_id for item in tagged}
    total = sum(
        coordinator.models[m].worked_minutes() for m in days.values() if m in coordinator.models
    )
    connection.send_result(
        msg["id"],
        {
            "days": days,
            "holidays": {d.isoformat(): name for d, name in holidays.items()},
            "models": _models_payload(coordinator),
            "worked_minutes": total,
            "worked": format_minutes(total),
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_days",
        vol.Required("entry_id"): str,
        vol.Required("dates"): [str],
        vol.Optional("model_id"): vol.Any(str, None),
    }
)
@websocket_api.async_response
async def ws_set_days(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Assign a model to days (model_id None = clear the days)."""
    try:
        coordinator = get_coordinator(hass, msg["entry_id"])
        model = None
        if msg.get("model_id"):
            model = coordinator.models.get(msg["model_id"])
            if model is None:
                connection.send_error(msg["id"], "not_found", "Unknown model")
                return
        days = [date.fromisoformat(d) for d in msg["dates"]]
        await async_write(coordinator, [(d, model) for d in days])
    except (HomeAssistantError, ValueError) as err:
        connection.send_error(msg["id"], "failed", str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/apply_cycle",
        vol.Required("entry_id"): str,
        vol.Required("pattern"): [vol.Any(str, None)],
        vol.Required("start"): str,
        vol.Required("end"): str,
        vol.Optional("anchor"): vol.Any(str, None),
    }
)
@websocket_api.async_response
async def ws_apply_cycle(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Repeat a pattern of model ids (None = empty day) over a date range."""
    try:
        coordinator = get_coordinator(hass, msg["entry_id"])
        pattern = []
        for model_id in msg["pattern"]:
            if model_id and model_id not in coordinator.models:
                connection.send_error(msg["id"], "not_found", "Unknown model")
                return
            pattern.append(coordinator.models[model_id] if model_id else None)
        assignments = cycle_assignments(
            pattern,
            date.fromisoformat(msg["start"]),
            date.fromisoformat(msg["end"]),
            date.fromisoformat(msg["anchor"]) if msg.get("anchor") else None,
        )
        await async_write(coordinator, assignments)
    except (HomeAssistantError, ValueError) as err:
        connection.send_error(msg["id"], "failed", str(err))
        return
    connection.send_result(msg["id"], {"days": len(assignments)})
