"""Config flow for the Tenaga Nasional (myTNB) integration."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any
import uuid

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import NumberSelector, NumberSelectorConfig

from .api import (
    MyTNBAuthError,
    MyTNBClient,
    MyTNBConnectionError,
    MyTNBCredentialsError,
)
from .const import (
    CONF_DEVICE_ID,
    CONF_UPDATE_INTERVAL_HOURS,
    DEFAULT_UPDATE_INTERVAL_HOURS,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
    }
)

STEP_REAUTH_DATA_SCHEMA = vol.Schema({vol.Required(CONF_PASSWORD): str})


class MyTNBConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Tenaga Nasional."""

    VERSION = 2

    @staticmethod
    def async_get_options_flow(config_entry: ConfigEntry) -> MyTNBOptionsFlow:
        """Get the options flow for this handler."""
        return MyTNBOptionsFlow()

    async def _async_validate(
        self, username: str, password: str, device_id: str
    ) -> tuple[str | None, dict[str, str]]:
        """Validate credentials against IsUserAuthV4."""
        session = async_create_clientsession(self.hass)
        client = MyTNBClient(session, username, password, device_id=device_id)
        try:
            await client.async_authenticate()
            await client.async_get_accounts()
        except MyTNBCredentialsError:
            return None, {"base": "invalid_auth"}
        except (MyTNBAuthError, MyTNBConnectionError):
            return None, {"base": "cannot_connect"}
        except Exception:
            _LOGGER.exception("Unexpected exception validating MyTNB credentials")
            return None, {"base": "unknown"}
        finally:
            session.detach()
        return client.email.lower(), {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]
            device_id = str(uuid.uuid4())
            unique_email, errors = await self._async_validate(username, password, device_id)
            if not errors and unique_email:
                await self.async_set_unique_id(unique_email)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"MyTNB ({username})",
                    data={
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                        CONF_DEVICE_ID: device_id,
                    },
                )

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_DATA_SCHEMA, errors=errors
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Handle reauthentication when credentials stop working."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new password and revalidate."""
        errors: dict[str, str] = {}
        reauth_entry = self._get_reauth_entry()

        if user_input is not None:
            username = reauth_entry.data[CONF_USERNAME]
            password = user_input[CONF_PASSWORD]
            device_id = reauth_entry.data.get(CONF_DEVICE_ID) or str(uuid.uuid4())
            _, errors = await self._async_validate(username, password, device_id)
            if not errors:
                return self.async_update_reload_and_abort(
                    reauth_entry,
                    data={**reauth_entry.data, CONF_PASSWORD: password, CONF_DEVICE_ID: device_id},
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=STEP_REAUTH_DATA_SCHEMA,
            description_placeholders={CONF_USERNAME: reauth_entry.data[CONF_USERNAME]},
            errors=errors,
        )


class MyTNBOptionsFlow(OptionsFlow):
    """Handle options for the Tenaga Nasional integration."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user adjust the polling interval."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        current = self.config_entry.options.get(
            CONF_UPDATE_INTERVAL_HOURS, DEFAULT_UPDATE_INTERVAL_HOURS
        )
        schema = vol.Schema(
            {
                vol.Required(CONF_UPDATE_INTERVAL_HOURS, default=current): NumberSelector(
                    NumberSelectorConfig(min=1, max=24, step=1)
                )
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
