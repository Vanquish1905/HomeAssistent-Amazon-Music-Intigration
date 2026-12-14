# Plan: "Play &lt;song&gt;" with Amazon Music in Home Assistant

## 1. Feasibility

| Question | Answer |
|---|---|
| Does Amazon Music have an official API to stream/play music? | **No.** There is no public playback API, so Home Assistant cannot stream Amazon Music by itself. |
| Can HA still make Amazon Music play a song by voice? | **Yes**, by remote-controlling something that *can* play Amazon Music. |
| Option A – Echo / Alexa device | The community integration **Alexa Media Player** (HACS) exposes Echo devices as `media_player` entities. `media_player.play_media` with `media_content_type: AMAZON_MUSIC` and a free-text search makes the Echo play it, just like "Alexa, play …". |
| Option B – Android phone (no Echo needed) | The **HA Companion app** can launch apps through Android intents (`command_activity` notification). Amazon Music implements the standard intent `android.media.action.MEDIA_PLAY_FROM_SEARCH` (used by Google Assistant / Android Auto), so the phone searches and plays the song. |
| iPhone | iOS gives no equivalent intent. Use Option A (Echo) from the iPhone. |
| Voice "play &lt;song&gt;" | HA **Assist** supports custom sentences with wildcards (`play {query}`) plus custom intent handlers. You can talk to Assist from the Companion app on a phone (on Android it can even be set as the default assistant). |
| HA running *on* a smartphone | The integration is pure Python with no extra dependencies and no binary components, so it also runs on HA Core installed on a phone (e.g. Termux). |

## 2. Architecture

```
 "Play Bohemian Rhapsody"            (Assist: phone app, browser, voice satellite)
          │
          ▼
 custom sentence  play {query}  ──►  intent  AmazonMusicPlay(query)
                                           │
                                           ▼
                         custom_components/amazon_music_voice
                          picks a target (the phone you spoke into, else the default)
                          │                                  │
              backend "alexa"                       backend "android"
   media_player.play_media(AMAZON_MUSIC)   notify.mobile_app_<phone>(command_activity,
              │                             MEDIA_PLAY_FROM_SEARCH, com.amazon.mp3)
              ▼                                              ▼
         Echo plays song                        Amazon Music app on phone plays song
```

## 3. Work items

1. Integration skeleton `custom_components/amazon_music_voice` (manifest, HACS metadata).
2. Config flow: add one or more **targets**:
   - *Alexa*: pick an Echo `media_player` entity.
   - *Android*: pick a Companion-app phone (device); the integration derives its `notify.mobile_app_*` service.
   - Option: "default target".
3. Playback backends (`player.py`): Alexa + Android, with input sanitising.
4. Service `amazon_music_voice.play` (query, optional target) for automations, scripts and dashboards.
5. Intent `AmazonMusicPlay` with spoken reply (English and German).
6. Sentence files (en, de), installed automatically into `config/custom_sentences/` on setup, then a reload of Assist.
7. Target routing: phone that spoke → that phone; otherwise default target; otherwise first target.
8. Tests (pytest-homeassistant-custom-component) and README with setup steps (incl. phone permissions).

## 4. Known limitations
- Unofficial Alexa Media Player depends on Amazon's web login. It can break when Amazon changes things.
- On Android, the Companion app needs the **"Display over other apps"** permission to start Amazon Music from the background.
- Amazon Music decides what "best match" to play (same behaviour as with Alexa).
