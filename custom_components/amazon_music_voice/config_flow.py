"""Config flow: add an Echo (Alexa) or an Android phone as a target."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import (
    CONF_ENTITY_ID,
    CONF_HOST,
    CONF_NAME,
    CONF_PASSWORD,
    CONF_PORT,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector

from .const import (
    BACKEND_ALEXA,
    BACKEND_ANDROID,
    BACKEND_PC,
    CONF_BACKEND,
    CONF_DEFAULT,
    CONF_DEVICE_ID,
    CONF_ENTITY_UID,
    CONF_HELPER,
    CONF_NOTIFY_SERVICE,
    DEFAULT_PC_PORT,
    DOMAIN,
)
from .player import async_call_pc, notify_service_for_device


def clear_other_defaults(hass: HomeAssistant, keep_entry_id: str | None) -> None:
    """Only one target can be the default: untick it everywhere else."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.entry_id == keep_entry_id:
            continue
        if {**entry.data, **entry.options}.get(CONF_DEFAULT):
            hass.config_entries.async_update_entry(
                entry, options={**entry.options, CONF_DEFAULT: False}
            )


class AmazonMusicVoiceConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose how to play Amazon Music."""
        return self.async_show_menu(step_id="user", menu_options=[BACKEND_ANDROID, BACKEND_PC, BACKEND_ALEXA])

    async def async_step_alexa(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Pick an Echo media player (from Alexa Media Player)."""
        if user_input is not None:
            entity_id = user_input[CONF_ENTITY_ID]
            await self.async_set_unique_id(f"{BACKEND_ALEXA}_{entity_id}")
            self._abort_if_unique_id_configured()
            state = self.hass.states.get(entity_id)
            name = user_input.get(CONF_NAME) or (state.name if state else entity_id)
            device_id = None
            entity_uid = None
            if reg_entry := er.async_get(self.hass).async_get(entity_id):
                device_id = reg_entry.device_id
                entity_uid = reg_entry.id
            if user_input.get(CONF_DEFAULT):
                clear_other_defaults(self.hass, None)
            return self.async_create_entry(
                title=name,
                data={
                    CONF_BACKEND: BACKEND_ALEXA,
                    CONF_ENTITY_ID: entity_id,
                    CONF_ENTITY_UID: entity_uid,
                    CONF_NAME: name,
                    CONF_DEVICE_ID: device_id,
                    CONF_DEFAULT: user_input.get(CONF_DEFAULT, False),
                },
            )

        has_alexa = any(
            e.platform == "alexa_media"
            for e in er.async_get(self.hass).entities.values()
            if e.domain == "media_player"
        )
        selector_config: dict[str, Any] = {"domain": "media_player"}
        if has_alexa:
            selector_config["integration"] = "alexa_media"
        entity_selector = selector.EntitySelector(
            selector.EntitySelectorConfig(**selector_config)
        )
        return self.async_show_form(
            step_id="alexa",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ENTITY_ID): entity_selector,
                    vol.Optional(CONF_NAME): str,
                    vol.Optional(CONF_DEFAULT, default=False): bool,
                }
            ),
        )

    async def async_step_android(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Pick an Android phone with the Companion app."""
        errors: dict[str, str] = {}
        if user_input is not None:
            device_id = user_input[CONF_DEVICE_ID]
            found = notify_service_for_device(self.hass, device_id)
            if found is None:
                errors[CONF_DEVICE_ID] = "not_mobile_app"
            elif not self.hass.services.has_service("notify", found[0]):
                errors[CONF_DEVICE_ID] = "no_notify_service"
            else:
                service, device_name = found
                await self.async_set_unique_id(f"{BACKEND_ANDROID}_{device_id}")
                self._abort_if_unique_id_configured()
                name = user_input.get(CONF_NAME) or device_name
                if user_input.get(CONF_DEFAULT):
                    clear_other_defaults(self.hass, None)
                return self.async_create_entry(
                    title=name,
                    data={
                        CONF_BACKEND: BACKEND_ANDROID,
                        CONF_DEVICE_ID: device_id,
                        CONF_NOTIFY_SERVICE: service,
                        CONF_NAME: name,
                        CONF_HELPER: user_input.get(CONF_HELPER, False),
                        CONF_DEFAULT: user_input.get(CONF_DEFAULT, False),
                    },
                )

        return self.async_show_form(
            step_id="android",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DEVICE_ID): selector.DeviceSelector(
                        selector.DeviceSelectorConfig(integration="mobile_app")
                    ),
                    vol.Optional(CONF_NAME): str,
                    vol.Optional(CONF_HELPER, default=False): bool,
                    vol.Optional(CONF_DEFAULT, default=False): bool,
                }
            ),
            errors=errors,
        )

    async def async_step_pc(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Connect to the Jarvis program on a Windows PC."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = user_input[CONF_PORT]
            password = user_input[CONF_PASSWORD].strip()
            await self.async_set_unique_id(f"{BACKEND_PC}_{host}")
            self._abort_if_unique_id_configured()
            try:
                await async_call_pc(self.hass, host, port, password, {"action": "ping"})
            except HomeAssistantError as err:
                errors["base"] = "wrong_password" if "password" in str(err) else "cannot_connect"
            else:
                name = user_input.get(CONF_NAME) or "PC"
                if user_input.get(CONF_DEFAULT):
                    clear_other_defaults(self.hass, None)
                return self.async_create_entry(
                    title=name,
                    data={
                        CONF_BACKEND: BACKEND_PC,
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_PASSWORD: password,
                        CONF_NAME: name,
                        CONF_DEFAULT: user_input.get(CONF_DEFAULT, False),
                    },
                )

        given = user_input or {}
        return self.async_show_form(
            step_id="pc",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=given.get(CONF_HOST, vol.UNDEFINED)): str,
                    vol.Required(CONF_PASSWORD): selector.TextSelector(
                        selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                    ),
                    vol.Required(CONF_PORT, default=given.get(CONF_PORT, DEFAULT_PC_PORT)): cv.port,
                    vol.Optional(CONF_NAME): str,
                    vol.Optional(CONF_DEFAULT, default=False): bool,
                }
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return AmazonMusicVoiceOptionsFlow()


class AmazonMusicVoiceOptionsFlow(OptionsFlow):
    """Change name / default flag of a target."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        current = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            if user_input.get(CONF_DEFAULT):
                clear_other_defaults(self.hass, self.config_entry.entry_id)
            if user_input[CONF_NAME] != self.config_entry.title:
                self.hass.config_entries.async_update_entry(
                    self.config_entry, title=user_input[CONF_NAME]
                )
            return self.async_create_entry(data=user_input)
        fields: dict[Any, Any] = {
            vol.Required(CONF_NAME, default=current.get(CONF_NAME, self.config_entry.title)): str,
            vol.Optional(CONF_DEFAULT, default=current.get(CONF_DEFAULT, False)): bool,
        }
        if current[CONF_BACKEND] == BACKEND_ANDROID:
            fields[vol.Optional(CONF_HELPER, default=current.get(CONF_HELPER, False))] = bool
        return self.async_show_form(step_id="init", data_schema=vol.Schema(fields))
