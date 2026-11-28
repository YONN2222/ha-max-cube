from unittest.mock import AsyncMock, patch

import pytest

from custom_components.max_cube_local.client.client import MaxCubeClient
from custom_components.max_cube_local.client.models import Mode, SendResult
from tests.helpers import setup_cube as _setup_cube

HEATER = "climate.heizung_wz"


async def setup_cube(hass, mutate=None):
    apply = (lambda snapshot: mutate(snapshot.devices["1A7E42"])) if mutate else None
    patcher, _ = await _setup_cube(hass, apply)
    return patcher


@pytest.fixture
def sender():
    mock = AsyncMock(return_value=SendResult(0, True, 49))
    with patch.object(MaxCubeClient, "set_temperature", mock):
        yield mock


def set_state(mode, target):
    def apply(device):
        device.mode = mode
        device.target_temp = target

    return apply


@pytest.mark.parametrize(
    "mode, target, hvac, shown",
    [
        (Mode.AUTO, 20.0, "auto", 20.0),
        (Mode.MANUAL, 20.0, "heat", 20.0),
        (Mode.MANUAL, 4.5, "off", 5.0),
        (Mode.MANUAL, 30.5, "heat", 30.0),
        (Mode.AUTO, 4.5, "auto", 5.0),
    ],
)
async def test_hvac_mode_and_target_mapping(hass, mode, target, hvac, shown):
    patcher = await setup_cube(hass, set_state(mode, target))
    state = hass.states.get(HEATER)
    patcher.stop()

    assert state.state == hvac
    assert state.attributes["temperature"] == shown
    assert state.attributes["current_temperature"] == 21.5


async def test_climate_only_for_thermostats(hass):
    patcher = await setup_cube(hass)
    patcher.stop()

    assert hass.states.get("climate.wand_wz") is not None
    assert hass.states.get("climate.fenster_bad") is None
    assert hass.states.get("climate.eco_taster") is None


@pytest.mark.parametrize(
    "mode, target, preset",
    [
        (Mode.MANUAL, 17.0, "eco"),
        (Mode.MANUAL, 21.0, "comfort"),
        (Mode.BOOST, 30.0, "boost"),
        (Mode.MANUAL, 19.0, None),
    ],
)
async def test_preset_is_derived_from_state(hass, mode, target, preset):
    patcher = await setup_cube(hass, set_state(mode, target))
    state = hass.states.get(HEATER)
    patcher.stop()

    assert state.attributes["preset_mode"] == preset


async def test_set_temperature_uses_manual_mode(hass, sender):
    patcher = await setup_cube(hass)
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": HEATER, "temperature": 19.5}, blocking=True
    )
    patcher.stop()

    sender.assert_awaited_once_with("1A7E42", 1, 19.5, Mode.MANUAL)


@pytest.mark.parametrize(
    "hvac, expected",
    [("off", (4.5, Mode.MANUAL)), ("auto", (0.0, Mode.AUTO)), ("heat", (20.0, Mode.MANUAL))],
)
async def test_set_hvac_mode(hass, sender, hvac, expected):
    patcher = await setup_cube(hass)
    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": HEATER, "hvac_mode": hvac}, blocking=True
    )
    patcher.stop()

    sender.assert_awaited_once_with("1A7E42", 1, *expected)


@pytest.mark.parametrize(
    "preset, expected",
    [("eco", (17.0, Mode.MANUAL)), ("comfort", (21.0, Mode.MANUAL)), ("boost", (0.0, Mode.BOOST))],
)
async def test_set_preset_mode(hass, sender, preset, expected):
    patcher = await setup_cube(hass)
    await hass.services.async_call(
        "climate", "set_preset_mode", {"entity_id": HEATER, "preset_mode": preset}, blocking=True
    )
    patcher.stop()

    sender.assert_awaited_once_with("1A7E42", 1, *expected)


async def test_link_error_makes_entity_unavailable(hass):
    def broken(device):
        device.link_error = True

    patcher = await setup_cube(hass, broken)
    state = hass.states.get(HEATER)
    patcher.stop()

    assert state.state == "unavailable"
