import copy

from homeassistant.helpers import device_registry as dr

from custom_components.max_cube_local.client.models import Mode
from tests.helpers import setup_cube


def fill_in(snapshot):
    snapshot.devices["1A7EA8"].current_temp = 21.5
    snapshot.devices["1A9999"].window_open = True
    snapshot.devices["1AAAAA"].mode = Mode.MANUAL
    snapshot.devices["1AAAAA"].battery_low = True


async def test_radiator_entities(hass):
    patcher, _ = await setup_cube(hass)
    patcher.stop()

    assert hass.states.get("sensor.wohnzimmer_wohnzimmer_heizung_wz_valve_position").state == "14"
    assert hass.states.get("binary_sensor.wohnzimmer_wohnzimmer_heizung_wz_battery").state == "off"
    assert (
        hass.states.get("binary_sensor.wohnzimmer_wohnzimmer_heizung_wz_link_problem").state
        == "off"
    )


async def test_wall_thermostat_gets_temperature_sensor(hass):
    patcher, _ = await setup_cube(hass, fill_in)
    patcher.stop()

    assert hass.states.get("sensor.wohnzimmer_wohnzimmer_wand_wz_temperature").state == "21.5"
    assert hass.states.get("sensor.wohnzimmer_wohnzimmer_wand_wz_valve_position") is None


async def test_shutter_contact_entities(hass):
    patcher, _ = await setup_cube(hass, fill_in)
    patcher.stop()

    assert hass.states.get("binary_sensor.bad_fenster_bad_window").state == "on"
    assert hass.states.get("binary_sensor.bad_fenster_bad_battery").state == "off"


async def test_eco_button_entities(hass):
    patcher, _ = await setup_cube(hass, fill_in)
    patcher.stop()

    assert hass.states.get("binary_sensor.eco_taster_eco_mode").state == "on"
    assert hass.states.get("binary_sensor.eco_taster_battery").state == "on"


async def test_cube_diagnostics(hass):
    patcher, _ = await setup_cube(hass)
    patcher.stop()

    assert hass.states.get("sensor.max_cube_keq0523864_firmware").state == "1.1.3"
    assert hass.states.get("sensor.max_cube_keq0523864_radio_duty_cycle").state == "0"
    assert hass.states.get("sensor.max_cube_keq0523864_free_command_slots").state == "50"


async def test_device_missing_after_update_becomes_unavailable(hass):
    patcher, entry = await setup_cube(hass)
    coordinator = entry.runtime_data

    smaller = copy.deepcopy(coordinator.data)
    del smaller.devices["1A7E42"]
    coordinator.async_set_updated_data(smaller)
    await hass.async_block_till_done()
    patcher.stop()

    assert (
        hass.states.get("sensor.wohnzimmer_wohnzimmer_heizung_wz_valve_position").state
        == "unavailable"
    )
    assert hass.states.get("climate.wohnzimmer_wohnzimmer_heizung_wz").state == "unavailable"


async def test_device_names_start_with_the_room(hass):
    patcher, entry = await setup_cube(hass)
    patcher.stop()

    registry = dr.async_get(hass)
    names = {device.name for device in dr.async_entries_for_config_entry(registry, entry.entry_id)}
    assert "Wohnzimmer Heizung WZ" in names
    assert "Bad Fenster Bad" not in names
    assert "Fenster Bad" in names
    assert "Eco Taster" in names
