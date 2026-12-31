from unittest.mock import AsyncMock, patch

import pytest

from custom_components.max_cube_local.client.client import MaxCubeClient
from custom_components.max_cube_local.client.models import SendResult
from tests.helpers import setup_cube

PREFIX = "number.wohnzimmer_wohnzimmer_heizung_wz_"


@pytest.fixture
def sender():
    mock = AsyncMock(return_value=SendResult(0, True, 49))
    with patch.object(MaxCubeClient, "set_temperatures", mock):
        yield mock


async def test_every_radiator_thermostat_gets_four_temperature_numbers(hass):
    patcher, _ = await setup_cube(hass)
    values = {
        key: hass.states.get(PREFIX + key).state
        for key in (
            "comfort_temperature",
            "eco_temperature",
            "maximum_temperature",
            "minimum_temperature",
        )
    }
    patcher.stop()

    assert values == {
        "comfort_temperature": "21.0",
        "eco_temperature": "17.0",
        "maximum_temperature": "30.0",
        "minimum_temperature": "5.0",
    }


async def test_wall_thermostat_has_no_temperature_numbers(hass):
    patcher, _ = await setup_cube(hass)
    states = [s for s in hass.states.async_all("number") if "wand" in s.entity_id]
    patcher.stop()

    assert states == []


async def test_changing_comfort_keeps_the_other_settings(hass, sender):
    patcher, _ = await setup_cube(hass)
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": PREFIX + "comfort_temperature", "value": 22.5},
        blocking=True,
    )
    patcher.stop()

    sender.assert_awaited_once_with("1A7E42", 22.5, 17.0, 30.0, 5.0, 0x07, 0x1E, 0x03)


async def test_numbers_allow_the_off_and_on_values(hass):
    patcher, _ = await setup_cube(hass)
    attributes = hass.states.get(PREFIX + "minimum_temperature").attributes
    patcher.stop()

    assert (attributes["min"], attributes["max"]) == (4.5, 30.5)
