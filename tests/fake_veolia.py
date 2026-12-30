"""In-memory Veolia backend, answering like the real one.

All values are made up.
"""

import re
from datetime import date, timedelta
from http import HTTPStatus

from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)

from custom_components.veolia_eau.api import PORTALS, Authenticator, VeoliaClient

COGNITO = "https://cognito-idp.eu-west-3.amazonaws.com"
BACKEND = "https://prd-ael-sirius-backend.istefr.fr"
COMMUNES = "https://prd-ael-sirius-refcommunes.istefr.fr"
PORTAL = PORTALS["eau.veolia.fr"]

USERNAME = "someone@example.com"
PASSWORD = "correct-horse-battery"
CODE = "123456"
CONTRACT_ID = "9000001"
SUPPLY_POINT = "PDS-TEST-1"
START = date(2025, 5, 2)

type Answer = tuple[int, object]


def daily_record(day: date, litres: int | None, index: float | None) -> dict:
    """Build a record of the daily endpoint."""
    return {
        "date_releve": day.isoformat(),
        "consommation": {"litre": litres},
        "index": {"m3": index},
        "fiabilite_index": "M",
    }


def cognito_error(kind: str, message: str = "") -> Answer:
    """Build a Cognito refusal."""
    return HTTPStatus.BAD_REQUEST, {"__type": kind, "message": message}


