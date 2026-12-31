from unittest.mock import AsyncMock, patch

from homeassistant.const import CONF_HOST
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.max_cube_local.client.client import MaxCubeClient
from custom_components.max_cube_local.client.protocol import parse_lines
from custom_components.max_cube_local.const import DOMAIN
from tests.fake_cube import CANNED_LINES


async def setup_cube(hass, mutate=None, options=None):
    """Set the integration up against canned data. Returns (patcher, entry)."""
    snapshot = parse_lines(CANNED_LINES)
    if mutate:
        mutate(snapshot)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="KEQ0523864",
        data={CONF_HOST: "192.168.1.50"},
        options=options or {},
    )
    entry.add_to_hass(hass)
    patcher = patch.object(MaxCubeClient, "fetch", AsyncMock(return_value=snapshot))
    patcher.start()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return patcher, entry
