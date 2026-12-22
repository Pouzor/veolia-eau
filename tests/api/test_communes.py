"""Commune lookup."""

import pytest

from custom_components.veolia_eau.api import (
    Commune,
    Coverage,
    Tariff,
    VeoliaResponseError,
    find_communes,
    find_tariff,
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


TARIFF_URL = "https://prd-ael-sirius-refcommunes.istefr.fr/communes/42/quartiers/1"


def contract(price, *, activity="EAU", status="EN_COURS") -> dict:
    """Build a contract of the commune response."""
    prices = price and {"un_m3": price, "abonnement_semestriel": 48.5}
    return {"activite": activity, "statut": status, "tarifs": prices}


async def test_commune_key(session, aioclient_mock):
    """The key is what finds the tariff later."""
    aioclient_mock.get(
        URL,
        json=[
            {
                "libelle": "A",
                "type_commune": "NON_REDIRIGE",
                "numero_commune": 42,
                "numero_quartier": 1,
            },
            {"libelle": "B", "type_commune": "NON_REDIRIGE", "numero_commune": 7},
        ],
    )
    assert [c.key for c in await find_communes(session, "31000")] == ["42/1", "7/0"]


@pytest.mark.parametrize(
    ("contracts", "expected"),
    [
        ([contract(None, activity="ASSAINISSEMENT"), contract(4.0)], 4.0),
        ([contract(3.0, status="INVALIDE"), contract(4.0)], 4.0),
        ([contract(3.0, status="INVALIDE")], 3.0),
        ([contract(9.0, activity="ASSAINISSEMENT")], None),
        ([contract(None)], None),
        (None, None),
    ],
)
async def test_tariff(session, aioclient_mock, contracts, expected):
    """Only the water contract counts, the one in force first."""
    aioclient_mock.get(TARIFF_URL, json={"contrats": contracts})
    tariff = await find_tariff(session, "42/1")
    assert tariff == (expected and Tariff(expected, 48.5))


async def test_tariff_errors(session, aioclient_mock):
    """An unknown commune has no tariff; anything else is an error."""
    aioclient_mock.get(TARIFF_URL, status=404, json={"message": "unknown"})
    assert await find_tariff(session, "42/1") is None
    aioclient_mock.clear_requests()
    aioclient_mock.get(TARIFF_URL, json=["unexpected"])
    with pytest.raises(VeoliaResponseError):
        await find_tariff(session, "42/1")
