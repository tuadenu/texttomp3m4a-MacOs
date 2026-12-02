"""Shared Fish Audio settings and HSKK clone references."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict


BASE_DIR = Path(__file__).resolve().parents[1]
FISH_AUDIO_ENGINE = "Fish Audio"
# Use the no-cost S3 Pro endpoint by default. Keep the paid model recorded for
# a deliberate manual switch if Fish Audio retires or limits the free endpoint.
FISH_AUDIO_MODEL_PAID_BACKUP = "s3-pro"
FISH_AUDIO_MODEL = "s3-pro-free"
FISH_AUDIO_LATENCY = "normal"

DEFAULT_HSKK_FISH_VOICE_MALE_ID = "01a80431be60434bbc7a71ff14181abc"
DEFAULT_HSKK_FISH_VOICE_FEMALE_ID = "d7bf0595d35b4afbb9946b4264fc3024"
FISH_AUDIO_VOICE_LABELS = {
    "MALE": "Male-Hskk-沉稳知性男声",
    "FEMALE": "Female-hskk-温暖知性长者",
}


def load_fish_audio_config() -> Dict[str, Any]:
    """Load ignored local .env settings without overriding shell environment values."""
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover - requirements install python-dotenv
        pass
    else:
        load_dotenv(BASE_DIR / ".env", override=False)

    return {
        "api_key": os.environ.get("FISH_API_KEY", "").strip(),
        "voices_by_gender": {
            "MALE": os.environ.get("HSKK_FISH_VOICE_MALE_ID", "").strip()
            or DEFAULT_HSKK_FISH_VOICE_MALE_ID,
            "FEMALE": os.environ.get("HSKK_FISH_VOICE_FEMALE_ID", "").strip()
            or DEFAULT_HSKK_FISH_VOICE_FEMALE_ID,
        },
        "model": FISH_AUDIO_MODEL,
        "latency": FISH_AUDIO_LATENCY,
    }
