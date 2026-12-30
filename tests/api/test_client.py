"""Contracts and consumption."""

import logging
from datetime import date

import pytest

from custom_components.veolia_eau.api import (
    Contract,
    ContractSummary,
    VeoliaChallengeError,
    VeoliaConnectionError,
    VeoliaResponseError,
)
from tests.fake_veolia import (
    CODE,
    CONTRACT_ID,
    PASSWORD,
    START,
    SUPPLY_POINT,
    USERNAME,
    daily_record,
    month_of_days,
)

CONTRACT = Contract(CONTRACT_ID, SUPPLY_POINT, START)


async def test_contracts(client):
    """Every contract is listed with what helps to choose."""
    assert await client.contracts() == [
        ContractSummary(CONTRACT_ID, "Eau", "1 rue du Test")
    ]


async def test_several_contracts(client, veolia):
    """The original integration only saw the first one."""
    veolia.contracts += [veolia.contract("9000002"), {"libelle_contrat": "no id"}]
    assert [c.id for c in await client.contracts()] == [CONTRACT_ID, "9000002"]


async def test_contract_details(client):
    """The supply point and the start date come from the billing details."""
    assert await client.contract(CONTRACT_ID) == CONTRACT


async def test_daily_spans_months_and_keeps_the_period(client, veolia):
    """Pages are merged, sorted and cut to the requested period."""
    june = month_of_days(date(2026, 6, 28), 3, 10.0)
    veolia.consumption("journalieres", june[::-1], annee=2026, mois=6)
    veolia.consumption(
        "journalieres", month_of_days(date(2026, 7, 1), 3, 10.3), annee=2026, mois=7
    )
    days = await client.daily(CONTRACT, date(2026, 6, 29), date(2026, 7, 2))
    assert [day.day.isoformat() for day in days] == [
        "2026-06-29",
        "2026-06-30",
        "2026-07-01",
        "2026-07-02",
    ]
    assert (days[0].litres, days[0].index_m3, days[0].estimated) == (100, 10.1, False)


async def test_daily_crosses_a_year(client, veolia):
    """December is followed by January."""
    veolia.consumption("journalieres", [], annee=2025, mois=12)
    veolia.consumption("journalieres", None, annee=2026, mois=1)
    assert await client.daily(CONTRACT, date(2025, 12, 1), date(2026, 1, 31)) == []


async def test_daily_never_asks_before_the_contract(client, veolia):
    """The month the contract started in is still read."""
    veolia.consumption("journalieres", month_of_days(START, 2, 0.0), annee=2025, mois=5)
    days = await client.daily(CONTRACT, date(2025, 3, 1), date(2025, 5, 31))
    assert [day.day for day in days] == [START, date(2025, 5, 3)]
    assert len(veolia.requested("journalieres")) == 1


async def test_unpublished_values_are_not_zero(client, veolia):
    """A day without data must not look like a day without consumption."""
    record = {"date_releve": "2026-07-01T00:00:00", "fiabilite_index": "ESTIME"}
    veolia.consumption(
        "journalieres",
        [record, daily_record(date(2026, 7, 2), None, None)],
        annee=2026,
        mois=7,
    )
    days = await client.daily(CONTRACT, date(2026, 7, 1), date(2026, 7, 31))
    assert [(d.litres, d.index_m3, d.estimated) for d in days] == [
        (None, None, True),
        (None, None, False),
    ]


async def test_continuous_flow(client, veolia):
    """Veolia flags a possible leak on the day itself, only when there is one."""
    leak = daily_record(date(2026, 7, 2), 300, 1.1) | {"ecoulement": {"litre": 48.0}}
    veolia.consumption(
        "journalieres",
        [daily_record(date(2026, 7, 1), 100, 1.0), leak],
        annee=2026,
        mois=7,
    )
    days = await client.daily(CONTRACT, date(2026, 7, 1), date(2026, 7, 2))
    assert [day.continuous_litres for day in days] == [None, 48]


async def test_monthly_includes_the_year_the_contract_started(client, veolia):
    """The original skipped a year started before the contract."""
    veolia.consumption(
        "mensuelles",
        [
            {"annee": 2025, "mois": 6, "consommation": {"m3": 3.2}},
            {
                "annee": 2025,
                "mois": 5,
                "consommation": {"m3": 2.5},
                "fiabilite_conso": "E",
            },
        ],
        annee=2025,
    )
    totals = await client.monthly(CONTRACT, 2025)
    assert [(t.month, t.volume_m3, t.estimated) for t in totals] == [
        (date(2025, 5, 1), 2.5, True),
        (date(2025, 6, 1), 3.2, False),
    ]
    assert await client.monthly(CONTRACT, 2024) == []


