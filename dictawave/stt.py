"""Speech-to-text via local openai-whisper (GPU when available) with optional cloud fallback.

Audio is transcribed and then immediately discarded (FR-011). Spoken punctuation
keywords are resolved to characters (FR-013).
"""

from __future__ import annotations

import io
import json
import re
import urllib.error
import urllib.request
import uuid
import wave

from .notify import get_logger

# Spoken punctuation keyword → character (FR-013, SC-005), per language.
# Order matters within each list: multi-word keys MUST come before their prefixes.
_PUNCTUATION_EN = [
    ("new paragraph", "\n\n"),
    ("new line", "\n"),
    ("question mark", "?"),
    ("exclamation mark", "!"),
    ("exclamation point", "!"),
    ("open paren", "("),
    ("close paren", ")"),
    ("comma", ","),
    ("period", "."),
    ("colon", ":"),
    ("semicolon", ";"),
    ("hyphen", "-"),
    ("dash", "-"),
]

# Spanish keywords. Multi-word entries first (e.g. "punto y coma" before "punto"/"coma").
_PUNCTUATION_ES = [
    ("nuevo párrafo", "\n\n"),
    ("nueva línea", "\n"),
    ("salto de línea", "\n"),
    ("punto y coma", ";"),
    ("dos puntos", ":"),
    ("signo de interrogación", "?"),
    ("signo de exclamación", "!"),
    ("interrogación", "?"),
    ("exclamación", "!"),
    ("abrir paréntesis", "("),
    ("cerrar paréntesis", ")"),
    ("coma", ","),
    ("punto", "."),
    ("guion", "-"),
    ("guión", "-"),
]

_PUNCTUATION_BY_LANG = {"en": _PUNCTUATION_EN, "es": _PUNCTUATION_ES}

# Phrases Whisper commonly hallucinates over silence/noise (training-data artifacts).
_HALLUCINATION_PHRASES = {
    "gracias.",
    "gracias",
    "muchas gracias.",
    "muchas gracias",
    "subtítulos realizados por la comunidad de amara.org",
    "¡gracias por ver el video!",
    "gracias por ver el video.",
    "thank you.",
    "thank you",
    "thanks for watching!",
    "you",
    ".",
}


def _is_hallucination(piece: str) -> bool:
    """True if a segment is a known Whisper silence-hallucination artifact."""
    norm = piece.strip().lower()
    if norm in _HALLUCINATION_PHRASES:
        return True
    # A segment that is only the same word repeated (e.g. "Gracias. Gracias.")
    words = [w.strip(".,!?¡¿").lower() for w in norm.split() if w.strip(".,!?¡¿")]
    if len(words) >= 2 and len(set(words)) == 1:
        return True
    return False


def resolve_punctuation(text: str, language: str = "en") -> str:
    """Replace spoken punctuation keywords with their characters for the given language.

    Examples (en): "hello comma world period" -> "hello, world."
    Examples (es): "hola coma qué tal punto"  -> "hola, qué tal."
    """
    table = _PUNCTUATION_BY_LANG.get(language, _PUNCTUATION_EN)
    result = text
    for keyword, char in table:
        # match the keyword as a whole word, case-insensitive, with optional leading space
        pattern = re.compile(rf"\s*\b{re.escape(keyword)}\b", re.IGNORECASE)
        result = pattern.sub(char, result)
    # collapse spaces that ended up before punctuation and duplicate whitespace
    result = re.sub(r"[ \t]+([,.;:?!)])", r"\1", result)
    result = re.sub(r"[ \t]{2,}", " ", result)
    result = re.sub(r"[ \t]*\n[ \t]*", "\n", result)  # no stray spaces around newlines
    return result.strip()


class STTError(Exception):
    """Raised when the STT engine cannot load or transcribe (FR-015)."""


