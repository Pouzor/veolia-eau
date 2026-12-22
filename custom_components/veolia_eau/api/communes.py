"""Find the portal and the tariff of a commune. No account is needed."""

from dataclasses import dataclass
from enum import StrEnum
from http import HTTPStatus
from typing import Any, Final
from urllib.parse import urlsplit

import aiohttp

from .exceptions import VeoliaResponseError
from .portals import DEFAULT_PORTAL, PORTALS
from .transport import request

_BACKEND: Final = "https://prd-ael-sirius-refcommunes.istefr.fr"
_WATER: Final = "EAU"
_ACTIVE: Final = "EN_COURS"


class Coverage(StrEnum):
    """Whether the integration can serve a commune."""

    SUPPORTED = "supported"
    UNKNOWN_PORTAL = "unknown_portal"
    NOT_SERVED = "not_served"
    MAINTENANCE = "maintenance"


@dataclass(frozen=True, slots=True)
class Commune:
    """A commune and the portal it depends on.

    ``key`` finds its tariff. Veolia identifies a commune by its own number and
    a district, not by the INSEE code.
    """

    name: str
    coverage: Coverage
    portal: str | None = None
    key: str | None = None


@dataclass(frozen=True, slots=True)
class Tariff:
    """Prices in euros, as Veolia shows them for a commune."""

    price_m3: float
    subscription: float | None


async def find_communes(
    session: aiohttp.ClientSession, postal_code: str
) -> list[Commune]:
    """List the communes of a postal code."""
    reply = await request(
        session,
        "GET",
        f"{_BACKEND}/communes-nationales",
        label="communes",
        params={"q": postal_code},
    )
    if reply.status != HTTPStatus.OK or not isinstance(reply.body, list):
        raise VeoliaResponseError(f"communes: HTTP {reply.status}, unexpected body")
    # Large cities come back once per postal code.
    communes = {
        commune.name: commune
        for commune in map(_parse, reply.body)
        if commune is not None
    }
    return list(communes.values())


async def find_tariff(session: aiohttp.ClientSession, key: str) -> Tariff | None:
    """Read the water tariff of a commune, None when Veolia publishes none."""
    number, district = key.split("/")
    reply = await request(
        session,
        "GET",
        f"{_BACKEND}/communes/{number}/quartiers/{district}",
        label="tariff",
    )
    if reply.status == HTTPStatus.NOT_FOUND:
        return None
    if reply.status != HTTPStatus.OK or not isinstance(reply.body, dict):
        raise VeoliaResponseError(f"tariff: HTTP {reply.status}, unexpected body")
    contracts = [
        contract
        for contract in reply.body.get("contrats") or []
        if contract.get("activite") == _WATER
        and (contract.get("tarifs") or {}).get("un_m3")
    ]
    if not contracts:
        return None
    # Ended contracts stay listed: prefer the one in force.
    contracts.sort(key=lambda contract: contract.get("statut") != _ACTIVE)
    prices = contracts[0]["tarifs"]
    return Tariff(prices["un_m3"], prices.get("abonnement_semestriel"))


def _parse(item: object) -> Commune | None:
    if not isinstance(item, dict) or not (name := item.get("libelle")):
        return None
    match item.get("type_commune"):
        case "NON_REDIRIGE":
            return Commune(name, Coverage.SUPPORTED, DEFAULT_PORTAL, _key(item))
        case "REDIRIGE":
            hostname = urlsplit(item.get("url_redirection") or "").hostname
            known = hostname in PORTALS
            return Commune(
                name,
                Coverage.SUPPORTED if known else Coverage.UNKNOWN_PORTAL,
                hostname,
                _key(item),
            )
        case "NON_DESSERVIE":
            return Commune(name, Coverage.NOT_SERVED)
        case "EN_MAINTENANCE":
            return Commune(name, Coverage.MAINTENANCE)
        case _:
            return Commune(name, Coverage.UNKNOWN_PORTAL)


def _key(item: dict[str, Any]) -> str | None:
    if not (number := item.get("numero_commune")):
        return None
    return f"{number}/{item.get('numero_quartier') or 0}"
