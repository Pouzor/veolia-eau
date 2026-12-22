# Veolia Eau — specification and plan

This file is the reference for the expected behaviour. Any change of behaviour
is written here first.

## 1. Goal

Bring the water consumption published by Veolia into Home Assistant, dated on
the day the water was actually used, and usable in the Energy dashboard.

The integration only **collects data**. Reacting to it (thresholds,
notifications, leak alerts) belongs to Home Assistant automations.

### Taken over from `homeassistant_veolia` / `veolia-api`

- Commune lookup by postal code, to pick the right portal.
- AWS Cognito sign-in and the consumption endpoints.
- Meter index, daily, monthly and yearly consumption, last reading date.

### Dropped

- `switch`, `text` and `binary_sensor` platforms, and every call to the Veolia
  alert API (reading or writing).
- The payment plan (`mensualisation`) call, fetched but never used.
- The `veolia-api` and `tenacity` dependencies: the client lives in `api/`.

## 2. Problems to fix

| # | Problem in the original | Expected here |
|---|---|---|
| 1 | Statistics are imported only when the entity is added: the history freezes until the integration is reloaded | Import after every successful refresh |
| 2 | Imported statistics share the ID of a sensor with a `state_class`, so the recorder also writes to them: totals restart from 0 and show **negative consumption** | External statistics (`veolia_eau:…`), written only by the integration |
| 3 | Running totals are recomputed from 0 on each full fetch; when Veolia leaves a day out of one response, totals of two imports are mixed and a day is lost or negative | Totals continue from what is already stored; a day missing from a response never removes a stored day |
| 4 | Rows are placed at midnight UTC, i.e. 1 or 2 am in France | Start of the local day |
| 5 | The daily sensor only looks for *today*, which Veolia never publishes: always `unknown` | Last published day, with its date |
| 6 | The yearly total goes down when Veolia revises an estimate, which counts as negative consumption | No long-term statistics on that sensor |
| 7 | A sign-in from an unknown context gets a verification code by e-mail or SMS, reported as a wrong password | Dedicated step to enter the code, then renewal by refresh token |
| 8 | Every API error is treated as an authentication failure, and there is no re-authentication step | Only refused credentials ask to sign in again; other errors retry later |
| 9 | The password and tokens are written to the debug log | Never logged, checked by a test |
| 10 | A year is skipped entirely when the subscription started during it | Skip only periods that end before the subscription starts |
| 11 | Only the first contract of an account is read | One entry per contract, chosen during setup |

## 3. Data model

Observed on real data: for a record dated day *D*, the index is the reading at
the **start** of *D* and the consumption is the water used **during** *D*:
`index(D) + consumption(D) = index(D + 1)`. This identity is used to detect a
missing day. To be confirmed with recorded API responses (phase 1).

### Entities

One device per contract.

| Sensor | Unit | Notes |
|---|---|---|
| Meter index | m³ | attribute: reading date |
| Last daily consumption | L | attributes: date, measured / estimated |
| Monthly consumption | m³ | current month |
| Yearly consumption | m³ | current year |
| Last reading | date | |

They have no `state_class`: Veolia publishes one to several days late, so
statistics built from their states would be on the wrong day.

### External statistics

`veolia_eau:<contract>_consumption` — daily consumption, in litres, for the
Energy dashboard and statistics cards.

## 4. Architecture

```
custom_components/veolia_eau/
  api/              # Veolia client, never imports Home Assistant
    portals.py      # supported portals
    communes.py     # postal code → portal
    exceptions.py   # one class per reaction in Home Assistant
    transport.py    # HTTP calls and retries, logs without secrets
    auth.py         # Cognito: password, verification code, refresh token
    client.py       # contracts and consumption endpoints
    models.py       # typed records parsed from the responses
  statistics.py     # pure computation of rows + recorder import
  coordinator.py    # refresh every 6 h, error mapping
  config_flow.py    # commune → credentials → code → contract; reauth, reconfigure
  entity.py  sensor.py  diagnostics.py
```

Raw JSON never leaves `api/`: the rest of the code handles typed models.

## 5. Quality bar

- `ruff`, `mypy --strict` and `pytest` pass on every commit (hook and CI);
  branch coverage stays at 95 % or more.
- Each problem of section 2 gets a regression test.
- API tests replay anonymised responses. No real identifier, address or token
  in the repository.
- `hassfest` and the HACS action pass without any ignored check.

## 6. Plan

- [x] **Phase 0 — Foundation.** Repository, CI, dev Home Assistant, skeleton.
- [ ] **Phase 1 — Client.** `auth.py`, `client.py`, `models.py`; problems 7
  (protocol), 8 (error classes), 9, 10. *Done when a script lists the real
  consumption of an account and anonymised fixtures are recorded.*
- [ ] **Phase 2 — Setup.** Commune, credentials, code, contract, reauth,
  reconfigure; problems 7 and 11. *Done when an account can be added in the dev
  instance, with and without a code.*
- [ ] **Phase 3 — Data.** Coordinator, sensors, statistics; problems 1 to 6 and
  8. *Done when the Energy dashboard matches the Veolia site day by day, after
  several refreshes and a restart.*
- [ ] **Phase 4 — Finish.** Diagnostics (redacted), icons, translations, README
  with screenshots and automation examples replacing the removed alerts.
- [ ] **Phase 5 — Release.** Run for a week next to the original integration,
  compare, then `v0.1.0` as a HACS custom repository.
- [ ] **Phase 6 — HACS default.** Pull request to `hacs/default`.

Later, if useful: cost statistic from a price per m³ (the Energy dashboard does
not compute a cost for external statistics), more portals.
