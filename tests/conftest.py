from unittest.mock import patch

import pytest

from tests.fake_cube import FakeCube


@pytest.fixture
async def fake_cube(socket_enabled):
    cube = FakeCube()
    await cube.start()
    yield cube
    await cube.stop()


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def no_follow_up_polls():
    with patch("custom_components.max_cube_local.coordinator.FOLLOW_UP_DELAYS", ()):
        yield
