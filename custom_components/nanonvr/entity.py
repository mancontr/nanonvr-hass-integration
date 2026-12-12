"""Base entity for the cameras of a NanoNVR server."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import Camera
from .const import DOMAIN, MANUFACTURER
from .coordinator import NanoNVRConfigEntry, NanoNVRCoordinator


class NanoNVRCameraEntity(CoordinatorEntity[NanoNVRCoordinator]):
    """An entity of a camera. Each camera is a device, under the server one."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: NanoNVRCoordinator, camera: Camera, key: str) -> None:
        super().__init__(coordinator)
        self.camera_id = camera.id
        self._attr_unique_id = f"{camera.id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, camera.id)},
            name=camera.name,
            manufacturer=MANUFACTURER,
            model="Camera",
            via_device_id=coordinator.server_device_id,
        )

    @property
    def camera(self) -> Camera:
        """Current state of the camera."""
        return self.coordinator.data[self.camera_id]

    @property
    def available(self) -> bool:
        return super().available and self.camera_id in self.coordinator.data


def async_setup_camera_entities(
    entry: NanoNVRConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    create: Callable[[NanoNVRCoordinator, Camera], Iterable[Entity]],
) -> None:
    """Adds the entities of every camera, including those added later."""
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def add_new_cameras() -> None:
        current = coordinator.data.keys()
        known.intersection_update(current)  # A removed camera may come back
        new = [cam for cam_id, cam in coordinator.data.items() if cam_id not in known]
        if not new:
            return
        known.update(cam.id for cam in new)
        async_add_entities(entity for cam in new for entity in create(coordinator, cam))

    add_new_cameras()
    entry.async_on_unload(coordinator.async_add_listener(add_new_cameras))
