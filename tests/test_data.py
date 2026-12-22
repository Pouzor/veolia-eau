"""From the Veolia responses to the sensors and the Energy dashboard."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.veolia_eau.const import DOMAIN
from tests.fake_veolia import CONTRACT_ID, cognito_error, daily_record
from tests.helpers import make_entry, setup_entry

PARIS = ZoneInfo("Europe/Paris")
STATISTIC = f"veolia_eau:{CONTRACT_ID}_consumption"
FIRST = date(2025, 5, 29)
USAGE = [300, 410, 520, 250, 330, 120, 280]


def record(position: int) -> dict:
    """Build the measured record of a day of USAGE."""
    index = round(10 + sum(USAGE[:position]) / 1000, 3)
    return daily_record(FIRST + timedelta(days=position), USAGE[position], index)


def without(*positions: int, count: int = len(USAGE)) -> list[dict]:
    """Build the published days, leaving some out."""
    return [record(n) for n in range(count) if n not in positions]


@pytest.fixture(autouse=True)
async def paris(hass: HomeAssistant, freezer):
    """Run in France, just after the last day of USAGE."""
    await hass.config.async_set_time_zone("Europe/Paris")
    freezer.move_to("2025-06-05T10:00:00+02:00")


async def daily_statistics(hass: HomeAssistant) -> dict[date, float]:
    """Read the statistic the way the Energy dashboard does."""
    await async_wait_recording_done(hass)
    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        dt_util.utc_from_timestamp(0),
        None,
        {STATISTIC},
        "day",
        None,
        {"change"},
    )
    return {
        datetime.fromtimestamp(row["start"], PARIS).date(): row["change"]
        for row in rows.get(STATISTIC, [])
    }


def expected(count: int = len(USAGE)) -> dict[date, float]:
    """Give the real consumption of each day."""
    return {FIRST + timedelta(days=n): USAGE[n] for n in range(count)}


async def refresh(hass: HomeAssistant, freezer) -> None:
    """Let the next scheduled refresh happen."""
    freezer.tick(timedelta(hours=6, minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_history_is_imported_at_setup(hass: HomeAssistant, veolia):
    """Every published day since the start of the contract, on its own date."""
    veolia.publish(*without())
    await setup_entry(hass, make_entry())
    assert await daily_statistics(hass) == expected()
    assert len(veolia.requested("journalieres")) == 2


async def test_rows_start_at_local_midnight(hass: HomeAssistant, veolia):
    """The original wrote them at midnight UTC."""
    veolia.publish(record(0))
    await setup_entry(hass, make_entry())
    await async_wait_recording_done(hass)
    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        dt_util.utc_from_timestamp(0),
        None,
        {STATISTIC},
        "hour",
        None,
        {"state", "sum"},
    )
    (row,) = rows[STATISTIC]
    assert datetime.fromtimestamp(row["start"], PARIS).isoformat() == (
        "2025-05-29T00:00:00+02:00"
    )
    assert (row["state"], row["sum"]) == (300, 300)


async def test_new_days_arrive_without_a_reload(hass: HomeAssistant, veolia, freezer):
    """The original only imported at startup."""
    veolia.publish(*without(count=5))
    await setup_entry(hass, make_entry())
    assert await daily_statistics(hass) == expected(5)

    veolia.publish(*without())
    await refresh(hass, freezer)
    assert await daily_statistics(hass) == expected()


async def test_alternating_responses_keep_the_totals(
    hass: HomeAssistant, veolia, freezer
):
    """Veolia drops the 1st or the 2nd of the month: no day is lost or negative."""
    veolia.publish(*without(4))
    await setup_entry(hass, make_entry())
    assert await daily_statistics(hass) == expected()
    for hidden in (3, 4, 3):
        veolia.publish(*without(hidden))
        await refresh(hass, freezer)
        assert await daily_statistics(hass) == expected()


async def test_restart_with_less_history(hass: HomeAssistant, veolia):
    """Days Veolia no longer publishes still count, and are not asked again."""
    veolia.publish(*without())
    entry = make_entry()
    await setup_entry(hass, entry)
    await hass.config_entries.async_unload(entry.entry_id)

    veolia.publish(*without(0, 1, 2, 3))
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert await daily_statistics(hass) == expected()
    assert entry.runtime_data.data.year_m3() == sum(USAGE) / 1000


async def test_unchanged_data_is_not_imported_again(
    hass: HomeAssistant, veolia, freezer, monkeypatch
):
    """Most refreshes bring nothing new."""
    veolia.publish(*without())
    await setup_entry(hass, make_entry())
    monkeypatch.setattr(
        "custom_components.veolia_eau.coordinator.import_rows",
        lambda *_: pytest.fail("imported again"),
    )
    await refresh(hass, freezer)


async def test_import_history_action(hass: HomeAssistant, veolia):
    """It repairs a statistic that was deleted."""
    veolia.publish(*without())
    await setup_entry(hass, make_entry())
    await async_wait_recording_done(hass)
    get_instance(hass).async_clear_statistics([STATISTIC])
    assert await daily_statistics(hass) == {}

    await hass.services.async_call(DOMAIN, "import_history", {}, blocking=True)
    assert await daily_statistics(hass) == expected()


async def test_import_history_failures(hass: HomeAssistant, veolia, no_wait):
    """The user learns why, and is asked to sign in only when it helps."""
    veolia.publish(*without())
    entry = make_entry()
    await setup_entry(hass, entry)

    veolia.reject_all_tokens = True
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(DOMAIN, "import_history", {}, blocking=True)
    assert not hass.config_entries.flow.async_progress()

    veolia.valid_tokens.clear()
    veolia.refresh_error = veolia.sign_in_error = cognito_error(
        "NotAuthorizedException"
    )
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN,
            "import_history",
            {"config_entry_id": entry.entry_id},
            blocking=True,
        )
    await hass.async_block_till_done()
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == SOURCE_REAUTH


async def test_outage_then_recovery(hass: HomeAssistant, veolia, freezer):
    """Sensors come back by themselves, without a new sign-in."""
    veolia.publish(*without())
    await setup_entry(hass, make_entry())
    entity_id = f"sensor.veolia_eau_{CONTRACT_ID}_last_daily_consumption"

    veolia.reject_all_tokens = True
    await refresh(hass, freezer)
    assert hass.states.get(entity_id).state == "unavailable"
    assert not hass.config_entries.flow.async_progress()

    veolia.reject_all_tokens = False
    await refresh(hass, freezer)
    assert hass.states.get(entity_id).state == "280"


async def test_sensors(hass: HomeAssistant, veolia):
    """Each value tells which day or period it is about."""
    leak = record(5) | {"ecoulement": {"litre": 48.0}}
    estimated = record(6) | {"fiabilite_index": "E"}
    veolia.publish(*without(3, count=5), leak, estimated)
    await setup_entry(hass, make_entry())

    def read(name: str) -> tuple[str, dict]:
        state = hass.states.get(f"sensor.veolia_eau_{CONTRACT_ID}_{name}")
        assert "state_class" not in state.attributes
        kept = ("date", "estimated", "month", "year")
        return state.state, {
            k: state.attributes[k] for k in kept if k in state.attributes
        }

    measured = {"date": "2025-06-03", "estimated": False}
    assert read("meter_index") == ("11.81", measured)
    assert read("continuous_flow") == ("48", measured)
    assert read("last_daily_consumption") == (
        "280",
        {"date": "2025-06-04", "estimated": True},
    )
    assert read("monthly_consumption") == ("0.98", {"month": "2025-06"})
    assert read("yearly_consumption") == ("2.21", {"year": 2025})
    assert read("last_reading") == ("2025-06-04", {})


async def test_sensors_without_any_day(hass: HomeAssistant, veolia):
    """A contract without daily data loads, with unknown values."""
    veolia.publish()
    await setup_entry(hass, make_entry())
    states = hass.states.async_all("sensor")
    assert len(states) == 6
    assert {state.state for state in states} == {"unknown"}
    assert await daily_statistics(hass) == {}
