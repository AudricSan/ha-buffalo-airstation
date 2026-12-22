"""Tests for the pure parsers (no Home Assistant needed)."""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timedelta, timezone

import pytest

from custom_components.buffalo_airstation import parsers as p


# -- entities -----------------------------------------------------------------


def test_decode_entities_without_semicolon() -> None:
    assert p.decode_entities("&#49&#57&#50&#46&#48&#46&#50&#46&#49&#48") == "192.0.2.10"


def test_decode_entities_with_semicolon() -> None:
    assert p.decode_entities("&#49;&#57;&#50;.&#49;&#54;&#56;") == "192.168"


def test_decode_entities_mixed_and_hex_and_named() -> None:
    assert p.decode_entities("0&#50;:&#48;0:AB") == "02:00:AB"
    assert p.decode_entities("LAN&#x28;5GHz&#x29;") == "LAN(5GHz)"
    assert p.decode_entities("a&nbsp;b &amp; c") == "a\xa0b & c"
    assert p.decode_entities("&#99999999999;") == "�"  # out of range: no exception


def test_clean_text_collapses_whitespace_and_tags() -> None:
    assert p.clean_text(" a&nbsp;&nbsp;b<br>c\r\n  d ") == "a b c d"


# -- session / login ----------------------------------------------------------


def test_session_lost_detection(fixture_text) -> None:
    redirect = fixture_text("redirect_page.html")
    assert len(redirect) < 600
    assert p.is_session_lost(redirect)
    assert not p.is_session_lost(fixture_text("info.html"))
    # A big page mentioning login_time.html must not count as a lost session.
    assert not p.is_session_lost("login_time.html" + "x" * 5000)


def test_login_success_detection(fixture_text) -> None:
    assert p.is_login_success(fixture_text("login_ok.html"))
    assert not p.is_login_success(fixture_text("login_failed.html"))


def test_extract_session_num(fixture_text) -> None:
    assert p.extract_session_num(fixture_text("login_time.html")) == "364412075"
    assert p.extract_session_num(fixture_text("login_failed.html")) == ""
    assert p.extract_session_num("<html></html>") == ""


def test_js_date_string() -> None:
    jst = timezone(timedelta(hours=9))
    assert p.js_date_string(datetime(2026, 12, 22, 12, 0, 0, tzinfo=jst)) == (
        "Tue Dec 22 2026 12:00:00 GMT+0900"
    )
    west = timezone(timedelta(hours=-3, minutes=-30))
    assert p.js_date_string(datetime(2026, 1, 3, 4, 5, 6, tzinfo=west)).endswith("GMT-0330")


# -- info.html ----------------------------------------------------------------


def test_parse_info(fixture_text) -> None:
    info = p.parse_info(fixture_text("info.html"))
    assert info.product == "WSR-1166DHPL2 Ver.2.07(R11.75/B1.10)"
    assert info.model == "WSR-1166DHPL2"
    assert info.firmware == "2.07(R11.75/B1.10)"
    assert info.operation_mode == "ルーターモード"
    assert info.connection_method == "v6プラスを使用する"
    assert info.mape_status_raw == "通信中"
    assert info.internet_status == "connected"
    assert info.ipv4 == "192.0.2.10"
    assert info.ce_address == "2001:db8:0:1::1"
    assert info.wan_link == "1000Base-T (全二重)"
    assert info.wan_mac == "02:00:00:00:00:01"
    assert info.lan_ip == "192.168.11.1"
    assert info.lan_mac == "02:00:00:00:00:01"
    assert info.device_name == "AP020000000001"
    assert info.ipv6_method == "NDプロキシ接続"
    assert info.ipv6_status == "NDプロキシ"
    assert info.ipv6_address == "2001:db8:0:1::1"
    assert info.ipv6_prefix == "2001:db8:0:1::/64"
    assert info.ipv6_dns1 == "2001:db8:7f01:b::3"  # "(自動取得)" suffix removed
    assert info.ipv6_dns2 == "2001:db8:7f01:a::3"
    assert info.wifi_2g_status == "制限なし"
    assert info.wifi_2g_enabled is True
    assert info.wifi_5g_enabled is True


def test_parse_info_port_ranges(fixture_text) -> None:
    info = p.parse_info(fixture_text("info.html"))
    assert len(info.port_ranges) == 15
    assert info.port_ranges[0] == "4912-4927"
    assert info.port_ranges[-1] == "62256-62271"
    assert info.port_count == 15 * 16


