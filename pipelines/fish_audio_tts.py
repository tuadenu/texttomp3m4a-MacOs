"""Fish Audio adapter for the main app and future HSK/HSKK exporters."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipelines.fish_audio_config import load_fish_audio_config


_CLIENTS: dict[str, Any] = {}


def synthesize_fish_mp3(
    text: str,
    *,
    reference_id: str,
    speed: float = 1.0,
    output_path: str | Path,
) -> str:
    """Synthesize one utterance with the configured Fish model and clone voice."""
    spoken = str(text or "").strip()
    if not spoken:
        raise ValueError("Không có nội dung để gửi Fish Audio.")
    if not str(reference_id or "").strip():
        raise ValueError("Thiếu Fish Audio reference_id cho giọng đã chọn.")
    if not 0.5 <= float(speed) <= 2.0:
        raise ValueError("Tốc độ Fish Audio phải trong khoảng 0.50x–2.00x.")

    config = load_fish_audio_config()
    api_key = config["api_key"]
    if not api_key:
        raise RuntimeError("Thiếu FISH_API_KEY. Thêm key vào .env hoặc biến môi trường rồi khởi động lại app.")

    try:
        import hashlib
        import httpx
        from fishaudio import FishAudio
        from fishaudio.exceptions import (
            AuthenticationError,
            FishAudioError,
            RateLimitError,
            ValidationError,
        )
        from fishaudio.utils import save
    except Exception as exc:  # pragma: no cover - depends on optional SDK installation
        raise RuntimeError("Thiếu fish-audio-sdk[utils]; cài requirements.txt để dùng Fish Audio.") from exc

    client_key = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
    client = _CLIENTS.get(client_key)
    if client is None:
        client = FishAudio(
            api_key=api_key,
            httpx_client=httpx.Client(timeout=180.0),
        )
        _CLIENTS[client_key] = client

    try:
        audio = client.tts.convert(
            text=spoken,
            reference_id=str(reference_id).strip(),
            model=config["model"],
            format="mp3",
            latency=config["latency"],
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

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    save(audio, str(output))
    if not output.is_file() or not output.stat().st_size:
        raise RuntimeError("Fish Audio không trả file MP3 hợp lệ.")
    return str(output)
