"""Async, read-only client for the Buffalo AirStation web UI.

The router has no real API: this logs in the way the browser does, scrapes a
few status pages and reads two read-only Ajax JSON categories. Nothing here
writes any setting.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
import logging
import re
from urllib.parse import quote

import aiohttp

from .const import DEVICE_LIST_TIMEOUT, REQUEST_DELAY, REQUEST_TIMEOUT
from .parsers import (
    DeviceEntry,
    InfoData,
    InterfaceStats,
    LeaseEntry,
    LogEntry,
    WlanInfo,
    extract_session_num,
    is_login_success,
    is_session_lost,
    js_date_string,
    parse_device_control,
    parse_dhcp_leases,
    parse_info,
    parse_log,
    parse_packets,
    parse_wlan_system_info,
)

_LOGGER = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
DATA_REFERER = "index_adv.html"

# Only read-only JSON categories may be requested.
READ_CATEGORIES = frozenset({"GetDeviceControl", "GetWlanSystemInfo"})
_FORBIDDEN_CATEGORY = re.compile(r"change|open", re.IGNORECASE)


class BuffaloError(Exception):
    """Base error."""


class BuffaloConnectionError(BuffaloError):
    """The router could not be reached."""


class BuffaloHttpError(BuffaloError):
    """The router answered with an HTTP error status."""


class BuffaloAuthError(BuffaloError):
    """Login was refused."""


class BuffaloSessionError(BuffaloError):
    """The session was lost and logging in again did not help."""


@dataclass
class BuffaloData:
    """Everything fetched during one poll."""

    info: InfoData
    packets: dict[str, InterfaceStats] | None = None
    leases: list[LeaseEntry] | None = None
    logs: list[LogEntry] | None = None
    devices: list[DeviceEntry] | None = None
    wlan: WlanInfo | None = None
    device_keys: list[str] = field(default_factory=list)


class BuffaloClient:
    """Client bound to one router."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        username: str,
        password: str,
        *,
        request_delay: float = REQUEST_DELAY,
        now: Callable[[], datetime] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._session = session
        self._host = host
        self._username = username
        self._password = password
        self._delay = request_delay
        self._now = now or (lambda: datetime.now().astimezone())
        self._sleep = sleep
        self._lock = asyncio.Lock()
        self._logged_in = False
        self._last_request: float | None = None

    # -- low level ---------------------------------------------------------

    @property
    def logged_in(self) -> bool:
        """Whether a session is believed to be open."""
        return self._logged_in

    async def _pause(self) -> None:
        if self._last_request is None or self._delay <= 0:
            return
        loop = asyncio.get_running_loop()
        remaining = self._delay - (loop.time() - self._last_request)
        if remaining > 0:
            await self._sleep(remaining)

    async def _request(
        self,
        path: str,
        *,
        data: dict[str, str] | None = None,
        referer: str | None = None,
        timeout: float | None = None,
    ) -> str:
        await self._pause()
        url = f"http://{self._host}/{path.lstrip('/')}"
        headers = {"User-Agent": USER_AGENT}
        if referer:
            headers["Referer"] = f"http://{self._host}/{referer}"
        method = "POST" if data is not None else "GET"
        try:
            async with asyncio.timeout(timeout or REQUEST_TIMEOUT):
                async with self._session.request(
                    method, url, data=data, headers=headers
                ) as response:
                    status = response.status
                    raw = await response.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise BuffaloConnectionError(
                f"Cannot reach the router: {type(err).__name__}"
            ) from err
        finally:
            self._last_request = asyncio.get_running_loop().time()
        if status >= 400:
            raise BuffaloHttpError(f"HTTP {status} for {path.split('?')[0]}")
        return raw.decode("utf-8", errors="replace")

    # -- session -----------------------------------------------------------

    async def _login(self) -> None:
        """Replay the browser login sequence."""
        self._logged_in = False
        page = await self._request("login_time.html")
        await self._request(
            "redirect.html",
            data={
                "PageName": "login_time.html",
                "nosave_PCTIME": js_date_string(self._now()),
                "nosave_session_num": extract_session_num(page),
            },
            referer="login_time.html",
        )
        page = await self._request("login.html")
        answer = await self._request(
            "login.html",
            data={
                "nosave_Username": self._username,
                "nosave_Password": self._password,
                "MobileDevice": "0",
                "nosave_session_num": extract_session_num(page),
            },
            referer="login.html",
        )
        if not is_login_success(answer):
            raise BuffaloAuthError("Login refused (wrong credentials or session busy)")
        await self._request("index.html", referer="login.html")
        await self._request("index_adv.html", referer="index.html")
        self._logged_in = True
        _LOGGER.debug("Logged in to the router")

    async def _logout(self) -> None:
        if not self._logged_in:
            return
        self._logged_in = False
        try:
            await self._request("logout.html", referer=DATA_REFERER)
        except BuffaloError as err:
            _LOGGER.debug("Logout failed: %s", err)

    async def async_logout(self) -> None:
        """Close the session (used on unload)."""
        async with self._lock:
            await self._logout()

    async def _get(self, path: str, *, timeout: float | None = None) -> str:
        """GET a data page, logging in again once if the session was lost."""
        if not self._logged_in:
            await self._login()
        page = await self._request(path, referer=DATA_REFERER, timeout=timeout)
        if is_session_lost(page):
            _LOGGER.debug("Session lost, logging in again")
            await self._login()
            page = await self._request(path, referer=DATA_REFERER, timeout=timeout)
            if is_session_lost(page):
                raise BuffaloSessionError("Session lost and re-login did not help")
        return page

    async def _ajax(self, category: str) -> str:
        if category not in READ_CATEGORIES or _FORBIDDEN_CATEGORY.search(category):
            raise ValueError(f"Category not allowed: {category}")
        stamp = quote(js_date_string(self._now()))
        timeout = DEVICE_LIST_TIMEOUT if category == "GetDeviceControl" else None
        return await self._get(
            f"Ajax_get_value.html&action={category}?timestampt={stamp}", timeout=timeout
        )

    # -- public ------------------------------------------------------------

    async def async_validate(self) -> InfoData:
        """Log in, read info.html and log out (config flow)."""
        async with self._lock:
            try:
                await self._login()
                return parse_info(await self._get("info.html"))
            finally:
                await self._logout()

    async def async_fetch_data(self, *, keep_session: bool) -> BuffaloData:
        """Fetch all pages. Only one poll runs at a time."""
        async with self._lock:
            try:
                return await self._fetch()
            finally:
                if not keep_session:
                    await self._logout()

    async def _fetch(self) -> BuffaloData:
        info = parse_info(await self._get("info.html"))
        if info.lan_mac is None and info.model is None:
            raise BuffaloError("info.html did not look like the expected page")
        data = BuffaloData(info=info)

        # Secondary pages: an HTTP error on one of them must not hide the rest.
        try:
            data.packets = parse_packets(await self._get("packet.html")) or None
        except BuffaloHttpError as err:
            _LOGGER.debug("packet.html unavailable: %s", err)
        try:
            data.leases = parse_dhcp_leases(await self._get("dhcps_lease.html"))
        except BuffaloHttpError as err:
            _LOGGER.debug("dhcps_lease.html unavailable: %s", err)
        try:
            data.logs = parse_log(await self._get("log_disp.html"))
        except BuffaloHttpError as err:
            _LOGGER.debug("log_disp.html unavailable: %s", err)
        try:
            devices, data.device_keys = parse_device_control(
                await self._ajax("GetDeviceControl")
            )
            # No key at all means the answer was not the expected JSON.
            data.devices = devices if data.device_keys else None
            _LOGGER.debug("GetDeviceControl first entry keys: %s", data.device_keys)
        except BuffaloHttpError as err:
            _LOGGER.debug("GetDeviceControl unavailable: %s", err)
        try:
            data.wlan = parse_wlan_system_info(await self._ajax("GetWlanSystemInfo"))
        except BuffaloHttpError as err:
            _LOGGER.debug("GetWlanSystemInfo unavailable: %s", err)
        return data
