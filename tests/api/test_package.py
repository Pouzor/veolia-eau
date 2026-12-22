"""Package layout and static data."""

import re
from pathlib import Path

import pytest

from custom_components.veolia_eau import api


def test_default_portal_is_supported():
    """The national portal is the fallback, so it must exist."""
    assert api.DEFAULT_PORTAL in api.PORTALS


@pytest.mark.parametrize("hostname", api.PORTALS)
def test_portal_is_well_formed(hostname: str):
    """Keys are bare hostnames, compared with the commune lookup redirect."""
    portal = api.PORTALS[hostname]
    assert re.fullmatch(r"[a-z0-9.-]+", hostname)
    assert re.fullmatch(r"[a-z0-9]{20,}", portal.client_id)
    assert re.fullmatch(r"https://[a-z0-9.-]+", portal.backend)


def test_challenge_is_an_auth_error_carrying_its_session():
    """The config flow needs the session to send the code back."""
    error = api.VeoliaChallengeError("SMS_MFA", "session-token", "user")
    assert isinstance(error, api.VeoliaAuthError)
    assert (error.name, error.session) == ("SMS_MFA", "session-token")
    assert "session-token" not in str(error)


def test_client_does_not_depend_on_home_assistant():
    """The api package stays usable and testable on its own."""
    for path in Path(api.__file__).parent.glob("*.py"):
        assert "homeassistant" not in path.read_text(encoding="utf-8"), path.name
