"""Amazon Music Voice: say "play <song>" to Assist and Amazon Music plays it."""

from __future__ import annotations

import asyncio
import logging
import os
import re
from pathlib import Path

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import intent
from homeassistant.helpers.typing import ConfigType

from .const import (
    ATTR_COMMAND,
    ATTR_KIND,
    ATTR_QUERY,
    ATTR_TARGET,
    BACKEND_PC,
    COMMANDS,
    DOMAIN,
    INTENT_CONTROL,
    INTENT_PLAY,
    KIND_ARTIST,
    KIND_PLAYLIST,
    KIND_SONG,
    KINDS,
    SENTENCE_FILE,
    SENTENCE_LANGUAGES,
    SERVICE_CONTROL,
    SERVICE_PLAY,
    SLOT_COMMAND,
    SLOT_KIND,
    SLOT_QUERY,
    SLOT_WHERE,
    WHERE_PC,
)
from .player import Target, all_targets, clean_query, pick_target

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

MANAGED_MARKER = "# Managed by Amazon Music Voice"

PLAY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_QUERY): cv.string,
        vol.Optional(ATTR_KIND, default=KIND_SONG): vol.In(KINDS),
        vol.Optional(ATTR_TARGET): cv.string,
    }
)

CONTROL_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_COMMAND): vol.In(COMMANDS),
        vol.Optional(ATTR_TARGET): cv.string,
    }
)

# Words a wildcard may swallow at the end of a sentence.
_TRAILING = re.compile(
    r"\s+(?:(?:on|from|with|in|auf|von|mit|über)\s+)?amazon[\s-]*music(?:\s+ab)?$"
    r"|\s+ab$",
    re.IGNORECASE,
)

_RESPONSES = {
    "en": "Playing {query} on {target}",
    "de": "Ich spiele {query} auf {target}",
}

# Android without the helper app: the search opens, but nothing plays yet.
_OPENED_RESPONSES = {
    "en": "I opened the search for {query} on {target}. Tap play to start it",
    "de": "Ich habe die Suche nach {query} auf {target} geöffnet. Tippe auf Play",
}

_ERRORS = {
    "en": "Sorry, I couldn't play that on Amazon Music: {error}",
    "de": "Das konnte ich leider nicht auf Amazon Music abspielen: {error}",
}


def strip_spoken_suffix(query: str) -> str:
    """Remove "on Amazon Music" etc. that a wildcard may have captured."""
    return _TRAILING.sub("", query.strip())


# A wildcard may also swallow the words that say what to play, e.g. in
# "play the playlist random2 on Amazon Music".
_PLAYLIST = re.compile(
    r"^(?:(?:my|the|meine|die)\s+)?playlist\s+(.+)$"
    r"|^(?:my|the|meine|die)\s+(.+?)\s+playlist$",
    re.IGNORECASE,
)
_ARTIST = re.compile(
    r"^(?:(?:music|songs|something) by|something from"
    r"|(?:musik|lieder|was|etwas|irgendwas) von)\s+(.+)$",
    re.IGNORECASE,
)

# Speech recognition may write the playlist "random2" as "random two".
_NUMBER_WORDS = {
    "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
    "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    "eins": "1", "zwei": "2", "drei": "3", "vier": "4", "fünf": "5",
    "sechs": "6", "sieben": "7", "acht": "8", "neun": "9", "zehn": "10",
}


def split_kind(query: str, kind: str = KIND_SONG) -> tuple[str, str]:
    """Return (name, kind) for a spoken query."""
    if kind == KIND_SONG:
        if match := _PLAYLIST.match(query):
            query, kind = match[1] or match[2], KIND_PLAYLIST
        elif match := _ARTIST.match(query):
            query, kind = match[1], KIND_ARTIST
    if kind == KIND_PLAYLIST:
        start, _, last = query.rpartition(" ")
        if start and last.lower() in _NUMBER_WORDS:
            query = f"{start} {_NUMBER_WORDS[last.lower()]}"
    return query, kind


_ON_PC = re.compile(
    r"\s+(?:(?:on|from|at)\s+(?:my\s+|the\s+)?(?:pc|computer)"
    r"|(?:auf|an)\s+(?:meinem\s+|dem\s+)?(?:pc|computer|rechner)"
    r"|am\s+(?:pc|computer|rechner))(?:\s+ab)?$",
    re.IGNORECASE,
)


def split_pc(query: str) -> tuple[str, bool]:
    """Split "Numb on my PC" into ("Numb", True).

    "on Amazon Music" may come before or after it.
    """
    query = strip_spoken_suffix(query)
    name = _ON_PC.sub("", query)
    return strip_spoken_suffix(name), name != query


def _last_target(hass: HomeAssistant) -> Target | None:
    """The target that played last, so "pause" reaches the right device."""
    entry_id = hass.data.get(f"{DOMAIN}_last_target")
    return next((t for t in all_targets(hass) if t.entry_id == entry_id), None)


