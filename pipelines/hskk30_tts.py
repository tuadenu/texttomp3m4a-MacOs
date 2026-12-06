"""PCM-only adapters for the currently selected HSKK TTS engine."""

from __future__ import annotations

import hashlib
import html
import tempfile
from pathlib import Path

from pydub import AudioSegment

from pipelines.hskk30_audio import (
    HSKK3_FEMALE_VOICE,
    HSKK3_FISH_ENGINE,
    HSKK3_FISH_LATENCY,
    HSKK3_FISH_MODEL,
    HSKK3_GOOGLE_ENGINE,
    HSKK3_MALE_VOICE,
    HSKK_POLLY_ENGINE,
    HSKK_POLLY_VOICE,
    BASE_DIR,
    _linear16_wav_to_audiosegment,
    _synthesize_pcm_segment,
)
from pipelines.fish_audio_config import FISH_AUDIO_ENGINE, load_fish_audio_config
from pipelines.pronunciation_overrides import prepare_spoken_text


_GOOGLE_CLIENTS = {}
_POLLY_CLIENTS = {}
_FISH_CLIENTS = {}


def _fish_audio_request(text, *, reference_id, speed, audio_format):
    """Return Fish Audio bytes, translating SDK/API failures for the app UI."""
    config = load_fish_audio_config()
    api_key = config["api_key"]
    if not api_key:
        raise RuntimeError("Thiếu FISH_API_KEY. Thêm key vào .env hoặc biến môi trường rồi khởi động lại app.")
    if not str(reference_id or "").strip():
        raise ValueError("Thiếu Fish Audio reference_id cho giọng đã chọn.")
    if audio_format not in {"wav", "mp3"}:
        raise ValueError("Fish Audio app chỉ nhận nguồn WAV PCM hoặc MP3.")
    if not 0.5 <= float(speed) <= 2.0:
        raise ValueError("Tốc độ Fish Audio phải trong khoảng 0.50x–2.00x.")

    try:
        from fishaudio import FishAudio
        from fishaudio.exceptions import (
            AuthenticationError,
            FishAudioError,
            RateLimitError,
            ValidationError,
        )
    except Exception as exc:  # pragma: no cover - optional until installed
        raise RuntimeError("Thiếu fish-audio-sdk hoặc httpx; cài requirements.txt để dùng Fish Audio.") from exc

    client_key = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
    client = _FISH_CLIENTS.get(client_key)
    if client is None:
        client = FishAudio(api_key=api_key, timeout=180.0)
        _FISH_CLIENTS[client_key] = client

    try:
        return client.tts.convert(
            text=str(text or "").strip(),
            reference_id=str(reference_id).strip(),
            model=HSKK3_FISH_MODEL,
            format=audio_format,
            latency=HSKK3_FISH_LATENCY,
            speed=float(speed),
        )
    except AuthenticationError as exc:
        raise RuntimeError("Fish Audio từ chối FISH_API_KEY; kiểm tra key trong .env.") from exc
    except RateLimitError as exc:
        raise RuntimeError("Fish Audio đang giới hạn yêu cầu; chờ một lúc rồi thử lại.") from exc
    except ValidationError as exc:
        raise RuntimeError("Fish Audio từ chối nội dung, model hoặc reference_id đã chọn.") from exc
    except FishAudioError as exc:
        raise RuntimeError("Fish Audio API gặp lỗi khi tổng hợp giọng nói.") from exc
    except Exception as exc:
        raise RuntimeError("Không kết nối được Fish Audio; kiểm tra mạng rồi thử lại.") from exc


