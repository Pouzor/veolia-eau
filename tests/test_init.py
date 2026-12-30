"""Setup and unload of a config entry."""

import pytest
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant

from tests.fake_veolia import CONTRACT_ID, START, cognito_error, daily_record
from tests.helpers import make_entry, setup_entry


@pytest.fixture(autouse=True)
def published(veolia):
    """Publish nothing: these tests are about the entry."""
    veolia.publish()


async def test_setup_and_unload(hass: HomeAssistant, veolia):
    """An entry loads its contract, then unloads cleanly."""
    entry = make_entry()
    await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.contract.id == CONTRACT_ID
    assert entry.runtime_data.contract.start == START
    assert entry.runtime_data.data.last_day is None
    assert veolia.sign_ins == ["REFRESH_TOKEN_AUTH"]
    assert entry.data["refresh_token"] == "stored-refresh"

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_new_refresh_token_is_stored(hass: HomeAssistant, veolia):
    """The next restart must not need the password."""
    veolia.refresh_error = cognito_error("NotAuthorizedException")
    entry = make_entry()
    await setup_entry(hass, entry)
    assert entry.data["refresh_token"] == "secret-refresh"


@pytest.mark.parametrize("challenge", [None, "SMS_MFA"])
async def test_refused_sign_in_asks_to_sign_in_again(
    hass: HomeAssistant, veolia, challenge
):
    """A wrong password and a requested code both need the user."""
    veolia.refresh_error = cognito_error("NotAuthorizedException")
    veolia.challenge = challenge
    entry = make_entry(**({} if challenge else {"password": "old"}))
    await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert [
        flow["context"]["source"] for flow in hass.config_entries.flow.async_progress()
    ] == [SOURCE_REAUTH]


async def test_unavailable_portal_is_retried(hass: HomeAssistant, veolia, no_wait):
    """An outage must not ask for the credentials."""
    veolia.rejection = 503
    veolia.reject_all_tokens = True
    entry = make_entry()
    await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert not hass.config_entries.flow.async_progress()


async def test_expired_access_does_not_stop_the_readings(hass: HomeAssistant, veolia):
    """Neither a restart nor a refresh needs the user to sign in again."""
    veolia.publish(daily_record(START, 100, 1.0))
    veolia.access_expired = True
    entry = make_entry()
    await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.LOADED

    veolia.access_expired = veolia.consumption_expired = True
    await entry.runtime_data.async_refresh()
    assert entry.runtime_data.last_update_success
    assert entry.runtime_data.data.last_day.day == START


async def test_removing_an_entry_deletes_its_readings(
    hass: HomeAssistant, veolia, hass_storage
):
    """Nothing is left behind on the disk."""
    veolia.publish(daily_record(START, 100, 1.0))
    entry = make_entry()
    await setup_entry(hass, entry)
    assert f"veolia_eau.{entry.entry_id}" in hass_storage
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert f"veolia_eau.{entry.entry_id}" not in hass_storage
