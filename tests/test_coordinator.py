import logging
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.max_cube_local.client.client import (
    CommandRejectedError,
    CubeBusyError,
    CubeUnreachableError,
    MaxCubeClient,
)
from custom_components.max_cube_local.client.models import Mode, SendResult
from custom_components.max_cube_local.client.protocol import parse_lines
from custom_components.max_cube_local.const import CONF_SCAN_INTERVAL, DOMAIN
from tests.fake_cube import CANNED_LINES


@pytest.fixture
def snapshot():
    return parse_lines(CANNED_LINES)


@pytest.fixture
def entry(hass):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="KEQ0523864", data={CONF_HOST: "192.168.1.50"}
    )
    entry.add_to_hass(hass)
    return entry


def fetch(**kwargs):
    return patch.object(MaxCubeClient, "fetch", AsyncMock(**kwargs))


async def test_setup_stores_coordinator_with_snapshot(hass, entry, snapshot):
    with fetch(return_value=snapshot):
        assert await hass.config_entries.async_setup(entry.entry_id)

    coordinator = entry.runtime_data
    assert coordinator.data.cube.serial == "KEQ0523864"
    assert coordinator.update_interval == timedelta(seconds=15)


async def test_interval_comes_from_options(hass, entry, snapshot):
    hass.config_entries.async_update_entry(entry, options={CONF_SCAN_INTERVAL: 30})
    with fetch(return_value=snapshot):
        await hass.config_entries.async_setup(entry.entry_id)

    assert entry.runtime_data.update_interval == timedelta(seconds=30)


@pytest.mark.parametrize("error", [CubeBusyError("busy"), CubeUnreachableError("down")])
async def test_failed_first_refresh_retries_setup(hass, entry, error):
    with fetch(side_effect=error):
        await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_busy_cube_during_poll_logs_once(hass, entry, snapshot, caplog):
    with fetch(return_value=snapshot):
        await hass.config_entries.async_setup(entry.entry_id)
    coordinator = entry.runtime_data

    with fetch(side_effect=CubeBusyError("busy")), caplog.at_level(logging.WARNING):
        await coordinator.async_refresh()
        await coordinator.async_refresh()
        await coordinator.async_refresh()

    assert coordinator.last_update_success is False
    assert len([r for r in caplog.records if "Error fetching" in r.message]) == 1

    with fetch(return_value=snapshot):
        await coordinator.async_refresh()
    assert coordinator.last_update_success is True


async def test_set_temperature_sends_command_and_updates_state_right_away(hass, entry, snapshot):
    with fetch(return_value=snapshot) as fetch_mock:
        await hass.config_entries.async_setup(entry.entry_id)
        coordinator = entry.runtime_data
        sender = AsyncMock(return_value=SendResult(0, True, 49))
        with patch.object(MaxCubeClient, "set_temperature", sender):
            await coordinator.async_set_temperature("1A7E42", 1, 19.5, Mode.MANUAL)

    sender.assert_awaited_once_with("1A7E42", 1, 19.5, Mode.MANUAL)
    device = coordinator.data.devices["1A7E42"]
    assert (device.target_temp, device.mode) == (19.5, Mode.MANUAL)
    # A refresh right after the command would still show the old value.
    assert fetch_mock.await_count == 1


async def test_auto_command_keeps_known_target(hass, entry, snapshot):
    with fetch(return_value=snapshot):
        await hass.config_entries.async_setup(entry.entry_id)
        coordinator = entry.runtime_data
        with patch.object(
            MaxCubeClient, "set_temperature", AsyncMock(return_value=SendResult(0, True, 49))
        ):
            await coordinator.async_set_temperature("1A7E42", 1, 0.0, Mode.AUTO)

    device = coordinator.data.devices["1A7E42"]
    assert (device.target_temp, device.mode) == (20.0, Mode.AUTO)


async def test_rejected_command_becomes_home_assistant_error(hass, entry, snapshot):
    with fetch(return_value=snapshot):
        await hass.config_entries.async_setup(entry.entry_id)
    coordinator = entry.runtime_data

    with patch.object(
        MaxCubeClient, "set_temperature", AsyncMock(side_effect=CommandRejectedError("full"))
    ), pytest.raises(HomeAssistantError):
        await coordinator.async_set_temperature("1A7E42", 1, 19.5, Mode.MANUAL)


async def test_update_failed_type(hass, entry, snapshot):
    with fetch(return_value=snapshot):
        await hass.config_entries.async_setup(entry.entry_id)
    coordinator = entry.runtime_data

    with fetch(side_effect=CubeUnreachableError("down")), pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
