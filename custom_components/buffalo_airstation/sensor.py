"""Sensors for the Buffalo AirStation."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import StateType

from .api import BuffaloData
from .const import INTERFACES
from .coordinator import BuffaloConfigEntry, BuffaloCoordinator
from .derived import count_alive_by_connection, ipv6_attributes
from .entity import BuffaloEntity
from .parsers import (
    INTERNET_CONNECTED,
    INTERNET_DISCONNECTED,
    INTERNET_OTHER,
    LEASE_AUTO,
    LEASE_MANUAL,
    LogEntry,
)

PARALLEL_UPDATES = 0

PACKETS = "packets"


@dataclass(frozen=True, kw_only=True)
class BuffaloSensorDescription(SensorEntityDescription):
    """Sensor description with accessors on the parsed data."""

    value_fn: Callable[[BuffaloData], StateType]
    attrs_fn: Callable[[BuffaloData], dict[str, Any]] | None = None


def _count_alive(data: BuffaloData) -> int | None:
    if data.devices is None:
        return None
    if not data.devices and any(key.upper() != "NULL" for key in data.device_keys):
        # Entries exist but none could be parsed: unknown, not zero.
        return None
    if any(device.alive is not None for device in data.devices):
        return sum(1 for device in data.devices if device.alive)
    return len(data.devices)


def _lease_count(data: BuffaloData, kind: str) -> int:
    return sum(1 for lease in data.leases or [] if lease.kind == kind)


def _last_log(data: BuffaloData) -> LogEntry | None:
    return data.logs[0] if data.logs else None


def _packet_value(iface: str, attr: str) -> Callable[[BuffaloData], StateType]:
    def _value(data: BuffaloData) -> StateType:
        stats = (data.packets or {}).get(iface)
        return getattr(stats, attr) if stats else None

    return _value


STATIC_SENSORS: tuple[BuffaloSensorDescription, ...] = (
    BuffaloSensorDescription(
        key="connection_method",
        translation_key="connection_method",
        value_fn=lambda d: d.info.connection_method,
    ),
    BuffaloSensorDescription(
        key="internet_status",
        translation_key="internet_status",
        device_class=SensorDeviceClass.ENUM,
        options=[INTERNET_CONNECTED, INTERNET_DISCONNECTED, INTERNET_OTHER],
        value_fn=lambda d: d.info.internet_status,
        attrs_fn=lambda d: {"raw_status": d.info.mape_status_raw},
    ),
    BuffaloSensorDescription(
        key="ipv4_address",
        translation_key="ipv4_address",
        value_fn=lambda d: d.info.ipv4 or None,
    ),
    BuffaloSensorDescription(
        key="available_ports",
        translation_key="available_ports",
        value_fn=lambda d: d.info.port_count,
        attrs_fn=lambda d: {"port_ranges": d.info.port_ranges},
    ),
    BuffaloSensorDescription(
        key="wan_link",
        translation_key="wan_link",
        value_fn=lambda d: d.info.wan_link,
    ),
    BuffaloSensorDescription(
        key="ipv6_status",
        translation_key="ipv6_status",
        value_fn=lambda d: d.info.ipv6_status,
        attrs_fn=lambda d: ipv6_attributes(d.info),
    ),
    BuffaloSensorDescription(
        key="ipv6_address",
        translation_key="ipv6_address",
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.info.ipv6_address,
        attrs_fn=lambda d: {
            "prefix": d.info.ipv6_prefix,
            "dns1": d.info.ipv6_dns1,
            "dns2": d.info.ipv6_dns2,
        },
    ),
    BuffaloSensorDescription(
        key="firmware",
        translation_key="firmware",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.info.firmware,
        attrs_fn=lambda d: {"operation_mode": d.info.operation_mode},
    ),
    BuffaloSensorDescription(
        key="dhcp_leases",
        translation_key="dhcp_leases",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: None if d.leases is None else len(d.leases),
        attrs_fn=lambda d: {
            "auto": _lease_count(d, LEASE_AUTO),
            "manual": _lease_count(d, LEASE_MANUAL),
        },
    ),
    BuffaloSensorDescription(
        key="last_log_event",
        translation_key="last_log_event",
        value_fn=lambda d: (_last_log(d).message[:255] if _last_log(d) else None),
        attrs_fn=lambda d: (
            {"time": _last_log(d).time, "type": _last_log(d).type} if _last_log(d) else {}
        ),
    ),
    BuffaloSensorDescription(
        key="connected_devices",
        translation_key="connected_devices",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_count_alive,
    ),
    BuffaloSensorDescription(
        key="wifi_devices",
        translation_key="wifi_devices",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: count_alive_by_connection(d, "wifi"),
    ),
    BuffaloSensorDescription(
        key="wired_devices",
        translation_key="wired_devices",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: count_alive_by_connection(d, "wired"),
    ),
)


def _packet_descriptions(iface: str) -> tuple[BuffaloSensorDescription, ...]:
    common = {
        "state_class": SensorStateClass.TOTAL_INCREASING,
        "native_unit_of_measurement": PACKETS,
    }
    return (
        BuffaloSensorDescription(
            key=f"{iface}_packets_sent",
            translation_key=f"{iface}_packets_sent",
            value_fn=_packet_value(iface, "tx_ok"),
            **common,
        ),
        BuffaloSensorDescription(
            key=f"{iface}_packets_received",
            translation_key=f"{iface}_packets_received",
            value_fn=_packet_value(iface, "rx_ok"),
            **common,
        ),
        BuffaloSensorDescription(
            key=f"{iface}_tx_errors",
            translation_key=f"{iface}_tx_errors",
            entity_category=EntityCategory.DIAGNOSTIC,
            value_fn=_packet_value(iface, "tx_err"),
            **common,
        ),
        BuffaloSensorDescription(
            key=f"{iface}_rx_errors",
            translation_key=f"{iface}_rx_errors",
            entity_category=EntityCategory.DIAGNOSTIC,
            value_fn=_packet_value(iface, "rx_err"),
            **common,
        ),
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BuffaloConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    descriptions = list(STATIC_SENSORS)
    present = coordinator.data.packets or {}
    for iface in INTERFACES:
        # The guest port row only exists when the guest port is enabled.
        if iface in present or (iface != "guest" and not present):
            descriptions.extend(_packet_descriptions(iface))
    async_add_entities(BuffaloSensor(coordinator, desc) for desc in descriptions)


class BuffaloSensor(BuffaloEntity, SensorEntity):
    """A value read from the router."""

    entity_description: BuffaloSensorDescription

    def __init__(
        self, coordinator: BuffaloCoordinator, description: BuffaloSensorDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType:
        """Return the state."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra attributes."""
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data)
