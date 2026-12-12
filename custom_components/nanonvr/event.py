"""Event entities: every file a camera sends, and every capture."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import Event
from .coordinator import NanoNVRConfigEntry
from .entity import NanoNVRCameraEntity, async_setup_camera_entities

PARALLEL_UPDATES = 0

# Event types by source
EVENT_TYPES = {"camera": "motion", "capture": "capture"}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NanoNVRConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the event entities."""
    async_setup_camera_entities(
        entry, async_add_entities, lambda coord, cam: [NanoNVREvent(coord, cam, "event")]
    )


class NanoNVREvent(NanoNVRCameraEntity, EventEntity):
    """Fires on each new event of the camera."""

    _attr_translation_key = "event"
    _attr_event_types = list(EVENT_TYPES.values())

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.async_add_event_listener(self._handle_event))

    @callback
    def _handle_event(self, event: Event) -> None:
        if event.camera != self.camera_id or event.source not in EVENT_TYPES:
            return
        self._trigger_event(
            EVENT_TYPES[event.source],
            {"event_id": event.id, "file_type": event.type, "time": event.time.isoformat()},
        )
        self.async_write_ha_state()
