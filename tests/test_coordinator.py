import asyncio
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
from custom_components.max_cube_local.const import CONF_LIVE_MODE, CONF_SCAN_INTERVAL, DOMAIN
from tests.fake_cube import CANNED_LINES


@pytest.fixture
def snapshot():
    return parse_lines(CANNED_LINES)


@pytest.fixture
def entry(hass, tmp_path):
    hass.config.config_dir = str(tmp_path)
    entry = MockConfigEntry(domain=DOMAIN, unique_id="KEQ0523864", data={CONF_HOST: "192.168.1.50"})
    entry.add_to_hass(hass)
    return entry


def fetch(**kwargs):
    return patch.object(MaxCubeClient, "fetch", AsyncMock(**kwargs))


async def test_setup_stores_coordinator_with_snapshot(hass, entry, snapshot):
    with fetch(return_value=snapshot):
        assert await hass.config_entries.async_setup(entry.entry_id)

    coordinator = entry.runtime_data
    assert coordinator.data.cube.serial == "KEQ0523864"
    assert coordinator.update_interval == timedelta(seconds=300)


async def test_interval_comes_from_options(hass, entry, snapshot):
    hass.config_entries.async_update_entry(entry, options={CONF_SCAN_INTERVAL: 90})
    with fetch(return_value=snapshot):
        await hass.config_entries.async_setup(entry.entry_id)

    assert entry.runtime_data.update_interval == timedelta(seconds=90)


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

    sender.assert_awaited_once_with("1A7E42", 1, 19.5, Mode.MANUAL, None)
    device = coordinator.data.devices["1A7E42"]
    assert (device.target_temp, device.mode) == (19.5, Mode.MANUAL)
    # A refresh right after the command would still show the old value.
    assert fetch_mock.await_count == 1


def fresh_snapshot():
    return parse_lines(CANNED_LINES)


async def send_auto(hass, entry, delays=()):
    coordinator = entry.runtime_data
    sender = AsyncMock(return_value=SendResult(0, True, 49))
    delay_patch = patch("custom_components.max_cube_local.coordinator.FOLLOW_UP_DELAYS", delays)
    with delay_patch, patch.object(MaxCubeClient, "set_temperature", sender):
        await coordinator.async_set_temperature("1A7E42", 1, 0.0, Mode.AUTO)
        await coordinator._follow_up
    return coordinator


async def test_auto_command_hides_the_target_until_the_cube_knows_it(hass, entry):
    with fetch(side_effect=lambda: fresh_snapshot()):
        await hass.config_entries.async_setup(entry.entry_id)
        coordinator = await send_auto(hass, entry)

        device = coordinator.data.devices["1A7E42"]
        assert (device.target_temp, device.mode) == (None, Mode.AUTO)

        # The Cube still reports the setpoint from before: do not show it as new.
        await coordinator.async_refresh()
        assert coordinator.data.devices["1A7E42"].target_temp is None


async def test_target_shows_once_the_cube_reports_a_new_one(hass, entry):
    def changed():
        snapshot = fresh_snapshot()
        snapshot.devices["1A7E42"].target_temp = 19.5
        return snapshot

    with fetch(side_effect=lambda: fresh_snapshot()) as fetch_mock:
        await hass.config_entries.async_setup(entry.entry_id)
        coordinator = await send_auto(hass, entry)
        fetch_mock.side_effect = changed
        await coordinator.async_refresh()

    assert coordinator.data.devices["1A7E42"].target_temp == 19.5


async def test_auto_command_polls_again_a_few_times(hass, entry):
    with fetch(side_effect=lambda: fresh_snapshot()) as fetch_mock:
        await hass.config_entries.async_setup(entry.entry_id)
        await send_auto(hass, entry, delays=(0, 0, 0))

    assert fetch_mock.await_count == 1 + 3


async def test_rejected_command_becomes_home_assistant_error(hass, entry, snapshot):
    with fetch(return_value=snapshot):
        await hass.config_entries.async_setup(entry.entry_id)
    coordinator = entry.runtime_data

    with (
        patch.object(
            MaxCubeClient, "set_temperature", AsyncMock(side_effect=CommandRejectedError("full"))
        ),
        pytest.raises(HomeAssistantError),
    ):
        await coordinator.async_set_temperature("1A7E42", 1, 19.5, Mode.MANUAL)


async def test_update_failed_type(hass, entry, snapshot):
    with fetch(return_value=snapshot):
        await hass.config_entries.async_setup(entry.entry_id)
    coordinator = entry.runtime_data

    coordinator._failures = 2
    with fetch(side_effect=CubeUnreachableError("down")), pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_a_new_setpoint_in_auto_mode_stays_shown_until_the_cube_confirms(hass, entry):
    with fetch(side_effect=lambda: fresh_snapshot()):
        await hass.config_entries.async_setup(entry.entry_id)
        coordinator = entry.runtime_data
        with patch.object(
            MaxCubeClient, "set_temperature", AsyncMock(return_value=SendResult(0, True, 49))
        ):
            await coordinator.async_set_temperature("1A7E42", 1, 22.0, Mode.AUTO)

        assert coordinator.data.devices["1A7E42"].target_temp == 22.0
        # The Cube still reports the old setpoint: our value stays.
        await coordinator.async_refresh()
        assert coordinator.data.devices["1A7E42"].target_temp == 22.0


