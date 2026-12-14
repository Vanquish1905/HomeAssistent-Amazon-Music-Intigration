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
    ATTR_QUERY,
    ATTR_TARGET,
    DOMAIN,
    INTENT_PLAY,
    SENTENCE_FILE,
    SENTENCE_LANGUAGES,
    SERVICE_PLAY,
    SLOT_QUERY,
)
from .player import clean_query, pick_target

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

MANAGED_MARKER = "# Managed by Amazon Music Voice"

PLAY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_QUERY): cv.string,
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

_ERRORS = {
    "en": "Sorry, I couldn't play that on Amazon Music: {error}",
    "de": "Das konnte ich leider nicht auf Amazon Music abspielen: {error}",
}


def strip_spoken_suffix(query: str) -> str:
    """Remove "on Amazon Music" etc. that a wildcard may have captured."""
    return _TRAILING.sub("", query.strip())


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the service and the intent (once for all entries)."""

    async def _handle_play(call: ServiceCall) -> None:
        target = pick_target(hass, target=call.data.get(ATTR_TARGET))
        await target.async_play(hass, call.data[ATTR_QUERY])

    hass.services.async_register(DOMAIN, SERVICE_PLAY, _handle_play, schema=PLAY_SCHEMA)
    intent.async_register(hass, AmazonMusicPlayIntent())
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
    slot_schema = {vol.Required(SLOT_QUERY): cv.string}

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        hass = intent_obj.hass
        lang = (intent_obj.language or "en").split("-")[0]
        slots = self.async_validate_slots(intent_obj.slots)
        try:
            query = clean_query(strip_spoken_suffix(slots[SLOT_QUERY]["value"]))
            target = pick_target(hass, device_id=getattr(intent_obj, "device_id", None))
            await target.async_play(hass, query)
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
        template = _RESPONSES.get(lang, _RESPONSES["en"])
        response.async_set_speech(template.format(query=query, target=target.name))
        return response

