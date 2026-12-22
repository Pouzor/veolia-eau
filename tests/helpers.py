"""Shared builders and readers."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.veolia_eau.const import DOMAIN
from tests.fake_veolia import CONTRACT_ID, PASSWORD, USERNAME

PARIS = ZoneInfo("Europe/Paris")


def make_entry(**data: str | None) -> MockConfigEntry:
    """Build an entry as the config flow creates it."""
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=CONTRACT_ID,
        data={
            "portal": "eau.veolia.fr",
            "contract": CONTRACT_ID,
            "username": USERNAME,
            "password": PASSWORD,
            "refresh_token": "stored-refresh",
            **data,
        },
    )


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Load an entry."""
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def daily_statistics(hass: HomeAssistant, statistic: str) -> dict[date, float]:
    """Read a statistic the way the Energy dashboard does."""
    await async_wait_recording_done(hass)
    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        dt_util.utc_from_timestamp(0),
        None,
        {statistic},
        "day",
        None,
        {"change"},
    )
    return {
        datetime.fromtimestamp(row["start"], PARIS).date(): row["change"]
        for row in rows.get(statistic, [])
    }


async def refresh(hass: HomeAssistant, freezer) -> None:
    """Let the next scheduled refresh happen."""
    freezer.tick(timedelta(hours=6, minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
