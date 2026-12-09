"""Unit tests for the speech-to-text helper (no network: httpx.post is mocked).

Authors: Emna Bchir, AbdelMoemen Riahi, Najib Chabouh, Bilel Naili
"""

from __future__ import annotations

import httpx
import pytest

from dashboard import voice


def test_transcribe_sends_audio_and_returns_text(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    seen = {}

    def fake_post(url, headers, data, files, timeout):
        seen.update(url=url, headers=headers, data=data, files=files)
        return httpx.Response(200, json={"text": "  bonjour  "}, request=httpx.Request("POST", url))

    monkeypatch.setattr(voice.httpx, "post", fake_post)
    assert voice.transcribe(b"RIFF", "fr") == "bonjour"
    assert seen["url"] == voice.GROQ_STT_URL
    assert seen["headers"]["Authorization"] == "Bearer test-key"
    assert seen["data"]["language"] == "fr"
    assert seen["files"]["file"][1] == b"RIFF"


def test_auto_detect_sends_no_language(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    captured = {}

    def fake_post(url, headers, data, files, timeout):
        captured.update(data)
        return httpx.Response(200, json={"text": "ok"}, request=httpx.Request("POST", url))

    monkeypatch.setattr(voice.httpx, "post", fake_post)
    voice.transcribe(b"x", None)
    assert "language" not in captured


def test_missing_key_is_reported(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert voice.stt_available() is False
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        voice.transcribe(b"x")
