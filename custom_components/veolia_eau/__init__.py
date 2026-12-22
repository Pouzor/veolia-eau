"""The Veolia Eau integration."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, PLATFORMS
from .coordinator import VeoliaEauConfigEntry, VeoliaEauCoordinator
from .services import async_setup_services
from .store import ReadingStore

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions, available even when no entry is loaded."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: VeoliaEauConfigEntry) -> bool:
    """Set up Veolia Eau from a config entry."""
    coordinator = VeoliaEauCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: VeoliaEauConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: VeoliaEauConfigEntry) -> None:
    """Delete the stored readings; the statistic stays, it is the user's history."""
    await ReadingStore(hass, entry.entry_id).remove()
