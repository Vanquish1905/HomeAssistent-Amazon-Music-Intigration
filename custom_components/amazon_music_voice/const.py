"""Constants for Amazon Music Voice."""

DOMAIN = "amazon_music_voice"

CONF_BACKEND = "backend"
CONF_DEFAULT = "default"
CONF_DEVICE_ID = "device_id"
CONF_ENTITY_UID = "entity_uid"
CONF_NOTIFY_SERVICE = "notify_service"

BACKEND_ALEXA = "alexa"
BACKEND_ANDROID = "android"

ATTR_QUERY = "query"
ATTR_TARGET = "target"
ATTR_COMMAND = "command"

SERVICE_PLAY = "play"
SERVICE_CONTROL = "control"

INTENT_PLAY = "AmazonMusicPlay"
INTENT_CONTROL = "AmazonMusicControl"
SLOT_QUERY = "query"
SLOT_COMMAND = "command"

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

# Android: standard "play from search" intent, supported by the Amazon Music app.
ANDROID_INTENT_ACTION = "android.media.action.MEDIA_PLAY_FROM_SEARCH"
ANDROID_PACKAGE = "com.amazon.mp3"
ANDROID_COMMAND = "command_activity"

SENTENCE_FILE = "amazon_music_voice.yaml"
SENTENCE_LANGUAGES = ("en", "de")
