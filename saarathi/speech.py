"""Speech to text on this computer, using the optional faster-whisper package. Audio is held in memory only and never sent anywhere."""
from __future__ import annotations

import importlib.util
import io
import os
import threading

_model, _lock = None, threading.Lock()


def available() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def _load():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        name = os.environ.get("SAARATHI_SPEECH_MODEL", "large-v3-turbo")
        try:
            _model = WhisperModel(name, device="mps", compute_type="auto")  # the Mac's graphics chip, three to five times faster
        except (ValueError, RuntimeError):
            _model = WhisperModel(name, device="auto", compute_type="int8")
    return _model


def pick(expected: str, chance: dict[str, float]) -> str:
    """Which language one sentence was in. The model can't tell Telugu by itself and often calls it Tamil or Hindi,
    so the language the customer chose wins unless another one is very clear."""
    best = max(("ta", "te", "hi", "en"), key=lambda k: chance.get(k, 0))
    return best if best != expected and chance.get(best, 0) >= (0.6 if best == "en" else 0.85) else expected


def to_text(audio: bytes, language: str) -> tuple[str, str]:
    """The words, and the language they were in."""
    from faster_whisper.audio import decode_audio
    with _lock:
        model, sound = _load(), decode_audio(io.BytesIO(audio))
        language = pick(language, dict(model.detect_language(sound)[2]))
        parts, _ = model.transcribe(sound, language=language, vad_filter=True, beam_size=2)
        return " ".join(p.text.strip() for p in parts).strip(), language
