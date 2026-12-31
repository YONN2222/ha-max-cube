from homeassistant.const import Platform

DOMAIN = "max_cube_local"

CONF_SCAN_INTERVAL = "scan_interval"
DEFAULT_SCAN_INTERVAL = 300
MIN_SCAN_INTERVAL = 60
CONF_LIVE_MODE = "live_mode"
# The live mode only asks small questions, so it can ask more often.
LIVE_SCAN_INTERVAL = 30

PLATFORMS: list[Platform] = [
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.BINARY_SENSOR,
]
