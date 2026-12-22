"""Supported Veolia portals.

Every portal signs in through AWS Cognito with its own public client id, found
in the network traffic of its login page.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

DEFAULT_BACKEND: Final = "https://prd-ael-sirius-backend.istefr.fr"
DEFAULT_PORTAL: Final = "eau.veolia.fr"


@dataclass(frozen=True, slots=True)
class Portal:
    """How to reach one portal."""

    client_id: str
    backend: str = DEFAULT_BACKEND


# Keyed by the hostname the commune lookup redirects to.
PORTALS: Final[Mapping[str, Portal]] = MappingProxyType(
    {
        DEFAULT_PORTAL: Portal("3kghade1fg54739kj8pkbova8j"),
        # Eau de Toulouse Métropole
        "eaudetm.monespace.eau.veolia.fr": Portal("19bjc8ldefie683n889iiubjc8"),
        # Atlantic'eau (Loire-Atlantique)
        "atlantic-eau.monespace.eau.veolia.fr": Portal("91a3v5b3pef8cjbb3s0pdrnm2"),
        # Valyo (Seine-et-Marne)
        "valyo.monespace.eau.veolia.fr": Portal("r8eglfhksjhp6v1b0qehbb375"),
        # Eaux de Dinan
        "eaux-de-dinan.monespace.eau.veolia.fr": Portal("60ou1e3jfbtfo5a5duucf6vu64"),
        # Eau de Perpignan Méditerranée Métropole
        "www.ea-pm.fr": Portal(
            "54e8dri103e65defj6p67eolli",
            backend="https://prd-ael-sirius-pmm-backend.istefr.fr",
        ),
    }
)
