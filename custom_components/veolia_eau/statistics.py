"""Publish the daily consumption and its cost as long-term statistics.

They are external statistics: only this integration writes to them, so each day
sits on its own date and no sensor state can disturb the totals.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from itertools import accumulate
from typing import Final

from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify
from homeassistant.util.unit_conversion import VolumeConverter

from .const import DOMAIN


@dataclass(frozen=True, slots=True)
class Series:
    """What tells one statistic from another."""

    key: str
    label: str
    unit: str
    unit_class: str | None


CONSUMPTION: Final = Series(
    "consumption", "", UnitOfVolume.LITERS, VolumeConverter.UNIT_CLASS
)
COST: Final = Series("cost", " (€)", "EUR", None)


def statistic_id(contract_id: str, series: Series) -> str:
    """Return the ID to select in the Energy dashboard."""
    return f"{DOMAIN}:{slugify(contract_id)}_{series.key}"


def build_rows(values: Iterable[tuple[date, float]]) -> list[StatisticData]:
    """Build one row per day, placed at the start of the local day."""
    values = list(values)
    totals = accumulate(value for _, value in values)
    return [
        StatisticData(
            start=dt_util.start_of_local_day(day), state=value, sum=round(total, 4)
        )
        for (day, value), total in zip(values, totals, strict=True)
    ]


def import_rows(
    hass: HomeAssistant, contract_id: str, series: Series, rows: list[StatisticData]
) -> None:
    """Write the rows, replacing those already stored for the same days."""
    async_add_external_statistics(
        hass,
        StatisticMetaData(
            source=DOMAIN,
            statistic_id=statistic_id(contract_id, series),
            name=f"Veolia Eau {contract_id}{series.label}",
            unit_of_measurement=series.unit,
            unit_class=series.unit_class,
            has_sum=True,
            mean_type=StatisticMeanType.NONE,
        ),
        rows,
    )
