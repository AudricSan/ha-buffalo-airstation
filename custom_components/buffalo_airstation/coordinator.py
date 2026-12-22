"""Data update coordinator for the Buffalo AirStation."""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import BuffaloAuthError, BuffaloClient, BuffaloData, BuffaloError
from .const import (
    CONF_KEEP_SESSION,
    CONF_SCAN_INTERVAL,
    DEFAULT_KEEP_SESSION,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    EVENT_LOG,
    EVENT_WAN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .parsers import is_log_event, is_wan_event, select_new_log_entries

_LOGGER = logging.getLogger(__name__)

# Consecutive login refusals before a reauth flow is started. One refusal can
# simply mean somebody else is using the web UI.
AUTH_FAILURES_BEFORE_REAUTH = 2

type BuffaloConfigEntry = ConfigEntry[BuffaloCoordinator]


class BuffaloCoordinator(DataUpdateCoordinator[BuffaloData]):
    """Poll the router at a low rate."""

    config_entry: BuffaloConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: BuffaloConfigEntry, client: BuffaloClient
    ) -> None:
        interval = int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        interval = max(MIN_SCAN_INTERVAL, min(MAX_SCAN_INTERVAL, interval))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
        )
        self.client = client
        self.keep_session: bool = entry.options.get(CONF_KEEP_SESSION, DEFAULT_KEEP_SESSION)
        self.router_device_id: str | None = None
        self._auth_failures = 0
        self._last_log_time: str | None = None
        self._seen_log: Counter[tuple[str, str, str]] = Counter()

    @property
    def router_id(self) -> str:
        """Stable id of the router (its LAN MAC, from the config entry)."""
        return self.config_entry.unique_id or self.config_entry.entry_id

    async def _async_update_data(self) -> BuffaloData:
        try:
            data = await self.client.async_fetch_data(keep_session=self.keep_session)
        except BuffaloAuthError as err:
            self._auth_failures += 1
            if self._auth_failures >= AUTH_FAILURES_BEFORE_REAUTH:
                raise ConfigEntryAuthFailed("Login refused by the router") from err
            raise UpdateFailed(f"Login refused: {err}") from err
        except BuffaloError as err:
            raise UpdateFailed(str(err)) from err
        self._auth_failures = 0
        self._fire_log_events(data)
        return data

    def _fire_log_events(self, data: BuffaloData) -> None:
        """Fire an event for each new log line.

        SYSTEM / PPPOE / MAP-E lines fire EVENT_WAN; AUTH / WIRELESS
        lines fire EVENT_LOG.
        """
        if data.logs is None:
            return
        new, self._last_log_time, self._seen_log = select_new_log_entries(
            data.logs, self._last_log_time, self._seen_log
        )
        for entry in new:
            if is_wan_event(entry):
                event = EVENT_WAN
            elif is_log_event(entry):
                event = EVENT_LOG
            else:
                continue
            self.hass.bus.async_fire(
                event,
                {
                    "entry_id": self.config_entry.entry_id,
                    "time": entry.time,
                    "type": entry.type,
                    "message": entry.message,
                },
            )

    async def async_shutdown(self) -> None:
        """Close the router session, then stop polling."""
        await super().async_shutdown()
        await self.client.async_logout()
