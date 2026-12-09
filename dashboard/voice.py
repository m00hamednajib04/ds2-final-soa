"""Speech-to-text for the reviewer's oral-defense notes (Groq Whisper).

Authors: Emna Bchir, AbdelMoemen Riahi, Najib Chabouh, Bilel Naili
"""

from __future__ import annotations

import os

import httpx

GROQ_STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
STT_MODEL = os.environ.get("STT_MODEL", "whisper-large-v3-turbo")

# Label shown in the UI -> Whisper language code (None = auto-detect).
LANGUAGES: dict[str, str | None] = {
    "Auto-detect": None,
    "Français": "fr",
    "English": "en",
    "العربية": "ar",
}


def stt_available() -> bool:
    return bool(os.environ.get("GROQ_API_KEY"))


def transcribe(audio: bytes, language: str | None = None, timeout: float = 30.0) -> str:
    """Send a recorded clip to Groq Whisper and return the transcript."""
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY is not set")
    data = {"model": STT_MODEL, "response_format": "json", "temperature": "0"}
    if language:
        data["language"] = language
    resp = httpx.post(
        GROQ_STT_URL,
        headers={"Authorization": f"Bearer {key}"},
        data=data,
        files={"file": ("answer.wav", audio, "audio/wav")},
        timeout=timeout,
    )
    resp.raise_for_status()
    return str(resp.json().get("text", "")).strip()
