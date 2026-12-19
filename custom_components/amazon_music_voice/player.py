"""Send an Amazon Music search to a target (Echo or Android phone)."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from urllib.parse import quote

from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import (
    ATTR_ENTITY_ID,
    CONF_ENTITY_ID,
    CONF_HOST,
    CONF_NAME,
    CONF_PASSWORD,
    CONF_PORT,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import slugify

from .const import (
    ALEXA_CONTENT_TYPE,
    ALEXA_MEDIA_SERVICES,
    AMAZON_MUSIC_SITES,
    ANDROID_COMMAND,
    ANDROID_MEDIA_COMMAND,
    ANDROID_PACKAGE,
    ANDROID_VIEW_ACTION,
    COMMANDS,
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
    HELPER_ACTION,
    HELPER_CLASS,
    HELPER_COMMAND,
    HELPER_CONTROL_ACTION,
    HELPER_PACKAGE,
    HELPER_SEARCH,
    KIND_SONG,
    PC_TIMEOUT,
)


def notify_service_for_device(hass: HomeAssistant, device_id: str) -> tuple[str, str] | None:
    """Return (notify service, name) for a Companion-app device."""
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        return None
    for entry_id in device.config_entries:
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != "mobile_app":
            continue
        device_name = entry.data.get("device_name") or device.name or ""
        name = device.name_by_user or device.name or device_name
        return f"mobile_app_{slugify(device_name)}", name
    return None


async def async_call_pc(
    hass: HomeAssistant, host: str, port: int, password: str, data: dict[str, str]
) -> str:
    """Send one action to the Jarvis program on the PC and return its answer."""
    try:
        async with asyncio.timeout(PC_TIMEOUT):
            async with async_get_clientsession(hass).post(
                f"http://{host}:{port}/action",
                json=data,
                headers={"Authorization": f"Bearer {password}"},
            ) as response:
                if response.status == 401:
                    raise HomeAssistantError("the password for the PC is wrong")
                text = str((await response.json()).get("text", ""))
                if response.status != 200:
                    raise HomeAssistantError(text or "the PC reported an error")
                return text
    except (ClientError, TimeoutError, ValueError) as err:
        raise HomeAssistantError(
            "the PC doesn't answer; is it on and the Jarvis program running?"
        ) from err


_WHITESPACE = re.compile(r"\s+")


def clean_query(query: str) -> str:
    """Normalise spoken text into a search query."""
    query = _WHITESPACE.sub(" ", query or "").strip(" .!?")
    if not query:
        raise HomeAssistantError("Nothing to search for")
    return query


@dataclass(slots=True)
class Target:
    """A place where Amazon Music can be played."""

    entry_id: str
    name: str
    backend: str
    entity_id: str | None = None
    entity_uid: str | None = None
    notify_service: str | None = None
    device_id: str | None = None
    default: bool = False
    helper: bool = False
    host: str | None = None
    port: int = DEFAULT_PC_PORT
    password: str = ""

    @classmethod
    def from_entry(cls, entry: ConfigEntry) -> Target:
        """Build a target from a config entry."""
        data = {**entry.data, **entry.options}
        return cls(
            entry_id=entry.entry_id,
            name=data.get(CONF_NAME) or entry.title,
            backend=data[CONF_BACKEND],
            entity_id=data.get(CONF_ENTITY_ID),
            entity_uid=data.get(CONF_ENTITY_UID),
            notify_service=data.get(CONF_NOTIFY_SERVICE),
            device_id=data.get(CONF_DEVICE_ID),
            default=bool(data.get(CONF_DEFAULT, False)),
            helper=bool(data.get(CONF_HELPER, False)),
            host=data.get(CONF_HOST),
            port=int(data.get(CONF_PORT, DEFAULT_PC_PORT)),
            password=data.get(CONF_PASSWORD, ""),
        )

    @property
    def starts_playback(self) -> bool:
        """False if async_play only opens the search on the phone."""
        return self.backend != BACKEND_ANDROID or self.helper

    def _alexa_entity(self, hass: HomeAssistant) -> str:
        """Return the Echo's current entity id, or raise if it can't play.

        Calling a media_player service on a missing or unavailable entity
        silently does nothing, and Assist would wrongly say "Playing ...".
        """
        entity_id = self.entity_id or ""
        # The entity id can be renamed by the user; the registry id cannot.
        if self.entity_uid:
            entity_id = (
                er.async_resolve_entity_id(er.async_get(hass), self.entity_uid)
                or entity_id
            )
        state = hass.states.get(entity_id)
        if state is None:
            raise HomeAssistantError(
                f"{entity_id} not found; is Alexa Media Player installed?"
            )
        if state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            raise HomeAssistantError(
                f"{state.name} is unavailable; check the Alexa Media Player login"
            )
        return entity_id

    def _android_service(self, hass: HomeAssistant) -> str:
        """Return the phone's current notify service, or raise if it's gone."""
        service = self.notify_service or ""
        # The phone's notify service is named after its device name, which
        # can change (e.g. renamed in the Companion app); look it up fresh.
        if self.device_id and (found := notify_service_for_device(hass, self.device_id)):
            if hass.services.has_service("notify", found[0]):
                service = found[0]
        if not hass.services.has_service("notify", service):
            raise HomeAssistantError(
                f"Notify service notify.{service} not found; "
                "is the Companion app connected?"
            )
        return service

    async def async_control(self, hass: HomeAssistant, command: str) -> None:
        """Pause, resume, skip or go back on this target."""
        if command not in COMMANDS:
            raise HomeAssistantError(f"Unknown command {command}")
        if self.backend == BACKEND_PC:
            await async_call_pc(
                hass, self.host or "", self.port, self.password,
                {"action": "music_control", "arg": command},
            )
            return
        if self.backend == BACKEND_ALEXA:
            entity_id = self._alexa_entity(hass)
            await hass.services.async_call(
                "media_player",
                ALEXA_MEDIA_SERVICES[command],
                {ATTR_ENTITY_ID: entity_id},
                blocking=True,
            )
            return

        if self.backend == BACKEND_ANDROID:
            service = self._android_service(hass)
            if self.helper:
                await hass.services.async_call(
                    "notify",
                    service,
                    {
                        "message": HELPER_COMMAND,
                        "data": {
                            "intent_action": HELPER_CONTROL_ACTION,
                            "intent_package_name": HELPER_PACKAGE,
                            "intent_class_name": HELPER_CLASS,
                            "intent_extras": f"command:{command}",
                            "ttl": 0,
                            "priority": "high",
                        },
                    },
                    blocking=True,
                )
                return
            # Companion app media_command names match our command names.
            # This needs notification access for the Companion app.
            await hass.services.async_call(
                "notify",
                service,
                {
                    "message": ANDROID_MEDIA_COMMAND,
                    "data": {
                        "media_command": command,
                        "media_package_name": ANDROID_PACKAGE,
                        "ttl": 0,
                        "priority": "high",
                    },
                },
                blocking=True,
            )
            return

        raise HomeAssistantError(f"Unknown backend {self.backend}")

    async def async_play(
        self, hass: HomeAssistant, query: str, kind: str = KIND_SONG
    ) -> None:
        """Start playback of the search query."""
        query = clean_query(query)
        if self.backend == BACKEND_PC:
            await async_call_pc(
                hass, self.host or "", self.port, self.password,
                {"action": "music_play", "arg": query, "kind": kind},
            )
            return
        if self.backend == BACKEND_ALEXA:
            entity_id = self._alexa_entity(hass)
            await hass.services.async_call(
                "media_player",
                "play_media",
                {
                    ATTR_ENTITY_ID: entity_id,
                    "media_content_id": query,
                    "media_content_type": ALEXA_CONTENT_TYPE,
                },
                blocking=True,
            )
            return

        if self.backend == BACKEND_ANDROID:
            service = self._android_service(hass)
            # The Companion app splits intent_extras on "," and ":" and turns
            # digit-only values ("1999") into ints and "true"/"false" into
            # booleans. URL-encode and force the String type, as documented.
            text = quote(query, safe="")
            if self.helper:
                message = HELPER_COMMAND
                focus, name_extra = HELPER_SEARCH[kind]
                data = {
                    "intent_action": HELPER_ACTION,
                    "intent_package_name": HELPER_PACKAGE,
                    "intent_class_name": HELPER_CLASS,
                    "intent_extras": (
                        f"query:{text}:String.urlencoded,"
                        f"{name_extra}:{text}:String.urlencoded,"
                        f"android.intent.extra.focus:{focus}"
                    ),
                }
            else:
                site = AMAZON_MUSIC_SITES.get(hass.config.country or "", "com")
                message = ANDROID_COMMAND
                data = {
                    "intent_action": ANDROID_VIEW_ACTION,
                    "intent_package_name": ANDROID_PACKAGE,
                    "intent_uri": f"https://music.amazon.{site}/search/{text}",
                }
            await hass.services.async_call(
                "notify",
                service,
                {
                    "message": message,
                    # Deliver at once, also while the phone is asleep.
                    "data": {**data, "ttl": 0, "priority": "high"},
                },
                blocking=True,
            )
            return

        raise HomeAssistantError(f"Unknown backend {self.backend}")


def all_targets(hass: HomeAssistant) -> list[Target]:
    """Return all configured targets that are loaded."""
    return [
        Target.from_entry(entry)
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    ]


def pick_target(
    hass: HomeAssistant,
    *,
    target: str | None = None,
    device_id: str | None = None,
    backend: str | None = None,
) -> Target:
    """Choose where to play.

    Order: explicit target (entry id, name, entity id or notify service),
    then the device the voice request came from, then the default target,
    then the first configured target.
    """
    targets = all_targets(hass)
    if not targets:
        raise HomeAssistantError("No Amazon Music Voice target is configured")

    if target:
        wanted = target.strip().lower()
        for item in targets:
            keys = {
                item.entry_id.lower(),
                item.name.lower(),
                (item.entity_id or "").lower(),
                (item.notify_service or "").lower(),
                f"notify.{item.notify_service}".lower(),
            }
            if wanted in keys:
                return item
        raise HomeAssistantError(f"Unknown Amazon Music Voice target: {target}")

    if backend:
        for item in targets:
            if item.backend == backend:
                return item
        raise HomeAssistantError(f"No {backend} target is configured")

    if device_id:
        for item in targets:
            if item.device_id and item.device_id == device_id:
                return item

    for item in targets:
        if item.default:
            return item
    return targets[0]
