"""Shared builders."""

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.veolia_eau.const import DOMAIN
from tests.fake_veolia import CONTRACT_ID, PASSWORD, USERNAME


def make_entry(**data: str | None) -> MockConfigEntry:
    """Build an entry as the config flow creates it."""
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=CONTRACT_ID,
        data={
            "portal": "eau.veolia.fr",
            "contract": CONTRACT_ID,
            "username": USERNAME,
            "password": PASSWORD,
            "refresh_token": "stored-refresh",
            **data,
        },
    )
