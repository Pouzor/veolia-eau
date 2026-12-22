"""Rebuild the days Veolia leaves out of its responses.

Responses have holes. Some are long, when the meter stopped reporting. Others
are systematic: the first day of a month is missing, or the second one instead,
depending on when the request is made.

The meter index settles it. Between two measured readings, the index tells how
much water was used, so whatever the published days do not explain was used
during the missing ones.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import pairwise

from .api import DailyReading


@dataclass(frozen=True, slots=True)
class Consumption:
    """Completed days of a contract, in order, and what sensors show of them."""

    days: tuple[DailyReading, ...]
    price_m3: float | None = None
    subscription: float | None = None

    @property
    def last_day(self) -> DailyReading | None:
        """The last day with a known consumption."""
        return next((d for d in reversed(self.days) if d.litres is not None), None)

    @property
    def last_measured(self) -> DailyReading | None:
        """The last day really read on the meter."""
        return next(
            (
                day
                for day in reversed(self.days)
                if day.index_m3 is not None
                and day.litres is not None
                and not day.estimated
            ),
            None,
        )

    def month_m3(self) -> float | None:
        """Total of the month of the last known day."""
        if (last := self.last_day) is None:
            return None
        return self._total(last.day.replace(day=1))

    def year_m3(self) -> float | None:
        """Total of the year of the last known day."""
        if (last := self.last_day) is None:
            return None
        return self._total(last.day.replace(month=1, day=1))

    def _total(self, since: date) -> float:
        return sum(day.litres or 0 for day in self.days if day.day >= since) / 1000


def merge_readings(
    known: Iterable[DailyReading], new: Iterable[DailyReading]
) -> list[DailyReading]:
    """Update the known readings, in order.

    A day missing from the new readings, or present without a consumption, never
    removes a known one: responses have holes that move.
    """
    days = {reading.day: reading for reading in known}
    for reading in new:
        if reading.litres is not None or reading.day not in days:
            days[reading.day] = reading
    return [days[day] for day in sorted(days)]


def complete_days(readings: Iterable[DailyReading]) -> list[DailyReading]:
    """Return the readings with the missing days deduced from the index.

    A single missing day gets its exact consumption. Over several days only the
    total is known: it is spread evenly. Deduced days are marked as estimated
    and carry no index. Days that cannot be deduced stay missing.
    """
    days = {reading.day: reading for reading in readings}
    # The index of an estimated day is frozen at the last measured value.
    anchors = [
        (reading.day, reading.index_m3)
        for reading in sorted(days.values(), key=lambda reading: reading.day)
        if reading.index_m3 is not None and not reading.estimated
    ]
    for (start, first_index), (end, last_index) in pairwise(anchors):
        used = round((last_index - first_index) * 1000)
        missing: list[date] = []
        for day in _span(start, end):
            reading = days.get(day)
            if reading is None or reading.litres is None:
                missing.append(day)
            else:
                used -= reading.litres
        # A negative rest means the meter was replaced: nothing to deduce.
        if missing and used >= 0:
            for day, litres in zip(missing, _split(used, len(missing)), strict=True):
                days[day] = DailyReading(day, litres, None, estimated=True)
    return [days[day] for day in sorted(days)]


def _span(start: date, end: date) -> Iterator[date]:
    """Yield the days from start included to end excluded."""
    for offset in range((end - start).days):
        yield start + timedelta(days=offset)


def _split(total: int, parts: int) -> Iterator[int]:
    """Split a total into nearly equal integers that add up to it."""
    share, rest = divmod(total, parts)
    for position in range(parts):
        yield share + (position < rest)
