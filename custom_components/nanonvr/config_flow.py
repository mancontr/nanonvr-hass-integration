"""Config flow for NanoNVR.

A NanoNVR add-on announces itself through the Supervisor, so it gets set up
with a single confirmation. Any other server (ie: on another machine) is set
up by hand, with its URL and token.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_TOKEN, CONF_URL
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.hassio import HassioServiceInfo

from .api import NanoNVRAuthError, NanoNVRClient, NanoNVRError, ServerInfo
from .const import CONF_ADDON_SLUG, DOMAIN, LOGGER

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_URL): str,
        vol.Required(CONF_TOKEN): str,
    }
)


class NanoNVRConfigFlow(ConfigFlow, domain=DOMAIN):
    """Config flow for NanoNVR."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovered: dict[str, Any] = {}
        self._addon_name: str = "NanoNVR"

    async def _async_get_info(self, url: str, token: str) -> tuple[ServerInfo | None, str | None]:
        """Server info, or the key of the error to show."""
        client = NanoNVRClient(async_get_clientsession(self.hass), url, token)
        try:
            return await client.get_info(), None
        except NanoNVRAuthError:
            return None, "invalid_auth"
        except NanoNVRError as err:
            LOGGER.debug("Cannot connect to %s: %s", url, err)
            return None, "cannot_connect"
        except Exception:
            LOGGER.exception("Unexpected error")
            return None, "unknown"

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A server set up by hand."""
        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_URL].strip().rstrip("/")
            if "://" not in url:
                url = f"http://{url}"
            token = user_input[CONF_TOKEN].strip()
            info, error = await self._async_get_info(url, token)
            if info:
                await self.async_set_unique_id(info.id)
                self._abort_if_unique_id_configured(updates={CONF_URL: url, CONF_TOKEN: token})
                return self.async_create_entry(
                    title=info.name, data={CONF_URL: url, CONF_TOKEN: token}
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_hassio(self, discovery_info: HassioServiceInfo) -> ConfigFlowResult:
        """A NanoNVR add-on announced itself."""
        config = discovery_info.config
        url = f"http://{config['host']}:{config['port']}"
        token = config["token"]
        info, error = await self._async_get_info(url, token)
        if not info:
            return self.async_abort(reason=error)

        await self.async_set_unique_id(info.id)
        # The add-on may have moved (ie: a new hostname), or changed its token
        self._abort_if_unique_id_configured(
            updates={CONF_URL: url, CONF_TOKEN: token, CONF_ADDON_SLUG: discovery_info.slug}
        )
        self._discovered = {CONF_URL: url, CONF_TOKEN: token, CONF_ADDON_SLUG: discovery_info.slug}
        self._addon_name = discovery_info.name
        return await self.async_step_hassio_confirm()

    async def async_step_hassio_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm the setup of a NanoNVR add-on."""
        if user_input is not None:
            return self.async_create_entry(title=self._addon_name, data=self._discovered)
        return self.async_show_form(
            step_id="hassio_confirm",
            description_placeholders={"addon": self._addon_name},
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """The token was rejected."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new token."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_TOKEN].strip()
            info, error = await self._async_get_info(entry.data[CONF_URL], token)
            if info:
                await self.async_set_unique_id(info.id)
                self._abort_if_unique_id_mismatch(reason="wrong_server")
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_TOKEN: token}
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_TOKEN): str}),
            description_placeholders={"url": entry.data[CONF_URL]},
            errors=errors,
        )
