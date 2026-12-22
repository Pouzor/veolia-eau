"""Price each day with the tariff in effect at the time."""

from collections.abc import Sequence
from datetime import date
from typing import Final, NamedTuple

ALWAYS: Final = date.min


class PriceChange(NamedTuple):
    """A price per cubic metre and the first day it applies to."""

    since: date
    price: float


def change_price(
    prices: Sequence[PriceChange], price: float, since: date
) -> list[PriceChange]:
    """Apply a price from a day on, keeping the earlier ones.

    The first price ever known applies to the whole history, for want of better.
    """
    kept = [change for change in prices if change.since < since]
    if not kept:
        return [PriceChange(ALWAYS, price)]
    if kept[-1].price == price:
        return kept
    return [*kept, PriceChange(since, price)]


def day_cost(prices: Sequence[PriceChange], day: date, litres: int) -> float:
    """Return the cost of a day. The prices must not be empty."""
    price = next(change.price for change in reversed(prices) if change.since <= day)
    return round(litres * price / 1000, 4)
