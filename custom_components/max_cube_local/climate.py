from datetime import datetime
from typing import Any

import voluptuous as vol
from homeassistant.components.climate import (
    PRESET_BOOST,
    PRESET_COMFORT,
    PRESET_ECO,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .client.models import DeviceType, Mode
from .coordinator import MaxCubeConfigEntry, MaxCubeCoordinator
from .entity import MaxCubeEntity

RADIATORS = (DeviceType.HEATING_THERMOSTAT, DeviceType.HEATING_THERMOSTAT_PLUS)
THERMOSTATS = (*RADIATORS, DeviceType.WALL_THERMOSTAT)

# The Cube reports these two setpoints for "off" and "on" instead of a temperature.
OFF_TEMP = 4.5
ON_TEMP = 30.5
# Home Assistant shows 5 to 30 degrees, the two values above stand for off and on.
LOWEST_TEMP = 5.0
HIGHEST_TEMP = 30.0
PRESET_ON = "on"
PRESET_AWAY = "away"
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MaxCubeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        "set_vacation",
        {
            vol.Required(ATTR_TEMPERATURE): vol.All(
                vol.Coerce(float), vol.Range(min=LOWEST_TEMP, max=HIGHEST_TEMP)
            ),
            vol.Required("end"): cv.datetime,
        },
        "async_set_vacation",
    )
    platform.async_register_entity_service(
        "set_week_program",
        {
            vol.Required("days"): vol.All(cv.ensure_list, [vol.In(WEEKDAYS)], vol.Length(min=1)),
            vol.Required("periods"): vol.All(
                cv.ensure_list,
                [
                    {
                        vol.Required("until"): cv.string,
                        vol.Required("temperature"): vol.Coerce(float),
                    }
                ],
                vol.Length(min=1, max=13),
            ),
        },
        "async_set_week_program",
    )
    async_add_entities(
        MaxCubeClimate(coordinator, rf_address)
        for rf_address, device in coordinator.data.devices.items()
        if device.type in THERMOSTATS
    )


# Newer Home Assistant versions want native_* attributes, older ones do not know them.
NATIVE_TEMPERATURES = hasattr(ClimateEntity, "native_current_temperature")


