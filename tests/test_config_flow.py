"""Config flow: setup, re-authentication, reconfiguration."""

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.veolia_eau.const import DOMAIN
from tests.fake_veolia import CODE, CONTRACT_ID, PASSWORD, USERNAME, cognito_error
from tests.helpers import make_entry

CREDENTIALS = {"username": USERNAME, "password": PASSWORD}
COMMUNES = "https://prd-ael-sirius-refcommunes.istefr.fr/communes-nationales?q=75001"
LIST = [
    {
        "libelle": "ICI",
        "type_commune": "NON_REDIRIGE",
        "numero_commune": 42,
        "numero_quartier": 1,
    },
    {
        "libelle": "AILLEURS",
        "type_commune": "REDIRIGE",
        "url_redirection": "https://other.example/x",
    },
    {"libelle": "SANS", "type_commune": "NON_DESSERVIE"},
    {"libelle": "PANNE", "type_commune": "EN_MAINTENANCE"},
]


@pytest.fixture(autouse=True)
def communes(veolia, aioclient_mock):
    """Answer the commune lookup."""
    aioclient_mock.get(COMMUNES, json=LIST)
    veolia.publish()
    veolia.tariff("42/1", 4.0)


async def _send(hass: HomeAssistant, result, **user_input):
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input)


async def _start(hass: HomeAssistant):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )


async def _to_credentials(hass: HomeAssistant):
    result = await _start(hass)
    result = await _send(hass, result, postal_code=" 75001 ")
    assert result["step_id"] == "commune"
    result = await _send(hass, result, commune="ICI")
    assert result["step_id"] == "credentials"
    return result


async def test_setup(hass: HomeAssistant):
    """The usual path: one contract, no code."""
    result = await _to_credentials(hass)
    result = await _send(hass, result, username=f" {USERNAME} ", password=PASSWORD)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"1 rue du Test ({CONTRACT_ID})"
    assert result["result"].unique_id == CONTRACT_ID
    assert result["data"] == {
        "portal": "eau.veolia.fr",
        "commune": "42/1",
        "contract": CONTRACT_ID,
        "username": USERNAME,
        "password": PASSWORD,
        "refresh_token": "secret-refresh",
    }


async def test_setup_with_a_code(hass: HomeAssistant, veolia):
    """A wrong code can be corrected."""
    veolia.challenge = "SMS_MFA"
    result = await _send(hass, await _to_credentials(hass), **CREDENTIALS)
    assert result["step_id"] == "code"
    result = await _send(hass, result, code="000000")
    assert result["errors"] == {"code": "invalid_code"}
    result = await _send(hass, result, code=CODE)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["refresh_token"] == "secret-refresh"


async def test_expired_code_starts_the_sign_in_again(hass: HomeAssistant, veolia):
    """A new sign-in sends a new code."""
    veolia.challenge = "EMAIL_OTP"
    veolia.code_error = cognito_error("ExpiredCodeException")
    result = await _send(hass, await _to_credentials(hass), **CREDENTIALS)
    result = await _send(hass, result, code=CODE)
    assert result["step_id"] == "credentials"
    assert result["errors"] == {"base": "code_expired"}

    veolia.code_error = None
    result = await _send(hass, result, **CREDENTIALS)
    result = await _send(hass, result, code=CODE)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_several_contracts(hass: HomeAssistant, veolia):
    """The user picks one, and only the others are offered next time."""
    veolia.contracts += [veolia.contract("9000002"), veolia.contract("9000003")]
    make_entry().add_to_hass(hass)
    result = await _send(hass, await _to_credentials(hass), **CREDENTIALS)
    assert result["step_id"] == "contract"
    options = result["data_schema"].schema["contract"].config["options"]
    assert [option["value"] for option in options] == ["9000002", "9000003"]

    veolia.data("/abonnements/9000003/facturation", None, veolia.billing())
    result = await _send(hass, result, contract="9000003")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "9000003"


