"""Config flow for the Veolia Eau integration.

Setup: postal code → commune → credentials → code, if Veolia asks for one →
contract, if the account has several. Re-authentication and reconfiguration
start at the credentials.
"""

import logging
import re
from collections.abc import Awaitable, Mapping
from typing import Any, Final

import probatio as vol
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_USER,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    PORTALS,
    Authenticator,
    Commune,
    ContractSummary,
    Coverage,
    VeoliaAuthError,
    VeoliaChallengeError,
    VeoliaClient,
    VeoliaCodeError,
    VeoliaConnectionError,
    VeoliaError,
    find_communes,
)
from .const import (
    CONF_COMMUNE,
    CONF_CONTRACT,
    CONF_PORTAL,
    CONF_PRICE,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)
from .coordinator import VeoliaEauConfigEntry

_LOGGER = logging.getLogger(__name__)

CONF_CODE: Final = "code"
CONF_POSTAL_CODE: Final = "postal_code"
CONF_WHOLE_HISTORY: Final = "whole_history"

_CREDENTIALS_SCHEMA: Final = vol.Schema(
    {
        vol.Required(CONF_USERNAME): TextSelector(
            TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
        ),
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(
                type=TextSelectorType.PASSWORD, autocomplete="current-password"
            )
        ),
    }
)
_CODE_SCHEMA: Final = vol.Schema(
    {
        vol.Required(CONF_CODE): TextSelector(
            TextSelectorConfig(autocomplete="one-time-code")
        )
    }
)
_POSTAL_CODE_SCHEMA: Final = vol.Schema({vol.Required(CONF_POSTAL_CODE): str})
_PRICE_SCHEMA: Final = vol.Schema(
    {
        vol.Optional(CONF_PRICE): NumberSelector(
            NumberSelectorConfig(
                min=0.01,
                max=50,
                step="any",
                mode=NumberSelectorMode.BOX,
                unit_of_measurement="€/m³",
            )
        ),
        vol.Required(CONF_WHOLE_HISTORY, default=False): BooleanSelector(),
    }
)


class VeoliaEauConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Veolia Eau."""

    VERSION = 1

    _auth: Authenticator
    _challenge: VeoliaChallengeError
    _portal: str
    _commune_key: str | None

    def __init__(self) -> None:
        """Start with nothing known."""
        self._communes: dict[str, Commune] = {}
        self._contracts: dict[str, ContractSummary] = {}
        self._credentials: dict[str, str] = {}
        self._credentials_step = "credentials"

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: VeoliaEauConfigEntry,
    ) -> VeoliaEauOptionsFlow:
        """Return the flow behind the Configure button."""
        return VeoliaEauOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the postal code."""
        errors: dict[str, str] = {}
        if user_input is not None:
            postal_code = user_input[CONF_POSTAL_CODE].strip()
            if not re.fullmatch(r"\d{5}", postal_code):
                errors[CONF_POSTAL_CODE] = "invalid_postal_code"
            else:
                try:
                    communes = await find_communes(
                        async_get_clientsession(self.hass), postal_code
                    )
                except VeoliaError as err:
                    errors["base"] = _error_key(err)
                else:
                    self._communes = {commune.name: commune for commune in communes}
                    if self._communes:
                        return await self.async_step_commune()
                    errors[CONF_POSTAL_CODE] = "no_commune"
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                _POSTAL_CODE_SCHEMA, user_input
            ),
            errors=errors,
        )

    async def async_step_commune(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick the commune, which decides the portal."""
        errors: dict[str, str] = {}
        hostname = ""
        if user_input is not None:
            commune = self._communes[user_input[CONF_COMMUNE]]
            hostname = commune.portal or ""
            if commune.coverage is Coverage.SUPPORTED:
                self._portal = hostname
                self._commune_key = commune.key
                return await self.async_step_credentials()
            errors["base"] = commune.coverage.value
        return self.async_show_form(
            step_id="commune",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_COMMUNE): SelectSelector(
                        SelectSelectorConfig(options=list(self._communes))
                    )
                }
            ),
            errors=errors,
            description_placeholders={"portal": hostname or "?"},
        )

    async def async_step_credentials(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Sign in for the first time."""
        return await self._async_sign_in(user_input)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle credentials refused after the setup."""
        self._prepare_update("reauth_confirm", entry_data)
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Sign in again."""
        return await self._async_sign_in(user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the credentials."""
        if user_input is None:
            self._prepare_update("reconfigure", self._get_reconfigure_entry().data)
        return await self._async_sign_in(user_input)

    async def async_step_code(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the code Veolia just sent."""
        errors: dict[str, str] = {}
        if user_input is not None:
            error = await self._async_attempt(
                self._auth.answer(self._challenge, user_input[CONF_CODE])
            )
            if error is None:
                return await self._async_signed_in()
            if error != "invalid_code":
                # The code is spent or too old: only a new sign-in helps.
                return self._show_credentials(error)
            errors[CONF_CODE] = error
        return self.async_show_form(
            step_id="code", data_schema=_CODE_SCHEMA, errors=errors
        )

    async def async_step_contract(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick one contract among several."""
        if user_input is not None:
            return await self._async_create(self._contracts[user_input[CONF_CONTRACT]])
        options = [
            SelectOptionDict(value=contract.id, label=_describe(contract))
            for contract in self._contracts.values()
        ]
        return self.async_show_form(
            step_id="contract",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_CONTRACT): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    def _prepare_update(self, step_id: str, data: Mapping[str, Any]) -> None:
        self._credentials_step = step_id
        self._portal = data[CONF_PORTAL]
        self._credentials = {CONF_USERNAME: data[CONF_USERNAME]}

    async def _async_sign_in(
        self, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Show the credentials form, or try what was typed."""
        if user_input is None:
            return self._show_credentials()
        self._credentials = {
            CONF_USERNAME: user_input[CONF_USERNAME].strip(),
            CONF_PASSWORD: user_input[CONF_PASSWORD],
        }
        self._auth = Authenticator(
            async_get_clientsession(self.hass),
            PORTALS[self._portal],
            self._credentials[CONF_USERNAME],
            self._credentials[CONF_PASSWORD],
        )
        try:
            error = await self._async_attempt(self._auth.access_token())
        except VeoliaChallengeError as challenge:
            self._challenge = challenge
            return await self.async_step_code()
        if error is not None:
            return self._show_credentials(error)
        return await self._async_signed_in()

    def _show_credentials(self, error: str | None = None) -> ConfigFlowResult:
        return self.async_show_form(
            step_id=self._credentials_step,
            data_schema=self.add_suggested_values_to_schema(
                _CREDENTIALS_SCHEMA,
                {CONF_USERNAME: self._credentials.get(CONF_USERNAME)},
            ),
            errors={"base": error} if error else {},
        )

    async def _async_attempt(self, sign_in: Awaitable[object]) -> str | None:
        """Finish a sign-in and list the contracts. Return an error key, if any."""
        client = VeoliaClient(
            async_get_clientsession(self.hass), PORTALS[self._portal], self._auth
        )
        try:
            await sign_in
            contracts = await client.contracts()
        except VeoliaChallengeError:
            raise
        except VeoliaError as err:
            return _error_key(err)
        self._contracts = {contract.id: contract for contract in contracts}
        return None

    async def _async_signed_in(self) -> ConfigFlowResult:
        """Update the existing entry, or go on with the contract."""
        if self.source != SOURCE_USER:
            entry = (
                self._get_reauth_entry()
                if self.source == SOURCE_REAUTH
                else self._get_reconfigure_entry()
            )
            if entry.data[CONF_CONTRACT] not in self._contracts:
                return self.async_abort(reason="wrong_account")
            return self.async_update_reload_and_abort(
                entry, data_updates=self._sign_in_data()
            )

        if not self._contracts:
            return self.async_abort(reason="no_contract")
        for contract_id in self._async_current_ids():
            self._contracts.pop(contract_id or "", None)
        if not self._contracts:
            return self.async_abort(reason="already_configured")
        if len(self._contracts) > 1:
            return await self.async_step_contract()
        return await self._async_create(next(iter(self._contracts.values())))

    async def _async_create(self, contract: ContractSummary) -> ConfigFlowResult:
        await self.async_set_unique_id(contract.id)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=_describe(contract),
            data={
                CONF_PORTAL: self._portal,
                CONF_COMMUNE: self._commune_key,
                CONF_CONTRACT: contract.id,
                **self._sign_in_data(),
            },
        )

    def _sign_in_data(self) -> dict[str, str | None]:
        return {**self._credentials, CONF_REFRESH_TOKEN: self._auth.refresh_token}


class VeoliaEauOptionsFlow(OptionsFlowWithReload):
    """Choose the price of water."""

    config_entry: VeoliaEauConfigEntry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a price; an empty one follows the tariff of Veolia."""
        if self.config_entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="not_loaded")
        coordinator = self.config_entry.runtime_data
        tariff = coordinator.tariff
        errors: dict[str, str] = {}
        if user_input is not None:
            price = user_input.get(CONF_PRICE)
            if price is None and tariff is None:
                errors[CONF_PRICE] = "no_tariff"
            else:
                await coordinator.async_set_price(
                    price, whole_history=user_input[CONF_WHOLE_HISTORY]
                )
                return self.async_create_entry(
                    data={} if price is None else {CONF_PRICE: price}
                )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                _PRICE_SCHEMA, user_input or self.config_entry.options
            ),
            errors=errors,
            description_placeholders={
                "tariff": f"{tariff.price_m3} €/m³" if tariff else "-"
            },
        )


def _describe(contract: ContractSummary) -> str:
    """Name a contract the way its owner knows it."""
    return f"{contract.address or contract.label or 'Veolia Eau'} ({contract.id})"


def _error_key(err: VeoliaError) -> str:
    """Pick the message shown for an error."""
    match err:
        case VeoliaCodeError():
            return "code_expired" if err.expired else "invalid_code"
        case VeoliaAuthError():
            return "invalid_auth"
        case VeoliaConnectionError():
            _LOGGER.warning("%s", err)
            return "cannot_connect"
        case _:
            _LOGGER.error("Unexpected answer from Veolia: %s", err)
            return "unknown"
