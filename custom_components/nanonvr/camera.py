"""Camera entities: live stream and snapshots of each camera."""

from __future__ import annotations

from homeassistant.components.camera import Camera as CameraEntity, CameraEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import Camera, NanoNVRError
from .coordinator import NanoNVRConfigEntry, NanoNVRCoordinator
from .entity import NanoNVRCameraEntity, async_setup_camera_entities

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NanoNVRConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the camera entities."""
    async_setup_camera_entities(
        entry, async_add_entities, lambda coord, cam: [NanoNVRCamera(coord, cam)]
    )


class NanoNVRCamera(NanoNVRCameraEntity, CameraEntity):
    """The live view of a camera.

    The stream is read from the NVR (RTSP), never from the camera itself, so
    it does not add a connection to the camera.
    """

    _attr_name = None  # The main feature of the device
    _attr_supported_features = CameraEntityFeature.STREAM

    def __init__(self, coordinator: NanoNVRCoordinator, camera: Camera) -> None:
        NanoNVRCameraEntity.__init__(self, coordinator, camera, "camera")
        CameraEntity.__init__(self)

    @property
    def is_recording(self) -> bool:
        return self.camera.recording_status == "ACTIVE"

    async def stream_source(self) -> str:
        return self.coordinator.client.rtsp_url(self.camera_id, self.coordinator.info.rtsp_port)

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        try:
            return await self.coordinator.client.get_snapshot(self.camera_id)
        except NanoNVRError as err:
            raise HomeAssistantError(f"Could not get a snapshot: {err}") from err