def test_parse_port_ranges_edge_cases() -> None:
    assert p.parse_port_ranges("1000-1015, 2000-2015") == (["1000-1015", "2000-2015"], 32)
    assert p.parse_port_ranges("80") == (["80"], 1)
    assert p.parse_port_ranges("") == ([], 0)
    assert p.parse_port_ranges(None) == ([], 0)
    assert p.parse_port_ranges("10-5, abc") == ([], 0)


def test_parse_info_disconnected_variant(fixture_text) -> None:
    info = p.parse_info(fixture_text("info_disconnected.html"))
    assert info.mape_status_raw == "未接続"
    assert info.internet_status == "disconnected"
    assert info.wifi_5g_status == "使用しない"
    assert info.wifi_5g_enabled is False
    assert info.wifi_2g_enabled is True
    assert info.ipv6_address is None


def test_parse_info_garbage_is_safe() -> None:
    info = p.parse_info("<html>nothing here</html>")
    assert info.model is None and info.lan_mac is None and info.port_count is None
    assert info.internet_status is None and info.wifi_2g_enabled is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("通信中", "connected"),
        ("未接続", "disconnected"),
        ("接続されていません", "disconnected"),
        ("通信していません", "disconnected"),
        ("初期化中", "other"),
        ("", None),
        (None, None),
    ],
)
def test_classify_internet_status(raw, expected) -> None:
    assert p.classify_internet_status(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("制限なし", True), ("制限あり", True), ("使用しない", False), ("無効", False), ("???", None), ("", None)],
)
def test_classify_wifi_status(raw, expected) -> None:
    assert p.classify_wifi_status(raw) is expected


# -- packet.html --------------------------------------------------------------


def test_parse_packets(fixture_text) -> None:
    packets = p.parse_packets(fixture_text("packet.html"))
    assert set(packets) == {"wan", "lan", "wifi_2g", "wifi_5g"}  # guest row hidden
    assert packets["wan"] == p.InterfaceStats(55858171, 7237, 25785753, 0)
    assert packets["lan"] == p.InterfaceStats(296473644, 0, 335363326, 0)
    assert packets["wifi_2g"] == p.InterfaceStats(206987499, 811, 83141651, 0)
    assert packets["wifi_5g"] == p.InterfaceStats(149677838, 46082, 70477943, 0)


def test_parse_packets_guest_visible(fixture_text) -> None:
    packets = p.parse_packets(fixture_text("packet_guest.html"))
    assert packets["guest"] == p.InterfaceStats(0, 0, 0, 0)
    assert len(packets) == 5


def test_parse_packets_garbage() -> None:
    assert p.parse_packets("<html></html>") == {}


# -- dhcps_lease.html ---------------------------------------------------------


def test_parse_dhcp_leases(fixture_text) -> None:
    leases = p.parse_dhcp_leases(fixture_text("dhcps_lease.html"))
    assert len(leases) == 5
    assert leases[0] == p.LeaseEntry("192.168.11.51", "02:00:00:00:00:11", "--:--:--", "manual", False)
    # Semicolon style entities and mixed digit/letter MAC.
    assert leases[1].ip == "192.168.11.54"
    assert leases[1].mac == "02:00:00:00:00:1A"
    assert leases[2].mac == "02:00:00:00:00:AB"
    assert leases[3].kind == "auto" and leases[3].period == "11:59:30"
    # "(*)" marks the browsing client and must not end up in the IP.
    assert leases[4].ip == "192.168.11.30"
    assert leases[4].is_current_client is True
    assert [lease.kind for lease in leases].count("manual") == 3


def test_parse_dhcp_leases_empty() -> None:
    assert p.parse_dhcp_leases("<html></html>") == []


# -- log_disp.html ------------------------------------------------------------


def test_parse_log(fixture_text) -> None:
    logs = p.parse_log(fixture_text("log_disp.html"))
    assert len(logs) == 8
    assert logs[0].time == "2026/12/22 06:44:28"
    assert logs[0].type == "CONFIGURE"
    assert logs[0].message == "Setup -> Wizard & Overview configuration change"
    assert logs[-1].message == "NTP Server Start"
    assert [log.type for log in logs if p.is_wan_event(log)] == ["MAP-E", "PPPOE", "SYSTEM"]
    assert logs == sorted(logs, key=lambda e: e.time, reverse=True)  # newest first


def test_parse_log_empty() -> None:
    assert p.parse_log("<html></html>") == []


def _entry(time: str, kind: str = "SYSTEM", msg: str = "m") -> p.LogEntry:
    return p.LogEntry(time, kind, msg)