def synthesize_fish_mp3(text, *, reference_id, speed=1.0, output_path):
    """Write one Fish Audio utterance as MP3 for the general app TTS flow."""
    spoken = str(text or "").strip()
    if not spoken:
        raise ValueError("Không có nội dung để gửi Fish Audio.")
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    audio_bytes = _fish_audio_request(
        spoken,
        reference_id=reference_id,
        speed=speed,
        audio_format="mp3",
    )
    try:
        from fishaudio.utils import save
    except Exception as exc:  # pragma: no cover - optional until installed
        raise RuntimeError("Thiếu fish-audio-sdk[utils]; cài requirements.txt để lưu MP3 Fish Audio.") from exc
    save(audio_bytes, str(output))
    if not output.is_file() or not output.stat().st_size:
        raise RuntimeError("Fish Audio không trả file MP3 hợp lệ.")
    return str(output)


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
    """Return cached PCM from the selected HSKK engine, with no fallback."""
    if sample_format != "LINEAR16":
        raise ValueError("HSKK3 hiện chỉ nhận TTS PCM LINEAR16.")
    selected_engine = str(engine or "").strip()
    selected_voice = str(voice or "").strip()
    if selected_engine.casefold() == HSKK3_FISH_ENGINE.casefold():
        spoken = str(text or "").strip()
        if not spoken:
            return AudioSegment.silent(duration=0, frame_rate=sample_rate_hz).set_channels(1).set_sample_width(2)
        audio_bytes = _fish_audio_request(
            spoken,
            reference_id=selected_voice,
            speed=speed,
            audio_format="wav",
        )

        try:
            with tempfile.TemporaryDirectory(prefix="hskk-fish-") as temporary:
                wav_path = Path(temporary) / "fish-segment.wav"
                from fishaudio.utils import save

                save(audio_bytes, str(wav_path))
                if not wav_path.is_file() or not wav_path.stat().st_size:
                    raise RuntimeError("Fish Audio không trả file WAV hợp lệ.")
                return _linear16_wav_to_audiosegment(wav_path.read_bytes()).set_frame_rate(
                    int(sample_rate_hz)
                ).set_channels(1).set_sample_width(2)
        except Exception as exc:
            raise RuntimeError("Không giải mã được WAV PCM do Fish Audio trả về.") from exc

    if selected_engine.casefold() == HSKK_POLLY_ENGINE.casefold():
        if selected_voice != HSKK_POLLY_VOICE:
            raise ValueError("Audio đáp án HSKK dùng Amazon Polly Standard Zhiyu, giọng nữ.")
        try:
            import boto3
        except Exception as exc:  # pragma: no cover - optional runtime dependency
            raise RuntimeError("boto3 không khả dụng cho Amazon Polly.") from exc
        credential_key = hashlib.sha256(
            f"{aws_access_key_id}\n{aws_secret_access_key}\n{aws_region}".encode("utf-8")
        ).hexdigest()
        client = _POLLY_CLIENTS.get(credential_key)
        if client is None:
            session = boto3.Session(
                aws_access_key_id=str(aws_access_key_id or "").strip() or None,
                aws_secret_access_key=str(aws_secret_access_key or "").strip() or None,
                region_name=str(aws_region or "ap-southeast-1").strip(),
            )
            client = session.client("polly")
            _POLLY_CLIENTS[credential_key] = client
        spoken = prepare_spoken_text(str(text or "").strip(), "zh", HSKK_POLLY_ENGINE, HSKK_POLLY_VOICE).spoken_text
        if not spoken.strip():
            return AudioSegment.silent(duration=0, frame_rate=sample_rate_hz).set_channels(1).set_sample_width(2)
        if float(speed) == 1.0:
            request_text = spoken
            text_type = "text"
        else:
            rate_percent = max(20, min(200, round(float(speed) * 100)))
            request_text = f"<speak><prosody rate=\"{rate_percent}%\">{html.escape(spoken)}</prosody></speak>"
            text_type = "ssml"
        response = client.synthesize_speech(
            VoiceId=HSKK_POLLY_VOICE,
            Engine="standard",
            OutputFormat="pcm",
            SampleRate="16000",
            Text=request_text,
            TextType=text_type,
        )
        try:
            pcm_16k = response["AudioStream"].read()
        finally:
            response["AudioStream"].close()
        if not pcm_16k or len(pcm_16k) % 2:
            raise RuntimeError("Amazon Polly trả PCM rỗng hoặc không đúng mẫu signed 16-bit.")
        return AudioSegment(
            data=pcm_16k, sample_width=2, frame_rate=16000, channels=1,
        ).set_frame_rate(int(sample_rate_hz)).set_channels(1).set_sample_width(2)

    if str(engine or "").strip().casefold() != HSKK3_GOOGLE_ENGINE.casefold():
        raise ValueError("Engine HSKK không được hỗ trợ; không fallback giữa các dịch vụ TTS.")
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


def synthesize_fish_dialogue_mp3(
    turns,
    output_path,
    *,
    speed=1.0,
    gap_ms=400,
    bitrate="128k",
    progress_callback=None,
):
    """Render alternating MALE/FEMALE Fish turns and encode one MP3 at the end."""
    config = load_fish_audio_config()
    voices = config["voices_by_gender"]
    turns = list(turns)
    if not config["api_key"]:
        raise RuntimeError("Thiếu FISH_API_KEY. Thêm key vào .env hoặc biến môi trường rồi khởi động lại app.")
    if int(gap_ms) < 0:
        raise ValueError("Khoảng nghỉ giữa lượt thoại không được âm.")
    if not 0.5 <= float(speed) <= 2.0:
        raise ValueError("Tốc độ Fish Audio phải trong khoảng 0.50x–2.00x.")

    cache_dir = BASE_DIR / "AppData" / "hskk30_audio_cache" / "pcm" / "fish_dialogue_wav_linear16_v1"
    pieces = []
    for index, turn in enumerate(turns, start=1):
        if not isinstance(turn, dict):
            raise TypeError("Mỗi lượt thoại cần là dict có speaker và text.")
        gender = str(turn.get("speaker") or "").strip().upper()
        text = str(turn.get("text") or "").strip()
        if gender not in {"MALE", "FEMALE"}:
            raise ValueError(f"Lượt thoại {index}: speaker phải là MALE hoặc FEMALE.")
        if not text:
            raise ValueError(f"Lượt thoại {index}: thiếu nội dung tiếng Trung.")
        segment, reused, _cache_file = _synthesize_pcm_segment(
            text,
            engine=FISH_AUDIO_ENGINE,
            voice=voices[gender],
            speed=float(speed),
            cache_dir=cache_dir,
            tts_provider=synthesize_hskk3_pcm,
        )
        if pieces:
            pieces.append(
                AudioSegment.silent(duration=int(gap_ms), frame_rate=48000)
                .set_channels(1).set_sample_width(2)
            )
        pieces.append(segment.set_frame_rate(48000).set_channels(1).set_sample_width(2))
        if progress_callback:
            progress_callback(
                f"Fish Audio lượt {index}: {gender}, "
                f"{'PCM cache' if reused else 'TTS mới'}"
            )

    if not pieces:
        raise ValueError("Không có lượt thoại để tổng hợp.")
    combined = pieces[0]
    for piece in pieces[1:]:
        combined += piece
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    combined.export(output_path, format="mp3", bitrate=str(bitrate))
    return {
        "output_file": str(output_path),
        "turn_count": len(turns),
        "gap_ms": int(gap_ms),
        "duration_ms": len(combined),
        "bitrate": str(bitrate),
        "sample_rate_hz": 48000,
        "channels": 1,
        "engine": FISH_AUDIO_ENGINE,
        "model": HSKK3_FISH_MODEL,
        "voice_by_gender": dict(voices),
    }
