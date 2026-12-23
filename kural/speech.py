"""Speech to text on this computer, using the optional faster-whisper package. Audio is held in memory only and never sent anywhere."""
from __future__ import annotations

import importlib.util
import io
import os
import threading

_model, _lock = None, threading.Lock()


def available() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def to_text(audio: bytes, language: str) -> str:
    global _model
    from faster_whisper import WhisperModel
    with _lock:
        if _model is None:
            _model = WhisperModel(os.environ.get("KURAL_SPEECH_MODEL", "large-v3-turbo"), device="auto", compute_type="int8")
        parts, _ = _model.transcribe(io.BytesIO(audio), language=language, vad_filter=True, beam_size=2)
        return " ".join(p.text.strip() for p in parts).strip()
