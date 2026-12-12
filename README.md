# NanoNVR for Home Assistant

Custom integration for [NanoNVR](https://github.com/mancontr/nanonvr), the tiniest NVR.

Every camera of NanoNVR becomes a device in Home Assistant, with:

| Entity | What it does |
| --- | --- |
| Camera | Live view and snapshots. The stream comes from NanoNVR (RTSP), so it never opens another connection to the camera. |
| Motion (binary sensor) | On for 60 seconds after the camera sends an event (a file over FTP). |
| Event | Fires on every new event: `motion` (sent by the camera) or `capture`. |
| Last event (image) | The last image event, dated when it happened. |
| Capture (button) | Saves the next frame of the live stream as an event. |
| Recording status (diagnostic sensor) | `recording`, `connecting` (waiting for the camera) or `idle` (stopped). |

Changes are pushed by NanoNVR as they happen: there is no polling.
Cameras added or removed on NanoNVR are added or removed in Home Assistant too.

## Installation

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=mancontr&repository=nanonvr-hass-integration&category=integration)

1. Click the button above, or open *Settings → Marketplace*, and from its ⋮ menu
   → **Custom repositories** add `https://github.com/mancontr/nanonvr-hass-integration`
   as an **Integration**.
2. Download **NanoNVR** in the Marketplace, and restart Home Assistant.

To install manually instead, copy `custom_components/nanonvr` into the `custom_components`
folder of your Home Assistant config, and restart it.

The Marketplace is built into Home Assistant since 2026.11. On older versions
the button does not work: add the custom repository from HACS instead.

## Setup

**NanoNVR add-on**: once the integration is installed, Home Assistant discovers the add-on
by itself. Look for it under *Settings → Devices & services*, and confirm.

**NanoNVR anywhere else**: add the NanoNVR integration, and enter:

- The URL of its web interface, like `http://192.168.1.10:3000`.
- Its token. NanoNVR generates it on the first start and stores it in `nanonvr.yml`
  (`server.token`). You can also set your own with the `NANONVR_TOKEN` environment variable.

Home Assistant must be able to reach the RTSP port of NanoNVR (18554 by default)
on the same host, to show the live view.

## Development

The client in [api.py](custom_components/nanonvr/api.py) only depends on aiohttp.
The API it talks to is described in NanoNVR's
[src/server/controllers/v1.ts](https://github.com/mancontr/nanonvr/blob/master/src/server/controllers/v1.ts).

Tests:

```sh
pip install -r requirements_test.txt
pytest
```

`tests/test_live.py` runs against a real NanoNVR server when `NANONVR_TEST_URL`
(use `127.0.0.1`, not `localhost`) and `NANONVR_TEST_TOKEN` are set, and
`NANONVR_TEST_FTP_PORT` too to test motion. It saves a capture on the first
camera, so do not point it to your real NVR.
