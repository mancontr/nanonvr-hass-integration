"""Tests for the event stream handling, with a fake server."""

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_TOKEN, CONF_URL, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nanonvr.api import (
    Camera,
    CameraMessage,
    CameraRemovedMessage,
    CamerasMessage,
    Event,
    EventMessage,
    NanoNVRConnectionError,
    ServerInfo,
)
from custom_components.nanonvr.const import DOMAIN

INFO = ServerInfo(id="server-1", name="NanoNVR", version="1.9.0", api_version=1, rtsp_port=18554)
CLIENT = "custom_components.nanonvr.NanoNVRClient"


def camera(cam_id: str, name: str, status: str = "ACTIVE") -> Camera:
    return Camera(cam_id, name, status, None)


class FakeStream:
    """Each call to stream() takes the next connection: a list of messages to
    send, or an exception to raise. A connection stays open until closed."""

    def __init__(self) -> None:
        self.connections: asyncio.Queue = asyncio.Queue()
        self.current: asyncio.Queue | None = None

    def connect(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        self.connections.put_nowait(queue)
        return queue

    def fail(self) -> None:
        self.connections.put_nowait(NanoNVRConnectionError("Refused"))

    async def stream(self):
        conn = await self.connections.get()
        if isinstance(conn, Exception):
            raise conn
        self.current = conn
        while (message := await conn.get()) is not None:
            if isinstance(message, Exception):
                raise message
            yield message


async def test_stream(hass: HomeAssistant) -> None:
    fake = FakeStream()
    cam1, cam2 = camera("cam-1", "Garden"), camera("cam-2", "Pool")
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="server-1", data={CONF_URL: "http://nvr:3000", CONF_TOKEN: "t"}
    )
    entry.add_to_hass(hass)

    with (
        patch(f"{CLIENT}.get_info", AsyncMock(return_value=INFO)),
        patch(f"{CLIENT}.get_cameras", AsyncMock(return_value=[cam1])),
        patch(f"{CLIENT}.stream", fake.stream),
        patch("custom_components.nanonvr.coordinator.RECONNECT_MIN_DELAY", 0),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.LOADED
        assert hass.states.get("sensor.garden_recording_status").state == "recording"

        conn = fake.connect()
        conn.put_nowait(CamerasMessage([cam1]))
        await asyncio.sleep(0)
        await hass.async_block_till_done()

        # State changes
        conn.put_nowait(CameraMessage(camera("cam-1", "Garden", status="IDLE")))
        await hass.async_block_till_done()
        assert hass.states.get("sensor.garden_recording_status").state == "idle"

        # Motion
        now = datetime.now(UTC)
        conn.put_nowait(EventMessage(Event("e1", "cam-1", now, "image", "camera")))
        await hass.async_block_till_done()
        assert hass.states.get("binary_sensor.garden_motion").state == "on"
        assert hass.states.get("event.garden_event").attributes["event_type"] == "motion"

        # New cameras get their entities
        conn.put_nowait(CameraMessage(cam2))
        await hass.async_block_till_done()
        assert hass.states.get("camera.pool") is not None

        # Removed ones lose their device
        def device_ids() -> set[str]:
            entries = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
            return {ident for d in entries for _, ident in d.identifiers}

        assert device_ids() == {"server-1", "cam-1", "cam-2"}
        registry = dr.async_get(hass)
        devices = {
            ident: d for d in dr.async_entries_for_config_entry(registry, entry.entry_id)
            for _, ident in d.identifiers
        }
        assert devices["cam-1"].via_device_id == devices["server-1"].id
        conn.put_nowait(CameraRemovedMessage("cam-2"))
        await hass.async_block_till_done()
        assert device_ids() == {"server-1", "cam-1"}
        assert hass.states.get("camera.pool") is None

        # Disconnection: unavailable until it reconnects (after a failed attempt)
        fake.fail()
        conn.put_nowait(NanoNVRConnectionError("Lost"))
        await hass.async_block_till_done()
        assert hass.states.get("sensor.garden_recording_status").state == STATE_UNAVAILABLE

        conn = fake.connect()
        conn.put_nowait(CamerasMessage([cam1]))
        for _ in range(10):
            await asyncio.sleep(0)
            await hass.async_block_till_done()
        assert hass.states.get("sensor.garden_recording_status").state == "recording"

        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
