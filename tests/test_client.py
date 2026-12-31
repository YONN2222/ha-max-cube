import asyncio

import pytest

from custom_components.max_cube_local.client.client import (
    CommandRejectedError,
    CubeBusyError,
    CubeUnreachableError,
    MaxCubeClient,
)
from custom_components.max_cube_local.client.models import Mode
from custom_components.max_cube_local.client.protocol import live_addresses
from tests.test_protocol import REAL_L, config_line, l_entry, l_line

ADDRESSES = live_addresses([REAL_L])


@pytest.fixture
async def client(fake_cube):
    client = MaxCubeClient(
        "127.0.0.1", fake_cube.port, timeout=0.3, retry_delay=0.01, keep_open=True
    )
    yield client
    await client.close()


async def test_without_keep_open_every_call_hangs_up(fake_cube):
    client = MaxCubeClient("127.0.0.1", fake_cube.port, timeout=0.3)

    for _ in range(2):
        assert (await client.fetch()).devices["1A7E42"].target_temp == 20.0
        await asyncio.sleep(0.05)
        assert fake_cube.active == 0
    await client.set_temperature("1A7EA8", 12, 18.0, Mode.MANUAL)
    await asyncio.sleep(0.05)

    assert (fake_cube.connections, fake_cube.active) == (3, 0)
    assert fake_cube.received == ["q:", "q:", "s:AARAAAAAGn6oDGQ=", "q:"]


async def test_close_frees_the_cube(fake_cube, client):
    snapshot = await client.fetch()

    assert snapshot.cube.serial == "KEQ0523864"
    assert snapshot.devices["1A7E42"].target_temp == 20.0
    await client.close()
    await asyncio.sleep(0.05)
    assert fake_cube.active == 0


async def test_polls_share_one_connection_and_ask_for_one_device_each(fake_cube, client):
    for _ in range(3):
        await client.fetch()

    assert fake_cube.connections == 1
    assert fake_cube.received == ["l:", "c:1a7e42", "l:", "c:1a7ea8"]


async def test_new_live_values_and_settings_reach_the_snapshot(fake_cube, client):
    await client.fetch()
    fake_cube.lines = [
        l_line(*(l_entry(rf, 0x12, 0x19, target=33) for rf in sorted(ADDRESSES)))
        if line.startswith("L:")
        else line
        for line in fake_cube.lines
    ]
    fake_cube.lines[3] = config_line("1A7E42", 1, 1, 22.5, 17.0, 30.0, 5.0)

    device = (await client.fetch()).devices["1A7E42"]

    assert (device.target_temp, device.comfort_temp) == (16.5, 22.5)
    assert fake_cube.connections == 1


async def test_changed_settings_are_read_first(fake_cube, client):
    await client.fetch()
    client.read_config_soon("1A7EA8")
    fake_cube.received.clear()

    for _ in range(4):
        await client.fetch()

    configs = [command for command in fake_cube.received if command.startswith("c:")]
    assert configs == ["c:1a7ea8"] * 3 + ["c:1a7e42"]


async def test_reads_everything_again_when_devices_disappear(fake_cube, client):
    await client.fetch()
    fake_cube.lines = [*fake_cube.lines[:3], "L:"]

    snapshot = await client.fetch()

    assert fake_cube.connections == 2
    assert not any(device.paired for device in snapshot.devices.values())


async def test_closed_connection_is_opened_again(fake_cube, client):
    await client.fetch()
    fake_cube.hang_up()
    await asyncio.sleep(0.05)

    await client.fetch()

    assert fake_cube.connections == 2


async def test_silent_cube_is_hung_up_and_not_called_again_right_away(fake_cube, client):
    await client.fetch()
    fake_cube.silent = True

    with pytest.raises(CubeUnreachableError):
        await client.fetch()

    await asyncio.sleep(0.05)
    assert (fake_cube.connections, fake_cube.active) == (1, 0)


async def test_command_updates_the_radio_budget(fake_cube, client):
    await client.fetch()
    fake_cube.reply = "S:1a,0,2f"
    await client.set_temperature("1A7EA8", 12, 18.0, Mode.MANUAL)

    cube = (await client.fetch()).cube

    assert (cube.duty_cycle, cube.free_slots) == (26, 47)
    assert fake_cube.connections == 1


async def test_write_list_sends_the_saved_list(fake_cube, client):
    good = fake_cube.lines
    fake_cube.lines = [good[0], "M:", *good[2:]]
    assert (await client.fetch()).devices == {}

    await client.write_list([good[1]])

    assert f"m:00,{good[1].split(',')[2]}" in fake_cube.received
    assert (await client.fetch()).devices["1A7E42"].comfort_temp == 21.0


async def test_parallel_fetches_never_overlap(fake_cube, client):
    fake_cube.delay = 0.05

    await asyncio.gather(client.fetch(), client.fetch())

    assert fake_cube.connections == 1
    assert fake_cube.max_active == 1


async def test_busy_cube_raises_after_retries(fake_cube, client):
    fake_cube.busy = True

    with pytest.raises(CubeBusyError):
        await client.fetch()

    assert fake_cube.connections == 3


async def test_unreachable_host_raises(monkeypatch):
    async def no_route(*args, **kwargs):
        raise OSError("Network is unreachable")

    monkeypatch.setattr(asyncio, "open_connection", no_route)
    client = MaxCubeClient("192.0.2.1", timeout=0.2, retries=0)

    with pytest.raises(CubeUnreachableError):
        await client.fetch()


async def test_set_temperature_sends_command_and_returns_result(fake_cube, client):
    result = await client.set_temperature("1A7EA8", 12, 18.0, Mode.MANUAL)

    assert result.accepted is True
    assert fake_cube.received == ["s:AARAAAAAGn6oDGQ="]


async def test_rejected_command_raises(fake_cube, client):
    fake_cube.reply = "S:64,1,00"

    with pytest.raises(CommandRejectedError):
        await client.set_temperature("1A7EA8", 12, 18.0, Mode.MANUAL)