def test_select_new_log_entries_baseline_then_new() -> None:
    first = [_entry("2026/12/22 10:00:00", msg="a"), _entry("2026/12/22 09:00:00", msg="b")]
    new, last, seen = p.select_new_log_entries(first, None, None)
    assert new == [] and last == "2026/12/22 10:00:00"

    again, last, seen = p.select_new_log_entries(first, last, seen)
    assert again == []

    second = [_entry("2026/12/22 10:05:00", msg="c"), _entry("2026/12/22 10:01:00", msg="d"), *first]
    new, last, seen = p.select_new_log_entries(second, last, seen)
    assert [e.message for e in new] == ["d", "c"]  # oldest first
    assert last == "2026/12/22 10:05:00"


def test_select_new_log_entries_same_second_and_duplicates() -> None:
    t = "2026/12/22 10:00:00"
    one = [_entry(t, msg="x")]
    _, last, seen = p.select_new_log_entries(one, None, None)
    both = [_entry(t, msg="y"), _entry(t, msg="x")]
    new, last, seen = p.select_new_log_entries(both, last, seen)
    assert [e.message for e in new] == ["y"]
    dup = [_entry(t, msg="x"), *both]
    new, last, seen = p.select_new_log_entries(dup, last, seen)
    assert [e.message for e in new] == ["x"]
    assert isinstance(seen, Counter)


def test_log_event_selects_only_wifi_lines(fixture_text) -> None:
    logs = p.parse_log(fixture_text("log_disp_wireless.html"))
    assert len(logs) == 4
    selected = [e for e in logs if p.is_log_event(e)]
    assert sorted(e.type for e in selected) == ["AUTH", "WIRELESS", "WIRELESS"]
    shape = re.compile(
        r"^wlan\d+ (set key done in WPA2PSK|had associated successfully|had disassociated): "
        r"([0-9A-F]{2}:){5}[0-9A-F]{2}$",
        re.IGNORECASE,
    )
    for entry in selected:
        assert shape.match(entry.message), entry.message


def test_is_log_event_types() -> None:
    assert p.is_log_event(_entry("t", "AUTH"))
    assert p.is_log_event(_entry("t", "wireless"))
    assert not p.is_log_event(_entry("t", "DHCPS"))
    assert not p.is_log_event(_entry("t", "NTP"))
    assert not p.is_log_event(_entry("t", "SYSTEM"))


def test_log_events_first_call_is_baseline() -> None:
    entries = [_entry("2026/12/22 10:00:00", "AUTH"), _entry("2026/12/22 09:00:00", "WIRELESS")]
    new, _, _ = p.select_new_log_entries(entries, None, None)
    assert [e for e in new if p.is_log_event(e)] == []


def test_select_new_log_entries_empty_keeps_state() -> None:
    new, last, seen = p.select_new_log_entries([], "2026/12/22 10:00:00", Counter())
    assert new == [] and last == "2026/12/22 10:00:00"


# -- JSON ---------------------------------------------------------------------


def test_parse_device_control(fixture_text) -> None:
    devices, keys = p.parse_device_control(fixture_text("device_control.json"))
    assert keys == sorted(
        ["WIRELESS", "ALIVE", "TYPE", "CT_PRESET", "CT_UNVISIBLE", "MAC", "IP", "NAME"]
    )
    assert [d.mac for d in devices] == ["02:00:00:00:00:11", "02:00:00:00:00:1A", "02:00:00:00:00:AB"]
    first = devices[0]
    assert (first.ip, first.name, first.alive, first.wireless) == (
        "192.168.11.51", "laptop-test", True, "1",
    )
    assert devices[1].alive is False and devices[1].name is None  # empty name
    assert devices[2].extra == {"type": "3", "ct_preset": "1", "ct_unvisible": "1"}


def test_parse_device_control_other_key_names(fixture_text) -> None:
    devices, _ = p.parse_device_control(fixture_text("device_control_alt.json"))
    assert [d.mac for d in devices] == ["02:00:00:00:00:22", "02:00:00:00:00:23"]
    assert devices[0].ip == "192.168.11.60" and devices[0].name == "tablet-test"
    assert devices[0].alive is True and devices[1].alive is False
    assert devices[1].name == "pc"  # entity decoded


