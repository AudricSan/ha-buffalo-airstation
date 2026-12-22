"""Pure helpers behind the entity descriptions (no Home Assistant import)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .api import BuffaloData
    from .parsers import DeviceEntry, InfoData


def count_alive_by_connection(data: BuffaloData, connection: str) -> int | None:
    """Count alive clients of one kind ("wifi" or "wired"); None if unknown."""
    if data.devices is None:
        return None
    return sum(1 for d in data.devices if d.alive and d.connection == connection)


def weak_wifi(data: BuffaloData) -> bool | None:
    """True when the main SSID of a radio uses WEP or no security; None without WLAN data."""
    return None if data.wlan is None else data.wlan.weak


def wifi_attributes(data: BuffaloData, band: str) -> dict[str, Any]:
    """Attributes of a Wi-Fi binary sensor; band is "2g" or "5g"."""
    wlan = data.wlan
    return {
        "raw_status": getattr(data.info, f"wifi_{band}_status"),
        "channel": getattr(wlan, f"channel_{band}") if wlan else None,
        "bandwidth": getattr(wlan, f"bandwidth_{band}") if wlan else None,
        "security": getattr(wlan, f"security_{band}") if wlan else None,
        "ssid2_security": getattr(wlan, f"ssid2_security_{band}") if wlan else None,
        "channel_auto": getattr(wlan, f"channel_auto_{band}") if wlan else None,
    }


def ipv6_attributes(info: InfoData) -> dict[str, Any]:
    """Attributes of the IPv6 status sensor (empty DNS entries are dropped)."""
    return {
        "method": info.ipv6_method,
        "prefix": info.ipv6_prefix,
        "dns": [dns for dns in (info.ipv6_dns1, info.ipv6_dns2) if dns],
        "ce_address": info.ce_address,
    }


def tracker_attributes(device: DeviceEntry | None) -> dict[str, Any]:
    """Attributes of a device tracker (empty when the router no longer lists it)."""
    if device is None:
        return {}
    return {
        "upload_bps": device.upload_bps,
        "download_bps": device.download_bps,
        "connection": device.connection,
    }
