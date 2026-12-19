"""Tests for playback, the service and voice commands."""

from urllib.parse import quote, unquote

import pytest
from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntryState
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
    "helper": True,
    "default": False,
}


def _extras(query: str, kind: str = "song") -> str:
    text = quote(query, safe="")
    name = {"song": "title"}.get(kind, kind)
    focus = {"song": "audio"}.get(kind, kind)
    return (
        f"query:{text}:String.urlencoded,android.intent.extra.{name}:{text}:String.urlencoded,"
        f"android.intent.extra.focus:vnd.android.cursor.item/{focus}"
    )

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
        "message": "command_broadcast_intent",
        "data": {
            "intent_action": "de.homemusic.playsearch.PLAY",
            "intent_package_name": "de.homemusic.playsearch",
            "intent_class_name": "de.homemusic.playsearch.PlayReceiver",
            "intent_extras": _extras("Queen, Bohemian: Rhapsody"),
            "ttl": 0,
            "priority": "high",
        },
    }


@pytest.mark.parametrize(
    ("language", "text", "speech"),
    [("en", "play Queen", "I opened the search"), ("de", "spiel Queen", "Ich habe die Suche")],
)
async def test_android_without_helper_opens_search(hass, language, text, speech) -> None:
    """Without the helper app Assist must not claim that music is playing."""
    assert await async_setup_component(hass, "conversation", {})
    hass.config.country = "DE"
    calls = async_mock_service(hass, "notify", "mobile_app_pixel_8")
    await _add(hass, {k: v for k, v in ANDROID.items() if k != "helper"})

    result = await _converse(hass, text, language)
    assert result.response.speech["plain"]["speech"].startswith(speech)
    assert calls[-1].data["message"] == "command_activity"
    assert calls[-1].data["data"]["intent_uri"] == "https://music.amazon.de/search/Queen"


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
    ("text", "language", "expected", "kind"),
    [
        ("play Bohemian Rhapsody", "en", "Bohemian Rhapsody", "song"),
        ("Play Thunderstruck on Amazon Music", "en", "Thunderstruck", "song"),
        ("play songs by Taylor Swift", "en", "Taylor Swift", "artist"),
        ("play something by Queen", "en", "Queen", "artist"),
        ("play Some Nights", "en", "Some Nights", "song"),
        ("play my playlist random2", "en", "random2", "playlist"),
        ("play playlist random2", "en", "random2", "playlist"),
        ("play the playlist random2 on Amazon Music", "en", "random2", "playlist"),
        ("play my random2 playlist", "en", "random2", "playlist"),
        ("play my playlist random two", "en", "random 2", "playlist"),
        ("play songs by Queen on Amazon Music", "en", "Queen", "artist"),
        ("start my playlist deep house", "en", "deep house", "playlist"),
        ("Spiel was von Rammstein", "de", "Rammstein", "artist"),
        ("spiel Atemlos von Helene Fischer", "de", "Atemlos von Helene Fischer", "song"),
        ("Spiele Thunderstruck auf Amazon Music ab", "de", "Thunderstruck", "song"),
        ("spiel meine Playlist random2", "de", "random2", "playlist"),
        ("spiele die Playlist random2 ab", "de", "random2", "playlist"),
        ("spiel meine Playlist random zwei", "de", "random 2", "playlist"),
        ("spiel meine Playlist random2 auf Amazon Music", "de", "random2", "playlist"),
        ("spiel meine random2 Playlist", "de", "random2", "playlist"),
    ],
)
async def test_voice_command(hass: HomeAssistant, text, language, expected, kind) -> None:
    """Full Assist pipeline: spoken text -> custom sentence -> intent -> phone."""
    assert await async_setup_component(hass, "conversation", {})
    calls = async_mock_service(hass, "notify", "mobile_app_pixel_8")
    await _add(hass, ANDROID)

    result = await _converse(hass, text, language)
    assert result.response.response_type.value == "action_done", result.response.as_dict()
    assert calls[-1].data["data"]["intent_extras"] == _extras(expected, kind)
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
        # Like at startup: setting up the integration sets up all its entries.
        assert await async_setup_component(hass, DOMAIN, {})
        await hass.async_block_till_done()
    assert all(entry.state is ConfigEntryState.LOADED for entry in entries)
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
    assert extras == _extras(query)
    name, value, kind = extras.split(",")[0].split(":")
    assert (name, kind) == ("query", "String.urlencoded")
    assert not any(c in value for c in ",:; ")
    assert unquote(value) == query


async def test_android_control_with_helper(hass: HomeAssistant) -> None:
    calls = async_mock_service(hass, "notify", "mobile_app_pixel_8")
    await _add(hass, ANDROID)

    await hass.services.async_call(DOMAIN, "control", {"command": "next"}, blocking=True)
    assert calls[-1].data == {
        "message": "command_broadcast_intent",
        "data": {
            "intent_action": "de.homemusic.playsearch.CONTROL",
            "intent_package_name": "de.homemusic.playsearch",
            "intent_class_name": "de.homemusic.playsearch.PlayReceiver",
            "intent_extras": "command:next",
            "ttl": 0,
            "priority": "high",
        },
    }