class MaxCubeClimate(MaxCubeEntity, ClimateEntity):
    _attr_name = None
    _attr_target_temperature_step = 0.5
    _attr_hvac_modes = [HVACMode.AUTO, HVACMode.HEAT, HVACMode.OFF]

    @property
    def preset_modes(self) -> list[str]:
        modes = [PRESET_ECO, PRESET_COMFORT, PRESET_BOOST, PRESET_AWAY]
        # Target 30.5 only makes sense for a plug adapter, a radiator would open fully.
        device = self.device
        return [*modes, PRESET_ON] if device and device.is_plug_adapter else modes

    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_OFF
        | ClimateEntityFeature.TURN_ON
    )

    def __init__(self, coordinator: MaxCubeCoordinator, rf_address: str) -> None:
        super().__init__(coordinator, rf_address, "climate")

    @property
    def available(self) -> bool:
        return super().available and not self.device.link_error

    @property
    def min_temp(self) -> float:
        device = self.device
        return max((device and device.min_temp) or LOWEST_TEMP, LOWEST_TEMP)

    @property
    def max_temp(self) -> float:
        device = self.device
        return min((device and device.max_temp) or HIGHEST_TEMP, HIGHEST_TEMP)

    def _current_temperature(self) -> float | None:
        device = self.device
        return None if device.is_plug_adapter else device.current_temp

    def _target_temperature(self) -> float | None:
        target = self.device.target_temp
        if target is None:
            return None
        return min(max(target, self.min_temp), self.max_temp)

    if NATIVE_TEMPERATURES:
        _attr_native_temperature_unit = UnitOfTemperature.CELSIUS

        @property
        def native_current_temperature(self) -> float | None:
            return self._current_temperature()

        @property
        def native_target_temperature(self) -> float | None:
            return self._target_temperature()

    else:
        _attr_temperature_unit = UnitOfTemperature.CELSIUS

        @property
        def current_temperature(self) -> float | None:
            return self._current_temperature()

        @property
        def target_temperature(self) -> float | None:
            return self._target_temperature()

    @property
    def hvac_mode(self) -> HVACMode:
        device = self.device
        if device.mode is Mode.AUTO:
            return HVACMode.AUTO
        if device.target_temp == OFF_TEMP:
            return HVACMode.OFF
        return HVACMode.HEAT

    @property
    def hvac_action(self) -> HVACAction:
        device = self.device
        warm_enough = (
            not device.is_plug_adapter
            and device.current_temp is not None
            and device.target_temp is not None
            and device.current_temp >= device.target_temp
        )
        if self._valve_open() and not warm_enough:
            return HVACAction.HEATING
        return HVACAction.OFF if self.hvac_mode is HVACMode.OFF else HVACAction.IDLE

    def _valve_open(self) -> bool:
        device = self.device
        if device.type is not DeviceType.WALL_THERMOSTAT:
            return bool(device.valve_position)
        return any(
            other.valve_position
            for other in self.coordinator.data.devices.values()
            if other.room_id == device.room_id and other.type in RADIATORS
        )

    @property
    def preset_mode(self) -> str | None:
        device = self.device
        if device.mode is Mode.BOOST:
            return PRESET_BOOST
        if device.mode is Mode.VACATION:
            return PRESET_AWAY
        if (
            device.is_plug_adapter
            and device.target_temp == ON_TEMP
            and device.mode in (Mode.MANUAL, Mode.AUTO)
        ):
            return PRESET_ON
        if device.mode is not Mode.MANUAL:
            return None
        if device.target_temp == device.eco_temp:
            return PRESET_ECO
        if device.target_temp == device.comfort_temp:
            return PRESET_COMFORT
        return None

    async def async_set_temperature(self, **kwargs) -> None:
        # In auto mode the change holds until the next switching time of the weekly program.
        mode = Mode.AUTO if self.device.mode is Mode.AUTO else Mode.MANUAL
        await self._send(kwargs[ATTR_TEMPERATURE], mode)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode is HVACMode.AUTO:
            await self._send(0.0, Mode.AUTO)
        elif hvac_mode is HVACMode.OFF:
            await self._send(OFF_TEMP, Mode.MANUAL)
        else:
            target = self.device.target_temp
            if target is None or target == OFF_TEMP:
                target = self.device.comfort_temp or 20.0
            await self._send(target, Mode.MANUAL)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attributes: dict[str, Any] = {}
        if until := self.device.vacation_until:
            attributes["vacation_until"] = until.isoformat()
        if program := self.device.week_program:
            attributes["week_program"] = {
                day: [
                    {"until": f"{end // 60:02d}:{end % 60:02d}", "temperature": temp}
                    for end, temp in periods
                ]
                for day, periods in program.items()
            }
        return attributes

    async def async_set_week_program(self, days: list[str], periods: list[dict[str, Any]]) -> None:
        parsed = _parse_periods(periods)
        device = self.device
        await self.coordinator.async_set_day_programs(
            device.rf_address, {day: parsed for day in dict.fromkeys(days)}
        )

    async def async_set_vacation(self, temperature: float, end: datetime) -> None:
        local_end = dt_util.as_local(end)
        device = self.device
        await self.coordinator.async_set_temperature(
            device.rf_address, device.room_id or 0, temperature, Mode.VACATION, local_end
        )

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        if preset_mode == PRESET_AWAY:
            raise ServiceValidationError(
                "The away preset needs an end date, use the max_cube_local.set_vacation action"
            )
        if preset_mode == PRESET_BOOST:
            await self._send(0.0, Mode.BOOST)
            return
        if preset_mode == PRESET_ON:
            await self._send(ON_TEMP, Mode.MANUAL)
            return
        temp = self.device.eco_temp if preset_mode == PRESET_ECO else self.device.comfort_temp
        if temp is None:
            raise ServiceValidationError(f"The {preset_mode} temperature is not known yet")
        await self._send(temp, Mode.MANUAL)

    async def _send(self, temp: float, mode: Mode) -> None:
        device = self.device
        await self.coordinator.async_set_temperature(
            device.rf_address, device.room_id or 0, temp, mode
        )


def _parse_periods(periods: list[dict[str, Any]]) -> list[tuple[int, float]]:
    """Turn "until" times into minutes, checking what the thermostat can store."""
    parsed: list[tuple[int, float]] = []
    previous = 0
    for period in periods:
        try:
            hours, minutes = (int(part) for part in period["until"].split(":"))
        except ValueError as err:
            raise ServiceValidationError(f"Unknown time {period['until']}, use HH:MM") from err
        end = hours * 60 + minutes
        temp = period["temperature"]
        if end % 5 or end <= previous or end > 24 * 60:
            raise ServiceValidationError(
                f"The time {period['until']} must be a multiple of 5 minutes, later than the "
                "one before and not after 24:00"
            )
        if not 4.5 <= temp <= 30.5 or temp * 2 % 1:
            raise ServiceValidationError(f"{temp} is not a temperature in half degree steps")
        parsed.append((end, temp))
        previous = end
    if previous != 24 * 60:
        raise ServiceValidationError("The last period has to end at 24:00")
    return parsed
