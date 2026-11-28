from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client.models import DeviceType
from .coordinator import MaxCubeConfigEntry, MaxCubeCoordinator
from .entity import MaxCubeEntity

# key, translation key, name of the value on the device, argument of the coordinator
TEMPERATURES = (
    ("comfort", "comfort_temperature", "comfort_temp", "comfort"),
    ("eco", "eco_temperature", "eco_temp", "eco"),
    ("max", "max_temperature", "max_temp", "top"),
    ("min", "min_temperature", "min_temp", "bottom"),
)
RADIATOR_THERMOSTATS = (DeviceType.HEATING_THERMOSTAT, DeviceType.HEATING_THERMOSTAT_PLUS)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MaxCubeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        MaxCubeTemperatureNumber(coordinator, rf_address, *temperature)
        for rf_address, device in coordinator.data.devices.items()
        if device.type in RADIATOR_THERMOSTATS and not device.is_plug_adapter
        for temperature in TEMPERATURES
    )


class MaxCubeTemperatureNumber(MaxCubeEntity, NumberEntity):
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_min_value = 5.0
    _attr_native_max_value = 30.0
    _attr_native_step = 0.5
    _attr_mode = NumberMode.BOX

    def __init__(
        self,
        coordinator: MaxCubeCoordinator,
        rf_address: str,
        key: str,
        translation_key: str,
        attribute: str,
        argument: str,
    ) -> None:
        super().__init__(coordinator, rf_address, key)
        self._attr_translation_key = translation_key
        self._attribute = attribute
        self._argument = argument

    @property
    def native_value(self) -> float | None:
        return getattr(self.device, self._attribute)

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_temperatures(self.rf_address, **{self._argument: value})
