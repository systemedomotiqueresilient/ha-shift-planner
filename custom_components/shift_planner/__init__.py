"""Shift Planner: fill a work roster from shift templates, in Home Assistant."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.typing import ConfigType

from .const import CARD_URL, DOMAIN, SHIFT_LEDGER_URL, VERSION
from .coordinator import ShiftPlannerCoordinator
from .notifications import NotificationManager
from .services import async_register_services
from .websocket import async_register_websocket

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type ShiftPlannerConfigEntry = ConfigEntry[ShiftPlannerCoordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up services, websocket commands and the card (once)."""
    _async_announce_rename(hass)
    async_register_services(hass)
    async_register_websocket(hass)
    await _async_register_card(hass)
    if getattr(hass, "http", None) is not None:
        from .export import ShiftPlannerExportView

        hass.http.register_view(ShiftPlannerExportView())
    return True


def _async_announce_rename(hass: HomeAssistant) -> None:
    """Tell the user that Shift Planner continues as Shift Ledger."""
    ir.async_create_issue(
        hass,
        DOMAIN,
        "renamed_shift_ledger",
        is_fixable=False,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="renamed_shift_ledger",
        learn_more_url=SHIFT_LEDGER_URL,
        translation_placeholders={"url": SHIFT_LEDGER_URL},
    )


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve the Lovelace card and load it in the frontend."""
    if getattr(hass, "http", None) is None or "frontend" not in hass.config.components:
        return
    path = Path(__file__).parent / "frontend" / "shift-planner-card.js"
    try:
        from homeassistant.components.frontend import add_extra_js_url
        from homeassistant.components.http import StaticPathConfig

        await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(path), False)])
        add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")
    except (ImportError, RuntimeError, KeyError) as err:  # pragma: no cover - defensive
        _LOGGER.warning("Shift Planner card could not be registered: %s", err)


async def async_setup_entry(hass: HomeAssistant, entry: ShiftPlannerConfigEntry) -> bool:
    """Set up a planning."""
    coordinator = ShiftPlannerCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    notifications = NotificationManager(hass, coordinator)
    await notifications.async_setup()
    coordinator.notifications = notifications
    entry.async_on_unload(notifications.async_unload)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ShiftPlannerConfigEntry) -> bool:
    """Unload a planning."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
