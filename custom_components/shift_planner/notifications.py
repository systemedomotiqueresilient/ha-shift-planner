"""Sending: reminders to the planning's person, alerts to the administrator."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .admin_phone import CONF_ADMIN_NOTIFY_TARGET, async_notify_admin
from .const import (
    CONF_LEAVE_DAYS,
    CONF_LEAVE_MODELS,
    CONF_NOTIFY_TARGET,
    CONF_REMINDER_TIME,
    CONF_TOMORROW_MODE,
    DEFAULT_LEAVE_DAYS,
    DEFAULT_REMINDER_TIME,
    DOMAIN,
    EVENT_ALERT,
    EVENT_REMINDER,
    TOMORROW_CHANGES,
)
from .model import parse_time
from .reminders import Reminder, leave_reminder, parse_offsets, tomorrow_reminder

_LOGGER = logging.getLogger(__name__)

ALERT_TEXTS = {
    "fr": {
        "write_failed": ("⚠️ Shift Planner : écriture impossible", "{title} : {error}"),
        "export_failed": ("⚠️ Shift Planner : relevé non exporté", "{title} : {error}"),
    },
    "en": {
        "write_failed": ("⚠️ Shift Planner: write failed", "{title}: {error}"),
        "export_failed": ("⚠️ Shift Planner: statement not exported", "{title}: {error}"),
    },
}
ALERT_COOLDOWN = timedelta(hours=1)


async def async_send(
    hass: HomeAssistant,
    target: str | None,
    title: str,
    message: str,
    data: dict[str, Any] | None = None,
) -> bool:
    """Send a notification through the shared admin_phone module; never raises."""
    if not target:
        return False
    return await async_notify_admin(hass, target, title, message, data)


class NotificationManager:
    """Schedule reminders and send alerts for one planning."""

    def __init__(self, hass: HomeAssistant, coordinator) -> None:
        """Initialize."""
        self.hass = hass
        self.coordinator = coordinator
        entry = coordinator.config_entry
        self.entry_id = entry.entry_id
        self.title = entry.title
        config = {**entry.data, **entry.options}
        self.admin_target: str | None = config.get(CONF_ADMIN_NOTIFY_TARGET)
        self.target: str | None = config.get(CONF_NOTIFY_TARGET) or self.admin_target
        self.reminder_time = parse_time(config.get(CONF_REMINDER_TIME) or DEFAULT_REMINDER_TIME)
        self.tomorrow_mode: str = config.get(CONF_TOMORROW_MODE, TOMORROW_CHANGES)
        self.leave_models: list[str] | None = config.get(CONF_LEAVE_MODELS) or None
        try:
            self.leave_days = parse_offsets(config.get(CONF_LEAVE_DAYS, DEFAULT_LEAVE_DAYS))
        except ValueError:
            self.leave_days = parse_offsets(DEFAULT_LEAVE_DAYS)
        self._store: Store = Store(hass, 1, f"{DOMAIN}.{self.entry_id}")
        self._sent: dict[str, Any] = {"tomorrow": None, "leave": []}
        self._alerts: dict[str, datetime] = {}
        self._unsub: Callable[[], None] | None = None

    @property
    def language(self) -> str:
        """Language of the messages."""
        return self.hass.config.language

    async def async_setup(self) -> None:
        """Load the anti-repeat memory and schedule the daily pass."""
        stored = await self._store.async_load()
        if isinstance(stored, dict):
            self._sent.update(stored)
        self._unsub = async_track_time_change(
            self.hass,
            self._async_tick,
            hour=self.reminder_time.hour,
            minute=self.reminder_time.minute,
            second=0,
        )

    @callback
    def async_unload(self) -> None:
        """Stop the schedule."""
        if self._unsub:
            self._unsub()
            self._unsub = None

    def reminders(self) -> list[Reminder]:
        """Return today's reminders, from the coordinator data."""
        data = self.coordinator.data
        if data is None:
            return []
        today = dt_util.now().date()
        models = self.coordinator.models
        found = [
            tomorrow_reminder(today, data.days, models, self.tomorrow_mode, self.language),
            leave_reminder(
                today, data.days, models, self.leave_models, self.leave_days, self.language
            ),
        ]
        return [r for r in found if r is not None]

    def _already_sent(self, reminder: Reminder) -> bool:
        if reminder.kind == "tomorrow":
            return self._sent.get("tomorrow") == reminder.key
        return reminder.key in self._sent.get("leave", [])

    def _remember(self, reminder: Reminder) -> None:
        if reminder.kind == "tomorrow":
            self._sent["tomorrow"] = reminder.key
        else:
            keys = [*self._sent.get("leave", []), reminder.key]
            self._sent["leave"] = keys[-30:]

    async def _async_tick(self, now: datetime | None = None) -> None:
        await self.coordinator.async_refresh()
        await self.async_send_reminders(force=False)

    async def async_send_reminders(self, force: bool) -> dict[str, bool]:
        """Send due reminders; with force, ignore the anti-repeat memory."""
        result: dict[str, bool] = {}
        changed = False
        for reminder in self.reminders():
            if not force and self._already_sent(reminder):
                continue
            self.hass.bus.async_fire(
                EVENT_REMINDER,
                {
                    "entry_id": self.entry_id,
                    "planning": self.title,
                    "kind": reminder.kind,
                    "day": reminder.day.isoformat(),
                    "title": reminder.title,
                    "message": reminder.message,
                },
            )
            sent = await async_send(
                self.hass,
                self.target,
                reminder.title,
                reminder.message,
                {"tag": f"{DOMAIN}_{self.entry_id}_{reminder.kind}", "group": DOMAIN},
            )
            result[reminder.kind] = sent
            if not force:
                self._remember(reminder)
                changed = True
        if changed:
            await self._store.async_save(self._sent)
        return result

    async def async_alert(self, kind: str, error: str) -> bool:
        """Alert the administrator (at most once per hour and per kind)."""
        now = dt_util.utcnow()
        last = self._alerts.get(kind)
        if last and now - last < ALERT_COOLDOWN:
            return False
        self._alerts[kind] = now
        self.hass.bus.async_fire(
            EVENT_ALERT, {"entry_id": self.entry_id, "kind": kind, "error": error}
        )
        lang = "fr" if self.language.lower().startswith("fr") else "en"
        title, template = ALERT_TEXTS[lang][kind]
        return await async_send(
            self.hass,
            self.admin_target,
            title,
            template.format(title=self.title, error=error),
            {"tag": f"{DOMAIN}_{self.entry_id}_{kind}", "group": DOMAIN},
        )
