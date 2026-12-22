"""Refresh the readings and publish them."""

import logging
from collections.abc import Awaitable, Sequence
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
    Tariff,
    VeoliaAuthError,
    VeoliaClient,
    VeoliaError,
    find_tariff,
)
from .const import (
    CONF_COMMUNE,
    CONF_CONTRACT,
    CONF_PORTAL,
    CONF_PRICE,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)
from .consumption import Consumption, complete_days, merge_readings
from .cost import ALWAYS, PriceChange, change_price, day_cost
from .statistics import CONSUMPTION, COST, Series, build_rows, import_rows
from .store import HistoryStore

_LOGGER = logging.getLogger(__name__)

_INTERVAL: Final = timedelta(hours=6)

type VeoliaEauConfigEntry = ConfigEntry[VeoliaEauCoordinator]


class VeoliaEauCoordinator(DataUpdateCoordinator[Consumption]):
    """Read a contract every few hours."""

    config_entry: VeoliaEauConfigEntry
    contract: Contract
    tariff: Tariff | None = None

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
        self._store = HistoryStore(hass, entry.entry_id)
        self._readings: list[DailyReading] = []
        self._prices: list[PriceChange] = []
        self._imported: dict[Series, list[StatisticData]] = {}

    @property
    def readings(self) -> tuple[DailyReading, ...]:
        """Every reading received so far, holes included."""
        return tuple(self._readings)

    async def async_import_history(self) -> None:
        """Read everything Veolia publishes again and rewrite the statistics."""
        await self._async_read(self.contract.start)
        self._imported = {}
        self.async_set_updated_data(self._publish())

    async def async_set_price(
        self, price: float | None, *, whole_history: bool
    ) -> None:
        """Use a price chosen by the user, or the one of Veolia if None."""
        if price is None and self.tariff is not None:
            price = self.tariff.price_m3
        await self._async_apply_price(price, ALWAYS if whole_history else _today())
        self.async_set_updated_data(self._publish())

    async def _async_setup(self) -> None:
        """Load what does not change between two refreshes."""
        self._readings, self._prices = await self._store.load()
        self.contract = await self._async_call(
            self._client.contract(self.config_entry.data[CONF_CONTRACT])
        )

    async def _async_update_data(self) -> Consumption:
        """Read the recent days, or the whole contract the first time."""
        start = self.contract.start
        if self._readings:
            start = _previous_month(self._readings[-1].day)
        await self._async_read(start)
        await self._async_refresh_price()
        return self._publish()

    async def _async_refresh_price(self) -> None:
        """Follow the tariff of the commune, unless the user chose a price."""
        if commune := self.config_entry.data.get(CONF_COMMUNE):
            try:
                self.tariff = await find_tariff(
                    async_get_clientsession(self.hass), commune
                )
            except VeoliaError as err:
                # The consumption matters more: keep the last known price.
                _LOGGER.debug("Tariff not updated: %s", err)
        price = self.config_entry.options.get(CONF_PRICE)
        if price is None and self.tariff is not None:
            price = self.tariff.price_m3
        await self._async_apply_price(price, _today())

    async def _async_apply_price(self, price: float | None, since: date) -> None:
        if price is None:
            return
        prices = change_price(self._prices, price, since)
        if prices != self._prices:
            self._prices = prices
            await self._store.save(self._readings, prices)

    async def _async_read(self, start: date) -> None:
        """Add the days published since a date to the known readings."""
        new = await self._async_call(self._client.daily(self.contract, start, _today()))
        readings = merge_readings(self._readings, new)
        if readings != self._readings:
            self._readings = readings
            await self._store.save(readings, self._prices)

    def _publish(self) -> Consumption:
        """Complete the days and import what changed."""
        days = tuple(complete_days(self._readings))
        known = [(day.day, day.litres) for day in days if day.litres is not None]
        self._import(CONSUMPTION, known)
        if self._prices:
            self._import(
                COST,
                [(day, day_cost(self._prices, day, litres)) for day, litres in known],
            )
        return Consumption(
            days,
            price_m3=self._prices[-1].price if self._prices else None,
            subscription=self.tariff.subscription if self.tariff else None,
        )

    def _import(self, series: Series, values: Sequence[tuple[date, float]]) -> None:
        rows = build_rows(values)
        if rows != self._imported.get(series, []):
            _LOGGER.debug("Importing %s days of %s", len(rows), series.key)
            import_rows(self.hass, self.contract.id, series, rows)
            self._imported[series] = rows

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


def _today() -> date:
    return dt_util.now().date()


def _previous_month(day: date) -> date:
    """Return the first day of the month before a date.

    Veolia corrects its estimates for a while after publishing them.
    """
    return (day.replace(day=1) - timedelta(days=1)).replace(day=1)
