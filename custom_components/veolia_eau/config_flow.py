"""Config flow for the Veolia Eau integration."""

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN


class VeoliaEauConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Veolia Eau."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Abort until the sign-in steps exist (FEATURE.md, phase 2)."""
        return self.async_abort(reason="not_implemented")
