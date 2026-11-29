"""Services and shared write helpers."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.util import dt as dt_util
import voluptuous as vol

from .calendar_io import async_apply
from .const import (
    ATTR_CONFIG_ENTRY,
    ATTR_DATES,
    ATTR_END_DATE,
    ATTR_MODEL,
    ATTR_PATTERN,
    ATTR_START_DATE,
    DOMAIN,
    SERVICE_APPLY_CYCLE,
    SERVICE_APPLY_MODEL,
    SERVICE_CLEAR_DAYS,
)
from .coordinator import ShiftPlannerCoordinator
from .model import ShiftModel

MAX_DAYS = 400
EMPTY_TOKENS = {"", "-", "none", "aucun"}

_DAYS_SCHEMA = {
    vol.Optional(ATTR_DATES): vol.All(cv.ensure_list, [cv.date]),
    vol.Optional(ATTR_START_DATE): cv.date,
    vol.Optional(ATTR_END_DATE): cv.date,
}

APPLY_MODEL_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY): cv.string,
        vol.Required(ATTR_MODEL): cv.string,
        **_DAYS_SCHEMA,
    }
)
CLEAR_DAYS_SCHEMA = vol.Schema({vol.Required(ATTR_CONFIG_ENTRY): cv.string, **_DAYS_SCHEMA})
EXPORT_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY): cv.string,
        vol.Optional("year"): vol.All(vol.Coerce(int), vol.Range(min=2000, max=2100)),
        vol.Optional("month"): vol.All(vol.Coerce(int), vol.Range(min=1, max=12)),
        vol.Optional("folder"): cv.string,
        vol.Optional("formats", default=["pdf"]): vol.All(
            cv.ensure_list, [vol.In(["pdf", "csv"])], vol.Length(min=1)
        ),
    }
)
APPLY_CYCLE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY): cv.string,
        vol.Required(ATTR_PATTERN): vol.All(cv.ensure_list, [cv.string]),
        vol.Required(ATTR_START_DATE): cv.date,
        vol.Required(ATTR_END_DATE): cv.date,
        vol.Optional("anchor_date"): cv.date,
        vol.Optional("align_monday", default=False): cv.boolean,
    }
)


def get_coordinator(hass: HomeAssistant, entry_id: str) -> ShiftPlannerCoordinator:
    """Return the coordinator of a loaded planning."""
    entry: ConfigEntry | None = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="entry_not_loaded",
            translation_placeholders={"entry_id": entry_id},
        )
    return entry.runtime_data


def resolve_model(coordinator: ShiftPlannerCoordinator, ref: str) -> ShiftModel:
    """Find a model by id, name or abbreviation (case insensitive)."""
    if ref in coordinator.models:
        return coordinator.models[ref]
    wanted = ref.strip().casefold()
    for model in coordinator.models.values():
        if wanted in (model.name.casefold(), model.abbr.casefold()):
            return model
    raise ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="unknown_model",
        translation_placeholders={"model": ref},
    )


def days_from(data: dict) -> list[date]:
    """Return the days targeted by a service call."""
    days: set[date] = set(data.get(ATTR_DATES, []))
    start, end = data.get(ATTR_START_DATE), data.get(ATTR_END_DATE)
    if start or end:
        start = start or end
        end = end or start
        if end < start:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="bad_range")
        if (end - start).days >= MAX_DAYS:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="range_too_long"
            )
        days.update(start + timedelta(days=i) for i in range((end - start).days + 1))
    if not days:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_days")
    return sorted(days)


def cycle_anchor(start: date, anchor: date | None = None, align_monday: bool = False) -> date:
    """Return the date that receives the first element of the pattern.

    With align_monday, the pattern starts on the Monday of the start week, so a
    Monday-to-Sunday pattern stays on the right weekdays whatever the start day.
    """
    if anchor is not None:
        return anchor
    return start - timedelta(days=start.weekday()) if align_monday else start


def cycle_assignments(
    pattern: list[ShiftModel | None], start: date, end: date, anchor: date | None = None
) -> list[tuple[date, ShiftModel | None]]:
    """Repeat a pattern (None = empty day) from start to end, inclusive.

    The pattern is counted from anchor (default: start); days before start are
    not written, so the cycle can begin mid-pattern.
    """
    if not pattern:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="empty_pattern")
    if end < start:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="bad_range")
    if (end - start).days >= MAX_DAYS:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="range_too_long")
    anchor = anchor or start
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    return [(d, pattern[(d - anchor).days % len(pattern)]) for d in days]


async def async_write(
    coordinator: ShiftPlannerCoordinator,
    assignments: Iterable[tuple[date, ShiftModel | None]],
) -> None:
    """Write assignments under the planning lock, then refresh."""
    try:
        async with coordinator.write_lock:
            await async_apply(
                coordinator.hass,
                coordinator.calendar_id,
                coordinator.config_entry.entry_id,
                assignments,
            )
    except HomeAssistantError as err:
        if coordinator.notifications is not None:
            await coordinator.notifications.async_alert("write_failed", str(err))
        raise
    await coordinator.async_request_refresh()


def async_register_services(hass: HomeAssistant) -> None:
    """Register the integration services."""

    async def apply_model(call: ServiceCall) -> None:
        coordinator = get_coordinator(hass, call.data[ATTR_CONFIG_ENTRY])
        model = resolve_model(coordinator, call.data[ATTR_MODEL])
        await async_write(coordinator, [(d, model) for d in days_from(call.data)])

    async def clear_days(call: ServiceCall) -> None:
        coordinator = get_coordinator(hass, call.data[ATTR_CONFIG_ENTRY])
        await async_write(coordinator, [(d, None) for d in days_from(call.data)])

    async def apply_cycle(call: ServiceCall) -> None:
        coordinator = get_coordinator(hass, call.data[ATTR_CONFIG_ENTRY])
        pattern: list[ShiftModel | None] = [
            None if ref.strip().casefold() in EMPTY_TOKENS else resolve_model(coordinator, ref)
            for ref in call.data[ATTR_PATTERN]
        ]
        await async_write(
            coordinator,
            cycle_assignments(
                pattern,
                call.data[ATTR_START_DATE],
                call.data[ATTR_END_DATE],
                cycle_anchor(
                    call.data[ATTR_START_DATE],
                    call.data.get("anchor_date"),
                    call.data["align_monday"],
                ),
            ),
        )

    async def export_month(call: ServiceCall) -> ServiceResponse:
        from .export import async_export_files

        coordinator = get_coordinator(hass, call.data[ATTR_CONFIG_ENTRY])
        year, month = call.data.get("year"), call.data.get("month")
        if month is None:  # default: previous month (typical 1st-of-month automation)
            first = dt_util.now().date().replace(day=1)
            previous = first - timedelta(days=1)
            year, month = previous.year, previous.month
        year = year or dt_util.now().year
        try:
            return await async_export_files(
                hass, coordinator, year, month, call.data.get("folder"), call.data["formats"]
            )
        except HomeAssistantError as err:
            if coordinator.notifications is not None:
                await coordinator.notifications.async_alert("export_failed", str(err))
            raise

    async def send_reminders(call: ServiceCall) -> ServiceResponse:
        coordinator = get_coordinator(hass, call.data[ATTR_CONFIG_ENTRY])
        await coordinator.async_refresh()
        sent = await coordinator.notifications.async_send_reminders(force=True)
        return {"sent": sent}

    hass.services.async_register(
        DOMAIN,
        "send_reminders",
        send_reminders,
        vol.Schema({vol.Required(ATTR_CONFIG_ENTRY): cv.string}),
        supports_response=SupportsResponse.OPTIONAL,
    )

    # Writes files: administrators only (SDR rule). Calls without a user
    # (automations) are still allowed by async_register_admin_service.
    async_register_admin_service(
        hass,
        DOMAIN,
        "export_month",
        export_month,
        EXPORT_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(DOMAIN, SERVICE_APPLY_MODEL, apply_model, APPLY_MODEL_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_CLEAR_DAYS, clear_days, CLEAR_DAYS_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_APPLY_CYCLE, apply_cycle, APPLY_CYCLE_SCHEMA)
