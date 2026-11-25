"""Binary sensor: is the person at work right now (break excluded)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .entity import ShiftPlannerEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensor."""
    async_add_entities([AtWorkBinarySensor(entry.runtime_data, "at_work")])


class AtWorkBinarySensor(ShiftPlannerEntity, BinarySensorEntity):
    """On during work segments, off during a fixed break and outside shifts."""

    _attr_icon = "mdi:briefcase-clock"

    @property
    def is_on(self) -> bool | None:
        """Return True while a work segment is in progress."""
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.current_segment(dt_util.now()) is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return details on the current or next segment."""
        if self.coordinator.data is None:
            return {}
        now = dt_util.now()
        current = self.coordinator.data.current_segment(now)
        nxt = self.coordinator.data.next_segment(now)
        return {
            "model": self._model_name(current.model_id) if current else None,
            "segment_end": current.end.isoformat() if current else None,
            "next_start": nxt.start.isoformat() if nxt else None,
            "person": self.coordinator.person_id,
        }
