"""Read a real Veolia account and record the shape of its responses.

    .venv/bin/python -m scripts.record_api

Asks for the credentials (never stored), prints a summary, and writes the
responses to recordings/api.json, which git ignores. Everything that is not
listed in KEPT is masked there: identifiers, names, addresses, amounts. The
consumption itself is kept, so do not publish that file.
"""

import asyncio
import json
import re
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from getpass import getpass
from pathlib import Path
from typing import Any, Final

import aiohttp

from custom_components.veolia_eau.api import (
    PORTALS,
    Authenticator,
    Coverage,
    DailyReading,
    Portal,
    VeoliaChallengeError,
    VeoliaClient,
    VeoliaCodeError,
    VeoliaError,
    find_communes,
)
from custom_components.veolia_eau.consumption import complete_days

OUTPUT: Final = Path(__file__).parent.parent / "recordings" / "api.json"
HISTORY: Final = timedelta(days=365)

# The only values written as they are.
KEPT: Final = frozenset(
    {
        "annee",
        "date_debut_abonnement",
        "date_releve",
        "fiabilite_conso",
        "fiabilite_index",
        "litre",
        "m3",
        "mois",
    }
)


def mask(value: object, key: str = "") -> object:
    """Copy a response, replacing every value outside KEPT by its type."""
    if isinstance(value, dict):
        return {re.sub(r"\d{3,}", "#", k): mask(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [mask(item, key) for item in value]
    if value is None or key in KEPT:
        return value
    return f"<{type(value).__name__}>"


class RecordingClient(VeoliaClient):
    """Client that keeps a masked copy of every response."""

    def __init__(
        self, session: aiohttp.ClientSession, portal: Portal, auth: Authenticator
    ) -> None:
        """Start with an empty recording."""
        super().__init__(session, portal, auth)
        self.recording: list[dict[str, Any]] = []

    async def _get(
        self,
        label: str,
        path: str,
        params: Mapping[str, str | int] | None = None,
        *,
        contract_id: str | None = None,
    ) -> object:
        body = await super()._get(label, path, params, contract_id=contract_id)
        self.recording.append({"request": label, "body": mask(body)})
        return body


def check_days(days: Sequence[DailyReading]) -> dict[str, int]:
    """Compare the published days with the meter index."""
    complete = complete_days(days)
    known = [day for day in complete if day.index_m3 is not None and not day.estimated]
    result = {
        "published": len(days),
        "deduced": len(complete) - len(days),
        "still_missing": 0,
        "unexplained_litres": 0,
    }
    if known:
        first, last = known[0], known[-1]
        inside = [day for day in complete if first.day <= day.day < last.day]
        metered = round(((last.index_m3 or 0) - (first.index_m3 or 0)) * 1000)
        result["still_missing"] = (last.day - first.day).days - len(inside)
        result["unexplained_litres"] = metered - sum(day.litres or 0 for day in inside)
    return result


async def ask(prompt: str) -> str:
    """Read a line without blocking the event loop."""
    return (await asyncio.to_thread(input, prompt)).strip()


async def choose_portal(session: aiohttp.ClientSession) -> str:
    """Find the portal from a postal code."""
    communes = await find_communes(session, await ask("Postal code: "))
    for number, commune in enumerate(communes, 1):
        print(f"  {number}. {commune.name} ({commune.coverage})")
    commune = communes[int(await ask("Commune number: ")) - 1]
    if commune.coverage is not Coverage.SUPPORTED or commune.portal is None:
        raise SystemExit(f"{commune.name}: {commune.coverage} ({commune.portal})")
    return commune.portal


async def sign_in(auth: Authenticator) -> bool:
    """Sign in, asking for a code if needed. Tell whether one was needed."""
    try:
        await auth.access_token()
    except VeoliaChallengeError as challenge:
        print(f"Veolia sent a code ({challenge.name}): check e-mails and SMS.")
        while True:
            try:
                await auth.answer(challenge, await ask("Code: "))
            except VeoliaCodeError as err:
                if err.expired:
                    raise
                print("Wrong code, try again.")
            else:
                return True
    return False


async def run() -> None:
    """Record every contract of an account."""
    async with aiohttp.ClientSession() as session:
        hostname = await choose_portal(session)
        portal = PORTALS[hostname]
        username = await ask("E-mail: ")
        password = await asyncio.to_thread(getpass, "Password: ")
        auth = Authenticator(session, portal, username, password)

        report: dict[str, Any] = {"portal": hostname}
        report["code_needed"] = await sign_in(auth)
        print("Signed in.")

        # Force a renewal to check that it goes through the refresh token.
        first = auth.refresh_token
        auth.invalidate(await auth.access_token())
        await auth.access_token()
        report["refresh_works"] = first is not None and auth.refresh_token == first

        client = RecordingClient(session, portal, auth)
        today = date.today()  # noqa: DTZ011
        report["contracts"] = []
        for number, summary in enumerate(await client.contracts(), 1):
            contract = await client.contract(summary.id)
            days = await client.daily(contract, today - HISTORY, today)
            months = [
                total
                for year in (today.year - 1, today.year)
                for total in await client.monthly(contract, year)
            ]
            checks = check_days(days)
            report["contracts"].append(checks)
            print(f"\nContract {number}: {checks}")
            for day in days[-10:]:
                print(f"  {day.day}  {day.litres} L  index {day.index_m3} m3")
            for total in months[-3:]:
                print(f"  {total.month:%Y-%m}  {total.volume_m3} m3")

        OUTPUT.parent.mkdir(exist_ok=True)
        OUTPUT.write_text(
            json.dumps(
                {"report": report, "responses": client.recording},
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        print(f"\nReport: {report}\nWritten to {OUTPUT}")


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except VeoliaError as error:
        raise SystemExit(f"{type(error).__name__}: {error}") from None
