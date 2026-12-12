"""Tests for the config flow."""

from unittest.mock import AsyncMock, patch

import pytest

from homeassistant.config_entries import SOURCE_HASSIO, SOURCE_USER
from homeassistant.const import CONF_TOKEN, CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.hassio import HassioServiceInfo
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nanonvr.api import NanoNVRAuthError, NanoNVRConnectionError, ServerInfo
from custom_components.nanonvr.const import CONF_ADDON_SLUG, DOMAIN

INFO = ServerInfo(id="server-1", name="NanoNVR", version="1.9.0", api_version=1, rtsp_port=18554)
GET_INFO = "custom_components.nanonvr.config_flow.NanoNVRClient.get_info"


@pytest.fixture(autouse=True)
def no_setup():
    """Do not set up the entries the flows create."""
    with patch("custom_components.nanonvr.async_setup_entry", return_value=True):
        yield


async def test_user_flow(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM

    with patch(GET_INFO, AsyncMock(return_value=INFO)):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_URL: "192.168.1.10:3000/", CONF_TOKEN: " secret "}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_URL: "http://192.168.1.10:3000", CONF_TOKEN: "secret"}
    assert result["result"].unique_id == "server-1"


@pytest.mark.parametrize(
    ("error", "key"),
    [(NanoNVRAuthError, "invalid_auth"), (NanoNVRConnectionError, "cannot_connect"), (ValueError, "unknown")],
)
async def test_user_flow_errors(hass: HomeAssistant, error, key) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    with patch(GET_INFO, AsyncMock(side_effect=error)):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_URL: "http://nvr:3000", CONF_TOKEN: "bad"}
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": key}

    # And it recovers
    with patch(GET_INFO, AsyncMock(return_value=INFO)):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_URL: "http://nvr:3000", CONF_TOKEN: "good"}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY


DISCOVERY = HassioServiceInfo(
    config={"host": "abc-nanonvr", "port": 8099, "token": "secret"},
    name="NanoNVR",
    slug="abc_nanonvr",
    uuid="1234",
)


async def test_hassio_flow(hass: HomeAssistant) -> None:
    with patch(GET_INFO, AsyncMock(return_value=INFO)):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_HASSIO}, data=DISCOVERY
        )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "hassio_confirm"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {
        CONF_URL: "http://abc-nanonvr:8099",
        CONF_TOKEN: "secret",
        CONF_ADDON_SLUG: "abc_nanonvr",
    }


async def test_hassio_updates_existing(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="server-1", data={CONF_URL: "http://old:8099", CONF_TOKEN: "old"}
    )
    entry.add_to_hass(hass)
    with patch(GET_INFO, AsyncMock(return_value=INFO)):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_HASSIO}, data=DISCOVERY
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_URL] == "http://abc-nanonvr:8099"
    assert entry.data[CONF_TOKEN] == "secret"


async def test_reauth(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="server-1", data={CONF_URL: "http://nvr:3000", CONF_TOKEN: "old"}
    )
    entry.add_to_hass(hass)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"

    with patch(GET_INFO, AsyncMock(return_value=INFO)):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_TOKEN: "new"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_TOKEN] == "new"


async def test_reauth_wrong_server(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="server-2", data={CONF_URL: "http://nvr:3000", CONF_TOKEN: "old"}
    )
    entry.add_to_hass(hass)
    result = await entry.start_reauth_flow(hass)
    with patch(GET_INFO, AsyncMock(return_value=INFO)):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_TOKEN: "new"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_server"
