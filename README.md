# Buffalo AirStation for Home Assistant

A **read-only** Home Assistant integration for the Buffalo AirStation **WSR-1166DHPL2** router
(firmware 2.07, Japanese web interface). The router has no API, so the integration logs in to the
web interface the way a browser does and reads the status pages.

It never changes a router setting: there is no reboot, WPS, Wi-Fi or any other switch or button.

> Runs every day against one real WSR-1166DHPL2. No other model has been tried: see "Known limits"
> below.

## Features

- Internet (MAP-E / v6 Plus) status, IPv4 address and the number of available ports.
- WAN link speed, IPv6 status and address.
- Packet and error counters for the Internet, wired LAN, 2.4 GHz and 5 GHz interfaces.
- DHCP lease count and the latest log line.
- Number of connected devices and optional per-device presence trackers.
- Event `buffalo_airstation_wan_event` when a new `SYSTEM`, `PPPOE` or `MAP-E` log line appears.
- Event `buffalo_airstation_log_event` when a new Wi-Fi `AUTH` (key handshake) or `WIRELESS` (association) log line appears.
- English, French and Japanese translations.

## Installation

### With the Marketplace

[![Open the repository in the Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=AudricSan&repository=ha-buffalo-airstation&category=integration)

1. In **Settings > Marketplace**, select **Add from link** (Home Assistant asks you to connect GitHub
   the first time).
2. Enter `https://github.com/AudricSan/ha-buffalo-airstation` and select **Add**.
3. Open **Buffalo AirStation** in the list and select **Install**.

### Manually

Copy `custom_components/buffalo_airstation` into the `custom_components` folder of your Home
Assistant configuration and restart.

## Configuration

**Settings > Devices & services > Add integration > Buffalo AirStation**

| Field    | Default        | Description                                  |
| -------- | -------------- | -------------------------------------------- |
| Host     | `192.168.11.1` | IP address of the router                     |
| Username | `admin`        | Administrator account of the web interface   |
| Password |                | Administrator password                       |

The router is identified by its LAN MAC address, so adding it twice is refused.

### Options

| Option                          | Default | Description                                                                                                  |
| ------------------------------- | ------- | ------------------------------------------------------------------------------------------------------------ |
| Polling interval                | 300 s   | 60 to 3600 seconds. A poll can take about 45 seconds: the router is slow to list its devices.                |
| Keep the router session open    | off     | Off: log out after every poll so you can still use the web interface. On: reuse one session between polls. |

The router allows few concurrent sessions and ties a session to the client IP address. With the
default (log out after each poll) you can use the router's web interface normally between polls.

## Entities

One device (manufacturer BUFFALO, model and firmware read from the router).

**Sensors**

| Entity                                   | Notes                                                           |
| ---------------------------------------- | --------------------------------------------------------------- |
| Connection method                        | Raw text, for example `v6プラスを使用する`                      |
| Internet status                          | `connected` / `disconnected` / `other`, raw text in attributes  |
| IPv4 address                             | MAP-E address                                                   |
| Available ports                          | Count; the ranges are in the `port_ranges` attribute            |
| WAN link                                 | Wired link speed and duplex                                     |
| IPv6 status                              | `method`, `prefix`, `dns`, `ce_address` in the attributes       |
| IPv6 address                             | Disabled by default; prefix and DNS in the attributes           |
| Firmware                                 | Diagnostic; `operation_mode` in the attributes                  |
| Packets sent / received                  | Per interface (Internet, LAN, 2.4 GHz, 5 GHz, guest if enabled) |
| Transmit / receive errors                | Per interface, diagnostic                                       |
| DHCP leases                              | Count; `auto` and `manual` counts in the attributes             |
| Last log event                           | Message (255 characters max); `time` and `type` in attributes   |
| Connected devices                        | From the router's device list, when available                   |
| Wi-Fi devices / Wired devices            | Counts of connected clients by connection kind                  |

**Binary sensors**: Internet (connectivity), Wi-Fi 2.4 GHz, Wi-Fi 5 GHz (`channel`, `bandwidth`,
`channel_auto`, `security` and `ssid2_security` in the attributes), and Weak Wi-Fi (on when the main SSID
of either radio uses WEP or no security; SSID2 security is shown as an attribute only).

"Wi-Fi devices" plus "Wired devices" may be lower than "Connected devices" when the router does not report the connection type of a client.

**Device trackers**: one per device listed by the router. They are all **disabled by default**;
enable the ones you want in the entity registry. DHCP leases alone do not create trackers because
a lease does not tell whether the device is present. Each tracker has `upload_bps`, `download_bps`
and `connection` attributes and is linked to the router device.

### Event

`buffalo_airstation_wan_event` carries `entry_id`, `time`, `type` and `message`. Log times are the
router's local time. Nothing is fired on the first poll after startup, only for new lines.

`buffalo_airstation_log_event` has the same payload and is fired for new `AUTH` lines (Wi-Fi key
handshake of a client, WPA2; not a login to the router's web UI) and `WIRELESS` lines (Wi-Fi
association / disassociation of a client). The message carries the client MAC address. `DHCPS`
lines are not sent (too many). Nothing is fired on the first poll either.

## Privacy

- The integration is read-only and talks only to your router on the local network.
- The username and password are stored in the Home Assistant config entry, like for any
  integration with credentials. They are never written to logs.
- Diagnostics redact the credentials, host, MAC addresses, IP addresses and names.
- At DEBUG level the integration logs only the JSON key names of the first device entry, never
  full responses.

## Known limits

- Only the WSR-1166DHPL2 with firmware 2.07 was studied. Other models or firmware may differ.
- The field names of the router's device list (`GetDeviceControl`) may change with the model; unknown
  ones are detected by value (MAC and IPv4 shapes). If device trackers stay empty, enable
  debug logging for `custom_components.buffalo_airstation` and open an issue with the key names.
- SSID2 security is reported, but the integration cannot tell whether SSID2 is broadcast.
- The router's pages are Japanese; status texts are matched against Japanese wording.

## Development

```
python -m pip install -r requirements_test.txt
python -m pytest tests -q
```

The tests run without Home Assistant, against anonymized copies of the router's pages
(`tests/fixtures`).

## License

MIT
