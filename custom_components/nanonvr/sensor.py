"""Recording status sensors."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import NanoNVRConfigEntry
from .entity import NanoNVRCameraEntity, async_setup_camera_entities

PARALLEL_UPDATES = 0

STATUSES = {"IDLE": "idle", "ACTIVE": "recording", "RESTARTING": "connecting"}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NanoNVRConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the recording status sensors."""
    async_setup_camera_entities(
        entry,
        async_add_entities,
        lambda coord, cam: [NanoNVRRecordingStatusSensor(coord, cam, "recording_status")],
    )


class NanoNVRRecordingStatusSensor(NanoNVRCameraEntity, SensorEntity):
    """What the recorder is doing: recording, connecting, or idle (stopped)."""

    _attr_translation_key = "recording_status"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(STATUSES.values())
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> str:
        return STATUSES.get(self.camera.recording_status, "connecting")
