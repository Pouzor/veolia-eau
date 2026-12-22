"""Keep every reading and price ever received, across restarts.

Veolia may stop publishing old days, and only gives the current price: totals
must not depend on it.
"""

from collections.abc import Iterable
from datetime import date
from typing import Any, Final

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .api import DailyReading
from .const import DOMAIN
from .cost import PriceChange

_VERSION: Final = 1


class HistoryStore:
    """Readings and prices of one config entry."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """Bind the store to an entry."""
        self._store: Store[dict[str, Any]] = Store(
            hass, _VERSION, f"{DOMAIN}.{entry_id}", private=True
        )

    async def load(self) -> tuple[list[DailyReading], list[PriceChange]]:
        """Return the stored readings and prices, empty the first time."""
        data = await self._store.async_load() or {}
        return (
            [
                DailyReading(date.fromisoformat(day), *values)
                for day, *values in data.get("readings", [])
            ],
            [
                PriceChange(date.fromisoformat(since), price)
                for since, price in data.get("prices", [])
            ],
        )

    async def save(
        self, readings: Iterable[DailyReading], prices: Iterable[PriceChange]
    ) -> None:
        """Replace what is stored."""
        await self._store.async_save(
            {
                "readings": [
                    [
                        reading.day.isoformat(),
                        reading.litres,
                        reading.index_m3,
                        reading.estimated,
                        reading.continuous_litres,
                    ]
                    for reading in readings
                ],
                "prices": [[since.isoformat(), price] for since, price in prices],
            }
        )

    async def remove(self) -> None:
        """Delete the file."""
        await self._store.async_remove()
