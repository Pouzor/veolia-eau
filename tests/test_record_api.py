"""The recording script must never write personal data."""

import json
from datetime import date

from custom_components.veolia_eau.api import DailyReading
from scripts.record_api import check_days, mask


def test_mask_keeps_only_listed_values():
    """Unknown fields are masked by default, whatever they hold."""
    body = {
        "titulaire": "Jane Doe",
        "solde": 12.5,
        "actif": True,
        "vide": None,
        "par_contrat": {"9000001": {"email": "jane@example.com"}},
        "releves": [{"date_releve": "2026-07-01", "consommation": {"litre": 100}}],
    }
    masked = mask(body)
    assert masked == {
        "titulaire": "<str>",
        "solde": "<float>",
        "actif": "<bool>",
        "vide": None,
        "par_contrat": {"#": {"email": "<str>"}},
        "releves": [{"date_releve": "2026-07-01", "consommation": {"litre": 100}}],
    }
    assert "9000001" not in json.dumps(masked)


def test_check_days():
    """The summary tells whether the index explains the published days."""

    def day(number: int, litres: int | None, index: float) -> DailyReading:
        return DailyReading(date(2026, 7, number), litres, index, estimated=False)

    assert check_days([day(1, 100, 1.0), day(3, 50, 1.3), day(4, 10, 1.4)]) == {
        "published": 3,
        "deduced": 1,
        "still_missing": 0,
        "unexplained_litres": 50,
    }
    assert check_days([])["still_missing"] == 0
