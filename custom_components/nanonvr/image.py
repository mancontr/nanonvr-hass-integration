"""Image entities: the last image event of each camera."""

from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import Camera, NanoNVRError
from .const import LOGGER
from .coordinator import NanoNVRConfigEntry, NanoNVRCoordinator
from .entity import NanoNVRCameraEntity, async_setup_camera_entities

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NanoNVRConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the last event images."""
    async_setup_camera_entities(
        entry, async_add_entities, lambda coord, cam: [NanoNVRLastEventImage(coord, cam)]
    )


class NanoNVRLastEventImage(NanoNVRCameraEntity, ImageEntity):
    """The last image the camera sent, or that was captured.

    Its time is when the event happened, not when Home Assistant got it.
    """

    _attr_translation_key = "last_event"
    _attr_content_type = "image/jpeg"

    def __init__(self, coordinator: NanoNVRCoordinator, camera: Camera) -> None:
        NanoNVRCameraEntity.__init__(self, coordinator, camera, "last_event")
        ImageEntity.__init__(self, coordinator.hass)
        self._image_event_id: str | None = None
        self._image: bytes | None = None
        self._update_from_camera()

    @callback
    def _update_from_camera(self) -> None:
        cam = self.coordinator.data.get(self.camera_id)
        event = cam.last_event if cam else None
        self._attr_image_last_updated = event.time if event else None

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_from_camera()
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        if self.camera_id not in self.coordinator.data:
            return None
        event = self.camera.last_event
        if event is None:
            return None
        if event.id != self._image_event_id:
            try:
                self._image = await self.coordinator.client.get_event_file(self.camera_id, event.id)
            except NanoNVRError as err:
                LOGGER.debug("Could not get the last event of %s: %s", self.camera.name, err)
                return self._image  # The previous one, better than nothing
            self._image_event_id = event.id
        return self._image
