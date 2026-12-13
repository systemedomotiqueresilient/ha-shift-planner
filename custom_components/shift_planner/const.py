"""Constants for Shift Planner."""

from __future__ import annotations

import re
from typing import Final

DOMAIN: Final = "shift_planner"
VERSION: Final = "0.7.2"
# Shift Planner continues as Shift Ledger (domain shift_ledger) from 0.8.0.
SHIFT_LEDGER_URL: Final = "https://github.com/systemedomotiqueresilient/ha-shift-ledger"

CONF_CALENDAR: Final = "calendar_entity"
CONF_PERSON: Final = "person_entity"
CONF_HOLIDAY_CALENDAR: Final = "holiday_calendar"
CONF_MODELS: Final = "models"

# Notifications (0.7.1)
CONF_NOTIFY_TARGET: Final = "notify_target"  # reminders for the planning's person
CONF_REMINDER_TIME: Final = "reminder_time"
CONF_TOMORROW_MODE: Final = "tomorrow_mode"
CONF_LEAVE_MODELS: Final = "leave_models"
CONF_LEAVE_DAYS: Final = "leave_days"

TOMORROW_CHANGES: Final = "changes"  # tomorrow worked with other hours, or work resumes
TOMORROW_ALWAYS: Final = "always"  # every evening before a worked day
TOMORROW_NEVER: Final = "never"
TOMORROW_MODES: Final = [TOMORROW_CHANGES, TOMORROW_ALWAYS, TOMORROW_NEVER]

DEFAULT_REMINDER_TIME: Final = "19:00:00"
DEFAULT_LEAVE_DAYS: Final = "7,5,3,1"
MAX_LEAVE_DAYS: Final = 14
EVENT_REMINDER: Final = "shift_planner_reminder"
EVENT_ALERT: Final = "shift_planner_alert"

# Model fields
M_ID: Final = "id"
M_NAME: Final = "name"
M_ABBR: Final = "abbr"
M_COLOR: Final = "color"
M_KIND: Final = "kind"
M_START: Final = "start"
M_END: Final = "end"
M_PAUSE_MODE: Final = "pause_mode"
M_PAUSE_MINUTES: Final = "pause_minutes"
M_PAUSE_START: Final = "pause_start"
M_PAUSE_END: Final = "pause_end"
M_DAY_TYPE: Final = "day_type"

# Kind of model
KIND_WORK: Final = "work"  # timed shift: counts as presence at work
KIND_DAY: Final = "day"  # all-day marker: rest day, leave, sick day...
KINDS: Final = [KIND_WORK, KIND_DAY]

# How the break is described
PAUSE_NONE: Final = "none"
PAUSE_DURATION: Final = "duration"  # e.g. 1h30 somewhere in the day
PAUSE_FIXED: Final = "fixed"  # e.g. 12:00 -> 13:30, splits the shift
PAUSE_MODES: Final = [PAUSE_NONE, PAUSE_DURATION, PAUSE_FIXED]

# Type of day, exposed by the "day type" sensors for automations.
# All-day models carry one of the absence types; work shifts give DAY_WORK.
DAY_WORK: Final = "work"
DAY_REST: Final = "rest"  # repos
DAY_LEAVE: Final = "leave"  # congé payé, RTT, récupération
DAY_SICK: Final = "sick"  # arrêt maladie
DAY_HOLIDAY: Final = "holiday"  # jour férié
DAY_OTHER: Final = "other"
DAY_NONE: Final = "none"  # nothing planned
ABSENCE_TYPES: Final = [DAY_REST, DAY_LEAVE, DAY_SICK, DAY_HOLIDAY, DAY_OTHER]
DAY_TYPES: Final = [DAY_WORK, *ABSENCE_TYPES, DAY_NONE]

# Tag written in the description of every event created by the integration.
# [shift_planner:<entry_id>:<model_id>:<YYYY-MM-DD>]
TAG_RE: Final = re.compile(
    r"\[shift_planner:(?P<entry>[^:\]]+):(?P<model>[^:\]]+):"
    r"(?P<day>\d{4}-\d{2}-\d{2})\]"
)

UPDATE_INTERVAL_SECONDS: Final = 60
LOOKAHEAD_DAYS: Final = 14

CARD_URL: Final = "/shift_planner/shift-planner-card.js"

SERVICE_APPLY_MODEL: Final = "apply_model"
SERVICE_CLEAR_DAYS: Final = "clear_days"
SERVICE_APPLY_CYCLE: Final = "apply_cycle"

ATTR_CONFIG_ENTRY: Final = "config_entry_id"
ATTR_MODEL: Final = "model"
ATTR_DATES: Final = "dates"
ATTR_START_DATE: Final = "start_date"
ATTR_END_DATE: Final = "end_date"
ATTR_PATTERN: Final = "pattern"

DEFAULT_COLOR: Final = "#3f51b5"
