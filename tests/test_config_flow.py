"""Tests for the config flow."""

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.amazon_music_voice.const import DOMAIN


async def _phone(hass: HomeAssistant) -> str:
    mobile = MockConfigEntry(domain="mobile_app", data={"device_name": "Pixel 8"})
    mobile.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=mobile.entry_id,
        identifiers={("mobile_app", "abc")},
        name="Pixel 8",
    )
    return device.id


async def test_android_flow(hass: HomeAssistant) -> None:
    device_id = await _phone(hass)
    async_mock_service(hass, "notify", "mobile_app_pixel_8")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "android"}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"device_id": device_id, "default": True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Pixel 8"
    assert result["data"]["notify_service"] == "mobile_app_pixel_8"
    assert result["data"]["device_id"] == device_id
    assert result["data"]["default"] is True


async def test_android_flow_no_notify(hass: HomeAssistant) -> None:
    device_id = await _phone(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "android"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"device_id": device_id}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"device_id": "no_notify_service"}


async def test_alexa_flow(hass: HomeAssistant) -> None:
    hass.states.async_set("media_player.kitchen_echo", "idle", {"friendly_name": "Kitchen Echo"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "alexa"}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"entity_id": "media_player.kitchen_echo"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Kitchen Echo"
    assert result["data"]["backend"] == "alexa"


async def test_options_rename_and_single_default(hass: HomeAssistant) -> None:
    """Options rename the target and move the default to it."""
    async_mock_service(hass, "notify", "mobile_app_pixel_8")
    first = MockConfigEntry(
        domain=DOMAIN, title="Echo",
        data={"backend": "alexa", "entity_id": "media_player.echo", "name": "Echo", "default": True},
    )
    second = MockConfigEntry(
        domain=DOMAIN, title="Pixel 8",
        data={"backend": "android", "notify_service": "mobile_app_pixel_8",
              "device_id": None, "name": "Pixel 8", "default": False},
    )
    for entry in (first, second):
        entry.add_to_hass(hass)
        await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(second.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"name": "My Phone", "default": True}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert second.title == "My Phone"
    assert first.options["default"] is False

    from custom_components.amazon_music_voice.player import pick_target
    target = pick_target(hass)
    assert target.name == "My Phone"
