"""Base entity for the Buffalo AirStation."""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DEFAULT_NAME, DOMAIN, MANUFACTURER
from .coordinator import BuffaloCoordinator


class BuffaloEntity(CoordinatorEntity[BuffaloCoordinator]):
    """Entity attached to the single router device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: BuffaloCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.router_id}_{key}"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the router device."""
        coordinator = self.coordinator
        info = coordinator.data.info if coordinator.data else None
        connections = set()
        if info and info.lan_mac:
            connections.add((CONNECTION_NETWORK_MAC, coordinator.router_id))
        return DeviceInfo(
            identifiers={(DOMAIN, coordinator.router_id)},
            connections=connections,
            manufacturer=MANUFACTURER,
            model=(info.model if info else None) or DEFAULT_NAME,
            name=DEFAULT_NAME,
            sw_version=info.firmware if info else None,
            configuration_url=f"http://{coordinator.config_entry.data['host']}/",
        )
