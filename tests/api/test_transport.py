"""Retries and unreadable answers."""

import aiohttp
import pytest

from custom_components.veolia_eau.api import (
    VeoliaConnectionError,
    VeoliaResponseError,
)
from custom_components.veolia_eau.api.transport import request

URL = "https://example.com/data"


@pytest.mark.parametrize(
    "failure",
    [
        {"status": 429},
        {"status": 503},
        {"exc": aiohttp.ClientConnectionError("url with secrets")},
        {"exc": TimeoutError()},
    ],
)
async def test_gives_up_after_three_attempts(session, aioclient_mock, no_wait, failure):
    """Temporary failures are retried, then reported without details."""
    aioclient_mock.get(URL, **failure)
    with pytest.raises(VeoliaConnectionError) as caught:
        await request(session, "GET", URL, label="data")
    assert no_wait == [1, 4]
    assert len(aioclient_mock.mock_calls) == 3
    assert "secrets" not in str(caught.value)


async def test_recovers(session, aioclient_mock, no_wait):
    """One failure is invisible to the caller."""
    aioclient_mock.get(URL, status=500)

    async def recover(_delay: float) -> None:
        aioclient_mock.clear_requests()
        aioclient_mock.get(URL, json={"ok": True})

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "custom_components.veolia_eau.api.transport.asyncio.sleep", recover
        )
        reply = await request(session, "GET", URL, label="data")
    assert (reply.status, reply.body) == (200, {"ok": True})


async def test_unreadable_body(session, aioclient_mock):
    """An HTML page instead of JSON is reported."""
    aioclient_mock.get(URL, text="<html>")
    with pytest.raises(VeoliaResponseError, match="unreadable"):
        await request(session, "GET", URL, label="data")
