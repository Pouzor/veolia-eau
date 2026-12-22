"""Config flow."""

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.veolia_eau.const import DOMAIN


async def test_user_step_aborts_until_implemented(hass: HomeAssistant):
    """The skeleton says plainly that it cannot sign in yet."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_implemented"
