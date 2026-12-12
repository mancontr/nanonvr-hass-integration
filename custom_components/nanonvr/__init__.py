"""The NanoNVR integration."""

from __future__ import annotations

from homeassistant.const import CONF_TOKEN, CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import NanoNVRAuthError, NanoNVRClient, NanoNVRError
from .const import CONF_ADDON_SLUG, DOMAIN, MANUFACTURER
from .coordinator import NanoNVRConfigEntry, NanoNVRCoordinator

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CAMERA,
    Platform.EVENT,
    Platform.IMAGE,
    Platform.SENSOR,
]


async def async_setup_entry(hass: HomeAssistant, entry: NanoNVRConfigEntry) -> bool:
    """Set up NanoNVR from a config entry."""
    client = NanoNVRClient(
        async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_TOKEN]
    )
    try:
        info = await client.get_info()
    except NanoNVRAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except NanoNVRError as err:
        raise ConfigEntryNotReady(str(err)) from err

    coordinator = NanoNVRCoordinator(hass, entry, client, info)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    # The server is the parent of every camera
    addon_slug = entry.data.get(CONF_ADDON_SLUG)
    server_device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, info.id)},
        manufacturer=MANUFACTURER,
        name=info.name,
        model="NVR",
        sw_version=info.version,
        configuration_url=(
            f"homeassistant://hassio/ingress/{addon_slug}" if addon_slug else client.url
        ),
    )
    coordinator.server_device_id = server_device.id
    coordinator.async_remove_stale_devices()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: NanoNVRConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: NanoNVRConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Allow removing a camera device by hand, only if the camera is gone."""
    coordinator = entry.runtime_data
    ids = {ident for domain, ident in device.identifiers if domain == DOMAIN}
    return not (coordinator.info.id in ids or ids & coordinator.data.keys())
