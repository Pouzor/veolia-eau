"""Commune lookup."""

import pytest

from custom_components.veolia_eau.api import (
    Commune,
    Coverage,
    VeoliaResponseError,
    find_communes,
)

URL = "https://prd-ael-sirius-refcommunes.istefr.fr/communes-nationales?q=31000"
TOULOUSE = "eaudetm.monespace.eau.veolia.fr"


async def test_coverage(session, aioclient_mock):
    """Each kind of commune tells what the user can expect."""
    toulouse = {
        "libelle": "TOULOUSE",
        "type_commune": "REDIRIGE",
        "url_redirection": f"https://{TOULOUSE}?numero_commune=1",
    }
    aioclient_mock.get(
        URL,
        json=[
            toulouse,
            toulouse,
            {"libelle": "A", "type_commune": "NON_REDIRIGE"},
            {
                "libelle": "B",
                "type_commune": "REDIRIGE",
                "url_redirection": "https://other.example",
            },
            {"libelle": "C", "type_commune": "REDIRIGE", "url_redirection": None},
            {"libelle": "D", "type_commune": "NON_DESSERVIE"},
            {"libelle": "E", "type_commune": "EN_MAINTENANCE"},
            {"libelle": "F", "type_commune": "NOUVEAU"},
            {"type_commune": "NON_REDIRIGE"},
            "unexpected",
        ],
    )
    assert await find_communes(session, "31000") == [
        Commune("TOULOUSE", Coverage.SUPPORTED, TOULOUSE),
        Commune("A", Coverage.SUPPORTED, "eau.veolia.fr"),
        Commune("B", Coverage.UNKNOWN_PORTAL, "other.example"),
        Commune("C", Coverage.UNKNOWN_PORTAL),
        Commune("D", Coverage.NOT_SERVED),
        Commune("E", Coverage.MAINTENANCE),
        Commune("F", Coverage.UNKNOWN_PORTAL),
    ]


async def test_unexpected_answer(session, aioclient_mock):
    """Anything but a list is an error, not "no commune"."""
    aioclient_mock.get(URL, json={"message": "no"})
    with pytest.raises(VeoliaResponseError):
        await find_communes(session, "31000")