def test_parse_device_control_defensive() -> None:
    assert p.parse_device_control(None) == ([], [])
    assert p.parse_device_control("not json") == ([], [])
    assert p.parse_device_control('{"DEVICE":[{"NULL":""}]}') == ([], ["NULL"])
    assert p.parse_device_control('{"DEVICE":[{"foo":"bar"}]}') == ([], ["foo"])
    # Unknown key names: values are recognised by their shape.
    devices, _ = p.parse_device_control(
        '{"DEVICE":[{"x1":"02:00:00:00:00:99","x2":"192.168.11.9"},{"x1":"02:00:00:00:00:99"}]}'
    )
    assert len(devices) == 1 and devices[0].ip == "192.168.11.9"
    # Extra text around the JSON object is tolerated.
    devices, _ = p.parse_device_control('junk {"DEVICE":[{"mac":"02:00:00:00:00:01"}]} junk')
    assert len(devices) == 1


def test_parse_wlan_system_info(fixture_text) -> None:
    info = p.parse_wlan_system_info(fixture_text("wlan_system_info.json"))
    assert info == p.WlanInfo(6, 36, "20 MHz", "80 MHz", channel_auto_2g=True, channel_auto_5g=True)
    assert info.security_2g is None and info.security_5g is None
    assert info.ssid2_security_2g is None and info.ssid2_security_5g is None
    assert info.weak is False
    assert not hasattr(info, "ssid1")
    assert p.parse_wlan_system_info("nope") is None


# -- diagnostics --------------------------------------------------------------


def test_scrub_sensitive() -> None:
    data = {
        "password": "secret",
        "host": "192.168.11.1",
        "info": {"ipv4": "192.0.2.10", "model": "WSR-1166DHPL2", "lan_mac": "02:00:00:00:00:01"},
        "logs": [{"time": "2026/12/22 06:44:28", "message": "ACK to 192.168.11.60 for 02:00:00:00:00:11"}],
        "v6": "addr 2001:db8::1 end",
        "empty": None,
    }
    out = p.scrub_sensitive(data)
    assert out["password"] == p.REDACTED and out["host"] == p.REDACTED
    assert out["info"] == {"ipv4": p.REDACTED, "model": "WSR-1166DHPL2", "lan_mac": p.REDACTED}
    assert out["logs"][0]["time"] == "2026/12/22 06:44:28"  # a time is not an IPv6 address
    assert "192.168" not in out["logs"][0]["message"] and "02:00" not in out["logs"][0]["message"]
    assert "2001:db8" not in out["v6"]
    assert out["empty"] is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("0bps", 0),
        ("800Kbps", 800_000),
        ("1.5Mbps", 1_500_000),
        ("1.5 mbps", 1_500_000),
        ("2Gbps", 2_000_000_000),
        ("", None),
        ("-", None),
        (None, None),
    ],
)
def test_parse_rate(text, expected) -> None:
    assert p.parse_rate(text) == expected


def test_device_rates_and_connection(fixture_text) -> None:
    devices, _ = p.parse_device_control(fixture_text("device_control_real.json"))
    assert [d.connection for d in devices] == ["wifi", "wired", "wifi"]
    assert devices[1].download_bps == 1_500_000
    assert devices[1].upload_bps == 20_000
    assert devices[2].upload_bps is None and devices[2].download_bps is None


def test_parse_wlan_security_ssid2(fixture_text) -> None:
    info = p.parse_wlan_system_info(fixture_text("wlan_system_info_ssid2.json"))
    assert info.security_2g == "WPA2-PSK/AES"
    assert info.security_5g == "WPA2-PSK/AES"
    assert info.ssid2_security_2g == "WEP64"
    assert info.ssid2_security_5g == "WEP64"
    assert info.weak is False  # SSID2 broadcast status unknown: ignored
    assert "ssid" not in repr(info).lower().replace("ssid2_security", "")


def test_parse_wlan_security_edge_cases() -> None:
    import json

    def parse(**kw):
        return p.parse_wlan_system_info(json.dumps(kw))

    assert parse(auth1="WPA2-PSK").security_2g == "WPA2-PSK"
    assert parse(encryp1_5g="AES").security_5g == "AES"
    assert parse(ssid2="", encryp2="WEP64").ssid2_security_2g is None
    assert parse(ssid2="x", encryp2="WEP64").weak is False
    assert parse(ssid2="", encryp2="WEP64").weak is False
    assert parse(auth1="WPA2-PSK", encryp1="AES", ssid2="x", encryp2="AES").weak is False
    assert parse(auth1="OPEN", encryp1="NONE").weak is True
    assert parse(ch_auto=0, ch_auto_5g=1).channel_auto_2g is False
    assert parse(ch_auto=0, ch_auto_5g=1).channel_auto_5g is True
    assert parse(ch=1).channel_auto_2g is None
