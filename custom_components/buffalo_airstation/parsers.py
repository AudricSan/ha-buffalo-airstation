"""Pure parsers for the Buffalo AirStation (WSR-1166DHPL2) web UI.

This module has no Home Assistant dependency so that it can be unit tested
on its own. Every parser is defensive: a missing or reshaped element yields
``None`` / an empty collection rather than an exception.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
import html as _html
import json
import re
from typing import Any

# --------------------------------------------------------------------------
# Generic helpers
# --------------------------------------------------------------------------

_NUM_ENTITY = re.compile(r"&#(?:[xX]([0-9a-fA-F]+)|([0-9]+));?")
_TAG = re.compile(r"<[^>]*>")
_BR = re.compile(r"<br\s*/?>", re.IGNORECASE)
_WS = re.compile(r"\s+")

MAC_RE = re.compile(r"(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}(?![0-9A-Fa-f:])")
IPV4_RE = re.compile(r"(?<![0-9.])(?:\d{1,3}\.){3}\d{1,3}(?![0-9.])")
# Needs "::" or at least three colons so that "06:44:28" (a time) is not matched.
IPV6_RE = re.compile(
    r"(?<![0-9A-Fa-f:])(?=[0-9A-Fa-f:]*::|(?:[0-9A-Fa-f]*:){3})[0-9A-Fa-f:]{3,39}(?![0-9A-Fa-f:])"
)


def decode_entities(text: str) -> str:
    """Decode HTML entities, with or without the trailing semicolon.

    The router writes numeric references such as ``&#49&#52&#46`` (no
    semicolon) as well as ``&#x28;`` (with one).
    """

    def _repl(match: re.Match[str]) -> str:
        try:
            if match.group(1) is not None:
                return chr(int(match.group(1), 16))
            return chr(int(match.group(2)))
        except (ValueError, OverflowError):
            return match.group(0)

    return _html.unescape(_NUM_ENTITY.sub(_repl, text))


def clean_text(fragment: str | None, *, br: str = " ") -> str:
    """Strip tags, decode entities and collapse whitespace."""
    if fragment is None:
        return ""
    fragment = _BR.sub(br, fragment)
    fragment = _TAG.sub("", fragment)
    fragment = decode_entities(fragment).replace("\xa0", " ")
    return _WS.sub(" ", fragment).strip()


def _div_inner(page: str, name: str) -> str | None:
    """Return the raw inner HTML of the first ``<div name="...">``."""
    match = re.search(
        r'<div\s+name\s*=\s*["\']' + re.escape(name) + r'["\'][^>]*>(.*?)</div>',
        page,
        re.IGNORECASE | re.DOTALL,
    )
    return match.group(1) if match else None


def get_div(page: str, name: str) -> str | None:
    """Return the cleaned text of the first ``<div name="...">`` or None."""
    inner = _div_inner(page, name)
    return None if inner is None else clean_text(inner)


def normalize_mac(value: str | None) -> str | None:
    """Return an upper-case colon separated MAC, or None if not a MAC."""
    if not value:
        return None
    value = value.strip()
    if re.fullmatch(r"[0-9A-Fa-f]{12}", value):
        value = ":".join(value[i : i + 2] for i in range(0, 12, 2))
    if not MAC_RE.fullmatch(value):
        return None
    return value.replace("-", ":").upper()


def _to_int(value: str | None) -> int | None:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------
# Login flow helpers
# --------------------------------------------------------------------------

_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)  # fmt: skip


def js_date_string(moment: datetime) -> str:
    """Format an aware datetime like JavaScript ``Date.toString()``.

    Example: ``Tue Dec 22 2026 12:00:00 GMT+0900``. Locale independent.
    """
    offset = moment.utcoffset()
    total = int(offset.total_seconds()) if offset else 0
    sign = "+" if total >= 0 else "-"
    total = abs(total)
    return (
        f"{_DAYS[moment.weekday()]} {_MONTHS[moment.month - 1]} {moment.day:02d} "
        f"{moment.year:04d} {moment:%H:%M:%S} GMT{sign}{total // 3600:02d}{total % 3600 // 60:02d}"
    )


def extract_session_num(page: str) -> str:
    """Return the hidden ``nosave_session_num`` value ('' when absent)."""
    for tag in re.findall(r"<input[^>]*>", page, re.IGNORECASE):
        if "nosave_session_num" in tag:
            value = re.search(r'value\s*=\s*["\']([^"\']*)["\']', tag, re.IGNORECASE)
            return value.group(1) if value else ""
    return ""


def is_session_lost(page: str) -> bool:
    """True when the router answered with its small "Redirect Page".

    A logged-out request returns ~440 bytes of JavaScript redirecting to
    ``login_time.html``.
    """
    return len(page) < 2000 and "login_time.html" in page


def is_login_success(page: str) -> bool:
    """True when the login response redirects to ``index.html``."""
    return re.search(r"top\.location\.href\s*=\s*[\"']index\.html[\"']", page) is not None


# --------------------------------------------------------------------------
# info.html
# --------------------------------------------------------------------------

INTERNET_CONNECTED = "connected"
INTERNET_DISCONNECTED = "disconnected"
INTERNET_OTHER = "other"

_DISCONNECTED_WORDS = ("ていません", "未", "切断", "停止", "エラー", "失敗", "disconnect", "down")
_WIFI_OFF_WORDS = ("使用しない", "無効", "停止", "disable", "off")
_WIFI_ON_WORDS = ("制限なし", "制限あり", "有効", "使用する", "enable", "on")


def classify_internet_status(raw: str | None) -> str | None:
    """Map the Japanese MAP-E status text to connected/disconnected/other."""
    if raw is None or not raw.strip():
        return None
    lowered = raw.lower()
    if any(word in lowered for word in _DISCONNECTED_WORDS):
        return INTERNET_DISCONNECTED
    if "通信中" in raw or "接続済" in raw or lowered in ("connected", "up"):
        return INTERNET_CONNECTED
    return INTERNET_OTHER


def classify_wifi_status(raw: str | None) -> bool | None:
    """Infer whether a radio is enabled from its 無線状態 text.

    "制限なし" (no restriction) and "制限あり" (MAC access control) mean the
    radio is on; wording meaning "disabled" gives False; anything else is
    unknown (None).
    """
    if raw is None or not raw.strip():
        return None
    lowered = raw.lower()
    if any(word in lowered for word in _WIFI_OFF_WORDS):
        return False
    if any(word in lowered for word in _WIFI_ON_WORDS):
        return True
    return None


def parse_port_ranges(raw: str | None) -> tuple[list[str], int]:
    """Split MAP-E port ranges ("4912-4927, 9008-9023") into (ranges, count)."""
    ranges: list[str] = []
    count = 0
    if not raw:
        return ranges, count
    for token in re.split(r"[,\s]+", raw):
        match = re.fullmatch(r"(\d+)(?:-(\d+))?", token)
        if not match:
            continue
        start = int(match.group(1))
        end = int(match.group(2)) if match.group(2) else start
        if end < start:
            continue
        ranges.append(f"{start}-{end}" if match.group(2) else str(start))
        count += end - start + 1
    return ranges, count


def _strip_parenthetical(value: str | None) -> str | None:
    if value is None:
        return None
    return re.sub(r"\s*[(（][^)）]*[)）]\s*$", "", value).strip()


@dataclass
class InfoData:
    """Content of info.html."""

    product: str | None = None
    model: str | None = None
    firmware: str | None = None
    device_name: str | None = None
    operation_mode: str | None = None
    connection_method: str | None = None
    mape_status_raw: str | None = None
    internet_status: str | None = None
    ce_address: str | None = None
    ipv4: str | None = None
    ports_raw: str | None = None
    port_ranges: list[str] = field(default_factory=list)
    port_count: int | None = None
    wan_link: str | None = None
    wan_mac: str | None = None
    lan_ip: str | None = None
    lan_mac: str | None = None
    ipv6_method: str | None = None
    ipv6_status: str | None = None
    ipv6_address: str | None = None
    ipv6_prefix: str | None = None
    ipv6_dns1: str | None = None
    ipv6_dns2: str | None = None
    wifi_2g_status: str | None = None
    wifi_5g_status: str | None = None
    wifi_2g_enabled: bool | None = None
    wifi_5g_enabled: bool | None = None


def parse_info(page: str) -> InfoData:
    """Parse info.html (router status page)."""
    info = InfoData()

    product = get_div(page, "firmwareversion")
    if product is None:
        row = re.search(r"<th>\s*製品名\s*</th>\s*<td>(.*?)</td>", page, re.DOTALL)
        product = clean_text(row.group(1)) if row else None
        if product:
            # Drop the HTML comment text left by tag stripping.
            product = re.sub(r"<!--.*?-->", "", product).strip()
    info.product = product or None
    if info.product:
        match = re.match(r"^(\S+)\s+Ver\.\s*(.+)$", info.product)
        if match:
            info.model = match.group(1)
            info.firmware = match.group(2).strip()
        else:
            info.model = info.product

    info.device_name = get_div(page, "DeviceName")
    info.operation_mode = get_div(page, "HardwareModeSwitchStatus")
    info.connection_method = get_div(page, "InternetIPAddress")
    info.mape_status_raw = get_div(page, "mapestatus")
    info.internet_status = classify_internet_status(info.mape_status_raw)
    info.ce_address = get_div(page, "ce_address")
    info.ipv4 = get_div(page, "mape_address")

    ports_inner = _div_inner(page, "available_mape_port")
    if ports_inner is not None:
        info.ports_raw = clean_text(ports_inner, br=", ")
        info.port_ranges, info.port_count = parse_port_ranges(info.ports_raw)

    info.wan_link = get_div(page, "InternetWiredLink")
    mac_row = re.search(
        r'<div\s+name="InternetMac">.*?<td>(.*?)</td>', page, re.IGNORECASE | re.DOTALL
    )
    info.wan_mac = normalize_mac(clean_text(mac_row.group(1))) if mac_row else None
    info.lan_ip = get_div(page, "LanIPAddr")
    info.lan_mac = normalize_mac(get_div(page, "LANMACAddress"))

    info.ipv6_method = get_div(page, "IPv6_method")
    info.ipv6_status = get_div(page, "IPv6_status")
    info.ipv6_address = _strip_parenthetical(get_div(page, "IPv6_globol_addr")) or None
    info.ipv6_prefix = get_div(page, "IPv6_prefix") or None
    info.ipv6_dns1 = _strip_parenthetical(get_div(page, "IPv6_dns_pri")) or None
    info.ipv6_dns2 = _strip_parenthetical(get_div(page, "IPv6_dns_sec")) or None

    info.wifi_2g_status = get_div(page, "WirelessStatus")
    info.wifi_5g_status = get_div(page, "WirelessStatus_5g")
    info.wifi_2g_enabled = classify_wifi_status(info.wifi_2g_status)
    info.wifi_5g_enabled = classify_wifi_status(info.wifi_5g_status)
    return info


# --------------------------------------------------------------------------
# packet.html
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class InterfaceStats:
    """Packet counters of one interface."""

    tx_ok: int
    tx_err: int
    rx_ok: int
    rx_err: int


def _iface_key(label: str) -> str | None:
    if "ゲスト" in label:
        return "guest"
    if "Internet" in label:
        return "wan"
    if "2.4" in label:
        return "wifi_2g"
    if re.search(r"5\s*GHz", label):
        return "wifi_5g"
    if "LAN" in label and "有線" in label:
        return "lan"
    return None


def parse_packets(page: str) -> dict[str, InterfaceStats]:
    """Parse packet.html into {wan, lan, wifi_2g, wifi_5g[, guest]}.

    The guest row is always present in the markup but hidden with
    ``display:none`` when the guest port is disabled; hidden rows are skipped.
    """
    result: dict[str, InterfaceStats] = {}
    for chunk in re.split(r"(?=<tr[\s>])", page, flags=re.IGNORECASE):
        label_match = re.search(r"<th[^>]*>(.*?)</th>", chunk, re.IGNORECASE | re.DOTALL)
        if not label_match:
            continue
        values = re.findall(
            r'<div\s+class="DIGIT">\s*(?:<!--.*?-->)?\s*(\d+)\s*</div>',
            chunk,
            re.IGNORECASE | re.DOTALL,
        )
        if len(values) != 4:
            continue
        opening = re.match(r"<tr[^>]*>", chunk, re.IGNORECASE)
        if opening and re.search(r"display\s*:\s*none", opening.group(0), re.IGNORECASE):
            continue
        key = _iface_key(clean_text(label_match.group(1)))
        if key is None:
            continue
        tx_ok, tx_err, rx_ok, rx_err = (int(v) for v in values)
        result[key] = InterfaceStats(tx_ok, tx_err, rx_ok, rx_err)
    return result


# --------------------------------------------------------------------------
# dhcps_lease.html
# --------------------------------------------------------------------------

LEASE_AUTO = "auto"
LEASE_MANUAL = "manual"
LEASE_UNKNOWN = "unknown"


@dataclass(frozen=True)
class LeaseEntry:
    """One DHCP lease row."""

    ip: str
    mac: str | None
    period: str | None
    kind: str
    is_current_client: bool = False


def parse_dhcp_leases(page: str) -> list[LeaseEntry]:
    """Parse dhcps_lease.html lease rows (``DHCPLANIP<n>`` etc.)."""
    leases: list[LeaseEntry] = []
    indexes = sorted(
        {int(n) for n in re.findall(r'name\s*=\s*"DHCPLANIP(\d+)"', page)},
    )
    for n in indexes:
        raw_ip = get_div(page, f"DHCPLANIP{n}") or ""
        current = raw_ip.startswith("(*)")
        ip_match = IPV4_RE.search(raw_ip)
        if not ip_match:
            continue
        mac = normalize_mac(get_div(page, f"DHCPLMAC{n}"))
        period = get_div(page, f"LeasePeriod{n}")
        kind_text = get_div(page, f"DHCPLease{n}") or ""
        if "自動" in kind_text:
            kind = LEASE_AUTO
        elif "手動" in kind_text:
            kind = LEASE_MANUAL
        else:
            kind = LEASE_UNKNOWN
        leases.append(LeaseEntry(ip_match.group(0), mac, period, kind, current))
    return leases


# --------------------------------------------------------------------------
# log_disp.html
# --------------------------------------------------------------------------

WAN_EVENT_TYPES = frozenset({"SYSTEM", "PPPOE", "MAP-E", "MAPE", "MAP_E"})
LOG_EVENT_TYPES = frozenset({"AUTH", "WIRELESS"})


@dataclass(frozen=True)
class LogEntry:
    """One log line (``time`` is the router local time, not timezone aware)."""

    time: str
    type: str
    message: str


_LOG_ROW = re.compile(
    r"<tr>\s*<td>\s*(\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}:\d{2})\s*</td>\s*"
    r"<td>(.*?)</td>\s*<td>(.*?)</td>\s*</tr>",
    re.DOTALL | re.IGNORECASE,
)


def parse_log(page: str) -> list[LogEntry]:
    """Parse log_disp.html. The router lists the newest line first."""
    return [
        LogEntry(
            _WS.sub(" ", match.group(1)).strip(),
            clean_text(match.group(2)),
            clean_text(match.group(3)),
        )
        for match in _LOG_ROW.finditer(page)
    ]


def select_new_log_entries(
    entries: list[LogEntry],
    last_time: str | None,
    seen_at_last: Counter[tuple[str, str, str]] | None,
) -> tuple[list[LogEntry], str | None, Counter[tuple[str, str, str]]]:
    """Find log lines not seen in a previous poll.

    ``entries`` is newest first. Returns ``(new_entries_oldest_first,
    new_last_time, seen_at_new_last_time)``. On the very first call
    (``last_time`` is None) nothing is reported: it only sets the baseline.
    """
    seen = seen_at_last or Counter()
    if not entries:
        return [], last_time, seen
    newest = max(entry.time for entry in entries)
    at_newest: Counter[tuple[str, str, str]] = Counter(
        (e.time, e.type, e.message) for e in entries if e.time == newest
    )
    if last_time is None:
        return [], newest, at_newest

    new: list[LogEntry] = []
    budget = Counter(seen)
    for entry in reversed(entries):  # oldest first
        if entry.time < last_time:
            continue
        key = (entry.time, entry.type, entry.message)
        if entry.time == last_time and budget[key] > 0:
            budget[key] -= 1
            continue
        new.append(entry)

    # When the log was cleared or the clock went back, ``new`` is whatever
    # is not older than the previous mark; the new baseline is the newest line.
    return new, newest, at_newest


def is_wan_event(entry: LogEntry) -> bool:
    """True for log types that describe the WAN connection."""
    return entry.type.upper() in WAN_EVENT_TYPES


def is_log_event(entry: LogEntry) -> bool:
    """True for log types worth an event: Wi-Fi key handshakes (AUTH) and Wi-Fi association (WIRELESS)."""
    return entry.type.upper() in LOG_EVENT_TYPES


# --------------------------------------------------------------------------
# JSON (Ajax_get_value.html)
# --------------------------------------------------------------------------


def load_json(text: str | None) -> Any:
    """Leniently parse a JSON response body (None if not JSON)."""
    if not text:
        return None
    try:
        return json.loads(text, strict=False)
    except ValueError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start : end + 1], strict=False)
        except ValueError:
            return None
    return None


@dataclass
class DeviceEntry:
    """A client listed by GetDeviceControl."""

    mac: str
    ip: str | None = None
    name: str | None = None
    alive: bool | None = None
    wireless: str | None = None
    extra: dict[str, str] = field(default_factory=dict)
    upload_bps: int | None = None
    download_bps: int | None = None
    connection: str | None = None  # "wifi", "wired" or None


_RATE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([kmg]?)bps\s*$", re.IGNORECASE)
_RATE_MULT = {"": 1, "k": 1_000, "m": 1_000_000, "g": 1_000_000_000}


def parse_rate(text: str | None) -> int | None:
    """Parse a rate such as ``1.5Mbps`` into bit/s (None if unparseable)."""
    if not text:
        return None
    match = _RATE_RE.match(text)
    if match is None:
        return None
    return round(float(match.group(1)) * _RATE_MULT[match.group(2).lower()])


_NAME_KEYS = (
    "name", "hostname", "host_name", "devname", "dev_name", "device_name",
    "computername", "pcname", "pc_name",
)  # fmt: skip
_IP_KEY_RE = re.compile(r"(^|_)ip(v4)?(_?addr(ess)?)?($|_)")
_TRUE = ("1", "true", "yes", "on", "alive")


def _flat(entry: dict[str, Any]) -> dict[str, str]:
    flat: dict[str, str] = {}
    for key, value in entry.items():
        if isinstance(value, (dict, list)) or value is None:
            continue
        flat[str(key).lower()] = clean_text(str(value))
    return flat


def _device_from_dict(entry: dict[str, Any]) -> DeviceEntry | None:
    flat = _flat(entry)
    if not flat or set(flat) == {"null"}:
        return None

    mac = None
    for key, value in flat.items():
        if "mac" in key and (mac := normalize_mac(value)):
            break
    if mac is None:
        for value in flat.values():
            if (mac := normalize_mac(value)) is not None:
                break
    if mac is None:
        return None

    ip = None
    for key, value in flat.items():
        if "ipv6" not in key and _IP_KEY_RE.search(key) and IPV4_RE.fullmatch(value):
            ip = value
            break
    if ip is None:
        for key, value in flat.items():
            if "mac" not in key and IPV4_RE.fullmatch(value):
                ip = value
                break

    name = next((flat[k] for k in _NAME_KEYS if flat.get(k)), None)
    if name is None:
        name = next(
            (v for k, v in flat.items() if "name" in k and "user" not in k and v),
            None,
        )

    alive = None
    if "alive" in flat:
        alive = flat["alive"].lower() in _TRUE

    extra = {
        k: flat[k]
        for k in ("type", "ct_preset", "ct_unvisible")
        if k in flat
    }
    connection = None
    if "wireless" in flat:
        connection = "wifi" if flat["wireless"].lower() in _TRUE else "wired"
    return DeviceEntry(
        mac,
        ip,
        name,
        alive,
        flat.get("wireless"),
        extra,
        parse_rate(flat.get("up")),
        parse_rate(flat.get("down")),
        connection,
    )


def parse_device_control(text: str | None) -> tuple[list[DeviceEntry], list[str]]:
    """Parse GetDeviceControl.

    Returns ``(devices, first_entry_keys)``. The key names of the first entry
    are returned so the caller can log them at DEBUG level to adapt the
    parser to the real field names.
    """
    data = load_json(text)
    items: Any = None
    if isinstance(data, dict):
        for key, value in data.items():
            if str(key).upper() == "DEVICE" and isinstance(value, list):
                items = value
                break
        if items is None:
            items = next((v for v in data.values() if isinstance(v, list)), None)
    elif isinstance(data, list):
        items = data
    if not items:
        return [], []

    dicts = [i for i in items if isinstance(i, dict)]
    first_keys = sorted(str(k) for k in dicts[0]) if dicts else []
    devices: list[DeviceEntry] = []
    seen: set[str] = set()
    for item in dicts:
        device = _device_from_dict(item)
        if device is None or device.mac in seen:
            continue
        seen.add(device.mac)
        devices.append(device)
    return devices, first_keys


@dataclass
class WlanInfo:
    """Radio parameters from GetWlanSystemInfo (SSID names are deliberately dropped)."""

    channel_2g: int | None = None
    channel_5g: int | None = None
    bandwidth_2g: str | None = None
    bandwidth_5g: str | None = None
    security_2g: str | None = None
    security_5g: str | None = None
    ssid2_security_2g: str | None = None
    ssid2_security_5g: str | None = None
    channel_auto_2g: bool | None = None
    channel_auto_5g: bool | None = None

    @property
    def weak(self) -> bool:
        """True if a main SSID security is WEP or NONE (unknown ones are ignored).

        SSID2 is ignored: we cannot tell whether it is broadcast, so its
        encryption is only exposed as an attribute.
        """
        for value in (self.security_2g, self.security_5g):
            if value is not None and ("WEP" in value.upper() or "NONE" in value.upper()):
                return True
        return False


def parse_wlan_system_info(text: str | None) -> WlanInfo | None:
    """Parse GetWlanSystemInfo (channel, bandwidth, security; never SSID names)."""
    data = load_json(text)
    if not isinstance(data, dict):
        return None
    lowered = {str(k).lower(): v for k, v in data.items()}

    def _text(key: str) -> str | None:
        value = lowered.get(key)
        if value is None or isinstance(value, (dict, list)):
            return None
        return clean_text(str(value)) or None

    def _security(suffix: str) -> str | None:
        parts = [v for v in (_text(f"auth1{suffix}"), _text(f"encryp1{suffix}")) if v]
        return "/".join(parts) or None

    def _ssid2_security(suffix: str) -> str | None:
        if not _text(f"ssid2{suffix}"):
            return None
        return _text(f"encryp2{suffix}")

    def _auto(key: str) -> bool | None:
        number = _to_int(_text(key))
        return None if number is None else number != 0

    return WlanInfo(
        _to_int(_text("ch")),
        _to_int(_text("ch_5g")),
        _text("bw"),
        _text("bw_5g"),
        _security(""),
        _security("_5g"),
        _ssid2_security(""),
        _ssid2_security("_5g"),
        _auto("ch_auto"),
        _auto("ch_auto_5g"),
    )


# --------------------------------------------------------------------------
# Diagnostics
# --------------------------------------------------------------------------

REDACTED = "**REDACTED**"
_SENSITIVE_KEYS = frozenset(
    {
        "password", "username", "host", "mac", "ip", "name", "ssid", "unique_id",
        "ipv4", "ce_address", "wan_mac", "lan_ip", "lan_mac", "device_name",
        "ipv6_address", "ipv6_prefix", "ipv6_dns1", "ipv6_dns2", "ports_raw",
        "port_ranges",
    }
)  # fmt: skip


def scrub_sensitive(value: Any) -> Any:
    """Recursively redact secrets, MAC and IP addresses, SSID-like fields."""
    if isinstance(value, dict):
        return {
            k: REDACTED if str(k).lower() in _SENSITIVE_KEYS and v not in (None, "") else scrub_sensitive(v)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [scrub_sensitive(v) for v in value]
    if isinstance(value, str):
        value = MAC_RE.sub(REDACTED, value)
        value = IPV4_RE.sub(REDACTED, value)
        return IPV6_RE.sub(REDACTED, value)
    return value
