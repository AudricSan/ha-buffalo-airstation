"""Device trackers for clients seen by the Buffalo AirStation.

Trackers come from the GetDeviceControl JSON only. DHCP leases alone do not
tell whether a client is present, so they never create trackers. All trackers
are disabled by default.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.device_tracker import ScannerEntity, SourceType
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import BuffaloConfigEntry, BuffaloCoordinator
from .derived import tracker_attributes
from .parsers import DeviceEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BuffaloConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create a tracker for each device the router lists, as they appear."""
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def _add_new() -> None:
        new = []
        for device in coordinator.data.devices or []:
            if device.mac not in known:
                known.add(device.mac)
                new.append(BuffaloTracker(coordinator, device))
        if new:
            async_add_entities(new)

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))


class BuffaloTracker(CoordinatorEntity[BuffaloCoordinator], ScannerEntity):
    """A client of the router."""

    _attr_entity_registry_enabled_default = False  # also the ScannerEntity default
    _attr_has_entity_name = False

    def __init__(self, coordinator: BuffaloCoordinator, device: DeviceEntry) -> None:
        super().__init__(coordinator)
        self._mac = device.mac
        # ScannerEntity derives its unique_id from the MAC address.
        self._attr_name = device.name or device.mac
        # Attach to the client's own device (shared with other integrations
        # through the MAC connection) and link it to the router.
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_NETWORK_MAC, device.mac.lower())},
            via_device_id=coordinator.router_device_id,
            **({"name": device.name} if device.name else {}),
        )

    def _device(self) -> DeviceEntry | None:
        for device in self.coordinator.data.devices or []:
            if device.mac == self._mac:
                return device
        return None

    @property
    def source_type(self) -> SourceType:
        """Return the source type."""
        return SourceType.ROUTER

    @property
    def is_connected(self) -> bool:
        """True when the router lists the client as alive."""
        device = self._device()
        if device is None:
            return False
        return True if device.alive is None else device.alive

    @property
    def mac_address(self) -> str:
        """Return the MAC address."""
        return self._mac.lower()

    @property
    def ip_address(self) -> str | None:
        """Return the IPv4 address."""
        device = self._device()
        return device.ip if device else None

    @property
    def hostname(self) -> str | None:
        """Return the host name."""
        device = self._device()
        return device.name if device else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the client's rates and connection kind."""
        return tracker_attributes(self._device())
