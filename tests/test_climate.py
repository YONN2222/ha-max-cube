from datetime import datetime
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.exceptions import ServiceValidationError

from custom_components.max_cube_local.client.client import MaxCubeClient
from custom_components.max_cube_local.client.models import Mode, SendResult
from tests.helpers import setup_cube as _setup_cube

HEATER = "climate.wohnzimmer_wohnzimmer_heizung_wz"


async def setup_cube(hass, mutate=None):
    apply = (lambda snapshot: mutate(snapshot.devices["1A7E42"])) if mutate else None
    patcher, _ = await _setup_cube(hass, apply)
    return patcher


@pytest.fixture
def sender():
    mock = AsyncMock(return_value=SendResult(0, True, 49))
    with patch.object(MaxCubeClient, "set_temperature", mock):
        yield mock


def set_state(mode, target, plug=False):
    def apply(device):
        device.mode = mode
        device.target_temp = target
        device.is_plug_adapter = plug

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

    assert hass.states.get("climate.wohnzimmer_wohnzimmer_wand_wz") is not None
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

    sender.assert_awaited_once_with("1A7E42", 1, 19.5, Mode.MANUAL, None)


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

    sender.assert_awaited_once_with("1A7E42", 1, *expected, None)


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

    sender.assert_awaited_once_with("1A7E42", 1, *expected, None)


async def test_link_error_makes_entity_unavailable(hass):
    def broken(device):
        device.link_error = True

    patcher = await setup_cube(hass, broken)
    state = hass.states.get(HEATER)
    patcher.stop()

    assert state.state == "unavailable"


def set_valve(valve, mode=Mode.AUTO, target=20.0):
    def apply(device):
        device.valve_position = valve
        device.mode = mode
        device.target_temp = target
        device.current_temp = 18.0

    return apply


@pytest.mark.parametrize(
    "valve, mode, target, action",
    [
        (30, Mode.AUTO, 20.0, "heating"),
        (0, Mode.AUTO, 20.0, "idle"),
        (0, Mode.MANUAL, 4.5, "off"),
    ],
)
async def test_hvac_action_follows_valve(hass, valve, mode, target, action):
    patcher = await setup_cube(hass, set_valve(valve, mode, target))
    state = hass.states.get(HEATER)
    patcher.stop()

    assert state.attributes["hvac_action"] == action


async def test_wall_thermostat_action_uses_radiators_in_its_room(hass):
    patcher = await setup_cube(hass, set_valve(40))
    state = hass.states.get("climate.wohnzimmer_wohnzimmer_wand_wz")
    patcher.stop()

    assert state.attributes["hvac_action"] == "heating"


async def test_preset_on_sets_the_on_temperature(hass, sender):
    patcher = await setup_cube(hass, set_state(Mode.MANUAL, 20.0, plug=True))
    await hass.services.async_call(
        "climate",
        "set_preset_mode",
        {"entity_id": HEATER, "preset_mode": "on"},
        blocking=True,
    )
    patcher.stop()

    sender.assert_awaited_once_with("1A7E42", 1, 30.5, Mode.MANUAL, None)


async def test_on_temperature_is_reported_as_preset_on(hass):
    patcher = await setup_cube(hass, set_state(Mode.MANUAL, 30.5, plug=True))
    state = hass.states.get(HEATER)
    patcher.stop()

    assert state.attributes["preset_mode"] == "on"


async def test_changing_the_temperature_in_auto_mode_stays_in_auto(hass, sender):
    patcher = await setup_cube(hass, set_state(Mode.AUTO, 20.0))
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": HEATER, "temperature": 22.0}, blocking=True
    )
    state = hass.states.get(HEATER)
    patcher.stop()

    sender.assert_awaited_once_with("1A7E42", 1, 22.0, Mode.AUTO, None)
    assert (state.state, state.attributes["temperature"]) == ("auto", 22.0)


async def test_changing_the_temperature_in_boost_switches_to_manual(hass, sender):
    patcher = await setup_cube(hass, set_state(Mode.BOOST, 30.0))
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": HEATER, "temperature": 21.0}, blocking=True
    )
    patcher.stop()

    sender.assert_awaited_once_with("1A7E42", 1, 21.0, Mode.MANUAL, None)


async def test_temperature_range_comes_from_the_device(hass):
    def narrow(device):
        device.min_temp = 6.0
        device.max_temp = 25.0

    patcher = await setup_cube(hass, narrow)
    state = hass.states.get(HEATER)
    patcher.stop()

    assert (state.attributes["min_temp"], state.attributes["max_temp"]) == (6.0, 25.0)


async def test_range_stays_inside_what_home_assistant_can_show(hass):
    def wide(device):
        device.min_temp = 4.5
        device.max_temp = 30.5

    patcher = await setup_cube(hass, wide)
    state = hass.states.get(HEATER)
    patcher.stop()

    assert (state.attributes["min_temp"], state.attributes["max_temp"]) == (5.0, 30.0)


async def test_on_temperature_in_auto_mode_is_also_preset_on(hass):
    patcher = await setup_cube(hass, set_state(Mode.AUTO, 30.5, plug=True))
    state = hass.states.get(HEATER)
    patcher.stop()

    assert state.state == "auto"
    assert state.attributes["preset_mode"] == "on"


