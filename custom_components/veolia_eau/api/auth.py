"""Sign-in through AWS Cognito.

Cognito may answer a correct password with a challenge when the caller looks
unusual: Veolia then sends a code, often by e-mail even when the challenge is
named ``SMS_MFA``. Renewing by refresh token is never challenged, so it always
comes before the password.
"""

import asyncio
import logging
import time
from collections.abc import Mapping
from http import HTTPStatus
from typing import Any, Final

import aiohttp

from .exceptions import (
    VeoliaAuthError,
    VeoliaChallengeError,
    VeoliaCodeError,
    VeoliaConnectionError,
    VeoliaResponseError,
)
from .portals import Portal
from .transport import request

_LOGGER = logging.getLogger(__name__)

_URL: Final = "https://cognito-idp.eu-west-3.amazonaws.com"
_TARGET: Final = "AWSCognitoIdentityProviderService"
# Renew this many seconds before the access token expires.
_MARGIN: Final = 60
_DEFAULT_LIFETIME: Final = 3600

# Challenges answered with a code, and the field that carries it.
_CODE_FIELDS: Final[Mapping[str, str]] = {
    "SMS_MFA": "SMS_MFA_CODE",
    "EMAIL_OTP": "EMAIL_OTP_CODE",
    "SOFTWARE_TOKEN_MFA": "SOFTWARE_TOKEN_MFA_CODE",
}
_REFUSED: Final = frozenset(
    {
        "NotAuthorizedException",
        "PasswordResetRequiredException",
        "UserNotConfirmedException",
        "UserNotFoundException",
    }
)
_THROTTLED: Final = frozenset({"LimitExceededException", "TooManyRequestsException"})


class Authenticator:
    """Provide a valid access token, signing in only when needed."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        portal: Portal,
        username: str,
        password: str,
        refresh_token: str | None = None,
    ) -> None:
        """Keep the credentials; nothing is sent yet."""
        self._session = session
        self._client_id = portal.client_id
        self._username = username
        self._password = password
        self._refresh_token = refresh_token
        self._access_token: str | None = None
        self._expires_at = 0.0
        self._lock = asyncio.Lock()

    @property
    def refresh_token(self) -> str | None:
        """The current refresh token, worth storing to avoid a new challenge."""
        return self._refresh_token

    async def access_token(self) -> str:
        """Return a valid access token.

        Raises VeoliaChallengeError when Veolia asks for a code.
        """
        async with self._lock:
            if self._access_token is None or time.monotonic() >= self._expires_at:
                self._access_token = None
                await self._renew()
            if self._access_token is None:
                raise VeoliaResponseError("Sign-in: no access token")
            return self._access_token

    def invalidate(self, token: str) -> None:
        """Forget a token the portal rejected, unless it was already replaced."""
        if self._access_token == token:
            self._access_token = None

    async def answer(self, challenge: VeoliaChallengeError, code: str) -> None:
        """Finish a challenged sign-in with the code received by the user."""
        async with self._lock:
            await self._call(
                "RespondToAuthChallenge",
                {
                    "ChallengeName": challenge.name,
                    "Session": challenge.session,
                    "ChallengeResponses": {
                        "USERNAME": challenge.username,
                        _CODE_FIELDS[challenge.name]: code.strip(),
                    },
                },
            )

    async def _renew(self) -> None:
        if self._refresh_token is not None:
            try:
                await self._initiate(
                    "REFRESH_TOKEN_AUTH", {"REFRESH_TOKEN": self._refresh_token}
                )
            except VeoliaAuthError:
                _LOGGER.debug("Refresh token refused, using the password")
                self._refresh_token = None
            else:
                return
        await self._initiate(
            "USER_PASSWORD_AUTH",
            {"USERNAME": self._username, "PASSWORD": self._password},
        )

    async def _initiate(self, flow: str, parameters: Mapping[str, str]) -> None:
        await self._call(
            "InitiateAuth", {"AuthFlow": flow, "AuthParameters": parameters}
        )

    async def _call(self, action: str, payload: Mapping[str, Any]) -> None:
        """Run one Cognito action and keep the tokens it returns."""
        reply = await request(
            self._session,
            "POST",
            _URL,
            label=f"Sign-in ({action})",
            headers={
                "Content-Type": "application/x-amz-json-1.1",
                "X-Amz-Target": f"{_TARGET}.{action}",
            },
            json={"ClientId": self._client_id, **payload},
        )
        body = reply.body if isinstance(reply.body, dict) else {}
        if reply.status != HTTPStatus.OK:
            _raise_refusal(body, reply.status, answering="ChallengeName" in payload)
        if name := body.get("ChallengeName"):
            self._raise_challenge(name, body)
        self._store(body.get("AuthenticationResult") or {})

    def _raise_challenge(self, name: str, body: Mapping[str, Any]) -> None:
        session = body.get("Session")
        if name not in _CODE_FIELDS or not session:
            raise VeoliaAuthError(f"Unsupported sign-in challenge: {name}")
        parameters = body.get("ChallengeParameters") or {}
        raise VeoliaChallengeError(
            name, session, parameters.get("USER_ID_FOR_SRP") or self._username
        )

    def _store(self, result: Mapping[str, Any]) -> None:
        self._access_token = result.get("AccessToken")
        lifetime = result.get("ExpiresIn") or _DEFAULT_LIFETIME
        self._expires_at = time.monotonic() + lifetime - _MARGIN
        # Renewing by refresh token returns no new one: keep the current one.
        self._refresh_token = result.get("RefreshToken") or self._refresh_token


def _raise_refusal(body: Mapping[str, Any], status: int, *, answering: bool) -> None:
    """Translate a Cognito error."""
    kind = str(body.get("__type", "")).rsplit("#", 1)[-1]
    # Too many wrong passwords lock the account for a while, under the same
    # error type as a wrong password.
    locked = "attempts exceeded" in str(body.get("message", "")).lower()
    if kind in _THROTTLED or locked:
        raise VeoliaConnectionError("Sign-in: too many attempts, try again later")
    if answering and kind == "CodeMismatchException":
        raise VeoliaCodeError(expired=False)
    if answering and kind in {"ExpiredCodeException", "NotAuthorizedException"}:
        # A challenge session that timed out is reported as "not authorized".
        raise VeoliaCodeError(expired=True)
    if kind in _REFUSED:
        raise VeoliaAuthError(f"Sign-in refused ({kind})")
    raise VeoliaResponseError(f"Sign-in: HTTP {status} {kind}".rstrip())
