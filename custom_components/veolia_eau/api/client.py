"""Read the contracts and the consumption of an account."""

import re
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
from .transport import Reply, request

_REJECTED: Final = frozenset({HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN})
_SUCCESS: Final = frozenset({HTTPStatus.OK, HTTPStatus.NO_CONTENT})

_ACCOUNT_PATH: Final = "/espace-client"
_ACCOUNT_PARAMS: Final[Mapping[str, str | int]] = {"type-front": "WEB_ORDINATEUR"}
# Any other text of an error could hold an identifier.
_ERROR_CODE: Final = re.compile(r"ERR_[A-Z_]+")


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
        body = await self._get("contracts", _ACCOUNT_PATH, _ACCOUNT_PARAMS)
        return parse_contracts(body)

    async def contract(self, contract_id: str) -> Contract:
        """Load what is needed to read the consumption of a contract."""
        body = await self._get("contract details", _contract_path(contract_id))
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
            contract_id=contract.id,
        )

    async def _get(
        self,
        label: str,
        path: str,
        params: Mapping[str, str | int] | None = None,
        *,
        contract_id: str | None = None,
    ) -> object:
        """Read an endpoint, trying once more if the access is refused.

        A refusal means that the token is no longer valid or, with a 403, that
        the access to the contracts expired: reading the account opens it again.
        The consumption of a contract also needs its details to be read.
        """
        reply = await self._send(label, path, params)
        if reply.status in _REJECTED:
            if reply.status == HTTPStatus.FORBIDDEN and path != _ACCOUNT_PATH:
                await self._send("account", _ACCOUNT_PATH, _ACCOUNT_PARAMS)
                if contract_id is not None:
                    await self._send(
                        "contract details", _contract_path(contract_id), None
                    )
            reply = await self._send(label, path, params)
        if reply.status in _SUCCESS:
            return reply.body
        problem = f"HTTP {reply.status}{_error_code(reply.body)}"
        if reply.status in _REJECTED:
            # A brand-new token was rejected too: the credentials are fine.
            raise VeoliaConnectionError(f"{label}: access refused ({problem})")
        raise VeoliaResponseError(f"{label}: {problem}")

    async def _send(
        self, label: str, path: str, params: Mapping[str, str | int] | None
    ) -> Reply:
        """Send one request, forgetting the access token if it is rejected."""
        token = await self._auth.access_token()
        reply = await request(
            self._session,
            "GET",
            f"{self._backend}{path}",
            label=label,
            headers={"Authorization": f"Bearer {token}"},
            params=params,
        )
        if reply.status in _REJECTED:
            self._auth.invalidate(token)
        return reply


def _contract_path(contract_id: str) -> str:
    return f"/abonnements/{contract_id}/facturation"


def _error_code(body: object) -> str:
    """Return the error code of Veolia, ready to be added to a message."""
    message = body.get("message") if isinstance(body, dict) else None
    if isinstance(message, str) and _ERROR_CODE.fullmatch(message):
        return f" {message}"
    return ""


def _months(start: date, end: date) -> Iterator[tuple[int, int]]:
    """Yield every (year, month) touched by a period."""
    for index in range(start.year * 12 + start.month - 1, end.year * 12 + end.month):
        yield index // 12, index % 12 + 1
