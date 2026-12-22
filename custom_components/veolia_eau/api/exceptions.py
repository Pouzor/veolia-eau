"""Errors raised by the Veolia client.

Each class maps to one reaction in Home Assistant: authentication errors start
a re-authentication, the others only delay the next refresh.

Messages end up in logs, so they never carry a secret or an account identifier.
"""


class VeoliaError(Exception):
    """Base class of every client error."""


class VeoliaConnectionError(VeoliaError):
    """The portal is unreachable, rate limited or temporarily refusing calls."""


class VeoliaResponseError(VeoliaError):
    """The portal answered with something the client does not understand."""


class VeoliaAuthError(VeoliaError):
    """The credentials were refused."""


class VeoliaChallengeError(VeoliaAuthError):
    """The sign-in needs the verification code Veolia just sent."""

    def __init__(self, name: str, session: str, username: str) -> None:
        """Keep what is needed to answer the challenge."""
        super().__init__(f"Verification code required ({name})")
        self.name = name
        self.session = session
        self.username = username


class VeoliaCodeError(VeoliaAuthError):
    """The verification code was refused."""

    def __init__(self, *, expired: bool) -> None:
        """Tell a wrong code from one that needs a new sign-in."""
        super().__init__(f"Verification code {'expired' if expired else 'refused'}")
        self.expired = expired
