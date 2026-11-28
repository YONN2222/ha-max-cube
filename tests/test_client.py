import asyncio

import pytest

from custom_components.max_cube_local.client.client import (
    CommandRejectedError,
    CubeBusyError,
    CubeUnreachableError,
    MaxCubeClient,
)
from custom_components.max_cube_local.client.models import Mode


def client_for(cube, **kwargs):
    kwargs.setdefault("retry_delay", 0.01)
    return MaxCubeClient("127.0.0.1", cube.port, timeout=1.0, **kwargs)


async def test_fetch_returns_snapshot_and_closes_connection(fake_cube):
    snapshot = await client_for(fake_cube).fetch()

    assert snapshot.cube.serial == "KEQ0523864"
    assert snapshot.devices["1A7E42"].target_temp == 20.0
    await asyncio.sleep(0.05)
    assert fake_cube.active == 0


async def test_fetch_sends_no_commands(fake_cube):
    await client_for(fake_cube).fetch()
    await asyncio.sleep(0.05)
    assert fake_cube.received == []


async def test_parallel_fetches_never_overlap(fake_cube):
    fake_cube.delay = 0.05
    client = client_for(fake_cube)

    await asyncio.gather(client.fetch(), client.fetch())

    assert fake_cube.connections == 2
    assert fake_cube.max_active == 1


async def test_busy_cube_raises_after_retries(fake_cube):
    fake_cube.busy = True

    with pytest.raises(CubeBusyError):
        await client_for(fake_cube, retries=2).fetch()

    assert fake_cube.connections == 3


async def test_unreachable_host_raises(monkeypatch):
    async def no_route(*args, **kwargs):
        raise OSError("Network is unreachable")

    monkeypatch.setattr(asyncio, "open_connection", no_route)
    client = MaxCubeClient("192.0.2.1", timeout=0.2, retries=0)

    with pytest.raises(CubeUnreachableError):
        await client.fetch()


async def test_set_temperature_sends_command_and_returns_result(fake_cube):
    result = await client_for(fake_cube).set_temperature("1A7EA8", 12, 18.0, Mode.MANUAL)

    assert result.accepted is True
    assert fake_cube.received == ["s:AARAAAAAGn6oDGQ="]


async def test_rejected_command_raises(fake_cube):
    fake_cube.reply = "S:64,1,00"

    with pytest.raises(CommandRejectedError):
        await client_for(fake_cube).set_temperature("1A7EA8", 12, 18.0, Mode.MANUAL)
