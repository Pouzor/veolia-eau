"""Setup and unload of a config entry."""

import pytest
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant

from tests.fake_veolia import CONTRACT_ID, START, cognito_error
from tests.helpers import make_entry


async def _setup(hass: HomeAssistant, entry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_setup_and_unload(hass: HomeAssistant, veolia):
    """An entry loads its contract, then unloads cleanly."""
    entry = make_entry()
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.contract.id == CONTRACT_ID
    assert entry.runtime_data.contract.start == START
    assert veolia.sign_ins == ["REFRESH_TOKEN_AUTH"]
    assert entry.data["refresh_token"] == "stored-refresh"

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_new_refresh_token_is_stored(hass: HomeAssistant, veolia):
    """The next restart must not need the password."""
    veolia.refresh_error = cognito_error("NotAuthorizedException")
    entry = make_entry()
    await _setup(hass, entry)
    assert entry.data["refresh_token"] == "secret-refresh"


@pytest.mark.parametrize("challenge", [None, "SMS_MFA"])
async def test_refused_sign_in_asks_to_sign_in_again(
    hass: HomeAssistant, veolia, challenge
):
    """A wrong password and a requested code both need the user."""
    veolia.refresh_error = cognito_error("NotAuthorizedException")
    veolia.challenge = challenge
    entry = make_entry(**({} if challenge else {"password": "old"}))
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert [
        flow["context"]["source"] for flow in hass.config_entries.flow.async_progress()
    ] == [SOURCE_REAUTH]


async def test_unavailable_portal_is_retried(hass: HomeAssistant, veolia, no_wait):
    """An outage must not ask for the credentials."""
    veolia.rejection = 503
    veolia.reject_all_tokens = True
    entry = make_entry()
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert not hass.config_entries.flow.async_progress()
