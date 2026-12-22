"""Sensors of a contract.

None has a state class: Veolia publishes days late, so statistics built from
these states would land on the wrong day. See statistics.py.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Final

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import DailyReading
from .const import DOMAIN
from .consumption import Consumption
from .coordinator import VeoliaEauConfigEntry, VeoliaEauCoordinator

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class VeoliaEauSensorDescription(SensorEntityDescription):
    """How to read a sensor from the consumption."""

    value: Callable[[Consumption], StateType | date]
    attributes: Callable[[Consumption], Mapping[str, Any]] = lambda _: {}


def _day(day: DailyReading | None) -> dict[str, Any]:
    if day is None:
        return {}
    return {"date": day.day.isoformat(), "estimated": day.estimated}


def _continuous_flow(data: Consumption) -> int | None:
    # Veolia leaves the field out when there is no continuous flow. An estimated
    # day says nothing about it, hence the last measured one.
    if (day := data.last_measured) is None:
        return None
    return day.continuous_litres or 0


SENSORS: Final = (
    VeoliaEauSensorDescription(
        key="index",
        translation_key="index",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        suggested_display_precision=3,
        value=lambda data: data.last_measured.index_m3 if data.last_measured else None,
        attributes=lambda data: _day(data.last_measured),
    ),
    VeoliaEauSensorDescription(
        key="daily",
        translation_key="daily",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        suggested_display_precision=0,
        value=lambda data: data.last_day.litres if data.last_day else None,
        attributes=lambda data: _day(data.last_day),
    ),
    VeoliaEauSensorDescription(
        key="monthly",
        translation_key="monthly",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        suggested_display_precision=2,
        value=Consumption.month_m3,
        attributes=lambda data: (
            {"month": f"{data.last_day.day:%Y-%m}"} if data.last_day else {}
        ),
    ),
    VeoliaEauSensorDescription(
        key="yearly",
        translation_key="yearly",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        suggested_display_precision=2,
        value=Consumption.year_m3,
        attributes=lambda data: (
            {"year": data.last_day.day.year} if data.last_day else {}
        ),
    ),
    VeoliaEauSensorDescription(
        key="last_reading",
        translation_key="last_reading",
        device_class=SensorDeviceClass.DATE,
        value=lambda data: data.last_day.day if data.last_day else None,
    ),
    VeoliaEauSensorDescription(
        key="price",
        translation_key="price",
        native_unit_of_measurement=f"EUR/{UnitOfVolume.CUBIC_METERS}",
        suggested_display_precision=2,
        value=lambda data: data.price_m3,
        attributes=lambda data: (
            {}
            if data.subscription is None
            else {"subscription_per_semester": data.subscription}
        ),
    ),
    VeoliaEauSensorDescription(
        key="continuous_flow",
        translation_key="continuous_flow",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        suggested_display_precision=0,
        value=_continuous_flow,
        attributes=lambda data: _day(data.last_measured),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VeoliaEauConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors of an entry."""
    async_add_entities(
        VeoliaEauSensor(entry.runtime_data, description) for description in SENSORS
    )


class VeoliaEauSensor(CoordinatorEntity[VeoliaEauCoordinator], SensorEntity):
    """A value read from the consumption."""

    _attr_has_entity_name = True
    entity_description: VeoliaEauSensorDescription

    def __init__(
        self,
        coordinator: VeoliaEauCoordinator,
        description: VeoliaEauSensorDescription,
    ) -> None:
        """Attach the sensor to the device of its contract."""
        super().__init__(coordinator)
        self.entity_description = description
        contract_id = coordinator.contract.id
        self._attr_unique_id = f"{contract_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, contract_id)},
            entry_type=DeviceEntryType.SERVICE,
            manufacturer="Veolia",
            name=f"Veolia Eau {contract_id}",
        )

    @property
    def native_value(self) -> StateType | date:
        """Return the current value."""
        return self.entity_description.value(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> Mapping[str, Any]:
        """Tell which day or period the value is about."""
        return self.entity_description.attributes(self.coordinator.data)
