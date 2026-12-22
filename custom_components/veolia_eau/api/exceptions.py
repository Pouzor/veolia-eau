"""Errors raised by the Veolia client.

Each class maps to one reaction in Home Assistant: authentication errors start
a re-authentication, the others only delay the next refresh.
"""


class VeoliaError(Exception):
    """Base class of every client error."""


class VeoliaConnectionError(VeoliaError):
    """The portal is unreachable, rate limited or under maintenance."""


class VeoliaResponseError(VeoliaError):
    """The portal answered with something the client does not understand."""


class VeoliaAuthError(VeoliaError):
    """The credentials were refused."""


class VeoliaChallengeError(VeoliaAuthError):
    """The sign-in needs a verification code."""

    def __init__(self, name: str, session: str) -> None:
        """Keep what is needed to answer the challenge."""
        super().__init__(f"Verification code required ({name})")
        self.name = name
        self.session = session
