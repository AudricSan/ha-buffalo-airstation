"""Tests for the pure helpers behind the entity descriptions."""

from __future__ import annotations

import dataclasses

import pytest

pytest.importorskip("aiohttp")

from custom_components.buffalo_airstation import derived  # noqa: E402
from custom_components.buffalo_airstation.api import BuffaloData  # noqa: E402
from custom_components.buffalo_airstation.parsers import (  # noqa: E402
    parse_device_control,
    parse_info,
    parse_wlan_system_info,
)


@pytest.fixture
def data(fixture_text) -> BuffaloData:
    devices, keys = parse_device_control(fixture_text("device_control_real.json"))
    return BuffaloData(
        info=parse_info(fixture_text("info.html")),
        devices=devices,
        wlan=parse_wlan_system_info(fixture_text("wlan_system_info_ssid2.json")),
        device_keys=keys,
    )


def test_counts_alive_by_connection(data) -> None:
    assert derived.count_alive_by_connection(data, "wifi") == 2
    assert derived.count_alive_by_connection(data, "wired") == 0


def test_count_is_none_without_devices(data) -> None:
    data.devices = None
    assert derived.count_alive_by_connection(data, "wifi") is None
    assert derived.count_alive_by_connection(data, "wired") is None


def test_weak_wifi(data) -> None:
    assert derived.weak_wifi(data) is False  # SSID2 is WEP64 but ignored
    data.wlan = dataclasses.replace(data.wlan, security_5g="WEP64")
    assert derived.weak_wifi(data) is True
    data.wlan = None
    assert derived.weak_wifi(data) is None


def test_wifi_attributes(data) -> None:
    attrs = derived.wifi_attributes(data, "2g")
    assert set(attrs) == {
        "raw_status",
        "channel",
        "bandwidth",
        "security",
        "ssid2_security",
        "channel_auto",
    }
    assert attrs["ssid2_security"] == data.wlan.ssid2_security_2g
    data.wlan = None
    assert derived.wifi_attributes(data, "5g")["security"] is None


def test_ipv6_attributes(data) -> None:
    info = data.info
    attrs = derived.ipv6_attributes(info)
    assert attrs["prefix"] == info.ipv6_prefix
    assert attrs["ce_address"] == info.ce_address
    assert attrs["dns"] == [d for d in (info.ipv6_dns1, info.ipv6_dns2) if d]
    assert attrs["method"] == info.ipv6_method


def test_tracker_attributes(data) -> None:
    wired = next(d for d in data.devices if d.connection == "wired")
    attrs = derived.tracker_attributes(wired)
    assert attrs == {
        "upload_bps": wired.upload_bps,
        "download_bps": wired.download_bps,
        "connection": "wired",
    }
    assert attrs["download_bps"] == 1_500_000
    assert derived.tracker_attributes(None) == {}
