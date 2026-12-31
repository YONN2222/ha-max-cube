from unittest.mock import AsyncMock, patch

import pytest

from custom_components.max_cube_local.client.client import MaxCubeClient
from custom_components.max_cube_local.client.models import Mode, SendResult
from tests.helpers import setup_cube

SWITCH = "switch.wohnzimmer_wohnzimmer_heizung_wz_power"


@pytest.fixture
def sender():
    mock = AsyncMock(return_value=SendResult(0, True, 49))
    with patch.object(MaxCubeClient, "set_temperature", mock):
        yield mock


def plug(mode, target):
    def apply(snapshot):
        device = snapshot.devices["1A7E42"]
        device.is_plug_adapter = True
        device.mode = mode
        device.target_temp = target

    return apply


async def test_only_plug_adapters_get_a_switch(hass):
    patcher, _ = await setup_cube(hass)
    state = hass.states.get(SWITCH)
    patcher.stop()

    assert state is None


@pytest.mark.parametrize("target, expected", [(30.5, "on"), (4.5, "off"), (21.0, "on")])
async def test_switch_is_on_above_twenty_degrees(hass, target, expected):
    patcher, _ = await setup_cube(hass, plug(Mode.MANUAL, target))
    state = hass.states.get(SWITCH)
    patcher.stop()

    assert state.state == expected


async def test_turning_on_sends_the_on_temperature(hass, sender):
    patcher, _ = await setup_cube(hass, plug(Mode.MANUAL, 4.5))
    await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    patcher.stop()

    sender.assert_awaited_once_with("1A7E42", 1, 30.5, Mode.MANUAL, None)


async def test_turning_off_in_auto_mode_keeps_auto(hass, sender):
    patcher, _ = await setup_cube(hass, plug(Mode.AUTO, 30.5))
    await hass.services.async_call("switch", "turn_off", {"entity_id": SWITCH}, blocking=True)
    patcher.stop()

    sender.assert_awaited_once_with("1A7E42", 1, 4.5, Mode.AUTO, None)
