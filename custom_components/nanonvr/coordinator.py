"""Keeps the state of a NanoNVR server, pushed through its event stream."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    Camera,
    CameraMessage,
    CameraRemovedMessage,
    CamerasMessage,
    Event,
    EventMessage,
    NanoNVRAuthError,
    NanoNVRClient,
    NanoNVRError,
    ServerInfo,
)
from .const import DOMAIN, LOGGER, RECONNECT_MAX_DELAY, RECONNECT_MIN_DELAY

type NanoNVRConfigEntry = ConfigEntry[NanoNVRCoordinator]


class NanoNVRCoordinator(DataUpdateCoordinator[dict[str, Camera]]):
    """Cameras of a NanoNVR server, by id.

    There is no polling: the cameras are loaded once, and then kept up to date
    by the event stream, which also delivers the events.
    """

    config_entry: NanoNVRConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: NanoNVRConfigEntry,
        client: NanoNVRClient,
        info: ServerInfo,
    ) -> None:
        super().__init__(hass, LOGGER, config_entry=entry, name=DOMAIN)
        self.client = client
        self.info = info
        self._event_listeners: list[Callable[[Event], None]] = []
        # Registry id of the server device, parent of the cameras (set on setup)
        self.server_device_id: str | None = None

    async def _async_update_data(self) -> dict[str, Camera]:
        try:
            cameras = await self.client.get_cameras()
        except NanoNVRAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except NanoNVRError as err:
            raise UpdateFailed(str(err)) from err
        return {cam.id: cam for cam in cameras}

    @callback
    def async_add_event_listener(self, listener: Callable[[Event], None]) -> CALLBACK_TYPE:
        """Calls the listener with every new event. Returns a function to stop."""
        self._event_listeners.append(listener)
        return lambda: self._event_listeners.remove(listener)

    @callback
    def async_start(self) -> None:
        """Starts listening to the event stream, until the entry is unloaded."""
        self.config_entry.async_create_background_task(
            self.hass, self._async_listen(), f"{DOMAIN} event stream"
        )

    async def _async_listen(self) -> None:
        delay = RECONNECT_MIN_DELAY
        while True:
            try:
                async for message in self.client.stream():
                    delay = RECONNECT_MIN_DELAY
                    self._handle_message(message)
                LOGGER.debug("Event stream closed by the server")
            except NanoNVRAuthError:
                LOGGER.warning("NanoNVR rejected the token")
                self.async_set_update_error(ConfigEntryAuthFailed("Invalid token"))
                self.config_entry.async_start_reauth(self.hass)
                return
            except NanoNVRError as err:
                if self.last_update_success:
                    LOGGER.warning("Disconnected from NanoNVR: %s", err)
                self.async_set_update_error(err)
            await asyncio.sleep(delay)
            delay = min(delay * 2, RECONNECT_MAX_DELAY)

    @callback
    def _handle_message(self, message) -> None:
        if isinstance(message, CamerasMessage):
            if not self.last_update_success:
                LOGGER.info("Reconnected to NanoNVR")
            self.async_set_updated_data({cam.id: cam for cam in message.cameras})
            self._remove_stale_devices()
        elif isinstance(message, CameraMessage):
            self.async_set_updated_data({**self.data, message.camera.id: message.camera})
        elif isinstance(message, CameraRemovedMessage):
            data = dict(self.data)
            data.pop(message.camera_id, None)
            self.async_set_updated_data(data)
            self._remove_stale_devices()
        elif isinstance(message, EventMessage):
            for listener in list(self._event_listeners):
                listener(message.event)

    @callback
    def async_remove_stale_devices(self) -> None:
        """Removes the devices of cameras that are gone."""
        self._remove_stale_devices()

    def _remove_stale_devices(self) -> None:
        registry = dr.async_get(self.hass)
        entry_id = self.config_entry.entry_id
        for device in dr.async_entries_for_config_entry(registry, entry_id):
            ids = {ident for domain, ident in device.identifiers if domain == DOMAIN}
            if self.info.id in ids or ids & self.data.keys():
                continue
            LOGGER.debug("Removing device of a camera that is gone: %s", device.name)
            registry.async_update_device(device.id, remove_config_entry_id=entry_id)
