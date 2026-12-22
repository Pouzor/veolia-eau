"""Missing days are deduced from the meter index."""

from datetime import date, timedelta

import pytest

from custom_components.veolia_eau.api import DailyReading
from custom_components.veolia_eau.consumption import complete_days

FIRST = date(2026, 6, 29)
USAGE = [300, 410, 520, 250, 330, 120]


def _published(*skipped: int) -> list[DailyReading]:
    """Build measured days, leaving some out like Veolia does."""
    return [
        DailyReading(
            FIRST + timedelta(days=n),
            litres,
            round(10 + sum(USAGE[:n]) / 1000, 3),
            estimated=False,
        )
        for n, litres in enumerate(USAGE)
        if n not in skipped
    ]


def _litres(days: list[DailyReading]) -> list[int | None]:
    return [day.litres for day in days]


def test_complete_response_is_unchanged():
    """Nothing to deduce, whatever the order."""
    assert complete_days(_published()[::-1]) == _published()


@pytest.mark.parametrize("skipped", [2, 3])
def test_both_variants_of_a_month_give_the_same_days(skipped):
    """Veolia drops the 1st or the 2nd of the month: both lead to one result.

    Mixing the two is what made days disappear or turn negative.
    """
    days = complete_days(_published(skipped))
    assert _litres(days) == USAGE
    assert days[skipped] == DailyReading(
        FIRST + timedelta(days=skipped), USAGE[skipped], None, estimated=True
    )


def test_long_hole_is_spread_and_keeps_the_total():
    """Only the total of the hole is known."""
    days = complete_days(_published(1, 2, 3))
    assert _litres(days) == [300, 394, 393, 393, 330, 120]
    assert sum(_litres(days)) == sum(USAGE)


def test_hole_next_to_estimated_days():
    """An estimated day has a frozen index: it cannot be an anchor."""
    days = _published(2)
    frozen = DailyReading(FIRST + timedelta(days=3), 250, days[1].index_m3, True)
    days[2] = frozen
    assert _litres(complete_days(days)) == USAGE


def test_day_published_without_consumption_is_deduced():
    """An empty day is a missing day."""
    days = _published()
    days[2] = DailyReading(days[2].day, None, None, estimated=False)
    assert _litres(complete_days(days)) == USAGE


def test_replaced_meter_deduces_nothing():
    """The index restarts from zero: the difference means nothing."""
    days = [*_published(3), DailyReading(date(2026, 7, 8), 100, 0.2, estimated=False)]
    result = complete_days(days)
    assert [day.day for day in result][-2:] == [date(2026, 7, 4), date(2026, 7, 8)]


def test_hole_at_the_end_stays_open():
    """Nothing is invented past the last measured day."""
    assert complete_days(_published(5)) == _published(5)
    assert complete_days([]) == []
