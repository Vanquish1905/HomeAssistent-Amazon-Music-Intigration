"""Tests for playback, the service and voice commands."""

from urllib.parse import quote, unquote

import pytest
from homeassistant.components import conversation
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.amazon_music_voice import strip_spoken_suffix
from custom_components.amazon_music_voice.const import DOMAIN

ANDROID = {
    "backend": "android",
    "device_id": "phone-device-id",
    "notify_service": "mobile_app_pixel_8",
    "name": "Pixel 8",
    "default": False,
}
ALEXA = {
    "backend": "alexa",
    "entity_id": "media_player.kitchen_echo",
    "device_id": "echo-device-id",
    "name": "Kitchen Echo",
    "default": True,
}


async def _add(hass: HomeAssistant, data: dict) -> MockConfigEntry:
    if data.get("entity_id") and hass.states.get(data["entity_id"]) is None:
        hass.states.async_set(data["entity_id"], "idle")
    entry = MockConfigEntry(domain=DOMAIN, title=data["name"], data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_android_service(hass: HomeAssistant) -> None:
    calls = async_mock_service(hass, "notify", "mobile_app_pixel_8")
    await _add(hass, ANDROID)

    await hass.services.async_call(
        DOMAIN, "play", {"query": "Queen, Bohemian: Rhapsody"}, blocking=True
    )
    assert len(calls) == 1
    assert calls[0].data == {
        "message": "command_activity",
        "data": {
            "intent_action": "android.media.action.MEDIA_PLAY_FROM_SEARCH",
            "intent_package_name": "com.amazon.mp3",
            "intent_extras": "query:Queen%2C%20Bohemian%3A%20Rhapsody:String.urlencoded",
        },
    }


async def test_alexa_service_and_default(hass: HomeAssistant) -> None:
    async_mock_service(hass, "notify", "mobile_app_pixel_8")
    alexa_calls = async_mock_service(hass, "media_player", "play_media")
    await _add(hass, ANDROID)
    await _add(hass, ALEXA)

    # No target given -> default target (the Echo).
    await hass.services.async_call(DOMAIN, "play", {"query": "Thunderstruck"}, blocking=True)
    assert alexa_calls[-1].data == {
        "entity_id": "media_player.kitchen_echo",
        "media_content_id": "Thunderstruck",
        "media_content_type": "AMAZON_MUSIC",
    }


async def test_explicit_target(hass: HomeAssistant) -> None:
    phone = async_mock_service(hass, "notify", "mobile_app_pixel_8")
    async_mock_service(hass, "media_player", "play_media")
    await _add(hass, ANDROID)
    await _add(hass, ALEXA)

    await hass.services.async_call(
        DOMAIN, "play", {"query": "Adele", "target": "pixel 8"}, blocking=True
    )
    assert len(phone) == 1

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN, "play", {"query": "Adele", "target": "nope"}, blocking=True
        )


async def test_sentences_installed(hass: HomeAssistant, tmp_config_dir) -> None:
    async_mock_service(hass, "notify", "mobile_app_pixel_8")
    await _add(hass, ANDROID)
    for lang in ("en", "de"):
        assert (tmp_config_dir / "custom_sentences" / lang / "amazon_music_voice.yaml").exists()


async def test_user_edited_sentences_kept(hass: HomeAssistant, tmp_config_dir) -> None:
    custom = tmp_config_dir / "custom_sentences" / "en" / "amazon_music_voice.yaml"
    custom.parent.mkdir(parents=True)
    custom.write_text("language: en\nintents: {}\n")
    async_mock_service(hass, "notify", "mobile_app_pixel_8")
    await _add(hass, ANDROID)
    assert custom.read_text() == "language: en\nintents: {}\n"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Bohemian Rhapsody on Amazon Music", "Bohemian Rhapsody"),
        ("Thunderstruck auf Amazon Music ab", "Thunderstruck"),
        ("Thunderstruck on Amazon-Music", "Thunderstruck"),
        ("Thunderstruck on AmazonMusic", "Thunderstruck"),
        ("Hello ab", "Hello"),
        ("Hello", "Hello"),
    ],
)
def test_strip_suffix(text: str, expected: str) -> None:
    assert strip_spoken_suffix(text) == expected


