"""Client for the Veolia water portals.

This package never imports Home Assistant, so it can be tested on its own.
"""

from .auth import Authenticator
from .client import VeoliaClient
from .communes import Commune, Coverage, Tariff, find_communes, find_tariff
from .exceptions import (
    VeoliaAuthError,
    VeoliaChallengeError,
    VeoliaCodeError,
    VeoliaConnectionError,
    VeoliaError,
    VeoliaResponseError,
)
from .models import Contract, ContractSummary, DailyReading, MonthlyTotal
from .portals import DEFAULT_PORTAL, PORTALS, Portal

__all__ = [
    "DEFAULT_PORTAL",
    "PORTALS",
    "Authenticator",
    "Commune",
    "Contract",
    "ContractSummary",
    "Coverage",
    "DailyReading",
    "MonthlyTotal",
    "Portal",
    "Tariff",
    "VeoliaAuthError",
    "VeoliaChallengeError",
    "VeoliaClient",
    "VeoliaCodeError",
    "VeoliaConnectionError",
    "VeoliaError",
    "VeoliaResponseError",
    "find_communes",
    "find_tariff",
]