class WhisperEngine:
    """Wraps a locally loaded openai-whisper model.

    Device is auto-selected: CUDA when available, else CPU (logged at load, SC-V8).
    """

    def __init__(
        self, model_name: str = "turbo", device: str = "auto", language: str = "en"
    ):
        self.log = get_logger()
        self.model_name = model_name
        self.language = language
        self._device = self._select_device(device)
        self._model = None

    def _select_device(self, device: str) -> str:
        if device in ("cuda", "cpu"):
            return device
        try:
            import torch

            return "cuda" if torch.cuda.is_available() else "cpu"
        except Exception:  # noqa: BLE001
            return "cpu"

    @property
    def device(self) -> str:
        return self._device

    def load(self) -> None:
        """Load the whisper model. Raises STTError on failure (FR-015)."""
        try:
            import whisper

            self.log.info(
                "Loading whisper model %r on device=%s", self.model_name, self._device
            )
            self._model = whisper.load_model(self.model_name, device=self._device)
        except Exception as exc:  # noqa: BLE001
            raise STTError(f"Could not load whisper model: {exc}") from exc

    def unload(self) -> None:
        """Free the loaded model (and its VRAM) after an idle period. Safe to call twice."""
        if self._model is None:
            return
        self._model = None
        if self._device == "cuda":
            try:
                import torch

                torch.cuda.empty_cache()
            except Exception:  # noqa: BLE001
                pass
        self.log.info("Whisper model unloaded (idle)")

    def is_ready(self) -> bool:
        return self._model is not None

    def transcribe(self, audio_float32) -> str:  # noqa: ANN001 — numpy array
        """Transcribe a mono float32 numpy array (16kHz, range [-1, 1]).

        Returns text with punctuation keywords resolved. Audio is not retained.

        Decoding is tuned to suppress Whisper's silence hallucinations (e.g. repeated
        "Gracias." / "Thank you."): condition_on_previous_text=False stops repetition
        cascades, and per-segment no_speech_prob / avg_logprob filtering drops segments
        that are really silence or noise.
        """
        if self._model is None:
            raise STTError("Whisper model not loaded")
        try:
            result = self._model.transcribe(
                audio_float32,
                language=self.language,
                fp16=(self._device == "cuda"),
                temperature=0.0,
                condition_on_previous_text=False,
                no_speech_threshold=0.6,
                logprob_threshold=-1.0,
                compression_ratio_threshold=2.4,
            )
        except Exception as exc:  # noqa: BLE001
            raise STTError(f"Transcription failed: {exc}") from exc

        text = self._filter_segments(result)
        return resolve_punctuation(text, self.language)

    @staticmethod
    def _filter_segments(result: dict) -> str:
        """Keep only segments that are confidently speech; drop hallucinated silence."""
        segments = result.get("segments")
        if not segments:
            return result.get("text", "").strip()
        kept = []
        for seg in segments:
            if seg.get("no_speech_prob", 0.0) > 0.6:
                continue
            if seg.get("avg_logprob", 0.0) < -1.0:
                continue
            piece = seg.get("text", "").strip()
            if piece and not _is_hallucination(piece):
                kept.append(piece)
        return " ".join(kept).strip()


def _encode_wav_pcm16(audio_float32, sample_rate: int = 16000) -> bytes:  # noqa: ANN001
    """Encode a mono float32 [-1, 1] array as 16-bit PCM WAV bytes."""
    import numpy as np

    pcm16 = (np.clip(audio_float32, -1.0, 1.0) * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


def _post_transcription(
    endpoint: str,
    wav_bytes: bytes,
    model: str,
    language: str,
    api_key: str,
    timeout: float,
) -> str:
    """POST audio to an OpenAI-compatible /v1/audio/transcriptions endpoint; return its text."""
    boundary = uuid.uuid4().hex

    def field(name: str, value: str) -> bytes:
        return (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n"
        ).encode()

    body = field("model", model)
    if language:
        body += field("language", language)
    body += (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="audio.wav"\r\n'
        "Content-Type: audio/wav\r\n\r\n"
    ).encode()
    body += wav_bytes + b"\r\n" + f"--{boundary}--\r\n".encode()

    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(
        req, timeout=timeout
    ) as resp:  # noqa: S310 — endpoint is user-configured, https:// enforced by Config
        payload = json.loads(resp.read().decode("utf-8"))
    text = payload.get("text")
    if not isinstance(text, str):
        raise STTError(f"Unexpected response from cloud endpoint: {payload!r}")
    return text


class CloudWhisperEngine:
    """Transcribes via a remote OpenAI-compatible Whisper HTTP endpoint.

    Used when [cloud_fallback] is enabled: as a fallback if the local model fails to
    load or transcribe (FR-015), or as the only backend on a machine with no local
    Whisper install. Any server implementing POST /v1/audio/transcriptions (OpenAI's
    API, or a self-hosted whisper.cpp / faster-whisper server) works.
    """

    def __init__(
        self,
        endpoint: str,
        model: str,
        language: str,
        api_key: str = "",
        timeout: float = 30.0,
    ):
        self.log = get_logger()
        self.endpoint = endpoint
        self.model = model
        self.language = language
        self.api_key = api_key
        self.timeout = timeout

    def is_ready(self) -> bool:
        return bool(self.endpoint)

    def load(self) -> None:
        pass  # stateless: nothing to load, connection is made per request

    def unload(self) -> None:
        pass

    def transcribe(self, audio_float32) -> str:  # noqa: ANN001 — numpy array
        wav_bytes = _encode_wav_pcm16(audio_float32)
        try:
            text = _post_transcription(
                self.endpoint,
                wav_bytes,
                self.model,
                self.language,
                self.api_key,
                self.timeout,
            )
        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
            json.JSONDecodeError,
        ) as exc:
            raise STTError(f"Cloud transcription failed: {exc}") from exc
        return resolve_punctuation(text, self.language)
