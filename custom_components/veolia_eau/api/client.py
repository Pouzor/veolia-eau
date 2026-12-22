"""Read the contracts and the consumption of an account."""

from collections.abc import Iterator, Mapping
from datetime import date
from http import HTTPStatus
from typing import Final

import aiohttp

from .auth import Authenticator
from .exceptions import VeoliaConnectionError, VeoliaResponseError
from .models import (
    Contract,
    ContractSummary,
    DailyReading,
    MonthlyTotal,
    parse_contract,
    parse_contracts,
    parse_records,
)
from .portals import Portal
from .transport import request

_REJECTED: Final = frozenset({HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN})
_SUCCESS: Final = frozenset({HTTPStatus.OK, HTTPStatus.NO_CONTENT})


class VeoliaClient:
    """Typed access to the data endpoints of a portal."""

    def __init__(
        self, session: aiohttp.ClientSession, portal: Portal, auth: Authenticator
    ) -> None:
        """Bind the client to a portal and an account."""
        self._session = session
        self._backend = portal.backend
        self._auth = auth

    async def contracts(self) -> list[ContractSummary]:
        """List the contracts of the account."""
        body = await self._get(
            "contracts", "/espace-client", {"type-front": "WEB_ORDINATEUR"}
        )
        return parse_contracts(body)

    async def contract(self, contract_id: str) -> Contract:
        """Load what is needed to read the consumption of a contract."""
        body = await self._get(
            "contract details", f"/abonnements/{contract_id}/facturation"
        )
        return parse_contract(contract_id, body)

    async def daily(
        self, contract: Contract, start: date, end: date
    ) -> list[DailyReading]:
        """Return the published days from start to end, both included, in order."""
        start = max(start, contract.start)
        days: dict[date, DailyReading] = {}
        for year, month in _months(start, end):
            body = await self._consumption(
                contract, "journalieres", {"annee": year, "mois": month}
            )
            for record in parse_records(body):
                reading = DailyReading.from_json(record)
                if start <= reading.day <= end:
                    days[reading.day] = reading
        return [days[day] for day in sorted(days)]

    async def monthly(self, contract: Contract, year: int) -> list[MonthlyTotal]:
        """Return the published months of a year, in order."""
        if year < contract.start.year:
            return []
        body = await self._consumption(contract, "mensuelles", {"annee": year})
        totals = {
            total.month: total
            for total in map(MonthlyTotal.from_json, parse_records(body))
        }
        return [totals[month] for month in sorted(totals)]

    async def _consumption(
        self, contract: Contract, period: str, params: Mapping[str, int]
    ) -> object:
        return await self._get(
            f"{period} {'-'.join(map(str, params.values()))}",
            f"/consommations/{contract.id}/{period}",
            {
                **params,
                "numero-pds": contract.supply_point,
                "date-debut-abonnement": contract.start.isoformat(),
            },
        )

    async def _get(
        self, label: str, path: str, params: Mapping[str, str | int] | None = None
    ) -> object:
        """Read an endpoint, renewing the access token once if it is rejected."""
        for _ in range(2):
            token = await self._auth.access_token()
            reply = await request(
                self._session,
                "GET",
                f"{self._backend}{path}",
                label=label,
                headers={"Authorization": f"Bearer {token}"},
                params=params,
            )
            if reply.status in _SUCCESS:
                return reply.body
            if reply.status not in _REJECTED:
                raise VeoliaResponseError(f"{label}: HTTP {reply.status}")
            self._auth.invalidate(token)
        # A brand-new token was rejected too: the credentials are fine.
        raise VeoliaConnectionError(f"{label}: access refused (HTTP {reply.status})")


def _months(start: date, end: date) -> Iterator[tuple[int, int]]:
    """Yield every (year, month) touched by a period."""
    for index in range(start.year * 12 + start.month - 1, end.year * 12 + end.month):
        yield index // 12, index % 12 + 1
