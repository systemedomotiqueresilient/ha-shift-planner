"""Sensors: today's shift, tomorrow's shift, next start."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .admin_phone import ADMIN_TARGET_SUFFIX, CONF_ADMIN_NOTIFY_TARGET, admin_sensor_attributes
from .const import DAY_HOLIDAY, DAY_NONE, DAY_TYPES
from .entity import ShiftPlannerEntity
from .model import format_minutes

NO_SHIFT = "-"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            DayShiftSensor(coordinator, "today_shift", 0),
            DayShiftSensor(coordinator, "tomorrow_shift", 1),
            DayTypeSensor(coordinator, "today_day_type", 0),
            DayTypeSensor(coordinator, "tomorrow_day_type", 1),
            NextStartSensor(coordinator, "next_start"),
            AdminPhoneSensor(coordinator, entry),
        ]
    )


class DayShiftSensor(ShiftPlannerEntity, SensorEntity):
    """Name of the model assigned to a day ('-' when nothing)."""

    _attr_icon = "mdi:calendar-account"

    def __init__(self, coordinator, key: str, offset: int) -> None:
        """Initialize."""
        super().__init__(coordinator, key)
        self._offset = offset

    def _day(self):
        return dt_util.now().date() + timedelta(days=self._offset)

    def _model_id(self) -> str | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.days.get(self._day())

    def _holiday(self) -> str | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.holidays.get(self._day())

    @property
    def native_value(self) -> str | None:
        """Return the model name."""
        if self.coordinator.data is None:
            return None
        # An explicit assignment always wins over the public holiday.
        return self._model_name(self._model_id()) or self._holiday() or NO_SHIFT

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return model details."""
        model = self.coordinator.models.get(self._model_id() or "")
        holiday = self._holiday()
        if model is None:
            return {
                "abbr": None,
                "kind": None,
                "day_type": DAY_HOLIDAY if holiday else DAY_NONE,
                "holiday": holiday,
            }
        return {
            "holiday": holiday,
            "abbr": model.abbr,
            "kind": model.kind,
            "day_type": model.effective_day_type,
            "color": model.color,
            "description": model.label(),
            "worked": format_minutes(model.worked_minutes()),
        }


class DayTypeSensor(DayShiftSensor):
    """Type of day: work, rest, leave (CA/RTT), sick, holiday, other, none.

    Meant for automation conditions: a daily automation can be skipped on
    'leave' days and another one allowed to run only on those days.
    """

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = DAY_TYPES
    _attr_icon = "mdi:calendar-question"

    @property
    def native_value(self) -> str | None:
        """Return the day type."""
        if self.coordinator.data is None:
            return None
        model = self.coordinator.models.get(self._model_id() or "")
        if model is not None:
            return model.effective_day_type  # e.g. a worked holiday is 'work'
        return DAY_HOLIDAY if self._holiday() else DAY_NONE

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the model behind the day type."""
        model = self.coordinator.models.get(self._model_id() or "")
        return {
            "model": model.name if model else None,
            "abbr": model.abbr if model else None,
            "holiday": self._holiday(),
        }


class NextStartSensor(ShiftPlannerEntity, SensorEntity):
    """Start of the next work segment (useful for wake-up automations)."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:clock-start"

    @property
    def native_value(self) -> datetime | None:
        """Return the next start."""
        if self.coordinator.data is None:
            return None
        nxt = self.coordinator.data.next_segment(dt_util.now())
        return nxt.start if nxt else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the model of the next segment."""
        if self.coordinator.data is None:
            return {}
        nxt = self.coordinator.data.next_segment(dt_util.now())
        return {"model": self._model_name(nxt.model_id) if nxt else None}


class AdminPhoneSensor(ShiftPlannerEntity, SensorEntity):
    """Admin phone (convention admin_phone of the SDR integrations)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:cellphone-cog"

    def __init__(self, coordinator, entry: ConfigEntry) -> None:
        """Initialize."""
        super().__init__(coordinator, "admin_notify_target")
        self._attr_unique_id = f"{entry.entry_id}{ADMIN_TARGET_SUFFIX}"
        self._target = entry.data.get(CONF_ADMIN_NOTIFY_TARGET)

    @property
    def available(self) -> bool:
        """Always available: it does not depend on the calendar."""
        return True

    @property
    def native_value(self) -> str | None:
        """Return the admin target, or None."""
        return self._target

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return notify_service and the convention marker."""
        return admin_sensor_attributes(self._target)