@pytest.mark.parametrize("status", [401, 403])
async def test_rejected_token_is_renewed_once(client, veolia, status):
    """The portal may drop a token before it expires."""
    veolia.rejection = status
    await client.contracts()
    veolia.valid_tokens.clear()
    assert await client.contracts()
    assert veolia.sign_ins == ["USER_PASSWORD_AUTH", "REFRESH_TOKEN_AUTH"]


async def test_refusing_a_new_token_is_not_a_credentials_problem(client, veolia):
    """Asking the user to sign in again would not help."""
    veolia.reject_all_tokens = True
    with pytest.raises(VeoliaConnectionError):
        await client.contracts()
    assert len(veolia.sign_ins) == 2


async def test_expired_access_is_opened_again(client, veolia):
    """The access to the contracts expires, even with a valid token."""
    veolia.access_expired = True
    contract = await client.contract(CONTRACT_ID)
    assert contract == CONTRACT
    assert len(veolia.requested("/espace-client")) == 1
    assert len(veolia.requested("/facturation")) == 2


async def test_expired_consumption_access_is_opened_again(client, veolia):
    """Reading the account is not enough: the contract must be read too."""
    veolia.publish(daily_record(START, 100, 1.0))
    veolia.access_expired = veolia.consumption_expired = True
    readings = await client.daily(CONTRACT, START, START)
    assert [reading.day for reading in readings] == [START]
    assert len(veolia.requested("/espace-client")) == 1
    assert len(veolia.requested("/facturation")) == 1
    assert len(veolia.requested("/journalieres")) == 2


async def test_access_that_stays_closed_is_reported(client, veolia):
    """The error names the refusal, and nothing loops."""
    veolia.access_expired = True
    veolia.access_reopens = False
    with pytest.raises(VeoliaConnectionError, match="403 ERR_HABILATION_MANQUANTE"):
        await client.contract(CONTRACT_ID)
    assert len(veolia.requested("/espace-client")) == 1
    assert len(veolia.requested("/facturation")) == 2


async def test_error_text_is_not_repeated(client, veolia):
    """Only a code is safe to show: a sentence could hold an identifier."""
    body = {"message": f"No contract {CONTRACT_ID}"}
    veolia.data("/abonnements/42/facturation", None, body, status=404)
    with pytest.raises(VeoliaResponseError) as caught:
        await client.contract("42")
    assert CONTRACT_ID not in str(caught.value)


@pytest.mark.parametrize(
    "body",
    [
        {"error": "oops"},
        ["oops"],
        [{"date_releve": "not a date"}],
        [{"date_releve": "2026-07-01", "consommation": {"litre": "many"}}],
    ],
)
async def test_unreadable_consumption(client, veolia, body):
    """An unexpected format is reported, not guessed."""
    veolia.consumption("journalieres", body, annee=2026, mois=7)
    with pytest.raises(VeoliaResponseError):
        await client.daily(CONTRACT, date(2026, 7, 1), date(2026, 7, 2))


async def test_unreadable_month(client, veolia):
    """A monthly record without its month is reported."""
    veolia.consumption("mensuelles", [{"annee": 2026}], annee=2026)
    with pytest.raises(VeoliaResponseError):
        await client.monthly(CONTRACT, 2026)


async def test_unreadable_contract(client, veolia):
    """Details without a supply point are unusable."""
    veolia.data("/abonnements/42/facturation", None, {})
    with pytest.raises(VeoliaResponseError, match="supply point"):
        await client.contract("42")


async def test_unexpected_status(client, veolia):
    """Any other status is reported."""
    veolia.data("/abonnements/42/facturation", None, {}, status=404)
    with pytest.raises(VeoliaResponseError, match="404"):
        await client.contract("42")


async def test_logs_hold_no_secret_nor_identifier(client, auth, veolia, caplog):
    """Debug logs get pasted in public issues."""
    caplog.set_level(logging.DEBUG)
    veolia.challenge = "SMS_MFA"
    veolia.consumption("mensuelles", [], annee=2026)
    with pytest.raises(VeoliaChallengeError) as caught:
        await client.contracts()
    await auth.answer(caught.value, CODE)
    await client.contract(CONTRACT_ID)
    await client.monthly(CONTRACT, 2026)
    veolia.valid_tokens.clear()
    await client.contracts()

    logs = "\n".join(
        record.getMessage()
        for record in caplog.records
        if record.name.startswith("custom_components.veolia_eau")
    )
    assert "Sign-in" in logs
    for secret in (
        USERNAME,
        PASSWORD,
        CODE,
        CONTRACT_ID,
        SUPPLY_POINT,
        "secret-",
        "challenge-session",
    ):
        assert secret not in logs
