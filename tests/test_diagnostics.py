import json

from custom_components.max_cube_local.diagnostics import async_get_config_entry_diagnostics
from tests.helpers import setup_cube


async def test_diagnostics_hide_private_values_but_keep_device_info(hass):
    patcher, entry = await setup_cube(hass)
    patcher.stop()

    data = await async_get_config_entry_diagnostics(hass, entry)
    dumped = json.dumps(data)

    for private in ("192.168.1.50", "KEQ0523864", "KEQ0000001", "Heizung WZ", "Wohnzimmer"):
        assert private not in dumped

    radiator = data["devices"]["1A7E42"]
    assert radiator["type"] == "HEATING_THERMOSTAT"
    assert radiator["mode"] == "MANUAL"
    assert radiator["target_temp"] == 20.0
    assert data["cube"]["firmware"] == "1.1.3"
