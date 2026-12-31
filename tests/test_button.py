from unittest.mock import AsyncMock, patch

from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN
from homeassistant.components.button import SERVICE_PRESS
from homeassistant.const import ATTR_ENTITY_ID

from custom_components.max_cube_local.const import CONF_LIVE_MODE
from tests.helpers import setup_cube


async def test_restart_button_reboots_the_cube(hass):
    patcher, _ = await setup_cube(hass)
    state = hass.states.get("button.max_cube_keq0523864_restart")
    assert state is not None

    with patch("custom_components.max_cube_local.button.reboot_cube", AsyncMock()) as reboot:
        await hass.services.async_call(
            BUTTON_DOMAIN,
            SERVICE_PRESS,
            {ATTR_ENTITY_ID: "button.max_cube_keq0523864_restart"},
            blocking=True,
        )
    patcher.stop()

    reboot.assert_awaited_once_with("192.168.1.50", "KEQ0523864")


async def test_release_button_hangs_up(hass):
    patcher, entry = await setup_cube(hass, options={CONF_LIVE_MODE: True})

    with patch.object(entry.runtime_data.client, "close", AsyncMock()) as close:
        await hass.services.async_call(
            BUTTON_DOMAIN,
            SERVICE_PRESS,
            {ATTR_ENTITY_ID: "button.max_cube_keq0523864_free_for_the_max_app"},
            blocking=True,
        )
    patcher.stop()

    close.assert_awaited_once()
