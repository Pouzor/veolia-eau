"""Publish the daily consumption as a long-term statistic.

It is an external statistic: only this integration writes to it, so each day
sits on its own date and no sensor state can disturb the totals.
"""

from collections.abc import Iterable
from itertools import accumulate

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

from .api import DailyReading
from .const import DOMAIN


def statistic_id(contract_id: str) -> str:
    """Return the ID to select in the Energy dashboard."""
    return f"{DOMAIN}:{slugify(contract_id)}_consumption"


def build_rows(days: Iterable[DailyReading]) -> list[StatisticData]:
    """Build one row per known day, placed at the start of the local day."""
    known = [(day.day, day.litres) for day in days if day.litres is not None]
    totals = accumulate(litres for _, litres in known)
    return [
        StatisticData(start=dt_util.start_of_local_day(day), state=litres, sum=total)
        for (day, litres), total in zip(known, totals, strict=True)
    ]


def import_rows(
    hass: HomeAssistant, contract_id: str, rows: list[StatisticData]
) -> None:
    """Write the rows, replacing those already stored for the same days."""
    async_add_external_statistics(
        hass,
        StatisticMetaData(
            source=DOMAIN,
            statistic_id=statistic_id(contract_id),
            name=f"Veolia Eau {contract_id}",
            unit_of_measurement=UnitOfVolume.LITERS,
            unit_class=VolumeConverter.UNIT_CLASS,
            has_sum=True,
            mean_type=StatisticMeanType.NONE,
        ),
        rows,
    )
