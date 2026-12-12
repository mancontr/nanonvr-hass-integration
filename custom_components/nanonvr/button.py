"""Capture buttons: save a frame of the live stream as an event."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import NanoNVRError
from .coordinator import NanoNVRConfigEntry
from .entity import NanoNVRCameraEntity, async_setup_camera_entities

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NanoNVRConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the capture buttons."""
    async_setup_camera_entities(
        entry, async_add_entities, lambda coord, cam: [NanoNVRCaptureButton(coord, cam, "capture")]
    )


class NanoNVRCaptureButton(NanoNVRCameraEntity, ButtonEntity):
    """Saves the next frame of the live stream as an event."""

    _attr_translation_key = "capture"

    async def async_press(self) -> None:
        try:
            await self.coordinator.client.capture(self.camera_id)
        except NanoNVRError as err:
            raise HomeAssistantError(f"Could not capture: {err}") from err
