"""Buffalo AirStation: read-only status of a Buffalo router."""

from __future__ import annotations

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from .api import BuffaloClient
from .coordinator import BuffaloConfigEntry, BuffaloCoordinator
from .entity import router_device_kwargs

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.DEVICE_TRACKER]


async def async_setup_entry(hass: HomeAssistant, entry: BuffaloConfigEntry) -> bool:
    """Set up a router from a config entry."""
    client = BuffaloClient(
        async_get_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        now=dt_util.now,
    )
    coordinator = BuffaloCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    # Create the router device now: platforms start concurrently and the
    # trackers need its registry id for via_device_id.
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, **router_device_kwargs(coordinator)
    )
    coordinator.router_device_id = device.id

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_on_update))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BuffaloConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_shutdown()
    return unloaded


async def _async_reload_on_update(hass: HomeAssistant, entry: BuffaloConfigEntry) -> None:
    """Reload when the options change."""
    await hass.config_entries.async_reload(entry.entry_id)
