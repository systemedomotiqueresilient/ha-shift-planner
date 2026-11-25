"""Tests for the pure model logic."""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from custom_components.shift_planner.model import (
    ShiftModel,
    build_events,
    default_models,
    format_minutes,
    make_tag,
    parse_time,
    validate_model,
)

from .conftest import DAY, NIGHT, OFF

TZ = ZoneInfo("Europe/Paris")
D = date(2026, 12, 1)


def test_fixed_pause_splits_shift():
    model = ShiftModel.from_dict(DAY)
    segs = model.segments(D, TZ)
    assert segs == [
        (datetime(2026, 12, 1, 8, tzinfo=TZ), datetime(2026, 12, 1, 12, tzinfo=TZ)),
        (datetime(2026, 12, 1, 13, 30, tzinfo=TZ), datetime(2026, 12, 1, 17, tzinfo=TZ)),
    ]
    assert model.pause_duration_minutes() == 90
    assert model.worked_minutes() == 450
    assert "pause 12:00-13:30" in model.label()


def test_duration_pause_keeps_one_segment():
    model = ShiftModel.from_dict({**DAY, "pause_mode": "duration", "pause_minutes": 90})
    assert len(model.segments(D, TZ)) == 1
    assert model.worked_minutes() == 450
    assert "pause 1h30" in model.label()


def test_night_shift_ends_next_day():
    model = ShiftModel.from_dict(NIGHT)
    start, end = model.span(D, TZ)
    assert end == datetime(2026, 12, 2, 7, tzinfo=TZ)
    assert start == datetime(2026, 12, 1, 21, 30, tzinfo=TZ)
    assert model.worked_minutes() == 9 * 60


def test_night_shift_with_fixed_pause_after_midnight():
    model = ShiftModel.from_dict(
        {**NIGHT, "pause_mode": "fixed", "pause_start": "02:00", "pause_end": "02:30"}
    )
    segs = model.segments(D, TZ)
    assert segs[0][1] == datetime(2026, 12, 2, 2, tzinfo=TZ)
    assert segs[1][0] == datetime(2026, 12, 2, 2, 30, tzinfo=TZ)
    assert validate_model(model.to_dict()) == {}


def test_day_model_has_no_segment():
    model = ShiftModel.from_dict(OFF)
    assert model.segments(D, TZ) == []
    assert model.worked_minutes() == 0
    events = build_events("e1", model, D, TZ)
    assert events[0]["dtstart"] == D
    assert events[0]["dtend"] == date(2026, 12, 2)


def test_build_events_tag():
    events = build_events("e1", ShiftModel.from_dict(DAY), D, TZ)
    assert len(events) == 2
    assert all(make_tag("e1", "jour", D) in e["description"] for e in events)
    assert events[0]["summary"] == "Journée"


def test_validation():
    assert validate_model(DAY) == {}
    assert validate_model({**DAY, "name": " "}) == {"name": "name_required"}
    assert validate_model({**DAY, "kind": "x"}) == {"kind": "invalid_kind"}
    assert validate_model({**DAY, "pause_mode": "x"}) == {"pause_mode": "invalid_pause_mode"}
    assert validate_model({**DAY, "start": None}) == {"start": "time_required"}
    assert validate_model({**DAY, "start": "aa"}) == {"base": "invalid_time"}
    assert validate_model({**DAY, "pause_start": "18:00", "pause_end": "19:00"}) == {
        "base": "pause_outside_shift"
    }
    assert validate_model({**DAY, "pause_start": None}) == {"pause_start": "time_required"}
    assert validate_model({**DAY, "pause_mode": "duration", "pause_minutes": 600}) == {
        "pause_minutes": "pause_too_long"
    }
    assert validate_model(OFF) == {}
    assert validate_model({**OFF, "day_type": "x"}) == {"day_type": "invalid_day_type"}
    assert ShiftModel.from_dict(OFF).effective_day_type == "rest"
    assert ShiftModel.from_dict(DAY).effective_day_type == "work"


def test_helpers():
    assert parse_time("08:15") == time(8, 15)
    assert parse_time(time(9)) == time(9)
    assert parse_time("") is None
    assert format_minutes(450) == "7h30"
    assert format_minutes(480) == "8h"
    fr = default_models("fr")
    assert [m["name"] for m in fr] == ["Journée", "Repos"]
    assert default_models("en")[0]["name"] == "Day"
    assert validate_model(fr[0]) == {}