async def test_already_configured(hass: HomeAssistant):
    """No duplicate."""
    make_entry().add_to_hass(hass)
    result = await _send(hass, await _to_credentials(hass), **CREDENTIALS)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_account_without_contract(hass: HomeAssistant, veolia):
    """Nothing to add."""
    veolia.contracts.clear()
    result = await _send(hass, await _to_credentials(hass), **CREDENTIALS)
    assert result["reason"] == "no_contract"


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        (cognito_error("NotAuthorizedException"), "invalid_auth"),
        (cognito_error("TooManyRequestsException"), "cannot_connect"),
        (cognito_error("InvalidParameterException"), "unknown"),
    ],
)
async def test_sign_in_errors_can_be_corrected(
    hass: HomeAssistant, veolia, answer, error
):
    """Each error has its message, and the form stays open."""
    veolia.sign_in_error = answer
    result = await _send(hass, await _to_credentials(hass), **CREDENTIALS)
    assert (result["step_id"], result["errors"]) == ("credentials", {"base": error})

    veolia.sign_in_error = None
    result = await _send(hass, result, **CREDENTIALS)
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    ("commune", "error"),
    [
        ("AILLEURS", "unknown_portal"),
        ("SANS", "not_served"),
        ("PANNE", "maintenance"),
    ],
)
async def test_unsupported_commune(hass: HomeAssistant, commune, error):
    """The reason is explained, and another commune can be picked."""
    result = await _send(hass, await _start(hass), postal_code="75001")
    result = await _send(hass, result, commune=commune)
    assert result["errors"] == {"base": error}
    if error == "unknown_portal":
        assert result["description_placeholders"] == {"portal": "other.example"}
    result = await _send(hass, result, commune="ICI")
    assert result["step_id"] == "credentials"


async def test_postal_code_errors(hass: HomeAssistant, aioclient_mock, no_wait):
    """Typing mistakes, unknown codes and outages."""
    result = await _send(hass, await _start(hass), postal_code="7500")
    assert result["errors"] == {"postal_code": "invalid_postal_code"}

    aioclient_mock.get(COMMUNES.replace("75001", "99999"), json=[])
    result = await _send(hass, result, postal_code="99999")
    assert result["errors"] == {"postal_code": "no_commune"}

    aioclient_mock.get(COMMUNES.replace("75001", "88888"), status=503)
    result = await _send(hass, result, postal_code="88888")
    assert result["errors"] == {"base": "cannot_connect"}


@pytest.mark.parametrize(
    ("source", "step_id"),
    [("reauth", "reauth_confirm"), ("reconfigure", "reconfigure")],
)
@pytest.mark.parametrize("challenge", [None, "SMS_MFA"])
async def test_update_credentials(
    hass: HomeAssistant, veolia, source, step_id, challenge
):
    """Both flows keep the contract and replace the credentials."""
    entry = make_entry(password="old")
    entry.add_to_hass(hass)
    veolia.challenge = challenge
    result = await getattr(entry, f"start_{source}_flow")(hass)
    assert result["step_id"] == step_id

    result = await _send(hass, result, username=USERNAME, password="wrong")
    assert (result["step_id"], result["errors"]) == (
        step_id,
        {"base": "invalid_auth"},
    )
    result = await _send(hass, result, **CREDENTIALS)
    if challenge:
        result = await _send(hass, result, code=CODE)
    assert result["reason"] == f"{source}_successful"
    await hass.async_block_till_done()
    assert entry.data["password"] == PASSWORD
    assert entry.data["refresh_token"] == "secret-refresh"
    assert entry.data["contract"] == CONTRACT_ID


async def test_other_account_is_refused(hass: HomeAssistant, veolia):
    """Signing in to another account must not mix two histories."""
    entry = make_entry(password="old")
    entry.add_to_hass(hass)
    veolia.contracts[:] = [veolia.contract("9000002")]
    result = await entry.start_reauth_flow(hass)
    result = await _send(hass, result, **CREDENTIALS)
    assert result["reason"] == "wrong_account"
    assert entry.data["password"] == "old"