# "play a lofi video on my PC" or "play X on YouTube" is not meant for Amazon
# Music. These words hand the request back, so that with "Prefer handling
# commands locally" the pipeline's AI agent (e.g. Ollama) gets it instead.
_NOT_MUSIC = re.compile(
    r"\b(?:youtube|videos?|netflix|twitch|pc|computer|laptop|screen|monitor|browser"
    r"|rechner|bildschirm)\b",
    re.IGNORECASE,
)

_NOT_MUSIC_RESPONSES = {
    "en": "That doesn't sound like something for Amazon Music. "
    "Say \"on Amazon Music\" at the end to play it there.",
    "de": "Das klingt nicht nach etwas für Amazon Music. "
    "Sag am Ende \"auf Amazon Music\", um es dort abzuspielen.",
}


_SAYS_AMAZON_MUSIC = re.compile(r"\bamazon[\s-]*music\b", re.IGNORECASE)


def is_meant_for_something_else(raw_query: str, spoken_text: str | None = None) -> bool:
    """True if "play <raw_query>" is meant for YouTube, the PC, etc.

    Saying "Amazon Music" anywhere always means Amazon Music. The whole
    sentence is checked, because a sentence like "play {query} on amazon
    music" leaves that part out of the query.
    """
    if _SAYS_AMAZON_MUSIC.search(f"{spoken_text or ''} {raw_query}"):
        return False
    return bool(_NOT_MUSIC.search(raw_query))


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the service and the intent (once for all entries)."""

    async def _handle_play(call: ServiceCall) -> None:
        target = pick_target(hass, target=call.data.get(ATTR_TARGET))
        await target.async_play(hass, call.data[ATTR_QUERY], call.data[ATTR_KIND])
        hass.data[f"{DOMAIN}_last_target"] = target.entry_id

    async def _handle_control(call: ServiceCall) -> None:
        target = None if call.data.get(ATTR_TARGET) else _last_target(hass)
        target = target or pick_target(hass, target=call.data.get(ATTR_TARGET))
        await target.async_control(hass, call.data[ATTR_COMMAND])

    hass.services.async_register(DOMAIN, SERVICE_PLAY, _handle_play, schema=PLAY_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_CONTROL, _handle_control, schema=CONTROL_SCHEMA
    )
    intent.async_register(hass, AmazonMusicPlayIntent())
    intent.async_register(hass, AmazonMusicControlIntent())
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up a target and make sure the voice sentences are installed."""
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    # All targets start in parallel at boot; let only one write the files.
    async with _sentence_lock(hass):
        changed = await hass.async_add_executor_job(install_sentences, hass.config.path())
    if changed and hass.services.has_service("conversation", "reload"):
        await hass.services.async_call("conversation", "reload", blocking=False)
    return True


def _sentence_lock(hass: HomeAssistant) -> asyncio.Lock:
    """Lock shared by everything that writes the sentence files."""
    return hass.data.setdefault(f"{DOMAIN}_sentence_lock", asyncio.Lock())


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a target."""
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove our sentences when the last target is deleted.

    Otherwise "play ..." would still be routed to this integration and fail.
    """
    remaining = [
        e for e in hass.config_entries.async_entries(DOMAIN) if e.entry_id != entry.entry_id
    ]
    if remaining:
        return
    async with _sentence_lock(hass):
        removed = await hass.async_add_executor_job(remove_sentences, hass.config.path())
    if removed and hass.services.has_service("conversation", "reload"):
        await hass.services.async_call("conversation", "reload", blocking=False)


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


def install_sentences(config_dir: str) -> bool:
    """Copy bundled sentence files to <config>/custom_sentences/<lang>/.

    Files that the user edited (marker line removed) are left alone.
    Returns True if something was written.
    """
    source_root = Path(__file__).parent / "sentences"
    changed = False
    for lang in SENTENCE_LANGUAGES:
        source = source_root / lang / SENTENCE_FILE
        dest = Path(config_dir) / "custom_sentences" / lang / SENTENCE_FILE
        new = source.read_text(encoding="utf-8")
        if dest.exists():
            old = dest.read_text(encoding="utf-8")
            if not old.startswith(MANAGED_MARKER) or old == new:
                continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        # Write to a temp file and swap it in, so Assist never reads half a file.
        tmp = dest.with_suffix(".yaml.tmp")
        tmp.write_text(new, encoding="utf-8")
        os.replace(tmp, dest)
        changed = True
        _LOGGER.info("Installed Assist sentences %s", dest)
    return changed


