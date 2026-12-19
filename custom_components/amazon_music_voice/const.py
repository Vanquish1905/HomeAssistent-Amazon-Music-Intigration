"""Constants for Amazon Music Voice."""

DOMAIN = "amazon_music_voice"

CONF_BACKEND = "backend"
CONF_DEFAULT = "default"
CONF_DEVICE_ID = "device_id"
CONF_ENTITY_UID = "entity_uid"
CONF_HELPER = "helper"
CONF_NOTIFY_SERVICE = "notify_service"

BACKEND_ALEXA = "alexa"
BACKEND_ANDROID = "android"
BACKEND_PC = "pc"

DEFAULT_PC_PORT = 8765
PC_TIMEOUT = 60  # starting the Amazon Music app takes a while

ATTR_QUERY = "query"
ATTR_KIND = "kind"
ATTR_TARGET = "target"
ATTR_COMMAND = "command"

SERVICE_PLAY = "play"
SERVICE_CONTROL = "control"

INTENT_PLAY = "AmazonMusicPlay"
INTENT_CONTROL = "AmazonMusicControl"
SLOT_QUERY = "query"
SLOT_KIND = "kind"

# What to search for. Your own playlists are only found with "playlist".
KIND_SONG = "song"
KIND_ARTIST = "artist"
KIND_PLAYLIST = "playlist"
KINDS = (KIND_SONG, KIND_ARTIST, KIND_PLAYLIST)

SLOT_COMMAND = "command"
SLOT_WHERE = "where"
WHERE_PC = "pc"

# Playback controls: our command -> Companion app media_command / media_player service.
COMMAND_PLAY = "play"
COMMAND_PAUSE = "pause"
COMMAND_NEXT = "next"
COMMAND_PREVIOUS = "previous"
COMMANDS = (COMMAND_PLAY, COMMAND_PAUSE, COMMAND_NEXT, COMMAND_PREVIOUS)
ANDROID_MEDIA_COMMAND = "command_media"
ALEXA_MEDIA_SERVICES = {
    COMMAND_PLAY: "media_play",
    COMMAND_PAUSE: "media_pause",
    COMMAND_NEXT: "media_next_track",
    COMMAND_PREVIOUS: "media_previous_track",
}

# Alexa Media Player content type for an Amazon Music search.
ALEXA_CONTENT_TYPE = "AMAZON_MUSIC"

ANDROID_PACKAGE = "com.amazon.mp3"

# Android with the Play Search Helper app (android-helper/): it sends "play from
# search" straight to the player. Amazon Music ignores the same request when it
# arrives as a normal MEDIA_PLAY_FROM_SEARCH intent (tested with 26.44.1).
HELPER_COMMAND = "command_broadcast_intent"
HELPER_PACKAGE = "de.homemusic.playsearch"
HELPER_CLASS = "de.homemusic.playsearch.PlayReceiver"
HELPER_ACTION = "de.homemusic.playsearch.PLAY"
HELPER_CONTROL_ACTION = "de.homemusic.playsearch.CONTROL"
# kind -> (Android search focus, extra that holds the name)
HELPER_SEARCH = {
    KIND_SONG: ("vnd.android.cursor.item/audio", "android.intent.extra.title"),
    KIND_ARTIST: ("vnd.android.cursor.item/artist", "android.intent.extra.artist"),
    KIND_PLAYLIST: ("vnd.android.cursor.item/playlist", "android.intent.extra.playlist"),
}

# Android without the helper: only open the search; the user taps play.
ANDROID_COMMAND = "command_activity"
ANDROID_VIEW_ACTION = "android.intent.action.VIEW"
AMAZON_MUSIC_SITES = {"DE": "de", "AT": "de", "CH": "de", "GB": "co.uk", "FR": "fr",
                      "IT": "it", "ES": "es", "JP": "co.jp"}

SENTENCE_FILE = "amazon_music_voice.yaml"
SENTENCE_LANGUAGES = ("en", "de")
