"""Refresh the readings and publish them."""

import logging
from collections.abc import Awaitable
from datetime import date, timedelta
from typing import Final

from homeassistant.components.recorder.models import StatisticData
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util import dt as dt_util

from .api import (
    PORTALS,
    Authenticator,
    Contract,
    DailyReading,
    VeoliaAuthError,
    VeoliaClient,
    VeoliaError,
)
from .const import CONF_CONTRACT, CONF_PORTAL, CONF_REFRESH_TOKEN, DOMAIN
from .consumption import Consumption, complete_days, merge_readings
from .statistics import build_rows, import_rows
from .store import ReadingStore

_LOGGER = logging.getLogger(__name__)

_INTERVAL: Final = timedelta(hours=6)

type VeoliaEauConfigEntry = ConfigEntry[VeoliaEauCoordinator]


class VeoliaEauCoordinator(DataUpdateCoordinator[Consumption]):
    """Read a contract every few hours."""

    config_entry: VeoliaEauConfigEntry
    contract: Contract

    def __init__(self, hass: HomeAssistant, entry: VeoliaEauConfigEntry) -> None:
        """Prepare the client from the entry."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=_INTERVAL,
        )
        session = async_get_clientsession(hass)
        portal = PORTALS[entry.data[CONF_PORTAL]]
        self._auth = Authenticator(
            session,
            portal,
            entry.data[CONF_USERNAME],
            entry.data[CONF_PASSWORD],
            entry.data[CONF_REFRESH_TOKEN],
        )
        self._client = VeoliaClient(session, portal, self._auth)
        self._store = ReadingStore(hass, entry.entry_id)
        self._readings: list[DailyReading] = []
        self._imported: list[StatisticData] = []

    @property
    def readings(self) -> tuple[DailyReading, ...]:
        """Every reading received so far, holes included."""
        return tuple(self._readings)

    async def async_import_history(self) -> None:
        """Read everything Veolia publishes again and rewrite the statistic."""
        await self._async_read(self.contract.start)
        self._imported = []
        self.async_set_updated_data(self._publish())

    async def _async_setup(self) -> None:
        """Load what does not change between two refreshes."""
        self._readings = await self._store.load()
        self.contract = await self._async_call(
            self._client.contract(self.config_entry.data[CONF_CONTRACT])
        )

    async def _async_update_data(self) -> Consumption:
        """Read the recent days, or the whole contract the first time."""
        start = self.contract.start
        if self._readings:
            start = _previous_month(self._readings[-1].day)
        await self._async_read(start)
        return self._publish()

    async def _async_read(self, start: date) -> None:
        """Add the days published since a date to the known readings."""
        new = await self._async_call(
            self._client.daily(self.contract, start, dt_util.now().date())
        )
        readings = merge_readings(self._readings, new)
        if readings != self._readings:
            self._readings = readings
            await self._store.save(readings)

    def _publish(self) -> Consumption:
        """Complete the days and import them if anything changed."""
        consumption = Consumption(tuple(complete_days(self._readings)))
        rows = build_rows(consumption.days)
        if rows != self._imported:
            _LOGGER.debug("Importing %s days", len(rows))
            import_rows(self.hass, self.contract.id, rows)
            self._imported = rows
        return consumption

    async def _async_call[T](self, call: Awaitable[T]) -> T:
        """Run a client call, translating its errors for Home Assistant."""
        try:
            return await call
        except VeoliaAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from err
        except VeoliaError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        finally:
            self._keep_refresh_token()

    def _keep_refresh_token(self) -> None:
        """Store a new refresh token, so that a restart needs no password."""
        token = self._auth.refresh_token
        data = self.config_entry.data
        if token is not None and token != data[CONF_REFRESH_TOKEN]:
            self.hass.config_entries.async_update_entry(
                self.config_entry, data={**data, CONF_REFRESH_TOKEN: token}
            )


def _previous_month(day: date) -> date:
    """Return the first day of the month before a date.

    Veolia corrects its estimates for a while after publishing them.
    """
    return (day.replace(day=1) - timedelta(days=1)).replace(day=1)
