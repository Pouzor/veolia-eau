"""Shared fixtures."""

import logging

import pytest

from tests.fake_veolia import FakeVeolia

# Home Assistant's test plugin turns on the SQL log, which drowns the results.
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """Load custom_components/ in every test, with a recorder to depend on."""


@pytest.fixture
def no_wait(monkeypatch) -> list[float]:
    """Skip the delays between attempts, and record them."""
    delays: list[float] = []

    async def sleep(delay: float) -> None:
        delays.append(delay)

    monkeypatch.setattr(
        "custom_components.veolia_eau.api.transport.asyncio.sleep", sleep
    )
    return delays


@pytest.fixture
def veolia(aioclient_mock) -> FakeVeolia:
    """Fake backend."""
    return FakeVeolia(aioclient_mock)
