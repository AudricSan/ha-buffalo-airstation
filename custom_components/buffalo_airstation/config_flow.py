"""Config flow for the Buffalo AirStation."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import format_mac

from .api import BuffaloAuthError, BuffaloClient, BuffaloError
from .const import (
    CONF_KEEP_SESSION,
    CONF_SCAN_INTERVAL,
    DEFAULT_HOST,
    DEFAULT_KEEP_SESSION,
    DEFAULT_NAME,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_USERNAME,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .coordinator import BuffaloConfigEntry
from .parsers import InfoData

_LOGGER = logging.getLogger(__name__)


def _clean_host(host: str) -> str:
    host = host.strip().removeprefix("http://").removeprefix("https://")
    return host.split("/")[0]


async def _validate(hass: HomeAssistant, host: str, username: str, password: str) -> InfoData:
    """Log in, read the router identity, log out."""
    client = BuffaloClient(async_get_clientsession(hass), host, username, password)
    return await client.async_validate()


class BuffaloConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """First step: host and credentials."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = _clean_host(user_input[CONF_HOST])
            try:
                info = await _validate(
                    self.hass, host, user_input[CONF_USERNAME], user_input[CONF_PASSWORD]
                )
            except BuffaloAuthError:
                errors["base"] = "invalid_auth"
            except BuffaloError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error while validating the router")
                errors["base"] = "unknown"
            else:
                if not info.lan_mac:
                    errors["base"] = "cannot_identify"
                else:
                    await self.async_set_unique_id(format_mac(info.lan_mac))
                    self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                    return self.async_create_entry(
                        title=info.model or DEFAULT_NAME,
                        data={**user_input, CONF_HOST: host},
                    )

        defaults = user_input or {}
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, DEFAULT_HOST)): str,
                vol.Required(
                    CONF_USERNAME, default=defaults.get(CONF_USERNAME, DEFAULT_USERNAME)
                ): str,
                vol.Required(CONF_PASSWORD, default=defaults.get(CONF_PASSWORD, "")): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start a reauthentication."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new password."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            try:
                await _validate(
                    self.hass,
                    entry.data[CONF_HOST],
                    entry.data[CONF_USERNAME],
                    user_input[CONF_PASSWORD],
                )
            except BuffaloAuthError:
                errors["base"] = "invalid_auth"
            except BuffaloError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error while validating the router")
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): str}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: BuffaloConfigEntry) -> BuffaloOptionsFlow:
        """Return the options flow."""
        return BuffaloOptionsFlow()


class BuffaloOptionsFlow(OptionsFlow):
    """Polling interval and session handling."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): vol.All(
                    vol.Coerce(int), vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL)
                ),
                vol.Required(
                    CONF_KEEP_SESSION,
                    default=options.get(CONF_KEEP_SESSION, DEFAULT_KEEP_SESSION),
                ): bool,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
