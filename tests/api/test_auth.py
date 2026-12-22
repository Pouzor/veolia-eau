"""Sign-in: password, verification code, renewal."""

import asyncio

import pytest

from custom_components.veolia_eau.api import (
    Authenticator,
    VeoliaAuthError,
    VeoliaChallengeError,
    VeoliaCodeError,
    VeoliaConnectionError,
    VeoliaResponseError,
)
from tests.fake_veolia import CODE, PASSWORD, PORTAL, USERNAME, cognito_error

PASSWORD_FLOW = "USER_PASSWORD_AUTH"
REFRESH_FLOW = "REFRESH_TOKEN_AUTH"


@pytest.fixture
def clock(monkeypatch) -> list[float]:
    """Clock the test can move forward."""
    now = [1000.0]
    monkeypatch.setattr(
        "custom_components.veolia_eau.api.auth.time.monotonic", lambda: now[0]
    )
    return now


async def test_password_sign_in_is_reused_while_valid(auth, veolia):
    """One sign-in serves many calls, even concurrent ones."""
    tokens = await asyncio.gather(*(auth.access_token() for _ in range(5)))
    assert set(tokens) == {"secret-access-1"}
    assert veolia.sign_ins == [PASSWORD_FLOW]
    assert auth.refresh_token == "secret-refresh"


async def test_expired_token_is_renewed_without_the_password(auth, veolia, clock):
    """Renewing by refresh token avoids a new challenge."""
    await auth.access_token()
    clock[0] += 3600 - 61
    await auth.access_token()
    assert veolia.sign_ins == [PASSWORD_FLOW]

    clock[0] += 2
    assert await auth.access_token() == "secret-access-2"
    assert veolia.sign_ins == [PASSWORD_FLOW, REFRESH_FLOW]
    assert auth.refresh_token == "secret-refresh"


async def test_stored_refresh_token_comes_first(session, veolia):
    """After a restart, the stored refresh token is enough."""
    auth = Authenticator(session, PORTAL, USERNAME, PASSWORD, "stored")
    await auth.access_token()
    assert veolia.sign_ins == [REFRESH_FLOW]
    assert auth.refresh_token == "stored"


async def test_expired_refresh_token_falls_back_to_the_password(session, veolia):
    """An old refresh token does not lock the user out."""
    veolia.refresh_error = cognito_error("NotAuthorizedException", "expired")
    auth = Authenticator(session, PORTAL, USERNAME, PASSWORD, "stored")
    await auth.access_token()
    assert veolia.sign_ins == [REFRESH_FLOW, PASSWORD_FLOW]
    assert auth.refresh_token == "secret-refresh"


async def test_invalidate_ignores_a_token_already_replaced(auth, veolia):
    """A late rejection must not discard the newer token."""
    old = await auth.access_token()
    auth.invalidate(old)
    new = await auth.access_token()
    auth.invalidate(old)
    assert await auth.access_token() == new
    assert veolia.sign_ins == [PASSWORD_FLOW, REFRESH_FLOW]


@pytest.mark.parametrize("name", ["SMS_MFA", "EMAIL_OTP", "SOFTWARE_TOKEN_MFA"])
async def test_verification_code(auth, veolia, name):
    """A challenged sign-in completes with the code, spaces ignored."""
    veolia.challenge = name
    with pytest.raises(VeoliaChallengeError) as caught:
        await auth.access_token()
    assert caught.value.name == name

    await auth.answer(caught.value, f" {CODE} ")
    assert await auth.access_token() == "secret-access-2"
    assert auth.refresh_token == "secret-refresh"


@pytest.mark.parametrize(
    ("kind", "expired"),
    [
        ("CodeMismatchException", False),
        ("ExpiredCodeException", True),
        ("NotAuthorizedException", True),
    ],
)
async def test_refused_code(auth, veolia, kind, expired):
    """A wrong code can be typed again, an expired one needs a new sign-in."""
    veolia.challenge = "SMS_MFA"
    veolia.code_error = cognito_error(kind)
    with pytest.raises(VeoliaChallengeError) as caught:
        await auth.access_token()
    with pytest.raises(VeoliaCodeError) as refused:
        await auth.answer(caught.value, "000000")
    assert refused.value.expired is expired


async def test_unsupported_challenge_is_a_plain_auth_error(auth, veolia):
    """No code can answer this one: do not ask for it."""
    veolia.challenge = "NEW_PASSWORD_REQUIRED"
    with pytest.raises(VeoliaAuthError, match="NEW_PASSWORD_REQUIRED") as caught:
        await auth.access_token()
    assert not isinstance(caught.value, VeoliaChallengeError)


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        (cognito_error("NotAuthorizedException"), VeoliaAuthError),
        (cognito_error("aws#UserNotFoundException"), VeoliaAuthError),
        (
            cognito_error("NotAuthorizedException", "Password attempts exceeded"),
            VeoliaConnectionError,
        ),
        (cognito_error("TooManyRequestsException"), VeoliaConnectionError),
        (cognito_error("InvalidParameterException"), VeoliaResponseError),
        ((400, ["unexpected"]), VeoliaResponseError),
        ((200, {}), VeoliaResponseError),
    ],
)
async def test_sign_in_errors(auth, veolia, answer, error):
    """Only refused credentials are authentication errors."""
    veolia.sign_in_error = answer
    with pytest.raises(error) as caught:
        await auth.access_token()
    assert type(caught.value) is error
