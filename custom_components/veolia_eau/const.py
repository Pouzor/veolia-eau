"""Constants for the Veolia Eau integration."""

from typing import Final

from homeassistant.const import Platform

DOMAIN: Final = "veolia_eau"

PLATFORMS: Final[list[Platform]] = []

CONF_CONTRACT: Final = "contract"
CONF_PORTAL: Final = "portal"
CONF_REFRESH_TOKEN: Final = "refresh_token"  # noqa: S105
