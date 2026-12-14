# Amazon Music Voice for Home Assistant

Say **"play Bohemian Rhapsody"** (or in German, **"spiel Atemlos"**) to Home Assistant Assist and Amazon Music plays it, like with an Alexa.

## Is this possible? Yes, with one catch

Amazon Music has **no public API**, so Home Assistant cannot stream Amazon Music by itself.
This integration therefore tells something that *can* play Amazon Music to do it:

| Target | What you need | How it works |
|---|---|---|
| **Android phone** (no Echo needed) | Amazon Music app + [HA Companion app](https://companion.home-assistant.io/) | Starts Amazon Music with Android's standard "play from search" intent (the same one Google Assistant uses). |
| **Echo / Alexa device** | [Alexa Media Player](https://github.com/alandtse/alexa_media_player) (HACS) | Sends `play_media` of type `AMAZON_MUSIC` to the Echo, the same as "Alexa, play …". |

iPhones can't start Amazon Music by search from Home Assistant, but from an iPhone you can still use the Echo target.

## Using it from a smartphone

* **Talk to it on your phone:** open the Companion app → Assist (microphone), or on Android set
  *Home Assistant* as the default digital assistant app (Android settings → Apps → Default apps → Digital assistant app).
  Then a long-press on the power/home button opens Assist, and you say "play …".
* **Play on that same phone:** when you speak into a phone that is configured as an Android target,
  the music plays on **that phone**. Otherwise it plays on the default target.
* **Home Assistant itself running on a phone** (e.g. HA Core in Termux): the integration is pure Python with no extra
  requirements, so it runs there too.

## Installation

Requires Home Assistant 2024.12 or newer.

1. **HACS** → ⋮ → *Custom repositories* → add this repository as type *Integration*, then install **Amazon Music Voice**.
   (Or copy `custom_components/amazon_music_voice` into your `config/custom_components/`.)
2. Restart Home Assistant.
3. *Settings → Devices & services → Add integration → Amazon Music Voice*. Then choose:
   * **Android phone:** pick your phone. On the phone, allow **"Display over other apps"** for the Home Assistant app
     (Android settings → Apps → Home Assistant → Display over other apps). Without this permission, Android blocks the app
     from starting Amazon Music in the background.
   * **Echo:** pick the Echo media player (install and log in to Alexa Media Player first).
4. Add more targets if you want. Tick **"Use as default target"** on the one that should play when no phone is speaking.

On setup, the voice sentences are copied to `config/custom_sentences/en|de/amazon_music_voice.yaml` and Assist is reloaded.
If you edit these files, delete the first line (`# Managed by …`) so updates don't overwrite your edits.

## What you can say

| English | Deutsch |
|---|---|
| play *Bohemian Rhapsody* | spiel / spiele *Atemlos* |
| play *Thunderstruck* on Amazon Music | spiele *Thunderstruck* auf Amazon Music ab |
| play songs by *Taylor Swift* | spiel Lieder von *Helene Fischer* |
| play the playlist *Workout* | spiel die Playlist *Workout* |

Custom sentences take priority over Home Assistant's built-in "play …" sentence. All "play X" requests therefore go to Amazon Music.

## Service (for automations, scripts and dashboard buttons)

```yaml
action: amazon_music_voice.play
data:
  query: "Bohemian Rhapsody"
  target: "Kitchen Echo"   # optional: target name, entity id or notify service
```

## Limitations

* Amazon Music chooses the "best match" for the search, the same as Alexa does.
* Alexa Media Player is unofficial and logs in to Amazon's web interface. It may break when Amazon changes things.
* On Android the phone must be reachable by Home Assistant (Companion app notifications must work).

## Development

```bash
pip install homeassistant pytest-homeassistant-custom-component hassil home-assistant-intents
pytest
```

See [PLAN.md](PLAN.md) for the design.

## License

[Amazon Music Voice Noncommercial Copyleft License 1.0](LICENSE). In short:

* ✅ Free for personal, hobby, educational, research and non-profit use.
* ❌ No business or commercial use without written permission.
* 🔓 Any project that uses or builds on this code must be published as open source under the same license, with credit.

This is not a standard OSI "open source" license (because it forbids commercial use).
