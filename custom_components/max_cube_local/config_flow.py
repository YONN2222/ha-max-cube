import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST
from homeassistant.core import callback

from .client.client import CubeBusyError, CubeUnreachableError, MaxCubeClient
from .client.discovery import discover
from .const import (
    CONF_LIVE_MODE,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MIN_SCAN_INTERVAL,
)


async def probe_cube(host: str) -> tuple[str | None, str | None]:
    """Connect once and return (serial, error key)."""
    client = MaxCubeClient(host, retries=1)
    try:
        snapshot = await client.fetch()
    except CubeBusyError:
        return None, "cube_busy"
    except CubeUnreachableError:
        return None, "cannot_connect"
    finally:
        await client.close()
    return snapshot.cube.serial, None


class MaxCubeConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._suggested_host: str | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return MaxCubeOptionsFlow()

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is None:
            found = await discover(timeout=2.0)
            self._suggested_host = found[0].host if found else None
        else:
            serial, error = await probe_cube(user_input[CONF_HOST])
            if error is None:
                await self.async_set_unique_id(serial)
                self._abort_if_unique_id_configured(updates={CONF_HOST: user_input[CONF_HOST]})
                return self.async_create_entry(
                    title=f"MAX! Cube {serial}", data={CONF_HOST: user_input[CONF_HOST]}
                )
            errors["base"] = error

        default = (user_input or {}).get(CONF_HOST) or self._suggested_host or vol.UNDEFINED
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_HOST, default=default): str}),
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input=None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            if entry.state is ConfigEntryState.LOADED:
                # The Cube only talks to one client, and that is us.
                await entry.runtime_data.client.close()
            serial, error = await probe_cube(user_input[CONF_HOST])
            if error is None:
                await self.async_set_unique_id(serial)
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_HOST: user_input[CONF_HOST]}
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema({vol.Required(CONF_HOST, default=entry.data[CONF_HOST]): str}),
            errors=errors,
        )


class MaxCubeOptionsFlow(OptionsFlowWithReload):
    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        current = self.config_entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        schema = vol.Schema(
            {
                vol.Required(CONF_SCAN_INTERVAL, default=current): vol.All(
                    vol.Coerce(int), vol.Range(min=MIN_SCAN_INTERVAL)
                ),
                vol.Required(
                    CONF_LIVE_MODE, default=self.config_entry.options.get(CONF_LIVE_MODE, False)
                ): bool,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
