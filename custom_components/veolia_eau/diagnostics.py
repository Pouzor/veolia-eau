"""Diagnostics to attach to a bug report.

Built from a list of what is included, not of what is hidden: a new field
cannot leak by mistake.
"""

from collections import Counter
from dataclasses import asdict
from typing import Any, Final

from homeassistant.core import HomeAssistant

from .const import CONF_PORTAL, CONF_PRICE
from .coordinator import VeoliaEauConfigEntry

_RECENT_DAYS: Final = 31


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: VeoliaEauConfigEntry
) -> dict[str, Any]:
    """Describe an entry without identifying its owner."""
    coordinator = entry.runtime_data
    published = {reading.day for reading in coordinator.readings}
    days = coordinator.data.days
    return {
        "portal": entry.data[CONF_PORTAL],
        "contract_start": coordinator.contract.start.isoformat(),
        "last_update_success": coordinator.last_update_success,
        "last_error": type(coordinator.last_exception).__name__,
        "price_chosen_by_user": CONF_PRICE in entry.options,
        "price_published_by_veolia": coordinator.tariff is not None,
        "days_published": Counter(
            f"{day.day:%Y-%m}" for day in days if day.day in published
        ),
        "days_deduced": Counter(
            f"{day.day:%Y-%m}" for day in days if day.day not in published
        ),
        "recent_days": [
            {**asdict(day), "day": day.day.isoformat()} for day in days[-_RECENT_DAYS:]
        ],
    }
