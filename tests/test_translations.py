"""Static checks on manifest, strings and translations."""

from __future__ import annotations

import json
from pathlib import Path
import re

import pytest

PACKAGE = Path(__file__).resolve().parent.parent / "custom_components" / "buffalo_airstation"
LANGS = ("en", "fr", "ja")


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _flat(node, prefix: str = "") -> set[str]:
    if isinstance(node, dict):
        keys: set[str] = set()
        for key, value in node.items():
            keys |= _flat(value, f"{prefix}{key}.")
        return keys
    return {prefix.rstrip(".")}


def test_manifest() -> None:
    manifest = _load(PACKAGE / "manifest.json")
    assert manifest["domain"] == "buffalo_airstation"
    assert manifest["config_flow"] is True
    assert manifest["iot_class"] == "local_polling"
    assert manifest["integration_type"] == "device"
    assert manifest["requirements"] == []
    assert manifest["version"] == "0.2.0"


def test_hacs_json() -> None:
    hacs = _load(PACKAGE.parent.parent / "hacs.json")
    assert hacs["render_readme"] is True and hacs["homeassistant"] == "2026.12.0"


def test_translations_have_identical_keys() -> None:
    reference = _flat(_load(PACKAGE / "strings.json"))
    assert reference
    for lang in LANGS:
        assert _flat(_load(PACKAGE / "translations" / f"{lang}.json")) == reference, lang


def test_strings_json_matches_english() -> None:
    assert _load(PACKAGE / "strings.json") == _load(PACKAGE / "translations" / "en.json")


def test_french_has_accents_and_japanese_is_japanese() -> None:
    fr = (PACKAGE / "translations" / "fr.json").read_text(encoding="utf-8")
    ja = (PACKAGE / "translations" / "ja.json").read_text(encoding="utf-8")
    assert "Méthode de connexion" in fr and "Appareils connectés" in fr
    assert "接続中の機器数" in ja


@pytest.mark.parametrize("lang", LANGS)
def test_every_translation_key_used_in_code_has_a_name(lang: str) -> None:
    """Each translation_key in sensor.py / binary_sensor.py exists in the file."""
    data = _load(PACKAGE / "translations" / f"{lang}.json")["entity"]
    sensor_src = (PACKAGE / "sensor.py").read_text(encoding="utf-8")
    binary_src = (PACKAGE / "binary_sensor.py").read_text(encoding="utf-8")

    sensor_keys = set(re.findall(r'translation_key="([a-z0-9_]+)"', sensor_src))
    for iface in ("wan", "lan", "wifi_2g", "wifi_5g", "guest"):
        for suffix in ("packets_sent", "packets_received", "tx_errors", "rx_errors"):
            sensor_keys.add(f"{iface}_{suffix}")
    assert sensor_keys <= set(data["sensor"]), sensor_keys - set(data["sensor"])
    assert set(data["sensor"]) <= sensor_keys

    binary_keys = set(re.findall(r'translation_key="([a-z0-9_]+)"', binary_src))
    assert binary_keys == set(data["binary_sensor"])

    assert set(data["sensor"]["internet_status"]["state"]) == {"connected", "disconnected", "other"}


def test_no_write_actions_in_code() -> None:
    """The integration must stay read-only."""
    forbidden = re.compile(r"reboot|wps|Change|switch\.|button\.", re.IGNORECASE)
    for name in ("api.py", "sensor.py", "binary_sensor.py", "device_tracker.py", "coordinator.py"):
        text = (PACKAGE / name).read_text(encoding="utf-8")
        # api.py legitimately names the forbidden words in its allow-list guard.
        text = text.replace('_FORBIDDEN_CATEGORY = re.compile(r"change|open", re.IGNORECASE)', "")
        assert not forbidden.search(text), name
