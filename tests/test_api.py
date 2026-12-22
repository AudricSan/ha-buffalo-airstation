"""Tests for the API client with a fake aiohttp session (no network)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("aiohttp")

import aiohttp  # noqa: E402

from custom_components.buffalo_airstation import api  # noqa: E402

JST = timezone(timedelta(hours=9))


class FakeResponse:
    def __init__(self, status: int, body: str, delay: float = 0) -> None:
        self.status = status
        self._body = body.encode("utf-8")
        self._delay = delay

    async def read(self) -> bytes:
        if self._delay:
            await asyncio.sleep(self._delay)
        return self._body

    async def __aenter__(self) -> FakeResponse:
        return self

    async def __aexit__(self, *exc) -> None:
        return None


class FakeSession:
    """Routes (method, path) to canned bodies; records every call."""

    def __init__(self, fixture_text, *, lose_session_on: set[str] | None = None) -> None:
        self.calls: list[tuple[str, str, dict | None, dict]] = []
        self.fixture_text = fixture_text
        self.login_ok = True
        self.lose_session_on = lose_session_on or set()
        self.lost_once: set[str] = set()
        self.fail_with: Exception | None = None
        self.status_for: dict[str, int] = {}
        self.device_list_delay = 0.0

    def request(self, method, url, data=None, headers=None):
        if self.fail_with:
            raise self.fail_with
        path = url.split("/", 3)[3]
        self.calls.append((method, path, data, headers or {}))
        name = path.split("?")[0].split("&")[0]
        status = self.status_for.get(name, 200)
        if status >= 400:
            return FakeResponse(status, "")
        if name in self.lose_session_on and name not in self.lost_once:
            self.lost_once.add(name)
            return FakeResponse(200, self.fixture_text("redirect_page.html"))
        if name == "login_time.html":
            return FakeResponse(200, self.fixture_text("login_time.html"))
        if name == "login.html":
            if method == "POST":
                body = "login_ok.html" if self.login_ok else "login_failed.html"
                return FakeResponse(200, self.fixture_text(body))
            return FakeResponse(200, self.fixture_text("login_failed.html"))
        if name == "Ajax_get_value.html":
            if "GetDeviceControl" in path:
                return FakeResponse(
                    200, self.fixture_text("device_control.json"), self.device_list_delay
                )
            return FakeResponse(200, self.fixture_text("wlan_system_info.json"))
        if name in ("info.html", "packet.html", "dhcps_lease.html", "log_disp.html"):
            return FakeResponse(200, self.fixture_text(name))
        return FakeResponse(200, "<html></html>")

    def names(self) -> list[str]:
        return [c[1].split("?")[0].split("&")[0] for c in self.calls]


def make_client(session: FakeSession) -> api.BuffaloClient:
    return api.BuffaloClient(
        session,  # type: ignore[arg-type]
        "192.168.11.1",
        "admin",
        "hunter2",
        request_delay=0,
        now=lambda: datetime(2026, 12, 22, 12, 0, 0, tzinfo=JST),
    )


def test_fetch_all_logs_in_and_out(fixture_text) -> None:
    session = FakeSession(fixture_text)
    data = asyncio.run(make_client(session).async_fetch_data(keep_session=False))

    assert data.info.model == "WSR-1166DHPL2"
    assert len(data.packets) == 4
    assert len(data.leases) == 5
    assert len(data.logs) == 8
    assert len(data.devices) == 3 and "MAC" in data.device_keys
    assert data.wlan.channel_5g == 36
    names = session.names()
    assert names[:7] == [
        "login_time.html", "redirect.html", "login.html", "login.html",
        "index.html", "index_adv.html", "info.html",
    ]  # fmt: skip
    assert names[-1] == "logout.html"

    redirect = session.calls[1]
    assert redirect[0] == "POST"
    assert redirect[2] == {
        "PageName": "login_time.html",
        "nosave_PCTIME": "Tue Dec 22 2026 12:00:00 GMT+0900",
        "nosave_session_num": "364412075",
    }
    login = session.calls[3]
    assert login[2]["nosave_Username"] == "admin"
    assert login[2]["MobileDevice"] == "0"
    # Data pages carry the browser Referer.
    info_call = session.calls[6]
    assert info_call[3]["Referer"] == "http://192.168.11.1/index_adv.html"
    # The Ajax URL keeps the router's odd "&action=...?timestampt=" shape.
    ajax = [c[1] for c in session.calls if c[1].startswith("Ajax_get_value.html")]
    assert ajax[0].startswith("Ajax_get_value.html&action=GetDeviceControl?timestampt=Tue%20Dec%2022%202026%2012%3A00%3A00%20GMT%2B0900")
    assert {a.split("action=")[1].split("?")[0] for a in ajax} == {"GetDeviceControl", "GetWlanSystemInfo"}


def test_keep_session_skips_logout_and_reuses_login(fixture_text) -> None:
    session = FakeSession(fixture_text)
    client = make_client(session)

    async def run() -> None:
        await client.async_fetch_data(keep_session=True)
        await client.async_fetch_data(keep_session=True)

    asyncio.run(run())
    names = session.names()
    assert names.count("logout.html") == 0
    assert names.count("redirect.html") == 1  # a single login for two polls
    assert names.count("info.html") == 2


def test_session_lost_triggers_one_relogin_and_retry(fixture_text) -> None:
    session = FakeSession(fixture_text, lose_session_on={"packet.html"})
    data = asyncio.run(make_client(session).async_fetch_data(keep_session=False))
    names = session.names()
    assert names.count("redirect.html") == 2  # initial login + one re-login
    assert names.count("packet.html") == 2  # retried once
    assert len(data.packets) == 4


def test_session_lost_twice_raises(fixture_text) -> None:
    session = FakeSession(fixture_text)
    session.lose_session_on = {"info.html"}
    # Make the loss permanent for this page.
    original = session.request

    def always_lost(method, url, data=None, headers=None):
        if "info.html" in url:
            session.calls.append((method, url.split("/", 3)[3], data, headers or {}))
            return FakeResponse(200, fixture_text("redirect_page.html"))
        return original(method, url, data, headers)

    session.request = always_lost  # type: ignore[method-assign]
    with pytest.raises(api.BuffaloSessionError):
        asyncio.run(make_client(session).async_fetch_data(keep_session=False))
    assert session.names()[-1] == "logout.html"  # still logs out


def test_bad_credentials(fixture_text) -> None:
    session = FakeSession(fixture_text)
    session.login_ok = False
    with pytest.raises(api.BuffaloAuthError):
        asyncio.run(make_client(session).async_validate())
    assert "logout.html" not in session.names()


def test_validate_reads_identity_and_logs_out(fixture_text) -> None:
    session = FakeSession(fixture_text)
    info = asyncio.run(make_client(session).async_validate())
    assert info.lan_mac == "02:00:00:00:00:01"
    assert session.names()[-1] == "logout.html"


def test_connection_error_is_wrapped(fixture_text) -> None:
    session = FakeSession(fixture_text)
    session.fail_with = aiohttp.ClientConnectionError("boom")
    with pytest.raises(api.BuffaloConnectionError):
        asyncio.run(make_client(session).async_validate())


def test_secondary_page_http_error_is_tolerated(fixture_text) -> None:
    session = FakeSession(fixture_text)
    session.status_for["log_disp.html"] = 404
    data = asyncio.run(make_client(session).async_fetch_data(keep_session=False))
    assert data.logs is None
    assert len(data.leases) == 5


def test_slow_device_list_gets_its_own_timeout(fixture_text, monkeypatch) -> None:
    # The WSR-1166DHPL2 takes about 28 s to answer GetDeviceControl, well over
    # the timeout of the other pages.
    monkeypatch.setattr(api, "REQUEST_TIMEOUT", 0.05)
    monkeypatch.setattr(api, "DEVICE_LIST_TIMEOUT", 1)
    session = FakeSession(fixture_text)
    session.device_list_delay = 0.2
    data = asyncio.run(make_client(session).async_fetch_data(keep_session=False))
    assert len(data.devices) == 3


def test_info_page_http_error_fails(fixture_text) -> None:
    session = FakeSession(fixture_text)
    session.status_for["info.html"] = 500
    with pytest.raises(api.BuffaloHttpError):
        asyncio.run(make_client(session).async_fetch_data(keep_session=False))


def test_only_one_poll_at_a_time(fixture_text) -> None:
    session = FakeSession(fixture_text)
    client = make_client(session)
    active = 0
    peak = 0
    original = client._fetch  # noqa: SLF001

    async def tracked():
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0)
        try:
            return await original()
        finally:
            active -= 1

    client._fetch = tracked  # type: ignore[method-assign]  # noqa: SLF001

    async def run() -> None:
        await asyncio.gather(
            client.async_fetch_data(keep_session=False),
            client.async_fetch_data(keep_session=False),
        )

    asyncio.run(run())
    assert peak == 1


def test_forbidden_categories_are_refused(fixture_text) -> None:
    client = make_client(FakeSession(fixture_text))
    for category in ("GetWlanChange", "Open", "RebootChange", "GetSomethingElse"):
        with pytest.raises(ValueError):
            asyncio.run(client._ajax(category))  # noqa: SLF001
