"""Constants for the Buffalo AirStation integration (no Home Assistant import)."""

from __future__ import annotations

DOMAIN = "buffalo_airstation"
MANUFACTURER = "BUFFALO"
DEFAULT_NAME = "Buffalo AirStation"

CONF_SCAN_INTERVAL = "scan_interval"
CONF_KEEP_SESSION = "keep_session"

DEFAULT_HOST = "192.168.11.1"
DEFAULT_USERNAME = "admin"
DEFAULT_SCAN_INTERVAL = 300
MIN_SCAN_INTERVAL = 60
MAX_SCAN_INTERVAL = 3600
DEFAULT_KEEP_SESSION = False

# Seconds to wait between two page requests: the router drops the session
# when it is hammered.
REQUEST_DELAY = 1.0
REQUEST_TIMEOUT = 15
# The device list (GetDeviceControl) takes about 28 s on a WSR-1166DHPL2.
DEVICE_LIST_TIMEOUT = 60

EVENT_WAN = f"{DOMAIN}_wan_event"
EVENT_LOG = f"{DOMAIN}_log_event"

# Packet counter interfaces, in display order (matches packet.html rows).
INTERFACES = ("wan", "lan", "wifi_2g", "wifi_5g", "guest")
