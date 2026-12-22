"""Cost of the consumption."""

from datetime import date

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.veolia_eau.cost import (
    ALWAYS,
    PriceChange,
    change_price,
    day_cost,
)
from custom_components.veolia_eau.diagnostics import (
    async_get_config_entry_diagnostics,
)
from tests.fake_veolia import CONTRACT_ID, daily_record
from tests.helpers import daily_statistics, make_entry, refresh, setup_entry

COST = f"veolia_eau:{CONTRACT_ID}_cost"
PRICE = f"sensor.veolia_eau_{CONTRACT_ID}_price_of_water"
COMMUNE = "42/1"
TODAY = date(2025, 6, 3)
BEFORE = [
    daily_record(date(2025, 6, 1), 100, 1.0),
    daily_record(date(2025, 6, 2), 300, 1.1),
]
AFTER = daily_record(TODAY, 200, 1.4)


@pytest.fixture(autouse=True)
async def published(hass: HomeAssistant, veolia, freezer):
    """Publish two days before today."""
    await hass.config.async_set_time_zone("Europe/Paris")
    freezer.move_to("2025-06-03T10:00:00+02:00")
    veolia.publish(*BEFORE)


async def costs(hass: HomeAssistant) -> list[float]:
    """Read the cost of each day."""
    return [round(c, 4) for c in (await daily_statistics(hass, COST)).values()]


async def configure(hass: HomeAssistant, entry, **user_input):
    """Submit the options."""
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input
    )
    await hass.async_block_till_done()
    return result


def test_first_price_covers_everything():
    """There is no older price to use."""
    assert change_price([], 4.0, TODAY) == [PriceChange(ALWAYS, 4.0)]


def test_prices_follow_each_other():
    """A change keeps the past, a repeated price changes nothing."""
    prices = change_price([PriceChange(ALWAYS, 4.0)], 5.0, TODAY)
    assert prices == [PriceChange(ALWAYS, 4.0), PriceChange(TODAY, 5.0)]
    assert change_price(prices, 5.0, date(2025, 7, 1)) == prices
    assert change_price(prices, 6.0, TODAY) == [prices[0], PriceChange(TODAY, 6.0)]
    assert change_price(prices, 4.0, TODAY) == prices[:1]
    assert change_price(prices, 6.0, ALWAYS) == [PriceChange(ALWAYS, 6.0)]
    assert day_cost(prices, date(2025, 6, 2), 1000) == 4.0
    assert day_cost(prices, TODAY, 1000) == 5.0


async def test_price_of_the_commune(hass: HomeAssistant, veolia, freezer):
    """History uses the current price; a new one only counts from then on."""
    veolia.tariff(COMMUNE, 4.0)
    entry = make_entry(commune=COMMUNE)
    await setup_entry(hass, entry)
    assert await costs(hass) == [0.4, 1.2]
    state = hass.states.get(PRICE)
    assert state.state == "4.0"
    assert state.attributes["subscription_per_semester"] == 48.5

    veolia.tariff(COMMUNE, 5.0)
    veolia.publish(*BEFORE, AFTER)
    await refresh(hass, freezer)
    assert await costs(hass) == [0.4, 1.2, 1.0]
    assert hass.states.get(PRICE).state == "5.0"

    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert await costs(hass) == [0.4, 1.2, 1.0]


async def test_tariff_outage_keeps_the_price(hass: HomeAssistant, veolia, no_wait):
    """The consumption still arrives."""
    veolia.tariff(COMMUNE, 4.0)
    entry = make_entry(commune=COMMUNE)
    await setup_entry(hass, entry)

    veolia.tariff_status = 503
    veolia.publish(*BEFORE, AFTER)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert await costs(hass) == [0.4, 1.2, 0.8]


async def test_no_price_no_cost(hass: HomeAssistant, veolia):
    """Nothing is invented for a commune without tariff."""
    veolia.tariff(COMMUNE, None)
    entry = make_entry(commune=COMMUNE)
    await setup_entry(hass, entry)
    assert await costs(hass) == []
    assert hass.states.get(PRICE).state == "unknown"

    result = await configure(hass, entry, whole_history=False)
    assert result["errors"] == {"price": "no_tariff"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"price": 3.0, "whole_history": False}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert await costs(hass) == [0.3, 0.9]


async def test_chosen_price(hass: HomeAssistant, veolia, freezer):
    """It wins over Veolia's, from today or for the whole history."""
    veolia.tariff(COMMUNE, 4.0)
    veolia.publish(*BEFORE, AFTER)
    entry = make_entry(commune=COMMUNE)
    await setup_entry(hass, entry)

    await configure(hass, entry, price=10.0, whole_history=False)
    assert entry.options == {"price": 10.0}
    assert await costs(hass) == [0.4, 1.2, 2.0]
    await refresh(hass, freezer)
    assert await costs(hass) == [0.4, 1.2, 2.0]

    # The options do not change here: the history must be rewritten anyway.
    await configure(hass, entry, price=10.0, whole_history=True)
    assert await costs(hass) == [1.0, 3.0, 2.0]

    await configure(hass, entry, whole_history=True)
    assert entry.options == {}
    assert await costs(hass) == [0.4, 1.2, 0.8]


async def test_options_need_a_running_entry(hass: HomeAssistant):
    """The form cannot work without the coordinator."""
    entry = make_entry()
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "not_loaded")


async def test_diagnostics_tell_where_the_price_comes_from(hass: HomeAssistant, veolia):
    """The price itself could give the area away."""
    veolia.tariff(COMMUNE, 4.0)
    entry = make_entry(commune=COMMUNE)
    await setup_entry(hass, entry)
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["price_chosen_by_user"] is False
    assert result["price_published_by_veolia"] is True
    assert "price_m3" not in result
