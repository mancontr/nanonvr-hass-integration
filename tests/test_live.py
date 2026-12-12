"""End to end test against a running NanoNVR server.

Skipped unless NANONVR_TEST_URL and NANONVR_TEST_TOKEN are set. The server
needs at least one camera with a working stream, and gets one capture saved.
Use 127.0.0.1 rather than localhost, as tests may only reach that.
Set NANONVR_TEST_FTP_PORT to also test motion, uploading a file through FTP
(the NVR takes it as coming from the camera whose stream is on 127.0.0.1).
"""

import asyncio
from ftplib import FTP
import io
import os

import pytest

from homeassistant.components.camera import async_get_image, async_get_stream_source
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_TOKEN, CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nanonvr.const import DOMAIN

URL = os.environ.get("NANONVR_TEST_URL")
TOKEN = os.environ.get("NANONVR_TEST_TOKEN")
FTP_PORT = os.environ.get("NANONVR_TEST_FTP_PORT")


def upload_motion_file(port: int, content: bytes) -> None:
    """Sends a file as a camera would, on motion."""
    with FTP() as ftp:
        ftp.connect("127.0.0.1", port, timeout=10)
        ftp.login("camera", "any")
        ftp.storbinary("STOR motion.jpg", io.BytesIO(content))

pytestmark = pytest.mark.skipif(not (URL and TOKEN), reason="No NanoNVR server to test against")


async def wait_for(hass: HomeAssistant, check, timeout: float = 20) -> None:
    """Waits until check() is true, letting Home Assistant work meanwhile."""
    for _ in range(int(timeout * 10)):
        await hass.async_block_till_done()
        if check():
            return
        await asyncio.sleep(0.1)
    raise AssertionError("Timed out")


@pytest.fixture
def expected_lingering_timers() -> bool:
    """The real client session keeps its connection pool timers."""
    return True


async def test_live(socket_enabled: None, hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: URL, CONF_TOKEN: TOKEN})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    coordinator = entry.runtime_data
    cam = next(iter(coordinator.data.values()))
    registry = er.async_get(hass)

    def entity(platform: str, key: str) -> str:
        entity_id = registry.async_get_entity_id(platform, DOMAIN, f"{cam.id}_{key}")
        assert entity_id, f"No {platform} {key}"
        return entity_id

    camera = entity("camera", "camera")
    motion = entity("binary_sensor", "motion")
    status = entity("sensor", "recording_status")
    capture = entity("button", "capture")
    event = entity("event", "event")
    image = entity("image", "last_event")
    print("Entities:", camera, motion, status, capture, event, image)

    # Live view: snapshot, and an RTSP stream from the NVR
    snapshot = await async_get_image(hass, camera)
    assert snapshot.content[:2] == b"\xff\xd8"  # JPEG
    source = await async_get_stream_source(hass, camera)
    assert source.startswith("rtsp://nanonvr:") and source.endswith(f"/{cam.id}")
    assert hass.states.get(motion).state == "off"

    # Wait for the event stream to be up, so changes get pushed
    await wait_for(hass, lambda: coordinator._event_listeners and hass.states.get(status).state == "recording")

    # A capture fires the event entity, and becomes the last event
    image_before = hass.states.get(image).state
    await hass.services.async_call("button", "press", {"entity_id": capture}, blocking=True)
    await wait_for(hass, lambda: hass.states.get(event).attributes.get("event_type") == "capture")
    await wait_for(hass, lambda: hass.states.get(image).state != image_before)
    assert hass.states.get(motion).state == "off"  # Captures are not motion
    print("Last event:", hass.states.get(image).state, hass.states.get(event).attributes)

    # A file from the camera is motion
    if FTP_PORT:
        await hass.async_add_executor_job(upload_motion_file, int(FTP_PORT), snapshot.content)
        await wait_for(hass, lambda: hass.states.get(motion).state == "on")
        await wait_for(hass, lambda: hass.states.get(event).attributes.get("event_type") == "motion")

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
