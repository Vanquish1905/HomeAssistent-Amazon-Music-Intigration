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

SERVICE_PLAY = "play"

INTENT_PLAY = "AmazonMusicPlay"
SLOT_QUERY = "query"

# Alexa Media Player content type for an Amazon Music search.
ALEXA_CONTENT_TYPE = "AMAZON_MUSIC"

# Android: standard "play from search" intent, supported by the Amazon Music app.
ANDROID_INTENT_ACTION = "android.media.action.MEDIA_PLAY_FROM_SEARCH"
ANDROID_PACKAGE = "com.amazon.mp3"
ANDROID_COMMAND = "command_activity"

SENTENCE_FILE = "amazon_music_voice.yaml"
SENTENCE_LANGUAGES = ("en", "de")
