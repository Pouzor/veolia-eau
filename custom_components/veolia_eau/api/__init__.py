"""Client for the Veolia water portals.

This package never imports Home Assistant, so it can be tested on its own.
"""

from .exceptions import (
    VeoliaAuthError,
    VeoliaChallengeError,
    VeoliaConnectionError,
    VeoliaError,
    VeoliaResponseError,
)
from .portals import DEFAULT_PORTAL, PORTALS, Portal

__all__ = [
    "DEFAULT_PORTAL",
    "PORTALS",
    "Portal",
    "VeoliaAuthError",
    "VeoliaChallengeError",
    "VeoliaConnectionError",
    "VeoliaError",
    "VeoliaResponseError",
]
