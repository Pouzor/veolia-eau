"""HTTP calls shared by the sign-in and the data endpoints."""

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, Final

import aiohttp

from .exceptions import VeoliaConnectionError, VeoliaResponseError

_LOGGER = logging.getLogger(__name__)

_TIMEOUT: Final = aiohttp.ClientTimeout(total=30)
# Seconds waited before each new attempt.
_RETRY_DELAYS: Final = (1, 4)
_USER_AGENT: Final = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/140.0.0.0 Safari/537.36"
)


@dataclass(frozen=True, slots=True)
class Reply:
    """Status and decoded JSON body of a response."""

    status: int
    body: object


def _is_temporary(status: int) -> bool:
    return (
        status == HTTPStatus.TOO_MANY_REQUESTS
        or status >= HTTPStatus.INTERNAL_SERVER_ERROR
    )


async def request(  # noqa: PLR0913
    session: aiohttp.ClientSession,
    method: str,
    url: str,
    *,
    label: str,
    headers: Mapping[str, str] | None = None,
    params: Mapping[str, str | int] | None = None,
    json: Mapping[str, Any] | None = None,
) -> Reply:
    """Send a request, trying again on temporary failures.

    Only ``label`` is logged: URLs hold account identifiers, while headers and
    bodies hold secrets.
    """
    problem = ""
    for delay in (0, *_RETRY_DELAYS):
        if delay:
            _LOGGER.debug("%s: %s, trying again in %s s", label, problem, delay)
            await asyncio.sleep(delay)
        try:
            response = await session.request(
                method,
                url,
                headers={"User-Agent": _USER_AGENT, **(headers or {})},
                params=params,
                json=json,
                timeout=_TIMEOUT,
                allow_redirects=False,
            )
            raw = await response.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            problem = type(err).__name__
            continue
        if _is_temporary(response.status):
            problem = f"HTTP {response.status}"
            continue
        _LOGGER.debug("%s: HTTP %s", label, response.status)
        if not raw:
            return Reply(response.status, None)
        try:
            return Reply(response.status, await response.json(content_type=None))
        except ValueError as err:
            raise VeoliaResponseError(
                f"{label}: HTTP {response.status} with an unreadable body"
            ) from err
    raise VeoliaConnectionError(f"{label}: {problem}")
