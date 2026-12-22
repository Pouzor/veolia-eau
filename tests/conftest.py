"""Shared fixtures."""

import pytest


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