async def _converse(hass: HomeAssistant, text: str, language: str, device_id=None):
    return await conversation.async_converse(
        hass, text, None, Context(), language, device_id=device_id
    )


@pytest.mark.parametrize(
    ("text", "language", "expected"),
    [
        ("play Bohemian Rhapsody", "en", "Bohemian Rhapsody"),
        ("Play Thunderstruck on Amazon Music", "en", "Thunderstruck"),
        ("play songs by Taylor Swift", "en", "Taylor Swift"),
        ("play something by Queen", "en", "Queen"),
        ("play Some Nights", "en", "Some Nights"),
        ("Spiel was von Rammstein", "de", "Rammstein"),
        ("spiel Atemlos von Helene Fischer", "de", "Atemlos von Helene Fischer"),
        ("Spiele Thunderstruck auf Amazon Music ab", "de", "Thunderstruck"),
    ],
)
async def test_voice_command(hass: HomeAssistant, text, language, expected) -> None:
    """Full Assist pipeline: spoken text -> custom sentence -> intent -> phone."""
    assert await async_setup_component(hass, "conversation", {})
    calls = async_mock_service(hass, "notify", "mobile_app_pixel_8")
    await _add(hass, ANDROID)

    result = await _converse(hass, text, language)
    assert result.response.response_type.value == "action_done", result.response.as_dict()
    assert calls[-1].data["data"]["intent_extras"] == (
        f"query:{quote(expected, safe='')}:String.urlencoded"
    )
    assert expected in result.response.speech["plain"]["speech"]


async def test_voice_routes_to_speaking_phone(hass: HomeAssistant) -> None:
    """Speaking into the phone plays on that phone even if an Echo is default."""
    assert await async_setup_component(hass, "conversation", {})
    phone = async_mock_service(hass, "notify", "mobile_app_pixel_8")
    echo = async_mock_service(hass, "media_player", "play_media")
    await _add(hass, ANDROID)
    await _add(hass, ALEXA)

    await _converse(hass, "play Hello", "en", device_id="phone-device-id")
    assert len(phone) == 1 and not echo

    await _converse(hass, "play Hello", "en")
    assert len(echo) == 1


async def test_voice_error_is_spoken(hass: HomeAssistant) -> None:
    """A failure is explained to the user, not "unexpected error"."""
    assert await async_setup_component(hass, "conversation", {})
    await _add(hass, {**ANDROID, "notify_service": "mobile_app_gone", "device_id": None})

    result = await _converse(hass, "play Hello", "en")
    speech = result.response.speech["plain"]["speech"]
    assert "unexpected" not in speech.lower()
    assert "couldn't play" in speech


async def test_sentences_removed_with_last_target(hass: HomeAssistant, tmp_config_dir) -> None:
    """Deleting the integration gives "play ..." back to Home Assistant."""
    async_mock_service(hass, "notify", "mobile_app_pixel_8")
    async_mock_service(hass, "media_player", "play_media")
    phone = await _add(hass, ANDROID)
    echo = await _add(hass, ALEXA)
    en = tmp_config_dir / "custom_sentences" / "en" / "amazon_music_voice.yaml"

    await hass.config_entries.async_remove(phone.entry_id)
    await hass.async_block_till_done()
    assert en.exists()  # the Echo still uses them

    await hass.config_entries.async_remove(echo.entry_id)
    await hass.async_block_till_done()
    assert not en.exists()


