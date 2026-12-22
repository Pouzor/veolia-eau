"""Consistency checks between the project's metadata files."""

import json
import tomllib
from pathlib import Path

from custom_components.veolia_eau.sensor import SENSORS

REPO = Path(__file__).parent.parent
ROOT = REPO / "custom_components" / "veolia_eau"


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _keys(data: dict, prefix: str = "") -> set[str]:
    out = set()
    for key, value in data.items():
        path = f"{prefix}.{key}"
        out |= _keys(value, path) if isinstance(value, dict) else {path}
    return out


def test_versions_match():
    """manifest.json and pyproject.toml carry the same version."""
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    assert _json(ROOT / "manifest.json")["version"] == project["project"]["version"]


def test_no_external_requirement():
    """The client is vendored: nothing to download at install time."""
    assert _json(ROOT / "manifest.json")["requirements"] == []


def test_translations_have_the_same_keys():
    """French and English stay in step."""
    en, fr = (_json(ROOT / "translations" / f"{lang}.json") for lang in ("en", "fr"))
    assert _keys(en) == _keys(fr)


def test_every_sensor_has_an_icon_and_a_name():
    """Icons and translations follow the sensors."""
    keys = {description.key for description in SENSORS}
    assert set(_json(ROOT / "icons.json")["entity"]["sensor"]) == keys
    assert set(_json(ROOT / "translations/en.json")["entity"]["sensor"]) == keys