def remove_sentences(config_dir: str) -> bool:
    """Delete sentence files we installed (not ones the user took over)."""
    removed = False
    for lang in SENTENCE_LANGUAGES:
        dest = Path(config_dir) / "custom_sentences" / lang / SENTENCE_FILE
        if dest.exists() and dest.read_text(encoding="utf-8").startswith(MANAGED_MARKER):
            dest.unlink()
            removed = True
            _LOGGER.info("Removed Assist sentences %s", dest)
    return removed


class AmazonMusicPlayIntent(intent.IntentHandler):
    """Handle "play <query>"."""

    intent_type = INTENT_PLAY
    description = "Plays a song, artist, album or playlist from Amazon Music"
    slot_schema = {
        vol.Required(SLOT_QUERY): cv.string,
        vol.Optional(SLOT_KIND): vol.In(KINDS),
    }

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        hass = intent_obj.hass
        lang = (intent_obj.language or "en").split("-")[0]
        slots = self.async_validate_slots(intent_obj.slots)
        raw_query = slots[SLOT_QUERY]["value"]
        # "on my PC" means Amazon Music on the PC, if a PC is set up here.
        pc_query, on_pc = split_pc(raw_query)
        on_pc = on_pc and any(t.backend == BACKEND_PC for t in all_targets(hass))
        if on_pc:
            raw_query = pc_query
        if is_meant_for_something_else(raw_query, getattr(intent_obj, "text_input", None)):
            # NO_VALID_TARGETS lets a pipeline with "Prefer handling commands
            # locally" pass the sentence on to its AI agent.
            response = intent_obj.create_response()
            response.async_set_error(
                intent.IntentResponseErrorCode.NO_VALID_TARGETS,
                _NOT_MUSIC_RESPONSES.get(lang, _NOT_MUSIC_RESPONSES["en"]),
            )
            return response
        try:
            query = clean_query(strip_spoken_suffix(raw_query))
            target = pick_target(
                hass,
                device_id=getattr(intent_obj, "device_id", None),
                backend=BACKEND_PC if on_pc else None,
            )
            kind = slots.get(SLOT_KIND, {}).get("value", KIND_SONG)
            query, kind = split_kind(query, kind)
            await target.async_play(hass, query, kind)
            hass.data[f"{DOMAIN}_last_target"] = target.entry_id
        except HomeAssistantError as err:
            # Return an error response with our own speech; Assist would
            # otherwise only say "An unexpected error occurred".
            _LOGGER.warning("Amazon Music Voice: %s", err)
            response = intent_obj.create_response()
            response.async_set_error(
                intent.IntentResponseErrorCode.FAILED_TO_HANDLE,
                _ERRORS.get(lang, _ERRORS["en"]).format(error=err),
            )
            return response

        response = intent_obj.create_response()
        texts = _RESPONSES if target.starts_playback else _OPENED_RESPONSES
        template = texts.get(lang, texts["en"])
        response.async_set_speech(template.format(query=query, target=target.name))
        return response


_CONTROL_RESPONSES = {
    "en": {
        "play": "Resuming the music on {target}",
        "pause": "Pausing the music on {target}",
        "next": "Next song on {target}",
        "previous": "Previous song on {target}",
    },
    "de": {
        "play": "Die Musik läuft weiter auf {target}",
        "pause": "Ich pausiere die Musik auf {target}",
        "next": "Nächstes Lied auf {target}",
        "previous": "Vorheriges Lied auf {target}",
    },
}

_CONTROL_ERRORS = {
    "en": "Sorry, I couldn't control Amazon Music: {error}",
    "de": "Ich konnte Amazon Music leider nicht steuern: {error}",
}


class AmazonMusicControlIntent(intent.IntentHandler):
    """Handle "pause the music", "next song", ..."""

    intent_type = INTENT_CONTROL
    description = "Pauses, resumes or skips the music playing in Amazon Music"
    slot_schema = {
        vol.Required(SLOT_COMMAND): vol.In(COMMANDS),
        vol.Optional(SLOT_WHERE): WHERE_PC,
    }

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        hass = intent_obj.hass
        lang = (intent_obj.language or "en").split("-")[0]
        slots = self.async_validate_slots(intent_obj.slots)
        command = slots[SLOT_COMMAND]["value"]
        response = intent_obj.create_response()
        try:
            if SLOT_WHERE in slots:
                target = pick_target(hass, backend=BACKEND_PC)
            else:
                target = _last_target(hass) or pick_target(
                    hass, device_id=getattr(intent_obj, "device_id", None)
                )
            await target.async_control(hass, command)
        except HomeAssistantError as err:
            _LOGGER.warning("Amazon Music Voice: %s", err)
            response.async_set_error(
                intent.IntentResponseErrorCode.FAILED_TO_HANDLE,
                _CONTROL_ERRORS.get(lang, _CONTROL_ERRORS["en"]).format(error=err),
            )
            return response
        texts = _CONTROL_RESPONSES.get(lang, _CONTROL_RESPONSES["en"])
        response.async_set_speech(texts[command].format(target=target.name))
        return response
