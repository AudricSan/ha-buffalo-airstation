# Changelog

## 0.2.1

- Icon for the integration.
- The polling option now gives the real duration of a poll, about 45 seconds instead of 15.
- Documentation for the Home Assistant Marketplace. No change to the entities.

## 0.2.0

- Device trackers: `upload_bps`, `download_bps` and `connection` (`wifi` / `wired`) attributes.
- New sensors: Wi-Fi devices and Wired devices (counts of connected clients).
- New binary sensor: Weak Wi-Fi (WEP or no security on the main SSID of either radio; SSID2 security is an attribute only).
- Wi-Fi binary sensors: `security`, `ssid2_security` and `channel_auto` attributes.
- IPv6 status: `prefix`, `dns` and `ce_address` attributes.
- Firmware: `operation_mode` attribute.
- New event `buffalo_airstation_log_event` for Wi-Fi `AUTH` and `WIRELESS` log lines (not `DHCPS`).
- Fix: device trackers use `via_device_id` (the `via_device` form is deprecated and removed in
  Home Assistant 2027.8); the router device is now registered before the platforms start.
- Fix: the device list (`GetDeviceControl`) gets its own 60 s timeout. The WSR-1166DHPL2 takes
  about 28 s to answer it, so every poll failed with `TimeoutError` and the entry never loaded.

## 0.1.0

- First release: read-only status of the Buffalo AirStation WSR-1166DHPL2 (firmware 2.07).
- Sensors, binary sensors and optional device trackers; WAN event on new SYSTEM/PPPOE/MAP-E log lines.
- Config flow with reauthentication and options (polling interval, keep session open).
- English, French and Japanese translations; diagnostics with redaction.
