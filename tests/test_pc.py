"""Tests for playing on a Windows PC."""

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.amazon_music_voice import split_pc
from custom_components.amazon_music_voice.const import DOMAIN

from .test_init import ANDROID, _add, _converse

URL = "http://192.168.178.67:8765/action"
PC = {
    "backend": "pc",
    "host": "192.168.178.67",
    "port": 8765,
    "password": "test-password",
    "name": "PC",
    "default": False,
}


async def _both(hass, aioclient_mock, **answer):
    assert await async_setup_component(hass, "conversation", {})
    phone = async_mock_service(hass, "notify", "mobile_app_pixel_8")
    aioclient_mock.post(URL, **(answer or {"json": {"text": "ok"}}))
    await _add(hass, {**ANDROID, "default": True})
    await _add(hass, PC)
    return phone


@pytest.mark.parametrize(
    ("text", "language", "query", "kind"),
    [
        ("play Linkin Park on my PC", "en", "Linkin Park", "song"),
        ("play Numb on the computer", "en", "Numb", "song"),
        ("play Numb on pc", "en", "Numb", "song"),
        ("play Numb on Amazon Music on my PC", "en", "Numb", "song"),
        ("play Numb on my PC on Amazon Music", "en", "Numb", "song"),
        ("play songs by Queen on my PC", "en", "Queen", "artist"),
        ("play my playlist random2 on my PC", "en", "random2", "playlist"),
        ("play my playlist random two on my PC", "en", "random 2", "playlist"),
        ("spiel Atemlos auf meinem PC", "de", "Atemlos", "song"),
        ("spiel Atemlos am PC ab", "de", "Atemlos", "song"),
        ("spiel meine Playlist random2 auf dem Computer", "de", "random2", "playlist"),
    ],
)
async def test_on_my_pc(hass: HomeAssistant, aioclient_mock, text, language, query, kind) -> None:
    phone = await _both(hass, aioclient_mock)
    result = await _converse(hass, text, language)
    assert result.response.response_type.value == "action_done", result.response.as_dict()
    _, _, data, headers = aioclient_mock.mock_calls[-1]
    assert data == {"action": "music_play", "arg": query, "kind": kind}
    assert headers["Authorization"] == "Bearer test-password"
    assert not phone
    assert "PC" in result.response.speech["plain"]["speech"]


async def test_phone_stays_default(hass: HomeAssistant, aioclient_mock) -> None:
    phone = await _both(hass, aioclient_mock)
    await _converse(hass, "play Linkin Park", "en")
    assert len(phone) == 1 and not aioclient_mock.mock_calls


async def test_video_on_pc_still_goes_to_the_ai(hass: HomeAssistant, aioclient_mock) -> None:
    phone = await _both(hass, aioclient_mock)
    result = await _converse(hass, "play a lofi video on my PC", "en")
    assert result.response.error_code.value == "no_valid_targets"
    assert not phone and not aioclient_mock.mock_calls


async def test_pause_follows_the_last_player(hass: HomeAssistant, aioclient_mock) -> None:
    phone = await _both(hass, aioclient_mock)
    await _converse(hass, "play Numb on my PC", "en")
    await _converse(hass, "pause", "en")
    assert aioclient_mock.mock_calls[-1][2] == {"action": "music_control", "arg": "pause"}
    assert not phone
    await _converse(hass, "play Numb", "en")
    await _converse(hass, "skip", "en")
    assert phone[-1].data["data"]["intent_extras"] == "command:next"
    assert len(aioclient_mock.mock_calls) == 2


@pytest.mark.parametrize(
    ("text", "language", "command"),
    [
        ("pause the music on my PC", "en", "pause"),
        ("stop on the pc", "en", "pause"),
        ("resume the music on my computer", "en", "play"),
        ("skip this song on my PC", "en", "next"),
        ("go back on my PC", "en", "previous"),
        ("stopp die Musik am PC", "de", "pause"),
        ("Musik am PC weiter", "de", "play"),
        ("nächstes Lied auf meinem PC", "de", "next"),
    ],
)
async def test_control_on_my_pc(hass: HomeAssistant, aioclient_mock, text, language, command) -> None:
    phone = await _both(hass, aioclient_mock)
    result = await _converse(hass, text, language)
    assert result.response.response_type.value == "action_done", result.response.as_dict()
    assert aioclient_mock.mock_calls[-1][2] == {"action": "music_control", "arg": command}
    assert not phone


@pytest.mark.parametrize(
    ("answer", "spoken"),
    [
        ({"exc": TimeoutError()}, "doesn't answer"),
        ({"status": 401, "json": {"text": "Wrong password"}}, "password"),
        ({"status": 422, "json": {"text": "I found no playlist called X"}}, "no playlist"),
    ],
)
async def test_pc_problem_is_spoken(hass: HomeAssistant, aioclient_mock, answer, spoken) -> None:
    await _both(hass, aioclient_mock, **answer)
    result = await _converse(hass, "play my playlist X on my PC", "en")
    assert spoken in result.response.speech["plain"]["speech"]


@pytest.mark.parametrize(
    ("answer", "error"),
    [({"exc": TimeoutError()}, "cannot_connect"), ({"status": 401, "json": {}}, "wrong_password")],
)
async def test_pc_flow(hass: HomeAssistant, aioclient_mock, answer, error) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "pc"})
    assert result["type"] is FlowResultType.FORM
    given = {"host": "192.168.178.67", "password": "test-password", "port": 8765}
    aioclient_mock.post(URL, **answer)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], given)
    assert result["errors"] == {"base": error}
    aioclient_mock.clear_requests()
    aioclient_mock.post(URL, json={"text": "ok"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], given)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["backend"] == "pc" and result["data"]["default"] is False


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Numb on my PC", ("Numb", True)),
        ("Numb", ("Numb", False)),
        ("PC Music", ("PC Music", False)),
        ("Living on the Edge", ("Living on the Edge", False)),
    ],
)
def test_split_pc(text, expected) -> None:
    assert split_pc(text) == expected
