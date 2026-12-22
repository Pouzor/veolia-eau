"""Fixtures for the client tests."""

from collections.abc import AsyncIterator

import aiohttp
import pytest

from custom_components.veolia_eau.api import Authenticator, VeoliaClient

from .fake_veolia import PASSWORD, PORTAL, USERNAME, FakeVeolia, make_client


@pytest.fixture
def veolia(aioclient_mock) -> FakeVeolia:
    """Fake backend."""
    return FakeVeolia(aioclient_mock)


@pytest.fixture
async def session(aioclient_mock, veolia) -> AsyncIterator[aiohttp.ClientSession]:
    """HTTP session wired to the fake backend."""
    session = aioclient_mock.create_session(None)
    yield session
    await session.close()


@pytest.fixture
def auth(session) -> Authenticator:
    """Hold valid credentials."""
    return Authenticator(session, PORTAL, USERNAME, PASSWORD)


@pytest.fixture
def client(session, auth) -> VeoliaClient:
    """Build a client with valid credentials."""
    return make_client(session, auth)
