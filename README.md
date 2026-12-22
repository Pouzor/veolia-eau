<p align="center">
  <img src="https://raw.githubusercontent.com/Pouzor/veolia-eau/main/custom_components/veolia_eau/brand/icon.png" alt="Veolia Eau" width="128">
</p>

# Veolia Eau

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories/)
[![Release](https://img.shields.io/github/v/release/Pouzor/veolia-eau)](https://github.com/Pouzor/veolia-eau/releases)
[![Quality](https://github.com/Pouzor/veolia-eau/actions/workflows/quality.yml/badge.svg)](https://github.com/Pouzor/veolia-eau/actions/workflows/quality.yml)
[![Validate](https://github.com/Pouzor/veolia-eau/actions/workflows/validate.yml/badge.svg)](https://github.com/Pouzor/veolia-eau/actions/workflows/validate.yml)

Home Assistant integration (HACS) that collects the water consumption published
by Veolia in France (`eau.veolia.fr` and related portals), dated on the day the
water was used and ready for the Energy dashboard.

Not affiliated with or endorsed by Veolia.

## Screenshots

Made with a fictional account.

![Water consumption by day in the Energy dashboard](https://raw.githubusercontent.com/Pouzor/veolia-eau/main/docs/screenshots/energy.png)

![Sensors of a contract](https://raw.githubusercontent.com/Pouzor/veolia-eau/main/docs/screenshots/device.png)

## Installation

1. In HACS, open **⋮ → Custom repositories** and add
   `https://github.com/Pouzor/veolia-eau` with the type **Integration**.
2. Download **Veolia Eau**, then restart Home Assistant.

## Setup

Requires Home Assistant 2026.9 or later. In **Settings → Devices & services →
Add integration → Veolia Eau**, enter your postal code, your commune and your
Veolia credentials. Veolia may send a verification code by e-mail or SMS: the
integration asks for it when needed.

Every day Veolia has published is imported at once, on its own date. Days left
out by Veolia are deduced from the meter index.

### Energy dashboard

**Settings → Dashboards → Energy → Water consumption → Add water source**, then
pick the statistic **Veolia Eau** followed by your contract number. Pick the
statistic, not a sensor: Veolia publishes one to several days late, so a sensor
would count the water on the wrong day.

For the cost, choose **Use an entity tracking the total costs** and pick the
statistic with the same name ending in **(€)**.

The view opens on today, which is always empty for the same reason: choose the
week or the month.

### Sensors

| Sensor | Shows |
|---|---|
| Meter index | Last index read on the meter |
| Last daily consumption | Last published day, with its date |
| Monthly / yearly consumption | Total of the month / year of that day |
| Last reading | Date of the last published day |
| Price of water | Price per m³ used for the cost, with the subscription as an attribute |
| Continuous flow | Water that flowed without interruption, a likely leak |

### Cost

The price is the one Veolia publishes for your commune, when there is one.
Compare it with your bill, as sewerage may not be included. To use another
price, open the integration and choose **Configure**: it applies from that day
on, or to the whole history if you tick the box. The subscription is not part of
the cost.

### Action

`veolia_eau.import_history` reads the whole history again, for instance after
restoring a database.

### Example: leak alert

```yaml
triggers:
  - trigger: numeric_state
    entity_id: sensor.veolia_eau_XXXXXXX_continuous_flow
    above: 0
actions:
  - action: notify.notify
    data:
      message: >
        Possible water leak: {{ trigger.to_state.state }} L on
        {{ trigger.to_state.attributes.date }}.
```

## Reporting a problem

Attach the diagnostics: **Settings → Devices & services → Veolia Eau → ⋮ →
Download diagnostics**. They hold no name, address, contract number nor
credentials, but they do show your water use over the last 31 days.

## Development

```bash
uv venv -p 3.14 .venv && uv pip install -p .venv/bin/python -r requirements_test.txt
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/mypy
.venv/bin/pytest -q --cov
./scripts/install-hooks.sh   # pre-commit hook: ruff + mypy + pytest
./scripts/dev-ha.sh          # throwaway HA in Docker on http://localhost:8126
```

`.venv/bin/python -m scripts.record_api` reads a real account and writes the
shape of the responses to `recordings/` (ignored by git), with personal data
masked. Credentials are asked for and never stored.

## Credits

Based on [homeassistant_veolia](https://github.com/Jezza34000/homeassistant_veolia)
and [veolia-api](https://github.com/Jezza34000/veolia-api) by @Jezza34000 (MIT),
both no longer maintained. Portal list and verification code protocol learned
from the [fork](https://github.com/foXaCe/homeassistant_veolia) by @foXaCe (MIT).
