"""Motion sensors, driven by the events each camera sends."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later

from .api import Event
from .const import MOTION_DURATION
from .coordinator import NanoNVRConfigEntry
from .entity import NanoNVRCameraEntity, async_setup_camera_entities

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NanoNVRConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the motion sensors."""
    async_setup_camera_entities(
        entry, async_add_entities, lambda coord, cam: [NanoNVRMotionSensor(coord, cam, "motion")]
    )


class NanoNVRMotionSensor(NanoNVRCameraEntity, BinarySensorEntity):
    """On for a while after the camera sends an event (on motion).

    Captures do not count, as they are not motion.
    """

    _attr_device_class = BinarySensorDeviceClass.MOTION
    _attr_is_on = False
    _cancel_off: CALLBACK_TYPE | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.async_add_event_listener(self._handle_event))
        self.async_on_remove(self._cancel_timer)

    @callback
    def _cancel_timer(self) -> None:
        if self._cancel_off:
            self._cancel_off()
            self._cancel_off = None

    @callback
    def _handle_event(self, event: Event) -> None:
        if event.camera != self.camera_id or event.source != "camera":
            return
        self._cancel_timer()
        self._cancel_off = async_call_later(self.hass, MOTION_DURATION, self._turn_off)
        self._attr_is_on = True
        self.async_write_ha_state()

    @callback
    def _turn_off(self, _now) -> None:
        self._cancel_off = None
        self._attr_is_on = False
        self.async_write_ha_state()
