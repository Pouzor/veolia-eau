"""The Veolia Eau integration."""

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    PORTALS,
    Authenticator,
    Contract,
    VeoliaAuthError,
    VeoliaClient,
    VeoliaError,
)
from .const import (
    CONF_CONTRACT,
    CONF_PORTAL,
    CONF_REFRESH_TOKEN,
    DOMAIN,
    PLATFORMS,
)


@dataclass(frozen=True, slots=True)
class VeoliaEauData:
    """What a loaded entry works with."""

    client: VeoliaClient
    contract: Contract


type VeoliaEauConfigEntry = ConfigEntry[VeoliaEauData]


async def async_setup_entry(hass: HomeAssistant, entry: VeoliaEauConfigEntry) -> bool:
    """Set up Veolia Eau from a config entry."""
    session = async_get_clientsession(hass)
    portal = PORTALS[entry.data[CONF_PORTAL]]
    auth = Authenticator(
        session,
        portal,
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        entry.data[CONF_REFRESH_TOKEN],
    )
    client = VeoliaClient(session, portal, auth)
    try:
        contract = await client.contract(entry.data[CONF_CONTRACT])
    except VeoliaAuthError as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="auth_failed"
        ) from err
    except VeoliaError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="update_failed",
            translation_placeholders={"error": str(err)},
        ) from err

    if auth.refresh_token != entry.data[CONF_REFRESH_TOKEN]:
        # Without it, the next restart would sign in with the password again
        # and could be asked for a code.
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_REFRESH_TOKEN: auth.refresh_token}
        )
    entry.runtime_data = VeoliaEauData(client, contract)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: VeoliaEauConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
