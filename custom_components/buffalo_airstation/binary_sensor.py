"""Binary sensors for the Buffalo AirStation."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import BuffaloData
from .coordinator import BuffaloConfigEntry, BuffaloCoordinator
from .derived import weak_wifi, wifi_attributes
from .entity import BuffaloEntity
from .parsers import INTERNET_CONNECTED

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class BuffaloBinarySensorDescription(BinarySensorEntityDescription):
    """Binary sensor description with accessors on the parsed data."""

    value_fn: Callable[[BuffaloData], bool | None]
    attrs_fn: Callable[[BuffaloData], dict[str, Any]] | None = None


def _internet(data: BuffaloData) -> bool | None:
    status = data.info.internet_status
    return None if status is None else status == INTERNET_CONNECTED


BINARY_SENSORS: tuple[BuffaloBinarySensorDescription, ...] = (
    BuffaloBinarySensorDescription(
        key="internet",
        translation_key="internet",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=_internet,
        attrs_fn=lambda d: {"raw_status": d.info.mape_status_raw},
    ),
    BuffaloBinarySensorDescription(
        key="wifi_2g",
        translation_key="wifi_2g",
        value_fn=lambda d: d.info.wifi_2g_enabled,
        attrs_fn=lambda d: wifi_attributes(d, "2g"),
    ),
    BuffaloBinarySensorDescription(
        key="wifi_5g",
        translation_key="wifi_5g",
        value_fn=lambda d: d.info.wifi_5g_enabled,
        attrs_fn=lambda d: wifi_attributes(d, "5g"),
    ),
    BuffaloBinarySensorDescription(
        key="weak_wifi",
        translation_key="weak_wifi",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=weak_wifi,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BuffaloConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the binary sensors."""
    coordinator = entry.runtime_data
    async_add_entities(BuffaloBinarySensor(coordinator, desc) for desc in BINARY_SENSORS)


class BuffaloBinarySensor(BuffaloEntity, BinarySensorEntity):
    """A boolean status read from the router."""

    entity_description: BuffaloBinarySensorDescription

    def __init__(
        self, coordinator: BuffaloCoordinator, description: BuffaloBinarySensorDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra attributes."""
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data)