class FakeVeolia:
    """Scriptable backend: tests change its attributes, then call the client."""

    def __init__(self, mocker: AiohttpClientMocker) -> None:
        """Register the endpoints."""
        self.mocker = mocker
        self.challenge: str | None = None
        self.sign_in_error: Answer | None = None
        self.refresh_error: Answer | None = None
        self.code_error: Answer | None = None
        self.sign_ins: list[str] = []
        self.valid_tokens: set[str] = set()
        self.reject_all_tokens = False
        # Reading the account opens the access to the contracts for a while, and
        # reading a contract opens the access to its consumption.
        self.access_expired = False
        self.consumption_expired = False
        self.access_reopens = True
        self.tariff_status = HTTPStatus.OK
        self.rejection = HTTPStatus.UNAUTHORIZED

        mocker.post(COGNITO, side_effect=self._cognito)
        self.contracts = [self.contract(CONTRACT_ID)]
        self.data(
            "/espace-client",
            {"type-front": "WEB_ORDINATEUR"},
            {"contacts": [{"tiers": [{"abonnements": self.contracts}]}]},
        )
        self.data(f"/abonnements/{CONTRACT_ID}/facturation", None, self.billing())

    @staticmethod
    def contract(contract_id: str) -> dict:
        """Build a contract of the account response."""
        return {
            "id_abonnement": int(contract_id),
            "libelle_contrat": " Eau ",
            "adresse_de_branchement": "1 rue du Test",
        }

    @staticmethod
    def billing() -> dict:
        """Build the contract details response."""
        return {
            "numero_pds": SUPPLY_POINT,
            "date_debut_abonnement": START.isoformat(),
        }

    def data(
        self,
        path: str,
        params: dict | None,
        body: object,
        status: int = HTTPStatus.OK,
    ) -> None:
        """Register a data endpoint, open only to valid tokens."""

        async def answer(method, url, _data) -> AiohttpClientMockResponse:
            # The mocker logs the call, headers included, before answering it.
            token = self.mocker.mock_calls[-1][3]["Authorization"].split()[1]
            if self.reject_all_tokens or token not in self.valid_tokens:
                return AiohttpClientMockResponse(method, url, self.rejection)
            if path == "/espace-client":
                self.access_expired = self.access_expired and not self.access_reopens
            elif self.access_expired:
                return self._access_refused(method, url)
            elif path.endswith("/facturation"):
                self.consumption_expired = False
            elif path.startswith("/consommations/") and self.consumption_expired:
                return self._access_refused(method, url)
            if body is None:
                return AiohttpClientMockResponse(method, url, status)
            return AiohttpClientMockResponse(method, url, status, json=body)

        self.mocker.get(f"{BACKEND}{path}", params=params, side_effect=answer)

    def consumption(self, period: str, body: object, **params: int) -> None:
        """Register one page of consumption."""
        self.data(
            f"/consommations/{CONTRACT_ID}/{period}",
            {
                **params,
                "numero-pds": SUPPLY_POINT,
                "date-debut-abonnement": START.isoformat(),
            },
            body,
        )

    def publish(self, *records: dict) -> None:
        """Serve these days, by month. Call again to change what is published."""
        first_call = not hasattr(self, "published")
        self.published = records
        if first_call:
            url = re.compile(rf"{BACKEND}/consommations/\w+/journalieres")
            self.mocker.get(url, side_effect=self._month)

    async def _month(self, method, url, _data) -> AiohttpClientMockResponse:
        token = self.mocker.mock_calls[-1][3]["Authorization"].split()[1]
        if self.reject_all_tokens or token not in self.valid_tokens:
            return AiohttpClientMockResponse(method, url, self.rejection)
        if self.access_expired or self.consumption_expired:
            return self._access_refused(method, url)
        month = f"{url.query['annee']}-{int(url.query['mois']):02}"
        body = [r for r in self.published if r["date_releve"].startswith(month)]
        return AiohttpClientMockResponse(method, url, json=body)

    @staticmethod
    def _access_refused(method, url) -> AiohttpClientMockResponse:
        return AiohttpClientMockResponse(
            method,
            url,
            HTTPStatus.FORBIDDEN,
            json={"message": "ERR_HABILATION_MANQUANTE"},
        )

    def tariff(self, commune: str, price: float | None) -> None:
        """Publish the price of a commune. Call again to change it."""
        if not hasattr(self, "price"):
            number, district = commune.split("/")
            url = f"{COMMUNES}/communes/{number}/quartiers/{district}"
            self.mocker.get(url, side_effect=self._tariff)
        self.price = price

    async def _tariff(self, method, url, _data) -> AiohttpClientMockResponse:
        if self.price is None:
            return AiohttpClientMockResponse(method, url, HTTPStatus.NOT_FOUND)
        if self.tariff_status != HTTPStatus.OK:
            return AiohttpClientMockResponse(method, url, self.tariff_status)
        water = {
            "activite": "EAU",
            "statut": "EN_COURS",
            "tarifs": {"un_m3": self.price, "abonnement_semestriel": 48.5},
        }
        return AiohttpClientMockResponse(method, url, json={"contrats": [water]})

    def requested(self, fragment: str) -> list[str]:
        """List the URLs called that contain a fragment."""
        return [str(c[1]) for c in self.mocker.mock_calls if fragment in str(c[1])]

    async def _cognito(self, method, url, data) -> AiohttpClientMockResponse:
        status, body = self._sign_in(data)
        return AiohttpClientMockResponse(method, url, status, json=body)

    def _sign_in(self, data: dict) -> Answer:
        if "ChallengeName" in data:
            self.sign_ins.append("code")
            return self._check_code(data)
        self.sign_ins.append(data["AuthFlow"])
        if data["AuthFlow"] == "REFRESH_TOKEN_AUTH":
            return self.refresh_error or self._tokens(with_refresh=False)
        return self.sign_in_error or self._check_password(data["AuthParameters"])

    def _check_code(self, data: dict) -> Answer:
        answers = data["ChallengeResponses"]
        assert data["Session"] == "challenge-session"
        assert answers["USERNAME"] == "srp-user"
        if self.code_error:
            return self.code_error
        if answers[f"{data['ChallengeName']}_CODE"] != CODE:
            return cognito_error("CodeMismatchException")
        return self._tokens(with_refresh=True)

    def _check_password(self, credentials: dict) -> Answer:
        if credentials != {"USERNAME": USERNAME, "PASSWORD": PASSWORD}:
            return cognito_error("NotAuthorizedException", "Incorrect username")
        if self.challenge:
            return HTTPStatus.OK, {
                "ChallengeName": self.challenge,
                "Session": "challenge-session",
                "ChallengeParameters": {"USER_ID_FOR_SRP": "srp-user"},
            }
        return self._tokens(with_refresh=True)

    def _tokens(self, *, with_refresh: bool) -> Answer:
        token = f"secret-access-{len(self.sign_ins)}"
        self.valid_tokens = {token}
        result = {"AccessToken": token, "ExpiresIn": 3600}
        if with_refresh:
            result["RefreshToken"] = "secret-refresh"
        return HTTPStatus.OK, {"AuthenticationResult": result}


def month_of_days(first: date, count: int, index: float) -> list[dict]:
    """Build consecutive days using 100 L each."""
    return [
        daily_record(first + timedelta(days=n), 100, round(index + n / 10, 3))
        for n in range(count)
    ]


def make_client(session, auth: Authenticator) -> VeoliaClient:
    """Build a client on the national portal."""
    return VeoliaClient(session, PORTAL, auth)
