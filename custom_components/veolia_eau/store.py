"""Keep every reading ever received, across restarts.

Veolia may stop publishing old days: totals must not depend on it.
"""

from collections.abc import Iterable
from datetime import date
from typing import Any, Final

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .api import DailyReading
from .const import DOMAIN

_VERSION: Final = 1


class ReadingStore:
    """Readings of one config entry."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """Bind the store to an entry."""
        self._store: Store[dict[str, Any]] = Store(
            hass, _VERSION, f"{DOMAIN}.{entry_id}", private=True
        )

    async def load(self) -> list[DailyReading]:
        """Return the stored readings, empty the first time."""
        data = await self._store.async_load() or {"readings": []}
        return [
            DailyReading(date.fromisoformat(day), *values)
            for day, *values in data["readings"]
        ]

    async def save(self, readings: Iterable[DailyReading]) -> None:
        """Replace the stored readings."""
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
                ]
            }
        )

    async def remove(self) -> None:
        """Delete the file."""
        await self._store.async_remove()