async def test_short_interval_of_an_old_version_is_raised(hass, entry, snapshot):
    hass.config_entries.async_update_entry(entry, options={CONF_SCAN_INTERVAL: 5})
    with fetch(return_value=snapshot):
        await hass.config_entries.async_setup(entry.entry_id)

    assert entry.runtime_data.update_interval == timedelta(seconds=60)


async def test_a_struggling_cube_is_asked_less_often(hass, entry, snapshot):
    with fetch(return_value=snapshot):
        await hass.config_entries.async_setup(entry.entry_id)
    coordinator = entry.runtime_data

    minutes = []
    with fetch(side_effect=CubeUnreachableError("down")):
        for _ in range(5):
            await coordinator.async_refresh()
            minutes.append(coordinator.update_interval.total_seconds() / 60)
    assert minutes == [5, 10, 15, 15, 15]

    with fetch(return_value=snapshot):
        await coordinator.async_refresh()
    assert coordinator.update_interval == timedelta(minutes=5)


async def test_release_leaves_the_cube_alone(hass, entry, snapshot):
    with fetch(return_value=snapshot) as fetch_mock:
        await hass.config_entries.async_setup(entry.entry_id)
        coordinator = entry.runtime_data
        await coordinator.async_release()
        await coordinator.async_refresh()
        assert fetch_mock.await_count == 1
        assert coordinator.last_update_success is True
        with pytest.raises(HomeAssistantError):
            await coordinator.async_set_temperature("1A7E42", 1, 19.5, Mode.MANUAL)

        coordinator._released_until = 0
        await coordinator.async_refresh()
        assert fetch_mock.await_count == 2


@pytest.fixture
async def real_entry(hass, entry, fake_cube):
    """An entry that talks to the fake Cube over the network."""
    with (
        patch("custom_components.max_cube_local.client.client.DEFAULT_PORT", fake_cube.port),
        patch.object(MaxCubeClient.__init__, "__defaults__", (fake_cube.port, 0.3, 2, 0.01, False)),
    ):
        hass.config_entries.async_update_entry(entry, data={CONF_HOST: "127.0.0.1"})
        assert await hass.config_entries.async_setup(entry.entry_id)
        yield entry
        await hass.config_entries.async_unload(entry.entry_id)


async def test_unload_hangs_up_an_open_connection(hass, real_entry, fake_cube):
    hass.config_entries.async_update_entry(real_entry, options={CONF_LIVE_MODE: True})
    await hass.config_entries.async_reload(real_entry.entry_id)
    assert fake_cube.active == 1
    assert real_entry.runtime_data.update_interval == timedelta(seconds=30)
    await hass.config_entries.async_unload(real_entry.entry_id)
    await hass.async_block_till_done()
    await asyncio.sleep(0.05)
    assert fake_cube.active == 0


async def test_lost_list_is_written_back(hass, real_entry, fake_cube):
    good = fake_cube.lines
    fake_cube.lines = [good[0], "M:", *good[2:]]
    fake_cube.hang_up()
    await asyncio.sleep(0.05)

    await real_entry.runtime_data.async_refresh()

    assert any(command.startswith("m:00,") for command in fake_cube.received)
    assert real_entry.runtime_data.data.devices["1A7E42"].name == "Heizung WZ"


async def test_lost_pairing_makes_devices_unavailable_and_keeps_the_settings(
    hass, real_entry, fake_cube
):
    recorder = real_entry.runtime_data.recorder
    assert hass.states.get("sensor.max_cube_keq0523864_paired_devices").state == "4"
    fake_cube.lines = [*fake_cube.lines[:3], "L:"]

    await real_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get("sensor.max_cube_keq0523864_paired_devices").state == "0"
    assert {state.state for state in hass.states.async_all("climate")} == {"unavailable"}
    with open(recorder.state_path + ".before_loss", encoding="utf-8") as file:
        assert "C:1A7E42" in file.read()


@pytest.mark.parametrize("error", [CubeBusyError("busy"), CubeUnreachableError("silent")])
async def test_values_stay_while_the_app_uses_the_cube(hass, entry, snapshot, error):
    with fetch(return_value=snapshot):
        await hass.config_entries.async_setup(entry.entry_id)
    coordinator = entry.runtime_data

    with fetch(side_effect=error):
        results = []
        for _ in range(3):
            await coordinator.async_refresh()
            results.append(coordinator.last_update_success)

    assert results == [True, True, False]
    assert coordinator.data is snapshot
