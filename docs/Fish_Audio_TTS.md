# Fish Audio TTS voices

The main Python app includes Fish Audio as a selectable TTS engine. Its existing
Nam/Nữ and alternating-dialogue choices map to the two HSKK clone references
below. Fish Audio is limited to Chinese text in this app; errors are shown
without silently switching to Google, Polly, or gTTS. Google Cloud TTS remains
the existing default.

## Voice references

- Male: `Male-Hskk-沉稳知性男声` — `01a80431be60434bbc7a71ff14181abc`
- Female: `Female-hskk-温暖知性长者` — `d7bf0595d35b4afbb9946b4264fc3024`

The references were verified from the signed-in Fish Audio **My Voices** page.
They are also stored as defaults in `pipelines/fish_audio_config.py`; environment
variables with the same IDs can override them.

## API configuration

Keep `FISH_API_KEY` in the ignored repository-root `.env` file or in the process
environment. Never commit the key. The app uses model `s3-pro`, `normal` latency,
and the selected speed (0.85x for **Chậm**, 1.00x for **Bình thường**).

Fish Audio charges the API by input UTF-8 bytes. The current listed `s3-pro` rate
is $15 per million UTF-8 bytes, without a monthly subscription requirement. The
model and pricing can change; check the [Fish Audio API pricing](https://docs.fish.audio/developer-guide/models-pricing/pricing-and-rate-limits)
before large exports.

The shared config and adapter are isolated in `pipelines/fish_audio_config.py`
and `pipelines/fish_audio_tts.py` so HSKK and HSK exporters can reuse them without
changing the listening TTS profiles.
