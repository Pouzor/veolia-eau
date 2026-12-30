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
| 3 | Running totals are recomputed from 0 on each full fetch; when Veolia leaves a day out of one response (see 3), totals of two imports are mixed and a day is lost or negative | Missing days are deduced from the index before any total is computed, so every response leads to the same totals |
| 4 | Rows are placed at midnight UTC, i.e. 1 or 2 am in France | Start of the local day |
| 5 | The daily sensor only looks for *today*, which Veolia never publishes: always `unknown` | Last published day, with its date |
| 6 | The yearly total goes down when Veolia revises an estimate, which counts as negative consumption | No long-term statistics on that sensor |
| 7 | A sign-in from an unknown context gets a verification code by e-mail or SMS, reported as a wrong password | Dedicated step to enter the code, then renewal by refresh token |
| 8 | Every API error is treated as an authentication failure, and there is no re-authentication step | Only refused credentials ask to sign in again; other errors retry later |
| 9 | The password and tokens are written to the debug log | Never logged, checked by a test |
| 10 | A year is skipped entirely when the subscription started during it | Skip only periods that end before the subscription starts |
| 11 | Only the first contract of an account is read | One entry per contract, chosen during setup |

## 3. Data model

Confirmed on the responses of a real account:

- For a **measured** day *D*, the index is the reading at the **start** of *D*
  and the consumption is the water used **during** *D*:
  `index(D) + consumption(D) = index(D + 1)`.
- For an **estimated** day, the index is frozen at the last measured value. The
  consumption of a run of estimated days adds up to the next measured index.
- **Days are missing from the responses.** A meter can stop reporting for
  weeks. Also, one of the first two days of each month is missing: the same
  request returns the 1st without the 2nd or the 2nd without the 1st, and the
  answer alternates within a day.
- The monthly totals have the same holes, so they alternate too.
- `ecoulement` appears on days with a continuous flow, a likely leak.

### Missing days

`consumption.py` compares the published days with the measured index on each
side, and gives the difference to the missing days. One missing day gets its
exact consumption. Over several days only the total is known, so it is spread
evenly: the days are approximate, the total is right. Deduced days are marked
as estimated.

Monthly and yearly values are computed from the completed days, not read from
Veolia.

Every reading received is kept in Home Assistant's storage and merged with the
new ones, so a day that a later response leaves out, or that Veolia no longer
publishes, still counts.

### Entities

One device per contract.

| Sensor | Unit | Notes |
|---|---|---|
| Meter index | m³ | attribute: reading date |
| Last daily consumption | L | attributes: date, measured / estimated |
| Monthly consumption | m³ | month of the last published day, given as an attribute |
| Yearly consumption | m³ | year of the last published day, given as an attribute |
| Last reading | date | |
| Price of water | €/m³ | attribute: subscription per semester |
| Continuous flow | L | last measured day, 0 when Veolia reports none; meant for leak automations |

They have no `state_class`: Veolia publishes one to several days late, so
statistics built from their states would be on the wrong day.

### External statistics

`veolia_eau:<contract>_consumption` — daily consumption, in litres, for the
Energy dashboard and statistics cards.

`veolia_eau:<contract>_cost` — cost of each day, in euros.

### Cost

Veolia publishes, for most communes, a price per m³ and a subscription. Its own
website computes euros as `price × volume`, and so does the integration.

- By default the price follows the one of the commune chosen at setup. The user
  can enter another one in the options, as the published price may leave out a
  part of the bill.
- Each price is stored with the day it was first seen. A new price only applies
  from that day on, unless the user asks to apply it to the whole history. The
  first price applies to every earlier day: older ones are not published.
- The subscription is only shown: spread over the days, it would distort the
  cost of a litre.
- Without any price there is no cost statistic. A failed price request never
  blocks the consumption.

### History import

- **At setup**, every day Veolia publishes since the start of the contract is
  imported, each on its own date. The Energy dashboard then shows the past, not
  only the days after the installation.
- **At every refresh**, the days published or corrected since are added.
- **On request**, the `veolia_eau.import_history` action reads everything again
  and rewrites the series, for instance after restoring a database.

Importing twice gives the same result: no duplicate, no jump in the totals. How
far back it goes depends on Veolia, which has no daily data before a smart
meter was installed.

Home Assistant does not let an integration add itself to the Energy dashboard:
the user selects the statistic once, as explained in the README.

## 4. Architecture

```
custom_components/veolia_eau/
  api/              # Veolia client, never imports Home Assistant
    portals.py      # supported portals
    communes.py     # postal code → portal, commune → tariff
    exceptions.py   # one class per reaction in Home Assistant
    transport.py    # HTTP calls and retries, logs without secrets
    auth.py         # Cognito: password, verification code, refresh token
    client.py       # contracts and consumption endpoints
    models.py       # typed records parsed from the responses
  consumption.py    # pure: deduce the missing days from the index
  cost.py           # pure: price in effect on each day
  store.py          # every reading and price received, kept across restarts
  statistics.py     # rows of the external statistics + recorder import
  coordinator.py    # refresh every 6 h, error mapping
  services.py       # import_history action
  config_flow.py    # commune → credentials → code → contract; reauth, reconfigure
  sensor.py  diagnostics.py
```

Raw JSON never leaves `api/`: the rest of the code handles typed models.

The access to the contracts expires on the Veolia side, even with a valid token:
the contract and consumption endpoints then answer 403. Reading `/espace-client`
alone does not open the consumption again (seen on 30/12/2026), while it answers
after `/abonnements/<id>/facturation` is read. On a 403 the client renews its
token, reads the account and, for the consumption, the contract details, then
tries once more. Errors show the code sent by Veolia (`ERR_…`), never any other text.

## 5. Quality bar

- `ruff`, `mypy --strict` and `pytest` pass on every commit (hook and CI);
  branch coverage stays at 95 % or more.
- Each problem of section 2 gets a regression test.
- API tests replay anonymised responses. No real identifier, address or token
  in the repository.
- `hassfest` and the HACS action pass without any ignored check.

## 6. Plan

- [x] **Phase 0 — Foundation.** Repository, CI, dev Home Assistant, skeleton.
- [x] **Phase 1 — Client.** `auth.py`, `client.py`, `models.py`; problems 7
  (protocol), 8 (error classes), 9, 10. *Done when a script lists the real
  consumption of an account and anonymised fixtures are recorded.*
- [x] **Phase 2 — Setup.** Commune, credentials, code, contract, reauth,
  reconfigure; problems 7 and 11. *Done when an account can be added in the dev
  instance, with and without a code.*
- [x] **Phase 3 — Data.** Coordinator, sensors, statistics, history import; problems 1 to 6 and
  8. *Done when the Energy dashboard matches the Veolia site day by day, after
  several refreshes and a restart.*
- [x] **Phase 4 — Finish.** Diagnostics (redacted), icons, translations, README
  with screenshots and automation examples replacing the removed alerts.
- [x] **Phase 4b — Cost.** Price of the commune or of the user, cost statistic.
- [ ] **Phase 5 — Release.** Run for a week next to the original integration,
  compare, then `v0.1.0` as a HACS custom repository.
- [ ] **Phase 6 — HACS default.** Pull request to `hacs/default`.

Later, if useful: more portals, contracts that only have monthly data.
