"""Sarvam AI SDK client initialization helpers."""

import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from sarvamai import SarvamAI

DEFAULT_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
PLACEHOLDER_KEY = "your_sarvam_api_key_here"


def get_sarvam_api_key(env_path: Optional[Path] = None) -> str:
    """Load `.env` and return a validated `SARVAM_API_KEY` without exposing it."""
    target_env = env_path if env_path is not None else DEFAULT_ENV_PATH
    load_dotenv(dotenv_path=target_env, override=False)
    api_key = os.getenv("SARVAM_API_KEY", "").strip()
    if not api_key or api_key == PLACEHOLDER_KEY:
        raise RuntimeError(
            "SARVAM_API_KEY is not configured. Copy .env.example to .env and add your Sarvam API key."
        )
    return api_key


def create_sarvam_client(env_path: Optional[Path] = None) -> SarvamAI:
    """Create an official `SarvamAI` client using `SARVAM_API_KEY` from `.env` or environment."""
    return SarvamAI(api_subscription_key=get_sarvam_api_key(env_path=env_path))
