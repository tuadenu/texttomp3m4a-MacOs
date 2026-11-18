"""PCM-only adapters for the currently selected HSKK TTS engine."""

from __future__ import annotations

import hashlib

from pydub import AudioSegment

from pipelines.hskk30_audio import (
    HSKK3_FEMALE_VOICE,
    HSKK3_GOOGLE_ENGINE,
    HSKK3_MALE_VOICE,
    _linear16_wav_to_audiosegment,
)
from pipelines.pronunciation_overrides import prepare_spoken_text


_GOOGLE_CLIENTS = {}


def synthesize_hskk3_pcm(
    text,
    *,
    engine,
    voice,
    speed,
    sample_rate_hz=48000,
    sample_format="LINEAR16",
    google_api_key="",
    aws_access_key_id="",
    aws_secret_access_key="",
    aws_region="us-east-1",
):
    """Return LINEAR16 from the approved Google voices, with no engine fallback."""
    if sample_format != "LINEAR16":
        raise ValueError("HSKK3 hiện chỉ nhận TTS PCM LINEAR16.")
    if str(engine or "").strip().casefold() != HSKK3_GOOGLE_ENGINE.casefold():
        raise ValueError("HSKK3 chỉ dùng Google Cloud TTS; Polly/gTTS không được bật hoặc fallback.")
    selected_voice = str(voice or "").strip()
    if selected_voice not in {HSKK3_FEMALE_VOICE, HSKK3_MALE_VOICE}:
        raise ValueError(f"HSKK3 Google voice chưa được duyệt: {selected_voice!r}.")
    spoken = prepare_spoken_text(
        str(text or "").strip(),
        "zh",
        HSKK3_GOOGLE_ENGINE,
        selected_voice,
    ).spoken_text
    if not spoken.strip():
        return AudioSegment.silent(duration=0, frame_rate=sample_rate_hz).set_channels(1).set_sample_width(2)

    from google.cloud import texttospeech

    client_key = hashlib.sha256(str(google_api_key).encode("utf-8")).hexdigest() if google_api_key else "adc"
    client = _GOOGLE_CLIENTS.get(client_key)
    if client is None:
        if google_api_key:
            from google.api_core.client_options import ClientOptions
            client = texttospeech.TextToSpeechClient(client_options=ClientOptions(api_key=google_api_key))
        else:
            client = texttospeech.TextToSpeechClient()
        _GOOGLE_CLIENTS[client_key] = client
    response = client.synthesize_speech(
        input=texttospeech.SynthesisInput(text=spoken),
        voice=texttospeech.VoiceSelectionParams(
            language_code="cmn-CN",
            name=selected_voice,
        ),
        audio_config=texttospeech.AudioConfig(
            audio_encoding=texttospeech.AudioEncoding.LINEAR16,
            sample_rate_hertz=int(sample_rate_hz),
            speaking_rate=float(speed),
        ),
    )
    return _linear16_wav_to_audiosegment(response.audio_content)
