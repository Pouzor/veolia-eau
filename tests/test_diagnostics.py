"""Diagnostics end up in public bug reports."""

import json
from datetime import date

from homeassistant.core import HomeAssistant

from custom_components.veolia_eau.diagnostics import (
    async_get_config_entry_diagnostics,
)
from tests.fake_veolia import (
    CONTRACT_ID,
    PASSWORD,
    SUPPLY_POINT,
    USERNAME,
    daily_record,
)
from tests.helpers import make_entry, setup_entry


async def test_diagnostics(hass: HomeAssistant, veolia, freezer):
    """They help with the data, and say nothing about the owner."""
    freezer.move_to("2025-06-03T10:00:00+00:00")
    veolia.publish(
        daily_record(date(2025, 5, 31), 100, 1.0),
        daily_record(date(2025, 6, 2), 300, 1.3),
    )
    entry = make_entry()
    await setup_entry(hass, entry)
    result = await async_get_config_entry_diagnostics(hass, entry)

    assert result["portal"] == "eau.veolia.fr"
    assert result["last_update_success"] is True
    assert result["days_published"] == {"2025-05": 1, "2025-06": 1}
    assert result["days_deduced"] == {"2025-06": 1}
    assert [(d["day"], d["litres"]) for d in result["recent_days"]] == [
        ("2025-05-31", 100),
        ("2025-06-01", 200),
        ("2025-06-02", 300),
    ]
    text = json.dumps(result)
    for private in (
        USERNAME,
        PASSWORD,
        CONTRACT_ID,
        SUPPLY_POINT,
        "refresh",
        "rue du Test",
    ):
        assert private not in text
