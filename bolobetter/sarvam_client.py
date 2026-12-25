"""Sarvam AI SDK client initialization and gitignored `.env` configuration helpers."""

import os
from pathlib import Path
from typing import List, Optional

from dotenv import load_dotenv
from sarvamai import SarvamAI

DEFAULT_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
PLACEHOLDER_KEY = "your_sarvam_api_key_here"
PLACEHOLDER_TTS_MODEL = "your_private_tts_model_here"
PUBLIC_TTS_DISPLAY_LABEL = "Sarvam's latest TTS model"
DEFAULT_TTS_SPEAKER = "roopa_hi_narration"
DEFAULT_TTS_TIMEOUT_SECONDS = 90.0


def _load_env_file(env_path: Optional[Path] = None) -> None:
    target_env = env_path if env_path is not None else DEFAULT_ENV_PATH
    load_dotenv(dotenv_path=target_env, override=False)


def get_sarvam_api_key(env_path: Optional[Path] = None) -> str:
    """Load `.env` and return a validated `SARVAM_API_KEY` without exposing it."""
    _load_env_file(env_path)
    api_key = os.getenv("SARVAM_API_KEY", "").strip()
    if not api_key or api_key == PLACEHOLDER_KEY:
        raise RuntimeError(
            "SARVAM_API_KEY is not configured. Copy .env.example to .env and add your Sarvam API key."
        )
    return api_key


def get_sarvam_tts_model(env_path: Optional[Path] = None) -> str:
    """Load `SARVAM_TTS_MODEL` from `.env` or environment without revealing its value in errors."""
    _load_env_file(env_path)
    tts_model = os.getenv("SARVAM_TTS_MODEL", "").strip()
    if not tts_model or tts_model == PLACEHOLDER_TTS_MODEL:
        raise RuntimeError(
            "SARVAM_TTS_MODEL is not configured. Set SARVAM_TTS_MODEL inside your local gitignored .env before running live synthesis."
        )
    return tts_model


def is_sarvam_tts_configured(env_path: Optional[Path] = None) -> bool:
    """Return True when a non-placeholder `SARVAM_TTS_MODEL` is available in environment/dotenv."""
    try:
        get_sarvam_tts_model(env_path=env_path)
        return True
    except RuntimeError:
        return False


def get_sarvam_tts_default_speaker(env_path: Optional[Path] = None) -> str:
    """Return optional default TTS speaker from `.env`, falling back to Hindi narration voice."""
    _load_env_file(env_path)
    speaker = os.getenv("SARVAM_TTS_SPEAKER", "").strip().lower()
    return speaker or DEFAULT_TTS_SPEAKER


def get_sensitive_redaction_values(env_path: Optional[Path] = None) -> List[str]:
    """Return configured sensitive runtime values (key/private model ID) for log & error scrubbing."""
    _load_env_file(env_path)
    secrets_list: List[str] = []
    for var_name, placeholder in (
        ("SARVAM_API_KEY", PLACEHOLDER_KEY),
        ("SARVAM_TTS_MODEL", PLACEHOLDER_TTS_MODEL),
    ):
        val = os.getenv(var_name, "").strip()
        if val and val != placeholder:
            secrets_list.append(val)
    return secrets_list


def create_sarvam_client(
    env_path: Optional[Path] = None,
    *,
    timeout: float = DEFAULT_TTS_TIMEOUT_SECONDS,
) -> SarvamAI:
    """Create an official `SarvamAI` client using `SARVAM_API_KEY` from `.env` or environment."""
    return SarvamAI(
        api_subscription_key=get_sarvam_api_key(env_path=env_path),
        timeout=timeout,
    )
