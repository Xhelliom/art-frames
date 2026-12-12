from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from art_frames.config import Config


def moment(day, clock):
    return datetime.fromisoformat(f"2026-10-{day}T{clock}:00").replace(tzinfo=ZoneInfo("UTC"))


def test_example_matches_documented_defaults():
    import tomllib

    with (Path(__file__).parents[1] / "config.example.toml").open("rb") as stream:
        example = Config.model_validate(tomllib.load(stream))
    assert example == Config()
    assert not example.app_schedule.week.has_wake()


@pytest.mark.parametrize(
    "values",
    [
        {"timezone": "Not/A_Timezone"},
        {"planner": {"start": "7:00"}},
        {"planner": {"days": [7]}},
        {"planner": {"refresh_minutes": 0}},
        {"art": {"sources": ["untrusted"]}},
        {"tv": {"ip": "127.0.0.1"}},
        {"tv": {"ip": "8.8.8.8"}},
        {"tv": {"mac": "bad-mac"}},
        {"weather": {"enabled": True}},
        {"calendars": [{"name": "x", "url": "file:///etc/passwd"}]},
        {"calendars": [{"name": "x", "url": "https://user:password@example.com/calendar"}]},
        {"unknown_setting": True},
    ],
)
def test_invalid_settings_fail_closed(values):
    with pytest.raises(ValidationError):
        Config.model_validate(values)


def test_settings_roundtrip_is_atomic_and_private(configs):
    cfg = Config(timezone="America/New_York", art={"order": "sequential"})
    configs.save(cfg)
    assert configs.load() == cfg
    assert configs.overrides.stat().st_mode & 0o777 == 0o600
    assert not list(configs.root.glob(".writing-*"))


def test_new_default_museums_apply_to_a_household_that_never_chose(configs):
    from art_frames.config import Art

    wanted = ["met", "cleveland", "artic", "nga", "commons", "rijks"]
    assert Art().sources == wanted
    assert "sources" not in Art().model_dump()  # saved only when someone picks something else
    configs.save(Config())
    assert configs.load().art.sources == wanted


def test_the_former_default_saved_in_settings_is_a_default_never_touched(configs):
    configs.overrides.write_text('{"art": {"sources": ["cleveland", "met", "artic"]}}')
    assert configs.load().art.sources == ["met", "cleveland", "artic", "nga", "commons", "rijks"]


def test_an_already_saved_choice_of_museums_is_not_changed(configs):
    for chosen in (["met"], ["met", "cleveland", "artic"], ["cleveland", "met"], ["cleveland", "met", "artic", "nga"]):
        configs.save(Config(art={"sources": chosen}))
        assert configs.load().art.sources == chosen
