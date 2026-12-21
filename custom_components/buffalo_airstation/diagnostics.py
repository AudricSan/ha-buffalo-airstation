"""Diagnostics for the Buffalo AirStation (secrets, MACs, IPs and SSIDs redacted)."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import BuffaloConfigEntry
from .parsers import scrub_sensitive


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: BuffaloConfigEntry
) -> dict[str, Any]:
    """Return redacted diagnostics."""
    coordinator = entry.runtime_data
    data = coordinator.data
    return scrub_sensitive(
        {
            "entry": {
                "title": entry.title,
                "data": dict(entry.data),
                "options": dict(entry.options),
            },
            "last_update_success": coordinator.last_update_success,
            "device_entry_keys": data.device_keys if data else [],
            "data": asdict(data) if data else None,
        }
    )
