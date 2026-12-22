"""Find the portal that serves a commune."""

from dataclasses import dataclass
from enum import StrEnum
from http import HTTPStatus
from typing import Final
from urllib.parse import urlsplit

import aiohttp

from .exceptions import VeoliaResponseError
from .portals import DEFAULT_PORTAL, PORTALS
from .transport import request

_URL: Final = "https://prd-ael-sirius-refcommunes.istefr.fr/communes-nationales"


class Coverage(StrEnum):
    """Whether the integration can serve a commune."""

    SUPPORTED = "supported"
    UNKNOWN_PORTAL = "unknown_portal"
    NOT_SERVED = "not_served"
    MAINTENANCE = "maintenance"


@dataclass(frozen=True, slots=True)
class Commune:
    """A commune and the portal it depends on."""

    name: str
    coverage: Coverage
    portal: str | None = None


async def find_communes(
    session: aiohttp.ClientSession, postal_code: str
) -> list[Commune]:
    """List the communes of a postal code."""
    reply = await request(
        session, "GET", _URL, label="communes", params={"q": postal_code}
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


def _parse(item: object) -> Commune | None:
    if not isinstance(item, dict) or not (name := item.get("libelle")):
        return None
    match item.get("type_commune"):
        case "NON_REDIRIGE":
            return Commune(name, Coverage.SUPPORTED, DEFAULT_PORTAL)
        case "REDIRIGE":
            hostname = urlsplit(item.get("url_redirection") or "").hostname
            known = hostname in PORTALS
            return Commune(
                name,
                Coverage.SUPPORTED if known else Coverage.UNKNOWN_PORTAL,
                hostname,
            )
        case "NON_DESSERVIE":
            return Commune(name, Coverage.NOT_SERVED)
        case "EN_MAINTENANCE":
            return Commune(name, Coverage.MAINTENANCE)
        case _:
            return Commune(name, Coverage.UNKNOWN_PORTAL)
