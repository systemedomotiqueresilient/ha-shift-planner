"""Config and options flow tests."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.shift_planner.config_flow import hex_to_rgb, rgb_to_hex
from custom_components.shift_planner.const import CONF_MODELS, DOMAIN


async def test_user_flow(hass: HomeAssistant, local_calendar) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Alex", "calendar_entity": "calendar.missing"}
    )
    assert result["errors"] == {"calendar_entity": "calendar_not_writable"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Alex", "calendar_entity": local_calendar}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Alex"
    assert len(result["options"][CONF_MODELS]) == 2


async def _menu(hass, entry, choice):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    return await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": choice}
    )


async def test_add_model_fixed_pause(hass: HomeAssistant, planner) -> None:
    result = await _menu(hass, planner, "add_model")
    assert result["step_id"] == "model"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Matin",
            "abbr": "M",
            "color": [255, 0, 0],
            "kind": "work",
            "start": "06:00:00",
            "end": "14:00:00",
            "pause_mode": "fixed",
        },
    )
    assert result["step_id"] == "pause"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"pause_start": "15:00:00", "pause_end": "15:30:00"}
    )
    assert result["errors"] == {"base": "pause_outside_shift"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"pause_start": "10:00:00", "pause_end": "10:30:00"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    models = planner.options[CONF_MODELS]
    added = models[-1]
    assert added["name"] == "Matin"
    assert added["color"] == "#ff0000"
    assert (added["pause_start"], added["pause_end"]) == ("10:00", "10:30")


async def test_add_model_duration_and_day(hass: HomeAssistant, planner) -> None:
    result = await _menu(hass, planner, "add_model")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Soir",
            "color": [0, 128, 0],
            "kind": "work",
            "start": "14:00:00",
            "end": "22:00:00",
            "pause_mode": "duration",
        },
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"pause_minutes": 45}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert planner.options[CONF_MODELS][-1]["pause_minutes"] == 45
    assert planner.options[CONF_MODELS][-1]["abbr"] == "Soi"

    result = await _menu(hass, planner, "add_model")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Congé",
            "abbr": "C",
            "color": [0, 0, 255],
            "kind": "day",
            "day_type": "leave",
            "pause_mode": "fixed",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert planner.options[CONF_MODELS][-1]["pause_mode"] == "none"
    assert planner.options[CONF_MODELS][-1]["day_type"] == "leave"


async def test_model_requires_times(hass: HomeAssistant, planner) -> None:
    result = await _menu(hass, planner, "add_model")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"name": "", "color": [0, 0, 0], "kind": "work", "pause_mode": "none"}
    )
    assert result["errors"]["name"] == "name_required"


async def test_edit_delete_settings(hass: HomeAssistant, planner) -> None:
    result = await _menu(hass, planner, "edit_select")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"model_id": "jour"}
    )
    assert result["step_id"] == "model"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Journée longue",
            "abbr": "JL",
            "color": [30, 136, 229],
            "kind": "work",
            "start": "07:30:00",
            "end": "17:00:00",
            "pause_mode": "none",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    jour = next(m for m in planner.options[CONF_MODELS] if m["id"] == "jour")
    assert jour["name"] == "Journée longue"
    assert jour["start"] == "07:30"

    result = await _menu(hass, planner, "delete_model")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"model_id": ["nuit"]}
    )
    await hass.async_block_till_done()
    assert "nuit" not in [m["id"] for m in planner.options[CONF_MODELS]]

    result = await _menu(hass, planner, "settings")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"calendar_entity": "calendar.missing"}
    )
    assert result["errors"] == {"calendar_entity": "calendar_not_writable"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"calendar_entity": "calendar.planning_test", "person_entity": "person.alex"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert planner.options["person_entity"] == "person.alex"
    assert len(planner.options[CONF_MODELS]) == 3


def test_colors():
    assert hex_to_rgb("#ff8000") == [255, 128, 0]
    assert hex_to_rgb("zz") == [63, 81, 181]
    assert rgb_to_hex([255, 128, 0]) == "#ff8000"
    assert rgb_to_hex("ff8000") == "#ff8000"


async def test_notifications_options(hass: HomeAssistant, planner) -> None:
    result = await _menu(hass, planner, "notifications")
    assert result["step_id"] == "notifications"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"reminder_time": "20:30:00", "tomorrow_mode": "always", "leave_days": "7,0"},
    )
    assert result["errors"] == {"leave_days": "invalid_leave_days"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "notify_target": " notify.mobile_app_x ",
            "reminder_time": "20:30:00",
            "tomorrow_mode": "always",
            "leave_models": ["rtt"],
            "leave_days": "3,1",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert planner.options["notify_target"] == "notify.mobile_app_x"
    assert planner.options["leave_models"] == ["rtt"]
    manager = planner.runtime_data.notifications
    assert manager.leave_days == [3, 1]
    assert (manager.reminder_time.hour, manager.reminder_time.minute) == (20, 30)
