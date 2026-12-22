<p align="center">
  <img src="https://raw.githubusercontent.com/Pouzor/veolia-eau/main/custom_components/veolia_eau/brand/icon.png" alt="Veolia Eau" width="128">
</p>

# Veolia Eau

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories/)
[![Quality](https://github.com/Pouzor/veolia-eau/actions/workflows/quality.yml/badge.svg)](https://github.com/Pouzor/veolia-eau/actions/workflows/quality.yml)
[![Validate](https://github.com/Pouzor/veolia-eau/actions/workflows/validate.yml/badge.svg)](https://github.com/Pouzor/veolia-eau/actions/workflows/validate.yml)

Home Assistant integration (HACS) that collects the water consumption published
by Veolia in France (`eau.veolia.fr` and related portals), dated on the day the
water was used and ready for the Energy dashboard.

> 🚧 **Not usable yet.** This is the skeleton of the project: it installs, but
> cannot sign in to Veolia. See [FEATURE.md](FEATURE.md) for the scope and the
> plan.

Not affiliated with or endorsed by Veolia.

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