async def test_android_phone_renamed(hass: HomeAssistant) -> None:
    """Phone renamed after setup -> its new notify service is used."""
    from homeassistant.helpers import device_registry as dr

    mobile = MockConfigEntry(domain="mobile_app", data={"device_name": "Pixel 8"})
    mobile.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=mobile.entry_id, identifiers={("mobile_app", "abc")}, name="Pixel 8"
    )
    async_mock_service(hass, "notify", "mobile_app_pixel_8")
    await _add(hass, {**ANDROID, "device_id": device.id})

    hass.config_entries.async_update_entry(mobile, data={"device_name": "Colins Phone"})
    hass.services.async_remove("notify", "mobile_app_pixel_8")
    new_calls = async_mock_service(hass, "notify", "mobile_app_colins_phone")

    await hass.services.async_call(DOMAIN, "play", {"query": "Hello"}, blocking=True)
    assert len(new_calls) == 1


async def test_parallel_setup_installs_once(hass: HomeAssistant, tmp_config_dir) -> None:
    """Targets set up at the same time (HA startup) must not race on the files."""
    import asyncio
    import threading
    import time
    from unittest.mock import patch

    import custom_components.amazon_music_voice as amv

    async_mock_service(hass, "notify", "mobile_app_pixel_8")
    async_mock_service(hass, "media_player", "play_media")
    active = 0
    overlap = False
    lock = threading.Lock()
    real = amv.install_sentences

    def slow_install(config_dir):
        nonlocal active, overlap
        with lock:
            active += 1
            overlap = overlap or active > 1
        time.sleep(0.05)
        try:
            return real(config_dir)
        finally:
            with lock:
                active -= 1

    entries = []
    for data in (ANDROID, ALEXA):
        entry = MockConfigEntry(domain=DOMAIN, title=data["name"], data=data)
        entry.add_to_hass(hass)
        entries.append(entry)
    with patch.object(amv, "install_sentences", slow_install):
        await asyncio.gather(
            *(hass.config_entries.async_setup(e.entry_id) for e in entries)
        )
        await hass.async_block_till_done()
    assert not overlap


@pytest.mark.parametrize("state", [None, "unavailable"])
async def test_echo_missing_or_unavailable(hass: HomeAssistant, state) -> None:
    """Don't claim "Playing ..." when the Echo can't play."""
    assert await async_setup_component(hass, "conversation", {})
    calls = async_mock_service(hass, "media_player", "play_media")
    await _add(hass, ALEXA)
    if state is None:
        hass.states.async_remove(ALEXA["entity_id"])
    else:
        hass.states.async_set(ALEXA["entity_id"], state)

    result = await _converse(hass, "play Hello", "en")
    assert result.response.response_type.value == "error"
    assert "couldn't play" in result.response.speech["plain"]["speech"]
    assert not calls


async def test_echo_entity_renamed(hass: HomeAssistant) -> None:
    """Echo entity id renamed after setup -> still plays on it."""
    from homeassistant.helpers import entity_registry as er

    reg = er.async_get(hass)
    reg_entry = reg.async_get_or_create("media_player", "alexa_media", "echo-1",
                                        suggested_object_id="kitchen_echo")
    calls = async_mock_service(hass, "media_player", "play_media")
    await _add(hass, {**ALEXA, "entity_id": reg_entry.entity_id, "entity_uid": reg_entry.id})

    reg.async_update_entity(reg_entry.entity_id, new_entity_id="media_player.kueche")
    hass.states.async_remove(reg_entry.entity_id)
    hass.states.async_set("media_player.kueche", "idle")

    await hass.services.async_call(DOMAIN, "play", {"query": "Hello"}, blocking=True)
    assert calls[-1].data["entity_id"] == "media_player.kueche"


@pytest.mark.parametrize("query", ["1999", "7", "true", "AC/DC, Highway: Hell; 100%+"])
async def test_android_extras_always_text(hass: HomeAssistant, query) -> None:
    """Numbers/booleans/delimiters reach Amazon Music as the exact text."""
    calls = async_mock_service(hass, "notify", "mobile_app_pixel_8")
    await _add(hass, ANDROID)
    await hass.services.async_call(DOMAIN, "play", {"query": query}, blocking=True)

    extras = calls[-1].data["data"]["intent_extras"]
    name, value, kind = extras.split(":")
    assert (name, kind) == ("query", "String.urlencoded")
    assert not any(c in value for c in ",:; ")
    assert unquote(value) == query
