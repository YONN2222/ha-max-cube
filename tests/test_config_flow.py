from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries, data_entry_flow
from homeassistant.const import CONF_HOST
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.max_cube_local.client.client import (
    CubeBusyError,
    CubeUnreachableError,
    MaxCubeClient,
)
from custom_components.max_cube_local.client.discovery import DiscoveredCube
from custom_components.max_cube_local.client.protocol import parse_lines
from custom_components.max_cube_local.const import (
    CONF_LIVE_MODE,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from tests.fake_cube import CANNED_LINES

SERIAL = "KEQ0523864"
FOUND = [DiscoveredCube("192.168.1.50", SERIAL, "097F2C")]


@pytest.fixture
def snapshot():
    return parse_lines(CANNED_LINES)


@pytest.fixture(autouse=True)
def no_setup():
    with patch("custom_components.max_cube_local.async_setup_entry", return_value=True):
        yield


def discovery(found):
    return patch(
        "custom_components.max_cube_local.config_flow.discover",
        AsyncMock(return_value=found),
    )


def fetch(**kwargs):
    return patch.object(MaxCubeClient, "fetch", AsyncMock(**kwargs))


async def start_flow(hass):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


async def test_discovered_cube_creates_entry_with_serial_as_unique_id(hass, snapshot):
    with discovery(FOUND), fetch(return_value=snapshot):
        form = await start_flow(hass)
        assert form["type"] is data_entry_flow.FlowResultType.FORM
        result = await hass.config_entries.flow.async_configure(
            form["flow_id"], {CONF_HOST: "192.168.1.50"}
        )

    assert result["type"] is data_entry_flow.FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_HOST: "192.168.1.50"}
    assert result["result"].unique_id == SERIAL


async def test_manual_host_works_without_discovery(hass, snapshot):
    with discovery([]), fetch(return_value=snapshot):
        form = await start_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            form["flow_id"], {CONF_HOST: "10.0.0.7"}
        )

    assert result["type"] is data_entry_flow.FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == "10.0.0.7"


@pytest.mark.parametrize(
    "error, key",
    [(CubeBusyError("busy"), "cube_busy"), (CubeUnreachableError("down"), "cannot_connect")],
)
async def test_connection_problems_show_error(hass, error, key):
    with discovery([]), fetch(side_effect=error):
        form = await start_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            form["flow_id"], {CONF_HOST: "10.0.0.7"}
        )

    assert result["type"] is data_entry_flow.FlowResultType.FORM
    assert result["errors"] == {"base": key}


async def test_same_cube_twice_is_aborted(hass, snapshot):
    MockConfigEntry(domain=DOMAIN, unique_id=SERIAL, data={CONF_HOST: "1.1.1.1"}).add_to_hass(hass)

    with discovery([]), fetch(return_value=snapshot):
        form = await start_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            form["flow_id"], {CONF_HOST: "10.0.0.7"}
        )

    assert result["type"] is data_entry_flow.FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure_updates_host(hass, snapshot):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=SERIAL, data={CONF_HOST: "1.1.1.1"})
    entry.add_to_hass(hass)

    with fetch(return_value=snapshot):
        form = await entry.start_reconfigure_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            form["flow_id"], {CONF_HOST: "192.168.1.60"}
        )

    assert result["type"] is data_entry_flow.FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_HOST] == "192.168.1.60"


async def test_options_default_and_minimum_interval(hass):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=SERIAL, data={CONF_HOST: "1.1.1.1"})
    entry.add_to_hass(hass)

    form = await hass.config_entries.options.async_init(entry.entry_id)
    schema_default = next(iter(form["data_schema"].schema)).default()
    assert schema_default == DEFAULT_SCAN_INTERVAL == 300

    with pytest.raises(data_entry_flow.InvalidData):
        await hass.config_entries.options.async_configure(form["flow_id"], {CONF_SCAN_INTERVAL: 10})

    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {CONF_SCAN_INTERVAL: 60}
    )
    assert result["data"] == {CONF_SCAN_INTERVAL: 60, CONF_LIVE_MODE: False}