async def test_open_valve_in_a_room_that_is_warm_enough_is_idle(hass):
    def warm(device):
        device.valve_position = 16
        device.mode = Mode.AUTO
        device.target_temp = 19.5
        device.current_temp = 20.4

    patcher = await setup_cube(hass, warm)
    state = hass.states.get(HEATER)
    patcher.stop()

    assert state.attributes["hvac_action"] == "idle"


async def test_plug_adapter_has_no_current_temperature_and_heats_while_on(hass):
    def plug(device):
        device.is_plug_adapter = True
        device.mode = Mode.AUTO
        device.target_temp = 30.5
        device.current_temp = 20.0
        device.valve_position = 100

    patcher = await setup_cube(hass, plug)
    state = hass.states.get(HEATER)
    patcher.stop()

    assert state.attributes["current_temperature"] is None
    assert state.attributes["hvac_action"] == "heating"


async def test_set_vacation_sends_the_end_in_local_time(hass, sender):
    await hass.config.async_set_time_zone("Europe/Berlin")
    patcher = await setup_cube(hass)
    await hass.services.async_call(
        "max_cube_local",
        "set_vacation",
        {"entity_id": HEATER, "temperature": 17.0, "end": "2026-12-24 18:30:00"},
        blocking=True,
    )
    patcher.stop()

    args = sender.await_args.args
    assert args[:4] == ("1A7E42", 1, 17.0, Mode.VACATION)
    assert args[4].replace(tzinfo=None) == datetime(2026, 12, 24, 18, 30)


async def test_vacation_is_shown_as_away_preset_with_its_end(hass):
    def vacation(device):
        device.mode = Mode.VACATION
        device.target_temp = 17.0
        device.vacation_until = datetime(2026, 12, 24, 18, 30)

    patcher = await setup_cube(hass, vacation)
    state = hass.states.get(HEATER)
    patcher.stop()

    assert state.attributes["preset_mode"] == "away"
    assert state.attributes["vacation_until"] == "2026-12-24T18:30:00"


async def test_away_preset_needs_an_end_date(hass, sender):
    patcher = await setup_cube(hass)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "climate",
            "set_preset_mode",
            {"entity_id": HEATER, "preset_mode": "away"},
            blocking=True,
        )
    patcher.stop()

    sender.assert_not_awaited()


def with_program(device):
    device.week_program = {
        "saturday": [(360, 17.0), (1320, 21.0), (1440, 17.0)],
        "monday": [(1440, 19.0)],
    }


async def test_week_program_is_exposed_as_an_attribute(hass):
    patcher, _ = await _setup_cube(hass, lambda s: with_program(s.devices["1A7E42"]))
    state = hass.states.get(HEATER)
    patcher.stop()

    assert state.attributes["week_program"]["saturday"] == [
        {"until": "06:00", "temperature": 17.0},
        {"until": "22:00", "temperature": 21.0},
        {"until": "24:00", "temperature": 17.0},
    ]


@pytest.fixture
def program_sender():
    mock = AsyncMock(return_value=SendResult(0, True, 49))
    with patch.object(MaxCubeClient, "set_day_programs", mock):
        yield mock


PERIODS = [
    {"until": "06:00", "temperature": 17.0},
    {"until": "22:00", "temperature": 21.0},
    {"until": "24:00", "temperature": 17.0},
]


async def test_set_week_program_sends_every_chosen_day(hass, program_sender):
    patcher = await setup_cube(hass)
    await hass.services.async_call(
        "max_cube_local",
        "set_week_program",
        {"entity_id": HEATER, "days": ["monday", "friday"], "periods": PERIODS},
        blocking=True,
    )
    patcher.stop()

    expected = [(360, 17.0), (1320, 21.0), (1440, 17.0)]
    program_sender.assert_awaited_once_with("1A7E42", 1, {"monday": expected, "friday": expected})


@pytest.mark.parametrize(
    "periods",
    [
        [{"until": "06:00", "temperature": 17.0}],
        [
            {"until": "12:00", "temperature": 17.0},
            {"until": "06:00", "temperature": 19.0},
            {"until": "24:00", "temperature": 17.0},
        ],
        [{"until": "24:00", "temperature": 40.0}],
        [{"until": "06:07", "temperature": 17.0}, {"until": "24:00", "temperature": 19.0}],
    ],
)
async def test_set_week_program_rejects_a_broken_day(hass, program_sender, periods):
    patcher = await setup_cube(hass)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "max_cube_local",
            "set_week_program",
            {"entity_id": HEATER, "days": ["monday"], "periods": periods},
            blocking=True,
        )
    patcher.stop()

    program_sender.assert_not_awaited()


async def test_on_preset_is_not_offered_for_a_radiator(hass):
    patcher = await setup_cube(hass)
    modes = hass.states.get(HEATER).attributes["preset_modes"]
    patcher.stop()

    assert modes == ["eco", "comfort", "boost", "away"]


async def test_on_preset_is_offered_for_a_plug_adapter(hass):
    patcher = await setup_cube(hass, set_state(Mode.MANUAL, 20.0, plug=True))
    modes = hass.states.get(HEATER).attributes["preset_modes"]
    patcher.stop()

    assert "on" in modes
