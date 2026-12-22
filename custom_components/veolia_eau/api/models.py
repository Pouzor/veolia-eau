"""Typed data read from the portal responses.

A value Veolia did not publish stays ``None``: reading it as zero would turn a
missing day into a day without consumption.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Self

from .exceptions import VeoliaResponseError


@dataclass(frozen=True, slots=True)
class ContractSummary:
    """A contract of the account, enough to let the user choose."""

    id: str
    label: str | None
    address: str | None


@dataclass(frozen=True, slots=True)
class Contract:
    """A contract with what the consumption endpoints need."""

    id: str
    supply_point: str
    start: date


@dataclass(frozen=True, slots=True)
class DailyReading:
    """One day: index at the start of the day, water used during the day.

    ``continuous_litres`` is the part that flowed without interruption, which
    usually means a leak. Veolia only publishes it when there is some.
    """

    day: date
    litres: int | None
    index_m3: float | None
    estimated: bool
    continuous_litres: int | None = None

    @classmethod
    def from_json(cls, record: Mapping[str, Any]) -> Self:
        """Read a record of the daily endpoint."""
        return cls(
            day=parse_date(record.get("date_releve"), "date_releve"),
            litres=_litres(record, "consommation"),
            index_m3=_number(record, "index", "m3"),
            estimated=_is_estimated(record.get("fiabilite_index")),
            continuous_litres=_litres(record, "ecoulement"),
        )


@dataclass(frozen=True, slots=True)
class MonthlyTotal:
    """Consumption of one month."""

    month: date
    volume_m3: float | None
    estimated: bool

    @classmethod
    def from_json(cls, record: Mapping[str, Any]) -> Self:
        """Read a record of the monthly endpoint."""
        try:
            month = date(int(record["annee"]), int(record["mois"]), 1)
        except (KeyError, TypeError, ValueError) as err:
            raise VeoliaResponseError("Unreadable month in a monthly record") from err
        return cls(
            month=month,
            volume_m3=_number(record, "consommation", "m3"),
            estimated=_is_estimated(record.get("fiabilite_conso")),
        )


def parse_contracts(body: object) -> list[ContractSummary]:
    """List every contract of the account, across contacts and holders."""
    found: dict[str, ContractSummary] = {}
    for contact in _children(body, "contacts"):
        for holder in _children(contact, "tiers"):
            for item in _children(holder, "abonnements"):
                if (raw_id := item.get("id_abonnement")) is None:
                    continue
                contract_id = str(raw_id)
                found[contract_id] = ContractSummary(
                    id=contract_id,
                    label=_text(item.get("libelle_contrat")),
                    address=_text(item.get("adresse_de_branchement")),
                )
    return list(found.values())


def parse_contract(contract_id: str, body: object) -> Contract:
    """Read the billing details of a contract."""
    if not isinstance(body, dict) or not body.get("numero_pds"):
        raise VeoliaResponseError("No supply point in the contract details")
    return Contract(
        id=contract_id,
        supply_point=str(body["numero_pds"]),
        start=parse_date(body.get("date_debut_abonnement"), "date_debut_abonnement"),
    )


def parse_records(body: object) -> Iterable[Mapping[str, Any]]:
    """Return the records of a consumption response, empty when there is none."""
    if body is None:
        return []
    if not isinstance(body, list) or not all(isinstance(item, dict) for item in body):
        raise VeoliaResponseError("Consumption response is not a list of records")
    return body


def parse_date(value: object, field: str) -> date:
    """Read an ISO date, ignoring a time part."""
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as err:
        raise VeoliaResponseError(f"Unreadable date in {field}") from err


def _children(parent: object, key: str) -> list[dict[str, Any]]:
    children = parent.get(key) if isinstance(parent, dict) else None
    return [item for item in children or [] if isinstance(item, dict)]


def _number(record: Mapping[str, Any], group: str, key: str) -> float | None:
    values = record.get(group)
    value = values.get(key) if isinstance(values, dict) else None
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as err:
        raise VeoliaResponseError(f"Unreadable number in {group}.{key}") from err


def _litres(record: Mapping[str, Any], group: str) -> int | None:
    value = _number(record, group, "litre")
    return None if value is None else round(value)


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _is_estimated(flag: object) -> bool:
    # Seen as "M" / "E" and as "MESURE" / "ESTIME" depending on the portal.
    return str(flag or "").upper().startswith("E")