async def test_android_control_service(hass: HomeAssistant) -> None:
    calls = async_mock_service(hass, "notify", "mobile_app_pixel_8")
    await _add(hass, {**ANDROID, "helper": False})

    await hass.services.async_call(DOMAIN, "control", {"command": "pause"}, blocking=True)
    assert calls[-1].data == {
        "message": "command_media",
        "data": {
            "media_command": "pause",
            "media_package_name": "com.amazon.mp3",
            "ttl": 0,
            "priority": "high",
        },
    }


@pytest.mark.parametrize(
    ("command", "service"),
    [
        ("play", "media_play"),
        ("pause", "media_pause"),
        ("next", "media_next_track"),
        ("previous", "media_previous_track"),
    ],
)
async def test_alexa_control_service(hass: HomeAssistant, command, service) -> None:
    calls = async_mock_service(hass, "media_player", service)
    await _add(hass, ALEXA)

    await hass.services.async_call(DOMAIN, "control", {"command": command}, blocking=True)
    assert calls[-1].data == {"entity_id": "media_player.kitchen_echo"}


async def test_control_unknown_command_rejected(hass: HomeAssistant) -> None:
    async_mock_service(hass, "notify", "mobile_app_pixel_8")
    await _add(hass, ANDROID)
    with pytest.raises(Exception):
        await hass.services.async_call(DOMAIN, "control", {"command": "explode"}, blocking=True)


@pytest.mark.parametrize(
    ("text", "language", "command"),
    [
        ("pause the music", "en", "pause"),
        ("stop music", "en", "pause"),
        ("resume the music", "en", "play"),
        ("next song", "en", "next"),
        ("skip this song", "en", "next"),
        ("previous track", "en", "previous"),
        ("pausiere die Musik", "de", "pause"),
        ("Musik weiter", "de", "play"),
        ("nächstes Lied", "de", "next"),
        ("vorheriges Lied", "de", "previous"),
        ("pause", "en", "pause"),
        ("pause it", "en", "pause"),
        ("skip", "en", "next"),
        ("skip this", "en", "next"),
        ("next", "en", "next"),
        ("play the next song", "en", "next"),
        ("go back", "en", "previous"),
        ("play the previous song", "en", "previous"),
        ("play the last song", "en", "previous"),
        ("pausieren", "de", "pause"),
        ("spiel weiter", "de", "play"),
        ("überspringen", "de", "next"),
        ("spiel das nächste Lied", "de", "next"),
        ("zurück", "de", "previous"),
        ("ein Lied zurück", "de", "previous"),
        ("spiel den letzten Song", "de", "previous"),
    ],
)
async def test_voice_control(hass: HomeAssistant, text, language, command) -> None:
    """ "pause the music" etc. reaches the helper app on the phone."""
    assert await async_setup_component(hass, "conversation", {})
    calls = async_mock_service(hass, "notify", "mobile_app_pixel_8")
    await _add(hass, ANDROID)

    result = await _converse(hass, text, language)
    assert result.response.response_type.value == "action_done", result.response.as_dict()
    assert calls[-1].data["message"] == "command_broadcast_intent"
    assert calls[-1].data["data"]["intent_extras"] == f"command:{command}"


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("play a lofi hip hop video on my PC", "en"),
        ("play Fireship on YouTube", "en"),
        ("spiel ein Video auf dem Rechner", "de"),
    ],
)
async def test_not_music_is_handed_back(hass: HomeAssistant, text, language) -> None:
    """YouTube/PC requests are left for the AI agent, not played on Amazon Music.

    NO_VALID_TARGETS is what lets a "prefer local" pipeline fall through.
    """
    assert await async_setup_component(hass, "conversation", {})
    calls = async_mock_service(hass, "notify", "mobile_app_pixel_8")
    await _add(hass, ANDROID)

    result = await _converse(hass, text, language)
    assert result.response.response_type.value == "error"
    assert result.response.error_code.value == "no_valid_targets"
    assert not calls


async def test_on_amazon_music_always_plays(hass: HomeAssistant) -> None:
    """Saying "on Amazon Music" wins even if the title has a video word."""
    assert await async_setup_component(hass, "conversation", {})
    calls = async_mock_service(hass, "notify", "mobile_app_pixel_8")
    await _add(hass, ANDROID)

    result = await _converse(hass, "play Video Killed the Radio Star on Amazon Music", "en")
    assert result.response.response_type.value == "action_done", result.response.as_dict()
    assert calls[-1].data["data"]["intent_extras"] == _extras("Video Killed the Radio Star")


@pytest.mark.parametrize(
    ("query", "spoken", "expected"),
    [
        ("a lofi hip hop video on my PC", "play a lofi hip hop video on my PC", True),
        ("Fireship on YouTube", "play Fireship on YouTube", True),
        ("ein Video auf dem Rechner", "spiel ein Video auf dem Rechner", True),
        ("Bohemian Rhapsody", "play Bohemian Rhapsody", False),
        ("Pictures of You", "play Pictures of You", False),
        # The sentence "play {query} on amazon music" leaves the suffix out of the query.
        ("Video Killed the Radio Star", "play Video Killed the Radio Star on Amazon Music", False),
        ("Video Killed the Radio Star", None, True),
    ],
)
def test_meant_for_something_else(query, spoken, expected) -> None:
    from custom_components.amazon_music_voice import is_meant_for_something_else

    assert is_meant_for_something_else(query, spoken) is expected
