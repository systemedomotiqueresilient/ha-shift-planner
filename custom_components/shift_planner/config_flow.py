"""Config and options flows for Shift Planner."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers import selector
import voluptuous as vol

from .admin_phone import (
    CONF_ADMIN_NOTIFY_TARGET,
    is_valid_target,
    list_mobile_notify_entities,
    list_mobile_notify_services,
    normalize_target,
    suggest_admin_target,
)
from .calendar_io import calendar_is_writable
from .const import (
    ABSENCE_TYPES,
    CONF_CALENDAR,
    CONF_HOLIDAY_CALENDAR,
    CONF_LEAVE_DAYS,
    CONF_LEAVE_MODELS,
    CONF_MODELS,
    CONF_NOTIFY_TARGET,
    CONF_PERSON,
    CONF_REMINDER_TIME,
    CONF_TOMORROW_MODE,
    DAY_REST,
    DEFAULT_COLOR,
    DEFAULT_LEAVE_DAYS,
    DEFAULT_REMINDER_TIME,
    DOMAIN,
    KIND_DAY,
    KIND_WORK,
    KINDS,
    M_ABBR,
    M_COLOR,
    M_DAY_TYPE,
    M_END,
    M_ID,
    M_KIND,
    M_NAME,
    M_PAUSE_END,
    M_PAUSE_MINUTES,
    M_PAUSE_MODE,
    M_PAUSE_START,
    M_START,
    PAUSE_DURATION,
    PAUSE_FIXED,
    PAUSE_MODES,
    PAUSE_NONE,
    TOMORROW_CHANGES,
    TOMORROW_MODES,
)
from .model import ShiftModel, default_models, new_model_id, validate_model
from .reminders import parse_offsets

CONF_NAME = "name"
CONF_MODEL_SELECT = "model_id"


def hex_to_rgb(value: str) -> list[int]:
    """Convert #rrggbb to [r, g, b]."""
    value = (value or DEFAULT_COLOR).lstrip("#")
    try:
        return [int(value[i : i + 2], 16) for i in (0, 2, 4)]
    except ValueError:
        return hex_to_rgb(DEFAULT_COLOR)


def rgb_to_hex(value: Any) -> str:
    """Convert [r, g, b] to #rrggbb."""
    if isinstance(value, str):
        return value if value.startswith("#") else f"#{value}"
    r, g, b = (max(0, min(255, int(c))) for c in value)
    return f"#{r:02x}{g:02x}{b:02x}"


def _target_selector(choices: list[str]) -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=choices, custom_value=True, mode=selector.SelectSelectorMode.DROPDOWN
        )
    )


def _check_target(value: Any, field: str, errors: dict[str, str]) -> str | None:
    """Empty = None; otherwise a notify service or entity (notify.xxx)."""
    if value in (None, "") or (isinstance(value, str) and not value.strip()):
        return None
    if not is_valid_target(value):
        errors[field] = "invalid_target"
        return None
    return normalize_target(value)


def _settings_schema(hass, defaults: dict[str, Any], with_name: bool) -> vol.Schema:
    fields: dict[Any, Any] = {}
    if with_name:
        fields[vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, ""))] = (
            selector.TextSelector()
        )
    fields[vol.Required(CONF_CALENDAR, default=defaults.get(CONF_CALENDAR))] = (
        selector.EntitySelector(selector.EntitySelectorConfig(domain="calendar"))
    )
    fields[
        vol.Optional(CONF_PERSON, description={"suggested_value": defaults.get(CONF_PERSON)})
    ] = selector.EntitySelector(selector.EntitySelectorConfig(domain="person"))
    fields[
        vol.Optional(
            CONF_HOLIDAY_CALENDAR,
            description={"suggested_value": defaults.get(CONF_HOLIDAY_CALENDAR)},
        )
    ] = selector.EntitySelector(selector.EntitySelectorConfig(domain="calendar"))
    prefill, choices = suggest_admin_target(hass, defaults.get(CONF_ADMIN_NOTIFY_TARGET))
    fields[vol.Optional(CONF_ADMIN_NOTIFY_TARGET, description={"suggested_value": prefill})] = (
        _target_selector(choices)
    )
    return vol.Schema(fields)


class ShiftPlannerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Create a planning (one per person)."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the planning name and the target calendar."""
        errors: dict[str, str] = {}
        if user_input is not None:
            admin = _check_target(
                user_input.get(CONF_ADMIN_NOTIFY_TARGET), CONF_ADMIN_NOTIFY_TARGET, errors
            )
            if not calendar_is_writable(self.hass, user_input[CONF_CALENDAR]):
                errors[CONF_CALENDAR] = "calendar_not_writable"
            if not errors:
                name = user_input[CONF_NAME].strip() or "Planning"
                return self.async_create_entry(
                    title=name,
                    data={
                        CONF_CALENDAR: user_input[CONF_CALENDAR],
                        CONF_PERSON: user_input.get(CONF_PERSON),
                        CONF_HOLIDAY_CALENDAR: user_input.get(CONF_HOLIDAY_CALENDAR),
                        CONF_ADMIN_NOTIFY_TARGET: admin,
                    },
                    options={CONF_MODELS: default_models(self.hass.config.language)},
                )
        return self.async_show_form(
            step_id="user",
            data_schema=_settings_schema(self.hass, user_input or {}, with_name=True),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> ShiftPlannerOptionsFlow:
        """Return the options flow."""
        return ShiftPlannerOptionsFlow()


class ShiftPlannerOptionsFlow(OptionsFlowWithReload):
    """Manage shift models and settings."""

    def __init__(self) -> None:
        """Initialize."""
        self._draft: dict[str, Any] = {}
        self._editing_id: str | None = None

    # ---------------------------------------------------------------- helpers
    @property
    def _options(self) -> dict[str, Any]:
        return {**self.config_entry.data, **self.config_entry.options}

    @property
    def _models(self) -> list[dict[str, Any]]:
        return list(self._options.get(CONF_MODELS, []))

    def _model_choices(self) -> list[selector.SelectOptionDict]:
        return [
            selector.SelectOptionDict(value=m[M_ID], label=ShiftModel.from_dict(m).label())
            for m in self._models
        ]

    def _save_models(self, models: list[dict[str, Any]]) -> ConfigFlowResult:
        return self.async_create_entry(data={**self.config_entry.options, CONF_MODELS: models})

    # ------------------------------------------------------------------- menu
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the main menu."""
        menu = ["add_model"]
        if self._models:
            menu += ["edit_select", "delete_model"]
        menu += ["notifications", "settings"]
        return self.async_show_menu(step_id="init", menu_options=menu)

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the target calendar and the person."""
        errors: dict[str, str] = {}
        if user_input is not None:
            admin = _check_target(
                user_input.get(CONF_ADMIN_NOTIFY_TARGET), CONF_ADMIN_NOTIFY_TARGET, errors
            )
            if not calendar_is_writable(self.hass, user_input[CONF_CALENDAR]):
                errors[CONF_CALENDAR] = "calendar_not_writable"
            if not errors:
                # Convention admin_phone: the target lives in entry.data.
                self.hass.config_entries.async_update_entry(
                    self.config_entry,
                    data={**self.config_entry.data, CONF_ADMIN_NOTIFY_TARGET: admin},
                )
                return self.async_create_entry(
                    data={
                        **self.config_entry.options,
                        CONF_CALENDAR: user_input[CONF_CALENDAR],
                        CONF_PERSON: user_input.get(CONF_PERSON),
                        CONF_HOLIDAY_CALENDAR: user_input.get(CONF_HOLIDAY_CALENDAR),
                    }
                )
        return self.async_show_form(
            step_id="settings",
            data_schema=_settings_schema(self.hass, user_input or self._options, with_name=False),
            errors=errors,
        )

    async def async_step_notifications(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reminders for the person of the planning."""
        errors: dict[str, str] = {}
        current = self._options
        if user_input is not None:
            target = _check_target(user_input.get(CONF_NOTIFY_TARGET), CONF_NOTIFY_TARGET, errors)
            try:
                parse_offsets(user_input.get(CONF_LEAVE_DAYS, ""))
            except ValueError:
                errors[CONF_LEAVE_DAYS] = "invalid_leave_days"
            if not errors:
                return self.async_create_entry(
                    data={
                        **self.config_entry.options,
                        CONF_NOTIFY_TARGET: target,
                        CONF_REMINDER_TIME: user_input[CONF_REMINDER_TIME],
                        CONF_TOMORROW_MODE: user_input[CONF_TOMORROW_MODE],
                        CONF_LEAVE_MODELS: user_input.get(CONF_LEAVE_MODELS) or [],
                        CONF_LEAVE_DAYS: user_input.get(CONF_LEAVE_DAYS, ""),
                    }
                )
            current = {**current, **user_input}
        day_models = [
            selector.SelectOptionDict(value=m[M_ID], label=ShiftModel.from_dict(m).label())
            for m in self._models
            if m.get(M_KIND) == KIND_DAY
        ]
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_NOTIFY_TARGET,
                    description={"suggested_value": current.get(CONF_NOTIFY_TARGET)},
                ): _target_selector(
                    list_mobile_notify_services(self.hass) + list_mobile_notify_entities(self.hass)
                ),
                vol.Required(
                    CONF_REMINDER_TIME,
                    default=current.get(CONF_REMINDER_TIME) or DEFAULT_REMINDER_TIME,
                ): selector.TimeSelector(),
                vol.Required(
                    CONF_TOMORROW_MODE,
                    default=current.get(CONF_TOMORROW_MODE, TOMORROW_CHANGES),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=TOMORROW_MODES,
                        translation_key="tomorrow_mode",
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
                vol.Optional(
                    CONF_LEAVE_MODELS,
                    description={"suggested_value": current.get(CONF_LEAVE_MODELS) or []},
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=day_models, multiple=True)
                ),
                vol.Optional(
                    CONF_LEAVE_DAYS,
                    description={
                        "suggested_value": current.get(CONF_LEAVE_DAYS, DEFAULT_LEAVE_DAYS)
                    },
                ): selector.TextSelector(),
            }
        )
        return self.async_show_form(step_id="notifications", data_schema=schema, errors=errors)

    async def async_step_add_model(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Start a new model."""
        self._editing_id = None
        self._draft = {
            M_KIND: KIND_WORK,
            M_COLOR: DEFAULT_COLOR,
            M_START: "08:00",
            M_END: "17:00",
            M_PAUSE_MODE: PAUSE_FIXED,
            M_PAUSE_START: "12:00",
            M_PAUSE_END: "13:30",
            M_PAUSE_MINUTES: 60,
        }
        return await self.async_step_model()

    async def async_step_edit_select(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the model to edit."""
        if user_input is not None:
            self._editing_id = user_input[CONF_MODEL_SELECT]
            self._draft = next(m for m in self._models if m[M_ID] == self._editing_id).copy()
            return await self.async_step_model()
        return self.async_show_form(
            step_id="edit_select",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_MODEL_SELECT): selector.SelectSelector(
                        selector.SelectSelectorConfig(options=self._model_choices())
                    )
                }
            ),
        )

    async def async_step_delete_model(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Delete models (events already written stay in the calendar)."""
        if user_input is not None:
            removed = set(user_input.get(CONF_MODEL_SELECT, []))
            return self._save_models([m for m in self._models if m[M_ID] not in removed])
        return self.async_show_form(
            step_id="delete_model",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_MODEL_SELECT): selector.SelectSelector(
                        selector.SelectSelectorConfig(options=self._model_choices(), multiple=True)
                    )
                }
            ),
        )

    # ------------------------------------------------------------ model form
    async def async_step_model(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Name, look, type and hours of the model."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**self._draft, **user_input}
            data[M_COLOR] = rgb_to_hex(user_input.get(M_COLOR, self._draft.get(M_COLOR)))
            data[M_ABBR] = (user_input.get(M_ABBR) or data[M_NAME][:3]).strip()
            if data[M_KIND] == KIND_DAY:
                data[M_PAUSE_MODE] = PAUSE_NONE
            self._draft = data
            errors = validate_model({**data, M_PAUSE_MODE: PAUSE_NONE})
            if not errors:
                if data[M_KIND] == KIND_WORK and data[M_PAUSE_MODE] != PAUSE_NONE:
                    return await self.async_step_pause()
                return self._finish()

        d = self._draft
        schema = vol.Schema(
            {
                vol.Required(M_NAME, default=d.get(M_NAME, "")): selector.TextSelector(),
                vol.Optional(M_ABBR, description={"suggested_value": d.get(M_ABBR)}): (
                    selector.TextSelector()
                ),
                vol.Required(M_COLOR, default=hex_to_rgb(d.get(M_COLOR))): (
                    selector.ColorRGBSelector()
                ),
                vol.Required(M_KIND, default=d.get(M_KIND, KIND_WORK)): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=KINDS,
                        translation_key="kind",
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
                vol.Required(M_DAY_TYPE, default=d.get(M_DAY_TYPE) or DAY_REST): (
                    selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=ABSENCE_TYPES,
                            translation_key="day_type",
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    )
                ),
                vol.Optional(M_START, description={"suggested_value": d.get(M_START)}): (
                    selector.TimeSelector()
                ),
                vol.Optional(M_END, description={"suggested_value": d.get(M_END)}): (
                    selector.TimeSelector()
                ),
                vol.Required(
                    M_PAUSE_MODE, default=d.get(M_PAUSE_MODE, PAUSE_NONE)
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=PAUSE_MODES,
                        translation_key="pause_mode",
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="model", data_schema=schema, errors=errors, last_step=False
        )

    async def async_step_pause(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Break details: a duration, or fixed hours."""
        errors: dict[str, str] = {}
        d = self._draft
        if user_input is not None:
            self._draft = d = {**d, **user_input}
            errors = validate_model(d)
            if not errors:
                return self._finish()

        if d[M_PAUSE_MODE] == PAUSE_DURATION:
            fields = {
                vol.Required(M_PAUSE_MINUTES, default=int(d.get(M_PAUSE_MINUTES) or 60)): (
                    selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=5,
                            max=480,
                            step=5,
                            unit_of_measurement="min",
                            mode=selector.NumberSelectorMode.BOX,
                        )
                    )
                )
            }
        else:
            fields = {
                vol.Required(M_PAUSE_START, default=d.get(M_PAUSE_START) or "12:00"): (
                    selector.TimeSelector()
                ),
                vol.Required(M_PAUSE_END, default=d.get(M_PAUSE_END) or "13:00"): (
                    selector.TimeSelector()
                ),
            }
        return self.async_show_form(
            step_id="pause",
            data_schema=vol.Schema(fields),
            errors=errors,
            description_placeholders={"model": d.get(M_NAME, "")},
        )

    def _finish(self) -> ConfigFlowResult:
        model = ShiftModel.from_dict({**self._draft, M_ID: self._editing_id or new_model_id()})
        stored = model.to_dict()
        models = self._models
        if self._editing_id:
            models = [stored if m[M_ID] == self._editing_id else m for m in models]
        else:
            models.append(stored)
        return self._save_models(models)
