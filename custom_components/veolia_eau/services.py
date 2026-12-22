"""Actions of the integration."""

from typing import Final

import probatio as vol
from homeassistant.const import ATTR_CONFIG_ENTRY_ID
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.service import async_get_config_entry

from .const import DOMAIN
from .coordinator import VeoliaEauConfigEntry

SERVICE_IMPORT_HISTORY: Final = "import_history"
_SCHEMA: Final = vol.Schema({vol.Optional(ATTR_CONFIG_ENTRY_ID): str})


async def _import_history(call: ServiceCall) -> None:
    """Import the whole history of a contract again."""
    entry: VeoliaEauConfigEntry = async_get_config_entry(
        call.hass, DOMAIN, call.data.get(ATTR_CONFIG_ENTRY_ID)
    )
    try:
        await entry.runtime_data.async_import_history()
    except ConfigEntryAuthFailed:
        entry.async_start_reauth(call.hass)
        raise


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions."""
    hass.services.async_register(
        DOMAIN, SERVICE_IMPORT_HISTORY, _import_history, schema=_SCHEMA
    )
